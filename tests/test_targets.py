"""Tests for scripts/film_production/targets.py: the target registry, compile and write_package.

Temp projects only (built with fp.py, then the v4 job fields written into the ledger dict). Nothing runs, nothing is
sent, nothing under projects/ is touched.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import sys
import zlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from film_production import fp, targets  # noqa: E402


# --------------------------------------------------------------------------- fixtures
def touch(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def png(w: int, h: int) -> bytes:
    """A PNG whose header chunks carry real CRCs (PIL opens it and reads its size)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b""))


def jpeg(w: int, h: int) -> bytes:
    return (b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\0" + b"\0" * 9
            + b"\xff\xc0" + struct.pack(">H", 17) + b"\x08" + struct.pack(">HH", h, w) + b"\0" * 12)


LIB = [("r001", "refs/first.png", "image"), ("r002", "refs/hero.png", "image"), ("r003", "refs/last.png", "image"),
       ("r004", "refs/song.wav", "audio"), ("r005", "refs/guide.mp4", "video"), ("r006", "refs/notes.md", "text"),
       ("r007", "refs/tall.png", "image"), ("r008", "refs/sfx.wav", "audio"), ("r009", "refs/voice.mp3", "audio"),
       ("r010", "refs/p1.png", "image"), ("r011", "refs/p2.png", "image"), ("r012", "refs/p3.png", "image"),
       ("r013", "refs/p4.jpg", "image")]


def lib_bytes(rid: str, rel: str) -> bytes:
    if rel.endswith(".jpg"):
        return jpeg(512, 1024)
    if rel.startswith("refs/p"):
        return png(512, 1024)
    if "tall" in rel:
        return png(1024, 1536)
    return png(1344, 768) if rel.endswith(".png") else (rid * 10).encode()


def build(root: Path, name: str = "alpha") -> Path:
    """One scene s01 with an approved blockout v1, a library of nine entries and no jobs."""
    p = root / name
    assert fp.main(["init", str(p), "--title", name.title(), "--bpm", "120", "--length", "30"]) in (0, None)
    assert fp.main(["scene", str(p), "add", "s01", "--name", "One", "--purpose", "meet"]) in (0, None)
    touch(p / "blockout/s01/guide_v001.mp4", bytes(range(256)) * 8)
    for rid, rel, kind in LIB:
        touch(p / rel, lib_bytes(rid, rel))
    led = load(p)
    led["library"] = [{"id": rid, "path": rel, "kind": kind, "tags": ["character"] if rid == "r002" else [],
                       "about": f"entry {rid}", "cast": [], "locations": [], "scenes": ["s01"],
                       "sha1": fp.facts(p / rel)[0], "bytes": (p / rel).stat().st_size, "date": "2026-12-20"}
                      for rid, rel, kind in LIB]
    sc = led["scenes"][0]
    sc["artifacts"]["blockout"] = {"current": "v1", "versions": [
        {"v": "v1", "path": "blockout/s01/guide_v001.mp4", "note": "", "date": "2026-12-01T00:00:00Z",
         "verdict": "approved", "sha1": fp.facts(p / "blockout/s01/guide_v001.mp4")[0]}]}
    save(p, led)
    return p


def load(p: Path) -> dict:
    return json.loads((p / "production.json").read_text(encoding="utf-8"))


def save(p: Path, led: dict) -> None:
    (p / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")


def add_job(p: Path, jid: str, *, target="h3", route=None, duration=5, refs=(), h3="i2v", prompt=True, clip=True,
            grade="draft", **extra) -> None:
    """A job with a registered prompt v1 and a clip from the approved blockout v1, plus the v4 fields given."""
    led = load(p)
    job = {"id": jid, "shots": [], "route": route, "duration_s": duration, "prompt": {"current": None, "versions": []},
           "inputs": {"video": None, "images": 0, "audio": 0}, "takes": []}
    if target is not None:
        job["target"] = target
    if grade is not None:
        job["grade"] = grade
    job["refs"] = [{"ref": r, "role": role, "at_s": at} for r, role, at in
                   ((x if len(x) == 3 else (*x, None)) for x in refs)]
    if h3 is not None:
        job["h3"] = ({"mode": h3, "width": 1344, "height": 768, "final": False, "continuity": None,
                      "context_from": None, "segments": None} if isinstance(h3, str) else h3)
    if prompt:
        f = touch(p / f"jobs/{jid}/prompt.txt", "A door opens.\n")
        job["prompt"] = {"current": "v1", "versions": [
            {"v": "v1", "path": f"jobs/{jid}/prompt.txt", "note": "", "date": "2026-12-20T00:00:00Z",
             "verdict": "pending", "sha1": fp.facts(f)[0], "bytes": f.stat().st_size}]}
    if clip:
        c = touch(p / f"jobs/{jid}/clip.mp4", bytes(range(200)))
        job["clip"] = {"path": f"jobs/{jid}/clip.mp4", "blockout": "v1", "sha1": fp.facts(c)[0],
                       "bytes": c.stat().st_size}
        job["inputs"]["video"] = f"jobs/{jid}/clip.mp4"
    job.update(extra)
    led["scenes"][0]["jobs"].append(job)
    save(p, led)


def comp(p: Path, jid: str):
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    job = next(j for j in sc["jobs"] if j["id"] == jid)
    return targets.compile(L, sc, job)


def wp(p: Path, jid: str):
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    return targets.write_package(L, sc, next(j for j in sc["jobs"] if j["id"] == jid))


def has(problems: list[str], text: str) -> bool:
    return any(text in x for x in problems)


@pytest.fixture
def proj(tmp_path):
    return build(tmp_path)


# --------------------------------------------------------------------------- registry
def test_registry_shape():
    assert set(targets.TARGETS) == {"seedance", "h3"}
    assert targets.TARGETS["seedance"]["kind"] == "paid" and targets.TARGETS["seedance"]["needs_guide"] is False
    assert targets.TARGETS["h3"]["kind"] == "local" and targets.TARGETS["h3"]["needs_guide"] is False
    assert targets.TARGETS["h3"]["max_single_s"] == 15
    assert targets.TARGETS["h3"]["runner"] == "scripts/film_production/h3_run.py"
    for t in targets.TARGETS.values():
        assert (REPO / t["runner"]).is_file()


def test_h3_frames_follow_the_17k_plus_5_snap():
    assert targets.h3_frames(5) == 124
    assert targets.h3_frames(0.1) == 5
    assert all((targets.h3_frames(d) - 5) % 17 == 0 for d in (1, 2.5, 7, 15))


# --------------------------------------------------------------------------- h3
def test_h3_i2v_compiles_with_no_problem(proj):
    add_job(proj, "j1", refs=[("r001", "first")])
    pkg, problems = comp(proj, "j1")
    assert problems == []
    assert pkg["schema"] == "film_package/v1" and pkg["target"] == "h3" and pkg["grade"] == "draft"
    assert pkg["project"] == "alpha" and pkg["scene"] == "s01" and pkg["job"] == "j1" and pkg["duration_s"] == 5
    assert pkg["prompt"]["v"] == "v1" and pkg["prompt"]["sha1"] == fp.facts(proj / "jobs/j1/prompt.txt")[0]
    h3 = pkg["h3"]
    assert (h3["mode"], h3["width"], h3["height"], h3["frames"], h3["steps"], h3["final"]) == \
        ("i2v", 1344, 768, 124, 10, False)
    args = h3["args"]
    assert args[args.index("--first") + 1] == str(proj / "refs/first.png")
    assert args[args.index("--prompt-file") + 1] == str(proj / "jobs/j1/prompt.txt")
    assert args[args.index("--duration") + 1] == "5" and "--final" not in args
    assert pkg["continuity"] == {"mode": "none", "context_from": None, "segments": None, "built": True}
    assert pkg["refs"][0] == {"id": "r001", "path": "refs/first.png", "role": "first", "tags": [],
                              "about": "entry r001", "label": "first", "at_s": None,
                              "sha1": fp.facts(proj / "refs/first.png")[0]}
    assert pkg["guide"] is None and pkg["audio"] == [] and pkg["problems"] == []


def test_h3_fl2v_anchor_audio_final_args(proj):
    add_job(proj, "j1", refs=[("r001", "first"), ("r003", "last"), ("r002", "anchor", 2.5), ("r004", "music")],
            h3={"mode": "fl2v", "width": 1350, "height": 770, "final": True, "continuity": "none"})
    pkg, problems = comp(proj, "j1")
    assert problems == []
    a = pkg["h3"]["args"]
    assert a[a.index("--last") + 1] == str(proj / "refs/last.png")
    assert a[a.index("--anchor") + 1] == f"{proj / 'refs/hero.png'}@60"
    assert a[a.index("--audio") + 1] == str(proj / "refs/song.wav")
    assert "--final" in a and pkg["h3"]["steps"] == 20
    assert (pkg["h3"]["width"], pkg["h3"]["height"]) == (1344, 768)  # the /32 snap h3_studio applies
    assert [r["label"] for r in pkg["refs"]] == ["first", "last", "anchor@f60", "soundtrack"]
    assert pkg["audio"][0]["id"] == "r004"


def test_h3_ref2v_pictures_in_order(proj):
    add_job(proj, "j1", refs=[("r002", "character"), ("r001", "location")], h3="ref2v")
    pkg, problems = comp(proj, "j1")
    assert problems == []
    a = pkg["h3"]["args"]
    assert [a[i + 1] for i, x in enumerate(a) if x == "--ref"] == [str(proj / "refs/hero.png"),
                                                                 str(proj / "refs/first.png")]
    assert [r["label"] for r in pkg["refs"]] == ["Picture 1", "Picture 2"]


def test_h3_t2v_defaults_size_when_unset(proj):
    add_job(proj, "j1", h3={"mode": "t2v"})
    pkg, problems = comp(proj, "j1")
    assert problems == [] and (pkg["h3"]["width"], pkg["h3"]["height"]) == (1344, 768)


@pytest.mark.parametrize("kw, text", [
    (dict(prompt=False), "no prompt version yet"),
    (dict(h3=None), "H3 has not been told how to use this job's pictures: it works from the prompt alone, from a first picture, "
                    "from a first and a last picture or from reference pictures ("),
    (dict(h3="fl2v", refs=[("r001", "first")]), "H3 is set to work from a first and a last picture: it needs one of each"),
    (dict(h3="i2v"), "H3 is set to work from a first picture: it needs one first picture"),
    (dict(h3="t2v", refs=[("r001", "first")]), "H3 is set to work from the prompt alone, so the first and last pictures would not be sent"),
    (dict(h3="ref2v"), "H3 is set to work from reference pictures: it needs at least one"),
    (dict(h3="ref2v", refs=[("r002", "character"), ("r001", "anchor", 1)]), "it then takes no first or last picture, none held at a set time"),
    (dict(refs=[("r001", "first"), ("r002", "character")]), "so its reference pictures would not be sent (r002)"),
    (dict(h3={"mode": "warp"}), "warp is none of them"),
    (dict(h3={"mode": "t2v", "width": 16, "height": 16}), "the H3 size 16x16 is too small: at least 32 px a side"),
    (dict(refs=[("r001", "first")], duration=22), "22 s is too long for one H3 take, which is 15 s at most"),
    (dict(refs=[("r001", "first")], duration=None), "this job has no length yet"),
    (dict(refs=[("r001", "first"), ("r002", "anchor")]), "r002 is held at a set time, and no time is set"),
    (dict(refs=[("r001", "first"), ("r002", "anchor", 9)]), "r002 is held at 9 s, past the end of the take (frame 216 of 0..123"),
    (dict(refs=[("r001", "first"), ("r004", "music"), ("r008", "sound")]), "H3 takes one soundtrack: r004 and r008 are all sound"),
    (dict(refs=[("r001", "first"), ("r005", "guide")]), "H3 takes no guide video: r005 would not be sent"),
    (dict(refs=[("r001", "first"), ("r009", "voice")]), "takes no voice reference"),
    (dict(refs=[("r001", "first"), ("r002", "panel")]), "r002 is a panel, which only a chained take uses"),
    (dict(refs=[("r004", "first")]), "role first needs an image"),
    (dict(refs=[("r001", "first"), ("r006", "prop")]), "role prop needs an image"),
    (dict(refs=[("r001", "first"), ("r002", "hero")]), "unknown role 'hero'"),
    (dict(refs=[("r999", "first")]), "r999 is not in the project library"),
    (dict(refs=[("r007", "first")]), "H3 would stretch the picture"),
    (dict(target=None, route="fal-kling"), "this job is aimed at no model"),
])
def test_h3_problem_sentences(proj, kw, text):
    add_job(proj, "j1", **kw)
    pkg, problems = comp(proj, "j1")
    assert has(problems, text), problems
    assert pkg["problems"] == problems


def test_prompt_changed_on_disk(proj):
    add_job(proj, "j1", refs=[("r001", "first")])
    touch(proj / "jobs/j1/prompt.txt", "A door closes.\n")
    _, problems = comp(proj, "j1")
    assert has(problems, "prompt v1 (jobs/j1/prompt.txt) changed on disk since it was registered")


def test_missing_library_file(proj):
    add_job(proj, "j1", refs=[("r001", "first")])
    (proj / "refs/first.png").unlink()
    _, problems = comp(proj, "j1")
    assert has(problems, "r001 is missing on disk: refs/first.png")


def test_continuity_context_is_reported_not_built(proj):
    add_job(proj, "j1", refs=[("r001", "first")],
            h3={"mode": "i2v", "continuity": "context", "context_from": "j0/1"})
    pkg, problems = comp(proj, "j1")
    assert has(problems, "the take this job carries on from does not exist: j0/1")
    assert has(problems, "carrying on from an earlier take's frames is not built: H3 takes stills only")
    assert has(problems, "make it one chained job") and has(problems, "--continuity chain")
    assert pkg["continuity"]["built"] is False


def test_context_from_an_existing_take_passes_that_check(proj):
    add_job(proj, "j0", refs=[("r001", "first")], takes=[{"n": 1, "path": "jobs/j0/take_1.mp4", "verdict": "pending"}])
    add_job(proj, "j1", refs=[("r001", "first")], h3={"mode": "i2v", "context_from": "j0/1"})
    _, problems = comp(proj, "j1")
    assert problems == []


def test_continuity_defaults_to_the_scene_motion(proj):
    led = load(proj)
    led["scenes"][0]["motion"] = {"mode": "chain", "note": ""}
    save(proj, led)
    add_job(proj, "j1", refs=[("r001", "first")])
    pkg, problems = comp(proj, "j1")
    assert pkg["continuity"]["mode"] == "chain" and has(problems, "a chain has 2 to 6 segments")


def test_compile_never_raises_on_a_bad_model(proj):
    add_job(proj, "j1", refs=[], h3={"mode": "i2v", "width": "abc", "height": None}, duration="x",
            prompt=False, clip=False)
    led = load(proj)
    led["scenes"][0]["jobs"][0]["refs"] = [{}, {"ref": "r001"}]
    save(proj, led)
    pkg, problems = comp(proj, "j1")
    assert problems and pkg["problems"] == problems


# --------------------------------------------------------------------------- seedance
def test_seedance_model_driven_compiles_with_labels_and_job_json(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None,
            refs=[("r002", "character"), ("r001", "location"), ("r005", "guide"), ("r009", "voice")])
    pkg, problems = comp(proj, "j1")
    assert problems == []
    assert [r["label"] for r in pkg["refs"]] == ["image_1", "image_2", "video_2", "audio_1"]
    assert pkg["guide"]["label"] == "video_1" and pkg["guide"]["source"] == "clip"
    assert pkg["audio"][0]["label"] == "audio_1" and pkg["h3"] is None
    jj = pkg["job_json"]
    assert jj["by"] == "model"
    spec = jj["spec"]
    assert spec["route"] == "fal-seedance" and spec["model"] == "seedance-2.5"
    assert spec["fal_model"] == "bytedance/seedance-2.5/us/reference-to-video"
    inp = spec["inputs"]
    assert inp["prompt_file"] == "prompt.txt" and inp["duration"] == 5 and inp["resolution"] == "720p"
    assert inp["reference_images"] == ["../../refs/hero.png", "../../refs/first.png"]
    assert inp["reference_videos"] == ["clip.mp4", "../../refs/guide.mp4"]
    assert inp["reference_audios"] == ["../../refs/voice.mp3"]
    assert spec["price"]["billed_seconds"] == 10 and spec["price"]["usd"] == round(10 * 0.2838, 2)
    assert spec["written_by"] == targets.WRITTEN_BY


def test_v3_job_reads_with_safe_defaults(proj):
    add_job(proj, "j1", target=None, grade=None, route="fal-seedance", h3=None)
    led = load(proj)
    jb = led["scenes"][0]["jobs"][0]
    del jb["refs"]
    save(proj, led)
    touch(proj / "jobs/j1/job.json", json.dumps({"route": "fal-seedance", "inputs": {}}))
    pkg, problems = comp(proj, "j1")
    assert (pkg["target"], pkg["grade"], pkg["refs"], pkg["h3"]) == ("seedance", "final", [], None)
    assert problems == [] and pkg["job_json"]["by"] == "hand"


def test_seedance_with_no_guide_video_compiles_at_the_runners_no_video_price(proj):
    """A job with no guide (no clip, no guide ref) is a valid Seedance job: no video goes in job.json, the price is
    the runner's no-video rule (output seconds at the no-video rate), and the package's guide is None."""
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, clip=False, refs=[("r002", "character")])
    pkg, problems = comp(proj, "j1")
    assert problems == [] and pkg["guide"] is None
    spec = pkg["job_json"]["spec"]
    assert spec["inputs"]["reference_videos"] == []
    assert spec["price"]["billed_seconds"] == 5 and spec["price"]["rate_per_s"] == targets.SEEDANCE_RATE_720P_NO_VIDEO
    assert spec["price"]["usd"] == round(5 * 0.4730, 2)
    paths, problems = wp(proj, "j1")
    assert problems == [] and (proj / "jobs/j1/job.json").is_file()


@pytest.mark.parametrize("kw, text", [
    (dict(refs=[("r002", "character"), ("r001", "first")]), "Seedance does not take a first picture"),
    (dict(duration=3.5), "a Seedance take is 4 to 30 seconds long, in whole seconds: this job is"),
    (dict(duration=31), "a Seedance take is 4 to 30 seconds long, in whole seconds: this job is"),
    (dict(route="fal-kling", target="seedance"), "Seedance runs over the route fal-seedance: this job's route is fal-kling"),
    (dict(refs=[]), "needs at least one reference picture"),
    (dict(refs=[("r004", "guide")]), "role guide needs a video"),
    (dict(prompt=False), "no prompt version yet"),
])
def test_seedance_problem_sentences(proj, kw, text):
    base = dict(target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")])
    base.update(kw)
    add_job(proj, "j1", **base)
    _, problems = comp(proj, "j1")
    assert has(problems, text), problems


def test_seedance_changed_clip(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")])
    touch(proj / "jobs/j1/clip.mp4", b"other")
    _, problems = comp(proj, "j1")
    assert has(problems, "the job clip jobs/j1/clip.mp4 changed since the job was made")


def test_seedance_hand_written_job_json_with_refs_is_a_problem(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")])
    touch(proj / "jobs/j1/job.json", json.dumps({"route": "fal-seedance", "inputs": {}}))
    pkg, problems = comp(proj, "j1")
    assert pkg["job_json"]["by"] == "hand"
    assert has(problems, "a paid take sends the files that jobs/j1/job.json, written by hand, names")


# --------------------------------------------------------------------------- write_package
def test_write_package_h3_writes_package_only(proj):
    add_job(proj, "j1", refs=[("r001", "first")])
    paths, problems = wp(proj, "j1")
    assert problems == [] and paths == [fp.posix(proj / "jobs/j1/package.json")]
    pkg = json.loads((proj / "jobs/j1/package.json").read_text(encoding="utf-8"))
    assert pkg["target"] == "h3" and pkg["h3"]["mode"] == "i2v"
    assert not (proj / "jobs/j1/job.json").exists()
    assert not list((proj / "jobs/j1").glob("*.tmp"))


def test_write_package_seedance_writes_and_rewrites_its_own_job_json(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")])
    paths, problems = wp(proj, "j1")
    assert problems == [] and fp.posix(proj / "jobs/j1/job.json") in paths
    spec = json.loads((proj / "jobs/j1/job.json").read_text(encoding="utf-8"))
    assert spec["written_by"] == targets.WRITTEN_BY and spec["inputs"]["duration"] == 5
    led = load(proj)
    led["scenes"][0]["jobs"][0]["duration_s"] = 6
    save(proj, led)
    paths, problems = wp(proj, "j1")
    assert problems == [] and json.loads((proj / "jobs/j1/job.json").read_text(encoding="utf-8"))["inputs"]["duration"] == 6


def test_write_package_never_changes_a_hand_written_job_json(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, refs=[])
    raw = json.dumps({"route": "fal-seedance", "inputs": {"duration": 9}}, indent=1).encode()
    touch(proj / "jobs/j1/job.json", raw)
    paths, problems = wp(proj, "j1")
    assert problems == [] and paths == [fp.posix(proj / "jobs/j1/package.json")]
    assert (proj / "jobs/j1/job.json").read_bytes() == raw
    pkg = json.loads((proj / "jobs/j1/package.json").read_text(encoding="utf-8"))
    assert pkg["job_json"]["by"] == "hand" and "leaves it as it is" in pkg["job_json"]["note"]
    led = load(proj)  # refs added later: still left as it is, and the package names the conflict
    led["scenes"][0]["jobs"][0]["refs"] = [{"ref": "r002", "role": "character", "at_s": None}]
    save(proj, led)
    _, problems = wp(proj, "j1")
    assert (proj / "jobs/j1/job.json").read_bytes() == raw and has(problems, "written by hand")


def test_write_package_with_problems_writes_no_job_json(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")], duration=3)
    paths, problems = wp(proj, "j1")
    assert problems and paths == [fp.posix(proj / "jobs/j1/package.json")]
    assert not (proj / "jobs/j1/job.json").exists()
    pkg = json.loads((proj / "jobs/j1/package.json").read_text(encoding="utf-8"))
    assert pkg["job_json"]["note"].startswith("not written: the package has problems")


# --------------------------------------------------------------------------- a chained job (the long-take runner)
CHAIN_TEXT = """[header]
A woman in a red coat, short black hair, in a tiled kitchen at night; one continuous take with no cuts.
[footer]
Audio: room tone and footsteps. No dialogue. No music.
[segment 1]
At 00:01.000 she lifts the kettle.
[segment 2]
She is already standing at the stove. At 00:02.000 she turns to the window.
[segment 3]
She is already at the window. At 00:02.500 she sits down.
"""


def add_chain(p: Path, jid: str = "c1", *, text: str = CHAIN_TEXT, segments=None, **h3) -> None:
    segs = segments if segments is not None else [{"panel": "r010", "seed": 1001}, {"panel": "r011", "seed": 1002},
                                                  {"panel": "r012", "seed": 1003}]
    cfg = {"mode": None, "width": None, "height": None, "final": False, "continuity": "chain", "context_from": None,
           "segments": segs}
    cfg.update(h3)
    add_job(p, jid, h3=cfg, duration=None, clip=False)
    f = touch(p / f"jobs/{jid}/prompt.txt", text)
    led = load(p)
    v = next(j for j in led["scenes"][0]["jobs"] if j["id"] == jid)["prompt"]["versions"][0]
    v["sha1"], v["bytes"] = fp.facts(f)[0], f.stat().st_size
    save(p, led)


def test_chain_compiles_to_the_runner_spec(proj):
    add_chain(proj)
    pkg, problems = comp(proj, "c1")
    assert problems == []
    c = pkg["continuity"]
    assert c["mode"] == "chain" and c["built"] is True
    assert (c["delivered_frames"], c["length_s"], c["joins_s"]) == (549, 22.88, [8.71, 15.79])  # procedure.md table
    assert c["spec_path"] == "jobs/c1/longtake_spec.generated.json"
    spec = c["spec"]
    assert (spec["scene_count"], spec["width"], spec["height"], spec["frames_per_scene"], spec["steps"]) == \
        (3, 512, 1024, 209, 20)
    assert spec["header"].startswith("A woman in a red coat") and spec["footer"].startswith("Audio:")
    assert [s["seed"] for s in spec["scenes"]] == [1001, 1002, 1003]
    assert spec["scenes"][0]["panel"] == fp.posix(proj / "refs/p1.png")
    assert spec["scenes"][2]["beat"] == "She is already at the window. At 00:02.500 she sits down."
    assert pkg["h3"]["mode"] == "chain" and pkg["h3"]["runner"] == "scripts/workflows/run_longtake.py"
    assert c["segments"][1] == {"panel": "r011", "seed": 1002, "path": "refs/p2.png",
                                "sha1": fp.facts(proj / "refs/p2.png")[0]}


def test_chain_spec_passes_the_runners_own_load_spec(proj):
    """The generated spec, read by scripts/workflows/run_longtake.py load_spec (files and PIL only, no network)."""
    add_chain(proj)
    paths, problems = wp(proj, "c1")
    spec_file = proj / "jobs/c1/longtake_spec.generated.json"
    assert problems == [] and fp.posix(spec_file) in paths
    runner = fp.COMFY_HOME / targets.LT_RUNNER  # the ComfyUI workspace's runner (barsheet.local.json: comfy_home)
    if not runner.is_file():
        pytest.skip("no ComfyUI workspace on this machine: the long-take runner is not here to read the spec")
    sys.path.insert(0, str(runner.parent))
    import importlib.util
    s = importlib.util.spec_from_file_location("run_longtake_under_test", runner)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    pf = m.load_spec(spec_file)
    assert (pf["n"], pf["w"], pf["h"], pf["frames"], pf["delivered"]) == (3, 512, 1024, 209, 549)
    assert not pf["placeholders"]


def test_chain_jpeg_panel_and_custom_size(proj):
    add_chain(proj, segments=[{"panel": "r013", "seed": 1}, {"panel": "r010", "seed": 2}], frames_per_segment=124,
              steps=10, text=CHAIN_TEXT.split("[segment 3]")[0])
    pkg, problems = comp(proj, "c1")
    assert problems == [] and pkg["continuity"]["spec"]["frames_per_scene"] == 124


@pytest.mark.parametrize("kw, text", [
    (dict(segments=[{"panel": "r010", "seed": 1}]), "a chain has 2 to 6 segments"),
    (dict(segments=[{"panel": "r010", "seed": k} for k in range(7)]), "a chain has 2 to 6 segments"),
    (dict(segments=3), "a chain has 2 to 6 segments"),
    (dict(width=500, height=1000), "multiples of 32, at least 256"),
    (dict(width=128, height=256), "multiples of 32, at least 256"),
    (dict(frames_per_segment=200), "a segment is 209 frames, the proven length, or another count of 17k+5 above 78"),
    (dict(frames_per_segment=73), "a segment is 209 frames, the proven length, or another count of 17k+5 above 78"),
    (dict(steps=0), "the steps are a whole number of 1 or more"),
    (dict(segments=[{"panel": "r010", "seed": 1}, {"panel": "r011"}, {"panel": "r012", "seed": 3}]),
     "segment 2 needs a fixed seed"),
    (dict(segments=[{"panel": "r010", "seed": 1}, {"panel": "r011", "seed": True}, {"panel": "r012", "seed": 3}]),
     "segment 2 needs a fixed seed"),
    (dict(segments=[{"panel": "r010", "seed": 1}, {"panel": "r099", "seed": 2}, {"panel": "r012", "seed": 3}]),
     "segment 2 names r099, which is not in the project library"),
    (dict(segments=[{"panel": "r010", "seed": 1}, {"panel": "r004", "seed": 2}, {"panel": "r012", "seed": 3}]),
     "segment 2's panel r004 is audio, not a picture"),
    (dict(segments=[{"panel": "r010", "seed": 1}, {"panel": "r002", "seed": 2}, {"panel": "r012", "seed": 3}]),
     "segment 2's panel r002 is 1344x768 and the take 512x1024: the panel would be cropped"),
    (dict(text=CHAIN_TEXT.replace("[header]\n", "")), "text before its first block"),
    (dict(text=CHAIN_TEXT.replace("[footer]\nAudio: room tone and footsteps. No dialogue. No music.\n", "")),
     "the prompt has no footer text"),
    (dict(text="[header]\n\n" + CHAIN_TEXT.split("[header]\n", 1)[1].split("\n", 1)[1]), "the prompt has no header text"),
    (dict(text=CHAIN_TEXT.replace("one continuous take", "@panel1 one continuous take")), "header names a panel"),
    (dict(text=CHAIN_TEXT.replace("No music.", "No music. #panel2")), "footer names a panel"),
    (dict(text=CHAIN_TEXT.split("[segment 3]")[0]), "the prompt has no text for segment 3"),
    (dict(text=CHAIN_TEXT.replace("turns to the window", "turns to @panel1")), "segment 2 names @panel1"),
    (dict(text=CHAIN_TEXT.replace("turns to the window", "turns to #panel2")), "segment 2 writes #panel"),
    (dict(text=CHAIN_TEXT + "[segment 4]\nMore.\n"), "text for segment 4, which the job does not have"),
    (dict(text=CHAIN_TEXT + "[segment 2]\nAgain.\n"), "the block [segment 2] twice"),
    (dict(text=CHAIN_TEXT.replace("At 00:01.000", "REPLACE: at")), "REPLACE: placeholders"),
])
def test_chain_problem_sentences(proj, kw, text):
    add_chain(proj, **kw)
    pkg, problems = comp(proj, "c1")
    assert has(problems, text), problems
    assert pkg["problems"] == problems


def test_chain_refs_are_not_sent(proj):
    add_chain(proj)
    led = load(proj)
    led["scenes"][0]["jobs"][0]["refs"] = [{"ref": "r002", "role": "character", "at_s": None}]
    save(proj, led)
    _, problems = comp(proj, "c1")
    assert has(problems, "a chained take sends only its segments' panels: r002 would not be sent")


def test_chain_without_a_prompt_or_h3(proj):
    add_chain(proj)
    led = load(proj)
    led["scenes"][0]["jobs"][0]["prompt"] = {"current": None, "versions": []}
    save(proj, led)
    _, problems = comp(proj, "c1")
    assert has(problems, "no prompt version yet")
    led["scenes"][0]["motion"] = {"mode": "chain", "note": ""}
    led["scenes"][0]["jobs"][0]["h3"] = None
    save(proj, led)
    _, problems = comp(proj, "c1")
    assert has(problems, "this job is not set up as a chain yet")


def test_write_package_rewrites_the_generated_spec(proj):
    add_chain(proj)
    wp(proj, "c1")
    led = load(proj)
    led["scenes"][0]["jobs"][0]["h3"]["segments"][0]["seed"] = 7
    save(proj, led)
    wp(proj, "c1")
    spec = json.loads((proj / "jobs/c1/longtake_spec.generated.json").read_text(encoding="utf-8"))
    assert spec["scenes"][0]["seed"] == 7 and spec["generated_by"] == targets.WRITTEN_BY


@pytest.mark.parametrize("bad", ["..", "../escape", "a/b", "a\\b", "C:/outside", "/outside"])
def test_write_package_never_writes_outside_the_jobs_folder(proj, tmp_path, bad):
    add_job(proj, "j1", refs=[("r001", "first")], prompt=False, clip=False)
    led = load(proj)
    led["scenes"][0]["jobs"][0]["id"] = bad
    save(proj, led)
    L = fp.Ledger(str(proj)).load()
    sc = fp.find_scene(L.data, "s01")
    job = sc["jobs"][0]
    _, problems = targets.compile(L, sc, job)
    assert has(problems, "does not name a folder inside the project's jobs/ folder")
    before = sorted(str(x) for x in tmp_path.rglob("package.json"))
    with pytest.raises(fp.UserError):
        targets.write_package(L, sc, job)
    assert sorted(str(x) for x in tmp_path.rglob("package.json")) == before
    assert not Path("C:/outside").exists() and not Path("/outside").exists()


# --------------------------------------------------------------------------- one job, every model
def model_jobs(p: Path) -> list[str]:
    """Jobs of each kind: sent as they are, past a limit, missing something, or odd."""
    add_job(p, "sd", target="seedance", route="fal-seedance", h3=None, duration=22, refs=[("r002", "character"), ("r009", "voice")])
    add_job(p, "short", target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")], clip=False)
    add_job(p, "h", target="h3", route="h3-local", refs=[("r001", "first")])
    add_job(p, "ends", target="seedance", route="fal-seedance", h3=None, refs=[("r001", "first"), ("r003", "last"), ("r005", "guide")])
    add_job(p, "old", target=None, route="fal-seedance", h3=None, grade=None, refs=[("r002", "look")])
    add_job(p, "bare", target=None, route=None, h3=None, duration=None, prompt=False, clip=False, refs=[("r099", "panel")])
    add_job(p, "loud", target="h3", route="h3-local", h3="ref2v", duration=15.5, refs=[("r004", "music"), ("r008", "sound"), ("r010", "panel")])
    add_job(p, "ctx", target="h3", route="h3-local", h3={"mode": "i2v", "continuity": "context", "context_from": "nope/3"})
    add_chain(p, "ch")
    return [j["id"] for j in load(p)["scenes"][0]["jobs"]]


def held(p: Path, jid: str) -> dict:
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    return {m["target"]: m for m in targets.fits(L, sc, next(j for j in sc["jobs"] if j["id"] == jid))}


def test_the_table_asks_every_model_the_same_and_each_answer_names_its_file():
    assert tuple(targets.TARGETS) == fp.TARGETS and set(targets.ADAPTERS) == set(targets.TARGETS)
    for t in targets.TARGETS.values():
        assert [c["what"] for c in t["can"]] == list(targets.CAPABILITIES)
        assert all(c["says"] != "not known" and c["from"].endswith(".py") for c in t["can"])
    assert targets.capability({}, "x")[0]["says"] == "not known"  # a gap is said, never guessed
    says = {t: {c["what"]: c["says"] for c in row["can"]} for t, row in targets.TARGETS.items()}
    assert says["seedance"]["Length"].startswith("4 to 30 s") and says["h3"]["Length"] == "up to 15 s"
    assert "$0.4730" in says["seedance"]["Cost"] and "no charge" in says["h3"]["Cost"]


@pytest.mark.parametrize("seconds, sd, h3", [(3, True, False), (4, False, False), (15, False, False), (16, False, True),
                                             (30, False, True), (31, True, True), (5.5, True, False)])
def test_the_lengths_of_the_table_are_the_ones_refused(tmp_path, seconds, sd, h3):
    p = build(tmp_path)
    add_job(p, "j", target="seedance", route="fal-seedance", h3=None, duration=seconds, refs=[("r002", "character")])
    got = held(p, "j")
    assert (any("4 to 30 seconds" in x for x in got["seedance"]["cannot"]), any("too long" in x for x in got["h3"]["cannot"])) == (sd, h3)
    assert (got["seedance"]["usd"] is None) == sd


def test_holding_a_job_against_the_models_writes_and_changes_nothing(tmp_path):
    p = build(tmp_path)
    ids = model_jobs(p)
    files = lambda: {f: f.read_bytes() for f in p.rglob("*") if f.is_file()}
    was = files()
    L = fp.Ledger(str(p)).load()
    sc, before = fp.find_scene(L.data, "s01"), json.dumps(L.data)
    for j in sc["jobs"]:
        assert [m["target"] for m in targets.fits(L, sc, j)] == list(fp.TARGETS)
    assert json.dumps(L.data) == before and files() == was and len(ids) == 9


def test_what_a_model_is_said_to_refuse_is_what_it_refuses_once_the_job_is_aimed_at_it(tmp_path):
    ids = model_jobs(build(tmp_path / "x"))
    for i, jid in enumerate(ids):
        for t in fp.TARGETS:
            p = build(tmp_path / f"{i}{t}")
            model_jobs(p)
            m = held(p, jid)[t]
            if m["now"]:
                assert m["set"] is None
                continue
            flags = [x for k, v in m["set"].items() for x in (f"--{k.replace('_', '-')}", v)]
            assert fp.main(["job", str(p), "s01", "set", jid, *flags]) in (0, None)
            after = held(p, jid)[t]
            assert after["now"] and {k: after[k] for k in ("cannot", "leaves", "usd", "prompt")} == \
                {k: m[k] for k in ("cannot", "leaves", "usd", "prompt")}, (jid, t)


def test_a_first_aim_at_h3_takes_the_mode_its_references_ask_for(tmp_path):
    p = build(tmp_path)
    model_jobs(p)
    assert {j: (held(p, j)["h3"]["set"] or {}).get("h3_mode") for j in ("sd", "ends", "bare", "h")} == \
        {"sd": "ref2v", "ends": "fl2v", "bare": "t2v", "h": None}


@pytest.mark.parametrize("job, target, route", [
    ({"target": "seedance", "route": "fal-seedance"}, "h3", "h3-local"), ({"target": "h3", "route": None}, "seedance", "fal-seedance"),
    ({"target": None, "route": "fal-seedance"}, "h3", "h3-local"), ({"target": "h3", "route": "my-own"}, "seedance", "my-own"),
])
def test_the_route_follows_the_aim_unless_it_is_the_directors_own(job, target, route):
    assert fp.aimed_route(job, target) == route


def test_the_limits_and_what_is_left_behind_are_sentences_without_commands_or_files(tmp_path):
    p = build(tmp_path / "a (1) folder")  # a path with a bracket in it
    for jid in model_jobs(p):
        for m in held(p, jid).values():
            for x in m["problems"] + m["leaves"] + [m["note"] or "-"]:
                assert x and not any(w in x for w in ("fp ", ".py", ".md", str(p.name), " @ ", "ref2v", "runner", "None")), x
    got = held(p, "sd")["h3"]
    assert any("voice" in x for x in got["cannot"]) and any("22 s is too long for one H3 take" in x for x in got["cannot"])
    assert got["leaves"] == ["the guide video jobs/sd/clip.mp4"]
    assert "3 segments" in held(p, "ch")["seedance"]["leaves"][0]
    assert not any("library" in x for m in held(p, "bare").values() for x in m["cannot"] if "r099" in x)  # every model's


def test_the_prompt_is_read_by_each_models_own_rules(tmp_path):
    p = build(tmp_path)
    model_jobs(p)
    got = held(p, "h")
    of_prompt = lambda t: [x for x in got[t]["cannot"] if x.startswith("Prompt v1 would be refused for a paid take: ")]
    assert of_prompt("seedance") and all(re.search(r", line \d+$", x) for x in of_prompt("seedance")) and not of_prompt("h3")
    assert held(p, "bare")["h3"]["prompt"] is None


def test_fp_package_says_what_each_model_makes_of_a_job(tmp_path, capsys):
    p = build(tmp_path)
    model_jobs(p)
    capsys.readouterr()
    assert fp.main(["package", str(p), "sd", "--models"]) in (0, None)
    out = capsys.readouterr().out
    assert "seedance: Seedance 2.5 (fal, paid), about $" in out and "(the job is aimed at it)" in out
    assert "  cannot: 22 s is too long for one H3 take, which is 15 s at most" in out and "h3: MiniMax H3 (local ComfyUI), no charge\n" in out
    assert not (p / "jobs/sd/package.json").exists()


# --------------------------------------------------------------------------- what an aim changes, and what a run then reads
SD = dict(target="seedance", route="fal-seedance", h3=None)


def do(p: Path, *argv) -> int:
    return fp.main([argv[0], str(p), *map(str, argv[1:])]) or 0


def job_of(p: Path, jid: str = "j") -> dict:
    return next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == jid)


def facts_of(p: Path, jid: str = "j") -> dict:
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    return fp.send_facts(L, sc, next(j for j in sc["jobs"] if j["id"] == jid))


def hand_job(p: Path, jid: str = "j", *, route="fal-seedance", price=None, files=("hero.png",), **inputs) -> dict:
    """A hand-written job.json in the job's folder, its pictures beside it."""
    for f in files:
        touch(p / f"jobs/{jid}/{f}", png(64, 64))
    spec = {"route": route, "inputs": {"prompt_file": "prompt.txt", "duration": 12, "resolution": "480p",
                                       "reference_images": list(files), **inputs}}
    if price is not None:
        spec["price"] = {"usd": price}
    touch(p / f"jobs/{jid}/job.json", json.dumps(spec))
    return spec


def send(p: Path, n: int, rid: str, jid: str = "j", route="fal-seedance") -> Path:
    """What the paid runner leaves when it has sent the job as it is now: take_N.json with its record. The video's path."""
    jd = p / "jobs" / jid
    spec, pkg = json.loads((jd / "job.json").read_text(encoding="utf-8")), jd / "package.json"
    files = {k: [(f, fp.file_sha1(f)) for f in v] for k, v in fp.job_json_files(jd, spec).items()}
    kept = fp.sent_record(jd, spec, files, pkg.read_bytes() if pkg.is_file() else None)
    touch(jd / f"take_{n}.json", json.dumps({"route": route, "prediction_id": rid, "sent": kept}))
    return jd / f"take_{n}.mp4"


def going(p: Path, jid: str) -> Path:
    return touch(p / "takes/runs" / fp.RUN_MARK, json.dumps({"job": jid}))


def test_an_aim_changes_the_model_and_nothing_else(tmp_path, monkeypatch):
    p = build(tmp_path)
    add_job(p, "j", grade="final", refs=[("r002", "character")], **SD)
    assert do(p, "review", "j", "prompt", "v1", "approve") == 0
    was = job_of(p)
    monkeypatch.setenv(fp.PANEL_MARK, "1")  # a conversation turn may aim it too: nothing is given up by it
    assert do(p, "job", "s01", "set", "j", "--target", "h3", "--h3-mode", "ref2v") == 0
    now, h3 = job_of(p), {"mode": "ref2v", "width": None, "height": None, "final": False, "continuity": "none", "context_from": None,
                          "segments": None, "frames_per_segment": None, "steps": None}
    assert now == {**was, "target": "h3", "route": "h3-local", "h3": h3}
    assert load(p)["log"][-1]["event"] == "job j set: target h3; route h3-local (was fal-seedance: the h3 default); h3 mode ref2v"
    assert do(p, "job", "s01", "set", "j", "--target", "seedance") == 0
    assert job_of(p) == {**was, "h3": h3}


def test_the_h3_settings_a_command_gave_are_all_its_log_line_names(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", h3={"mode": "i2v"}, refs=[("r001", "first")])
    said = lambda *argv: do(p, "job", "s01", "set", "j", *argv) or load(p)["log"][-1]["event"]
    assert said("--h3-size", "1280x720", "--h3-final", "on") == "job j set: h3 size 1280x720, final quality on"
    assert said("--steps", "12", "--context-from", "none", "--h3-final", "off") == \
        "job j set: h3 final quality off, context from no take, 12 steps"


def test_a_job_known_by_its_route_alone_keeps_its_model(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", target=None, route="h3-local", h3="ref2v", refs=[("r002", "character")])
    mark = going(p, "j")
    got = held(p, "j")  # H3 is the model it has: naming it changes nothing
    assert got["h3"]["wait"] is None and got["seedance"]["wait"]
    mark.unlink()
    assert do(p, "job", "s01", "add", "j", "--duration", "4") == 0  # an upsert that names no model changes none
    assert (job_of(p)["target"], job_of(p)["duration_s"]) == ("h3", 4)


def test_a_job_keeps_its_model_while_a_run_of_it_is_going(tmp_path, capsys):
    p = build(tmp_path)
    for jid in ("j", "k"):
        add_job(p, jid, refs=[("r002", "character")], **SD)
    assert do(p, "job", "s01", "set", "k", "--target", "h3", "--h3-mode", "ref2v") == 0
    aimed = load(p)["log"][-1]["n"]
    mark = going(p, "j")
    said = "A run of job j is going. Aim it at another model when the run has ended."
    assert held(p, "j")["h3"]["wait"] == said and held(p, "j")["seedance"]["wait"] is None
    assert held(p, "k")["seedance"]["wait"] is None
    for argv in (("set", "j", "--target", "h3", "--h3-mode", "ref2v"), ("add", "j", "--target", "h3")):
        capsys.readouterr()
        assert do(p, "job", "s01", *argv) == 1 and said in capsys.readouterr().err and job_of(p)["target"] == "seedance"
    assert do(p, "job", "s01", "set", "j", "--duration", "6") == 0
    going(p, "k")
    assert do(p, "revert", aimed) == 1 and job_of(p, "k")["target"] == "h3"  # nor by putting an earlier aim back
    mark.unlink()
    assert held(p, "j")["h3"]["wait"] is None and do(p, "revert", aimed) == 0


def test_a_hand_written_job_json_is_what_the_paid_card_describes(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", duration=30, **SD)
    hand_job(p, files=("hero.png", "coat.png"), reference_videos=["clip.mp4"], reference_audios=["voice.wav"])
    got = held(p, "j")
    m = got["seedance"]
    assert m["note"] == "This job's job.json was written by hand: a take sends what that file says (12 s, 480p)."
    assert m["usd"] == targets.fp.take_log().price_on_file(json.loads((p / "jobs/j/job.json").read_text()))[0]
    assert 0 < m["usd"] < targets.seedance_price(12)["usd"]  # 480p for 12 s, not the job's 30 s at 720p
    assert m["cannot"][0] == "jobs/j/voice.wav is missing on disk, and jobs/j/job.json sends it"
    leaves = got["h3"]["leaves"]
    assert got["h3"]["note"] is None and "what the job.json written by hand asks for (12 s, 480p): H3 works from the job's own length and references" in leaves
    assert [x for x in leaves if "only that file names" in x] == [
        f"the {x}, which only that file names" for x in ("picture jobs/j/hero.png", "picture jobs/j/coat.png", "sound jobs/j/voice.wav")]  # the clip is the job's own guide video, named once
    hand_job(p, price=2.5)
    assert held(p, "j")["seedance"]["usd"] == 2.5
    assert held(p, "j")["seedance"]["leaves"] == ["the guide video jobs/j/clip.mp4: jobs/j/job.json, written by hand, does not name it"]


@pytest.mark.parametrize("change, says", [
    (dict(route="wavespeed"), "jobs/j/job.json names the route wavespeed, which makes the take with Kling 4.0, not Seedance"),
    (dict(route="replicate"), "names the route replicate, which makes the take with Kling 4.0, not Seedance"),
    (dict(route="nowhere"), "jobs/j/job.json names the route nowhere: Seedance runs over fal-seedance"),
    (dict(route=None), "names no route"), (dict(route=["fal-seedance"]), "names the route"),
    (dict(files=()), "jobs/j/job.json names no picture: Seedance needs at least one"),
    (dict(files=[f"p{i}.png" for i in range(31)]), "at most 30 pictures: jobs/j/job.json names 31"),
    (dict(duration=3), "in whole seconds: this job is 3 s"), (dict(duration="long"), "this job has no length yet"),
])
def test_what_a_run_refuses_in_a_hand_written_job_json_is_said_on_the_card(tmp_path, change, says):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    hand_job(p, **change)
    assert has(held(p, "j")["seedance"]["cannot"], says), held(p, "j")["seedance"]["cannot"]


@pytest.mark.parametrize("body", ["not json", "[]", "{}", '{"inputs": 3}', '{"inputs": {"reference_images": {"a": 1}}}',
                                  '{"route": {}, "price": [], "inputs": {"duration": true, "resolution": ["480p"], '
                                  '"reference_images": [null, 4, "", "../../../x.png", "a\\u0000b.png"]}}',
                                  '{"route": "fal-seedance", "price": {"usd": 1e999}, "inputs": {"duration": 1e400}}'])
def test_an_odd_job_json_never_breaks_the_cards(tmp_path, body):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    touch(p / "jobs/j/job.json", body)
    m = held(p, "j")["seedance"]
    assert m["cannot"] and m["problems"] == m["shared"] + m["cannot"] and m["usd"] is None and held(p, "j")["h3"]["leaves"]
    ok, line = fp.run_gate(p / "jobs/j", [])
    assert isinstance(line, str)


def test_every_problem_is_counted_once_and_the_common_ones_are_said(tmp_path, capsys):
    p = build(tmp_path)
    add_job(p, "j", prompt=False, clip=False, refs=[("r099", "character")], **SD)
    got = held(p, "j")
    for m in got.values():
        assert has(m["shared"], "No prompt version yet") and has(m["shared"], "r099 is not in the project library")
        assert m["problems"] == m["shared"] + m["cannot"] and len(set(m["problems"])) == len(m["problems"])
        assert m["said"] == targets.count_said(len(m["problems"]), 2) and "2 of them on both models." in m["said"]
    capsys.readouterr()
    assert do(p, "package", "j", "--models") == 0
    out = capsys.readouterr().out
    assert "both refuse: r099 is not in the project library" in out and "2 of them on both models" in out and "Nothing" not in out
    add_job(p, "k", clip=False, refs=[("r002", "character")], **SD)
    m = held(p, "k")["seedance"]  # nothing in the job, but its prompt: never "no problem"
    assert len(m["problems"]) > 1 and all(x.startswith("Prompt v1 would be refused for a paid take") for x in m["problems"])
    assert m["said"] == f"{len(m['problems'])} problems."
    assert held(p, "k")["h3"]["said"] == "No problem found in this job for it."
    assert [targets.count_said(*n) for n in ((1, 0), (2, 2), (3, 1))] == \
        ["1 problem.", "2 problems, on both models.", "3 problems, 1 of them on both models."]


def test_the_card_says_when_a_take_passes_the_cap_or_the_films_budget(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=[("r002", "character")], **SD)  # 5 s with no guide: $2.36
    usd = held(p, "j")["seedance"]["usd"]
    money = lambda t="seedance": held(p, "j")[t]["money"]
    assert money() == [] and usd == 2.36
    log = targets.fp.take_log()
    assert log.main(["log", str(p), "cap", "--job", "j", "--usd", "2.36"]) == 0
    assert money() == []  # on the cap is not above it
    assert log.main(["log", str(p), "cap", "--job", "j", "--usd", "2"]) == 0
    assert money() == ["A Seedance 2.5 take goes $0.36 above the job's cap of $2.00 ($0.00 spent)."] and money("h3") == []
    fid = load(p)["films"][0]["id"]
    assert do(p, "film", "set", fid, "--budget", "1") == 0
    assert any("$1.36 over its budget of $1.00" in x for x in money())
    led = load(p)
    led["scenes"][0]["film"] = fid
    save(p, led)
    assert do(p, "cost", "add", "--what", "stills", "--usd", "4", "--job", "j") == 0
    assert any("is $3.00 over its budget of $1.00" in x for x in money())
    with open(p / "takes/log.jsonl", "a", encoding="utf-8") as f:
        f.write("not json\n")
    assert money()[0] == "The take log does not read, so the job's cap could not be checked."


@pytest.mark.parametrize("grade", ["draft", "final"])
def test_a_run_never_starts_on_a_job_json_written_for_the_job_as_it_was(tmp_path, grade):
    p = build(tmp_path)
    add_job(p, "j", grade=grade, clip=False, duration=30, refs=[("r002", "character"), ("r007", "look")], **SD)
    assert do(p, "package", "j", "--write") == 0
    gate = lambda: fp.run_gate(p / "jobs/j", [])
    assert "job.json" not in gate()[1]
    for argv in (("job", "s01", "set", "j", "--target", "h3", "--h3-mode", "ref2v"),
                 ("job", "s01", "ref", "j", "remove", "r007"), ("job", "s01", "set", "j", "--duration", "5")):
        assert do(p, *argv) == 0
    ok, line = gate()
    assert not ok and "was written for Seedance and the job is aimed at h3 now" in line
    assert fp.run_gate(p / "jobs/j")[1].find("job.json") < 0  # a local run reads none
    assert do(p, "job", "s01", "set", "j", "--target", "seedance") == 0
    for ok, line in (gate(), fp.run_gate(p / "jobs/j")):
        assert not ok and "was written for the job as it was (length, pictures, price changed since)" in line
    assert has(facts_of(p)["problems"], "was written for the job as it was")
    L = fp.Ledger(str(p)).load()
    assert any(x["item"] == "job:j" and "was written for the job as it was" in x["text"] for x in fp.affected(L))
    assert do(p, "package", "j", "--write") == 0
    assert "was written for" not in gate()[1] and (grade == "final" or gate()[0])


def test_a_hand_written_job_json_is_never_called_out_of_date(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, **SD)
    hand_job(p)
    assert fp.run_gate(p / "jobs/j", [])[0] and not has(facts_of(p)["problems"], "was written for")
    assert do(p, "job", "s01", "set", "j", "--target", "h3", "--h3-mode", "t2v") == 0
    assert fp.run_gate(p / "jobs/j", [])[0]  # the director's own file: theirs to run


def test_a_take_is_the_model_that_made_it_whatever_the_job_is_aimed_at_by_then(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=[("r002", "character")], target="h3", route="h3-local", h3="ref2v")
    jd = p / "jobs/j"
    assert do(p, "package", "j", "--write") == 0
    started = (jd / "package.json").read_bytes()
    assert do(p, "job", "s01", "set", "j", "--target", "seedance") == 0 and do(p, "package", "j", "--write") == 0
    assert "registered" in fp.record_take(jd, touch(jd / "take_1.mp4", b"1"), usd=0, request_id="a", route="h3-local", package=started)
    assert "registered" in fp.record_take(jd, touch(send(p, 2, "b"), b"2"), usd=1.0, request_id="b", route="fal-seedance")
    assert do(p, "job", "s01", "set", "j", "--target", "h3") == 0
    fp.record_take(jd, touch(jd / "take_3.mp4", b"3"), usd=1.0, request_id="c", route="replicate-seedance")
    assert do(p, "package", "j", "--write") == 0
    fp.record_take(jd, touch(jd / "take_4.mp4", b"4"), usd=1.0, request_id="d", route="fal-seedance")
    assert do(p, "take", "j", "add", touch(jd / "take_5.mp4", b"5"), "--target", "seedance") == 0
    assert do(p, "take", "j", "add", touch(jd / "take_6.mp4", b"6")) == 0
    touch(jd / "take_7.json", json.dumps({"route": "replicate", "prediction_id": "k"}))
    assert do(p, "take", "j", "add", touch(jd / "take_7.mp4", b"7"), "--request-id", "k") == 0  # that route's is Kling
    fp.record_take(jd, touch(jd / "take_8.mp4", b"8"), usd=1.0, request_id="w", route="wavespeed")
    assert [t["target"] for t in job_of(p)["takes"][6:]] == ["kling", "kling"]
    takes = job_of(p)["takes"][:6]
    assert [t["target"] for t in takes] == ["h3", "seedance", "seedance", "seedance", "seedance", "h3"]
    assert takes[0]["made_with"]["package_sha1"] == hashlib.sha1(started).hexdigest()
    # a paid take is made with what its run kept, or with nothing known: never with the package that is there by then
    assert [bool(t["made_with"]) for t in takes] == [True, True, False, False, False, True]


@pytest.mark.parametrize("by", ["model", "hand"])
def test_a_paid_take_remembers_what_was_sent_and_a_changed_job_does_not_make_it_final(tmp_path, capsys, by):
    p = build(tmp_path)
    add_job(p, "j", clip=False, shots=["s01_sh010"], refs=[("r002", "character")] if by == "model" else [], **SD)
    jd = p / "jobs/j"
    if by == "hand":
        hand_job(p, duration=5)
    assert do(p, "package", "j", "--write") == 0
    first = fp.file_sha1(jd / "prompt.txt")
    one = send(p, 1, "a")
    touch(jd / "prompt2.txt", "A door closes.\n")  # while it runs: another prompt and length, and the package again
    assert do(p, "art", "j", "prompt", "add", jd / "prompt2.txt") == 0
    assert do(p, "job", "s01", "set", "j", "--duration", "6") == 0
    if by == "hand":
        hand_job(p, duration=6, prompt_file="prompt2.txt")
    assert do(p, "package", "j", "--write") == 0
    assert do(p, "take", "j", "add", touch(one, b"1"), "--request-id", "a") == 0
    assert do(p, "take", "j", "add", touch(send(p, 2, "b"), b"2")) == 0  # by its file's own name, with no request given
    assert do(p, "take", "j", "add", touch(jd / "take_3.mp4", b"3"), "--request-id", "c") == 0  # its record is lost
    made = [t["made_with"] for t in job_of(p)["takes"]]
    assert (made[0]["prompt"], made[0]["duration_s"]) == ({"v": "v1", "sha1": first}, 5)
    assert (made[1]["prompt"]["v"], made[1]["duration_s"], made[2]) == ("v2", 6, None)
    ref = {"id": "r002", "role": "character"} if by == "model" else {"id": "jobs/j/hero.png", "role": None}
    assert [{k: r[k] for k in ("id", "role")} for r in made[1]["refs"]] == [ref]
    stale = [x["text"] for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "stale-take"]
    assert stale == ["take 1 of j was made with prompt v1; the current prompt is v2", "take 1 of j was made at 5 s; the job is 6 s now"]
    capsys.readouterr()
    assert do(p, "job", "s01", "grade", "j", "final", "--as-is", "go") == 0
    out = capsys.readouterr().out
    assert "take 1 stays a draft: it was made with prompt v1" in out and "take 3 stays a draft: it has no record" in out
    assert [t["grade"] for t in job_of(p)["takes"]] == ["draft", "final", "draft"]


@pytest.mark.parametrize("changed", [True, False])
def test_a_draft_that_arrives_after_its_job_was_made_final_is_final_only_when_nothing_changed(tmp_path, changed):
    p = build(tmp_path)
    add_job(p, "j", clip=False, shots=["s01_sh010"], refs=[("r002", "character")], **SD)
    assert do(p, "package", "j", "--write") == 0
    one = send(p, 1, "a")
    if changed:
        assert do(p, "job", "s01", "set", "j", "--duration", "6") == 0
    assert do(p, "job", "s01", "grade", "j", "final", "--as-is", "go") == 0
    assert do(p, "take", "j", "add", touch(one, b"1"), "--request-id", "a") == 0
    assert job_of(p)["takes"][0]["grade"] == ("draft" if changed else "final")


def test_the_record_of_a_run_holds_the_bytes_sent_whatever_the_package_beside_it_says(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=[("r002", "character")], **SD)
    jd = p / "jobs/j"
    assert do(p, "package", "j", "--write") == 0
    spec, pkg = json.loads((jd / "job.json").read_text(encoding="utf-8")), (jd / "package.json").read_bytes()
    files = {k: [(f, "f" * 40) for f in v] for k, v in fp.job_json_files(jd, spec).items()}
    got = fp.sent_record(jd, spec, files, pkg)["made_with"]
    assert got["prompt"] == {"v": "jobs/j/prompt.txt", "sha1": "f" * 40}  # no version the ledger holds has these bytes
    assert got["refs"] == [{"id": "r002", "sha1": "f" * 40, "role": "character"}]
    assert fp.sent_record(jd, {**spec, "name": "other"}, files, pkg)["made_with"]["package_sha1"] is None  # another job.json's
    assert fp.sent_record(jd, {}, files, pkg) is None and fp.sent_record(tmp_path, spec, files, pkg) is None
    for bad in ({}, {"sent": 1}, {"sent": {"made_with": {"prompt": {}, "refs": [1], "segments": [], "sent": "job"}}}):
        assert fp.sent_of(bad) == (None, None)


def test_a_draft_take_of_another_model_is_never_made_final_and_is_said_to_be_the_others(tmp_path, capsys):
    p = build(tmp_path)
    add_job(p, "j", clip=False, shots=["s01_sh010"], refs=[("r002", "character")], target="h3", route="h3-local", h3="ref2v")
    jd = p / "jobs/j"
    assert do(p, "package", "j", "--write") == 0
    assert do(p, "take", "j", "add", touch(jd / "take_1.mp4", b"1")) == 0
    assert do(p, "job", "s01", "set", "j", "--target", "seedance") == 0 and do(p, "package", "j", "--write") == 0
    assert do(p, "take", "j", "add", touch(send(p, 2, "b"), b"2")) == 0
    why = "was made with MiniMax H3 (local ComfyUI); the job is aimed at Seedance 2.5 (fal, paid) now"
    texts = [x["text"] for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "stale-take"]
    assert texts == [f"take 1 of j {why}"]
    capsys.readouterr()
    assert do(p, "job", "s01", "grade", "j", "final", "--as-is", "go") == 0
    assert f"take 1 stays a draft: it {why}" in capsys.readouterr().out
    assert [t["grade"] for t in job_of(p)["takes"]] == ["draft", "final"]


def test_the_cards_read_no_file_the_jobs_package_was_compiled_from(tmp_path, monkeypatch):
    p = build(tmp_path)
    add_job(p, "j", refs=[("r002", "character"), ("r003", "look")], **SD)
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, "s01")
    pkg, _ = targets.compile(L, sc, sc["jobs"][0])
    read, real = [], fp.facts
    monkeypatch.setattr(fp, "facts", lambda f, *a: read.append(f) or real(f, *a))
    got = targets.fits(L, sc, sc["jobs"][0], pkg)
    assert read == []
    plain = targets.fits(L, sc, sc["jobs"][0])
    assert got == plain and len(read) == len(set(read)) == 4  # without it each file once: the prompt, the guide, two pictures
