"""A parked scene (fp scene park): kept with its shots, its takes and its pieces of the cut, and no part of the film: not its numbers, its
length, its cut, its song, its check or its next step. What it cost stays the film's, and it comes back as it was."""
from __future__ import annotations

import pytest

from test_cuts import full, last, load, run, says  # noqa: E402,F401
from test_film_desk import pdesk, server  # noqa: E402,F401
from test_forks import p  # noqa: E402,F401
from test_targets import fp, save  # noqa: E402

from film_production import cut_reel, film_read
from film_production.core import names, standing


@pytest.fixture
def two(full):
    """Scene s01 of `full`, with a take in the cut, and the scene after it."""
    return full, "s02"


def test_a_parked_scene_leaves_the_film_and_comes_back_as_it_was(two, capsys):
    p, sid = two
    whole = load(p)
    assert "scene s01 parked" in says(p, capsys, "scene", "park", "s01")
    L = fp.Ledger(str(p)).load()
    film = L.data["films"][0]
    assert [sc["id"] for sc in fp.film_scenes(L.data, film)] == [sid]
    assert [sc["id"] for sc in fp.film_scenes(L.data, film, parked=True)] == ["s01", sid]
    book = names.book(L.data)
    assert book["scene:s01"]["n"] is None and book[f"scene:{sid}"]["n"] == 1  # the others count on without it
    things = standing.Things(fp, L)
    s01 = fp.find_scene(L.data, "s01")
    assert things.scene(s01) == "parked" and things.needs_of(s01) == [] and not [n for n in things.needs(film) if n.scene == "s01"]
    assert {row["scene"] for row in film_read.sources(L, film)[0] if row.get("scene")} <= {sid}
    assert list(cut_reel.layout(L, film)["scene_s"]) == [sid]
    assert L.data["films"][0]["cuts"] == whole["films"][0]["cuts"]  # its pieces of the cut stay where they are
    assert "already" in says(p, capsys, "scene", "park", "s01")
    assert "[parked" in says(p, capsys, "status")
    run(p, "scene", "unpark", "s01")
    now = load(p)
    assert (now["scenes"], now["films"]) == (whole["scenes"], whole["films"])
    run(p, "revert", last(p))
    assert fp.find_scene(load(p), "s01")["parked"] is True


def test_what_a_parked_scene_cost_stays_the_films_and_it_goes_and_is_copied_with_it(two):
    p, sid = two
    led = load(p)
    fp.find_scene(led, "s01")["jobs"][0]["takes"][0]["usd"] = 2
    save(p, led)
    facts = lambda: fp.film_facts(fp.Ledger(str(p)).load(), "f01")  # noqa: E731
    was = facts()
    run(p, "scene", "park", "s01")
    got = facts()
    assert got["spend"] == was["spend"] and got["spend"]["total"] >= 2
    assert (got["scenes"], got["parked"]) == ([sid], ["s01"]) and got["planned_s"] < was["planned_s"]
    run(p, "film", "fork", "f01", "--title", "Another")
    assert [bool(sc.get("parked")) for sc in load(p)["scenes"] if sc["film"] == "f02"] == [True, False]
    run(p, "film", "remove", "f01")
    assert {sc["film"] for sc in load(p)["scenes"]} == {"f02"}


def test_the_desk_shows_a_parked_scene_apart_and_its_page_still_opens(two, pdesk):  # noqa: F811
    base, get = "/api/projects/beta", lambda path: pdesk.get(base + path)[1]
    before = get("/timeline?film=f01")
    sid = before["scene"]["id"]
    done = pdesk.post(base + "/set", {"op": "scene.park", "sid": sid, "on": True})
    assert done[0] == 200, done
    project, board = get("?film=f01"), get("/storyboard?film=f01")
    assert [(s["id"], s["parked"]) for s in project["scenes"]][-1] == (sid, True) and board["scenes"][-1]["parked"] is True
    assert sid not in project["films"][0]["scenes"] and project["films"][0]["parked"] == [sid] and project["names"][f"scene:{sid}"]["n"] is None
    there = get(f"/timeline?scene={sid}&film=f01")
    assert there["parked"] is True and sid not in [s["id"] for s in there["scenes"]] and there["scene"]["id"] == sid
    assert get("/rehearsal?film=f01")["scenes"] == [s for s in get("/rehearsal?film=f01")["scenes"] if s["id"] != sid]
    status, back, *_ = pdesk.post(base + "/set", {"op": "scene.park", "sid": sid, "on": False})
    its = {x["id"] for sc in load(pdesk.projects / "beta")["scenes"] if sc["id"] == sid for x in (sc, *sc["shots"], *sc["jobs"])}
    assert status == 200 and not [x for x in back["caused"] if x["item"].partition(":")[2].split("/")[0] in its]  # old news is not this save's doing
    assert get("/timeline?film=f01")["scene"]["id"] == sid


def test_a_film_whose_scenes_are_all_parked_says_so_and_is_not_empty(two, pdesk):  # noqa: F811
    p, _ = two
    for sc in load(p)["scenes"]:
        run(p, "scene", "park", sc["id"])
    L = fp.Ledger(str(p)).load()
    assert "Every scene of the film is parked" in [n.words for n in standing.Things(fp, L).needs(L.data["films"][0])]
    assert not [x for x in fp.affected(L) if x["item"].partition(":")[2].split("/")[0] in {i for sc in L.data["scenes"] for i in fp.held_in(sc)}]
    base = "/api/projects/beta"
    for sc in load(pdesk.projects / "beta")["scenes"]:
        assert pdesk.post(base + "/set", {"op": "scene.park", "sid": sc["id"], "on": True})[0] == 200
    assert pdesk.get(base + "/timeline?film=f01")[1] == {"scene": None, "parked": True}
    assert pdesk.get(base + "/rehearsal?film=f01")[0] == 200
    assert next(w for w in pdesk.get("/api/projects")[1]["projects"] if w["name"] == "beta")["scenes"] == 0
