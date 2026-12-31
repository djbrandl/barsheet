"""What the desk's answers say by number and name: what waits, what the jump box finds, a take's own record, and the change a
sound's Undo puts back."""
from __future__ import annotations

from test_film_desk import beta, desk, server, one_waits  # noqa: F401  (desk and beta are fixtures)
import app_film  # noqa: E402


def test_what_waits_carries_its_name_its_place_and_no_reason_of_a_take(desk):  # noqa: F811
    one_waits(desk)
    (w,) = [x for x in desk.get("/api/waiting")[1]["worlds"] if x["name"] == "alpha"]
    (take,) = w["items"]
    assert take["title"].startswith("Version 1") and take["place"] == "Scene 1. One" and take["said"] == ""
    assert "j_a" not in take["title"]


def test_the_jump_box_gets_the_names_of_each_world(desk):  # noqa: F811
    (w,) = [x for x in desk.get("/api/find")[1]["worlds"] if x["name"] == "alpha"]
    assert w["names"] == desk.get("/api/projects/alpha")[1]["names"]
    assert w["names"]["job:j_a"]["n"] == 1 and w["names"]["scene:s01"]["name"] == "One"


def test_a_sound_that_is_added_or_changed_says_which_change_undo_puts_back(desk, beta):  # noqa: F811
    def newest():
        return desk.get("/api/projects/beta/activity?item=project")[1]["changes"][0]["n"]

    status, out, _ = desk.post("/api/projects/beta/audio", {"scene": "s01", "file": "audio/waltz.mp3", "kind": "song"})
    assert status == 200 and out["n"] == newest()
    sound = desk.get("/api/projects/beta/timeline?scene=s01")[1]["audio"][-1]["id"]
    status, out, _ = desk.post("/api/projects/beta/audio/set", {"scene": "s01", "id": sound, "gain": -6})
    assert status == 200 and out["n"] == newest()
    assert desk.post("/api/projects/beta/set", {"op": "change.revert", "n": out["n"], "seen": out["n"]})[0] == 200
    assert next(a for a in desk.get("/api/projects/beta/timeline?scene=s01")[1]["audio"] if a["id"] == sound)["gain_db"] == 0


def test_a_take_says_what_it_was_made_with_or_nothing():
    assert app_film.made_with_view({"n": 1}) is None
    t = {"n": 2, "target": "h3", "grade": "draft", "made_with": {"prompt": {"v": "v3", "sha1": "a"}, "duration_s": 12,
         "refs": [{"id": "r001", "role": "character", "sha1": "b", "path": "x.png"}], "shots": [{"id": "s01_sh010"}]}}
    assert app_film.made_with_view(t) == {"then": False, "prompt": "v3", "duration_s": 12, "target": "h3", "grade": "draft", "by_hand": False, "own": False,
                                        "refs": [{"id": "r001", "role": "character", "sha1": "b"}], "shots": ["s01_sh010"]}
