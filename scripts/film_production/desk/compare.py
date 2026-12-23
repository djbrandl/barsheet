"""Two texts side by side, for GET .../compare and for what an undo would change. Pure: it reads no file and no ledger.

rows(a, b) -> [{"is": same | changed | added | removed, "a": side, "b": side}], a side being {"n": the line's number,
"text": [[words, marked], ...]} or None where the other text has no such line. marked: the words that differ (in a very long line, the sentences)."""
from __future__ import annotations

import re
import time
from collections import Counter
from difflib import SequenceMatcher

WORDS = re.compile(r"\s+|\w+|[^\w\s]")
NUMBER = re.compile(r"^\s*\d+[.)]\s+")  # a list's own numbering: lines are matched without it, a new number is a change
ALIKE = 0.45  # how much two lines share before one is read as the other, changed
NEAR = 6  # how far ahead a changed line is looked for
LONG = 200_000  # characters in both texts past which lines are compared whole, never word by word
WIDE = 1_000  # characters in a line past which it is compared by sentences, not words
SENTENCE = re.compile(r"[^.!?]*(?:[.!?]+[\"'\u2019\u201d)\]]*\s*|$)")
ENOUGH = 1.5  # seconds of comparing after which the changed lines that are left are shown whole
MANY = 20_000  # pairs of like lines past which the ones a text repeats are not used to line the texts up


def _side(n: int, text) -> dict:
    return {"n": n, "text": text if isinstance(text, list) else [[text, False]]}


def _cut(x: str, y: str) -> list[list[str]]:
    """Two lines in the pieces they are compared by: words, or sentences when one is wide. (From 200 pieces on,
    SequenceMatcher leaves out by itself what a line repeats, which keeps a line of one word a thousand times quick.)"""
    by = WORDS if max(len(x), len(y)) <= WIDE else SENTENCE
    return [[t for t in by.findall(line) if t] for line in (x, y)]


def _pair(x: str, y: str) -> tuple[list, list]:
    """Both lines cut into runs, the words that differ marked."""
    p, q = _cut(x, y)
    a, b = [], []
    for tag, i, j, k, m in SequenceMatcher(None, p, q).get_opcodes():
        for out, words in ((a, p[i:j]), (b, q[k:m])):
            if words:
                out.append(["".join(words), tag != "equal"])
    return a, b


def _alike(x: str, y: str) -> float:
    """How much of two lines is the same words, 0 when it is too little to read one as the other, changed."""
    x, y = NUMBER.sub("", x), NUMBER.sub("", y)
    s = SequenceMatcher(None, *([t for t in cut if not t.isspace()] for cut in _cut(x, y)))
    share = s.ratio() if x.strip() and y.strip() and s.quick_ratio() >= ALIKE else 0
    return share if share >= ALIKE else 0


def _lines_up(xs: list[str], ys: list[str]) -> list[tuple]:
    """Which lines of the two texts stand for each other. Blank lines only go along with their neighbours. SequenceMatcher
    looks at every pair of like lines again for each stretch it finds, and cannot be stopped, so with too many pairs the
    lines that make them (the ones a text repeats) only go along too."""
    p, q = ([NUMBER.sub("", t) for t in lines] for lines in (xs, ys))
    there, here = Counter(p), Counter(q)
    pairs = {t: n * there[t] for t, n in here.items() if t.strip() and there[t]}
    left, along = sum(pairs.values()), set()
    for t in sorted(pairs, key=pairs.get, reverse=True):
        if left <= MANY or pairs[t] == 1:
            break
        along.add(t)
        left -= pairs[t]
    return SequenceMatcher(lambda t: not t.strip() or t in along, p, q, autojunk=False).get_opcodes()


def rows(a: str, b: str) -> list[dict]:
    xs, ys = (t.replace("\r\n", "\n").rstrip("\n").split("\n") if t.strip() else [] for t in (a, b))
    until = time.monotonic() + (ENOUGH if len(a) + len(b) <= LONG else 0)
    out = []

    def both(i, j) -> None:
        if xs[i] == ys[j]:
            return out.append({"is": "same", "a": _side(i + 1, xs[i]), "b": _side(j + 1, ys[j])})
        p, q = _pair(xs[i], ys[j]) if time.monotonic() < until else ([[xs[i], True]], [[ys[j], True]])
        out.append({"is": "changed", "a": _side(i + 1, p), "b": _side(j + 1, q)})

    def one(i, j) -> None:  # the line of only one of them
        out.append({"is": "removed", "a": _side(i + 1, xs[i]), "b": None} if j is None else
                   {"is": "added", "a": None, "b": _side(j + 1, ys[j])})

    for tag, i, i2, j, j2 in _lines_up(xs, ys):
        if tag == "equal":
            for k in range(i2 - i):
                both(i + k, j + k)
            continue
        while i < i2:
            near = [(_alike(xs[i], ys[k]), -k) for k in range(j, min(j + NEAR, j2))] if time.monotonic() < until else []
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
