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
from film_production import arrivals, fp, still_run, wanted_run  # noqa: E402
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


def version(p, sid: str) -> dict:
    return fp.current(fp.slot("shot", shots(p)[sid], "board")) or {}


def board(p, sid: str) -> str | None:
    return version(p, sid).get("path")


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
    assert [(x["item"], x["why"]) for x in f["left"]] == [("shot:sh040", "nothing is written about it yet")] and [x["typed"] for x in f["make"]] == [False, False]
    assert rough.count(fp, fp.Ledger(str(env.p)).load(), "f01") == {"shots": 3, "make": 2}
    assert (env.p / fp.LEDGER).read_bytes() == before and env.comfy.graphs == []


def test_each_picture_is_tagged_half_size_and_its_shots_own_with_no_page_open(env):
    silent(env.p, "sh040")
    mine = board(env.p, "sh020")
    code, out = env.run("--go")
    assert code == 0 and out.splitlines()[-1] == "end of list: all 2 pictures are made", out
    for sid in ("sh010", "sh030"):
        (e,) = of(env.p, sid)
        assert {"storyboard", "rough"} <= set(e["tags"]) and "fills" not in e and "words" not in e
        assert board(env.p, sid) == fp.shelf.path(e) and version(env.p, sid)["rough"] is True
        recipe = fp.shelf.in_use(e)["made_with"]["recipe"]
        assert (recipe["size"]["width"], recipe["size"]["height"]) == (672, 384) and recipe["sampler"]["steps"] == fp.looks.GUIDE["sampler"]["steps"]
    assert board(env.p, "sh020") == mine and not of(env.p, "sh020")
    code, out = env.run("--go")
    assert code == 3 and "Every shot of the film has a picture" in out and len(env.comfy.graphs) == 2


def test_half_the_size_keeps_the_shape_of_the_look():
    half = lambda w, h: tuple(fp.looks.halved({"size": {"width": w, "height": h}})["size"].values())  # noqa: E731
    assert half(1344, 768) == (672, 384)
    assert (half(1920, 800), half(832, 480), half(1024, 416)) == ((928, 384), (448, 256), (640, 256))
    assert half(416, 1000) == (256, 608) and half(256, 256) == (256, 256) and half(4096, 256) == (4032, 256)
    of = lambda **x: fp.looks.resolve({"scenes": [], "films": []}, x)["recipe"]["size"]["width"]  # noqa: E731
    paid = next(r for r in fp.stills.STILLS if fp.stills.sent(r))
    assert (of(fills="shot:sh010"), of(fills="shot:sh010", route=paid), of(tags=["rough", "shot-sh010"])) == (672, 1344, 1344)


def test_one_that_fails_is_named_leaves_nothing_wanted_and_the_rest_go_on(env):
    ok = StillComfy.picture
    env.comfy.picture = lambda n: b"not a picture" if n == 1 else ok(env.comfy, n)
    code, out = env.run("--go")
    left = [json.loads(x[6:]) for x in out.splitlines() if x.startswith("left: {")]
    assert code == 0 and [x["item"] for x in left] == ["shot:sh010"] and "Shot 1" in left[0]["label"], out
    assert board(env.p, "sh010") is None and board(env.p, "sh030") and board(env.p, "sh040")
    assert of(env.p, "sh010") == [] and [x for x in ledger(env.p)["library"] if fp.shelf.to_make(x)] == []  # so no other press picks it up
    env.comfy.picture = lambda n: ok(env.comfy, n)
    assert env.run("--go")[0] == 0 and board(env.p, "sh010") and len(of(env.p, "sh010")) == 1


def test_a_failed_one_whose_prompt_was_written_for_it_stays_wanted(env):
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010", "--prompt", "My own words") == 0
    env.comfy.picture = lambda n: b"not a picture"
    env.run("--go")
    (e,) = [x for x in ledger(env.p)["library"] if fp.shelf.to_make(x)]
    assert e["prompt"] == "My own words" and e["fills"] == "shot:sh010"


def all_run(env, *extra):
    r = subprocess.run([sys.executable, str(TOOLS / "wanted_run.py"), str(env.p), "--film=f01", f"--comfy={env.comfy.url}", "--go", *extra], text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=100)
    return r.returncode, r.stdout


@pytest.mark.parametrize("press", ["single", "all"])
def test_a_real_picture_of_a_shot_is_never_replaced(env, press):
    mine = board(env.p, "sh020")
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh020") == 0  # asked for while the real one was there: that is no consent
    (e,) = of(env.p, "sh020")
    if press == "all":
        code, out = all_run(env)
        assert out.splitlines()[-1].endswith("in the library only"), out
    else:
        r = subprocess.run([sys.executable, str(TOOLS / "still_run.py"), str(env.p), e["id"], "--go", f"--comfy={env.comfy.url}"], text=True, encoding="utf-8",
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=100)
        code, out = r.returncode, r.stdout
        assert "in the library only" in next(x for x in out.splitlines() if x.startswith("end: ")), out
    assert code == 0 and board(env.p, "sh020") == mine and fp.shelf.path(of(env.p, "sh020")[0])


def press(env, m, sid, confirm=None):
    """The shot's own press as the page makes it: its wanted picture, then the run with the shot in its start."""
    assert fp_run(env.p, "shot", "s01", "picture-want", sid) == 0
    e = rough.begun(ledger(env.p), sid)["id"]
    return e, m.still_start("alpha", m.still_prepare("alpha", e)["quote"], e, sid)


def test_the_shots_own_press_replaces_a_real_picture_and_undo_brings_it_back(env):
    m, mine = env.desk(), board(env.p, "sh020")
    e, _ = press(env, m, "sh020")
    done = tool_done(m, "alpha", "still")
    assert done["state"] == "done" and board(env.p, "sh020") == fp.shelf.path(fp.find_ref(ledger(env.p), e)) != mine, done
    assert mine in [v["path"] for v in fp.slot("shot", shots(env.p)["sh020"], "board")["versions"]]
    assert fp_run(env.p, "revert", str(next(x["n"] for x in reversed(ledger(env.p)["log"]) if "n" in x))) == 0
    assert board(env.p, "sh020") == mine


def test_a_press_that_was_stopped_leaves_no_consent(env):
    env.comfy.seconds = 3
    m, mine = env.desk(), board(env.p, "sh020")
    e, _ = press(env, m, "sh020")
    assert "sh020" in json.dumps(fp.find_ref(ledger(env.p), e)) and "onto" not in (env.p / fp.LEDGER).read_text(encoding="utf-8")
    until(lambda: env.comfy.graphs)
    m.still_stop("alpha", e)
    assert tool_done(m, "alpha", "still")["state"] == "stopped" and board(env.p, "sh020") == mine
    env.comfy.seconds = 0
    m.still_start("alpha", m.still_prepare("alpha", "all", None, None, None, "f01")["quote"], "all")
    done = tool_done(m, "alpha", "still")
    assert done["state"] == "done" and "in the library only" in done["outcome"] and board(env.p, "sh020") == mine, done


def test_the_consent_is_for_one_picture_of_one_shot(env):
    m, mine = env.desk(), board(env.p, "sh020")
    q = m.still_prepare("alpha", "rough", None, None, None, "f01")
    refused(400, m.still_start, "alpha", q["quote"], "rough", "sh020")
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh020") == 0
    e = rough.begun(ledger(env.p), "sh020")["id"]
    refused(400, m.still_start, "alpha", m.still_prepare("alpha", e)["quote"], e, "--go")
    m.still_start("alpha", m.still_prepare("alpha", e)["quote"], e, "sh010")  # another shot than the one it is wanted for
    assert tool_done(m, "alpha", "still")["state"] == "done" and board(env.p, "sh020") == mine and board(env.p, "sh010") is None


def test_no_turn_of_an_assistant_can_give_the_consent(env, monkeypatch, capsys):
    from film_production.desk import fp_mcp
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh020") == 0
    e, mine = rough.begun(ledger(env.p), "sh020")["id"], board(env.p, "sh020")
    assert "onto" not in Path(fp_mcp.__file__).read_text(encoding="utf-8")
    monkeypatch.setenv("FILM_DESK_PANEL", "claude")
    f = png(env.p / "refs" / "turn.png")
    for argv in (("ref", "fill", e, str(f), "--onto", "sh020"), ("shot", "s01", "picture-want", "sh020", "--onto", "sh020"), ("ref", "set", e, "--onto", "sh020")):
        try:
            assert fp_run(env.p, *argv) != 0, argv
        except SystemExit as e:
            assert e.code
    refused(403, press, env, env.desk(), "sh020")
    for tool in ("still_run.py", "picture_send.py"):
        r = subprocess.run([sys.executable, str(TOOLS / tool), str(env.p), e, "--go", "--onto=sh020"], text=True, capture_output=True, encoding="utf-8", timeout=100)
        assert r.returncode == 3 and "conversation" in r.stdout
    assert "in the library only" in fp.record_still(env.p, e, f, {"by": "x"}, onto="sh020") and board(env.p, "sh020") == mine
    assert env.comfy.graphs == []


@NODE
def test_the_page_says_it_replaces_and_gives_the_consent_with_that_one_start(page):  # noqa: F811
    got = page("""
      const { api } = await import('./js/api.js');
      const { makePicture } = await import('./js/newshot.js');
      for (const id of ['overlays', 'toasts']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
      const sent = [];
      api.model = async () => ({});
      api.shotPicture = async () => ({ prompt: 'A door', rough: true, replaces: DATA.replaces });
      api.set = async (p, body) => { sent.push(['set', body]); return { names: {}, change: { item: 'library:r007' } }; };
      api.run = async () => ({ busy: false });
      api.stillPrepare = async (p, body) => { sent.push(['prepare', body]); return { quote: 'q', entry: 'r007', one_press: true, problems: [], settings: {}, look: {}, references: [] }; };
      api.stillStart = async (p, body) => { sent.push(['start', body]); out({ sent, said }); };
      await makePicture({ project: 'alpha', film: 'f01', data: {}, refreshAll: async () => {}, refreshProject: async () => {} }, { id: 's01' }, { id: 'sh020' });
      const said = text(document.body);
      find(document.body, 'Generate Rough Still').click();
      setTimeout(() => out({ sent, said, late: true }), 3000);
    """, {"replaces": True})
    assert "It replaces the shot's picture" in got["said"]
    assert got["sent"][-1] == ["start", {"quote": "q", "confirm": "r007", "shot": "sh020"}], got
    assert not any("sh020" in json.dumps(body) for what, body in got["sent"] if what == "prepare") and "shot" not in got["sent"][0][1]


def test_the_route_hands_the_shot_of_the_start_on(monkeypatch):
    app, got = server.App.__new__(server.App), []
    app.paid = SimpleNamespace(still_start=lambda *a: got.append(a))
    app.still_start("alpha", {"quote": "q", "confirm": "r007", "shot": "sh020"})
    app.still_start("alpha", {"quote": "q", "confirm": "r007"})
    assert got == [("alpha", "q", "r007", "sh020"), ("alpha", "q", "r007", None)]


def test_a_picture_for_a_shot_replaces_a_rough_still_or_none_and_a_picture_added_meanwhile_stays(env):
    def came(name):
        assert fp_run(env.p, "shot", "s01", "picture-want", "sh010") == 0
        e = rough.begun(ledger(env.p), "sh010")
        assert fp_run(env.p, "ref", "fill", e["id"], str(png(env.p / "refs" / name))) == 0
    changed(env.p, lambda data: data["scenes"][0]["shots"][1].update(action=None))
    assert env.run("--go")[0] == 0 and version(env.p, "sh010")["rough"]
    came("better.png")
    assert board(env.p, "sh010") == "refs/better.png" and "rough" not in version(env.p, "sh010")
    came("late.png")  # the one there is a real one now
    assert board(env.p, "sh010") == "refs/better.png" and "in the library only" in ledger(env.p)["log"][-1]["event"]


def test_the_mark_stands_on_the_shots_version_not_on_the_librarys_tag(env):
    assert env.run("--go")[0] == 0
    (a,), (b,) = of(env.p, "sh010"), of(env.p, "sh030")
    assert fp_run(env.p, "ref", "set", a["id"], "--tags", "door") == 0 and fp_run(env.p, "ref", "remove", b["id"]) == 0
    assert version(env.p, "sh010")["rough"] and version(env.p, "sh030")["rough"]
    assert fp_run(env.p, "art", "sh020", "board", "add", str(env.p / fp.shelf.path(a))) == 0  # put on another shot by hand: a rough still there too
    assert version(env.p, "sh020")["rough"]


def test_a_prompt_somebody_wrote_is_kept_and_only_the_shots_own_words_are_refreshed(env):
    L = lambda: fp.Ledger(str(env.p)).load()  # noqa: E731
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010", "--prompt", "My own words") == 0
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh030") == 0
    assert rough.view(fp, L(), "sh010") == {"prompt": "My own words", "rough": True, "replaces": False} and rough.view(fp, L(), "sh020")["replaces"]
    for sid in ("sh010", "sh030"):
        assert fp_run(env.p, "shot", "s01", "set", sid, "--action", "Ada shuts the door.") == 0
    code, out = env.run()
    assert {x["item"][5:]: x["typed"] for x in facts(out)["make"]} == {"sh010": True, "sh030": False, "sh040": False}
    assert env.run("--go")[0] == 0
    words = {sid: of(env.p, sid)[0]["prompt"] for sid in ("sh010", "sh030")}
    assert words["sh010"] == "My own words" and words["sh030"].startswith("Ada shuts the door.")


def test_a_prompt_written_later_on_its_own_page_is_kept_too(env):
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010") == 0
    (e,) = of(env.p, "sh010")
    assert fp_run(env.p, "ref", "set", e["id"], "--prompt", "Rain on the door") == 0
    assert env.run("--go")[0] == 0 and of(env.p, "sh010")[0]["prompt"] == "Rain on the door"


def test_a_shot_that_has_a_picture_of_any_kind_is_not_on_the_list(env):
    png(env.p / "stills" / "s01" / "v001" / "sh010_door.png")
    assert fp_run(env.p, "adopt", "s01", "stills", str(env.p / "stills" / "s01" / "v001")) == 0
    png(env.p / "previs" / "s01" / "v001" / "thumbs" / "sh030_t1.png")
    assert fp_run(env.p, "adopt", "s01", "previs", str(env.p / "previs" / "s01" / "v001")) == 0
    assert [x["item"] for x in facts(env.run()[1])["make"]] == ["shot:sh040"]
    assert fp_run(env.p, "job", "s01", "add", "j1", "--target", "seedance", "--shots", "sh040", "--duration", "4") == 0
    png(env.p / "jobs" / "j1" / "refs" / "a_sh040_b.png")
    assert rough.count(fp, fp.Ledger(str(env.p)).load(), "f01") == {"shots": 0, "make": 0}


def test_the_canvas_is_looked_at_before_every_picture(env, monkeypatch, capsys):
    """The first is refused before anything was sent; meanwhile a job ran from the canvas: the next one does not go out over its results."""
    held, made = {"running": 0, "pending": 0, "holds": True, "id": "before"}, []
    monkeypatch.setattr(still_run.comfy_canvas, "read", lambda url: dict(held))
    monkeypatch.setattr(still_run, "comfy_state", lambda url: {"reachable": True, "running": 0, "pending": 0})

    def one(a, rid, row, sent):
        made.append(rid)
        held["id"] = "the director's"
        return wanted_run.EXIT_REFUSED, "ComfyUI lacks a part"
    monkeypatch.setattr(wanted_run, "make", one)
    monkeypatch.setattr(wanted_run.sys, "stdout", sys.stdout)
    assert wanted_run.run([str(env.p), "--rough", "--film=f01", "--go", f"--comfy={env.comfy.url}"]) == wanted_run.EXIT_FAILED
    assert len(made) == 1 and "a job ran from ComfyUI's canvas" in capsys.readouterr().out


def test_what_is_wanted_for_a_shot_goes_with_the_shot(env):
    paid = next(r for r in fp.stills.STILLS if fp.stills.sent(r))
    for sid in ("sh010", "sh030"):
        assert fp_run(env.p, "shot", "s01", "picture-want", sid) == 0
    (away,) = of(env.p, "sh030")
    assert fp_run(env.p, "ref", "set", away["id"], "--route", paid) == 0
    for sid in ("sh010", "sh030"):
        assert fp_run(env.p, "shot", "s01", "remove", sid) == 0
    assert [x["id"] for x in ledger(env.p)["library"]] == [away["id"]] and "fills" not in ledger(env.p)["library"][0]
    for sid in ("sh010", "sh030"):  # another shot under the same id gets nothing of it
        assert fp_run(env.p, "shot", "s01", "add", sid, "--range", "10", "12", "--action", "A dog barks.") == 0
        assert rough.begun(ledger(env.p), sid) is None and of(env.p, sid) == []
    assert fp_run(env.p, "ref", "fill", away["id"], str(png(env.p / "refs" / "old.png"))) == 0 and board(env.p, "sh030") is None


def test_an_undo_brings_the_shot_back_with_what_was_wanted_for_it(env):
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010", "--prompt", "My own words") == 0
    assert fp_run(env.p, "shot", "s01", "remove", "sh010") == 0 and ledger(env.p)["library"] == []
    assert fp_run(env.p, "revert", str(next(e["n"] for e in reversed(ledger(env.p)["log"]) if "n" in e))) == 0
    assert rough.begun(ledger(env.p), "sh010")["prompt"] == "My own words"


def test_the_mark_of_a_long_shot_id_is_whole(env):
    a, b = (f"s01_the_very_long_name_of_a_shot_{x}" for x in "ab")
    assert fp.names_.shot_mark(a) != fp.names_.shot_mark(b)
    assert fp_run(env.p, "shot", "s01", "add", a, "--range", "8", "9", "--action", "Rain.") == 0 and fp_run(env.p, "shot", "s01", "picture-want", a) == 0
    (e,) = of(env.p, a)
    assert fp_run(env.p, "ref", "set", e["id"], "--tags", ",".join([*e["tags"], "rain"])) == 0  # a page sends the tags back whole
    assert fp.names_.shot_mark(a) in of(env.p, a)[0]["tags"]


def test_rough_is_said_of_a_picture_when_it_is_made_not_when_it_is_wanted(env):
    paid = next(r for r in fp.stills.STILLS if fp.stills.sent(r))
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010") == 0
    (e,) = of(env.p, "sh010")
    assert "rough" not in e["tags"]
    assert fp_run(env.p, "ref", "set", e["id"], "--route", paid) == 0
    assert fp_run(env.p, "ref", "fill", e["id"], str(png(env.p / "refs" / "paid.png"))) == 0
    assert "rough" not in of(env.p, "sh010")[0]["tags"] and "rough" not in version(env.p, "sh010")


def test_the_recipe_of_a_rough_still_used_again_has_its_whole_size(env):
    assert env.run("--go")[0] == 0
    (e,) = of(env.p, "sh010")
    assert fp_run(env.p, "ref", "same-look", e["id"], "--about", "a mill") == 0 and fp_run(env.p, "ref", "another", e["id"]) == 0
    same, another = ledger(env.p)["library"][-2:]
    size = lambda x: fp.looks.resolve(ledger(env.p), x)["recipe"]["size"]["width"]  # noqa: E731
    assert size(same) == 1344 and not {"rough", fp.names_.shot_mark("sh010")} & set(same["tags"])
    assert size(another) == 672 and "rough" not in another["tags"] and "fills" not in another  # it is called rough when it is made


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
    roughs = {x["id"] for x in L.data["library"] if fp.looks.made_rough(x)}
    assert len(roughs) == 3 and not roughs & {r["ref"] for r in sc["jobs"][0].get("refs") or []}
    assert not (L.data["bible"]["cast"]["Ada"].get("sheet") or fp.guises.file(L.data, L.data["bible"]["cast"]["Ada"])) and fp.pictures.faces(L.data, "Ada") == []
    assert e["id"] not in [x["id"] for x in fp.pictures.of(fp, L, "cast", "Ada")[0]]
    assert fp.hand_references(L, {"route": "nano-banana-3", "cast": ["Ada"], "locations": ["Hall"]}) == []
    assert fp_run(env.p, "job", "s01", "ref", "j1", "add", e["id"], "--role", "look") == 0  # the director's own hand may


def test_a_rough_still_never_goes_to_google_by_itself_and_a_real_one_goes_once(env):
    assert fp_run(env.p, "film", "set", "f01", "--review-arrivals", "on") == 0
    assert env.run("--go")[0] == 0
    came = lambda: [a["path"] for a in arrivals.arrived(ledger(env.p), ledger(env.p)["films"][0], env.p)]  # noqa: E731
    assert came() == []
    (e,) = of(env.p, "sh010")
    assert fp_run(env.p, "ref", "set", e["id"], "--tags", "") == 0 and came() == []  # not by its tag
    assert fp_run(env.p, "shot", "s01", "picture-want", "sh010") == 0
    real = png(env.p / "refs" / "real.png")
    real.write_bytes(real.read_bytes() + b"another picture")
    assert fp_run(env.p, "ref", "fill", rough.begun(ledger(env.p), "sh010")["id"], str(real)) == 0
    assert came() == ["refs/real.png"]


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
    mine["pictures"].update(board={"v": "v1", "rough": True, "file": {"url": "/f/own.png", "name": "own.png", "kind": "image", "exists": True}, "versions": []}, still=None, plate=None, previs=[])
    right = page(show, data)["right"]
    assert "Rough still" in right and "Its own picture" not in right and "Generate Rough Still" in right
    mine["pictures"]["board"]["rough"] = False
    assert "Its own picture" in page(show, data)["right"]


@NODE
def test_a_rough_still_comes_after_every_other_picture_of_the_shot(page):  # noqa: F811
    got = page("""
      const { filesOf } = await import('./js/views/storyboard.js');
      const f = (name) => ({ name, exists: true });
      const of = (rough) => filesOf({ pictures: { board: { rough, file: f('b') }, still: f('s'), plate: null, previs: [f('p')] } }).map(([, x]) => x.name).join('');
      out([of(true), of(false)]);
    """, {})
    assert got == ["spb", "bsp"]


def test_the_server_tells_what_the_page_needs(desk, beta):  # noqa: F811
    film = lambda: next(f for f in desk.get("/api/projects/beta")[1]["films"] if f["id"] == "f01")  # noqa: E731
    story = lambda: [s for sc in desk.get("/api/projects/beta/storyboard")[1]["scenes"] for s in sc["shots"]]  # noqa: E731
    bare = [s for s in story() if not any(f and f["exists"] for f in fp_pictures(s["pictures"]))]
    assert film()["bare"]["shots"] == len(bare)  # one count, the page's own
    status, said, _ = desk.get("/api/projects/beta/shot-picture?id=s01_sh010")
    assert status == 200 and said["prompt"].startswith("Wide, 35 mm") and said["replaces"] is True and desk.get("/api/projects/beta/shot-picture?id=nope")[0] == 404
    own = lambda: next(s for s in story() if s["id"] == "s01_sh010")["pictures"]  # noqa: E731
    changed(beta, lambda data: [sc.update(jobs=[]) for sc in data["scenes"]])  # a take is a cover before any picture
    thumb = lambda: desk.get("/api/projects/beta/timeline")[1]["shots"][0]["thumb"]  # noqa: E731
    assert thumb()["name"] == "seed.png" and "rough" not in thumb() and film()["face"]["url"].endswith("seed.png")

    def quick(data):
        fp.current(fp.slot("shot", next(sh for sc in data["scenes"] for sh in sc["shots"] if sh["id"] == "s01_sh010"), "board"))["rough"] = True
    changed(beta, quick)
    assert own()["board"]["rough"] is True and "rough" not in own()  # a still of the scene shows the shot, before its rough one
    assert thumb()["name"] != "seed.png" and "rough" not in thumb() and not (film()["face"] or {"url": ""})["url"].endswith("seed.png")
    for folder in ("stills", "previs", "jobs"):
        for f in (beta / folder).rglob("*"):
            if f.is_file() and "sh010" in f.name:
                f.unlink()
    assert thumb()["name"] == "seed.png" and thumb()["rough"] is True and own()["rough"] is True


def fp_pictures(p: dict) -> list:
    return [(p["board"] or {}).get("file"), p["still"], p["plate"], *p["previs"]]


def test_the_desk_stops_it_and_what_is_made_stays(env):
    env.comfy.seconds = 1.5
    m = env.desk()
    m.still_start("alpha", m.still_prepare("alpha", "rough", None, None, None, "f01")["quote"], "rough")
    until(lambda: len(env.comfy.graphs) == 2)
    m.still_stop("alpha", "rough")
    done = tool_done(m, "alpha", "still")
    assert done["state"] == "stopped" and board(env.p, "sh010") and board(env.p, "sh040") is None and len(done["left"]) == 2, done
    assert [x for x in ledger(env.p)["library"] if fp.shelf.to_make(x)] == []  # the one that was cut off is not wanted any more


def test_comfyui_in_use_makes_none_in_the_words_of_every_list(env):
    env.comfy.running = [[0, "someone"]]
    code, out = env.run("--go")
    assert code == 4 and "ComfyUI's queue is not empty" in out and env.comfy.graphs == [] and ledger(env.p)["library"] == []
