"""A shot plan as text: the file a version of it came as, with every word its rows (core/rows.py) say otherwise replaced. Where nothing differs
it is that file, letter for letter. Pure: the caller (fp.plan_words) brings the rows and what is known beside them."""
from __future__ import annotations

import re

from film_production import beats_check as bc
from film_production.core import model

CELLS = {"beats": "beats", "size": "size", "lens": "lens", "height": "height", "move": "move", "dur": "range_s", "intent": "intent", "cut": "cut_out"}
PARTS = {"want": "Want", "turn": "Changes", "reaction": "Reaction", "pause": "Pause", "why": "Because"}
HEADS = {"purpose": "Purpose", "value": "Value", "driver": "Driver", "tone": "Tone", "blocking": "Blocking"}
CANDIDATE = "[KEYFRAME CANDIDATE]"
TABLE = ["| " + " | ".join(bc.COLUMNS) + " |", "|" + "---|" * len(bc.COLUMNS)]


def line(x) -> str:
    """A value as it stands in one cell or line."""
    if isinstance(x, list):
        return " to ".join(line(y) for y in x)
    return f"{x:g}" if isinstance(x, (int, float)) and not isinstance(x, bool) else " ".join(str(x or "").split()).replace("|", "/")


def long(span) -> float | None:
    return round(span[1] - span[0], 3) if isinstance(span, list) and len(span) == 2 and all(isinstance(x, (int, float)) for x in span) else None


def _same(col: str, cell: str, said: str) -> bool:
    if col == "beats":
        return bc.parse_beat_spec(cell) == bc.parse_beat_spec(said) if said else not cell.strip()
    if col == "lens" and (m := bc.LENS_CELL.match(cell)):
        return m[1] == said
    return line(cell) == said


def _cells(row: dict, had: str | None) -> str:
    """A shot's row of the table; had: the one the text has."""
    cells = bc._cells(had) if had else [row["id"], *[""] * (len(bc.COLUMNS) - 1)]
    now = [row["id"], *[c if _same(col, c, row[col]) else row[col] for col, c in zip(bc.COLUMNS[1:], cells[1:])]]
    return had if had and now == cells else f"| {' | '.join(now)} |"


def _note(nn: str, f: dict, had: list[str] | None, names: list[str] | None) -> list[str] | None:
    """A shot's note; None when there is nothing to say of it. names: who is in the shot, where that is not what the note says."""
    then = model.of_plan("\n".join(["## Shot notes", *(had or [])]))[1].get(nn, {})
    differs = any(line(f.get(k)) != line(then.get(k)) for k in ("action", *PARTS)) or bool(f.get("keyframe_candidate")) != bool(then.get("keyframe_candidate"))
    if had and not differs:
        return had if names is None else [re.sub(r"\|[^\]]*\]", lambda _: f"| {', '.join(names)}]", had[0], count=1), *had[1:]]
    if not differs:
        return None
    out = line(f.get("action"))
    for k, word in PARTS.items():
        if x := line(f.get(k)):
            out += (". " if out and not re.search(r'[.!?]["\u201d)]*$', out) else " ") + f"{word}: {x}"
    who = ", ".join(names) if names is not None else then.get("names", "")
    return [f"[{nn} | {who}] {' '.join(out.split())}" + (f" {CANDIDATE}" if f.get("keyframe_candidate") else ""), *([""] if had and not had[-1].strip() else [])]


def _notes(body: list[str], shots: list[tuple[str, dict]], names: dict) -> list[str]:
    top, held, last = [], {}, None
    for x in body:
        if m := model.NOTE.match(x):
            last = held.setdefault(m[1], [])
        (top if last is None else last).append(x)
    if all(held.get(nn) == (_note(nn, f, held.get(nn), names.get(nn)) or None) for nn, f in shots) and set(held) <= {nn for nn, _ in shots}:
        return body
    return [*top, *(x for nn, f in shots for x in _note(nn, f, held.get(nn), names.get(nn)) or [])]


def _staged(body: list[str], shots: list[tuple[str, dict]]) -> list[str]:
    says, out, seen = {nn: line(f.get("staging")) for nn, f in shots}, [], set()
    for x in body:
        if not (m := model.STAGED.match(x)):
            out.append(x)
        elif says.get(m[1]):
            seen.add(m[1])
            out.append(x if line(model.ADDED.sub("", m[2])) == says[m[1]] else f"{m[1]}: {says[m[1]]}")
    end = len(out)
    while end and not out[end - 1].strip():
        end -= 1
    return [*out[:end], *(f"{nn}: {x}" for nn, x in says.items() if x and nn not in seen), *out[end:]]


def _head(head: list[str], scene: dict, track: str | None, places: list[str]) -> list[str]:
    then, out, seen = model.of_plan("\n".join(head))[0], [], set()
    for x in head:
        parts = []
        for part in x.split(" | "):
            m = model.HEAD.match(part)
            key = {"value line": "value"}.get(m[1].lower(), m[1].lower()) if m else None
            if key is None or key in seen or key not in scene or line(scene[key]) == line(then.get(key)):
                parts.append(part)
            elif line(scene[key]):
                parts.append(f"{m[1]}: {line(scene[key])}")
            seen.add(key)
        if parts:
            out.append(" | ".join(parts))
    at = max([0, *(i for i, x in enumerate(out, 1) if model.HEAD.match(x) or bc.TRACK_LINE.match(x) or bc.LOCATION_LINE.match(x))])
    out[at:at] = [f"{HEADS[k]}: {line(scene[k])}" for k in HEADS if k not in seen and line(scene.get(k))]
    text = "\n".join(out)
    if track and (m := bc.TRACK_LINE.search(text)) and m[1].lower() != track:
        text = text[:m.start(1)] + track + text[m.end(1):]
    if places and (m := bc.LOCATION_LINE.search(text)) and not {x.lower() for x in places} <= set(bc.location_names(text)):
        text = text[:m.start(1)] + ", ".join(x.replace(",", " ") for x in places) + text[m.end(1):]
    return text.split("\n")


def _section(text: str, name: str) -> tuple[int, int] | None:
    """The lines of a section, without its heading: (from, to)."""
    lines, at = text.split("\n"), None
    for i, x in enumerate(lines):
        if m := re.match(r"^##\s+(.+?)\s*$", x):
            if at is not None:
                return at, i
            if m[1].lower() == name:
                at = i + 1
    return (at, len(lines)) if at is not None else None


def _put(text: str, name: str, title: str, change) -> str:
    """The text with a section changed; one that is missing is added at the end when there is something to put in it."""
    lines, at = text.split("\n"), _section(text, name)
    if at is None:
        new = change([])
        return "\n".join([text.rstrip("\n"), "", f"## {title}", *new, ""]) if new else text
    return "\n".join([*lines[:at[0]], *change(lines[at[0]:at[1]]), *lines[at[1]:]])


def _table(body: list[str], rows: list[dict]) -> list[str]:
    at = [i for i, x in enumerate(body) if x.strip().startswith("|")]
    if not at:
        return [*TABLE, *(_cells(r, None) for r in rows), *(body or [""])]
    held = {bc._cells(body[i])[0]: body[i] for i in at[2:]}
    return [*body[:at[0]], *(body[i] for i in at[:2]), *(_cells(r, held.get(r["id"])) for r in rows), *(x for i, x in enumerate(body[at[0]:], at[0]) if i not in at)]


def printed(text: str, scene: dict, shots: list[tuple[str, dict]], beats: dict, structure: str | None = None, track: str | None = None,
            places: list[str] = (), names: dict | None = None) -> str:
    """The text (its beats are those of the list already) with these shots [(sh010, fields)]. beats: {sh010: the numbers it shows}; structure: the
    beats list's text, where its beats are not those the file was written over; names: {sh010: who is in it}, where the note says otherwise."""
    was = bc.load_plan(text)
    secs = [long(f.get("range_s")) for _, f in shots]
    rows = [{"id": nn, **{col: beats.get(nn, "") if col == "beats" else line(s) if col == "dur" and s is not None else "" if col == "dur" else line(f.get(key))
                          for col, key in CELLS.items()}} for (nn, f), s in zip(shots, secs)]
    if structure and (at := _section(structure, "structure")):
        text = _put(text, "structure", "Structure", lambda _: structure.split("\n")[at[0]:at[1]])
    text = _put(text, "shots", "Shots", lambda body: _table(body, rows))
    text = _put(text, "floor plan", "Floor plan", lambda body: _staged(body, shots))
    text = _put(text, "shot notes", "Shot notes", lambda body: _notes(body, shots, names or {}))
    total, count = round(sum(s or 0 for s in secs), 3), len(was.beats)

    def runtime(body):
        said = "\n".join(body)
        t, b = bc.RT_TOTAL.search(said), bc.RT_BEATS.search(said)
        if t and b and (float(t[1]), int(b[1])) != (total, count):
            for rule, x in ((bc.RT_TOTAL, line(total)), (bc.RT_BEATS, str(count)), (bc.RT_PER, f"{total / count:.2f}" if count else "0")):
                said = rule.sub(lambda m, x=x: m[0].replace(m[1], x, 1), said, count=1)
        return said.split("\n")
    if _section(text, "runtime"):
        text = _put(text, "runtime", "Runtime", runtime)
    lines = text.split("\n")
    end = next((i for i, x in enumerate(lines) if re.match(r"^##\s+", x)), len(lines))
    head = _head(lines[:end], scene, track, list(places))
    head = bc.CLIP_LEN.sub(lambda m: m[0] if float(m[1]) == total else m[0].replace(m[1], line(total), 1), "\n".join(head), count=1).split("\n")
    return "\n".join([*head, *lines[end:]])
