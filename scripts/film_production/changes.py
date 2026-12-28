"""What one save changed in a ledger, and putting it back: pure functions over the ledger's data. fp.py keeps the changes
of a save on its log entry (Ledger.save), reads them back (fp history) and undoes them (fp revert). Nothing here reads
or writes a file.

A change is {"path": [...], "before", "after"}: the keys from the top of the ledger down to what changed. An entry of a
list that has ids is named by its id (a version by v, a take by n), never by its place. A side with no value has no key:
no "before" is something added, no "after" something removed ("at": its place in the list). A list whose entries have no
id (notes, a job's references) is changed by a cut: {"path", "cut": place, "before": [...], "after": [...]}. The order of a
list with ids is the path ending in ORDER, before and after being its ids."""
from __future__ import annotations

import copy

from film_production.core import cuts, idents, shelf

BOOK_KIND = {book: kind for kind, book in idents.KINDS.items()}
MISSING = object()  # no value at all, which is not the value None
ORDER = "(order)"
NOT_RECORDED = ("updated", "log", "bar_s", "removed_max", "bin_since", "campaign_open")  # follow from the rest, or only ever go up (as *_seq does)
NAMED = (("bible", "cast"), ("bible", "locations"), ("bible", "props"), ("gates",))  # held by name: their keys are names, never fields
# what later work stands on: put back only while it is still as the change left it
STANDING = ("current", "verdict", "state", "grade")


class ChangedSince(Exception):
    """What the change touched is no longer as it left it; path is where, and by says of a later change whether it did that: one at the path, inside it or
    around it, unless given."""

    def __init__(self, path, by=None):
        super().__init__("changed since")
        self.path = list(path)
        self.by = by or (lambda c: c["path"][:len(self.path)] == self.path or self.path[:len(c["path"])] == c["path"])


def id_key(*lists) -> str | None:
    """The key that tells the entries of these lists apart: id, v or n; None when none does."""
    entries = [x for xs in lists for x in xs]
    if not entries or not all(isinstance(x, dict) for x in entries):
        return None
    return next((k for k in ("id", "v", "n") if all(x.get(k) is not None for x in entries)
                 and all(len({str(x[k]) for x in xs}) == len(xs) for xs in lists)), None)


def _in_cut(path) -> bool:
    """Whether what is at the path is a cut (core/cuts.py): of a film, or of a scene in none."""
    return len(path) == 4 and path[0] == "films" and path[2] == "cuts" or len(path) == 3 and path[0] == "scenes" and path[2] == "cut"


def _skipped(path: tuple, key: str) -> bool:
    if path in NAMED:
        return False
    if key in ("gone", "away") and _in_cut(path):  # what a cut keeps of what is not there: it follows from what goes and comes
        return True
    return (key in NOT_RECORDED or key.endswith("_seq")
            or (key == "status" and path[:1] == ("scenes",) and len(path) in (2, 4)))  # a scene's, a shot's: derived


def _empty_like(x, path: tuple):
    """What a reader takes an absent value for where x is on the other side: an empty slot, holder or list; MISSING for
    anything else."""
    if path[-1:] in (("artifacts",), ("made_by",)) or path in NAMED:  # who made each property: one by one
        return {}
    if isinstance(x, dict) and "versions" in x and "current" in x:
        return {"current": None, "versions": []}
    return [] if isinstance(x, list) and all(isinstance(e, dict) for e in x) else MISSING


def diff(a, b, path: tuple = ()) -> list[dict]:
    """The changes that lead from a to b."""
    if a is MISSING:
        a = _empty_like(b, path)
    if b is MISSING:
        b = _empty_like(a, path)
    if a is b or a == b:
        return []
    if isinstance(a, dict) and isinstance(b, dict):
        return [c for k in dict.fromkeys([*a, *b]) if not _skipped(path, k)
                for c in diff(a.get(k, MISSING), b.get(k, MISSING), (*path, k))] + (cuts.aside(a, b, path) if _in_cut(path) else [])
    if isinstance(a, list) and isinstance(b, list):
        key = id_key(a, b)
        if key:
            return _diff_entries(a, b, key, path)
        if all(isinstance(x, dict) for x in [*a, *b]):
            i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            j = next((j for j, (x, y) in enumerate(zip(a[i:][::-1], b[i:][::-1])) if x != y),
                     min(len(a), len(b)) - i)
            return [{"path": list(path), "cut": i, "before": a[i:len(a) - j], "after": b[i:len(b) - j]}]
    return [{"path": list(path), **({} if a is MISSING else {"before": a}), **({} if b is MISSING else {"after": b})}]


def _diff_entries(a: list, b: list, key: str, path: tuple) -> list[dict]:
    old, new = ({str(x[key]): x for x in xs} for xs in (a, b))
    out = [{"path": [*path, k], "before": x, "at": i} for i, (k, x) in enumerate(old.items()) if k not in new]
    for i, (k, x) in enumerate(new.items()):
        out += diff(old[k], x, (*path, k)) if k in old else [{"path": [*path, k], "after": x, "at": i}]
    if [k for k in old if k in new] != [k for k in new if k in old]:
        out.append({"path": [*path, ORDER], "before": list(old), "after": list(new)})
    return out


def at(data, path):
    """The value at a path, MISSING when there is none."""
    x = data
    for k in path:
        if isinstance(x, dict):
            x = x.get(k, MISSING)
        elif isinstance(x, list):
            key = id_key(x)
            x = ([str(e[key]) for e in x] if key else []) if k == ORDER else next(
                (e for e in x if key and str(e[key]) == k), MISSING)
        else:
            return MISSING
    return x


def _plain(x) -> bool:
    """A field's value, not an entry or a list of them: an older one can replace it whatever it is now."""
    return not isinstance(x, dict) and not (isinstance(x, list) and any(isinstance(e, dict) for e in x))


LINKS = ("cast", "scenes", "locations", "props")  # what a library entry is of: lists of names


def _names(path: list) -> bool:
    """A list of names of which an undo takes back only its own: a library entry's links, the takes a piece was given, the scenes the director arranged."""
    k = path[-1]
    return path[0] == "library" and k in LINKS or k == "takes" and path[-3:-2] in (["pieces"], ["left_out"], ["gone"]) or k == "arranged" and _in_cut(path[:-1])


def put_back(data, changes: list[dict]) -> None:
    """Undo a save's changes in data, in place. Raises ChangedSince when something it added, removed or decided was
    changed again since; a plain field goes back whatever it holds now."""
    added = [c for c in changes if "before" not in c and "at" in c]
    for c in added + [c for c in changes if c not in added]:  # what was added goes first: the old places hold again
        _put_back(data, c)


def _put_back(data, c: dict) -> None:
    path, k = c["path"], c["path"][-1]
    box = at(data, path[:-1])
    if box is MISSING and path[-2:-1] == ["made_by"] and isinstance(owner := at(data, path[:-2]), dict):
        box = owner["made_by"] = {}
    if box is MISSING and path[-2:-1] == ["guises"] and isinstance(owner := at(data, path[:-2]), dict):  # the last look with a picture went
        box = owner["guises"] = []
    if box is MISSING and path[0] == "library" and path[2:-1] == ["takes"] and isinstance(owner := at(data, path[:-2]), dict):
        box = shelf.made_room(owner)
    if not isinstance(box, (dict, list)):
        raise ChangedSince(path)
    now, after = at(data, path), c.get("after", MISSING)
    before = copy.deepcopy(c["before"]) if "before" in c else MISSING
    if "cut" in c:
        xs = [] if now is MISSING or now is None else now
        i = c["cut"]
        if xs[i:i + len(after)] != after:  # moved by a later change: found again only where it is the one match
            hits = [j for j in range(len(xs) - len(after) + 1) if xs[j:j + len(after)] == after]
            if len(hits) != 1:
                raise ChangedSince(path)
            i = hits[0]
        box[k] = [*xs[:i], *before, *xs[i + len(after):]]
        return
    if not diff(now, before, tuple(path)):
        return
    if _names(path) and diff(now, after, tuple(path)):  # only what this change took or gave: newer links stay
        old, gave, xs = ([] if x is MISSING or x is None else x for x in (before, after, now))
        xs = [*(x for x in old if x not in gave or x in xs), *(x for x in xs if x not in old and x not in gave)]
        if xs or before is not MISSING:
            box[k] = xs
        else:
            box.pop(k, None)
        return
    standing = k in STANDING or path[0] == "library" and k == "take" or (k == "sha1" and path[-3:-2] == ["versions"]) or (  # a version's words, edited in place
        k == "cut" and path[0] == "films" and len(path) == 3)  # which cut is in use
    if diff(now, after, tuple(path)) and (standing or not all(_plain(x) for x in (now, before, after))):
        raise ChangedSince(path)
    if isinstance(box, dict):
        if before is MISSING:
            box.pop(k, None)
        else:
            box[k] = before
    elif k == ORDER:
        key, place, i = id_key(box), {x: i for i, x in enumerate(before)}, -1
        rank = {}
        for e in box:  # a piece of a cut that came in since stays behind the one it follows
            i = rank[str(e[key])] = place.get(str(e[key]), i if path[-2] == "pieces" else len(place))
        box.sort(key=lambda e: rank[str(e[key])])
    elif now is MISSING:
        box.insert(_by_number(box, k) if path[0] == "library" and len(path) == 2 else min(c.get("at", len(box)), len(box)), before)
    elif before is MISSING:
        box.remove(now)
    else:
        box[box.index(now)] = before


def _by_number(box: list, rid: str) -> int:
    """Where an entry of the library stands: they are in the order of their numbers, whatever came and went since."""
    number = lambda x: (len(x), x)  # noqa: E731  (r999 before r1000)
    return next((i for i, x in enumerate(box) if number(str(x["id"])) > number(rid)), len(box))


def removed(a, b, path: tuple = ()) -> list[tuple]:
    """The entries a holds and b no longer does, as (name, entry): a scene, a cast member, a version, a segment of a
    chain. Judged by what is gone, however the save wrote it (an emptied list, None, a holder taken away whole). A field
    that is cleared or a gate that is reset holds no entry."""
    if a == b:
        return []
    if isinstance(a, dict):
        b, out = b if isinstance(b, dict) else {}, []
        for k, x in a.items():
            if path in NAMED[:-1] and k not in b:  # a gate that is reset holds no entry
                out.append((k, x))
            elif not _skipped(path, k) and not (_in_cut(path) and k in ("pieces", "left_out")):  # a shot out of the cut is not gone
                out += removed(x, b.get(k), (*path, k))
        return out
    if not isinstance(a, list) or not a or not all(isinstance(x, dict) for x in a):
        return []
    b = [x for x in b if isinstance(x, dict)] if isinstance(b, list) else []
    key = id_key(a, b)
    if key:
        now = {str(x[key]): x for x in b}
        return [e for x in a for e in (removed(x, now[str(x[key])], (*path, str(x[key]))) if str(x[key]) in now
                                       else [(str(x[key]), x)])]
    if len(b) < len(a):  # no names to tell them by: what b has no equal of
        return [(path[-1], x) for x in a if x not in b] or [(path[-1], a[-1])]
    return []


def items_of(path, film=None, names=None) -> list[tuple[str, int]]:
    """The items a change belongs to, outermost first: (thread key, how much of the path names it). film: the id of the
    film a scene is in; names: the world's (idents.names_of), for a change of a name itself."""
    p = [str(x) for x in path]
    out = [("project", 0)]
    if p[0] == "scenes" and len(p) > 1 and p[1] != ORDER:
        sid = p[1]
        out += ([(f"film:{film}", 0)] if film else []) + [(f"scene:{sid}", 2)]
        head, ident = (p[2:4] + [None, None])[:2]
        ident = None if ident == ORDER else ident
        if head == "plan":
            out.append((f"rung:{sid}/plan", 3))
        elif ident and head == "artifacts":
            out.append((f"rung:{sid}/{ident}", 4))
        elif head == "audio":
            out += [(f"timeline:{sid}", 2)] + ([(f"audio:{sid}/{ident}", 4)] if ident else [])
        elif ident and head in ("shots", "jobs", "lines"):
            out.append(({"shots": f"shot:{ident}", "jobs": f"job:{ident}", "lines": f"line:{sid}/{ident}"}[head], 4))
            if head == "jobs" and len(p) > 5 and p[4] == "takes" and p[5] != ORDER:
                out.append((f"take:{ident}/{p[5]}", 6))
    elif p[0] == "films" and len(p) > 1 and p[1] != ORDER:
        out.append((f"film:{p[1]}", 2))
        if len(p) > 3 and p[2] == "artifacts":
            out.append((f"film:{p[1]}/{p[3]}", 4))
    elif p[0] == "artifacts" and len(p) > 1:
        out.append((p[1], 2))
    elif p[0] == "bible" and len(p) > 2 and p[1] in BOOK_KIND:
        out.append((f"{BOOK_KIND[p[1]]}:{p[2]}", 3))
    elif p[0] == "names" and len(p) > 1 and p[1] in (names or {}):
        out.append((f"{next(BOOK_KIND[b] for b, c in idents.BOOKS.items() if c == p[1][0])}:{names[p[1]]['name']}", 2))
    elif p[0] in ("library", "locks", "looks", "styles", "sessions") and len(p) > 1 and p[1] != ORDER:
        out.append((f"{p[0] if p[0] == 'library' else p[0][:-1]}:{p[1]}", 2))
    return out
