"""What a first draft assumed: the lines it marked [added] and the questions it left open, each to accept or strike.
Pure: it reads no file and no ledger. The marks are the first-draft routines' own (pipelines/film/01-premise/story.md).

find(text) -> [{"line", "end", "is": added | question, "text", "under"}]: line and end are its first and last line (from 1), text all that
a strike takes, under how many lines stand under it and stay when it goes (a scene's lines, a list item's own list).
settle(text, kind, accept, strike) -> the text with those items settled, or a ValueError with a plain sentence. An
accepted line loses its mark; an accepted question stays and is marked [left open]; a struck one goes, alone, and the
list it was in is numbered again. In a beats list the count and the structure's beat numbers follow."""
from __future__ import annotations

import re

MARK = re.compile(r"[ \t]*(`?)\[added(?::[^\]\n]*)?\]\1", re.I)  # [added], or [added: what of it]
TELLS = re.compile(r"\b(?:marked|mark|with|is|means?)\s+`?\[added", re.I)  # the draft's own word on what the mark means
LEFT = "[left open]"
HEADING = re.compile(r"^(#{1,6})\s+\S")
ITEM = re.compile(r"^(\s*)(?:[-*+]|(\d+)([.)]))\s+(?=\S)")
QUESTIONS = re.compile(r"^\W*open questions?\b\W*", re.I)
LABEL = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?\*\*[^*]+\*\*")
NAMED = re.compile(r"^\s*(?:\*\*)?[^\W\d_][\w .'()-]{0,40}:(?:\*\*)?(?:\s|$)")  # Place: the hall; MARA: Who is it?
ASKS = re.compile(r"\?\W*$")
WRAP = 50  # the least width a paragraph is taken to be wrapped at
GOES_ON = re.compile(r"(?:,|(?:^|\s)(?:an?|the|and|or|but|nor|my|your|our|their|its))$")  # how no whole line of its own ends
NONE = re.compile(r"^\W*(?:none|nothing|n/?a|no open questions?)(?:\s+(?:yet|now|open|left))?\W*$", re.I)


class _Unit:
    """A line with the lines that carry it on: a heading, a list item or a line of its own."""

    def __init__(self, start: int, line: str):
        self.start, self.end = start, start + 1  # [start, end) in the text's lines
        head, item = HEADING.match(line), ITEM.match(line)
        self.level = len(head[1]) if head else 0
        self.indent = len(item[1].expandtabs(4)) if item else None  # None: not a list item
        self.number = int(item[2]) if item and item[2] else None


def _units(lines: list[str]) -> list[_Unit]:
    """The text's units. A line carries on the one before it only when it plainly does: it is set in under a list item, or
    it goes on with a wrapped sentence. In doubt two lines are two units, so no strike takes words beside a marked line."""
    out: list[_Unit] = []
    for i, line in enumerate(lines):
        last = out[-1] if out else None
        if not line.strip():
            continue
        joins = last is not None and last.end == i and not last.level and not HEADING.match(line) and not ITEM.match(line)
        if joins and ((last.indent is not None and _indent(line) > last.indent)
                      or (not NAMED.match(line) and _wrapped(lines, i))):
            last.end = i + 1
        else:
            out.append(_Unit(i, line))
    return out


def _wrapped(lines: list[str], i: int) -> bool:
    """Whether line i goes on with the sentence of the line before it: that one stops at a comma or a word that needs the
    next, and is as wide as its paragraph lets it be (the first word of line i did not fit). A line that could be whole
    without its full stop is taken for one."""
    if not GOES_ON.search(lines[i - 1].rstrip()):
        return False
    first = last = i
    while first and lines[first - 1].strip():
        first -= 1
    while last < len(lines) and lines[last].strip():
        last += 1
    width = max(len(MARK.sub("", x).rstrip()) for x in lines[first:last])  # a mark was put on after the wrapping
    return width >= WRAP and len(lines[i - 1].rstrip()) + 1 + len(lines[i].split()[0]) > width


def _indent(line: str) -> int:
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def _under(units: list[_Unit], k: int, lines: list[str]) -> int:
    """The index after the last unit that stands under unit k: a heading's section, a list item's own list."""
    u, j = units[k], k + 1
    if u.level:
        while j < len(units) and not 0 < units[j].level <= u.level:
            j += 1
    elif u.indent is not None:
        while j < len(units) and not units[j].level and _indent(lines[units[j].start]) > u.indent:
            j += 1
    return j


def _questions(units: list[_Unit], lines: list[str]) -> tuple[set[int], set[int]]:
    """(the units that are open questions, those of them written on the label's own line)."""
    found, inline = set(), set()

    def asks(x: _Unit) -> bool:
        return bool(ASKS.search(MARK.sub("", lines[x.end - 1])))

    def named(x: _Unit) -> bool:  # another field of the text (Length: 30 s), which no question is
        return x.indent is None and bool(NAMED.match(lines[x.start])) and not asks(x)

    for k, u in enumerate(units):
        if not QUESTIONS.match(ITEM.sub("", lines[u.start]) if not u.level else lines[u.start]):
            continue
        if u.level:
            mine = [j for j in range(k + 1, _under(units, k, lines)) if not units[j].level and not named(units[j])]
        else:
            rest, mine = _words(lines, u, True), []
            if rest:
                found.add(k)
                inline.add(k)
            for j in range(k + 1, len(units)) if not NONE.match(rest) else ():  # "none": what follows is something else
                x = units[j]
                if (x.level or LABEL.match(lines[x.start]) or named(x)
                        or (u.indent is not None and x.indent is not None and x.indent <= u.indent)):
                    break
                mine.append(j)
        if any(NONE.match(_words(lines, units[j])) for j in mine):  # "none" on a line of its own: only a list says otherwise
            mine = [j for j in mine if units[j].indent is not None]
        # with a list its items are the questions, not the words around it; without one every line is, but one that leads
        # up to a question in its paragraph
        listed = any(units[j].indent is not None for j in mine)

        def leads(j: int) -> bool:
            while j + 1 in mine and units[j].end == units[j + 1].start:
                j += 1
                if asks(units[j]):
                    return True
            return False
        found.update(j for j in mine if asks(units[j]) or units[j].indent is not None or not (listed or leads(j)))
    return found, inline


def _words(lines: list[str], u: _Unit, inline: bool = False) -> str:
    said = " ".join(" ".join(lines[u.start:u.end]).split())
    said = re.sub(r"^#+\s+", "", said) if u.level else ITEM.sub("", said)
    return MARK.sub("", QUESTIONS.sub("", said) if inline else said).strip()


def _found(lines: list[str], units: list[_Unit]) -> list[tuple[int, str, bool]]:
    """[(unit, added | question, whether it stands on its label's line)] in the text's order."""
    questions, inline = _questions(units, lines)
    out = []
    for k, u in enumerate(units):
        own = " ".join(lines[u.start:u.end])
        if k in questions:
            said = _words(lines, u, k in inline)
            if LEFT not in own.lower() and said and not NONE.match(said):
                out.append((k, "question", k in inline))
        elif MARK.search(own) and not TELLS.search(own):
            out.append((k, "added", False))
    return out


def find(text: str) -> list[dict]:
    lines = text.replace("\r\n", "\n").split("\n")
    units = _units(lines)
    out = []
    for k, what, inline in _found(lines, units):
        under = units[k + 1:_under(units, k, lines)]
        out.append({"line": units[k].start + 1, "is": what, "end": units[k].end, "text": _words(lines, units[k], inline), "under": len(under)})
    return out


def beat_lines(text: str, beats_check) -> list[tuple[int, int, int, str]]:
    """The numbered beats under ## Beats: [(its number, its first line and the line after its last, from 0; its words with
    their tags, a beat wrapped over several lines as one)]. A numbered line anywhere else is no beat."""
    lines = text.replace("\r\n", "\n").split("\n")
    out, inside = [], False
    for u in _units(lines):
        if head := re.match(r"^##\s+(.+?)\s*$", lines[u.start]):
            inside = head[1].lower() == "beats"
        elif inside and (m := beats_check.BEAT_LINE.match(lines[u.start])):
            out.append((int(m[1]), u.start, u.end, " ".join(" ".join([m[2], *lines[u.start + 1:u.end]]).split())))
    return out


def beat_tags(text: str, beats_check) -> re.Pattern:
    """What of a beat's line is a tag and not its words: [added] and the tag of the list's own conceit."""
    con = beats_check.conceit("\n".join(beats_check.load_plan(text, beats_only=True).head))
    return re.compile(r"\s*\[\s*(added|" + (re.escape(con["key"]) if con else "(?!)") + r")\s*(?::\s*([^\]]*?))?\s*\]", re.I)


def reword(text: str, n: int, said: str, beats_check) -> str:
    """A beats list with the words of beat n changed, all its lines; the tags it has stay, the [added] mark does not."""
    said, lines = " ".join(said.split()), text.replace("\r\n", "\n").split("\n")
    if not said:
        raise ValueError("A beat needs words. To take it out, press Take it out.")
    for num, start, end, was in beat_lines(text, beats_check):
        if num == n:
            tags = [m[0].strip() for m in beat_tags(text, beats_check).finditer(was) if m[1].lower() != "added"]
            head = lines[start][:beats_check.BEAT_LINE.match(lines[start]).start(2)].rstrip()
            lines[start:end] = [" ".join([head, said, *(t for t in tags if t not in said)])]
            return "\n".join(lines)
    raise ValueError(f"There is no beat {n} in the list as it is now. Look again.")


def settle(text: str, kind: str, accept: set[int], strike: set[int], beats_check=None) -> str:
    lines = text.replace("\r\n", "\n").split("\n")
    units = _units(lines)
    items = {units[k].start + 1: (k, what, inline) for k, what, inline in _found(lines, units)}
    if accept & strike or not accept | strike or not accept | strike <= items.keys():
        raise ValueError("What was to be accepted or struck is not in the text as it is now. Look again.")
    out: list[str | None] = list(lines)
    gone: set[int] = set()
    for line in strike:
        k, _, inline = items[line]
        u = units[k]
        if inline:  # the label stays
            out[u.start] = re.match(r"^(\s*(?:[-*+]\s+|\d+[.)]\s+)?\W*open questions?\b\W*)", lines[u.start], re.I)[1].rstrip() + " none"
            out[u.start + 1:u.end] = [None] * (u.end - u.start - 1)
            continue
        gone.add(k)
    for line in accept:
        k, what, _ = items[line]
        u = units[k]
        for i in range(u.start, u.end):
            out[i] = MARK.sub("", lines[i])
        if what == "question":
            out[u.end - 1] = f"{out[u.end - 1].rstrip()} {LEFT}"
    return _without(text, lines, units, out, gone, kind, beats_check)


def _without(text: str, lines: list[str], units: list[_Unit], out: list, gone: set[int], kind: str, beats_check) -> str:
    """The text when the units `gone` are out of it, its lists numbered again; out: its lines as they are to be."""
    for k in gone:
        for i in range(units[k].start, units[k].end):
            out[i] = None
    new = _renumber(units, gone, out)
    for k in gone:  # the blank line before a block goes with it when one follows too
        i, j = units[k].start - 1, units[k].end
        while j < len(out) and out[j] is None:
            j += 1
        while i >= 0 and out[i] is None:
            i -= 1
        if i >= 0 and out[i] is not None and not out[i].strip() and (j == len(out) or not out[j].strip()) and i != len(out) - 1:
            out[i] = None
    if kind == "beats" and beats_check is not None and gone:
        _beats(lines, units, out, new, beats_check)
    said = "\n".join(x for x in out if x is not None)
    if not said.strip():
        raise ValueError("Striking these leaves nothing of the text. Keep a line, or remove the version.")
    if kind == "beats" and beats_check is not None:
        _in_order(text, said, beats_check)
    return said if said.endswith("\n") or not text.endswith("\n") else said + "\n"


def _in_order(text: str, said: str, bc) -> None:
    was, now = (bc.check(bc.load_plan(t, True), True)[0] for t in (text, said))
    if now and not was:  # a list that was in order stays so
        raise ValueError(f"The beats list would not be in order any more: {now[0]}. Edit the whole list instead.")


def drop(text: str, n: int, beats_check) -> str:
    """A beats list without beat n; those after it move up."""
    lines = text.replace("\r\n", "\n").split("\n")
    units, beats = _units(lines), beat_lines(text, beats_check)
    start = next((s for num, s, _, _ in beats if num == n), None)
    if start is None:
        raise ValueError(f"There is no beat {n} in the list as it is now. Look again.")
    if len(beats) == 1:
        raise ValueError("It is the only beat of the scene. Change its words instead.")
    return _without(text, lines, units, list(lines), {next(k for k, u in enumerate(units) if u.start == start)}, "beats", beats_check)


def swap(text: str, n: int, bc) -> str:
    """A beats list in which beats n and n + 1 have changed places: their words and tags move, the numbers stay in order, and
    so does the structure, which names its beats by place."""
    lines, at = text.replace("\r\n", "\n").split("\n"), {num: (a, b) for num, a, b, _ in beat_lines(text, bc)}
    if n not in at or n + 1 not in at:
        raise ValueError("There is no beat to change places with. Look again.")
    (a, b), (c, d) = at[n], at[n + 1]
    one, two = lines[a:b], lines[c:d]
    for part, num in ((one, n + 1), (two, n)):
        part[0] = re.sub(r"\d+", str(num), part[0], count=1)
    return "\n".join([*lines[:a], *two, *lines[b:c], *one, *lines[d:]])


def first_beat(name: str, said: str) -> str:
    """The beats list of a scene that has none, with its first beat."""
    said = " ".join(said.split())
    if not said:
        raise ValueError("A beat needs words.")
    return f"# {name}: beats\n\n## Beats\n\n1. {said}\n\nCount: 1 beat\n"


def put_in(text: str, after: int, said: str, bc) -> str:
    """A beats list with one more beat, after beat `after` (0: before the first) and in the same part of the structure; those
    behind it move down."""
    said, lines = " ".join(said.split()), text.replace("\r\n", "\n").split("\n")
    beats = beat_lines(text, bc)
    if not said:
        raise ValueError("A beat needs words.")
    if not beats or after and after not in [n for n, *_ in beats]:
        raise ValueError(f"There is no beat {after or 1} in the list as it is now. Look again.")
    if [n for n, *_ in beats] != list(range(1, len(beats) + 1)):
        raise ValueError("The beats are not numbered 1, 2, 3 in this list. Edit the whole list instead.")
    place = next(i for i, x in enumerate(lines) if re.match(r"^##\s+beats\s*$", x, re.I))
    end = next((i for i in range(place + 1, len(lines)) if re.match(r"^##\s", lines[i])), len(lines))
    for i, line in enumerate(lines):
        if place < i < end and bc.COUNT_LINE.match(line):
            lines[i] = re.sub(r"\d+", str(len(beats) + 1), line, count=1)
        m = bc.STRUCT_BEATS.search(line.rstrip()) if bc.STRUCT_LINE.match(line) else None
        if nums := bc.parse_beat_spec(m[1]) if m else None:
            now = sorted([x + (x > after) for x in nums] + ([after + 1] if max(after, 1) in nums else []))
            lines[i] = f"{line[:m.start()]}{'beat' if len(now) == 1 else 'beats'} {bc._spans(now)}"
    for n, start, _, _ in beats:
        if n > after:
            lines[start] = re.sub(r"\d+", str(n + 1), lines[start], count=1)
    at = next(e for n, _, e, _ in beats if n == after) if after else beats[0][1]
    lines.insert(at, f"{after + 1}. {said}")
    out = "\n".join(lines)
    _in_order(text, out, bc)
    return out


def _renumber(units: list[_Unit], gone: set[int], out: list) -> dict[int, int]:
    """Number again, in order, each list that ran 1, 2, 3 and lost an item. {the unit: its new number}."""
    new: dict[int, int] = {}
    done: set[int] = set()
    for k in sorted(gone):
        u = units[k]
        if u.number is None or k in done:
            continue
        group = [k]
        for step in (-1, 1):
            j = k + step
            while 0 <= j < len(units) and not units[j].level and units[j].indent is not None and units[j].indent >= u.indent:
                if units[j].indent == u.indent:
                    if units[j].number is None:
                        break
                    group.append(j)
                j += step
        group.sort()
        done.update(group)
        first = units[group[0]].number
        if [units[j].number for j in group] != list(range(first, first + len(group))):
            continue
        for n, j in enumerate((j for j in group if j not in gone), first):
            new[j] = n
            i = units[j].start
            out[i] = re.sub(r"^(\s*)\d+", lambda m, n=n: f"{m[1]}{n}", out[i])
    return new


def _beats(lines: list[str], units: list[_Unit], out: list, new: dict[int, int], bc) -> None:
    """The count line and the structure's beat numbers after beats were struck."""
    place = next((i for i, x in enumerate(lines) if re.match(r"^##\s+beats\s*$", x, re.I)), None)
    if place is None:
        return
    end = next((i for i in range(place + 1, len(lines)) if re.match(r"^##\s", lines[i])), len(lines))
    was = {units[k].number: k for k in range(len(units)) if place < units[k].start < end and units[k].number is not None
           and bc.BEAT_LINE.match(lines[units[k].start])}
    left = {n: new.get(k, n) for n, k in was.items() if out[units[k].start] is not None}
    if len(left) == len(was):
        return
    for i, line in enumerate(lines):
        if out[i] is None:
            continue
        if place < i < end and bc.COUNT_LINE.match(line):
            out[i] = re.sub(r"\d+", str(len(left)), out[i], count=1)
        m = bc.STRUCT_BEATS.search(line.rstrip()) if bc.STRUCT_LINE.match(line) else None
        nums = bc.parse_beat_spec(m[1]) if m else None
        if not nums:
            continue
        still = [left[n] for n in nums if n in left]
        if not still:
            raise ValueError(f"It is all there is of this part of the scene: {re.sub(r'[^0-9A-Za-z.]+$', '', line[:m.start()].strip())}. "
                             "Change its words, or add another beat after it first.")
        word = "beat" if len(still) == 1 else "beats"
        out[i] = f"{line[:m.start()]}{word} {bc._spans(still)}"
