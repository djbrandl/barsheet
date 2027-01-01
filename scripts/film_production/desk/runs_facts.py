"""What a run is told and what it left: the queue, a take's records, how long runs took, the job's own files and what would be sent."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import fp  # read only, and its FileLock; it puts scripts/ on the path
import takes  # read only
import targets  # read only: a target's kind, paid or local
import run_times
from film_production.core import cut, files as files_, paid, requests_store as store, sends as sends_
from runs_base import (
    CANVAS_MARK, Cleaner, DESK_FOLDER, FETCHED, IN_PANEL, NAME_RE, NOTICES_MARK, NOT_OPEN, ON_THIS_PC, REQUEST_RE, RunError, cents, finite_num, gnum, in_panel,
    job_folder, log, marker_paths, read_marker, sha1, size_text, slot_path, usable)

MEDIA_KINDS = ("image", "video", "audio")  # job.json inputs.reference_<kind>s, as the runners read them
UNFETCHED = "this take has a request whose result was never fetched: fetch it first (no new charge)"
NOT_MADE = "If it was not made, say so on the take: it runs again then."
SUBMITTED = re.compile(rb"request (\S+) submitted -> take_(\d+)\.json")  # the runner's line, in a run's log
ON_DISK = "this take has a version on disk that the ledger does not hold: register it first (no new charge)"
LOOKED_AT = (CANVAS_MARK, NOTICES_MARK)  # of a local mark: what a render meets, not what it is made from
MOVED = "This changed while you looked at it: nothing was queued. Look, then queue it again"


class Facts:
    def estimate(self, project: str, job: str, L: fp.Ledger) -> dict:
        """What a run of this job is, costs and took before, read offline: {kind, route, grade, usd, usd_source, time,
        cannot}. No quote and no send facts: the job's check says those. cannot: why it cannot run at all, or None."""
        pdir = self._pdir(project)
        jb = next((j for s in L.data["scenes"] for j in s.get("jobs", []) if j.get("id") == job), None)
        if jb is None:
            raise RunError(409, f"there is no take {job} in this project")
        v = self.run_view(pdir, L, jb)
        out = {"kind": v["kind"], "route": v["route"], "grade": fp.job_grade(jb), "usd": None, "usd_source": None,
               "time": None, "cannot": v["why_not"]}
        if v["why_not"]:
            return out
        if v["kind"] == "local":
            size = self._package_facts(self._local_dir(pdir, job, L))["size"]
            return {**out, "time": self.time_said("local", size, self.local_kind())}
        try:
            j = self._job(pdir, job, L)
            usd, source = takes.price_on_file(j["spec"])
            out.update(usd=usd, usd_source=source, time=self.time_said("paid", self._paid_size(j)))
            self._no_unfinished(j)
        except RunError as exc:
            out["cannot"] = exc.message
        return out

    def to_queue(self, project: str, job: str, shown: dict, ahead: float = 0) -> dict:
        """The director's go for a take that waits in the queue, read offline, nothing sent. shown: what his page said when he pressed: mark
        (what is sent), and of a paid take confirm_usd, notices and over (dollars past its film's budget with what is queued before it: ahead).
        It is refused when that does not hold any more. The answer is what the queue keeps: {mark, usd, shown (the notices), over, had (records)};
        usd None: a render here. RunError: why it cannot be queued."""
        try:
            return self._to_queue(project, job, shown, ahead)
        except RunError:
            raise
        except Exception:
            log.exception("queueing %s %s failed", project, job)
            raise RunError(500, "the take could not be queued")

    def _to_queue(self, project: str, job: str, shown: dict, ahead: float) -> dict:
        pdir = self._gate_tool(project, IN_PANEL)
        L = self._ledger(pdir)
        mark = shown.get("mark")
        if self.run_view(pdir, L, self._job_folder(pdir, job, L)["jb"])["kind"] != "paid":
            jdir = self._local_dir(pdir, job, L)
            if stuck := self._write_package(pdir, job):  # what is queued is the take as it stands, not as its files were written before
                raise RunError(409, stuck[0], stuck)
            g = self._job_gate(pdir, jdir)
            if not g["gate"]["ok"]:
                raise RunError(409, g["gate"]["line"])
            now = self._local_mark(pdir, jdir, g["sends"])
            if self.not_as_shown({k: v for k, v in mark.items() if k not in LOOKED_AT} if isinstance(mark, dict) else mark, now):
                raise RunError(409, MOVED)
            return {"usd": None, "mark": now, "shown": None, "over": None, "had": self.records(project, job)}
        self._gate(project)
        c, notices, over = cents(shown.get("confirm_usd")), shown.get("notices"), finite_num(shown.get("over"))
        if c is None or not isinstance(mark, dict) or not isinstance(notices, list) or len(notices) > 300 or over is None or over < 0 \
                or not all(isinstance(x, str) and len(x) <= 4000 for x in notices):
            raise RunError(400, "a paid take is queued with its amount confirmed: open it on Shoot")
        now = self.queue_facts(project, job)
        if not now["gate"]["ok"]:
            raise RunError(409, now["gate"]["line"])
        j = self._job(pdir, job)
        self._no_unfinished(j)
        if missing := self._no_key(j):
            raise RunError(409, missing[0])
        with self._guard:
            q = self._quotes.get(pdir.name)
            q = q if q and q["job"] == job and time.monotonic() < q["expires"] else {}
        usd = next((x for x in (q.get("usd"), now["usd"]) if x is not None and cents(x) == c), None)
        found = [*now["notices"], *now["lock_notices"], *(q["notices"] if q and q["usd"] == usd else [])]
        b = fp.film_budget(j["L"], job, (usd or 0) + ahead)
        if usd is None or self.not_as_shown(mark, now["mark"]) or any(x not in notices for x in found) \
                or cents(round((b and b["over"]) or 0, 2)) > cents(round(over, 2)):
            raise RunError(409, MOVED)
        code, lines = self._check(j, usd)
        if code != 0:
            raise RunError(409, "it does not fit in the budget of this take", lines)
        return {"usd": usd, "mark": now["mark"], "shown": notices, "over": round(over, 2), "had": self.records(project, job)}

    def queue_facts(self, project: str, job: str) -> dict:
        """check_facts of a paid take, its generated files written first where they are out of date."""
        f = self.check_facts(project, job)
        if f.get("write"):
            if stuck := self._write_package(self._pdir(project), job):
                raise RunError(409, stuck[0], stuck)
            f = self.check_facts(project, job)
        if "mark" not in f:
            raise RunError(409, f["gate"]["line"] or "the take's files could not be checked")
        return f

    # ---- what became of a take, by the records that a closed desk does not lose

    def _asked_of(self, project: str, job: str) -> tuple[list[int], list[store.PaidRequest]]:
        at = self._job_folder(self._pdir(project), job)
        return sorted(at["ledger_ns"]), [r for r in store.of_job(at["dir"], store.ledgered(at["L"].data, at["pdir"]))
                                         if r.state not in (store.NOTHING, store.OTHER)]

    @staticmethod
    def _word_of(r: store.PaidRequest) -> str:
        return str(r.asked.get("id") or r.id or "")

    def records(self, project: str, job: str) -> dict:
        """The versions the ledger holds of a take and the paid requests on file, to be compared later (since)."""
        ns, asked = self._asked_of(project, job)
        return {"versions": ns, "requests": {str(r.take): self._word_of(r) for r in asked}}

    def since(self, project: str, job: str, had: dict) -> str | None:
        """What the ledger and the paid requests hold of a take that they did not at `had`: "unread" (a record cannot be opened now),
        "no answer", "to fetch", "not made" or "video"; None: nothing. The runs that are going are told by their markers (going)."""
        ns, asked = self._asked_of(project, job)
        new = {r.state for r in asked if had["requests"].get(str(r.take)) != self._word_of(r)}
        if store.HELD in new:
            return "unread"
        if new & set(store.OPEN):
            return "no answer"
        if new & {store.ANSWERED, store.FAILED, store.FETCHED}:
            return "to fetch"
        if store.REGISTERED in new or any(n not in had["versions"] for n in ns):
            return "video"
        return "not made" if new else None

    def going(self) -> list[dict]:
        """Every run that is going, in every world: {kind, world, what, run, started, time, usd, take and file_n (a paid
        take's)}; kind None: its marker does not read now."""
        out = []
        for d in self._projects():
            for path in (*marker_paths(d), slot_path(d, "review"), slot_path(d, "voice")):
                m = read_marker(path)
                if m is None:
                    continue
                if not usable(m):
                    out.append({"kind": None if path.stem.startswith("going") else path.stem, "world": d.name, "what": None,
                                "run": None, "started": None, "time": None, "usd": None, "take": None, "file_n": None})
                    continue
                size = {"paid": self._paid_size(m) if m["phase"] == "paid" else None, "resume": FETCHED}.get(
                    m["phase"], m.get("size"))
                kind = "fetch" if m["phase"] == "resume" else m["phase"]
                out.append({"kind": kind, "world": d.name, "what": m.get("job") or m.get("key") or m.get("scene"),
                            "run": m["run_id"], "started": m["started"],
                            "usd": finite_num(m.get("usd")) if m["phase"] == "paid" else None, "take": m.get("take"),
                            "file_n": m.get("file_n"),
                            "time": self.time_said(kind, size if isinstance(size, str) else None, m["runner"])})
        return out

    @staticmethod
    def _tell(hook, run: dict) -> None:
        """What a hook cannot do is logged: it never touches the run."""
        if hook is None:
            return
        try:
            hook(run)
        except Exception:
            log.exception("the run queue was not told of %s", run["id"])

    # ------------------------------------------------------------------ how long runs took

    def times(self) -> list[dict]:
        """Every kept time: every world's, and those of no world."""
        return run_times.read([*self._projects(), self.root / DESK_FOLDER])

    def time_said(self, kind: str, size: str | None, runner: str | None = None) -> str:
        """What past runs of this kind took, in every world of this desk (run_times.said), for the press ahead."""
        return run_times.said(self.times(), kind, runner or self.runner, size)

    @staticmethod
    def _paid_size(v: dict) -> str:
        """A paid take in words, from the job's facts or a run's marker: runs with the same words are compared."""
        guide = f", {gnum(float(v['guide']))} s of guide clip" if v.get("guide") else ""
        return f"{gnum(float(v['seconds']))} s at {v['res']}{guide}, {v.get('route')}"

    @staticmethod
    def _list_times(rows: list[str], kinds: dict) -> list[tuple]:
        """[(seconds, size, runner, item)] of a list's pictures: each `took` belongs to the `making` before it."""
        out, now = [], None
        for x in rows:
            if x.startswith("making: {"):
                now = json.loads(x[len("making: "):])
            elif now and (t := re.fullmatch(r"took: (\d{1,6}(?:\.\d+)?) s", x)):
                out.append((float(t[1]), now["size"], kinds[now["how"]], f"library:{now['id']}"))
                now = None
        return out

    def _keep_each(self, run: dict, took: list) -> None:
        """The time of each picture of a run that made several: the next press is told what one takes."""
        m = run["_m"]
        for i, s in enumerate(took, 1):
            if isinstance(s, tuple):
                run_times.add(run["_pdir"], "still", s[2], f"{m['run_id']}/{i}", s[1], s[0], s[3])
            elif isinstance(m.get("size"), str):
                run_times.add(run["_pdir"], "still", m["runner"], f"{m['run_id']}/{i}", m["size"], s, m.get("key"))

    def _keep_time(self, run: dict) -> None:
        """Keep how long a run took, when it gave its result and this desk watched it end: a run finished later from
        the files on disk has no end time to trust."""
        m, end = run["_m"], run.get("_ended_at")
        if end is None or run["state"] != "done":
            return
        try:
            began = datetime.fromisoformat(m["started"].replace("Z", "+00:00")).timestamp()
            size = {"paid": lambda: self._paid_size(m), "resume": lambda: FETCHED}.get(m["phase"], lambda: m.get("size"))()
            run_times.add(run["_pdir"], "fetch" if m["phase"] == "resume" else m["phase"], m["runner"], m["run_id"], size if isinstance(size, str) else None,
                          end - began, m.get("job") or m.get("key") or m.get("scene"))
        except Exception:
            log.exception("the time of run %s could not be kept", m["run_id"])

    # ------------------------------------------------------------------ lookups

    def _pdir(self, project) -> Path:
        if not isinstance(project, str) or not NAME_RE.fullmatch(project):
            raise RunError(404, "no such world")
        try:
            d = (self.root / project).resolve(strict=True)
        except OSError:
            raise RunError(404, "no such world")
        if d.parent != self.root or not d.is_dir() or not (d / fp.LEDGER).is_file():
            raise RunError(404, "no such world")
        return d

    def _projects(self) -> list[Path]:
        out = []
        try:
            for d in self.root.iterdir():
                if NAME_RE.fullmatch(d.name) and not d.is_symlink() and d.is_dir():
                    out.append(d)
        except OSError:
            log.exception("the projects folder could not be listed")
        return out

    def _present(self) -> list[tuple[Path, dict]]:
        """Every project's marker that is there now (a run going, being started or being finished)."""
        out = []
        for d in self._projects():
            out += [(d, m) for path in marker_paths(d) if (m := read_marker(path)) is not None]
        return out

    def _ledger(self, pdir: Path) -> fp.Ledger:
        try:
            return fp.Ledger(str(pdir)).load()
        except (fp.LedgerError, fp.UserError, OSError):
            log.exception("ledger of %s could not be read", pdir.name)
            raise RunError(409, "the project's ledger could not be read")

    def run_view(self, pdir: Path, L: fp.Ledger, jb: dict) -> dict:
        """How a job runs, read offline with the checks the prepares refuse with (409), so the two never disagree:
        {kind: paid | local | own | None, route, why_not}. kind is the job's target's (targets.TARGETS), own: its takes are
        the director's files and nothing starts; route is the one
        job.json names for a paid run, the ledger's route for a local one; why_not is the prepare's refusal sentence.
        The send facts are not read here (they hash the sent files): check-facts and the prepare say them."""
        jid = jb.get("id")
        if targets.job_target(jb) == fp.OWN:
            return {"kind": "own", "route": None, "why_not": fp.ARCHIVED if jb.get("archived") else None}
        kind = targets.TARGETS.get(targets.job_target(jb) or "", {}).get("kind")
        if kind not in ("paid", "local"):
            return {"kind": None, "route": None, "why_not": f"take {jid} names no target the desk runs"}
        if jb.get("archived"):
            return {"kind": kind, "route": None, "why_not": fp.ARCHIVED}
        try:
            written = targets.read_job_json(L, jb) if kind == "paid" else None
            if kind == "paid" and (written is None or not targets.by_hand(written)  # none yet, or that of the model it had before
                                   and written.get("route") not in targets.RUN_ROUTES[targets.job_target(jb)]):
                if outside := fp.outside_prompt(L, jb):
                    raise RunError(409, outside)
                route = jb.get("route")  # the desk writes it when the job is opened (check_facts)
            elif kind == "paid":
                route = self._job(pdir, jid, L)["route"]
            else:
                self._local_dir(pdir, jid, L)
                route = jb.get("route") or fp.default_route("h3")
        except RunError as exc:
            return {"kind": kind, "route": None, "why_not": exc.message}
        except Exception:  # one unreadable job must not break the read that lists every job
            log.exception("how job %s/%s runs could not be read", pdir.name, jid)
            return {"kind": kind, "route": None, "why_not": "the desk could not read how this take runs"}
        return {"kind": kind, "route": route, "why_not": None}

    def _job_folder(self, pdir: Path, job, L: fp.Ledger | None = None) -> dict:
        """A job of the ledger and its folder, whatever is in it, or RunError(409). Never trusts a client path."""
        if not isinstance(job, str) or not NAME_RE.fullmatch(job):
            raise RunError(409, "that is not a take of this project")
        L = L or self._ledger(pdir)
        jb = sc = None
        for s in fp.scenes_in_order(L.data):
            hit = next((j for j in s.get("jobs", []) if j.get("id") == job), None)
            if hit is not None:
                jb, sc = hit, s
                break
        if jb is None:
            raise RunError(409, f"there is no take {job} in this project")
        jdir = job_folder(pdir, L, jb)
        return {"pdir": pdir, "L": L, "scene": sc, "jb": jb, "dir": jdir, "ledger_max": cut.last_n(jb), "ledger_ns": cut.numbers(jb)}

    def _job(self, pdir: Path, job, L: fp.Ledger | None = None) -> dict:
        """The job's facts, or RunError(409) with the reason. L: the ledger as read."""
        at = self._job_folder(pdir, job, L)
        if at["jb"].get("archived"):
            raise RunError(409, fp.ARCHIVED)
        target = targets.job_target(at["jb"]) or ""
        aimed = targets.TARGETS.get(target, {})
        if aimed.get("kind") != "paid":  # its job.json is of before it was aimed elsewhere: never run, never charged
            raise RunError(409, f"take {job} is aimed at {aimed['label']}, not at a paid model: aim it at {paid.names()} first" if aimed
                           else f"take {job} names no target the desk runs")
        if outside := fp.outside_prompt(at["L"], at["jb"]):
            raise RunError(409, outside)
        jdir = at["dir"]
        jf = jdir / "job.json"
        try:
            spec = json.loads(jf.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise RunError(409, f"the files take {job} runs on are not written yet: open it on Shoot")
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            raise RunError(409, f"take {job} has no job.json that reads")
        if not isinstance(spec, dict):
            raise RunError(409, f"take {job} has no job.json that reads")
        route = spec.get("route")
        if route in targets.KLING_ROUTES:  # its runner still fetches what was made there; nothing new is started, nor priced as Seedance
            raise RunError(409, f"take {job}'s job.json names the route {route}, which makes the video with Kling 4.0. "
                                f"The desk runs {paid.names('and')} only: put {targets.RUN_ROUTES[target][0]} there")
        if route not in targets.RUN_ROUTES[target]:  # another model's file: its price and its files are not this job's
            raise RunError(409, f"take {job} names no route the desk runs ({targets.RUN_ROUTES[target][0]})")
        inp = spec.get("inputs") if isinstance(spec.get("inputs"), dict) else {}
        secs = finite_num(inp.get("duration"))
        if secs is None or secs <= 0:
            raise RunError(409, f"take {job}'s job.json has no duration")
        res = inp.get("resolution") or "480p"
        if not isinstance(res, str) or not NAME_RE.fullmatch(res):
            raise RunError(409, f"take {job}'s job.json has a resolution the desk cannot read")
        refs = inp.get("reference_videos")
        guide = secs if isinstance(refs, list) and refs and paid.PAID[target].guide_is_length else 0.0  # what is charged of it
        try:
            named = files_.job_files(pdir, jdir, inp)  # every file the runner sends: the quote covers them all
        except files_.NotAPath:
            raise RunError(409, f"take {job}'s job.json names a file the desk cannot read")
        if not isinstance(named["prompt"], files_.WorldPath):
            raise RunError(409, f"take {job}'s prompt file is outside the project")
        files = {"job.json": jf, **{name: x.file for name, x in named.items()}}
        return {**at, "spec": spec, "route": route, "seconds": secs, "res": res, "guide": guide, "prompt": files["prompt"],
                "files": files, "file_max": max(store.numbers(jdir), default=0), "runner_max": store.next_take(jdir, store.ledgered(at["L"].data, pdir)) - 1}

    # ------------------------------------------------------------------ the job's send facts

    @staticmethod
    def _package_state(pdir: Path, job) -> tuple[list[str], bool]:
        """(why the job's generated job.json cannot be written, whether its generated files are to be written: they no
        longer match the job, or were never written). A job.json written by hand is never one of them."""
        try:
            L = fp.Ledger(str(pdir)).load()
            sc, jb = next(((sc, jb) for sc in L.data["scenes"] for jb in sc["jobs"] if jb["id"] == job), (None, None))
            if jb is None or targets.job_target(jb) not in targets.TARGETS:
                return [], False
            pkg, problems = targets.compile(L, sc, jb)
            drift = fp.package_drift(L, sc, jb, pkg)
        except Exception:  # it does not compile: the checks after this one say so
            log.info("the package of %s/%s was not looked at", pdir.name, job, exc_info=True)
            return [], False
        paid = targets.job_target(jb) in targets.RUN_ROUTES
        if paid and (pkg.get("job_json") or {}).get("by") == "hand":
            return [], bool(drift)
        if paid and problems:  # a job.json still in the folder is an older one: nothing runs on it
            return Cleaner(pdir).text("\n".join(problems)), False
        return [], drift != [] or (paid and not (pdir / "jobs" / jb["id"] / "job.json").is_file())

    def _write_package(self, pdir: Path, job) -> list[str]:
        """The job's generated files written again when they are out of date (fp package --write). The answer: why
        nothing can run, or nothing."""
        stuck, write = self._package_state(pdir, job)
        if write and self._tool("fp.py", ["package", str(pdir), job, "--write"])[0] != 0:
            return ["The take's generated files could not be written again. The desk's log says why."]
        return stuck

    def _job_gate(self, pdir: Path, jdir: Path) -> dict:
        """fp.send_facts and fp.run_gate for the job in `jdir`, offline: {sends, gate: {ok, line}, notices}. A run that
        cannot be made (gate not ok) is refused by the caller with `line`. notices stop nothing: first what the prompt
        check of a paid take finds, then what is missing or changed."""
        sends, found = None, []
        try:
            L, jb, sc = fp.job_ledger(jdir)
            if L is not None and jb is not None:
                sends = fp.send_facts(L, sc, jb)
                film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
                sends["arrival"] = bool(film and fp.reviews_arrivals(L, film))  # the take goes on to Google by itself
                check = targets.prompt_check(L, jb, targets.compile(L, sc, jb)[0]) or {"rows": []}
                found = targets.prompt_notices({**check, "rows": [r for r in check["rows"] if r["gate"]]}) \
                    if not check.get("gone") else []
        except Exception:
            log.exception("the send facts of %s/%s could not be read", pdir.name, jdir.name)
        ok, line = fp.run_gate(jdir)
        line = " ".join(Cleaner(pdir).text(line)).removeprefix("ledger: ") or "the take's files could not be checked"
        notices = [*found, *(sends["notices"] if sends else [])]
        return {"sends": sends, "gate": {"ok": bool(ok), "line": line}, "notices": notices}

    @staticmethod
    def _asks(j: dict) -> dict:
        """What the job.json that is sent asks for, whatever the job's own fields say: {target: the model that makes it, seconds, res,
        by_hand: that file was written by hand}."""
        return {"target": targets.job_target(j["jb"]), "seconds": j["seconds"], "res": j["res"], "by_hand": targets.by_hand(j["spec"])}

    @staticmethod
    def _uploads(j: dict) -> list[dict]:
        """The media files the paid runner's check and start send (job.json's reference_* lists), with their sizes. One from
        outside the world has its whole path: the director sees where it comes from before it is sent."""
        out = []
        for name, f in j["files"].items():
            kind = name.split(" ")[0]
            if kind not in MEDIA_KINDS:
                continue
            try:
                size = f.stat().st_size if f.is_file() else None
            except OSError:
                size = None
            out.append({"kind": kind, "path": files_.named(j["pdir"], f).stored, "bytes": size, "size": size_text(size), "exists": size is not None})
        return out

    @staticmethod
    def _lock_notices(j: dict) -> list[str]:
        """fp.lock_notices: a locked lock whose words the job's prompt lacks. A notice, never a gate."""
        try:
            return fp.lock_notices(j["L"], j["jb"])
        except Exception:
            log.exception("the lock notices of %s could not be read", j["jb"].get("id"))
            return []

    @staticmethod
    def _check_size(ups: list[dict]) -> str:
        return f"{size_text(sum(u['bytes'] or 0 for u in ups))} uploaded" if ups else "nothing uploaded"

    def check_facts(self, project: str, job) -> dict:
        """What the paid check (the runner's dry run) of this job would upload, and the job's send facts and gate, read
        offline: nothing runs. {job, route, uploads: [{kind, path, bytes, exists}], upload_count, upload_bytes,
        sends, gate: {ok, line}, notices; mark (shown_mark: the press sends it back); usd, usd_source (the price on file, null with none), budget (fp.film_budget at
        that price), time and check_time (what past takes and past checks took), and _asks: target, seconds, res, by_hand}. {job, write, gate} alone when the
        job's generated files are out of date (write: true) or cannot be written (gate.line says why)."""
        try:
            pdir = self._pdir(project)
            stuck, write = self._package_state(pdir, job)
            if stuck or write:  # the page writes them (package.write) and asks again
                return {"job": job, "write": write, "gate": {"ok": not stuck, "line": "; ".join(stuck)}}
            j = self._job(pdir, job)
            ups = self._uploads(j) if sends_.ROUTES[j["route"]].dry_quote else []  # else the check only looks at them
            g = self._job_gate(pdir, j["dir"])
            usd, source = takes.price_on_file(j["spec"])
            g["notices"] = [*self._no_key(j), *(g.get("notices") or [])]
            return {"usd": usd, "usd_source": source, "budget": fp.film_budget(j["L"], j["jb"]["id"], usd),
                    "time": self.time_said("paid", self._paid_size(j)),
                    "check_time": self.time_said("check", self._check_size(ups)),
                    "job": j["jb"]["id"], "route": j["route"], **self._asks(j), "grade": fp.job_grade(j["jb"]), "uploads": ups,
                    "upload_count": len(ups), "upload_bytes": sum(u["bytes"] or 0 for u in ups),
                    "upload_size": size_text(sum(u["bytes"] or 0 for u in ups)),
                    "mark": self.shown_mark(j), "lock_notices": self._lock_notices(j), **g}
        except RunError:
            raise
        except Exception:
            log.exception("check facts %s %s failed", project, job)
            raise RunError(500, "the take's send facts could not be read")

    def _no_key(self, j: dict) -> list[str]:
        """The line that says the provider's key is not on this PC (only whether it is there is looked at), or nothing."""
        provider = sends_.ROUTES[j["route"]].provider
        if self.runner != "live" or os.environ.get(provider.key_env, "").strip() or provider.key_file.is_file():
            return []
        return [f"{provider.name}'s key is missing, and nothing starts without it: add it under Settings, Tools and keys"]

    @staticmethod
    def _hashes(j: dict) -> dict:
        return {k: sha1(p) for k, p in j["files"].items()}

    # ------------------------------------------------------------------ what a press was shown

    @classmethod
    def shown_mark(cls, j: dict) -> dict:
        """Everything a paid take of the job sends (fp.run_mark). The page gets it with what it shows, and the press sends
        it back: not_as_shown names what is not as shown."""
        return fp.run_mark(j["dir"], j["route"], j["spec"], {n: (j["files"][n], sha) for n, sha in cls._hashes(j).items()
                                                             if n != "job.json"})

    @staticmethod
    def not_as_shown(mark, now: dict) -> list[str]:
        """What is not as the page showed it (mark: the one it got), in words; mark None: the page has shown nothing yet."""
        if mark is None:
            return []
        if not isinstance(mark, dict) or len(mark) > 300 or not all(
                isinstance(k, str) and len(k) <= 400 and isinstance(v, str) for k, v in mark.items()):
            raise RunError(400, "what this page shows could not be read: reload the page")
        return [f"{k} {'changed' if k in mark else 'was added'}" for k, v in now.items() if mark.get(k) != v] + [
            f"{k} is no longer sent" for k in mark if k not in now]

    def _has_take(self, j: dict) -> bool:
        if j["jb"]["takes"]:
            return True
        try:
            entries = takes.logged(takes.merged(takes.read_log(j["pdir"])))
        except takes.UserError:
            return True  # a log that does not read: ask for the change rather than guess a first take
        return bool(takes.job_entries(entries, j["jb"]["id"]))

    def _requests(self, pdir: Path, L: fp.Ledger | None, include_live: bool) -> list[tuple[str, store.PaidRequest]]:
        """(job, request) of every paid request of the world's jobs. The one a run of this desk is making is left out."""
        L = L or self._ledger(pdir)
        live = set() if include_live else {(m.get("job"), m.get("file_n")) for path in marker_paths(pdir) if usable(m := read_marker(path))}
        jobs_dir, out = (pdir / "jobs").resolve(), []
        try:
            known = store.ledgered(L.data, pdir)
            for sc in fp.scenes_in_order(L.data):
                for jb in sc.get("jobs", []):
                    jid = jb.get("id")
                    if not isinstance(jid, str) or not NAME_RE.fullmatch(jid):
                        continue
                    jdir = pdir / "jobs" / jid
                    if jdir.is_symlink() or not jdir.is_dir() or jdir.resolve().parent != jobs_dir:
                        continue
                    out += [(jid, r) for r in store.of_job(jdir, known) if (jid, r.take) not in live]
        except OSError:
            log.exception("the paid requests of %s could not be told", pdir.name)
            raise RunError(409, "which paid requests are open here could not be read")
        return out

    def _unfinished(self, pdir: Path, L: fp.Ledger | None = None, include_live: bool = False) -> list[dict]:
        """Requests whose result the ledger does not hold: `on_disk` false when only take_N.json is there (fetch it
        with the runner), true when take_N.mp4 is there too (register it). The take a live run is making is left out.
        `original`: the world that sent it, when this one was opened from that one's archive; it is fetched there only."""
        return [{"job": jid, "take": r.take, "request_id": r.id, "on_disk": r.state == store.FETCHED,
                 **({"original": r.away} if r.away else {})}
                for jid, r in self._requests(pdir, L, include_live)
                if r.state in (store.ANSWERED, store.FAILED, store.FETCHED) and REQUEST_RE.fullmatch(r.id)]

    def _unanswered(self, pdir: Path, L: fp.Ledger | None = None, include_live: bool = False) -> list[dict]:
        """The paid requests of a world that are open (fp.open_request, and their job). The one a run of this desk is asking for
        now is left out."""
        return [{"job": jid, **fp.open_request(r)} for jid, r in self._requests(pdir, L, include_live) if r.open]

    @staticmethod
    def _seen_id(pdir: Path, u: dict) -> str | None:
        """The provider's id of an open request, when its record or the log of its run holds it."""
        rid, jdir = u["request_id"], pdir / "jobs" / u["job"]
        if u["unread"]:
            return None
        try:
            asked = store.one(jdir, u["take"]).file.stat().st_mtime
            for f in (pdir / "takes" / "runs").glob(f"{u['job']}_take*.log") if not rid else ():
                # an older log is of a run before it: a number is used again when its record was set aside
                hit = [m[1] for m in SUBMITTED.finditer(f.read_bytes()) if int(m[2]) == u["take"]] if f.stat().st_mtime > asked - 1 else []
                rid = hit[-1].decode("ascii", "replace") if hit else rid
            return rid if rid and REQUEST_RE.fullmatch(rid) and not fp.request_held(jdir, rid) else None
        except Exception:  # it only fills in a field
            log.exception("the id of an open request of %s could not be looked up", pdir.name)
            return None

    def _not_made(self, project: str, job, take) -> dict:
        """The director looked at the provider's page: this request was not made. It is closed (a damaged record is set aside),
        and the job runs again."""
        if in_panel():
            raise RunError(403, IN_PANEL)
        pdir = self._pdir(project)
        with self._op:
            self._reconcile()
            with self._lock_for(pdir.name):
                j = self._job_folder(pdir, job)
                try:
                    if not any((u["job"], u["take"]) == (job, take) for u in self._unanswered(pdir, j["L"])) \
                            or not fp.clear_unanswered(j["dir"], take):
                        raise RunError(409, NOT_OPEN)
                except fp.UserError as e:  # its run still waits, or its record cannot be opened now
                    raise RunError(409, str(e))
        return {"ok": True}

    def _no_unfinished(self, j: dict) -> None:
        """Refuses a new take of the job while an earlier request of it is not settled."""
        for u in self._unanswered(j["pdir"], j["L"]):
            if u["job"] == j["jb"]["id"]:
                raise RunError(409, u["said"] if u["running"] or u["unread"] == "held" else f"{u['said']} {NOT_MADE}")
        hits = [u for u in self._unfinished(j["pdir"], j["L"]) if u["job"] == j["jb"]["id"] and not u.get("original")]
        if hits:
            raise RunError(409, ON_DISK if any(u["on_disk"] for u in hits) else UNFETCHED)

    @staticmethod
    def _going(m: dict) -> str | None:
        """What a render slot's marker is making: its job, or the library entry of a still."""
        return m["job"] if isinstance(m.get("job"), str) else m["key"].replace(":", " ") if isinstance(
            m.get("key"), str) else None

    def _in_the_way(self, pdir: Path | None, phase: str, job=None, mine: str | None = None) -> tuple[Path, dict] | None:
        """(its project, its marker) of what keeps a run of this kind from starting, or None. As many go together as the director lets
        (places); never two of one take, and never two on this PC. A marker that does not read keeps everything waiting.
        mine: the run whose own marker is there already."""
        others = [(d, m) for d, m in self._present() if mine is None or m.get("run_id") != mine]
        for d, m in others:
            if (not usable(m) or phase in ON_THIS_PC and m["phase"] in ON_THIS_PC
                    or job is not None and (d, m.get("job")) == (pdir, job)):
                return d, m
        return others[0] if len(others) >= self.places() else None

    def _refuse_if_busy(self, pdir: Path, phase: str, job=None) -> None:
        found = self._in_the_way(pdir, phase, job)
        if found:
            raise RunError(409, f"a run is going for {self._going(found[1]) or 'another take'}")
