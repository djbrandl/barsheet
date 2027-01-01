"""Tests for scripts/film_production/targets.py: the target registry, compile and write_package.

Temp projects only (built with fp.py, then the v4 job fields written into the ledger dict). Nothing runs, nothing is
sent, nothing under projects/ is touched.
"""
from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from world_file import read_world  # noqa: E402
from film_production import fp, targets  # noqa: E402
from film_production.core.paid import PAID  # noqa: E402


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
    return read_world(p)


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
    assert set(targets.TARGETS) == {"seedance", "happywan", "magi", "h3"}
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
    assert (pkg["h3"]["width"], pkg["h3"]["height"]) == (1344, 768)  # the /32 snap the renderer applies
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


def test_h3_is_sent_a_guide_video_beside_its_reference_pictures(proj):
    add_job(proj, "j1", h3="ref2v", refs=[("r005", "guide"), ("r002", "character")])
    pkg, problems = comp(proj, "j1")
    a = pkg["h3"]["args"]
    sent = [Path(a[i + 1]).name for i, x in enumerate(a) if x == "--ref-video"]
    assert problems == [] and pkg["guide"]["label"] == "Video 1" and sent[0] == Path(pkg["guide"]["path"]).name  # the take's own clip goes first
    assert [e["label"] for e in pkg["refs"]] == ["Video 2", "Picture 1"] and len(sent) == 2


def test_h3_t2v_defaults_size_when_unset(proj):
    add_job(proj, "j1", h3={"mode": "t2v"})
    pkg, problems = comp(proj, "j1")
    assert problems == [] and (pkg["h3"]["width"], pkg["h3"]["height"]) == (1344, 768)


@pytest.mark.parametrize("refs, mode", [
    ([], "t2v"), ([("r002", "character"), ("r001", "location")], "ref2v"), ([("r001", "first")], "i2v"),
    ([("r001", "first"), ("r002", "last")], "fl2v"), ([("r001", "first"), ("r002", "anchor", 1)], "i2v")])
@pytest.mark.parametrize("h3", [None, {"mode": None, "width": None, "height": None}])
def test_an_h3_job_without_settings_runs_in_the_mode_its_pictures_need(proj, refs, mode, h3):
    add_job(proj, "j1", refs=refs, h3=h3)
    pkg, problems = comp(proj, "j1")
    assert problems == [] and pkg["h3"]["mode"] == mode and (pkg["h3"]["width"], pkg["h3"]["height"]) == (1344, 768)


@pytest.mark.parametrize("kw, text", [
    (dict(prompt=False), "no prompt version yet"),
    (dict(h3="fl2v", refs=[("r001", "first")]), "H3 is set to work from a first and a last picture: it needs one of each"),
    (dict(h3="i2v"), "H3 is set to work from a first picture: it needs one first picture"),
    (dict(h3="t2v", refs=[("r001", "first")]), "H3 is set to work from the prompt alone, so the first and last pictures would not be sent"),
    (dict(h3="ref2v"), "H3 is set to work from reference pictures: it needs at least one"),
    (dict(h3="ref2v", refs=[("r002", "character"), ("r001", "anchor", 1)]), "it then takes no first or last picture and none held at a set time"),
    (dict(refs=[("r001", "first"), ("r002", "character")]), "so its reference pictures would not be sent (r002)"),
    (dict(h3={"mode": "warp"}), "warp is none of them"),
    (dict(h3={"mode": "t2v", "width": 16, "height": 16}), "the H3 size 16x16 is too small: at least 32 px a side"),
    (dict(refs=[("r001", "first")], duration=22), "22 s is too long for one H3 take, which is 15 s at most"),
    (dict(refs=[("r001", "first")], duration=None), "this take has no length yet"),
    (dict(refs=[("r001", "first"), ("r002", "anchor")]), "r002 is held at a set time, and no time is set"),
    (dict(refs=[("r001", "first"), ("r002", "anchor", 9)]), "r002 is held at 9 s, past the end of the take (frame 216 of 0..123"),
    (dict(refs=[("r001", "first"), ("r004", "music"), ("r008", "sound")]), "H3 takes one soundtrack: r004 and r008 are all sound"),
    (dict(refs=[("r001", "first"), ("r005", "guide")]), "H3 is set to work from a first picture, and it takes a guide video only beside reference pictures"),
    (dict(refs=[("r001", "first"), ("r009", "voice")]), "it takes a voice only beside reference pictures: r009 would not be sent"),
    (dict(refs=[("r001", "first"), ("r002", "panel")]), "r002 is a panel, which only a chained take uses"),
    (dict(refs=[("r004", "first")]), "role first needs an image"),
    (dict(refs=[("r001", "first"), ("r006", "prop")]), "role prop needs an image"),
    (dict(refs=[("r001", "first"), ("r002", "hero")]), "unknown role 'hero'"),
    (dict(refs=[("r999", "first")]), "r999 is not in the project library"),
    (dict(refs=[("r007", "first")]), "H3 would stretch the picture"),
    (dict(target=None, route="fal-kling"), "this take is aimed at no model"),
])
def test_h3_problem_sentences(proj, kw, text):
    add_job(proj, "j1", **kw)
    pkg, problems = comp(proj, "j1")
    assert has(problems, text), problems
    assert pkg["problems"] == problems


def test_h3_is_sent_sounds_beside_its_reference_pictures_in_their_order(proj):
    add_job(proj, "j1", h3="ref2v", refs=[("r009", "voice"), ("r002", "character"), ("r004", "music")])
    pkg, problems = comp(proj, "j1")
    args = pkg["h3"]["args"]
    assert problems == [] and [(e["id"], e["label"]) for e in pkg["audio"]] == [("r009", "Audio 1"), ("r004", "Audio 2")]
    assert [Path(b).name for a, b in zip(args, args[1:]) if a == "--ref-audio"] == ["voice.mp3", "song.wav"] and "--audio" not in args


def test_h3_refuses_more_reference_pictures_than_its_node_takes(proj):
    add_job(proj, "j1", h3="ref2v", refs=[("r002", "character")] * 9)
    assert comp(proj, "j1")[1] == []
    add_job(proj, "j2", h3="ref2v", refs=[("r002", "character")] * 10)
    assert has(comp(proj, "j2")[1], "H3 takes at most 9 reference pictures: this take sends 10")


def test_h3_refuses_more_sound_than_it_takes(proj):
    add_job(proj, "j1", h3="ref2v", refs=[("r002", "character"), *((r, "voice") for r in ("r004", "r008", "r009", "r009"))])
    led = load(proj)
    for e in led["library"]:
        e["seconds"] = {"r004": 16, "r008": 1}.get(e["id"], 3)
    save(proj, led)
    got = comp(proj, "j1")[1]
    for text in ("H3 takes at most 3 sounds: this take sends 4", "r004 lasts 16 s: H3 takes sounds of 2 to 15 s", "r008 lasts 1 s", "H3 takes 15 s of sound together"):
        assert has(got, text), got


def test_a_prompt_changed_on_disk_is_sent_as_it_is_now(proj):
    add_job(proj, "j1", refs=[("r001", "first")])
    f = touch(proj / "jobs/j1/prompt.txt", "A door closes.\n")
    pkg, problems = comp(proj, "j1")
    assert problems == [] and pkg["prompt"]["sha1"] == fp.file_sha1(f)  # fp.send_facts says that it was edited


def test_missing_library_file(proj):
    add_job(proj, "j1", refs=[("r001", "first")])
    (proj / "refs/first.png").unlink()
    _, problems = comp(proj, "j1")
    assert has(problems, "r001 is missing on disk: refs/first.png")


def test_continuing_from_a_version_that_is_not_there_is_a_problem(proj):
    add_job(proj, "j1", refs=[("r001", "first")],
            h3={"mode": "i2v", "continuity": "context", "context_from": "j0/1"})
    pkg, problems = comp(proj, "j1")
    assert has(problems, "the version this take continues from does not exist: j0/1") and has(problems, "--context-from none")
    assert has(problems, "it takes no first or last picture") and has(problems, "remove r001")
    assert pkg["continuity"]["built"] is True and "carries" not in pkg["continuity"]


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
    assert spec["price"]["billed_seconds"] == 5 and spec["price"]["rate_per_s"] == 0.4730
    assert spec["price"]["usd"] == round(5 * 0.4730, 2)
    paths, problems = wp(proj, "j1")
    assert problems == [] and (proj / "jobs/j1/job.json").is_file()


@pytest.mark.parametrize("kw, text", [
    (dict(refs=[("r002", "character"), ("r001", "first")]), "Seedance does not take a first picture"),
    (dict(duration=3.5), "a Seedance take is 4 to 30 seconds long, in whole seconds: this take is"),
    (dict(duration=31), "a Seedance take is 4 to 30 seconds long, in whole seconds: this take is"),
    (dict(route="fal-kling", target="seedance"), "Seedance runs over the route fal-seedance: this take's route is fal-kling"),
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
    assert has(problems, "the take's clip jobs/j1/clip.mp4 changed since the take was added")


def test_seedance_hand_written_job_json_with_refs_is_a_problem(proj):
    add_job(proj, "j1", target="seedance", route="fal-seedance", h3=None, refs=[("r002", "character")])
    touch(proj / "jobs/j1/job.json", json.dumps({"route": "fal-seedance", "inputs": {}}))
    pkg, problems = comp(proj, "j1")
    assert pkg["job_json"]["by"] == "hand"
    assert has(problems, "a paid generation sends the files that jobs/j1/job.json, written by hand, names")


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
    assert pkg["h3"]["mode"] == "chain" and pkg["h3"]["runner"] == "scripts/film_production/h3_render.py"
    assert c["segments"][1] == {"panel": "r011", "seed": 1002, "path": "refs/p2.png",
                                "sha1": fp.facts(proj / "refs/p2.png")[0]}


def test_the_plan_of_a_long_take_is_one_the_renderer_reads(proj):
    add_chain(proj)
    assert wp(proj, "c1")[1] == []
    spec = targets.h3_render.read_spec(proj / "jobs/c1/longtake_spec.generated.json")
    assert len(spec["scenes"]) == 3 and (spec["width"], spec["height"], spec["frames_per_scene"]) == (512, 1024, 209)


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
    (dict(text=CHAIN_TEXT + "[segment 4]\nMore.\n"), "text for segment 4, which the take does not have"),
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
    pkg, problems = comp(proj, "c1")  # no settings: the runner's defaults, and only the segments are asked for
    assert not has(problems, "H3 settings") and has(problems, "each with a panel and a seed: this take has 0")
    assert (pkg["h3"]["width"], pkg["h3"]["height"], pkg["h3"]["frames"], pkg["h3"]["steps"]) == (512, 1024, 209, 20)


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
    assert says["happywan"]["Length"].startswith("2 to 45 s")
    assert "$0.4730" in says["seedance"]["Cost"] and "no charge" in says["h3"]["Cost"] and "480p: $0.05 a second" in says["happywan"]["Cost"]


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
            assert after["now"] and {k: after[k] for k in ("cannot", "leaves", "usd")} == \
                {k: m[k] for k in ("cannot", "leaves", "usd")}, (jid, t)
            assert after["prompt"] is None  # the prompt was written for the other model, and is kept for it


@pytest.mark.parametrize("job, target, route", [
    ({"target": "seedance", "route": "fal-seedance"}, "h3", "h3-local"), ({"target": "h3", "route": None}, "seedance", "fal-seedance"),
    ({"target": None, "route": "fal-seedance"}, "h3", "h3-local"), ({"target": "h3", "route": "my-own"}, "seedance", "my-own"),
    ({"target": "seedance", "route": "fal-seedance"}, "happywan", "happywan"), ({"target": "happywan", "route": "happywan"}, "seedance", "fal-seedance"),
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
    assert not any("voice" in x for x in got["cannot"]) and any("22 s is too long for one H3 take" in x for x in got["cannot"])
    assert got["leaves"] == []  # H3 takes a guide clip beside reference pictures
    assert "3 segments" in held(p, "ch")["seedance"]["leaves"][0]
    assert not any("library" in x for m in held(p, "bare").values() for x in m["cannot"] if "r099" in x)  # every model's


def test_the_prompt_is_read_by_each_models_own_rules(tmp_path):
    p = build(tmp_path)
    model_jobs(p)
    got = held(p, "h")
    assert got["seedance"]["prompt"]["broken"] > got["h3"]["prompt"]["broken"]
    assert not any("rompt v1" in x for m in got.values() for x in m["cannot"])  # a broken rule stops nothing: it is counted
    assert held(p, "bare")["h3"]["prompt"] is None


def test_fp_package_says_what_each_model_makes_of_a_job(tmp_path, capsys):
    p = build(tmp_path)
    model_jobs(p)
    capsys.readouterr()
    assert fp.main(["package", str(p), "sd", "--models"]) in (0, None)
    out = capsys.readouterr().out
    assert "seedance: Seedance 2.5 (fal, paid), about $" in out and "(the take is aimed at it)" in out
    assert "  cannot: 22 s is too long for one H3 take, which is 15 s at most" in out and "h3: MiniMax H3 (local ComfyUI), no charge\n" in out
    assert not (p / "jobs/sd/package.json").exists()


# --------------------------------------------------------------------------- what an aim changes, and what a run then reads
SD = dict(target="seedance", route="fal-seedance", h3=None)


def do(p: Path, *argv) -> int:
    return fp.main([argv[0], str(p), *map(str, argv[1:])]) or 0


def job_of(p: Path, jid: str = "j") -> dict:
    return next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == jid)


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


def test_an_aim_changes_the_model_and_keeps_each_ones_prompt(tmp_path, monkeypatch):
    p = build(tmp_path)
    add_job(p, "j", grade="final", refs=[("r002", "character")], **SD)
    was = job_of(p)
    assert held(p, "j")["h3"]["set"] == {"target": "h3"} and held(p, "j")["h3"]["uses"] == "from reference pictures"
    monkeypatch.setenv(fp.PANEL_MARK, "1")  # a conversation turn may aim it too: nothing is given up by it
    was["prompt"]["versions"][0]["for"] = "seedance"  # said of it as it is put aside
    assert do(p, "job", "s01", "set", "j", "--target", "h3") == 0
    assert job_of(p) == {**was, "target": "h3", "route": "h3-local", "made_by": {"target": "ai"}, "prompt": {**was["prompt"], "current": None},
                         "kept": {"seedance": {"prompt": "v1", "made": {}}}}
    assert load(p)["log"][-1]["event"] == \
        "job j set: target h3; prompt none yet (was v1); route h3-local (was fal-seedance: the h3 default)"
    assert do(p, "job", "s01", "set", "j", "--target", "seedance") == 0
    assert job_of(p) == {**was, "made_by": {"target": "ai"}}


def test_a_hand_written_job_json_is_what_the_paid_card_describes(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", duration=30, **SD)
    hand_job(p, files=("hero.png", "coat.png"), reference_videos=["clip.mp4"], reference_audios=["voice.wav"])
    got = held(p, "j")
    m = got["seedance"]
    assert m["note"] == "This take's job.json was written by hand: a generation sends what that file says (12 s, 480p)."
    assert m["usd"] == fp.sibling("takes").price_on_file(json.loads((p / "jobs/j/job.json").read_text()))[0]
    assert 0 < m["usd"] < PAID["seedance"].price("fal-seedance", "720p", 12, 12)["usd"]  # 480p for 12 s, not the job's 30 s at 720p
    assert m["cannot"][0] == "jobs/j/voice.wav is missing on disk, and jobs/j/job.json sends it"
    leaves = got["h3"]["leaves"]
    assert got["h3"]["note"] is None and "what the job.json written by hand asks for (12 s, 480p): H3 works from the take's own length and references" in leaves
    assert [x for x in leaves if "only that file names" in x] == [
        f"the {x}, which only that file names" for x in ("picture jobs/j/hero.png", "picture jobs/j/coat.png", "sound jobs/j/voice.wav")]  # the clip is the job's own guide video, named once
    hand_job(p, price=2.5)
    assert held(p, "j")["seedance"]["usd"] == 2.5
    assert held(p, "j")["seedance"]["leaves"] == ["the guide video jobs/j/clip.mp4: jobs/j/job.json, written by hand, does not name it"]


@pytest.mark.parametrize("change, says", [
    (dict(route="wavespeed"), "jobs/j/job.json names the route wavespeed, which makes the video with Kling 4.0, not Seedance"),
    (dict(route="replicate"), "names the route replicate, which makes the video with Kling 4.0, not Seedance"),
    (dict(route="nowhere"), "jobs/j/job.json names the route nowhere: Seedance runs over fal-seedance"),
    (dict(route=None), "names no route"), (dict(route=["fal-seedance"]), "names the route"),
    (dict(files=()), "jobs/j/job.json names no picture: Seedance needs at least one"),
    (dict(files=[f"p{i}.png" for i in range(31)]), "at most 30 pictures: jobs/j/job.json names 31"),
    (dict(duration=3), "in whole seconds: this take is 3 s"), (dict(duration="long"), "this take has no length yet"),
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
    ok, line = fp.run_gate(p / "jobs/j")
    assert isinstance(line, str)


def test_every_problem_is_counted_once_and_the_common_ones_are_said(tmp_path, capsys):
    p = build(tmp_path)
    add_job(p, "j", prompt=False, clip=False, refs=[("r099", "character")], **SD)
    got = held(p, "j")
    for m in got.values():
        assert has(m["shared"], "No prompt version yet") and has(m["shared"], "r099 is not in the project library")
        assert m["problems"] == m["shared"] + m["cannot"] and len(set(m["problems"])) == len(m["problems"])
        assert m["said"] == targets.count_said(len(m["problems"]), 2) and "on every model." in m["said"]
    capsys.readouterr()
    assert do(p, "package", "j", "--models") == 0
    out = capsys.readouterr().out
    assert "all refuse: r099 is not in the project library" in out and "2 problems, on every model." in out and "3 problems, 2 of them on every model." in out and "Nothing" not in out
    add_job(p, "k", clip=False, refs=[("r002", "character")], **SD)
    assert held(p, "k")["seedance"]["said"] == held(p, "k")["h3"]["said"] == "No problem found in this take for it."
    assert [targets.count_said(*n) for n in ((1, 0), (2, 2), (3, 1))] == \
        ["1 problem.", "2 problems, on every model.", "3 problems, 1 of them on every model."]


def test_the_card_says_when_a_take_passes_the_cap_or_the_films_budget(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=[("r002", "character")], **SD)  # 5 s with no guide: $2.36
    usd = held(p, "j")["seedance"]["usd"]
    money = lambda t="seedance": held(p, "j")[t]["money"]
    assert money() == [] and usd == 2.36
    log = fp.sibling("takes")
    assert log.main(["log", str(p), "cap", "--job", "j", "--usd", "2.36"]) == 0
    assert money() == []  # on the cap is not above it
    assert log.main(["log", str(p), "cap", "--job", "j", "--usd", "2"]) == 0
    assert money() == ["A Seedance 2.5 version goes $0.36 above the take's cap of $2.00 ($0.00 spent)."] and money("h3") == []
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
    assert money()[0] == "The log of versions does not read, so the take's cap could not be checked."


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


def test_a_take_of_the_other_model_is_listed_once_the_job_is_aimed_away(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, shots=["s01_sh010"], refs=[("r002", "character")], target="h3", route="h3-local", h3="ref2v")
    assert do(p, "package", "j", "--write") == 0
    assert do(p, "take", "j", "add", touch(p / "jobs/j/take_1.mp4", b"1")) == 0
    texts = lambda: [x["text"] for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "stale-take"]
    assert texts() == []
    assert do(p, "job", "s01", "set", "j", "--target", "seedance") == 0
    assert texts() == ["version 1 of j was made with MiniMax H3 (local ComfyUI); the take is aimed at Seedance 2.5 (fal, paid) now"]


def test_the_other_routes_are_the_paid_runners_own():
    from film_production.core import sends
    assert set(targets.KLING_ROUTES) | {r for routes in targets.RUN_ROUTES.values() for r in routes} == set(sends.ROUTES)
