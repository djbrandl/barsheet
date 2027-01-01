"""What somebody says: a line is a row of its scene and stands nowhere else. A script and a prompt hold its mark (idents.SAID) where it is said.

  scenes[].lines[]                    {id: l02, who, text, voice_id, at_s, note, clip?, gain_db?}: what is said in the scene
  scenes[].lines_seq                  the last id given; no id is given twice in a scene
  scenes[].lines_gone[]               rows that left the scene, whole: removed by hand, or not in the script any more. Nothing speaks them, and
                                      whatever still names one (a prompt, a sound) finds its words here
  films[].artifacts.script.versions[] said: its text was read into rows. lines: {s01/l02: {who, text, out?}}, what the marks of a version that is out
                                      of use said then (out: it was removed from the scene by hand); of the one in use only the lines of a scene
                                      that is not there. typed: {sha1, bytes} of the file from before it had marks

A speaker who is nobody of the world's cast, or a scene that is not in the ledger: such a line stays typed in the text, which is its only home.

Pure functions over a ledger's data and the words of files; `migrate` gives the script in use of a ledger from before its marks."""
from __future__ import annotations

import difflib
import hashlib
import re

from film_production.core import idents, kinds, rows, spoken

MIGRATED = "migrate: the script says the lines of "
WORDS = kinds.SAID
CURRENT = ["artifacts", "script", "current"]
VERSIONS = ["artifacts", "script", "versions"]
BLANK = {"who": "", "text": "", "voice_id": None, "at_s": None, "note": ""}


def slot(film: dict) -> dict:
    sl = (film.get("artifacts") or {}).get("script")
    return sl if isinstance(sl, dict) and isinstance(sl.get("versions"), list) else {"current": None, "versions": []}


def in_use(film: dict) -> dict | None:
    sl = slot(film)
    return next((x for x in sl["versions"] if isinstance(x, dict) and x.get("v") == sl.get("current")), None)


def _scenes(data: dict, film: dict) -> list[dict]:
    return [sc for sc in data.get("scenes") or [] if sc.get("film") in (None, film["id"])]


def _flat(x) -> str:
    return " ".join(str(x or "").split())


def _line(x: dict) -> tuple[str, str]:
    return str(x.get("who") or ""), _flat(x.get("text"))


def next_id(sc: dict) -> str:
    n = max([sc.get("lines_seq") or 0, *(int(x["id"][1:]) for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or [])) if x["id"][1:].isdigit())]) + 1
    sc["lines_seq"] = n
    return f"l{n:02d}"


def let_go(sc: dict, ln: dict) -> None:
    """A line leaves its scene, whole."""
    sc["lines"] = [x for x in sc["lines"] if x is not ln]
    sc["lines_gone"] = sorted([*(sc.get("lines_gone") or []), ln], key=lambda x: x["id"])


def back(sc: dict, lid: str) -> dict | None:
    ln = next((x for x in sc.get("lines_gone") or [] if x["id"] == lid), None)
    if ln:
        sc["lines_gone"] = [x for x in sc["lines_gone"] if x is not ln]
        tidy(sc)
    return ln


def tidy(sc: dict) -> None:
    if not sc.get("lines_gone"):
        sc.pop("lines_gone", None)
    else:
        sc["lines_gone"].sort(key=lambda x: x["id"])


# ----------------------------------------------------------------------------- a script's text and its marks
def told(raw: bytes, data: dict) -> tuple[str, list[dict]]:
    """(a stored script as it reads, its lines (spoken.cues) with `key` (scene/line) for those that are marks)."""
    text, lines, spans, out, end = raw.decode("utf-8", "surrogateescape"), idents.lines_in(data), [], [], 0
    show = idents.Book(idents.names_of(data)).show
    at = 0
    for m in idents.SAID.finditer(text):
        for piece, key in ((show(text[end:m.start()]), None), (show(idents.says(lines, m)), None if m[6] else f"{m[4]}/{m[5]}")):
            if key:
                spans.append((at, key))
            out.append(piece)
            at += len(piece)
        end = m.end()
    text = "".join([*out, show(text[end:])])
    found = spoken.cues(text, (data.get("bible") or {}).get("cast") or {})
    for x in found:
        x["key"] = next((key for start, key in spans if x["words"][0] <= start <= x["words"][1]), None)
    return text, found


def _cue(typed: str, who: str, key: str, had: str) -> str:
    """The mark of a speaker, so that it reads as it was typed: as the text before had it (had: how the name stands there), where that reads the same."""
    if had and idents.says({key: {"who": who}}, idents.SAID.fullmatch(old := "{{" + key + had + "}}")) == typed:
        return old
    for ways in ((), ("upper",), ("title",), ("first",)):
        if idents.said(who, ways) == typed:
            return "{{" + "|".join((key, "who", *ways)) + "}}"
    return "{{" + f"{key}|who|as:{typed}" + "}}"


def marked(text: str, lines: list[dict], pre: str, was: bytes | None) -> str:
    """The text with the mark of each of these lines (cues with `key`) where it is said. was: the script it follows, as it is stored."""
    had = {f"{m[4]}/{m[5]}": m[6] for m in idents.SAID.finditer((was or b"").decode("utf-8", "ignore")) if m[6]}
    out, end = [], 0
    for x in sorted((x for x in lines if x["key"]), key=lambda x: x["cue"]):
        key, (a, b), (c, d) = pre + x["key"], x["cue"], x["words"]
        out += [text[end:a], _cue(text[a:b], x["who"], key, had.get(x["key"], "")), text[b:c], "{{" + key + "}}", x["rest"]]
        end = d
    return "".join([*out, text[end:]])


# ----------------------------------------------------------------------------- a text read into rows
def _alike(a: tuple, b: tuple) -> float:
    return difflib.SequenceMatcher(None, a[1], b[1], autojunk=False).ratio() if a[0] == b[0] else 0


def _settle(sc: dict, was: list[str], want: list[dict]) -> list[str]:
    """The lines a script has of a scene come to be its rows. was: the ids of the script before it, in its order; want: [{id, who, text, out}] of this
    one. What was in that one and is not in this leaves the scene. Returns the ids of those that left."""
    here = {x["id"] for x in sc.get("lines") or []}
    had, left = [i for i in was if i in here], []
    for i in had:
        if i not in {w["id"] for w in want}:
            let_go(sc, next(x for x in sc["lines"] if x["id"] == i))
            left.append(i)
    prev = None
    for w in want:
        find = lambda key: next((x for x in sc.get(key) or [] if x["id"] == w["id"]), None)  # noqa: E731
        ln = find("lines") or (find("lines_gone") if w.get("out") else None)
        if ln is None and not w.get("out"):
            ln, held = back(sc, w["id"]) or {"id": w["id"], **BLANK}, sc.get("lines") or []
            at = next((n + 1 for n, x in enumerate(held) if x["id"] == prev), len(held) if prev or not want[1:] else next(
                (n for n, x in enumerate(held) if x["id"] in {y["id"] for y in want}), len(held)))
            sc["lines"] = [*held[:at], ln, *held[at:]]
        if ln is not None and _line(ln) != (w["who"], w["text"]):
            ln.update({k: w[k] for k in WORDS})
        if not w.get("out"):
            prev = w["id"]
    order = [w["id"] for w in want if not w.get("out")]
    if [i for i in had if i in order] != [i for i in order if i in had]:  # the text tells them in another order
        its = {x["id"]: x for x in sc["lines"] if x["id"] in order}
        turn = iter(order)
        sc["lines"] = [its[next(turn)] if x["id"] in its else x for x in sc["lines"]]
    return left


def _whose(sc: dict, was: list[dict], new: list[dict], knows) -> None:
    """Gives each line of a new text (new: cues) its row's id (`key`), None for one that stays typed, and `out` for one that was removed from the scene by hand and is still
    in the text. was: the lines of the text before."""
    sid, rows_ = sc["id"], sc.get("lines") or []
    say = lambda x: f"{x['who']}: {x['text']}"  # noqa: E731
    got = rows._match([{"id": n, "text": say(x)} for n, x in enumerate(was)], [{"text": say(x)} for x in new])
    here, script = {x["id"] for x in rows_}, {x["key"].partition("/")[2] for x in was if x["key"]}
    for x, n in zip(new, got):
        x["id"] = was[n]["key"].partition("/")[2] if n is not None and was[n]["key"] else None
        x["out"], x["typed"] = bool(x["id"]) and x["id"] not in here, n is not None and not x["id"]
    free = [x for x in (*rows_, *(sc.get("lines_gone") or [])) if x["id"] not in script]  # what no script says yet, or no more
    for sure in (True, False):
        for x in new:
            if x["id"] is None and (sure or not x["typed"]):
                ln = next((r for r in free if _line(r) == (x["who"], x["text"])), None) if sure else max(
                    (r for r in free if _alike(_line(r), (x["who"], x["text"])) >= rows.ALIKE), key=lambda r: _alike(_line(r), (x["who"], x["text"])), default=None)
                if ln and not (x["typed"] and ln["id"] not in here):
                    x["id"] = ln["id"]
                    free.remove(ln)
    for x in new:
        if x["id"] is None and not x["typed"] and knows(x["who"]):
            x["id"] = next_id(sc)
        x["key"] = f"{sid}/{x['id']}" if x["id"] else None


def read_in(data: dict, film: dict, entry: dict, raw: bytes, was: bytes | None, knows, only: str | None = None) -> tuple[bytes, list[tuple]]:
    """A script's text is read into rows, once. raw: its bytes, was: those of the script it follows (itself, edited in place); only: the one scene
    it is read for. Returns what its file holds from now on, and [(scene, line)] of those that left."""
    before = told(was, data)[1] if was is not None else []
    text, new = told(raw, data)
    left, there = [], {sc["id"].lower(): sc for sc in _scenes(data, film)}
    for sid, sc in there.items():
        if only not in (None, sc["id"]):
            continue
        its, had = [x for x in new if x["scene"] == sid], [x for x in before if x["scene"] == sid]
        if sc.get("parked") and not its:  # a text of the film has nothing to say of a scene that is not in it: the scene keeps its lines
            continue
        if only:  # it came into the ledger just now
            had = []
        _whose(sc, had, its, knows)
        want = [{"id": x["id"], "who": x["who"], "text": x["text"], "out": x["out"]} for x in its if x["id"]]
        left += [(sc["id"], i) for i in _settle(sc, [x["key"].partition("/")[2] for x in had if x["key"]], want)]
    if not only:
        _no_scene(entry, there, before, new)
    entry["said"] = True
    return marked(text, new, f"{film['id']}/{entry['v']}/", was).encode("utf-8", "surrogateescape"), left


def _no_scene(entry: dict, there: dict, before: list[dict], new: list[dict]) -> None:
    """The lines of a scene that is not in the ledger (any more): those that were rows once keep their ids and stand on the version; any other is typed."""
    kept = entry.pop("lines", None) or {}
    for x in new:
        if x["scene"] not in there:
            x["key"] = None
    for sid in {x["scene"] for x in new} - set(there):
        had, its = [x for x in before if x["scene"] == sid], [x for x in new if x["scene"] == sid]
        say = lambda x: f"{x['who']}: {x['text']}"  # noqa: E731
        for x, n in zip(its, rows._match([{"id": n, "text": say(x)} for n, x in enumerate(had)], [{"text": say(x)} for x in its])):
            if n is not None and (key := had[n]["key"]):
                x["key"] = key
                entry.setdefault("lines", {})[key] = {**{k: x[k] for k in WORDS}, **({"out": True} if (kept.get(key) or {}).get("out") else {})}


def keep(data: dict, film: dict, entry: dict, raw: bytes) -> None:
    """A version goes out of use: what its marks say stays on it."""
    lines, here = idents.lines_in(data), {f"{sc['id']}/{x['id']}" for sc in data["scenes"] for x in sc.get("lines") or []}
    there = {sc["id"] for sc in data["scenes"]}
    held = {**(entry.pop("lines", None) or {})}
    for key in idents.said_in(raw):
        if ln := lines.get(key):
            held[key] = {**{k: ln.get(k) for k in WORDS}, **({"out": True} if key not in here and key.partition("/")[0] in there else {})}
    if held:
        entry["lines"] = held


def put_in(data: dict, film: dict, entry: dict, raw: bytes, was: bytes | None) -> list[tuple]:
    """A version that was in use before is in use again: its lines say what it kept. Returns [(scene, line)] of those that left."""
    held, left = entry.pop("lines", None) or {}, []
    keys, had = idents.said_in(raw), idents.said_in(was or b"")
    for sc in _scenes(data, film):
        its = lambda xs: [k.partition("/")[2] for k in xs if k.partition("/")[0] == sc["id"]]  # noqa: E731,B023
        if sc.get("parked") and not its(keys):
            continue
        want = [{"id": i, **held[f"{sc['id']}/{i}"]} for i in its(keys) if f"{sc['id']}/{i}" in held]
        left += [(sc["id"], i) for i in _settle(sc, its(had), want)]
    if rest := {k: x for k, x in held.items() if k.partition("/")[0] not in {sc["id"] for sc in data["scenes"]}}:
        entry["lines"] = rest
    return left


def scene_goes(data: dict, sc: dict, raws) -> None:
    """A scene leaves the ledger: what the scripts in use say of it stays on them. raws(film, entry): the bytes of a script."""
    lines = {f"{sc['id']}/{x['id']}": x for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or []))}
    here = {f"{sc['id']}/{x['id']}" for x in sc.get("lines") or []}
    for film in data.get("films") or []:
        x = in_use(film)
        if x and lines and (its := {k: {**{w: lines[k].get(w) for w in WORDS}, **({} if k in here else {"out": True})} for k in idents.said_in(raws(film, x) or b"") if k in lines}):
            x["lines"] = {**(x.get("lines") or {}), **its}


def scene_comes(data: dict, film: dict, sc: dict, raw: bytes, knows) -> bytes:
    """A new scene, that the script in use has already: what it says there are its rows. Returns what the script's file holds then."""
    text, new = told(raw, data)
    if not any(c["scene"] == sc["id"].lower() and not c["key"] for c in new):
        return raw
    typed = [c for c in new if c["scene"] == sc["id"].lower() and not c["key"]]
    for c in typed:
        if knows(c["who"]):
            sc["lines"] = [*(sc.get("lines") or []), ln := {"id": next_id(sc), **BLANK, **{w: c[w] for w in WORDS}}]
            c["key"] = f"{sc['id']}/{ln['id']}"
    return marked(text, new, f"{film['id']}/{in_use(film)['v']}/", raw).encode("utf-8", "surrogateescape")


def bind(data: dict, film: dict, raw: bytes) -> bytes:
    """The script in use with the mark of every row that it has typed, word for word, and does not name yet."""
    x, (text, new) = in_use(film), told(raw, data)
    named = {c["key"] for c in new}
    for sc in _scenes(data, film):
        free = [ln for ln in sc.get("lines") or [] if f"{sc['id']}/{ln['id']}" not in named]
        for c in new:
            if c["scene"] == sc["id"].lower() and not c["key"] and (ln := next((r for r in free if _line(r) == (c["who"], c["text"])), None)):
                c["key"] = f"{sc['id']}/{ln['id']}"
                free.remove(ln)
    return marked(text, new, f"{film['id']}/{x['v']}/", raw).encode("utf-8", "surrogateescape") if {c["key"] for c in new} != named else raw


def renamed(raw: bytes, film: tuple[str, str] | None, scenes: dict[str, str]) -> bytes:
    """A copied text with its marks naming the lines of the copy. film: (its id, the copy's); scenes: {id: the copy's}."""
    def new(m):
        fid = film[1] if film and m[2] == film[0] else m[2]
        return "{{" + (f"{fid}/{m[3]}/" if m[2] else "") + f"{scenes.get(m[4], m[4])}/{m[5]}{m[6]}" + "}}"
    text = raw.decode("utf-8", "surrogateescape")
    return idents.SAID.sub(new, text).encode("utf-8", "surrogateescape") if "{{" in text else raw


def copied(film: dict, scenes: dict[str, str]) -> None:
    """What the versions of a copied film's script keep is told of the copy's scenes."""
    for x in slot(film)["versions"]:
        if x.get("lines"):
            x["lines"] = {f"{scenes.get(k.partition('/')[0], k.partition('/')[0])}/{k.partition('/')[2]}": ln for k, ln in x["lines"].items()}


# ----------------------------------------------------------------------------- a prompt
SAY = r"(?P<open>[\"\u201c]|<d>(?:\s*\[[^\]\n]*\])?|\])(?P<gap>\s*)(?P<words>%s)(?=\s*(?:[\"\u201d]|</d>))"


def in_prompt(text: str, sc: dict) -> str:
    """A prompt's words with the mark of a line of its scene where they are said: between quotes or d marks, exactly as the line has them."""
    lines = {}
    for ln in sc.get("lines") or []:
        lines.setdefault(_flat(ln.get("text")), ln["id"])
    lines.pop("", None)
    if not lines:
        return text
    every = "|".join(re.escape(x) for x in sorted(lines, key=len, reverse=True))
    return re.sub(SAY % every, lambda m: f"{m['open']}{m['gap']}" + "{{" + f"{sc['id']}/{lines[m['words']]}" + "}}", text)


# ----------------------------------------------------------------------------- a ledger from before
def begin(data: dict) -> None:
    """`said_from`: the last change that was made when a script was not read into rows yet."""
    if type(data.get("said_from")) is not int:
        data["said_from"] = max([e["n"] for e in data.get("log") or [] if isinstance(e, dict) and type(e.get("n")) is int], default=0)


def migrate(data: dict, read, hold) -> list[dict]:
    """What the script in use of each film becomes that was not read into rows yet: [{film, v, path, was, now}], the bytes of its file with the mark of every
    row it has typed. Nothing is written here and no words are chosen: a typed line that is no row word for word stays typed. read(entry) -> its bytes, None when
    they cannot be read (tried again at the next load) or are not this world's; hold(text, was): the text as it is stored."""
    out = []
    for film in data.get("films") or []:
        x = in_use(film)
        if x is None or x.get("said") or (raw := read(x)) is None:
            continue
        now = bind(data, film, raw)
        now = raw if now == raw else hold(now, raw)
        out.append({"film": film["id"], "v": x["v"], "path": x["path"], "was": raw, "now": now if idents.spelled(now, data) == idents.spelled(raw, data) else raw})
    return out


def put_marks(data: dict, found: list[dict]) -> list[dict]:
    """What migrate found comes to stand in the ledger, on each version that nothing read since. Returns those it did."""
    done = []
    for m in found:
        film = next((f for f in data.get("films") or [] if f["id"] == m["film"]), {})
        x = next((x for x in slot(film)["versions"] if x.get("v") == m["v"] and x.get("path") == m["path"]), None)
        if x is None or x.get("said"):
            continue
        x["said"] = True
        if x.get("sha1") == hashlib.sha1(m["was"]).hexdigest() and m["now"] != m["was"]:
            took(x, m["now"])
        done.append(m)
    return done


def took(x: dict, raw: bytes) -> None:
    """The file of a version holds the same words by their marks from now on."""
    x["typed"] = {"sha1": x["sha1"], "bytes": x.get("bytes")}
    x["sha1"], x["bytes"] = hashlib.sha1(raw).hexdigest(), len(raw)


# ----------------------------------------------------------------------------- undoing
def told_now(data: dict, found: list[dict]) -> list[dict]:
    """The changes of a save in today's shape: a script whose file got its marks since is the same script. What an edit from before them leaves is read again."""
    out = []
    for c in found:
        p = c["path"]
        film = next((f for f in data.get("films") or [] if f["id"] == p[1]), None) if p[0] == "films" and p[2:5] == VERSIONS and len(p) > 5 else None
        x = next((x for x in slot(film)["versions"] if x.get("v") == p[5]), None) if film else None
        if x and x.get("typed"):
            if len(p) == 7 and p[6] in ("sha1", "bytes") and c.get("after") == x["typed"][p[6]]:
                c = {**c, "after": x[p[6]]}
                if p[6] == "sha1":
                    out.append({"path": [*p[:6], "said"], "after": True})
            elif len(p) == 6 and isinstance(c.get("after"), dict) and c["after"].get("sha1") == x["typed"]["sha1"]:
                now = {**c["after"], **{k: x[k] for k in ("sha1", "bytes", "typed", "said") if k in x}}
                c = {**c, "after": now}
        elif x and x.get("said") and len(p) == 6 and isinstance(c.get("after"), dict) and "said" not in c["after"]:
            c = {**c, "after": {**c["after"], "said": True}}
        out.append(c)
    return out


def _touches(data: dict, c: dict) -> tuple | None:
    """What a change is to the script and its lines: ("line", film, scene, line, field) | ("in"|"out"|"order", film, scene, line) of a scene's lines | ("scene", film, scene) |
    ("came"|"edit", film, version)."""
    p = c["path"]
    if p[0] == "films" and len(p) > 4 and p[2:4] == VERSIONS[:2]:
        if p[4] == "versions" and p[6:7] == ["lines"] and len(p) == 9:
            return ("line", p[1], *p[7].split("/"), p[8])
        return ("came", p[1], c.get("after")) if p[2:] == CURRENT else ("edit", p[1], p[5]) if p[4] == "versions" and p[6:] == ["sha1"] else None
    if p[0] != "scenes" or len(p) < 2:
        return None
    sc = next((x for x in data["scenes"] if x["id"] == p[1]), None) or c.get("before") or c.get("after")
    film = sc.get("film") if isinstance(sc, dict) else None
    if len(p) == 2 or p[2:] == ["film"]:
        return ("scene", film, p[1]) if len(p) > 2 or "before" not in c or "after" not in c else None
    if p[2] not in ("lines", "lines_gone") or len(p) < 4:
        return None
    if len(p) > 4:
        return "line", film, p[1], p[3], p[4]
    if p[2] == "lines_gone":  # it goes with the row
        return None
    return ("order" if p[3] == "(order)" else "out" if "after" not in c else "in"), film, p[1], p[3]


def in_the_way(data: dict, save: list[dict], later: list[tuple]) -> dict | None:
    """The newest later change that stands on what this save did to a script or its lines. later: (its number, its changes, whether they
    still stand, whether it was an Undo) of every save after it, newest first. An Undo of an earlier change counts only where it wrote the same, and so does a script
    that came before its lines were read."""
    mine = [(*t, not _from_script(data, *t[2:4])) if t[0] == "line" else t for c in save if (t := _touches(data, c))]
    for n, changes, stands, undo in later if mine else ():
        undo = undo or n <= data.get("said_from", 0)
        for c in changes if stands else ():
            t = _touches(data, c)
            if t and any(_stands_on(m, t, undo) for m in mine):
                return c
    return None


def _from_script(data: dict, sid: str, lid: str) -> bool:
    """Whether a line came with a script that was read in. Of any other, a script read later decides by its words whether it is one of its own."""
    born = next((e["changes"] for e in data.get("log") or [] if isinstance(e, dict) for c in e.get("changes") or []
                 if "before" not in c and (c["path"] == ["scenes", sid, "lines", lid] or c["path"] == ["scenes", sid] and any(
                     x["id"] == lid for x in (c.get("after") or {}).get("lines") or []))), [])
    return any((t := _touches(data, c)) and t[0] in ("came", "edit") for c in born)


def _stands_on(m: tuple, t: tuple, undo: bool) -> bool:
    if m[1] != t[1]:
        return False
    if m[0] == t[0] == "line":
        return m[2:5] == t[2:]
    if m[0] == "in" and t[0] == "out" and m[2:4] == t[2:4]:
        return True
    if m[0] in ("out", "order") and t[0] in ("in", "out", "order") or m[0] == "in" and t[0] == "order":
        return m[2] == t[2]
    if undo:
        return False
    if m[0] in ("came", "edit") and t[0] == "came":  # another one since, though it may be back: the one it left keeps its words as they were then
        return True
    if m[0] == "came" and t[0] == "edit":  # what was written in it since it came
        return m[2] == t[2]
    if t[0] in ("came", "edit"):
        return m[0] in ("in", "out", "order", "scene") or m[0] == "line" and m[4] in WORDS and (t[0] == "came" or m[5])
    return t[0] == "scene" and m[0] in ("came", "edit")
