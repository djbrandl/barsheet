"""The film's objects: who made each property, what a brief holds, what a prompt leaves out of it and what changed since, and
the order in which a film is built from its idea."""
import sys

import pytest

from test_casting import PLAN, scene, world  # noqa: F401
from test_one_press import ROOT, fp, job, load, p, run, save, touch  # noqa: F401

sys.path.insert(0, str(ROOT / "scripts/film_production/desk"))
import genesis  # noqa: E402
from film_production.core import standing  # noqa: E402

model = fp.model
NOTES = PLAN.replace("## Runtime", """## Shot notes

[sh010 | TAILOR] He threads the needle, eyes narrowed. Because: we meet him by his hands.
[sh020 | CLIENT] She says: "Is it ready?" [keyframe candidate]
[sh030 | TAILOR, CLIENT] He measures, she watches him.

## Runtime""")


def as_claude(m):
    m.setenv("FILM_DESK_PANEL", "1")


def plan(p, text=NOTES):
    run(p, "plan", "s09", "add", str(touch(p / "plan_in.md", text.encode())))


def shot(p, nn):
    return next(s for s in scene(p)["shots"] if s["id"].endswith(nn))


def test_a_plans_note_gives_each_part_of_the_acting_its_own_field(world, monkeypatch):
    plan(world, NOTES.replace("He threads the needle, eyes narrowed. Because:", "He threads the needle. Want: to finish before she comes. Changes: the bell "
                              "rings and his hands stop.\n  Pause: 1 s after the bell. Because:").replace("she watches him.", "she says \"Reaction: none\"."))
    one, three = shot(world, "sh010"), shot(world, "sh030")
    assert [one.get(k) for k in ("action", "want", "turn", "reaction", "pause", "why")] == [
        "He threads the needle.", "to finish before she comes.", "the bell rings and his hands stop.", None, "1 s after the bell.", "we meet him by his hands."]
    assert three["action"].endswith('she says "Reaction: none".') and not three.get("reaction")  # words in a line are not a label
    run(world, "shot", "s09", "set", one["id"], "--pause", "")                              # taken out by hand: another plan leaves it out
    as_claude(monkeypatch)
    plan(world, NOTES.replace("eyes narrowed. Because:", "eyes narrowed. Pause: 2 s. Because:"))
    assert not shot(world, "sh010")["pause"]


def world_of(p):
    return model.World(fp, fp.Ledger(str(p)).load())


@pytest.fixture
def made(world, monkeypatch):
    """The scene with its plan and a job, written by a model."""
    with monkeypatch.context() as m:
        as_claude(m)
        plan(world)
        run(world, "job", "s09", "add", "j9", "--duration", "10", "--shots", ",".join(s["id"] for s in scene(world)["shots"]), "--target", "h3")
    return world


def prompt(p, text):
    run(p, "art", "j9", "prompt", "add", str(touch(p / "in.txt", text.encode())))


def test_a_plan_in_use_sets_the_shots_with_what_happens_and_why(made):
    one = shot(made, "sh010")
    assert one["action"].startswith("He threads the needle") and one["why"].startswith("we meet him")
    assert {one["made_by"][k] for k in ("size", "action", "cast")} == {"ai"}
    assert shot(made, "sh020")["keyframe_candidate"]


def test_what_the_director_sets_stays_when_the_plan_changes(made, monkeypatch):
    p = made
    run(p, "shot", "s09", "set", "s09_sh010", "--size", "close-up")
    assert shot(p, "sh010")["made_by"]["size"] == "hand"
    with monkeypatch.context() as m:
        as_claude(m)
        plan(p, NOTES.replace("| wide | 35", "| medium | 40").replace("eyes narrowed", "lips pressed"))
    one = shot(p, "sh010")
    assert one["size"] == "close-up" and one["lens"] == 40 and "lips pressed" in one["action"]


def test_a_model_changes_what_is_the_directors_only_on_their_word(made, monkeypatch):
    p = made
    run(p, "shot", "s09", "set", "s09_sh010", "--size", "close-up")
    as_claude(monkeypatch)
    with pytest.raises(AssertionError):
        run(p, "shot", "s09", "set", "s09_sh010", "--size", "wide")
    run(p, "shot", "s09", "set", "s09_sh010", "--move", "slow push in")
    assert (shot(p, "sh010")["size"], shot(p, "sh010")["move"]) == ("close-up", "slow push in")
    run(p, "shot", "s09", "set", "s09_sh010", "--size", "wide", "--asked")
    assert (shot(p, "sh010")["size"], shot(p, "sh010")["made_by"]["size"]) == ("wide", "hand")


def test_the_flag_goes_either_way_and_only_the_director_gives_theirs_away(made, monkeypatch):
    p = made
    run(p, "made", "shot:s09_sh010", "action", "hand")
    assert shot(p, "sh010")["made_by"]["action"] == "hand"
    with monkeypatch.context() as m:
        as_claude(m)
        with pytest.raises(AssertionError):
            run(p, "made", "shot:s09_sh010", "action", "ai")
    run(p, "made", "shot:s09_sh010", "action", "ai")
    assert shot(p, "sh010")["made_by"]["action"] == "ai"


def test_a_word_read_from_the_plan_is_kept_when_the_director_takes_it(made):
    d = load(made)
    sc = next(s for s in d["scenes"] if s["id"] == "s09")
    for row in (sc, *sc["shots"]):  # a scene from before its plan's words were kept on it
        for k in ("tone", "action", "made_by"):
            row.pop(k, None)
    sc["plan"]["versions"][-1].pop("read")
    save(made, d)
    run(made, "made", "shot:s09_sh010", "action", "hand")
    assert shot(made, "sh010")["action"].startswith("He threads the needle")


def test_undo_takes_back_a_value_and_who_made_it(made):
    p = made
    run(p, "shot", "s09", "set", "s09_sh010", "--size", "close-up")
    run(p, "revert", str(load(p)["log"][-1]["n"]))
    assert (shot(p, "sh010")["size"], shot(p, "sh010")["made_by"]["size"]) == ("wide", "ai")


def test_a_brief_holds_everything_the_job_points_to_and_says_it_the_same_way(made):
    text = world_of(made).job("j9").to_brief().text()
    for part in ("Tailor", "a client", "the shop", "He threads the needle", "<Picture 1>", "The CLIENT stands at the door"):
        assert part in text
    assert text == world_of(made).job("j9").to_brief().text()


def test_a_prompt_that_leaves_out_a_shot_or_spoken_words_says_so(made):
    prompt(made, "Shot 1: <Picture 1>, <Picture 2>. He threads. Shot 2: she asks \"Is it done?\"")
    gaps = world_of(made).job("j9").gaps()
    assert gaps["unsaid"] == ["shot sh030", "the words \"Is it ready?\""]
    prompt(made, "Shot 1: <Picture 1>, <Picture 2>. He threads. Shot 2: she asks \"Is it ready?\" Shot 3: he measures.")
    assert world_of(made).job("j9").gaps()["unsaid"] == []


def test_a_prompt_knows_by_name_what_changed_since(made):
    p = made
    prompt(p, "Shot 1, shot 2 \"Is it ready?\", shot 3 <Picture 1> <Picture 2>")
    assert world_of(p).job("j9").behind() == []
    run(p, "shot", "s09", "set", "s09_sh020", "--move", "slow push in")
    assert world_of(p).job("j9").behind() == ["Shot sh020"]
    found = [x for x in fp.affected(fp.Ledger(str(p)).load()) if x["item"] == "job:j9"]
    assert found and "Shot sh020" in found[0]["text"] and found[0]["cause"] == "brief"


def left(p):
    L = fp.Ledger(str(p)).load()
    return [(s["routine"], s["id"]) for s in genesis.steps(standing.Things(fp, L), L.data["films"][0])]


def test_a_film_is_built_from_its_idea_in_order_and_never_over_what_is_there(p):
    d = load(p)
    fid = d["films"][0]["id"]
    d["scenes"] = []
    save(p, d)
    L = fp.Ledger(str(p)).load()
    film = L.data["films"][0]
    film["artifacts"] = {}
    film.pop("about", None)
    L.data.pop("background", None)
    film.pop("background", None)
    assert genesis.view(standing.Things(fp, L), film)["cannot"] == genesis.NO_IDEA
    film["about"] = "A tailor and a client."
    seen = genesis.view(standing.Things(fp, L), film)
    assert seen["next"]["message"] == f"Draft the routine story-from-idea for {fid}." and seen["more"]
    assert [s["routine"] for s in genesis.steps(standing.Things(fp, L), film)][:3] == ["story-from-idea", "script-from-story", "script-to-scenes"]


def test_a_scene_with_shots_needs_no_beats_and_one_with_a_prompt_needs_nothing(made):
    mine = [r for r, i in left(made) if i == "s09"]
    assert mine == ["scenes-to-prompt"]
    L = fp.Ledger(str(made)).load()
    whole, board = (genesis.view(standing.Things(fp, L), L.data["films"][0], to) for to in (None, "storyboard"))
    assert any(x.startswith("the prompt of") for x in whole["left"]) and not any(x.startswith("the prompt of") for x in board["left"])
    prompt(made, "Shot 1")
    assert not [r for r, i in left(made) if i == "s09"]


def test_a_scene_with_shots_and_no_beats_says_so_and_nothing_waits_for_it(world):
    run(world, "shot", "s09", "add", "s09_sh010", "--range", "0", "3", "--action", "He threads the needle.")
    L = fp.Ledger(str(world)).load()
    film, sc = L.data["films"][0], next(s for s in L.data["scenes"] if s["id"] == "s09")
    with_, without = standing.Things(fp, L), standing.Things(fp, L)
    without.no_beats = lambda sc: False
    (need,) = [n for n in with_.needs_of(sc) if n.rung == "beats"]
    assert (need.act, need.key, need.passed) == ("write", "scene:s09", True) and need.words.endswith("has no beats")
    assert with_.next(film) == without.next(film) and with_.steps(film) == without.steps(film) and with_.book() == without.book()
    assert genesis.steps(with_, film) == genesis.steps(without, film) and "beats-from-script" not in [r for r, i in left(world) if i == "s09"]
    assert "beats" not in fp.next_work(L, film)[1].split(":")[0]

    run(world, "art", "s09", "beats", "add", str(touch(world / "beats_in.md", b"# Beats\n\n## Beats\n\n1. He threads the needle.\n")))
    run(world, "shot", "s09", "set", "s09_sh010", "--beats", "1")
    L = fp.Ledger(str(world)).load()
    all_, sc = standing.Things(fp, L), next(s for s in L.data["scenes"] if s["id"] == "s09")
    assert not [n for n in all_.needs_of(sc) if n.rung in ("beats", "plan")] and sc["shots"][0]["beats"] == ["b01"]


def test_a_picture_begun_for_one_shot_does_not_stand_for_the_cast_list(tmp_path):
    assert not genesis.asked({"tags": ["storyboard", "shot-s01-sh010"]})
    assert genesis.asked({"tags": ["character"]}) and not genesis.asked({"path": "refs/a.png", "tags": ["character"]})


def test_a_scene_is_past_its_pictures_when_everyone_in_it_has_one():
    sc = {"id": "s01", "track": "direct", "artifacts": {}, "jobs": [], "shots": [{"id": "s01_01", "cast": ["Ada"], "location": "Hall"}]}
    data = {"bible": {"cast": {"Ada": {"guises": [{"id": "g01", "picture": "r001"}]}}, "locations": {"Hall": {}}},
            "library": [{"id": "r001", "path": "a.png"}, {"id": "r002", "path": "h.png"}]}
    assert not fp.pictured(data, sc) and not fp.pictured(data, {**sc, "shots": [{"id": "s01_01"}]})
    data["bible"]["locations"]["Hall"]["guises"] = [{"id": "g01", "picture": "r002"}]
    assert fp.pictured(data, sc) and fp.rung_met(data, sc, "refs")
