"""A quick picture for every shot of a film that has none (rough_stills.py, wanted_run.py --rough, the desk's still run of "rough"): on a stand-in
ComfyUI. No GPU, port 8000 is never touched, nothing is sent anywhere."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))
from film_production import arrivals, fp  # noqa: E402
from standin_comfy import StillComfy, workspace  # noqa: E402
from test_film_desk import beta, desk  # noqa: E402, F401  (fixtures)
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done, until  # noqa: E402
from test_find import NODE  # noqa: E402
from test_making import entry, fp_run, ledger, png, server  # noqa: E402
from test_pictures_page import page  # noqa: E402, F401  (a fixture)
from test_stills import facts  # noqa: E402
from test_storyboard_page import SET, answers  # noqa: E402

rough = fp.rough_stills


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Film f01, scene s01: sh010 is written, sh020 has the director's own picture, sh030 is written, sh040 says nothing."""
    p = tmp_path / "projects" / "alpha"
    for k in ("FILM_DESK_PANEL", "COMFY_URL", "FILM_REVIEW_TOOL", "CLAUDECODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(workspace(tmp_path / "comfy")))
    assert fp.main(["init", str(p), "--title", "Alpha", "--stills", "krea2"]) in (0, None)
    for argv in (("cast", "add", "Ada", "--about", "A woman of forty"), ("location", "add", "Hall", "--about", "A long hall."),
                 ("scene", "add", "s01", "--name", "The hall", "--purpose", "arrival"),
                 ("shot", "s01", "add", "sh010", "--range", "0", "2", "--size", "mws", "--lens", "35", "--height", "eye", "--cast", "Ada", "--action", "Ada opens the door."),
                 ("shot", "s01", "add", "sh020", "--range", "2", "4", "--action", "The bell rings."),
                 ("shot", "s01", "add", "sh030", "--range", "4", "6", "--action", "Dust falls", "--staging", "By the stair"),
                 ("shot", "s01", "add", "sh040", "--range", "6", "8", "--size", "cu"),
                 ("scene", "set", "s01", "--location", "Hall")):
        assert fp_run(p, *argv) == 0, argv
    assert fp_run(p, "art", "sh020", "board", "add", str(png(p / "mine.png"))) == 0
    comfy = StillComfy()

    def run(*extra, **more):
        r = subprocess.run([sys.executable, str(TOOLS / "wanted_run.py"), str(p), "--rough", "--film=f01", f"--comfy={comfy.url}", *extra], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=100, env={**os.environ, **more})
        assert "Traceback" not in r.stdout, r.stdout
        return r.returncode, r.stdout
    yield SimpleNamespace(p=p, comfy=comfy, run=run, desk=lambda: runs.RunManager(p.parent, [sys.executable, str(FAKE)], TOOLS, comfy=comfy.url))
    comfy.close()


def shots(p) -> dict:
    return {sh["id"]: sh for sc in ledger(p)["scenes"] for sh in sc["shots"]}


def board(p, sid: str) -> str | None:
    return (fp.current(fp.slot("shot", shots(p)[sid], "board")) or {}).get("path")


def of(p, sid: str) -> list[dict]:
    return [x for x in ledger(p)["library"] if fp.names_.shot_mark(sid) in x["tags"]]


def silent(p, *sids):
    """These shots say nothing any more."""
    def off(data):
        for sh in data["scenes"][0]["shots"]:
            if sh["id"] in sids:
                sh.update(action=None, staging=None, location=None, cast=[])
        data["bible"]["locations"]["Hall"]["about"] = ""
    changed(p, off)


def changed(p, how):
    with fp.ledger_lock(p):
        L = fp.Ledger(str(p)).load()
        how(L.data)
        L.save("changed")


def test_the_prompt_is_the_shots_own_words_then_who_and_where(env):
    data = ledger(env.p)
    sc = data["scenes"][0]
    first = lambda i: rough.first_words(data, sc, sc["shots"][i])  # noqa: E731
    assert first(0) == "Medium wide, 35 mm, camera eye. Ada opens the door.\nAda: A woman of forty.\nHall: A long hall."
    assert first(2) == "Dust falls. By the stair.\nHall: A long hall."


def test_the_list_has_the_shots_without_a_picture_and_says_why_one_is_left_out(env):
    silent(env.p, "sh040")
    before = (env.p / fp.LEDGER).read_bytes()
    code, out = env.run()
    f = facts(out)
    assert code == 0 and [x["item"] for x in f["make"]] == ["shot:sh010", "shot:sh030"]
    assert {x["size"] for x in f["make"]} == {fp.looks.sized(fp.looks.facts(fp.looks.halved(fp.looks.GUIDE)), False)}
    assert [(x["item"], x["why"]) for x in f["left"]] == [("shot:sh040", "nothing is written about it yet")]
    assert rough.count(fp, ledger(env.p), "f01") == {"shots": 3, "make": 2}
    assert (env.p / fp.LEDGER).read_bytes() == before and env.comfy.graphs == []


def test_each_picture_is_tagged_half_size_and_its_shots_own_with_no_page_open(env):
    silent(env.p, "sh040")
    mine = board(env.p, "sh020")
    code, out = env.run("--go")
    assert code == 0 and out.splitlines()[-1] == "end of list: all 2 pictures are made", out
    for sid in ("sh010", "sh030"):
        (e,) = of(env.p, sid)
        assert {"storyboard", "rough"} <= set(e["tags"]) and "fills" not in e and "over" not in e
        assert board(env.p, sid) == fp.shelf.path(e)
        recipe = fp.shelf.in_use(e)["made_with"]["recipe"]
        assert (recipe["size"]["width"], recipe["size"]["height"]) == (672, 384) and recipe["sampler"]["steps"] == fp.looks.GUIDE["sampler"]["steps"]
    assert board(env.p, "sh020") == mine and not of(env.p, "sh020")
    code, out = env.run("--go")
    assert code == 3 and "Every shot of the film has a picture" in out and len(env.comfy.graphs) == 2


def test_only_a_rough_still_of_a_shot_is_made_smaller():
    size = lambda *tags: fp.looks.resolve({"scenes": [], "films": []}, {"tags": list(tags)})["recipe"]["size"]["width"]  # noqa: E731
    assert (size("rough", "shot-sh010"), size("rough"), size("shot-sh010")) == (672, 1344, 1344)
    assert fp.looks.halved({"size": {"width": 416, "height": 1000}})["size"] == {"width": 256, "height": 512}


def test_one_that_fails_is_named_and_the_rest_go_on(env):
    ok, left = StillComfy.picture, []

    def once(self, n):
        return b"not a picture" if n == 1 else ok(self, n)
    env.comfy.picture = lambda n: once(env.comfy, n)
    code, out = env.run("--go")
    left = [json.loads(x[6:]) for x in out.splitlines() if x.startswith("left: {")]
    assert code == 0 and [x["item"] for x in left] == ["shot:sh010"] and "Shot 1" in left[0]["label"], out
    assert board(env.p, "sh010") is None and board(env.p, "sh030") and board(env.p, "sh040")
    env.comfy.picture = lambda n: ok(env.comfy, n)
    assert env.run("--go")[0] == 0 and board(env.p, "sh010") and len(of(env.p, "sh010")) == 1  # the same entry, once more


def test_a_picture_added_meanwhile_stays(env):
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010") == 0
    (e,) = of(env.p, "sh010")
    assert e["prompt"].startswith("Medium wide, 35 mm") and fp.looks.is_rough(e)
    assert fp_run(env.p, "art", "sh010", "board", "add", str(png(env.p / "own.png"))) == 0
    mine = board(env.p, "sh010")
    assert fp_run(env.p, "ref", "fill", e["id"], str(png(env.p / "refs" / "late.png"))) == 0
    assert board(env.p, "sh010") == mine and "got another picture meanwhile" in ledger(env.p)["log"][-1]["event"]
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010", "--prompt", "A door") == 0  # asked for over that one, by its own press
    new = of(env.p, "sh010")[-1]
    assert new["id"] != e["id"] and new["prompt"] == "A door"
    assert fp_run(env.p, "ref", "fill", new["id"], str(png(env.p / "refs" / "new.png"))) == 0
    assert board(env.p, "sh010") == "refs/new.png"


def test_a_begun_prompt_is_kept_until_the_shot_changes(env):
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010", "--prompt", "My own words") == 0
    view = lambda: rough.view(fp, fp.Ledger(str(env.p)).load(), "sh010")  # noqa: E731
    assert view() == {"prompt": "My own words", "rough": True}
    assert fp_run(env.p, "shot", "s01", "set", "sh010", "--action", "Ada shuts the door.") == 0
    assert "Ada shuts the door." in view()["prompt"]


def test_a_paid_picture_model_makes_a_whole_picture_from_the_single_press(env):
    paid = next(r for r in fp.stills.STILLS if fp.stills.sent(r))
    changed(env.p, lambda data: data["route"].update(stills=paid))
    assert rough.view(fp, fp.Ledger(str(env.p)).load(), "sh010")["rough"] is False and fp_run(env.p, "shot", "s01", "picture-want", "sh010") == 0
    (e,) = of(env.p, "sh010")
    assert e["route"] == paid and "rough" not in e["tags"]
    assert [x["item"] for x in facts(env.run()[1])["make"]] == ["shot:sh010", "shot:sh030", "shot:sh040"]  # the film's press stays on this PC


def test_a_rough_still_is_never_a_reference_by_itself(env):
    assert env.run("--go")[0] == 0
    (e,) = of(env.p, "sh010")
    assert e["cast"] == ["Ada"] and e["locations"] == ["Hall"]
    assert fp_run(env.p, "job", "s01", "add", "j1", "--target", "seedance", "--shots", "sh010,sh020,sh030", "--duration", "6") == 0
    L = fp.Ledger(str(env.p)).load()
    sc = L.data["scenes"][0]
    roughs = {x["id"] for x in L.data["library"] if fp.looks.is_rough(x)}
    assert len(roughs) == 3 and not roughs & {r["ref"] for r in sc["jobs"][0].get("refs") or []}
    assert not (L.data["bible"]["cast"]["Ada"].get("sheet") or fp.guises.file(L.data, L.data["bible"]["cast"]["Ada"])) and fp.pictures.faces(L.data, "Ada") == []
    assert e["id"] not in [x["id"] for x in fp.pictures.of(fp, L, "cast", "Ada")[0]]
    assert fp.hand_references(L, {"route": "nano-banana-3", "cast": ["Ada"], "locations": ["Hall"]}) == []
    assert fp_run(env.p, "job", "s01", "ref", "j1", "add", e["id"], "--role", "look") == 0  # the director's own hand may


def test_a_rough_still_arrives_once_for_the_review_on_arrival(env):
    assert fp_run(env.p, "film", "set", "f01", "--review-arrivals", "on") == 0
    assert env.run("--go")[0] == 0
    data = ledger(env.p)
    paths = [a["path"] for a in arrivals.arrived(data, data["films"][0], env.p)]
    assert len(paths) == 3 and len(set(paths)) == 3


def test_a_turn_of_an_assistant_never_starts_it(env):
    from film_production.desk import fp_mcp
    code, out = env.run("--go", FILM_DESK_PANEL="claude")
    assert code == 3 and env.comfy.graphs == [] and ledger(env.p)["library"] == []
    assert "Nothing here starts a render" in fp_mcp.__doc__


def test_the_desk_shows_the_list_and_its_time_first_then_makes_them_all(env):
    m = env.desk()
    q = m.still_prepare("alpha", "rough", None, None, None, "f01")
    assert (q["entry"], q["n"], q["one_press"], len(q["list"])) == ("rough", 3, False, 3) and q["time"]
    refused(409, m.still_prepare, "alpha", "rough")  # it is a film's
    q = m.still_prepare("alpha", "rough", None, None, None, "f01")
    m.still_start("alpha", q["quote"], "rough")
    done = tool_done(m, "alpha", "still")
    assert done["state"] == "done" and done["outcome"] == "All 3 pictures are made." and board(env.p, "sh010"), done
    assert done["key"] == "library:rough"


@NODE
def test_the_press_says_how_many_and_is_off_or_gone_when_there_is_nothing(page):  # noqa: F811
    got = page("""
      const { roughStillsPress } = await import('./js/roughstills.js');
      const of = (bare) => { const p = roughStillsPress({ data: { films: [{ id: 'f01', bare }] } }, 'f01'); return p && [p.label.words, p.disabled, p.title]; };
      out({ none: of({ shots: 0, make: 0 }), some: of({ shots: 3, make: 2 }), silent: of({ shots: 1, make: 0 }), early: roughStillsPress({}, 'f01') });
    """, {})
    assert got["none"] is None and got["early"] is None
    assert got["some"][:2] == ["Generate Rough Stills", False] and "the 2 shots" in got["some"][2]
    assert got["silent"] == ["Generate Rough Stills", True, "Nothing is written yet about the shots that have no picture."]


@NODE
def test_the_storyboard_says_rough_still_and_has_the_press_under_more(desk, beta, page):  # noqa: F811
    data = answers(desk)
    mine = next(s for sc in data["board"]["scenes"] for s in sc["shots"] if s["id"] == "s01_sh010")
    show = SET + """
      await view.mount(el, at('s01', 's01_sh010'));
      await settle();
      out({ right: cols()[1] });
    """
    mine["pictures"].update(board={"v": "v1", "file": {"url": "/f/own.png", "name": "own.png", "kind": "image", "exists": True}, "versions": []}, rough=True)
    right = page(show, data)["right"]
    assert "Rough still" in right and "Its own picture" not in right and "Generate Rough Still" in right
    mine["pictures"]["rough"] = False
    assert "Its own picture" in page(show, data)["right"]


def test_the_server_tells_what_the_page_needs(desk, beta):  # noqa: F811
    film = next(f for f in desk.get("/api/projects/beta")[1]["films"] if f["id"] == "f01")
    assert set(film["bare"]) == {"shots", "make"} and film["bare"]["shots"] >= 1
    status, said, _ = desk.get("/api/projects/beta/shot-picture?id=s01_sh010")
    assert status == 200 and said["prompt"].startswith("Wide, 35 mm") and desk.get("/api/projects/beta/shot-picture?id=nope")[0] == 404
    assert fp_run(beta, "shot", "s01", "picture-want", "s01_sh010") == 0
    (e,) = of(beta, "s01_sh010")
    assert fp_run(beta, "ref", "fill", e["id"], str(png(beta / "refs" / "quick.png"))) == 0
    shot = next(s for sc in desk.get("/api/projects/beta/storyboard")[1]["scenes"] for s in sc["shots"] if s["id"] == "s01_sh010")
    assert shot["pictures"]["rough"] is fp.looks.is_rough(e) and shot["pictures"]["board"]["file"]["name"] == "quick.png"
    t = desk.get("/api/projects/beta/timeline")[1]  # the Cut's thumbnail is the shot's own picture, before the scene's still
    assert [s["thumb"]["name"] for s in t["shots"]][:2] == ["quick.png", "s01_sh020_eyes.png"]


def test_the_desk_stops_it_and_what_is_made_stays(env):
    env.comfy.seconds = 1.5
    m = env.desk()
    m.still_start("alpha", m.still_prepare("alpha", "rough", None, None, None, "f01")["quote"], "rough")
    until(lambda: len(env.comfy.graphs) == 2)
    m.still_stop("alpha", "rough")
    done = tool_done(m, "alpha", "still")
    assert done["state"] == "stopped" and board(env.p, "sh010") and board(env.p, "sh040") is None and len(done["left"]) == 2, done


def test_comfyui_in_use_makes_none_in_the_words_of_every_list(env):
    env.comfy.running = [[0, "someone"]]
    code, out = env.run("--go")
    assert code == 4 and "ComfyUI's queue is not empty" in out and env.comfy.graphs == [] and ledger(env.p)["library"] == []
