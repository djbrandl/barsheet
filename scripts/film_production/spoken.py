"""When each line of a scene is said, on its plan's clock (placed) and on the cut's (on_cut), and what says it there already: the
take that plays, or a sound that was laid for it. The one rule of the rehearsal, the Cut page's lane of lines and the quick
preview's sound. Reads a loaded ledger and the files it names; writes nothing."""
from __future__ import annotations

import functools
import os
import shutil
from pathlib import Path

from film_production import fp, review_run
from film_production.core import cut, cuts, idents, mix, pace, shelf

GAP_S = 0.3  # between two lines whose times were never set, and before the first of a shot
EARLY_S, LATE_S = 0.3, 0.9  # a take says a line about when it was asked to: what is set of the line's volume holds from so long before it until so long after


def flat(text) -> str:
    return fp.model.flat(text or "").strip(" .,!?")


@functools.lru_cache(maxsize=4096)
def _sound(tool: str | None, path: str, size: int, changed: int) -> bool | None:
    """Whether a video file holds sound, read once for the file as it is now; None when ffprobe is not there or cannot read it."""
    got = review_run.probe(review_run.tool_cmd(tool), Path(path)) if tool else None
    return got["sound"] if got and got["size"] else None


def soundless(L, t: dict) -> bool:
    """Whether a take's file is known to hold no sound at all: such a take says nothing, whatever it was sent."""
    try:
        f = fp.abs_path(L, t["path"])
        at = f.stat()
    except (OSError, KeyError, TypeError, ValueError):
        return False
    return _sound(os.environ.get("FILM_FFPROBE") or shutil.which("ffprobe"), str(f), at.st_size, at.st_mtime_ns) is False


def spans(shots: list[dict]) -> list[dict]:
    """The shots with a time, as {id, start_s, end_s}, in the order of their times."""
    return sorted(({"id": s["id"], "start_s": r[0], "end_s": r[1]} for s in shots if (r := cut.range_of(s))), key=lambda s: (s["start_s"], s["end_s"]))


def after(rows: list[dict], start: float) -> float:
    """The first free moment from there on: a line whose time was never set follows what is said before it."""
    return max([start, *(x["at_s"] + x["len_s"] + GAP_S for x in rows if x["at_s"] >= start - 1e-6)])


def _by_time(shots: list[dict], t: float) -> str | None:
    """The shot that plays at a time; between two or after the last, the one before it."""
    now = next((s for s in shots if s["start_s"] - 1e-6 <= t < s["end_s"] - 1e-6), None)
    now = now or next((s for s in reversed(shots) if s["start_s"] <= t), None) or next(iter(shots), None)
    return now and now["id"]


def placed(L, sc: dict, shots: list[dict]) -> list[dict]:
    """The scene's lines on its plan's clock, in the order they are said: [{line, shot, placed, at_s, len_s, timed, path, in_s}].
    shots: as spans gives them. shot: the one whose seconds hold its time; for a line with no time, the one whose words hold it.
    path: its own recording, else the newest voice made of it as it is now, else None; timed: its length is the recording's."""
    says = {s.id: [flat(x) for x in s.says()] for s in fp.model.World(fp, L).scene(sc["id"]).shots}
    out = []
    for ln in sorted(sc.get("lines") or [], key=lambda x: (x.get("at_s") is None, x.get("at_s") or 0)):
        clip = fp.recordings.of(L.data, ln) if fp.recordings.there(fp, L, ln) else None
        made = [] if clip else [x for x in fp.line_sounds(L.data, sc, ln["id"]) if fp.sound_is_current(L.data, ln, x)]
        at, holds = ln.get("at_s"), next((s for s in shots if flat(ln["text"]) in says.get(s["id"], ())), None)
        t = fp.num(round(after(out, holds["start_s"] + GAP_S if holds else 0) if at is None else at, 3))
        out.append({"line": ln, "shot": holds["id"] if at is None and holds else _by_time(shots, t), "placed": at is not None, "at_s": t,
                    "len_s": clip["seconds"] if clip and clip.get("seconds") else pace.line_s(ln["text"]), "timed": bool(clip and clip.get("seconds")),
                    "path": shelf.path(clip) if clip else made[-1].get("path") if made else None, "in_s": made[-1].get("in_s") or 0 if made else 0})
    return sorted(out, key=lambda x: x["at_s"])


def _there(L, stored) -> bool:
    return fp.files_.there(L.dir, stored)


def sent(L, sc: dict):
    """(line, job, take) -> whether the take was sent the line: its recording, or its words in the prompt it was made with."""
    @functools.lru_cache(maxsize=None)
    def told(jid: str, n) -> tuple[str, frozenset]:
        jb = next(x for x in sc["jobs"] if x["id"] == jid)
        t = cut.take_of(jb, n)
        want = ((t.get("made_with") or {}).get("prompt") or {}).get("v")
        v = next((x for x in (jb.get("prompt") or {}).get("versions") or [] if want and x.get("v") == want), None) or fp.current(jb.get("prompt") or {})
        try:  # a line that was reworded since is still the one its prompt names by its mark
            marks = idents.said_in(fp.abs_path(L, v["path"]).read_bytes()) if v else []
        except OSError:
            marks = []
        return flat(review_run.prompt_text(L, jb, t)[1]), frozenset(marks)

    def says(ln: dict, jb: dict, t: dict) -> bool:
        made = t.get("made_with") or {}
        if made.get("own") or jb.get("sound") is False or (made.get("settings") or {}).get("sound") is False:
            return False  # the director's own file was sent nothing, and a silent take says nothing
        if not (ln.get("clip") and any(r.get("id") == ln["clip"] for r in made.get("refs") or [])):
            words, marks = told(jb["id"], t.get("n"))
            if f"{sc['id']}/{ln['id']}" not in marks and not (flat(ln["text"]) and flat(ln["text"]) in words):
                return False
        return not soundless(L, t)  # it was sent the line, but a file with no sound in it says nothing
    return says


def moment(sc: dict, jb: dict, t: dict, shots: list[dict], x: dict) -> float | None:
    """When a take says a line (a row of placed), on the clock of its own file; None: where its shot is in the file is not known. A line with no time of
    its own is said inside its shot, however late the guess is."""
    s = next((s for s in spans(shots) if s["id"] == x["shot"]), None)
    at = cut.starts_at(sc, jb, t, shots, s["id"]) if s else None
    if at is None:
        return None
    into, long = max(0.0, x["at_s"] - s["start_s"]), dict(cut.filmed(t).short(sc)).get(cut.short_id(sc, s["id"])) or s["end_s"] - s["start_s"]
    return fp.num(round(at + (into if x["placed"] else min(into, max(0.0, long - 2 * cut.MOMENT_S))), 3))


def _playing(L, sc: dict, shots: list[dict], older: list[dict]) -> list[tuple[str, float, float]]:
    """(version, start, end in its file) of what is heard of the versions on the cut: as their pictures play, or as their own sound was set apart."""
    pieces = [x for x in cut.lay(L.data, sc, shots, older) if _there(L, x["take"].get("path"))]
    split = cut.heard(pieces, max((x["end_s"] for x in pieces), default=0.0))
    apart = {i for y in split for i in y["of"]}
    return [(cuts.ref(x["job"], x["take"]), x["in_s"], x["in_s"] + x["end_s"] - x["start_s"]) for x in [*(x for i, x in enumerate(pieces) if i not in apart), *split]]


def swells(said: list[dict]) -> list[dict]:
    """Where a version on the cut is louder or quieter for a line that it is heard to say: [{take, from_s, to_s, gain_db, line}], on its file's clock. All of its sound is,
    for the time of the line: its file holds one sound. Where the next line begins, the one before it ends. said: as on_cut gives it."""
    out = []
    for x in said:
        if x["heard_in"] != "take" or not (db := mix.num_db(x["line"])):
            continue
        for y in x["said_by"]:
            after_ = [z["at_s"] for o in said if o is not x for z in o["said_by"] if z["take"] == y["take"] and z["at_s"] > y["at_s"]]
            out.append({"take": y["take"], "from_s": max(0.0, y["at_s"] - EARLY_S), "gain_db": db, "line": x["line"]["id"],
                        "to_s": min([y["at_s"] + x["len_s"] + LATE_S, *(t - EARLY_S for t in after_)])})
    return [s for s in out if s["to_s"] > s["from_s"]]


def on_cut(L, sc: dict, shots: list[dict], older: list[dict] = ()) -> list[dict]:
    """placed, on the cut's clock: a line keeps its moment in the picture, as a laid sound does, and is said inside what plays of its shot when that
    moment is trimmed off; a shot that plays twice says its lines the first time, and one that is left out takes them along. heard_in: "take" when a
    version that plays was sent it and plays its moment, "sound" when a sound laid on the cut was made for it, else None. laid: "heard" or
    "muted", of that sound, whatever else says the line. said_by: [{take, at_s}], the versions of its shot that were sent it and when each
    says it in its own file, for who plays others than the cut's or knows how long the files are. shots, older: as cut.lay takes them."""
    data = L.data
    plan = spans(shots)
    plan += [s for s in spans(older) if not any(x["id"] == s["id"] for x in plan)]
    at = {s["id"]: s for s in plan}
    played, end = {}, 0.0
    for s in [*cut.arranged(data, sc, shots), *cut.left_over(data, sc, shots, list(older))] if plan else []:
        if cut.range_of(s):
            played.setdefault(s["id"], s)
            end = max(end, cut.range_of(s)[1])
    laid = {}
    for x in fp.scene_sounds(L, sc):
        if (lid := cuts.made_for(x)) and _there(L, x.get("path")) and laid.get(lid) != "heard":
            laid[lid] = "muted" if x.get("mute") else "heard"
    says, every, heard, out = sent(L, sc), [*shots, *older], _playing(L, sc, shots, list(older)), []
    for x in placed(L, sc, spans(shots) or plan):
        s = played.get(x["shot"])
        if not s:
            continue
        a, b = cut.range_of(s)
        on = cut.playing(data, sc, s.get("piece"))
        # as far as the start of the piece was moved in its file, its lines move the other way: what cut.follow does for the laid sounds
        by = (cut.starts_at(sc, *on, every, x["shot"]) or 0) - src[0] if on and (src := cut.source_of(data, sc, every, s["piece"])) else 0
        into, planned = max(0.0, x["at_s"] - at[x["shot"]]["start_s"]), at[x["shot"]]["end_s"] - at[x["shot"]]["start_s"]
        over = into - planned  # not below 0: it comes after others of its shot and runs on past its end, as in the plan
        t = b + over if over >= 0 else max(a, a + into + by)
        if t >= (end if over >= 0 else b) - 1e-6:  # its moment was trimmed off: it is said as late in the shot as it fits
            t = max(a, b - x["len_s"])
        takes = [on] if on else []
        takes += [(jb, v) for jb in sc["jobs"] if cut.holds(sc, jb, s["id"]) for v in cut.videos(jb)[-1:] if not (on and v is on[1])]
        said = [{"take": cuts.ref(*y), "at_s": m} for y in takes if says(x["line"], *y) and (m := moment(sc, *y, every, x)) is not None]
        own = any(y["take"] == ref and cut.in_part(y["at_s"], *part) for y in said for ref, *part in heard)
        lies = laid.get(x["line"]["id"])
        out.append({**x, "at_s": fp.num(round(t, 3)), "heard_in": "take" if own else "sound" if lies else None, "laid": lies, "said_by": said})
    return sorted(out, key=lambda x: x["at_s"])
