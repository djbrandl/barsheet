"""A scene's beats as rows, each with an id of its own; and its shots as the rows of its shot plan.

  scenes[].artifacts.beats.versions[].rows   [{id: b03, text, added?, why?}]: what the beats say, in their order; those of the version in use
                                             are the scene's beats. added: Claude put it in, why: its own word on it
  scenes[].beats_seq                         the last id given; no id is given twice in a scene
  scenes[].shots[].beats                     the ids of the beats it shows. None: nobody said (the plan's row tells). A number stands in
                                             it only where there is no such row (no list yet, or past its end)

The number of a beat is its row's place, computed here and never stored, so adding, moving and removing beats rewrites no shot. An id
that is not in the list in use stays on the shot and is not shown. The version's file is the print of its rows (printed).

  scenes[].shots[]                           what the plan in use says of each shot (kinds.PLANNED), and nothing else does. beside_plan: it is out of
                                             the plan: added by hand beside that version, or left from the version it names
  scenes[].plan.versions[].read              true: its text was read into rows; false: it fails its check, and says nothing of the shots
  scenes[].plan.versions[].rows              {beats: v2, scene: {..}, shots: {sh010: {..}}}: the rows as they were when it went out of use. The
                                             one in use has none: its rows are the shots. Its file is what its print starts from (core/plan.py)

Pure functions over a ledger's data; `migrate` brings a ledger from before (beats only in files, a shot's as "1-2") into this shape."""
from __future__ import annotations

import copy
import difflib
import re

from film_production import beats_check as bc
from film_production.core import kinds

ADDED = re.compile(r"\s*(`?)\[\s*added\s*(?::\s*([^\]\n]*?)\s*)?\]\1", re.I)
OLD = ("out", "came", "swapped")  # what a version noted before rows, to number the shots by
ALIKE = 0.6  # from here on two beats are one, reworded
CURRENT = ["artifacts", "beats", "current"]
VERSIONS = ["artifacts", "beats", "versions"]
MIGRATED = "migrate: the beats of "
PLANS_MIGRATED = "migrate: the shots of "
SCENE, SHOT = kinds.PLANNED["scene"], kinds.PLANNED["shot"]
NOTED = ("action", "want", "turn", "reaction", "pause", "why", "staging")  # what stands in a plan's words, not in its table
TOLD = ("cast", "location")  # what a plan's file says in its words only: read from them by casting.write_down
FIRST = "v0"  # what a shot is left from when no plan was in use before


class NoList(Exception):
    """The beats list that a change from before rows was made over is not there any more."""


class Settled(Exception):
    """All that a change from before did was to leave a value beside the plan, which holds it now."""


# ----------------------------------------------------------------------------- reading
def _slot(sc: dict) -> dict:
    sl = (sc.get("artifacts") or {}).get("beats")
    return sl if isinstance(sl, dict) and isinstance(sl.get("versions"), list) else {"current": None, "versions": []}


def _version(sc: dict, v) -> dict:
    return next((x for x in _slot(sc)["versions"] if isinstance(x, dict) and x.get("v") == v), {})


def of(sc: dict, v: str | None = None) -> list[dict]:
    """The rows of the scene's beats list in use, or of its version v."""
    return _version(sc, v or _slot(sc).get("current")).get("rows") or []


def numbers(sc: dict, held, v: str | None = None) -> list[int]:
    """The numbers, as the list in use (or version v) counts, of the beats a shot holds."""
    if not isinstance(held, list):
        return bc.parse_beat_spec(str(held or "")) or []
    place = {r["id"]: n for n, r in enumerate(of(sc, v), 1)}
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


# ----------------------------------------------------------------------------- the shots as the rows of the plan
def _plan(sc: dict) -> dict:
    sl = sc.get("plan")
    return sl if isinstance(sl, dict) and isinstance(sl.get("versions"), list) else {"current": None, "versions": []}


def plan_in_use(sc: dict) -> dict:
    """The version of the plan in use; {} when there is none."""
    sl = _plan(sc)
    return next((x for x in sl["versions"] if isinstance(x, dict) and x.get("v") == sl.get("current")), {})


def short(sc: dict, sh: dict) -> str:
    return sh["id"].removeprefix(f"{sc['id']}_")


def planned(sc: dict) -> list[dict]:
    """The shots of the plan in use, in the order of their times; every shot of a scene that has no plan, or one that says nothing of them."""
    if not plan_in_use(sc).get("read"):
        return list(sc.get("shots") or [])
    start = lambda sh: r[0] if isinstance(r := sh.get("range_s"), list) and r and isinstance(r[0], (int, float)) else float("inf")  # noqa: E731
    return sorted((sh for sh in sc.get("shots") or [] if sh.get("beside_plan") is None),
                  key=lambda sh: (start(sh), len(short(sc, sh)), short(sc, sh)))


def _part(row_: dict, keys: tuple) -> dict:
    made = {k: row_["made_by"][k] for k in keys if k in (row_.get("made_by") or {})}
    return {**{k: copy.deepcopy(row_[k]) for k in keys if k in row_}, **({"made_by": made} if made else {})}


def kept(sc: dict) -> dict:
    """The rows of the plan in use, as a version keeps them."""
    return {"beats": _slot(sc).get("current"), "scene": _part(sc, SCENE), "shots": {short(sc, sh): _part(sh, SHOT) for sh in planned(sc)}}


def leave(sc: dict, v: str | None) -> None:
    """Version v of the plan goes out of use (another is `current` already): the rows as they are now stay on it."""
    if x := next((x for x in _plan(sc)["versions"] if x.get("v") == v and v != _plan(sc).get("current")), None):
        x["rows"] = kept({**sc, "plan": {**_plan(sc), "current": v}})


def leave_out(sc: dict, named_: set, was: str | None) -> None:
    """The shots a plan that comes into use does not have stay, out of it. named_: those it has, by their short ids."""
    for sh in sc.get("shots") or []:
        if short(sc, sh) not in named_ and sh.get("beside_plan") is None:
            sh["beside_plan"] = was or FIRST


def _give(row_: dict, one: dict, keys: tuple, blank: dict) -> list[str]:
    for k in keys:
        if k in one:
            row_[k] = copy.deepcopy(one[k])
        elif k in blank:
            row_[k] = copy.deepcopy(blank[k])
        else:
            row_.pop(k, None)
    made = {**{k: x for k, x in (row_.get("made_by") or {}).items() if k not in keys}, **(one.get("made_by") or {})}
    if made or "made_by" in row_:
        row_["made_by"] = made
    return list(keys)


def put_in(sc: dict, held: dict, was: str | None, new) -> list[tuple]:
    """The rows a version kept are the scene's again. was: the version they take over from; new(id): an empty shot. [(entry, the keys written)]."""
    done = []
    for nn, one in held["shots"].items():
        sh = next((x for x in sc["shots"] if short(sc, x) == nn), None)
        if sh is None:
            sc["shots"].append(sh := new(f"{sc['id']}_{nn}"))
        sh.pop("beside_plan", None)
        done.append((sh, _give(sh, one, tuple(k for k in SHOT if k in one or k not in TOLD), new(sh["id"]))))
    leave_out(sc, set(held["shots"]), was)
    done.append((sc, _give(sc, held["scene"], tuple(k for k in SCENE if k in held["scene"]), {})))
    take_numbers(sc)
    return done


def beats_then(sc: dict, entry: dict) -> str | None:
    """The version of the beats list that was the newest when a version of the plan was made: its numbers are that one's."""
    return next((x["v"] for x in reversed(_slot(sc)["versions"]) if str(x.get("date") or "") <= str(entry.get("date") or "")), None)


def _from_file(sc: dict, entry: dict, got: dict) -> dict:
    """What a version's file says (its beats by their numbers), as the rows it keeps. The purpose is the scene's own: no plan gave it."""
    v = beats_then(sc, entry)
    says = {k: x for k, x in got["scene"].items() if k in SCENE and k != "purpose"}
    by = lambda one: {**one, "made_by": {k: "ai" for k in one if k != "keyframe_candidate"}}  # noqa: E731
    return {"beats": v, "scene": by(says) if says else {}, "shots": {nn: by({**f, "beats": named(f.get("beats"), of(sc, v))}) for nn, f in got["shots"].items()}}


def _fill(data: dict, sc: dict, got: dict, new, was: str | None, who, marks) -> None:
    """What was read from the file of the plan in use until now comes to stand on the shots: only where one holds nothing and nobody cleared it.
    What was made from a shot as it was read is made from it still."""
    blank = lambda row_, k: row_.get(k) in (None, "", []) and k not in (row_.get("made_by") or {}) and k not in (row_.get("who_by") or {})  # noqa: E731
    gone = {c["path"][3] for e in data.get("log") or [] for c in e.get("changes") or [] if "after" not in c and c["path"][:3] == ["scenes", sc["id"], "shots"] and len(c["path"]) == 4}
    told, todo = who(sc), []
    for nn, f in got["shots"].items():
        sh = next((x for x in sc["shots"] if short(sc, x) == nn), None)
        if sh is None:
            if (sid := f"{sc['id']}_{nn}") in gone:
                continue
            sc["shots"].append(sh := new(sid))
        sh.pop("beside_plan", None)
        cast, place = told.get(sh["id"]) or ([], None)
        read = [(k, f[k]) for k in NOTED if k in f] + [("cast", cast), ("location", place if place != sc.get("location") else None)]
        sh.update({k: copy.deepcopy(x) for k, x in read if x and blank(sh, k)})
        todo += [(sh, k, named(x, of(sc)) if k == "beats" else x) for k, x in f.items() if k not in NOTED and blank(sh, k)]
    sc.update({k: x for k, x in got["scene"].items() if k in SCENE and blank(sc, k)})
    agreed = {k for k, (held, key, now) in marks().items() if held.get(key) == now} if todo else ()
    for sh, k, x in todo:
        sh[k] = x
    for k, (held, key, now) in marks().items() if agreed else ():
        if k in agreed:
            held[key] = now
    leave_out(sc, set(got["shots"]), was)


def migrate_plans(data: dict, read, new, who, marks) -> list[str]:
    """A ledger from before into this shape, in place. read(version entry) -> {scene, shots: {sh010: fields}} as its file says, False when that fails
    its check, None when it cannot be read (tried again at the next load); new(id): an empty shot; who(scene) -> {shot: (its cast, its
    place)} as told until now; marks() -> {whose: (what holds the mark of what it was made from, its key, that mark now)}. Returns the log events."""
    n = 0
    for sc in data.get("scenes") or []:
        had, was = sc.pop("left_apart", None) is not None, None
        for x in _plan(sc)["versions"]:
            if not isinstance(x, dict):
                continue
            now = x.get("v") == _plan(sc).get("current")
            if now and "rows" in x:  # an Undo of a change from before put it in use
                x.pop("rows")
                had = True
            if "read" not in x or x["read"] and not now and "rows" not in x:
                got = read(x)
                if got is not None:
                    if got and now and "read" not in x:
                        _fill(data, sc, got, new, was, who, marks)
                    elif got and not now:
                        x["rows"] = _from_file(sc, x, got)
                    x["read"], had = bool(got), True
            was = x.get("v")
        n += had
    return [f"{PLANS_MIGRATED}{n} {'scene' if n == 1 else 'scenes'} are what the plan says of them"] if n else []


# ----------------------------------------------------------------------------- undoing
def _about(c: dict) -> tuple | None:
    """What of the beats a change is about: which list a scene has in use, or the beats of a shot."""
    p = c["path"]
    if p[0] != "scenes" or len(p) < 4:
        return None
    if p[2:] == CURRENT:
        return p[1], None
    return (p[1], p[3]) if p[2] == "shots" and (len(p) == 4 or p[4:] in (["beats"], ["made_by", "beats"])) else None


def _touches(c: dict) -> tuple | None:
    """What a change is to the plan: (scene, "plan" | "list" | None, shot or None, field). `*` is a whole shot; the times of a scene's shots are one."""
    p = c["path"]
    if p[0] != "scenes" or len(p) < 3 or p[2] == "shots" and len(p) < 4:
        return None
    if p[2:] in (["plan", "current"], CURRENT):
        return p[1], "plan" if p[2] == "plan" else "list", None, None
    at = p[3:] if p[2] == "shots" else p[1:]
    if p[2] == "shots" and len(p) == 4:
        return (p[1], None, p[3], "*") if "before" not in c or "after" not in c else None
    key = at[2] if at[1] == "made_by" and len(at) > 2 else at[1]
    if p[2] == "shots":
        return (p[1], None, p[3], key) if key in SHOT or key == "beside_plan" else None
    return (p[1], None, None, key) if key in (*SCENE, "location", "track", "track_by") else None


def _in_the_way(mine: list[tuple], c: dict, undo: bool) -> bool:
    """Whether a later change stands on what these are: then putting them back alone would give something no press gave. undo: it was the Undo
    of an earlier one, which these did not hinder, so it only counts where it wrote the same."""
    t = _touches(c)
    if t is None:
        return False
    for sid, what, shot, key in mine:
        if sid != t[0]:
            continue
        if not undo and (what == "plan" and (t[1] == "plan" or t[3] == "*") or t[1] == "plan" and (what is None or what == "list")):
            return True
        if what is None and t[1] is None:
            if "range_s" in (key, t[3]) and {key, t[3]} <= {"range_s", "*"}:
                return True
            if shot == t[2] and (key == t[3] or "*" in (key, t[3])):
                return True
    return False


def _given_since(data: dict, c: dict, since: list[dict]) -> dict:
    """A shot as a change from before the plan's rows left it, with what their migration put on it: what nobody changed since and is there now."""
    p, sc = c["path"], next((x for x in data["scenes"] if x["id"] == c["path"][1]), {})
    now = next((x for x in sc.get("shots") or [] if x["id"] == p[3]), None)
    if now is None or not isinstance(c.get("after"), dict):
        return c
    came = {k: copy.deepcopy(now[k]) for k in (*SHOT, "beside_plan") if k in now and c["after"].get(k) in (None, "", []) and now[k] != c["after"].get(k)
            and not any(x["path"][:5] == [*p, k] for x in since)}
    return {**c, "after": {**c["after"], **came}} if came else c


def _told(data: dict, found: list[dict], since: list[dict], read, plans) -> list[dict]:
    """The changes of a save in today's shape, where they are from before it: a shot's numbers as the ids of the list that was in use then. since:
    the changes made after them, oldest first."""
    out = []
    for c in found:
        p, sc = c["path"], next((x for x in data["scenes"] if x["id"] == c["path"][1]), None) if c["path"][0] == "scenes" and len(c["path"]) > 1 else None
        if len(p) == 2 and p[0] == "scenes" and isinstance(c.get("after"), dict):  # a scene that came with all it has
            migrate(whole := {**data, "scenes": [copy.deepcopy(c["after"])]}, read)
            plans(whole)
            c = {**c, "after": whole["scenes"][0]}
        elif sc and p[2:5] == VERSIONS and len(p) == 6 and isinstance(c.get("after"), dict) and "rows" not in c["after"]:
            now = _version(sc, p[5])
            if {k: v for k, v in now.items() if k != "rows"} == {k: v for k, v in c["after"].items() if k not in OLD}:
                c = {**c, "after": copy.deepcopy(now)}
        elif sc and p[2:4] == ["plan", "versions"] and len(p) == 5 and isinstance(c.get("after"), dict) and "read" not in c["after"]:
            now = next((x for x in _plan(sc)["versions"] if x.get("v") == p[4]), {})
            if {k: v for k, v in now.items() if k not in ("read", "rows")} == {k: v for k, v in c["after"].items() if k != "rows"}:
                c = {**c, "after": copy.deepcopy(now)}
        elif sc and p[2] == "left_apart":
            continue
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
            if len(p) == 4 and "before" not in c:
                c = _given_since(data, c, since)
        out.append(c)
    return out


def _given(c: dict) -> list[str]:
    """The beats a change gave a shot."""
    p, x = c["path"], c.get("after")
    held = x if p[2:3] == ["shots"] and p[4:] == ["beats"] else x.get("beats") if p[2:3] == ["shots"] and len(p) == 4 and isinstance(x, dict) else None
    return held if p[0] == "scenes" and isinstance(held, list) else []


def to_undo(data: dict, save: list[dict], found: list[dict], later: list[tuple], read, plans) -> tuple[list[dict], dict | None]:
    """(the changes `found` of a save in today's shape, the later change that is in the way of putting them back exactly). save: all it changed;
    later: (changes, whether they still stand, whether it was an Undo) of every save after it, newest first. The beats of a shot and the list in use go back only
    from what the save left them at, and a list only while no shot was given a beat that goes with it. A plan, and what a plan holds, goes back only while no plan came into use since,
    and a field only from what the save left it at. read, plans: as migrate and migrate_plans have them."""
    since = [c for cs, _, _ in reversed(later) for c in cs]
    if save and all(c["path"][2:3] == ["left_apart"] for c in save):
        raise Settled
    found, mine = _told(data, found, since, read, plans), _told(data, save, since, read, plans)
    touched = [t for c in mine if (t := _touches(c))]
    if raw := next((c for cs, stands, undo in later if stands for c in cs if _in_the_way(touched, c, undo)), None):
        return found, raw
    about = {a for c in mine if (a := _about(c))}
    if not about:
        return found, None
    stand = []  # (as it is in the log, in today's shape), newest first
    for i, (cs, stands, _) in enumerate(later):
        for c in cs if stands else ():
            if _about(c):
                try:  # told with all of its save: which list that one put in use
                    told = _told(data, [x for x in cs if x is c or x["path"][2:] == CURRENT], [x for xs, _, _ in reversed(later[:i]) for x in xs], read, plans)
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
