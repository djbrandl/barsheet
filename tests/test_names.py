"""What each thing is called on the page (core/names.py), and the names the director and the model give (fp shot|job|take)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "film_production"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fp  # noqa: E402
from film_production.core import cuts, model, names  # noqa: E402


def world():
    shot = lambda i, a, b, **k: {"id": f"s01_{i}", "range_s": [a, b], **k}
    data = {"films": [{"id": "f01", "title": "The Fitting"}], "library": [
        {"id": "r1", "cast": ["Ann"], "about": "x"}, {"id": "r2", "cast": ["Ann"], "about": "x"}, {"id": "r3", "locations": ["the hall"]}],
        "locks": [{"id": "K1", "kind": "look", "owner": "Ann"}],
        "scenes": [{"id": "s01", "film": "f01", "order": 1, "name": "Door", "lines": [{"id": "l01", "who": "Ann", "text": "Let's begin."}],
                    "audio": [{"id": "a01", "path": "audio/hum_v2.wav"}, {"id": "a02", "path": "x.wav", "made_from": {"line": "l01"}}],
                    "shots": [shot("sh020", 2, 6, action="Slow motion: her gaze travels up to him as the tape closes in her hands."),
                              shot("sh010", 0, 2, action="\"Let's begin,\" she says."), shot("sh030", 6, 8, name="The snap")],
                    "jobs": [{"id": "j1", "shots": ["s01_sh010", "s01_sh020", "s01_sh030"], "takes": [
                        {"n": 1, "target": "h3", "notes": [{"by": "claude", "text": "runner h3"}, {"by": "director", "text": "tape is around her neck"}]},
                        {"n": 2, "target": "happywan"}, {"n": 3, "name": "The one"}]},
                             {"id": "j2", "shots": ["s01_sh020", "s01_sh030"], "takes": []},
                             {"id": "j3", "shots": ["s01_sh030"], "takes": []}, {"id": "j4", "shots": [], "takes": []}]}]}
    cuts.migrate(data)
    return data


def test_everything_has_its_place_and_a_name():
    b = names.book(world())
    said = {k: names.call(b, k) for k in b}
    assert said["scene:s01"] == "Scene 1. Door"
    assert said["shot:s01_sh010"] == "Shot 1. Let's begin"  # by its time, not where it stands in the ledger
    assert said["shot:s01_sh020"] == "Shot 2. Her gaze travels up to him"
    assert said["shot:s01_sh030"] == "Shot 3. The snap" and b["shot:s01_sh030"]["own"] and not b["shot:s01_sh010"]["own"]
    assert [said[f"job:j{n}"] for n in (1, 2, 3, 4)] == ["Take 1. The whole scene", "Take 2. Shots 2 and 3", "Take 3. The snap", "Take 4. No shots yet"]
    assert [said[f"take:j1/{n}"] for n in (1, 2, 3)] == ["Version 1 of Take 1. The whole scene", "Version 2 of Take 1. The whole scene", "Version 3 of Take 1. The one"]
    assert said["line:s01/l01"] == "Line 1. Let's begin"
    assert (said["audio:s01/a01"], said["audio:s01/a02"]) == ("hum_v2", "Voice: Let's begin")
    assert (said["library:r1"], said["library:r2"], said["library:r3"]) == ("Ann's picture 1", "Ann's picture 2", "the hall")
    assert said["lock:K1"] == "Ann look"
    assert names.call(b, "job:gone") == "gone"


def test_a_take_is_called_after_the_shots_in_it_and_a_shots_picture_after_the_shot():
    w = world()
    w["scenes"][0]["jobs"][0]["takes"][1]["made_with"] = {"shots": [{"id": "s01_sh030"}]}  # the run held one shot then
    w["library"].append({"id": "r4", "tags": ["storyboard", names.shot_mark("s01_sh030")], "about": "x"})
    b = names.book(w)
    assert names.call(b, "take:j1/2") == "Version 2 of Take 1. The snap"
    assert names.call(b, "library:r4") == "Picture of The snap"


def test_a_name_goes_past_who_does_it():
    assert names.short("The man, on the carpet, lays his cards") == "The man on the carpet"
    assert names.short("The man, sure of himself.").startswith("The man sure")
    assert names.short("The man, screen left, lays his cards face up") == "The man lays his cards face up"
    assert names.short("The man's hand comes in from screen left, takes the queen") == "The man's hand comes in"


def test_a_name_is_kept_and_leaves_nothing_behind(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    p = str(tmp_path / "w")
    run = lambda *a: fp.main([str(x) for x in a]) in (0, None)
    assert run("init", p, "--title", "W")
    assert run("scene", p, "add", "s01", "--name", "Door", "--purpose", "x")
    assert run("shot", p, "s01", "add", "sh010", "--range", 0, 2, "--action", "She turns the sign.")
    assert run("job", p, "s01", "add", "j1", "--shots", "sh010", "--duration", 2, "--name", "First run")
    L = fp.Ledger(p).load()
    before = model.World(fp, L).job("j1").to_brief().marks()
    sid = L.data["scenes"][0]["shots"][0]["id"]
    assert run("shot", p, "s01", "set", sid, "--name", "The sign") and run("job", p, "s01", "set", "j1", "--name", "The sign, once")
    L = fp.Ledger(p).load()
    b, job = names.book(L.data), model.World(fp, L).job("j1")
    assert (names.call(b, f"shot:{sid}"), names.call(b, "job:j1")) == ("Shot 1. The sign", "Take 1. The sign, once")
    assert job.to_brief().marks() == before and "The sign, once" in job.to_brief().text()  # said, and nothing is out of date for it
    assert job.by("name") == model.HAND
    assert run("job", p, "s01", "set", "j1", "--name", "")
    assert names.call(names.book(fp.Ledger(p).load().data), "job:j1") == "Take 1. The sign"


def test_shots_come_go_grow_and_change_places_and_the_rest_moves_along(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    p = str(tmp_path / "w")
    run = lambda *a: fp.main([str(x) for x in a]) in (0, None)
    assert run("init", p, "--title", "W") and run("scene", p, "add", "s01", "--name", "Door", "--purpose", "x")
    for i, r in (("a", (0, 2)), ("b", (2, 6)), ("c", (6, 8))):
        assert run("shot", p, "s01", "add", i, "--range", *r)
    assert run("job", p, "s01", "add", "j1", "--shots", "a,b,c", "--duration", 8) and run("line", p, "s01", "add", "--who", "narrator", "--text", "Hello.", "--at", 6.5)

    def scene():
        sc = fp.Ledger(p).load().data["scenes"][0]
        return {x["id"].split("_")[-1]: x["range_s"] for x in names.in_order(sc)}, sc["lines"][0]["at_s"], sc["jobs"][0]["shots"]
    ids = {x["id"].split("_")[-1]: x["id"] for x in fp.Ledger(p).load().data["scenes"][0]["shots"]}
    assert run("shot", p, "s01", "set", ids["b"], "--length", 3)
    assert scene()[:2] == ({"a": [0, 2], "b": [2, 5], "c": [5, 7]}, 5.5)
    assert run("shot", p, "s01", "add", "d", "--after", ids["a"])
    assert scene()[:2] == ({"a": [0, 2], "d": [2, 4], "b": [4, 7], "c": [7, 9]}, 7.5)
    assert run("shot", p, "s01", "set", ids["c"], "--step", "earlier")
    assert list(scene()[0].items()) == [("a", [0, 2]), ("d", [2, 4]), ("c", [4, 6]), ("b", [6, 9])] and scene()[1] == 4.5
    assert not run("shot", p, "s01", "set", ids["a"], "--step", "earlier")
    assert run("shot", p, "s01", "remove", ids["a"])
    assert scene()[0] == {"d": [0, 2], "c": [2, 4], "b": [4, 7]} and ids["a"] not in scene()[2]


def test_a_picture_takes_the_name_the_director_gives_it(tmp_path):
    p = str(tmp_path / "w")
    for args in (["init", p, "--title", "W"], ["ref", p, "want", "--kind", "image", "--about", "a mill"], ["ref", p, "want", "--kind", "image", "--about", "a mill"]):
        assert fp.main(args) in (0, None)
    said = lambda: {k: (x["name"], x["own"]) for k, x in names.book(fp.Ledger(p).load().data).items() if k.startswith("library:")}  # noqa: E731
    assert said() == {"library:r001": ("A mill 1", False), "library:r002": ("A mill 2", False)}
    assert fp.main(["ref", p, "set", "r001", "--name", "The mill at dusk"]) in (0, None)
    assert said() == {"library:r001": ("The mill at dusk", True), "library:r002": ("A mill", False)}
    assert fp.main(["ref", p, "set", "r001", "--name", ""]) in (0, None) and not said()["library:r001"][1]
