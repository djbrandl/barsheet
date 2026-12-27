"""Another name for a character, a place or a prop, and what goes with it (fp cast|location|prop rename, mentions, settle; fp names).

A world holds a name once and says an id everywhere else (core/idents.py), so a new name is one change of the ledger. What is left
is where the word of the earlier name stands as a plain word ("a tailor"): only the director can say whether it is this one
(mentions, settle). A world from before ids is converted once (convert), with a copy of all it rewrites kept beside it."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

from film_production import changes as fp_changes
from film_production.core import cut, files as files_, guises, idents, model, names as names_, rows as rows_, sources

LETTER = {kind: idents.BOOKS[book] for kind, book in idents.KINDS.items()}
KEPT = "before_names"  # in the world's backups: the ledger and the texts as they were before the conversion; never emptied
OPEN = "being_written.json"  # in it, while the files are written
NOT_ASKED = {"log", "names", "notes", "note", "state_note", "learnings", "lessons", "flags", "reports", "candidates", "versions", "sessions",
             "removed", "removed_films"}  # where an earlier name is of no use to anybody now


def _sha(raw: bytes) -> str:
    return hashlib.sha1(raw).hexdigest()


def _id_of(L, what: str, name: str) -> str | None:
    return idents.book(L.data).one(LETTER[what], name)


# ----------------------------------------------------------------------------- another name
def check_name(fp, L, what: str, name: str, new: str) -> str:
    """The new name as it is kept, or a refusal."""
    new = " ".join(fp.free_text(new or "", "the name", idents.NAME_MAX).split())
    if not new:
        raise fp.refusal(f"Give {name} a name.")
    if "{{" in new or not re.search(r"\w", new):
        raise fp.refusal("A name needs letters, and no {{ in it.")
    if new == name:
        raise fp.refusal(f"{name} is the name already.")
    bible = L.data["bible"]
    other = next((x for book in idents.BOOKS for x in bible.get(book) or {} if x.casefold() == new.casefold() and x != name), None)
    if other:
        raise fp.refusal(f"There is a {other} in this world already. Two of one name cannot be told apart in a text.")
    return new


def name_anew(fp, L, what: str, name: str, new: str) -> int:
    new = check_name(fp, L, what, name, new)
    if not idents.held(L.data):
        convert(fp, L)
    me = _id_of(L, what, name)
    writes = hold_typed(fp, L, me)
    names = copy.deepcopy(idents.names_of(L.data))
    x = names[me]
    x.update(name=new, was=[y for y in dict.fromkeys([*x.get("was", []), name]) if y != new])
    if not x["was"]:
        del x["was"]
    idents.make_way(names, me)
    L.data = idents.renamed(L.data, names, L.text, L._as_read())
    said = f"{what} {name} is called {new} now"
    L.save(said, writes=[(fp.store_path(L, f), raw) for f, raw in writes.items()])
    print(said)
    if left := mentions(fp, L, what, new):
        words = names_.listed([f'"{w}"' for w in dict.fromkeys(m["word"].lower() for m in left)])
        print(f"notice: {words} still stands in {len(left)} {'place' if len(left) == 1 else 'places'} where it may be anyone; {new}'s page lists them")
    return 0


def hold_typed(fp, L, me: str) -> dict:
    """{file: what it will hold}: where the name of `me` was typed before it was theirs (the idea is written before the character is
    added), the id stands from now on. The ledger is told so as it was read: no word changes by it, so it is no change to undo, and
    with the name gone back it reads as before. A name that somebody else had or has is left for the director to settle."""
    names = idents.names_of(L.data)
    if any(names[me]["name"] in (x["name"], *x.get("was", [])) for i, x in names.items() if i != me):
        return {}
    raw = idents.stored(L.data, L.text, L._as_read(), again=me, kept=L.marks)
    text = json.dumps(raw, ensure_ascii=False)
    told = idents.ledger(text)
    data, writes = _hold_all(fp, L, copy.deepcopy(told), me)
    L.text = json.dumps(idents.stored(data, text, told), indent=2, ensure_ascii=False) + "\n"
    L.data = data
    return writes


def slots(x, path=()):
    """(path, slot) of every text a world has versions of. A row of a list is named by its id, as in a change's path."""
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, dict) and isinstance(v.get("versions"), list):
                yield (*path, k), v
            elif k not in idents.APART and k != "log":
                yield from slots(v, (*path, k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from slots(v, (*path, str(v.get("id", i)) if isinstance(v, dict) else str(i)))


def _file(L, entry: dict) -> Path | None:
    """The text file of a version, when it is one of the world's own."""
    try:
        at = files_.named(L.dir, str(entry.get("path") or ""))
    except files_.NotAPath:
        return None
    return at.file if isinstance(at, files_.WorldPath) and at.file.suffix.lower() in (".md", ".txt") and at.file.is_file() else None


class Written:
    """The texts that a save writes as other bytes that say the same. files: {path: (sha1 before, after, bytes)}; data: the ledger."""

    def __init__(self, data: dict, files: dict):
        self.data, self.files = data, files
        same: dict = {}  # (kind, sha1 before) -> what every version with it holds then; one that is not written keeps it as it is
        for path, sl in slots(data):
            for x in sl["versions"]:
                if isinstance(x, dict) and x.get("sha1"):
                    new = files.get(x.get("path"))
                    same.setdefault((path[-1], x["sha1"]), set()).add(new if new and new[0] == x["sha1"] else None)
        self.alike = {k: next(iter(v)) for k, v in same.items() if len(v) == 1 and None not in v}

    def of_path(self, path, sha):
        """What the file at `path` holds then, when this sha1 is what it holds now."""
        new = self.files.get(path) if isinstance(path, str) else None
        return new if new and new[0] == sha else None

    def of_version(self, kind: str, v, sha, at: tuple):
        """The same of what something that stands in `at` (innermost first) notes as version v of a text of this kind. One that is not
        there any more, or was another film's, is known by its words."""
        for owner in self.around(at):
            sl = (owner.get("artifacts") or {}).get(kind) or owner.get(kind)
            if isinstance(sl, dict) and isinstance(sl.get("versions"), list):
                x = next((x for x in sl["versions"] if isinstance(x, dict) and v in (x.get("v"), x.get("path"))), {})
                if x.get("sha1") == sha:
                    return self.of_path(x.get("path"), sha)
                break
        return self.alike.get((kind, sha))

    def around(self, at: tuple):
        """What stands around a place, innermost first: a run in its scene in its film in the world."""
        for x in at:
            yield x
            if isinstance(x.get("film"), str):
                yield from (f for f in self.data.get("films") or [] if f.get("id") == x["film"])
        yield self.data


def _swap(x, w: Written, at: tuple = (), key: str = "", not_own=()):
    """The same value with the sha1 of every file that is written as it is then, and what speaks of such a version with it. One that
    has the same words in a file of its own keeps its own. at: the dicts it stands in, innermost first; not_own: the files of which
    an entry with that path does not speak as they stand."""
    if isinstance(x, list):
        return [_swap(v, w, at, key, not_own) for v in x]
    if not isinstance(x, dict):
        return x
    out = {k: _swap(v, w, (x, *at), k, not_own) for k, v in x.items()}
    for k in x:
        if k.endswith("_sha1"):
            new = w.of_path(x.get(k[:-5]), x[k])
        elif k != "sha1":
            continue
        elif "path" in x:
            new = None if x["path"] in not_own else w.of_path(x["path"], x[k])
        else:
            new = w.of_version(key, x["v"], x[k], at) if "v" in x else None
        if new:
            out[k] = new[1]
            if k == "sha1" and "bytes" in x:
                out["bytes"] = new[2]
            if k == "sha1" and "held_from" in x:
                out["held_from"] = {was: {**h, "sha1": new[1]} if h["sha1"] == new[0] else h for was, h in x["held_from"].items()}
    return out


def _all(w: Written) -> dict:
    """The ledger but for its log, as it is then. What was made from the words in use is made from them still."""
    those = sources.agreed(w.data)
    out = {k: v if k == "log" else _swap(v, w, (), k) for k, v in w.data.items()}
    sources.still_agree(out, those)
    return out


def _package(L, jb: dict, files: dict) -> dict:
    """{file: what it will hold} of a run's package, which names its prompt by path and sha1."""
    f = L.dir / "jobs" / jb["id"] / "package.json"
    if not f.is_file():
        return {}
    raw = f.read_bytes()
    try:
        prompt = json.loads(raw).get("prompt") or {}
    except (ValueError, AttributeError):
        return {}
    new = files.get(prompt.get("path")) if isinstance(prompt, dict) else None
    if not new or prompt.get("sha1") != new[0]:
        return {}
    return {f.resolve(): re.sub(rb'("prompt"\s*:\s*\{[^{}]*?"sha1"\s*:\s*")' + new[0].encode(), lambda m: m[1] + new[1].encode(), raw, count=1)}


def packages_back(fp, L, data: dict, found: list[dict]) -> list[tuple[str, bytes]]:
    """The packages to write when a settled word of a prompt is undone (found: the changes that are put back), as Ledger.save takes them."""
    out = []
    for at in {tuple(c["path"][:7]) for c in found if c["path"][4:6] == ["prompt", "versions"] and c["path"][7:8] == ["held_from"]}:
        was, x, jb = fp_changes.at(L.data, list(at)), fp_changes.at(data, list(at)), fp_changes.at(data, list(at[:4]))
        if isinstance(was, dict) and isinstance(x, dict):
            out += [(fp.store_path(L, f), raw) for f, raw in _package(L, jb, {x["path"]: (was["sha1"], x["sha1"], x["bytes"])}).items()]
    return out


def _note_sent(notes: list[dict], x: dict, was: str, raw: bytes, held: bytes, names: dict, data: dict) -> None:
    """The words of a run's prompt x become marks: whatever was sent with it goes on telling what it was sent. notes: what its takes
    note that they were made with; a request that is still out, or a take that comes back by an Undo, finds it in `held_from`
    (sent_then). names: {id: the word that stood there}."""
    for m in notes:
        told = idents.as_sent(m, raw, data)
        m["names"] = {**names, **(m.get("names") or {})}
        if idents.as_sent(m, held, data) != told:
            m["as_sent"] = told.decode("utf-8", "replace")
    parts = {"parts": idents.in_parts(raw.decode("utf-8", "replace"))} if idents.ids_in(raw) else {}  # it may name one of them in two ways
    x["held_from"] = {**(x.get("held_from") or {}), was: {"sha1": was, "names": {}}}
    for h in x["held_from"].values():
        if h["sha1"] == was:
            h.update({"names": {**names, **h["names"]}, **({} if h.get("parts") else parts)})


def _notes(x):
    """What every take notes that it was made with, wherever it stands: in a run, or in the log as one that was removed."""
    if isinstance(x, dict):
        if isinstance(m := x.get("made_with"), dict) and isinstance(m.get("prompt"), dict):  # a picture's holds the prompt's words
            yield m
        for v in x.values():
            yield from _notes(v)
    elif isinstance(x, list):
        for v in x:
            yield from _notes(v)


# ----------------------------------------------------------------------------- the word of an earlier name
def _words(raw, path=()):
    """(path, the dict or list it stands in, its key, the words) of every field in which a name can stand as a word."""
    rows = raw.items() if isinstance(raw, dict) else ((i, v) for i, v in enumerate(raw)) if isinstance(raw, list) else ()
    for k, v in rows:
        if k in NOT_ASKED or k in idents.APART:
            continue
        here = (*path, str(v.get("id", k)) if isinstance(raw, list) and isinstance(v, dict) else str(k))
        if isinstance(v, str):
            if k in idents.WORDS or path and path[-1] in idents.WORDS_IN:
                yield here, raw, k, v
        else:
            yield from _words(v, here)


def _found(fp, L, ident: str) -> tuple[dict, list[dict]]:
    """(the ledger as it is stored, every place where a word of an earlier name stands)."""
    raw, b, out = idents.stored(L.data, L.text, L._as_read()), idents.book(L.data), []
    was = idents.names_of(L.data)[ident].get("was") or []
    films = {sc["id"]: sc.get("film") for sc in L.data["scenes"]}

    def look(path, text: str, more: dict, what: str):
        seen: dict = {}
        for x in idents.unsure(was, text):
            nth = seen[x["line"]] = seen.get(x["line"], 0) + 1  # its mark stays when another place of the text is settled
            item = fp.changes.items_of(path, films.get(path[1]) if path[0] == "scenes" else None, idents.names_of(L.data))[-1][0]
            out.append({"id": _sha(f"{'/'.join(path)}|{nth}|{x['line']}".encode())[:10], "item": item, "what": what, "word": x["word"],
                        "line": b.show(x["line"]), "n": x["n"], "text": text, "path": path, **more})
    for path, owner, key, text in _words(raw):
        path = tuple(b.show(p) for p in path)
        look(path, text, {"owner": owner, "key": key}, key)
    for path, sl in slots(L.data):
        cur = fp.current(sl)
        if path[-1] in fp.TEXT_KINDS and cur and (f := _file(L, cur)):
            text = f.read_bytes().decode("utf-8", "surrogateescape")
            look(path, text, {"entry": cur, "file": f}, path[-1])
    return raw, out


def mentions(fp, L, what: str, name: str) -> list[dict]:
    """Where a word of one of its earlier names still stands, in what is shown or sent: [{"id", "item", "what", "word", "line"}]."""
    ident = _id_of(L, what, name)
    if ident is None or not idents.names_of(L.data)[ident].get("was"):
        return []
    return [{k: x[k] for k in ("id", "item", "what", "word", "line")} for x in _found(fp, L, ident)[1]]


def _marks(fp, L) -> dict:
    """{whose: (what holds the mark, its key, what it would be now)} of everything that notes what it was made from."""
    out, data = {}, L.data
    world = model.World(fp, L)
    for sc in data["scenes"]:
        for jb in sc["jobs"]:
            cur = fp.current(jb.get("prompt") or {}) if (jb.get("prompt") or {}).get("versions") else None
            if cur and cur.get("brief"):
                out |= {(jb["id"], k): (cur["brief"], k, now) for k, now in world.job(jb["id"]).to_brief().marks().items()}
        for sh in sc["shots"]:
            for kind in ("board", "paint"):
                if (cur := fp.current(sources.slot(sh, kind)) if sources.slot(sh, kind) else None) and cur.get("sources"):
                    out[sh["id"], kind] = cur["sources"], "shot", sources.of_shot(data, sc, sh)
    out |= {(kind, n, g["id"]): (g, "drawn_from", sources.of_words(data, x, g)) for kind, n, x, g in guises.every(data) if g.get("drawn_from")}
    return out


def settle(fp, L, what: str, name: str, which: str) -> int:
    """One such word is this one: it says the name from now on."""
    ident = _id_of(L, what, name)
    raw, rows = _found(fp, L, ident)
    x = next((x for x in rows if x["id"] == which), None)
    if x is None:
        raise fp.refusal("That place has changed since it was shown; look again.")
    was = idents.names_of(L.data)[ident]["was"]
    text, gone = idents.settle(was, ident, name, x["text"], x["n"])
    agreed = {k for k, (held, key, now) in _marks(fp, L).items() if held.get(key) == now}
    apart = {(r["id"], r["key"]) for sc in L.data["scenes"] for r in sources.apart(fp, L, sc)}
    said, writes = f"{what} {name}: \"{x['word']}\" in {x['item']}'s {x['what']} is {name}", []
    if "file" in x:
        entry, new = x["entry"], text.encode("utf-8", "surrogateescape")
        files, writes = {entry["path"]: (entry.get("sha1"), _sha(new), len(new))}, [(entry["path"], new)]
        if x["what"] == "prompt":
            jb = next(jb for sc in L.data["scenes"] for jb in sc["jobs"] if any(v is entry for v in (jb.get("prompt") or {}).get("versions") or []))
            before = x["file"].read_bytes()
            called = {i: idents.names_of(L.data)[i]["name"] for i in idents.ids_in(before)}
            sent = cut.notes_of(jb, entry.get("v"), entry["path"], entry.get("sha1"))
            _note_sent(sent, entry, entry.get("sha1"), before, new, {ident: gone, **called}, L.data)
            writes += [(fp.store_path(L, f), raw) for f, raw in _package(L, jb, files).items()]
        L.data = _all(Written(L.data, files))
        if x["what"] == "beats":  # its rows say it with their file
            for r, words in zip(next(v for v in fp_changes.at(L.data, x["path"])["versions"] if v["v"] == entry["v"]).get("rows") or [], fp.beats_in(L, new, L.data)):
                r.update(rows_.row(words))
    else:
        x["owner"][x["key"]] = text
        data = idents.ledger(json.dumps(raw, ensure_ascii=False))
        model.same_maker(L, data, [str(p) for p in x["path"]])
        L.data = data
    for k, (held, key, now) in _marks(fp, L).items():
        if k in agreed:  # what was made from these words is not behind them: they say the same
            held[key] = now
    for sc in L.data["scenes"]:
        plan = next((raw for path, raw in writes if path == (fp.current(sources.slot(sc, "plan")) or {}).get("path")), None) \
            if sources.slot(sc, "plan") else None
        for r in sources.apart(fp, L, sc, plan):
            if (r["id"], r["key"]) not in apart:  # it said what the plan says, and does still
                sc["left_apart"] = {**(sc.get("left_apart") or {}), f"{r['id']}.{r['key']}": r["mark"]}
    L.save(said, writes=writes, same_words=True)
    print(said)
    return 0


# ----------------------------------------------------------------------------- a world from before ids, once
def convert(fp, L) -> int:
    """The names of this world as ids: in the ledger and in every version of a text it has. What it says stays, word for word."""
    if idents.held(L.data):
        print("this world holds its names by id already")
        return 0
    fp.backups.home(L.dir).mkdir(parents=True, exist_ok=True)
    with fp.archive_lock(L.dir):  # no run begins meanwhile; one that is going was begun by a program that knows no ids
        if any((L.dir / "takes" / "runs" / m).exists() for m in fp.backups.RUN_MARKS):
            raise fp.refusal("A run of this world is going. Its names can be held by id when it has ended.")
        _mend(fp, L)
        for f in (L.path, *(f for path, sl in slots(L.data) if path[-1] in fp.TEXT_KINDS for x in sl["versions"]
                            if isinstance(x, dict) and (f := _file(L, x)))):
            if idents.ids_in(f.read_bytes()):  # it would read as somebody's name from now on
                raise fp.refusal(f"{fp.store_path(L, f)} has a mark such as {{{{c01}}}} in its words. Take it out first.")
        data = {"schema": idents.SCHEMA, "names": {}, **{k: v for k, v in copy.deepcopy(L.data).items() if k not in ("schema", "names")}}
        idents.give(data)
        data, writes = _hold_all(fp, L, data)
        where, open_ = _keep(fp, L, writes)
        L.data = data
        L.save(f"names held by id: {len(data['names'])} characters and places, {len(writes)} files; as it was before: {where}",
               writes=[(fp.store_path(L, f), raw) for f, raw in writes.items()], recorded=False, same_words=True)
        open_.unlink(missing_ok=True)
    print(f"converted: {len(data['names'])} characters and places, {len(writes)} files")
    return 0


def _hold_all(fp, L, data: dict, only: str | None = None) -> tuple[dict, dict]:
    """(the ledger with the marks of the texts as they will be, {file: what it will hold}): every version of every text with its names
    held. only: the id of the one whose name it is about."""
    b, files, writes, prompts = idents.book(data), {}, {}, []
    jobs = {jb["id"]: jb for sc in data["scenes"] for jb in sc["jobs"]}
    for path, sl in slots(data):
        for x in sl["versions"] if path[-1] in fp.TEXT_KINDS else ():
            f = _file(L, x) if isinstance(x, dict) else None
            if f is None:
                continue
            raw = f.read_bytes()
            try:
                held = b.hold(raw.decode("utf-8"), only=only).encode("utf-8")
            except UnicodeDecodeError:
                continue
            if idents.spelled(held, data) != idents.spelled(raw, data):  # it would not read as it did: left as it is
                continue
            was, now_ = _sha(raw), _sha(held)
            if x.get("sha1") != was and (kept := fp.kept_words(L, x)) and \
                    idents.same_words(raw, (fp.backups.home(L.dir).parent / kept.partition("/")[2]).read_bytes(), data):
                was = x["sha1"]  # an earlier one was cut off between this file and the ledger
            if was != now_:
                files[x["path"]] = (was, now_, len(held))
            if held != raw:
                writes[f] = held
            if path[-1] == "prompt" and path[-2] in jobs:
                prompts.append((x, was, raw, held))
    sent: dict = {}
    for m in _notes(data):  # with the same sha1 it was sent the same words
        sent.setdefault(m["prompt"].get("sha1"), []).append(m)
    for x, was, raw, held in prompts:
        if x["path"] in files:
            _note_sent(sent.pop(was, []), x, was, raw, held, {i: data["names"][i]["name"] for i in idents.ids_in(held)}, data)
    w = Written(data, files)
    data = {**_all(w), "log": _swap_log(w)}
    for jb in jobs.values():
        writes |= _package(L, jb, files)
    return data, writes


def _swap_log(w: Written) -> list:
    """The log with the sha1s as the files have them now. Of a version's own file only the last that was said of it is of the file as
    it stands (an Undo looks there); what was said before is of the copies that were kept."""
    data, files, seen = w.data, w.files, set()

    def paths(x) -> set:
        if isinstance(x, list):
            return set().union(*map(paths, x))
        if not isinstance(x, dict):
            return set()
        return set().union(*map(paths, x.values())) | ({x["path"]} if "sha1" in x and isinstance(x.get("path"), str) else set())
    out = []
    for e in reversed(data["log"]):
        here: set = set()
        rows = []
        for c in reversed(e.get("changes") or []):
            c, p = dict(c), c["path"]
            at = tuple(x for n in range(len(p) - 1, 0, -1) if isinstance(x := fp_changes.at(data, p[:n]), dict))
            if p[-1] in ("sha1", "bytes") and len(p) > 1:
                x = at[0] if at else {}
                if "path" in x:
                    own = files.get(x["path"])
                    if own and x["path"] not in seen:
                        here.add(x["path"])
                        if p[-1] == "bytes" or c.get("after") == own[0]:
                            c["after"] = own[2 if p[-1] == "bytes" else 1]
                elif p[-1] == "sha1" and "v" in x and len(p) > 2:  # what something was made from
                    v = next((r for r in e["changes"] if r["path"] == [*p[:-1], "v"]), {})
                    for k in ("before", "after"):
                        if k in c and (new := w.of_version(p[-2], v.get(k, x["v"]), c[k], at[1:])):
                            c[k] = new[1]
            else:
                for k in ("after", "before"):
                    if k in c:
                        c[k] = _swap(c[k], w, at, str(p[-1]), seen if k == "after" else files)
                here |= paths(c.get("after"))
            rows.append(c)
        seen |= here
        out.append({**e, "changes": rows[::-1]} if rows else e)
    return out[::-1]


def sent_then(L, job: dict, mw: dict) -> dict:
    """What a request was sent with, or a take that is back was made with, told as the world tells it now: its prompt may have been
    sent before its names were held by id."""
    sha = mw["prompt"].get("sha1")
    was = next((h for x in (job.get("prompt") or {}).get("versions") or [] if (h := (x.get("held_from") or {}).get(sha))), None)
    if not was:
        return mw
    names = {**was["names"], **(mw.get("names") or {})}
    return {**mw, "prompt": {**mw["prompt"], "sha1": was["sha1"]}, "names": names,
            **({"as_sent": idents.spelled(idents.from_parts(was["parts"]).encode("utf-8"), L.data, names).decode("utf-8")}
               if was.get("parts") and not mw.get("as_sent") else {})}


def _mend(fp, L) -> None:
    """A conversion that was cut off (the power, a killed program) wrote some of its files and not the ledger, which is one from
    before ids still: those files are put back."""
    for open_ in sorted(fp.backups.home(L.dir).glob(f"{KEPT}*/{OPEN}")):
        for rel, sha in json.loads(open_.read_text(encoding="utf-8")).items():
            f, kept = L.dir / rel, open_.parent / rel
            if f.is_file() and kept.is_file() and _sha(raw := f.read_bytes()) == sha:
                files_.swap_in(f, kept.read_bytes(), was=raw)
        open_.unlink()


def _keep(fp, L, writes: dict) -> tuple[str, Path]:
    """The ledger and the files as they are, under the world's backups: (where, in words; the note that stands there until all is
    written, of what each file will hold)."""
    home = fp.backups.home(L.dir)
    n = 1
    while (to := home / (KEPT if n == 1 else f"{KEPT}_{n}")).exists():
        n += 1
    root = L.dir.resolve()
    for f in (L.path.resolve(), *writes):
        dest = to / f.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        files_.copy_new(f, dest)
    files_.new(to / OPEN, json.dumps({f.relative_to(root).as_posix(): _sha(raw) for f, raw in writes.items()}).encode("utf-8"))
    return f"{fp.backups.PLACE}/{root.name}/{to.name}", to / OPEN
