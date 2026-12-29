"""When each line of a scene is said, on its plan's clock (placed) and on the cut's (on_cut), and what says it there already: the
take that plays, or a sound that was laid for it. The one rule of the rehearsal, the Cut page's lane of lines and the quick
preview's sound. Reads a loaded ledger and the files it names; writes nothing."""
from __future__ import annotations

import functools

from film_production import fp, review_run
from film_production.core import cut, cuts, idents, pace, shelf

GAP_S = 0.3  # between two lines whose times were never set, and before the first of a shot


def flat(text) -> str:
    return fp.model.flat(text or "").strip(" .,!?")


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
    return isinstance(stored, str) and bool(stored) and fp.abs_path(L, stored).is_file()


def _says(L, sc: dict):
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
        if ln.get("clip") and any(r.get("id") == ln["clip"] for r in made.get("refs") or []):
            return True
        words, marks = told(jb["id"], t.get("n"))
        return f"{sc['id']}/{ln['id']}" in marks or bool(flat(ln["text"])) and flat(ln["text"]) in words
    return says


def on_cut(L, sc: dict, shots: list[dict], older: list[dict] = ()) -> list[dict]:
    """placed, on the cut's clock: at_s is where its shot plays there and as far into it as in the plan, inside what plays of it; a shot that plays
    twice says its lines the first time, and one that is left out takes them along. heard_in: "take" when the version that plays
    there says it, "sound" when a sound laid on the cut was made for it, else None; said_by: the versions of its shot that say
    it, for a page that plays another than the cut's. shots, older: as cut.lay takes them."""
    data = L.data
    plan = spans(shots)
    plan += [s for s in spans(older) if not any(x["id"] == s["id"] for x in plan)]
    at = {s["id"]: s for s in plan}
    played, end = {}, 0.0
    for s in [*cut.arranged(data, sc, shots), *cut.left_over(data, sc, shots, list(older))] if plan else []:
        if cut.range_of(s):
            played.setdefault(s["id"], s)
            end = max(end, cut.range_of(s)[1])
    laid = {(x.get("made_from") or {}).get("line") for x in fp.scene_sounds(L, sc) if _there(L, x.get("path"))}
    says, out = _says(L, sc), []
    for x in placed(L, sc, spans(shots) or plan):
        s = played.get(x["shot"])
        if not s:
            continue
        a, b = cut.range_of(s)
        into, planned = max(0.0, x["at_s"] - at[x["shot"]]["start_s"]), at[x["shot"]]["end_s"] - at[x["shot"]]["start_s"]
        over = into - planned  # not below 0: it comes after others of its shot and runs on past its end, as in the plan
        t = b + over if over >= 0 else a + into
        if t >= (end if over >= 0 else b) - 1e-6:  # its moment was trimmed off: it is said as late in the shot as it fits
            t = max(a, b - x["len_s"])
        on = cut.playing(data, sc, s.get("piece"))
        takes = [on] if on else []
        takes += [(jb, v) for jb in sc["jobs"] if cut.holds(sc, jb, s["id"]) for v in cut.videos(jb)[-1:] if not (on and v is on[1])]
        said = [cuts.ref(*y) for y in takes if says(x["line"], *y)]
        heard = "take" if on and cuts.ref(*on) in said and _there(L, on[1].get("path")) else "sound" if x["line"]["id"] in laid else None
        out.append({**x, "at_s": fp.num(round(t, 3)), "heard_in": heard, "said_by": said})
    return sorted(out, key=lambda x: x["at_s"])
