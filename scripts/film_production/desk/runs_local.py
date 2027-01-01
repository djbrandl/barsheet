"""What is made on this PC: a local H3 render, wanted pictures, a run made by hand in ComfyUI, the director's own video."""
from __future__ import annotations

import hmac
import json
import re
import secrets
import subprocess
import tempfile
import time
from pathlib import Path

import fp  # read only, and its FileLock; it puts scripts/ on the path
import targets  # read only: a target's kind, paid or local
import comfy_canvas  # reads ComfyUI, sends it nothing
import run_times
from film_production.core import cut, requests_store as store, stills
from runs_base import (
    CANVAS_MARK, Cleaner, DRY_TIMEOUT_S, NAME_RE, NOTICES_MARK, NOT_OPEN, ROOT, RunError, TOOL_FAILED, _int, digest, in_panel, job_folder, log,
    remove_marker, sentence, sha1, usable, usage_error, writes_fields)

LOCAL_QUOTE_S = 600  # contract 9.5: a local render's quote lives 10 minutes
LOCAL_IN_PANEL = "a local render cannot be started from a conversation: the director starts it on the desk"
# The local still (still_run.py: one wanted picture on ComfyUI): the render slot, as the local H3 render.
STILL_IN_PANEL = "a picture cannot be made from a conversation: the director starts it on the desk"
ALL = "all"  # in place of a library entry: every picture that is wanted
ROUGH = "rough"  # the same: a rough still of every shot of a film that has no picture (rough_stills.py)
LISTS = (ALL, ROUGH)
ONE_PRESS_S = 300  # what is known to take longer, all its pictures together, is quoted first (one_press)


def one_press(shown: bool, warns: list, took: float | None) -> bool:
    """Whether the press that asks for a picture on this PC also starts it, with no quote first: what it would make is what
    the page showed (pictures.mark), nothing stands against it (ComfyUI answers, its queue is empty, its canvas loses nothing) and
    no run on record says it takes longer than ONE_PRESS_S (took: seconds of the longest one like it, times how many are
    made; None: none yet)."""
    return shown and not warns and (took is None or took <= ONE_PRESS_S)


def stop_path(pdir: Path, m: dict) -> Path:
    """The file whose appearance stops a still or a local render: beside its log, named as it."""
    return pdir / "takes" / "runs" / f"{m['log'].removesuffix('.log')}.stop"


def part_size(pixels: str, frames, steps) -> str:
    """One part of a chained take in words, the size its time is kept under."""
    return f"one part of a chain, {pixels}, {frames} frames, {steps} steps"


class Local:
    def _gate_tool(self, project, refusal: str) -> Path:
        if in_panel():
            raise RunError(403, refusal)
        return self._pdir(project)

    def _dry(self, script: str, args: list[str]) -> tuple[int, str]:
        """A tool's dry run (sends nothing, writes nothing): its exit code and its whole output."""
        cmd = [self.python, str(self.tools_dir / script), *args]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=DRY_TIMEOUT_S, cwd=str(ROOT),
                               stdin=subprocess.DEVNULL, env=self._env(), creationflags=self._quiet())
        except subprocess.TimeoutExpired:
            raise RunError(409, f"the dry run did not finish in {DRY_TIMEOUT_S} s")
        text = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
        if usage_error(r.returncode, text):
            log.error("%s refused the desk's arguments %s: %s", script, args, text.strip()[-2000:])
            raise RunError(500, TOOL_FAILED)
        if r.returncode != 0 or "Traceback (most recent call last)" in text:
            log.info("%s dry run exited %s: %s", script, r.returncode, text.strip()[-2000:])
        return r.returncode, text

    @staticmethod
    def _refusal(clean: list[str]) -> str:
        said = next((x.strip() for x in reversed(clean) if x.strip()), "")
        return said.removeprefix("error: ") or TOOL_FAILED

    def _tool_quote(self, store: dict, key: str, quote, message: str) -> dict:
        """The project's live quote in `store` named by `quote` (not consumed), or RunError 410."""
        with self._guard:
            q = store.get(key)
            if (not isinstance(quote, str) or q is None
                    or not hmac.compare_digest(q["id"].encode(), quote.encode("utf-8", "replace"))):
                raise RunError(410, message)
            if time.monotonic() >= q["expires"]:
                del store[key]
                raise RunError(410, message)
            return q

    def _use_quote(self, store: dict, key: str, q: dict, message: str) -> None:
        with self._guard:
            if store.get(key) is not q:
                raise RunError(410, message)
            del store[key]

    def _local_args(self) -> list[str]:
        return [f"{flag}={v}" for flag, v in (("--h3-render", self.h3_render), ("--comfy", self.comfy)) if v]

    def _local_dir(self, pdir: Path, job, L: fp.Ledger | None = None) -> Path:
        if not isinstance(job, str) or not NAME_RE.fullmatch(job):
            raise RunError(409, "that is not a take of this project")
        L = L or self._ledger(pdir)
        jb = next((j for s in L.data.get("scenes", []) for j in s.get("jobs", []) if j.get("id") == job), None)
        if jb is None:
            raise RunError(409, f"there is no take {job} in this project")
        if jb.get("archived"):
            raise RunError(409, fp.ARCHIVED)
        if outside := fp.outside_prompt(L, jb):
            raise RunError(409, outside)
        return job_folder(pdir, L, jb)

    @staticmethod
    def _package_facts(jdir: Path) -> dict:
        try:
            pkg = json.loads((jdir / "package.json").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pkg = None
        pkg = pkg if isinstance(pkg, dict) else {}
        h3 = pkg.get("h3") if isinstance(pkg.get("h3"), dict) else {}
        cont = pkg.get("continuity") if isinstance(pkg.get("continuity"), dict) else {}
        chain = cont.get("mode") == "chain"
        text = lambda x: x if isinstance(x, str) else None  # noqa: E731
        return {"target": text(pkg.get("target")), "grade": text(pkg.get("grade")),
                "mode": "chain" if chain else text(h3.get("mode")), "chain": chain,
                "pixels": f"{h3.get('width')}x{h3.get('height')}", "frames": h3.get("frames"), "steps": h3.get("steps"),
                "size": ", ".join(str(x) for x in (
                    f"{h3['duration_s']} s" if h3.get("duration_s") else None, "chain" if chain else h3.get("mode"),
                    f"{h3['width']}x{h3['height']}" if h3.get("width") and h3.get("height") else None,
                    f"{h3['frames']} frames a segment" if chain and h3.get("frames") else None,
                    f"{len(cont['segments'])} segments" if chain and isinstance(cont.get("segments"), list) else None,
                    f"{h3['steps']} steps" if h3.get("steps") else None) if x) or "a render"}

    @staticmethod
    def _package_settings(jdir: Path) -> str:
        """A hash of what package.json sets beside its files and the words that change with every compile."""
        try:
            pkg = json.loads((jdir / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "none"
        return digest({k: pkg.get(k) for k in ("target", "duration_s", "h3", "continuity")}) if isinstance(pkg, dict) else "none"

    def _local_mark(self, pdir: Path, jdir: Path, sends: dict | None) -> dict:
        """Everything a render of the job is made from, as shown_mark has it of a paid take."""
        s = sends or {"prompt": None, "files": []}
        pr = s["prompt"] or {}
        called = fp.named_in(pdir, fp.files_.named(pdir, pr["path"]).file) if pr.get("path") and pr.get("exists") else {}
        return {"the prompt": str(pr.get("sha1_now")), **({"the names and lines in the prompt": digest(called)} if called else {}),
                "the render's settings": self._package_settings(jdir),
                **{f"{x['role']} {i}, {x['path']}": str(x["sha1_now"]) for i, x in enumerate(s["files"], 1)}}

    def part_view(self, L: fp.Ledger, sc: dict, jb: dict) -> dict:
        """What can be made again of a chained take: {time, parts: [{k, from: the version whose other parts are kept, or null, why_not}]}. The kept
        files are only looked for here; the press reads them."""
        s, rows = targets.settings_now(L, jb), []
        for k in range(1, len((jb.get("h3") or {}).get("segments") or []) + 1):
            try:
                rows.append({"k": k, "from": fp.part_again(L, sc, jb, k, whole=False)["n"], "why_not": None})
            except fp.UserError as e:
                rows.append({"k": k, "from": None, "why_not": f"{str(e)[:1].upper()}{str(e)[1:]}."})
        return {"time": self._part_time(part_size(s["h3_size"], s["frames_per_segment"], s["steps"])), "parts": rows}

    def _part_time(self, size: str) -> str:
        """What one part took before: a whole take's time says nothing about it."""
        return run_times.said([r for r in self.times() if r["size"] == size], "local", self.local_kind(), size)

    def _local_prepare(self, project: str, job, mark, part=None, seed=None, queued: bool = False) -> dict:
        if part is not None and (not _int(part) or part < 1) or seed is not None and (part is None or not _int(seed) or not 0 <= seed < 2 ** 48):
            raise RunError(400, "that is not a part of the take, or not a seed")
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        with self._op:
            with self._guard:
                self._local_quotes.pop(self._quote_key(pdir, queued), None)  # a new prepare ends the old quote
            self._reconcile()
            self._refuse_if_busy(pdir, "local", job)
        jdir = self._local_dir(pdir, job)
        stuck = self._write_package(pdir, job)
        if stuck:
            raise RunError(409, stuck[0], stuck)
        g = self._job_gate(pdir, jdir)  # h3_run's own gate reads the same: fp.run_gate(job_dir)
        if not g["gate"]["ok"]:
            raise RunError(409, g["gate"]["line"])
        rev, pkg_sha = sha1(pdir / fp.LEDGER), sha1(jdir / "package.json")
        facts, again = self._package_facts(jdir), []
        if part is not None:
            facts["size"] = part_size(facts["pixels"], facts["frames"], facts["steps"])
            again = [f"--part={part}", f"--from={self._part_from(pdir, job, part)}"]
        code, text = self._dry("h3_run.py", [str(jdir), *self._local_args(), *again])
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.strip().startswith("blocked: ")]
        if problems:
            raise RunError(409, f"{len(problems)} problem(s) block this render", problems)
        canvas = comfy_canvas.read(comfy_canvas.address(self))
        out = {"job": job, "target": facts["target"], "grade": facts["grade"], "mode": facts["mode"], "lines": clean,
               "problems": canvas["lines"], **writes_fields(pdir, text, "version"), "sends": g["sends"], "gate_line": g["gate"]["line"],
               "notices": g["notices"], "time": self._part_time(facts["size"]) if again else self.time_said("local", facts["size"], self.local_kind())}
        sent = {**self._local_mark(pdir, jdir, g["sends"]), CANVAS_MARK: digest([canvas["id"], canvas["holds"], canvas["lines"]]),
                NOTICES_MARK: digest(g["notices"])}
        changed = self.not_as_shown(mark, sent)
        changed = [x for x in changed if not x.startswith(NOTICES_MARK)] or changed  # said only when nothing else says it
        out |= {"mark": sent, "changed": changed}
        q = {"id": secrets.token_urlsafe(24), "job": job, "dir": jdir, "rev": rev, "pkg": pkg_sha,
             "size": facts["size"], "canvas": canvas["id"], "unread": canvas["holds"] is None, "again": again, "part": part, "seed": seed,
             "expires": time.monotonic() + LOCAL_QUOTE_S}
        with self._op:
            self._reconcile()
            self._refuse_if_busy(pdir, "local", job)  # a render began while this one was checking
            with self._guard:
                self._local_quotes[self._quote_key(pdir, queued)] = q
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, **out}

    def _local_start(self, project: str, quote, confirm, queued: bool = False) -> dict:
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        key, slot, gone = pdir.name, self._quote_key(pdir, queued), "that is not a live render quote: prepare the render again"
        canvas = comfy_canvas.read(comfy_canvas.address(self))  # asked again: a quote holds for ten minutes
        with self._op:
            q = self._tool_quote(self._local_quotes, slot, quote, gone)
            if not isinstance(confirm, str) or confirm != q["job"]:
                raise RunError(400, f"confirm with the take id, {q['job']}")
            if sha1(pdir / fp.LEDGER) != q["rev"] or sha1(q["dir"] / "package.json") != q["pkg"]:
                with self._guard:
                    self._local_quotes.pop(slot, None)
                raise RunError(409, "the ledger or the package changed since the dry run: prepare the render again")
            lost = comfy_canvas.lost(canvas, q["canvas"], q["unread"], "render")
            if q["again"] and not canvas["reachable"]:  # the run would refuse too, but after the seed was changed
                lost = "ComfyUI does not answer. Start it, then make the part."
            if lost:
                with self._guard:
                    self._local_quotes.pop(slot, None)
                raise RunError(409, lost)
            g = self._job_gate(pdir, q["dir"])
            if not g["gate"]["ok"]:
                raise RunError(409, g["gate"]["line"])
            self._reconcile()
            self._refuse_if_busy(pdir, "local", q["job"])
            self._use_quote(self._local_quotes, slot, q, gone)
            with self._lock_for(key):
                m = {**self._tool_marker(pdir, "local", job=q["job"], size=q["size"]), **self._from_queue(queued)}
                self._reserve(pdir, m)  # the render slot, shared with the paid take
                change = self._new_seed(pdir, m, q) if q["again"] else None
                run = self._launch_tool(pdir, m, "h3_run.py", [
                    str(q["dir"]), *self._local_args(), *q["again"], f"--stop-file={stop_path(pdir, m)}", "--go"])
        return {"ok": True, "run": self._locked_snapshot(run), **({"change": change} if change else {})}

    def _part_from(self, pdir: Path, job: str, part: int) -> int:
        """The version whose other parts are kept, its files read; RunError: none, and why."""
        L = self._ledger(pdir)
        sc, jb = cut.job_of(L.data, job)
        try:
            return fp.part_again(L, sc, jb, part)["n"]
        except fp.UserError as e:
            raise RunError(409, f"{str(e)[:1].upper()}{str(e)[1:]}.")

    def _new_seed(self, pdir: Path, m: dict, q: dict) -> dict | None:
        """Part q["part"] gets its new seed, one change of the ledger, and the package is written with it: {"n": the change}. The run's place is
        taken already, so a second press changes nothing; it is given back when this fails."""
        try:
            L = self._ledger(pdir)
            sc, _ = cut.job_of(L.data, q["job"])
            before = fp.history(L.data)[0]["n"]
            code, text = self._tool("fp.py", ["job", str(pdir), sc["id"], "segment", q["job"], "again", str(q["part"]), q["again"][1],
                                              *([f"--seed={q['seed']}"] if q["seed"] is not None else [])])
            if code != 0:
                raise RunError(409, self._refusal(Cleaner(pdir).text(text)))
            n = fp.history(self._ledger(pdir).data)[0]["n"]
            if stuck := self._write_package(pdir, q["job"]):
                raise RunError(409, stuck[0], stuck)
            return {"n": n} if n != before else None  # the seed was a new one already
        except BaseException:
            remove_marker(m["_path"])
            with self._guard:
                self._watching.discard(m["run_id"])
            raise

    def _still_prepare(self, project: str, entry, mark, many=None, like=None, film=None) -> dict:
        """mark: what the page showed (pictures.mark). One press is enough only for that; anything else is shown first. entry ALL: every
        picture that is wanted (of `film`), as one run; ROUGH: a rough still of every shot of `film` without a picture."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        if entry in LISTS and (film or entry == ALL) and many is None and like is None and (film is None or isinstance(film, str) and re.fullmatch(r"f\d{1,6}", film)):
            pass
        elif not isinstance(entry, str) or not re.fullmatch(r"r\d{1,9}", entry):
            raise RunError(409, "that is not a library entry")
        if many is not None and (not _int(many) or not 1 <= many <= fp.pictures.MOST):
            raise RunError(400, f"one press makes 1 to {fp.pictures.MOST} pictures")
        if like is not None and (not _int(like) or like < 1):
            raise RunError(400, "that is not a version to choose from")
        with self._op:
            with self._guard:
                self._still_quotes.pop(pdir.name, None)
            self._reconcile()
            self._refuse_if_busy(pdir, "still")
        rev = sha1(pdir / fp.LEDGER)
        if entry in LISTS:
            return self._all_prepare(pdir, mark, film, rev, entry)
        x = next((x for x in fp.library_of(self._ledger(pdir).data) if x.get("id") == entry), None)
        if x and stills.away(x.get("route")):
            return self._sent_prepare(pdir, entry, x["route"], mark, many, like, rev)
        args = [str(pdir), entry, *([f"--comfy={self.comfy}"] if self.comfy else []),
                *([f"--n={many}"] if many else []), *([f"--like={like}"] if like else [])]
        code, text = self._dry("still_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, problems[0], problems[1:])
        facts = json.loads(next(x for x in text.split("\n") if x.startswith("facts: "))[len("facts: "):])
        size = fp.looks.sized(facts["settings"], bool(facts["edit"]), bool(facts["start"]))
        canvas = comfy_canvas.read(comfy_canvas.address(self))
        warns = canvas["lines"] if canvas["reachable"] else ["ComfyUI does not answer. Start it, then make the picture."]
        took = run_times.longest(self.times(), "still", self.still_kind(), size)
        q = {"id": secrets.token_urlsafe(24), "entry": entry, "rev": rev, "size": size, "canvas": canvas["id"],
             "unread": canvas["holds"] is None, "n": facts["n"] if facts["choose"] else None,
             "args": [*args, f"--seed={facts['seed']}"], "expires": time.monotonic() + LOCAL_QUOTE_S}
        with self._guard:
            self._still_quotes[pdir.name] = q
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, "entry": entry, **facts,
                "comfy": next((x[len("comfyui: "):] for x in clean if x.startswith("comfyui: ")), None),
                **writes_fields(pdir, text, "picture"), "problems": warns, "changed": mark is not None and mark != facts["mark"],
                "one_press": one_press(mark == facts["mark"], warns, took and took * facts["n"]),
                "time": self.time_said("still", size, self.still_kind()) + (
                    f"; {facts['n']} of them at most {run_times.words(took * facts['n'])}" if took and facts["n"] > 1 else "")}

    def _sent_prepare(self, pdir: Path, entry: str, route: str, mark, many, like, rev) -> dict:
        """The same for a picture that is made elsewhere (picture_send.py). One that costs money is never started by one press: its price
        and what is sent are shown first, and Start is the go for them. One on a plan is, as one on this PC."""
        if like is not None:
            raise RunError(409, "A variation of a picture is made on this PC only.")
        model = stills.away(route)
        plan = model.how == stills.PLAN
        script = "picture_send.py" if plan else self.picture_runner or "picture_send.py"
        kind = self.reviewer_kind() if plan else self.sent_kind()  # a plan's program is the reviewer's
        args = [str(pdir), entry, *([f"--n={many}"] if many else []), *([f"--tool={self.reviewer_tool}"] if plan and self.reviewer_tool else [])]
        code, text = self._dry(script, args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, problems[0], problems[1:])
        if not plan and kind == "none":
            raise RunError(409, "This desk is set up to make nothing that costs money.")
        facts = json.loads(next(x for x in text.split("\n") if x.startswith("facts: "))[len("facts: "):])
        size = model.sized(facts["size"], len(facts["references"]))
        q = {"id": secrets.token_urlsafe(24), "entry": entry, "rev": rev, "size": size, "script": script, "kind": kind, "paid": facts["paid"], "n": facts["n"] if facts["choose"] else None,
             "args": [*args, f"--sends={facts['sends']}"], "expires": time.monotonic() + LOCAL_QUOTE_S}
        if not facts["open"] or facts["bring"]:
            with self._guard:
                self._still_quotes[pdir.name] = q
        took = run_times.longest(self.times(), "still", kind, size)
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, "entry": entry, **facts, **writes_fields(pdir, text, "picture"), "problems": [],
                "changed": mark is not None and mark != facts["mark"], "one_press": plan and one_press(mark == facts["mark"], [], took and took * facts["n"]),
                "time": self.time_said("still", size, kind)}

    def _all_prepare(self, pdir: Path, mark, film, rev, entry: str = ALL) -> dict:
        """The same for one of LISTS (wanted_run.py): everything that is wanted and costs nothing, or the rough stills."""
        args = [str(pdir), *(["--rough"] if entry == ROUGH else []), *([f"--film={film}"] if film else []), *([f"--comfy={self.comfy}"] if self.comfy else []),
                *([f"--tool={self.reviewer_tool}"] if self.reviewer_tool else [])]
        code, text = self._dry("wanted_run.py", args)
        clean = Cleaner(pdir).text(text)
        if code != 0:
            raise RunError(409, self._refusal(clean))
        problems = [x.strip()[len("blocked: "):] for x in clean if x.startswith("  blocked: ")]
        if problems:
            raise RunError(409, problems[0])
        facts = json.loads(next(x for x in text.split("\n") if x.startswith("facts: "))[len("facts: "):])
        kinds, canvas, warns = {stills.LOCAL: self.still_kind(), stills.PLAN: self.reviewer_kind()}, None, []
        here = sum(x["how"] == stills.LOCAL for x in facts["make"])
        if here:
            canvas = comfy_canvas.read(comfy_canvas.address(self))
            warns = canvas["lines"] if canvas["reachable"] else [
                f"ComfyUI does not answer. Start it first, or {'the picture' if here == 1 else f'the {here} pictures'} of this PC will be left out."]
        q = {"id": secrets.token_urlsafe(24), "entry": entry, "rev": rev, "size": None, "script": "wanted_run.py", "kind": self.still_kind(), "paid": False,
             "n": facts["n"], "kinds": kinds, "args": [*args, f"--mark={facts['mark']}"], "expires": time.monotonic() + LOCAL_QUOTE_S,
             **({"canvas": canvas["id"], "unread": canvas["holds"] is None} if canvas and canvas["reachable"] else {})}
        with self._guard:
            self._still_quotes[pdir.name] = q
        took, said = self.list_time(facts["make"])
        return {"quote": q["id"], "expires_s": LOCAL_QUOTE_S, "entry": entry, "list": facts["make"], "left": facts["left"], "n": facts["n"], "mark": facts["mark"],
                "paid": False, **writes_fields(pdir, text, "pictures"), "problems": warns, "changed": mark is not None and mark != facts["mark"],
                "one_press": took is not None and one_press(mark == facts["mark"], warns, took), "time": said}

    def list_time(self, make: list[dict]) -> tuple[float | None, str]:
        """(seconds of a whole list, by the longest past run like each; None when one of them has none), and that in words."""
        rows, kinds = self.times(), {stills.LOCAL: self.still_kind(), stills.PLAN: self.reviewer_kind()}
        took = [run_times.longest(rows, "still", kinds[x["how"]], x["size"]) for x in make]
        known = [t for t in took if t is not None]
        if not known:
            return None, run_times.NONE
        words = f"at most {run_times.words(sum(known))}, by past runs"
        return (sum(known), words) if len(known) == len(took) else (None, f"{words}, for {len(known)} of them; none like the other {len(took) - len(known)} yet")

    def still_not_made(self, project: str, entry, take) -> dict:
        """The director looked at the provider's page: this picture was not made. Its request is closed, and another can be asked for."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        if not isinstance(entry, str) or not re.fullmatch(r"r\d{1,9}", entry) or not _int(take, 1):
            raise RunError(400, "that is not a picture that was asked for")
        with self._op:
            self._reconcile()
            with self._lock_for(pdir.name):
                try:
                    if not store.clear(store.of_picture(pdir, entry), take):
                        raise RunError(409, NOT_OPEN)
                except fp.UserError as e:  # its run still waits, or its record cannot be opened now
                    raise RunError(409, str(e))
        return {"ok": True}

    def _still_start(self, project: str, quote, confirm, shot=None) -> dict:
        """shot: the one whose own press this is: the picture goes onto it, also over a real one. It is said to this one run and kept nowhere."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        key, gone = pdir.name, "that is not a live quote for a picture: prepare it again"
        first = self._tool_quote(self._still_quotes, key, quote, gone)
        sent, here = "script" in first, "canvas" in first
        canvas = None if not here else comfy_canvas.read(comfy_canvas.address(self))  # asked again: a quote holds for ten minutes
        with self._op:
            q = self._tool_quote(self._still_quotes, key, quote, gone)
            if not isinstance(confirm, str) or confirm != q["entry"]:
                raise RunError(400, f"confirm with what was prepared, {q['entry']}")
            if shot is not None and (not isinstance(shot, str) or not fp.ID_RE.fullmatch(shot) or q["entry"] in LISTS or q["n"]):
                raise RunError(400, "only one picture for one shot goes onto that shot")
            if sha1(pdir / fp.LEDGER) != q["rev"]:
                with self._guard:
                    self._still_quotes.pop(key, None)
                raise RunError(409, "the project changed since this was prepared: prepare the picture again")
            lost = None if not here else comfy_canvas.lost(canvas, q["canvas"], q["unread"], "picture")
            if lost:
                with self._guard:
                    self._still_quotes.pop(key, None)
                raise RunError(409, lost)
            self._reconcile()
            self._refuse_if_busy(pdir, "still")
            self._use_quote(self._still_quotes, key, q, gone)
            with self._lock_for(key):
                m = self._tool_marker(pdir, "still", key=f"library:{q['entry']}", size=q["size"], n=q["n"],
                                      runner=q["kind"] if sent else None)
                if sent:
                    m["away"], m["paid"] = q["entry"] not in LISTS, q["paid"]
                    if q["entry"] in LISTS:
                        m["kinds"] = q["kinds"]
                self._reserve(pdir, m)  # the render slot: one GPU, and one thing that is paid for at a time
                run = self._launch_tool(pdir, m, q["script"] if sent else "still_run.py", [
                    *q["args"], *([f"--onto={shot}"] if shot else []), f"--rev={q['rev']}", f"--stop-file={stop_path(pdir, m)}", "--go"])
        return {"ok": True, "run": self._locked_snapshot(run)}

    def still_stop(self, project: str, entry) -> dict:
        """Ask the picture that is being made for this entry to stop: its tool sees the file, takes its own job out of
        ComfyUI and ends. The process itself is never killed."""
        pdir = self._gate_tool(project, STILL_IN_PANEL)
        return self._ask_stop(pdir, "still", "key", f"library:{entry}", "no picture is being made for this entry")

    def local_stop(self, project: str, job) -> dict:
        """Ask the local render of this job to stop, the same way."""
        return self._ask_stop(self._gate_tool(project, LOCAL_IN_PANEL), "local", "job", job, "no render of this take is going")

    # ------------------------------------------------------------------ an H3 run made by hand in ComfyUI (comfy_hand.py)

    def _by_hand(self, pdir: Path, job, *act: str, jdir: Path | None = None) -> dict:
        """One act of comfy_hand.py on a job; its facts. A refusal is the tool's own sentence."""
        try:
            code, text = self._tool("comfy_hand.py", [str(jdir or self._local_dir(pdir, job)), *act, *self._hand_args()], timeout=600)
        except subprocess.TimeoutExpired:
            raise RunError(409, "ComfyUI did not answer in time")
        rows = text.splitlines()
        if code == 0 and (facts := next((x[len("facts: "):] for x in reversed(rows) if x.startswith("facts: ")), None)):
            return json.loads(facts)
        said = next((x[len("error: "):] for x in reversed(rows) if x.startswith("error: ")), None)
        if code != 1 or not said:
            raise ValueError(f"comfy_hand.py {act[0]} ended with {code}")
        log.info("%s %s %s: %s", pdir.name, job, act[0], text.strip()[-3000:])
        raise RunError(409, sentence(" ".join(Cleaner(pdir).text(said))))

    def _hand_args(self) -> list[str]:
        return [f"{flag}={v}" for flag, v in (("--comfy", self.comfy), ("--output", self.comfy_output)) if v]

    def comfy_export(self, project: str, job) -> dict:
        """The run's own graph and pictures put into ComfyUI: {folder, name, pictures}. Nothing is queued there."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the workflow could not be made", self._export, pdir, job)

    def _export(self, pdir: Path, job) -> dict:
        self._local_dir(pdir, job)
        if stuck := self._write_package(pdir, job):
            raise RunError(409, stuck[0], stuck[1:])
        return {"ok": True, **self._by_hand(pdir, job, "export")}

    def comfy_workflow(self, project: str, job) -> tuple[str, bytes]:
        """(file name, bytes) of the workflow comfy_export would put into ComfyUI. Nothing is put there, and nothing is queued."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the workflow could not be made", self._workflow, pdir, job)

    def _workflow(self, pdir: Path, job) -> tuple[str, bytes]:
        jobs = (pdir / "jobs").resolve()  # the folder itself may not be there yet, and an archived take has its workflow too
        if not isinstance(job, str) or not NAME_RE.fullmatch(job) or cut.job_of(self._ledger(pdir).data, job)[1] is None \
                or (jdir := (jobs / job).resolve()).parent != jobs:
            raise RunError(404, "that is not a take of this world")
        with tempfile.TemporaryDirectory(prefix="barsheet_workflow_") as tmp:
            to = Path(tmp) / "workflow.json"
            self._by_hand(pdir, job, "workflow", str(to), jdir=jdir)
            return f"{pdir.name}_{job}_h3_workflow.json", to.read_bytes()

    def comfy_found(self, project: str, job) -> dict:
        """The videos the run's workflow made in ComfyUI that are no takes yet: {videos: [{name, bytes, at}]}."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return {"videos": self._caught("ComfyUI's videos could not be read", self._by_hand, pdir, job, "found")["videos"]}

    def comfy_bring(self, project: str, job, name=None, file: str | None = None, move: bool = False) -> dict:
        """A video as the run's next take: one of comfy_found by its name, or `file`; with move it leaves its place once it
        is the take. -> {take, prompt: the words it was made with when they are not the run's, known}."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the video could not be brought in", self._bring, pdir, job, name, file, move)

    def _bring(self, pdir: Path, job, name, file: str | None, move: bool) -> dict:
        with self._op, self._lock_for(pdir.name):  # no render of this run starts meanwhile
            if any(p.name == pdir.name and m.get("job") == job for p, m in self._present()):  # it has the next take's number
                raise RunError(409, "A render of this take is going. Bring the video in when it has ended.")
            return {"ok": True, **self._by_hand(pdir, job, "bring", file or f"--made={name}", *(["--move"] if move else []))}

    def own_bring(self, project: str, job, file: str, usd: float | None = None, move: bool = False) -> dict:
        """The director's own video as the next take of a run of any model; usd: what they say it cost. -> {take}."""
        pdir = self._gate_tool(project, LOCAL_IN_PANEL)
        return self._caught("the video could not be brought in", self._bring_own, pdir, job, file, usd, move)

    def _bring_own(self, pdir: Path, job, file: str, usd: float | None, move: bool) -> dict:
        L, jobs = self._ledger(pdir), (pdir / "jobs").resolve()
        if not any(jb["id"] == job for sc in L.data["scenes"] for jb in sc["jobs"]) or (jdir := (jobs / job).resolve()).parent != jobs:
            raise RunError(409, "that is not a take of this world")
        with self._op, self._lock_for(pdir.name):  # no run of it starts meanwhile
            if any(p.name == pdir.name and m.get("job") == job for p, m in self._present()):  # it has the next take's number
                raise RunError(409, "This take is being made now. Bring your video in when that has ended.")
            facts = self._by_hand(pdir, job, "bring", file, "--own", *([f"--usd={usd}"] if usd else []), *(["--move"] if move else []), jdir=jdir)
        return {"ok": True, "take": facts["take"]}

    @staticmethod
    def _caught(generic: str, fn, *args) -> dict:
        try:
            return fn(*args)
        except RunError:
            raise
        except Exception:
            log.exception(generic)
            raise RunError(500, generic)

    def _ask_stop(self, pdir: Path, phase: str, field: str, value, none: str) -> dict:
        m = next((m for p, m in self._present() if p.name == pdir.name and usable(m) and m.get("phase") == phase
                  and m.get(field) == value), None)
        if m is None:
            raise RunError(409, none)
        try:
            stop_path(pdir, m).touch()
        except OSError:
            log.exception("the stop of %s could not be written", m["log"])
            raise RunError(500, "the stop could not be passed on; stop the job in ComfyUI")
        return {"ok": True}
