"""Who, where and what: a character, a place and a prop have an id that never changes (c01, p01, o01) and a name that does. What a world stores
says the id, as a mark: {{c01}} in the ledger and in the texts of its films. The names stand once, in the ledger's `names`:
{"c01": {"name": "Vera", "first": "Tailor"}}. A new name is a change of that one line.

Everything that reads a world reads it here (ledger, words of a file) and gets the names; everything that is saved goes back
through here (stored, hold) and becomes marks. Nothing between the two knows of an id. `first` is the name the id was made with: what is
compared over time (marks of a brief, a drawing's words, a conversation's file) is told in first names, so a new name changes none of it.

What somebody says is held the same way: a script and a prompt have the mark of the line (SAID), whose words stand once, on its row.

A mark can say how the name stands in the text: {{c01|upper}} in capitals, {{c01|bare}} without its "the". A word that may
be the name or may not ("a tailor") is left as it was typed (unsure); the director says which it is (settle)."""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

from . import base, spoken

SCHEMA = "film_production/v6"  # the first in which names are held by id
BOOKS = {"cast": "c", "locations": "p", "props": "o"}  # the ledger's book -> the first letter of its ids
KINDS = {"cast": "cast", "location": "locations", "prop": "props"}  # a thread key's kind -> its book
WAYS = ("bare", "upper", "title", "first")
MARK = re.compile(r"\{\{([cpo]\d{2,})((?:\|(?:%s))*)\}\}" % "|".join(WAYS))
# a spoken line in a script, {{f01/v3/s01/l02}} (|who: its speaker, with how the name stands), or in a prompt, {{s01/l02}} (core/said.py)
SAID = re.compile(r"\{\{((?:([\w.-]+)/(v\d+)/)?([\w.-]+)/(l\d{2,}))((?:\|[^|{}\n]+)*)\}\}")
KEYED = re.compile(r"(cast|location|prop):(.+)", re.S)
NAME_MAX = 80
# the keys of the ledger under which stands a name, or a list of them
NAMED = {"cast": "c", "locations": "p", "location": "p", "props": "o", "who": "c", "owner": "cpo"}
# the keys under which stand words of a world, in which a name is told by a mark
WORDS = frozenset("""about action angle background beat blocking change cut_out details driver impact injuries injuries_why intent label lessons light move name note
    pause prompt props props_why purpose reaction said scene_props scene_props_why sound staging state_note story_note surface text time_why title tone turn value want wardrobe
    wardrobe_why why windup words""".split())
WORDS_IN = frozenset(("prompt_fields",))  # every value in it is words, whatever its key
APART = frozenset(("made_with", "held_from", "recipe", "made_by", "brief", "names", "looked_up"))  # what was sent, as it was sent; and what holds no words
FILE_END = r"(?![\w./\\-]*\.(?:png|jpe?g|webp|gif|mp4|mov|webm|mkv|wav|mp3|flac|ogg|m4a|md|txt|json|safetensors|blend)\b)"
ONE_OF = re.compile(r"\b(?:an?|any|every|each|no|another)\s$", re.I)  # before a name that is a plain word ("tavern"): any one of them, not this one

# names that are ordinary words too, but for those that say what somebody is ("Tailor", "King"): where any word has a capital (it opens a sentence, or all is in capitals) such a one is no sure name
ORDINARY = frozenset("""black blue bright brook brown cook crimson dark day fire gold golden gray green grey hill lake light little long love moon night noble
    old orange pink purple red sharp short silver small strong sun swift water white wind wise wood woods young amber angel april art ash august autumn bill buck can chance chase chuck clay cliff crystal dawn dean dale daisy doc drew faith
    fern flint forest frank ginger glen grace grant guy hazel heath holly hope hunter iris ivy jack jade jasmine jay jewel joy june lance lily major mark
    may melody mercy miles miller olive page parker pat pearl penny pierce poppy rain ray reed rich river rob robin rock rose ruby sage sandy scarlet
    sky skip skipper snow spring star stone storm sue summer sunny violet wade ward will winter wren""".split())
OPENS = re.compile(r"(?:^|[.!?:;\u2026\"\u201c\u2018(\[*_#>|\n-]|\u2013|\u2014|\d\.)\s*[\"\u201c'\u2018(*_]*$")


# ----------------------------------------------------------------------------- how a name can stand in a text
def bare(name: str) -> str:
    return re.sub(r"^(the|an?)\s+", "", name.strip(), flags=re.I)


def _first(s: str) -> str:
    return s[:1].upper() + s[1:]


def _title(s: str) -> str:
    return re.sub(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*", lambda m: m[0][:1].upper() + m[0][1:].lower(), s)


WAY = {"bare": bare, "upper": str.upper, "title": _title, "first": _first}


def said(name: str, ways) -> str:
    for w in ways:
        name = WAY[w](name)
    return name


def _forms(name: str):
    """(how a text can write the name so that it is surely meant, the ways that make it so)."""
    yield name, ()
    yield name.upper(), ("upper",)
    if name == name.upper():
        yield _title(name), ("title",)
    small = name == name.lower()
    if small and " " in name:
        yield _first(name), ("first",)
    b = bare(name)
    if b != name and b and (" " in b or b != b.lower()):  # "the hall" is a place, "hall" alone may be any
        yield b, ("bare",)
        yield b.upper(), ("bare", "upper")
        if b == b.lower():
            yield _first(b), ("bare", "first")


def _mark(ident: str, ways) -> str:
    return "{{" + "|".join((ident, *ways)) + "}}"


# ----------------------------------------------------------------------------- the names of a world
def names_of(data) -> dict:
    x = data.get("names") if isinstance(data, dict) else None
    return x if isinstance(x, dict) else {}


def held(data) -> bool:
    """Whether the world holds its names by id. One from before stores them as they are, until it is converted (fp names)."""
    return data.get("schema") == SCHEMA


class Book:
    """The names of a world at one time. live: the ids that are in use, which win over a removed one of the same name."""

    def __init__(self, names: dict, live=(), key: str = "name"):
        self.says = {i: str(x.get(key) or x.get("name") or "") for i, x in names.items() if isinstance(x, dict)}
        self.live = frozenset(live)
        order = sorted(self.says, key=lambda i: (i not in self.live, i[0] != "c", i))
        self.id = {}  # (letter, name) -> id
        forms: dict = {}
        shared = {self.says[i] for i in self.live if any(k != i and k[0] != i[0] and self.says.get(k) == self.says[i] for k in self.live)}
        for i in order:
            self.id.setdefault((i[0], self.says[i]), i)
        for full in (True, False):  # a name as it stands wins over one that another name is made into
            for i in order:
                for form, ways in _forms(self.says[i]) if self.says[i] and self.says[i] not in shared else ():  # a character's and a place's: whose?
                    if (not ways) == full:
                        forms.setdefault(form, _mark(i, ways))
        self.forms = forms
        every = "|".join(re.escape(x) for x in sorted(forms, key=len, reverse=True))
        self.find = re.compile(rf"{MARK.pattern}|(?<![\w\\])(?P<form>{every})(?!\w){FILE_END}") if forms else None

    def show(self, text: str) -> str:
        """The text with every mark as its name; one of an id that is not known stays."""
        return MARK.sub(lambda m: said(self.says[m[1]], m[2].split("|")[1:]) if self.says.get(m[1]) else m[0], text) if "{{" in text else text

    def meant(self, m, sure: bool = True) -> bool:
        """Whether what find found is a name for sure. sure=False: a name that is an ordinary word too is taken for the name."""
        form, s = m["form"], m.string
        if not form or form == form.lower() and " " not in form and ONE_OF.search(s, max(0, m.start() - 9), m.start()):
            return False
        if not sure or form.lower() not in ORDINARY or re.match(r"['\u2019]s\b|:", s[m.end():m.end() + 3], re.I):
            return True
        return not form.isupper() and form != form.lower() and not OPENS.search(s[max(0, m.start() - 12):m.start()])

    def hold(self, text: str, sure: bool = True, only: str | None = None) -> str:
        """The text with every name that is surely meant as its mark. only: the id of the one whose name it is about."""
        def mark(m):
            return self.forms[m["form"]] if self.meant(m, sure) and (only is None or MARK.match(self.forms[m["form"]])[1] == only) else m[0]
        return self.find.sub(mark, text) if self.find else text

    def rewrite(self, text: str, was: str | None) -> str:
        """hold, but a line that is as it was keeps its marks as they were: what was settled in it, and what was left as typed.
        was: the stored text this one comes from."""
        if not was:
            return self.hold(text)
        kept = {self.show(x).rstrip("\r"): x.rstrip("\r") for x in was.split("\n")}
        return "\n".join((kept[x.rstrip("\r")] + x[len(x.rstrip("\r")):]) if x.rstrip("\r") in kept else self.hold(x) for x in text.split("\n"))

    def one(self, letters: str, name) -> str | None:
        return next((self.id[c, name] for c in letters if (c, name) in self.id), None)

    def key(self, text: str) -> str:
        """A thread key (cast:Vera) with the id in it; any other text as it is."""
        m = KEYED.fullmatch(text)
        i = m and self.one(BOOKS[KINDS[m[1]]], m[2])
        return f"{m[1]}:{_mark(i, ())}" if i else text


def live(data) -> list[str]:
    ids = {(i[0], x.get("name")): i for i, x in names_of(data).items() if isinstance(x, dict)}
    return [i for book, c in BOOKS.items() for n in (data.get("bible") or {}).get(book) or {} if (i := ids.get((c, n)))]


@functools.lru_cache(maxsize=64)
def _book(rows: tuple, in_use: tuple) -> Book:
    return Book({i: {"name": n} for i, n in rows}, in_use)


def book(data, key: str = "name") -> Book:
    return _book(tuple((i, x.get(key) or x.get("name")) for i, x in names_of(data).items() if isinstance(x, dict)), tuple(live(data)))


def give(data) -> None:
    """An id for every character and place that has none; one that comes back under its name gets its own again. An id is
    never given twice: a removed one stays in `names`, for the texts that still speak of it."""
    names = data.setdefault("names", {})
    have = {(i[0], x.get("name")) for i, x in names.items()}
    firsts = {(i[0], x.get("first")) for i, x in names.items()}
    for bk, c in BOOKS.items():
        for n in (data.get("bible") or {}).get(bk) or {}:
            if (c, n) in have:
                continue
            num = max([int(i[1:]) for i in names if i[0] == c], default=0) + 1
            first, k = n, 2
            while (c, first) in firsts:  # of a name that was another's before: what is told in first names still tells them apart
                first, k = f"{n} ({k})", k + 1
            names[f"{c}{num:02d}"] = {"name": n, "first": first}
            firsts.add((c, first))


def twice(data, names: dict) -> str | None:
    """The name that two of those in use would have, were they called as in `names`: a ledger tells them apart by name."""
    ids = live(data)
    said_ = [str((names.get(i) or {}).get("name")).casefold() for i in ids]
    return next((names[i]["name"] for i, n in zip(ids, said_) if any(k != i and k[0] == i[0] and m == n for k, m in zip(ids, said_))), None)


def make_way(names: dict, me: str) -> None:
    """One that was removed and is called as `me` is now gets another name: what still speaks of it is not about this one."""
    for i, x in names.items():
        if i != me and i[0] == me[0] and x["name"] == names[me]["name"]:
            n, taken = 1, {y["name"] for k, y in names.items() if k[0] == me[0]}
            while (new := f"{x['name']} (removed{f' {n}' if n > 1 else ''})") in taken:
                n += 1
            x["name"] = new


def in_first(data):
    """in_first(data)(text): a text told in the first names: what stays the same whatever they are called now."""
    names = names_of(data)
    if all(x.get("name") == x.get("first") for x in names.values()):
        return lambda text: text
    first, now_ = book(data, "first"), live(data)
    # the second one of a name that is not in the world (its adding was undone): the word is as it was before that one
    gone = {i for i, x in names.items() if i not in now_ and str(x.get("first")).startswith(f"{x.get('name')} (")}
    b = _book(tuple((i, x["name"]) for i, x in names.items() if i not in gone), tuple(now_))
    return lambda text: first.show(b.key(text) if KEYED.fullmatch(text) else b.hold(text, sure=False))


def key_now(data, key: str) -> str:
    """A thread key told in first names, as it is called now."""
    if m := KEYED.fullmatch(key):
        c = BOOKS[KINDS[m[1]]]
        return next((f"{m[1]}:{x['name']}" for i, x in names_of(data).items() if i[0] == c and x.get("first") == m[2]), key)
    return key


# ----------------------------------------------------------------------------- the ledger, read and stored
_HEAD = re.compile(r'\{\s*"schema": "[^"]*",\s*"names": (?=\{)')


def raw_names(text: str) -> dict:
    m = _HEAD.match(text)
    try:
        return json.JSONDecoder().raw_decode(text, m.end())[0] if m else names_of(json.loads(text))
    except ValueError:
        return {}


def ledger(text: str, names: dict | None = None) -> dict:
    """The ledger that a file holds, with the names in it. names: tell it in these instead of its own (its `names` stay its own)."""
    return json.loads(_spelled(text) if names is None else _in_names(text, names))


@functools.lru_cache(maxsize=4)  # a desk reads the same file many times between two changes of it
def _spelled(text: str) -> str:
    return _in_names(text, {})


def _in_names(text: str, names: dict) -> str:
    if "{{" not in text:
        return text
    b = Book({**raw_names(text), **names})
    return MARK.sub(lambda m: json.dumps(said(b.says[m[1]], m[2].split("|")[1:]), ensure_ascii=False)[1:-1] if b.says.get(m[1]) else m[0], text)


class _Out:
    def __init__(self, b: Book, kept: dict):
        self.b, self.kept = b, kept

    def words(self, s: str) -> str:
        return self.kept[s] if s in self.kept else self.b.hold(s)

    def name(self, s: str, letters: str, loose: bool = True) -> str:
        i = self.b.one(letters, s)
        return _mark(i, ()) if i else self.words(s) if loose else s

    def value(self, x, key: str = ""):
        if key in APART:
            return x
        if isinstance(x, dict):
            c, words = BOOKS.get(key), key in WORDS_IN
            return {(self.name(k, c, False) if c else k): self.name(v, "pc") if k == "owner" and isinstance(v, str) and x.get("kind") == "light"
                    else self.value(v, "" if c else "text" if words else k) for k, v in x.items()}
        if isinstance(x, list):
            return [self.value(v, key) for v in x]
        if not isinstance(x, str) or not x:
            return x
        if key in NAMED:
            return self.name(x, NAMED[key])
        if key in WORDS:
            return self.words(x)
        return self.b.key(x) if x.startswith(("cast:", "location:", "prop:")) else x

    def change(self, c: dict) -> dict:
        path = [str(x) for x in c["path"]]
        if path[0] == "names":
            return c
        out = {**c, "path": [self.name(p, BOOKS[path[i - 1]], False) if i and path[i - 1] in BOOKS else p for i, p in enumerate(c["path"])]}
        if any(p in APART for p in path):
            return out
        key = next((p for p in reversed(path) if not re.fullmatch(r"[a-z]{0,3}\d+", p)), "")
        key = "" if len(path) > 1 and path[-2] in BOOKS else "text" if WORDS_IN & set(path[:-1]) else key  # an entry of the book itself
        return {**out, **{k: self.value(c[k], key) for k in ("before", "after") if k in c}}

    def entry(self, e: dict) -> dict:
        return {**e, "changes": [self.change(c) for c in e["changes"]]} if e.get("changes") else e  # what was said of it then stays


def _left(raw, b: Book, out: dict, key: str = "", again: str | None = None) -> None:
    """What a stored ledger's words are that hold() would not store so: they were settled, or typed before the name was one.
    again: the id of one whose name is held now where it was typed before; what was settled stays."""
    if key in APART:
        return
    if isinstance(raw, dict):
        for k, v in raw.items():
            _left(v, b, out, "" if key in BOOKS else "text" if key in WORDS_IN else k, again)
    elif isinstance(raw, list):
        for v in raw:
            _left(v, b, out, key, again)
    elif isinstance(raw, str) and raw and (key in WORDS or key in NAMED):
        shown = b.show(raw)
        if (raw if key in NAMED and MARK.fullmatch(raw) else b.hold(shown)) != raw:
            out[shown] = b.hold(raw, only=again) if again else raw


def stored(data: dict, was_text: str | None = None, was: dict | None = None, again: str | None = None,
           kept: dict | None = None) -> dict:
    """The ledger as it is written: `names` first, ids for the names. was_text: the file it was read from, was: that file told in
    the names of now; what is unchanged since is stored as it was. again: but the name of this id is held now where it was typed before it was one.
    kept: {words: how they are stored}, of what was read from a file since."""
    if not held(data):
        return data
    give(data)
    called = [(i[0], x["name"]) for i, x in data["names"].items()]
    if len(set(called)) < len(called):  # a bug: what is said of one would be stored as said of the other
        raise base.UserError("internal: two ids of one name; nothing written")
    b, kept, old_log = book(data), dict(kept or {}), []
    if was_text:
        raw = json.loads(was_text)
        if held(raw):
            _left({k: v for k, v in raw.items() if k != "log"}, b, kept, again=again)
            old_log = list(zip(raw.get("log") or [], (was or {}).get("log") or []))
    o = _Out(b, kept)
    out = {"schema": data["schema"], "names": data["names"]}
    for k, v in data.items():
        if k == "log":
            out[k] = [old_log[i][0] if i < len(old_log) and old_log[i][1] == e else o.entry(e) for i, e in enumerate(v)]
        elif k not in out:
            out[k] = o.value(v, k)
    return out


def renamed(data: dict, names: dict, was_text: str | None = None, was: dict | None = None) -> dict:
    """The same world told in other names. data: in the names it holds now."""
    text = json.dumps(stored(data, was_text, was), ensure_ascii=False)
    return {**ledger(text, names), "names": names}


# ----------------------------------------------------------------------------- the words of a file
@functools.lru_cache(maxsize=16)
def _names_at(file: str, mtime: int, size: int) -> tuple:
    text = base.retry(lambda: Path(file).read_text(encoding="utf-8"), 3.0)
    return (raw_names(text),)


def world_names(world) -> dict:
    """The names of a world's ledger as it is on disk."""
    file = Path(world) / base.LEDGER
    try:
        st = file.stat()
        return _names_at(str(file), st.st_mtime_ns, st.st_size)[0]
    except (OSError, ValueError):
        return {}


def lines_in(data) -> dict[str, dict]:
    """{what a mark names: the line {who, text}} of a ledger: its rows, those that left their scene, and those that the versions of a script
    that are out of use keep as they were."""
    out = {}
    for sc in data.get("scenes") or [] if isinstance(data, dict) else ():
        for ln in (*(sc.get("lines_gone") or []), *(sc.get("lines") or [])):
            out[f"{sc['id']}/{ln['id']}"] = ln
    for f in data.get("films") or [] if isinstance(data, dict) else ():
        for v in ((f.get("artifacts") or {}).get("script") or {}).get("versions") or []:
            if isinstance(v, dict):
                out.update({f"{f['id']}/{v.get('v')}/{k}": ln for k, ln in (v.get("lines") or {}).items()})
    return out


@functools.lru_cache(maxsize=16)
def _lines_at(file: str, mtime: int, size: int) -> dict:
    return lines_in(ledger(base.retry(lambda: Path(file).read_text(encoding="utf-8"), 3.0)))


def world_lines(world) -> dict[str, dict]:
    """lines_in of a world's ledger as it is on disk."""
    file = Path(world) / base.LEDGER
    try:
        st = file.stat()
        return _lines_at(str(file), st.st_mtime_ns, st.st_size)
    except (OSError, ValueError):
        return {}


def says(lines: dict, m, words: dict | None = None) -> str:
    """What a line's mark (a match of SAID) stands for; an unknown one stays. words: {scene/line: its words} to tell some in instead."""
    ln, ways = lines.get(m[1]) or lines.get(f"{m[4]}/{m[5]}"), m[6].split("|")[1:]
    if not ways and (told := (words or {}).get(m[1])) is not None:
        return told
    if ln is None:
        return m[0]
    if not ways:
        return " ".join(str(ln.get("text") or "").split())
    who = str(ln.get("who") or "")
    typed = next((w[3:] for w in ways if w.startswith("as:")), None)
    if typed is not None:
        return typed if spoken.same_speaker(typed, who) else who.upper()
    return said(who, [w for w in ways[1:] if w in WAY])


def spelled(raw: bytes, world: Path | dict | None, names: dict | None = None) -> bytes:
    """A file's words with the names and the spoken lines in them. world: its folder, or its ledger as it is held now. names: {id: name} to tell
    some in instead (as a take was made), and {scene/line: its words}."""
    if b"{{" not in raw:
        return raw
    text, names = raw.decode("utf-8", "surrogateescape"), names or {}
    if SAID.search(text):
        lines = world_lines(world) if isinstance(world, Path) else lines_in(world)
        text = SAID.sub(lambda m: says(lines, m, names), text)
    if MARK.search(text):
        known = world_names(world) if isinstance(world, Path) else names_of(world)
        text = Book({**known, **{i: {"name": n} for i, n in names.items() if "/" not in i}}).show(text)
    return text.encode("utf-8", "surrogateescape")


def as_sent(note: dict | None, raw: bytes, world: Path | dict | None) -> bytes:
    """A prompt's words as they were sent. note: what the take notes of it (made_with): the names it was told in, and its very words
    where those names do not give them (it called one of them in two ways)."""
    note = note or {}
    return note["as_sent"].encode("utf-8") if note.get("as_sent") else spelled(raw, world, note.get("names"))


def same_words(raw: bytes, other: bytes, data: dict) -> bool:
    """Whether two states of a text say the same, one of them told in a name that one of those in it had before."""
    return any(spelled(raw, data, one) == spelled(other, data, one) for one in (
        {}, *({k: n} for k in ids_in(raw) for n in names_of(data).get(k, {}).get("was") or [])))


def read(path, errors: str = "strict") -> str:
    """The words of a text file by its path alone, with the names of the world it lies in: for the tools that are handed a file."""
    path = Path(path)
    return spelled(path.read_bytes(), base.world_of(path.resolve().parent)).decode("utf-8-sig", errors).replace("\r\n", "\n").replace("\r", "\n")


def said_in(raw: bytes) -> list[str]:
    """The lines a text names by their marks: scene/line, in their order."""
    return list(dict.fromkeys(f"{m[4]}/{m[5]}" for m in SAID.finditer(raw.decode("utf-8", "ignore")) if not m[6]))


def ids_in(raw: bytes) -> list[str]:
    return list(dict.fromkeys(m[1] for m in MARK.finditer(raw.decode("utf-8", "ignore"))))


def in_parts(text: str) -> list[str]:
    """A text with its marks taken out of their braces, as [words, what a mark holds, words, ...]: a mark in a ledger is read as the name."""
    out, end = [], 0
    for m in re.finditer(f"{MARK.pattern}|{SAID.pattern}", text):
        out += [text[end:m.start()], m[0][2:-2]]
        end = m.end()
    return [*out, text[end:]]


def from_parts(parts: list[str]) -> str:
    return "".join(f"{{{{{x}}}}}" if n % 2 else x for n, x in enumerate(parts))


def left_open(text: str) -> str | None:
    """A mark that no name stands for: such a text is never sent."""
    m = MARK.search(text) or SAID.search(text)
    return m[0] if m else None


# ----------------------------------------------------------------------------- what may mean the name, and may not
def unsure(was: list[str], text: str) -> list[dict]:
    """Where a stored text writes the word of an earlier name: [{"n", "word", "line", "at"}], in their order. What is sure is a
    mark by then, so each of these may be any."""
    words = sorted({w for x in was if (w := bare(x))}, key=len, reverse=True)
    if not words:
        return []
    out = []
    for m in re.finditer(rf"{MARK.pattern}|(?<![\w\\])(?P<word>{'|'.join(map(re.escape, words))})(?!\w){FILE_END}", text, re.I):
        if m["word"] is None or m["word"] == m["word"].lower() in ORDINARY and m["word"] not in words:  # "will", of one called Will
            continue
        a, b = text.rfind("\n", 0, m.start()) + 1, text.find("\n", m.end())
        line, at = text[a:b if b >= 0 else None], m.start() - a
        s, e = (line.rfind(" ", 0, at - 60) + 1 if at > 60 else 0), line.find(" ", at + len(m["word"]) + 60)
        out.append({"n": len(out), "word": m["word"], "at": m.start(),
                    "line": ("\u2026" if s else "") + line[s:e if e >= 0 else None].strip() + ("\u2026" if e >= 0 else "")})
    return out


def settle(was: list[str], ident: str, name: str, text: str, n: int) -> tuple[str, str]:
    """(the stored text with the n-th of them (unsure) as this one's mark, in place of the word and of the article before it; the
    words that were there)."""
    x = unsure(was, text)[n]
    start, end = x["at"], x["at"] + len(x["word"])
    if the := re.search(r"\b(?:the|an?)\s+$", text[:start], re.I):
        start = the.start()
    opens = not text[:start].strip() or re.search(r"[.!?:]\s*$|\n\s*(?:[-*\d.]+\s+)?$", text[:start])
    return text[:start] + _mark(ident, ("first",) if opens and name[:1].islower() else ()) + text[end:], text[start:end]
