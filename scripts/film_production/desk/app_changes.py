"""The history of changes, undoing one, and what a change leaves out of date."""
from __future__ import annotations

import hashlib
import math
import re
import time
from pathlib import Path

import fp  # read only: writes go through fp.py run as a subprocess
from film_production.core import rows as beat_rows
from film_production.core import cut, film_format, guises, spoken
from desk_base import GENERIC, HttpError, MAX_KEY, MAX_VALUE, bad, cap_value, compare_rows, hide_replies, log, session_row, targets_package_name

MAX_ACTIVITY = 40        # changes in one answer of an item's history
AFFECTED_TTL = 30.0      # seconds a read route reuses `fp affected` at the same rev (it hashes every registered file)
SNAP_NOISE = {"made_by", "looked_up", "sources", "drawn_from", "brief", "written_for", "beats_seq", "sha1", "sheet_sha1", "plate_sha1", "bytes", "date", "files", "notes", "of_sha1"}


def short_value(x) -> str:
    """A ledger value as short text: lists joined, an entry's values in a row, at most MAX_VALUE characters."""
    if x is None:
        return ""
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, (int, float)):
        return str(fp.num(x)) if math.isfinite(x) else ""
    if isinstance(x, dict):
        return cap_value(" ".join(short_value(v) for k, v in x.items()
                                  if k not in SNAP_NOISE and v not in (None, "", [], {})))
    if isinstance(x, list):
        return cap_value(", ".join(short_value(v) for v in x))
    return cap_value(str(x))


def said_marks(x, version: bool = False):
    """A side of a change with every version's stored verdict as its mark, in the words of the version menu."""
    if isinstance(x, list):
        return [said_marks(v, version) for v in x]
    if not isinstance(x, dict):
        return x
    if version:
        return {**x, "verdict": None, "mark": fp.mark_of(x)}
    return {k: ({n: said_marks(v, True) for n, v in y.items()} if isinstance(y, dict) else said_marks(y, True))
            if k == "versions" else said_marks(y) for k, y in x.items()}


def change_value(x) -> str:
    """A side of a change as short text: a whole entry as its fields by name (its id is in the change's place)."""
    if not isinstance(x, dict):
        return short_value(x)
    said = ((CHANGE_WORDS.get(k, k.replace("_", " ")), change_value(v)) for k, v in x.items() if k not in SNAP_NOISE
            and k not in ("id", "v", "n", "text_sha1", "status", "created", "rows", "said", "typed") and not (k == "lines" and isinstance(v, dict)) and v is not False)
    return cap_value(", ".join(f"{word} {value}".strip() for word, value in said if value))


def background_value(owner: dict) -> str:
    """The world's or a film's background as a change's short value: its length, a mark of the whole text when the
    value is cut (so an edit past the cut still reads as a change), then its start."""
    text = fp.background_of(owner)
    if not text:
        return ""
    said = f"{len(text)} characters: {text}"
    if len(said) <= MAX_VALUE:
        return said
    mark = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
    return cap_value(f"{len(text)} characters, mark {mark}: {text}")


def flatten(value, prefix: str, out: dict, skip=()) -> None:
    if isinstance(value, dict):
        for k, x in value.items():
            if k in skip or k in SNAP_NOISE:
                continue
            flatten(x, f"{prefix}.{k}" if prefix else str(k), out)
    else:
        out[prefix] = short_value(value)


CHANGE_WORDS = {"scenes": "scene", "shots": "shot", "jobs": "take", "takes": "version", "films": "film", "lines": "line",
                "locks": "lock", "looks": "look", "styles": "style", "learnings": "learning", "flags": "flag", "reports": "report", "audio": "sound",
                "locations": "place", "story": "idea", "bible": "", "artifacts": "", "versions": "", "duration_s": "length",
                "range_s": "range", "at_s": "at", "in_s": "skip", "trim_end_s": "left out at its end", "fade_in_s": "fade in", "fade_out_s": "fade out", "gain_db": "volume", "mute": "muted", "target_length_s": "target length", "budget_usd": "budget", "refs": "references",
                "(order)": "order", "bin_days": "days removed things are kept", "current": "in use", "models": "who answers",
                "review_arrivals": "review on arrival", "campaign_file": "campaign file", "bpm": "tempo", "meter": "metre", "fps": "frames per second", "sessions": "session notes", "made_by": "who made"}


def change_label(path: list, depth: int = 0) -> str:
    """A change's place in words, without the part the page already names: 'take j1 length', 'v2 verdict'."""
    words = []
    for i, k in enumerate(path):
        named = i > 0 and (path[i - 1] in ("scenes", "shots", "jobs", "takes", "films", "lines", "audio", "locks", "looks", "styles", "library",
                                           "learnings", "flags", "reports", "versions", "cast", "locations", "props", "sessions"))
        words.append(k if named and k != "(order)" else "version in use" if path[0] == "library" and path[i:] == ["take"] else CHANGE_WORDS.get(k, k.replace("_", " ")))
    return " ".join(w for w in words[depth:] if w) or "the whole entry"


class Changes:
    def change_rows(self, name: str, data: dict, found: list[dict], depths: list | None = None) -> list[dict]:
        """Changes as {field, before, after} in short words; data: the ledger, for names; depths: how much of each path the
        page already names (None: a change elsewhere, left out)."""
        rows = []
        titles = {(s["id"], c["id"]): f"{c['is'].capitalize()} \"{c['title']}\"" for s in data.get("sessions") or []
                  for c in fp.sessions.candidates(s)}
        for c, depth in zip(found, depths or [0] * len(found)):
            if "made_by" in c["path"] and len(found) > 1:
                continue  # it goes with the property's own row
            if depth is None or (c["path"][-3:-2] == ["versions"] and c["path"][-1] in ("sha1", "bytes", "edited", "edited_by"))\
                    or c["path"][-1] in ("sheet_sha1", "plate_sha1", "drawn_from", "guises_seq", "seats") or "sources" in c["path"][-2:]\
                    or c["path"][2:5] == beat_rows.VERSIONS and "rows" in c["path"]\
                    or c["path"][2:3] == ["lines_gone"] or c["path"][2:5] == fp.said_.VERSIONS and c["path"][6:7] in (["said"], ["lines"], ["typed"]):
                continue  # of an edit in place the logged words say it: who and when
            if c["path"][0] == "sessions" and len(c["path"]) > 1:
                row = session_row(c, titles)
                rows += [{**row, **{k: self.scrub(row[k], name) for k in ("before", "after")}}] if row else []
                continue
            path = c["path"]
            if path[0] == "films" and path[2:3] == ["cuts"]:
                if path[4:5] != ["sounds"] or "/" not in path[5]:
                    row = cut.cuts.change_row(data, c)
                    rows += [{"field": row["field"], **{k: self.scrub(cap_value(row[k]), name) for k in ("before", "after")}}] if row else []
                    continue
                if path[6:7] in (["piece"], ["held"], ["step"]):
                    continue  # which shot it lies under goes with where it starts
                sid, _, aid = path[5].partition("/")
                path, depth = ["scenes", sid, "audio", aid, *path[6:]], 4 if depth == 6 else 0
            # a field is hidden by its own name, an entry by what is in it
            before, after = (guises.told(data, c["path"], hide_replies({c["path"][-1]: beat_rows.told(data, c["path"], c.get(k))})[c["path"][-1]])[1] for k in ("before", "after"))
            path = guises.told(data, c["path"], None)[0]
            before, after = (said_marks(x, path[-2:-1] == ["versions"]) for x in (before, after))
            if path[-3:-2] == ["versions"] and path[-1] == "verdict":
                before, after, path = fp.mark_of({"verdict": before}), fp.mark_of({"verdict": after}), [*path[:-1], "mark"]
            b, a = change_value(before), change_value(after)
            if b == a and isinstance(before, str) and isinstance(after, str):  # they differ past the cut: show from there
                i = max(next((i for i, (x, y) in enumerate(zip(before, after)) if x != y),
                             min(len(before), len(after))) - 40, 0)
                b, a = cap_value("..." + before[i:]), cap_value("..." + after[i:])
            rows.append({"field": change_label(path, depth), "before": self.scrub(b, name),
                         "after": self.scrub(a, name)})
        return rows

    def activity(self, name: str, item, before) -> dict:
        """An item's changes, newest first, MAX_ACTIVITY at a time (before: the number the last answer ended on)."""
        L, _ = self.load(name)
        if not isinstance(item, str) or not item or len(item) > MAX_KEY:
            raise bad("item must be an item key")
        if before is not None and not re.fullmatch(r"\d{1,9}", before):
            raise bad("before must be a change's number")
        try:
            found = fp.history(L.data, item)
        except fp.UserError as exc:
            raise bad(self.scrub(str(exc).splitlines()[0], name))
        older = sum(1 for s in found if s["n"] is None)
        kept = [s for s in found if s["n"] is not None and (before is None or s["n"] < int(before))]
        out = []
        used = fp.run_used(L)
        for s in kept[:MAX_ACTIVITY]:
            why = fp.on_record(L, s, used)
            out.append({"n": s["n"], "at": s["date"], "by": s["by"], "events": [self.scrub(fp.desk_event(e), name) for e in s["events"]],
                        "fields": self.change_rows(name, L.data, s["changes"], s["depth"]),
                        "elsewhere": sum(1 for d in s["depth"] if d is None),
                        "reverts": s["reverts"], "reverted_by": s["reverted_by"], "stays": why})
        if len(kept) <= MAX_ACTIVITY:  # the end of the list: what was logged before changes were kept
            out += [{"n": None, "at": s["date"], "by": None, "events": [self.scrub(fp.desk_event(e), name) for e in s["events"]],
                     "fields": [], "elsewhere": 0, "reverts": None, "reverted_by": None, "stays": None}
                    for s in found if s["n"] is None][:MAX_ACTIVITY]
        return {"item": item, "changes": out, "older": older,
                "next": kept[MAX_ACTIVITY - 1]["n"] if len(kept) > MAX_ACTIVITY else None}

    def revert_preview(self, name: str, n, item: str | None = None) -> dict:
        """What undoing change n ("last": the last one of the world, or of item) would put back, as {fields: now ->
        then} over the whole change and the words of a text it changes, with notices of what it does not bring back, or
        the sentence it is refused with; seen goes with the press, which is refused when the world changed in between.
        Writes nothing."""
        L, _ = self.load(name, hide=False)
        if n != "last" and (not isinstance(n, str) or not re.fullmatch(r"\d{1,9}", n)):
            raise bad("n must be a change's number, or last")
        try:
            save = (fp.last_change(L.data, item) if n == "last"
                    else next((s for s in fp.history(L.data) if s["n"] == int(n)), None))
        except fp.UserError as exc:
            raise bad(self.scrub(str(exc).splitlines()[0], name))
        if save is None and n == "last":
            return {"n": None}
        said = lambda s: {"at": s["date"], "by": s["by"], "events": [self.scrub(fp.desk_event(e), name) for e in s["events"]]}
        out = {"n": save["n"] if save else int(n), **(said(save) if save else {})}
        try:
            data, _, notices, writes, outside = fp.revert_plan(L, out["n"])
        except (fp.UserError, fp.LedgerError) as exc:
            why = [self.scrub(r, name) for r in str(exc).splitlines() if r.strip()]
            found = fp.next_undo(L, item, out["n"]) if n == "last" else None
            if found is None:
                return {**out, "refused": why}
            other, (data, _, notices, writes, outside) = found
            out = {"n": other["n"], **said(other), "passed": {"n": out["n"], "events": out["events"], "why": why[0]}}
        over = [(p, fp.abs_path(L, p), raw) for p, raw in (*writes, *([(outside.path, outside.new)] if outside else []))]
        return {**out, "refused": None, "seen": len(L.data["log"]),
                "notices": [self.scrub(x, name) for x in notices],
                "fields": self.change_rows(name, L.data, fp.changes.diff(L.data, data)),
                "texts": [{"path": p, "rows": compare_rows(*(fp.idents.spelled(x, data).decode("utf-8", "replace") for x in (f.read_bytes(), raw)))}
                          for p, f, raw in over if f.is_file()]}

    @staticmethod
    def package_text(base: Path, jid: str) -> str:
        try:
            data = (base / "jobs" / jid / targets_package_name()).read_bytes()
        except OSError:
            return "none"
        return f"{len(data)} bytes, sha1 {hashlib.sha1(data).hexdigest()[:8]}"

    def snapshot(self, L: fp.Ledger, base: Path, key: str | None) -> dict:
        """The item's fields as short text, for a change's before and after: the entry's own fields, a text kind's
        current version, a job's prompt and package, and the flags on the item ({} when it does not exist)."""
        out: dict = {}
        if not key:
            return out
        data = L.data
        kind, _, ident = key.partition(":")
        if key in fp.FILM_KINDS:  # each film's story or script (the bare key while there is one film)
            films = fp.films_in_order(data)
            for film in films:
                out[key if len(films) == 1 else f"{key} {film['id']}"] = self.version_text(
                    base, fp.current(fp.slot("film", film, key)))
        elif key in fp.KINDS[fp.PROJECT]:
            out[key] = self.version_text(base, fp.current(fp.slot(fp.PROJECT, data, key)))
        elif kind == "film":  # film:<fid> (its fields and both texts) or film:<fid>/story|script
            fid, sep, k = ident.partition("/")
            film = next((f for f in data.get("films") or [] if f.get("id") == fid), None)
            if film is not None and (not sep or k in fp.FILM_KINDS):
                if not sep:
                    flatten({x: film.get(x) for x in ("title", "about", "order", "budget_usd", "look", "style")} | film_format.of(data, film)
                            | {"review_arrivals": film.get("review_arrivals") and "on"}, "", out)
                    flatten({x: (cut.cuts.finished(film) or {}).get(x) for x in ("state", "evidence")}, "finish", out)
                    out["background"] = background_value(film)
                for x in ([k] if sep else fp.FILM_KINDS):
                    out[x] = self.version_text(base, fp.current(fp.slot("film", film, x)))
        elif kind == "rung":
            sid, _, k = ident.partition("/")
            sc = self.scene_of(L, sid)
            if sc is not None and k in fp.KINDS["scene"]:
                out[k] = self.version_text(base, fp.current(fp.slot("scene", sc, k)))
        elif kind == "scene":
            sc = self.scene_of(L, ident)
            if sc is not None:
                flatten({k: sc.get(k) for k in ("name", "purpose", "order", "track", "motion", "film", "location", "continuity", "guises")}, "", out)
        elif kind == "shot":
            sh = next((x for sc in data["scenes"] for x in sc["shots"] if x["id"] == ident), None)
            if sh is not None:
                sc = next(sc for sc in data["scenes"] if sh in sc["shots"])
                flatten({**sh, "beats": beat_rows.shown(sc, sh.get("beats"))} if sh.get("beats") else sh, "", out, ("id", "artifacts", "status"))
        elif kind in guises.KINDS:
            entry = guises.member(data, kind, ident)
            if entry is not None:
                flatten(guises.plain(data, kind, entry), "", out)
        elif kind == "library":
            entry = next((x for x in fp.library_of(data) if x.get("id") == ident), None)
            if entry is not None:
                flatten(fp.shelf.flat(entry), "", out, ("id", "like", "prompt_fields"))
                out |= {"takes": fp.shelf.told(entry)}
                out["version in use"] = short_value(entry.get("take"))
                made = fp.looks.made_with(entry)
                out["made with"] = short_value(fp.looks.facts(made["recipe"])) if made else ""
        elif kind == "job":
            found = self.find_job(L, ident)
            if found is not None:
                flatten(found[1], "", out, ("id", "prompt", "takes"))
                out["prompt"] = self.version_text(base, fp.current(fp.slot("job", found[1], "prompt")))
                out["package"] = self.package_text(base, ident)
        elif kind == "take":
            jid, _, n = ident.partition("/")
            found = self.find_job(L, jid)
            t = cut.take_of(found[1], n) if found else None
            if t is not None:
                flatten(t, "", out, ("n", "made_with"))
        elif kind in ("audio", "line"):
            sid, _, xid = ident.partition("/")
            sc = self.scene_of(L, sid)
            entry = next((x for x in (fp.laid_sounds(L, sc) if kind == "audio" else sc.get("lines") or []) if x.get("id") == xid),
                         None) if sc else None
            if entry is not None:
                flatten(entry, "", out, ("id", "made_from"))
        elif kind == "session":
            s = next((x for x in data.get("sessions") or [] if x["id"] == ident), None)
            if s is not None:
                out.update(fp.sessions.in_short(s))
        elif key == "project":  # its own fields (project.set), its films, locks and learnings
            flatten({k: data.get(k) for k in ("title", "format", "route")}, "", out)
            flatten(fp.step_models(data), "who answers", out)
            out["background"] = background_value(data)
            out[CHANGE_WORDS["bin_days"]] = short_value(fp.bin_days(data))
            out[CHANGE_WORDS["campaign_file"]] = short_value(fp.campaign_file(data))
            for f in data.get("films") or []:
                flatten({k: f.get(k) for k in ("title", "about", "order", "budget_usd", "look", "style")} | film_format.of(data, f)
                        | {"review_arrivals": f.get("review_arrivals") and "on"}, f"film {f['id']}", out)
                out[f"film {f['id']}.background"] = background_value(f)
            for k in data.get("locks") or []:
                flatten({x: k.get(x) for x in ("kind", "owner", "title", "text", "state")}, f"lock {k.get('id')}", out)
            out["look"] = short_value(data.get("look"))
            out["style"] = short_value(data.get("style"))
            for k in data.get("styles") or []:
                flatten({x: k.get(x) for x in ("title", "note", "words", "refs")}, f"style {k.get('id')}", out)
            for k in data.get("looks") or []:
                flatten({"title": k.get("title"), **self.look_facts(k)}, f"look {k.get('id')}", out)
            for x in data.get("learnings") or []:
                lid = x.get("id")
                out[f"learning {lid}"] = short_value(x.get("text"))
                for k in ("state", "note", "platform"):
                    out[f"learning {lid} {k}"] = short_value(x.get(k))
        for f in data.get("flags") or []:
            if f.get("item") == key:
                out[f"flag {f.get('id')}"] = short_value(f.get("text"))
                for k in ("state", "cause", "note"):
                    out[f"flag {f.get('id')} {k}"] = short_value(f.get(k))
        return out

    # ---- what no longer agrees

    def affected_list(self, name: str, fresh: bool = False, film: dict | None = None) -> list[dict]:
        """fp.affected for the project (film: that film's entries). A read reuses the last list at the same rev for
        AFFECTED_TTL seconds; a save asks for it fresh."""
        rev = self.rev(name)
        key = (name, film["id"] if film else None)
        with self.change_lock:
            hit = self.affected_cache.get(key)
        if not fresh and hit and hit[0] == rev and time.monotonic() - hit[1] < AFFECTED_TTL:
            return hit[2]
        base = self.proj_dir(name).resolve()
        try:
            found = fp.affected(L := fp.Ledger(str(base)).load(), fp.find_film(L.data, film["id"]) if film else None)
        except (fp.LedgerError, fp.UserError) as exc:
            raise HttpError(409, self.scrub(str(exc), name))
        except Exception:
            log.exception("what is out of date in %s could not be worked out", name)
            raise HttpError(500, GENERIC)
        found = [{"item": x.get("item"), "kind": x.get("kind"),
                  **{k: self.scrub(x[k], name) if isinstance(x.get(k), str) else x.get(k) for k in ("text", "cause")}}
                 for x in found if isinstance(x, dict)]
        with self.change_lock:
            self.affected_cache[key] = (rev, time.monotonic(), found)
        return found

    def affected_before(self, name: str) -> list[dict] | None:
        """What was out of date before a save, to tell what the save itself caused: the last list read at this rev, whatever
        its age, else read now; None when it cannot be read."""
        with self.change_lock:
            hit = self.affected_cache.get((name, None))
        if hit and hit[0] == self.rev(name):
            return hit[2]
        try:
            return self.affected_list(name, fresh=True)
        except HttpError:
            return None

    @staticmethod
    def by_item(affected: list, flags: list) -> dict:
        """{key: {affected: n, flags: n}}; flags count those still open or made a task, but not what a review lists: that is
        there to read, and waits on nobody."""
        out: dict = {}
        for x in affected:
            out.setdefault(x.get("item"), {"affected": 0, "flags": 0})["affected"] += 1
        for f in flags:
            if f.get("state") == "task" or (f.get("state") == "open" and not f.get("report")):
                out.setdefault(f.get("item"), {"affected": 0, "flags": 0})["flags"] += 1
        return out

    def affected_view(self, name: str, fid: str | None = None) -> dict:
        """fp affected's list (?film=: that film's entries; the flags stay the world's)."""
        L, _ = self.load(name)
        film = self.film_of(L, name, fid)
        found = self.affected_list(name, film=film)
        flags = L.data.get("flags") or []
        return {"film": film["id"] if film else None, "affected": found, "flags": flags,
                "by_item": self.by_item(found, flags)}

    # ---- reads for the forms

    @staticmethod
    def by_hand(reg, L, jb: dict) -> bool:
        """Whether the job's job.json was written by hand: its route is then the job's own, and the form shows it."""
        written = reg.read_job_json(L, jb)
        return written is not None and reg.by_hand(written)

    def said_in(self, base: Path, data: dict, film: dict) -> dict:
        """What the film's script in use has its people say, by scene; {} when it has none or does not read."""
        cur = fp.current(fp.slot("film", film, "script"))
        text = self.read_project_text(base, cur.get("path"))[0] if cur else None
        return spoken.lines_of(text, data["bible"].get("cast") or {}, fp.NARRATOR) if text else {}
