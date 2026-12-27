"""A scene's beats as rows, each with an id of its own.

  scenes[].artifacts.beats.versions[].rows   [{id: b03, text, added?, why?}]: what the beats say, in their order; those of the version in use
                                             are the scene's beats. added: Claude put it in, why: its own word on it
  scenes[].beats_seq                         the last id given; no id is given twice in a scene
  scenes[].shots[].beats                     the ids of the beats it shows. None: nobody said (the plan's row tells). A number stands in
                                             it only where there is no such row (no list yet, or past its end)

The number of a beat is its row's place, computed here and never stored, so adding, moving and removing beats rewrites no shot. An id
that is not in the list in use stays on the shot and is not shown. The version's file is the print of its rows (printed).

Pure functions over a ledger's data; `migrate` brings a ledger from before (beats only in files, a shot's as "1-2") into this shape."""
from __future__ import annotations

import copy
import difflib
import re

from film_production import beats_check as bc

ADDED = re.compile(r"\s*(`?)\[\s*added\s*(?::\s*([^\]\n]*?)\s*)?\]\1", re.I)
OLD = ("out", "came", "swapped")  # what a version noted before rows, to number the shots by
ALIKE = 0.6  # from here on two beats are one, reworded
CURRENT = ["artifacts", "beats", "current"]
VERSIONS = ["artifacts", "beats", "versions"]
MIGRATED = "migrate: the beats of "


class NoList(Exception):
    """The beats list that a change from before rows was made over is not there any more."""


# ----------------------------------------------------------------------------- reading
def _slot(sc: dict) -> dict:
    sl = (sc.get("artifacts") or {}).get("beats")
    return sl if isinstance(sl, dict) and isinstance(sl.get("versions"), list) else {"current": None, "versions": []}


def _version(sc: dict, v) -> dict:
    return next((x for x in _slot(sc)["versions"] if isinstance(x, dict) and x.get("v") == v), {})


def of(sc: dict, v: str | None = None) -> list[dict]:
    """The rows of the scene's beats list in use, or of its version v."""
    return _version(sc, v or _slot(sc).get("current")).get("rows") or []


def numbers(sc: dict, held) -> list[int]:
    """The numbers, as the list in use counts, of the beats a shot holds."""
    if not isinstance(held, list):
        return bc.parse_beat_spec(str(held or "")) or []
    place = {r["id"]: n for n, r in enumerate(of(sc), 1)}
    return sorted({n for x in held if (n := place.get(x) or (int(x) if str(x).isdigit() else None))})


def shown(sc: dict, held) -> str:
    """The same as text: 1-2, 4."""
    return bc._spans(numbers(sc, held)) if isinstance(held, list) else str(held or "")


def named(spec, rows: list[dict]):
    """What a shot holds for beats said by their numbers in this list ("1-2, 4"); words that are no numbers stay as they are."""
    if not isinstance(spec, str):
        return spec
    if not spec.strip():
        return []
    nums = bc.parse_beat_spec(spec)
    return _sorted(rows[n - 1]["id"] if 1 <= n <= len(rows) else str(n) for n in nums) if nums else spec


def _sorted(ids) -> list[str]:
    return sorted(set(ids), key=lambda x: (x.isdigit(), int(re.sub(r"\D", "", x) or 0)))


def told(data: dict, path: list, x):
    """A side of a change as it is read by people: the beats of a shot by their numbers in the list in use now."""
    sc = next((sc for sc in data.get("scenes") or [] if sc["id"] == path[1]), None) if path[0] == "scenes" and path[2:3] == ["shots"] else None
    if sc is None or not (len(path) == 4 or path[4:] == ["beats"]):
        return x
    return shown(sc, x) if len(path) == 5 else {**x, "beats": shown(sc, x["beats"])} if isinstance(x, dict) and x.get("beats") else x


# ----------------------------------------------------------------------------- a text and its rows
def row(words: str) -> dict:
    """A beat's line, without its number, as a row that has no id yet."""
    m, out = ADDED.search(words), {"text": " ".join(ADDED.sub("", words).split())}
    return {**out, **({"added": True} if m else {}), **({"why": m[2]} if m and m[2] else {})}


def line(r: dict) -> str:
    return r["text"] + (f" [added: {r['why']}]" if r.get("why") else " [added]" if r.get("added") else "")


def printed(text: str, rows: list[dict], lines: list[tuple]) -> str:
    """The text with these rows as its numbered beats. lines: those it has (desk/assumed.beat_lines); where they say the same it is
    the text as it stands."""
    if [(n, row(w)) for n, _, _, w in lines] == [(n, {k: v for k, v in r.items() if k != "id"}) for n, r in enumerate(rows, 1)]:
        return text
    out = text.replace("\r\n", "\n").split("\n")
    at = lines[0][1] if lines else next((i + 1 for i, x in enumerate(out) if re.match(r"^##\s+beats\s*$", x, re.I)), None)
    if at is None:
        out, at = [*out, "", "## Beats", ""], len(out) + 3
    mine = {i for _, start, end, _ in lines for i in range(start, end)}
    new = [f"{n}. {line(r)}" for n, r in enumerate(rows, 1)]
    rest = [re.sub(r"\d+", str(len(rows)), x, count=1) if bc.COUNT_LINE.match(x) else x for i, x in enumerate(out) if i >= at and i not in mine]
    return "\n".join([*out[:at], *new, *rest])


def _match(old: list[dict], new: list[dict]) -> list[str | None]:
    """The id that each new row keeps: of the one with the same words; what stands alone between two such, in order when there are as many
    of them; and of one that is much alike."""
    a, b = [r["text"] for r in old], [r["text"] for r in new]
    got: dict[int, int] = {}  # place in new -> place in old
    for i, j, size in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        got.update({j + k: i + k for k in range(size)})
    free = lambda: [i for i in range(len(a)) if i not in got.values()]  # noqa: E731
    for j in range(len(b)):
        if j not in got and (i := next((i for i in free() if a[i] == b[j]), None)) is not None:
            got[j] = i
    j = 0
    while j < len(b):
        end = j
        while end < len(b) and end not in got:
            end += 1
        lo, hi = got[j - 1] if j else -1, got[end] if end < len(b) else len(a)
        between = [i for i in free() if lo < i < hi]
        if len(between) == end - j:
            got.update(zip(range(j, end), between))
        j = end + 1
    alike = sorted(((difflib.SequenceMatcher(None, a[i], b[j], autojunk=False).ratio(), i, j) for i in free() for j in range(len(b)) if j not in got),
                   key=lambda x: (-x[0], x[1], x[2]))
    for like, i, j in alike:
        if like >= ALIKE and j not in got and i not in got.values():
            got[j] = i
    return [old[got[j]]["id"] if j in got else None for j in range(len(b))]


def read_in(sc: dict, entry: dict, words: list[str], was: list[dict], ids: list[str | None] | None = None) -> None:
    """The beats of a text (their lines, without the numbers) become the rows of the version it is. was: the rows of the list it follows, whose ids
    those that match keep; ids: whose each one is, where the press says it (None: a new one)."""
    new, out = [row(w) for w in words], []
    entry["rows"] = out
    for r, i in zip(new, ids if ids is not None else _match(was, new)):
        if i is None:
            sc["beats_seq"] = max([sc.get("beats_seq") or 0, *(int(x["id"][1:]) for v in _slot(sc)["versions"] for x in v.get("rows") or [])]) + 1
            i = f"b{sc['beats_seq']:02d}"
        out.append({"id": i, **r})


def take_numbers(sc: dict) -> bool:
    """A list came into use: a bare number on a shot that is one of its beats becomes that beat. Whether there was any."""
    rows, had = of(sc), False
    for sh in sc.get("shots") or []:
        held = sh.get("beats")
        if isinstance(held, str) or isinstance(held, list) and any(str(x).isdigit() and 0 < int(x) <= len(rows) for x in held):
            now = named(held, rows) if isinstance(held, str) else _sorted(
                rows[int(x) - 1]["id"] if str(x).isdigit() and 0 < int(x) <= len(rows) else x for x in held)
            had, sh["beats"] = had or now != held, now
    return had


def migrate(data: dict, read) -> list[str]:
    """A ledger from before into this shape, in place. read(version entry) -> the lines of its beats, None when its file cannot be read (it is
    tried again at the next load). Returns the log events."""
    n = 0
    for sc in data.get("scenes") or []:
        had, was = False, []
        for x in _slot(sc)["versions"]:
            if isinstance(x, dict) and not isinstance(x.get("rows"), list) and (words := read(x)) is not None:
                read_in(sc, x, words, of(sc, x["parent"]) if x.get("parent") else was)
                for k in OLD:
                    x.pop(k, None)
                had = True
            was = isinstance(x, dict) and x.get("rows") or was
        n += take_numbers(sc) or had
    return [f"{MIGRATED}{n} {'scene' if n == 1 else 'scenes'} are rows with ids of their own, and their shots name them by these"] if n else []


# ----------------------------------------------------------------------------- undoing
def _about(c: dict) -> tuple | None:
    """What of the beats a change is about: which list a scene has in use, or the beats of a shot."""
    p = c["path"]
    if p[0] != "scenes" or len(p) < 4:
        return None
    if p[2:] == CURRENT:
        return p[1], None
    return (p[1], p[3]) if p[2] == "shots" and (len(p) == 4 or p[4:] in (["beats"], ["made_by", "beats"])) else None


def _told(data: dict, found: list[dict], since: list[dict], read) -> list[dict]:
    """The changes of a save in today's shape, where they are from before it: a shot's numbers as the ids of the list that was in use then. since:
    the changes made after them, oldest first."""
    out = []
    for c in found:
        p, sc = c["path"], next((x for x in data["scenes"] if x["id"] == c["path"][1]), None) if c["path"][0] == "scenes" and len(c["path"]) > 1 else None
        if len(p) == 2 and p[0] == "scenes" and isinstance(c.get("after"), dict):  # a scene that came with all it has
            migrate(whole := {"scenes": [copy.deepcopy(c["after"])]}, read)
            c = {**c, "after": whole["scenes"][0]}
        elif sc and p[2:5] == VERSIONS and len(p) == 6 and isinstance(c.get("after"), dict) and "rows" not in c["after"]:
            now = _version(sc, p[5])
            if {k: v for k, v in now.items() if k != "rows"} == {k: v for k, v in c["after"].items() if k not in OLD}:
                c = {**c, "after": copy.deepcopy(now)}
        elif sc and p[2] == "shots" and (len(p) == 4 or p[4:] == ["beats"]):
            after = next((x.get("before") for x in since if x["path"] == [*p[:2], *CURRENT]), _slot(sc).get("current"))
            before = next((x.get("before") for x in found if x["path"] == [*p[:2], *CURRENT]), after)
            for side, v in (("before", before), ("after", after)):
                x = c.get(side)
                held = x.get("beats") if len(p) == 4 and isinstance(x, dict) else x
                if not isinstance(held, str):
                    continue
                if v and not isinstance(_version(sc, v).get("rows"), list) and bc.parse_beat_spec(held):
                    raise NoList
                held = named(held, of(sc, v) if v else [])
                c = {**c, side: {**x, "beats": held} if len(p) == 4 else held}
            if len(p) == 5 and "before" in c and "after" in c and c["before"] == c["after"]:
                continue  # only its number was another one
        out.append(c)
    return out


def _given(c: dict) -> list[str]:
    """The beats a change gave a shot."""
    p, x = c["path"], c.get("after")
    held = x if p[2:3] == ["shots"] and p[4:] == ["beats"] else x.get("beats") if p[2:3] == ["shots"] and len(p) == 4 and isinstance(x, dict) else None
    return held if p[0] == "scenes" and isinstance(held, list) else []


def to_undo(data: dict, save: list[dict], found: list[dict], later: list[tuple], read) -> tuple[list[dict], dict | None]:
    """(the changes `found` of a save in today's shape, the later change that is in the way of putting them back exactly). save: all it changed;
    later: (changes, whether they still stand) of every save after it, newest first. The beats of a shot and the list in use go back only
    from what the save left them at, and a list only while no shot was given a beat that goes with it."""
    since = [c for cs, _ in reversed(later) for c in cs]
    found, mine = _told(data, found, since, read), _told(data, save, since, read)
    about = {a for c in mine if (a := _about(c))}
    if not about:
        return found, None
    stand = []  # (as it is in the log, in today's shape), newest first
    for i, (cs, stands) in enumerate(later):
        for c in cs if stands else ():
            if _about(c):
                try:  # told with all of its save: which list that one put in use
                    told = _told(data, [x for x in cs if x is c or x["path"][2:] == CURRENT], [x for xs, _ in reversed(later[:i]) for x in xs], read)
                except NoList:
                    told = [c]
                stand += [(c, x) for x in told if x["path"] == c["path"]]
    for raw, c in stand:
        if _about(c) in about:
            return found, raw
    for sid in {sid for sid, _ in about}:
        sc = next((x for x in data["scenes"] if x["id"] == sid), None)
        if sc is None:
            continue
        if (sid, None) in about:
            then = of(sc, v) if (v := next(c.get("before") for c in mine if _about(c) == (sid, None))) else []
            goes = {r["id"] for r in of(sc)} - {r["id"] for r in then}
            for raw, c in stand:
                if c["path"][1] == sid and any(x in goes or x.isdigit() and int(x) <= len(then) for x in _given(c)):
                    return found, raw
        elif any(str(x).isdigit() and int(x) <= len(of(sc)) for c in mine if c["path"][1] == sid and _about(c) and isinstance(c.get("before"), list) for x in c["before"]):
            if raw := next((raw for raw, c in stand if _about(c) == (sid, None)), None):
                return found, raw
    return found, None
