"""A clip that a take follows: the stretch itself, or a track made of it (track_make.py), and what the prompt says of it. The library entry of such a video keeps
`track`: {kind (kinds.TRACKS), of: the clip's rNNN, start, seconds}. The words are those of the test of 2026-12-31, in which HappyWan and MAGI-2 followed all four."""
from __future__ import annotations

import re

WHAT = {
    "depth": "a depth map of a performance: light grey is near, black is far. {the} grey figure",
    "skeleton": "a drawn skeleton of a performance: coloured lines are the limbs, white dots are the joints. {the} skeleton",
    "motion": "a chart of the motion in a performance: each dot is one spot that is followed, its tail shows where it just was. The dots that swing are the body of",
    "raw": "a filmed performance. {the} performer",
}
NOT = {
    "depth": "Take nothing of how {v} looks: no grey, no black background, no blank silhouette.",
    "skeleton": "Take nothing of how {v} looks: no lines, no dots, no black background.",
    "motion": "Take nothing of how {v} looks: no dots, no lines, no black background.",
    "raw": "Take nothing else of {v}: not its person, clothes, place, light or caption.",
}
HEAD = re.compile(r"^\W*(?:shot\s*)?\d+(?:\.\d+)?\s*s?\s*[-–—|]\s*\d|^#+\s*Action\b", re.I)  # the first shot: what the files are is said before it
FILE = re.compile(r"^[\s*>`\[@-]*(?:image|video|audio)[ _]?\d+[`*\]]*\s*(?:is\b|are\b|shows\b|gives\b|:)", re.I)  # a sentence that says what a file is
ORDER = re.compile(r"^(?:follow|take nothing|take only|ignore|copy|do not copy)\b", re.I)  # one that goes on about the file before it


def said(track: dict) -> str:
    """A track in words: "depth of r012, 3 to 11 s"."""
    a, n = float(track["start"]), float(track["seconds"])
    return f"{'the clip' if track['kind'] == 'raw' else track['kind']} of {track['of']}, {a:g} to {a + n:g} s"


def lines(kind: str, m, n: int, who: str | None = None, picture: int | None = None) -> str:
    """What the prompt of a model says of its nth video. who: whose the motion is; picture: the number of the picture that shows them."""
    v, whom = m.file_name("video", n), None
    if who:
        whom = who + (f", shown in {m.file_name('image', picture)}" if picture else "")
    what = WHAT[kind] if m.timed else WHAT[kind].replace("grey figure", "figure").replace("light grey", "light")  # Seedance's check refuses a grey figure
    if kind == "motion":
        what = f"{what} {whom or 'the people of this take'}; the dots around them are the ground."
    else:
        what = what.format(the="The") + (f" is {whom}." if whom else " stands for whoever this take shows there.")
    text = f"{what} Follow {v}: every step, arm and turn, the place in the frame, the timing and the camera. {NOT[kind].format(v=v)}"
    return f"{v} is {text}" if m.timed else f"- `{v}`: {text}"


def _apart(row: str, name: str) -> tuple[list[str], int] | None:
    """The sentences of a line without those that say what the video `name` is, and where the first of them stood; None: it says nothing of it."""
    says = re.compile(rf"(?:^[\s*>`\[@-]*|\b(?:in|of|from)\s+){re.escape(name)}[`*\]]*\s*(?:is\b|are\b|shows\b|gives\b|:)", re.I)
    xs, gone, i = re.split(r"(?<=[.!?])\s+", row), [], 0
    mine = lambda x: bool(says.search(x)) and (not FILE.match(x) or bool(says.match(x)))  # noqa: E731
    while i < len(xs):
        if not mine(xs[i]):
            i += 1
            continue
        while i < len(xs) and (mine(xs[i]) or ORDER.match(xs[i])):
            gone.append(i)
            i += 1
            if i + 1 < len(xs) and not mine(xs[i]) and not ORDER.match(xs[i]) and not FILE.match(xs[i]) and ORDER.match(xs[i + 1]) and name.lower() in xs[i + 1].lower():
                gone.append(i)  # one in the middle: who the figure in it is
                i += 1
    return ([x for i, x in enumerate(xs) if i not in gone], gone[0]) if gone else None


def put(text: str, words: str, m, n: int) -> tuple[str, bool]:
    """(a prompt that says these words of its nth video, whether it names that video elsewhere too). They take the place of the sentences before the first shot that say
    what the video is, else they stand behind the lines of the other files, else first. No other sentence is touched."""
    rows, name = text.replace("\r\n", "\n").split("\n"), m.file_name("video", n)
    head, out, there = next((i for i, x in enumerate(rows) if HEAD.match(x)), len(rows)), [], False
    for i, row in enumerate(rows):
        if i >= head or not (got := _apart(row, name)):
            out.append(row)
            continue
        left, at = ([], 0) if not m.timed else got  # a list of definitions has one file a line
        if not there:
            left.insert(at, "\0")
        there = True
        if left:
            out.append(" ".join(left))
    if not there:
        before = [i for i, x in enumerate(rows[:head]) if FILE.match(x) or not m.timed and re.match(r"##\s+Subject\b", x)]
        at, gap = before[-1] + 1 if before else 0, [""] if m.timed else []
        out[at:at] = [*(gap if at else []), "\0", *(gap if out[at:at + 1] != [""] else [])]
    new = "\n".join(out)
    return new.replace("\0", words), bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", new, re.I))
