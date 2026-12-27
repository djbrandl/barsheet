"""A scene's beats as rows with ids (core/rows.py): every press on them and its Undo, a text read into rows, a ledger from before."""
from __future__ import annotations

import copy
import json
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import server  # noqa: E402

fp = server.fp
rows, assumed = fp.rows_, server.assumed
SID, SHOTS = "s01", ("s01_a", "s01_b", "s01_c")


def plain(x):
    """The ledger but for its log, its clock and the numbers that are never given again."""
    return ({k: plain(y) for k, y in x.items() if k not in ("log", "updated", "removed_max") and not k.endswith("_seq")} if isinstance(x, dict)
            else [plain(y) for y in x] if isinstance(x, list) else x)


class Refused(Exception):
    pass


class World:
    """A world with a scene of three shots, and the desk's own presses on its beats (server.App), run in this process."""

    def __init__(self, root: Path, capsys):
        self.p, self.capsys, self.app = root / "w", capsys, server.App(root)
        self.app.run_checked = lambda name, script, argv: self.fp(*argv)
        self.fp("init", str(self.p), "--title", "W")
        self.fp("cast", str(self.p), "add", "Vera", "--about", "a tailor")
        self.fp("scene", str(self.p), "add", SID, "--name", "One")
        for i, sh in enumerate(SHOTS):
            self.fp("shot", str(self.p), SID, "add", sh, "--range", str(i), str(i + 1))

    def fp(self, *argv):
        code = fp.main([str(x) for x in argv])
        out = self.capsys.readouterr()
        if code:
            raise Refused(out.err or out.out)
        return out.out, out.err

    def ledger(self) -> dict:
        return fp.Ledger(str(self.p)).load().data

    def scene(self) -> dict:
        return self.ledger()["scenes"][0]

    def ids(self) -> list[str]:
        return [r["id"] for r in rows.of(self.scene())]

    def shows(self) -> dict:
        sc = self.scene()
        return {sh["id"]: rows.numbers(sc, sh.get("beats")) for sh in sc["shots"]}

    def snap(self) -> dict:
        return {f: f.read_bytes() for f in [self.p / "production.json", *(self.p / "scenes").rglob("*.md")]}

    def back(self, snap: dict) -> None:
        for f in (self.p / "scenes").rglob("*.md"):
            if f not in snap:
                f.unlink()
        for f, raw in snap.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(raw)

    def last(self) -> int:
        return self.ledger()["log"][-1]["n"]

    def undo(self, n: int) -> None:
        self.fp("revert", self.p, n)

    # -------------------------------------------------------------- the presses; a beat is said by its id
    def press(self, what: str, *a) -> None:
        L = fp.Ledger(str(self.p)).load()
        sc = L.data["scenes"][0]
        cur, held = fp.current(fp.slot("scene", sc, "beats")), [r["id"] for r in rows.of(sc)]
        v = {"scope": SID, "kind": "beats"}
        at = {**v, "v": cur["v"], "base": fp.words_mark(self.p, cur)} if cur else v
        n = lambda i: held.index(i) + 1  # noqa: E731
        try:
            if what == "first":
                self.app.beat_first("w", self.p, L, {**v, "text": a[0]})
            elif what == "add":
                self.app.beat_add("w", self.p, L, {**at, "after": n(a[0]) if a[0] else 0, "text": a[1]})
            elif what == "set":
                self.app.beat_set("w", self.p, L, {**at, "n": n(a[0]), "text": a[1]})
            elif what == "move":
                self.app.beat_move("w", self.p, L, {**at, "n": n(a[0]), "step": a[1]})
            elif what == "remove":
                self.app.beat_remove("w", self.p, L, {**at, "n": n(a[0])})
            elif what == "strike":
                line = next(b["added"] for b in self.app.beats_view(self.p, sc)["beats"] if b["n"] == n(a[0]))
                self.app.text_settle("w", self.p, L, {**at, "accept": [], "strike": [line]})
            elif what == "text":
                self.app.text_new("w", self.p, L, {**v, "text": a[0]})
            elif what == "use":
                self.fp("review", self.p, SID, "beats", a[0], "use")
            elif what == "shot":  # the ids of beats, and numbers that are no beat
                self.fp("shot", self.p, SID, "set", a[0], "--beats", ",".join(x if x.isdigit() else str(n(x)) for x in a[1]))
        except (server.HttpError, ValueError, KeyError, StopIteration) as exc:
            raise Refused(str(exc))


@pytest.fixture
def world(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    monkeypatch.setattr(fp, "now", lambda: "2026-12-27T00:00:00Z")
    return World(tmp_path, capsys)


def text(*beats) -> str:
    return "# One: beats\n\nPurpose: they meet\n\n## Beats\n\n" + "".join(f"{n}. {b}\n" for n, b in enumerate(beats, 1)) + f"\nCount: {len(beats)} beats\n"


def some(rnd, w: World, k: int) -> tuple:
    """A press that can be made now, whatever it does."""
    sc = w.scene()
    held, versions = rows.of(sc), [x["v"] for x in fp.slot("scene", sc, "beats")["versions"]]
    ids, what = [r["id"] for r in held], rnd.choice(("add", "add", "set", "move", "remove", "strike", "text", "use", "shot", "shot", "shot"))
    words = f"{rnd.choice(('Vera', 'A dog', 'The lamp'))} {rnd.choice(('waits', 'turns away', 'comes in'))}, {k}." + rnd.choice(("", " [added]", " [added: nobody said so]"))
    if what == "shot":
        few = rnd.sample(ids, min(len(ids), rnd.randint(1, 2))) + ([str(len(ids) + rnd.randint(1, 2))] if rnd.random() < .3 else [])
        return "shot", rnd.choice(SHOTS), tuple(few or ["1", "2"])
    if not ids:
        return ("first", words) if rnd.random() < .5 else ("text", text("A door.", "Vera knocks. [added]"))
    if what == "text":
        new = [rows.line(r) for r in held if rnd.random() < .8] + [words]
        if rnd.random() < .5:
            rnd.shuffle(new)
        i = rnd.randrange(len(new))
        return "text", text(*new[:i], new[i].replace(".", " again."), *new[i + 1:])
    if what == "use":
        return "use", rnd.choice(versions)
    if what == "add":
        return "add", rnd.choice([None, *ids]), words
    return (what, rnd.choice(ids), *({"set": (words.partition(" [")[0],), "move": (rnd.choice(("earlier", "later")),)}.get(what, ())))


def redo(w: World, start: dict, made: list[dict]) -> dict:
    """The world with these presses alone, each with the numbers it was given the first time."""
    w.back(start)
    for m in made:
        raw = json.loads((w.p / "production.json").read_text(encoding="utf-8"))
        raw["scenes"][0].update(m["seq"])
        raw["scenes"][0]["artifacts"]["beats"]["removed_max"] = m["max"]
        (w.p / "production.json").write_text(json.dumps(raw), encoding="utf-8")
        w.press(*m["press"])
    return plain(w.ledger())


@pytest.mark.parametrize("seed", range(6))
def test_undo_of_any_press_on_the_beats_is_exact_or_names_a_later_change(world, seed):
    w, rnd = world, random.Random(seed)
    if seed % 2:
        w.press("text", text("A door.", "Vera knocks. [added]", "A dog.", "Morning."))
        w.press("shot", SHOTS[0], ("b01", "b02"))
    start, first = w.snap(), plain(w.ledger())
    made: list[dict] = []  # the presses that stand
    k = 0
    while k < 9:
        k += 1
        was, data = w.snap(), w.ledger()
        before = plain(data)
        if made and rnd.random() < .2:  # an Undo among them
            m = rnd.choice(made)
            try:
                w.undo(m["n"])
            except Refused:
                continue
            assert plain(w.ledger()) != before
            made.remove(m)
            undone = w.snap()
            w.undo(w.last())  # and the Undo of an Undo
            assert plain(w.ledger()) == before
            w.back(undone)
            continue
        press, sc = some(rnd, w, k), data["scenes"][0]
        try:
            w.press(*press)
        except Refused:  # what the page does not offer: the last beat, the version in use
            assert plain(w.ledger()) == before
            continue
        if plain(w.ledger()) == before:
            continue
        after, n = w.snap(), w.last()
        w.undo(n)
        assert plain(w.ledger()) == before, press  # (a)
        w.back(after)
        sl = sc["artifacts"]["beats"]
        made.append({"n": n, "press": press, "seq": {"beats_seq": sc.get("beats_seq") or 0}, "max": fp.next_vnum(sl) - 1})
    end = w.snap()
    for m in made:  # (c), (d)
        w.back(end)
        try:
            w.undo(m["n"])
        except Refused as exc:
            by = re.search(r"by change (\d+) .*Undo that one first\.", str(exc))
            assert by and int(by[1]) in [x["n"] for x in made if x["n"] > m["n"]], (m, str(exc))
            continue
        got = plain(w.ledger())
        assert got == redo(w, start, [x for x in made if x is not m]), m
    w.back(end)
    for m in reversed(made):  # (b)
        w.undo(m["n"])
    assert plain(w.ledger()) == first


# ----------------------------------------------------------------------------- a text and its rows
def test_moving_adding_and_removing_beats_rewrites_no_shot(world):
    w = world
    w.press("text", text("A door.", "Vera knocks. [added: nobody else can]", "A dog."))
    assert rows.of(w.scene()) == [{"id": "b01", "text": "A door."}, {"id": "b02", "text": "Vera knocks.", "added": True, "why": "nobody else can"},
                                  {"id": "b03", "text": "A dog."}]
    stored = json.loads((w.p / "production.json").read_text(encoding="utf-8"))["scenes"][0]
    assert stored["artifacts"]["beats"]["versions"][0]["rows"][1]["text"] == "{{c01}} knocks."  # a name is held by its id
    w.press("shot", SHOTS[0], ("b02", "b03"))
    held = w.scene()["shots"]
    for press, ids, shows in ((("add", None, "Rain."), ["b04", "b01", "b02", "b03"], [3, 4]), (("move", "b03", "earlier"), ["b04", "b01", "b03", "b02"], [3, 4]),
                              (("remove", "b01"), ["b04", "b03", "b02"], [2, 3]), (("remove", "b02"), ["b04", "b03"], [2]),
                              (("text", text("Rain.", "Fog.", "A dog, wet.")), ["b04", "b05", "b03"], [3])):
        w.press(*press)
        assert (w.ids(), w.shows()[SHOTS[0]]) == (ids, shows), press
        assert w.scene()["shots"] == held
    w.press("use", "v1")
    assert w.ids() == ["b01", "b02", "b03"] and w.shows()[SHOTS[0]] == [2, 3]


def test_a_file_changed_outside_the_ledger_does_not_change_the_beats(world):
    w = world
    w.press("text", text("A door.", "A dog."))
    f = w.p / "scenes/s01/beats_v001.md"
    f.write_text(text("A window.", "A dog.", "A cat."), encoding="utf-8")
    assert [b["text"] for b in w.app.beats_view(w.p, w.scene())["beats"]] == ["A door.", "A dog."]
    w.press("add", "b02", "Rain.")
    assert (w.p / "scenes/s01/beats_v002.md").read_text(encoding="utf-8") == text("A door.", "A dog.", "Rain.")


def test_whose_the_beats_are_has_to_fit_the_text(world):
    w = world
    w.press("text", text("A door.", "A dog."))
    f = w.p / "new.md"
    f.write_text(text("A dog.", "A door."), encoding="utf-8")
    for spec in ("b01", "b01,b01", "b01,b09"):
        with pytest.raises(Refused, match="not those of the text"):
            w.fp("art", w.p, SID, "beats", "add", f, "--rows", spec)
    w.fp("art", w.p, SID, "beats", "add", f, "--rows=-,b01")
    assert w.ids() == ["b03", "b01"]


# ----------------------------------------------------------------------------- a ledger from before
def old_world(w: World) -> None:
    """The ledger as it was written before rows, with a beat taken out, a shot set and a shot removed in it."""
    for beats in (("A door.", "Vera knocks. [added]", "A dog."), ("A door.", "A dog.")):
        w.press("text", text(*beats))
    w.press("shot", SHOTS[1], ("b03",))
    raw = json.loads((w.p / "production.json").read_text(encoding="utf-8"))
    sc = raw["scenes"][0]
    sc.pop("beats_seq")
    one, two = sc["artifacts"]["beats"]["versions"]
    for v in (one, two):
        v.pop("rows")
    two["out"] = {"beats": [2], "shots": [{"id": SHOTS[0], "beats": "1", "beat": "1-2"}]}
    at, shot = ["scenes", SID, "artifacts", "beats"], lambda sh: ["scenes", SID, "shots", sh, "beats"]
    log, n = [e for e in raw["log"] if e["n"] < raw["log"][-1]["n"] - 2], raw["log"][-1]["n"] - 2

    def was(event, *changes):
        log.append({"date": "2026-12-01T00:00:00Z", "event": event, "n": n + len(log) - at_first, "by": "director", "changes": list(changes)})
    at_first = len(log)
    was("list one", {"path": [*at, "versions", "v1"], "after": copy.deepcopy(one), "at": 0}, {"path": [*at, "current"], "before": None, "after": "v1"})
    was("shot a set", {"path": shot(SHOTS[0]), "before": None, "after": "1-2"}, {"path": shot(SHOTS[2]), "before": None, "after": "3"})
    was("a beat out", {"path": [*at, "versions", "v2"], "after": copy.deepcopy(two), "at": 1}, {"path": [*at, "current"], "before": "v1", "after": "v2"},
        {"path": shot(SHOTS[0]), "before": "1-2", "after": "1"}, {"path": shot(SHOTS[2]), "before": "3", "after": "2"})
    was("shot b set", {"path": shot(SHOTS[1]), "before": None, "after": "2"})
    a, b, c = sc["shots"]
    a["beats"], b["beats"], c["beats"] = "1", "2", "2"
    was("shot c removed", {"path": ["scenes", SID, "shots", SHOTS[2]], "before": copy.deepcopy(c), "at": 2})
    sc["shots"].remove(c)
    b.pop("made_by", None)
    raw["log"] = log
    (w.p / "production.json").write_text(json.dumps(raw), encoding="utf-8")


def number(w: World, event: str) -> int:
    return next(e["n"] for e in w.ledger()["log"] if e["event"] == event)


def test_a_ledger_from_before_reads_the_same_writes_nothing_and_is_stored_by_the_first_save(world):
    w = world
    old_world(w)
    raw = (w.p / "production.json").read_bytes()
    for cmd in ("status", "next", "ready"):
        w.fp(cmd, w.p)
    data = w.ledger()
    sc = data["scenes"][0]
    one, two = sc["artifacts"]["beats"]["versions"]
    assert [r["id"] for r in one["rows"]] == ["b01", "b02", "b03"] and [r["id"] for r in two["rows"]] == ["b01", "b03"] and "out" not in two
    assert w.shows() == {SHOTS[0]: [1], SHOTS[1]: [2]} and (w.p / "production.json").read_bytes() == raw
    again = copy.deepcopy(data)
    assert rows.migrate(again, None) == [] and again == data
    w.fp("learn", w.p, "add", "--text", "a note")
    assert plain(w.ledger())["scenes"] == plain(data)["scenes"] and sum(rows.MIGRATED in e["event"] for e in w.ledger()["log"]) == 1


def test_what_was_done_before_rows_is_undone_exactly_or_says_what_to_do(world):
    w = world
    old_world(w)
    n = {k: number(w, k) for k in ("list one", "shot a set", "a beat out", "shot b set", "shot c removed")}
    with pytest.raises(Refused, match=f"by change {n['a beat out']} .*Undo that one first"):
        w.undo(n["list one"])
    snap = w.snap()
    w.undo(n["shot c removed"])
    assert w.shows() == {SHOTS[0]: [1], SHOTS[1]: [2], SHOTS[2]: [2]}
    w.undo(n["shot b set"])
    assert w.shows()[SHOTS[1]] == []
    w.undo(n["a beat out"])  # the shots show what they did
    assert w.ids() == ["b01", "b02", "b03"] and w.shows() == {SHOTS[0]: [1, 2], SHOTS[1]: [], SHOTS[2]: [3]}
    w.undo(n["shot a set"])
    w.undo(n["list one"])
    assert w.ids() == [] and w.shows() == {sh: [] for sh in SHOTS}
    w.back(snap)
    w.undo(n["shot b set"])  # an older one alone, the later removal stays
    assert w.shows() == {SHOTS[0]: [1], SHOTS[1]: []}
    w.back(snap)
    raw = json.loads((w.p / "production.json").read_text(encoding="utf-8"))
    raw["scenes"][0]["artifacts"]["beats"]["versions"].pop(0)
    (w.p / "production.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(Refused, match="on Storyboard instead"):
        w.undo(n["shot a set"])


def test_a_version_whose_file_cannot_be_read_is_read_when_it_is_back(world):
    w = world
    old_world(w)
    f = w.p / "scenes/s01/beats_v002.md"
    held = f.read_bytes()
    f.unlink()
    w.fp("learn", w.p, "add", "--text", "a note")
    assert w.ids() == [] and w.shows() == {SHOTS[0]: [1], SHOTS[1]: [2]}  # the numbers they had
    f.write_bytes(held)
    assert w.ids() == ["b01", "b03"] and w.shows() == {SHOTS[0]: [1], SHOTS[1]: [2]}


def test_a_rename_reaches_the_beats_and_its_undo_puts_the_words_back(world):
    w = world
    w.press("text", text("A door.", "Vera knocks. [added: Vera would]"))
    was = plain(w.ledger())
    w.fp("cast", w.p, "rename", "Vera", "Mina")
    assert rows.of(w.scene())[1] == {"id": "b02", "text": "Mina knocks.", "added": True, "why": "Mina would"}
    w.undo(w.last())
    assert plain(w.ledger())["scenes"] == was["scenes"]
