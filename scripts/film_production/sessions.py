"""A game session's notes in a world: the films and scenes drafted from them, and the change to the campaign file drafted
from the same text. fp.py hands its functions in (fp session); nothing here is a verdict.

In the ledger: "sessions": [{"id": "n001", "title", "path" (the notes as pasted), "sha1", "bytes", "date", "by",
  "candidates": [{"id": "c01", "is": "film", "title", "about", "why", "strong", "said" (what the notes say, nothing else),
                  "added" (lines the writer made up), "state": waiting | accepted | struck, "made": "f02"},
                 {"id": "c02", "is": "scene", "of": "c01" or "film": "f01", "title", "about", ..., "state", "made": "s03"}],
  "campaign": [{"id": "001", "from" (the campaign file), "was": {path, sha1, bytes} (it as it was, byte for byte), "new":
                {path, and sha1 and bytes once it is handed in}, "date", "struck", "written": {"at", "sha1"}}]}]
What was made from candidates names its fields that hold the notes' words, "from_notes": ["about", "background", "title"],
until the director writes them by hand. outgoing gives the ledger as another service may read it, and has_notes_words says
whether a text holds words of the notes: whatever builds a text for one goes through them.
The campaign file is outside the world and is the director's: it is read to make "was", and written by _write alone (and
by fp revert of that write, and _mend), from Ledger.save, which keeps a copy of it first. While it is written the ledger
holds "campaign_open": {"n": the change it belongs to, "from", "old", "new" (sha1 of the file before and after), "kept":
[the kept folder, the file in it that holds the text from before], "back": it puts such a text back}."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple

FOLDER = "sessions"
ROUTINES = ("films-from-notes", "campaign-from-notes")
NOTES_MAX = 200_000  # characters
SAID_MAX = 4000  # what the notes say of one candidate
MOST = 40  # candidates in one draft
CAMPAIGN_BYTES = 1_000_000
CAMPAIGN_EXT = (".md", ".txt")
FORM = ("## Film: <title>, then Strength: strong or weaker, Why: <the turn, and what is seen>, About: <one or two sentences>; "
        "## In film <id> for a film that is there; under either, ### Scene: <name>, then Purpose: <one sentence> and, in a film "
        "that is there, Strength; other lines are what the notes say; Added: <a line they do not hold>")

CHANGED = "The campaign file changed since this change was drafted, so it is not written over. Draft it again."
SETTLED = "This list was saved or drafted again while it was open here. Read it again, then press."
CHANGED_UNDO = "The campaign file was changed since, so it is left as it is."
NOT_WRITTEN = ("The campaign file cannot be written now: it is read only, open in another program, or the disk is full. "
               "Nothing was changed.")
NOT_SAVED = "This could not be saved, so the campaign file was not written. The disk may be full. Nothing was changed."
OPEN = "campaign_open"  # the ledger's key while the campaign file is written
DIRECTORS = {"settle": "accepting and striking films and scenes from session notes", "write": "writing the campaign file",
             "strike": "striking a change to the campaign file", "remove": "removing session notes",
             "mend": "settling a write of the campaign file that was cut short"}  # refused to a turn

FILM = re.compile(r"^##\s+Film:\s*(.*?)\s*$", re.I)
INTO = re.compile(r"^##\s+In film\s+(f\d+)\b.*$", re.I)
SCENE = re.compile(r"^###\s+Scene:\s*(.*?)\s*$", re.I)
HEADING = re.compile(r"^#{1,6}\s")
KEYS = {"film": re.compile(r"^(About|Why|Strength|Added):\s*(.*?)\s*$", re.I),
        "scene": re.compile(r"^(Purpose|Why|Strength|Added):\s*(.*?)\s*$", re.I)}
MARKED = re.compile(r"\s*\[added\]\s*", re.I)  # the mark other drafts give a line of their own; here such a line stands apart


# --------------------------------------------------------------------------- reading what the ledger holds
def _dicts(x) -> list[dict]:
    return [e for e in x if isinstance(e, dict) and isinstance(e.get("id"), str)] if isinstance(x, list) else []


def candidates(s: dict) -> list[dict]:
    return [c for c in _dicts(s.get("candidates")) if c.get("is") in ("film", "scene")
            and all(isinstance(c.get(k), str) for k in ("title", "about", "state"))]


def waiting(s: dict) -> list[dict]:
    return [c for c in candidates(s) if c.get("state") == "waiting"]


def last_campaign(s: dict) -> dict | None:
    """The newest change drafted for the campaign file."""
    return next((c for c in reversed(_dicts(s.get("campaign"))) if all(
        isinstance(c.get(k), dict) and isinstance(c[k].get("path"), str) for k in ("was", "new"))), None)


def is_open(c: dict | None) -> bool:
    return c is not None and not c.get("written") and not c.get("struck")


def mark(c: dict) -> str:
    """What names a drafted change with the text it was made from: what the director's press carries."""
    return _sha(f"{c['id']} {c['was'].get('sha1')} {c['new'].get('sha1')}".encode("utf-8"))


def _sha(raw: bytes) -> str:
    return hashlib.sha1(raw).hexdigest()


# --------------------------------------------------------------------------- the form of a draft, and the text of a file
def parse(text: str) -> list[dict]:
    """The films and scenes of a draft (FORM), in its order: [{"is", "title", "about", "why", "strong", "said", "added", "of":
    the place of its film in the list, or "film": an id}]. Raises ValueError with one sentence."""
    out: list[dict] = []
    film: dict | None = None  # what a scene heading belongs to: {"of": place} or {"film": id}
    here: dict | None = None
    lost = []  # the lines that belong to nothing
    for n, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        new = FILM.match(line)
        into, scene = INTO.match(line), SCENE.match(line)
        if new or scene:
            if scene and film is None:
                raise ValueError(f"Line {n}: a scene stands under no film.")
            here = {"is": "film" if new else "scene", "title": MARKED.sub(" ", (new or scene)[1]).strip(), "about": "", "why": "",
                    "strong": None, "said": [], "added": [], **({} if new else film)}
            if not here["title"]:
                raise ValueError(f"Line {n}: the {here['is']} has no name.")
            if new:
                film = {"of": len(out)}
            out.append(here)
        elif into:
            film, here = {"film": into[1].lower()}, None
        elif HEADING.match(line) or here is None and line.strip():
            lost.append(n)
        elif here is not None:
            key = KEYS[here["is"]].match(line)
            k, words = (key[1].lower(), MARKED.sub(" ", key[2]).strip()) if key else ("", "")
            if k == "strength" and here["strong"] is None:
                if words.lower().rstrip(".") not in ("strong", "weaker"):
                    raise ValueError(f"Line {n}: Strength is strong or weaker.")
                here["strong"] = words.lower().startswith("strong")
            elif k == "added" or not key and MARKED.search(line):
                here["added"].append(words if key else MARKED.sub(" ", line).strip())
            elif k in ("about", "purpose") and not here["about"]:
                here["about"] = words
            elif k == "why" and not here["why"]:
                here["why"] = words
            else:
                here["said"].append(line)
    if lost:
        some = ", ".join(map(str, lost[:10])) + (f" and {len(lost) - 10} more" if len(lost) > 10 else "")
        raise ValueError(f"Not understood: line {some}." if len(lost) == 1 else f"Not understood: lines {some}.")
    for x in out:
        x["said"] = re.sub(r"\n{3,}", "\n\n", "\n".join(x["said"]).strip())
        x["added"] = "\n".join(a for a in x["added"] if a)
        if x["strong"] is None and "of" in x:
            x["strong"] = out[x["of"]]["strong"]  # a scene is as strong as its film when nothing else is said,
        if "of" in x and not out[x["of"]]["strong"]:
            x["strong"] = False  # and never ticked without it
        for k, name in (("about", "About" if x["is"] == "film" else "Purpose"), *((("why", "Why"),) if x["is"] == "film" else ())):
            if not x[k]:
                raise ValueError(f"The {x['is']} {x['title']} has no {name} line.")
        if x["strong"] is None:
            raise ValueError(f"The {x['is']} {x['title']} has no Strength line.")
    if not out:
        raise ValueError("There is no film and no scene in this draft.")
    return out


def _lines(text: str) -> list[tuple[str, str]]:
    """[(a line, how it ends)]; the last one ends with nothing."""
    *rows, last = text.split("\n")
    return [(x.rstrip("\r"), "\r" * (len(x) - len(x.rstrip("\r"))) + "\n") for x in rows] + [(last, "")]


def words(raw: bytes) -> str:
    """A text file's words with one kind of line end and no byte order mark; UnicodeDecodeError when it is not UTF-8. Done twice
    it gives the same, whatever stood before a line end: a draft is read back as it was handed out."""
    return "".join(x + e[-1:] for x, e in _lines(raw.decode("utf-8-sig")))


def same(a: str, b: str) -> bool:
    return a.rstrip("\n") == b.rstrip("\n")


def as_it_was_kept(raw: bytes, new: str) -> bytes:
    """The new words as the file raw keeps its own: its byte order mark, the line end of every line that stays (the most
    used one for the others) and its blank lines at the end."""
    old = _lines(raw.decode("utf-8-sig"))
    ends = [e for _, e in old if e]
    usual = Counter(ends).most_common(1)[0][0] if ends else "\n"
    was = [x for x, _ in old]
    tail = len(old) - len("\n".join(was).rstrip("\n").split("\n"))
    fresh = new.rstrip("\n").split("\n") + [""] * tail
    out = [[x, usual] for x in fresh]
    if len(set(ends)) > 1:  # only then does it matter which line is which; what is alike at both ends needs no search
        most = min(len(was), len(fresh))
        top = next((i for i in range(most) if was[i] != fresh[i]), most)
        end = next((i for i in range(most - top) if was[-1 - i] != fresh[-1 - i]), most - top)
        middle = SequenceMatcher(None, was[top:len(was) - end], fresh[top:len(fresh) - end]).get_matching_blocks()
        for a, b, n in ((0, 0, top), *((top + a, top + b, n) for a, b, n in middle), (len(was) - end, len(fresh) - end, end)):
            for i in range(n):
                out[b + i][1] = old[a + i][1] or usual
    out[-1][1] = ""
    return (b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b"") + "".join(x + e for x, e in out).encode("utf-8")


# --------------------------------------------------------------------------- the campaign file
def read_file(fp, path: Path) -> bytes:
    try:
        raw = path.read_bytes()
        words(raw)
    except UnicodeDecodeError:
        raise fp.refusal("The campaign file is not UTF-8 text, so it is left alone. Save it as UTF-8 first.")
    except OSError:
        raise fp.refusal("The campaign file cannot be read. It may be open in another program.")
    return raw


def read_campaign(fp, L) -> tuple[Path, bytes]:
    """The world's campaign file as it is now, or a refusal."""
    value = fp.campaign_file(L.data)
    if not value:
        raise fp.refusal("No campaign file is set for this world.")
    check_whole(fp, L)
    path = fp.check_campaign_file(L, value)
    return path, read_file(fp, path)


def check_write(fp, L, s: dict) -> tuple[Path, bytes, str]:
    """The change that may be written to the campaign file now: (the file, what it holds, the new words), or a refusal.
    The page asks the same before it offers the press."""
    c = last_campaign(s)
    if not is_open(c) or not c["new"].get("sha1"):
        raise fp.refusal("There is no drafted change to write.")
    path, raw = read_campaign(fp, L)
    if fp.posix(path) != c.get("from"):
        raise fp.refusal("The Campaign file setting names another file since this was drafted. Draft it again.")
    if _sha(raw) != c["was"].get("sha1"):
        raise fp.refusal(CHANGED)
    try:
        new = fp.abs_path(L, c["new"]["path"]).read_bytes()
    except OSError:
        raise fp.refusal("The drafted text is not there any more. Draft it again.")
    if _sha(new) != c["new"]["sha1"]:
        raise fp.refusal("This draft was edited after Claude finished it, so it is not written. Draft it again.")
    return path, raw, words(new)


def undo_write(fp, L, save: dict, change: dict) -> Outside | None:
    """For fp revert, of a change of the ledger that was a write of the campaign file (or the undo of one): the write
    that takes it back. None for any other change; a refusal when they cannot go back."""
    p = change["path"]
    if p[:1] != ["sessions"] or p[2:3] != ["campaign"] or p[4:] != ["written"]:
        return None
    c = next((c for s in _dicts(L.data.get("sessions")) if s["id"] == p[1] for c in _dicts(s.get("campaign"))
              if c["id"] == p[3]), None)
    if c is None:
        raise fp.refusal("The session notes this was written from were removed since.")
    kept = L.kept_copy(save, c.get("from"))
    if kept is None:
        raise fp.refusal("No copy of the campaign file from before this is kept any more, so it cannot be undone here.")
    path, raw = read_campaign(fp, L)
    if fp.posix(path) != c.get("from"):
        raise fp.refusal("The world's campaign file is another one now, so the earlier one is left alone.")
    then = change["after"].get("sha1") if isinstance(change.get("after"), dict) else c["was"].get("sha1")
    if _sha(raw) != then:
        raise fp.refusal(CHANGED_UNDO)
    return Outside(c["from"], path, raw, kept.read_bytes(), CHANGED_UNDO)


# --------------------------------------------------------------------------- the write itself, and one that is cut short
class Outside(NamedTuple):
    """A write of the campaign file, for Ledger.save."""
    path: str  # as the ledger has it
    file: Path
    was: bytes  # what it must hold still
    new: bytes
    changed: str  # the refusal when it holds something else
    kept: list | None = None  # for a text put back after a write that was cut short: the copy it comes from


class CutShort(Exception):
    """The campaign file holds neither the text from before nor the new one: what the director is told."""


def ready(fp, L, o: Outside) -> bytes:
    """Before anything is touched: may the file be written? The ledger's own bytes, to put back when the write does not
    begin."""
    try:
        fp.files_.check_writable(o.file)
        return L.path.read_bytes()
    except OSError:
        raise fp.refusal(NOT_WRITTEN)


def open_mark(fp, L, o: Outside, kept: Path, n: int) -> None:
    """Note in the ledger what is about to be written, once the copy is known to hold what was read."""
    row = next(x for x in json.loads((kept / fp.backups.FACTS).read_text(encoding="utf-8"))["files"] if x["path"] == o.path)
    if row["kept"] is None or (kept / row["kept"]).read_bytes() != o.was:
        raise fp.refusal(o.changed)
    L.data[OPEN] = {"n": n, "from": o.path, "old": _sha(o.was), "new": _sha(o.new), "back": o.kept is not None,
                    "kept": o.kept or [kept.name, row["kept"]]}


def write_over(fp, L, o: Outside, ledger_was: bytes) -> None:
    """Write the file in place (files.write_over). When it does not begin, or is put back whole, the ledger is what it was
    before and the refusal says that nothing changed."""
    try:
        if fp.files_.write_over(o.file, o.was, o.new):
            return
        why = o.changed
    except fp.files_.HalfWritten:
        raise CutShort(_cut_words(fp, L, L.data[OPEN], "neither"))
    except OSError:
        why = NOT_WRITTEN
    try:
        fp.files_.swap_in(L.path, ledger_was)
    except OSError:
        raise CutShort(why)  # the file is as it was; the open mark says so at the next look
    raise fp.refusal(why)


def _open(L) -> dict | None:
    m = L.data.get(OPEN)
    ok = (isinstance(m, dict) and type(m.get("n")) is int and all(isinstance(m.get(k), str) for k in ("from", "old", "new"))
          and isinstance(m.get("kept"), list) and len(m["kept"]) == 2 and all(isinstance(x, str) for x in m["kept"]))
    return m if ok else None


def needed(data: dict) -> str | None:
    """The kept folder a write that is not settled names: it is not emptied."""
    m = data.get(OPEN)
    return m["kept"][0] if isinstance(m, dict) and isinstance(m.get("kept"), list) and m["kept"] else None


def _stands(fp, L, m: dict) -> str:
    """What the file of an open write holds: "new", "old", "neither", or "unread" when that cannot be told now."""
    f = fp.files_.near_path(Path(m["from"]))
    try:
        got = _sha(f.read_bytes()) if f is not None else None
    except OSError:
        got = None
    return "unread" if got is None else "new" if got == m["new"] else "old" if got == m["old"] and not m.get("back") else "neither"


def _cut_words(fp, L, m: dict, stands: str) -> str:
    return ("Writing the campaign file was cut short, and " + (
        "the file cannot be read now" if stands == "unread" else "it holds neither the text from before nor the whole new one")
        + f". The text from before is kept in {fp.backups.PLACE}/{L.dir.resolve().name}/removed/{'/'.join(m['kept'])}.")


def cut(fp, L) -> str | None:
    """What the director is told of a write that was cut short, or None: there is none, or the file is whole."""
    m = _open(L)
    s = _stands(fp, L, m) if m else ""
    return _cut_words(fp, L, m, s) if s in ("neither", "unread") else None


def check_whole(fp, L) -> None:
    why = cut(fp, L)
    if why:
        raise fp.refusal(why)


def mend(fp, L) -> None:
    """Settle an open write that needs nobody: a file that holds the new text was written, one that holds the text from
    before was not, and the change that said so is taken back. Any other is the director's (_mend)."""
    m = _open(L)
    s = _stands(fp, L, m) if m else ""
    if s == "new":
        del L.data[OPEN]
        L.save()
    elif s == "old":
        reverts = _take_back(fp, L, m)
        del L.data[OPEN]
        L.save("Writing the campaign file was cut short before it began, so nothing in it changed", reverts=reverts)


def _take_back(fp, L, m: dict) -> int | None:
    """Put back what the change of an open write says in the ledger: its number, or None when that changed since."""
    save, data = next((x for x in fp.history(L.data) if x["n"] == m["n"]), None), copy.deepcopy(L.data)
    try:
        fp.changes.put_back(data, save["changes"] if save else [])
    except fp.changes.ChangedSince:
        return None
    L.data = data
    return m["n"] if save else None


def _mend(fp, L, a) -> int:
    """After a write that was cut short: put the text from before back (what the file holds now is kept first), or leave the
    file as it is."""
    m = _open(L)
    if a.how is None:
        print("campaign file: " + (cut(fp, L) or "no write is open"))
        return 0
    if m is None:
        raise fp.refusal("The campaign file is whole: there is nothing to put right.")
    if a.how == "leave":
        del L.data[OPEN]
        L.save("The campaign file left as it is, after a write that was cut short")
        print("the campaign file is left as it is")
        return 0
    file = fp.files_.near_path(Path(m["from"]))
    try:
        text = (fp.backups.home(L.dir) / "removed" / m["kept"][0] / m["kept"][1]).read_bytes()
    except OSError:
        raise fp.refusal("The copy of the text from before is not there any more.")
    try:
        now = file.read_bytes()
    except (OSError, AttributeError):
        raise fp.refusal("The campaign file cannot be read now, so nothing was put back.")
    L.save("The campaign file put back as it was, after a write that was cut short",
           reverts=None if m.get("back") else _take_back(fp, L, m),
           outside=Outside(m["from"], file, now, text, CHANGED_UNDO, m["kept"]))
    print("the campaign file is as it was before")
    return 0


# --------------------------------------------------------------------------- what may leave this PC
def from_notes(entry: dict, *fields: str) -> None:
    if marked := sorted({*(entry.get("from_notes") or []), *(f for f in fields if entry.get(f))}):
        entry["from_notes"] = marked


def by_hand(entry: dict, field: str, words, who: str) -> None:
    """The field is about to hold these words: when the director wrote them they are theirs now. A turn's edit, or a form
    saved with the field as it was, leaves the mark."""
    if who != "director" or entry.get(field) == words:
        return
    if field in _marked(entry):
        entry["from_notes"] = [x for x in entry["from_notes"] if x != field]
        if not entry["from_notes"]:
            del entry["from_notes"]
    if field in _built(entry):
        entry[BUILT] = {k: v for k, v in entry[BUILT].items() if k != field}
        if not entry[BUILT]:
            del entry[BUILT]


BUILT = "built_from"  # on an entry: {a field: [the path of each field its words were put together from]}


def built(fp, data: dict, entry: dict, field: str, paths: list[list[str]]) -> None:
    """The field's words were just put together from those of other fields (a picture's prompt from its cast's descriptions):
    it carries their mark, and in a world with session notes it names them, so that retelling can ask who wrote them."""
    said = [list(map(str, p)) for p in paths if isinstance(x := fp.changes.at(data, p), str) and x.strip()]
    if any(p[-1] in _marked(fp.changes.at(data, p[:-1])) for p in said):
        from_notes(entry, field)
    if said and has_notes(data):
        entry[BUILT] = {**_built(entry), field: said}


def mark_of(entry: dict, field: str) -> dict:
    """The field's mark for a copy of its words elsewhere: {"from_notes": [field]}, or {}."""
    return {"from_notes": [field]} if field in _marked(entry) else {}


def _built(entry) -> dict:
    return entry[BUILT] if isinstance(entry, dict) and isinstance(entry.get(BUILT), dict) else {}


def has_notes(data: dict) -> bool:
    """Whether the world has or had session notes."""
    return bool(data.get("sessions_seq") or data.get("sessions"))


NAMES = ("title", "name")  # what a film or a scene is called by


def _marked(entry) -> list:
    return entry["from_notes"] if isinstance(entry, dict) and isinstance(entry.get("from_notes"), list) else []


def may_leave(entry: dict, field: str) -> str:
    """The words of a field of any ledger entry that may be sent to another service. Of words that came from session notes:
    "", and for the name of a film or a scene its id."""
    words = entry.get(field)
    if not isinstance(words, str) or field not in _marked(entry):
        return words if isinstance(words, str) else ""
    return str(entry.get("id") or "") if field in NAMES else ""


def outgoing(fp, L):
    """The ledger as another service may read it: a copy, never saved, every text of every entry by may_leave, without the
    session notes and the campaign file. Beside data it has `clean`, which any text goes through that is put together from it or
    from a file (cleaner; `unnamed` for a name alone), `withheld` (what stays here of what a text is about, a list in words)
    and `flags_left`, how many flags are out of it: Claude's own, filed since the world has session notes, since it may have
    written them from those. `retells` (retelling) and `retold` (retold_in) tell what goes and may retell the notes."""
    def copied(x):
        if isinstance(x, dict):
            new = {k: may_leave(x, k) if isinstance(v, str) else copied(v) for k, v in x.items()}
            if "prompt" in _marked(x):  # a picture's prompt stands beside itself once more: in its fields, in its recipe
                new.pop("prompt_fields", None)
                if isinstance(new.get("recipe"), dict) and isinstance(new["recipe"].get("prompts"), dict):
                    new["recipe"]["prompts"]["positive"] = ""
            return new
        return [copied(v) for v in x] if isinstance(x, list) else x
    out = copy.copy(L)
    out.data = copied(L.data)
    for k in ("sessions", "campaign_file", OPEN):
        out.data.pop(k, None)
    flags, first = _dicts(L.data.get("flags")), _first_notes(L.data)
    since = "" if first is None else str(L.data["log"][first].get("date") or "")
    stay = [bool(L.data.get("sessions_seq")) and x.get("by") == "claude" and str(x.get("date") or "") >= since for x in flags]
    if "flags" in out.data:
        out.data["flags"] = copied([x for x, held in zip(flags, stay) if not held])
    out.flags_left = sum(held and x.get("state") in ("open", "task") for x, held in zip(flags, stay))
    out.unnamed, out.clean = unnamer(L.data), cleaner(fp, L)
    held = [x["id"] for x in _entries(L.data) if {*NAMES, "about", "background", "purpose"} & set(_marked(x))]
    said = list(_held_words(L.data))

    def withheld(text: str) -> list[str]:
        def named(x):
            return re.search(rf"(?<!\w){re.escape(x)}(?!\w)", text)
        ids = [x for x in held if named(x)]
        return ([f"what comes from your session notes in {', '.join(ids)}: the words are left out, the id stands for the name"]
                if ids else []) + [f"{what}, which comes from your session notes" for name, what in said if named(name)] + passages(text)
    out.withheld = withheld
    out.retells = retelling(fp, L)
    out.retold = lambda text: retold_in(out, text)

    def retells_new(entry: dict, field: str) -> bool:
        """For words of a library entry that may not be saved yet: then as the fields they were put together from."""
        path = ["library", str(entry.get("id")), field]
        return any(map(out.retells, [path] if fp.changes.at(L.data, path) == entry.get(field) else _built(entry).get(field, [])))
    out.retells_new = retells_new
    return out


def _held_words(data: dict):
    """(what a text names it by, what it is called) of each description and prompt that came from session notes."""
    for book in ("cast", "locations"):
        for name, e in (data["bible"].get(book) or {}).items():
            if "about" in _marked(e):
                yield name, f"the description of {name}"
    for e in _dicts(data.get("library")):
        for k, what in (("about", "description"), ("prompt", "prompt")):
            if k in _marked(e) or k == "prompt" and "prompt" in _marked(e.get("made_with")):
                yield e["id"], f"the {what} of {e['id']}"


RETOLD = "Written after your session notes: it may retell them."  # beside a text in a list of what goes; it stops nothing
ACCEPTING = re.compile(r"(?:From v\d+|What the draft assumed): (?:\d+ accepted(?:, \d+ struck)?|\d+ struck)")  # server.text_settle


def retelling(fp, L):
    """fn(path, version=None, until=None) -> whether the words there may retell the session notes: written since the world has
    notes, and not by the director, or nobody can tell by whom. path: the keys down to a field or a version (changes.py). Read
    off the log, which has who made each change: the last one to these words decides. One that was undone does not count, nor
    does accepting or striking what a draft assumed, which writes no words. What a press of the director's put together from other
    fields (built), and the prompt a picture was made with, are as those words were then: until, a place in the log."""
    if not has_notes(L.data):
        return lambda path, version=None, until=None: False
    log, first = L.data["log"], _first_notes(L.data)
    touched: dict[tuple, list] = {}  # the path of a change -> [(place in the log, its entry, the change)]
    for i, e in enumerate(log):
        for c in e.get("changes") or []:
            touched.setdefault(tuple(map(str, c["path"])), []).append((i, e, c))

    def last(path: tuple, until: int | None) -> tuple[int, str | None, dict] | None:
        """(place in the log, who, the change) of the last one that stands."""
        found = [(i, e, c) for n in range(1, len(path) + 1) for i, e, c in touched.get(path[:n], ())
                 if "cut" not in c and (n == len(path) or fp.changes.at(c.get("after", c.get("before")), path[n:]) is not fp.changes.MISSING)]
        stands, undone = {}, {}
        for i, e, c in sorted(found + [(i, e, c) for i, e, c in touched.get((*path, "sha1"), ())], key=lambda x: x[0]):
            was = e.get("reverts")
            if until is not None and i > until:
                break
            if was is not None:
                if was in stands:
                    undone[e.get("n")] = was, stands.pop(was)
                elif was in undone:
                    n, act = undone.pop(was)
                    stands[n] = act
            elif "after" in c and not any(ACCEPTING.fullmatch(str(x.get("text"))) for k in e["changes"] if k["path"] == [*path, "notes"]
                                          for x in k.get("after") or []):
                copied = any(isinstance(k.get("after"), dict) and k["after"].get("forked_from") for k in e["changes"])  # a variant
                stands[e.get("n")] = i, None if copied else e.get("by"), c
        return max(stands.values(), key=lambda x: x[0], default=None)

    def sources(path: tuple, until: int) -> list:
        """What the words at a path were put together from (built), as it was then."""
        at = (*path[:-1], BUILT, path[-1])
        found = [(i, at[n:], c) for n in range(1, len(at) + 1) for i, _, c in touched.get(at[:n], ()) if i <= until]
        if not found:
            return []
        _, rest, c = max(found, key=lambda x: x[0])
        said = fp.changes.at(L.data, at) if "cut" in c else fp.changes.at(c["after"], rest) if "after" in c else None
        return [p for p in said if isinstance(p, list)] if isinstance(said, list) else []

    def retells(path, version: dict | None = None, until: int | None = None) -> bool:
        path = tuple(map(str, path))
        if version:
            f = fp.abs_path(L, version["path"])
            if f.is_file() and fp.facts(f)[0] != version.get("sha1"):  # written over, and the ledger does not know by whom
                return first is None or datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ") >= str(log[first].get("date") or "")
        act = last(path, until)
        if "made_with" in path and act is not None and first is not None:
            entry, made = (x if isinstance(x, dict) else {} for x in (
                fp.changes.at(L.data, path[:2]), fp.changes.at(L.data, path[:path.index("made_with") + 1])))
            pick = made["start"].get("of") if isinstance(made.get("start"), dict) else fp.pictures.in_use(entry) if path[2] == "made_with" else None
            return act[0] >= first and (bool(made.get("changed")) or retells(  # one like another, or kept, has the words of that one
                (*path[:2], "candidates", pick, *path[path.index("made_with"):]) if pick else (*path[:2], "prompt"), until=act[0]))
        if act is None:
            return first is None or bool(version) and str(version.get("date") or "") > str(log[first].get("date") or "")
        if first is not None and act[0] < first:
            return False
        up = version and version.get("parent")
        if up and act[1] == "director" and ACCEPTING.fullmatch(version.get("note") or ""):
            return retells((*path[:-1], up))
        return act[1] != "director" or any(
            retells(p, until=act[0] - (tuple(p) == path)) for p in sources(path, act[0]))
    return retells


def _first_notes(data: dict) -> int | None:
    """The place in the log of the world's first session notes; None when the log does not have it."""
    return next((i for i, e in enumerate(data["log"]) for c in e.get("changes") or [] if c["path"][0] == "sessions" and "after" in c), None)


def version_path(data: dict, kind_type: str, owner: dict, kind: str, version: dict) -> list[str]:
    """The path of a text's version in the ledger."""
    if kind_type == "job":
        scene = next((s["id"] for s in data["scenes"] if any(j is owner or j["id"] == owner["id"] for j in s["jobs"])), "")
        return ["scenes", scene, "jobs", owner["id"], "prompt", "versions", version["v"]]
    top = {"film": ["films", owner.get("id")], "scene": ["scenes", owner.get("id")]}.get(kind_type, [])
    return [*top, *([] if kind == "plan" else ["artifacts"]), kind, "versions", version["v"]]


def texts_retelling(fp, L, film: dict) -> int:
    """How many of a film's texts in use may retell the session notes: its idea and script, its scenes' beats and plans and
    their jobs' prompts."""
    retells = retelling(fp, L)
    slots = [("film", film, k) for k in fp.FILM_KINDS]
    for sc in fp.film_scenes(L.data, film):
        slots += [("scene", sc, "beats"), ("scene", sc, "plan"), *(("job", jb, "prompt") for jb in sc["jobs"])]
    return sum(retells(version_path(L.data, *s, cur), cur) for s in slots if (cur := fp.current(fp.slot(*s))))


def _fields(data: dict):
    """(what it is called, its path, its words) of every field of prose in a ledger."""
    def words_in(e, *keys):
        """(the entry there, whatever a hand edit left)"""
        for k in keys:
            e = e.get(k) if isinstance(e, dict) else None
        return e if isinstance(e, dict) else {}

    def of(what: str, entry: dict, path: list, *keys: str):
        return [(what, [*path, k], entry[k]) for k in keys if isinstance(entry.get(k), str) and k not in _marked(entry)]
    yield from of("the world's background", data, [], "background")
    for f in _dicts(data.get("films")):
        yield from of(f"the words of film {f['id']}", f, ["films", f["id"]], "title", "about", "background")
    for book, what in (("cast", "cast"), ("locations", "place")):
        for name, e in (data["bible"].get(book) or {}).items():
            yield from of(f"the description of {what} {name}", e if isinstance(e, dict) else {}, ["bible", book, name], "about")
    for key, what, k in (("library", "the description of", "about"), ("locks", "lock", "text"), ("flags", "flag", "text")):
        for e in _dicts(data.get(key)):
            yield from of(f"{what} {e.get('id')}", e, [key, str(e.get("id"))], k)
    for e in _dicts(data.get("library")):
        at = ["library", e["id"]]
        yield from of(f"the change in the new look {e['id']}", words_in(e, "parent"), [*at, "parent"], "change")
        yield from of(f"the prompt of {e['id']}", e, at, "prompt")
        yield from of(f"the prompt {e['id']} was made with", words_in(e, "made_with"), [*at, "made_with"], "prompt")
        for c in _dicts(e.get("candidates")):
            yield from of(f"the words of a picture made for {e['id']}", c, [*at, "candidates", c["id"]], "label")
            yield from of(f"the words of a picture made for {e['id']}", words_in(c, "made_with"), [*at, "candidates", c["id"], "made_with"], "prompt")
    for k in _dicts(data.get("looks")):
        yield from of(f"the look {k['id']}", k, ["looks", k["id"]], "title", "source")
        yield from of(f"the look {k['id']}", words_in(k, "recipe", "prompts"), ["looks", k["id"], "recipe", "prompts"], "negative")
    for sc in _dicts(data.get("scenes")):
        at = ["scenes", sc["id"]]
        yield from of(f"the words of scene {sc['id']}", sc, at, "name", "purpose")
        for sh in _dicts(sc.get("shots")):
            yield from of(f"the shots of {sc['id']}", sh, [*at, "shots", sh["id"]], "action", "intent")
        for ln in _dicts(sc.get("lines")):
            yield from of(f"the lines of {sc['id']}", ln, [*at, "lines", str(ln.get("id"))], "text")


def retold_in(L, text: str) -> list[str]:
    """What of the ledger stands in a text that goes and may retell the notes, by name. L: outgoing's. A field is found by the
    first words it has there, since a request may cut it; a picture's prompt by more of them, since every sheet's begins alike."""
    runs = {n: set(_runs(text, n)) for n in range(1, 5)}
    whole = f" {' '.join(m.lower() for m in WORD.findall(text))} "
    out: list[str] = []
    for what, path, said in _fields(L.data):
        start = tuple(m.lower() for m in WORD.findall(L.clean(said))[:PROMPT_START if path[-1] == "prompt" else 4])
        there = start in runs[len(start)] if 0 < len(start) <= 4 else bool(start) and f" {' '.join(start)} " in whole
        if there and what not in out and L.retells(path):
            out.append(what)
    return out


PROMPT_START = 24  # words: past how a sheet or plate opens (krea_prompt.OPENS)


def _entries(data: dict) -> list[dict]:
    return [*_dicts(data.get("films")), *_dicts(data.get("scenes"))]


def _names(data: dict) -> dict[str, str]:
    """{a name that came from session notes: the id that stands for it}: of the films and scenes that still have it, and of those
    that had it when they were made. Not a name that something else has by the director's hand."""
    out = {c["title"]: c["made"] for s in _dicts(data.get("sessions")) for c in candidates(s)
           if isinstance(c.get("made"), str) and isinstance(c.get("title"), str)}
    own = {data.get("title"), *(data["bible"].get("cast") or {}), *(data["bible"].get("locations") or {})}
    for x in _entries(data):
        for k in NAMES:
            if isinstance(x.get(k), str):
                out.update({x[k]: x["id"]} if k in _marked(x) else {})
                own |= set() if k in _marked(x) else {x[k]}
    return {k: v for k, v in out.items() if k not in own}


def unnamer(*worlds: dict):
    """fn(text) -> the text with the id in place of each name that came from session notes, however it is spaced, quoted or
    written with hyphens. A name of one word counts only as it is written or all in capitals: "Salt", not the salt."""
    ids, ways = [], []
    named = {k: v for data in worlds for k, v in _names(data).items()}
    for name in sorted(named, key=len, reverse=True):
        parts = WORD.findall(name)
        if parts:
            one = r"[\W_]{1,3}".join(map(re.escape, parts))
            ways.append(f"((?i:{one}))" if len(parts) > 1 else f"({one}|{re.escape(parts[0].upper())})")
            ids.append(named[name])
    if not ids:
        return lambda text: text
    found = re.compile(rf"(?<![^\W_])(?:{'|'.join(ways)})(?![^\W_])")
    return lambda text: found.sub(lambda m: ids[m.lastindex - 1] + "\n" * m.group().count("\n"), text)  # a line stays the file's own


CUT = "(left out: words of the session notes)"


def cleaner(fp, *ledgers):
    """fn(text) -> the text as it may go: each run of words that is the notes' own cut out, then the names (unnamer)."""
    found, unnamed = notes_words(fp, *ledgers), unnamer(*(L.data for L in ledgers))

    def clean(text: str) -> str:
        said = list(WORD.finditer(text))
        low, spans = [m.group().lower() for m in said], []
        for n, runs in found.items():
            spans += [(i, i + n) for i, run in enumerate(zip(*(low[k:] for k in range(n)))) if run in runs]
        out, at = [], 0
        for first, end in _joined(spans):
            a, b = said[first].start(), said[end - 1].end()
            out += [text[at:a], CUT, "\n" * text.count("\n", a, b)]
            at = b
        return unnamed("".join([*out, text[at:]]))
    return clean


def _joined(spans: list[tuple[int, int]]) -> list[list[int]]:
    out: list[list[int]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def passages(text: str) -> list[str]:
    n = text.count(CUT)
    return [f"{n} {'passage' if n == 1 else 'passages'} of what goes: words of your session notes"] if n else []


WORD = re.compile(r"[^\W_]+")
SPAN = 8  # so many words of the notes in a row are the notes' own; a shorter text of theirs counts whole, from 4 words on
IN_FOLDER = re.compile(rf"\b{FOLDER}[\\/]+n\d")


def _runs(text: str, n: int):
    said = WORD.findall(re.sub(r"\\[nrt\"]", " ", text).lower())  # a line end inside a JSON text too
    return zip(*(said[i:] for i in range(n)))


def notes_words(fp, *ledgers) -> dict[int, set]:
    """What has_notes_words looks for: the runs of words in the notes, in what was drafted from them and in the fields that
    still hold it. {how many words: the runs}."""
    texts = [x[k] for L in ledgers for e in _entries(L.data) for x in (e, *_dicts(e.get("notes"))) for k in _marked(x)
             if k not in NAMES and isinstance(x.get(k), str)]
    for L, s in ((L, s) for L in ledgers for s in _dicts(L.data.get("sessions"))):
        texts += [c[k] for c in candidates(s) for k in ("about", "why", "said", "added") if isinstance(c.get(k), str)]
        try:
            texts.append(words(fp.abs_path(L, s["path"]).read_bytes()))
        except (OSError, KeyError, UnicodeDecodeError):
            pass  # what is not there is not read by a turn either
    out: dict[int, set] = {}
    for t in texts:
        n = min(SPAN, len(WORD.findall(t)))
        if n >= 4:
            out.setdefault(n, set()).update(_runs(t, n))
    return out


def has_notes_words(found: dict[int, set], text: str) -> bool:
    """Whether a text names a file of session notes or holds their words (found: notes_words)."""
    return bool(IN_FOLDER.search(text)) or any(not runs.isdisjoint(_runs(text, n)) for n, runs in found.items())


# --------------------------------------------------------------------------- the files of a session
def _paths(s: dict) -> list[str]:
    """Every file a session has or had in the world."""
    found = [s.get("path"), *(c[k].get("path") for c in _dicts(s.get("campaign")) for k in ("was", "new")
                              if isinstance(c.get(k), dict))]
    return [p for p in found if isinstance(p, str)]


def _on_disk(fp, L, s: dict, paths: list[str]) -> list[str]:
    home = L.dir / FOLDER / s["id"]
    return [p for p in paths if fp.files_.inside(home, f := fp.abs_path(L, p)) and f.is_file()]


def files_gone(fp, L, was: dict) -> list[str]:
    """The files of the sessions of the ledger `was` that L names no more: they go with its save."""
    stay = {p for s in _dicts(L.data.get("sessions")) for p in _paths(s)}
    return [p for s in _dicts(was.get("sessions")) for p in _on_disk(fp, L, s, _paths(s)) if p not in stay]


def may_go(fp, L, paths: list[str]) -> list[str]:
    """Those of them that fp deletes, and so copies first: not one that is used elsewhere or holds a key (fp._stays; take_away
    says which stay)."""
    named = fp._named_paths(L) if paths else None
    return [p for p in paths if not fp._stays(L, fp.abs_path(L, p).resolve(), named)]


def files_back(fp, L, data: dict, save: dict, got: set) -> list[tuple[str, bytes]]:
    """For fp revert: the files of sessions that change `save` took away and kept, a draft not handed in too."""
    if not any(c["path"][0] == "sessions" for c in save["changes"]):
        return []
    home = L.dir / FOLDER
    return [(p, kept.read_bytes()) for s in _dicts(data.get("sessions")) for p in _paths(s) if p not in got
            and fp.files_.inside(home, f := fp.abs_path(L, p)) and not f.exists() and (kept := L.kept_copy(save, p))]


def take_away(fp, L, paths: list[str]) -> None:
    """Delete files of sessions that are out of the ledger, and the folders they leave empty."""
    named = fp._named_paths(L) if paths else None
    for p in paths:
        f = fp.abs_path(L, p).resolve()
        why = fp._delete_file(L, f, named)
        if why:
            print(f"notice: the file {p} stays ({why})")
        try:
            os.rmdir(f.parent)
        except OSError:
            pass  # something is in it still


def facts(fp, L, s: dict) -> dict:
    """A session as the page and fp session list say it. campaign: None, or {"id", "state": drafting | ready | blocked |
    written | struck, "why", "at", "mark", "texts": (before, after) while it is ready or blocked}."""
    data, out = L.data, []
    films = {f["id"] for f in data.get("films") or []}
    scenes = {sc["id"] for sc in data["scenes"]}
    for c in candidates(s):
        kind = "film" if c.get("is") == "film" else "scene"
        made = c.get("made") if isinstance(c.get("made"), str) else None
        film = made if kind == "film" else next((sc.get("film") for sc in data["scenes"] if sc["id"] == made), None)
        out.append({"id": c["id"], "is": kind, "state": c.get("state"), "of": c.get("of"), "film": c.get("film"),
                    **{k: str(c.get(k) or "") for k in ("title", "about", "why", "said", "added")}, "strong": c.get("strong") is True, "made": made, "made_film": film,
                    "gone": bool(made) and made not in (films if kind == "film" else scenes)})
    c, said = last_campaign(s), None
    if c is not None:
        written = c.get("written") if isinstance(c.get("written"), dict) else None
        said = {"id": c["id"], "why": None, "at": (written or {}).get("at") or c.get("struck") or c.get("date"),
                "state": "written" if c.get("written") else "struck" if c.get("struck") else "drafting"}
        if is_open(c) and c["new"].get("sha1"):
            said.update(state="ready", mark=mark(c))
            try:
                check_write(fp, L, s)
            except fp.UserError as e:
                said.update(state="blocked", why=str(e).splitlines()[0])
            try:
                said["texts"] = tuple(words(fp.abs_path(L, c[k]["path"]).read_bytes()) for k in ("was", "new"))
            except (OSError, UnicodeDecodeError):
                pass
    return {"id": s["id"], "title": str(s.get("title") or s["id"]), "date": s.get("date"), "path": s.get("path"),
            "candidates": out, "campaign": said}


def in_short(s: dict) -> dict:
    """A session as a change is told by, from the ledger alone."""
    kinds, c = [x["is"] for x in waiting(s)], last_campaign(s)
    return {"title": str(s.get("title") or ""),
            "waiting": ", ".join(_count(kinds.count(k), k) for k in ("film", "scene") if k in kinds),
            "campaign file change": "" if c is None else "written" if c.get("written") else "struck" if c.get("struck")
            else "waiting" if c["new"].get("sha1") else "being drafted"}


def not_now(fp, L, s: dict, routine: str) -> str | None:
    """Why a first draft with this routine is not started from these notes, one sentence, or None when it may be."""
    if routine == "films-from-notes":
        return "Films and scenes from these notes are drafted already. To have them drafted anew, ask Claude." if waiting(s) else None
    c = facts(fp, L, s)["campaign"]
    if c and c["state"] == "ready":
        return "A change to the campaign file is drafted already. To have it drafted anew, ask Claude."
    try:
        read_campaign(fp, L)
    except fp.UserError as e:
        return str(e).splitlines()[0]
    return None


# --------------------------------------------------------------------------- fp session
def command(fp, a) -> int:
    L = fp.Ledger(a.project).load()
    if a.op == "list":
        return _list(fp, L, a)
    mend(fp, L)
    if a.op == "mend":
        return _mend(fp, L, a)
    if a.op == "add":
        return _add(fp, L, a)
    s = next((x for x in L.data.get("sessions") or [] if x["id"] == a.nid), None)
    if s is None:
        raise fp.UserError(f"There are no session notes {a.nid or ''}".rstrip() + ".")
    return {"candidates": _candidates, "settle": _settle, "campaign": _campaign, "propose": _propose, "strike": _strike,
            "write": _write, "remove": _remove}[a.op](fp, L, s, a) or 0


def _list(fp, L, a) -> int:
    rows = [facts(fp, L, s) for s in L.data.get("sessions") or []]
    for r in rows:
        if r["campaign"]:
            r["campaign"].pop("texts", None)
    if a.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    for r in rows:
        print(f"{r['id']} \"{r['title']}\": {r['path']}")
        for c in r["candidates"]:
            print(f"  {c['id']} {c['is']} \"{c['title']}\" {c['state']}" + (f" as {c['made']}" if c["made"] else "")
                  + (f", in {c['of'] or c['film']}" if c["is"] == "scene" else ""))
        c = r["campaign"]
        if c:
            print(f"  campaign change {c['id']} {c['state']}" + (f": {c['why']}" if c["why"] else ""))
    print(f"session notes: {len(rows)}; campaign file {'set' if fp.campaign_file(L.data) else 'not set'}")
    return 0


def _add(fp, L, a) -> int:
    title = fp.free_text(a.title or "", "the title", 200)
    if not title or a.file is None:
        raise fp.refusal("Session notes need a title and their text.", f"fp session {L.cli} add --title T --file F")
    text = fp._utf8(fp.need_file(L, a.file).read_bytes(), "the notes")
    text = "".join(ch for ch in text.replace("\r", "\n") if ch in "\n\t" or ch >= " ").strip()
    if not text:
        raise fp.refusal("The notes are empty.")
    if len(text) > NOTES_MAX:
        raise fp.refusal(f"The notes are too long: {len(text)} characters, and {NOTES_MAX} is the most. Add them in two parts.")
    sessions = L.data.setdefault("sessions", [])
    nid, n = fp.next_id(sessions, "n", L.data, "sessions_seq")
    path, raw = f"{FOLDER}/{nid}/notes.md", (text + "\n").encode("utf-8")
    if fp.abs_path(L, path).exists():
        raise fp.UserError(f"{path} is there already and is not written over: move it away first")
    sessions.append({"id": nid, "title": title, "path": path, "sha1": _sha(raw), "bytes": len(raw), "date": fp.now(),
                     "by": fp.actor(), "candidates": [], "campaign": []})
    L.data["sessions_seq"] = n
    L.save(f"Session notes added: {title}", writes=[(path, raw)])
    print(f"session notes {nid} added: {title}")
    return 0


def _candidates(fp, L, s, a) -> int:
    """Take a draft of films and scenes in (FORM); those that still wait are replaced, settled ones stay."""
    if a.path != fp.WORDS_FROM_CALL:
        raise fp.refusal("The draft's words go with the call itself, not in a file.",
                         f"fp session {L.cli} candidates {s['id']} {fp.WORDS_FROM_CALL}   (the draft in `text`)")
    try:
        found = parse(fp.called_words())
    except ValueError as e:
        raise fp.refusal(str(e), FORM)
    if len(found) > MOST:
        raise fp.refusal(f"This draft holds {len(found)} films and scenes; {MOST} is the most.")
    kept, ids = [c for c in candidates(s) if c.get("state") != "waiting"], []
    s["candidates"], fresh = candidates(s), []
    for x in found:
        cid, n = fp.next_id(s["candidates"] + fresh, "c", s, "candidates_seq", 2)
        s["candidates_seq"] = n
        ids.append(cid)
        if x.get("film"):
            fp.find_film(L.data, x["film"])
        fresh.append({"id": cid, "is": x["is"], **({"of": ids[x["of"]]} if "of" in x else {}),
                      **({"film": x["film"]} if "film" in x else {}),
                      "title": fp.free_text(x["title"], f"the name of {x['title'][:40]}", 200),
                      "about": fp.free_text(x["about"], f"the line under {x['title'][:40]}", fp.ABOUT_MAX),
                      "why": fp.free_text(x["why"], f"the reason for {x['title'][:40]}", fp.ABOUT_MAX), "strong": x["strong"],
                      "said": fp.long_text(x["said"], f"what the notes say of {x['title'][:40]}", SAID_MAX),
                      "added": fp.long_text(x["added"], f"what is added to {x['title'][:40]}", SAID_MAX),
                      "state": "waiting"})
    s["candidates"] = kept + fresh
    films = sum(c["is"] == "film" for c in fresh)
    said = f"{_count(films, 'film')} and {_count(len(fresh) - films, 'scene')} drafted"
    L.save(f"{said} from {_name(s)}")
    print(f"session notes {s['id']}: {said}, waiting for the director")
    return 0


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _name(s: dict) -> str:
    """The notes as a change is told by."""
    return f"the session notes \"{s.get('title') or s['id']}\""


def _ids(fp, text: str | None) -> list[str]:
    return list(dict.fromkeys(fp.name_list(text or "")))


def _settle(fp, L, s, a) -> int:
    """Make films and scenes of candidates and leave others out, in one save. A scene takes its film along. What the notes
    say becomes a film's background and a scene's note; what the writer added, only for those named, a note that says so."""
    accept, strike, added = _ids(fp, a.accept), _ids(fp, a.strike), _ids(fp, a.added)
    by, open_ = {c["id"]: c for c in candidates(s)}, {c["id"] for c in waiting(s)}
    if not accept and not strike:
        raise fp.refusal("Pick at least one to accept or to strike.")
    if set(accept) & set(strike) or not {*accept, *strike} <= open_:
        raise fp.refusal(SETTLED)
    for c in waiting(s):  # a struck film takes its scenes along
        if c.get("of") in strike and c["id"] not in strike:
            if c["id"] in accept:
                raise fp.refusal(f"The scene {c['title']} belongs to a film that is left out.")
            strike.append(c["id"])
    accept += [f for f in dict.fromkeys(by[x].get("of") for x in accept) if f in open_ and f not in accept]
    made = []
    for c in sorted((by[x] for x in accept), key=lambda c: c["is"] != "film"):  # films first: a scene goes into one
        if c["is"] == "film":
            film = fp.new_film(L.data, c["title"], c["about"])
            if c.get("said"):
                film["background"] = c["said"]
            from_notes(film, "title", "about", "background")
            c["made"], into = film["id"], film
        else:
            of = by.get(c.get("of"))
            if of is not None and not (of["state"] == "accepted" and of.get("made")) and of["id"] not in accept:
                raise fp.refusal(f"The film of the scene {c['title']} was left out, so there is none to put it in.")
            film = fp.find_film(L.data, of["made"] if of else c.get("film") or "")
            sc = fp.new_scene(L.data, _free_scene(fp, L), c["title"], c["about"], film["id"])
            if c.get("said"):
                fp.add_note(sc, c["said"], by="claude")
                from_notes(sc["notes"][-1], "text")
            from_notes(sc, "name", "purpose")
            c["made"], into = sc["id"], sc
        if c.get("added") and c["id"] in added:
            fp.add_note(into, "Added by Claude, not in the session notes: " + c["added"], by="claude")
            from_notes(into["notes"][-1], "text")
        c["state"] = "accepted"
        made.append(c)
    for x in strike:
        by[x]["state"] = "struck"
    named = lambda rows: ", ".join(f"the {c['is']} \"{c['title']}\"" for c in rows)
    said = "; ".join(x for x in (f"made {named(made)}" if made else "", f"left out {named(by[x] for x in strike)}" if strike else "") if x)
    L.save(f"From {_name(s)}: {said}")
    print(f"session notes {s['id']}: " + "; ".join([*(f"{c['is']} {c['made']} made" for c in made), said]))
    return 0


def _free_scene(fp, L) -> str:
    """The next scene id no scene, shot, job or folder of this world goes by."""
    n = max((int(m[1]) for sc in L.data["scenes"] if (m := re.fullmatch(r"s(\d{1,6})", sc["id"]))), default=0) + 1
    while next(fp.id_owners(L.data, f"s{n:02d}"), None) or (L.dir / "scenes" / f"s{n:02d}").exists():
        n += 1
    return f"s{n:02d}"


def _campaign(fp, L, s, a) -> int:
    """Copy the campaign file into the world for a turn to edit. A change that is open, on the file as it is now, is
    carried on."""
    path, raw = read_campaign(fp, L)
    c = last_campaign(s)
    if not (is_open(c) and c.get("from") == fp.posix(path) and c["was"].get("sha1") == _sha(raw)
            and all(fp.abs_path(L, c[k]["path"]).is_file() for k in ("was", "new"))):
        s["campaign"] = _dicts(s.get("campaign"))
        cid, n = fp.next_id(s["campaign"], "", s, "campaign_seq")
        s["campaign_seq"] = n
        was, new = (f"{FOLDER}/{s['id']}/{k}_{cid}.md" for k in ("was", "campaign"))
        c = {"id": cid, "from": fp.posix(path), "was": {"path": was, "sha1": _sha(raw), "bytes": len(raw)},
             "new": {"path": new}, "date": fp.now()}
        s["campaign"].append(c)
        L.save(f"Drafting a change to the campaign file started, from {_name(s)}",
               writes=[(was, raw), (new, words(raw).encode("utf-8"))])
    print(f"edit {c['new']['path']} ({len(raw)} bytes), then: fp session {L.cli} propose {s['id']}")
    return 0


def _propose(fp, L, s, a) -> int:
    """Hand the edited copy in: from here the director sees it."""
    c = last_campaign(s)
    if not is_open(c):
        raise fp.refusal("There is no copy of the campaign file to hand in.", f"fp session {L.cli} campaign {s['id']}")
    try:
        was, new = (fp.abs_path(L, c[k]["path"]).read_bytes() for k in ("was", "new"))
    except OSError:
        raise fp.refusal("The copy of the campaign file is not there any more.", f"fp session {L.cli} campaign {s['id']}")
    try:
        text = words(new)
    except UnicodeDecodeError:
        raise fp.UserError("the drafted text is not UTF-8 text")
    if len(new) > CAMPAIGN_BYTES or not text.strip():
        raise fp.refusal("The drafted text is empty." if not text.strip() else "The drafted text is longer than 1 MB.")
    if same(text, words(was)):
        raise fp.refusal("The drafted text is the campaign file as it is: there is no change to hand in.")
    if c["new"].get("sha1") == _sha(new):
        raise fp.refusal("This change is handed in already.")
    c["new"].update(sha1=_sha(new), bytes=len(new))
    L.save(f"A change to the campaign file drafted from {_name(s)}")
    print(f"session notes {s['id']}: a change to the campaign file drafted, waiting for the director")
    return 0


def _shown(fp, L, s: dict, a) -> dict:
    """The change the press is about: the one that was on screen."""
    check_whole(fp, L)
    c = last_campaign(s)
    if not is_open(c) or not c["new"].get("sha1"):
        raise fp.refusal("There is no drafted change here any more.")
    if a.seen != mark(c):
        raise fp.refusal("Claude drafted this change again while it was open here. Read the new one, then press.")
    return c


def _strike(fp, L, s, a) -> int:
    c = _shown(fp, L, s, a)
    c["struck"] = fp.now()
    L.save(f"The change to the campaign file struck, from {_name(s)}")
    print(f"session notes {s['id']}: the change to the campaign file struck")
    return 0


def _write(fp, L, s, a) -> int:
    """The one write to the campaign file: the change on screen, over the file it was drafted from."""
    c = _shown(fp, L, s, a)
    path, raw, text = check_write(fp, L, s)
    new = as_it_was_kept(raw, text)
    c["written"] = {"at": fp.now(), "sha1": _sha(new)}
    L.save(f"The campaign file changed, from {_name(s)}", outside=Outside(c["from"], path, raw, new, CHANGED))
    print(f"session notes {s['id']}: the change is written to the campaign file")
    return 0


def _remove(fp, L, s, a) -> int:
    """Take a session's notes and drafts out, files included; the films and scenes made from them stay."""
    check_whole(fp, L)
    paths = _on_disk(fp, L, s, _paths(s))
    L.data["sessions"] = [x for x in L.data["sessions"] if x is not s]
    L.save(f"Session notes removed: {s.get('title')}", deletes=may_go(fp, L, paths))
    print(f"session notes {s['id']} removed")
    take_away(fp, L, paths)
    return 0
