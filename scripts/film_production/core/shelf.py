"""The library's pictures and the runs they were ordered by. What is ordered stands in the library from the start: the entry is the run's
one row, with what it shows, what it is for (`fills`) and what it sends (`prompt`, `route`, `look`, `style`, `parent`, `sent_as`).

  library[].takes  [{n, path, sha1, bytes, date, made_with?, label?, verdict?}]: what came back, as the takes of a video run are kept
                   (core/cut.py reads both); `rejected`: taken away from those to choose from. Its number is never given again (`takes_seq`)
  library[].take   the number of the one in use, the one pointer there is: the file, its mark and what made it stand on the take alone
  library[].path   the director's own file, with its sha1 and bytes. An entry has a take in use, or an own file, or none of the two yet

A take in no `date` came before 2026-12-28 and filled its entry at once. Pure functions over a ledger's data; `migrate` brings a ledger from
before (`wanted`, `candidates`, a `path` and a `made_with` that said again what a candidate said) into this shape, `unfold` one entry back."""
from __future__ import annotations

import re

from . import cut

ASIDE = "rejected"
FILE = ("path", "sha1", "bytes")
USED = ("take", *FILE, "wanted")  # what says which file an entry has, in a change of now or of before
WAS = ("wanted", "candidates", "candidates_seq", "made_with", *FILE)  # what an entry said of its file and its tries before


# ----------------------------------------------------------------------------- reading
def takes(x) -> list[dict]:
    """The takes of an entry that name a file, whatever else is written there."""
    rows = x.get("takes") if isinstance(x, dict) else None
    return [t for t in rows if isinstance(t, dict) and type(t.get("n")) is int and isinstance(t.get("path"), str) and t["path"].strip()] \
        if isinstance(rows, list) else []


def take(x, n) -> dict | None:
    return next((t for t in takes(x) if str(t["n"]) == str(n)), None)


def in_use(x) -> dict | None:
    """The take that is the entry's picture; None for an own file and for one that has none yet."""
    return take(x, x["take"]) if isinstance(x, dict) and x.get("take") is not None else None


def file(x) -> dict:
    """Where an entry's file is said, with its sha1, its bytes and what made it: on its take in use, else on itself."""
    return in_use(x) or (x if isinstance(x, dict) else {})


def path(x) -> str | None:
    return file(x).get("path")


def to_make(x) -> bool:
    """Whether a file is still wanted: a run with no take in use, and no file of the director's."""
    return not path(x)


def told(x) -> str:
    """The takes in words: "1, 2 removed, 3"."""
    return ", ".join(f"{t['n']}{' removed' if t.get('verdict') == ASIDE else ''}" for t in takes(x))


def to_choose(x) -> list[dict]:
    """The takes of an entry that has no file yet, but for those taken away."""
    return [t for t in takes(x) if t.get("verdict") != ASIDE] if to_make(x) else []


def flat(x) -> dict:
    """An entry as one that holds its file itself, without its takes: for who asks what a world held, and since when."""
    if not isinstance(x, dict):
        return x
    f = file(x)
    return {**{k: v for k, v in x.items() if k not in ("takes", "takes_seq", "take")}, **{k: f[k] for k in FILE if k in f}}


def told_flat(data: dict, saves: list[tuple[dict, list]]) -> list[tuple[dict, list]]:
    """Saves with their changes, as if each entry held its file itself (flat): another take in use is another file, a take that waits to be
    chosen is nothing yet."""
    held = {(x.get("id"), str(t["n"])): t for x in rows(data) for t in takes(x)}
    for _, changes in saves:  # and those that an undo took out again
        for c in changes:
            if c["path"][0] == "library":
                for x in (c.get("before"), c.get("after")):
                    if len(c["path"]) == 4 and c["path"][2] == "takes" and isinstance(x, dict):
                        held.setdefault((c["path"][1], c["path"][3]), x)
                    for t in takes(x) if len(c["path"]) == 2 else ():
                        held.setdefault((c["path"][1], str(t["n"])), t)
    return [(e, [y for c in changes for y in _change_flat(held, c)]) for e, changes in saves] if held else saves


def _change_flat(held: dict, c: dict) -> list[dict]:
    p, sides = c["path"], [k for k in ("before", "after") if k in c]
    if p[0] != "library" or len(p) < 2:
        return [c]
    if len(p) == 2:
        return [{**c, **{k: flat(c[k]) for k in sides}}]
    if p[2] == "takes":
        return []
    if p[2] != "take":
        return [c]
    return [{"path": [*p[:2], f], **{k: held.get((p[1], str(c[k])), {}).get(f) for k in sides}} for f in ("path", "sha1")]


# ----------------------------------------------------------------------------- writing
def add(x: dict, row: dict) -> int:
    """One more take of an entry, on the next number."""
    if not isinstance(x.get("takes"), list):
        x["takes"] = []
    x["takes_seq"] = n = cut.last_n({"takes": takes(x), "takes_seq": x.get("takes_seq")}) + 1
    x["takes"].append({"n": n, **row})
    return n


def made_room(x: dict) -> list:
    """The list of an entry's takes, for one that an undo puts back: an entry without any has no list."""
    return x.setdefault("takes", [])


def use(x: dict, n: int, date: str) -> None:
    """Point an entry at one of its takes. An own file that it had becomes a take too, so nothing is lost."""
    if not in_use(x) and path(x):
        own = {k: x[k] for k in FILE if k in x}
        if all(t["path"] != own["path"] for t in takes(x)):
            add(x, {**own, "date": date})
    for k in FILE:
        x.pop(k, None)
    x["take"] = n
    take(x, n).pop("verdict", None)


# ----------------------------------------------------------------------------- a ledger from before
def _last(data: dict) -> int:
    return max((e["n"] for e in data.get("log") or [] if isinstance(e, dict) and type(e.get("n")) is int), default=0)


def rows(data: dict) -> list[dict]:
    held = data.get("library")
    return [x for x in held if isinstance(x, dict)] if isinstance(held, list) else []


def number(cid) -> int | None:
    """c02 as the number it has now."""
    m = re.fullmatch(r"c(\d{1,6})", str(cid))
    return int(m[1]) if m else None


def migrate(data: dict) -> list[str]:
    """`pictures_from`: the last change that was made in the old shape."""
    if type(data.get("pictures_from")) is not int:
        data["pictures_from"] = _last(data)
    for x in rows(data):
        if x.get("takes") == []:  # an undo took the last one out
            del x["takes"]
    moved = [x for x in rows(data) if _to_run(x)]
    if not moved:
        return []
    n, waits = sum(len(takes(x)) for x in moved), sum(to_make(x) for x in moved)
    return [f"{len(moved)} ordered pictures are takes: {n} {'version' if n == 1 else 'versions'}, {waits} with none in use yet"]


def _to_run(x: dict) -> bool:
    if not any(k in x for k in ("wanted", "candidates", "made_with")):
        return False
    wanted, rows, seq, made = x.pop("wanted", None), x.pop("candidates", None), x.pop("candidates_seq", None), x.pop("made_with", None)
    rows = [c for c in rows if isinstance(c, dict)] if isinstance(rows, list) else []
    given = {number(c.get("id")) for c in rows} - {None}
    x["takes_seq"] = max([seq if type(seq) is int else 0, *given])
    numbers, out = {}, []
    for c in rows:
        n = number(c.get("id"))
        if n is None or n in numbers.values():
            x["takes_seq"] = n = x["takes_seq"] + 1
        numbers.setdefault(str(c.get("id")), n)
        aside = c.get("removed") is True
        out.append({"n": n, **{k: v for k, v in c.items() if k not in ("id", "removed")}, **({"verdict": ASIDE} if aside else {})})
    for t in out:  # which one it started from
        start = t["made_with"].get("start") if isinstance(t.get("made_with"), dict) else None
        if isinstance(start, dict) and str(start.get("of")) in numbers:
            t["made_with"] = {**t["made_with"], "start": {**start, "of": numbers[str(start["of"])]}}
    out = x["takes"] = [*(x["takes"] if isinstance(x.get("takes"), list) else []), *out]
    if not x.get("path"):
        for k in FILE:
            x.pop(k, None)
    elif (hit := next((t for t in out if t.get("path") == x["path"]), None)) or made or wanted:  # else it is the director's own
        own = {k: x.pop(k) for k in FILE if k in x}
        if hit is None:
            x["takes_seq"] += 1
            out.append(hit := {"n": x["takes_seq"], **own, **({"made_with": made} if made else {})})
        if not wanted:
            x["take"] = hit["n"]
    if not out:
        del x["takes"]
    if not x["takes_seq"]:
        del x["takes_seq"]
    return True


def unfold(data: dict, changes: list[dict], n: int) -> None:
    """Before change n is undone: when it is from before `migrate`, the entries whose file or tries it changed stand again as they stood then,
    so that the undo finds what it changed. migrate() after it brings the outcome back."""
    if n > data.get("pictures_from", 0):
        return
    its = {c["path"][1] for c in changes if c["path"][0] == "library" and (len(c["path"]) == 2 or len(c["path"]) > 2 and c["path"][2] in WAS)}
    for x in rows(data):
        if x.get("id") in its:
            _as_then(x)


def _as_then(x: dict) -> None:
    now_, all_, seq = in_use(x), takes(x), x.pop("takes_seq", None)
    x.pop("takes", None)
    x.pop("take", None)
    rows = []
    for t in all_:
        if "date" not in t:
            continue
        c = {"id": f"c{t['n']:02d}", **{k: v for k, v in t.items() if k not in ("n", "verdict")}, **({"removed": True} if t.get("verdict") == ASIDE else {})}
        start = c["made_with"].get("start") if isinstance(c.get("made_with"), dict) else None
        if isinstance(start, dict) and type(start.get("of")) is int:
            c["made_with"] = {**c["made_with"], "start": {**start, "of": f"c{start['of']:02d}"}}
        rows.append(c)
    if rows:
        x["candidates"], x["candidates_seq"] = rows, seq or max(t["n"] for t in all_)
    if now_:
        x.update({k: now_[k] for k in FILE if k in now_})
        if now_.get("made_with"):
            x["made_with"] = next((c["made_with"] for c in rows if c["path"] == now_["path"]), now_["made_with"])
    elif not x.get("path"):
        x["wanted"] = True
