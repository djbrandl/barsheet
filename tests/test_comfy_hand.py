"""An H3 run made by hand in ComfyUI (scripts/film_production/comfy_hand.py): the workflow it puts there, the videos it finds,
and the take one becomes. A stand-in renderer builds a small graph; a stand-in ComfyUI on this PC keeps what is saved."""
from __future__ import annotations

import json
import struct
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import comfy_hand, fp, h3_sounds, targets  # noqa: E402
from test_targets import add_chain, add_job, build, load, touch, wp  # noqa: E402

STUDIO = '''import os, sys
from pathlib import Path
class ComfyUI:
    def upload(self, f, name):
        return name
def _upload_name(f, prefix):
    return f"{prefix}__{Path(f).name}"
def run_graph(c, nodes, save_id, out, label, timeout):
    raise SystemExit("this would have queued it")
def main():
    a = sys.argv[1:]
    if os.environ.get("STUDIO_BREAKS"):
        raise SystemExit("no such model")
    def n(kind, title, **inputs):
        return {"class_type": kind, "inputs": inputs, "_meta": {"title": title}}
    words = Path(a[a.index("--prompt-file") + 1]).read_text(encoding="utf-8").strip()
    run_graph(ComfyUI(), {
        "1": n("UNETLoader", "Load H3", unet_name="h3.safetensors"),
        "2": n("LoadImage", "Picture 1", image="one.png"),
        "3": n("MiniMaxH3ReferenceToVideo", "Prompt", clip=["1", 0], prompt=words, width=1344, height=768, length=124,
               **{"ref_images.ref_image_0": ["2", 0]}),
        "4": n("RandomNoise", "Seed", noise_seed=7),
        "5": n("VHS_VideoCombine", "Save Clip", images=["3", 0], noise=["4", 0], filename_prefix="h3_studio/clip", crf=17),
    }, "5", None, "x", 1)
'''
OFFERS = {
    "UNETLoader": {"input": {"required": {"unet_name": [["h3.safetensors"]]}}, "output": ["MODEL"], "output_name": ["MODEL"]},
    "LoadImage": {"input": {"required": {"image": [["one.png"], {"image_upload": True}]}}, "output": ["IMAGE", "MASK"]},
    "MiniMaxH3ReferenceToVideo": {
        "input": {"required": {"clip": ["MODEL", {}], "prompt": ["STRING", {"multiline": True}], "width": ["INT", {}],
                               "height": ["INT", {}], "length": ["INT", {}], "size": ["COMBO", {"default": "match"}]},
                  "optional": {"vae": ["VAE", {}], "ref_images": ["COMFY_AUTOGROW_V3", {"template": {
                      "input": {"required": {"ref_image": ["IMAGE", {}]}}, "prefix": "ref_image_", "min": 0, "max": 9}}],
                      "ref_audios": ["COMFY_AUTOGROW_V3", {"template": {
                          "input": {"required": {"ref_audio": ["AUDIO", {}]}}, "prefix": "ref_audio_", "min": 0, "max": 3}}]}},
        "input_order": {"required": ["clip", "prompt", "width", "height", "length", "size"], "optional": ["vae", "ref_images", "ref_audios"]},
        "output": ["IMAGE"], "output_name": ["video"]},
    "LoadAudio": {"input": {"required": {"audio": [["a.wav"], {"audio_upload": True}]}}, "output": ["AUDIO"]},
    "RandomNoise": {"input": {"required": {"noise_seed": ["INT", {"control_after_generate": True}]}}, "output": ["NOISE"]},
    "VHS_VideoCombine": {"input": {"required": {"images": ["IMAGE"], "noise": ["NOISE"], "filename_prefix": ["STRING", {}]}},
                         "output": ["VHS_FILENAMES"]},
}


class ComfyUI:
    def __init__(self):
        self.saved, self.asked, owner = {}, [], self

        class H(BaseHTTPRequestHandler):
            def answer(self, code, x):
                body = json.dumps(x).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.answer(200, OFFERS if self.path == "/object_info" else {"queue_running": [], "queue_pending": []})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                owner.asked.append(self.path)
                at, _, how = self.path.partition("?")
                if not at.startswith("/userdata/") or how != "overwrite=false":
                    return self.answer(405, {})
                name = urllib.parse.unquote(at[len("/userdata/"):])
                if name in owner.saved:
                    return self.answer(409, {})
                owner.saved[name] = json.loads(body)
                self.answer(200, name)

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def env(tmp_path, monkeypatch, capsys):
    p = build(tmp_path)
    add_job(p, "j1", refs=[("r001", "first")])
    assert wp(p, "j1")[1] == []
    probe = touch(tmp_path / "ffprobe.py", "import json, sys\nraw = open(sys.argv[-1], 'rb').read()\n"
                  "tags = {'prompt': json.dumps(raw[5:].decode())} if raw[:5] == b'GRAPH' else {}\n"
                  "print(json.dumps({'format': {'tags': tags}, 'streams': [] if raw == b'words' else [{'codec_type': 'video'}]}))\n")
    for k in ("FILM_DESK_PANEL", "STUDIO_BREAKS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FILM_FFPROBE", str(probe))
    monkeypatch.setenv("FILM_H3_STUDIO", str(touch(tmp_path / "studio.py", STUDIO)))
    comfy = ComfyUI()
    monkeypatch.setenv("COMFY_URL", comfy.url)
    out = tmp_path / "output"

    def go(*act, job="j1"):
        code = comfy_hand.main([str(p / "jobs" / job), *map(str, act), "--output", str(out)])
        said = capsys.readouterr()
        facts = next((json.loads(x[7:]) for x in said.out.splitlines() if x.startswith("facts: ")), None)
        return SimpleNamespace(code=code, facts=facts, said=said.out + said.err)

    yield SimpleNamespace(p=p, comfy=comfy, go=go, made=out / "barsheet" / p.name / "j1", tmp=tmp_path,
                          takes=lambda: load(p)["scenes"][0]["jobs"][0]["takes"],
                          words=(p / "jobs/j1/prompt.txt"))
    comfy.srv.shutdown()
    comfy.srv.server_close()


def graph(words: str, **more) -> str:
    n = {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": {"prompt": words, "width": 1344, "height": 768, "length": 90}}
    return json.dumps({"3": n, "4": {"class_type": "RandomNoise", "inputs": {"noise_seed": 99}}, **more})


def run_words(e) -> str:
    L = fp.Ledger(str(e.p)).load()
    sc = fp.find_scene(L.data, "s01")
    pkg, _ = targets.compile(L, sc, sc["jobs"][0])
    return fp.abs_path(L, pkg["prompt"]["path"]).read_text(encoding="utf-8").strip()


def test_the_workflow_is_the_graph_the_desk_would_run_and_nothing_is_queued(env):
    r = env.go("export")
    assert r.code == 0, r.said
    assert set(x.split("?")[0].split("/")[1] for x in env.comfy.asked) == {"userdata"}
    (name, wf), = env.comfy.saved.items()
    assert name == "workflows/" + "/".join([*r.facts["folder"], r.facts["name"]]) + ".json"
    by = {n["id"]: n for n in wf["nodes"]}
    into = {(link[3], by[link[3]]["inputs"][link[4]]["name"]): (link[1], link[2]) for link in wf["links"]}
    assert into == {(3, "clip"): (1, 0), (3, "ref_images.ref_image_0"): (2, 0), (5, "images"): (3, 0), (5, "noise"): (4, 0)}
    for ident, src, out, dst, at, kind in wf["links"]:
        assert ident in by[src]["outputs"][out]["links"] and by[dst]["inputs"][at]["link"] == ident
        assert by[src]["outputs"][out]["type"] == kind == by[dst]["inputs"][at]["type"]
    assert by[3]["widgets_values"] == [run_words(env), 1344, 768, 124, "match"]
    assert [x["name"] for x in by[3]["inputs"]] == ["clip", "vae", "ref_images.ref_image_0", "ref_images.ref_image_1", "ref_audios.ref_audio_0"]
    assert by[2]["widgets_values"] == ["one.png", "image"] and by[4]["widgets_values"] == [7, "fixed"]
    assert by[5]["widgets_values"] == {"filename_prefix": f"barsheet/{env.p.name}/j1/clip", "crf": 17}
    assert len({tuple(n["pos"]) for n in wf["nodes"]}) == len(wf["nodes"])
    assert env.takes() == []


def test_the_sounds_a_run_sends_are_wired_into_its_graph(env):
    add_job(env.p, "j2", h3="ref2v", refs=[("r002", "character"), ("r009", "voice"), ("r008", "sound")])
    assert wp(env.p, "j2")[1] == []
    r = env.go("export", job="j2")
    assert r.code == 0, r.said
    (_, wf), = env.comfy.saved.items()
    by = {n["id"]: n for n in wf["nodes"]}
    into = {by[x[3]]["inputs"][x[4]]["name"]: by[x[1]] for x in wf["links"] if x[3] == 3}
    assert [(into[f"ref_audios.ref_audio_{i}"]["title"], into[f"ref_audios.ref_audio_{i}"]["widgets_values"][0]) for i in (0, 1)] == \
        [("Audio 1", "h3s_v1__voice.mp3"), ("Audio 2", "h3s_v2__sfx.wav")]


def test_a_line_held_at_its_moment_stands_between_the_pictures_and_all_that_read_them():
    c = SimpleNamespace(upload=lambda f, name: name)
    m = SimpleNamespace(_upload_name=lambda f, prefix: prefix)
    nodes = {"7": {"class_type": "VAELoader", "inputs": {}}, "9": {"class_type": h3_sounds.NODE, "inputs": {"audio_vae": ["7", 0]}},
             "10": {"class_type": "BasicGuider", "inputs": {"conditioning": ["9", 0]}}, "11": {"class_type": "Sampler", "inputs": {"latent_image": ["9", 1]}}}
    own, refs, pins = h3_sounds.split(["video", "--ref", "a.png", "--pin-audio", "C:/x/a@b.wav@36+1.5", "--ref-audio", "v.wav", "--pin-audio", "d.wav@60+2"])
    assert (own, refs) == (["video", "--ref", "a.png"], ["v.wav"])
    h3_sounds.join(m, c, nodes, refs, pins)
    second = nodes[nodes["10"]["inputs"]["conditioning"][0]]
    first = nodes[second["inputs"]["positive"][0]]
    assert (first["inputs"]["frame_idx"], second["inputs"]["frame_idx"], first["inputs"]["positive"], first["inputs"]["latent"]) == (36, 60, ["9", 0], ["9", 1])
    assert nodes[first["inputs"]["audio"][0]]["inputs"]["duration"] == 1.5 and nodes["11"]["inputs"]["latent_image"] == ["9", 1]
    assert nodes["9"]["inputs"]["ref_audios.ref_audio_0"] == ["12", 0]
    with pytest.raises(SystemExit):
        h3_sounds.join(m, c, {"1": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {}}}, [], pins)


def test_a_second_export_stands_beside_the_first(env):
    first, second = env.go("export").facts["name"], env.go("export").facts["name"]
    assert second == f"{first} (2)" and len(env.comfy.saved) == 2


def test_export_says_why_it_cannot(env, monkeypatch):
    monkeypatch.setenv("STUDIO_BREAKS", "1")
    r = env.go("export")
    assert r.code == 1 and "error: the renderer made no graph of this run" in r.said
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
    r = env.go("bring", rows[0]["path"])
    assert r.code == 0 and r.facts == {"take": 1, "prompt": None, "known": True}, r.said
    t, = env.takes()
    assert (t["verdict"], t["usd"], t["target"], t["path"]) == ("pending", 0, "h3", "jobs/j1/take_1.mp4")
    assert t["made_with"]["by_hand"] and t["made_with"]["prompt"]["v"]
    assert "seed 99" in t["notes"][0]["text"] and "frames 90 (the run says" in t["notes"][0]["text"]
    assert env.go("found").facts["videos"] == [] and (env.made / "clip_00001-audio.mp4").is_file()  # ComfyUI's own file stays
    assert "is Take 1 of this run already" in env.go("bring", rows[0]["path"]).said and len(env.takes()) == 1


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
    for f, why in ((bad, "does not read as a video"), (env.tmp / "gone.mp4", "not there any more"), (env.words, "a take is a video file")):
        r = env.go("bring", f)
        assert r.code == 1 and why in r.said
    assert env.takes() == [] and sorted(x.name for x in (env.p / "jobs/j1").iterdir()) == before
