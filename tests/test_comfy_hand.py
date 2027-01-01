"""An H3 run made by hand in ComfyUI (scripts/film_production/comfy_hand.py): the workflow it puts there, the videos it finds,
and the take one becomes. A stand-in ComfyUI on this PC says what it has and keeps what is saved."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import comfy_hand, fp, targets  # noqa: E402
from standin_comfy import StillComfy  # noqa: E402
from standin_h3 import H3Comfy  # noqa: E402
from test_film_desk import Desk  # noqa: E402
from test_targets import add_chain, add_job, build, load, touch, wp  # noqa: E402

@pytest.fixture
def env(tmp_path, monkeypatch, capsys):
    p = build(tmp_path)
    add_job(p, "j1", refs=[("r001", "first")])
    assert wp(p, "j1")[1] == []
    probe = touch(tmp_path / "ffprobe.py", "import json, sys\nraw = open(sys.argv[-1], 'rb').read()\n"
                  "tags = {'prompt': json.dumps(raw[5:].decode())} if raw[:5] == b'GRAPH' else {}\n"
                  "print(json.dumps({'format': {'tags': tags}, 'streams': [] if raw == b'words' else [{'codec_type': 'video'}]}))\n")
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    monkeypatch.setenv("FILM_FFPROBE", str(probe))
    comfy = H3Comfy()
    monkeypatch.setenv("COMFY_URL", comfy.url)
    out = tmp_path / "output"

    def go(*act, job="j1", folder=True):
        code = comfy_hand.main([str(p / "jobs" / job), *map(str, act), *(["--output", str(out)] if folder else [])])
        said = capsys.readouterr()
        facts = next((json.loads(x[7:]) for x in said.out.splitlines() if x.startswith("facts: ")), None)
        return SimpleNamespace(code=code, facts=facts, said=said.out + said.err)

    yield SimpleNamespace(p=p, comfy=comfy, go=go, made=out / "barsheet" / p.name / "j1", tmp=tmp_path,
                          takes=lambda: load(p)["scenes"][0]["jobs"][0]["takes"],
                          words=(p / "jobs/j1/prompt.txt"))
    comfy.close()


def graph(words: str, **more) -> str:
    n = {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": words, "width": 1344, "height": 768, "length": 90}}
    return json.dumps({"3": n, "4": {"class_type": "RandomNoise", "inputs": {"noise_seed": 99}}, **more})


def run_words(e) -> str:
    L = fp.Ledger(str(e.p)).load()
    sc = fp.find_scene(L.data, "s01")
    pkg, _ = targets.compile(L, sc, sc["jobs"][0])
    return fp.abs_path(L, pkg["prompt"]["path"]).read_text(encoding="utf-8").strip()


def wired(wf: dict) -> tuple[dict, dict]:
    """({title: node}, {(title, its input): (the title it comes from, which output)}), every wire checked at both ends."""
    by, into = {n["id"]: n for n in wf["nodes"]}, {}
    for ident, src, out, dst, at, kind in wf["links"]:
        assert ident in by[src]["outputs"][out]["links"] and by[dst]["inputs"][at]["link"] == ident
        assert by[src]["outputs"][out]["type"] == kind == by[dst]["inputs"][at]["type"]
        into[by[dst]["title"], by[dst]["inputs"][at]["name"]] = (by[src]["title"], out)
    return {n["title"]: n for n in wf["nodes"]}, into


def test_the_workflow_is_the_graph_the_desk_would_run_and_nothing_is_queued(env):
    r = env.go("export")
    assert r.code == 0, r.said
    assert {x.split("?")[0].split("/")[1] for x in env.comfy.asked} == {"userdata", "upload"} and env.comfy.graphs == []
    (name, wf), = env.comfy.saved.items()
    assert name == "workflows/" + "/".join([*r.facts["folder"], r.facts["name"]]) + ".json"
    node, into = wired(wf)
    picture, = env.comfy.uploads
    assert env.comfy.uploads[picture] == (env.p / "refs/first.png").read_bytes() and "first" not in picture
    assert node["First Picture"]["widgets_values"] == [picture, "image"]
    assert into["Prompt and Pictures", "first_frame"] == ("First Picture", 0) and into["Sample", "latent_image"] == ("Prompt and Pictures", 1)
    assert into["Save Clip", "video"] == ("Picture and Sound", 0) and into["Attention" if "Attention" in node else "Sigma Shift", "model"] == ("Speed LoRA", 0)
    assert node["Prompt and Pictures"]["widgets_values"][0] == run_words(env)
    assert node["Seed"]["widgets_values"][1] == "fixed"
    # a choice that brings fields of its own stands before them
    assert node["Save Clip"]["widgets_values"] == [f"barsheet/{env.p.name}/j1/clip", "mp4", "h264", "re-encode", 10.0]
    assert len({tuple(n["pos"]) for n in wf["nodes"]}) == len(wf["nodes"])
    assert env.takes() == []


def test_the_sounds_a_run_sends_are_wired_into_its_graph(env):
    add_job(env.p, "j2", h3="ref2v", clip=False, refs=[("r002", "character"), ("r009", "voice"), ("r008", "sound")])
    assert wp(env.p, "j2")[1] == []
    r = env.go("export", job="j2")
    assert r.code == 0, r.said
    (_, wf), = env.comfy.saved.items()
    node, into = wired(wf)
    at = "Prompt and References"
    assert [into[at, x] for x in ("ref_images.ref_image_0", "ref_audios.ref_audio_0", "ref_audios.ref_audio_1")] == \
        [("Picture 1", 0), ("Audio 1", 0), ("Audio 2", 0)]
    assert [x["name"] for x in node[at]["inputs"]][-1] == "ref_audios.ref_audio_2"  # an empty one to add the next with
    assert [env.comfy.uploads[node[x]["widgets_values"][0]] for x in ("Audio 1", "Audio 2")] == \
        [(env.p / x).read_bytes() for x in ("refs/voice.mp3", "refs/sfx.wav")]


def test_a_second_export_stands_beside_the_first(env):
    first, second = env.go("export").facts["name"], env.go("export").facts["name"]
    assert second == f"{first} (2)" and len(env.comfy.saved) == 2


def test_export_says_why_it_cannot(env, monkeypatch):
    env.comfy.offers["UNETLoader"]["input"]["required"]["unet_name"] = [["other.safetensors"]]
    r = env.go("export")
    assert r.code == 1 and "error: ComfyUI has no minimax_h3_fl2va_pruned_int8_convrot.safetensors" in r.said
    monkeypatch.setenv("COMFY_URL", "http://127.0.0.1:9")
    assert "error: ComfyUI does not answer" in env.go("export").said
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    assert env.go("export").code == 1 and env.comfy.saved == {}


def test_a_chain_is_not_taken_into_comfyui(env):
    add_chain(env.p)
    assert wp(env.p, "c1")[1] == []
    r = env.go("export", job="c1")
    assert r.code == 1 and "chain of parts" in r.said and env.comfy.saved == {}


def test_a_video_made_there_becomes_the_next_take(env):
    env.made.mkdir(parents=True)
    (env.made / "clip_00001.mp4").write_bytes(b"GRAPH" + graph(run_words(env)).encode())
    (env.made / "clip_00001-audio.mp4").write_bytes(b"with sound")
    (env.made / "clip_00001.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    rows = env.go("found").facts["videos"]
    assert [x["name"] for x in rows] == ["clip_00001-audio.mp4"]  # not the one without its sound
    r = env.go("bring", "--made", rows[0]["name"])
    assert r.code == 0 and r.facts == {"take": 1, "prompt": None, "known": True}, r.said
    t, = env.takes()
    assert (t["verdict"], t["usd"], t["target"], t["path"]) == ("pending", 0, "h3", "jobs/j1/take_1.mp4")
    assert t["made_with"]["by_hand"] and t["made_with"]["prompt"]["v"]
    assert "seed 99" in t["notes"][0]["text"] and "frames 90 (the take says" in t["notes"][0]["text"]
    assert env.go("found").facts["videos"] == [] and (env.made / "clip_00001-audio.mp4").is_file()  # ComfyUI's own file stays
    assert "is Version 1 of this take already" in env.go("bring", env.made / rows[0]["name"]).said and len(env.takes()) == 1
    assert "is a version already" in env.go("bring", "--made", rows[0]["name"]).said and "not there" in env.go("bring", "--made", "../j1/x.mp4").said


def test_without_comfyuis_folder_its_own_memory_lists_them(env, monkeypatch):
    def end(n, folder, at):
        return {"outputs": {"18": {"images": [{"filename": f"clip_{n:05}_.mp4", "subfolder": folder, "type": "output"}], "animated": [True]}},
                "status": {"status_str": "success", "messages": [["execution_start", {"timestamp": 1000}], ["execution_success", {"timestamp": at * 1000}]]}}
    mine = f"barsheet\\{env.p.name}\\j1"
    env.comfy.films = [b"GRAPH" + graph("Other words.").encode(), b"second", b"another run's"]
    env.comfy.made = {"a": end(1, mine, 50), "b": end(2, mine, 60), "c": end(3, "barsheet_h3", 70)}
    rows = env.go("found", folder=False).facts["videos"]
    assert [(x["name"], x["bytes"], x["at"]) for x in rows] == [("clip_00002_.mp4", 6, 60), ("clip_00001_.mp4", len(env.comfy.films[0]), 50)]
    r = env.go("bring", "--made", "clip_00001_.mp4", folder=False)
    assert r.facts == {"take": 1, "prompt": "Other words.", "known": True}, r.said
    assert [x["name"] for x in env.go("found", folder=False).facts["videos"]] == ["clip_00002_.mp4"]
    assert "is a version already" in env.go("bring", "--made", "clip_00001_.mp4", folder=False).said and len(env.takes()) == 1
    monkeypatch.setenv("COMFY_URL", "http://127.0.0.1:9")
    assert "error: ComfyUI does not answer" in env.go("found", folder=False).said


def test_a_prompt_changed_there_is_kept_with_the_take_and_is_no_version_of_the_run(env):
    data = json.dumps(json.loads(graph("Other words."))).encode()
    env.made.mkdir(parents=True)
    chunk = struct.pack(">I4s", len(data) + 7, b"tEXt") + b"prompt\0" + data + bytes(4)
    (env.made / "clip_00001.png").write_bytes(b"\x89PNG\r\n\x1a\n" + chunk + struct.pack(">I4s", 0, b"IDAT"))
    (env.made / "clip_00001-audio.mp4").write_bytes(b"with sound")
    dropped = touch(env.p / "refs/_inbox/mine.mp4", "")
    dropped.write_bytes(b"with sound")  # the same video, dropped as a file: its graph lies beside ComfyUI's own
    r = env.go("bring", dropped, "--move")
    assert r.facts == {"take": 1, "prompt": "Other words.", "known": True} and not dropped.exists()
    t, = env.takes()
    assert t["made_with"]["prompt"] is None and t["made_with"]["own_prompt"] == "jobs/j1/take_1_prompt.txt"
    assert (env.p / "jobs/j1/take_1_prompt.txt").read_text(encoding="utf-8") == "Other words.\n"
    assert not [x for x in fp.facts_drift(t["made_with"], t["made_with"] | {"prompt": {"v": "v001", "sha1": "x"}}, "it")]
    assert run_words(env) != "Other words."


def test_a_file_that_says_nothing_of_itself_claims_no_prompt(env):
    f = env.tmp / "from elsewhere.MOV"
    f.write_bytes(b"a video")
    r = env.go("bring", f)
    assert r.facts == {"take": 1, "prompt": None, "known": False} and f.is_file()
    t, = env.takes()
    assert t["path"] == "jobs/j1/take_1.mov" and t["made_with"]["prompt"] is None and "not in the file" in t["notes"][0]["text"]


def test_what_is_no_video_is_refused_and_leaves_nothing(env):
    bad = env.tmp / "words.mp4"
    bad.write_bytes(b"words")
    before = sorted(x.name for x in (env.p / "jobs/j1").iterdir())
    for f, why in ((bad, "does not read as a video"), (env.tmp / "gone.mp4", "not there any more"), (env.words, "a version is a video file")):
        r = env.go("bring", f)
        assert r.code == 1 and why in r.said
    assert env.takes() == [] and sorted(x.name for x in (env.p / "jobs/j1").iterdir()) == before


def test_the_workflow_as_a_file_is_the_same_and_leaves_comfyui_and_the_world_as_they_were(env, monkeypatch):
    led = load(env.p)
    led["scenes"][0]["jobs"][0]["h3"]["seed"] = 5  # else another each time
    (env.p / "production.json").write_text(json.dumps(led), encoding="utf-8")
    there = {f: f.read_bytes() for f in env.p.rglob("*") if f.is_file()}
    to = env.tmp / "w.json"
    r = env.go("workflow", to)
    assert r.code == 0, r.said
    assert (env.comfy.uploads, env.comfy.saved, env.comfy.graphs) == ({}, {}, [])
    assert {f: f.read_bytes() for f in env.p.rglob("*") if f.is_file()} == there
    kept = json.loads(to.read_text(encoding="utf-8"))
    assert wp(env.p, "j1")[1] == [] and env.go("export").code == 0
    (put,), (picture,) = env.comfy.saved.values(), env.comfy.uploads
    assert kept["nodes"][:-1] == put["nodes"][:-1] and kept["links"] == put["links"]  # the note alone differs: which files it loads
    assert f"- {picture}: refs/first.png" in kept["nodes"][-1]["widgets_values"][0]
    monkeypatch.setenv("COMFY_URL", "http://127.0.0.1:9")
    assert "error: ComfyUI does not answer" in env.go("workflow", to).said


def test_the_desk_gives_the_workflow_as_a_file_and_says_why_it_cannot(env, monkeypatch):
    (env.tmp / "desk").mkdir()
    d = Desk(env.tmp / "desk", run_options={"comfy": env.comfy.url})
    try:
        add_job(d.alpha, "h1", h3="t2v", clip=False)
        add_job(d.alpha, "h2", h3="t2v", clip=False, prompt=False)
        add_job(d.alpha, "h3", h3={"continuity": "chain"}, clip=False)
        get = lambda job: d.get(f"/api/projects/alpha/jobs/{job}/workflow")  # noqa: E731
        status, wf, headers = get("h1")
        assert status == 200 and headers["content-disposition"] == 'attachment; filename="alpha_h1_h3_workflow.json"'
        assert "Prompt" in str(wf["nodes"]) and wf["nodes"][-1]["title"] == comfy_hand.NOTE_TITLE
        assert (env.comfy.saved, env.comfy.graphs) == ({}, []) and not (d.alpha / "jobs/h1/package.json").exists()
        for job, why in (("j_a", "This take is not on H3, and only an H3 take has a ComfyUI workflow."), ("h2", "This take has no prompt yet."),
                         ("h3", "This take is a chain of parts, which only the desk can generate: there is no one workflow of it.")):
            status, out, _ = get(job)
            assert (status, out["error"]) == (409, why)
        assert get("none")[0] == 404 and get("%681")[0] == 404 and d.get("/api/projects/nowhere/jobs/h1/workflow")[0] == 404
        assert d.get("/api/projects/alpha/jobs/h1/workflow", headers={"Host": "evil.example"})[0] in (400, 403, 421)
        env.comfy.offers["UNETLoader"]["input"]["required"]["unet_name"] = [["other.safetensors"]]
        status, out, _ = get("h1")
        assert status == 409 and out["error"].startswith("ComfyUI has no ") and "Traceback" not in out["error"]
        other = StillComfy()  # it runs, and answers 404 to what the workflow asks first
        d.app.paid.comfy = other.url
        status, out, _ = get("h1")
        other.close()
        assert (status, out["error"]) == (409, "ComfyUI is running but did not answer what the workflow needs. Check that it is the ComfyUI with the H3 nodes.")
    finally:
        d.close()
