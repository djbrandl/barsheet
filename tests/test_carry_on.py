"""A take that continues from another (E60): the clip h3_render.py makes, the package, what a version remembers, what is said when the version
it continues from is not the one in use any more, and what the form is given to choose from. A stand-in ComfyUI; no GPU, no port 8000."""
from __future__ import annotations

import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from test_comfy_hand import wired
from test_film_desk import Desk, ok
from test_h3_render import by_title, film, named, ui, video  # noqa: F401  (ui: a fixture)
from test_forks import run
from test_targets import add_job, build, comp, fp, has, load, save, targets, touch, wp

from film_production import colour_hold, comfy_hand, h3_render, h3_run
from film_production.core import cut, standing, versions

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on this computer")


# --------------------------------------------------------------------------- the words
def test_every_time_of_the_words_moves_and_nothing_else_does():
    said = h3_render.carried_words("[Shot 1] 00:00.000 He sits.\n[Shot 2] At 00:59.500 a 2.35:1 frame, 12:30 on the clock.")
    first, _, rest = said.partition("\n\n")
    assert first == ("The video opens on 1.625 seconds that are already filmed: they give the pose, the camera, the motion and the sound, and the "
                     "same take goes on from them without a cut.")
    assert rest == "[Shot 1] 00:01.625 He sits.\n[Shot 2] At 01:01.125 a 2.35:1 frame, 12:30 on the clock."


# --------------------------------------------------------------------------- the clip
def clip(tmp, name, frames, size="64x64", rate=24, sound=True):
    """A test film; sound: True, False, or how long it is in seconds."""
    f = tmp / name
    heard = ["-f", "lavfi", "-t", str(frames / rate if sound is True else sound), "-i", "sine=f=300:r=48000"] if sound else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}", *heard, "-frames:v", str(frames),
                    "-pix_fmt", "yuv420p", str(f)], check=True)
    return f


def small(ui, *args):
    return video(ui, "--width", 64, "--height", 64, *args)


def test_the_clip_opens_on_the_end_of_the_earlier_one_and_is_delivered_without_it(ui, capsys):
    pytest.importorskip("numpy")
    (ui.tmp / "p.txt").write_text("[Shot 1] 00:00.000 He walks on.\n", encoding="utf-8")
    before = clip(ui.tmp, "before.mp4", 90)
    ui.films = [film(ui.tmp / "made.mp4", 90)]
    assert small(ui, "--carry-on", before, "--duration", 2, "--audio", ui.tmp / "voice.wav") == 0, capsys.readouterr().out
    t, (graph,) = by_title(ui.graphs[0]), ui.graphs
    assert t["Prompt and Pictures"]["length"] == 90 == h3_render.length_of(48 + 39)
    assert t["Prompt and Pictures"]["prompt"] == h3_render.carried_words("[Shot 1] 00:00.000 He walks on.")
    assert (t["Its Last Frames"]["batch_index"], t["Its Last Frames"]["length"]) == (51, 39)
    assert (t["Their Sound"]["start_index"], t["Their Sound"]["duration"]) == (51 / 24, 1.625)
    assert t["Open on Them"]["frame_idx"] == 0 and named(graph, t["Open on Them"]["image"]) == "Its Last Frames"
    assert t["Hold Soundtrack"]["frame_idx"] == 39 and "At This Size" not in t and "Cut Off What It Opens On" not in t
    got, said = colour_hold.facts(ui.tmp / "take.mp4"), capsys.readouterr().out
    assert got["frames"] == 90 - 39 and got["audio"] and abs(got["audio_s"] - 51 / 24) < 0.06
    assert "goes on from before.mp4, 64x64, 90 frames: its last 39, picture and sound; 90 frames made, 51 delivered" in said
    assert "colours: held" in said and "grey levels of 255" in said


def test_the_first_frame_delivered_is_the_one_after_those_it_opened_on(ui):
    np = pytest.importorskip("numpy")
    made = clip(ui.tmp, "made.mp4", 90)
    h3_render.cut_start(made, ui.tmp / "cut.mp4")
    whole, left = (list(colour_hold._frames(np, f, 64, 64, False)) for f in (made, ui.tmp / "cut.mp4"))
    off = [float(np.abs(left[0] - x).mean()) for x in whole]
    assert len(left) == 51 and off.index(min(off)) == 39
    assert colour_hold.apart(made, 39, ui.tmp / "cut.mp4", 39) < 3 < colour_hold.apart(made, 0, ui.tmp / "cut.mp4", 39)


def test_references_and_held_lines_go_with_it_and_a_near_size_is_scaled(ui):
    ui.films = [film(ui.tmp / "made.mp4", 90)]
    before = clip(ui.tmp, "before.mp4", 80, size="128x128", sound=False)
    assert small(ui, "--carry-on", before, "--duration", 2, "--ref", ui.tmp / "one.png", "--pin-audio", f"{ui.tmp / 'voice.wav'}@12+1.5") == 0
    graph, = ui.graphs
    t = by_title(graph)
    assert t["Hold Line 1 at 51"]["frame_idx"] == 51 and "Their Sound" not in t and "audio" not in t["Open on Them"]
    assert named(graph, t["Open on Them"]["image"]) == "At This Size" and (t["At This Size"]["width"], t["At This Size"]["height"]) == (64, 64)
    for n in graph.values():
        need, may = (ui.offers[n["class_type"]]["input"][k] for k in ("required", "optional"))
        assert set(need) <= {k.split(".")[0] for k in n["inputs"]} <= {*need, *may}, n["_meta"]["title"]


def test_sound_that_ends_before_the_last_frames_is_no_sound(ui):
    assert h3_render.tail_of(clip(ui.tmp, "a.mp4", 90))["sound"] is True
    assert h3_render.tail_of(clip(ui.tmp, "b.mp4", 90, sound=1.0))["sound"] is False


def test_the_longest_clip_is_told_with_its_number(ui, capsys):
    before = clip(ui.tmp, "before.mp4", 90)
    assert small(ui, "--carry-on", before, "--duration", 13.4) == 2 and "at most 13.375 s" in capsys.readouterr().out and ui.graphs == []
    assert h3_render.carried_frames(13.375) == (362, 323)


@pytest.mark.parametrize("make, args, why", [
    ({"frames": 77}, (), "has 77 frames, and going on from it takes at least 78"),
    ({"frames": 90, "rate": 30}, (), "runs at 30 frames a second"),
    ({"frames": 90, "size": "128x64"}, (), "is 128x64 and this one 64x64, which is another shape"),
    ({"frames": 90}, ("--first", "one.png"), "takes no first or last picture"),
    ({"frames": 90}, ("--anchor", "one.png@10"), "no still held at a time"),
    (None, (), "cannot be read: the clip does not read as a video"),
    ("gone", (), "is not there any more")])
def test_what_it_cannot_go_on_from_is_refused_before_anything_is_queued(ui, capsys, make, args, why):
    f = ui.tmp / "before.mp4"
    if isinstance(make, dict):
        clip(ui.tmp, "before.mp4", **make)
    elif make is None:
        f.write_bytes(b"no video")
    assert small(ui, "--carry-on", f, *(ui.tmp / x if ".png" in x else x for x in args)) == 2
    assert why in capsys.readouterr().out and ui.graphs == []


# --------------------------------------------------------------------------- the package
SIZE = {"mode": None, "width": 64, "height": 64, "final": False, "continuity": "none", "context_from": None, "segments": None}


@pytest.fixture
def p(tmp_path, monkeypatch):
    """Two shots, a take for each; j1 has two versions, the first with a video of 90 frames."""
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    p = build(tmp_path)
    for n, a in (("s01_sh010", 0), ("s01_sh020", 5)):
        run(p, "shot", "s01", "add", n, "--range", str(a), str(a + 5))
    add_job(p, "j1", h3=dict(SIZE), shots=["s01_sh010"], clip=False)
    add_job(p, "j2", h3=dict(SIZE), shots=["s01_sh020"], clip=False)
    (p / "jobs/j2/prompt.txt").write_bytes(b"[Shot 1] 00:00.000 He walks on.\n")
    led = load(p)
    led["scenes"][0]["jobs"][1]["prompt"]["versions"][0]["sha1"] = fp.facts(p / "jobs/j2/prompt.txt")[0]
    save(p, led)
    version(p, "j1", 1)
    return p


def version(p, jid, n, **more):
    wp(p, jid)
    clip(p / "jobs" / jid, f"take_{n}.mp4", **{"frames": 90 + n, **more})
    run(p, "take", jid, "add", str(p / f"jobs/{jid}/take_{n}.mp4"))


def go_on(p, ref, jid="j2"):
    run(p, "job", "s01", "set", jid, "--context-from", ref)


def h3(p, jid="j2"):
    return next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == jid)["h3"]


def ask(p, jid="j2"):
    L = fp.Ledger(str(p)).load()
    return L, *cut.job_of(L.data, jid)


def news(p, jid="j2"):
    return fp.carry_news(*ask(p, jid))


def test_the_package_says_what_is_carried_and_the_run_is_given_it(p):
    go_on(p, "j1/1")
    pkg, problems = comp(p, "j2")
    c, f = pkg["continuity"]["carries"], p / "jobs/j1/take_1.mp4"
    assert problems == [] and pkg["continuity"]["built"] is True
    assert c == {"take": "j1/1", "path": "jobs/j1/take_1.mp4", "sha1": fp.facts(f)[0], "width": 64, "height": 64, "frames": 91, "sound": True,
                 "held": 39, "sampled": 175, "delivered": 136}
    assert pkg["h3"]["frames"] == 136 and pkg["h3"]["args"][pkg["h3"]["args"].index("--carry-on") + 1] == str(fp.abs_path(ask(p)[0], c["path"]))
    assert c in targets.package_files(pkg)
    L = ask(p)[0]
    assert h3_run.changed_files(L, pkg) == []
    clip(f.parent, "take_1.mp4", 95)
    assert h3_run.changed_files(L, pkg) == ["the video of j1/1, which it continues from, jobs/j1/take_1.mp4 changed"]


def test_to_choose_a_version_is_to_continue_and_nothing_is_not_to(p):
    go_on(p, "j1/1")
    assert (h3(p)["continuity"], h3(p)["context_from"]) == ("context", "j1/1")
    go_on(p, "none")
    assert (h3(p)["continuity"], h3(p)["context_from"]) == ("none", None)
    run(p, "job", "s01", "set", "j2", "--continuity", "chain")
    go_on(p, "none")
    assert h3(p)["continuity"] == "chain"


def test_undo_of_the_choice_brings_back_both_fields(p):
    was = h3(p)
    go_on(p, "j1/1")
    run(p, "revert", str(load(p)["log"][-1]["n"]))
    assert h3(p) == was and comp(p, "j2")[1] == []


def broken(p, what):
    """The ledger as one of the ways it can be wrong leaves it; -> the words the package answers with."""
    led = load(p)
    j1, j2 = led["scenes"][0]["jobs"]
    j2["h3"].update(continuity="context", context_from="j1/1")
    if what == "none named":
        j2["h3"]["context_from"] = None
    elif what == "removed":
        j1["takes"] = []
    elif what == "failed":
        j1["takes"][0]["path"] = str(touch(p / "jobs/j1/take_1.json", "{}").relative_to(p)).replace("\\", "/")
    elif what == "gone":
        (p / "jobs/j1/take_1.mp4").unlink()
    elif what in ("itself", "later itself"):
        j2["takes"], j2["h3"]["context_from"] = j1["takes"], "j2/1" if what == "itself" else "j2/9"
    elif what == "too long":
        j2["duration_s"] = 14
    elif what == "first":
        j2["refs"], j2["h3"]["mode"] = [{"ref": "r001", "role": "first", "at_s": None}], "i2v"
    elif what == "a paid one's shape":
        clip(p / "jobs/j1", "take_1.mp4", 90, size="1280x720")
        j2["h3"].update(width=1344, height=768)
    elif what == "short":
        clip(p / "jobs/j1", "take_1.mp4", 40)
    save(p, led)


@pytest.mark.parametrize("what, why, mend", [
    ("none named", "none is chosen", "--context-from JID/N"),
    ("removed", "does not exist: j1/1", "--context-from none"),
    ("failed", "j1/1, which this take continues from, has no video", "--context-from none"),
    ("gone", "the file is gone", "--context-from none"),
    ("itself", "which is a version of itself", "--context-from none"),
    ("later itself", "does not exist: j2/9", "--context-from none"),
    ("too long", "13.375 s at most", "--duration S"),
    ("first", "remove r001", "--context-from none"),
    ("a paid one's shape", "is 1280x720 and this take 1344x768, which is another shape", "--h3-size 1312x736"),
    ("short", "has 40 frames", "--context-from none")])
def test_what_stands_against_it_is_a_problem_with_what_mends_it(p, what, why, mend):
    broken(p, what)
    L, sc, jb = ask(p)
    pkg, problems = targets.compile(L, sc, jb)
    said, = (x for x in problems if "is 1344x768 and the take 64x64" not in x)  # the first picture of the library has another shape too
    assert why in said and mend in said and "fp job" not in targets.plain(L, said)
    fp.send_facts(L, sc, jb), fp.affected(L), fp.carry_choices(L, L.data["scenes"], sc, jb)  # each is read by a page, and none may fail


def test_the_size_that_is_offered_is_one_that_goes(p):
    broken(p, "a paid one's shape")
    run(p, "job", "s01", "set", "j2", "--h3-size", "1312x736")
    assert comp(p, "j2")[1] == []


def test_two_takes_that_continue_from_each_other_are_two_files(p):
    version(p, "j2", 1)
    go_on(p, "j1/1")
    go_on(p, "j2/1", "j1")
    assert comp(p, "j1")[1] == [] == comp(p, "j2")[1] and news(p, "j1") == [] == news(p)


def test_a_paid_model_is_not_sent_it_and_says_so(p):
    go_on(p, "j1/1")
    L, sc, jb = ask(p)
    rows = {m["target"]: m for m in targets.fits(L, sc, jb)}
    assert any("the last 1.6 s of j1/1, picture and sound" in x for x in rows["seedance"]["leaves"]) and rows["h3"]["leaves"] == []


# --------------------------------------------------------------------------- what is sent, remembered, and out of date
def test_what_is_sent_is_shown_in_the_words_that_go_out(p):
    assert "as_sent" not in fp.send_facts(*ask(p))["prompt"]
    go_on(p, "j1/1")
    s = fp.send_facts(*ask(p))
    assert s["prompt"]["as_sent"] == h3_render.carried_words("[Shot 1] 00:00.000 He walks on.")
    x, = s["files"]
    assert x["says"] == "the last 1.6 s of version 1 of j1, picture and sound" and x["path"] == "jobs/j1/take_1.mp4" and x["changed"] is False


def test_a_version_remembers_what_it_continued_from(p):
    go_on(p, "j1/1")
    version(p, "j2", 1)
    L, sc, jb = ask(p)
    kept = jb["takes"][0]["made_with"]["carries"]
    assert kept == {"take": "j1/1", "sha1": cut.take_ref(L.data, "j1/1")["sha1"]}
    since = lambda: versions.changed_since(fp, *ask(p))  # noqa: E731
    assert since() == []
    go_on(p, "none")
    assert since() == ["what it continues from"]
    L, sc, jb = ask(p)
    assert versions.rows(standing.Things(fp, L, None), sc, jb)[-1]["state"] == versions.NO_VIDEO
    assert any(x["cause"] == "carries" and "was made to continue from j1/1; it is nothing now" in x["text"] for x in fp.affected(ask(p)[0]))
    go_on(p, "j1/1")
    assert since() == []


def test_another_version_in_use_is_a_notice_and_never_a_problem(p):
    go_on(p, "j1/1")
    assert news(p) == []
    version(p, "j1", 2)
    said = "it continues from version 1 of j1; version 2 of j1 is the one in use for s01_sh010"
    L, sc, jb = ask(p)
    assert news(p) == [said] and said in fp.send_facts(L, sc, jb)["notices"] and comp(p, "j2")[1] == []
    assert [(x["item"], x["text"]) for x in fp.affected(L) if x["kind"] == "carried"] == [("job:j2", f"take j2: {said}")]
    run(p, "take", "j1", "1", "approve")  # what the cut shows is the one in use, the newest or not
    assert news(p) == []


def test_a_take_that_films_that_shot_too_is_no_other_version_of_it(p):
    run(p, "job", "s01", "set", "j2", "--shots", "s01_sh010,s01_sh020")  # one long shot over two takes
    go_on(p, "j1/1")
    version(p, "j2", 1)
    assert news(p) == []


def test_a_prompt_outside_the_world_is_said_and_nothing_breaks(p, tmp_path):
    go_on(p, "j1/1")
    led = load(p)
    led["scenes"][0]["jobs"][1]["prompt"]["versions"][0]["path"] = (tmp_path / "away.txt").as_posix()
    save(p, led)
    (tmp_path / "away.txt").write_text("[Shot 1] 00:00.000 He walks on.", encoding="utf-8")
    got = fp.send_facts(*ask(p))
    assert "The prompt of j2 lies outside this world. Write a new version." in got["problems"] and "as_sent" not in got["prompt"]


def test_a_changed_and_a_lost_file_are_said(p):
    go_on(p, "j1/1")
    f = clip(p / "jobs/j1", "take_1.mp4", 99)
    assert news(p) == ["it continues from version 1 of j1, whose file changed since it was made"] and comp(p, "j2")[1] == []
    f.unlink()
    assert news(p) == ["it continues from version 1 of j1, whose file is gone"]


# --------------------------------------------------------------------------- the workflow for ComfyUI, and the desk
def test_the_workflow_cuts_off_what_it_opens_on_and_its_video_comes_back_as_it_was_sent(p, monkeypatch, capsys, tmp_path):
    from standin_h3 import H3Comfy
    c = H3Comfy()
    monkeypatch.setenv("COMFY_URL", c.url)
    try:
        go_on(p, "j1/1")
        wp(p, "j2")
        out = tmp_path / "output"
        assert comfy_hand.main([str(p / "jobs/j2"), "export", "--output", str(out)]) == 0, capsys.readouterr()
        (wf,), nodes = c.saved.values(), None
        nodes, into = wired(wf)
        assert into["Picture and Sound", "images"][0] == "Cut Off What It Opens On" and into["Picture and Sound", "audio"][0] == "Cut Off Its Sound"
        assert nodes["Cut Off What It Opens On"]["widgets_values"][0] == 39 and nodes["Cut Off Its Sound"]["widgets_values"][0] == 1.625
        graph = {"3": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"prompt": h3_render.carried_words("[Shot 1] 00:00.000 He walks on."), "length": 175}}}
        monkeypatch.setattr(comfy_hand, "graph_of", lambda f: graph)
        assert comfy_hand.main([str(p / "jobs/j2"), "bring", str(clip(tmp_path, "mine.mp4", 90)), "--output", str(out)]) == 0
        t, = ask(p)[2]["takes"]
        assert t["made_with"]["prompt"]["v"] == "v1" and "own_prompt" not in t["made_with"] and t["made_with"]["carries"]["take"] == "j1/1"
        assert "the take says" not in t["notes"][0]["text"]
    finally:
        c.close()


@pytest.fixture
def desk(p, tmp_path):
    d = Desk(tmp_path)
    shutil.copytree(p, d.projects / "carry")
    yield SimpleNamespace(d=d, p=d.projects / "carry", job=lambda jid="j2": next(
        j for j in d.get("/api/projects/carry/takes")[1]["jobs"] if j["id"] == jid), set=lambda **kw: ok(d, {"op": "job.set", "scene": "s01", "id": "j2", **kw}, "carry"))
    d.close()


def test_the_form_is_given_the_versions_with_the_shot_before_first(desk):
    version(desk.p, "j1", 2)
    run(desk.p, "job", "s01", "copy", "j2")
    version(desk.p, load(desk.p)["scenes"][0]["jobs"][-1]["id"], 1)
    c = desk.job()["continues"]
    assert c["now"] is None and c["open"] is False and c["choices"][0] == {"take": "j1/2", "before": True}
    assert [x["take"] for x in c["choices"][1:]][0] == "j1/1" and len(c["choices"]) == 3 and not any(x["before"] for x in c["choices"][1:])
    run(desk.p, "take", "j1", "1", "approve")
    assert desk.job()["continues"]["choices"][0] == {"take": "j1/1", "before": True}  # what the cut shows
    assert not any(x["before"] for x in desk.job("j1")["continues"]["choices"])  # nothing is before the first shot


def test_a_choice_is_one_field_of_the_form_and_a_chain_has_none(desk):
    desk.set(context_from="j1/1")
    assert desk.job()["continues"]["now"] == "j1/1" and h3(desk.p)["continuity"] == "context"
    desk.set(context_from="none")
    assert desk.job()["continues"]["now"] is None and h3(desk.p)["continuity"] == "none"
    desk.set(continuity="context")
    assert desk.job()["continues"]["open"] is True
    desk.set(continuity="chain")
    assert desk.job()["continues"] is None
