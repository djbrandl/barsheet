"""The ledger itself: read, checked, brought up to date and saved, its version slots, and what each picture and text in use is made from."""
from __future__ import annotations

import contextlib
import copy
import json
import os
import re
import sys
from pathlib import Path

from film_production.core import base, cut, cuts, files as files_, film_format, guises, idents, model, paid, shelf, sources
from film_production.core import money as money_, rows as rows_, said as said_
from film_production.desk import assumed  # pure: how a text's beats are told apart
from film_production.ledger.shotlist import parse_plan_shots, sibling
from film_production.ledger.words import (
    DIR_KINDS, FILE_KINDS, FILM_KINDS, FILM_SCOPE, FROM_QUEUE, GUIDE_RUNGS, IGNORED_FILES, KINDS, KIND_SAID, LADDER, LEDGER, LedgerError, OLD_SCHEMAS, OWN, PLAIN,
    PROJECT, QUEUE_MARK, REF_KINDS, SCHEMA, UserError, _retry, actor, file_sha1, holds_a_key, is_key_file, now, posix, project_dir, refusal, the_tool)


class Ledger:
    def __init__(self, ref: str):
        if not ref.strip():
            raise UserError("empty project name")
        self.ref = ref
        self.dir = project_dir(ref)
        self.path = self.dir / LEDGER
        self.data: dict = {}
        self.migrated: list[str] = []
        self.text: str | None = None  # the file as it was read: what a save is compared with
        self.outside: money_.Beside | None = None  # what is paid for beside the ledger, read once per load
        self.copies: dict | None = None  # what kept_copy read of the backups, once per load
        self.makers: dict | None = None  # what the history tells of who made a property (model.told_by), once per load
        self.laid: dict[str, tuple] = {}  # {scene: what its 3D scene was laid out from} (clip_origin.of), once per load
        self.marks: dict[str, str] = {}  # {a beat's words: how its file stores them}, for the rows read in this command
        self.unmarked: list[dict] = []  # the scripts from before their lines were rows (said.migrate); the first save writes them
        self.made: set = set()  # (id(entry), key) of the properties this command itself says the maker of

    @property
    def cli(self) -> str:
        """The project as it should be typed in a suggested command."""
        return f'"{self.ref}"' if " " in self.ref else self.ref

    def load(self) -> "Ledger":
        if not self.path.is_file():
            raise LedgerError(f"no ledger at {posix(self.path)}; run fp init")
        try:
            self.text = _retry(lambda: self.path.read_text(encoding="utf-8"), 3.0)
            data = idents.ledger(self.text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise LedgerError(f"ledger corrupt: {posix(self.path)}: {e}")
        check_shape(data, self.path)
        pass_over_rejected(data)
        self.migrated = migrate(data, self)  # read-only commands never write; the first save writes v3 and logs this
        derive_status(data)  # in memory: an older ledger's stored status followed an older ladder
        self.data = data
        self.unmarked = said_.migrate(data, lambda x: _script_bytes(self, x), lambda raw, was: as_held(self, raw, was))
        self.outside = self.copies = self.makers = None
        self.laid = {}
        return self

    def kept_copy(self, save: dict, path: str) -> Path | None:
        """The copy of a file that a save (an entry of history) deleted or wrote over; None when it is not kept."""
        if self.copies is None:
            self.copies = {(r["n"], r["at"], f.get("path")): backups.home(self.dir) / "removed" / r["id"] / f["kept"]
                           for r in backups.kept(self.dir) for f in r["files"] if f.get("kept")}
        copy_ = self.copies.get((save["n"], save["date"], path))
        return copy_ if copy_ is not None and copy_.is_file() else None

    def save(self, *events: str, reverts: int | None = None, deletes: list[str] = (),
             writes: list[tuple[str, bytes]] = (), outside: "sessions.Outside | None" = None, recorded: bool = True, same_words: bool = False) -> None:
        """Write the ledger with its events. The events of one save share its number n and who made it; the first one
        holds what the save changed (changes.py), which is what fp history shows and fp revert undoes. deletes: the files
        the caller deletes once this is saved; they are copied to the backups first. writes: files of the world written
        with it, (path as the ledger has it, what it holds): one that is there is copied to the backups first too, and
        put back as it was when the ledger cannot be saved. outside: the write of the campaign file, the one file outside the
        world (sessions.Outside): the ledger is saved with the write marked as open, then the file is written, then the
        mark goes, so a write that is cut short is seen at the next look (sessions.mend). recorded: False for the
        conversion of a world (naming.convert), which keeps its own copy and is no change to undo. same_words: a text written here is
        no other text: what it was made from stays as it was noted."""
        if not base.is_held(self.dir / (LEDGER + ".lock"), mine=True):  # held by another thread of the desk is not held here
            # a read runs without the lock (main: READS), so a write that reached here unlocked is a bug in fp itself
            raise UserError(f"internal: a save of {posix(self.path)} without the ledger lock; nothing written")
        here = the_tool() if outside else None  # a paid runner loads this file by its path: it is no module there
        ledger_was = sessions.ready(here, self, outside) if outside else None
        stamp = now()
        self.data["updated"] = stamp
        log = self.data["log"]
        log += [{"date": stamp, "event": e} for e in self.migrated]
        self.migrated = []
        derive_status(self.data)
        entries = [{"date": stamp, "event": e, "n": len(log) + 1, "by": actor()}
                   for e in (*events, *([FROM_QUEUE] if events and QUEUE_MARK in os.environ else []))]
        was = self._as_read() if self.text is not None else None
        writes = [*writes, *self._marks_put(was, {p for p, _ in writes})]
        keep_numbers(self.data, was)
        cuts.keep(self.data, was)
        if was is not None and recorded:
            rough_stills.keep(self, check_ref_free)
        cut.keep_filmed(self.data, was, lambda sc, jb: _to_film(self, sc, jb))
        if reverts is None and not same_words:
            sources.keep(self.data, was)
        if was is not None and bin_days(was) != bin_days(self.data):
            self.data["bin_since"] = stamp  # what is kept already gets the whole new time from here on (backups.goes)
        changed = changes.diff(was, self.data) if entries and was is not None and recorded else []
        if changed and reverts is None and not same_words and model.stamp(self.data, changed, model.HAND if actor() == "director" else model.AI, self.made):
            changed = changes.diff(was, self.data)  # with who made what
        if changed:
            entries[0]["changes"] = copy.deepcopy(changed)  # what was there then, never the entries as they live on
        if entries and reverts is not None:
            entries[0]["reverts"] = reverts
        log += entries
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(LEDGER + ".tmp")  # what _write writes beside the ledger
        gone = changes.removed(was, self.data) if entries and was is not None else []
        written = [(p, abs_path(self, p).resolve(), raw) for p, raw in writes]
        was_there = {f: f.read_bytes() if f.is_file() else None for _, f, _ in written}
        same = {m["path"] for m in self.unmarked}  # it only gets its marks: it reads as it did
        self.unmarked = []
        over = [p for p, f, raw in written if was_there[f] is not None and not (p in same and idents.spelled(raw, self.data) == idents.spelled(was_there[f], self.data))] + ([outside.path] if outside else [])
        kept = self._keep_removed(gone, deletes, over, entries) if (gone or deletes or over) and recorded else None
        days, emptied, done, marked = bin_days(self.data), [], [], False
        try:
            if outside:
                sessions.open_mark(here, self, outside, kept, entries[0]["n"])
            if entries and days:  # what is past its time goes with this save, which says so
                emptied = backups.take(self.dir, days, self.data.get("bin_since"), sessions.needed(self.data))
            if emptied:
                log.append({"date": stamp, "event": f"emptied after {days} {'day' if days == 1 else 'days'}: "
                            + _kept_names([r for r, *_ in emptied]), "n": entries[0]["n"], "by": entries[0]["by"]})
            text = self._stored(was)
            for _, f, raw in written:
                f.parent.mkdir(parents=True, exist_ok=True)
                if was_there[f] is None:
                    files_.new(f, raw)
                elif not files_.swap_in(f, raw, was=was_there[f]):
                    raise refusal(CHANGED_SINCE)
                done.append((f, was_there[f], raw))
            self._write(text)
            if outside:
                marked = True
                sessions.write_over(here, self, outside, ledger_was)
        except sessions.CutShort as exc:  # the ledger keeps the open mark and the copy it names
            self.text = text
            for _, _, d in emptied:
                backups.drop(d)
            raise refusal(str(exc)) from exc
        except BaseException as exc:
            if marked and not isinstance(exc, UserError):
                raise  # ended in the middle of the write: the open mark and the copy it names stay
            left, newer = self._take_back(tmp, done, emptied)
            if kept and not left and not newer:
                backups.drop(kept)  # nothing was removed
            if left or newer:
                raise refusal("This could not be saved" + (
                    f", and the words before could not be put back into {', '.join(left)}, which holds the new ones now. The disk "
                    "may be full" if left else "") + "." + (
                    f" Another program saved {', '.join(newer)} meanwhile, so that is left as it is." if newer else "")
                    + (f" The words before are kept in {backups.PLACE}/{self.dir.resolve().name}/removed/{kept.name}."
                       if kept else "")) from exc
            if outside and isinstance(exc, OSError):
                raise refusal(sessions.NOT_SAVED) from exc
            raise
        self.text = text
        if outside:
            self.data.pop(sessions.OPEN, None)
            with contextlib.suppress(OSError):  # what the file holds says it was written: the next look takes the mark away
                self._write(done_text := self._stored(was))
                self.text = done_text
        for _, _, d in emptied:
            backups.drop(d)

    def _stored(self, was: dict | None) -> str:
        """The ledger as its file has it: the names of characters and places as ids (core/idents.py)."""
        return json.dumps(idents.stored(self.data, self.text, was, kept=self.marks), indent=2, ensure_ascii=False) + "\n"

    def _write(self, text: str) -> None:
        tmp = self.path.with_name(LEDGER + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        _retry(lambda: os.replace(tmp, self.path), 10.0)  # written beside, then swapped whole

    def _take_back(self, tmp: Path, wrote: list, emptied: list) -> tuple[list[str], list[str]]:
        """After a save that failed: the files, wrote as [(which, its words before or None, what this save wrote)], are what
        the ledger on disk says again. The half-written ledger goes first: on a full disk its room is what the words before
        need. (The files that still hold the new words, those another program saved since and that are left to it)."""
        left, newer = [], []
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        backups.give_back(emptied)
        for f, raw, mine in wrote:
            try:
                if f.exists() and f.read_bytes() != mine:
                    newer.append(store_path(self, f))
                    continue
                f.unlink(missing_ok=True) if raw is None else files_.swap_in(f, raw)
            except OSError:
                if raw is not None:
                    left.append(store_path(self, f))
        return left, newer

    def _keep_removed(self, gone: list[tuple], deletes: list[str], over: list[str], entries: list[dict]) -> Path:
        """Before a save that takes entries out or writes over a file: the ledger as it is, the names of the entries'
        files, and a copy of the files the caller deletes or the save writes over (backups.py). Every removal and every
        edit in place passes here, a revert's too. No copy, no removal and no edit."""
        edit = not gone and not deletes
        paths = [x["path"] for _, entry in gone for x in _files_of(entry)]
        paths += [p for name, entry in gone for p in _typed_files(name, entry)]
        going = {abs_path(self, p).resolve(): str(p) for p in (*deletes, *over)}
        files = {abs_path(self, p).resolve(): p for p in paths}
        try:
            return backups.keep(self.dir, [(p, f, f in going) for f, p in {**going, **files}.items()], {
                "at": entries[0]["date"], "by": entries[0]["by"], "n": entries[0]["n"],
                "said": [e["event"] for e in entries], **({"edit": True} if edit else {})}, archive_leaves(self, {**going, **files}))
        except OSError:
            if edit:
                raise refusal("The copy of the words this replaces could not be written, so nothing was changed. The disk "
                              "may be full, or a file may be open in another program.")
            raise refusal("The copy that is made before a removal could not be written, so nothing was removed. The disk "
                          "may be full, or a file may be open in another program.")

    def _marks_put(self, was: dict | None, taken: set) -> list[tuple[str, bytes]]:
        """The scripts from before their lines were rows get their marks with this save, which is none of its changes: [(path, bytes)] to write.
        taken: the files the save itself writes; such a one is read at the next load, unless it was read in just now."""
        todo = [m for m in self.unmarked if m["path"] not in taken]
        done = said_.put_marks(self.data, todo)
        if was is not None:
            said_.put_marks(was, done)
        if n := sum(m["now"] != m["was"] for m in done):
            self.data["log"].append({"date": self.data["updated"], "event": f"{said_.MIGRATED}{n} {'film' if n == 1 else 'films'} by their marks"})
        return [(m["path"], m["now"]) for m in done if m["now"] != m["was"]]

    def _as_read(self) -> dict:
        """The ledger as this command read it, in today's shape: a migration is not one of the save's changes."""
        data = idents.ledger(self.text, idents.names_of(self.data))  # told in the names of now: a new name is one change, in `names`
        check_shape(data, self.path)
        pass_over_rejected(data)
        migrate(data, self)
        return data


BIN_DAYS = 30  # how long what a removal or an edit in place took away is kept when the world does not say
BIN_MOST = 3650
BIN_NAMED = 20  # kept things a line names before it counts the rest


def bin_days(data) -> int | None:
    """The days a world keeps what was removed: 0 for good, None for a value that cannot be read (nothing is emptied)."""
    x = data.get("bin_days", BIN_DAYS)
    return x if type(x) is int and 0 <= x <= BIN_MOST else None


def kept_words(L: "Ledger", entry: dict) -> str | None:
    """Where a copy of the words a version was registered with is kept, for one whose file holds others: an edit in place
    that was cut off between the file and the ledger leaves it so, with no change to undo."""
    for r in backups.kept(L.dir):
        for f in r["files"]:
            if r["edit"] and f.get("kept") and f.get("path") == entry.get("path"):
                copy_ = backups.home(L.dir) / "removed" / r["id"] / f["kept"]
                if copy_.is_file() and file_sha1(copy_) == entry.get("sha1"):
                    return f"{backups.PLACE}/{L.dir.resolve().name}/removed/{r['id']}/{f['kept']}"
    return None


def _kept_names(rows: list[dict]) -> str:
    """What copies were kept of (rows of backups.kept), as the log line names them."""
    said = [plain_event(r["said"][0]) + (f" and {len(r['said']) - 1} more" if len(r["said"]) > 1 else "")
            + f" (change {r['n']})" + (f", with what was put in its folder since: {', '.join(r['put_in'][:3])}"
                                       + (f" and {len(r['put_in']) - 3} more" if len(r["put_in"]) > 3 else "")
                                       if r.get("put_in") else "")
            if r["n"] else f"a copy that cannot be read ({r['id']})" for r in rows]
    return "; ".join(said[:BIN_NAMED]) + (f"; and {len(said) - BIN_NAMED} more" if len(said) > BIN_NAMED else "")


def check_shape(data, path: Path) -> None:
    def bad(msg):
        raise LedgerError(f"ledger corrupt: {posix(path)}: {msg}")

    if not isinstance(data, dict) or data.get("schema") not in (SCHEMA, PLAIN, *OLD_SCHEMAS):
        bad(f"schema is not {SCHEMA}")
    for key, typ in (("scenes", list), ("costs", list), ("gates", dict), ("log", list), ("bible", dict)):
        data.setdefault(key, typ())
        if not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    data["log"] = [e if isinstance(e, dict) else {"event": str(e)} for e in data["log"]]  # a line written by hand
    for key, typ in (("artifacts", dict), ("library", list), ("learnings", list), ("flags", list), ("reports", list),
                     ("films", list), ("locks", list), ("sessions", list), ("looks", list), ("styles", list)):  # v4 and v5; absent on older schemas
        if key in data and not isinstance(data[key], typ):
            bad(f"'{key}' is not a {typ.__name__}")
    for book in guises.WORD:
        if book in data["bible"]:
            held = data["bible"][book] = data["bible"][book] or {}
            if not isinstance(held, dict):
                bad(f"'{book}' is not a dict")
            if odd := next((n for n, one in held.items() if one is not None and not isinstance(one, dict)), None):
                bad(f"'{book}' entry {odd} is not a dict")
    for key in ("library", "learnings", "flags", "reports", "films", "locks", "sessions", "looks", "styles"):
        if not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in data.get(key) or []):
            bad(f"'{key}' entries need an id")
    film_ids = {f["id"] for f in data.get("films") or []}
    for f in data.get("films") or []:  # v5: a film's title and its story and script slots
        arts = f.get("artifacts")
        if not isinstance(f.get("title"), str):
            bad(f"film {f['id']} has no title")
        if not isinstance(arts, dict) or not all(
                isinstance(arts.get(k), dict) and isinstance(arts[k].get("versions"), list) for k in FILM_KINDS):
            bad(f"film {f['id']}: 'artifacts' needs its {' and '.join(FILM_KINDS)} slots")
        if "cuts" in f and not cuts.readable(f["cuts"]):
            bad(f"film {f['id']}: 'cuts' is not a list of cuts, each with an id, and pieces and sounds with theirs")
    for sc in data["scenes"]:
        if not isinstance(sc, dict) or not isinstance(sc.get("id"), str):
            bad("a scene has no id")
        if data.get("schema") in (SCHEMA, PLAIN) and sc.get("film") is not None and sc.get("film") not in film_ids:
            bad(f"scene {sc['id']} names film {sc.get('film')}, which is not one of the films")
        for key in ("shots", "jobs"):
            items = sc.setdefault(key, [])
            if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in items):
                bad(f"scene {sc['id']}: '{key}' entries need an id")
        for jb in sc["jobs"]:
            if not isinstance(jb.setdefault("takes", []), list):
                bad(f"take {jb['id']}: 'takes' is not a list")
        audio = sc.get("audio")  # of before the film's cut held them (cuts.migrate)
        if audio is not None and not (isinstance(audio, list) and all(
                isinstance(x, dict) and isinstance(x.get("id"), str) for x in audio)):
            bad(f"scene {sc['id']}: 'audio' entries need an id")
        if "cut" in sc and not cuts.readable([sc["cut"]]):
            bad(f"scene {sc['id']}: 'cut' is not a cut with an id, and pieces and sounds with theirs")
        lines = sc.get("lines")  # optional (2026-12-20, no schema bump): absent means no spoken lines
        if lines is not None and not (isinstance(lines, list) and all(
                isinstance(x, dict) and isinstance(x.get("id"), str) and isinstance(x.get("text"), str) for x in lines)):
            bad(f"scene {sc['id']}: 'lines' entries need an id and a text")


def migrate(data, L: Ledger) -> list[str]:
    """Older schemas -> PLAIN in place, one step at a time. v1 -> v2: the retired scene rung `boards` becomes
    `legacy_boards` (history, off the ladder). v2 -> v3: an empty `stills` slot per scene (the rung between plan and
    previs). v3 -> v4: project story/script slots, library, learnings, scene motion, job target/grade/waiver/refs/h3,
    take grade/target. v4 -> v5: one film f01 titled as the project holds every scene, the project's story and script
    slots and a world finish gate; its target length is the format's; an empty lock list. Every version, verdict,
    note, take and cost is kept as it was. Then what each part of the platform brings to its own shape. L: whose files the beats are
    read from. Returns the log events."""
    said_.begin(data)
    return [*_to_plain(data), *film_format.migrate(data), *cuts.migrate(data), *shelf.migrate(data), *guises.migrate(data),
            *rows_.migrate(data, lambda entry: _beats_file(L, data, entry)),
            *_plans_in(L, data)]  # each by the shape it finds, in this order


def _to_plain(data) -> list[str]:
    if data["schema"] in (SCHEMA, PLAIN):
        return []
    for sc in data["scenes"]:
        if not isinstance(sc.setdefault("artifacts", {}), dict):
            raise LedgerError(f"ledger corrupt: scene {sc['id']}: 'artifacts' is not a dict")
    events = []
    if data["schema"] == "film_production/v1":
        events.append("migrate film_production/v1 -> film_production/v2: "
                      "ladder beats, plan, previs, blockout, refs, prompt, draft, final, finish")
        for sc in data["scenes"]:
            art = sc["artifacts"]
            if "boards" in art:
                old = art.pop("boards")
                if isinstance(old, dict) and old.get("versions"):
                    art["legacy_boards"] = old
                    events.append(f"migrate: {sc['id']} boards ({len(old['versions'])} versions) "
                                  f"kept as legacy_boards history")
            for kind in ("beats", "previs", "blockout", "refs"):  # the v2 shape: a slot per kind, the track key
                art.setdefault(kind, empty_slot())
            sc.setdefault("track", None)
        data["schema"] = "film_production/v2"
    if data["schema"] == "film_production/v2":
        events.append(f"migrate film_production/v2 -> film_production/v3: ladder {', '.join(LADDER)}; "
                      f"empty stills slot added to {len(data['scenes'])} scene(s)")
        for sc in data["scenes"]:
            sc["artifacts"].setdefault("stills", empty_slot())
        data["schema"] = "film_production/v3"
    if data["schema"] == "film_production/v3":
        arts = data.setdefault("artifacts", {})
        for kind in KINDS["project"]:
            arts.setdefault(kind, empty_slot())
        data.setdefault("library", [])
        data.setdefault("learnings", [])
        data.setdefault("flags", [])
        data.setdefault("reports", [])
        jobs = 0
        for sc in data["scenes"]:
            sc.setdefault("motion", {"mode": "none", "note": ""})
            for jb in sc["jobs"]:
                jobs += 1
                jb.setdefault("target", route_target(jb.get("route")))
                for key, value in (("grade", "final"), ("waiver", None), ("refs", []), ("h3", None)):
                    jb.setdefault(key, value)
                for t in jb["takes"]:
                    t.setdefault("grade", jb["grade"])
                    t.setdefault("target", jb["target"])
        events.append(f"migrate film_production/v3 -> film_production/v4: project story, script and song slots, library, "
                      f"learnings, flags, reports; motion none on {len(data['scenes'])} scene(s); {jobs} job(s) graded "
                      f"final, target from the route")
        data["schema"] = "film_production/v4"
    arts = data.setdefault("artifacts", {})
    title = data.get("title") or data.get("project") or "Film"
    finish = data["gates"].pop("finish", None)
    film = {"id": "f01", "title": title, "about": "", "order": 1,
            "target_length_s": (data.get("format") or {}).get("target_length_s"),
            "artifacts": {k: arts.pop(k, None) or empty_slot() for k in FILM_KINDS}, "finish": finish,
            "created": data.get("created") or now()}
    arts.setdefault("song", empty_slot())
    data["films"], data["films_seq"] = [film], 1
    for sc in data["scenes"]:
        sc["film"] = "f01"
    data.setdefault("locks", [])
    events.append(f"migrate film_production/v4 -> {PLAIN}: one film f01 \"{title}\" holding {len(data['scenes'])} "
                  f"scene(s), the story and script" + (" and the finish gate" if finish else "") + "; locks")
    data["schema"] = PLAIN
    return events


def route_target(route) -> str | None:
    """A job's target from its provider route: one of TARGETS when the route names one, else None."""
    r = str(route or "").lower()
    return OWN if r == OWN else next((t for t in ("h3", *paid.PAID) if t in r), None)


def store_path(L: Ledger, p: Path) -> str:
    """Relative to the project folder when inside it, absolute otherwise; forward slashes."""
    return files_.named(L.dir, p).stored


def abs_path(L: Ledger, stored: str) -> Path:
    return files_.place_of(L.dir, stored)


def picture_there(L: Ledger, stored: str | None) -> bool:
    """Whether a sheet or plate the ledger names is a file that is there: a path whose file is gone is no picture."""
    return files_.there(L.dir, stored)


def locate(L: Ledger, value: str, want: str = "file") -> Path | None:
    """A path as typed: relative to the working directory first, then to the project folder."""
    if not value.strip():
        raise UserError("empty path")
    for cand in (Path(value), L.dir / value):
        if (want == "file" and cand.is_file()) or (want == "dir" and cand.is_dir()) or (want == "any" and cand.exists()):
            return cand.resolve()
    return None


def need_file(L: Ledger, value: str) -> Path:
    p = locate(L, value, "file")
    if p is None:
        raise UserError(f"file not found: {value}")
    return p


def need_version(L: Ledger, kind: str, value: str) -> Path:
    """A version's path: a file for FILE_KINDS (a registered folder would change when files land beside the guide or
    plan), a folder that keeps its contract for DIR_KINDS, a file or a directory for the rest."""
    if kind in FILE_KINDS:
        return no_model(need_file(L, value))
    return need_stills(L, value) if kind in DIR_KINDS else no_model(need_artifact(L, value))


def no_model(f: Path) -> Path:
    """The file, where a picture, a video or a sound is asked for: a 3D model is none of them, and no video or picture model is sent one."""
    if f.suffix.lower() in REF_KINDS["model"]:
        raise refusal(f"{f.name} is a 3D model. It is used on the 3D Blockout page, and not as a picture, a video or a sound.")
    return f


STILLS_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*_.+\.png|CONTACT_.+\.jpe?g|SHOTLIST\.md", re.I)


def need_stills(L: Ledger, value: str) -> Path:
    """A stills version folder, flat: the approved panels/boards `<shot id>_*.png`, an optional `CONTACT_*.jpg` and an
    optional `SHOTLIST.md`. Anything else is refused, so the version holds only its stills."""
    d = locate(L, value, "dir")
    if d is None:
        raise UserError(f"a stills version is a folder (stills/<sid>/vNNN); directory not found: {value}")
    files = [p for p in d.rglob("*") if p.is_file() and p.name.lower() not in IGNORED_FILES]
    stray = sorted(p.relative_to(d).as_posix() for p in files if p.parent != d or not STILLS_FILE.fullmatch(p.name))
    if stray:
        raise UserError(f"{posix(d)} holds files outside the stills contract (<shot id>_*.png, CONTACT_*.jpg, "
                        f"SHOTLIST.md): {', '.join(stray[:5])}" + (" ..." if len(stray) > 5 else ""))
    if not any(p.suffix.lower() == ".png" for p in files):
        raise UserError(f"{posix(d)} has no <shot id>_*.png still")
    return d


def need_artifact(L: Ledger, value: str) -> Path:
    """A version is a file or a directory (a boards folder, a pre-vis render folder)."""
    p = locate(L, value, "any")
    if p is None or not (p.is_file() or p.is_dir()):
        raise UserError(f"file or directory not found: {value}")
    return p


def path_or_ref(L: Ledger, value: str) -> str:
    """Store an existing file as a ledger path; anything else (memory:..., a future file) as typed."""
    p = locate(L, value, "any")
    if p is not None:
        return store_path(L, p)
    print(f"warning: {value} does not exist here; stored as typed", file=sys.stderr)
    return value.replace("\\", "/")


def media_or_ref(L: Ledger, value: str) -> str:
    """path_or_ref for a picture, a video or a sound."""
    no_model(Path(value))
    return path_or_ref(L, value)


def scenes_in_order(data) -> list[dict]:
    return sorted(data["scenes"], key=lambda s: (s.get("order", 0), s["id"]))


def library_of(data) -> list[dict]:
    return data.get("library") or []


def links(entry: dict, key: str) -> list[str]:
    """The cast, locations or scenes a library entry names; none for a value written by hand that is no list of names."""
    return [x for x in entry[key] if isinstance(x, str)] if isinstance(entry.get(key), list) else []


def find_ref(data, rid: str) -> dict:
    hit = next((x for x in library_of(data) if x["id"] == rid), None)
    if hit is None:
        raise UserError(f"no library entry {rid} (have: {', '.join(x['id'] for x in library_of(data)) or 'none'})")
    return hit


def films_in_order(data) -> list[dict]:
    return sorted(data.get("films") or [], key=lambda f: (f.get("order", 0), f["id"]))


def film_list(data) -> str:
    return ", ".join(f"{f['id']} {f.get('title')}" for f in films_in_order(data)) or "none"


def find_film(data, fid: str) -> dict:
    hit = next((f for f in data.get("films") or [] if f["id"] == fid), None)
    if hit is None:
        raise refusal(f"There is no film {fid} in this world (films: {film_list(data)}).")
    return hit


def pick_film(data, fid: str | None = None) -> dict:
    """The film named, else the world's only film; refused with the list when there are several, or none."""
    if fid:
        return find_film(data, fid)
    films = films_in_order(data)
    if len(films) == 1:
        return films[0]
    if not films:
        raise refusal("This world has no film yet; add one first.", "fp film <p> add --title T")
    raise refusal(f"This world holds {len(films)} films; say which one ({film_list(data)}).", "--film FID")


def is_film(obj) -> bool:
    return isinstance(obj, dict) and "cuts" in obj and "title" in obj and "shots" not in obj


def film_scenes(data, film: dict, parked: bool = False) -> list[dict]:
    """The film's scenes in their order. A parked one is kept with all it holds and is no part of the film, so only what
    belongs to the film as a thing (its spend, its files, its copy, its removal) asks for those too."""
    return [sc for sc in scenes_in_order(data) if sc.get("film") == film["id"] and (parked or not sc.get("parked"))]


def held_in(sc: dict) -> set[str]:
    """The ids of a scene and of its shots and takes: what an item of it ("shot:sh010", "take:j1/2", "line:s01/l02") names."""
    return {sc["id"], *(x["id"] for x in (*sc["shots"], *sc["jobs"]))}


def orphan_scenes(data) -> list[dict]:
    """Scenes naming no film of the world (a hand edit): shown with the world, never lost."""
    ids = {f["id"] for f in data.get("films") or []}
    return [sc for sc in scenes_in_order(data) if sc.get("film") not in ids]


def film_scope(data, film: dict) -> str:
    """How the film's own kinds are typed: `project` while it is the only film, else `film:<fid>`."""
    return PROJECT if len(data.get("films") or []) == 1 else FILM_SCOPE + film["id"]


def film_flag(data, film: dict) -> str:
    """' --film <fid>' in a suggested command when the world holds several films."""
    return "" if len(data.get("films") or []) <= 1 else f" --film {film['id']}"


def oid(obj: dict) -> str:
    """A scope's id as it is typed: a scene, shot or job id, `film:<fid>`, or `project` for the ledger itself."""
    if is_film(obj):
        return FILM_SCOPE + obj["id"]
    return obj.get("id", PROJECT)


def find_scene(data, sid: str) -> dict:
    for sc in data["scenes"]:
        if sc["id"] == sid:
            return sc
    raise UserError(f"unknown scene {sid}")


def id_owners(data, ident: str):
    for sc in data["scenes"]:
        if sc["id"] == ident:
            yield "scene", sc, sc
        for sh in sc["shots"]:
            if sh["id"] == ident:
                yield "shot", sh, sc
        for jb in sc["jobs"]:
            if jb["id"] == ident:
                yield "job", jb, sc


def empty_slot() -> dict:
    return {"current": None, "versions": []}


def slot(kind_type: str, obj: dict, kind: str) -> dict:
    if kind not in KINDS[kind_type]:
        said = KIND_SAID.get(kind_type, kind_type)
        raise UserError(f"'{kind}' is not a {said} kind; {said} kinds: {' '.join(KINDS[kind_type])}")
    if kind_type == PROJECT and kind in FILM_KINDS:  # the project's story and script: the world's only film's
        obj, kind_type = pick_film(obj), "film"
    if kind_type == "scene" and kind == "plan":
        holder, key = obj, "plan"
    elif kind_type == "job":
        holder, key = obj, "prompt"
    else:
        holder, key = obj.setdefault("artifacts", {}), kind
    sl = holder.setdefault(key, empty_slot()) if isinstance(holder, dict) else None
    if not isinstance(sl, dict):  # edited by hand into no slot: read as empty, and left as it is
        sl = empty_slot()
    sl.setdefault("current", None)
    sl.setdefault("versions", [])
    return sl


def vnum(v: str) -> int:
    m = re.fullmatch(r"v(\d+)", str(v))
    return int(m.group(1)) if m else 0


current = base.current


def pass_over_rejected(data) -> None:
    """An older ledger's version that was rejected under the old rule is not the one in use while another is left: the
    newest that is neither rejected nor retired stays in use (chosen says so). Rejecting one is no longer possible."""
    for _, sl in slots_of(data):
        if not isinstance(sl, dict) or not isinstance(sl.get("versions"), list):
            continue
        versions = [x for x in sl["versions"] if isinstance(x, dict)]
        cur = next((x for x in versions if x.get("v") == sl.get("current")), None)
        live = [x for x in versions if x.get("verdict") not in ("rejected", "retired") and vnum(x.get("v"))]
        if cur and cur.get("verdict") == "rejected" and live:
            sl["current"] = max(live, key=lambda x: vnum(x["v"]))["v"]


def in_use(sl: dict) -> bool:
    """Whether the slot has a version in use: the newest, or the one the director went back to. A step is done when
    its text or picture exists; no verdict is asked."""
    return current(sl) is not None


MARK_WORDS = {"pending": "", "approved": "kept", "superseded": "kept earlier"}


def next_vnum(sl: dict) -> int:
    """The next version's number: the highest ever used + 1, so a removed version's number is never given again."""
    return max([vnum(x.get("v", "")) for x in sl["versions"]] + [sl.get("removed_max", 0)]) + 1


def number_gone(sl: dict, n: int) -> None:
    """Version n of a slot was taken out: its number, and every one below it, is not given to another."""
    sl["removed_max"] = max(sl.get("removed_max", 0), n)


def slots_of(data):
    """(key, slot) of every slot of versions in a ledger: song, film:f01/story, s01/plan, sh010/board, j1/prompt."""
    def held(x: dict):  # an entry edited by hand into no dict holds none
        return x["artifacts"].items() if isinstance(x.get("artifacts"), dict) else ()

    for kind, sl in held(data):
        yield kind, sl
    for f in data.get("films") or []:
        for kind, sl in held(f):
            yield f"{FILM_SCOPE}{f['id']}/{kind}", sl
    for sc in data["scenes"]:
        if sc.get("plan"):
            yield f"{sc['id']}/plan", sc["plan"]
        for x in (sc, *sc["shots"]):
            for kind, sl in held(x):
                yield f"{x['id']}/{kind}", sl
        for jb in sc["jobs"]:
            if jb.get("prompt"):
                yield f"{jb['id']}/prompt", jb["prompt"]


def keep_numbers(data, was=None) -> None:
    """A number is never given again, also once the scene, shot or job that held it is gone and its id is used again:
    the highest number of what is gone since `was` is kept in the ledger's own removed_max, and a slot, a scene's
    sounds and its lines start after what is kept there."""
    kept = dict(data.get("removed_max") or {})
    if was is not None:
        have = {key for key, _ in slots_of(data)}
        gone = [(key, next_vnum({"versions": [], **sl}) - 1) for key, sl in slots_of(was) if key not in have]
        scenes = {sc["id"] for sc in data["scenes"]}
        gone += [(f"{sc['id']}/{seq}", sc.get(seq) or 0) for sc in was["scenes"] if sc["id"] not in scenes
                 for seq in ("audio_seq", "lines_seq", "beats_seq")]
        for key, n in gone:
            if n > kept.get(key, 0):
                kept[key] = n
    if not kept:
        return
    data["removed_max"] = kept
    for key, sl in slots_of(data):
        if key in kept:
            number_gone(sl, kept[key])
    for sc in data["scenes"]:
        for seq in ("audio_seq", "lines_seq", "beats_seq"):
            if kept.get(f"{sc['id']}/{seq}", 0) > (sc.get(seq) or 0):
                sc[seq] = kept[f"{sc['id']}/{seq}"]


def track(sc: dict) -> str:
    """The scene's track; unset means full (cinematic-director's default)."""
    return sc.get("track") or "full"


def ladder(sc: dict) -> tuple[str, ...]:
    """The scene's rungs before the project-level finish; the quick track has no previs rung, the direct track no
    stills, previs or blockout rung (no guide video)."""
    tr = track(sc)
    return tuple(r for r in LADDER[:-1]
                 if not ((r == "previs" and tr == "quick") or (r in GUIDE_RUNGS and tr == "direct")))


def _to_film(L: Ledger, sc: dict, jb: dict) -> cut.Filmed:
    """cut.to_film, from the ledger's shots."""
    return cut.to_film(sc, jb, sc["shots"])


lay_shots, ladder_jobs, standing_jobs = cut.lay, cut.stands_on, cut.standing


def shots_without_job(data, sc: dict) -> list[str]:
    return [sh["id"] for sh in sc["shots"] if cut.shot_job(data, sc, sh["id"]) is None] if ladder_jobs(data, sc) else []


def has_words(job: dict) -> bool:
    """Whether the job has what a take is made from: its prompt, or none needed because the take is the director's own video."""
    return job.get("target") == OWN or in_use(slot("job", job, "prompt"))


def pictured(data, sc: dict) -> bool:
    """Whether the scene is past its pictures with no set of them registered: everyone and every place its shots show has
    one in the world, or each of its runs has a take already."""
    jobs = ladder_jobs(data, sc)
    kind = {book: k for k, (book, *_) in guises.KINDS.items()}
    shown = [guises.file(data, (data["bible"].get(book) or {}).get(n), guises.worn(data, sc, kind[book], n)) for sh in sc["shots"] for book, names in (
        ("cast", sh.get("cast") or []), ("locations", [x for x in [guises.place_of(sc, sh)] if x]), ("props", guises.props_of(sh))) for n in names]
    return bool(shown) and all(shown) or bool(jobs) and all(jb["takes"] for jb in jobs)


def rung_met(data, sc: dict, rung: str) -> bool:
    """Whether a rung of the scene is done."""
    jobs = ladder_jobs(data, sc)
    if rung in KINDS["scene"]:
        return in_use(slot("scene", sc, rung)) or rung == "refs" and pictured(data, sc)
    if rung == "prompt":
        return bool(jobs) and not shots_without_job(data, sc) and all(has_words(jb) for jb in jobs)
    if rung == "draft":
        return bool(jobs) and all(jb["takes"] for jb in jobs)
    if rung == "final":
        return bool(jobs) and all(cut.picked_take(data, sc, jb) for jb in jobs)
    raise ValueError(rung)


def derive_status(data) -> None:
    for sc in data["scenes"]:
        try:
            for sh in sc["shots"]:
                sh["status"] = next((k for k in ("paint", "board") if in_use(slot("shot", sh, k))), "new")
            run = []  # the unbroken run of met rungs from beats, never the furthest rung touched
            for rung in ladder(sc):
                if not rung_met(data, sc, rung):
                    break
                run.append(rung)
            sc["status"] = run[-1] if run else "setup"
        except (AttributeError, KeyError, TypeError):
            continue  # an entry of it does not read: the ledger still loads, with the status it was saved with


def state_of(entry: dict | None) -> str | None:
    """An asset's state (absent reads as draft); None when there is no entry."""
    return None if entry is None else (entry.get("state") or "draft")


def beats_check():
    """The checker of beats and plans."""
    return sibling("beats_check")


changes = sibling("changes")
backups = sibling("backups")
sessions = sibling("sessions")
styles = sibling("styles")
real_designs = sibling("real_designs")
casting = sibling("casting")
naming = sibling("naming")
rough_stills = sibling("rough_stills")
# What being locked holds: these fields of the entry and its removal (None: every field). A picture's lock guards the picture itself: its
# file and how it was made. Whom it shows and what it is for is not its own; a picture in use is guarded by the lock of who uses it.
LOCK_HOLDS = {"cast": ("sheet", "guises", "voice"), "location": ("plate", "guises"), "prop": ("picture", "guises"),
              "library": (*shelf.USED, "route", "surface", "prompt", "prompt_fields", "uses", "size", "aspect", "sent_as"), "lock": None}


def check_unlocked(kind: str, name: str, entry: dict | None, fields=None) -> None:
    """A locked thing is unlocked before what it holds changes, or before it goes (fields None)."""
    if state_of(entry) != "locked":
        return
    if fields is None or LOCK_HOLDS[kind] is None or set(fields) & set(LOCK_HOLDS[kind]):
        name = {"library": f"Library {name}", "lock": f"Lock {name}"}.get(kind, name)
        raise refusal(f"{name} is locked. Unlock it first.")


def check_ref_free(L: Ledger, entry: dict) -> None:
    """Whether a library entry may go: nothing holds it that has to let go of it first."""
    rid = entry["id"]
    check_unlocked("library", rid, entry)
    if said := [(sc, ln) for sc in L.data["scenes"] for ln in sc.get("lines") or [] if ln.get("clip") == rid]:
        sc, ln = said[0]
        raise refusal(f"Library {rid} is the recording of a spoken line ({ln.get('who') or 'nobody'}: \"{ln.get('text') or ''}\"). Take it off there first.",
                      f"fp line {L.cli} {sc['id']} set {ln['id']} --clip \"\"")
    if users := [jb["id"] for sc in L.data["scenes"] for jb in sc["jobs"] if any(r.get("ref") == rid for r in jb.get("refs") or [])]:
        raise refusal(f"Library {rid} is sent by {', '.join(f'take {x}' for x in users)}. Take it off there first.", f"fp job {L.cli} SID ref JID remove {rid}")
    check_source_free(L.data, rid)
    if shown := [k for k in L.data.get("styles") or [] if rid in styles.refs(k)]:
        raise refusal(f"Library {rid} is an example picture of the style {', '.join(k.get('title') or k['id'] for k in shown)}. Take it off there first.",
                      f"fp style {L.cli} set {shown[0]['id']} --refs \"\"")
    for kind, name, _ in guises.holders(L.data, rid):  # whoever has it in use has none then
        check_unlocked(kind, name, guises.member(L.data, kind, name), [guises.KINDS[kind][1]])


def check_source_free(data, rid: str) -> None:
    said = real_designs.free_problem(data, rid)
    if said:
        raise refusal(said)


def as_held(L: Ledger, raw: bytes, was: bytes | None = None) -> bytes:
    """A text as this world stores it: with the ids of the characters and places it names (idents). was: the stored words it comes
    from, whose lines that stay are kept as they are."""
    if not idents.held(L.data):
        return raw
    try:
        return idents.book(L.data).rewrite(raw.decode("utf-8"), was.decode("utf-8", "replace") if was else None).encode("utf-8")
    except UnicodeDecodeError:
        return raw


def _script_bytes(L: Ledger, entry: dict) -> bytes | None:
    """What the file of a version of the script holds; None when it is not there, not this world's or no text."""
    try:
        at = files_.named(L.dir, entry.get("path"))
        raw = at.file.read_bytes() if isinstance(at, files_.WorldPath) and at.file.suffix.lower() == ".md" else None
        return raw if raw is None or raw.decode("utf-8") is not None else None
    except (OSError, UnicodeDecodeError, files_.NotAPath):
        return None


def beats_in(L: Ledger, raw: bytes, data: dict) -> list[str]:
    """The beats of a text as its file has it: their lines without the numbers, told in the names of now. How each stands in the file is kept
    beside them (L.marks), so that they are stored so too."""
    text, held = (x.decode("utf-8-sig", "replace").replace("\r\n", "\n") for x in (idents.spelled(raw, data), raw))
    out, lines = [], held.split("\n")
    for _, start, end, said in assumed.beat_lines(text, beats_check()):
        out.append(said)
        first = beats_check().BEAT_LINE.match(lines[start])
        if first:
            now_, was = rows_.row(said), rows_.row(" ".join([first[2], *lines[start + 1:end]]))
            L.marks |= {now_[k]: was[k] for k in ("text", "why") if k in now_ and k in was}
    return out


def _beats_file(L: Ledger, data: dict, entry: dict) -> list[str] | None:
    """beats_in of a version's file; None when it cannot be read."""
    try:
        return beats_in(L, files_.stored(files_.named(L.dir, entry.get("path"))), data)
    except (OSError, files_.Outside, files_.NotAPath):
        return None


CHANGED_SINCE = "This version changed since you opened it; reopen it."


def new_shot(shot_id: str) -> dict:
    return {"id": shot_id, "range_s": None, "beat": None, "size": None, "angle": None, "move": None,
            "location": None, "cast": [], "action": None, "cut_out": None, "keyframe_candidate": False,
            "artifacts": {"board": empty_slot(), "paint": empty_slot()}, "status": "new"}


def _plan_file(L: Ledger, data: dict, entry: dict) -> dict | bool | None:
    """What a plan version's file says, as rows_.migrate_plans reads it."""
    try:
        text = files_.text(files_.named(L.dir, entry.get("path")), "replace", data)
    except (OSError, files_.Outside, files_.NotAPath):
        return None
    try:
        return {"scene": model.of_plan(text)[0], "shots": {r["nn"]: r["fields"] for r in parse_plan_shots(text)[0]}}
    except UserError:
        return False


def _plans_in(L: Ledger, data: dict) -> list[str]:
    """rows_.migrate_plans over this data, which need not be the ledger's own."""
    view, me = copy.copy(L), the_tool()
    view.data, view.makers = data, None
    return rows_.migrate_plans(data, lambda entry: _plan_file(L, data, entry), new_shot, lambda sc: casting.who_in(me, view, sc), lambda: naming._marks(me, view))


def _files_of(x):
    """Every registered file (a path with its sha1) in a value of the ledger."""
    if isinstance(x, dict):
        if x.get("path") and x.get("sha1"):
            yield x
        x = list(x.values())
    for y in x if isinstance(x, list) else ():
        yield from _files_of(y)


FILE_FIELDS = ("sheet", "voice", "plate", "video", "campaign_file")  # a path kept as typed, with no sha1: a command warns, never refuses


def _typed_files(key, x):
    if isinstance(x, dict):
        for k, y in x.items():
            yield from _typed_files(k, y)
        if x.get("tags") is not None and not x.get("sha1"):  # a library entry whose file's contents are not noted
            yield from _typed_files("video", x.get("path"))
    elif key in FILE_FIELDS and isinstance(x, str) and x and not re.match(r"[A-Za-z]{2,}:", x):  # not memory:...
        yield x


EDITED = re.compile(r"(?:project|film:(\S+)) (story|script|song) (v\d+) (amended|removed) by \w+(?: \(was (\w+))?.*", re.S)
UNDONE = re.compile(r"reverted change (\d+): (?:the revert of change (\d+)|(.*))", re.S)
TEXT_WORDS = {"story": "Idea", "script": "Script", "song": "Song brief"}


def plain_event(event: str) -> str:
    """A logged event as the desk says it: an edit in place, a removal and an undo without file marks and paths."""
    m = UNDONE.fullmatch(event)
    if m:
        return f"Undid change {m[1]}: " + (f"the undo of change {m[2]}" if m[2] else plain_event(m[3]))
    m = EDITED.fullmatch(event)
    if not m:
        return event
    was = MARK_WORDS.get(m[5], m[5])
    return (f"{TEXT_WORDS[m[2]]} {m[3]} {'edited in place' if m[4] == 'amended' else 'removed'}"
            + (f", film {m[1]}" if m[1] else "") + (f" (it was {was})" if was else ""))


def _registered(L: Ledger) -> list[str]:
    """Every text, picture, sound and video the ledger names, as it names them."""
    data = {k: v for k, v in L.data.items() if k != "log"}
    return list(dict.fromkeys([*(x["path"] for x in _files_of(data)), *_typed_files("", data), *(p for x in library_of(data) for p in _typed_files("", x))]))


def named_files(L: Ledger) -> dict[str, Path]:
    """_registered by the file each one is on this disk (normcase), with that file."""
    out = {}
    for stored in _registered(L):
        with contextlib.suppress(files_.NotAPath):
            p = files_.named(L.dir, stored).file
            out[os.path.normcase(str(p))] = p
    return out


def archive_leaves(L: Ledger | None, named=()):
    """fn(file): it stays out of an archive, and of the copy before a removal. named: files the ledger named till now."""
    own = {*(named_files(L) if L else ()), *(os.path.normcase(str(p)) for p in named)}
    return lambda f: is_key_file(f.name) and os.path.normcase(str(f.resolve())) not in own or holds_a_key(f)
