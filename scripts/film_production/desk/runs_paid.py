"""A paid take: its price asked, its start, a result fetched again, its process followed and what it left put into the ledger."""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import fp  # read only, and its FileLock; it puts scripts/ on the path
import takes  # read only
import run_times
from film_production.core import cut, files as files_, paid, requests_store as store
from film_production.core.base import Unreadable
from runs_base import (
    Cleaner, DRY_TIMEOUT_S, FINISH_LOCK, IN_PANEL, LABELS, LOCAL_MAX_S, MAX_LINE, MAX_LINES, NAME_RE, NOT_OPEN, PANEL, REQUEST_RE, RESERVE_STALE_S, ROOT, RunError,
    TOOL_FAILED, TOOL_TIMEOUT_S, Thread, _int, cents, finite_num, gnum, in_panel, log, marker_beside, marker_path, marker_paths, proc_alive, proc_created, read_marker, remove_marker, size_text,
    usable, utc, write_marker)

ROUTES = ("replicate", "wavespeed", *(r for m in paid.PAID.values() for r in m.ways))
LOG_ROUTE = takes.LOG_ROUTE  # the take log's route; wavespeed has no rates on file
DOLLARS = re.compile(r"\$(\d+(?:\.\d+)?)")
# The live runner polls for up to TIMEOUT_S = 3600 s and then downloads (600 s socket timeout): a pid-less marker whose
# log file was written within this long may still have its runner going.
RUNNER_MAX_S = 3600 + 900
# the number a run's record has: as it was asked, and after a step that found its file held (the runner's moved())
NUMBER = re.compile(rb"^  (?:request \S+ submitted -> take_(\d+)\.json \(resume|the record of this request is take_(\d+)\.json from here on\r?$)", re.M)
NO_TAKE = "desk: the runner finished but no video arrived"
LINT_PRESS = "the director pressed Generate Video with the prompt check's findings on the page"  # the runner's typed reason
SINCE_CHECK = "the take changed after the check: prepare again"
# A paid run that ends without its take keeps the take-log values here until the take is fetched or registered. It is
# only ever read by its own name; it never marks a run going or a job unfinished.
KEPT_KIND = "film-desk-kept-take"
NOT_KEPT = "desk: no take log entry: the label and change of this version were not kept"


def kept_path(pdir: Path, job: str, file_n: int) -> Path:
    return pdir / "takes" / "runs" / f"kept_{job}_take{file_n}.json"


def write_kept(pdir: Path, m: dict, request_id: str | None) -> None:
    rec = {"kind": KEPT_KIND, "job": m["job"], "file_n": m["file_n"], "request_id": request_id,
           "label": m.get("label"), "changed": m.get("changed"), "seconds": m["seconds"], "res": m["res"],
           "guide": m["guide"], "route": m.get("route"), "kept": utc()}
    files_.swap_in(kept_path(pdir, m["job"], m["file_n"]), json.dumps(rec, indent=2).encode("utf-8"))


def read_kept(pdir: Path, job: str, file_n: int, request_id: str | None) -> dict | None:
    """The kept values of this take, or None when there are none or they cannot be trusted."""
    try:
        rec = json.loads(kept_path(pdir, job, file_n).read_bytes().decode("utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        log.exception("the kept take values of %s %s take %s do not read", pdir.name, job, file_n)
        return None
    ok = (isinstance(rec, dict) and rec.get("kind") == KEPT_KIND and rec.get("job") == job
          and rec.get("file_n") == file_n and not isinstance(rec.get("file_n"), bool)
          and (rec.get("request_id") is None or rec.get("request_id") == request_id)
          and rec.get("label") in LABELS
          and (rec.get("changed") is None or (isinstance(rec.get("changed"), str) and len(rec["changed"]) <= 300
                                               and not re.search(r"[\x00-\x1f\x7f]", rec["changed"])))
          and rec.get("route") in ROUTES
          and finite_num(rec.get("seconds")) is not None and rec["seconds"] > 0
          and finite_num(rec.get("guide")) is not None and rec["guide"] >= 0
          and isinstance(rec.get("res"), str) and NAME_RE.fullmatch(rec["res"]))
    if not ok:
        log.error("the kept take values of %s %s take %s are not valid; not used", pdir.name, job, file_n)
        return None
    return rec


class Paid:
    def _env(self, m: dict | None = None) -> dict:
        """m: the marker of the run a tool is started for."""
        env = {k: v for k, v in os.environ.items() if k.upper() not in (PANEL, "FILM_DESK_REVIEW", fp.QUEUE_MARK)}
        if m and m.get("queued"):
            env[fp.QUEUE_MARK] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env[fp.PRESS_MARK] = "1"  # what a run registers in the ledger is the director's: he pressed it
        return env

    @staticmethod
    def _quiet() -> int:
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

    def _tool(self, script: str, args: list[str], timeout: int = TOOL_TIMEOUT_S, m: dict | None = None) -> tuple[int, str]:
        cmd = [self.python, str(self.tools_dir / script), *args]
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                           env=self._env(m), creationflags=self._quiet())
        text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        if r.returncode not in (0, 1) or "Traceback (most recent call last)" in text:
            log.error("%s %s exited %s: %s", script, args[:2], r.returncode, text.strip()[-2000:])
        return r.returncode, text

    def _check(self, j: dict, usd: float | None = None) -> tuple[int, list[str]]:
        args = ["check", str(j["pdir"]), "--uncapped", "--job", j["jb"]["id"], "--seconds", gnum(j["seconds"]), "--res", j["res"],
                "--guide", gnum(j["guide"])]
        if usd is not None:
            args.append(f"--price-usd={usd:.2f}")
        else:  # stage one, before the dry run: the cap, the spend and the take count; the take is priced later
            args.append("--cap-and-spend-only")
        if j["route"] in LOG_ROUTE:
            args += ["--route", LOG_ROUTE[j["route"]]]
        if j["prompt"].is_file():
            args += ["--prompt", str(j["prompt"])]
        try:
            code, text = self._tool("takes.py", args)
        except subprocess.TimeoutExpired:
            return 1, ["the cap check did not finish"]
        return code, Cleaner(j["pdir"]).text(text)

    def _gate(self, project) -> Path:
        if in_panel():
            raise RunError(403, IN_PANEL)
        if self.runner_cmd is None:
            raise RunError(503, "no runner is set up on this desk")
        return self._pdir(project)

    # ------------------------------------------------------------------ prepare

    @staticmethod
    def _quote_key(pdir: Path, queued: bool) -> str:
        """Where a world's live quote is kept: what the queue checks never ends the one the director holds (no folder has a : in it)."""
        return f"{pdir.name}:queue" if queued else pdir.name

    def _prepare(self, project: str, job: str, mark=None, queued: bool = False) -> dict:
        pdir = self._gate(project)
        with self._op:
            with self._guard:
                self._quotes.pop(self._quote_key(pdir, queued), None)  # a new prepare ends the old quote, whatever it finds
            self._reconcile()
            self._refuse_if_busy(pdir, "paid", job)
        stuck = self._write_package(pdir, job)
        if stuck:
            return {"ok": False, "stage": "gate", "lines": stuck}
        j = self._job(pdir, job)
        self._no_unfinished(j)
        hashes, sent = self._hashes(j), self.shown_mark(j)
        if changed := self.not_as_shown(mark, sent):  # not what the page showed: nothing is uploaded
            return {"ok": False, "stage": "changed", "lines": changed}
        g = self._job_gate(pdir, j["dir"])  # before the dry run: a refused run uploads nothing
        if not g["gate"]["ok"]:
            return {"ok": False, "stage": "gate", "lines": [g["gate"]["line"]], "sends": g["sends"]}

        if missing := self._no_key(j):
            return {"ok": False, "stage": "dry", "lines": missing}

        code, check_lines = self._check(j)  # early: the take cap, spend already at the cap
        if code != 0:
            return {"ok": False, "stage": "cap", "lines": check_lines}

        cmd = [*self.runner_cmd, str(j["dir"])]
        ups = self._uploads(j)
        began = time.monotonic()
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=DRY_TIMEOUT_S, cwd=str(ROOT),
                               stdin=subprocess.DEVNULL, env=self._env(), creationflags=self._quiet())
            dry_text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
            dry_code = r.returncode
        except subprocess.TimeoutExpired:  # a dry run spends nothing; stopping it is safe
            return {"ok": False, "stage": "dry", "lines": [f"the runner's check did not finish in {DRY_TIMEOUT_S} s"]}
        if "Traceback (most recent call last)" in dry_text:
            log.error("dry run of %s/%s: %s", pdir.name, job, dry_text.strip()[-2000:])
        dry_lines = Cleaner(pdir).text(dry_text)
        if dry_code != 0:
            return {"ok": False, "stage": "dry", "lines": dry_lines}
        lint = "prompt lint FAILED" in dry_text  # said first beside Start; the press goes on past it (LINT_PRESS)
        said = [re.sub(r" \(line \d+\)$", "", x.strip()[len("[FAIL] "):]) for x in dry_lines if x.strip().startswith("[FAIL] ")]
        extra = [x for x in said if not any(x in n for n in g["notices"])] if lint else []
        notices = [*extra, *g["notices"]] or (["The prompt check found something to mend in this prompt."] if lint else [])
        run_times.add(pdir, "check", self.runner, secrets.token_hex(8), self._check_size(ups), time.monotonic() - began,
                      j["jb"]["id"])

        usd, source = None, None
        billed = [ln for ln in dry_text.splitlines() if ln.strip().startswith("Billed")]
        if billed:
            found = DOLLARS.findall(billed[-1])
            if found:
                usd, source = float(found[-1]), "runner"
        if usd is None:
            usd, source = takes.price_on_file(j["spec"])
        usd = takes.a_price(usd)
        if usd is None:
            return {"ok": False, "stage": "price", "lines": [*dry_lines[-5:], "no price for this video: not the "
                                                             "runner's, not the job file's, not the rates on file"]}
        code, check_lines = self._check(j, usd)  # the cap against the price the director will be asked to spend
        if code != 0:
            return {"ok": False, "stage": "cap", "lines": check_lines}

        first = not self._has_take(j)
        q = {"id": secrets.token_urlsafe(24), "project": pdir.name, "job": j["jb"]["id"], "usd": usd,
             "usd_source": source, "take": max(j["ledger_max"], j["file_max"]) + 1, "seconds": j["seconds"],
             "res": j["res"], "guide": j["guide"], "first_take": first, "hashes": hashes, "mark": sent,
             "ledger_max": j["ledger_max"], "file_max": j["file_max"], "lint": lint, "notices": notices,
             "expires": time.monotonic() + self.quote_ttl_s}
        with self._op:
            self._reconcile()
            self._refuse_if_busy(pdir, "paid", q["job"])  # a run began while this one was checking
            with self._guard:
                self._quotes[self._quote_key(pdir, queued)] = q  # one live quote per project, and one of the queue's
        pr = (g["sends"] or {}).get("prompt")
        return {"ok": True, "quote": {"id": q["id"], "job": q["job"], "usd": usd, "usd_source": source,
                                      "budget": fp.film_budget(j["L"], q["job"], usd),
                                      "time": self.time_said("paid", self._paid_size(j)),
                                      "take": q["take"], **self._asks(j),
                                      "expires_s": self.quote_ttl_s, "first_take": first,
                                      "check_lines": check_lines, "dry_lines": dry_lines, "route": j["route"],
                                      "prompt": {"v": pr["v"]} if pr else None,
                                      "files": len(ups), "bytes": sum(u["bytes"] or 0 for u in ups),
                                      "size": size_text(sum(u["bytes"] or 0 for u in ups)),
                                      "uploads": ups, "sends": g["sends"], "gate_line": g["gate"]["line"],
                                      "notices": notices, "lock_notices": self._lock_notices(j)}}

    # ------------------------------------------------------------------ start

    def _live_quote(self, key: str, quote) -> dict:
        """The project's live quote named by `quote` (not consumed), or RunError 410."""
        with self._guard:
            q = self._quotes.get(key)
            if (not isinstance(quote, str) or q is None
                    or not hmac.compare_digest(q["id"].encode(), quote.encode("utf-8", "replace"))):
                raise RunError(410, "that price is not a live quote: prepare the video again")
            if time.monotonic() >= q["expires"]:
                del self._quotes[key]
                raise RunError(410, "the quote expired: prepare the video again")
            return q

    @staticmethod
    def _changed_words(sends: dict | None) -> str:
        """What changed since the job's last take, for the take log, when the director typed nothing: the desk's own facts."""
        if not sends:
            return "not known"
        since = (sends.get("since") or {}).get("what") or ""
        said = [since.removesuffix(" was written")] if since.startswith("prompt ") else []
        said += [x for x in sends["notices"] if " since " in x]
        return re.sub(r"[\x00-\x1f\x7f]", " ", "; ".join(said))[:300] or "nothing: the same take again"

    def _start(self, project: str, quote, confirm_usd, label, changed, queued: bool = False) -> dict:
        pdir = self._gate(project)
        key, slot = pdir.name, self._quote_key(pdir, queued)
        q = self._live_quote(slot, quote)
        # the director's inputs first: a mistake here leaves the quote live
        c = cents(confirm_usd)
        if c is None or c != round(q["usd"] * 100):
            raise RunError(400, "the price shown is no longer the quote")
        label = label or "performance"  # what the take is for, and what changed, are asked of nobody
        if not isinstance(label, str) or label not in LABELS:
            raise RunError(400, f"a video is for one of: {', '.join(LABELS)}")
        if changed is not None and not isinstance(changed, str):
            raise RunError(400, "the change since the last version must be text")
        changed = (changed or "").strip()
        if q["first_take"] and changed:
            raise RunError(400, "this is the take's first version: there is no change since a last version")
        if len(changed) > 300:
            raise RunError(400, "what changed since the last version is 300 characters at most")
        if re.search(r"[\x00-\x1f\x7f]", changed):
            raise RunError(400, "the change since the last version holds a character that cannot be saved")

        with self._op:
            self._reconcile()
            self._refuse_if_busy(pdir, "paid", q["job"])
            with self._guard:
                if self._quotes.get(slot) is not q:
                    raise RunError(410, "that price is not a live quote: prepare the video again")
                del self._quotes[slot]  # single use: consumed here, before anything can spend
            with self._lock_for(key):
                j = self._job(pdir, q["job"])
                if (self._hashes(j) != q["hashes"] or self.shown_mark(j) != q["mark"]
                        or j["ledger_max"] != q["ledger_max"] or j["file_max"] != q["file_max"]
                        or j["seconds"] != q["seconds"] or j["res"] != q["res"] or j["guide"] != q["guide"]):
                    raise RunError(409, SINCE_CHECK, self.not_as_shown(q["mark"], self.shown_mark(j)))
                self._no_unfinished(j)
                g = self._job_gate(pdir, j["dir"])
                if (g["sends"] or {}).get("package_drift"):
                    raise RunError(409, SINCE_CHECK)
                if not g["gate"]["ok"]:
                    raise RunError(409, g["gate"]["line"])
                code, lines = self._check(j, q["usd"])
                if code != 0:
                    raise RunError(409, "the cap check refuses this video now", lines)
                changed = changed or ("" if q["first_take"] else self._changed_words(g["sends"]))
                m = {**self._new_marker(j, "paid", j["runner_max"] + 1, q["take"], q["usd"], label, changed), **self._from_queue(queued)}
                # the runner reads the files itself, a moment from now: it sends what is marked, at this price, or nothing
                run = self._launch(pdir, m, ["--go", "--confirmed=" + json.dumps({"usd": q["usd"], "mark": q["mark"]}),
                                             *([f"--lint-override={LINT_PRESS}"] if q["lint"] else [])])
        return {"ok": True, "run": self._locked_snapshot(run)}

    # ------------------------------------------------------------------ resume

    def _resume(self, project: str, job, request_id, take: int | None = None) -> dict:
        pdir = self._gate(project)
        key = pdir.name
        if not isinstance(request_id, str) or not REQUEST_RE.fullmatch(request_id):
            raise RunError(409, "that is not a request of this take" if take is None else "that is not a request id: copy it "
                           "from the provider's own page")
        with self._op:
            self._reconcile()
            self._refuse_if_busy(pdir, "resume", job)
            with self._lock_for(key):
                j = self._job_folder(pdir, job)  # the job itself may not run any more: the request is on its own record
                if take is not None:
                    return {"ok": True, "run": self._locked_snapshot(self._fetch_open(pdir, j, request_id, take))}
                hit = next((u for u in self._unfinished(pdir, j["L"])
                            if u["job"] == j["jb"]["id"] and u["request_id"] == request_id), None)
                if hit is None:
                    whose = next((r for jid, r in self._requests(pdir, j["L"], False)
                                  if (jid, r.id, r.state) == (j["jb"]["id"], request_id, store.WHOSE)), None)
                    raise RunError(409, whose.said if whose else "that is not an unfinished request of this take")
                if hit.get("original"):
                    raise RunError(409, f"this request was sent from the world {hit['original']}: fetch it there")
                if not hit["on_disk"]:
                    self._by_comfy(j["dir"], hit["take"])
                m = self._new_marker({**j, **self._sent_as(j["dir"], hit["take"])}, "resume", hit["take"], hit["take"],
                                     None, None, None)
                if not hit["on_disk"]:
                    run = self._launch(pdir, m, [f"--resume={request_id}"])
                    return {"ok": True, "run": self._locked_snapshot(run)}
                self._reserve(pdir, m)  # the file is here: register it, no runner and no charge
            run = self._run_from(pdir, m)
            run["lines"].append(f"desk: take_{m['file_n']}.mp4 is on disk; registering it (no runner, no charge)")
            self._keep(run)
            self._complete(run, 0)
        return {"ok": True, "run": self._locked_snapshot(run)}

    def _fetch_open(self, pdir: Path, j: dict, request_id: str, take: int) -> dict:
        """The runner fetches the request into the record of the take that asked for it, which closes it (_resume's locks)."""
        u = next((u for u in self._unanswered(pdir, j["L"]) if (u["job"], u["take"]) == (j["jb"]["id"], take)), None)
        if u is None:
            raise RunError(409, NOT_OPEN)
        if u["running"] or u["unread"]:
            raise RunError(409, u["said"])
        self._by_comfy(j["dir"], take)
        try:
            held = fp.request_held(j["dir"], request_id)
        except Unreadable as e:
            raise RunError(409, str(e))
        if held:
            raise RunError(409, held)
        m = self._new_marker({**j, **self._sent_as(j["dir"], take)}, "resume", take, take, None, None, None)
        return self._launch(pdir, m, [f"--resume={request_id}", f"--take={take}"])

    @staticmethod
    def _by_comfy(jdir: Path, n: int) -> None:
        """A request that went out through ComfyUI is not the runner's to fetch."""
        if said := store.one(jdir, n).comfy:
            raise RunError(409, said)

    # ------------------------------------------------------------------ the process

    def _sent_as(self, jdir: Path, n: int) -> dict:
        """{route, seconds, res, guide} of a request that is fetched, from its record; what it does not hold is only for
        a take log entry, which a fetch takes from the values its run kept."""
        r = store.one(jdir, n)
        inp = r.record["inputs"] if isinstance(r.record.get("inputs"), dict) else {}
        try:
            secs = finite_num(float(inp.get("duration")))  # fal is sent it as a string
        except (TypeError, ValueError):
            secs = None
        res = inp.get("resolution")
        return {"route": r.route,
                "seconds": secs if secs and secs > 0 else 1, "guide": 0,
                "res": res if isinstance(res, str) and NAME_RE.fullmatch(res) else "720p"}

    def _new_marker(self, j: dict, phase: str, file_n: int, take: int, usd, label, changed) -> dict:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        run_id = secrets.token_hex(8)
        stamp += "_" + run_id[:4]  # two runs of one take in the same second (a fetch right after a failed run) must not share a log
        return {"run_id": run_id, "project": j["pdir"].name, "job": j["jb"]["id"], "phase": phase,
                "take": take, "file_n": file_n, "usd": usd, "label": label, "changed": changed or None,
                "runner": self.runner, "route": j["route"], "seconds": j["seconds"], "res": j["res"],
                "guide": j["guide"], "before": j["ledger_ns"], "pid": None, "created": None,
                "log": f"{j['jb']['id']}_take{take}_{stamp}.log", "started": utc()}

    @staticmethod
    def _from_queue(queued: bool) -> dict:
        """What a marker keeps of a run the queue started: whoever registers its take says so in the ledger."""
        return {"queued": True} if queued else {}

    def _reserve(self, pdir: Path, m: dict) -> None:
        """The marker, created exclusively before anything runs: m["_path"] says where. What stands in its way after it (a second desk
        starting at the same moment) withdraws it: both may refuse, neither spends twice."""
        runs_dir = pdir / "takes" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        if not files_.inside(pdir, runs_dir):
            raise RunError(409, "the project's takes/runs folder is outside the project")
        path = marker_path(pdir)
        with self._guard:
            self._watching.add(m["run_id"])
        try:
            write_marker(path, m, exclusive=True)
        except FileExistsError:  # another take of this project is going
            path = marker_beside(pdir, m["run_id"])
            write_marker(path, m, exclusive=True)
        m["_path"] = path
        self._not_while_archiving(pdir, m, path)
        if found := self._in_the_way(pdir, m["phase"], m.get("job"), m["run_id"]):
            remove_marker(path)
            with self._guard:
                self._watching.discard(m["run_id"])
            raise RunError(409, "a run is going for this project" if found[0] == pdir else "a run is going on another project")

    def _launch(self, pdir: Path, m: dict, extra: list[str]) -> dict:
        """Exactly one runner process. Called under self._op and the project lock."""
        self._reserve(pdir, m)
        log_file = pdir / "takes" / "runs" / m["log"]
        cmd = [*self.runner_cmd, str(pdir / "jobs" / m["job"]), *extra]
        try:
            with open(log_file, "xb") as fh:
                proc = self._popen(cmd, fh, self._env(m))
        except BaseException:
            remove_marker(m["_path"])  # nothing started: no process, no spend
            with self._guard:
                self._watching.discard(m["run_id"])
            raise
        m["pid"], m["created"] = proc.pid, proc_created(proc.pid)
        run = self._run_from(pdir, m, proc)
        run["_pid_pending"] = not self._write_pid(run)  # else the reader keeps trying for the life of the run
        self._keep(run)
        log.info("runner started: %s %s take %s (%s), log %s", pdir.name, m["job"], m["take"], m["phase"], m["log"])
        self._tell(self.on_start, run)
        self._watch(run)
        return run

    def _write_pid(self, run: dict, tries: int = 5) -> bool:
        """Record the runner's pid in the marker. Until it is there, other desks keep the run busy from its log file."""
        for attempt in range(tries):
            try:
                write_marker(run["_marker"], run["_m"], exclusive=False)
                return True
            except OSError:
                log.exception("the run marker could not record pid %s (try %s)", run["_m"].get("pid"), attempt + 1)
                time.sleep(0.2)
        return False

    def _popen(self, cmd: list[str], fh, env: dict) -> subprocess.Popen:
        common = dict(cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                      close_fds=True)
        if os.name != "nt":
            return subprocess.Popen(cmd, **common, start_new_session=True)
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        # Break away from a job object the desk may sit in, so closing the desk cannot end the runner. A job that
        # forbids breakaway refuses CreateProcess (no process exists); then start it plainly.
        try:
            return subprocess.Popen(cmd, **common, creationflags=flags | 0x01000000)
        except PermissionError:
            pass
        except OSError as e:
            if getattr(e, "winerror", None) != 5:
                raise
        return subprocess.Popen(cmd, **common, creationflags=flags)

    def _run_from(self, pdir: Path, m: dict, proc: subprocess.Popen | None = None) -> dict:
        return {"id": m["run_id"], "project": pdir.name, "job": m["job"], "phase": m["phase"], "state": "running",
                "started": m.get("started") or utc(), "ended": None, "exit": None, "take": m.get("take"),
                "usd": finite_num(m.get("usd")), "lines": [], "resume_id": None, "logged": False, "log_refused": None,
                "_proc": proc, "_m": m, "_pdir": pdir, "_log": pdir / "takes" / "runs" / m["log"], "_marker": m.get("_path") or marker_path(pdir)}

    def _keep(self, run: dict) -> None:
        """What status() tells of: the last run of each take, and of the project."""
        with self._guard:
            self._runs[run["project"]] = run
            self._job_runs[run["project"], run["job"]] = run

    def _watch(self, run: dict) -> None:
        """A reader thread for the run. If none can start, the run is left to reconciling: the marker keeps the desk
        busy only while the process lives, and the next look after it ends finishes the take."""
        try:
            t = Thread(target=self._follow, args=(run,), name=f"run-{run['job']}", daemon=True)
            t.start()
            self._threads.append(t)
        except Exception:
            log.exception("reader thread for %s could not start", run["job"])
            with self._guard:
                self._watching.discard(run["id"])

    def _ended(self, run: dict) -> tuple[bool, int | None]:
        proc = run["_proc"]
        if proc is not None:
            code = proc.poll()
            ended = code is not None
        else:
            code, ended = None, not proc_alive(run["_m"].get("pid"), run["_m"].get("created"))
        if ended:
            run.setdefault("_ended_at", time.time())
        return ended, code

    def _follow(self, run: dict) -> None:
        cleaner = Cleaner(run["_pdir"])
        buf, ended, code = b"", False, None
        try:
            try:
                fh = open(run["_log"], "rb")
            except OSError:
                fh = None
            while True:
                if run.get("_pid_pending") and self._write_pid(run, tries=1):
                    run["_pid_pending"] = False
                chunk = fh.read(1 << 16) if fh else b""
                if chunk:
                    buf += chunk
                    *done, buf = buf.split(b"\n")
                    self._add(run, cleaner, [d.decode("utf-8", "replace") for d in done])
                    if any(NUMBER.match(d) for d in done) and self._follow_number(run):
                        self._mark_number(run)
                    continue
                if ended:
                    break
                if self._stop.is_set():
                    with self._guard:
                        self._watching.discard(run["id"])  # the desk is closing; the runner goes on
                    return
                ended, code = self._ended(run)
                if not ended:
                    time.sleep(0.2)
            if buf:
                self._add(run, cleaner, [buf.decode("utf-8", "replace")])
            if fh:
                fh.close()
        except Exception:
            log.exception("following %s failed", run["_log"].name)
            while not ended and not self._stop.is_set():
                ended, code = self._ended(run)
                time.sleep(0.5)
            if not ended:
                with self._guard:
                    self._watching.discard(run["id"])
                return
        self._complete(run, code)

    @staticmethod
    def _follow_number(run: dict) -> bool:
        """The run's record can be under another number than the one it was started for, and its video with it: the run's own log
        says so, and from here on the desk goes by it. Whether it changed."""
        m, pdir = run["_m"], run["_pdir"]
        try:
            said = [int(x[1] or x[2]) for x in NUMBER.finditer(run["_log"].read_bytes())]
        except OSError:
            return False
        if not said or said[-1] == m.get("file_n") or store.one(pdir / "jobs" / m["job"], said[-1]).state == store.NOTHING:
            return False
        m["file_n"] = said[-1]
        return True

    def _mark_number(self, run: dict) -> None:
        """For everyone who asks the marker which take is being made."""
        path = run["_marker"]
        try:
            now = read_marker(path)
            if usable(now) and now["run_id"] == run["id"]:
                write_marker(path, run["_m"], exclusive=False)
        except OSError:
            log.exception("the run marker of %s could not record take %s", run["project"], run["_m"]["file_n"])

    def _add(self, run: dict, cleaner: Cleaner | None, lines: list[str]) -> None:
        out: list[str] = []
        for ln in lines:
            out.extend(cleaner.feed(ln) if cleaner else [ln[:MAX_LINE]])
        if out:
            with self._guard:
                run["lines"].extend(out)
                del run["lines"][:-MAX_LINES]

    # ------------------------------------------------------------------ reconciling

    def _reconcile(self) -> None:
        """Every project's marker: adopt a live runner this manager is not reading, finish a dead one now."""
        with self._op:
            for pdir in self._projects():
                for path in marker_paths(pdir):
                    try:  # one marker never breaks another
                        self._reconcile_one(pdir, path)
                    except Exception:
                        log.exception("the run marker %s of %s could not be reconciled", path.name, pdir.name)
                for kind in ("review", "voice"):
                    try:
                        self._reconcile_slot(pdir, kind)
                    except Exception:
                        log.exception("the %s marker of %s could not be reconciled", kind, pdir.name)

    def _reconcile_one(self, pdir: Path, path: Path) -> None:
        m = read_marker(path)
        if m is None or m.get("_unreadable"):
            return  # none, or there but unreadable for now: a run is going for as long as it cannot be read
        if m.get("_bad") or m.get("phase") in ("review", "voice"):
            raw = m.get("_raw") or m
            pid, created = raw.get("pid"), raw.get("created")
            if _int(pid, 1) and (os.name != "nt" or _int(created)) and proc_alive(pid, created):
                return  # a live process is tied to it: still going
            self._clear(pdir, path, f"desk: the run marker could not be used ({m.get('_bad') or 'it is not a render marker'}); "
                                    f"it was removed")
            return
        with self._guard:
            if m["run_id"] in self._watching:
                return
        if m["phase"] in ("local", "still"):
            self._reconcile_tool(pdir, m, path, LOCAL_MAX_S)
            return
        if m["pid"] is None:
            lf = pdir / "takes" / "runs" / m["log"]
            if lf.exists():  # a start reached Popen: its runner may be going, pid or not
                if time.time() - lf.stat().st_mtime < RUNNER_MAX_S:
                    return
                self._finish_dead(pdir, m)
            elif m["_age"] >= RESERVE_STALE_S:  # no log file: nothing was started
                self._clear(pdir, path, "desk: a start that never began was cleared")
            return  # else: another desk is starting this run now
        if proc_alive(m["pid"], m.get("created")):
            self._adopt(pdir, m)
        else:
            self._finish_dead(pdir, m)

    def _clear(self, pdir: Path, path: Path, line: str) -> None:
        """Remove a marker no run can be tied to, and say so on the project's run."""
        lock = fp.FileLock(path.with_name(FINISH_LOCK))
        if not lock.acquire(0):
            return
        try:
            log.error("%s: %s", pdir.name, line)
            remove_marker(path)
        finally:
            lock.release()
        with self._guard:
            run = self._runs.get(pdir.name)
            if run is None:
                run = {"id": secrets.token_hex(8), "project": pdir.name, "job": None, "phase": "paid",
                       "state": "failed", "started": None, "ended": utc(), "exit": None, "take": None, "usd": None,
                       "lines": [], "resume_id": None, "logged": False, "log_refused": None}
                self._runs[pdir.name] = run
            run["lines"].append(line)

    def _adopt(self, pdir: Path, m: dict) -> None:
        run = self._run_from(pdir, m)
        self._keep(run)
        with self._guard:
            self._watching.add(m["run_id"])
        log.info("adopted the run of %s %s (pid %s)", pdir.name, m["job"], m["pid"])
        self._watch(run)

    def _finish_dead(self, pdir: Path, m: dict) -> None:
        lock = fp.FileLock(m["_path"].with_name(FINISH_LOCK))
        if not lock.acquire(0):
            return  # another desk is finishing it right now
        try:
            now = read_marker(m["_path"])
            if not usable(now) or now["run_id"] != m["run_id"]:
                return
            run = self._run_from(pdir, m)
            try:
                text = run["_log"].read_bytes().decode("utf-8", "replace")
            except OSError:
                text = ""
            self._add(run, None, Cleaner(pdir).text(text))
            self._keep(run)
            log.info("finishing the run of %s %s from the files on disk", pdir.name, m["job"])
            self._finish_locked(run, None)
        finally:
            lock.release()

    def _complete(self, run: dict, code: int | None) -> None:
        """After the process: the finish step, once across every desk (the finish lock and the marker decide who)."""
        pdir = run["_pdir"]
        lock = fp.FileLock(run["_marker"].with_name(FINISH_LOCK), busy="the run is being finished elsewhere")
        try:
            if not lock.acquire(120):
                log.error("the finish lock of %s stayed held; leaving the run to reconciling", pdir.name)
                return
            try:
                now = read_marker(run["_marker"])
                if now and now.get("_unreadable"):  # cannot tell who finishes it yet: leave it to reconciling
                    log.error("the run marker of %s cannot be read; finishing later", pdir.name)
                    return
                if usable(now) and now["run_id"] == run["id"]:
                    self._finish_locked(run, code)
                else:  # finished by another desk (its finish ended before this lock was ours): read its outcome
                    take, notes = self._take_of(run), []
                    logged = take is not None and self._in_take_log(pdir, run["job"], take.get("n"), notes)
                    self._settle(run, code, take, notes, logged)
            finally:
                lock.release()
        except Exception:
            log.exception("after the run of %s", run["job"])
            self._add(run, None, ["desk: the ledger check after the run failed; see the desk's log"])
            with self._guard:
                if run["state"] == "running":
                    run["state"], run["ended"] = "failed", utc()
        finally:
            with self._guard:
                self._watching.discard(run["id"])

    def _take_of(self, run: dict) -> dict | None:
        self._follow_number(run)
        m, pdir = run["_m"], run["_pdir"]
        jdir = pdir / "jobs" / m["job"]
        return self._new_take(pdir, m["job"], set(m.get("before") or []), jdir / f"take_{m['file_n']}.mp4",
                              self._request(jdir, m["file_n"])[1])

    @staticmethod
    def _in_take_log(pdir: Path, jid: str, n, notes: list) -> bool:
        """Whether the take log holds the entry of take `n` on `jid`: what the desk that finished the run recorded."""
        try:
            entries = takes.logged(takes.merged(takes.read_log(pdir)))
        except takes.UserError:
            log.exception("the take log of %s could not be read", pdir.name)
            notes.append(f"desk: the take log could not be read; whether version {n} was logged is not known")
            return False
        return any(e.get("take") == n for e in takes.job_entries(entries, jid))

    @staticmethod
    def _request(jdir: Path, n: int) -> tuple[store.PaidRequest, str | None]:
        """(take n's request, its id when it can go on a command line)."""
        r = store.one(jdir, n)
        return r, r.id if r.id and REQUEST_RE.fullmatch(r.id) else None

    def _finish_locked(self, run: dict, code: int | None) -> None:
        """Ledger check and registration, the take-log entry of a paid run, then the marker goes, last. Runs once per
        run, with the finish lock held. `code` None: the exit code is unknown (a run another desk started)."""
        self._follow_number(run)
        m, pdir = run["_m"], run["_pdir"]
        jid, n = m["job"], m["file_n"]
        jdir = pdir / "jobs" / jid
        mp4 = jdir / f"take_{n}.mp4"
        r, pid = self._request(jdir, n)
        notes: list[str] = []
        log_refused = None
        logged = False
        with self._lock_for(pdir.name):
            take = self._new_take(pdir, jid, set(m.get("before") or []), mp4, pid)
            if take is None and mp4.is_file():  # a paid result the ledger does not hold
                args = ["take", str(pdir), jid, "add", str(mp4)]
                if r.usd is not None:
                    args.append(f"--usd={r.usd:g}")
                if pid:
                    args.append(f"--request-id={pid}")
                c, text = self._tool("fp.py", args, **({"m": m} if m.get("queued") else {}))
                said = Cleaner(pdir).text(text)
                take = self._new_take(pdir, jid, set(m.get("before") or []), mp4, pid)
                if c == 0:
                    notes.append(f"desk: take_{n}.mp4 was not in the ledger; the desk registered it: "
                                 + (said[-1] if said else ""))
                elif take is not None or (pid and any(f"request {pid} is already {x}" in text for x in ("version", "take"))):
                    notes.append(f"desk: take_{n}.mp4 was registered meanwhile; nothing added")  # not twice
                    take = take or self._take_by_request(pdir, jid, pid)
                else:
                    notes.append(f"desk: take_{n}.mp4 is not in the ledger and could not be registered: "
                                 + (said[-1] if said else TOOL_FAILED))
            arrived = take is not None and mp4.is_file()
            if arrived and code in (0, None) and m["phase"] == "paid":
                logged, log_refused = self._log_take(pdir, jid, take, m, notes)
            elif arrived and code in (0, None):  # fetched or registered later: the values its paid run kept
                was = m.get("take") or n  # kept under the number it was fetched for, which can have moved since
                kept = read_kept(pdir, jid, was, pid)
                if kept is None:
                    notes.append(NOT_KEPT)
                else:
                    logged, log_refused = self._log_take(pdir, jid, take, kept, notes)
                kp = kept_path(pdir, jid, was)
                if kp.exists():
                    remove_marker(kp)  # used once, or not to be trusted: either way it goes
            elif not arrived and m["phase"] == "paid" and (pid or mp4.is_file() or r.open):
                try:  # a request is, or may be, out there: keep what the director typed until the take is fetched
                    write_kept(pdir, m, pid)
                except OSError:
                    log.exception("the take values of %s %s take %s could not be kept", pdir.name, jid, n)
        if not arrived and code in (0, None):
            notes.append(NO_TAKE)
        self._settle(run, code, take if arrived else None, notes, logged, log_refused, free=run["_marker"])

    def _log_take(self, pdir: Path, jid: str, take: dict, v: dict, notes: list) -> tuple[bool, str | None]:
        """One take-log entry from the director's values `v` (a marker or a kept record) at the ledger's price."""
        route = LOG_ROUTE.get(v.get("route"))
        if route is None:
            notes.append(f"desk: no take log entry: the take log has no rates for {v.get('route')}")
            return False, None
        args = ["log", str(pdir), "add", "--job", jid, "--label", v.get("label") or "test",
                "--take", str(take["n"]), "--seconds", gnum(float(v["seconds"])), "--res", str(v["res"]),
                "--guide", gnum(float(v["guide"])), "--route", route]
        if v.get("changed"):
            args.append(f"--changed={v['changed']}")
        usd = finite_num(take.get("usd"))
        if usd is not None and usd >= 0:
            args.append(f"--usd={usd:g}")
        c, text = self._tool("takes.py", args)
        if c == 0:
            return True, None
        said = Cleaner(pdir).text(text)
        refused_line = (said[-1] if said else TOOL_FAILED).removeprefix("error: ")
        notes.append("desk: the take log entry was refused: " + refused_line)
        return False, refused_line

    def _settle(self, run: dict, code, take, notes, logged=False, log_refused=None, free: Path | None = None) -> None:
        m, pdir = run["_m"], run["_pdir"]
        jdir = pdir / "jobs" / m["job"]
        arrived = take is not None and (jdir / f"take_{m['file_n']}.mp4").is_file()
        resume_id, unanswered = None, False
        if not arrived:
            _, pid = self._request(jdir, m["file_n"])
            try:
                if pid and any(u["request_id"] == pid and not u["on_disk"]
                               for u in self._unfinished(pdir, include_live=True)):
                    resume_id = pid
                unanswered = any((u["job"], u["take"]) == (m["job"], m["file_n"])
                                 for u in self._unanswered(pdir, include_live=True))
            except Exception:
                log.exception("unfinished requests of %s", pdir.name)
        self._add(run, None, notes)
        self._end(run, {"exit": code, "ended": run["ended"] or utc(),
                        "state": "done" if arrived and code in (0, None) else "failed",
                        "take": take.get("n") if arrived else None, "usd": finite_num(take.get("usd")) if arrived else None,
                        "logged": logged, "log_refused": log_refused, "resume_id": resume_id, "unanswered": unanswered}, free)

    def _end(self, run: dict, ended: dict, free: Path | None, took: list[float] | None = None) -> None:
        """A run is over: its time is kept, the queue is told and its place (the marker `free`) goes, and only then does it
        read as ended. Until the marker goes every desk sees the run as going; a press on an ended run finds the place free."""
        over = {**run, **ended}
        self._keep_time(over) if took is None else self._keep_each(over, took)
        self._tell(self.on_end, over)
        if free:
            remove_marker(free)
        with self._guard:
            run.update(ended)
        self._tell(self.on_free, over)

    def _take_by_request(self, pdir: Path, jid: str, pid: str | None) -> dict | None:
        if not pid:
            return None
        jb = cut.job_of(self._ledger(pdir).data, jid)[1]
        return cut.take_of_request(jb, pid) if jb else None

    def _new_take(self, pdir: Path, jid: str, before: set, mp4: Path, pid: str | None) -> dict | None:
        L = self._ledger(pdir)
        jb = cut.job_of(L.data, jid)[1]
        if jb is None:
            return None
        new = [t for t in jb["takes"] if isinstance(t.get("n"), int) and t["n"] not in before]
        target = os.path.normcase(str(mp4.resolve()))
        for t in new:
            if (pid and t.get("request_id") == pid) or (
                    isinstance(t.get("path"), str)
                    and os.path.normcase(str(fp.abs_path(L, t["path"]).resolve())) == target):
                return t
        return None
