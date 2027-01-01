"""The film check (film_read.py, fp film-check, and the desk's half in consistency.py): one film's scenes, shots and prompts side by side for a
reader, the gaps the desk tells by itself, and that it is kept apart from the world's read. Gemini is the stand-in of test_gemini_turn.py."""
from __future__ import annotations


from test_consistency import answers, check, flag, row, view
from test_continuity import say, w  # noqa: F401  (w is a fixture)
from test_film_desk import touch
from test_gemini_turn import desk, thread  # noqa: F401

import consistency as C
import film_read
import fp

ROOT = fp.ROOT


def film_view(d, film="f01"):
    return d.get(f"/api/projects/alpha/consistency?film={film}")[1]


def first_take(d) -> tuple[str, str]:
    """(scene, take) of the first take of film f01, which gets a prompt."""
    alpha = d.projects / "alpha"
    L = fp.Ledger(str(alpha)).load()
    sc = next(s for s in fp.film_scenes(L.data, film_read.film_of(L.data, "f01")) if s["jobs"])
    path = touch(alpha / "jobs/words.txt", "Ann stands left of the red door.\nAnn holds the lamp in the right hand.")
    assert fp.main(["art", str(alpha), sc["jobs"][0]["id"], "prompt", "add", str(path)]) in (0, None)
    return sc["id"], sc["jobs"][0]["id"]


def number(d, item: str) -> str:
    L, base = d.app.load("alpha")
    given, _ = C.sources(L, base, film_read.film_of(L.data, "f01"))
    C.packet(given)
    return next(s["id"] for s in given if s["item"] == item)


# --------------------------------------------------------------------------- what is read
def built(w):  # noqa: F811
    """Three scenes with a shot each; the first and the second have a take with a prompt."""
    for n, sid in enumerate(("s01", "s02", "s03"), 1):
        assert w("shot", sid, "add", f"sh{n}", "--range", "0", "5", "--action", f"Mara walks {n}.", "--cast", "Mara")[0] == 0
    L = fp.Ledger(str(w.p)).load()
    shots = {s["id"]: s["shots"][0]["id"] for s in L.data["scenes"]}
    for sid, words in (("s01", "Mara at the pier."), ("s02", "Mara in the hall.")):
        code, said = w("job", sid, "add", f"j_{sid}", "--shots", shots[sid], "--duration", "5")
        assert code == 0, said
        path = w.p / f"{sid}.txt"
        path.write_text(words, encoding="utf-8")
        code, said = w("art", f"j_{sid}", "prompt", "add", str(path))
        assert code == 0, said
    return fp.Ledger(str(w.p)).load()


def test_scenes_come_in_the_films_order_each_with_its_prompts_after_it(w):  # noqa: F811
    L = built(w)
    given, missing = film_read.sources(L, L.data["films"][0])
    items = [s["item"] for s in given if s["item"].startswith(("scene:", "job:"))]
    assert items == ["scene:s01", "job:j_s01", "scene:s02", "job:j_s02", "scene:s03"] and missing == []
    assert [s["script"] for s in given if s["item"].startswith("job:")] == [True, True]
    assert "Mara walks 1." in next(s["text"] for s in given if s["item"] == "scene:s01")


def test_an_injury_that_holds_stands_in_the_next_scene_and_a_prompt_without_it_is_a_gap(w):  # noqa: F811
    built(w)
    say(w, "s01", "--cast", "Mara", "--injuries", "cut left hand")
    L = fp.Ledger(str(w.p)).load()
    film = L.data["films"][0]
    assert "cut left hand" in next(s["text"] for s in film_read.sources(L, film)[0] if s["item"] == "scene:s02")
    gaps = film_read.gaps(L, film)
    assert {g["item"] for g in gaps} == {"job:j_s01", "job:j_s02"} and all("cut left hand" in g["says"] for g in gaps)
    say(w, "s02", "--cast", "Mara", "--injuries", "none")
    L = fp.Ledger(str(w.p)).load()
    assert "scene:s02" in {g["item"] for g in film_read.gaps(L, film)}  # the clash of the two scenes


def test_a_prompt_whose_file_is_gone_is_named(w):  # noqa: F811
    L = built(w)
    (L.dir / next(s for s in L.data["scenes"] if s["id"] == "s01")["jobs"][0]["prompt"]["versions"][0]["path"]).unlink()
    given, missing = film_read.sources(L, L.data["films"][0])
    assert "job:j_s01" not in [s["item"] for s in given] and len(missing) == 1 and "j_s01" in missing[0]


def test_the_command_prints_it_and_changes_nothing(w):  # noqa: F811
    built(w)
    was = (w.p / "production.json").read_bytes()
    code, said = w("film-check", "--film", "f01", turn=True)
    assert code == 0 and all(name in said for name in film_read.PASSES) and "Mara in the hall." in said
    assert "every prompt says" in w("film-check", "--film", "f01", "--gaps")[1]
    assert w("film-check", "--film", "f09")[0] != 0 and (w.p / "production.json").read_bytes() == was


# --------------------------------------------------------------------------- on the desk
def test_a_films_check_is_kept_apart_from_the_worlds_read(desk):  # noqa: F811
    sid, jid = first_take(desk)
    assert film_view(desk)["ready"] and film_view(desk)["last"] is None
    answers(desk, {**row(number(desk, f"job:{jid}"), "left of the red door", number(desk, f"job:{jid}"), "lamp in the right hand", "Two hands."), "pass": "staging"},
            {**row(number(desk, f"job:{jid}"), "holds the lamp", number(desk, f"job:{jid}"), "the red door"), "pass": "made up"})
    status, events = check(desk, film="f01")
    assert status == 200 and events[-1]["type"] == "done"
    sent = desk.calls()[0]["text"]
    assert "Ann stands left of the red door." in sent and "staging: who is on which side" in sent
    last = film_view(desk)["last"]
    assert [r["pass"] for r in last["rows"]] == ["Staging", None] and last["rows"][0]["a"]["link"].startswith("#/p/alpha")
    assert view(desk)["last"] is None and view(desk)["ended"] is None
    asked, told = thread(desk)["turns"]
    assert "scenes and prompts" in asked["text"] and "Staging: Two hands." in told["text"]


def test_a_row_of_it_is_flagged_on_what_it_names(desk):  # noqa: F811
    _, jid = first_take(desk)
    n = number(desk, f"job:{jid}")
    answers(desk, row(n, "left of the red door", n, "lamp in the right hand"))
    check(desk, film="f01")
    at = film_view(desk)["last"]["at"]
    assert flag(desk, at=at, n=1)[0] == 409  # the world has no such read
    assert flag(desk, at=at, n=1, film="f01")[0] == 200
    f = desk.app.load("alpha")[0].data["flags"][-1]
    assert f["item"] == f"job:{jid}" and f["cause"].startswith("Film check of") and film_view(desk)["last"]["rows"][0]["flag"]["id"] == f["id"]


def test_an_unknown_film_and_one_without_a_prompt_are_refused(desk):  # noqa: F811
    assert check(desk, film="f99")[0] in (400, 404, 409) and check(desk, film=["f01"])[0] == 400
    alpha = str(desk.projects / "alpha")
    assert fp.main(["film", alpha, "add", "--title", "Later"]) in (0, None)
    status, events = check(desk, film="f02")
    assert (status, events[0]["error"]) == (409, C.NO_PROMPT) and desk.calls() == [] and thread(desk)["turns"] == []


def test_only_a_new_prompt_has_its_film_checked_again(desk):  # noqa: F811
    first_take(desk)
    L, _ = desk.app.load("alpha")
    saves = fp.history(L.data)
    assert desk.app.prompts_new(L, saves[:1]) == ["f01"] and desk.app.prompts_new(L, []) == []
    sid = L.data["scenes"][0]["id"]
    assert fp.main(["scene", str(desk.projects / "alpha"), "set", sid, "--tone", "quiet"]) in (0, None)
    L, _ = desk.app.load("alpha")
    assert desk.app.prompts_new(L, fp.history(L.data)[:1]) == []


def test_the_routine_is_listed_and_every_turn_that_changes_a_film_is_told_of_it(desk):  # noqa: F811
    name = "change-through-the-film"
    assert f"routines/{name}.md" in desk.app.rules_line("alpha", "do")
    text = (ROOT / f"pipelines/film/routines/{name}.md").read_text(encoding="utf-8")
    assert text.splitlines()[2].startswith("Asks first:") and f"routines/{name}.md" in (ROOT / "pipelines/film/routines/CONTEXT.md").read_text(encoding="utf-8")


def test_what_google_would_drop_is_not_sent_and_claude_reads_it_whole_where_it_answers(desk):  # noqa: F811
    first_take(desk)
    L, base = desk.app.load("alpha")
    given, _ = C.sources(L, base, film_read.film_of(L.data, "f01"))
    assert film_view(desk)["reader"] == "gemini" and desk.app.check_reader("alpha", "f01").id == "gemini"
    long = [{**given[0], "text": "é" * 60_000, "item": f"job:x{i}"} for i in range(2)]  # two bytes each
    assert len(C.packet(long, "gemini").text("", "").encode()) < 191_000 and [len(s["sent"]) for s in long] == [60_000, 25_000]
    assert [len(s["sent"]) for s in (C.packet(long, "claude"), long)[1]] == [60_000, 60_000]
    assert C.reader(desk.app, long).id == "claude"


def test_a_session_that_saves_a_prompt_is_told_to_have_the_film_read(w):  # noqa: F811
    built(w)
    path = w.p / "s01.txt"
    path.write_text("Mara at the long pier.", encoding="utf-8")
    assert "film-check" in w("art", "j_s01", "prompt", "add", str(path))[1]


def test_a_line_that_no_shot_holds_is_read_with_its_scene(w):  # noqa: F811
    built(w)
    assert w("line", "s01", "add", "--who", "Mara", "--text", "Nobody waits for me.")[0] == 0
    L = fp.Ledger(str(w.p)).load()
    assert "Nobody waits for me." in next(s["text"] for s in film_read.sources(L, L.data["films"][0])[0] if s["item"] == "scene:s01")


def test_a_path_that_is_none_loses_one_prompt_and_not_the_section(w):  # noqa: F811
    L = built(w)
    L.data["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["path"] = "a\0b"
    film = L.data["films"][0]
    assert film_read.gaps(L, film) == [] and len(film_read.sources(L, film)[1]) == 1


def test_claude_reads_what_is_too_long_also_where_another_answers_and_never_where_it_is_not_set_up(desk, monkeypatch):  # noqa: F811
    long = [{"item": f"job:x{i}", "label": "x", "text": "x" * 60_000, "script": True} for i in range(4)]
    monkeypatch.setattr(C.service_turn, "chosen", lambda app: C.assistants.Choice(C.assistants.ASSISTANTS["gemini"]))
    assert C.reader(desk.app, long).id == "claude"
    monkeypatch.setattr(desk.app, "claude_cmd", None)
    assert C.reader(desk.app, long).id == "gemini"


def test_a_prompt_file_shared_with_another_folder_is_not_sent(desk, tmp_path):  # noqa: F811
    _, jid = first_take(desk)
    L, base = desk.app.load("alpha")
    film = film_read.film_of(L.data, "f01")
    path = base / next(j for sc in L.data["scenes"] for j in sc["jobs"] if j["id"] == jid)["prompt"]["versions"][-1]["path"]
    assert f"job:{jid}" in [s["item"] for s in C.sources(L, base, film)[0]]
    (tmp_path / "other.txt").hardlink_to(path)
    given, missing = C.sources(L, base, film)
    assert f"job:{jid}" not in [s["item"] for s in given] and any("may not be sent" in m for m in missing)
