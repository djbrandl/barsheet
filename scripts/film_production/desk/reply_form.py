"""The form of every assistant's reply, and what a turn changed. Four parts: what each assistant is told (ANSWER, WHY_RULE); the
screen all its words pass before they are kept or shown (without_keys, Screen); the lines at a reply's end (label, split, Shown); and
the rows of "Changes" (changes_of), made from the change records the ledger wrote and from nothing else, so they can be made again
whenever a conversation is read. A reply's words never add, alter or hide a row: a WHY line is a reason beside one, or is listed
apart."""
from __future__ import annotations

import re
import unicodedata
from types import SimpleNamespace

import fp
from film_production.core import assistants, idents

# the one text on how a reply is written: part of what every kind of turn is told (server.HOUSE_RULES, gemini_turn.INTRO)
ANSWER = ("Answer first: the first one or two sentences of a reply are the answer to what was asked or the result of what was done, in plain "
          "words (of a check or a second opinion, the verdict). After that only what the director needs to decide or to act "
          "on, shortest first. No preamble, recap of the request, narrated steps or closing summary. Where a turn asks for an exact form, "
          "that form holds, and the lines of a fixed form that you are told to end with come last, with no other words after or between them.")
# told to the turns that can change the ledger; every character is one the panel prompt keeps (server.safe_words)
WHY_RULE = ("Do not list what you changed: the desk lists it under the reply, from the ledger. "
            "At the end of the reply, one line for each thing you changed in the ledger, exactly WHY key: reason. The key is shot:ID, scene:ID, "
            "job:ID for a take (its prompt too), take:ID/N for version N of that take, rung:SCENE/KIND (beats, plan and so on), film:ID/story, film:ID/script, song, cast:NAME, location:NAME, "
            "prop:NAME, library:ID, line:SCENE/ID, audio:SCENE/ID, or project for the rest. The reason is one sentence: why this "
            "change, not what it was. The desk shows it beside the change, not in the reply. "
            "The order of the last lines is: WHY, READY, PROPOSED LEARNING, QUESTION.")
WHY_MODES = ("do", "revise", "apply")  # the turns that are told it; only theirs are read for it


# --------------------------------------------------------------------------- the screen
GONE = "(a key, not shown)"
_BLOCK = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?:(?!-----END )[\s\S])*(?:-----END [A-Z0-9 ]*(?:-----)?)?")
_WORD = re.compile(r"\S{20,}")
_OVER = re.compile(r"(?:^|\s)(?:[A-Za-z]+[.,;!?)]|\S*[}\]])$")  # the last word is over: no key or path begins so, or holds what it ends with
SCREEN_MOST = 5000  # characters held back at most while a word goes on: a longer one is no key (fp.key_in)


def without_keys(text: str) -> str:
    """A text with each thing in it that reads as a key (fp.key_in) taken out."""
    text = text.replace("\0", "")
    if len(text) < 20:
        return text

    def word(m):
        s = m[0]
        while key := fp.key_in(s):
            s = s.replace(key, GONE)
        return s
    return _WORD.sub(word, fp.KEY_MARKS.sub(GONE, _BLOCK.sub(GONE, text)))


class Screen:
    """A reply through `clean` as it comes in: what may still be the start of a key or a path waits for the rest of it."""

    def __init__(self, clean):
        self.clean, self.held = clean, ""

    def feed(self, piece: str) -> str:
        self.held += piece
        at = max(self.held.rfind(c) for c in " \n\t") + 1
        if len(self.held) - at > SCREEN_MOST or _OVER.search(self.held, max(at - 1, 0)):
            at = len(self.held)
        if not at or "-----BEGIN" in self.held and "-----END" not in self.held and len(self.held) < SCREEN_MOST:
            return ""
        ready, rest = self.clean(self.held[:at]), self.held[at:]
        if rest and ready + self.clean(rest) != self.clean(self.held) and len(self.held) < SCREEN_MOST:
            return ""  # a path with a space in it, half there
        self.held = rest
        return ready

    def rest(self) -> str:
        ready, self.held = self.clean(self.held), ""
        return ready


# --------------------------------------------------------------------------- the lines at a reply's end
KINDS = frozenset("shot scene job take version rung cast location place prop library line audio film session lock style look learning flag cut beats plan prompt".split())
TEXTS = frozenset(("story", "script", "song", "project", "world"))  # named by the kind alone
CODE = re.compile(r"[A-Za-z]\w{0,80}")
READY = re.compile(r"READY (?:review|local|paid|voice) \S.{0,398}")
QUESTION, LEARNING = "QUESTION", "PROPOSED LEARNING"
LINE_MOST = 4000  # characters: a longer line is no WHY line
REASON_MOST = 600
PROSE, BLANK, FENCE, FORM, WHY = "prose", "blank", "fence", "form", "why"


def _bare(row: str) -> str:
    """A line without what a model sets around one: a dash or a number before it, bold, code marks. A quoted line stays quoted."""
    row = row.replace("`", "").replace("**", "").strip()
    head, _, rest = row.partition(" ")
    return rest.lstrip() if head in ("-", "*") or head[:-1].isdigit() and head[-1] in ".)" else row


def why_line(row: str) -> tuple[str, str] | None:
    """(key, reason) of a line WHY key: reason; None for any other."""
    if len(row) > LINE_MOST or not (row := _bare(row)).startswith("WHY "):
        return None
    head, colon, rest = row[4:].partition(":")
    kind = head.strip().casefold()
    if kind in KINDS:
        ident, colon, reason = rest.partition(": ")
        key = f"{kind}:{' '.join(ident.split())}" if ident.strip() else ""
    else:  # a text, or a code that can be no word: s01_sh010
        key, reason = head.strip(), rest if rest[:1] == " " else ""
        key = kind if kind in TEXTS else key if CODE.fullmatch(key) and "_" in key and any(c.isdigit() for c in key) else ""
    reason = "".join(c for c in " ".join(reason.split()) if unicodedata.category(c) not in ("Cc", "Cf")).strip()
    if not colon or not key or not reason:
        return None
    return key, reason if len(reason) <= REASON_MOST else reason[:REASON_MOST - 3].rstrip() + "..."


class Lines:
    """What each line of a reply is, one after the other. The line after QUESTION is the question, whatever it looks like, and the dashes
    under it are its answers; what follows PROPOSED LEARNING is its sentence until another form begins. So none takes in another."""

    def __init__(self):
        self.after = ""  # "question": its words come; "answers"; "learning": its sentence, begun or not

    def label(self, row: str) -> str:
        s = row.strip()
        if not s:
            return BLANK
        head = s.strip("*:# ")
        if s.startswith("```"):
            return FENCE
        if head == QUESTION or s == LEARNING:
            self.after = "question" if head == QUESTION else "learning"
            return FORM
        if READY.fullmatch(s):
            self.after = ""
            return FORM
        if self.after == "question":
            self.after = "answers"
            return FORM
        if why_line(row):
            self.after = ""
            return WHY
        if self.after == "learning" or self.after == "answers" and s.startswith("- "):
            return FORM
        self.after = ""
        return PROSE


def _half(row: str) -> bool:
    """Whether a reply's last line may be a WHY line that was cut off."""
    s = _bare(row[:LINE_MOST])
    return bool(s) and "WHY ".startswith(s[:4])


def split(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(the reply without its WHY lines, [(key, reason)]). They count only in its last lines, where nothing but lines of a fixed form
    stand; anywhere else, and in a block of code with other words, such a line is text and stays."""
    if "WHY " not in text:
        return text, []
    rows = text.split("\n")
    lines = Lines()
    is_ = [lines.label(x) for x in rows]
    if is_[-1] == PROSE and _half(rows[-1]):
        is_[-1] = FORM
    marks = [i for i, x in enumerate(is_) if x == FENCE]
    blocks = [(a, b) for a, b in zip(marks[::2], [*marks[1::2], len(rows)])]
    for a, b in blocks:
        if PROSE in is_[a:b]:
            is_[a:b + 1] = [PROSE] * len(is_[a:b + 1])
    start = max((i for i, x in enumerate(is_) if x == PROSE), default=-1) + 1
    gone = {i for i in range(start, len(rows)) if is_[i] == WHY}
    if not gone:
        return text, []
    whys = [why_line(rows[i]) for i in sorted(gone)]
    for a, b in blocks:  # a block that held nothing else goes with them
        if a >= start and any(i in gone for i in range(a, b)) and all(i in gone or is_[i] == BLANK for i in range(a + 1, b)):
            gone |= set(range(a, min(b + 1, len(rows))))
    return "\n".join(x for i, x in enumerate(rows) if i not in gone).rstrip(), whys


class Shown:
    """How much of a reply the page is shown while it is written: from a line that may turn out to be a reason on, nothing, until it is
    clear that it is none (then it follows) or the reply ends (then split says what stays)."""

    def __init__(self):
        self.lines, self.row, self.waits = Lines(), "", ""
        self.open = False   # the line that is being written is shown already
        self.fenced = ""    # "": in no block of code; "new": in one that holds no other words yet; "text": in one that does
        self.said = 0       # characters shown

    def feed(self, piece: str) -> str:
        out = ""
        *whole, last = piece.split("\n")
        for x in whole:
            out += self._line(x)
        self.row += last
        if self.open:
            out += last
        elif not self.waits and self.row and not self._may(self.row):
            out, self.open = out + self.row, True
        elif len(self.row) > LINE_MOST:
            out, self.waits, self.open = out + self.waits + self.row, "", True
        self.said += len(out)
        return out

    @staticmethod
    def _may(row: str) -> bool:
        s = row.lstrip()
        return not s.strip("*`-0123456789.) \t") or s.startswith("```") or "WHY ".startswith(_bare(row[:200])[:4])

    def _line(self, end: str) -> str:
        row, shown = self.row + end, self.open
        self.row, self.open = "", False
        is_ = self.lines.label(row)
        if is_ == FENCE:
            was, self.fenced = self.fenced, "" if self.fenced else "new"
            is_ = PROSE if was == "text" else FENCE
        elif is_ == PROSE and self.fenced:
            self.fenced = "text"
        elif self.fenced == "text":
            is_ = PROSE
        if shown:
            return end + "\n"
        if is_ == PROSE or not self.waits and is_ in (BLANK, FORM):
            out, self.waits = f"{self.waits}{row}\n", ""
            return out
        self.waits += f"{row}\n"
        return ""

    def rest(self, text: str) -> str:
        """What is still to be shown of the finished reply, as split leaves it."""
        out, self.said = text[self.said:], max(self.said, len(text))
        return out


# --------------------------------------------------------------------------- the rows, from the ledger's own records
MISSING = fp.changes.MISSING
ORDER = fp.changes.ORDER
# what goes along with a change and tells the director nothing: shown only where a row has nothing else to say
ALONG = frozenset("""sha1 bytes text_sha1 of_sha1 sheet_sha1 plate_sha1 made_by drawn_from looked_up sources brief written_for edited edited_by guises_seq beats_seq seats
    was first read beside_plan date created status state_log history by""".split())
ENTRIES = {"flags": "flag", "learnings": "learning", "reports": "report"}  # told on the row of what they are about
SAME = {"place": "location", "version": "take"}
UNDONE = "This is undone."


def value_of(x) -> str:
    """A value of the ledger in whole, as text: lists joined, an entry's values in a row."""
    if x is None or x is MISSING:
        return ""
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, (int, float)):
        return str(fp.num(x))
    if isinstance(x, dict):
        return " ".join(s for k, v in x.items() if k not in ALONG and (s := value_of(v)))
    if isinstance(x, list):
        return ", ".join(s for v in x if (s := value_of(v)))
    return str(x)


def _parts(x, name: str, out: dict) -> None:
    """A whole entry as {field: value}: a text by its version in use, the things in it by their ids."""
    if isinstance(x, dict) and "versions" in x and "current" in x:
        out[name] = x["current"]
    elif isinstance(x, dict):
        for k, v in x.items():
            _parts(v, name if k == "artifacts" else f"{name}.{k}" if name else str(k), out)
    elif isinstance(x, list) and x and all(isinstance(e, dict) and isinstance(e.get("id"), str) for e in x):
        out[name] = [e["id"] for e in x]
    else:
        out[name] = x


def _text_part(p: list, c: dict, save: dict) -> tuple | None:
    """(field, before, after, it goes along) of a record inside a text (a holder of versions); None for any other."""
    i = next((i for i, k in enumerate(p) if i and k in ("current", "versions")), None)
    if i is None or p[0] not in ("scenes", "films", "artifacts"):
        return None
    slot, rest, before, after = p[i - 1], p[i:], c.get("before", MISSING), c.get("after", MISSING)
    if rest == ["current"]:
        return slot, before, after, False
    if len(rest) == 2:  # a version came or went: that is said by which one is in use, where that changed too
        v = rest[1]
        name = lambda x: MISSING if x is MISSING else ", ".join(x) if v == ORDER else v  # noqa: E731
        return f"{slot} {v}", name(before), name(after), any(x["path"] == [*p[:i], "current"] for x in save["changes"])
    if rest[2] == "sha1":  # its words were changed in place: the copy of those before is reached from its history
        at = next((x.get("after") for x in save["changes"] if x["path"] == [*p[:-1], "edited"]), None)
        return slot, rest[1], f"{rest[1]}, edited {at or save['date'] or ''}".strip(), False
    return f"{slot} {rest[1]} {'.'.join(rest[2:])}", before, after, rest[2] in ALONG


def _fields(p: list, depth: int, c: dict, save: dict, tell) -> list[tuple]:
    """A record as [(field, before, after, it goes along)], values as the ledger has them."""
    before, after = c.get("before", MISSING), c.get("after", MISSING)
    if (said := tell.words(c)) and said[1] != said[2]:
        return [(*said, False)]
    if p[0] in ENTRIES and len(p) > 1 and p[1] != ORDER:
        head = f"{ENTRIES[p[0]]} {p[1]}"
        if len(p) > 2:
            return [(f"{head} {'.'.join(p[2:])}", before, after, p[2] in ALONG)]
        side = lambda x, k: x.get(k, MISSING) if isinstance(x, dict) else MISSING  # noqa: E731
        return [(head, side(before, "text"), side(after, "text"), False), *((f"{head} {k}", side(before, k), side(after, k), False) for k in ("cause", "note", "file"))]
    if said := _text_part(p, c, save):
        return [said]
    rel, quiet = [k for k in p[depth:] if k != "artifacts"], p[0] == "sessions"  # the desk has words for all a person reads there
    if not rel or isinstance(before, dict) or isinstance(after, dict):
        was, now = {}, {}
        for x, out in ((before, was), (after, now)):
            if x is not MISSING:
                _parts({k: v for k, v in x.items() if k not in ("id", "v", "n")} if isinstance(x, dict) and not rel else x, ".".join(rel), out)
        return [(k or "entry", was.get(k, MISSING), now.get(k, MISSING), quiet or bool(set(k.split(".")) & ALONG)) for k in dict.fromkeys([*was, *now])]
    return [(".".join(rel), before, after, quiet or bool(set(rel) & ALONG))]


def plain(key: str, film: str | None = None) -> str:
    """A thread key as keys are compared. film: the one film of the world, whose idea and script a bare word names."""
    kind, colon, ident = " ".join(key.split()).casefold().partition(":")
    kind, ident = SAME.get(kind, kind), ident.strip()
    if not colon:
        return "project" if kind == "world" else f"film:{film}/{kind}".casefold() if film and kind in fp.FILM_KINDS else kind
    if kind in ("beats", "plan"):
        return f"rung:{ident}/{kind}"
    if kind == "scene" and "/" in ident:
        return f"rung:{ident}"
    if kind == "prompt" or kind == "job" and ident.endswith("/prompt"):
        return f"job:{ident.removesuffix('/prompt')}"
    if kind == "take" and "/" not in ident:
        return f"job:{ident}"
    return f"{kind}:{ident}"


def _in_first(data):
    """fn(a thread key) -> the key in the name its person or place had first: what is kept finds it whatever it is called later."""
    first = idents.in_first(data)
    return lambda key: first(key) if idents.KEYED.fullmatch(key) else key


def the_film(data) -> str | None:
    films = data.get("films") or []
    return films[0]["id"] if len(films) == 1 else None


def _place(data, c: dict, save: dict, films: dict) -> tuple[str, int, list[str], bool]:
    """(the thing a record is of, how much of its path names it, the things around it, it goes along with another record)."""
    found = fp.items_changed(data, c, films)
    p = c["path"]
    if p[0] == "films" and p[2:3] == ["cuts"] and p[4:5] == ["pieces"] and len(p) == 6:  # a shot that came or went took its place in the cut along
        shot = (c.get("after") or c.get("before") or {}).get("shot")
        if shot and any(x["path"][0] == "scenes" and x["path"][2:] == ["shots", shot] for x in save["changes"]):
            return f"shot:{shot}", 4, list(found), True
    key = max(reversed(list(found)), key=found.get)
    depth = found[key]
    if key.startswith("timeline:"):
        key = "scene:" + key.partition(":")[2]
    if key in fp.FILM_KINDS and (one := the_film(data)):
        key = f"film:{one}/{key}"
    return key, depth, [k for k in found if k != key], False


def _inside(entry) -> list[str]:
    """The codes of the things a whole entry holds."""
    return [str(x["id"]) for k in ("shots", "jobs") for x in (entry.get(k) if isinstance(entry, dict) else None) or [] if isinstance(x, dict) and x.get("id")]


def in_turn(saves: list[dict], since: int | None, until: int | None = None, after: str | None = None, before: str | None = None) -> list[dict]:
    """The saves (fp.history) of the time of one turn, oldest first: those numbered after `since` up to `until`, and dated within it. A turn
    from before its numbers were kept has its time alone. Its own are those that its assistant signed; another program that signs with the
    same name meanwhile cannot be told apart, because the ledger notes who saved, not from which conversation."""
    return [s for s in reversed(saves) if s["n"] is not None and s["changes"] and (since is None or since < s["n"]) and (until is None or s["n"] <= until)
            and (not after or str(s["date"]) >= after[:19]) and (not before or str(s["date"])[:19] <= before[:19])]


def rows_of(data: dict, saves: list[dict], tell) -> list[dict]:
    """One row for each thing the saves (oldest first) changed: {item, is?, fields: [{field, before, after}], saves: [their numbers]} and what
    pair reads. Values are whole; two saves of one field are its first before and its last after. tell: how the desk says a record
    (told: its place and sides as people read them; words: (field, before, after) of its own, or None)."""
    films = {sc["id"]: sc.get("film") for sc in data["scenes"]}
    rows: dict[str, SimpleNamespace] = {}
    for s in saves:
        for c in s["changes"]:
            if "sources" in c["path"][5:]:  # what a version is made from: the version is what it was
                continue
            item, depth, around, along = _place(data, c, s, films)
            r = rows.setdefault(item, SimpleNamespace(saves=[], fields={}, whole=[], names=set(), around=set()))
            r.saves += [s["n"]] if s["n"] not in r.saves else []
            r.around |= set(around)
            p = c["path"]
            whole = not along and len(p) == depth and p[0] not in ("names", "artifacts") and ("before" in c) != ("after" in c)
            if whole:
                r.whole.append("after" in c)
                r.names |= set(_inside(c.get("after") or c.get("before")))
            if p[0] == "names" and p[2:] == ["name"]:
                r.names.add(f"{item.partition(':')[0]}:{c.get('before')}")
            if p[0] in ENTRIES and len(p) > 1:
                r.names.add(f"{ENTRIES[p[0]]}:{p[1]}")
            told = {**c, **tell.told(c)}
            for name, before, after, by_the_way in _fields(told["path"], told.get("depth", depth), told, s, tell):
                by_the_way = by_the_way or along or p[0] == "names" and p[2:] != ["name"]
                f = r.fields.get(name)
                if f is None:
                    r.fields[name] = [before, after, by_the_way]
                elif "cut" in c:  # a part of a list: each save has its own part
                    f[0], f[1] = ([*(had if isinstance(had, list) else []), *its] for had, its in ((f[0], before), (f[1], after)))
                else:
                    f[1], f[2] = after, f[2] and by_the_way
    out = []
    for item, r in rows.items():
        said = [(k, value_of(b), value_of(a), along) for k, (b, a, along) in r.fields.items() if b != a]
        told_ = [x for x in said if not x[3] and x[1] != x[2]] or [x for x in said if x[1] != x[2]]
        came, went = bool(r.whole) and r.whole[0], bool(r.whole) and not r.whole[-1]
        is_ = "passed" if came and went else "added" if came else "removed" if went else "" if told_ or said else "back"
        out.append({"item": item, **({"is": is_} if is_ else {}), "fields": [{"field": k, "before": b, "after": a} for k, b, a, _ in told_],
                    "saves": r.saves, "names": r.names, "around": r.around})
    return out


def touched(data: dict, saves: list[dict]) -> set[str]:
    """Every thing the saves say something of, and all it is in, as keys are compared."""
    films, one = {sc["id"]: sc.get("film") for sc in data["scenes"]}, the_film(data)
    return {plain(k, one) for s in saves for c in s["changes"] for k in fp.items_changed(data, c, films)}


def pair(data: dict, rows: list[dict], whys: list[tuple[str, str]]) -> tuple[list[dict], list[str]]:
    """([{item, why}] for the reasons that go with a row, as they are kept (_in_first), the keys of those that go with none). A key goes with the row of the thing it names;
    else, where that is one row alone, with that of a name it had, of what is in it, or of the only thing in it that changed."""
    one = the_film(data)
    own = {plain(r["item"], one): r for r in rows}
    ways: list[dict] = [{}, {}]
    for r in rows:
        ident = r["item"].partition(":")[2]
        for way, names in zip(ways, ([ident, *r["names"], *(f"{k}:{x}" for x in r["names"] if ":" not in x for k in ("shot", "job"))], r["around"] - {"project"})):
            for x in names:
                way.setdefault(plain(x, one), []).append(r)
    said: dict[str, list] = {}
    rest = []
    for key, why in whys:
        name = plain(key, one)
        hit = own.get(name) or next((found[0] if len(found) == 1 else None for way in ways if (found := way.get(name))), None)
        if hit is None:
            rest.append(key)
        elif why not in said.setdefault(hit["item"], []):
            said[hit["item"]].append(why)
    first = _in_first(data)
    return [{"item": first(k), "why": " ".join(v)} for k, v in said.items()], list(dict.fromkeys(rest))


def with_undo(L, rows: list[dict], saves: list[dict], used) -> list[dict]:
    """used: fn() -> fp.run_used(L), asked once for many turns. The rows as a page has them: `undo`, the numbers of their saves that stand, or `undo_off`, why there is no Undo, as things are now."""
    by_n, out = {s["n"]: s for s in saves}, []
    for r in rows:
        left = [n for n in r["saves"] if not by_n[n]["reverted_by"]]
        why = next((w for n in left if (w := fp.on_record(L, by_n[n], used()))), None) if left else UNDONE
        out.append({**{k: v for k, v in r.items() if k not in ("saves", "names", "around")}, "undo": left, **({"undo_off": why} if why else {})})
    return out


def last_n(data: dict) -> int:
    return max((e["n"] for e in data["log"] if type(e.get("n")) is int), default=0)


def changes_of(L, saves: list[dict], x: dict, after: str | None, tell, used) -> dict:
    """What the page is given of one turn's changes: {changes, said_only, said_loose}. x: the turn's kept line: role, span, reasons, said_only
    (their shapes checked: server.turn_view), at."""
    since, until = x.get("span") or (None, None)
    whole = in_turn(saves, since, until, after, x.get("at"))
    rows = rows_of(L.data, [s for s in whole if s["by"] == x["role"]], tell)
    first, one, films = _in_first(L.data), the_film(L.data), {sc["id"]: sc.get("film") for sc in L.data["scenes"]}
    at = lambda key: plain(first(key), one)  # noqa: E731
    why = {plain(r["item"], one): r["why"] for r in x.get("reasons") or []}  # kept in first names
    yours = {plain(_place(L.data, c, s, films)[0], one) for s in whole if not assistants.is_one(s["by"]) for c in s["changes"]}
    for r in rows:
        r |= {**({"why": why.pop(at(r["item"]))} if at(r["item"]) in why else {}), **({"yours": True} if plain(r["item"], one) in yours else {})}
    names = [*(x.get("said_only") or []), *(idents.key_now(L.data, r["item"]) for r in x.get("reasons") or [] if plain(r["item"], one) in why)]
    there = touched(L.data, whole) if names else set()
    loose = [k for k in names if plain(k, one) in there]
    return {"changes": with_undo(L, rows, saves, used), "said_only": [k for k in names if k not in loose], "said_loose": loose}
