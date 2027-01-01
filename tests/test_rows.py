"""A scene's beats as rows with ids, its shots as the rows of its shot plan (core/rows.py, core/plan.py), and what is said in it as rows that the
script names (core/said.py): every press on them and its Undo, a text read into rows and shown from them, a ledger from before."""
from __future__ import annotations

import copy
import hashlib
import json
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import server  # noqa: E402
import assumed  # noqa: E402

fp = server.fp
rows, assumed = fp.rows_, assumed
said = fp.said_
SCRIPT = ("script", "edit")
SID, SHOTS = "s01", ("s01_a", "s01_b", "s01_c")


def plain(x):
    """The ledger but for its log, its clock and the numbers that are never given again; of a cut, which gives a shot that comes back a new piece,
    what its pieces are and not which."""
    if isinstance(x, dict) and "pieces" in x:
        x = {**{k: y for k, y in x.items() if k not in ("gone", "away")}, "pieces": [{k: y for k, y in p.items() if k != "id"} for p in x["pieces"]]}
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

    def texts(self) -> list[Path]:
        return [*(self.p / "scenes").rglob("*.md"), *(self.p / "story").rglob("*.md")]

    def snap(self) -> dict:
        return {f: f.read_bytes() for f in [self.p / "production.json", *self.texts()]}

    def back(self, snap: dict) -> None:
        for f in self.texts():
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
            elif what == "plan":  # by Claude, or as the director's own text
                f = self.p / "new_plan.md"
                f.write_text(a[0], encoding="utf-8")
                with pytest.MonkeyPatch.context() as mp:
                    if a[1] == "claude":
                        mp.setenv(fp.PANEL_MARK, "claude")
                        mp.setenv(fp.PRESS_MARK, "")
                    else:
                        mp.setenv(fp.PRESS_MARK, "1")
                    raw = f.read_bytes()
                    mp.setattr(fp, "called_words", lambda: raw.decode("utf-8"))
                    self.fp("plan", self.p, SID, "add", fp.WORDS_FROM_CALL)
                f.unlink()
            elif what == "use plan":
                self.fp("review", self.p, SID, "plan", a[0], "use")
            elif what == "field":
                self.fp("shot", self.p, SID, "set", a[0], f"--{a[1]}={a[2]}")
            elif what == "new shot":
                self.fp("shot", self.p, SID, "add", a[0], "--after", a[1], "--length", "2", "--size", "wide")
            elif what == "no shot":
                self.fp("shot", self.p, SID, "remove", a[0])
            elif what == "tone":
                self.fp("scene", self.p, "set", SID, "--tone", a[0])
            elif what in SCRIPT:
                self.script(what, *a)
            elif what == "line":
                self.fp("line", self.p, a[0], "set", a[1], f"--{a[2]}={a[3]}")
            elif what == "new line":
                self.fp("line", self.p, a[0], "add", "--who", a[1], "--text", a[2])
            elif what == "no line":
                self.fp("line", self.p, a[0], "remove", a[1])
            elif what == "use script":
                self.fp("review", self.p, "film:f01", "script", a[0], "use")
            elif what == "scene":
                self.fp("scene", self.p, "add", a[0], "--name", "Two")
            elif what == "no scene":
                self.fp("scene", self.p, "remove", a[0])
        except (server.HttpError, ValueError, KeyError, StopIteration) as exc:
            raise Refused(str(exc))


    def script_text(self) -> str:
        L = fp.Ledger(str(self.p)).load()
        cur = fp.current(fp.slot("film", L.data["films"][0], "script"))
        return fp.files_.text(fp.files_.named(L.dir, cur["path"]), data=L.data) if cur else ""

    def script(self, what: str, how: str, *a) -> None:
        """What is typed on the script's page: the text there is with one thing in it another, over the version in use; or a whole text as a new one."""
        L = fp.Ledger(str(self.p)).load()
        film = L.data["films"][0]
        cur = said.in_use(film)
        text = a[0] if how == "whole" else self.typed(how, *a)
        v = {"scope": "film:f01", "kind": "script", "text": text}
        if what == "script":
            self.app.text_new("w", self.p, L, v)
        else:
            self.app.text_amend("w", self.p, L, {**v, "v": cur["v"], "base": fp.words_mark(self.p, cur)})

    def typed(self, how: str, *a) -> str:
        """The script in use with one thing in it another."""
        L = fp.Ledger(str(self.p)).load()
        film = L.data["films"][0]
        text, lines = said.told(fp.script_raw(L, film, said.in_use(film)), L.data)
        if how == "action":
            text = text.replace("They wait", a[0], 1)
        elif how == "say":
            text = text.replace(f"## {a[0]} One\n", f"## {a[0]} One\n{a[1]}: {a[2]}\n", 1)
        else:
            x = next(x for x in lines if x["key"] == a[0])
            b, e = x["words"] if how == "words" else (x["cue"][0], x["words"][1])
            text = text[:b] + (a[1] if how == "words" else "") + text[e:]
        return text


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
        for sc in raw["scenes"]:
            sc.update(m["seq"].get(sc["id"], {}))
        fp.slot("film", raw["films"][0], "script")["removed_max"] = m["scripts"]
        raw["scenes"][0]["artifacts"]["beats"]["removed_max"] = m["max"]
        raw["scenes"][0].setdefault("plan", {"current": None, "versions": []})["removed_max"] = m["plans"]
        (w.p / "production.json").write_text(json.dumps(raw), encoding="utf-8")
        w.press(*m["press"])
    return plain(w.ledger())


@pytest.mark.parametrize("seed", range(6))
def test_undo_of_any_press_on_the_beats_is_exact_or_names_a_later_change(world, seed):
    w, rnd = world, random.Random(seed)
    if seed % 2:
        w.press("text", text("A door.", "Vera knocks. [added]", "A dog.", "Morning."))
        w.press("shot", SHOTS[0], ("b01", "b02"))
    hold(w, rnd, some, 9)


def hold(w: World, rnd, some, presses: int) -> None:
    """Undo of these presses, some(rnd, world, k) each, holds: (a) at once it is exact, (b) newest first too, (c) of an older one it is what the
    others give without it, or is refused naming a later one that stands, (d) which a refusal of that one never names back."""
    start, first = w.snap(), plain(w.ledger())
    made: list[dict] = []  # the presses that stand
    k = 0
    while k < presses:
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
        made.append({"n": n, "press": press, "seq": {x["id"]: {k: x[k] for k in ("beats_seq", "lines_seq") if x.get(k)} for x in data["scenes"]},
                     "scripts": fp.next_vnum(fp.slot("film", data["films"][0], "script")) - 1, "max": fp.next_vnum(sl) - 1,
                     "plans": fp.next_vnum(fp.slot("scene", sc, "plan")) - 1})
    end = w.snap()
    for m in made:  # (c), (d)
        w.back(end)
        try:
            w.undo(m["n"])
        except Refused as exc:
            by = re.search(r"\bchange (\d+) .*Undo that one first\.", str(exc))
            assert by and int(by[1]) in [x["n"] for x in made if x["n"] > m["n"]], (m, str(exc))
            continue
        got = plain(w.ledger())
        assert got == redo(w, start, [x for x in made if x is not m]), m
    w.back(end)
    standing = {m["n"] for m in made}
    while standing:  # (b); an Undo made in between is a change that stands too: where it is named it goes first, and what it had undone goes in its turn
        n = max(standing)
        while True:
            try:
                w.undo(n)
                break
            except Refused as exc:
                by = re.search(r"\bchange (\d+) \(Undid change (\d+)\b.*Undo that one first\.", str(exc))
                assert by and int(by[1]) > n, (n, str(exc))
                n = int(by[1])
        gone = next(s for s in fp.history(w.ledger()) if s["n"] == n)["reverts"]
        standing = standing - {n} if gone is None else standing | {gone}
    assert plain(w.ledger()) == first


# ----------------------------------------------------------------------------- the shots as the rows of the plan
def plan(*shots, beats=("A door.", "Vera knocks.", "A dog."), tone="dry", clip="") -> str:
    """A shot plan that passes its check: (id, beats, size, seconds, action, staging) each."""
    total = sum(x[3] for x in shots)
    return (f"# One: plan{clip}\nLocation: the shop\nTrack: full\nPurpose: they meet\nValue: closed -> open | Driver: Vera wants in | Tone: {tone}\n\n"
            f"## Structure\nD1. opens - setup - beats 1-{len(beats)}\nTURN = none\n\n## Beats\n"
            + "".join(f"{n}. {b}\n" for n, b in enumerate(beats, 1)) + f"\nCount: {len(beats)} beats\n\n## Shots\n"
            "| id | beats | size | lens | height | move | dur | intent | cut |\n|---|---|---|---|---|---|---|---|---|\n"
            + "".join(f"| {i} | {b} | {size} | 35mm | eye | HOLD | {s} | she waits | hard cut |\n" for i, b, size, s, _, _ in shots)
            + "\n## Floor plan\nThe line runs along the counter.\n" + "".join(f"{i}: {at}\n" for i, *_, at in shots if at)
            + f"\n## Runtime\nTotal: {total} s | Beats: {len(beats)} | Per beat: {total / len(beats):.2f} s | Budget: 1.6-1.9 s per beat\n\n## Shot notes\n"
            + "".join(f"[{i} | VERA] {act}\n" for i, *_, act, _ in shots if act) + "\n## Ledger and checks\nRhythm check: pass\n")


ONE = plan(("sh010", "1", "wide", 2, "Vera waits. Want: to get in. Because: we meet her.", "by the door"), ("sh020", "2-3", "medium", 3, "She knocks.", ""))
TWO = plan(("sh010", "1", "full", 2, "Vera waits.", "by the window"), ("sh020", "2", "medium", 4, "", ""), ("sh030", "3", "mcu", 2, "The dog looks up.", ""), tone="warm")
LESS = plan(("sh020", "1-3", "wide", 5, "All in one.", "far off"))


def some_plan(rnd, w: World, k: int) -> tuple:
    sc = w.scene()
    versions, shots = [x["v"] for x in fp.slot("scene", sc, "plan")["versions"] if x["v"] != sc["plan"]["current"]], [x["id"] for x in sc["shots"]]
    what = rnd.choice(("plan", "plan", "use plan", "use plan", "field", "field", "field", "new shot", "no shot", "tone", "shot", "add", "remove"))
    if what == "plan" or what == "use plan" and not versions:
        return "plan", rnd.choice((ONE, TWO, LESS)), rnd.choice(("claude", "director"))
    if what == "use plan":
        return "use plan", rnd.choice(versions)
    if what == "field" and shots:
        return ("field", rnd.choice(shots), *rnd.choice((("size", rnd.choice(("cu", "wide", ""))), ("action", f"Something else, {k}."), ("staging", f"place {k}"),
                                                         ("length", str(rnd.randint(1, 6))), ("step", rnd.choice(("earlier", "later"))), ("want", ""), ("cast", "Vera"))))
    if what == "new shot" and shots:
        return "new shot", f"{SID}_sh{k:02d}5", rnd.choice(shots)
    if what == "no shot" and shots:
        return "no shot", rnd.choice(shots)
    if what == "tone":
        return "tone", f"tone {k}"
    ids = w.ids()
    if what == "remove" and len(ids) > 1:
        return "remove", rnd.choice(ids)
    if what == "shot" and shots:
        return "shot", rnd.choice(shots), tuple(rnd.sample(ids, 1))
    return "add", rnd.choice(ids), f"Something, {k}."


def read_back(w: World) -> None:
    """The print of the plan in use says what the shots hold, and nothing else."""
    L = fp.Ledger(str(w.p)).load()
    sc = L.data["scenes"][0]
    if not rows.plan_in_use(sc).get("read"):
        return
    said, held = fp.plan_words(L, sc, fp.current(fp.slot("scene", sc, "plan"))), rows.planned(sc)
    bc = fp.beats_check()
    table, (scene, notes) = {x["id"]: x for x in bc.load_plan(said).shots}, fp.model.of_plan(said)
    assert list(table) == [rows.short(sc, sh) for sh in held]
    for sh in held:
        row, note = table[rows.short(sc, sh)], notes.get(rows.short(sc, sh), {})
        assert (bc.parse_beat_spec(row["beats"]) or [], row["size"], float(row["dur"])) == (
            rows.numbers(sc, sh.get("beats")), sh.get("size") or "", sh["range_s"][1] - sh["range_s"][0]), said
        for k in ("action", "want", "why", "staging"):
            assert (note.get(k) or "").rstrip(".") == (sh.get(k) or "").rstrip("."), (k, said)
    assert scene["tone"] == sc["tone"] and [b["text"] for b in rows.of(sc)] == [rows.row(t)["text"] for _, t in bc.load_plan(said).beats]


@pytest.mark.parametrize("seed", range(6))
def test_undo_of_any_press_on_the_plan_and_its_shots_is_exact_or_names_a_later_change(world, seed):
    w, rnd = world, random.Random(seed)
    w.press("text", text("A door.", "Vera knocks.", "A dog."))
    if seed % 2:
        w.press("plan", ONE, "claude")
    hold(w, rnd, some_plan, 9)
    read_back(w)


def planned_world(w: World) -> None:
    w.press("text", text("A door.", "Vera knocks.", "A dog."))
    w.press("plan", ONE, "claude")


def test_the_plan_s_file_says_what_the_shots_hold(world):
    w = world
    planned_world(w)
    f = w.p / "scenes/s01/plan_v001.md"
    came = f.read_bytes()
    assert w.fp("plan", w.p, SID, "print")[0] == ONE  # nothing was changed: letter for letter
    w.press("field", "s01_sh010", "size", "cu")
    w.press("field", "s01_sh020", "action", "She knocks twice.")
    said = w.fp("plan", w.p, SID, "print")[0]
    assert said == ONE.replace("| wide |", "| cu |").replace("She knocks.", "She knocks twice.")
    assert fp.beats_check().words(f) == said and f.read_bytes() == came  # the tools read the print; the file stays as it came
    assert fp.is_read(fp.build_parser().parse_args(["plan", str(w.p), SID, "print"]))
    out = w.p / "out/plan.md"
    w.fp("plan", w.p, SID, "print", "--to", out)
    assert out.read_text(encoding="utf-8") == said
    with pytest.raises(Refused, match="a version's own"):
        w.fp("plan", w.p, SID, "print", "--to", f)
    w.press("plan", TWO, "director")
    assert w.fp("plan", w.p, SID, "print", "v1")[0] == said  # as it was when it went out of use


def test_going_back_a_version_loses_no_shot(world):
    w = world
    planned_world(w)
    w.press("plan", TWO, "claude")
    take = w.p / "take.mp4"
    take.write_bytes(b"a take")
    w.fp("job", w.p, SID, "add", "j1", "--duration", "2", "--shots", "s01_sh030")
    w.fp("take", w.p, "j1", "add", take)
    w.press("field", "s01_sh030", "size", "cu")
    w.press("use plan", "v1")
    sc = w.scene()
    shots = {sh["id"]: sh for sh in sc["shots"]}
    assert [rows.short(sc, sh) for sh in rows.planned(sc)] == ["sh010", "sh020"] and shots["s01_sh010"]["size"] == "wide"
    assert shots["s01_sh030"]["beside_plan"] == "v2" and shots["s01_sh030"]["size"] == "cu" and len(sc["jobs"][0]["takes"]) == 1
    w.press("use plan", "v2")
    sc = w.scene()
    assert [(rows.short(sc, sh), sh["size"]) for sh in rows.planned(sc)] == [("sh010", "full"), ("sh020", "medium"), ("sh030", "cu")]


def old_plans(w: World) -> None:
    """The ledger as it was written when a plan's file was a second home: a size by hand that the file does not say, a field it alone says."""
    planned_world(w)
    w.press("plan", TWO, "claude")
    w.press("field", "s01_sh010", "size", "cu")
    raw = json.loads((w.p / "production.json").read_text(encoding="utf-8"))
    sc = raw["scenes"][0]

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(y) for k, y in x.items() if k not in ("read", "beside_plan") and not (k == "rows" and isinstance(y, dict))}
        return [strip(y) for y in x] if isinstance(x, list) else x
    log = raw.pop("log")
    for e in log:
        e["changes"] = [strip(c) for c in e.get("changes") or [] if not {"read", "beside_plan"} & set(c["path"]) and c["path"][5:6] != ["rows"]]
        e["event"] = "size by hand" if "set: size" in e["event"] else e["event"]
    raw = strip(raw)
    sc = raw["scenes"][0]
    sh = next(x for x in sc["shots"] if x["id"] == "s01_sh020")
    sh["lens"] = None
    sh["made_by"].pop("lens")
    n = log[-1]["n"] + 1
    sc["left_apart"] = {"plan": "x"}
    log.append({"date": "2026-12-01T00:00:00Z", "event": "left so", "n": n, "by": "director",
                "changes": [{"path": ["scenes", SID, "left_apart"], "after": {"plan": "x"}}]})
    (w.p / "production.json").write_text(json.dumps({**raw, "log": log}), encoding="utf-8")


def test_a_ledger_from_before_the_plan_s_rows_keeps_what_was_set_by_hand(world):
    w = world
    old_plans(w)
    raw = (w.p / "production.json").read_bytes()
    for cmd in ("status", "next", "ready"):
        w.fp(cmd, w.p)
    assert (w.p / "production.json").read_bytes() == raw
    data = w.ledger()
    sc = data["scenes"][0]
    one, two = sc["plan"]["versions"]
    shots = {rows.short(sc, sh): sh for sh in rows.planned(sc)}
    assert (shots["sh010"]["size"], shots["sh020"]["lens"]) == ("cu", 35) and "left_apart" not in sc
    assert one["read"] and one["rows"]["shots"]["sh010"]["size"] == "wide" and two["read"] and "rows" not in two
    read_back(w)
    again = copy.deepcopy(data)
    assert fp._plans_in(fp.Ledger(str(w.p)).load(), again) == [] and again == data
    n = {k: number(w, k) for k in ("size by hand", "left so")}
    with pytest.raises(Refused, match="nothing of this change is left to undo"):
        w.undo(n["left so"])
    w.undo(n["size by hand"])
    assert w.scene()["shots"][3]["size"] == "full"
    w.undo(next(e["n"] for e in w.ledger()["log"] if "plan v2 registered" in e["event"]))
    sc = w.scene()
    assert sc["plan"]["current"] == "v1" and [(rows.short(sc, x), x["size"]) for x in rows.planned(sc)] == [("sh010", "wide"), ("sh020", "medium")]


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


# ----------------------------------------------------------------------------- what is said, and the script that says it
TALK = """# W: script

## s01 One
Cast: Vera

They wait by the counter.

VERA: Is it open?

She knocks.

VERA (quietly): "It is raining." [added]

GUARD: Go home.

## s02 One

Dialogue:
- VERA: I will wait.
- VO: She waited all night.
"""


def said_in(w: World, sid: str = SID) -> list[tuple]:
    sc = next(x for x in w.ledger()["scenes"] if x["id"] == sid)
    return [(x["id"], x["who"], x["text"]) for x in sc.get("lines") or []]


def some_script(rnd, w: World, k: int) -> tuple:
    data = w.ledger()
    film, scenes = data["films"][0], {sc["id"]: sc for sc in data["scenes"]}
    raw = fp.script_raw(L := fp.Ledger(str(w.p)).load(), film, said.in_use(film))
    keys, versions = [x["key"] for x in said.told(raw, L.data)[1] if x["key"]], [x["v"] for x in said.slot(film)["versions"] if x["v"] != said.slot(film)["current"]]
    rows_ = [(sid, x["id"]) for sid, sc in scenes.items() for x in sc.get("lines") or []]
    what = rnd.choice(("edit", "edit", "edit", "script", "script", "use script", "use script", "line", "line", "line", "new line", "no line", "scene"))
    words = rnd.choice(("Is it open", "It is raining", "Nobody hears me")) + f", {k}?"
    if what in SCRIPT:
        how = rnd.choice(("words", "words", "action", "say", "cut"))
        press = (how, *({"action": (f"They wait, {k}",), "say": (rnd.choice(("s01", "s02")), "VERA", words)}.get(how) or (
            rnd.choice(keys or ["-"]), *((words,) if how == "words" else ()))))
        try:  # a new version is a text of its own, whatever it was written from
            return (what, *press) if what == "edit" else (what, "whole", w.typed(*press))
        except StopIteration:
            return "edit", "action", "They wait"
    if what == "use script" and versions:
        return what, rnd.choice(versions)
    if what == "line" and rows_:
        return (what, *rnd.choice(rows_), *rnd.choice((("text", words), ("text", words), ("who", rnd.choice(("narrator", "Vera"))), ("at", str(k)), ("pos", "1"))))
    if what == "no line" and rows_:
        return (what, *rnd.choice(rows_))
    if what == "scene":
        return ("no scene", "s02") if "s02" in scenes else ("scene", "s02")
    return "new line", SID, "Vera", words


@pytest.mark.parametrize("seed", (319, 360, 541, 722))  # each found something once
def test_undo_of_any_press_on_the_script_and_its_lines_is_exact_or_names_a_later_change(world, seed):
    w, rnd = world, random.Random(seed)
    if seed % 2:
        w.press("scene", "s02")
    w.press("script", "whole", TALK)
    hold(w, rnd, some_script, 9)
    L = fp.Ledger(str(w.p)).load()
    assert "{{" not in w.script_text()
    for x in said.told(fp.script_raw(L, L.data["films"][0], said.in_use(L.data["films"][0])), L.data)[1]:
        assert not x["key"] or x["text"] == next(ln["text"] for k, ln in fp.idents.lines_in(L.data).items() if k == x["key"])


def shown(w: World, v: str) -> str:
    return w.fp("art", w.p, "film:f01", "script", "show", v)[0]


def test_a_line_is_changed_in_either_place_and_stands_once(world):
    w = world
    w.press("scene", "s02")
    w.press("script", "whole", TALK)
    f = w.p / "story/f01/script_v001.md"
    assert said_in(w) == [("l01", "Vera", "Is it open?"), ("l02", "Vera", "It is raining.")]  # a guard who is nobody of the cast stays typed
    assert said_in(w, "s02") == [("l01", "Vera", "I will wait."), ("l02", "narrator", "She waited all night.")]
    held = f.read_text(encoding="utf-8")
    assert w.script_text() == TALK and "raining" not in held and "VERA" not in held and "GUARD: Go home." in held
    w.press("shot", SHOTS[0], ("1",))
    w.press("line", SID, "l01", "at", "0.5")
    w.fp("job", w.p, SID, "add", "j1", "--duration", "2", "--shots", SHOTS[0])
    before = plain(w.ledger())
    w.press("edit", "words", "s01/l01", "Are you open?")  # on the script's page
    assert said_in(w)[0] == ("l01", "Vera", "Are you open?") and f.read_text(encoding="utf-8") == held
    assert '"Are you open?"' in w.fp("brief", w.p, "job:j1")[0]
    w.press("line", SID, "l01", "text", "Anybody there?")  # on its own
    w.press("line", SID, "l01", "who", "narrator")
    assert w.script_text() == TALK.replace("VERA: Is it open?", "NARRATOR: Anybody there?")
    for _ in range(3):
        w.undo(max(s["n"] for s in fp.history(w.ledger()) if s["n"] and not s["reverted_by"] and s["reverts"] is None))
    assert plain(w.ledger()) == before and w.script_text() == TALK


def test_a_line_the_script_drops_goes_whole_and_comes_back_the_same(world):
    w = world
    w.press("script", "whole", TALK)
    sound = w.p / "line.wav"
    sound.write_bytes(b"RIFF")
    w.fp("ref", w.p, "add", sound, "--tags", "audio")
    raw = json.loads((w.p / "production.json").read_text(encoding="utf-8"))
    raw["scenes"][0]["lines"][1].update(clip=raw["library"][0]["id"], at_s=1.5)
    (w.p / "production.json").write_text(json.dumps(raw), encoding="utf-8")
    was = next(x for x in w.scene()["lines"] if x["id"] == "l02")
    shorter = TALK.replace('VERA (quietly): "It is raining." [added]\n\n', "").replace("Is it open?", "Is it open now?")
    w.press("script", "whole", shorter)
    sc = w.scene()
    assert said_in(w) == [("l01", "Vera", "Is it open now?")] and sc["lines_gone"] == [was]
    assert TALK.strip() in shown(w, "v1") and shorter.strip() in shown(w, "v2")  # each version as it was
    w.press("line", SID, "l01", "text", "Closed?")
    assert TALK.strip() in shown(w, "v1") and "VERA: Closed?" in shown(w, "v2")
    w.press("use script", "v1")
    sc = w.scene()
    assert said_in(w)[0][2] == "Is it open?" and sc["lines"][1] == was and "lines_gone" not in sc and "VERA: Closed?" in shown(w, "v2")
    w.press("no line", SID, "l02")  # by hand: the script says it still, and it is taken in again as the same line
    w.press("edit", "action", "They wait still")
    assert [x[0] for x in said_in(w)] == ["l01"] and "It is raining." in w.script_text()
    w.press("new line", SID, "Vera", "It is raining.")
    assert [x[0] for x in said_in(w)] == ["l01", "l02"]


def test_a_scene_takes_its_lines_from_the_script_and_leaves_them_there(world):
    w = world
    w.press("script", "whole", TALK)
    held = (w.p / "story/f01/script_v001.md").read_text(encoding="utf-8")
    assert ": I will wait." in held  # no scene yet: the text is its only home
    w.press("scene", "s02")
    assert said_in(w, "s02") == [("l01", "Vera", "I will wait."), ("l02", "narrator", "She waited all night.")]
    w.press("line", "s02", "l01", "text", "I will go.")
    w.press("no scene", "s02")
    assert "- VERA: I will go." in w.script_text()
    w.press("edit", "words", "s02/l01", "I will run.")  # it stands on the script now
    assert "- VERA: I will run." in w.script_text()
    w.undo(w.last())
    w.undo(next(s["n"] for s in fp.history(w.ledger()) if "scene s02 removed" in s["events"][0]))
    assert said_in(w, "s02")[0] == ("l01", "Vera", "I will go.") and w.script_text() == TALK.replace("I will wait.", "I will go.")
    w.fp("film", w.p, "fork", "f01", "--title", "Again")
    data = w.ledger()
    one, two = data["films"]
    sid = next(sc["id"] for sc in data["scenes"] if sc["film"] == two["id"] and sc["order"] == max(x["order"] for x in data["scenes"]))
    w.press("line", sid, "l01", "text", "Another film.")
    of = lambda film: fp.files_.text(fp.files_.named(w.p, fp.current(fp.slot("film", film, "script"))["path"]), data=w.ledger())  # noqa: E731
    assert "Another film." in of(two) and "Another film." not in of(one) and "I will go." in of(one)


def test_a_prompt_names_the_line_and_a_take_keeps_what_was_sent(world):
    w = world
    w.press("script", "whole", TALK)
    w.press("line", SID, "l01", "at", "0.5")
    w.fp("job", w.p, SID, "add", "j1", "--duration", "2", "--shots", SHOTS[0])
    f = w.p / "ask.txt"
    words = 'Shot 1: Vera asks: "Is it open?" It is raining. <d>[English] It is raining.</d>\n'
    f.write_bytes(words.encode())
    w.fp("art", w.p, "j1", "prompt", "add", f)
    held = w.p / w.scene()["jobs"][0]["prompt"]["versions"][0]["path"]
    assert held.read_text(encoding="utf-8").count("{{s01/l0") == 2 and fp.idents.read(held) == words
    sent = fp.named_in(w.p, held)
    assert sent["s01/l01"] == "Is it open?"
    w.press("line", SID, "l01", "text", "Are you open?")
    assert fp.idents.read(held) == words.replace("Is it open?", "Are you open?")
    L = fp.Ledger(str(w.p)).load()
    job = fp.model.World(fp, L).job("j1")
    assert job.behind() == [] and not any("Are you open" in x for x in job.gaps()["unsaid"])
    assert fp.named_in(w.p, held) != sent  # what a press showed is not what it would send now
    assert fp.idents.as_sent({"names": sent}, held.read_bytes(), w.p).decode() == words
    w.press("no line", SID, "l01")
    assert "Are you open?" in fp.idents.read(held)


def test_a_ledger_from_before_the_script_s_lines_gets_their_marks_once_and_chooses_nothing(world):
    w = world
    w.press("script", "whole", TALK)
    w.press("edit", "action", "They stand")
    f, p = w.p / "story/f01/script_v001.md", w.p / "production.json"
    old, typed = TALK.replace("They wait", "They stand"), TALK.replace("They wait", "They stand").encode()
    raw = json.loads(p.read_text(encoding="utf-8"))  # as it was written then: the words in the file, and one of them set otherwise on the line
    entry = raw["films"][0]["artifacts"]["script"]["versions"][0]
    sha = lambda b: hashlib.sha1(b).hexdigest()  # noqa: E731
    for e in raw["log"]:
        for c in e.get("changes") or []:
            if c["path"][-1] == "sha1" and c["path"][0] == "films":
                c["before"], c["after"] = sha(TALK.encode()), sha(typed)
            elif c["path"][-1] == "bytes" and c["path"][0] == "films":
                c["before"], c["after"] = len(TALK), len(typed)
    entry.update(sha1=sha(typed), bytes=len(typed))
    entry.pop("said")
    raw.pop("said_from")
    raw["scenes"][0]["lines"][1]["text"] = "It pours."
    p.write_text(json.dumps(raw), encoding="utf-8")
    f.write_bytes(typed)
    for kept in fp.backups.home(w.p).rglob("*script_v001*"):
        kept.write_bytes(TALK.encode())
    was = p.read_bytes()
    for cmd in ("status", "next", "ready"):
        w.fp(cmd, w.p)
    assert (p.read_bytes(), f.read_bytes()) == (was, typed)
    w.fp("scene", w.p, "set", SID, "--tone", "dry")
    held = f.read_text(encoding="utf-8")
    assert "{{f01/v1/s01/l01}}" in held and "It is raining." in held and w.script_text() == old and said_in(w)[1][2] == "It pours."
    marked = f.read_bytes()
    w.fp("scene", w.p, "set", SID, "--tone", "warm")
    assert f.read_bytes() == marked and not fp.Ledger(str(w.p)).load().unmarked  # twice is once
    w.undo(next(e["n"] for e in w.ledger()["log"] if "amended" in e["event"]))
    assert w.script_text() == TALK and said_in(w)[1][2] == "It pours."


def test_a_parked_scene_keeps_its_lines_when_the_script_is_written_without_it(world):
    w = world
    w.press("scene", "s02")
    w.press("script", "whole", TALK)
    was = said_in(w, "s02")
    w.fp("scene", w.p, "park", "s02")
    w.press("script", "whole", TALK[:TALK.index("VERA: I will wait.")].rstrip().rsplit("\n", 1)[0] + "\n")
    assert was and said_in(w, "s02") == was
    w.press("use script", "v1")
    assert said_in(w, "s02") == was
    w.fp("scene", w.p, "unpark", "s02")
    assert said_in(w, "s02") == was and w.script_text() == TALK
