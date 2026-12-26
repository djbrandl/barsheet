"""Review on arrival: the desk sends what the director added to a film whose switch is on (../arrivals.py says what that is),
one at a time, through the same dry run, the same slot and the same runner as the item's own Review with Gemini button.

What was tried is kept in <world>/takes/runs/arrivals.json before anything starts, so nothing is sent twice: not after a
failure, not after a desk that closed. The same file keeps what was handed to Gemini's tool, when and what came of it, for the
film's page, also once the switch is off. The queue stops, and says so on the film's page, when the tool has no sign-in, when the
plan's quota is used up, when the tool reports credit use, when the director stops a review, when the end of one is not known, or
after two failures in a row; one that Gemini turned away for the moment goes again by itself after a while (LATER_MIN). The director's Go on starts it again. It stands back while a Claude turn runs in that world, while the director reads
a review's files before starting it, and while the tool may spend paid credits. One desk at a time works a world's row.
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
from film_production.core import files as files_

log = logging.getLogger("film_desk.arrivals")
LOOK_S = 5
FILE = "takes/runs/arrivals.json"
STOPS = ("signin", "quota", "credits")  # another try would end the same way
TURNED = "Gemini turned it away for the moment."
LATER_MIN = (5, 15, 45)  # minutes until one that was turned away for the moment goes again, by how often in a row; then it stops
ENDED = ("done", "unregistered")  # the report is written
HALTS = {"stopped": "You stopped the last one.", "lost": "How the last one ended is not known."}  # and these stop the row too
FAILURES = 2  # in a row
LOST = "The desk closed while it was going, and how it ended is not known. It is not sent again by itself."
ELSEWHERE = "Another desk on this PC has these reviews"
BROKEN = ("The desk cannot read its list of what it sent, so it sends nothing. Go on starts a new list. What you added before that "
          "may have been sent already, so it is not sent; what you add after it is.")
UNKNOWN = "It may have been sent already, so it is not sent again by itself."


class Broken(Exception):
    """The record is there and is not what the desk wrote."""


class Arrivals:
    def __init__(self, manager, runs):
        self.m, self.runs = manager, runs  # the manager, and the module it is from (runs.py)
        self.quotes: dict[str, dict] = {}  # its own: a review the director prepares keeps its quote
        self.turn = lambda world: False  # whether a Claude turn runs in this world (server.py says)
        self._read: dict[str, tuple] = {}  # world -> (the ledger's stamp, {film: what arrived and waits})
        self._said: dict[str, dict] = {}  # world -> what the page is told
        self._rows: dict[str, fp.FileLock] = {}  # world -> its row, held while a review this desk started from it goes
        self._guard = threading.Lock()

    def watch(self) -> None:
        t = threading.Thread(target=self._loop, name="review-arrivals", daemon=True)
        t.start()
        self.m._threads.append(t)

    def _loop(self) -> None:
        try:
            review_run.clear_folders()  # what a review left that was ended while no desk ran
        except OSError:
            log.exception("the temp folders of ended reviews")
        while not self.m._stop.wait(LOOK_S):
            self.look()

    def close(self) -> None:
        """This desk ends: another may take its rows on."""
        while self._rows:
            self._rows.popitem()[1].release()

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
        """The director's press after a stop, for whichever desk has the row."""
        f = self._beside(project, ".go-on")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch()
        with self._guard:
            if project in self._said:
                self._said[project] = {**self._said[project], "stopped": None}
        return {"ok": True}

    def _beside(self, project: str, suffix: str) -> Path:
        """In the projects folder, not in the world's: an open file there would keep its folder from being moved."""
        return self.m.root / arrivals.GOES / (project + suffix)

    # ------------------------------------------------------------------ one world
    def _films(self, pdir: Path) -> dict[str, list[dict]]:
        """{film: what arrived in it and still waits for its facts}, for the films whose switch is on."""
        st = (pdir / fp.LEDGER).stat()
        stamp = (st.st_mtime_ns, st.st_size, os.stat(pdir).st_ino)  # a folder put in this one's place is another
        seen = self._read.get(pdir.name)
        if seen is None or seen[0] != stamp:
            data = self.m._ledger(pdir).data
            films = {f["id"]: [a for a in arrivals.arrived(data, f, pdir) if arrivals.waits(data, a)]
                     for f in data.get("films") or [] if arrivals.since(data, f, pdir) is not None}
            seen = self._read[pdir.name] = (stamp, films)
        return seen[1]

    def _world(self, pdir: Path) -> None:
        """One desk at a time works a world's row. It keeps the row while a review from it goes, so that the desk that
        settles a review is the one that saw it end."""
        name, films = pdir.name, self._films(pdir)
        if not films and not (pdir / FILE).exists():
            with self._guard:
                self._said.pop(name, None)
            self._beside(name, ".go-on").unlink(missing_ok=True)
            return
        if name not in self._rows:
            row = fp.FileLock(self._beside(name, ".lock"))
            row.path.parent.mkdir(parents=True, exist_ok=True)
            if not row.acquire(0):
                try:
                    self._tell(pdir, films, self._load(pdir), ELSEWHERE)
                except Broken:
                    pass  # the desk that has the row says so
                return
            self._rows[name] = row
        going = False
        try:
            going = self._round(pdir, films)
        finally:
            if not going:
                self._rows.pop(name).release()

    def _round(self, pdir: Path, films: dict) -> bool:
        """Whether a review this row started goes when the round is over."""
        go_on = self._beside(pdir.name, ".go-on")
        again = go_on.exists()
        try:
            rec = self._load(pdir)
        except Broken:
            if not again:
                with self._guard:
                    self._said[pdir.name] = {"films": {f: {"waiting": [a["key"] for a in xs], "going": None, "left": [], "sent": []}
                                                       for f, xs in films.items()}, "stopped": BROKEN, "held": None, "tool": True}
                return False
            rec = self._set_aside(pdir, films)
        if again:
            rec["stopped"], rec["failures"], rec["turned"], rec["not_before"] = None, 0, 0, None
            self._save(pdir, rec)
            go_on.unlink(missing_ok=True)
        if rec["going"] and self._end(pdir, rec):
            films = self._films(pdir)  # the report it left
        waiting = [{**a, "film": f} for f, xs in films.items() for a in xs if a["id"] not in rec["tried"]]
        held = None  # nothing is tried while it is held, so nothing is lost: it waits
        if waiting and not rec["going"]:
            held = gemini_tool.not_now() or self._later_words(rec) or self._holds(pdir)
        self._tell(pdir, films, rec, held)
        if rec["going"] or rec["stopped"] or held or not waiting or not self._able():
            return rec["going"] is not None
        self._send(pdir, rec, min(waiting, key=lambda a: a["date"]))
        self._tell(pdir, self._films(pdir), rec)
        return rec["going"] is not None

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

    def _able(self) -> bool:
        return not self.runs.in_panel() and self.m.reviewer_kind() != "none"

    @staticmethod
    def _later_words(rec: dict) -> str | None:
        left = (rec["not_before"] or 0) - time.time()
        if left <= 0:
            return None
        n = max(1, round(left / 60))
        return f"Gemini turned the last one away for the moment, and it goes again by itself in {n} minute{'' if n == 1 else 's'}"

    def _holds(self, pdir: Path) -> str | None:
        """What a review waits for now, or None. The same that refuses the director's own press, and their own review."""
        if self.turn(pdir.name):
            return "A conversation is running, and nothing is uploaded until it ends"
        with self.m._guard:
            q = self.m._review_quotes.get(pdir.name)
        if q is not None and time.monotonic() < q["expires"]:
            return "A list of what would go to Gemini is open. This goes on once you send it or close it, or after 10 minutes"
        if self.runs.read_marker(self.runs.review_marker_path(pdir)) is not None:
            return "Another review is going"
        return "An archive of this world is being made" if fp.archiving(pdir) else None

    def _send(self, pdir: Path, rec: dict, a: dict) -> None:
        try:
            q = self.m._review_prepare(pdir.name, a["key"], None, "review", self.quotes, [f"--arrival={a['film']}"])
        except self.runs.RunError as e:
            if not self._later(e):
                self._tried(pdir, rec, a, (e.lines or [str(e)])[0])
            return
        if not arrivals.covers(a["path"], q["files"][0]["name"]):
            self._tried(pdir, rec, a, "A review of this shot reads its board, not this picture.")
            return
        # the switch, the item and what holds it back as they are now, not as they were before the dry run
        if self._holds(pdir) or not any(a["id"] == x["id"] for xs in self._films(pdir).values() for x in xs):
            return
        rec["going"] = {**a, "run": None}
        self._save(pdir, rec)
        try:
            run = self.m._review_start(pdir.name, q["quote"], self.quotes)["run"]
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
        turned = state == "turned" and rec["turned"] < len(LATER_MIN)
        if turned:
            said = TURNED  # it goes again by itself: nothing here is for the director to press
        what = self._handed(pdir, g)
        if what is not None:
            rec["sent"].append({"id": g["id"], "key": g["key"], "film": g.get("film") or "", "at": g.get("at") or self.runs.utc(),
                                "what": what, "said": None if arrivals.reported(self.m._ledger(pdir).data, g) else said})
        # switched off, ruled or moved while it was made ready: nothing went wrong, and it waits no more
        over = state == "refused" and g["id"] not in {a["id"] for xs in self._films(pdir).values() for a in xs}
        kept = state in ENDED or (state == "credits" and arrivals.reported(self.m._ledger(pdir).data, g))
        rec["not_before"] = time.time() + 60 * LATER_MIN[rec["turned"]] if turned else None
        rec["turned"] = rec["turned"] + 1 if turned else 0
        rec["failures"] = 0 if state in ENDED else rec["failures"] + (not turned and not over)
        if state in STOPS or state in HALTS or (state == "turned" and not turned) or rec["failures"] >= FAILURES:
            rec["stopped"] = {"why": state, "said": HALTS.get(state, said), "at": self.runs.utc()}
        if kept or not over and state not in (*STOPS, "turned"):  # what met a used-up quota or no sign-in was not read: it goes again after Go on
            rec["tried"][g["id"]] = {"said": None if kept else said, "at": self.runs.utc()}
        self._save(pdir, rec)
        return True

    @staticmethod
    def _handed(pdir: Path, g: dict) -> str | None:
        """What the run handed to Gemini's tool ("2 files, 1.4 MB", and what stayed here and why; "" when its log
        is gone), or None: nothing left this PC."""
        try:
            text = (pdir / g["log"]).read_text(encoding="utf-8", errors="replace")
        except (OSError, KeyError, TypeError):
            return ""
        lines = text.splitlines()
        lines = lines[max((i for i, x in enumerate(lines) if x == "sends:"), default=0):]  # past the request's own words
        handed = next((x[len(review_run.HANDED):].strip() for x in reversed(lines) if x.startswith(review_run.HANDED)), None)
        return handed and "; ".join([handed, *(x.strip() for x in lines if x.startswith("  not sent: "))])

    # ------------------------------------------------------------------ the record
    def _set_aside(self, pdir: Path, films: dict) -> dict:
        """A new record in place of one that cannot be read, which is kept beside it. Everything here by now counts as tried."""
        f, k = pdir / FILE, 1
        while (to := f.with_name(f"arrivals_unread_{k}.json")).exists():
            k += 1
        files_.move_new(f, to)
        return self._load(pdir) | {"tried": {a["id"]: {"said": UNKNOWN, "at": self.runs.utc()} for xs in films.values() for a in xs}}

    @staticmethod
    def _load(pdir: Path) -> dict:
        empty = {"tried": {}, "going": None, "stopped": None, "failures": 0, "sent": [], "turned": 0, "not_before": None}
        try:
            got = json.loads((pdir / FILE).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty
        except ValueError:
            raise Broken
        if (not isinstance(got, dict) or not isinstance(got.get("tried"), dict)
                or not all(isinstance(x, dict) and "said" in x for x in got["tried"].values())
                or not (got.get("going") is None or (isinstance(got["going"], dict) and {*"id key path date run".split()} <= set(got["going"])))
                or not (got.get("stopped") is None or (isinstance(got["stopped"], dict) and isinstance(got["stopped"].get("said"), str)))
                or not isinstance(got.get("failures"), int) or not isinstance(got.setdefault("turned", 0), int)
                or not isinstance(got.setdefault("not_before", None), (int, float, type(None)))
                or not isinstance(got.setdefault("sent", []), list)
                or not all(isinstance(x, dict) and isinstance(x.get("film"), str) for x in got["sent"])):
            raise Broken
        return got

    @staticmethod
    def _save(pdir: Path, rec: dict) -> None:
        f = pdir / FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        files_.swap_in(f, files_.as_json(rec))
