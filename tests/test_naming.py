"""Names by id: a character or a place is named once and every text says its id, so another name is one change. What an ordinary
word is stays one, what is made stays as it was made, and a world from before is converted with all its words unchanged."""
from __future__ import annotations

import hashlib
import json
import shutil
import time

import pytest

from test_film_desk import desk, touch  # noqa: F401  (first: it puts the scripts on the path)

import fp
import targets
from film_production.core import idents
from test_film_production import QUICK_PLAN

LINE = "The Tailor turns. TAILOR'S hands. A tailor would. The shop is dark, tailored cloth; Tailors nod.\n"


def run(cmd, p, *args, code=0) -> None:
    assert (fp.main([cmd, str(p), *map(str, args)]) or 0) == code, args


def world(p):
    return fp.Ledger(str(p)).load()


def raw(p, at="production.json") -> str:
    return (p / at).read_text(encoding="utf-8")


def text(p, at) -> str:
    return idents.read(p / at)


@pytest.fixture
def p(tmp_path, monkeypatch):
    monkeypatch.setenv("FILM_DESK_PRESS", "1")
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "cloth"
    run("init", p, "--title", "Cloth", "--length", "10")
    run("cast", p, "add", "Tailor", "--about", "Tailor wears black")
    run("cast", p, "add", "Client")
    run("location", p, "add", "the shop", "--about", "Low and dark")
    run("art", p, "film:f01", "story", "add", touch(p / "story/story_v001.md", LINE))
    run("scene", p, "add", "s01", "--name", "Fitting", "--purpose", "The Tailor measures Client")
    run("art", p, "s01", "beats", "add", touch(p / "scenes/s01/beats_v001.md", "# Beats\n\n1. Tailor waits.\n2. Client comes.\n"))
    run("art", p, "s01", "plan", "add", touch(p / "scenes/s01/plan_v001.md", QUICK_PLAN))
    run("line", p, "s01", "add", "--who", "Tailor", "--text", "Stand still.")
    run("job", p, "s01", "add", "j1", "--duration", "5", "--target", "h3")
    run("job", p, "s01", "set", "j1", "--h3-mode", "t2v")
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt.txt", "Tailor lifts the tape. Client waits in the shop.\n"))
    run("package", p, "j1", "--write")
    run("take", p, "j1", "add", touch(p / "jobs/j1/take_1.mp4", "one"))
    return p


def last(p) -> int:
    return max(x["n"] for x in world(p).data["log"] if type(x.get("n")) is int)


def plain(p) -> None:
    """The world as a program from before ids left it: the same words, and the marks of the files that hold them."""
    data = json.loads(json.dumps(world(p).data))
    names, marks = data.pop("names"), {}
    for f in [*p.rglob("*.md"), *p.rglob("prompt*.txt")]:
        was = f.read_bytes()
        f.write_bytes(idents.spelled(was, {"names": names}))
        marks[hashlib.sha1(was).hexdigest()] = hashlib.sha1(f.read_bytes()).hexdigest()
    data["schema"] = fp.PLAIN
    for f, said in [(p / "production.json", json.dumps(data, indent=2, ensure_ascii=False) + "\n"),
                    *((x, x.read_text(encoding="utf-8")) for x in p.glob("jobs/*/package.json"))]:
        for old, new in marks.items():
            said = said.replace(old, new)
        f.write_text(said, encoding="utf-8")


def test_a_text_holds_the_id_and_reads_as_it_was_written(p):
    on_disk = raw(p, "story/story_v001.md")
    assert on_disk.startswith("The {{c01}} turns. {{c01|upper}}'S hands. A tailor would. {{p01|first}} is dark, tailored cloth; Tailors nod.")
    assert text(p, "story/story_v001.md") == LINE
    held = json.loads(raw(p))
    assert held["schema"] == "film_production/v6" and list(held["bible"]["cast"]) == ["{{c01}}", "{{c02}}"]
    assert held["scenes"][0]["lines"][0]["who"] == "{{c01}}" and "{{c01}}" in held["scenes"][0]["purpose"]
    data = world(p).data
    assert list(data["bible"]["cast"]) == ["Tailor", "Client"] and data["scenes"][0]["purpose"] == "The Tailor measures Client"


def test_a_load_and_a_save_change_nothing(p):
    was = raw(p)
    L = world(p)
    assert L._stored(L._as_read()) == was


def test_another_name_is_one_change_and_reads_everywhere(p, capsys):
    files = {f: f.read_bytes() for f in p.rglob("*") if f.is_file() and f.suffix in (".md", ".txt")}
    before = fp.affected(world(p))
    run("cast", p, "rename", "Tailor", "Vera Quill")
    assert "cast Tailor is called Vera Quill now" in capsys.readouterr().out
    assert all(f.read_bytes() == b for f, b in files.items())  # no text was written again
    data = world(p).data
    assert list(data["bible"]["cast"]) == ["Vera Quill", "Client"] and data["scenes"][0]["lines"][0]["who"] == "Vera Quill"
    assert text(p, "story/story_v001.md").startswith("The Vera Quill turns. VERA QUILL'S hands. A tailor would.")
    assert text(p, "jobs/j1/prompt.txt").startswith("Vera Quill lifts the tape.")
    first = idents.in_first(data)
    assert [(first(x["item"]), x["kind"], first(x["text"])) for x in fp.affected(world(p))] == [(x["item"], x["kind"], x["text"]) for x in before]
    run("revert", p, last(p))
    assert list(world(p).data["bible"]["cast"])[0] == "Tailor" and text(p, "story/story_v001.md") == LINE


@pytest.mark.parametrize("new", ["Client", "client", "the shop", "", "  "])
def test_a_name_that_is_taken_or_empty_is_refused_and_nothing_changes(p, new):
    was = raw(p)
    run("cast", p, "rename", "Tailor", new, code=1)
    assert raw(p) == was


def test_a_take_keeps_the_words_and_the_name_it_was_made_with(p):
    made = world(p).data["scenes"][0]["jobs"][0]["takes"][0]["made_with"]
    assert made["names"]["c01"] == "Tailor"
    run("cast", p, "rename", "Tailor", "Vera")
    again = world(p).data["scenes"][0]["jobs"][0]["takes"][0]["made_with"]
    assert again == made
    said = idents.spelled((p / "jobs/j1/prompt.txt").read_bytes(), None, again["names"]).decode()
    assert said.startswith("Tailor lifts the tape.")


def test_the_words_left_are_listed_and_one_is_settled_by_a_press(p, capsys):
    assert fp.naming.mentions(fp, world(p), "cast", "Tailor") == []
    run("cast", p, "rename", "Tailor", "Vera")
    assert 'notice: "tailor" still stands in 1 place where it may be anyone' in capsys.readouterr().out
    [left] = fp.naming.mentions(fp, world(p), "cast", "Vera")
    assert (left["item"], left["word"]) == ("film:f01/story", "tailor") and "A tailor would." in left["line"]
    before = fp.affected(world(p))
    run("cast", p, "settle", "Vera", left["id"])
    assert "Vera would." in text(p, "story/story_v001.md") and fp.naming.mentions(fp, world(p), "cast", "Vera") == []
    assert fp.affected(world(p)) == before
    run("revert", p, last(p))
    assert "A tailor would." in text(p, "story/story_v001.md")


def test_several_words_are_settled_in_one_call(p, capsys):
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", "A tailor sews.\n\nThe old tailor sits.\n"))
    run("cast", p, "rename", "Tailor", "Vera")
    ids = [x["id"] for x in fp.naming.mentions(fp, world(p), "cast", "Vera") if x["item"] == "film:f01/script"]
    assert len(ids) == 2
    capsys.readouterr()
    run("cast", p, "settle", "Vera", ",".join([*ids, "0000000000"]))
    out = capsys.readouterr().out
    assert text(p, "story/script_v001.md") == "Vera sews.\n\nThe old Vera sits.\n" and "notice: 0000000000 is not settled" in out
    run("cast", p, "settle", "Vera", "0000000000", code=1)


def test_a_name_given_again_is_of_somebody_else(p):
    run("cast", p, "remove", "Client")
    run("cast", p, "add", "Client")
    data = world(p).data
    ids = {x["name"]: i for i, x in data["names"].items() if i.startswith("c")}
    assert ids["Client"] in ("c02", "c03") and len(data["bible"]["cast"]) == 2
    run("cast", p, "rename", "Tailor", "Vera")
    run("cast", p, "add", "Tailor")
    run("cast", p, "rename", "Tailor", "Anna")
    assert list(world(p).data["bible"]["cast"]) == ["Vera", "Client", "Anna"]
    assert world(p).data["scenes"][0]["lines"][0]["who"] == "Vera"


def test_a_name_somebody_else_has_by_now_does_not_come_back(p, capsys):
    run("cast", p, "rename", "Tailor", "Vera")
    n = last(p)
    run("cast", p, "add", "Tailor", "--about", "another")
    was = raw(p)
    capsys.readouterr()
    run("revert", p, n, code=1)
    assert "There is another Tailor in this world now" in capsys.readouterr().err and raw(p) == was
    run("cast", p, "rename", "Tailor", "Anna")
    run("revert", p, n)
    assert list(world(p).data["bible"]["cast"]) == ["Tailor", "Client", "Anna"]


def test_an_undone_rename_never_takes_the_id_of_a_removed_one(p):
    run("cast", p, "rename", "Tailor", "Vera")
    n = last(p)
    run("cast", p, "add", "Tailor", "--about", "another")
    run("cast", p, "remove", "Tailor")
    gone = last(p)
    run("revert", p, n)
    assert json.loads(raw(p))["scenes"][0]["lines"][0]["who"] == "{{c01}}" and text(p, "story/story_v001.md") == LINE
    run("cast", p, "rename", "Tailor", "Zoe")
    assert text(p, "story/story_v001.md").startswith("The Zoe turns.") and world(p).data["scenes"][0]["purpose"] == "The Zoe measures Client"
    run("revert", p, gone)
    data = world(p).data
    assert set(data["bible"]["cast"]) == {"Zoe", "Client", "Tailor (removed)"} and data["scenes"][0]["lines"][0]["who"] == "Zoe"


def test_another_rename_settles_nothing_that_is_open(p):
    run("cast", p, "add", "Mara")
    run("location", p, "add", "Mara", "--about", "low")
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", "Mara smiles at Client.\n"))
    run("cast", p, "rename", "Mara", "Vera")
    left = fp.naming.mentions(fp, world(p), "cast", "Vera")
    assert [m["word"] for m in left] == ["Mara"]
    run("cast", p, "rename", "Client", "Bob")
    run("location", p, "rename", "Mara", "Lisbon")
    assert text(p, "story/script_v001.md") == "Mara smiles at Bob.\n"
    assert [m["word"] for m in fp.naming.mentions(fp, world(p), "cast", "Vera")] == ["Mara"]


def test_a_take_is_told_in_the_name_that_stood_in_its_prompt(p):
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt_v002.txt", "Vera lifts the tape.\n"))
    run("package", p, "j1", "--write")
    run("take", p, "j1", "add", touch(p / "jobs/j1/take_2.mp4", "two"))
    run("cast", p, "rename", "Tailor", "Vera")
    run("cast", p, "rename", "Vera", "Zoe")
    job = world(p).data["scenes"][0]["jobs"][0]
    assert text(p, "jobs/j1/prompt_v002.txt") == "Zoe lifts the tape.\n" and job["takes"][1]["made_with"]["names"]["c01"] == "Vera"
    assert job["takes"][0]["made_with"]["names"]["c01"] == "Tailor"
    assert not [x for x in fp.affected(world(p)) if x["item"] == "take:j1/2" or x["kind"] == "stale-package"]  # take 1 is of the prompt before


def test_a_rename_is_one_save_and_leaves_no_copy_of_its_own(p):
    run("scene", p, "set", "s01", "--purpose", "Mara sings")
    run("cast", p, "add", "Mara")
    n = last(p)
    run("cast", p, "rename", "Mara", "Vera")
    [change] = [e for e in world(p).data["log"] if e.get("n", 0) > n]
    assert [c["path"][0] for c in change["changes"]] == ["names"] * len(change["changes"])
    assert not list((p.parent / "backups" / p.name).glob("before_names*"))


def differs(p):
    return [x["item"] for x in fp.affected(world(p)) if "differs from the registered file" in x["text"]]


def test_a_twin_with_the_same_words_stays_as_it_is(p):
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", "A tailor waits.\n"))
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v002.md", "A tailor waits.\n"))
    run("ref", p, "add", touch(p / "refs/notes.md", (p / "story/story_v001.md").read_text(encoding="utf-8")), "--about", "notes")
    clean = differs(p)
    run("cast", p, "rename", "Tailor", "Vera")
    assert differs(p) == clean
    was = raw(p)
    [m] = [m for m in fp.naming.mentions(fp, world(p), "cast", "Vera") if m["what"] == "script"]
    run("cast", p, "settle", "Vera", m["id"])
    assert text(p, "story/script_v002.md") == "Vera waits.\n" and text(p, "story/script_v001.md") == "A tailor waits.\n" and differs(p) == clean
    run("revert", p, last(p))
    assert text(p, "story/script_v002.md") == "A tailor waits.\n" and differs(p) == clean
    assert json.loads(raw(p))["films"] == json.loads(was)["films"]


def test_a_copied_run_settles_its_own_prompt_only(p):
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt_v002.txt", "Tailor waits. A tailor sews.\n"))
    run("package", p, "j1", "--write")
    run("take", p, "j1", "add", touch(p / "jobs/j1/take_2.mp4", "two"))
    run("job", p, "s01", "copy", "j1")
    twin = world(p).data["scenes"][0]["jobs"][1]
    held = fp.abs_path(world(p), twin["prompt"]["versions"][-1]["path"])
    run("cast", p, "rename", "Tailor", "Vera")
    before = held.read_bytes()
    [m] = [m for m in fp.naming.mentions(fp, world(p), "cast", "Vera") if m["what"] == "prompt" and m["item"].endswith("j1")]
    run("cast", p, "settle", "Vera", m["id"])
    assert text(p, "jobs/j1/prompt_v002.txt") == "Vera waits. Vera sews.\n" and held.read_bytes() == before and differs(p) == []
    assert not [x for x in fp.affected(world(p)) if x["item"] == "take:j1/2" or x["kind"] == "stale-package"]
    mw = fp.cut.note_of(world(p).data, "j1/2")  # the take goes on telling the words it was sent
    assert idents.as_sent(mw, (p / "jobs/j1/prompt_v002.txt").read_bytes(), p) == b"Tailor waits. A tailor sews.\n"
    run("revert", p, last(p))
    assert text(p, "jobs/j1/prompt_v002.txt") == "Vera waits. A tailor sews.\n" and differs(p) == []
    assert not [x for x in fp.affected(world(p)) if x["kind"] == "stale-package"]


def behind(p):
    first = idents.in_first(world(p).data)
    return [(first(x["item"]), first(x["text"])) for x in fp.affected(world(p))]


def with_beats(p, *scripts):
    """Beats made from the first of these scripts; then Mara is added."""
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", scripts[0]))
    run("art", p, "s01", "beats", "add", touch(p / "scenes/s01/beats_v002.md", "# Beats\n\n1. One.\n"))
    for i, words in enumerate(scripts[1:], 2):
        run("art", p, "film:f01", "script", "add", touch(p / f"story/script_v00{i}.md", words))
    run("cast", p, "add", "Mara")


@pytest.mark.parametrize("how", ["rename", "convert"])
def test_beats_from_a_script_that_is_gone_are_not_behind_the_one_of_the_same_words(p, how):
    with_beats(p, "Mara sings.\n", "Mara sings.\n")
    run("art", p, "film:f01", "script", "remove", "v1")
    if how == "convert":
        plain(p)
    was = behind(p)
    run(*(("names", p, "--convert") if how == "convert" else ("cast", p, "rename", "Mara", "Vera")))
    assert behind(p) == was


def test_a_scene_that_was_in_another_film_meanwhile_comes_back_as_it_was(p):
    with_beats(p, "Mara sings.\n")
    run("film", p, "add", "--title", "Other")
    other = world(p).data["films"][-1]["id"]
    run("art", p, f"film:{other}", "script", "add", touch(p / "story/other_v001.md", "Another one.\n"))
    was = behind(p)
    run("scene", p, "set", "s01", "--film", other)
    n = last(p)
    run("cast", p, "rename", "Mara", "Vera")
    run("revert", p, n)
    assert behind(p) == was


def test_a_settled_script_leaves_nothing_behind_it(p):
    with_beats(p, "Mara sings. A mara hums.\n", "Mara sings. A mara hums.\n")
    run("cast", p, "rename", "Mara", "Vera")
    was = behind(p)
    [m] = [m for m in fp.naming.mentions(fp, world(p), "cast", "Vera") if m["what"] == "script"]
    run("cast", p, "settle", "Vera", m["id"])
    n = last(p)
    assert behind(p) == was
    run("revert", p, n)
    assert behind(p) == was
    run("revert", p, last(p))
    assert behind(p) == was and text(p, "story/script_v002.md") == "Vera sings. Vera hums.\n"


def sent(p, n):
    return idents.as_sent(fp.cut.note_of(world(p).data, f"j1/{n}"), (p / "jobs/j1/prompt_v002.txt").read_bytes(), p).decode()


@pytest.mark.parametrize("settled", [False, True])
def test_a_removed_take_comes_back_with_what_it_was_sent(p, settled):
    words = "Mara lifts. A mara sits.\n"
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt_v002.txt", words))
    run("package", p, "j1", "--write")
    run("take", p, "j1", "add", touch(p / "jobs/j1/take_2.mp4", "two"))
    run("take", p, "j1", "add", touch(p / "jobs/j1/take_3.mp4", "three"))
    run("take", p, "j1", "3", "remove")
    n = last(p)
    run("cast", p, "add", "Mara")
    run("cast", p, "rename", "Mara", "Vera")
    if settled:
        [m] = [m for m in fp.naming.mentions(fp, world(p), "cast", "Vera") if m["what"] == "prompt"]
        run("cast", p, "settle", "Vera", m["id"])
    run("revert", p, n)
    assert sent(p, 2) == sent(p, 3) == words
    assert not [x for x in fp.affected(world(p)) if x["item"] in ("take:j1/2", "take:j1/3")]


def test_a_take_that_notes_its_prompt_by_its_path_keeps_its_words(p):
    words = "Mara lifts it. Bob sits.\n"
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt_v002.txt", words))
    run("package", p, "j1", "--write")
    run("take", p, "j1", "add", touch(p / "jobs/j1/take_2.mp4", "two"))
    data = json.loads(raw(p))
    data["scenes"][0]["jobs"][0]["takes"][1]["made_with"]["prompt"]["v"] = "jobs/j1/prompt_v002.txt"
    (p / "production.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, new in (("Mara", "Vera"), ("Bob", "Tim")):
        run("cast", p, "add", name)
        run("cast", p, "rename", name, new)
    assert sent(p, 2) == words and text(p, "jobs/j1/prompt_v002.txt") == "Vera lifts it. Tim sits.\n"


def test_a_second_one_of_an_old_name_that_is_undone_leaves_no_notice(p):
    run("cast", p, "add", "Will")
    run("cast", p, "rename", "Will", "Vera")
    run("scene", p, "set", "s01", "--purpose", "Will goes. A will.")
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt_v002.txt", "One.\n"))
    was = fp.affected(world(p))
    run("cast", p, "add", "Will")
    run("revert", p, last(p))
    assert fp.affected(world(p)) == was


def test_a_settled_word_of_a_scene_is_no_hand_of_the_directors(p):
    """What the plan gave the scene is the plan's still."""
    plan = (p / "scenes/s01/plan_v001.md").read_text(encoding="utf-8")
    run("cast", p, "add", "Mara")
    first, line = plan.split("\n", 1)
    run("art", p, "s01", "plan", "add", touch(p / "scenes/s01/plan_v002.md", f"{first} | driver: a mara turns\n{line}"))
    assert world(p).data["scenes"][0]["driver"] == "a mara turns"
    run("cast", p, "rename", "Mara", "Vera")
    [m] = [m for m in fp.naming.mentions(fp, world(p), "cast", "Vera") if m["what"] == "driver"]
    who = fp.model.maker(world(p).data["scenes"][0], "driver")
    run("cast", p, "settle", "Vera", m["id"])
    L = world(p)
    assert L.data["scenes"][0]["driver"] == "Vera turns" and fp.model.maker(L.data["scenes"][0], "driver") == who


def test_the_conversion_leaves_a_file_that_only_has_the_same_words(p):
    plain(p)
    run_ = json.loads(raw(p))
    twin = touch(p / "refs/notes.md", (p / "story/story_v001.md").read_bytes().decode("utf-8"))
    run_["library"].append({"id": "r900", "kind": "text", "path": "refs/notes.md", "about": "notes", "tags": [],
                            "sha1": fp.facts(twin)[0], "bytes": fp.facts(twin)[1], "date": run_["created"]})
    (p / "production.json").write_text(json.dumps(run_, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    was = fp.affected(world(p))
    run("names", p, "--convert")
    assert fp.affected(world(p)) == was


def test_older_edits_go_back_past_a_rename_that_held_their_words(p):
    f = p / "story/script_v001.md"
    run("art", p, "film:f01", "script", "add", touch(f, "Mara sings.\n"))
    for words in ("Mara sits.\n", "Mara sings.\n"):
        run("art", p, "film:f01", "script", "amend", "v1", touch(p / "new.md", words))
    second = last(p)
    run("cast", p, "add", "Mara")
    clean = [x for x in fp.affected(world(p)) if "script" in x["item"]]
    run("cast", p, "rename", "Mara", "Vera")
    assert text(p, "story/script_v001.md") == "Vera sings.\n"
    run("revert", p, second)
    assert text(p, "story/script_v001.md") == "Mara sits.\n"  # as it was typed; the page lists it
    run("revert", p, second - 1)
    assert text(p, "story/script_v001.md") == "Mara sings.\n" and [x for x in fp.affected(world(p)) if "script" in x["item"]] == clean


@pytest.mark.parametrize("after", [1, 2])
def test_a_rename_cut_off_half_way_is_finished_by_the_next(p, monkeypatch, after):
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", "Mara sings.\n"))
    run("art", p, "s01", "beats", "add", touch(p / "scenes/s01/beats_v002.md", "# Beats\n\n1. Mara sings.\n"))
    run("cast", p, "add", "Mara")
    clean = fp.affected(world(p))
    real, left = fp.files_.swap_in, [after]

    class Killed(BaseException):
        pass

    def swap_in(*a, **k):
        if not left[0]:
            raise Killed
        left[0] -= 1
        return real(*a, **k)

    def write(self, words):
        raise Killed
    monkeypatch.setattr(fp.files_, "swap_in", swap_in)
    monkeypatch.setattr(fp.Ledger, "_write", write)
    monkeypatch.setattr(fp.Ledger, "_take_back", lambda *a: (["x"], []))
    assert (fp.main(["cast", str(p), "rename", "Mara", "Vera"]) or 0) == 1
    monkeypatch.undo()
    monkeypatch.setenv("FILM_DESK_PRESS", "1")
    assert text(p, "story/script_v001.md") == "Mara sings.\n"  # nothing reads otherwise meanwhile
    run("cast", p, "rename", "Mara", "Vera")
    first = idents.in_first(world(p).data)
    assert text(p, "story/script_v001.md") == "Vera sings.\n"
    assert [(first(x["item"]), first(x["text"])) for x in fp.affected(world(p))] == [(x["item"], x["text"]) for x in clean]


def test_a_file_left_by_a_cut_off_rename_is_known_after_the_next_name_too(p, monkeypatch):
    f = p / "story/script_v001.md"
    run("art", p, "film:f01", "script", "add", touch(f, "Mara A.\n"))
    run("cast", p, "add", "Mara")

    def write(self, words):
        raise OSError
    monkeypatch.setattr(fp.Ledger, "_write", write)
    monkeypatch.setattr(fp.Ledger, "_take_back", lambda *a: (["x"], []))
    assert fp.main(["cast", str(p), "rename", "Mara", "Vera"]) == 1
    monkeypatch.undo()
    monkeypatch.setenv("FILM_DESK_PRESS", "1")
    assert idents.ids_in(f.read_bytes())
    time.sleep(1.1)  # what a save kept is told from another's by its second
    run("art", p, "film:f01", "script", "amend", "v1", touch(p / "new.md", "Mara B.\n"))
    n = last(p)
    run("cast", p, "rename", "Mara", "Vera")
    run("revert", p, n)
    run("cast", p, "rename", "Client", "Bob")
    assert text(p, "story/script_v001.md") == "Vera A.\n" and differs(p) == []


def test_a_conversion_cut_off_after_its_ledger_harms_no_later_rename(p, monkeypatch):
    plain(p)
    listed = fp.affected(world(p))
    monkeypatch.setattr(fp.Path, "unlink", lambda self, missing_ok=False, real=fp.Path.unlink: None if self.name == "being_written.json" else real(self, missing_ok=missing_ok))
    run("names", p, "--convert")
    monkeypatch.undo()
    monkeypatch.setenv("FILM_DESK_PRESS", "1")
    was = (p / "jobs/j1/package.json").read_bytes()
    run("cast", p, "rename", "Client", "Bob")
    assert (p / "jobs/j1/package.json").read_bytes() == was
    first = idents.in_first(world(p).data)
    assert [(first(x["item"]), first(x["text"])) for x in fp.affected(world(p))] == [(x["item"], x["text"]) for x in listed]


def test_a_name_that_is_an_ordinary_word_is_told_only_where_it_is_sure(p, capsys):
    run("cast", p, "add", "Will")
    run("line", p, "s01", "add", "--who", "Will", "--text", "Will you come back? THE SUN WILL RISE. Ask Will.")
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", "Will's coat. The sun will rise on Will.\n\nWILL: Now.\n"))
    run("cast", p, "rename", "Will", "Tom")
    assert world(p).data["scenes"][0]["lines"][-1]["text"] == "Will you come back? THE SUN WILL RISE. Ask Tom."
    assert text(p, "story/script_v001.md") == "Tom's coat. The sun will rise on Tom.\n\nTOM: Now.\n"
    assert {m["word"] for m in fp.naming.mentions(fp, world(p), "cast", "Tom")} == {"Will", "WILL"}  # never "will"


def test_what_was_typed_before_the_character_was_added_takes_the_new_name(p):
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v001.md", "Mara sings. A mara would not.\n"))
    run("art", p, "j1", "prompt", "add", touch(p / "jobs/j1/prompt_v002.txt", "Mara sings.\n"))
    run("scene", p, "set", "s01", "--purpose", "Mara sings")
    run("cast", p, "add", "Mara")
    before = fp.affected(world(p))
    run("cast", p, "rename", "Mara", "Vera")
    n, first = last(p), idents.in_first(world(p).data)
    assert text(p, "story/script_v001.md") == "Vera sings. A mara would not.\n" and text(p, "jobs/j1/prompt_v002.txt") == "Vera sings.\n"
    assert world(p).data["scenes"][0]["purpose"] == "Vera sings"
    assert [(first(x["item"]), first(x["text"])) for x in fp.affected(world(p))] == [(x["item"], x["text"]) for x in before]
    run("revert", p, n)
    assert text(p, "story/script_v001.md") == "Mara sings. A mara would not.\n" and world(p).data["scenes"][0]["purpose"] == "Mara sings"
    assert not list((p.parent / "backups" / p.name).glob("before_names*"))


def test_a_character_and_a_place_of_one_name_stay_two(p):
    run("cast", p, "add", "Mara")
    run("location", p, "add", "Mara", "--about", "Mara is a low town")
    run("lock", p, "add", "--kind", "light", "--title", "dusk", "--text", "Dusk", "--owner", "Mara")
    run("lock", p, "add", "--kind", "voice", "--title", "low", "--text", "Low", "--owner", "Mara")
    run("cast", p, "rename", "Mara", "Vera")
    data = world(p).data
    assert data["bible"]["locations"]["Mara"]["about"] == "Mara is a low town"
    assert [k["owner"] for k in data["locks"]] == ["Mara", "Vera"]


def test_the_fields_and_the_ground_of_a_picture_take_the_name_with_its_prompt(p):
    run("ref", p, "want", "--kind", "image", "--about", "her", "--route", "krea2", "--prompt", "x")
    run("ref", p, "set", "r001", "--surface", "Tailor's coat")
    run("ref", p, "set", "r001", "--fields", json.dumps({"camera": "close on Tailor", "skin": "Tailor is pale"}))
    before = world(p).data["library"][0]
    run("cast", p, "rename", "Tailor", "Vera")
    e = world(p).data["library"][0]
    assert e["surface"] == "Vera's coat" and e["prompt_fields"] == {k: v.replace("Tailor", "Vera") for k, v in before["prompt_fields"].items()}
    assert e["prompt"] == before["prompt"].replace("Tailor", "Vera") and "Vera is pale" in e["prompt"]


@pytest.mark.parametrize("after", [1, 2, 3])
def test_a_conversion_cut_off_half_way_is_mended_by_the_next(p, monkeypatch, after):
    plain(p)
    words, listed = {f: f.read_bytes() for f in [*p.rglob("*.md"), p / "jobs/j1/prompt.txt"]}, fp.affected(world(p))
    real, left = fp.files_.swap_in, [after]

    class Killed(BaseException):
        pass

    def swap_in(*a, **k):
        if not left[0]:
            raise Killed
        left[0] -= 1
        return real(*a, **k)
    monkeypatch.setattr(fp.files_, "swap_in", swap_in)
    monkeypatch.setattr(fp.Ledger, "_take_back", lambda *a: ([], []))  # a killed program puts nothing back
    with pytest.raises(Killed):
        run("names", p, "--convert")
    monkeypatch.undo()
    monkeypatch.setenv("FILM_DESK_PRESS", "1")
    assert json.loads(raw(p))["schema"] == fp.PLAIN and any(f.read_bytes() != b for f, b in words.items())
    run("names", p, "--convert")
    assert json.loads(raw(p))["schema"] == fp.SCHEMA and fp.affected(world(p)) == listed
    assert {f: idents.read(f).encode() for f in words} == {f: b.replace(b"\r\n", b"\n") for f, b in words.items()}
    assert not list((p.parent / "backups" / p.name).rglob("being_written.json"))


def test_a_world_with_a_run_going_is_not_converted(p, capsys):
    plain(p)
    was, going = raw(p), touch(p / "takes/runs/going.json", "{}")
    run("names", p, "--convert", code=1)
    assert "A run of this world is going" in capsys.readouterr().err and raw(p) == was
    going.unlink()
    run("names", p, "--convert")


def test_a_plain_world_with_a_mark_in_its_words_is_left_alone(p, capsys):
    plain(p)
    touch(p / "story/story_v001.md", "A {{c01}} in a text.\n")
    was = raw(p)
    run("names", p, "--convert", code=1)
    assert "story/story_v001.md has a mark such as {{c01}}" in capsys.readouterr().err and raw(p) == was


def test_a_request_sent_before_the_conversion_still_finds_its_prompt(p):
    plain(p)
    L = world(p)
    sha = L.data["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["sha1"]
    mw = {"prompt": {"v": "v1", "sha1": sha}, "refs": [], "segments": [], "sent": "job"}
    run("names", p, "--convert")
    run("cast", p, "rename", "Tailor", "Vera")
    L = world(p)
    job = L.data["scenes"][0]["jobs"][0]
    grade, now_ = fp.sent_of({"sent": {"grade": "draft", "made_with": mw}}, L, job)
    assert now_["prompt"]["sha1"] == job["prompt"]["versions"][0]["sha1"] != sha and now_["names"]["c01"] == "Tailor"


def test_a_world_from_before_reads_as_it_did_and_is_converted_once(p, capsys):
    plain(p)
    words = {f: f.read_text(encoding="utf-8") for f in [*p.rglob("*.md"), p / "jobs/j1/prompt.txt"]}
    data, listed, was = world(p).data, fp.affected(world(p)), raw(p)
    assert "names" not in data and "{{" not in was + "".join(words.values())
    run("cast", p, "set", "Client", "--height", "1.8")  # it works as it did, as plain words
    assert json.loads(raw(p))["schema"] == fp.PLAIN
    run("names", p, "--convert")
    assert json.loads(raw(p))["schema"] == fp.SCHEMA and "{{c01}}" in raw(p, "story/story_v001.md")
    assert {f: idents.read(f) for f in words} == words
    assert fp.affected(world(p)) == listed
    kept = p.parent / "backups" / p.name / "before_names"
    assert any(f.read_text(encoding="utf-8") == LINE for f in kept.rglob("story_v001.md"))
    held = raw(p)
    capsys.readouterr()
    run("names", p, "--convert")
    assert raw(p) == held  # once


def test_a_plain_world_is_converted_by_its_first_rename(p):
    plain(p)
    run("cast", p, "rename", "Tailor", "Vera")
    assert json.loads(raw(p))["schema"] == fp.SCHEMA and text(p, "story/story_v001.md").startswith("The Vera turns.")


def test_the_local_render_is_handed_the_names(p):
    L = world(p)
    f = p / "jobs/j1/prompt.txt"
    args = ["--prompt-file", str(f), "--seed", "1"]
    told = targets.args_in_words(L, {"id": "j1"}, args)
    assert told[0] == "--prompt-file" and told[2:] == args[2:] and args[1] == str(f)
    assert open(told[1], encoding="utf-8").read() == "Tailor lifts the tape. Client waits in the shop.\n"
    bare = touch(p / "jobs/j1/bare.txt", "A door.\n")
    assert targets.args_in_words(L, {"id": "j1"}, ["--prompt-file", str(bare)]) == ["--prompt-file", str(bare)]
    touch(f, "{{c09}} waits.\n")
    with pytest.raises(fp.UserError, match="not in this world any more"):
        targets.args_in_words(L, {"id": "j1"}, args)
    said = L.data["scenes"][0]
    touch(f, "<Subject 1> says, <d>{{%s/%s}}</d>\n" % (said["id"], said["lines"][0]["id"]))  # a line's mark and no name
    told = targets.args_in_words(L, {"id": "j1"}, args)
    assert open(told[1], encoding="utf-8").read() == "<Subject 1> says, <d>%s</d>\n" % said["lines"][0]["text"]


def test_the_paid_mark_of_a_prompt_holds_its_names(p):
    assert fp.named_in(p, p / "jobs/j1/prompt.txt") == {"c01": "Tailor", "c02": "Client", "p01": "the shop"}
    run("cast", p, "rename", "Tailor", "Vera")
    assert fp.named_in(p, p / "jobs/j1/prompt.txt")["c01"] == "Vera"


# ----------------------------------------------------------------------------- the desk
def post(d, body, name="alpha"):
    return d.post(f"/api/projects/{name}/set", body)[:2]


def test_the_desk_renames_keeps_the_conversation_and_lists_what_is_left(desk, p):
    shutil.copytree(p, desk.projects / "cloth")
    app = desk.app
    item = app.thread_item("cloth", "cast:Tailor")
    app.append_thread("cloth", item, {"type": "turn", "role": "director", "at": "2026-01-01T00:00:00Z", "text": "red", "mode": "do"})
    status, out = post(desk, {"op": "cast.rename", "name": "Tailor", "to": "Vera"}, "cloth")
    assert status == 200 and out["change"]["item"] == "cast:Vera" and out["change"]["n"] and out["caused"] == [], out
    assert [t["text"] for t in app.thread("cloth", "cast:Vera")["turns"]] == ["red"]
    [row] = [r for r in app.threads("cloth")["threads"] if r["kind"] == "cast"]
    assert row["key"] == "cast:Vera" and "Tailor" not in row["label"]
    who = desk.get("/api/projects/cloth/assets")[1]["cast"][0]
    assert who["id"] == "c01" and who["was"] == ["Tailor"] and [m["word"] for m in who["mentions"]] == ["tailor"]
    status, out = post(desk, {"op": "cast.settle", "name": "Vera", "at": who["mentions"][0]["id"]}, "cloth")
    assert status == 200, out
    assert desk.get("/api/projects/cloth/assets")[1]["cast"][0]["mentions"] == []
    status, out = post(desk, {"op": "cast.rename", "name": "Vera", "to": "Client"}, "cloth")
    assert status == 400 and "Traceback" not in out["error"]


def test_the_desk_shows_a_take_s_prompt_with_the_names_of_then(desk, p):
    shutil.copytree(p, desk.projects / "cloth")
    assert post(desk, {"op": "cast.rename", "name": "Tailor", "to": "Vera"}, "cloth")[0] == 200
    at = "/api/projects/cloth/text?path=jobs/j1/prompt.txt"
    assert desk.get(at)[1]["text"].startswith("Vera lifts") and desk.get(at + "&take=j1/1")[1]["text"].startswith("Tailor lifts")


def test_the_desk_converts_a_plain_world_when_it_starts(desk, p, monkeypatch):
    plain(p)
    shutil.copytree(p, desk.projects / "cloth")
    was = text(desk.projects / "cloth", "story/story_v001.md")
    desk.app.hold_names()
    assert json.loads(raw(desk.projects / "cloth"))["schema"] == fp.SCHEMA and text(desk.projects / "cloth", "story/story_v001.md") == was
    assert "{{c01}} \"Tailor\"" in desk.app.names_line("cloth")


def test_a_world_that_cannot_be_converted_goes_on_as_it_is(desk, p, monkeypatch):
    plain(p)
    shutil.copytree(p, desk.projects / "cloth")
    was = raw(desk.projects / "cloth")

    def broken(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(desk.app, "run_checked", broken)
    desk.app.hold_names()
    assert raw(desk.projects / "cloth") == was and desk.get("/api/projects/cloth/assets")[0] == 200
