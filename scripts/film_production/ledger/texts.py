"""Texts and files registered as versions: added, changed in place, removed."""
from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

from film_production.core import files as files_, idents, model, sources
from film_production.core import rows as rows_, said as said_
from film_production.ledger.find import KEEP_MARKS, WORDS_FROM_CALL, add_note, get_version, looked_up, mark_of, new_version, norm_v, resolve_scope, scope_owner
from film_production.ledger.scenes import (
    _left, _prompt_held, _script_new, _script_read, _script_wrote, not_over_kept, plan_track, plan_words, previs_inputs, ref_line, script_raw, use_plan)
from film_production.ledger.store import (
    CHANGED_SINCE, Ledger, abs_path, as_held, beats_in, current, find_scene, need_file, need_version, next_vnum, number_gone, oid, rough_stills, sessions, slot,
    slots_of, store_path, vnum)
from film_production.ledger.words import FILM_KINDS, KINDS, PANEL_MARK, PROJECT, ROOT, UserError, _retry, actor, holds_a_key, now, posix, refusal, the_tool, writer


def in_world(L: Ledger, stored: str) -> bool:
    return files_.inside(L.dir, stored)


def _script_use(L: Ledger, film: dict, entry: dict | None, before: str | None) -> list[tuple[str, bytes]]:
    """Another version of the script is in use (before: the one until now): that one keeps what its lines said, and this one's lines are the rows. Returns
    the files to write."""
    old = next((x for x in said_.slot(film)["versions"] if x.get("v") == before), None)
    was = script_raw(L, film, old)
    if was is not None:
        said_.keep(L.data, film, old, was)
    raw = script_raw(L, film, entry)
    if raw is None:
        return []
    if entry.get("said"):
        _left(L, said_.put_in(L.data, film, entry, raw, was))
        return []
    new = _script_read(L, film, entry, raw, was)
    return _script_wrote(entry, raw, new)


def _script_binds(L: Ledger, sc: dict) -> list[tuple[str, bytes]]:
    """A line of the scene says what the script in use has typed there: it is that line. Returns the files to write."""
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    cur = film and said_.in_use(film)
    raw = script_raw(L, film, cur) if cur else None
    if raw is None or (new := said_.bind(L.data, film, raw)) == raw:
        return []
    return _script_wrote(cur, raw, as_held(L, new, raw))


def _before(L: Ledger, obj: dict, kind: str, entry: dict | None = None) -> bytes | None:
    """The stored words of the version that a new one (entry) follows; None when there is none to read."""
    sl = slot("scene" if kind in ("beats", "plan") else "job" if kind == "prompt" else PROJECT if obj is L.data else "film", obj, kind)
    was = next((x for x in reversed(sl["versions"]) if x is not entry and x.get("path")), None)
    try:
        return files_.stored(files_.named(L.dir, was["path"])) if was else None
    except (OSError, files_.Outside, files_.NotAPath):
        return None


def prompt_brought_in(L: Ledger, obj: dict, kind: str, entry: dict) -> Path | None:
    """A prompt registered from a file outside the world: its copy in the job's folder, which the entry then names (never
    over a file that is there). None: nothing to copy. The file it came from stays as it is."""
    if kind != "prompt" or in_world(L, entry["path"]):
        return None
    words = _prompt_held(L, obj, abs_path(L, entry["path"]).read_bytes(), _before(L, obj, kind, entry))
    n = vnum(entry["v"])
    copy = files_.new_named(L.dir / "jobs" / obj["id"], "prompt" if n == 1 else f"prompt_v{n}", ".txt", words, nth=2)
    entry.update(path=store_path(L, copy), sha1=hashlib.sha1(words).hexdigest(), bytes=len(words))
    return copy


def save_or_drop(L: Ledger, copy: Path | None, *events: str, writes=()) -> None:
    """L.save; a prompt's copy does not stay when the ledger could not be saved."""
    try:
        L.save(*events, writes=writes)
    except BaseException:
        if copy:
            copy.unlink(missing_ok=True)
        raise


def _register(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    sl, raw, script = slot(kind_type, obj, kind), None, kind == "script" and kind_type == "film"
    noted = {"v": f"v{next_vnum(sl)}"}

    def held_(words: bytes) -> bytes:
        if script:
            return _script_new(L, obj, noted, words)
        return (_prompt_held(L, obj, words, _before(L, obj, kind)) if kind == "prompt" else as_held(L, words, _before(L, obj, kind)))
    if a.path == WORDS_FROM_CALL:
        if kind not in TEXT_KINDS:
            raise refusal(f"Only the words of a text are given with the call ({', '.join(TEXT_KINDS)}); any other version is a file.")
        raw, n = held_(called_words().encode("utf-8")), next_vnum(sl)
        while (f := L.dir.resolve() / words_path(kind, n, obj["id"] if kind_type != PROJECT else None)).exists():
            n += 1  # a file that is there is never written over, registered or not
    else:
        f = need_version(L, kind, a.path)
        check_turn_file(L, kind, f)
        not_over_kept(L, f)
        script = script and f.suffix.lower() == ".md" and f.is_file() and files_.inside(L.dir, f)
        if kind in TEXT_KINDS and f.is_file() and files_.inside(L.dir, f) and (held := held_(was := f.read_bytes())) != was:
            raw = held
    if kind_type in (PROJECT, "film") and kind in FILM_KINDS + ("song",) and f.suffix.lower() != ".md":
        raise UserError(f"a {kind} version is one markdown file (.md): {f.name}")
    inputs, was, before = previs_inputs(L, kind, f), rows_.of(obj) if kind == "beats" else [], sl.get("current")
    entry = new_version(L, sl, f, note=a.note, parent=getattr(a, "parent", None), raw=raw)
    if kind == "board":
        rough_stills.told_of(L.data, entry)
    copy = prompt_brought_in(L, obj, kind, entry) if raw is None else None
    if script:
        entry.update(noted)
    if a.note and PANEL_MARK in os.environ:  # a desk turn wrote this note: never shown as the director's
        entry["note_by"] = actor()
    looked_up(a, entry)
    if inputs:
        entry["inputs"] = inputs
    events = [f"{oid(obj)} {kind} {entry['v']} registered: {entry['path']}" + (f" ({a.note})" if a.note else "")
              + (f"; {ref_line(entry)}" if inputs else "")]
    tr = plan_track(f, raw) if kind == "plan" else None
    if tr:
        entry["track"] = tr
    if kind == "plan":
        events += use_plan(L, obj, entry, before, raw, model.HAND if actor() == "director" and len(sl["versions"]) > 1 else model.AI)
    if kind == "beats":
        _beats_come(L, obj, entry, raw or f.read_bytes(), was, getattr(a, "rows", None))
    if kind == "prompt":  # what it was written from, so that a later change of any of it is known by name
        entry["brief"] = model.World(the_tool(), L).job(obj["id"]).to_brief(idents.said_in(raw or _before(L, obj, kind) or b"")).marks()
        entry["for"] = obj.get("target")
    if getattr(a, "from_below", False):
        sources.written_from_below(L.data, kind, obj, entry)
    save_or_drop(L, copy, *events, writes=[(entry["path"], raw)] if raw is not None else [])
    print(f"{oid(obj)} {kind} {entry['v']} registered, now in use: {entry['path']}" + (f"; track {tr}" if tr else "")
          + (f"; {ref_line(entry)}" if inputs else ""))
    if kind == "prompt" and PANEL_MARK not in os.environ:  # the desk has the film read by itself
        film = next((sc.get("film") for sc in L.data["scenes"] if any(j is obj for j in sc["jobs"])), None)
        if film and sum(bool((j.get("prompt") or {}).get("current")) for sc in L.data["scenes"] if sc.get("film") == film for j in sc["jobs"]) > 1:
            print(f"NEXT: a change goes through the whole film (pipelines/film/routines/change-through-the-film.md): when its last prompt is written, one who wrote none of them reads the scenes it touched, each with the one before and after: fp film-check {L.cli} --film {film} --scene s01,s02")


def _beats_come(L: Ledger, sc: dict, entry: dict, raw: bytes, was: list[dict], spec: str | None) -> None:
    """The text of a new beats version is read into its rows, once. was: those of the list it follows; spec: whose each beat is
    (b01,-,b02; - a new one), where the press knows."""
    words, ids = beats_in(L, raw, L.data), None
    if spec is not None:
        ids = [None if x.strip() == "-" else x.strip() for x in spec.split(",")]
        known = [x for x in ids if x]
        if len(ids) != len(words) or len(set(known)) < len(known) or not set(known) <= {r["id"] for r in was}:
            raise refusal("The beats named are not those of the text. Look again.")
    rows_.read_in(sc, entry, words, was, ids)
    rows_.take_numbers(sc)


def cmd_plan(a):
    L = Ledger(a.project).load()
    sc = find_scene(L.data, a.sid)
    if a.op == "print":
        return _print_plan(L, sc, a.path, a.to)
    if a.path is None or a.to is not None:
        raise refusal("Name the plan's file to add it.", f"fp plan {L.cli} {sc['id']} add <plan.md>")
    _register(L, a, "scene", sc, "plan")


def _print_plan(L: Ledger, sc: dict, v: str | None, to: str | None):
    """fp plan <p> <sid> print [vN] [--to FILE]: plan_words, for a tool that needs a file. The ledger is not written, and no version's file is."""
    sl = slot("scene", sc, "plan")
    entry = get_version(sl, norm_v(v)) if v else current(sl)
    if entry is None:
        raise refusal(f"{sc['id']} has no shot plan in use.")
    try:
        text = plan_words(L, sc, entry)
    except (OSError, files_.Outside, files_.NotAPath):
        raise refusal(f"The file of plan {entry['v']} is missing: {entry['path']}")
    if to is None:
        print(text, end="" if text.endswith("\n") else "\n")
        return
    f = Path(to).resolve()
    if any(x.get("path") and abs_path(L, str(x["path"])).resolve() == f for _, sl in slots_of(L.data) if isinstance(sl, dict) for x in sl.get("versions") or []):
        raise refusal("That file is a version's own. Name another one.")
    f.parent.mkdir(parents=True, exist_ok=True)
    files_.swap_in(f, text.encode("utf-8"))
    print(f"plan {entry['v']} of {sc['id']}, as its shots are now: {posix(f)}")


def cmd_art(a):
    L = Ledger(a.project).load()
    kind_type, obj, sc = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    if a.file is not None and a.op != "amend":
        raise refusal("A text file is named only when a version is edited in place.")
    if a.base is not None and a.op != "amend":
        raise refusal("The text a version held before is named only when it is edited in place.")
    if a.rows is not None and not (a.op == "add" and a.kind == "beats"):
        raise refusal("Whose each beat is, is said only when a beats list is added.")
    if a.from_below and not (a.op == "add" and (a.kind == "beats" or a.kind == "script" and kind_type == "film")):
        raise refusal("Only a script or a beats list that is added is written from what stands below it.")
    if a.expect is not None and a.op != "remove":
        raise refusal("The versions expected are named only when versions are removed.")
    if a.rest is not None and a.op != "show":
        raise refusal("The rest of a text is asked for only when it is shown.")
    if a.op == "retire":
        return _retire(L, a, kind_type, obj, a.kind)
    if a.op in ("amend", "remove"):
        return (_amend if a.op == "amend" else _remove)(L, a, kind_type, obj, a.kind)
    if a.op == "show":
        return _show(L, slot(kind_type, obj, a.kind), a.kind, a.path, a.rest)
    _register(L, a, kind_type, obj, a.kind)


def _retire(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Take a version out of use as history: verdict `retired` (the old one kept in `retired_from`); a note may say why.
    A retired version in use hands over to the newest one that is not history."""
    if a.parent:
        raise refusal("A parent version applies when a version is added, not when it is retired.")
    sl = slot(kind_type, obj, kind)
    entry = get_version(sl, norm_v(a.path))
    if entry.get("verdict") == "retired":
        raise UserError(f"{oid(obj)} {kind} {entry['v']} is already retired")
    entry["retired_from"], writes = entry.get("verdict"), []
    entry["verdict"] = "retired"
    events = [f"{oid(obj)} {kind} {entry['v']} retired (was {entry['retired_from']})" + (f": {a.note}" if a.note else "")]
    if a.note:
        add_note(entry, a.note, None, writer())
    if sl.get("current") == entry["v"]:
        live = [x for x in sl["versions"] if x.get("verdict") not in ("retired", "rejected")]
        sl["current"] = max(live, key=lambda x: vnum(x["v"]))["v"] if live else None
        if kind == "plan" and live:
            events += use_plan(L, obj, current(sl), entry["v"])
        elif kind == "plan":
            rows_.leave(obj, entry["v"])
        if kind == "beats":
            rows_.take_numbers(obj)
        if kind == "script" and kind_type == "film":
            writes = _script_use(L, obj, current(sl), entry["v"])
    L.save(*events, writes=writes)
    print(f"{oid(obj)} {kind} {entry['v']} retired; in use: {sl['current'] or 'none'}")


SHOW_PART = 20_000  # characters of a text a desk turn is shown at once: under fp_mcp.MAX_OUT, so nothing is cut


def _show(L: Ledger, sl: dict, kind: str, v: str, rest: str | None = None):
    """A text version's words under the mark that names them: what an edit in place gives back as its --base. A desk turn
    gets a long text in parts, each ending with the mark that asks for the next, and the base only with the last: it
    rewrites a text it has read whole, and one that changed between two parts is read again."""
    entry = get_version(sl, norm_v(v))
    at = files_.named(L.dir, entry["path"])
    if at.file.suffix.lower() not in (".md", ".txt"):
        raise UserError(f"{kind} {entry['v']} is not a text")
    if isinstance(at, files_.WorldPath) and not at.file.is_file():
        raise UserError(f"the file of {kind} {entry['v']} is missing: {entry['path']}")
    raw = plan_at(L, at.file).encode("utf-8") if kind == "plan" else files_.words(at, L.data)
    sha, words = hashlib.sha1(raw).hexdigest(), _utf8(raw, f"the file of {kind} {entry['v']}")
    parts, about = [], " ".join(filter(None, (kind, entry["v"], mark_of(entry, entry is current(sl))))) + f": {entry['path']}"
    while PANEL_MARK in os.environ and len(words) > SHOW_PART:
        cut = words.rfind("\n", 0, SHOW_PART) + 1 or words.rfind(" ", 0, SHOW_PART) + 1 or SHOW_PART
        parts.append(words[:cut])
        words = words[cut:]
    parts.append(words)
    marks = [hashlib.sha1(f"{sha} {i}".encode()).hexdigest()[:12] for i in range(len(parts))]
    if rest is not None and rest not in marks[1:]:
        raise refusal("This text changed since its last part was shown; read it again from the start.",
                      f"fp art {L.cli} SCOPE {kind} show {entry['v']}")
    i = marks.index(rest) if rest is not None else 0
    print((f"base {sha}  ({about})" if i == len(parts) - 1 else f"part {i + 1} of {len(parts)}  ({about})") + "\n")
    print(parts[i])
    if i < len(parts) - 1:
        print(f"(part {i + 1} of {len(parts)} ends here{'' if parts[i].endswith(chr(10)) else ', in the middle of a line'}. "
              f"The base comes with the last part. The next one: show {entry['v']} --rest {marks[i + 1]})")


def check_text_kind(kind: str) -> None:
    """The versions that may be edited in place or removed: the idea's (story), the script's, the song brief's."""
    if kind not in KINDS[PROJECT]:
        raise refusal("Only the idea, the script and the song brief are edited in place or removed; for any "
                      "other text, register a new version or retire this one.")


def check_amend(L: Ledger, kind: str, sl: dict, v: str) -> None:
    """A version whose words may be written over in its own file: the current one, not history, its file there, inside
    the project and named by nothing else."""
    check_text_kind(kind)
    entry = get_version(sl, v)
    if entry.get("verdict") == "retired":
        raise UserError(f"{kind} {v} is retired: history is not edited")
    if v != sl.get("current"):
        raise UserError(f"only the current version is edited in place (current {sl.get('current') or '-'}): "
                        f"save {v} as a new version instead")
    target = abs_path(L, entry["path"]).resolve()
    if not files_.inside(L.dir, target):
        raise UserError(f"the file of {kind} {v} is not inside the project")
    if not target.is_file():
        raise UserError(f"the file of {kind} {v} is missing: {entry['path']}")
    if holds_a_key(target):
        raise UserError(f"{entry['path']} holds what reads as a key, so its words would not be kept: save a new version instead")
    if _in_use(L, target, _named_paths(L, but=entry)):
        raise UserError(f"another registered entry or a setting of this world names {entry['path']}, or a folder that "
                        "holds it: save a new version instead")


def older_versions(sl: dict) -> tuple[list[dict], list[dict]]:
    """The versions before the current one as `remove older` takes them: (those that go, those the director kept, which stay)."""
    cur = sl.get("current")
    before = [x for x in sl["versions"] if cur and vnum(x["v"]) < vnum(cur)]
    return [x for x in before if x.get("verdict") not in KEEP_MARKS], [x for x in before if x.get("verdict") in KEEP_MARKS]


def check_remove(kind: str, sl: dict, gone: list[dict], every: bool, kept: list[dict] = ()) -> None:
    """The versions that may be removed with their files: any but the current one, or every one there is. kept: those a removal
    of several leaves (older_versions). A revert only takes a version off the list and leaves its file, so ledger_problems has nothing to ask here."""
    check_text_kind(kind)
    if not gone and kept:
        raise refusal("Every older version is protected: nothing was removed.")
    if not gone:
        raise UserError("nothing to remove")
    if not every and any(x["v"] == sl.get("current") for x in gone):
        raise UserError(f"{kind} {sl['current']} is the current version: it is not removed")


def _text_versions(a, kind_type: str, obj: dict, kind: str) -> dict:
    """The slot an edit in place or a removal is about."""
    check_text_kind(kind)
    if a.parent:
        raise refusal("A parent version applies when a version is added.")
    return slot(kind_type, obj, kind)


# keys of the ledger that hold words, names or ids: a lone word under one of them (a flag on the item `story`, a film
# titled Story) is not the folder of that name. Under any other key it is taken for a folder, so a file is kept rather
# than deleted. A string with a slash, or one that is the file itself, is a path under every key.
WORD_KEYS = {*model.ACTING, "light", "sound", "blocking", "driver", "duration_s", "lens", "range_s", "staging", "tone", "value", "about", "action", "added", "angle", "background", "beat", "beats", "by", "cast", "cause", "colour", "cut_out",
             "film", "grade", "height", "id", "injuries", "injuries_why", "intent", "item", "kind", "label", "location",
             "locations", "mode", "model", "move", "name", "note", "owner", "project", "prompt", "props", "props_why",
             "purpose", "role", "route", "said", "scene_props",
             "scene_props_why", "scenes", "shots", "size", "source", "state", "status", "surface", "tags", "target", "text", "time", "time_why", "title",
             "track", "verdict", "wardrobe", "wardrobe_why", "what", "who", "why", "words"}


def _named_paths(L: Ledger, but: dict | None = None) -> tuple[set[str], set[str]]:
    """Every path the ledger names, resolved: (as a file, as a folder). Every string counts, whatever its key, so a new
    field that holds a path needs no change here; only the entry `but` and the log (what happened, not what is used)
    are left out. A path as typed may start at the project or at the workspace."""
    texts: dict[str, bool] = {}  # text -> whether it is only ever a lone word under a key of WORD_KEYS

    def walk(x, key: str = "") -> None:
        if isinstance(x, str):
            if x.strip() and "\n" not in x:
                texts[x] = texts.get(x, True) and key in WORD_KEYS and "/" not in x and "\\" not in x
        elif isinstance(x, dict):
            if x is not but:
                for k, y in x.items():
                    walk(y, k)
        elif isinstance(x, list):
            for y in x:
                walk(y, key)

    for k, x in L.data.items():
        if k != "log":
            walk(x, k)
    files, folders = set(), set()
    for text, word in texts.items():
        for base in (L.dir.resolve(), ROOT):
            p = base / text
            try:
                # a text that starts with two slashes reads as a network share: taken as written, never looked up
                p = os.path.normcase(os.path.normpath(p) if text.startswith(("//", "\\\\")) else str(p.resolve()))
            except (OSError, ValueError, RuntimeError):
                continue  # not a path this system can have
            files.add(p)
            if not word:
                folders.add(p)
    return files, folders


def _in_use(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> bool:
    """Whether the file `f` is among the paths of _named_paths, itself or by a folder of the project that holds it."""
    root = L.dir.resolve()
    return os.path.normcase(str(f)) in named[0] or any(
        os.path.normcase(str(p)) in named[1] for p in f.parents if p != root and files_.inside(root, p))


def _utf8(raw: bytes, what: str) -> str:
    """A text file's words, without a byte order mark and with one kind of line end."""
    try:
        return raw.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise UserError(f"{what} is not UTF-8 text")


WORDS_MAX = 200_000

TEXT_KINDS = ("story", "script", "song", "beats", "plan", "prompt")  # the versions that are words
# all a desk turn's own file tools write in a world, never a version (check_turn_file): its notes, and its copy of the campaign
# file, whose other lines must stay as they are (sessions.py; a copy changed after it was handed in is not written)
TURN_FILES = ("notes.md", "notes/**/*.md", "sessions/*/campaign_*.md")


def words_path(kind: str, n: int, owner: str | None = None) -> str:
    """Where version n of a text is written (pipelines/film/references/folder-layout.md). owner: the film of an idea or a
    script (None: the world's own), the scene of beats or a plan, the job of a prompt."""
    if kind == "prompt":
        return f"jobs/{owner}/prompt.txt" if n == 1 else f"jobs/{owner}/prompt_v{n}.txt"
    if kind in ("beats", "plan"):
        return f"scenes/{owner}/{kind}_v{n:03d}.md"
    return f"story/{owner + '/' if owner else ''}{kind}_v{n:03d}.md"


SHOWN = re.compile(r"\Abase [0-9a-f]{40}  \([^\n]*\)\r?\n\r?\n")  # what `show` prints above the words


def called_words() -> str:
    """The words given with the command itself: how a desk turn gives every text version, so it writes no file that the
    director may be saving to."""
    if sys.stdin is None or sys.stdin.isatty():
        raise refusal("The words are missing: give them with the command.", "fp art ... - < FILE")
    words = SHOWN.sub("", _utf8(sys.stdin.buffer.read(), "the text"))
    if not words.strip():
        raise UserError("the new text is empty")
    if len(words) > WORDS_MAX:
        raise UserError(f"the new text is longer than {WORDS_MAX} characters")
    return words


def check_turn_file(L: Ledger, kind: str, f: Path) -> None:
    """A desk turn registers no file that a turn can write to (TURN_FILES) as a text version, so none writes over one."""
    if PANEL_MARK in os.environ and kind in TEXT_KINDS and (
            f == (L.dir / "notes.md").resolve() or files_.inside(L.dir / "notes", f) or files_.inside(L.dir / sessions.FOLDER, f)):
        raise refusal("A turn gives the words of a new version with the call itself, not as one of its notes.",
                      f"fp art {L.cli} SCOPE {kind} add {WORDS_FROM_CALL}   (the words in `text`)")


def _amend(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Write new words over the file of the version in use (Ledger.save keeps the old ones). A file they come from is read
    and left, whoever wrote it. A desk turn never writes over a version the director kept (panel_refusal says the same
    before the lock)."""
    sl = _text_versions(a, kind_type, obj, kind)
    if a.file is None:
        raise refusal("Editing in place needs the version and the file that holds the new text.",
                      f"fp art {L.cli} SCOPE {kind} amend vN FILE   ({WORDS_FROM_CALL}: the words come with the command)")
    entry = get_version(sl, norm_v(a.path))
    v, who, was = entry["v"], actor(), entry.get("verdict")
    check_amend(L, kind, sl, v)
    if PANEL_MARK in os.environ and was in KEEP_MARKS:
        raise refusal(f"The director kept {v}: a turn does not write over it. Write a new version.")
    if PANEL_MARK in os.environ and a.base is None:
        raise refusal("A turn's edit in place names the words it read (--base): the director may have edited them since.",
                      f"fp art {L.cli} SCOPE {kind} show {v}   (it gives the base with the words)")
    target = abs_path(L, entry["path"]).resolve()
    old = target.read_bytes()
    if a.file == WORDS_FROM_CALL:
        new = called_words()
        new = (new.replace("\n", "\r\n") if b"\r\n" in old else new).encode("utf-8")
    else:
        source = need_file(L, a.file)
        if not files_.inside(L.dir, source):
            raise UserError("the file with the new text must be inside the project")
        new = source.read_bytes()
    script, read = kind == "script" and kind_type == "film", False
    if a.base is not None and a.base.strip().lower() != hashlib.sha1(idents.spelled(old, L.data)).hexdigest():  # the file's own words, not
        raise refusal(CHANGED_SINCE)  # what is registered: a file can be written over without the ledger knowing
    if not script:
        new = as_held(L, new, old)
    elif idents.spelled(new, L.data) != idents.spelled(old, L.data) and new.strip():
        new, read = _script_read(L, obj, entry, new, script_raw(L, obj, entry)), True
    old_sha, new_sha = (hashlib.sha1(x).hexdigest() for x in (old, new))
    words = _utf8(new, "the new text")
    if not words.strip():
        raise UserError("the new text is empty")
    if words == _utf8(old, f"the file of {kind} {v}") and not read:  # the words of a line stand on its row
        raise UserError("nothing changed")
    entry["sha1"], entry["bytes"] = new_sha, len(new)
    if new != old:  # else only a line's words, which stand on its row
        entry.pop("typed", None)
        entry["edited"], entry["edited_by"] = now(), who
    looked_up(a, entry)
    if was == "rejected":
        entry["verdict"] = "pending"
    if a.note:
        add_note(entry, a.note, None, who)
    L.save(f"{oid(obj)} {kind} {v} amended by {who} (sha1 {old_sha[:8]} -> {new_sha[:8]}, "
           f"{len(old)} -> {len(new)} bytes): {entry['path']}", writes=[(entry["path"], new)] if new != old else [])
    print(f"{oid(obj)} {kind} {v} amended: {entry['path']}")


KEPT = ("still used elsewhere", "outside the project", "it could not be deleted",  # why a removed version's file stays
        "it reads as a key, so no copy of it is made")
KEPT_LINE = re.compile(rf"kept (v\d+) \(({'|'.join(KEPT)})\): (.+)")  # one stdout line per file kept; the desk reads it


def _remove(L: Ledger, a, kind_type: str, obj: dict, kind: str):
    """Take versions out of the ledger and delete their files, which the save copies to the backups first: with no copy
    nothing goes. The current version stays, unless all of them go. A file that stays is said, with why (KEPT_LINE)."""
    sl = _text_versions(a, kind_type, obj, kind)
    if a.note:
        raise refusal("A removed version takes no note.")
    cur = sl.get("current")
    expect = None if a.expect is None else {norm_v(x) for x in a.expect.split(",") if x.strip()}
    stay = []
    if a.path == "older":
        gone, stay = older_versions(sl)
    else:
        gone = list(sl["versions"]) if a.path == "all" else [get_version(sl, norm_v(a.path))]
    check_remove(kind, sl, gone, a.path == "all", stay)
    if expect is not None and expect != {x["v"] for x in gone}:
        raise refusal("The versions changed since this was shown; look again.")
    sl["versions"] = [x for x in sl["versions"] if x not in gone]
    if a.path == "all":
        sl["current"] = None
    number_gone(sl, max(vnum(x["v"]) for x in gone))
    named = _named_paths(L)
    L.save(*(f"{oid(obj)} {kind} {x['v']} removed by {actor()}"
             f"{' (was kept)' if x.get('verdict') in KEEP_MARKS else ''}: {x.get('path')}" for x in gone),
           deletes=[x["path"] for x in gone if x.get("path") and not _stays(L, abs_path(L, x["path"]).resolve(), named)])
    for x in gone:
        print(f"{oid(obj)} {kind} {x['v']} removed")
        why = _delete_file(L, abs_path(L, x["path"]).resolve(), named) if x.get("path") else None
        if why:
            print(f"kept {x['v']} ({why}): {x['path']}")
    if stay:
        print(f"{oid(obj)} {kind} {', '.join(x['v'] for x in stay)} not removed: protected by the director")


def _stays(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> str | None:
    """Why a removed version's file is not deleted (one of KEPT), None when it is."""
    if not files_.inside(L.dir, f):
        return KEPT[1]
    if f == L.path.resolve() or _in_use(L, f, named):
        return KEPT[0]
    return KEPT[3] if holds_a_key(f) else None  # the ledger names it, so its name alone is no reason


def _delete_file(L: Ledger, f: Path, named: tuple[set[str], set[str]]) -> str | None:
    """Delete a removed version's file; why it stays (one of KEPT) when it does. A file already gone is no news."""
    if not f.exists():
        return None
    why = _stays(L, f, named)
    if why:
        return why
    try:
        _retry(lambda: f.unlink(missing_ok=True), 3.0)
    except OSError:
        return KEPT[2]
    return None


def positive(seconds: float) -> float:
    if seconds <= 0:
        raise refusal("A shot is longer than 0 s.")
    return seconds


def plan_at(L: Ledger, path) -> str | None:
    """plan_words of the version whose file is at a path; None when it is no plan's."""
    f = Path(path).resolve()
    return next((plan_words(L, sc, x) for sc in L.data["scenes"] for x in slot("scene", sc, "plan")["versions"]
                 if x.get("path") and abs_path(L, str(x["path"])).resolve() == f), None)
