"""A picture that was ordered is a run: its tries are takes, one is in use, and an own file is an own file (core/shelf.py). Every press on
them and its Undo, and a ledger from before (`wanted`, `candidates`, a file held twice)."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import server  # noqa: E402
import patch_fp  # noqa: E402

fp = server.fp
shelf = fp.shelf
PEOPLE, PLACE, LOOK = ("Ada", "Ben"), "Hall", "g02"
RECIPE = {"recipe": {"sampler": {"seed": 5}}, "prompt": "as it was sent"}


def plain(x):
    """The ledger but for its log, its clock, the numbers that are never given again, and whether a prompt was changed while its picture was
    made: that was so when it came, whatever is undone later. A log of states with nothing in it is none, here as everywhere. What a
    new version is called was copied from its picture when it was ordered, and is its own from then on."""
    return ({k: plain(y) for k, y in x.items() if k not in ("log", "updated", "removed_max", "changed", "pictures_from", "guises_from") and not k.endswith("_seq")
             and (k, y) != ("state_log", []) and not (k == "about" and "parent" in x)}
            if isinstance(x, dict) else [plain(y) for y in x] if isinstance(x, list) else x)


class Refused(Exception):
    pass


class World:
    """A world with two people, one of them with a second look, and a place; the presses on their pictures run in this process."""

    def __init__(self, root: Path, capsys):
        self.p, self.capsys, self.files = root / "w", capsys, 0
        self.fp("init", self.p, "--title", "W")
        for name in PEOPLE:
            self.fp("cast", self.p, "add", name, "--about", "a tailor in grey")
        self.fp("location", self.p, "add", PLACE, "--about", "a long hall")
        self.fp("guise", self.p, "add", "cast:Ada", "--name", "Winter", "--about", "a red coat")

    def fp(self, *argv) -> str:
        code = fp.main([str(x) for x in argv])
        out = self.capsys.readouterr()
        if code:
            raise Refused(out.err or out.out)
        return out.out

    def ledger(self) -> dict:
        return fp.Ledger(str(self.p)).load().data

    def entry(self, rid: str) -> dict:
        return fp.find_ref(self.ledger(), rid)

    def raw(self) -> bytes:
        return (self.p / "production.json").read_bytes()

    def back(self, raw: bytes) -> None:
        (self.p / "production.json").write_bytes(raw)

    def last(self) -> int:
        return self.ledger()["log"][-1]["n"]

    def undo(self, n: int) -> None:
        self.fp("revert", self.p, n)

    def file(self, name: str) -> Path:
        """A picture of its own, on disk."""
        f = self.p / "refs" / f"{name}.png"
        f.parent.mkdir(exist_ok=True)
        if not f.exists():
            f.write_bytes(b"\x89PNG " + name.encode())
        return f

    def press(self, what: str, *a) -> None:
        if what in ("try", "made"):  # what a runner hands in: a take to choose from, or the picture at once
            hook = fp.record_still if what == "made" else lambda *x: fp.pictures.record(fp, *x)
            line = hook(self.p, a[0], self.file(a[1]), copy.deepcopy(RECIPE))
            if "registered (draft)" not in line:
                raise Refused(line)
            return
        self.fp(*{
            "want": lambda: ("picture", self.p, "want", a[0]),
            "add": lambda: ("picture", self.p, "add", a[0], "--about", a[1]),
            "new": lambda: ("picture", self.p, "new", a[0], "--change", "a hat"),
            "keep": lambda: ("picture", self.p, "keep", a[0], a[1]),
            "away": lambda: ("picture", self.p, "remove", a[0], a[1]),
            "restore": lambda: ("picture", self.p, "restore", a[0], a[1]),
            "fill": lambda: ("ref", self.p, "fill", a[0], self.file(a[1])),
            "own": lambda: ("ref", self.p, "add", self.file(a[0]), "--cast", a[1]),
            "sheet": lambda: ("cast", self.p, "set", a[0], "--sheet", self.file(a[1])),
            "use": lambda: ("guise", self.p, "set", a[0], "--picture", a[1]),
            "prompt": lambda: ("ref", self.p, "set", a[0], "--prompt", a[1]),
            "about": lambda: ("ref", self.p, "set", a[0], "--about", a[1]),
            "route": lambda: ("picture", self.p, "make", a[0], "--route", a[1]),
            "tested": lambda: ("ref", self.p, "state", a[0], "tested", "--evidence", "seen"),
            "gone": lambda: ("ref", self.p, "remove", a[0])}[what]())


@pytest.fixture
def world(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    patch_fp.put(monkeypatch, "now", lambda: "2026-12-27T00:00:00Z")
    return World(tmp_path, capsys)


def some(rnd, w: World, k: int) -> tuple:
    """A press that could be made now, whatever it does."""
    lib = w.ledger()["library"]
    whose = rnd.choice(("cast:Ada", "cast:Ben", f"cast:Ada/{LOOK}", f"location:{PLACE}"))
    what = rnd.choice(("want", "want", "add", "new", "try", "try", "try", "try", "keep", "keep", "keep", "keep", "made", "away", "restore", "fill", "own",
                       "sheet", "use", "prompt", "about", "route", "tested", "gone"))
    if not lib or what in ("want", "add"):
        return ("want", whose) if what != "add" else ("add", whose, f"From the side, {k}")
    if what in ("own", "sheet"):
        old = [Path(t["path"]).stem for x in lib for t in (*shelf.takes(x), shelf.file(x)) if t.get("path")]
        name = rnd.choice(old) if old and rnd.random() < .2 else f"own{k}"  # now and then a file that is there already
        return ("own", name, rnd.choice(PEOPLE)) if what == "own" else ("sheet", rnd.choice(PEOPLE), name)
    x = rnd.choice(lib)
    rid = x["id"]
    if what in ("keep", "away", "restore"):
        tried = [(y["id"], t["n"]) for y in lib for t in shelf.takes(y)]
        return (what, *rnd.choice(tried)) if tried else ("try", rid, f"try{k}")
    return {"new": ("new", rnd.choice((f"library:{rid}", "cast:Ada"))), "try": ("try", rid, f"try{k}"), "made": ("made", rid, f"made{k}"), "fill": ("fill", rid, f"own{k}"),
            "use": ("use", whose if whose[:4] == "cast" else "cast:Ben", rid), "prompt": ("prompt", rid, f"A tailor, {k}"), "about": ("about", rid, f"The tailor, {k}"),
            "route": ("route", rid, rnd.choice(("krea2", "nano_banana", "manual"))), "tested": ("tested", rid), "gone": ("gone", rid)}[what]


def redo(w: World, start: bytes, made: list[dict]) -> dict:
    """The world with these presses alone, each with the numbers it was given the first time."""
    w.back(start)
    for m in made:
        data = json.loads(w.raw())
        data["library_seq"] = m["seq"]
        for x in data["library"]:
            if x["id"] in m["takes"]:
                x["takes_seq"] = m["takes"][x["id"]]
        w.back(json.dumps(data).encode())
        w.press(*m["press"])
    return plain(w.ledger())


FOUND = (6, 8, 39, 65, 77, 112, 185, 305, 1023, 1047, 1152, 1154, 1156)  # each showed a fault once
SEEDS = [int(x) for x in os.environ.get("PICTURE_SEEDS", "").split()] or (*range(3), *FOUND)  # those named by hand, else these


@pytest.mark.parametrize("seed", SEEDS)
def test_undo_of_any_press_on_a_picture_is_exact_or_names_a_later_change(world, seed):
    """(a) at once it is exact, (b) newest first too, (c) of an older one it is what the others give without it, or is refused naming a later
    one that stands; undoing the named one first leads back."""
    w, rnd = world, random.Random(seed)
    start, first = w.raw(), plain(w.ledger())
    made: list[dict] = []  # the presses that stand
    for k in range(1, 15):
        was, data = w.raw(), w.ledger()
        before = plain(data)
        if made and rnd.random() < .2:  # an Undo among them
            m = rnd.choice(made)
            try:
                w.undo(m["n"])
            except Refused:
                continue
            made.remove(m)
            undone = w.raw()
            w.undo(w.last())  # and the Undo of an Undo
            assert plain(w.ledger()) == before
            w.back(undone)
            continue
        press = some(rnd, w, k)
        try:
            w.press(*press)
        except Refused:  # what the page does not offer
            assert w.raw() == was
            continue
        if plain(w.ledger()) == before:
            w.back(was)
            continue
        after, n = w.raw(), w.last()
        w.undo(n)
        assert plain(w.ledger()) == before, press  # (a)
        w.back(after)
        made.append({"n": n, "press": press, "seq": data.get("library_seq", 0), "takes": {x["id"]: x["takes_seq"] for x in data["library"] if x.get("takes_seq")}})
    end = w.raw()
    for m in made:  # (c)
        w.back(end)
        try:
            w.undo(m["n"])
        except Refused as exc:
            by = re.search(r"\bchange (\d+) .*Undo that one first\.", str(exc))
            assert by and int(by[1]) in [x["n"] for x in made if x["n"] > m["n"]], (m, str(exc))
            continue
        got = plain(w.ledger())
        try:
            want = redo(w, start, [x for x in made if x is not m])
        except Refused as exc:
            raise AssertionError(f"{m} went back, and what came after it cannot do without it: {exc}")
        assert got == want, (m, fp.changes.diff(got, want))
    w.back(end)
    standing = {m["n"] for m in made}
    while standing:  # (b), in random order: the change that is named goes first
        n = rnd.choice(sorted(standing))
        while True:
            try:
                w.undo(n)
                break
            except Refused as exc:
                by = re.search(r"\bchange (\d+) .*Undo that one first\.", str(exc))
                assert by and int(by[1]) > n, (n, str(exc))
                n = int(by[1])
        gone = next(s for s in fp.history(w.ledger()) if s["n"] == n)["reverts"]
        standing = standing - {n} if gone is None else standing | {gone}
    assert plain(w.ledger()) == first


# ----------------------------------------------------------------------------- a ledger from before
def old_world(w: World) -> tuple[bytes, dict]:
    """The world as the platform wrote it until 2026-12-27, with its log: Ada's sheet was wanted (1), two were made (2, 3), the second was
    used (4), then the first (5), the second was taken away (6); a picture was wanted (7) and filled at once by a run (8); a third is wanted (9)."""
    made = lambda seed, **more: {"by": "still_run", "route": "krea2", "recipe": {"sampler": {"seed": seed}}, "prompt": "Ada.", **more}  # noqa: E731
    f = {k: {"path": f"refs/{k}.png", "sha1": hashlib.sha1(w.file(k).read_bytes()).hexdigest(), "bytes": w.file(k).stat().st_size} for k in ("one", "two", "door")}
    links = {"cast": ["Ada"], "locations": [], "scenes": []}
    r1 = {"id": "r001", "kind": "image", "wanted": True, "tags": ["character"], "about": "Ada's sheet", **links, "state": "draft", "date": "d", "route": "krea2",
          "fills": "cast:Ada", "prompt": "Ada."}
    r2 = {**r1, "id": "r002", "about": "The door", "cast": [], "prompt": "A door.", "tags": []}
    del r2["fills"]
    r3 = {**r2, "id": "r003", "about": "The lamp"}
    c = [{"id": f"c0{i}", **f[k], "date": "d", "made_with": made(i, **({"start": {"of": "c01"}} if i == 2 else {}))} for i, k in ((1, "one"), (2, "two"))]
    use = lambda one, was, now_: [{"path": ["library", "r001", k], **({"before": was[k]} if was else {}), "after": now_[k]} for k in ("path", "sha1", "bytes", "made_with")]  # noqa: E731
    say = lambda n, event, *changes: {"n": n0 + n, "date": "d", "by": "director", "event": event, "changes": list(changes)}  # noqa: E731
    data = json.loads(w.raw())
    data.pop("pictures_from", None)
    n0 = max(e["n"] for e in data["log"] if e.get("n"))
    data["log"] += [
        say(1, "library r001 wanted: Ada's sheet", {"path": ["library", "r001"], "after": r1, "at": 0}),
        say(2, "library r001 candidate c01 made by a run", {"path": ["library", "r001", "candidates", "c01"], "after": c[0], "at": 0}),
        say(3, "library r001 candidate c02 made by a run", {"path": ["library", "r001", "candidates", "c02"], "after": c[1], "at": 1}),
        say(4, "library r001 is c02 now", {"path": ["library", "r001", "wanted"], "before": True}, *use("c02", None, c[1]),
            {"path": ["bible", "cast", "{{c01}}", "guises", "g01"], "after": {"id": "g01", "picture": "r001"}, "at": 0}),
        say(5, "library r001 is c01 now", *use("c01", c[1], c[0])),
        say(6, "library r001 candidate c02 removed", {"path": ["library", "r001", "candidates", "c02", "removed"], "after": True}),
        say(7, "library r002 wanted: image", {"path": ["library", "r002"], "after": r2, "at": 1}),
        say(8, "library r002 filled by a run", {"path": ["library", "r002", "wanted"], "before": True},
            *[{"path": ["library", "r002", k], "after": v} for k, v in {**f["door"], "made_with": made(8)}.items()]),
        say(9, "library r003 wanted: image", {"path": ["library", "r003"], "after": r3, "at": 2})]
    one, two = [{k: v for k, v in x.items() if k != "wanted"} for x in (r1, r2)]
    data["library"] = [{**one, **f["one"], "made_with": c[0]["made_with"], "candidates": [c[0], {**c[1], "removed": True}], "candidates_seq": 2},
                       {**two, **f["door"], "made_with": made(8)}, r3]
    data["library_seq"] = 3
    guises_ = data["bible"]["cast"]["{{c01}}"]["guises"]
    data["bible"]["cast"]["{{c01}}"]["guises"] = [{"id": "g01", "picture": "r001"}, *guises_]
    w.back(json.dumps(data).encode())
    return w.raw(), {"n0": n0}


def test_a_world_from_before_is_read_in_the_new_shape_once_and_nothing_is_written(world):
    raw, _ = old_world(world)
    data = world.ledger()
    a, b, c = data["library"]
    assert world.raw() == raw  # reading writes nothing
    assert [(t["n"], t["path"], t.get("verdict")) for t in a["takes"]] == [(1, "refs/one.png", None), (2, "refs/two.png", "rejected")] and a["take"] == 1
    assert a["takes"][1]["made_with"]["start"] == {"of": 1} and a["takes_seq"] == 2
    assert b["take"] == 1 and [t["path"] for t in b["takes"]] == ["refs/door.png"] and b["takes"][0]["made_with"]["recipe"]["sampler"]["seed"] == 8
    assert shelf.to_make(c) and "takes" not in c
    assert not any(k in x for x in data["library"] for k in ("wanted", "candidates", "candidates_seq", "made_with", "path", "sha1", "bytes"))
    assert fp.guises.file(data, data["bible"]["cast"]["Ada"]) == "refs/one.png"
    again = copy.deepcopy(data)
    assert shelf.migrate(again) == [] and again == data
    world.press("about", "r003", "A lamp")  # the first save writes the shape, and says of it only what it changed
    now_ = json.loads(world.raw())
    assert [c["path"] for c in now_["log"][-1]["changes"] if "made_by" not in c["path"]] == [["library", "r003", "about"]]
    assert not re.search(r'"(wanted|candidates)":', json.dumps(now_["library"]))


def test_an_own_file_that_was_none_of_the_tries_stays_the_directors(world):
    old_world(world)
    data = json.loads(world.raw())
    own = world.file("own")
    data["library"][0].update(path="refs/own.png", sha1=hashlib.sha1(own.read_bytes()).hexdigest(), bytes=own.stat().st_size)
    del data["library"][0]["made_with"]
    world.back(json.dumps(data).encode())
    x = world.entry("r001")
    assert (x["path"], "take" in x, len(x["takes"])) == ("refs/own.png", False, 2)
    world.press("keep", "r001", 2)
    x = world.entry("r001")
    assert x["take"] == 2 and "path" not in x and [t["path"] for t in x["takes"]] == ["refs/one.png", "refs/two.png", "refs/own.png"]
    world.undo(world.last())
    x = world.entry("r001")
    assert (x["path"], "take" in x, len(x["takes"]), x["takes"][1]["verdict"]) == ("refs/own.png", False, 2, "rejected")


def test_the_changes_from_before_are_undone_as_they_were(world):
    _, at = old_world(world)
    n = lambda k: at["n0"] + k  # noqa: E731
    first = world.ledger()["library"]
    world.undo(n(9))
    world.undo(n(8))
    assert [x["id"] for x in world.ledger()["library"]] == ["r001", "r002"] and shelf.to_make(world.entry("r002")) and "takes" not in world.entry("r002")
    world.undo(n(7))
    world.undo(n(6))
    assert "verdict" not in world.entry("r001")["takes"][1]
    world.undo(n(5))
    assert world.entry("r001")["take"] == 2 and fp.guises.file(world.ledger(), world.ledger()["bible"]["cast"]["Ada"]) == "refs/two.png"
    world.undo(n(4))
    x = world.entry("r001")
    assert shelf.to_make(x) and len(x["takes"]) == 2 and not fp.guises.pid(world.ledger()["bible"]["cast"]["Ada"])
    world.undo(n(3))
    world.undo(n(2))
    world.undo(n(1))
    assert world.ledger()["library"] == []
    for _ in range(9):  # and each of these Undos undone
        world.undo(max(s["n"] for s in fp.history(world.ledger()) if s["reverts"] and not s["reverted_by"]
                       and s["reverts"] <= n(9)))
    assert plain(world.ledger()["library"]) == plain(first)


def test_a_change_from_before_that_later_ones_stand_on_says_which_goes_first(world):
    _, at = old_world(world)
    for k, by in ((1, 6), (2, 5), (3, 6), (4, 5)):
        with pytest.raises(Refused) as no:
            world.undo(at["n0"] + k)
        assert f"by change {at['n0'] + by} " in str(no.value) and "Undo that one first." in str(no.value), (k, str(no.value))
    world.press("keep", "r001", 2)  # one of now stands on one from before
    with pytest.raises(Refused) as no:
        world.undo(at["n0"] + 5)
    assert f"by change {world.last()} " in str(no.value)
    world.undo(at["n0"] + 9)  # what nothing stands on goes


def test_an_undo_brings_back_a_file_only_when_it_is_there(world):
    world.press("want", "cast:Ada")
    for name in ("a", "b"):
        world.press("try", "r001", name)
    world.press("keep", "r001", 1)
    world.press("keep", "r001", 2)
    world.file("a").unlink()
    with pytest.raises(Refused) as no:
        world.undo(world.last())
    assert "refs/a.png is gone or has changed since" in str(no.value) and world.entry("r001")["take"] == 2


@pytest.mark.parametrize("odd", ["text", [1, None, {"id": 3}, {"id": ["c01"]}], {"id": "c01"}, [{"id": "c01", "path": "", "made_with": 4}], [{"id": "c01", "path": "a"}, {"id": "c01", "path": "b"}]])
def test_an_odd_hand_written_list_is_read_without_a_crash(world, odd):
    world.press("want", "cast:Ada")
    data = json.loads(world.raw())
    data["library"][0].update(candidates=odd, candidates_seq="x", wanted=True)
    world.back(json.dumps(data).encode())
    world.press("try", "r001", "new")
    ns = [t["n"] for t in shelf.takes(world.entry("r001"))]
    assert ns == sorted(set(ns)) and shelf.to_make(world.entry("r001"))
