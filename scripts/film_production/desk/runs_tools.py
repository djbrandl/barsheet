"""Gemini's reviews and the voice run, and how every tool's process is started, followed and ended."""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import fp  # read only, and its FileLock; it puts scripts/ on the path
import arrival_runs
import run_times
from film_production.core import files as files_
from runs_base import (
    REVIEW_BUSY, BRIEF_KINDS, Cleaner, DESK_FOLDER, KEY_RE, KINDS, NAME_RE, RESERVE_STALE_S, REVIEW_LOCK, ROOT, RunError, TOOL_FAILED, Thread, _int, digest, in_panel, log,
    proc_alive, proc_created, read_marker, remove_marker, review_marker_path, sentence, size_text, slot_path, tool_end_still, usable, usage_error, utc, write_marker,
    writes_fields)

VOICES_LIST = "the voices list"
REVIEW_QUOTE_S = 600
FILE_LINE = re.compile(r"^  (.+) \((\d+(?:\.\d+)?) MB\) as (.+?), (.+)$")  # review_run's "would send:" lines
UNDER_TENTH = "under 0.1 MB"  # what "0.0 MB" says of a file that is there
ONE_FILE = re.compile(r"  one file: (\S+), at most (\S+ MB)")  # a whole cut's parts are joined into this
NOT_SENT = "  not sent: "  # ... and what it leaves out, under them
SENT_TOO = "  sent too: "  # ... and the Gemini tool's own rules and skills, which go with every request
NO_ITEM = "there is no such item in this project: "
# review_run.py's bad-input lines for an item the ledger does not hold (its resolve() and fp's find_* sentences)
UNKNOWN_ITEM = re.compile(r"(no (job|take|shot|cast|location|prop|library entry) |There is no film |unknown scene |(?:job|take) \S+ has no (?:take|version) |"
                          r"bad (?:take|version) number |bad item key |Gemini reviews .* is not one of those)")
FILE_ARG_MAX = 300
REVIEW_IN_PANEL = "a review is started by the director, from the item's Review with Gemini button"
# what a blocker of review_run.py says to someone at a command line, left out on the desk
RUN_HINT = re.compile(r" \(or give --[\w-]+\)|:? (?:shorten the prompt or )?name one (?:file )?with --file$")
# why a render did not go, as its tool says it, in the director's words with what to do about it
REASONS = ((re.compile(r"ComfyUI (?:is not reachable|does not answer)", re.I), "ComfyUI is not running on this PC. Start ComfyUI, then start this again."),
           (re.compile(r"queue is not empty", re.I), "ComfyUI is working on something else now. Start this again when that is done."),
           (re.compile(r"could not be started", re.I), "the program that renders could not be opened on this PC. Tools and keys, under Settings, says what is missing."))


def reason(state: str, said: str | None, end: dict) -> str:
    """How a render on this PC ended, with its cause when the tool gave one."""
    if state not in ("refused", "failed") or not said:
        return end[state]
    lead = "Not started" if state == "refused" else "No version was made"
    known = next((words for rx, words in REASONS if rx.search(said)), None)
    if known:
        return f"{lead}: {known}"
    if state == "failed":
        return end[state]
    why = re.sub(r" \(and [0-9]+ more above\)$", "", re.sub(r"^refused: ", "", said)).split("; ")[0].strip().rstrip(".")
    return f"{lead}: {why}."


LIST_END = "end of list: "  # wanted_run.py's
VOICE_QUOTE_S = 600
VOICE_IN_PANEL = "a voice run cannot be started from a conversation: the director starts it on the desk"
VOICE_BUSY = "a voice run is going for this project"
LINE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,15}")
# voice_run.py's dry-run line for one line to speak
SPEAK_LINE = re.compile(r"^  (\S+) (.+?): (?:voice (.+) \((\S+)\)|no voice), (\d+) characters(?: at (\S+) s)? -> (\S+)$")
VOICES_TIMEOUT_S = 600  # voices --go: the voices list page by page and the subscription, 120 s a request at most
TOOL_FAULT = "The desk could not start the tool; nothing was sent or started. The desk's log says why."
END_S = 30.0  # how long the system's own ending of a process is waited for


def end_tree(pid: int) -> None:
    """End a tool process and what it started."""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=END_S)
        except subprocess.TimeoutExpired:
            print(f"desk: taskkill did not end process {pid} within {END_S:g} s", file=sys.stderr)
    else:
        try:
            if os.getpgid(pid) == pid:  # every tool is started as the head of its own group: any other process is not one of ours
                os.killpg(pid, 9)
        except OSError:
            pass


def tool_end_list(lines: list[str]) -> tuple[str, str | None]:
    """The same of wanted_run.py: only the list's own end line ends it, never that of one of its pictures."""
    x = next((x for x in reversed(lines) if x.startswith(LIST_END)), None)
    if x:
        return "failed" if x.startswith(f"{LIST_END}no ") else "stopped" if "you stopped the rest" in x else "done", None
    return ("unknown", None) if any(x.startswith("making: ") for x in lines) else tool_end_still(lines)


class Tools:
    def _review_prepare(self, project: str, key, file, brief, quotes: dict | None = None, more: list[str] | None = None) -> dict:
        """quotes: where the quote is kept, the director's by default; a review on arrival has its own, and more: what it
        adds to the command."""
        quotes = self._review_quotes if quotes is None else quotes
        pdir = self._gate_tool(project, REVIEW_IN_PANEL)
        if not isinstance(key, str) or len(key) > 160 or re.search(r"[\x00-\x1f\x7f]", key):
            raise RunError(409, "that is not an item the desk can send for review")
        if not KEY_RE.fullmatch(key):
            raise RunError(409, NO_ITEM + key)
        if file is not None and (not isinstance(file, str) or not file.strip() or len(file) > FILE_ARG_MAX
                                 or re.search(r"[\x00-\x1f\x7f]", file)):
            raise RunError(400, "that is not a file of the item")
        if brief not in BRIEF_KINDS:
            raise RunError(400, f"the brief is one of {', '.join(BRIEF_KINDS)}")
        with self._op:
            with self._guard:
                quotes.pop(pdir.name, None)
            self._reconcile()
            if read_marker(review_marker_path(pdir)) is not None:
                raise RunError(409, REVIEW_BUSY)
        args = [str(pdir), key, f"--brief={brief}", *([f"--file={file}"] if file else []),
                *([f"--reviewer-tool={self.reviewer_tool}"] if self.reviewer_tool else []), *(more or [])]
        code, text = self._dry("review_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            said = self._refusal(clean)
            if code == 1 and UNKNOWN_ITEM.match(said):  # the tool's own line stays in the desk's log
                log.info("review prepare %s %s: %s", pdir.name, key, said)
                raise RunError(409, NO_ITEM + key)
            raise RunError(409, said)
        raw = text.splitlines()
        w = max(i for i, x in enumerate(raw) if x == "would send:")  # the tool's own: a prompt in the brief may say it too
        told = "\n".join(raw[w + 1:])  # what the tool says after the brief, every line whole
        problems = [x[len("  blocked: "):] for x in Cleaner(pdir).text(told) if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, "This cannot go to Gemini yet:", [sentence(RUN_HINT.sub("", x)) for x in problems])
        b = next(i for i, x in enumerate(raw) if re.fullmatch(r"brief(?: \([a-z]+\))?:", x))  # "brief (review):"
        brief_text = "\n".join(raw[b + 1:w])
        expect = next((x[len("expect: "):] for x in reversed(raw) if x.startswith("expect: ")), "")
        if not re.fullmatch(r"[0-9a-f]{12}", expect):
            raise ValueError("review_run.py's dry run did not print its expect line")
        files = []
        tail = Cleaner(pdir, limit=None).text(told)
        for x in tail:
            hit = FILE_LINE.match(x)
            if not hit:
                break
            try:  # the tool prints MB to one decimal: the bytes come from the file
                src = files_.named(pdir, hit.group(1))
                n = src.file.stat().st_size if isinstance(src, files_.WorldPath) and src.file.is_file() else None
            except (OSError, files_.NotAPath):
                n = None
            size = size_text(n)
            if n is None:  # a file the desk does not look at (outside the project): the tool's own figure
                n = round(float(hit.group(2)) * 1e6)
                size = size_text(n) if n else UNDER_TENTH
            how, _, shows = hit.group(4).partition("; ")
            files.append({"name": hit.group(1), "bytes": n, "size": size, "mb": n / 1e6,
                          "proxy": "proxy" in how, "shows": shows or None}
                         | ({"says": how[len("joined: "):]} if how.startswith("joined: ") else {}))
        cut = ONE_FILE.fullmatch("".join(tail[len(files):][:1]))
        if cut:
            del tail[len(files)]
        if not "".join(tail[len(files):][:1]).startswith((NOT_SENT, SENT_TOO, "command ")):  # never a list with a file missing
            raise ValueError("review_run.py's dry run listed a file the desk could not read")
        not_sent, sent_too = ([x[len(k):] for x in tail[len(files):] if x.startswith(k)] for k in (NOT_SENT, SENT_TOO))
        total = size_text(sum(f["bytes"] for f in files) or None) or (files[0]["size"] if files else None)
        if cut:
            total = f"at most {cut.group(2)}"
        size = f"a whole cut of {cut.group(1)}" if cut else {"arc": "read as a story, ", "describe": "put into words, ", "style": "its art style put into words, ", "layout": "read as a 3D set, ", "shots": "read as scenes and shots, "}.get(brief, "") + (total if files else "no file sent")
        q = {"id": secrets.token_urlsafe(24), "key": key, "brief": brief, "args": [*args, f"--expect={expect}"], "size": size,
             "expires": time.monotonic() + REVIEW_QUOTE_S}
        with self._guard:
            quotes[pdir.name] = q
        return {"quote": q["id"], "expires_s": REVIEW_QUOTE_S, "key": key, "brief": brief_text, "brief_kind": brief,
                "files": files, "cut": cut and {"length": cut.group(1), "most": cut.group(2)}, "not_sent": not_sent, "sent_too": sent_too, "total_bytes": sum(f["bytes"] for f in files),
                "total_size": total, "time": self.time_said("review", size, self.reviewer_kind()),
                **writes_fields(pdir, told, "report")}

    def _review_start(self, project: str, quote, quotes: dict | None = None) -> dict:
        quotes = self._review_quotes if quotes is None else quotes
        pdir = self._gate_tool(project, REVIEW_IN_PANEL)
        key, gone = pdir.name, "that is not a live review quote: prepare the review again"
        with self._op:
            q = self._tool_quote(quotes, key, quote, gone)
            self._reconcile()
            if read_marker(review_marker_path(pdir)) is not None:
                raise RunError(409, REVIEW_BUSY)
            self._use_quote(quotes, key, q, gone)
            m = self._tool_marker(pdir, "review", key=q["key"], size=q["size"], brief=q["brief"])
            self._reserve_slot(pdir, m, REVIEW_BUSY)
            run = self._launch_tool(pdir, m, "review_run.py", [*q["args"], "--go"])
        return {"ok": True, "run": self._locked_snapshot(run)}

    def _review_stop(self, project: str) -> dict:
        """The director's press: end the review that is going here, whichever desk started it. Its marker says it was stopped
        before the process is ended, so the desk that settles it says so too."""
        pdir = self._gate_tool(project, REVIEW_IN_PANEL)
        path = review_marker_path(pdir)
        if read_marker(path) is None:
            raise RunError(409, "no review is going for this project")
        lock = fp.FileLock(path.with_name(REVIEW_LOCK))  # so that no desk settles it, and clears its marker, meanwhile
        if not lock.acquire(5):
            raise RunError(409, "the review is ending already")
        try:
            m = read_marker(path)
            if not usable(m) or m.get("pid") is None or not proc_alive(m["pid"], m.get("created")):
                raise RunError(409, "no review is going for this project")
            write_marker(path, {**m, "stopped": True}, exclusive=False)
            end_tree(m["pid"])
        finally:
            lock.release()
        return {"ok": True}

    # ------------------------------------------------------------------ the voice run

    def _voice_args(self) -> list[str]:
        return [f"{flag}={v}" for flag, v in (("--api", self.voice_api), ("--key-file", self.voice_key_file),
                                              ("--voices-file", self.voices_file)) if v]

    def _voice_prepare(self, project: str, scene, lines, mark) -> dict:
        pdir = self._gate_tool(project, VOICE_IN_PANEL)
        if not isinstance(scene, str) or not NAME_RE.fullmatch(scene):
            raise RunError(409, "that is not a scene of this project")
        if lines is not None and (not isinstance(lines, list) or len(lines) > 200
                                  or not all(isinstance(x, str) and LINE_ID_RE.fullmatch(x) for x in lines)):
            raise RunError(400, "the lines are given by their ids (l01, l02, ...)")
        with self._op:
            with self._guard:
                self._voice_quotes.pop(pdir.name, None)
            self._reconcile()
            if read_marker(slot_path(pdir, "voice")) is not None:
                raise RunError(409, VOICE_BUSY)
        args = [str(pdir), scene, *(["--line", *lines] if lines else []), *self._voice_args()]
        code, text = self._dry("voice_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.strip().startswith("blocked: ")]
        if problems:
            raise RunError(409, f"{len(problems)} problem(s) block this voice run", problems)
        head = re.search(r"; model (\S+?),", clean[0]) if clean else None
        expect = next((x[len("expect: "):].strip() for x in clean if x.startswith("expect: ")), None)
        total = next((int(h.group(1)) for x in clean if (h := re.match(r"total: (\d+) characters", x))), None)
        if head is None or expect is None or total is None or not re.fullmatch(r"[0-9a-f]{12}", expect):
            raise ValueError("voice_run.py's dry run did not print its header, total or expect line")
        speak = []
        for x in clean:
            hit = SPEAK_LINE.match(x)
            if hit:
                name = hit.group(3)
                speak.append({"id": hit.group(1), "who": hit.group(2),
                              "voice_name": None if name in (None, "name not known") else name,
                              "voice_id": hit.group(4), "chars": int(hit.group(5)),
                              "at_s": float(hit.group(6)) if hit.group(6) else None, "file": hit.group(7)})
        data = self._ledger(pdir).data
        words = {ln["id"]: ln for sc in data["scenes"] if sc["id"] == scene for ln in sc.get("lines") or []}
        sent = {f"line {x['id']} ({x['who']})": digest([words.get(x["id"], {}).get("text"), x["voice_id"], x["at_s"]]) for x in speak}
        for x in speak:
            x["text"] = words.get(x["id"], {}).get("text")
        changed = self.not_as_shown(mark, {**sent, "the voice model": head.group(1), "what is spoken": expect})
        changed = [x for x in changed if not x.startswith("what is spoken")] or changed  # said only when nothing else says it
        skipped = sum(1 for x in clean if re.match(r"  \S+ .+: skipped, current sound ", x))
        left = next((x[len("characters left: "):] for x in clean if x.startswith("characters left: ")), None)
        q = {"id": secrets.token_urlsafe(24), "scene": scene, "lines": list(lines or []), "expect": expect,
             "chars": total, "size": f"{total} characters" if total else None,
             "expires": time.monotonic() + VOICE_QUOTE_S}
        with self._guard:
            self._voice_quotes[pdir.name] = q
        return {"quote": q["id"], "expires_s": VOICE_QUOTE_S, "scene": scene, "lines": speak, "skipped": skipped,
                "chars": total, "time": self.time_said("voice", q["size"], self.voice_kind()) if total else None,
                "left": None if left is None or left.startswith("not known") else left,
                "mark": {**sent, "the voice model": head.group(1), "what is spoken": expect}, "changed": changed,
                "model": head.group(1), "problems": [], **writes_fields(pdir, text, "sound"),
                "sends": None}  # a scene's lines name no job: no job gate, no send facts

    def _voice_start(self, project: str, quote, confirm_chars) -> dict:
        pdir = self._gate_tool(project, VOICE_IN_PANEL)
        key, gone = pdir.name, "that is not a live voice quote: prepare the voice run again"
        with self._op:
            q = self._tool_quote(self._voice_quotes, key, quote, gone)
            if isinstance(confirm_chars, bool) or not isinstance(confirm_chars, int) or confirm_chars != q["chars"]:
                raise RunError(400, f"confirm with the number of characters, {q['chars']}")
            self._reconcile()
            if read_marker(slot_path(pdir, "voice")) is not None:
                raise RunError(409, VOICE_BUSY)
            self._use_quote(self._voice_quotes, key, q, gone)
            m = self._tool_marker(pdir, "voice", scene=q["scene"], size=q["size"])
            self._reserve_slot(pdir, m, VOICE_BUSY)
            args = [str(pdir), q["scene"], *(["--line", *q["lines"]] if q["lines"] else []), *self._voice_args(),
                    "--go", f"--expect={q['expect']}"]
            run = self._launch_tool(pdir, m, "voice_run.py", args)
        return {"ok": True, "run": self._locked_snapshot(run)}

    def _voices_refresh(self) -> dict:
        if in_panel():
            raise RunError(403, VOICE_IN_PANEL)
        if not self._voices_lock.acquire(blocking=False):
            raise RunError(409, "the voices are being fetched already")
        try:
            cmd = [self.python, str(self.tools_dir / "voice_run.py"), "voices", "--go", *self._voice_args()]
            began = time.monotonic()
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=VOICES_TIMEOUT_S, cwd=str(ROOT),
                                   stdin=subprocess.DEVNULL, env=self._env(), creationflags=self._quiet())
            except subprocess.TimeoutExpired:
                raise RunError(504, f"the voices did not come back in {VOICES_TIMEOUT_S} s")
            text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
            if usage_error(r.returncode, text):
                log.error("voice_run.py voices refused the desk's arguments: %s", text.strip()[-2000:])
                raise RunError(500, TOOL_FAILED)
            if r.returncode != 0:
                log.info("voice_run.py voices exited %s: %s", r.returncode, text.strip()[-2000:])
                said = self._refusal(Cleaner(ROOT).text(text))
                raise RunError(502 if r.returncode == 4 else 409, said)
            run_times.add(self.root / DESK_FOLDER, "voices", self.voice_kind(), secrets.token_hex(8), VOICES_LIST,
                          time.monotonic() - began)
        finally:
            self._voices_lock.release()
        v = self.voices()
        return {"ok": True, "voices": len(v["voices"]), "left": v["left"]}

    def voices(self) -> dict:
        """The voices file `voice_run.py voices --go` writes ({fetched, voices: [{voice_id, name}], characters: {left,
        ...}}), as {voices: [{id, name}], left, fetched}; empty when there is none or it does not read. time: what
        past fetches of it took."""
        said = self.time_said("voices", VOICES_LIST, self.voice_kind())
        try:
            obj = json.loads(self._voices_path().read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            obj = None
        if not isinstance(obj, dict):
            return {"voices": [], "left": None, "fetched": None, "time": said}
        voices = [{"id": v["voice_id"], "name": v.get("name") if isinstance(v.get("name"), str) else ""}
                  for v in obj.get("voices") or [] if isinstance(v, dict) and isinstance(v.get("voice_id"), str)]
        ch = obj.get("characters") if isinstance(obj.get("characters"), dict) else {}
        left = ch.get("left") if _int(ch.get("left")) else None
        fetched = obj.get("fetched") if isinstance(obj.get("fetched"), str) else None
        return {"voices": voices, "left": left, "fetched": fetched, "time": said}

    # ------------------------------------------------------------------ the local render and the review: runs

    def _tool_marker(self, pdir: Path, phase: str, job: str | None = None, key: str | None = None,
                     scene: str | None = None, size: str | None = None, brief: str | None = None,
                     n: int | None = None, runner: str | None = None) -> dict:
        run_id = secrets.token_hex(8)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + run_id[:4]
        name = {"local": f"{job}_local_{stamp}.log", "review": f"review_{stamp}.log",
                "still": f"{str(key).partition(':')[2]}_still_{stamp}.log",
                "voice": f"{scene}_desk_voice_{stamp}.log"}[phase]
        runner = runner or {"local": self.local_kind, "review": self.reviewer_kind, "voice": self.voice_kind,
                  "still": self.still_kind}[phase]()
        return {"run_id": run_id, "project": pdir.name, "job": job, "key": key, "brief": brief, "scene": scene, "phase": phase,
                "runner": runner, "size": size, "pid": None, "created": None, "log": name, "started": utc(),
                **({"n": n} if n else {})}

    def _reserve_slot(self, pdir: Path, m: dict, busy: str) -> None:
        """A review's or a voice run's marker, created exclusively in this project (not the render slot)."""
        runs_dir = pdir / "takes" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        if not files_.inside(pdir, runs_dir):
            raise RunError(409, "the project's takes/runs folder is outside the project")
        with self._guard:
            self._watching.add(m["run_id"])
        try:
            write_marker(slot_path(pdir, m["phase"]), m, exclusive=True)
        except FileExistsError:
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, busy)
        self._not_while_archiving(pdir, m, slot_path(pdir, m["phase"]))

    def _not_while_archiving(self, pdir: Path, m: dict, path: Path) -> None:
        """Withdraw a marker just written when the world is being archived (fp.archive_lock): nothing has started."""
        if fp.archiving(pdir):
            remove_marker(path)
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, fp.ARCHIVING)

    def _tool_run(self, pdir: Path, m: dict, proc: subprocess.Popen | None = None, found: bool = False) -> dict:
        return {"id": m["run_id"], "kind": m["phase"], "project": pdir.name, "job": m.get("job"), "key": m.get("key"), "brief": m.get("brief"),
                "scene": m.get("scene"), "state": "running", "started": m["started"], "ended": None, "exit": None,
                "outcome": None, "said": None, "report": None, "log": f"takes/runs/{m['log']}", "found": found,
                "_proc": proc, "_m": m, "_pdir": pdir, "_log": pdir / "takes" / "runs" / m["log"],
                "_marker": m.get("_path") or slot_path(pdir, m["phase"]), "_store": self._tool_runs[m["phase"]]}

    def _launch_tool(self, pdir: Path, m: dict, script: str, args: list[str]) -> dict:
        """Exactly one tool process, its whole output in the run log. Called with the marker reserved, under _op."""
        run = self._tool_run(pdir, m)
        cmd = [self.python, str(self.tools_dir / script), *args]
        try:
            with open(run["_log"], "xb") as fh:
                proc = self._popen(cmd, fh, self._env(m))
        except BaseException:
            remove_marker(run["_marker"])  # nothing started
            with self._guard:
                self._watching.discard(m["run_id"])
            raise
        m["pid"], m["created"] = proc.pid, proc_created(proc.pid)
        run["_proc"] = proc
        run["_pid_pending"] = not self._write_pid(run)
        with self._guard:
            run["_store"][pdir.name] = run
        log.info("%s started: %s %s, log %s", script, pdir.name, m.get("job") or m.get("key"), m["log"])
        self._tell(self.on_start, run)
        self._watch_tool(run)
        return run

    def _watch_tool(self, run: dict) -> None:
        try:
            t = Thread(target=self._follow_tool, args=(run,), name=f"{run['kind']}-{run['project']}", daemon=True)
            t.start()
            self._threads.append(t)
        except Exception:
            log.exception("watcher thread for %s could not start", run["log"])
            with self._guard:
                self._watching.discard(run["id"])

    def _follow_tool(self, run: dict) -> None:
        try:
            while True:
                if run.get("_pid_pending") and self._write_pid(run, tries=1):
                    run["_pid_pending"] = False
                ended, code = self._ended(run)
                if ended:
                    break
                if self._stop.is_set():
                    with self._guard:
                        self._watching.discard(run["id"])  # the desk is closing; the tool goes on
                    return
                time.sleep(0.3)
        except Exception:
            log.exception("watching %s failed; leaving it to reconciling", run["log"])
            with self._guard:
                self._watching.discard(run["id"])
            return
        self._finish_tool(run, code)

    def _reconcile_slot(self, pdir: Path, kind: str) -> None:
        """A review's or a voice run's marker in this project."""
        path = slot_path(pdir, kind)
        m = read_marker(path)
        if m is None or m.get("_unreadable"):
            return
        if m.get("_bad") or m.get("phase") != kind:
            raw = m.get("_raw") or m
            pid, created = raw.get("pid"), raw.get("created")
            if _int(pid, 1) and (os.name != "nt" or _int(created)) and proc_alive(pid, created):
                return
            self._clear_tool(pdir, path, kind, f"desk: the {kind} marker could not be used "
                                               f"({m.get('_bad') or f'it is not a {kind} marker'}); it was removed")
            return
        with self._guard:
            if m["run_id"] in self._watching:
                return
        self._reconcile_tool(pdir, m, path, KINDS[kind]["max_s"])

    def _reconcile_tool(self, pdir: Path, m: dict, path: Path, max_s: int) -> None:
        """A local render or a review this manager is not watching: adopt it while its process lives, finish it from
        its run log once it is gone. A dead owner is detected (pid and creation time), never assumed."""
        if m["pid"] is None:
            lf = pdir / "takes" / "runs" / m["log"]
            if lf.exists():  # the process was started; its pid was not recorded
                if time.time() - lf.stat().st_mtime < max_s:
                    return
                self._finish_tool(self._found(pdir, m), None, wait=0)
            elif m["_age"] >= RESERVE_STALE_S:
                self._clear_tool(pdir, path, m["phase"], "desk: a start that never began was cleared")
            return
        if proc_alive(m["pid"], m.get("created")):
            run = self._found(pdir, m)
            with self._guard:
                self._watching.add(m["run_id"])
            log.info("adopted the %s of %s (pid %s)", m["phase"], pdir.name, m["pid"])
            self._watch_tool(run)
        else:
            self._finish_tool(self._found(pdir, m), None, wait=0)

    def _found(self, pdir: Path, m: dict) -> dict:
        run = self._tool_run(pdir, m, found=True)
        with self._guard:
            run["_store"][pdir.name] = run
        return run

    def _clear_tool(self, pdir: Path, path: Path, kind: str, line: str) -> None:
        lock = fp.FileLock(path.with_name(KINDS[kind]["lock"]))
        if not lock.acquire(0):
            return
        try:
            log.error("%s: %s", pdir.name, line)
            remove_marker(path)
        finally:
            lock.release()
        with self._guard:
            self._tool_runs[kind][pdir.name] = {
                "id": secrets.token_hex(8), "kind": kind, "project": pdir.name, "job": None, "key": None,
                "scene": None, "state": "unknown", "started": None, "ended": utc(), "exit": None, "outcome": line,
                "said": None, "report": None, "log": None, "found": True}

    def _finish_tool(self, run: dict, code: int | None, wait: float = 120) -> None:
        """The end state from the exit code (or, for a run found after a restart, the run log's last lines); the
        marker goes last. Under the slot's finish lock, once across every desk."""
        path = run["_marker"]
        lock = fp.FileLock(path.with_name(KINDS[run["kind"]]["lock"]), busy="the run is being finished elsewhere")
        try:
            if not lock.acquire(wait):
                if wait:
                    log.error("the finish lock of %s stayed held; leaving the run to reconciling", run["project"])
                return
            try:
                now = read_marker(path)
                if now and now.get("_unreadable"):
                    log.error("the %s marker of %s cannot be read; finishing later", run["kind"], run["project"])
                    return
                mine = usable(now) and now["run_id"] == run["id"]
                ended = mine and now.get("stopped") is True
                if ended and run["kind"] == "review":
                    arrival_runs.review_run.clear_folders()  # it was ended from outside: its copies are still in the temp folder
                self._settle_tool(run, code, path if mine else None, stopped=ended)
            finally:
                lock.release()
        except Exception:
            log.exception("after the %s of %s", run["kind"], run["project"])
            with self._guard:
                if run["state"] == "running":
                    run["state"], run["ended"] = "unknown", utc()
                    run["outcome"] = KINDS[run["kind"]]["end"]["unknown"]
        finally:
            with self._guard:
                self._watching.discard(run["id"])

    def _settle_tool(self, run: dict, code: int | None, free: Path | None, stopped: bool = False) -> None:
        k = KINDS[run["kind"]]
        try:
            text = run["_log"].read_bytes().decode("utf-8", "replace")
        except OSError:
            text = ""
        clean = [x.strip() for x in Cleaner(run["_pdir"]).text(text) if x.strip()]
        state, said = (tool_end_list if run["_m"].get("kinds") else k["parse"])(clean)
        if code is not None:
            state = k["exits"].get(code, "unknown")
        report = next((x[len("report: "):] for x in reversed(clean) if x.startswith("report: ")), None)
        if stopped and report is None:  # with a report written it had ended by itself
            state, said, code = "stopped", None, None
        fault = usage_error(code, text)
        if fault:
            log.error("%s: the %s tool refused the desk's arguments (%s): %s", run["project"], run["kind"], run["log"],
                      text.strip()[-2000:])
            state, said, report = "error", None, None
        ended = {"state": state, "exit": code, "ended": utc(), "outcome": TOOL_FAULT if fault else reason(state, said, k["end"]) if run["kind"] in ("local", "still") else k["end"][state],
                 "said": said.removeprefix("error: ") if said else None,
                 "report": report if run["kind"] == "review" else None}
        last = LIST_END if run["_m"].get("kinds") else "end: "  # each picture of a list has an end line of its own
        end = next((x[len(last):] for x in reversed(clean) if x.startswith(last)), None)
        if run["kind"] == "still" and end and not fault:
            ended["outcome"] = f"{end[0].upper()}{end[1:]}."
        took = None
        if run["kind"] == "still" and run["_m"].get("kinds"):
            rows = [x.strip() for x in Cleaner(run["_pdir"], limit=None).text(text)]
            took = self._list_times(rows, run["_m"]["kinds"])
            ended["left"] = [json.loads(x[len("left: "):]) for x in rows if x.startswith("left: {")]
        elif run["kind"] == "still" and run["_m"].get("n"):
            took = [float(t[1]) for x in clean if (t := re.fullmatch(r"took: (\d{1,6}(?:\.\d+)?) s", x))]
        self._end(run, ended, free, took)
