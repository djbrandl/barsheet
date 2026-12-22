"""Review on arrival: the desk sends what the director added to a film whose switch is on (../arrivals.py says what that is),
one at a time, through the same dry run, the same slot and the same runner as the item's own Review with Gemini button.

What was tried is kept in <world>/takes/runs/arrivals.json before anything starts, so nothing is sent twice: not after a
failure, not after a desk that closed. The same file keeps what was handed to Gemini's tool, when and what came of it, for the
film's page, also once the switch is off. The queue stops, and says so on the film's page, when the tool has no sign-in, when the
plan's quota is used up, when the tool reports credit use, or after two failures in a row; the director's Go on starts it
again. It stands back while the director reads a review's files before starting it, and while the tool may spend paid credits.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

import arrivals
import fp
import gemini_tool
import review_run

log = logging.getLogger("film_desk.arrivals")
LOOK_S = 5
FILE = "takes/runs/arrivals.json"
STOPS = ("signin", "quota", "credits")  # another try would end the same way
ENDED = ("done", "unregistered")  # the report is written
FAILURES = 2  # in a row
LOST = "The desk closed while it was going. It is not sent again by itself."


class Arrivals:
    def __init__(self, manager, runs):
        self.m, self.runs = manager, runs  # the manager, and the module it is from (runs.py)
        self.quotes: dict[str, dict] = {}  # its own: a review the director prepares keeps its quote
        self._read: dict[str, tuple] = {}  # world -> (the ledger's stamp, {film: what arrived and waits})
        self._said: dict[str, dict] = {}  # world -> what the page is told
        self._go_on: set[str] = set()
        self._guard = threading.Lock()

    def watch(self) -> None:
        t = threading.Thread(target=self._loop, name="review-arrivals", daemon=True)
        t.start()
        self.m._threads.append(t)

    def _loop(self) -> None:
        while not self.m._stop.wait(LOOK_S):
            self.look()

    def look(self) -> None:
        """One round: each world starts at most one review."""
        for pdir in self.m._projects():
            if not (pdir / fp.LEDGER).is_file():
                continue
            try:
                self._world(pdir.resolve())
            except Exception:
                log.exception("reviews on arrival in %s", pdir.name)

    def said(self, project: str) -> dict | None:
        with self._guard:
            return self._said.get(project)

    def go_on(self, project: str) -> dict:
        """The director's press after a stop."""
        with self._guard:
            self._go_on.add(project)
            if project in self._said:
                self._said[project] = {**self._said[project], "stopped": None}
        return {"ok": True}

    # ------------------------------------------------------------------ one world
    def _films(self, pdir: Path) -> dict[str, list[dict]]:
        """{film: what arrived in it and still waits for its facts}, for the films whose switch is on."""
        st = (pdir / fp.LEDGER).stat()
        stamp = (st.st_mtime_ns, st.st_size)
        seen = self._read.get(pdir.name)
        if seen is None or seen[0] != stamp:
            data = self.m._ledger(pdir).data
            films = {f["id"]: [a for a in arrivals.arrived(data, f, pdir.name) if arrivals.waits(data, a)]
                     for f in data.get("films") or [] if arrivals.since(data, f, pdir.name) is not None}
            seen = self._read[pdir.name] = (stamp, films)
        return seen[1]

    def _world(self, pdir: Path) -> None:
        films, rec = self._films(pdir), self._load(pdir)
        if not films and rec["going"] is None and not rec["sent"]:
            with self._guard:
                self._said.pop(pdir.name, None)
                self._go_on.discard(pdir.name)
            return
        with self._guard:
            again = pdir.name in self._go_on
            self._go_on.discard(pdir.name)
        if again:
            rec["stopped"], rec["failures"] = None, 0
            self._save(pdir, rec)
        if rec["going"] and self._end(pdir, rec):
            films = self._films(pdir)  # the report it left
        waiting = [{**a, "film": f} for f, xs in films.items() for a in xs if a["id"] not in rec["tried"]]
        held = gemini_tool.credits_refusal() if waiting else None  # nothing is tried, so nothing is lost: it waits
        self._tell(pdir, films, rec, held)
        if rec["going"] or rec["stopped"] or held or not waiting or not self._free(pdir):
            return
        self._send(pdir, rec, min(waiting, key=lambda a: a["date"]))
        self._tell(pdir, self._films(pdir), rec)

    def _tell(self, pdir: Path, films: dict, rec: dict, held: str | None = None) -> None:
        now = rec["going"] and rec["going"]["id"]
        out = {f: {"waiting": [a["key"] for a in xs if a["id"] not in rec["tried"] and a["id"] != now],
                   "going": next((a["key"] for a in xs if a["id"] == now), None),
                   "left": [{"key": a["key"], "said": rec["tried"][a["id"]]["said"]} for a in xs
                            if a["id"] in rec["tried"] and rec["tried"][a["id"]]["said"]],
                   "sent": [{k: x.get(k) for k in ("key", "at", "what", "said")} for x in reversed(rec["sent"]) if x["film"] == f]}
               for f, xs in {**{x["film"]: [] for x in rec["sent"]}, **films}.items()}
        with self._guard:
            self._said[pdir.name] = {"films": out, "stopped": rec["stopped"] and rec["stopped"]["said"],
                                     "held": held, "tool": self.m.reviewer_kind() != "none"}

    def _free(self, pdir: Path) -> bool:
        """Whether a review may start now: the tool is here, no review goes, the director prepares none, no archive is made."""
        with self.m._guard:
            q = self.m._review_quotes.get(pdir.name)
        return (not self.runs.in_panel() and self.m.reviewer_kind() != "none" and (q is None or time.monotonic() >= q["expires"])
                and self.runs.read_marker(self.runs.review_marker_path(pdir)) is None and not fp.archiving(pdir))

    def _send(self, pdir: Path, rec: dict, a: dict) -> None:
        try:
            q = self.m._review_prepare(pdir.name, a["key"], None, "review", self.quotes)
        except self.runs.RunError as e:
            if not self._later(e):
                self._tried(pdir, rec, a, " ".join([str(e), *(e.lines or [])[:1]]))
            return
        if not arrivals.covers(a["path"], q["files"][0]["name"]):
            self._tried(pdir, rec, a, "A review of this shot reads its board, not this picture.")
            return
        # the switch, the item and the director's own review as they are now, not as they were before the dry run
        if not self._free(pdir) or not any(a["id"] == x["id"] for xs in self._films(pdir).values() for x in xs):
            return
        rec["going"] = {**a, "run": None}
        self._save(pdir, rec)
        try:
            run = self.m._review_start(pdir.name, q["quote"], self.quotes, [f"--arrival={a['film']}"])["run"]
        except Exception as e:
            rec["going"] = None
            if isinstance(e, self.runs.RunError) and self._later(e):
                self._save(pdir, rec)
                return
            log.exception("review on arrival of %s in %s", a["key"], pdir.name)
            self._tried(pdir, rec, a, "The review could not be started.")
            return
        rec["going"] |= {"run": run["id"], "at": run["started"], "log": run["log"]}
        self._save(pdir, rec)

    def _later(self, e) -> bool:
        return e.code in (403, 410) or str(e) in (self.runs.REVIEW_BUSY, fp.ARCHIVING)

    def _tried(self, pdir: Path, rec: dict, a: dict, said: str | None) -> None:
        rec["tried"][a["id"]] = {"said": said, "at": self.runs.utc()}
        self._save(pdir, rec)

    def _end(self, pdir: Path, rec: dict) -> bool:
        """Settle the review that was going. False while it still goes."""
        self.m._reconcile()
        g = rec["going"]
        with self.m._guard:
            run = self.m._snapshot(self.m._review_runs.get(pdir.name))
        mine = run is not None and (run["id"] == g["run"] or (g["run"] is None and run.get("key") == g["key"]))
        marker = self.runs.read_marker(self.runs.review_marker_path(pdir))
        if (mine and run["state"] == "running") or (marker is not None and marker.get("key") == g["key"]):
            return False
        state, said = (run["state"], run["outcome"]) if mine else ("lost", LOST)
        if not mine and arrivals.reported(self.m._ledger(pdir).data, g):
            state = "done"
        rec["going"] = None
        what = self._handed(pdir, g)
        if what is not None:
            rec["sent"].append({"id": g["id"], "key": g["key"], "film": g.get("film"), "at": g.get("at") or self.runs.utc(),
                                "what": what, "said": None if arrivals.reported(self.m._ledger(pdir).data, g) else said})
        kept = state in ENDED or (state == "credits" and arrivals.reported(self.m._ledger(pdir).data, g))
        rec["failures"] = 0 if state in ENDED else rec["failures"] + 1
        if state in STOPS or rec["failures"] >= FAILURES:
            rec["stopped"] = {"why": state, "said": said, "at": self.runs.utc()}
        if kept or state not in STOPS:  # what met a used-up quota or no sign-in was not read: it goes again after Go on
            rec["tried"][g["id"]] = {"said": None if kept else said, "at": self.runs.utc()}
        self._save(pdir, rec)
        return True

    @staticmethod
    def _handed(pdir: Path, g: dict) -> str | None:
        """What the run handed to Gemini's tool ("2 files, 1.4 MB"; "" when its log is gone), or None: nothing left this PC."""
        try:
            text = (pdir / g["log"]).read_text(encoding="utf-8", errors="replace")
        except (OSError, KeyError, TypeError):
            return ""
        return next((x[len(review_run.HANDED):].strip() for x in reversed(text.splitlines()) if x.startswith(review_run.HANDED)), None)

    # ------------------------------------------------------------------ the record
    @staticmethod
    def _load(pdir: Path) -> dict:
        empty = {"tried": {}, "going": None, "stopped": None, "failures": 0, "sent": []}
        try:
            got = json.loads((pdir / FILE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty
        if (not isinstance(got, dict) or not isinstance(got.get("tried"), dict)
                or not all(isinstance(x, dict) and "said" in x for x in got["tried"].values())
                or not (got.get("going") is None or (isinstance(got["going"], dict) and {*"id key path date run".split()} <= set(got["going"])))
                or not (got.get("stopped") is None or (isinstance(got["stopped"], dict) and isinstance(got["stopped"].get("said"), str)))
                or not isinstance(got.get("failures"), int)
                or not isinstance(got.setdefault("sent", []), list)
                or not all(isinstance(x, dict) and isinstance(x.get("film"), str) for x in got["sent"])):
            raise ValueError(f"{FILE} is not what the desk wrote: nothing is sent until it is put right or deleted")
        return got

    @staticmethod
    def _save(pdir: Path, rec: dict) -> None:
        f = pdir / FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, f)
