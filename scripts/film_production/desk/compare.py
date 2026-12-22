"""Two texts side by side, for GET .../compare and for what an undo would change. Pure: it reads no file and no ledger.

rows(a, b) -> [{"is": same | changed | added | removed, "a": side, "b": side}], a side being {"n": the line's number,
"text": [[words, marked], ...]} or None where the other text has no such line. marked: the words that differ."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

WORDS = re.compile(r"\s+|\w+|[^\w\s]")
NUMBER = re.compile(r"^\s*\d+[.)]\s+")  # a list's own numbering: lines are matched without it, a new number is a change
ALIKE = 0.45  # how much two lines share before one is read as the other, changed
NEAR = 6  # how far ahead a changed line is looked for
MANY = 8_000  # lines in both texts past which the ones that keep coming back (blank ones) anchor nothing: far quicker
LONG = 200_000  # characters in both texts past which lines are compared whole, never word by word


def _side(n: int, text) -> dict:
    return {"n": n, "text": text if isinstance(text, list) else [[text, False]]}


def _pair(x: str, y: str) -> tuple[list, list]:
    """Both lines cut into runs, the words that differ marked."""
    p, q = WORDS.findall(x), WORDS.findall(y)
    a, b = [], []
    for tag, i, j, k, m in SequenceMatcher(None, p, q, autojunk=False).get_opcodes():
        for out, words in ((a, p[i:j]), (b, q[k:m])):
            if words:
                out.append(["".join(words), tag != "equal"])
    return a, b


def _alike(x: str, y: str) -> float:
    """How much of two lines is the same words, 0 when it is too little to read one as the other, changed."""
    x, y = NUMBER.sub("", x), NUMBER.sub("", y)
    s = SequenceMatcher(None, *([t for t in WORDS.findall(line) if not t.isspace()] for line in (x, y)), autojunk=False)
    share = s.ratio() if x.strip() and y.strip() and s.quick_ratio() >= ALIKE else 0
    return share if share >= ALIKE else 0


def rows(a: str, b: str) -> list[dict]:
    xs, ys = (t.replace("\r\n", "\n").rstrip("\n").split("\n") if t.strip() else [] for t in (a, b))
    fine = len(a) + len(b) <= LONG
    out = []

    def both(i, j) -> None:
        if xs[i] == ys[j]:
            return out.append({"is": "same", "a": _side(i + 1, xs[i]), "b": _side(j + 1, ys[j])})
        p, q = _pair(xs[i], ys[j])
        out.append({"is": "changed", "a": _side(i + 1, p), "b": _side(j + 1, q)})

    def one(i, j) -> None:  # the line of only one of them
        out.append({"is": "removed", "a": _side(i + 1, xs[i]), "b": None} if j is None else
                   {"is": "added", "a": None, "b": _side(j + 1, ys[j])})

    for tag, i, i2, j, j2 in SequenceMatcher(None, *([NUMBER.sub("", t) for t in lines] for lines in (xs, ys)),
                                             autojunk=len(xs) + len(ys) > MANY).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i):
                both(i + k, j + k)
            continue
        while i < i2:
            near = [(_alike(xs[i], ys[k]), -k) for k in range(j, min(j + NEAR, j2))] if fine else []
            share, hit = max(near, default=(0, 0))
            hit = -hit
            if share:
                for k in range(j, hit):
                    one(i, k)
                both(i, hit)
                j = hit + 1
            else:
                one(i, None)
            i += 1
        for k in range(j, j2):
            one(i, k)
    return out
