"""Tests for scripts/film_production/fp.py (the production ledger CLI).

Every test works on a tmp_path project; the legacy shot list and its boards are synthetic, written per test.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from world_file import picture_of, read_world  # noqa: E402
from film_production import fp  # noqa: E402
from film_production.core import cut as cut_, cuts  # noqa: E402


def cut_of(proj, i=0) -> dict:
    """The cut in use of the world's film i."""
    return cuts.in_use(ledger(proj)["films"][i])


def sounds(proj) -> list[dict]:
    """The sounds on the first scene, by their short ids."""
    data = ledger(proj)
    return cuts.named(data, data["scenes"][0])


def verdicts(proj, i=0) -> list[str]:
    """What is said of the takes of the first scene's job i."""
    data = fp.Ledger(str(proj)).load().data
    sc = data["scenes"][0]
    return [cut_.verdict(data, sc, sc["jobs"][i], t) for t in sc["jobs"][i]["takes"]]


def carriers(proj) -> list[str]:
    """The jobs the first scene stands on."""
    data = fp.Ledger(str(proj)).load().data
    return [jb["id"] for jb in fp.ladder_jobs(data, data["scenes"][0])]


def one_film(sc: dict) -> tuple[dict, dict]:
    """A ledger of one film with this scene alone, as it is loaded."""
    data = {"films": [{"id": "f01"}], "scenes": [{**sc, "film": "f01"}]}
    cuts.migrate(data)
    return data, data["scenes"][0]


# A legacy house shotlist.md table (| # | time | size / angle / move | ...), invented for the tests: a bracketed note in
# `who` is dropped, a parenthesis is kept, a beat rides in the time cell, an empty cut-out cell reads as none.
SHOTLIST_ROWS = [
    ("01", "0-3 s (OPEN)", "medium close-up / eye level / push in", "kitchen", "Ada, cooks [char LoRA: ada]",
     "Ada lifts a lid and steam rolls up past her face", "on the steam -> hard cut"),
    ("02", "3-7 s (DRIFT)", "medium / chest height / track left to right", "rooftop garden", "Ada, Ben",
     "Ada and Ben walk the planter rows side by side", "none, the camera keeps moving"),
    ("03", "7-8 s (JOLT 1)", "medium / chest height / same track vector, white flash in and out", "market",
     "Ben, Cy, street vendors", "Ben and Cy duck under a falling awning", "flash, hard cut back to the garden"),
    ("04", "8-12 s (DRIFT cont.)", "wide / high angle / crane up", "rooftop garden",
     "Ada, stranger (masked) [char LoRA: ada]", "a masked stranger offers Ada a seed packet", "fade out"),
    ("05", "12-13.5 s (END)", "close-up / low angle / hold", "kitchen", "Cy", "Cy blows out the stove flame", ""),
]


@pytest.fixture
def shotlist(tmp_path):
    """(shotlist.md, boards dir): the table above and one tiny PNG per shot, `<nn>_<range>.png`, outside the project
    folder."""
    import struct
    import zlib

    def png(seed: int) -> bytes:
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        raw = b"\x00" + bytes([seed, 0, 0])
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    d = tmp_path / "shotlist_src" / "A"
    d.mkdir(parents=True)
    lines = ["# Plan A - storyboard shot list", "",
             "| # | time | size / angle / move | location | who | action | cut out | prompt used |",
             "|---|------|---------------------|----------|-----|--------|---------|-------------|"]
    for i, (nn, time, sam, where, who, action, cut) in enumerate(SHOTLIST_ROWS, 1):
        lines.append(f"| {nn} | {time} | {sam} | {where} | {who} | {action} | {cut} | seed {i}: a test prompt |")
        (d / f"{nn}_{time.split(' ')[0]}s.png").write_bytes(png(i))
    md = d / "shotlist.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md, d
TAVERN = REPO / "pipelines" / "film" / "01-premise" / "references" / "example-tavern.md"  # Track: full, 20 s

QUICK_PLAN = """SCENE 1 — Two passengers | clip 6 s | Intro @ 180 BPM (bar = 1.0 s) | intensity: low
Location: subway car
Track: quick
Purpose: This scene exists so that the audience meets the old woman.
Value: calm (+) -> dread (-) | Driver: the commuter wants quiet | Tone: menace | Type: drama
Blocking: commuter frame left, old woman frame right; never swap sides

## Structure
D1. sits — setup — intro — frame power: commuter — beats 1-2
D2. turns — turn — intro — frame power: old woman — beats 3-4
TURN = D2

## Beats
1. The commuter sits alone in the car.
2. The lights die. [added]
3. The old woman is beside him.
4. She has no eyes.

Count: 4 beats

## Shots
| id | beats | size | lens | height | move | dur | intent | cut |
|---|---|---|---|---|---|---|---|---|
| sh010 | 1-2 | medium | 35 | eye | HOLD | 3 | neutral | as the lights die: hard cut |
| sh020 | 3-4 | cu | 50 | eye 1.2m | HOLD | 3 | her empty eyes are the scene | held to the end of the clip |

## Floor plan
Action line: commuter to old woman; every camera stays on the window side.
Journeys: nobody travels.
Cameras: sh010 2 m from the bench at eye height; sh020 1 m from her face.

## Runtime
Total: 6 s | Beats: 4 | Per beat: 1.50 s | Budget: 1.6-1.9 s per beat

## Shot notes
[sh010 | ALONE] He sits frame left. Because: the setup.
[sh020 | EYES] She fills the frame. Because: the turn.

## Ledger and checks
Signature moves used: none
Mode: sheet
Rhythm check: pass
"""


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path / "proj"


def run(capsys, *args):
    code = fp.main([str(a) for a in args])
    out, err = capsys.readouterr()
    return code, out, err


def ok(capsys, *args):
    code, out, err = run(capsys, *args)
    assert code == 0, f"{args} -> {code}\n{out}\n{err}"
    return out


def ledger(proj) -> dict:
    return read_world(proj)


def scene(proj, sid="s01") -> dict:
    return next(s for s in ledger(proj)["scenes"] if s["id"] == sid)


def touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def init(capsys, proj):
    ok(capsys, "init", proj, "--title", "Test Waltz", "--bpm", "180", "--length", "36")
    ok(capsys, "scene", proj, "add", "s01", "--name", "One dance", "--purpose", "test")


STEP_PREFIX = re.compile(r"NEXT: step (1/6 idea|2/6 script|3/6 storyboard|4/6 assets|5/6 shoot|"
                         r"6/6 cut) \| ")


def next_line(capsys, proj) -> str:
    """The NEXT line with its six-step prefix checked and stripped ('NEXT: step 3/6 storyboard | s01 beats: ...' ->
    'NEXT: s01 beats: ...'); the prefixes themselves are asserted in test_six_step_vocabulary."""
    out = ok(capsys, "next", proj).strip()
    assert out.startswith("NEXT: ")
    if out.startswith("NEXT: done:"):
        return out
    assert STEP_PREFIX.match(out), out
    return "NEXT: " + out[STEP_PREFIX.match(out).end():]


def stills_out(proj, sid="s01", ver="v001") -> Path:
    """A stills version folder as the stills step leaves it: approved boards, a contact sheet, a shot list."""
    d = proj / "stills" / sid / ver
    touch(d / f"sh010_tavern_door_{ver}.png", f"board {ver}")
    touch(d / f"sh020_bar_{ver}.png", f"board 2 {ver}")
    touch(d / f"CONTACT_{ver}.jpg", "contact")
    touch(d / "SHOTLIST.md", "| id | still |")
    return d


def blockout_out(proj, ver="v001", shots=("sh010",)) -> tuple[Path, Path]:
    """A blender-blockout --out folder (guide_vNNN.mp4 + sheet) and one slice_jobs --out folder under jobs/, outside
    the blockout folder as slice_jobs requires, with its jobs.json."""
    out = proj / "blockout" / "s01"
    guide = touch(out / f"guide_{ver}.mp4", f"guide {ver}")
    touch(out / f"handoff_{ver}.md", f"sheet {ver}")
    clip = touch(proj / "jobs" / f"s01_{ver}" / f"guide_{ver}_job01.mp4", f"clip {ver}")
    touch(clip.parent / "jobs.json", json.dumps({"guide": guide.name, "clips": [{"clip": clip.name,
                                                                                 "shots": list(shots)}]}))
    return guide, clip


# --------------------------------------------------------------------------- init / bible
def test_missing_ledger_exits_2(capsys, proj):
    code, out, err = run(capsys, "status", proj)
    assert code == 2
    assert "no ledger at" in err and "run fp init" in err and "Traceback" not in err


def test_init(capsys, proj):
    out = ok(capsys, "init", proj, "--title", "Test Waltz", "--bpm", "180", "--length", "36")
    d = ledger(proj)
    # v2 since 2026-11-01: the ladder starts at beats and gains previs + blockout (director's ruling);
    # v3 since 2026-11-02: the stills rung between plan and previs (the six-step process reset)
    # v4 since 2026-12-20: project story/script slots, the reference library, project learnings
    # v5 since 2026-12-21: films (story, script, finish per film), locks, asset states
    assert d["schema"] == "film_production/v6" and d["project"] == "proj" and d["title"] == "Test Waltz"
    assert d["format"] == {"aspect": "16:9", "fps": 24, "target_length_s": 36, "bpm": 180, "meter": "3/4", "bar_s": 1}
    assert d["route"] == {"video": "seedance-2.5", "platform": "fal", "stills": "krea2", "previs": "blender-clay"}
    assert d["artifacts"] == {"song": {"current": None, "versions": []}} and d["locks"] == []
    assert [(f["id"], f["title"], f["target_length_s"], cuts.finished(f)) for f in d["films"]] == [("f01", "Test Waltz", 36, None)]
    assert d["films"][0]["artifacts"] == {k: {"current": None, "versions": []} for k in ("story", "script")}
    assert d["library"] == [] and d["learnings"] == []
    assert d["log"][-1]["event"].startswith("init") and d["updated"].endswith("Z")
    assert "NEXT: step 1/6 idea | project story: write the story" in out  # a project starts from its story now
    code, _, err = run(capsys, "init", proj, "--title", "again")
    assert code == 1 and "already exists" in err


def test_corrupt_ledger_exits_2(capsys, proj):
    touch(proj / "production.json", "{not json")
    code, _, err = run(capsys, "status", proj)
    assert code == 2 and "ledger corrupt" in err


def test_cast_location_scene_bible(capsys, proj):
    init(capsys, proj)
    sheet = touch(proj / "refs" / "bronson.png")
    ok(capsys, "cast", proj, "add", "Bronson", "--sheet", sheet, "--height", "6'8\"", "--colour", "red",
       "--lora", "krea2\\char\\sir_bronson.safetensors")
    ok(capsys, "cast", proj, "add", "Bronson", "--voice", touch(proj / "voice" / "b.mp3"))
    plate = touch(proj / "refs" / "hall.png")
    ok(capsys, "location", proj, "add", "gold ballroom", "--plate", plate)
    ok(capsys, "scene", proj, "add", "s02", "--name", "Second")
    ok(capsys, "bible", proj, "set", "canon", "memory:project_dnd_campaign_story.md")
    ok(capsys, "bible", proj, "set", "lessons", "tasks/lessons.md")
    ok(capsys, "bible", proj, "set", "lessons", "tasks/lessons/krea.md")
    ok(capsys, "bible", proj, "set", "story", touch(proj / "story.md"))
    b = ledger(proj)["bible"]
    assert b["cast"]["Bronson"] == {"guises": [{"id": "g01", "picture": "r001"}], "height": "6'8\"", "colour": "red",
                                    "made_by": {"height": "hand", "colour": "hand"}, "lora": "krea2\\char\\sir_bronson.safetensors", "voice": "voice/b.mp3"}
    assert b["locations"] == {"gold ballroom": {"guises": [{"id": "g01", "picture": "r002"}]}}
    assert [(x["path"], x["sha1"]) for x in ledger(proj)["library"]] == [(f"refs/{n}.png", fp.file_sha1(proj / f"refs/{n}.png")) for n in ("bronson", "hall")]
    assert b["canon"] == "memory:project_dnd_campaign_story.md" and b["story"] == "story.md"
    assert b["lessons"] == ["tasks/lessons.md", "tasks/lessons/krea.md"]
    assert [s["id"] for s in ledger(proj)["scenes"]] == ["s01", "s02"]
    assert [s["order"] for s in ledger(proj)["scenes"]] == [1, 2]
    assert "Bronson" in ok(capsys, "cast", proj, "list")
    assert "gold ballroom" in ok(capsys, "location", proj, "list")
    assert "s02" in ok(capsys, "scene", proj, "list")


# --------------------------------------------------------------------------- versions
def test_the_newest_version_is_in_use_and_keep_is_a_mark(capsys, proj):
    """Lighter approvals (2026-12-22): registering makes a version the one in use; "keep" says which one the director
    likes, changes nothing else and can be taken back; "use" goes back to another version."""
    init(capsys, proj)
    p1 = touch(proj / "plans" / "PLAN_v1.md", QUICK_PLAN)
    p2 = touch(proj / "plans" / "PLAN_v2.md", QUICK_PLAN + "\n")
    ok(capsys, "plan", proj, "s01", "add", p1, "--note", "first")
    ok(capsys, "plan", proj, "s01", "add", p2)
    plan = scene(proj)["plan"]
    assert [v["v"] for v in plan["versions"]] == ["v1", "v2"] and plan["current"] == "v2"
    v1 = plan["versions"][0]
    assert v1["path"] == "plans/PLAN_v1.md" and v1["note"] == "first" and v1["verdict"] == "pending"
    assert v1["bytes"] == p1.stat().st_size and len(v1["sha1"]) == 40 and v1["date"].endswith("Z")

    ok(capsys, "review", proj, "s01", "plan", "v2", "keep")
    ok(capsys, "review", proj, "s01", "plan", "v1", "keep")  # two versions may be kept; the one in use does not move
    plan = scene(proj)["plan"]
    assert [v["verdict"] for v in plan["versions"]] == ["approved", "approved"] and plan["current"] == "v2"
    ok(capsys, "review", proj, "s01", "plan", "v2", "unkeep")
    out = ok(capsys, "review", proj, "s01", "plan", "v1", "use")
    plan = scene(proj)["plan"]
    assert "v1" in out and plan["current"] == "v1" and [v["verdict"] for v in plan["versions"]] == ["approved", "pending"]
    assert any("in use (was v2)" in e["event"] for e in ledger(proj)["log"][-2:])
    raw = ledger(proj)
    for act, msg in (("use", "already"), ("approve", "invalid choice"), ("reject", "invalid choice")):
        code, _, err = run(capsys, "review", proj, "s01", "plan", "v1", act)
        assert code == 1 and msg in err, (act, err)
    assert ledger(proj) == raw
    # a scene's status follows what exists, not what is marked
    assert scene(proj)["status"] == "setup"
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    assert scene(proj)["status"] == "plan"


def test_a_note_and_going_back_say_what_is_wrong_with_a_version(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "previs" / "v1.mp4"))
    ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "previs" / "v2.mp4", "2"), "--parent", "v1")
    ok(capsys, "review", proj, "s01", "previs", "1", "use", "--note", "v2's camera drifts", "--t", "5.5")
    sl = scene(proj)["artifacts"]["previs"]
    assert sl["current"] == "v1" and [x["verdict"] for x in sl["versions"]] == ["pending", "pending"]
    assert sl["versions"][1]["parent"] == "v1"
    note = sl["versions"][0]["notes"][0]
    assert (note["t"], note["text"], note["by"]) == (5.5, "v2's camera drifts", "director")
    code, _, err = run(capsys, "art", proj, "s01", "previs", "add", proj / "previs" / "v2.mp4", "--parent", "v9")
    assert code == 1 and "no version v9" in err


def test_note_targets(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "refs.png"))
    ok(capsys, "note", proj, "s01", "refs", "v1", "--text", "add Fury's horns", "--t", "0", "--by", "claude")
    ok(capsys, "note", proj, "s01", "--text", "scene-level thought")
    sc = scene(proj)
    note = sc["artifacts"]["refs"]["versions"][0]["notes"][0]
    assert note["t"] == 0 and note["by"] == "claude"
    assert sc["notes"][0]["text"] == "scene-level thought" and "t" not in sc["notes"][0]
    code, _, err = run(capsys, "note", proj, "s01", "take", "1", "--text", "x")
    assert code == 1 and "versions belong to takes" in err


def test_unknown_kind_for_scope_is_one_line_error(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    f = touch(proj / "x.md")
    for scope, kind in (("s01_01", "plan"), ("s01", "board"), ("s01", "prompt")):
        code, out, err = run(capsys, "art", proj, scope, kind, "add", f)
        assert code == 1 and err.count("\n") == 1 and "kind" in err and "Traceback" not in err
    code, _, err = run(capsys, "art", proj, "nope", "refs", "add", f)
    assert code == 1 and "unknown scope nope" in err
    code, _, err = run(capsys, "art", proj, "s01", "refs", "add", proj / "missing.png")
    assert code == 1 and "file or directory not found" in err
    code, _, err = run(capsys, "review", proj, "s01", "refs", "v1", "maybe")
    assert code == 1 and "Traceback" not in err


def test_shot_add_and_id_clash(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_05", "--range", "12", "13.5", "--beat", "PUNCH 2", "--cast",
       "Zephyros, Fury", "--cut-out", "tear", "--keyframe")
    sh = scene(proj)["shots"][0]
    assert sh["range_s"] == [12, 13.5] and sh["cast"] == ["Zephyros", "Fury"] and sh["keyframe_candidate"] is True
    assert sh["cut_out"] == "tear" and sh["artifacts"]["board"] == {"current": None, "versions": []}
    code, _, err = run(capsys, "scene", proj, "add", "s01_05", "--name", "clash")
    assert code == 1 and "already a shot" in err


# --------------------------------------------------------------------------- shotlist import
def test_shots_import_legacy_shotlist(capsys, proj, shotlist):
    SHOTLIST, SHOTLIST_DIR = shotlist
    init(capsys, proj)
    before = SHOTLIST.read_bytes()
    out = ok(capsys, "shots", proj, "s01", "import", SHOTLIST, "--boards-dir", SHOTLIST_DIR)
    assert "5 shots new" in out and "5 boards registered" in out
    shots = scene(proj)["shots"]
    assert [s["id"] for s in shots] == [f"s01_{i:02d}" for i in range(1, 6)]
    s03 = shots[2]
    assert s03["location"] == "market"
    assert s03["cast"] == ["Ben", "Cy", "street vendors"]
    assert s03["range_s"] == [7, 8] and s03["beat"] == "JOLT 1"
    assert (s03["size"], s03["angle"], s03["move"]) == ("medium", "chest height", "same track vector, white flash in and out")
    assert s03["cut_out"].startswith("flash, hard cut back") and s03["keyframe_candidate"] is False
    assert shots[0]["cast"] == ["Ada", "cooks"] and shots[0]["range_s"] == [0, 3] and shots[0]["beat"] == "OPEN"
    assert shots[3]["beat"] == "DRIFT cont." and shots[3]["cast"] == ["Ada", "stranger (masked)"]
    assert shots[4]["range_s"] == [12, 13.5] and shots[4]["cut_out"] is None
    for sh in shots:
        board = sh["artifacts"]["board"]
        assert board["current"] == "v1" and len(board["versions"]) == 1
        v1 = board["versions"][0]
        assert v1["verdict"] == "pending" and Path(v1["path"]).name.startswith(sh["id"][-2:] + "_")
        assert Path(v1["path"]).is_absolute()  # outside the project folder -> absolute
    assert SHOTLIST.read_bytes() == before

    # re-import: fields update, artifacts and marks are kept, no duplicate boards
    ok(capsys, "review", proj, "s01_03", "board", "v1", "keep")
    copy = touch(proj / "shotlist.md", SHOTLIST.read_text(encoding="utf-8").replace("| market |", "| night market |"))
    out = ok(capsys, "shots", proj, "s01", "import", copy, "--boards-dir", SHOTLIST_DIR)
    assert "0 shots new, 5 updated, 0 boards registered" in out
    s03 = scene(proj)["shots"][2]
    assert s03["location"] == "night market" and len(s03["artifacts"]["board"]["versions"]) == 1
    assert s03["artifacts"]["board"]["versions"][0]["verdict"] == "approved" and s03["status"] == "board"
    assert len(scene(proj)["shots"]) == 5


def test_parse_shotlist_tolerates_odd_rows():
    text = ("intro\n\n| # | time | size / angle / move | who | action |\n|---|---|---|---|---|\n"
            "| 1 | 4 s | wide | A [x], B | runs \\| jumps |\n| 2 | soon | close-up / low | | |\n\nafter\n")
    rows, warnings = fp.parse_shotlist(text)
    assert [r["nn"] for r in rows] == ["01", "02"]
    assert rows[0]["fields"]["range_s"] == [4, 4] and rows[0]["fields"]["cast"] == ["A", "B"]
    assert rows[0]["fields"]["action"] == "runs | jumps" and rows[0]["fields"]["size"] == "wide"
    assert rows[0]["fields"]["angle"] is None and "location" not in rows[0]["fields"]
    assert "range_s" not in rows[1]["fields"] and rows[1]["fields"]["angle"] == "low"
    assert warnings == ["shot 02: no time range in 'soon'"]


# --------------------------------------------------------------------------- jobs, takes, costs, status
def test_jobs_takes_cost_status(capsys, proj, shotlist):
    SHOTLIST, SHOTLIST_DIR = shotlist
    init(capsys, proj)
    ok(capsys, "shots", proj, "s01", "import", SHOTLIST, "--boards-dir", SHOTLIST_DIR)
    code, _, err = run(capsys, "job", proj, "s01", "add", "poc", "--shots", "s01_01,s01_99", "--route", "fal-seedance",
                       "--duration", "9")
    assert code == 1 and "s01_99" in err
    ok(capsys, "job", proj, "s01", "add", "poc", "--shots", "s01_01,s01_02,s01_03", "--route", "fal-seedance",
       "--duration", "9", "--video", touch(proj / "jobs" / "poc" / "clay.mp4"), "--images", "11", "--audio", "0")
    ok(capsys, "art", proj, "poc", "prompt", "add", touch(proj / "jobs" / "poc" / "prompt.txt"))
    ok(capsys, "take", proj, "poc", "add", touch(proj / "jobs" / "poc" / "take_1.mp4", "t1"), "--usd", "5.11",
       "--request-id", "01a1")
    ok(capsys, "take", proj, "poc", "1", "reject", "--note", "glitch rendered as a dissolve", "--t", "5")
    ok(capsys, "take", proj, "poc", "add", touch(proj / "jobs" / "poc" / "take_2.mp4", "t2"), "--usd", "4")
    ok(capsys, "take", proj, "poc", "2", "approve")
    ok(capsys, "cost", proj, "add", "--usd", "5.65", "--what", "Kling 4.0 story test", "--route", "fal-kling")
    job = scene(proj)["jobs"][0]
    assert job["inputs"] == {"video": "jobs/poc/clay.mp4", "images": 11, "audio": 0}
    t1, t2 = job["takes"]
    assert (t1["n"], t1["path"], t1["usd"], t1["request_id"], t1["verdict"]) == (1, "jobs/poc/take_1.mp4", 5.11, "01a1", "rejected")
    assert t1["notes"][0]["t"] == 5 and t1["notes"][0]["text"] == "glitch rendered as a dissolve"
    assert t2["verdict"] == "used" and verdicts(proj) == ["rejected", "approved"]
    # status is the unbroken run from beats: a picked take without beats stays "setup"
    assert scene(proj)["status"] == "setup"

    # approving a later take supersedes the earlier approved one
    ok(capsys, "take", proj, "poc", "add", touch(proj / "jobs" / "poc" / "take_3.mp4", "t3"))
    ok(capsys, "take", proj, "poc", "3", "approve")
    assert verdicts(proj) == ["rejected", "superseded", "approved"]
    code, _, err = run(capsys, "take", proj, "poc", "9", "approve")
    assert code == 1 and "no version 9" in err
    code, _, err = run(capsys, "take", proj, "poc", "1", "approve", "--usd", "3")
    assert code == 1 and "take add" in err

    out = ok(capsys, "status", proj)
    lines = out.splitlines()
    assert "spend $14.76 to date = versions $9.11 + other costs $5.65" in lines[2]
    assert "1 version(s) unpriced" in lines[2]
    assert any("boards 5/5 kept 0" in line for line in lines)
    # a job added with no grade is a draft (2026-12-20)
    assert any("take poc [s01_01,s01_02,s01_03] draft" in line and "#1 rejected $5.11" in line
               and "#3 approved $?" in line for line in lines), out
    assert lines[-1].startswith("NEXT: ")
    assert json.loads(ok(capsys, "status", proj, "--json"))["costs"][0]["usd"] == 5.65


def test_take_add_adopts_history(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "poc", "--shots", "s01_01", "--route", "fal-seedance", "--duration", "9")
    ok(capsys, "take", proj, "poc", "add", touch(proj / "take_1.mp4", "1"), "--usd", "5.11", "--request-id", "01a1",
       "--date", "2026-10-30T18:00:00Z", "--verdict", "rejected", "--note", "glitch rendered as a dissolve", "--t", "5")
    ok(capsys, "take", proj, "poc", "add", touch(proj / "take_2.mp4", "2"), "--verdict", "approved")
    ok(capsys, "take", proj, "poc", "add", touch(proj / "take_3.mp4", "3"), "--verdict", "approved",
       "--note", "the keeper")
    ok(capsys, "take", proj, "poc", "add", touch(proj / "take_4.mp4", "4"), "--note", "seed 7, prompt v1")
    t1, t2, t3, t4 = scene(proj)["jobs"][0]["takes"]
    assert (t1["date"], t1["verdict"], t1["usd"], t1["request_id"]) == ("2026-10-30T18:00:00Z", "rejected", 5.11, "01a1")
    assert t1["notes"] == [{"t": 5, "text": "glitch rendered as a dissolve", "by": "director",
                            "date": "2026-10-30T18:00:00Z"}]
    assert verdicts(proj)[1:] == ["superseded", "approved", "pending"]
    assert t3["notes"][0]["by"] == "director" and t4["notes"][0]["by"] == "claude" and "note" not in t4
    take3_event = ledger(proj)["log"][-2]["event"]
    assert "take poc/3 added (approved)" in take3_event and "superseded take 2" in take3_event
    for bad, msg in ((["--t", "3"], "--t anchors"), (["--date", "last week"], "is not a calendar date"),
                     (["--verdict", "maybe"], "invalid choice")):
        code, _, err = run(capsys, "take", proj, "poc", "add", proj / "take_4.mp4", *bad)
        assert code == 1 and msg in err
    code, _, err = run(capsys, "take", proj, "poc", "1", "approve", "--date", "2026-10-30")
    assert code == 1 and "apply to take add" in err
    assert len(scene(proj)["jobs"][0]["takes"]) == 4


# --------------------------------------------------------------------------- next
# Rewritten 2026-11-01 for the new ladder (beats -> plan -> previs -> blockout -> refs -> prompt -> draft -> final):
# the boards rung it walked is retired.
def test_next_progression(capsys, proj):
    ok(capsys, "init", proj, "--title", "Ladder")
    # 2026-12-20: a project starts from its story and script while no scene has beats
    assert next_line(capsys, proj).startswith("NEXT: project story: write the story")
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md", "# story"))
    assert next_line(capsys, proj).startswith("NEXT: project script: write the script")  # no verdict in between
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script.md", "# script"))
    assert "NEXT: (no scenes) beats:" in next_line(capsys, proj)
    ok(capsys, "scene", proj, "add", "s01", "--name", "One dance")
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 beats:") and "/cinematic-director stage 1" in line

    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    assert scene(proj)["status"] == "beats"
    assert next_line(capsys, proj).startswith("NEXT: s01 plan: /cinematic-director stage 2")

    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    assert scene(proj)["track"] == "full" and scene(proj)["plan"]["versions"][0]["track"] == "full"
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 stills: shot stills") and "stills add stills/s01/vNNN" in line
    ok(capsys, "art", proj, "s01", "stills", "add", stills_out(proj))
    assert scene(proj)["status"] == "stills"
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 previs (track full): /blender-previs from the stills") and "--t" in line
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "early_refs.png"))
    assert scene(proj)["status"] == "stills"  # early refs do not jump the run past the pre-vis

    ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "previs" / "s01" / "v001" / "contact_sheet_v001.png").parent)
    assert scene(proj)["status"] == "previs"
    assert next_line(capsys, proj).startswith("NEXT: s01 blockout (track full): /blender-blockout")

    guide, clip = blockout_out(proj)
    ok(capsys, "art", proj, "s01", "blockout", "add", guide)
    assert scene(proj)["status"] == "refs"  # the early refs join the run once blockout closes the gap
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 prompt: slice blockout v1") and "--clip" in line

    ok(capsys, "shots", proj, "s01", "import", TAVERN)
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance", "--duration", "4",
       "--clip", clip)
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 prompt: slice blockout v1") and "s01_sh020, s01_sh030" in line  # shots no job carries
    d = ledger(proj)
    d["scenes"][0]["shots"] = d["scenes"][0]["shots"][:1]
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 prompt: /seedance-prompt-writing") and "j1 prompt add" in line
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "prompt.txt"))
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 draft: dry-run j1") and "runner registers the version" in line

    ok(capsys, "take", proj, "j1", "add", touch(proj / "take_1.mp4"), "--usd", "1.5")
    assert next_line(capsys, proj).startswith("NEXT: s01 take: the director picks version 1 of j1 -> fp take")
    ok(capsys, "take", proj, "j1", "1", "reject")
    assert next_line(capsys, proj).startswith("NEXT: s01 final: no version of j1 is in the cut; apply the fix-ladder rung")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "take_2.mp4", "2"), "--usd", "1.5")
    ok(capsys, "take", proj, "j1", "2", "approve")
    assert scene(proj)["status"] == "final"
    assert next_line(capsys, proj).startswith("NEXT: (all scenes) finish:")
    ok(capsys, "gate", proj, "finish", "pass", "--evidence", "out/final.mp4")
    assert next_line(capsys, proj) == "NEXT: done: every scene has its versions in the cut and the film is finished"
    ok(capsys, "art", proj, "project", "song", "add", touch(proj / "song.md"))
    assert same_step(capsys, proj, "f01") == ["step 6/6 cut"]  # a song asks for nothing
    assert next_line(capsys, proj).startswith("NEXT: done:")


def test_next_quick_track_skips_previs(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    plan = touch(proj / "plan_quick.md", QUICK_PLAN)
    out = ok(capsys, "plan", proj, "s01", "add", plan)
    assert "track quick" in out and scene(proj)["track"] == "quick"
    assert next_line(capsys, proj).startswith("NEXT: s01 stills:")  # the quick track keeps the stills rung
    ok(capsys, "art", proj, "s01", "stills", "add", stills_out(proj))
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 blockout (track quick): /blender-blockout")  # no previs rung on quick
    status = ok(capsys, "status", proj)
    assert "track quick" in status and "previs   -  (skipped: quick track)" in status
    guide, clip = blockout_out(proj)
    ok(capsys, "art", proj, "s01", "blockout", "add", guide)
    assert scene(proj)["status"] == "blockout"
    assert next_line(capsys, proj).startswith("NEXT: s01 prompt:")

    # the director switches the scene to full: previs becomes the next rung again
    ok(capsys, "scene", proj, "track", "s01", "full")
    assert scene(proj)["status"] == "stills"
    assert next_line(capsys, proj).startswith("NEXT: s01 previs (track full)")
    for bad in (["track", "s01", "fast"], ["track", "s01"], ["add", "s02", "quick", "--name", "x"]):
        code, _, err = run(capsys, "scene", proj, *bad)
        assert code == 1 and "Traceback" not in err
    # the track the director chose stays, whichever plan is in use
    touch(proj / "plan_full.md", QUICK_PLAN.replace("Track: quick", "Track: full"))
    ok(capsys, "plan", proj, "s01", "add", proj / "plan_full.md")
    assert scene(proj)["track"] == "full"
    out = ok(capsys, "review", proj, "s01", "plan", "v1", "use")
    assert scene(proj)["track"] == "full" and "names the track quick; the scene stays on full, the track you chose" in out


def test_beats_and_blockout_kinds(capsys, proj):
    init(capsys, proj)
    (proj / "beats_dir").mkdir(parents=True)
    code, _, err = run(capsys, "art", proj, "s01", "beats", "add", proj / "beats_dir")
    assert code == 1 and "file not found" in err  # beats are one markdown file
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"), "--note", "11 beats")
    ok(capsys, "note", proj, "s01", "beats", "v1", "--text", "strike beat 7", "--by", "director")
    assert scene(proj)["artifacts"]["beats"]["versions"][0]["notes"][0]["text"] == "strike beat 7"

    g1, _ = blockout_out(proj, "v001")
    g2, _ = blockout_out(proj, "v002")
    code, _, err = run(capsys, "art", proj, "s01", "blockout", "add", g1.parent)
    assert code == 1 and "file not found" in err  # the blockout version is its guide file, never the folder
    ok(capsys, "art", proj, "s01", "blockout", "add", g1)
    ok(capsys, "art", proj, "s01", "blockout", "add", g2, "--note", "head turn keyed")
    ok(capsys, "review", proj, "s01", "blockout", "v2", "keep", "--note", "the head turn reads")
    sl = scene(proj)["artifacts"]["blockout"]
    assert [x["verdict"] for x in sl["versions"]] == ["pending", "approved"] and sl["current"] == "v2"
    assert sl["versions"][1]["notes"][-1]["text"] == "the head turn reads"
    assert "all 3 registered files present and unchanged" in ok(capsys, "verify", proj)


def test_retire_takes_versions_off_the_ladder(capsys, proj):
    init(capsys, proj)
    for name in ("A", "B", "C"):
        ok(capsys, "plan", proj, "s01", "add", touch(proj / f"plan_{name}.md", name), "--note", f"concept {name}")
    ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "clay_A.mp4", "A"))
    reason = "2026-11-01 process reset: concept material, kept as history; restart at beats"
    for v in ("v1", "v2", "v3"):
        ok(capsys, "art", proj, "s01", "plan", "retire", v, "--note", reason)
    ok(capsys, "art", proj, "s01", "previs", "retire", "v1")  # a reason is optional
    sc = scene(proj)
    assert not sc["artifacts"]["previs"]["versions"][0].get("notes")
    assert [x["verdict"] for x in sc["plan"]["versions"]] == ["retired"] * 3 and sc["plan"]["current"] is None
    assert sc["plan"]["versions"][0]["retired_from"] == "pending"
    assert sc["plan"]["versions"][0]["notes"][-1] == {"text": reason, "by": "claude",
                                                      "date": sc["plan"]["versions"][0]["notes"][-1]["date"]}
    assert sc["artifacts"]["previs"]["current"] is None
    # no beats and no story yet: the recommended path starts from the story (2026-12-20)
    assert next_line(capsys, proj).startswith("NEXT: project story: write the story")
    assert "versions 3: retired 3" in ok(capsys, "status", proj)
    code, _, err = run(capsys, "art", proj, "s01", "plan", "retire", "v1", "--note", "again")
    assert code == 1 and "already retired" in err
    assert "all 4 registered files present and unchanged" in ok(capsys, "verify", proj)
    # retiring the version in use hands over to the newest that is left
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "r1.png", "1"))
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "r2.png", "2"))
    ok(capsys, "art", proj, "s01", "refs", "retire", "v2", "--note", "wrong palette")
    assert scene(proj)["artifacts"]["refs"]["current"] == "v1"


def test_a_plan_is_checked_when_it_comes_into_use_and_the_problems_are_notices(capsys, proj):
    """What approving a plan checked is said when the plan is registered or gone back to; nothing is refused."""
    init(capsys, proj)
    bad = touch(proj / "plan_bad.md", QUICK_PLAN.replace("| sh020 | 3-4 |", "| sh020 | 4 |"))
    out = ok(capsys, "plan", proj, "s01", "add", bad)
    said = [x for x in out.splitlines() if x.startswith("notice: plan v1 of s01: ")]
    assert said and any("beat 3" in x for x in said) and scene(proj)["plan"]["current"] == "v1"
    two_places = QUICK_PLAN.replace("Location: subway car\n", "Locations: subway car, platform\n")
    out = ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_two.md", two_places))
    assert "notice: plan v2 of s01: Track: quick allows one location but Location names 2: subway car, platform" in out
    out = ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_good.md", QUICK_PLAN))
    assert "notice:" not in out
    assert "beat 3" in ok(capsys, "review", proj, "s01", "plan", "v1", "use")
    # the track switch to quick says what the plan in use has over the quick limits, and switches
    ok(capsys, "plan", proj, "s01", "add", TAVERN)  # 20 s, 5 shots, Track: full
    assert scene(proj)["track"] == "full"
    out = ok(capsys, "scene", proj, "track", "s01", "quick")
    assert "runs 20 s (quick allows 15 s)" in out and "has 5 shots (quick allows 4)" in out
    assert scene(proj)["track"] == "quick"


def test_run_gate_for_runners(capsys, proj):
    """Lighter approvals (2026-12-22): a run starts on what exists. What is missing or older than what is in use is
    listed in the line; a final stops only on what would make it another run than the job says."""
    init(capsys, proj)
    ok(capsys, "shots", proj, "s01", "import", TAVERN)
    ok(capsys, "job", proj, "s01", "add", "j0", "--shots", "s01_sh010", "--route", "r", "--duration", "4")
    capsys.readouterr()
    assert fp.run_gate(proj.parent / "nowhere")[0] is True  # no ledger: not a ledger job
    okay, line = fp.run_gate(proj / "jobs" / "not_listed")
    assert okay and "nothing to check" in line
    for grade in ("draft", "final"):  # nothing before it: no step refuses it, only the missing prompt does, at either grade
        ok(capsys, "job", proj, "s01", "grade", "j0", grade)
        okay, line = fp.run_gate(proj / "jobs" / "j0")
        assert not okay and line.startswith("ledger: take j0 cannot run: take j0 has no prompt yet")
    ok(capsys, "art", proj, "j0", "prompt", "add", touch(proj / "jobs" / "j0" / "prompt.txt", "words"))
    okay, line = fp.run_gate(proj / "jobs" / "j0")
    assert okay and line.startswith("ledger: take j0 is a final; notices: ")
    assert "the scene One dance has no beats list, plan, stills, pre-vis, blockout, reference pictures or guide clip yet: a video is generated without them too" in line
    assert "(step" not in line and "pending" not in line and "approv" not in line

    clip = met_ladder(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance", "--duration", "4",
       "--clip", clip, "--grade", "final")
    jd = proj / "jobs" / "j1"
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(jd / "prompt.txt", "words"))
    assert fp.run_gate(jd, strict=True) == (True, "ledger: take j1 is a final")  # nothing missing: no notices
    # a job.json written by hand is never rewritten: what it leaves out is said, and it runs
    touch(proj / "other.mp4", "another clip")
    for videos in ([], ["../../other.mp4"]):
        touch(jd / "job.json", json.dumps({"inputs": {"reference_videos": videos}}))
        okay, line = fp.run_gate(jd)
        assert okay and "the take's inputs were written by hand and leave out the guide clip: the run does not send it" in line, line
    (jd / "job.json").unlink()
    clip.write_text("re-encoded", encoding="utf-8")
    okay, line = fp.run_gate(jd)
    assert okay and "notices: " in line and "guide_v001_job01.mp4" in line  # changed on disk: said
    clip.unlink()
    okay, line = fp.run_gate(jd)
    assert not okay and "guide_v001_job01.mp4" in line and "missing" in line  # gone: it cannot be sent
    touch(clip, "clip v001")
    g2, _ = blockout_out(proj, "v002")
    ok(capsys, "art", proj, "s01", "blockout", "add", g2)
    okay, line = fp.run_gate(jd)
    assert okay and "the guide clip was cut from blockout v1; v2 is the one in use" in line
    ok(capsys, "review", proj, "s01", "blockout", "v1", "use")
    assert fp.run_gate(jd) == (True, "ledger: take j1 is a final")


# --------------------------------------------------------------------------- new shots parser
def test_shots_import_plan_table_and_cutlist(capsys, proj):
    init(capsys, proj)
    out = ok(capsys, "shots", proj, "s01", "import", TAVERN)
    assert "5 shots new" in out
    shots = scene(proj)["shots"]
    assert [s["id"] for s in shots] == ["s01_sh010", "s01_sh020", "s01_sh030", "s01_sh040", "s01_sh050"]
    assert [s["range_s"] for s in shots] == [[0, 4], [4, 6], [6, 10], [10, 14], [14, 20]]  # cumulative from dur
    s2 = shots[1]
    assert (s2["beats"], s2["size"], s2["lens"], s2["height"], s2["move"]) == (["3"], "mws", 35, "eye", "tilt up (character movement)")
    assert s2["intent"].startswith("the move only follows") and s2["cut_out"] == "as his weight settles: hard cut"

    bad = touch(proj / "bad_plan.md", TAVERN.read_text(encoding="utf-8").replace("| sh020 | 3 |", "| sh020 | 4 |"))
    code, _, err = run(capsys, "shots", proj, "s01", "import", bad)
    assert code == 1 and "plan fails beats_check" in err and "Traceback" not in err

    # a blockout cut list: ranges from the build, lens from the camera
    cut = touch(proj / "cutlist_v001.json", json.dumps({"fps": 24, "shots": [
        {"id": "sh010", "frames": [1, 96], "start_s": 0.0, "end_s": 4.0, "lens_mm": [35.0, 35.0]},
        {"id": "sh020", "frames": [97, 144], "start_s": 4.0, "end_s": 6.0, "lens_mm": [35.0, 35.0]}]}))
    out = ok(capsys, "shots", proj, "s01", "import", cut)
    assert "0 shots new, 2 updated" in out
    s1 = scene(proj)["shots"][0]
    assert s1["range_s"] == [0, 4] and s1["lens"] == 35 and s1["size"] == "wide"  # plan cells kept
    code, _, err = run(capsys, "shots", proj, "s01", "import", touch(proj / "x.json", '{"shots": [{"id": 1}]}'))
    assert code == 1 and "not a blockout cut list" in err

    ok(capsys, "board", proj)
    assert "| s01_sh020 | 4-6 s | beats 3 | mws / eye / tilt up (character movement) |" in \
        (proj / "production.md").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- job clips
def test_job_clip_records_blockout_and_goes_stale(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shots", proj, "s01", "import", TAVERN)
    g1, c1 = blockout_out(proj, "v001")
    code, _, err = run(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance",
                       "--duration", "4", "--clip", c1)
    assert code == 1 and "no blockout version" in err
    ok(capsys, "art", proj, "s01", "blockout", "add", g1)
    code, out, err = run(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance",
                         "--duration", "4", "--clip", c1)
    assert code == 0 and not err
    job = scene(proj)["jobs"][0]
    assert job["clip"]["blockout"] == "v1" and job["clip"]["path"] == "jobs/s01_v001/guide_v001_job01.mp4"
    assert job["inputs"]["video"] == job["clip"]["path"] and len(job["clip"]["sha1"]) == 40
    assert "j1 clip" not in ok(capsys, "verify", proj)  # a present, unchanged clip is not a problem line
    c1.write_text("re-encoded behind the ledger's back", encoding="utf-8")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  j1 clip" in out
    c1.write_text("clip v001", encoding="utf-8")

    # a clip without jobs.json: the name says which guide it came from
    loose = touch(proj / "loose" / "guide_v001_job02.mp4", "loose")
    ok(capsys, "job", proj, "s01", "add", "j2", "--shots", "s01_sh020", "--route", "fal-seedance", "--duration", "2",
       "--clip", loose)
    assert scene(proj)["jobs"][1]["clip"]["blockout"] == "v1"
    unknown = touch(proj / "loose" / "other.mp4", "?")
    code, _, err = run(capsys, "job", proj, "s01", "add", "j3", "--shots", "s01_sh020", "--route", "r", "--duration", "2",
                       "--clip", unknown)
    assert code == 0 and scene(proj)["jobs"][2]["clip"]["blockout"] == "v1"  # no name to go by: the blockout in use

    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "j1_prompt.txt"))
    # a new blockout does not take the job away: it stays the shot's job, and says what its clip was cut from
    g2, c2 = blockout_out(proj, "v002")
    ok(capsys, "art", proj, "s01", "blockout", "add", g2)
    assert "clip guide_v001_job01.mp4 (blockout v1; v2 is in use)" in ok(capsys, "status", proj)
    assert carriers(proj) == ["j1", "j3"]
    code, _, err = run(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance",
                       "--duration", "4", "--clip", c2)
    assert code == 1 and "a new clip is a new take" in err
    ok(capsys, "job", proj, "s01", "add", "j1b", "--shots", "s01_sh010", "--route", "fal-seedance", "--duration", "4",
       "--clip", c2)
    assert scene(proj)["jobs"][-1]["clip"]["blockout"] == "v2"
    assert carriers(proj) == ["j3", "j1b"]  # the newest job carries the shot
    code, _, err = run(capsys, "job", proj, "s01", "add", "j4", "--shots", "s01_sh010", "--route", "r", "--duration", "4",
                       "--blockout", "v2")
    assert code == 1 and "give the clip too" in err


# --------------------------------------------------------------------------- migration v1 -> v2
def write_v1(capsys, proj) -> dict:
    """A film_production/v1 ledger as fp wrote it before 2026-11-01: plan, boards (scene rung), previs, refs, a job
    with a rejected take, a cost, a gate, a scene note. Built with today's fp, then rewritten in the v1 shape."""
    init(capsys, proj)
    ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_A.md", "A"), "--note", "concept A")
    ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_B.md", "B"), "--note", "concept B")
    ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "previs3" / "A" / "previs_storyboard.mp4", "clay"))
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "refs" / "hall.png", "hall"))
    ok(capsys, "shot", proj, "s01", "add", "s01_v4c04", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "poc", "--shots", "s01_v4c04", "--route", "fal-seedance", "--duration", "9")
    ok(capsys, "art", proj, "poc", "prompt", "add", touch(proj / "jobs" / "poc" / "prompt.txt", "p"))
    ok(capsys, "take", proj, "poc", "add", touch(proj / "jobs" / "poc" / "take_1.mp4", "t"), "--usd", "5.11",
       "--request-id", "01a1", "--verdict", "rejected", "--note", "glitch rendered as a dissolve", "--t", "5")
    ok(capsys, "cost", proj, "add", "--usd", "0.5", "--what", "voice")
    ok(capsys, "gate", proj, "method_proof", "pass", "--evidence", "square-1")
    ok(capsys, "note", proj, "s01", "--text", "open decision: pick A, B or C", "--by", "claude")
    d = ledger(proj)
    d["scenes"][0]["plan"]["versions"][0].update(verdict="rejected", notes=[
        {"t": 3, "text": "too long", "by": "director", "date": "2026-10-31T20:00:00Z"}])  # a verdict of that time
    sheet = touch(proj / "previs3" / "shotlist" / "STORYBOARD_A.jpg", "board A")
    sha, size, _ = fp.facts(sheet)
    sc = d["scenes"][0]
    for k in ("beats", "blockout"):
        sc["artifacts"].pop(k)
    sc.pop("track")
    sc["artifacts"]["boards"] = {"current": "v1", "versions": [
        {"v": "v1", "path": "previs3/shotlist/STORYBOARD_A.jpg", "note": "concept A boards", "date": "2026-10-31T20:40:00Z",
         "verdict": "pending", "sha1": sha, "bytes": size}]}
    sc["status"] = "setup"
    strip_v4(d)
    d["schema"] = "film_production/v1"
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    return d


V4_JOB_KEYS = ("target", "grade", "waiver", "refs", "h3")
V4_TAKE_KEYS = ("grade", "target", "made_with")


def strip_v4(d: dict) -> dict:
    """Take the fields film_production/v4 added off a ledger today's fp wrote, leaving the v3 shape."""
    for key in ("artifacts", "library", "learnings", "flags", "reports"):
        d.pop(key, None)
    for sc in d["scenes"]:
        sc.pop("motion", None)
        for jb in sc["jobs"]:
            for key in V4_JOB_KEYS:
                jb.pop(key, None)
            for t in jb["takes"]:
                for key in V4_TAKE_KEYS:
                    t.pop(key, None)
    return d


def without_v4(jobs: list[dict]) -> list[dict]:
    return [{k: v for k, v in jb.items() if k not in V4_JOB_KEYS}
            | {"takes": [{k: v for k, v in t.items() if k not in V4_TAKE_KEYS} for t in jb["takes"]]}
            for jb in jobs]


def test_migrate_v1_ledger(capsys, proj):
    v1 = write_v1(capsys, proj)
    raw = (proj / "production.json").read_bytes()

    # read-only commands read v1 through the migration and never write
    status = ok(capsys, "status", proj)
    assert "History: legacy_boards (retired rung, off the ladder) current v1" in status
    assert re.search(r"plan +current v2 +versions 2: rejected 1", status)  # an old verdict still shows
    assert "spend $5.61 to date = versions $5.11 + other costs $0.50" in status
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 final: no version of poc is in the cut")  # it has takes: past its idea, and never the legacy boards
    assert "all 7 registered files present and unchanged" in ok(capsys, "verify", proj)
    ok(capsys, "board", proj)
    ok(capsys, "handoff", proj)
    assert "STORYBOARD_A" not in next(proj.glob("HANDOFF_*.md")).read_text(encoding="utf-8")  # not an open verdict
    assert (proj / "production.json").read_bytes() == raw

    # the first write migrates v1 -> v2 -> v3 -> v4: boards -> legacy_boards, an empty stills slot, the v4 fields,
    # everything else as it was
    ok(capsys, "scene", proj, "track", "s01", "full")
    v2 = ledger(proj)
    assert v2["schema"] == "film_production/v5"
    events = [e["event"] for e in v2["log"][len(v1["log"]):]]
    assert events[0].startswith("migrate film_production/v1 -> film_production/v2")
    assert events[1] == "migrate: s01 boards (1 versions) kept as legacy_boards history"
    assert events[2].startswith("migrate film_production/v2 -> film_production/v3")
    assert events[3].startswith("migrate film_production/v3 -> film_production/v4")
    assert events[4].startswith("migrate film_production/v4 -> film_production/v5: one film f01")
    assert events[5] == "migrate: frame size, frames per second, length, tempo and metre are now each film's own, as the world had them: f01"
    assert events[6].startswith("migrate: the cut of film f01") and events[7] == "scene s01 track full"
    sc1, sc2 = v1["scenes"][0], v2["scenes"][0]
    assert sc2["artifacts"]["legacy_boards"] == sc1["artifacts"]["boards"] and "boards" not in sc2["artifacts"]
    for k in ("previs", "refs"):
        assert sc2["artifacts"][k] == sc1["artifacts"][k]
    assert sc2["artifacts"]["beats"] == sc2["artifacts"]["blockout"] == sc2["artifacts"]["stills"] == \
        {"current": None, "versions": []}
    for k in ("plan", "shots", "notes", "purpose", "name", "order"):
        assert sc2[k] == sc1[k], k
    assert without_v4(sc2["jobs"]) == sc1["jobs"]
    job = sc2["jobs"][0]
    assert (job["target"], job["grade"], job["waiver"], job["refs"], job["h3"]) == ("seedance", "final", None, [], None)
    assert (job["takes"][0]["grade"], job["takes"][0]["target"]) == ("final", "seedance")
    for k in ("bible", "costs", "gates", "format", "route", "title", "project", "created"):
        assert v2[k] == v1[k], k
    assert v2["log"][:len(v1["log"])] == v1["log"]
    assert sc2["track"] == "full" and sc2["status"] == "setup"
    assert "all 7 registered files present and unchanged" in ok(capsys, "verify", proj)
    # retired kinds are refused as new work
    code, _, err = run(capsys, "art", proj, "s01", "boards", "add", proj / "plan_A.md")
    assert code == 1 and "not a scene kind" in err


def test_migrate_v2_ledger_adds_stills(capsys, proj):
    """film_production/v2 -> v3 (2026-11-02): an empty stills slot per scene, the migration logged on the first write;
    read-only commands never write; every version, verdict and path stays; verify still passes."""
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s02", "--name", "Second")
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan.md", QUICK_PLAN))
    d = strip_v4(ledger(proj))
    for sc in d["scenes"]:
        sc["artifacts"].pop("stills")
    d["schema"] = "film_production/v2"
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    raw = (proj / "production.json").read_bytes()

    d["scenes"][0]["status"] = "final"  # stale under the new ladder: re-derived on load, never trusted
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    d["scenes"][0]["status"] = "plan"
    raw = (proj / "production.json").read_bytes()
    status = ok(capsys, "status", proj)
    assert "  stills   -" in status and "[step 3/6 storyboard | status plan | track quick]" in status
    assert next_line(capsys, proj).startswith("NEXT: s01 stills:")
    assert "all 2 registered files present and unchanged" in ok(capsys, "verify", proj)
    ok(capsys, "board", proj)
    assert (proj / "production.json").read_bytes() == raw

    ok(capsys, "note", proj, "s01", "--text", "process reset")
    v3 = ledger(proj)
    assert v3["schema"] == "film_production/v5"
    events = [e["event"] for e in v3["log"][len(d["log"]):]]
    assert events[0] == ("migrate film_production/v2 -> film_production/v3: ladder beats, plan, stills, previs, "
                         "blockout, refs, prompt, draft, final, finish; empty stills slot added to 2 scene(s)")
    assert events[1].startswith("migrate film_production/v3 -> film_production/v4")
    assert events[2].startswith("migrate film_production/v4 -> film_production/v5")
    assert events[3] == "migrate: frame size, frames per second, length, tempo and metre are now each film's own, as the world had them: f01"
    assert events[4].startswith("migrate: the cut of film f01") and events[5].startswith("note on s01")
    for old, new in zip(d["scenes"], v3["scenes"]):
        assert new["artifacts"]["stills"] == {"current": None, "versions": []}
        assert {k: v for k, v in new["artifacts"].items() if k != "stills"} == old["artifacts"]
        for k in ("plan", "shots", "jobs", "track", "status", "name", "order"):
            assert new[k] == old[k], k
    for k in ("bible", "costs", "gates", "format", "route", "title", "project", "created"):
        assert v3[k] == d[k], k
    assert v3["log"][:len(d["log"])] == d["log"]
    assert "all 2 registered files present and unchanged" in ok(capsys, "verify", proj)


# --------------------------------------------------------------------------- stills, order, six steps
def test_stills_kind_is_a_folder_with_a_contract(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    v1 = stills_out(proj)
    code, _, err = run(capsys, "art", proj, "s01", "stills", "add", v1 / "SHOTLIST.md")
    assert code == 1 and "a stills version is a folder" in err
    out = ok(capsys, "art", proj, "s01", "stills", "add", "stills/s01/v001", "--note", "pass 3 boards")
    assert "s01 stills v1 registered, now in use: stills/s01/v001" in out
    sl = scene(proj)["artifacts"]["stills"]
    assert (sl["current"], sl["versions"][0]["files"], sl["versions"][0]["note"]) == ("v1", 4, "pass 3 boards")
    assert scene(proj)["status"] == "stills"

    stray = stills_out(proj, ver="v002")
    touch(stray / "sh010_tavern_door_v002.json", "{}")
    touch(stray / "old" / "sh010_x.png", "nested")
    code, _, err = run(capsys, "art", proj, "s01", "stills", "add", stray)
    assert code == 1 and "outside the stills contract" in err
    assert "old/sh010_x.png" in err and "sh010_tavern_door_v002.json" in err
    only_sheet = touch(proj / "stills" / "s01" / "v003" / "CONTACT_v003.jpg").parent
    code, _, err = run(capsys, "art", proj, "s01", "stills", "add", only_sheet)
    assert code == 1 and "has no <shot id>_*.png still" in err
    assert len(scene(proj)["artifacts"]["stills"]["versions"]) == 1


def test_order_is_a_recommended_path(capsys, proj):
    """Any step may be registered at any time, with nothing to type and nothing said (2026-12-22): fp next and the final's
    notices say what is missing."""
    init(capsys, proj)
    ok(capsys, "shots", proj, "s01", "import", TAVERN)
    for args in (["plan", proj, "s01", "add", TAVERN],
                 ["art", proj, "s01", "previs", "add", touch(proj / "previs" / "v001" / "c.png").parent],
                 ["art", proj, "s01_sh010", "paint", "add", touch(proj / "p.png")]):
        code, out, err = run(capsys, *args)
        assert code == 0 and not err and "ahead" not in out
    assert scene(proj)["plan"]["versions"][0]["note"] == ""
    assert next_line(capsys, proj).startswith("NEXT: s01 stills:")  # a film whose scene has its shots is past its idea
    code, _, err = run(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"), "--out-of-order", "x")
    assert code == 1 and "not understood" in err  # the old flag is gone


def test_six_step_vocabulary(capsys, proj):
    """fp status, fp next and production.md speak the six steps."""
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s02", "--name", "Quick one")
    assert ok(capsys, "next", proj).startswith("NEXT: step 1/6 idea | project story: write the story")
    status = ok(capsys, "status", proj)
    assert "s01 One dance  [step 3/6 storyboard | status setup | track unset (full by default)]" in status
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    assert ok(capsys, "next", proj).startswith("NEXT: step 3/6 storyboard | s01 stills:")
    assert "[step 3/6 storyboard | status plan | track full]" in ok(capsys, "status", proj)
    ok(capsys, "art", proj, "s01", "stills", "add", stills_out(proj))
    assert ok(capsys, "next", proj).startswith("NEXT: step 4/6 assets | s01 previs (track full):")
    ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "previs" / "s01" / "v001" / "c.png").parent)
    guide, clip = blockout_out(proj)
    ok(capsys, "art", proj, "s01", "blockout", "add", guide)
    assert ok(capsys, "next", proj).startswith("NEXT: step 5/6 shoot | s01 prompt: slice blockout v1")  # its shots name nobody: no picture is asked for
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "refs" / "s01" / "v001" / "bronson.png").parent)
    assert ok(capsys, "next", proj).startswith("NEXT: step 5/6 shoot | s01 prompt: slice blockout v1")
    assert "[step 5/6 shoot | status refs | track full]" in ok(capsys, "status", proj)
    assert "s02 Quick one  [step 3/6 storyboard | status setup" in ok(capsys, "status", proj)
    ok(capsys, "board", proj)
    board = (proj / "production.md").read_text(encoding="utf-8")
    assert "| id | name | order | step | status | track | beats | plan | stills | previs | blockout | refs |" in board
    assert "| s01 | One dance | 1 | step 5/6 shoot | refs | full |" in board
    assert "| s02 | Quick one | 2 | step 3/6 storyboard | setup |" in board
    assert "\nNEXT: step 3/6 storyboard | s02 beats:" not in board  # s01's open work comes first
    assert "\nNEXT: step 5/6 shoot | s01 prompt:" in board
    ok(capsys, "handoff", proj)
    assert "[step 5/6 shoot | status refs" in next(proj.glob("HANDOFF_*.md")).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- runner hook, take price
def test_record_take_runner_hook(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "story_poc", "--shots", "s01_01", "--route", "fal-seedance", "--duration", "9")
    capsys.readouterr()
    jd = proj / "jobs" / "story_poc"
    take = touch(jd / "take_1.mp4", "video")
    msg = fp.record_take(jd, take, usd=5.11, request_id="req-1", route="fal-seedance",
                         lint={"ok": False, "override": "director said go", "failures": ["a", "b"]})
    assert msg == "ledger: version story_poc/1 registered (pending) $5.11 in proj"
    t1 = scene(proj)["jobs"][0]["takes"][0]
    assert (t1["path"], t1["usd"], t1["request_id"], t1["verdict"]) == ("jobs/story_poc/take_1.mp4", 5.11, "req-1", "pending")
    note = t1["notes"][0]
    assert note["by"] == "claude" and "runner fal-seedance, request req-1" in note["text"]
    assert 'prompt lint: 2 finding(s), gone on with: director said go' in note["text"]
    assert fp.record_take(jd, take, usd=5.11, request_id="req-1", route="fal-seedance") == \
        "ledger: request req-1 is already version 1 of story_poc; nothing added"

    rec = touch(jd / "take_2.json", "{}")
    msg = fp.record_take(jd, rec, usd=None, request_id="req-2", route="fal-kling", error="error: ModelError E006")
    assert "version story_poc/2 registered (pending) $?" in msg
    t2 = scene(proj)["jobs"][0]["takes"][1]
    assert t2["usd"] is None and "FAILED at the provider: error: ModelError E006" in t2["notes"][0]["text"]
    assert "prompt lint: not run on this route" in t2["notes"][0]["text"]
    assert "1 version(s) unpriced" in ok(capsys, "status", proj)
    ok(capsys, "take", proj, "story_poc", "2", "price", "--usd", "0", "--note", "dashboard: not billed")
    assert scene(proj)["jobs"][0]["takes"][1]["usd"] == 0
    assert "unpriced" not in ok(capsys, "status", proj)
    for bad, msg in ((["price"], "price --usd"), (["price", "--usd", "1", "--verdict", "approved"], "--usd and --note only")):
        code, _, err = run(capsys, "take", proj, "story_poc", "2", *bad)
        assert code == 1 and msg in err

    other = touch(proj / "jobs" / "not_in_ledger" / "take_1.mp4")
    assert "has no take not_in_ledger; version not registered" in fp.record_take(
        other.parent, other, usd=1.0, request_id="x", route="fal-seedance")
    loose = touch(proj.parent / "elsewhere" / "job" / "take_1.mp4")
    assert "version not registered" in fp.record_take(loose.parent, loose, usd=1.0, request_id="x", route="r")
    assert len(scene(proj)["jobs"][0]["takes"]) == 2


# --------------------------------------------------------------------------- board, handoff
def test_board_and_handoff(capsys, proj, shotlist):
    SHOTLIST, SHOTLIST_DIR = shotlist
    init(capsys, proj)
    ok(capsys, "shots", proj, "s01", "import", SHOTLIST, "--boards-dir", SHOTLIST_DIR)
    ok(capsys, "job", proj, "s01", "add", "poc", "--shots", "s01_01", "--route", "fal-seedance", "--duration", "9")
    ok(capsys, "take", proj, "poc", "add", touch(proj / "take_1.mp4"), "--usd", "5.11")
    ok(capsys, "cost", proj, "add", "--usd", "1", "--what", "extra test")
    ok(capsys, "board", proj)
    board = (proj / "production.md").read_text(encoding="utf-8")
    assert board.startswith("# Test Waltz - production board")
    assert "| s01_03 | 7-8 s | JOLT 1 | medium / chest height / same track vector, white flash in and out | market |" in board
    assert "| poc | s01_01 | fal-seedance | 9 s | - | 1 / $5.11 / 1 pending |" in board
    assert "extra test" in board and "## Log (last 15)" in board and "\nNEXT: " in board

    ok(capsys, "handoff", proj, "--note", "stopped after boards")
    files = list(proj.glob("HANDOFF_*.md"))
    assert len(files) == 1
    first = files[0].read_text(encoding="utf-8")
    assert first.startswith("# Handoff ") and "stopped after boards" in first
    assert "### Versions to pick" in first and "s01_01 board" not in first.split("### Versions to pick")[1].split("###")[0]
    assert "version 1 of poc" in first.split("### Versions to pick")[1].split("###")[0]
    assert "### Last 20 log lines" in first and "NEXT: " in first
    ok(capsys, "handoff", proj)
    second = files[0].read_text(encoding="utf-8")
    assert second.startswith(first) and second.count("\n## ") == 2 and second.count("# Handoff ") == 1


# --------------------------------------------------------------------------- verify, adopt
def test_verify_and_adopt(capsys, proj, shotlist):
    SHOTLIST, SHOTLIST_DIR = shotlist
    init(capsys, proj)
    ok(capsys, "shots", proj, "s01", "import", SHOTLIST, "--boards-dir", SHOTLIST_DIR)
    plan = touch(proj / "plan.md", "original")
    ok(capsys, "plan", proj, "s01", "add", plan)
    out = ok(capsys, "verify", proj)
    assert "all 6 registered files present and unchanged" in out

    plan.write_text("edited behind the ledger's back", encoding="utf-8")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  s01 plan v1: plan.md" in out
    plan.unlink()
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "MISSING  s01 plan v1: plan.md" in out

    old = touch(proj / "previs3" / "PLAN_A_one_breath.md", "adopted")
    out = ok(capsys, "adopt", proj, "s01", "plan", old, "--v", "3", "--verdict", "approved", "--date", "2026-10-30",
             "--note", "ONE BREATH, 36 s")
    sl = scene(proj)["plan"]
    v3 = sl["versions"][-1]
    assert (v3["v"], v3["date"], v3["verdict"], v3["path"], v3["note"]) == \
        ("v3", "2026-10-30", "approved", "previs3/PLAN_A_one_breath.md", "ONE BREATH, 36 s")
    assert sl["current"] == "v3"
    ok(capsys, "adopt", proj, "s01", "plan", touch(proj / "p4.md", "4"))
    sl = scene(proj)["plan"]
    assert sl["versions"][-1]["v"] == "v4" and sl["versions"][-1]["verdict"] == "pending" and sl["current"] == "v4"
    code, _, err = run(capsys, "adopt", proj, "s01", "plan", old, "--v", "v3")
    assert code == 1 and "v3 is already registered" in err
    code, _, err = run(capsys, "adopt", proj, "s01", "plan", old, "--date", "yesterday")
    assert code == 1 and "is not a calendar date" in err


def test_rebuilt_in_place_file_verifies_against_latest_registration(capsys, proj):
    init(capsys, proj)
    render = touch(proj / "previs" / "clay.mp4", "render 1")
    ok(capsys, "art", proj, "s01", "previs", "add", render)
    render.write_text("render 2", encoding="utf-8")
    ok(capsys, "art", proj, "s01", "previs", "add", render, "--note", "camera lower")
    assert "all 1 registered files present and unchanged" in ok(capsys, "verify", proj)


def test_directory_versions(capsys, proj):
    init(capsys, proj)
    # the folder kind was the retired scene `boards`; a pre-vis version folder carries the same checks since v2
    boards = proj / "scenes" / "s01" / "previs" / "v1"
    touch(boards / "01_0-3s.png", "aaaa")
    touch(boards / "02_3-7s.png", "bb")
    touch(boards / "sheet" / "STORYBOARD.jpg", "c")
    ok(capsys, "art", proj, "s01", "previs", "add", boards, "--note", "first pass")
    v1 = scene(proj)["artifacts"]["previs"]["versions"][0]
    assert (v1["path"], v1["files"], v1["bytes"], len(v1["sha1"])) == ("scenes/s01/previs/v1", 3, 7, 40)

    renders = touch(proj / "previs" / "render_A" / "clay.mp4", "mp4").parent
    ok(capsys, "adopt", proj, "s01", "refs", renders, "--v", "2", "--verdict", "approved", "--date", "2026-10-30")
    v2 = scene(proj)["artifacts"]["refs"]["versions"][0]
    assert (v2["v"], v2["files"], v2["verdict"]) == ("v2", 1, "approved")
    assert "all 2 registered files present and unchanged" in ok(capsys, "verify", proj)

    # mtime and OS clutter do not change the hash; content, names and missing folders do
    os.utime(boards / "02_3-7s.png", (1, 1))
    touch(boards / "Thumbs.db", "cache")
    assert ok(capsys, "verify", proj)
    (boards / "02_3-7s.png").write_text("BB", encoding="utf-8")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  s01 previs v1: scenes/s01/previs/v1" in out
    (boards / "02_3-7s.png").write_text("bb", encoding="utf-8")
    assert ok(capsys, "verify", proj)
    (boards / "02_3-7s.png").rename(boards / "02_renamed.png")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  s01 previs v1" in out
    shutil.rmtree(renders)
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "MISSING  s01 refs v2: previs/render_A" in out

    (proj / "empty").mkdir()
    code, _, err = run(capsys, "art", proj, "s01", "refs", "add", proj / "empty")
    assert code == 1 and "directory has no files" in err


def test_previs_folder_with_match_frame_records_reference_image(capsys, proj):
    """A pre-vis version built from a location still (blender-previs writes match_frame.json) records the still as
    the version's input; status and production.md show it on the current version; other folders register as before."""
    init(capsys, proj)
    v001 = proj / "previs" / "s01" / "v001"
    touch(v001 / "contact_sheet_v001.png", "sheet")
    # `image` is as written in scenes/s01/set.json (relative to it); the ledger stores `image_resolved` project-relative
    touch(v001 / "match_frame.json", match_frame_json(proj / "refs" / "location_ballroom.png"))
    out = ok(capsys, "art", proj, "s01", "previs", "add", v001, "--note", "set from the ballroom still")
    assert "ref: refs/location_ballroom.png" in out
    v1 = scene(proj)["artifacts"]["previs"]["versions"][0]
    assert v1["inputs"] == {"reference_image": "refs/location_ballroom.png"} and v1["files"] == 2
    assert "ref: refs/location_ballroom.png" in ledger(proj)["log"][-1]["event"]
    assert "\n           v1 ref: refs/location_ballroom.png\n" in ok(capsys, "status", proj)
    ok(capsys, "board", proj)
    assert "\nprevis v1 ref: refs/location_ballroom.png\n" in (proj / "production.md").read_text(encoding="utf-8")

    v002 = touch(proj / "previs" / "s01" / "v002" / "contact_sheet_v001.png", "sheet 2").parent
    ok(capsys, "art", proj, "s01", "previs", "add", v002)
    assert "inputs" not in scene(proj)["artifacts"]["previs"]["versions"][1]
    assert "ref:" not in ok(capsys, "status", proj)  # the line follows the current version

    for i, (text, said) in enumerate(((json.dumps({"image": "refs/x.png"}), "names no reference image ('image_resolved')"),
                                      (json.dumps(["not", "an", "object"]), "names no reference image"),
                                      ('{"image": "refs/x.png", ', "is unparseable"))):
        bad = touch(proj / "previs" / "s01" / f"bad{i}" / "match_frame.json", text).parent
        code, _, err = run(capsys, "art", proj, "s01", "previs", "add", bad)
        assert code == 1 and f"match_frame.json {said}" in err and "Traceback" not in err, err
    assert len(scene(proj)["artifacts"]["previs"]["versions"]) == 2


def match_frame_json(image_resolved: Path, image: str = "../../refs/location_ballroom.png") -> str:
    """match_frame.json as blender-previs writes it (the fields the ledger and the review site read)."""
    return json.dumps({"image": image, "image_resolved": image_resolved.as_posix(), "render_size": [1280, 720],
                       "camera": {"loc": [0, -7.5, 1.6], "aim": "door", "lens": 28},
                       "anchor": {"box": "door", "axis": "z", "metres": 2.1}, "stamp": "match frame | scale: door z = 2.10 m"})


def test_adopt_records_the_reference_image_like_art_add(capsys, proj, tmp_path):
    init(capsys, proj)
    inside = touch(proj / "previs" / "s01" / "v001" / "match_frame.json", match_frame_json(proj / "refs" / "a.png")).parent
    ok(capsys, "art", proj, "s01", "previs", "add", inside)
    ok(capsys, "adopt", proj, "s01", "previs", inside, "--v", "5", "--date", "2026-11-01")
    added, adopted = scene(proj)["artifacts"]["previs"]["versions"]
    assert added["inputs"] == adopted["inputs"] == {"reference_image": "refs/a.png"}
    outside = tmp_path / "elsewhere" / "b.png"  # a still outside the project folder is stored absolute
    v6 = touch(proj / "previs" / "s01" / "v006" / "match_frame.json", match_frame_json(outside)).parent
    ok(capsys, "adopt", proj, "s01", "previs", v6)
    assert scene(proj)["artifacts"]["previs"]["versions"][-1]["inputs"] == {"reference_image": outside.resolve().as_posix()}


def test_a_shot_may_run_half_seconds_and_move_without_a_reason():
    """What a shot may hold, the check takes: 2.5 s, and a move the director set with no reason in parentheses."""
    bc = fp.sibling("beats_check")
    text = (QUICK_PLAN.replace("| HOLD | 3 | neutral |", "| track right | 2.5 | the car is the trap |")
            .replace("| HOLD | 3 | her empty", "| HOLD | 3.5 | her empty"))
    plan = bc.load_plan(text)
    problems, _, facts = bc.check(plan)
    assert problems == [] and facts["total"] == 6
    assert bc.cut_list(plan) == [("sh010", 0, 2.5, 2.5), ("sh020", 2.5, 6, 3.5)]
    frames = bc.load_plan(QUICK_PLAN.replace("| HOLD | 3 | neutral |", "| HOLD | 1.708 | neutral |")   # 41 and 13 frames at 24 a second
                          .replace("| HOLD | 3 | her empty", "| HOLD | 0.542 | her empty")
                          .replace("Total: 6 s", "Total: 2.25 s").replace("clip 6 s", "clip 2.25 s"))
    assert bc.cut_list(frames) == [("sh010", 0, 1.708, 1.708), ("sh020", 1.708, 2.25, 0.542)]   # 1.708 + 0.542 is 2.2500000000000004 to a float
    assert not [x for x in bc.check(frames)[0] if "add up" in x] and bc.check(frames)[2]["total"] == 2.25
    for cell, said in (("0", "must be a number of seconds"), ("4s", "must be a number of seconds"), ("", "must be a number of seconds")):
        bad = bc.load_plan(QUICK_PLAN.replace("| HOLD | 3 | neutral |", f"| HOLD | {cell} | neutral |"))
        assert any(said in x for x in bc.check(bad)[0]), cell
    empty = bc.load_plan(QUICK_PLAN.replace("| HOLD | 3 | neutral |", "|  | 3 | neutral |"))
    assert "sh010 move is empty: HOLD or a named move" in bc.check(empty)[0]


def test_blank_location_line_is_refused():
    """A 'Location:' with nothing after it is no location; the next header line is never read as its value."""
    bc = fp.sibling("beats_check")
    plan = bc.load_plan(QUICK_PLAN.replace("Location: subway car\n", "Location:\n"))
    problems, _, facts = bc.check(plan)
    assert "header has no 'Location: <name>[, <name>...]' line" in problems and facts["track"] == "quick"
    assert bc.location_names("\n".join(plan.head)) == []
    blank_track = bc.load_plan(QUICK_PLAN.replace("Track: quick\n", "Track:\n"))
    assert "header has no 'Track: quick', 'Track: full' or 'Track: direct' line" in bc.check(blank_track)[0]


# --------------------------------------------------------------------------- audio
def test_audio_add_set_remove_list_and_the_id_is_never_reused(capsys, proj):
    init(capsys, proj)
    song = touch(proj / "audio" / "waltz.wav", "song bytes")
    voice = touch(proj / "audio" / "line one.MP3", "voice bytes")
    out = ok(capsys, "audio", proj, "s01", "add", song, "--kind", "song")
    assert out.strip() == 'audio a01 added to s01: song "waltz" at 0 s'
    out = ok(capsys, "audio", proj, "s01", "add", voice, "--kind", "voice", "--label", "  Bronson   asks ", "--at=-2.5",
             "--in", "1", "--gain=-6")
    assert out.strip() == 'audio a02 added to s01: voice "Bronson asks" at -2.5 s'
    sc = scene(proj)
    first, second = sounds(proj)
    assert first == {"id": "a01", "kind": "song", "path": "audio/waltz.wav", "label": "waltz", "at_s": 0, "in_s": 0,
                     "gain_db": 0, "mute": False, "sha1": fp.file_sha1(song), "bytes": 10, "date": first["date"]}
    assert second["at_s"] == -2.5 and second["in_s"] == 1 and second["gain_db"] == -6 and sc["audio_seq"] == 2
    assert ledger(proj)["schema"] == "film_production/v6" and ledger(proj)["log"][-1]["event"].startswith("audio a02 added")
    listing = ok(capsys, "audio", proj, "s01", "list")
    assert 'a01 song "waltz" at 0 s' in listing and 'a02 voice "Bronson asks" at -2.5 s, skip 1 s, gain -6 dB' in listing

    out = ok(capsys, "audio", proj, "s01", "set", "a02", "--at", "4", "--mute", "on", "--label", "Line one")
    assert out.strip() == 'audio a02 set on s01: voice "Line one" at 4 s, skip 1 s, gain -6 dB, muted'
    assert sounds(proj)[1]["mute"] is True and sounds(proj)[1]["at_s"] == 4
    assert ", muted" in ok(capsys, "audio", proj, "s01", "list")
    ok(capsys, "audio", proj, "s01", "set", "a02", "--mute", "off")
    assert sounds(proj)[1]["mute"] is False

    out = ok(capsys, "audio", proj, "s01", "remove", "a02")
    assert out.startswith('audio a02 removed from s01') and voice.is_file()          # the file stays on disk
    ok(capsys, "audio", proj, "s01", "add", voice, "--kind", "sfx")
    assert [x["id"] for x in sounds(proj)] == ["a01", "a03"]                  # a02 is never issued again
    ok(capsys, "audio", proj, "s01", "remove", "a03")
    ok(capsys, "audio", proj, "s01", "remove", "a01")
    assert sounds(proj) == [] and scene(proj)["audio_seq"] == 3
    assert "no audio on s01" in ok(capsys, "audio", proj, "s01", "list")
    ok(capsys, "audio", proj, "s01", "add", song, "--kind", "song")
    assert sounds(proj)[0]["id"] == "a04"


def test_audio_status_line_counts_by_kind_and_a_scene_without_sound_has_none(capsys, proj):
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s02", "--name", "Second")
    assert not [ln for ln in ok(capsys, "status", proj).splitlines() if ln.startswith("  audio")]
    for name, kind in (("a.wav", "song"), ("b.wav", "voice"), ("c.wav", "voice"), ("d.flac", "sfx")):
        ok(capsys, "audio", proj, "s01", "add", touch(proj / "audio" / name), "--kind", kind)
    out = ok(capsys, "status", proj)
    assert [ln for ln in out.splitlines() if ln.startswith("  audio")] == ["  audio: 1 song, 2 voice, 1 sfx"]
    assert "audio" not in scene(proj, "s02")


def test_verify_checks_audio_files_like_every_registered_file(capsys, proj):
    init(capsys, proj)
    song = touch(proj / "audio" / "waltz.ogg", "one")
    ok(capsys, "audio", proj, "s01", "add", song, "--kind", "song")
    assert "all 1 registered files present and unchanged" in ok(capsys, "verify", proj)
    song.write_text("two", encoding="utf-8")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  s01 audio a01: audio/waltz.ogg" in out
    song.unlink()
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "MISSING  s01 audio a01: audio/waltz.ogg" in out


def test_audio_refusals_are_one_line_and_write_nothing(capsys, proj):
    init(capsys, proj)
    song = touch(proj / "audio" / "waltz.wav")
    ok(capsys, "audio", proj, "s01", "add", song, "--kind", "song")
    before = (proj / "production.json").read_bytes()
    refused = [
        (("s09", "add", song, "--kind", "song"), "unknown scene s09"),
        (("s01", "add", song), "Say what kind of sound it is"),
        (("s01", "add", song, "--kind", "music"), "Say what kind of sound it is"),
        (("s01", "add", proj / "nope.wav", "--kind", "song"), "file not found"),
        (("s01", "add", touch(proj / "audio" / "notes.txt"), "--kind", "song"), "is not a sound file"),
        (("s01", "add", touch(proj / "audio" / "clip.mp4"), "--kind", "song"), "is not a sound file"),
        (("s01", "add", proj / "audio", "--kind", "song"), "file not found"),
        (("s01", "add", "--kind", "song"), "Name the sound file to add."),
        (("s01", "add", song, "--kind", "song", "--at=-601"), "The start must be from -600 to 36000"),
        (("s01", "add", song, "--kind", "song", "--in=-1"), "The skip into the file must be from 0 to 3600"),
        (("s01", "add", song, "--kind", "song", "--in", "3601"), "The skip into the file must be from 0 to 3600"),
        (("s01", "add", song, "--kind", "song", "--gain", "13"), "The gain must be from -60 to 12"),
        (("s01", "add", song, "--kind", "song", "--gain=-61"), "The gain must be from -60 to 12"),
        (("s01", "add", song, "--kind", "song", "--at", "nan"), "not a finite number"),
        (("s01", "add", song, "--kind", "song", "--gain", "inf"), "not a finite number"),
        (("s01", "add", song, "--kind", "song", "--label", "x" * 121), "label is too long"),
        (("s01", "add", song, "--kind", "song", "--label", "  "), "label is empty"),
        (("s01", "add", song, "--kind", "song", "--label", "a\x07b"), "label holds a control character"),
        (("s01", "set", "a01", "--label", "a\x1bb"), "label holds a control character"),
        (("s01", "add", song, "--kind", "song", "--mute", "on"), "muted after it is added"),
        (("s01", "set", "a01"), "Nothing to change"),
        (("s01", "set", "a09", "--at", "1"), "has no audio a09 (have: a01)"),
        (("s01", "set"), "Name the sound."),
        (("s01", "set", "a01", "--kind", "voice"), "kind is fixed when it is added"),
        (("s01", "set", "a01", "--mute", "maybe"), "invalid choice"),
        (("s01", "set", "a01", "--gain", "99"), "The gain must be from -60 to 12"),
        (("s01", "remove", "a09"), "has no audio a09"),
        (("s01", "remove"), "Name the sound."),
    ]
    for args, why in refused:
        code, out, err = run(capsys, "audio", proj, *args)
        assert code == 1 and why in err and err.startswith("error: ") and len(err.strip().splitlines()) <= 2, (args, err)
        assert "Traceback" not in err
    assert (proj / "production.json").read_bytes() == before
    assert len(sounds(proj)) == 1 and sounds(proj)[0]["label"] == "waltz"


def test_a_ledger_whose_audio_is_not_a_list_of_entries_is_corrupt(capsys, proj):
    init(capsys, proj)
    data = ledger(proj)
    data["scenes"][0]["audio"] = {"a01": 1}
    touch(proj / "production.json", json.dumps(data))
    code, _, err = run(capsys, "status", proj)
    assert code == 2 and "scene s01: 'audio' entries need an id" in err


# --------------------------------------------------------------------------- real process
def test_cli_process_exit_codes(tmp_path):
    script = REPO / "scripts" / "film_production" / "fp.py"
    r = subprocess.run([sys.executable, str(script), "next", str(tmp_path / "none")], capture_output=True, text=True)
    assert r.returncode == 2 and "run fp init" in r.stderr and "Traceback" not in r.stderr
    r = subprocess.run([sys.executable, str(script), "bogus"], capture_output=True, text=True)
    assert r.returncode == 1 and "Traceback" not in r.stderr


# --------------------------------------------------------------------------- the cross-process ledger lock
def test_parallel_writers_lose_nothing(tmp_path):
    """Notes from the desk and takes from a runner, as real processes at once: every write lands, every exit is 0."""
    script = REPO / "scripts" / "film_production" / "fp.py"
    p = tmp_path / "proj"
    assert fp.main(["init", str(p), "--title", "Lock"]) == 0
    assert fp.main(["scene", str(p), "add", "s01", "--name", "One", "--purpose", "x"]) == 0
    led = read_world(p)
    led["scenes"][0]["jobs"] = [{"id": "j_a", "shots": [], "route": "fal-seedance", "duration_s": 5,
                                 "prompt": {"current": None, "versions": []}, "takes": []}]
    (p / "production.json").write_text(json.dumps(led), encoding="utf-8")
    n = 12
    for i in range(n):
        touch(p / "jobs" / "j_a" / f"take_{i + 1}.mp4", f"take {i}")
    cmds = [[sys.executable, str(script), "note", str(p), "s01", f"--text=note {i}"] for i in range(n)]
    cmds += [[sys.executable, str(script), "take", str(p), "j_a", "add", str(p / "jobs" / "j_a" / f"take_{i + 1}.mp4"),
              "--usd=1.32", f"--request-id=req-{i:06d}"] for i in range(n)]
    procs = [subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for c in cmds]
    results = [(pr.wait(timeout=120), pr.stderr.read().decode("utf-8", "replace")) for pr in procs]
    for pr in procs:
        pr.stdout.close()
        pr.stderr.close()
    assert all(code == 0 for code, _ in results), [err for code, err in results if code]
    led = read_world(p)
    sc = led["scenes"][0]
    assert sorted(x["text"] for x in sc["notes"]) == sorted(f"note {i}" for i in range(n))
    assert sorted(t["request_id"] for t in sc["jobs"][0]["takes"]) == [f"req-{i:06d}" for i in range(n)]
    assert sorted(t["n"] for t in sc["jobs"][0]["takes"]) == list(range(1, n + 1))
    assert (p / "production.json.lock").is_file()
    r = subprocess.run([sys.executable, str(script), "take", str(p), "j_a", "add", str(p / "jobs" / "j_a" / "take_1.mp4"),
                        "--request-id=req-000003"], capture_output=True, text=True)
    assert r.returncode == 1 and r.stderr.strip().startswith("error: request req-000003 is already version ")


def test_a_held_lock_refuses_in_one_line(tmp_path, monkeypatch, capsys):
    p = tmp_path / "proj"
    assert fp.main(["init", str(p), "--title", "Lock"]) == 0
    before = (p / "production.json").read_bytes()
    monkeypatch.setattr(fp.base, "LOCK_WAIT_S", 0.3)
    held = fp.ledger_lock(p)
    assert held.acquire()
    try:
        capsys.readouterr()
        assert fp.main(["scene", str(p), "add", "s01", "--name", "One", "--purpose", "x"]) == 1
        assert capsys.readouterr().err.strip() == f"error: {fp.LEDGER_BUSY}"
        assert (p / "production.json").read_bytes() == before
        assert fp.record_take(p / "jobs" / "j_a", p / "x.mp4", usd=1, request_id="r", route="x") \
            == f"ledger: {fp.LEDGER_BUSY}; version not registered"
    finally:
        held.release()
    assert fp.main(["scene", str(p), "add", "s01", "--name", "One", "--purpose", "x"]) == 0


# --------------------------------------------------------------------------- film_production/v4 (2026-12-20)
TAVERN_SHOTS = "s01_sh010,s01_sh020,s01_sh030,s01_sh040,s01_sh050"


def met_ladder(capsys, proj, track="full"):
    """s01 with every rung before prompt met in order (beats, plan, stills, previs on full, blockout, refs); returns
    the blockout clip. On the direct track: beats, plan, refs only."""
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    ok(capsys, "shots", proj, "s01", "import", TAVERN)
    clip = None
    if track == "direct":
        ok(capsys, "scene", proj, "set", "s01", "--track", "direct")
    else:
        ok(capsys, "art", proj, "s01", "stills", "add", stills_out(proj))
        ok(capsys, "art", proj, "s01", "previs", "add", touch(proj / "previs" / "s01" / "v001" / "c.png").parent)
        guide, clip = blockout_out(proj)
        ok(capsys, "art", proj, "s01", "blockout", "add", guide)
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "refs" / "s01" / "v001" / "bronson.png").parent)
    return clip


def test_v3_ledger_migrates_to_v4_in_memory_and_on_the_first_write(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    for jid, route in (("a", "fal-seedance"), ("b", "h3-local"), ("c", "fal-kling")):
        ok(capsys, "job", proj, "s01", "add", jid, "--shots", "s01_01", "--route", route, "--duration", "4")
    ok(capsys, "take", proj, "b", "add", touch(proj / "take_b1.mp4"))
    d = strip_v4(ledger(proj))
    d["schema"] = "film_production/v3"
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    raw = (proj / "production.json").read_bytes()
    status = ok(capsys, "status", proj)  # read-only commands read v3 through the migration and never write
    assert "project: story - | script - | song - | library 0 | learnings 0 open, 0 kept, 0 dropped" in status
    assert "  motion   none" in status
    assert "  take a [s01_01] final seedance fal-seedance 4 s  no blockout clip" in status  # every v3 job is graded final
    assert "all 1 registered files present and unchanged" in ok(capsys, "verify", proj)
    ok(capsys, "next", proj)
    ok(capsys, "board", proj)
    assert (proj / "production.json").read_bytes() == raw
    ok(capsys, "note", proj, "s01", "--text", "v4")
    v4 = ledger(proj)
    assert v4["schema"] == "film_production/v5"
    events = [e["event"] for e in v4["log"][len(d["log"]):]]
    assert events[0] == ("migrate film_production/v3 -> film_production/v4: project story, script and song slots, library, "
                         "learnings, flags, reports; motion none on 1 scene(s); 3 job(s) graded final, target from the route")
    assert events[1].startswith("migrate film_production/v4 -> film_production/v5")
    film = v4["films"][0]
    assert film["artifacts"]["story"] == film["artifacts"]["script"] == {"current": None, "versions": []}
    assert "story" not in v4["artifacts"] and v4["scenes"][0]["film"] == "f01"
    assert v4["library"] == v4["learnings"] == v4["flags"] == v4["reports"] == [] and v4["scenes"][0]["motion"] == {"mode": "none", "note": ""}
    a, b, c = v4["scenes"][0]["jobs"]
    assert [j["target"] for j in (a, b, c)] == ["seedance", "h3", None]
    assert all((j["grade"], j["waiver"], j["refs"], j["h3"]) == ("final", None, [], None) for j in (a, b, c))
    assert (b["takes"][0]["grade"], b["takes"][0]["target"]) == ("final", "h3")
    assert without_v4(v4["scenes"][0]["jobs"]) == d["scenes"][0]["jobs"]


def test_project_story_and_script_are_versioned_kinds(capsys, proj):
    init(capsys, proj)
    code, _, err = run(capsys, "art", proj, "project", "story", "add", touch(proj / "story.txt"))
    assert code == 1 and "one markdown file (.md)" in err
    (proj / "story_dir").mkdir()
    code, _, err = run(capsys, "art", proj, "project", "story", "add", proj / "story_dir")
    assert code == 1 and "file not found" in err
    out = ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story_v001.md", "# Story"), "--note", "first")
    assert "project story v1 registered, now in use: story_v001.md" in out
    code, _, err = run(capsys, "art", proj, "project", "beats", "add", proj / "story_v001.md")
    assert code == 1 and "'beats' is not a project kind" in err
    ok(capsys, "review", proj, "project", "story", "v1", "keep", "--note", "the turn holds")
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script_v001.md", "# Script"))
    d = ledger(proj)
    d["films"][0]["artifacts"]["script"]["versions"][0]["verdict"] = "rejected"  # given before 2026-12-22
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    assert d["films"][0]["artifacts"]["story"]["versions"][0]["verdict"] == "approved"
    assert d["films"][0]["artifacts"]["story"]["versions"][0]["notes"][0]["text"] == "the turn holds"
    assert "project: story v1 kept | script v1 | song -" in ok(capsys, "status", proj)
    assert next_line(capsys, proj).startswith("NEXT: s01 beats:")  # both slots hold a version
    assert "all 2 registered files present and unchanged" in ok(capsys, "verify", proj)
    (proj / "story_v001.md").write_text("changed", encoding="utf-8")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  project story v1" in out
    code, _, err = run(capsys, "scene", proj, "add", "project", "--name", "x")
    assert code == 1 and "scope word" in err
    assert d["bible"]["story"] is None  # bible.story stays what it is


def test_scene_set_and_remove(capsys, proj):
    init(capsys, proj)
    out = ok(capsys, "scene", proj, "set", "s01", "--name", "Renamed", "--order", "4", "--track", "direct",
             "--motion", "context", "--motion-note", "each job starts from the last frames")
    assert out.strip() == ("scene s01 set: name \"Renamed\", order 4, track direct, motion context (each job starts "
                           "from the last frames)")
    sc = scene(proj)
    assert (sc["name"], sc["order"], sc["track"], sc["motion"]) == (
        "Renamed", 4, "direct", {"mode": "context", "note": "each job starts from the last frames"})
    status = ok(capsys, "status", proj)
    assert "track direct" in status and "  motion   context: each job starts from the last frames" in status
    assert "stills   -  (optional on the direct track)" in status and "blockout -  (optional on the direct track)" in status
    for bad, msg in ((["set", "s01"], "Nothing to change"), (["set", "s09", "--name", "x"], "unknown scene s09"),
                     (["set", "s01", "--motion", "loop"], "invalid choice"),
                     (["add", "s02", "--name", "x", "--track", "full"], "changed on an existing scene")):
        code, _, err = run(capsys, "scene", proj, *bad)
        assert code == 1 and msg in err, (bad, err)
    ok(capsys, "scene", proj, "track", "s01", "full")  # the track command takes direct too; it switches back here
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "scene", proj, "add", "s02", "--name", "Empty")
    assert ok(capsys, "scene", proj, "remove", "s02").strip() == "scene s02 removed"
    assert [s["id"] for s in ledger(proj)["scenes"]] == ["s01"]


def test_shot_set_and_remove(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3", "--keyframe")
    assert scene(proj)["shots"][0]["keyframe_candidate"] is True
    out = ok(capsys, "shot", proj, "s01", "set", "s01_01", "--size", "cu", "--lens", "50", "--intent", "her eyes",
             "--cast", "Fury, Bronson", "--keyframe", "off", "--beats", "1-2", "--height", "eye")
    assert out.strip() == "shot s01_01 set: beats, size, height, intent, lens, cast, keyframe"
    sh = scene(proj)["shots"][0]
    assert (sh["size"], sh["lens"], sh["intent"], sh["cast"], sh["keyframe_candidate"], sh["range_s"], sh["beats"]) == \
        ("cu", 50, "her eyes", ["Fury", "Bronson"], False, [0, 3], ["1", "2"])
    ok(capsys, "shot", proj, "s01", "set", "s01_01", "--size", "")
    assert scene(proj)["shots"][0]["size"] is None
    for bad, msg in ((["set", "s01_09", "--size", "x"], "has no shot s01_09"), (["set", "s01_01"], "Nothing to change"),
                     (["add", "s01_02"], "--range A B")):
        code, _, err = run(capsys, "shot", proj, "s01", *bad)
        assert code == 1 and msg in err, (bad, err)
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    ok(capsys, "shot", proj, "s01", "add", "s01_02", "--range", "3", "5")
    ok(capsys, "art", proj, "s01_02", "board", "add", touch(proj / "b.png"))
    ok(capsys, "shot", proj, "s01", "remove", "s01_01")  # out of the run that makes it too
    assert [(s["id"], s["range_s"]) for s in scene(proj)["shots"]] == [("s01_02", [0, 2])] and scene(proj)["jobs"][0]["shots"] == []
    ok(capsys, "shot", proj, "s01", "remove", "s01_02")  # with its picture, whose file stays
    assert scene(proj)["shots"] == [] and (proj / "b.png").is_file()


def test_cast_and_location_set_and_remove(capsys, proj):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury", "--colour", "green", "--height", "5'6\"")
    out = ok(capsys, "cast", proj, "set", "Fury", "--about", "  half-elf   ranger ", "--height", "")
    assert out.strip() == "cast Fury [draft]: colour green, about half-elf ranger"
    for bad, msg in ((["set", "Nobody", "--colour", "red"], "no cast Nobody"), (["set", "Fury"], "Nothing to change"),
                     (["set", "Fury", "--about", "x" * 3001], "too long")):
        code, _, err = run(capsys, "cast", proj, *bad)
        assert code == 1 and msg in err, (bad, err)
    ok(capsys, "location", proj, "add", "hall", "--plate", touch(proj / "refs" / "hall.png"))
    ok(capsys, "location", proj, "set", "hall", "--about", "gold ballroom at dusk")
    assert picture_of(ledger(proj), "hall", "locations") == "refs/hall.png"
    assert ledger(proj)["bible"]["locations"]["hall"] == {
        "guises": [{"id": "g01", "picture": "r001"}], "about": "gold ballroom at dusk", "made_by": {"about": "hand"}}
    ok(capsys, "location", proj, "set", "hall", "--plate", "")  # the words still say what the place is
    assert ledger(proj)["bible"]["locations"]["hall"] == {"about": "gold ballroom at dusk", "made_by": {"about": "hand"}}
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3", "--cast", "Fury", "--location", "hall")
    for what, name in (("cast", "Fury"), ("location", "hall")):
        code, _, err = run(capsys, what, proj, "remove", name)
        assert code == 1 and "named by shot s01_01" in err
    ok(capsys, "shot", proj, "s01", "set", "s01_01", "--cast", "", "--location", "")
    ok(capsys, "cast", proj, "remove", "Fury")
    ok(capsys, "location", proj, "remove", "hall")
    assert ledger(proj)["bible"]["cast"] == {} and ledger(proj)["bible"]["locations"] == {}


def test_reference_library(capsys, proj):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury", "--colour", "green")
    img = touch(proj / "refs" / "fury_front.png", "png")
    out = ok(capsys, "ref", proj, "add", img, "--tags", "Character,look,character", "--about", "Fury, front, white",
             "--cast", "Fury", "--scene", "s01")
    assert out.startswith("library r001 added: r001 image refs/fury_front.png [character, look]")
    e = ledger(proj)["library"][0]
    assert {k: e[k] for k in ("id", "path", "kind", "tags", "about", "cast", "locations", "scenes")} == {
        "id": "r001", "path": "refs/fury_front.png", "kind": "image", "tags": ["character", "look"],
        "about": "Fury, front, white", "cast": ["Fury"], "locations": [], "scenes": ["s01"]}
    assert len(e["sha1"]) == 40 and e["bytes"] == 3 and e["date"].endswith("Z")
    for args, msg in ((["add", img], "already library entry r001"),
                      (["add", touch(proj / "x.exe")], "not a reference file"),
                      (["add", touch(proj / "a.wav"), "--tags", "bad tag"], "bad tag 'bad tag'"),
                      (["add", proj / "a.wav", "--tags", ",".join(f"t{i}" for i in range(13))], "keep it to 12"),
                      (["add", proj / "a.wav", "--cast", "Nobody"], "The cast named Nobody is not in the project"),
                      (["add", proj / "a.wav", "--scene", "s09"], "The scene named s09 is not in the project"),
                      (["set", "r009", "--about", "x"], "no library entry r009"), (["set", "r001"], "Nothing to change"),
                      (["list", "--tags", "x"], "A tag filter is for the list")):
        code, _, err = run(capsys, "ref", proj, *args)
        assert code == 1 and msg in err, (args, err)
    ok(capsys, "ref", proj, "add", touch(proj / "audio" / "fury.wav", "wav"), "--tags", "voice")
    ok(capsys, "ref", proj, "set", "r001", "--tags", "character")
    assert ledger(proj)["library"][0]["tags"] == ["character"]
    lines = ok(capsys, "ref", proj, "list", "--tag", "voice").splitlines()
    assert lines == ["r002 audio audio/fury.wav [voice]"]
    assert "all 2 registered files present and unchanged" in ok(capsys, "verify", proj)
    img.write_text("repainted", encoding="utf-8")
    code, out, _ = run(capsys, "verify", proj)
    assert code == 1 and "CHANGED  library r001: refs/fury_front.png" in out
    # a job's ref holds the entry; removing the entry keeps the file and never reuses the id
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--duration", "4")
    ok(capsys, "job", proj, "s01", "ref", "j1", "add", "r002", "--role", "voice")
    code, _, err = run(capsys, "ref", proj, "remove", "r002")
    assert code == 1 and "sent by take j1" in err
    ok(capsys, "job", proj, "s01", "ref", "j1", "clear")
    ok(capsys, "ref", proj, "remove", "r002")
    assert (proj / "audio" / "fury.wav").is_file()
    ok(capsys, "ref", proj, "add", proj / "audio" / "fury.wav")
    assert [x["id"] for x in ledger(proj)["library"]] == ["r001", "r003"]
    ok(capsys, "ref", proj, "want", "--kind", "image", "--about", "Fury's back", "--cast", "Fury")
    code, _, err = run(capsys, "cast", proj, "remove", "Fury")  # a picture still to be made of them stands in the way
    assert code == 1 and "named by library r004;" in err
    ok(capsys, "ref", proj, "remove", "r004")
    ok(capsys, "cast", proj, "remove", "Fury")  # one that is there stays, and names nobody
    assert ledger(proj)["library"][0]["cast"] == [] and "library r001 no longer names it" in ledger(proj)["log"][-1]["event"]


def test_job_draft_by_default_set_and_refs(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    code, out, err = run(capsys, "job", proj, "s01", "add", "d1", "--target", "h3", "--duration", "6")
    assert code == 0 and "take d1 added (draft, h3)" in out and not err
    job = scene(proj)["jobs"][0]
    assert (job["grade"], job["target"], job["route"], job["shots"], job["refs"], job["h3"]) == \
        ("draft", "h3", "h3-local", [], [], None) and "waiver" not in job
    ok(capsys, "job", proj, "s01", "set", "d1", "--h3-size", "640x352")  # no mode named: it follows from the pictures
    assert scene(proj)["jobs"][0]["h3"]["mode"] is None
    out = ok(capsys, "job", proj, "s01", "set", "d1", "--h3-mode", "fl2v", "--h3-size", "1280x720", "--h3-final", "on",
             "--steps", "12", "--shots", "s01_01")
    h3 = scene(proj)["jobs"][0]["h3"]
    assert h3 == {"mode": "fl2v", "width": 1280, "height": 720, "final": True, "continuity": "none",
                  "context_from": None, "segments": None, "frames_per_segment": None, "steps": 12}
    assert scene(proj)["jobs"][0]["shots"] == ["s01_01"] and out.startswith("take d1 set: shots s01_01")
    ok(capsys, "job", proj, "s01", "set", "d1", "--h3-mode", "")  # back to "from its pictures"; the rest stays
    assert scene(proj)["jobs"][0]["h3"] == {**h3, "mode": None}
    ok(capsys, "job", proj, "s01", "set", "d1", "--h3-mode", "fl2v")
    ok(capsys, "take", proj, "d1", "add", touch(proj / "take_1.mp4"))
    out = ok(capsys, "job", proj, "s01", "set", "d1", "--context-from", "d1/1", "--continuity", "context")
    assert scene(proj)["jobs"][0]["h3"]["context_from"] == "d1/1"
    for args, msg in ((["set", "d1", "--h3-size", "big"], "is not width x height"), (["set", "d1"], "Nothing to change"),
                      (["set", "d1", "--context-from", "nobody/1"], "not in this project"),
                      (["set", "d1", "--steps", "0"], "The steps must be 1 or more"), (["set", "d9", "--duration", "3"], "no take d9"),
                      (["set", "d1", "--grade", "final"], "the grade is changed on its own")):
        code, _, err = run(capsys, "job", proj, "s01", *args)
        assert code == 1 and msg in err, (args, err)
    out = ok(capsys, "job", proj, "s01", "set", "d1", "--target", "seedance")
    assert "target seedance; route fal-seedance (was h3-local: the seedance default)" in out
    assert scene(proj)["jobs"][0]["h3"]["mode"] == "fl2v"  # the h3 block stays for a switch back; seedance ignores it
    code, _, err = run(capsys, "job", proj, "s01", "set", "d1", "--h3-mode", "t2v")
    assert code == 1 and "apply only to a take that targets H3" in err
    # refs: library entries in order, with roles
    for name in ("first.png", "last.png", "mid.png"):
        ok(capsys, "ref", proj, "add", touch(proj / "refs" / name, name))
    ok(capsys, "job", proj, "s01", "ref", "d1", "add", "r001", "--role", "first")
    ok(capsys, "job", proj, "s01", "ref", "d1", "add", "r002", "--role", "last")
    out = ok(capsys, "job", proj, "s01", "ref", "d1", "add", "r003", "--role", "anchor", "--at", "3", "--pos", "2")
    assert out.strip() == "take d1 ref r003 (image) added as anchor at 3 s, position 2 of 3"
    assert scene(proj)["jobs"][0]["refs"] == [{"ref": "r001", "role": "first", "at_s": None},
                                              {"ref": "r003", "role": "anchor", "at_s": 3},
                                              {"ref": "r002", "role": "last", "at_s": None}]
    for args, msg in ((["add", "r001", "--role", "first"], "already sends r001 as first"),
                      (["add", "r001", "--role", "hero"], "The role is one of"),
                      (["add", "r001", "--role", "anchor"], "an anchor needs one"),
                      (["add", "r001", "--role", "look", "--at", "1"], "goes with an anchor reference"),
                      (["add", "r001", "--role", "anchor", "--at", "9"], "past the take's 6 s"),
                      (["add", "r001", "--role", "look", "--pos", "9"], "The position is 1 to 4"),
                      (["add", "r009", "--role", "look"], "no library entry r009"),
                      (["remove", "r009"], "does not send r009"), (["drop"], "fp job <p> <sid> add")):
        code, _, err = run(capsys, "job", proj, "s01", "ref", "d1", *args)
        assert code == 1 and msg in err, (args, err)
    ok(capsys, "job", proj, "s01", "ref", "d1", "remove", "r003")
    assert [r["ref"] for r in scene(proj)["jobs"][0]["refs"]] == ["r001", "r002"]
    assert "take d1 [s01_01] draft seedance fal-seedance 6 s  no blockout clip  refs 2" in ok(capsys, "status", proj)


def test_final_is_a_quality_of_a_run_not_a_status_to_earn(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    jd = proj / "jobs" / "j1"
    msg = fp.record_take(jd, touch(jd / "take_1.mp4", "t1"), usd=1.0, request_id="r1", route="fal-seedance")
    assert "registered (pending)" in msg
    take = scene(proj)["jobs"][0]["takes"][0]
    assert (take["grade"], take["target"]) == ("draft", "seedance")
    ok(capsys, "take", proj, "j1", "1", "approve")
    out = ok(capsys, "job", proj, "s01", "grade", "j1", "final")  # no beats, no plan, no words asked for
    assert out.strip() == "take j1 grade final (was draft)"
    job = scene(proj)["jobs"][0]
    assert (job["grade"], job["takes"][0]["grade"]) == ("final", "draft")  # a take says what it was made as
    code, _, err = run(capsys, "job", proj, "s01", "grade", "j1", "final", "--as-is", "go")
    assert code == 1 and "not understood" in err
    ok(capsys, "job", proj, "s01", "grade", "j1", "draft")
    ok(capsys, "job", proj, "s01", "add", "j2", "--shots", "s01_01", "--duration", "4", "--grade", "final")
    code, _, err = run(capsys, "job", proj, "s01", "add", "j2", "--grade", "draft")
    assert code == 1 and "its grade is changed on its own" in err


def test_an_old_waiver_and_old_verdicts_load_and_stop_nothing(capsys, proj):
    """A ledger from before 2026-12-22: a final under a waiver, a rejected version in use, superseded ones, a promoted
    take. It reads, runs, shows and loses nothing."""
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats1.md", "1"))
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats2.md", "2"))
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt", "p"))
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / "take_1.mp4"))
    d = ledger(proj)
    sc = d["scenes"][0]
    sc["artifacts"]["beats"]["versions"][0].update(verdict="superseded", approved_date="2026-12-01T00:00:00Z")
    sc["artifacts"]["beats"]["versions"][1]["verdict"] = "rejected"
    waiver = {"words": "ship it", "date": "2026-12-02T00:00:00Z", "unmet": ["plan"], "by": "director"}
    sc["jobs"][0].update(grade="final", waiver=waiver)
    promoted = {"from": "draft", "date": "2026-12-02T00:00:00Z", "by": "director", "waiver": "ship it"}
    sc["jobs"][0]["takes"][0].update(grade="final", promoted=promoted)
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    said = ok(capsys, "status", proj)  # the last version that was not rejected is the one in use; no waiver is shown
    assert re.search(r"beats +current v1 kept earlier +versions 2: kept earlier 1, rejected 1", said) and "waiver 20" not in said
    okay, line = fp.run_gate(proj / "jobs" / "j1")
    assert okay and "the scene One dance has no plan, " in line
    said = "v2 is newer and was rejected earlier, so v1 is the one in use"
    assert f"the beats list of the scene One dance: {said}" in line and "no beats list" not in line
    assert f"notice: the beats list of s01: {said}" in ok(capsys, "next", proj)
    ok(capsys, "job", proj, "s01", "set", "j1", "--duration", "3")
    after = scene(proj)
    assert after["jobs"][0]["waiver"] == waiver and after["jobs"][0]["takes"][0]["promoted"] == promoted
    assert [x["verdict"] for x in after["artifacts"]["beats"]["versions"]] == ["superseded", "rejected"]


def test_direct_track_has_no_guide_rungs(capsys, proj):
    init(capsys, proj)
    met_ladder(capsys, proj, "direct")
    sc = scene(proj)
    assert fp.ladder(sc) == ("beats", "plan", "refs", "prompt", "draft", "final") and sc["status"] == "refs"
    line = next_line(capsys, proj)
    assert line.startswith("NEXT: s01 prompt (track direct): fp job") and "--target seedance|happywan|magi|h3" in line
    out = ok(capsys, "job", proj, "s01", "add", "j1", "--shots", TAVERN_SHOTS, "--duration", "5", "--target", "h3",
             "--grade", "final")
    assert "take j1 added (final, h3)" in out
    okay, line = fp.run_gate(proj / "jobs" / "j1")
    assert not okay and "take j1 has no prompt yet" in line
    assert next_line(capsys, proj).startswith("NEXT: s01 prompt: /seedance-prompt-writing")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt"))
    okay, line = fp.run_gate(proj / "jobs" / "j1")
    assert okay and line.startswith("ledger: take j1 is a final; notices: The prompt leaves out shot sh010")  # it holds none of them
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / "take_1.mp4"), "--verdict", "approved")
    assert scene(proj)["status"] == "final"
    assert f"take j1 [{TAVERN_SHOTS}] final h3 h3-local 5 s  refs 0" in ok(capsys, "status", proj)
    # a newer version of an earlier step holds nothing up
    ok(capsys, "art", proj, "s01", "refs", "add", touch(proj / "refs" / "s01" / "v002" / "b.png").parent)
    assert fp.run_gate(proj / "jobs" / "j1")[0]


def test_learnings_on_the_project_and_the_platform_inbox(capsys, proj, tmp_path, monkeypatch):
    inbox = tmp_path / "platform" / "learnings.jsonl"
    monkeypatch.setenv("FILM_PLATFORM_LEARNINGS", str(inbox))
    init(capsys, proj)
    out = ok(capsys, "learn", proj, "add", "--text", "  Plates read better at dusk ", "--source", "s01 refs thread")
    assert out.strip() == "learning L001 added (open)" and not inbox.exists()
    out = ok(capsys, "learn", proj, "add", "--text", "H3 drifts past 10 s", "--by", "director", "--platform")
    assert out.strip() == "learning L002 added (open); filed in the platform inbox as P0001"
    rec = json.loads(inbox.read_text(encoding="utf-8").splitlines()[0])
    assert (rec["id"], rec["text"], rec["project"], rec["by"], rec["state"], rec["source"]) == \
        ("P0001", "H3 drifts past 10 s", "proj", "director", "open", "L002")
    l1, l2 = ledger(proj)["learnings"]
    assert (l1["text"], l1["source"], l1["by"], l1["state"], l1["platform"]) == \
        ("Plates read better at dusk", "s01 refs thread", "claude", "open", None)
    assert l2["platform"] == "P0001"
    ok(capsys, "learn", proj, "set", "L001", "--state", "kept", "--note", "use for s02")
    assert ledger(proj)["learnings"][0]["state"] == "kept" and ledger(proj)["learnings"][0]["note"] == "use for s02"
    listed = ok(capsys, "learn", proj, "list")
    assert "L001 [kept] by claude: Plates read better at dusk (source s01 refs thread) | note use for s02" in listed
    assert "L002 [open] by director: H3 drifts past 10 s | platform P0001" in listed
    for args, msg in ((["add"], "The learning is empty"), (["set", "L009", "--state", "kept"], "no learning L009"),
                      (["set", "L001"], "Name the learning to change."), (["set", "L001", "--state", "open"], "invalid choice"),
                      (["add", "--text", "x" * 1001], "too long")):
        code, _, err = run(capsys, "learn", proj, *args)
        assert code == 1 and msg in err, (args, err)
    assert "learnings 1 open, 1 kept, 0 dropped" in ok(capsys, "status", proj)


def test_package_calls_the_target_compile(capsys, proj, monkeypatch):
    """targets.py belongs to the executors packet; a stand-in module checks the call and the output here."""
    import types
    calls = []

    def compile_(L, sc, job):
        calls.append(("compile", sc["id"], job["id"]))
        return {"schema": "film_package/v1", "job": job["id"], "target": job["target"]}, ["no prompt version yet"]

    def write_package(L, sc, job):
        calls.append(("write", sc["id"], job["id"]))
        return [L.dir / "jobs" / job["id"] / "package.json"], []

    stand_in = types.SimpleNamespace(compile=compile_, write_package=write_package)
    monkeypatch.setattr(fp, "load_targets", lambda: stand_in)
    init(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "d1", "--target", "h3", "--duration", "4")
    raw = (proj / "production.json").read_bytes()
    out = ok(capsys, "package", proj, "d1")
    assert '"schema": "film_package/v1"' in out and "problem: no prompt version yet" in out
    assert out.strip().endswith("package d1 (h3, draft): 1 problem(s)")
    out = ok(capsys, "package", proj, "d1", "--write")
    assert "wrote " in out and out.strip().endswith("package d1 (h3, draft): no problems")
    assert calls == [("compile", "s01", "d1"), ("write", "s01", "d1")]
    assert (proj / "production.json").read_bytes() == raw  # the ledger is only read
    code, _, err = run(capsys, "package", proj, "s01")
    assert code == 1 and "is a scene, not a take" in err

    def broken(L, sc, job):
        raise KeyError("refs")

    monkeypatch.setattr(fp, "load_targets", lambda: types.SimpleNamespace(compile=broken, write_package=broken))
    code, _, err = run(capsys, "package", proj, "d1")
    assert code == 1 and "compile failed inside targets.py" in err and "Traceback" not in err and "refs" not in err


# --------------------------------------------------------------------------- Part 6: what a change touches
def h3_job(capsys, proj, jid="d1", duration="3"):
    """A draft H3 job (i2v) on s01 with a prompt and a first picture, its package written with the real targets.py."""
    ok(capsys, "shot", proj, "s01", "add", f"{jid}_sh", "--range", "0", duration)
    ok(capsys, "job", proj, "s01", "add", jid, "--shots", f"{jid}_sh", "--target", "h3", "--duration", duration)
    ok(capsys, "job", proj, "s01", "set", jid, "--h3-mode", "i2v")
    ok(capsys, "ref", proj, "add", touch(proj / "refs" / f"{jid}_first.png", "first"))
    rid = ledger(proj)["library"][-1]["id"]
    ok(capsys, "job", proj, "s01", "ref", jid, "add", rid, "--role", "first")
    ok(capsys, "art", proj, jid, "prompt", "add", touch(proj / "jobs" / jid / "prompt_v1.txt", "words one"))
    ok(capsys, "package", proj, jid, "--write")
    return rid


def affected(capsys, proj):
    return json.loads(ok(capsys, "affected", proj, "--json"))


def test_a_take_remembers_its_package_and_goes_stale(capsys, proj):
    init(capsys, proj)
    assert affected(capsys, proj) == []
    rid = h3_job(capsys, proj)
    pkg = json.loads((proj / "jobs" / "d1" / "package.json").read_text(encoding="utf-8"))
    ok(capsys, "take", proj, "d1", "add", touch(proj / "jobs" / "d1" / "take_1.mp4", "t1"))
    mw = scene(proj)["jobs"][0]["takes"][0]["made_with"]
    assert set(mw) == {"package_sha1", "prompt", "refs", "guide_sha1", "duration_s", "settings", "segments", "compiled", "shots"}
    assert mw["segments"] == [] and mw["shots"] == [{"id": "d1_sh", "length_s": 3}]  # not a chain
    assert mw["prompt"] == {"v": "v1", "sha1": pkg["prompt"]["sha1"]} and mw["compiled"] == pkg["compiled"]
    assert mw["refs"] == [{"id": rid, "sha1": pkg["refs"][0]["sha1"], "role": "first"}]
    assert (mw["guide_sha1"], mw["duration_s"]) == (None, 3) and len(mw["package_sha1"]) == 40
    raw = (proj / "production.json").read_bytes()
    assert affected(capsys, proj) == []  # the take agrees with the job; the compiled date is not compared
    assert (proj / "production.json").read_bytes() == raw and "affected: 0" in ok(capsys, "affected", proj)
    ok(capsys, "art", proj, "d1", "prompt", "add", touch(proj / "jobs" / "d1" / "prompt_v2.txt", "words two"))
    (proj / "refs" / "d1_first.png").write_text("repainted", encoding="utf-8")
    found = affected(capsys, proj)
    assert {"item": "take:d1/1", "kind": "stale-take", "cause": "prompt",
            "text": "version 1 of d1 was made with prompt v1; the current prompt is v2"} in found
    assert {"item": "take:d1/1", "kind": "stale-take", "cause": f"ref {rid}",
            "text": f"version 1 of d1 was made with {rid} before it changed"} in found
    assert {x["kind"] for x in found if x["item"] == "job:d1"} == {"stale-package"}
    changed = [x for x in found if x["kind"] == "changed-file"]
    assert changed == [{"item": f"library:{rid}", "kind": "changed-file", "cause": "sha1",
                        "text": f"library {rid}: refs/d1_first.png differs from the registered file; "
                                "used by take d1, version 1 of d1"}]
    lines = ok(capsys, "affected", proj).splitlines()
    assert lines[0].startswith("stale-take    take:d1/1: version 1 of d1 was made with prompt v1") and \
        lines[-1] == f"affected: {len(found)}"
    # a package that does not parse: the take is still registered, with made_with null
    (proj / "jobs" / "d1" / "package.json").write_text("{broken", encoding="utf-8")
    msg = fp.record_take(proj / "jobs" / "d1", touch(proj / "jobs" / "d1" / "take_2.mp4", "t2"),
                         usd=None, request_id=None, route="h3-local")
    assert "registered (pending)" in msg and scene(proj)["jobs"][0]["takes"][1]["made_with"] is None
    assert {"item": "job:d1", "kind": "stale-package", "cause": "package",
            "text": "jobs/d1/package.json does not parse"} in affected(capsys, proj)
    (proj / "jobs" / "d1" / "package.json").unlink()
    assert {"item": "job:d1", "kind": "stale-package", "cause": "package",
            "text": "take d1 has versions and no jobs/d1/package.json"} in affected(capsys, proj)


def test_affected_lengths_dates_missing_and_reports(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "6")
    ok(capsys, "audio", proj, "s01", "add", touch(proj / "hit.wav"), "--kind", "sfx", "--at", "4")
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md"))
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script.md"))
    d = ledger(proj)
    old = d["films"][0]["artifacts"]["script"]["versions"][0]
    old["date"] = "2026-01-01T00:00:00Z"
    old.pop("sources")  # one from before a version kept what it was made from goes by its date
    d["scenes"][0]["jobs"][0]["shots"].append("s01_gone")
    d["scenes"][0]["jobs"][0]["refs"].append({"ref": "r042", "role": "look", "at_s": None})
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    found = affected(capsys, proj)
    want = [{"item": "job:j1", "kind": "length", "cause": "duration", "text": "take j1 runs 6 s; its shots span 3 s"},
            {"item": "audio:s01/a01", "kind": "length", "cause": "at", "text": "sound a01 starts at 4 s, past s01's 3 s"},
            {"item": "script", "kind": "older-than", "cause": "story",
             "text": "the current script was registered before the current story"},
            {"item": "job:j1", "kind": "missing", "cause": "shot s01_gone",
             "text": "take j1 names shot s01_gone, which s01 no longer has"},
            {"item": "job:j1", "kind": "missing", "cause": "ref r042",
             "text": "take j1 sends r042, which is not in the library"}]
    assert found == want
    reviewed = touch(proj / "jobs" / "j1" / "take.mp4", "take")
    report = touch(proj / "reviews" / "j1.md", "# facts")
    code, _, err = run(capsys, "report", proj, "add", "--item", "job:j1", "--by", "gemini", "--file", report)
    assert code == 1 and "--of <reviewed file>" in err
    out = ok(capsys, "report", proj, "add", "--item", "job:j1", "--by", "gemini", "--file", report, "--of", reviewed,
             "--model", "gemini-3-pro")
    assert out.strip() == "report R001 registered on job:j1: reviews/j1.md"
    listed = json.loads(ok(capsys, "report", proj, "list", "--json"))
    assert len(listed) == 1 and set(listed[0]) == {"id", "item", "by", "model", "path", "sha1", "of", "of_sha1", "date"}
    assert (listed[0]["of"], listed[0]["model"]) == ("jobs/j1/take.mp4", "gemini-3-pro")
    assert json.loads(ok(capsys, "report", proj, "list", "--item", "scene:s01", "--json")) == []
    assert "R001 job:j1 by gemini (gemini-3-pro)" in ok(capsys, "report", proj, "list")
    assert not [x for x in affected(capsys, proj) if x["kind"] == "stale-report"]
    reviewed.write_text("re-cut", encoding="utf-8")
    assert {"item": "job:j1", "kind": "stale-report", "cause": "sha1",
            "text": "report R001 (gemini) reviewed jobs/j1/take.mp4 before it changed"} in affected(capsys, proj)


def test_flags_add_set_list(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "t.mp4"))
    out = ok(capsys, "flag", proj, "add", "--item", "take:j1/1", "--text", " the beat lands late ", "--cause",
             "s01 plan v2 moved the turn")
    assert out.strip() == "flag F001 added on take:j1/1 (open)"
    ok(capsys, "flag", proj, "add", "--item", "rung:s01/beats", "--text", "beat 4 repeats beat 2", "--by", "gemini")
    for key in ("project", "story", "scene:s01", "timeline:s01", "shot:s01_01", "job:j1", "cast:Nobody"):
        code, _, err = run(capsys, "flag", proj, "add", "--item", key, "--text", "x")
        assert (code == 0) == (key != "cast:Nobody"), (key, err)
    for key, msg in (("scene:s09", "unknown scene s09"), ("take:j1/7", "take"), ("job:j9", "no take j9"),
                     ("rung:s01/paint", "not a scene kind"), ("scenes", "'scenes' does not name a part of the project"),
                     ("library:r001", "no library entry r001")):
        code, _, err = run(capsys, "flag", proj, "add", "--item", key, "--text", "x")
        assert code == 1 and msg in err, (key, err)
    for args, msg in ((["add", "--item", "job:j1", "--text", "x" * 601], "too long"),
                      (["add", "--item", "job:j1"], "needs what it is about and what it says"),
                      (["add", "--item", "job:j1", "--text", "x", "--by", "someone"], "invalid choice"),
                      (["set", "F099", "--state", "task"], "no flag F099"), (["set", "F001"], "--state"),
                      (["set", "F001", "--state", "done"], "invalid choice")):
        code, _, err = run(capsys, "flag", proj, *args)
        assert code == 1 and msg in err, (args, err)
    ok(capsys, "flag", proj, "set", "F001", "--state", "task")
    ok(capsys, "flag", proj, "set", "F002", "--state", "ignored", "--note", "intended")
    flags = json.loads(ok(capsys, "flag", proj, "list", "--json"))
    assert set(flags[0]) == {"id", "item", "text", "cause", "by", "state", "date", "note"}
    assert (flags[0]["text"], flags[0]["state"], flags[0]["by"]) == ("the beat lands late", "task", "claude")
    assert (flags[1]["state"], flags[1]["note"], flags[1]["by"]) == ("ignored", "intended", "gemini")
    assert [f["id"] for f in json.loads(ok(capsys, "flag", proj, "list", "--state", "open", "--json"))] == \
        [f"F00{i}" for i in range(3, 9)]
    assert ok(capsys, "flag", proj, "list", "--item", "take:j1/1").strip() == \
        "F001 [task] take:j1/1 by claude: the beat lands late (cause: s01 plan v2 moved the turn)"
    assert ledger(proj)["log"][-1]["event"] == "flag F002 ignored (was open): intended"


def test_chained_h3_job_segments(capsys, proj):
    init(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "c1", "--target", "h3", "--duration", "15")
    for name in ("p1.png", "p2.png", "p3.png"):
        ok(capsys, "ref", proj, "add", touch(proj / "refs" / name, name))
    ok(capsys, "ref", proj, "add", touch(proj / "audio" / "m.wav", "m"))
    ok(capsys, "job", proj, "s01", "add", "p1", "--target", "seedance", "--duration", "15")
    code, _, err = run(capsys, "job", proj, "s01", "segment", "p1", "add", "--panel", "r001")
    assert code == 1 and "is not an H3 take" in err
    # no settings first: a segment makes the job a chain, at the runner's defaults
    out = ok(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r001", "--seed", "7")
    assert out.strip() == "take c1 segment added at 1: 1. r001 seed 7"
    ok(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r003")
    ok(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r002", "--pos", "2")
    h3 = scene(proj)["jobs"][0]["h3"]
    assert h3["segments"] == [{"panel": "r001", "seed": 7}, {"panel": "r002", "seed": None},
                              {"panel": "r003", "seed": None}]
    assert (h3["frames_per_segment"], h3["steps"], h3["continuity"], h3["mode"]) == (209, 20, "chain", None)
    ok(capsys, "job", proj, "s01", "set", "c1", "--frames-per-segment", "161", "--steps", "16")
    ok(capsys, "job", proj, "s01", "segment", "c1", "set", "3", "--seed", "11", "--panel", "r001")
    ok(capsys, "job", proj, "s01", "segment", "c1", "remove", "2")
    h3 = scene(proj)["jobs"][0]["h3"]
    assert h3["segments"] == [{"panel": "r001", "seed": 7}, {"panel": "r001", "seed": 11}]
    assert (h3["frames_per_segment"], h3["steps"]) == (161, 16)
    for args, msg in ((["add"], "needs its panel picture"), (["add", "--panel", "r004"], "a segment's panel is a picture"),
                      (["add", "--panel", "r009"], "no library entry r009"), (["set", "5", "--seed", "1"], "no segment 5"),
                      (["set", "1"], "Nothing to change"), (["add", "--panel", "r001", "--pos", "9"], "The position is 1 to 3"),
                      (["add", "--panel", "r001", "--seed", "-1"], "The seed cannot be below 0"), (["swap"], "segment <jid>")):
        code, _, err = run(capsys, "job", proj, "s01", "segment", "c1", *args)
        assert code == 1 and msg in err, (args, err)
    code, _, err = run(capsys, "job", proj, "s01", "set", "c1", "--panel", "r001")
    assert code == 1 and "belong to a chain segment" in err
    for _ in range(4):
        ok(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r002")
    code, _, err = run(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r002")
    assert code == 1 and "at most 6 segments" in err
    assert ok(capsys, "job", proj, "s01", "segment", "c1", "clear").strip() == "take c1 segments cleared (6)"
    assert scene(proj)["jobs"][0]["h3"]["segments"] is None


# --------------------------------------------------------------------------- the direct track in a plan; reads leave no trace
DIRECT_PLAN = QUICK_PLAN.replace("Track: quick", "Track: direct")


def test_a_direct_plan_passes_beats_check_without_a_floor_plan():
    """Direct skips exactly one beats_check rule: the floor plan (the staging pre-vis and blockout build from). The
    quick limits never applied to it; beats, structure, shots, runtime and the clip length still do."""
    bc = fp.sibling("beats_check")
    no_floor = re.sub(r"## Floor plan\n(.+\n)+?\n", "", DIRECT_PLAN)
    assert "## Floor plan" not in no_floor
    problems, _, facts = bc.check(bc.load_plan(no_floor))
    assert problems == [] and facts["track"] == "direct"
    full = no_floor.replace("Track: direct", "Track: full")
    assert "## Floor plan is missing or empty" in bc.check(bc.load_plan(full))[0]
    long_direct = DIRECT_PLAN.replace("| 3 | her empty eyes", "| 30 | her empty eyes")
    problems = bc.check(bc.load_plan(long_direct))[0]  # a 33 s direct plan: no quick limit, the runtime still checked
    assert problems and not any("Track: quick" in x for x in problems) and any("## Runtime" in x for x in problems)
    dropped = DIRECT_PLAN.replace("| sh020 | 3-4 |", "| sh020 | 4 |")
    assert any("beat 3" in x for x in bc.check(bc.load_plan(dropped))[0])


def test_the_direct_track_survives_a_plan(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    out = ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_d.md", DIRECT_PLAN))
    assert "track direct" in out and scene(proj)["track"] == "direct"
    sc = scene(proj)
    assert (sc["track"], sc["status"]) == ("direct", "plan") and fp.ladder(sc)[:3] == ("beats", "plan", "refs")
    # a track that came from a plan follows the next plan; the director's own switch holds
    ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_f.md", QUICK_PLAN.replace("Track: quick", "Track: full")))
    assert scene(proj)["track"] == "full"  # registering a plan sets its track
    ok(capsys, "scene", proj, "track", "s01", "direct")
    ok(capsys, "review", proj, "s01", "plan", "v2", "keep")
    assert scene(proj)["track"] == "direct"
    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    assert scene(proj)["track"] == "direct"
    d = ledger(proj)
    d["scenes"][0]["track_by"] = "plan"
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    ok(capsys, "review", proj, "s01", "plan", "v1", "use")
    ok(capsys, "art", proj, "s01", "plan", "retire", "v1", "--note", "no")  # v3 comes into use, and its track with it
    assert scene(proj)["plan"]["current"] == "v3" and scene(proj)["track"] == "full"


def snapshot(folder: Path) -> dict:
    return {str(f.relative_to(folder)): f.stat().st_mtime_ns for f in sorted(folder.rglob("*"))}


def test_a_read_leaves_the_project_folder_untouched(capsys, tmp_path, monkeypatch):
    p = tmp_path / "proj"
    assert fp.main(["init", str(p), "--title", "Reads"]) == 0
    assert fp.main(["scene", str(p), "add", "s01", "--name", "One"]) == 0
    (p / "production.json.lock").unlink()  # the writes left their lock; a read must not bring it back
    capsys.readouterr()
    before = snapshot(p)
    assert "production.json.lock" not in before
    monkeypatch.setattr(fp, "load_targets", lambda: (_ for _ in ()).throw(fp.UserError("no targets in this test")))
    reads = (["status"], ["status", "--json"], ["verify"], ["next"], ["affected"], ["affected", "--json"],
             ["cast", "list"], ["location", "list"], ["scene", "list"], ["ref", "list"], ["learn", "list"],
             ["flag", "list"], ["flag", "list", "--json"], ["report", "list"], ["audio", "s01", "list"])
    for args in reads:
        code = fp.main([args[0], str(p), *args[1:]])
        capsys.readouterr()
        assert code == 0, args
        assert snapshot(p) == before, args
    held = fp.ledger_lock(p)  # a read does not wait for a writer: it reads the last whole file
    assert held.acquire()
    try:
        assert fp.main(["status", str(p)]) == 0
    finally:
        held.release()
    capsys.readouterr()
    assert fp.main(["scene", str(p), "set", "s01", "--name", "Written"]) == 0  # a write still takes the lock
    assert (p / "production.json.lock").is_file()


def test_a_save_without_the_lock_is_refused(tmp_path, capsys):
    p = tmp_path / "proj"
    assert fp.main(["init", str(p), "--title", "Guard"]) == 0
    before = (p / "production.json").read_bytes()
    L = fp.Ledger(str(p)).load()
    with pytest.raises(fp.UserError, match="without the ledger lock"):
        L.save("unlocked")
    assert (p / "production.json").read_bytes() == before


# --------------------------------------------------------------------------- spoken lines, cast voices, the song brief (Part 11.1)
def test_cast_voice_and_spoken_lines(capsys, proj):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury", "--colour", "green")
    out = ok(capsys, "cast", proj, "set", "Fury", "--voice-id", "EXAVITQu4vr4xnSDxMaL", "--voice-name", "Sarah")
    assert "voice_id EXAVITQu4vr4xnSDxMaL, voice_name Sarah" in out
    code, _, err = run(capsys, "cast", proj, "set", "Fury", "--voice-id", "bad id!")
    assert code == 1 and "bad voice id" in err
    out = ok(capsys, "line", proj, "s01", "add", "--who", "Fury", "--text", "  We dance   or we burn. ", "--at", "2.5")
    assert out.strip() == "line l01 added to s01 at 1 of 1: Fury: We dance or we burn."
    code, _, err = run(capsys, "line", proj, "s01", "add", "--who", "narrator", "--text", "Long ago.", "--pos", "1")
    assert code == 0 and "narrator has no voice yet" in err
    lines = json.loads(ok(capsys, "line", proj, "s01", "list", "--json"))
    assert lines == [{"id": "l02", "who": "narrator", "text": "Long ago.", "voice_id": None, "at_s": None, "note": ""},
                     {"id": "l01", "who": "Fury", "text": "We dance or we burn.", "voice_id": None, "at_s": 2.5,
                      "note": ""}]
    for args, msg in ((["add", "--who", "Nobody", "--text", "x"], "is neither a cast member nor the narrator"),
                      (["add", "--who", "Fury", "--text", " "], "The line is empty"),
                      (["add", "--who", "Fury", "--text", "x" * 2001], "too long"),
                      (["add", "--who", "Fury"], "needs its speaker and its words"), (["set", "l09", "--note", "x"], "no line l09"),
                      (["set", "l01"], "Nothing to change"), (["set", "l01", "--at", "x"], "not a number"),
                      (["add", "--who", "Fury", "--text", "x", "--pos", "9"], "The position is 1 to 3"),
                      (["list", "--who", "Fury"], "Listing lines takes no line or field")):
        code, _, err = run(capsys, "line", proj, "s01", *args)
        assert code == 1 and msg in err, (args, err)
    assert {"item": "line:s01/l02", "kind": "missing", "cause": "voice narrator",
            "text": "line l02's speaker narrator has no voice"} in affected(capsys, proj)
    ok(capsys, "line", proj, "s01", "set", "l02", "--voice-id", "nPczCjzI2devNBz1zQrb", "--note", "slow")
    # a placed voice sound remembers the line's text and voice; a change to either makes it stale
    wav = touch(proj / "audio" / "voice" / "s01_l01.mp3", "mp3")
    out = ok(capsys, "audio", proj, "s01", "add", wav, "--kind", "voice", "--line", "l01", "--model", "eleven_v3")
    assert out.strip().endswith("from line l01")
    a01 = sounds(proj)[0]
    assert a01["made_from"] == {"line": "l01", "text_sha1": fp.text_sha1("We dance or we burn."),
                                "voice_id": "EXAVITQu4vr4xnSDxMaL", "model": "eleven_v3"}
    assert set(a01) == {"id", "kind", "path", "label", "at_s", "in_s", "gain_db", "mute", "sha1", "bytes", "date",
                        "made_from"}
    assert "  lines    2 (1 with a current sound)" in ok(capsys, "status", proj)
    assert affected(capsys, proj) == []
    for args, msg in ((["add", wav, "--kind", "sfx", "--line", "l01"], "Only a voice sound is made from a spoken line"),
                      (["add", wav, "--kind", "voice", "--model", "m"], "recorded only for a sound made from a spoken line"),
                      (["add", wav, "--kind", "voice", "--line", "l07"], "no line l07"),
                      (["set", "a01", "--line", "l02"], "recorded when the sound is added")):
        code, _, err = run(capsys, "audio", proj, "s01", *args)
        assert code == 1 and msg in err, (args, err)
    ok(capsys, "line", proj, "s01", "set", "l01", "--text", "We dance, or we burn.")
    ok(capsys, "cast", proj, "set", "Fury", "--voice-id", "XB0fDUnXU5powFXDhCwa")
    found = affected(capsys, proj)
    assert found == [{"item": "line:s01/l01", "kind": "stale-voice", "cause": "text",
                      "text": "sound a01 was made from an earlier text of line l01"},
                     {"item": "line:s01/l01", "kind": "stale-voice", "cause": "voice",
                      "text": "sound a01 of line l01 was spoken with voice EXAVITQu4vr4xnSDxMaL; the line's voice is "
                              "XB0fDUnXU5powFXDhCwa now"}]
    assert "  lines    2 (0 with a current sound)" in ok(capsys, "status", proj)
    code, _, err = run(capsys, "line", proj, "s01", "remove", "l01")
    assert code == 1 and "placed sound made from it (a01)" in err
    code, _, err = run(capsys, "cast", proj, "remove", "Fury")
    assert code == 1 and "line s01/l01" in err
    ok(capsys, "line", proj, "s01", "remove", "l01", "--keep-audio")
    assert {"item": "audio:s01/a01", "kind": "missing", "cause": "line l01",
            "text": "sound a01 was made from line l01, which s01 no longer has"} in affected(capsys, proj)
    ok(capsys, "line", proj, "s01", "add", "--who", "Fury", "--text", "Again.")
    assert [x["id"] for x in scene(proj)["lines"]] == ["l02", "l03"]  # an id is never reused
    ok(capsys, "flag", proj, "add", "--item", "line:s01/l03", "--text", "too fast for the bar")
    code, _, err = run(capsys, "flag", proj, "add", "--item", "line:s01/l01", "--text", "x")
    assert code == 1 and "no line l01" in err


def test_song_brief_is_a_project_kind(capsys, proj):
    init(capsys, proj)
    out = ok(capsys, "art", proj, "project", "song", "add", touch(proj / "song_v001.md", "Style: waltz"))
    assert "project song v1 registered, now in use" in out
    assert ok(capsys, "next", proj, "--film", "f01").startswith("NEXT: step 1/6 idea | project story: write")  # not the film's
    ok(capsys, "review", proj, "project", "song", "v1", "keep")
    assert "| song v1 kept |" in ok(capsys, "status", proj)
    assert next_line(capsys, proj).startswith("NEXT: project story: write")  # song is never asked for
    ok(capsys, "flag", proj, "add", "--item", "song", "--text", "the drop lands on beat 3, not 1")
    ok(capsys, "report", proj, "add", "--item", "song", "--by", "claude", "--file", touch(proj / "r.md"),
       "--of", proj / "song_v001.md")
    d = ledger(proj)
    assert d["artifacts"]["song"]["current"] == "v1"
    del d["artifacts"]["song"]  # a v4 ledger from before the kind reads as an empty slot
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    assert "| song - |" in ok(capsys, "status", proj)


def test_job_ref_set_and_remove_one_role(capsys, proj):
    init(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "d1", "--target", "h3", "--duration", "6")
    for name in ("fury.png", "hall.png"):
        ok(capsys, "ref", proj, "add", touch(proj / "refs" / name, name))
    ok(capsys, "job", proj, "s01", "ref", "d1", "add", "r001", "--role", "character")
    ok(capsys, "job", proj, "s01", "ref", "d1", "add", "r001", "--role", "first")
    ok(capsys, "job", proj, "s01", "ref", "d1", "add", "r002", "--role", "location")

    def refs():
        return [(r["ref"], r["role"], r["at_s"]) for r in scene(proj)["jobs"][0]["refs"]]

    code, _, err = run(capsys, "job", proj, "s01", "ref", "d1", "set", "r001", "--pos", "3")
    assert code == 1 and "Take d1 sends r001 as character, first: say which role" in err
    out = ok(capsys, "job", proj, "s01", "ref", "d1", "set", "r001", "--role", "first", "--new-role", "anchor",
             "--at", "2.5", "--pos", "1")
    assert out.strip() == "take d1 ref r001 set: anchor (was first) at 2.5 s, position 1 of 3"
    assert refs() == [("r001", "anchor", 2.5), ("r001", "character", None), ("r002", "location", None)]
    out = ok(capsys, "job", proj, "s01", "ref", "d1", "set", "r001", "--role", "anchor", "--new-role", "last")
    assert out.strip() == "take d1 ref r001 set: last (was anchor), time cleared, position 1 of 3"
    out = ok(capsys, "job", proj, "s01", "ref", "d1", "set", "r002", "--pos", "1")
    assert out.strip() == "take d1 ref r002 set: location, position 1 of 3"
    for args, msg in ((["set", "r002"], "Nothing to change"), (["set", "r009", "--pos", "1"], "does not send r009"),
                      (["set", "r001", "--role", "look", "--pos", "1"], "sends r001 as last, character, not as look"),
                      (["set", "r002", "--new-role", "anchor"], "an anchor needs one"),
                      (["set", "r002", "--at", "1"], "goes with an anchor reference"),
                      (["set", "r002", "--new-role", "hero"], "The new role is one of"),
                      (["set", "r001", "--role", "last", "--new-role", "character"], "already sends r001 as character"),
                      (["set", "r002", "--pos", "4"], "The position is 1 to 3"),
                      (["set", "r002", "--new-role", "anchor", "--at", "9"], "past the take's 6 s"),
                      (["set", "r002", "--at", "soon"], "is not a number of seconds"),
                      (["add", "r002", "--role", "look", "--new-role", "prop"], "A new role applies when a reference is changed"),
                      (["add", "r002", "--role", "anchor", "--at", ""], "needs its time in seconds"),
                      (["remove", "r001", "--role", "look"], "not as look")):
        code, _, err = run(capsys, "job", proj, "s01", "ref", "d1", *args)
        assert code == 1 and msg in err, (args, err)
    ok(capsys, "job", proj, "s01", "ref", "d1", "set", "r002", "--new-role", "anchor", "--at", "1")
    code, _, err = run(capsys, "job", proj, "s01", "ref", "d1", "set", "r002", "--at", "")
    assert code == 1 and "an anchor needs one" in err
    ok(capsys, "job", proj, "s01", "ref", "d1", "set", "r002", "--new-role", "look", "--at", "")
    assert ok(capsys, "job", proj, "s01", "ref", "d1", "remove", "r001", "--role", "last").strip() == \
        "take d1 ref r001 as last removed"
    assert refs() == [("r002", "look", None), ("r001", "character", None)]
    assert ok(capsys, "job", proj, "s01", "ref", "d1", "remove", "r001").strip() == "take d1 ref r001 removed"
    assert refs() == [("r002", "look", None)]


# --------------------------------------------------------------------------- review findings (2026-12-21)
def test_a_picked_take_counts_whatever_quality_it_was_made_at(capsys, proj):
    init(capsys, proj)
    met_ladder(capsys, proj, "direct")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", TAVERN_SHOTS, "--duration", "5", "--target", "h3")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt"))
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / "take_1.mp4"))
    assert next_line(capsys, proj).startswith("NEXT: s01 take: the director picks version 1 of j1")
    ok(capsys, "take", proj, "j1", "1", "approve")
    assert scene(proj)["jobs"][0]["takes"][0]["grade"] == "draft" and scene(proj)["status"] == "final"
    assert "(all scenes) finish" in ok(capsys, "next", proj)
    # a newer try at the same shots leaves the scene with the job whose take is picked
    ok(capsys, "job", proj, "s01", "add", "j2", "--shots", TAVERN_SHOTS, "--duration", "5", "--target", "h3",
       "--grade", "final")
    assert carriers(proj) == ["j1"] and scene(proj)["status"] == "final"
    # and is not history: it stands open beside it, and does not take the scene back
    data = fp.Ledger(str(proj)).load().data
    assert [jb["id"] for jb in fp.standing_jobs(data, data["scenes"][0])] == ["j1", "j2"]
    said = next(x for x in ok(capsys, "status", proj).splitlines() if "take j2" in x)
    assert "once a version of it is final)" in said and "(replaces " in said and "carried by another job" not in said
    assert "(all scenes) finish" in ok(capsys, "next", proj)


def test_job_target_switch_moves_a_default_route_only(capsys, proj):
    init(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "a", "--target", "h3", "--duration", "4")
    ok(capsys, "job", proj, "s01", "set", "a", "--h3-mode", "t2v")
    ok(capsys, "job", proj, "s01", "add", "b", "--route", "fal-kling", "--duration", "4")
    ok(capsys, "job", proj, "s01", "add", "c", "--target", "h3", "--duration", "4")
    out = ok(capsys, "job", proj, "s01", "set", "a", "--target", "seedance")
    assert out.strip() == "take a set: target seedance; route fal-seedance (was h3-local: the seedance default)"
    ok(capsys, "job", proj, "s01", "set", "b", "--target", "h3")
    ok(capsys, "job", proj, "s01", "set", "c", "--target", "seedance", "--route", "my-seedance-proxy")
    a, b, c = scene(proj)["jobs"]
    assert (a["route"], b["route"], c["route"]) == ("fal-seedance", "fal-kling", "my-seedance-proxy")
    pkg, problems = fp.load_targets().compile(fp.Ledger(str(proj)).load(), scene(proj), a)
    assert pkg["h3"] is None and not any("h3" in p.lower() for p in problems)  # the kept h3 block is ignored


def test_stale_package_compares_the_whole_compile(capsys, proj):
    init(capsys, proj)
    h3_job(capsys, proj)
    L = fp.Ledger(str(proj)).load()
    sc = L.data["scenes"][0]
    assert fp.package_drift(L, sc, sc["jobs"][0]) == []
    ok(capsys, "job", proj, "s01", "set", "d1", "--h3-final", "on", "--h3-size", "1280x704")
    L = fp.Ledger(str(proj)).load()
    sc = L.data["scenes"][0]
    drift = fp.package_drift(L, sc, sc["jobs"][0])
    assert {"h3.final", "h3.steps", "h3.width", "h3.height"} <= set(drift)  # none of these is a take fact
    stale = [x for x in affected(capsys, proj) if x["kind"] == "stale-package"]
    assert len(stale) == 1 and "h3.final" in stale[0]["text"] and stale[0]["item"] == "job:d1"
    ok(capsys, "package", proj, "d1", "--write")
    assert not [x for x in affected(capsys, proj) if x["kind"] == "stale-package"]
    sc = fp.Ledger(str(proj)).load().data["scenes"][0]
    assert fp.package_drift(fp.Ledger(str(proj)).load(), sc, {"id": "nojob"}) is None


CHAIN_PROMPT = "[header]\nA hall.\n[footer]\nOne take.\n[segment 1]\n@panel1 she turns.\n[segment 2]\n@panel2 he bows.\n"


def png(path: Path, w: int = 1344, h: int = 768, tag: bytes = b"") -> Path:
    import struct
    import zlib
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xffffffff)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"tEXt", b"c\x00" + tag)
                     + chunk(b"IEND", b""))
    return path


def test_a_chain_take_remembers_its_panels(capsys, proj):
    init(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "c1", "--target", "h3", "--duration", "15")
    p1, p2 = png(proj / "refs" / "p1.png", tag=b"one"), png(proj / "refs" / "p2.png", tag=b"two")
    ok(capsys, "ref", proj, "add", p1)
    ok(capsys, "ref", proj, "add", p2)
    ok(capsys, "job", proj, "s01", "set", "c1", "--h3-mode", "i2v", "--continuity", "chain")
    ok(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r001", "--seed", "7")
    ok(capsys, "job", proj, "s01", "segment", "c1", "add", "--panel", "r002", "--seed", "8")
    ok(capsys, "art", proj, "c1", "prompt", "add", touch(proj / "jobs" / "c1" / "prompt.txt", CHAIN_PROMPT))
    ok(capsys, "package", proj, "c1", "--write")
    ok(capsys, "take", proj, "c1", "add", touch(proj / "jobs" / "c1" / "take_1.mp4"))
    mw = scene(proj)["jobs"][0]["takes"][0]["made_with"]
    assert [(x["panel"], x["seed"]) for x in mw["segments"]] == [("r001", 7), ("r002", 8)]
    assert mw["segments"][0]["sha1"] == fp.file_sha1(p1) and mw["prompt"]["v"] == "v1"
    assert affected(capsys, proj) == []
    png(p1, tag=b"repainted")
    found = affected(capsys, proj)
    assert {"item": "take:c1/1", "kind": "stale-take", "cause": "ref r001",
            "text": "version 1 of c1 was made with r001 before it changed"} in found
    assert any(x["kind"] == "stale-package" and x["item"] == "job:c1" for x in found)
    changed = next(x for x in found if x["kind"] == "changed-file")
    assert changed["item"] == "library:r001" and changed["text"].endswith("used by take c1, version 1 of c1")


def test_a_scene_goes_with_its_lines_and_flags(capsys, proj):
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s02", "--name", "Two")
    ok(capsys, "cast", proj, "add", "Fury", "--colour", "green")
    ok(capsys, "line", proj, "s02", "add", "--who", "Fury", "--text", "Now.")
    ok(capsys, "flag", proj, "add", "--item", "line:s02/l01", "--text", "too long")
    ok(capsys, "flag", proj, "add", "--item", "scene:s01", "--text", "x")
    assert ok(capsys, "scene", proj, "remove", "s02").strip() == "scene s02 removed with 1 flag"
    assert [f["id"] for f in ledger(proj)["flags"]] == ["F002"]


def test_affected_dates_notes_runtime_and_target(capsys, proj):
    init(capsys, proj)  # target 36 s
    clip = met_ladder(capsys, proj)  # TAVERN: 20 s, full track, every rung before prompt there
    ok(capsys, "job", proj, "s01", "add", "hist", "--shots", "s01_sh010", "--duration", "4", "--grade", "final")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", TAVERN_SHOTS, "--duration", "4", "--clip", clip,
       "--grade", "final")  # carries hist's shot now: hist is history
    ok(capsys, "job", proj, "s01", "add", "dr", "--duration", "4")  # a draft: current work
    for jid in ("j1", "hist", "dr"):
        ok(capsys, "art", proj, jid, "prompt", "add", touch(proj / "jobs" / jid / "prompt.txt", jid))
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md"))
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script.md"))
    ok(capsys, "note", proj, "s01", "--text", "the bow lands here", "--t", "25")
    d = ledger(proj)
    sc = d["scenes"][0]
    d["films"][0]["artifacts"]["story"]["versions"][0]["date"] = "2026-01-01T00:00:00Z"
    d["films"][0]["artifacts"]["script"]["versions"][0]["date"] = "2026-02-01T00:00:00Z"
    sc["artifacts"]["beats"]["versions"][0]["date"] = "2026-01-15T00:00:00Z"  # before the script
    sc["plan"]["versions"][0]["date"] = "2026-01-10T00:00:00Z"  # before the beats
    for sl in (*d["films"][0]["artifacts"].values(), *sc["artifacts"].values(), sc["plan"]):
        for x in sl["versions"]:
            x.pop("sources", None)  # from before a version kept what it was made from: its date is all there is
    for jb in sc["jobs"]:
        jb["prompt"]["versions"][0]["date"] = "2026-01-05T00:00:00Z"  # before the plan
        jb["prompt"]["versions"][0].pop("brief")  # one from before a prompt said what it was written from
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    found = affected(capsys, proj)
    want = [{"item": "rung:s01/beats", "kind": "older-than", "cause": "script",
             "text": "s01's current beats were registered before the current script"},
            {"item": "rung:s01/plan", "kind": "older-than", "cause": "beats",
             "text": "s01's current plan was registered before its current beats"},
            {"item": "job:j1", "kind": "older-than", "cause": "plan",
             "text": "take j1's current prompt was registered before s01's current plan"},
            {"item": "job:dr", "kind": "older-than", "cause": "plan",
             "text": "take dr's current prompt was registered before s01's current plan"},
            {"item": "scene:s01", "kind": "length", "cause": "duration",
             "text": "s01's takes run 4 s; the plan runs 20 s"},
            {"item": "timeline:s01", "kind": "length", "cause": "note",
             "text": "a scene note at 25 s is past s01's 20 s: the bow lands here"},
            {"item": "project", "kind": "length", "cause": "target length",
             "text": "every scene is planned and they run 20 s; the film's target is 36 s"}]
    for x in want:
        assert x in found, x
    assert not any(x["item"] == "job:hist" and x["kind"] == "older-than" for x in found)  # history is not current
    ok(capsys, "scene", proj, "add", "s02", "--name", "Unplanned")
    assert not any(x["item"] == "project" for x in affected(capsys, proj))  # short only once every scene is planned
    ok(capsys, "bible", proj, "set", "story", "story.md")
    d = ledger(proj)
    d["films"][0]["target_length_s"] = 10
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    assert {"item": "project", "kind": "length", "cause": "target length",
            "text": "the scenes run 20 s; the film's target is 10 s"} in affected(capsys, proj)


@pytest.mark.parametrize("args,what", [
    (["review", "{p}", "project", "story", "v1", "keep"], "marking a version kept or not (project story v1)"),
    (["review", "{p}", "project", "story", "v1", "use"], "going back to a version (project story v1)"),
    (["take", "{p}", "j1", "1", "reject"], "recording a verdict (version 1 of take j1: reject)"),
    (["take", "{p}", "j1", "add", "{p}/t2.mp4", "--verdict", "approved"], "recording a verdict (a version registered"),
    (["adopt", "{p}", "s01", "beats", "{p}/b2.md", "--verdict", "approved"], "marking a version (beats adopted as approved)"),
    (["job", "{p}", "s01", "grade", "j1", "final"], "making take j1 final"),
    (["job", "{p}", "s01", "add", "j2", "--duration", "3", "--grade", "final"], "making take j2 final"),
    (["learn", "{p}", "set", "L001", "--state", "kept"], "marking learning L001 kept"),
    (["flag", "{p}", "set", "F001", "--state", "ignored"], "marking flag F001 ignored"),
    (["film", "{p}", "set", "f01", "--budget", "50"], "setting a film's budget"),
    (["film", "{p}", "set", "f01", "--review-arrivals", "on"], "turning a film's review on arrival on or off"),
    (["flag", "{p}", "set", "F001", "--state", "addressed"], "marking flag F001 addressed"),
])
def test_the_desk_panel_mark_refuses_the_directors_acts(capsys, proj, monkeypatch, args, what):
    init(capsys, proj)
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md"))
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "t1.mp4"))
    touch(proj / "t2.mp4")
    touch(proj / "b2.md")
    ok(capsys, "learn", proj, "add", "--text", "x")
    ok(capsys, "flag", proj, "add", "--item", "scene:s01", "--text", "x")
    argv = [x.replace("{p}", str(proj)) for x in args]
    raw = (proj / "production.json").read_bytes()
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    assert fp.main(argv) == 3
    err = capsys.readouterr().err
    assert err.startswith("error: that is the director's to do on the desk: " + what) and err.count("\n") == 1
    assert (proj / "production.json").read_bytes() == raw
    monkeypatch.delenv("FILM_DESK_PANEL")
    code = fp.main(argv)
    capsys.readouterr()
    assert code in (0, 1)  # without the mark the command runs (a gate may still refuse it, with exit 1)


def test_the_desk_panel_mark_allows_reads_edits_and_proposals(capsys, proj, monkeypatch):
    init(capsys, proj)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    ok(capsys, "status", proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    ok(capsys, "job", proj, "s01", "grade", "j1", "draft")
    ok(capsys, "learn", proj, "add", "--text", "x")
    ok(capsys, "flag", proj, "add", "--item", "scene:s01", "--text", "x")
    ok(capsys, "flag", proj, "set", "F001", "--state", "task")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "t1.mp4"))  # pending: no verdict


def test_the_desk_panel_mark_refuses_every_gate_write(capsys, proj, monkeypatch):
    init(capsys, proj)
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    for state in ("pass", "fail", "pending"):  # 2026-12-21: every gate write is the director's
        assert fp.main(["gate", str(proj), "finish", state, "--evidence", "x"]) == 3
        assert capsys.readouterr().err.strip() == ("error: that is the director's to do on the desk: recording gate "
                                                   f"finish as {state}")
    ok(capsys, "status", proj)  # reads stay
    assert ledger(proj)["gates"] == {}
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "gate", proj, "finish", "pass", "--evidence", "x")


def test_a_turn_goes_on_to_the_next_text_without_a_verdict(capsys, proj, monkeypatch):
    init(capsys, proj)
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md", "# s"))
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script.md", "# s"))
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    ok(capsys, "job", proj, "s01", "add", "j1", "--duration", "4")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt"))
    assert next_line(capsys, proj).startswith("NEXT: s01 stills:") and scene(proj)["track"] == "full"


def test_a_run_says_what_changed_and_stops_only_on_what_it_cannot_send(capsys, proj):
    init(capsys, proj)
    met_ladder(capsys, proj, "direct")
    rid = h3_job(capsys, proj)
    jd = proj / "jobs" / "d1"

    def sends():
        return json.loads(ok(capsys, "sends", proj, "d1", "--json"))

    before = snapshot(proj)
    f = sends()
    assert snapshot(proj) == before  # a read
    assert set(f) == {"job", "scene", "target", "route", "grade", "duration_s", "prompt", "since", "files",
                      "package_drift", "problems", "notices", "cannot_know"}
    assert (f["grade"], f["prompt"]["v"], f["prompt"]["kept"], f["prompt"]["matches_registered"]) == \
           ("draft", "v1", False, True)
    assert [(x["role"], x["ref"], x["changed"], x["changed_since"]) for x in f["files"]] == [("first", rid, False, False)]
    assert f["package_drift"] == [] and f["problems"] == [] and f["notices"] == []
    ok(capsys, "job", proj, "s01", "grade", "d1", "final")  # one step from draft to final: the package still holds
    assert fp.run_gate(jd) == (True, "ledger: take d1 is a final")
    # the prompt file edited behind the ledger's back: the take would name words it was not made with
    p = jd / "prompt_v1.txt"
    p.write_text("words two", encoding="utf-8")
    assert "jobs/d1/package.json differs" in fp.run_gate(jd)[1]  # a run by hand would send what the job was
    ok(capsys, "package", proj, "d1", "--write")
    okay, line = fp.run_gate(jd)
    assert okay and "the prompt's file was edited after it was saved as v1: the run sends the edited words" in line
    p.write_text("words one", encoding="utf-8")
    ok(capsys, "package", proj, "d1", "--write")
    # a reference file changed on disk is said; one that is gone cannot be sent
    first = proj / "refs" / "d1_first.png"
    first.write_text("other", encoding="utf-8")
    assert f"first {rid}: the file refs/d1_first.png changed since it was added to the library" in sends()["notices"]
    first.unlink()
    okay, line = fp.run_gate(jd)
    assert not okay and "d1_first.png" in line
    first.write_text("first", encoding="utf-8")
    assert fp.run_gate(jd)[0]
    # a reference added since: said, with nothing to approve again; the package is written again
    ok(capsys, "ref", proj, "add", touch(proj / "refs" / "d1_last.png", "last"))
    r2 = ledger(proj)["library"][-1]["id"]
    ok(capsys, "job", proj, "s01", "ref", "d1", "add", r2, "--role", "last")
    okay, line = fp.run_gate(jd)
    assert not okay and "jobs/d1/package.json differs from what the take compiles to now" in line
    ok(capsys, "package", proj, "d1", "--write")
    okay, line = fp.run_gate(jd)
    assert okay and f"{r2}" in line and "approve" not in line
    f = sends()
    assert [(x["ref"], x["changed_since"]) for x in f["files"]] == [(rid, False), (r2, True)] and f["problems"] == []
    ok(capsys, "job", proj, "s01", "ref", "d1", "remove", r2)
    ok(capsys, "package", proj, "d1", "--write")
    assert any("removed" in x for x in sends()["notices"]) and fp.run_gate(jd)[0]
    # a take made now is the new "since": nothing has changed after it
    ok(capsys, "take", proj, "d1", "add", touch(jd / "take_1.mp4", "t1"))
    f = sends()
    assert (f["notices"], f["since"]["what"]) == ([], "version 1")


def test_sends_reads_what_a_seedance_job_json_uploads(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    jd = proj / "jobs" / "j1"
    touch(jd / "refs" / "a.png", "a")
    touch(jd / "refs" / "v.mp3", "v")
    ok(capsys, "ref", proj, "add", jd / "refs" / "a.png")
    rid = ledger(proj)["library"][-1]["id"]
    (jd / "job.json").write_text(json.dumps({"inputs": {"reference_images": ["refs/a.png"],
                                                        "reference_audios": ["refs/v.mp3", "refs/gone.mp3"]}}))
    f = json.loads(ok(capsys, "sends", proj, "j1", "--json"))
    assert [(x["role"], x["ref"], x["path"], x["changed"]) for x in f["files"]] == [
        ("image", rid, "jobs/j1/refs/a.png", False), ("audio", None, "jobs/j1/refs/v.mp3", None),
        ("audio", None, "jobs/j1/refs/gone.mp3", True)]
    assert "job.json sends jobs/j1/refs/gone.mp3, which is missing on disk" in f["problems"]
    touch(jd / "refs" / "a.png", "b")
    f = json.loads(ok(capsys, "sends", proj, "j1", "--json"))
    assert f"image {rid}: the file jobs/j1/refs/a.png changed since it was added to the library" in f["notices"]


def test_project_set_edits_every_field_init_sets(capsys, proj, monkeypatch):
    init(capsys, proj)  # 16:9, 24 fps, 36 s, 180 bpm, 3/4
    assert ledger(proj)["format"]["bar_s"] == 1
    for opt, value, where, want in (("--title", "New Name", ("title",), "New Name"),
                                    ("--aspect", "9:16", ("format", "aspect"), "9:16"),
                                    ("--fps", "30", ("format", "fps"), 30),
                                    ("--length", "48.5", ("format", "target_length_s"), 48.5),
                                    ("--video", "h3", ("route", "video"), "h3"),
                                    ("--platform", "replicate", ("route", "platform"), "replicate"),
                                    ("--stills", "nano-banana-3", ("route", "stills"), "nano-banana-3"),
                                    ("--previs", "none", ("route", "previs"), "none")):
        ok(capsys, "project", proj, "set", opt, value)
        d = ledger(proj)
        got = d[where[0]] if len(where) == 1 else d[where[0]][where[1]]
        assert got == want, opt
    code, _, err = run(capsys, "project", proj, "set", "--stills", "krea2-raw")
    assert code == 1 and "not one of krea2" in err
    assert fp.film_facts(fp.Ledger(str(proj)).load(), "f01")["target_length_s"] == 36  # the film keeps its own
    out = json.loads(ok(capsys, "project", proj, "set", "--bpm", "120", "--json"))
    assert (out["before"]["format"]["bpm"], out["after"]["format"]["bpm"]) == (180, 120)
    assert (out["before"]["format"]["bar_s"], out["after"]["format"]["bar_s"]) == (1, 1.5)
    assert out["changed"] == ["bpm", "bar_s"] and out["by"] == "director"
    assert set(out["after"]) == {"title", "format", "route"}
    ok(capsys, "project", proj, "set", "--meter", "4/4")
    assert (ledger(proj)["format"]["meter"], ledger(proj)["format"]["bar_s"]) == ("4/4", 2)
    ok(capsys, "project", proj, "set", "--length", "")
    assert ledger(proj)["format"]["target_length_s"] is None
    assert ledger(proj)["log"][-1]["event"].startswith("project set by director: target_length_s 48.5 -> None")
    for args, msg in ((["--meter", "3"], "The metre '3' is not beats over a note value, such as 3/4."),
                      (["--aspect", "wide"], "The aspect 'wide' is not width:height, such as 16:9."),
                      (["--fps", "0"], "The frame rate must be a whole number above 0."),
                      (["--fps", "23.5"], "The frame rate must be a whole number above 0."),
                      (["--bpm", "-1"], "The tempo (bpm) must be a number above 0."),
                      (["--length", "x"], "The target length 'x' is not a number."),
                      (["--title", " "], "The project needs a title."),
                      (["--video", ""], "The video route needs a name."),
                      ([], "Nothing to change: name at least one field of the project.")):
        before = ledger(proj)
        code, _, err = run(capsys, "project", proj, "set", *args)
        assert code == 1 and err.splitlines()[0] == f"error: {msg}", (args, err)
        assert ledger(proj) == before
    code, _, err = run(capsys, "init", proj.parent / "other", "--title", "T", "--meter", "x")
    assert code == 1 and "The metre 'x' is not beats over a note value" in err  # init shares the check
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    out = json.loads(ok(capsys, "project", proj, "set", "--title", "Panel Name", "--json"))
    assert out["by"] == "claude" and ledger(proj)["log"][-1]["event"].startswith("project set by claude: title")


def test_missing_range_and_shots_are_plain_sentences(capsys, proj):
    init(capsys, proj)
    code, _, err = run(capsys, "shot", proj, "s01", "add", "s01_01")
    first = err.splitlines()[0]
    assert code == 1 and first == "error: Shot s01_01 needs a time range (where it starts and ends in seconds) to " \
                                  "be added." and "--" not in first
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--duration", "3", "--grade", "final")  # said beside its button instead
    assert "this take names no shots, so its video has no place in the cut" in fp.missing_before(
        fp.Ledger(str(proj)).load(), scene(proj), scene(proj)["jobs"][0])


def test_field_refusals_open_with_a_plain_sentence(capsys, proj):
    """Every refusal a desk form can reach: line one names what is missing or wrong, with no flag, command or
    placeholder; a command hint may follow on line two."""
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury")
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    ok(capsys, "job", proj, "s01", "add", "h1", "--shots", "s01_01", "--duration", "3", "--target", "h3")
    ok(capsys, "ref", proj, "add", touch(proj / "refs" / "a.png", "a"))
    ok(capsys, "job", proj, "s01", "ref", "j1", "add", "r001", "--role", "character")
    ok(capsys, "job", proj, "s01", "ref", "j1", "add", "r001", "--role", "look")
    ok(capsys, "line", proj, "s01", "add", "--who", "Fury", "--text", "hi")
    ok(capsys, "audio", proj, "s01", "add", touch(proj / "audio" / "v.wav"), "--kind", "voice", "--line", "l01")
    ok(capsys, "flag", proj, "add", "--item", "job:j1", "--text", "x")
    ok(capsys, "learn", proj, "add", "--text", "x")
    song = touch(proj / "audio" / "s.wav")
    refused = [
        ("scene", "add", "s02"), ("scene", "add", "s02", "--name", "x", "--track", "full"), ("scene", "set", "s01"),
        ("scene", "set", "s01", "--name", " "), ("scene", "track", "s01"),
        ("shot", "s01", "add", "s01_02"), ("shot", "s01", "set", "s01_01"), ("shot", "s01", "set", "s01_01", "--lens", "0"),
        ("shot", "s01", "add", "s01_03", "--range", "3", "1"),
        ("cast", "set", "Fury"), ("cast", "fill", "Fury"), ("location", "add", "hall"),
        ("ref", "add"), ("ref", "set", "r001"), ("ref", "add", touch(proj / "refs" / "b.png", "b"), "--cast", "Nobody"),
        ("ref", "remove", "r001"), ("ref", "list", "--tags", "x"),
        ("job", "s01", "add", "j2", "--shots", "s01_01"),
        ("job", "s01", "add", "j2", "--duration", "0"), ("job", "s01", "add", "j2", "--duration", "3", "--panel", "r001"),
        ("job", "s01", "set", "j1"), ("job", "s01", "set", "j1", "--h3-mode", "i2v"),
        ("job", "s01", "set", "j1", "--route", " "),
        ("job", "s01", "set", "j1", "--duration", "0"), ("job", "s01", "set", "j1", "--grade", "final"),
        ("job", "s01", "ref", "j1", "add", "r001", "--role", "hero"), ("job", "s01", "ref", "j1", "set", "r001"),
        ("job", "s01", "ref", "j1", "add", "r001", "--role", "anchor"), ("job", "s01", "ref", "j1", "remove", "r001", "--pos", "1"),
        ("job", "s01", "ref", "j1", "add", "r001", "--role", "prop", "--pos", "9"),
        ("job", "s01", "segment", "j1", "add", "--panel", "r001"), ("job", "s01", "swap", "j1"),
        ("line", "s01", "add", "--who", "Nobody", "--text", "x"), ("line", "s01", "add", "--who", "Fury"),
        ("line", "s01", "set", "l01"), ("line", "s01", "set", "l01", "--text", " "), ("line", "s01", "remove", "l01"),
        ("line", "s01", "remove"), ("line", "s01", "list", "--who", "Fury"),
        ("audio", "s01", "add", song), ("audio", "s01", "add", "--kind", "song"),
        ("audio", "s01", "add", song, "--kind", "song", "--mute", "on"),
        ("audio", "s01", "add", song, "--kind", "sfx", "--line", "l01"), ("audio", "s01", "set", "a01"),
        ("audio", "s01", "set"), ("audio", "s01", "set", "a01", "--kind", "song"),
        ("audio", "s01", "set", "a01", "--gain", "99"),
        ("flag", proj, "add", "--item", "job:j1"), ("flag", proj, "add", "--item", "scenes", "--text", "x"),
        ("flag", proj, "set"), ("learn", proj, "add"), ("learn", proj, "set"),
        ("project", proj, "set"), ("project", proj, "set", "--meter", "x"),
    ]
    for args in refused:
        if args[1] is not proj:
            args = (args[0], proj, *args[1:])
        code, _, err = run(capsys, *args)
        first = err.splitlines()[0] if err else ""
        assert code == 1 and first.startswith("error: "), (args, err)
        body = first[len("error: "):]
        assert "--" not in body and "fp " not in body and "<" not in body, (args, first)
        assert body[:1].isupper() or body[:1] in "'0123456789", (args, first)


# --------------------------------------------------------------------------- film_production/v5 (2026-12-21)
def to_v4(d: dict) -> dict:
    """A v5 ledger today's fp wrote, put back in the v4 shape: the only film's story and script slots at the project,
    its finish gate a world gate, no films, no locks, no scene film."""
    film = d.pop("films")[0]
    d.pop("films_seq", None)
    d.pop("locks", None)
    d.pop("locks_seq", None)
    d["artifacts"] = {**film["artifacts"], **d["artifacts"]}
    if cuts.finished(film):
        d["gates"]["finish"] = cuts.finished(film)
    for sc in d["scenes"]:
        sc.pop("film", None)
    d["schema"] = "film_production/v4"
    return d


def test_v4_ledger_migrates_to_v5_with_nothing_lost(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story_v001.md", "# Story"))
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script_v001.md", "# Script"))
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / "take_1.mp4", "t"), "--usd", "1.5")
    ok(capsys, "cost", proj, "add", "--usd", "0.25", "--what", "voice", "--job", "j1")
    ok(capsys, "gate", proj, "finish", "pass", "--evidence", "out/final.mp4")
    ok(capsys, "gate", proj, "method_proof", "pass")
    v5 = ledger(proj)
    d = to_v4(json.loads(json.dumps(v5)))
    (proj / "production.json").write_text(json.dumps(d, indent=2), encoding="utf-8")
    raw = (proj / "production.json").read_bytes()
    status = ok(capsys, "status", proj)  # a read migrates in memory and never writes
    assert 'film f01 "Test Waltz"' in status and "project: story v1 | script v1 |" in status
    assert "gates: method_proof passed, finish passed" in status
    assert "all 3 registered files present and unchanged" in ok(capsys, "verify", proj)
    assert (proj / "production.json").read_bytes() == raw
    ok(capsys, "note", proj, "s01", "--text", "v5")
    new = ledger(proj)
    assert new["schema"] == "film_production/v5"
    events = [e["event"] for e in new["log"][len(d["log"]):]]
    assert events[0] == ('migrate film_production/v4 -> film_production/v5: one film f01 "Test Waltz" holding 1 '
                         'scene(s), the story and script and the finish gate; locks')
    film = new["films"][0]
    assert (film["id"], film["title"], film["order"], film["target_length_s"]) == ("f01", "Test Waltz", 1, 36)
    assert film["artifacts"] == v5["films"][0]["artifacts"] and cuts.finished(film) == cuts.finished(v5["films"][0])
    assert new["artifacts"] == {"song": v5["artifacts"]["song"]} and new["gates"] == {"method_proof": v5["gates"]["method_proof"]}
    assert new["scenes"][0]["film"] == "f01" and new["locks"] == [] and new["films_seq"] == 1
    for k in ("costs", "library", "bible", "format", "route"):
        assert new[k] == v5[k], k
    assert new["scenes"][0]["jobs"] == v5["scenes"][0]["jobs"]
    assert fp.film_facts(fp.Ledger(str(proj)).load(), "f01")["spend"] == {
        "takes": 1.5, "costs": 0.25, "outside": 0, "total": 1.75, "unpriced": 0}


def test_a_films_budget_is_set_shown_and_cleared(capsys, proj):
    init(capsys, proj)
    assert "budget" not in ok(capsys, "film", proj, "list")
    assert "budget $50.00" in ok(capsys, "film", proj, "set", "f01", "--budget", "50")
    assert ledger(proj)["films"][0]["budget_usd"] == 50 and "| spend $0.00 of $50.00 budget |" in ok(capsys, "film", proj, "list")
    for wrong in ("0", "-3", "a lot", "nan", "1e9"):
        code, _, err = run(capsys, "film", proj, "set", "f01", "--budget", wrong)
        assert code == 1 and "budget" in err, wrong
    ok(capsys, "film", proj, "add", "--title", "Second", "--budget", "12.5")
    assert ledger(proj)["films"][1]["budget_usd"] == 12.5
    ok(capsys, "film", proj, "set", "f01", "--budget", "")
    assert ledger(proj)["films"][0]["budget_usd"] is None


def test_every_dollar_of_a_world_is_in_its_spend_once(capsys, proj):
    init(capsys, proj)
    ok(capsys, "film", proj, "add", "--title", "Second", "--budget", "2")
    ok(capsys, "scene", proj, "add", "s02", "--name", "Two", "--film", "f02")
    ok(capsys, "scene", proj, "add", "s03", "--name", "Three", "--film", "f02")
    for sid, jid, usd in (("s01", "j1", "1.5"), ("s02", "j2", "2.25"), ("s03", "j3", None)):
        ok(capsys, "job", proj, sid, "add", jid, "--duration", "3")
        ok(capsys, "take", proj, jid, "add", touch(proj / f"{jid}.mp4", jid), *(["--usd", usd] if usd else []))
    ok(capsys, "cost", proj, "add", "--usd", "0.5", "--what", "upscale", "--job", "j2")
    ok(capsys, "cost", proj, "add", "--usd", "4", "--what", "a plugin")
    ok(capsys, "cost", proj, "add", "--usd", "1", "--what", "an old try", "--job", "j_gone")
    L = fp.Ledger(str(proj)).load()
    L.data["scenes"][2]["film"] = None  # a scene in no film (a hand edit)
    s = fp.spend_facts(L)
    assert (s["total"], s["takes"], s["costs"], s["unpriced"]) == (9.25, 3.75, 5.5, 1)
    assert [(f["id"], f["budget_usd"], f["spend"]["total"]) for f in s["films"]] == [("f01", None, 1.5), ("f02", 2, 2.75)]
    assert [(j["id"], j["takes"], j["usd"], len(j["costs"])) for j in s["films"][1]["jobs"]] == [("j2", 1, 2.25, 1)]
    assert [(j["id"], j["unpriced"]) for j in s["loose"]] == [("j3", 1)]
    assert [c["what"] for c in s["other"]] == ["a plugin", "an old try"]
    assert s["total"] == (sum(f["spend"]["total"] for f in s["films"]) + sum(c["usd"] for c in s["other"])
                          + sum(j["usd"] + sum(c["usd"] for c in j["costs"]) for j in s["loose"]))
    b = fp.film_budget(L, "j2", 0.1)
    assert (b["film"], b["usd"], b["spent"], b["after"], b["over"]) == ("f02", 2, 2.75, 2.85, 0.85)
    assert fp.film_budget(L, "j3", 1) is None and fp.film_budget(L, "j1", None)["after"] == 1.5


@pytest.mark.parametrize("spent, limit, over", [(0.1 + 0.2, 0.3, None), (1.1 + 2.2, 3.3, None), (3.31, 3.3, 0.01),
                                                (3.304, 3.3, None), (3, None, None), (2, 3, None)])
def test_over_a_budget_is_told_to_the_cent(spent, limit, over):
    assert fp.over_by(spent, limit) == over


def test_a_film_on_its_budget_to_the_cent_is_not_over_it(capsys, proj):
    init(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "j1", "--duration", "3")
    for n, usd in enumerate(("0.1", "0.2")):  # 0.1 + 0.2 is a hair past 0.3 as floats
        ok(capsys, "take", proj, "j1", "add", touch(proj / f"t{n}.mp4", str(n)), "--usd", usd)
    ok(capsys, "film", proj, "set", "f01", "--budget", "0.3")
    L = fp.Ledger(str(proj)).load()
    assert (fp.film_facts(L, "f01")["spend"]["total"], fp.film_facts(L, "f01")["over"]) == (0.3, None)
    assert fp.spend_facts(L)["films"][0]["over"] is None and fp.film_budget(L, "j1", 0)["over"] is None
    assert fp.film_budget(L, "j1", 0.01)["over"] == 0.01


def test_takes_paid_for_outside_the_ledger_are_spend_once_each(capsys, proj):
    init(capsys, proj)
    ok(capsys, "film", proj, "set", "f01", "--budget", "4")
    ok(capsys, "job", proj, "s01", "add", "j1", "--duration", "3")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs/j1/take_1.mp4", "1"), "--usd", "1", "--request-id", "req-1")

    def sent(n, rid, job="j1", **rec):
        touch(proj / f"jobs/{job}/take_{n}.json", json.dumps({"prediction_id": rid, **rec}))

    def log(job, take, usd):
        takes = fp.sibling("takes")
        assert takes.main(["log", str(proj), "add", "--job", job, "--take", str(take), "--label", "test", "--seconds", "5",
                           "--usd", str(usd), *(["--changed", "none"] if take > 1 else [])]) == 0

    sent(1, "req-1", price_estimate_usd=1)     # fetched: the ledger has it
    sent(2, "req-2", price_estimate_usd=2.5)   # sent, not fetched
    sent(3, "req-3", price_estimate_usd=-1)    # sent, no price that can be one
    sent(4, "req-4", price_estimate_usd=0.25)
    touch(proj / "jobs/j1/take_4.mp4", "4")    # its video is here, not registered
    sent(5, "req-5", price_estimate_usd=9)     # another world's request
    touch(proj / "takes/runs" / fp.OPENED, json.dumps({"req-5": "elsewhere"}))
    log("j1", 1, 1)                            # in the ledger too
    log("j1", 2, 2.5)                          # the sent one again
    log("j1", 6, 0.5)
    log("t_look", 1, 0.75)                     # a test of no job the ledger knows
    capsys.readouterr()
    L = fp.Ledger(str(proj)).load()
    s = fp.spend_facts(L)
    assert sorted((r["job"], r["take"], r["state"], r["usd"]) for r in s["films"][0]["outside"]) == [
        ("j1", 2, "sent", 2.5), ("j1", 3, "sent", None), ("j1", 4, "here", 0.25), ("j1", 6, "log", 0.5)]
    assert [(r["job"], r["film"], r["usd"]) for r in s["outside"]] == [("t_look", None, 0.75)]
    assert (s["total"], s["takes"], s["outside_usd"], s["unpriced"]) == (5, 1, 4, 1)
    assert (s["films"][0]["spend"]["total"], s["films"][0]["over"], s["films"][0]["jobs"][0]["logged_usd"]) == (4.25, 0.25, 0.5)
    assert "spend $5.00 to date = versions $1.00 + other costs $0.00 + versions not in the ledger $4.00" in ok(capsys, "status", proj)
    touch(proj / "takes/log.jsonl", "not json\n")  # a log that does not read breaks no page
    assert fp.world_spend(fp.Ledger(str(proj)).load())["total"] == 3.75


def test_films_hold_their_own_story_scenes_and_finish(capsys, proj):
    init(capsys, proj)
    out = ok(capsys, "film", proj, "add", "--title", "Second", "--length", "20", "--about", "the sequel")
    assert out.strip() == "film f02 added (order 2): Second"
    code, _, err = run(capsys, "scene", proj, "add", "s02", "--name", "Two")
    assert code == 1 and "holds 2 films; say which one (f01 Test Waltz, f02 Second)" in err
    ok(capsys, "scene", proj, "add", "s02", "--name", "Two", "--film", "f02")
    code, _, err = run(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md", "# s"))
    assert code == 1 and "holds 2 films" in err
    out = ok(capsys, "art", proj, "film:f02", "story", "add", proj / "story.md")
    assert "film:f02 story v1 registered, now in use" in out
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script.md", "# s"), "--film", "f01")
    d = ledger(proj)
    assert d["films"][1]["artifacts"]["story"]["versions"][0]["path"] == "story.md"
    assert d["films"][0]["artifacts"]["script"]["versions"][0]["path"] == "script.md"
    assert [sc["film"] for sc in d["scenes"]] == ["f01", "f02"]
    assert ok(capsys, "next", proj, "--film", "f02").startswith(
        "NEXT: step 2/6 script | film:f02 script: write the script")
    code, _, err = run(capsys, "gate", proj, "finish", "pass")
    assert code == 1 and "say which one" in err
    ok(capsys, "gate", proj, "finish", "pass", "--film", "f02", "--evidence", "cut.mp4")
    code, _, err = run(capsys, "gate", proj, "method_proof", "pass", "--film", "f02")
    assert code == 1 and "Only the finish gate belongs to a film" in err
    d = ledger(proj)
    assert cuts.finished(d["films"][1])["state"] == "passed" and "finish" not in d["gates"]
    status = ok(capsys, "status", proj)
    assert 'film f01 "Test Waltz"  [step 3/6 storyboard | 1 scene(s)' in status  # a script and no idea: past its idea
    assert 'film f02 "Second"  [step 6/6 cut | 1 scene(s), 0 s planned of 20 s | story v1 |' in status
    assert status.index("film f01") < status.index("s01 One dance") < status.index("film f02") < status.index("s02 Two")
    assert "gates: finish f02 passed" in status
    assert "s01 One dance" not in ok(capsys, "status", proj, "--film", "f02")
    ok(capsys, "scene", proj, "set", "s01", "--film", "f02")
    assert fp.film_facts(fp.Ledger(str(proj)).load(), "f02")["scenes"] == ["s01", "s02"]
    assert fp.film_facts(fp.Ledger(str(proj)).load(), "f01")["step"] == "step 3/6 storyboard"  # its script is there: no scene is what is missing
    ok(capsys, "film", proj, "set", "f01", "--title", "First", "--order", "3", "--length", "")
    facts_ = json.loads(ok(capsys, "film", proj, "list", "--json"))
    assert [f["id"] for f in facts_] == ["f02", "f01"] and facts_[1]["title"] == "First"
    ok(capsys, "film", proj, "add", "--title", "Third")
    ok(capsys, "film", proj, "remove", "f03")
    assert ok(capsys, "film", proj, "add", "--title", "Fourth").strip().startswith("film f04 added")  # never reused


def same_step(capsys, proj, *fids) -> list[str]:
    """Each film's step, once its film line in fp status and its fp next name the same one, and the world's next line
    names one of theirs."""
    steps = []
    for fid in fids:
        line = next(x for x in ok(capsys, "status", proj, "--film", fid).splitlines() if x.startswith(f"film {fid} "))
        nxt = ok(capsys, "next", proj, "--film", fid).splitlines()[0]
        shown = line.split("  [", 1)[1].split(" | ", 1)[0]
        assert nxt.startswith(f"NEXT: {shown} | ") or (nxt.startswith("NEXT: done:") and shown == "step 6/6 cut"), (line, nxt)
        assert line in ok(capsys, "status", proj)
        steps.append(shown)
    world = ok(capsys, "next", proj).splitlines()[0]
    assert world.startswith(("NEXT: done:", *(f"NEXT: {x} | " for x in steps))), world
    return steps


def test_the_film_line_and_the_next_line_name_the_same_step(capsys, proj):
    ok(capsys, "init", proj, "--title", "Test Waltz", "--bpm", "180", "--length", "36")
    assert same_step(capsys, proj, "f01") == ["step 1/6 idea"]  # nothing yet
    ok(capsys, "scene", proj, "add", "s01", "--name", "One dance")
    assert same_step(capsys, proj, "f01") == ["step 1/6 idea"]  # a scene, still no idea
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md", "# s"))
    assert same_step(capsys, proj, "f01") == ["step 2/6 script"]  # the idea exists: done
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "script.md", "# s"))
    assert same_step(capsys, proj, "f01") == ["step 3/6 storyboard"]
    ok(capsys, "shot", proj, "s01", "add", "sh010", "--range", "0", "5")
    ok(capsys, "job", proj, "s01", "add", "d1", "--route", "fal-seedance", "--shots", "sh010", "--duration", "5",
       "--grade", "draft")
    ok(capsys, "take", proj, "d1", "add", touch(proj / "d1.mp4"), "--usd", "1")
    assert same_step(capsys, proj, "f01") == ["step 5/6 shoot"]  # a draft take waits, the storyboard unfinished
    ok(capsys, "take", proj, "d1", "1", "reject")
    assert same_step(capsys, proj, "f01") == ["step 5/6 shoot"]  # its run goes again: a storyboard made by hand is one
    ok(capsys, "scene", proj, "add", "s02", "--name", "Two")
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md"))
    ok(capsys, "plan", proj, "s01", "add", TAVERN)
    ok(capsys, "scene", proj, "track", "s01", "direct")
    assert same_step(capsys, proj, "f01") == ["step 5/6 shoot"]  # its run has a take: its pictures are behind it
    ok(capsys, "job", proj, "s01", "add", "d2", "--route", "fal-seedance", "--shots", "sh010", "--duration", "5", "--grade", "draft")
    assert same_step(capsys, proj, "f01") == ["step 5/6 shoot"]  # s01 comes first; s02 is still at the storyboard
    ok(capsys, "film", proj, "add", "--title", "Second")
    assert same_step(capsys, proj, "f01", "f02") == ["step 5/6 shoot", "step 1/6 idea"]
    ok(capsys, "art", proj, "project", "song", "add", touch(proj / "song.md"))
    assert same_step(capsys, proj, "f01", "f02") == ["step 5/6 shoot", "step 1/6 idea"]  # the world's song sets no film's step


def test_asset_state_and_the_locked_rule(capsys, proj, monkeypatch):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury", "--sheet", touch(proj / "refs" / "fury.png"))
    out = ok(capsys, "cast", proj, "state", "Fury", "tested", "--evidence", "j1/2", "--note", "holds in the wide")
    assert out.strip() == "cast Fury state tested (was draft): j1/2"
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert fp.main(["cast", str(proj), "state", "Fury", "locked"]) == 3
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "cast", proj, "state", "Fury", "locked")
    entry = ledger(proj)["bible"]["cast"]["Fury"]
    assert entry["state"] == "locked" and [x["state"] for x in entry["state_log"]] == ["tested", "locked"]
    assert entry["state_log"][0]["by"] == "director" and entry["state_log"][0]["note"] == "holds in the wide"
    code, _, err = run(capsys, "cast", proj, "set", "Fury", "--sheet", touch(proj / "refs" / "fury2.png"))
    assert code == 1 and "Fury is locked. Unlock it first." in err
    code, _, err = run(capsys, "cast", proj, "remove", "Fury")
    assert code == 1 and "Fury is locked" in err
    ok(capsys, "cast", proj, "set", "Fury", "--about", "the fighter")  # other fields stay editable
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert fp.main(["cast", str(proj), "state", "Fury", "draft"]) == 3  # leaving locked is the director's too
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "cast", proj, "state", "Fury", "draft")
    ok(capsys, "location", proj, "add", "Tavern", "--plate", touch(proj / "refs" / "tavern.png"))
    ok(capsys, "location", proj, "state", "Tavern", "locked")
    code, _, err = run(capsys, "location", proj, "set", "Tavern", "--plate", proj / "refs" / "fury2.png")
    assert code == 1 and "Tavern is locked" in err
    assert "Tavern [locked]" in ok(capsys, "location", proj, "list")
    ok(capsys, "ref", proj, "state", "r001", "locked")  # the entry the sheet got when it was set
    code, _, err = run(capsys, "ref", proj, "remove", "r001")
    assert code == 1 and "Library r001 is locked" in err


def test_locks_are_text_assets_with_history(capsys, proj, monkeypatch):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury")
    ok(capsys, "location", proj, "add", "Tavern", "--plate", touch(proj / "refs" / "tavern.png"))
    for args, said in ((["--kind", "light", "--text", "x"], "belongs to a place"),
                       (["--kind", "voice", "--owner", "Tavern", "--text", "x"], "belongs to a cast member"),
                       (["--kind", "lens", "--owner", "Fury", "--text", "x"], "it has no owner"),
                       (["--kind", "other", "--owner", "Nobody", "--text", "x"], "no cast member, place or prop"),
                       (["--kind", "behaviour", "--owner", "Fury"], "exact words")):
        code, _, err = run(capsys, "lock", proj, "add", *args)
        assert code == 1 and said in err, (args, err)
    ok(capsys, "lock", proj, "add", "--kind", "behaviour", "--owner", "Fury", "--title", "calm",
       "--text", "Fury stands  still,\nhands low.")
    ok(capsys, "lock", proj, "add", "--kind", "lens", "--file", touch(proj / "lens.txt", "35mm, low contrast\n"))
    ok(capsys, "lock", proj, "add", "--kind", "light", "--owner", "Tavern", "--text", "warm lamps")
    d = ledger(proj)
    k1 = d["locks"][0]
    assert (k1["id"], k1["kind"], k1["owner"], k1["text"], k1["state"], k1["by"]) == \
        ("K001", "behaviour", "Fury", "Fury stands  still,\nhands low.", "draft", "director")
    assert d["locks"][1]["text"] == "35mm, low contrast" and d["locks"][1]["owner"] is None
    ok(capsys, "lock", proj, "set", "K001", "--text", "Fury stands still, hands low.")
    k1 = ledger(proj)["locks"][0]
    assert k1["history"][0]["text"] == "Fury stands  still,\nhands low." and k1["text"] == "Fury stands still, hands low."
    code, _, err = run(capsys, "cast", proj, "remove", "Fury")
    assert code == 1 and "lock K001" in err
    ok(capsys, "lock", proj, "state", "K001", "locked")
    for args in (["set", "K001", "--title", "x"], ["remove", "K001"]):
        code, _, err = run(capsys, "lock", proj, *args)
        assert code == 1 and "Lock K001 is locked. Unlock it first." in err
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert fp.main(["lock", str(proj), "state", "K001", "tested", "--evidence", "x"]) == 3
    monkeypatch.delenv("FILM_DESK_PANEL")
    assert [k["id"] for k in json.loads(ok(capsys, "lock", proj, "list", "--owner", "Fury", "--json"))] == ["K001"]
    # locks_for_job: the job's shots' cast and place, plus the lens; present when the prompt holds the words
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4", "--cast", "Fury", "--location", "Tavern")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt",
                                                          "Wide. Fury stands still,\n  hands low. warm lamps"))
    L = fp.Ledger(str(proj)).load()
    jb = L.data["scenes"][0]["jobs"][0]
    got = {x["id"]: (x["present"], x["state"]) for x in fp.locks_for_job(L, jb)}
    assert got == {"K001": (True, "locked"), "K002": (False, "draft"), "K003": (True, "draft")}
    assert fp.lock_notices(L, jb) == []
    ok(capsys, "lock", proj, "state", "K002", "locked")
    L = fp.Ledger(str(proj)).load()
    assert fp.lock_notices(L, L.data["scenes"][0]["jobs"][0]) == [
        "Lock K002 (lens) is locked and its words are not in take j1's prompt v1."]


def test_wanted_library_entries(capsys, proj):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury")
    out = ok(capsys, "ref", proj, "want", "--kind", "image", "--about", "Fury, front", "--cast", "Fury",
             "--route", "nano-banana-3", "--prompt", "A woman in green.\nWhite background.", "--scene", "s01")
    assert out.startswith("library r001 wanted: r001 image (wanted) [draft]")
    e = ledger(proj)["library"][0]
    assert fp.shelf.to_make(e) and "path" not in e and e["prompt"] == "A woman in green.\nWhite background."
    code, _, err = run(capsys, "ref", proj, "want", "--kind", "image", "--about", "x", "--route", "gemini")
    assert code == 1 and "not one of: krea2, nano-banana-3" in err
    assert "all 0 registered files" in ok(capsys, "verify", proj)  # a wanted entry has no file to check
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4", "--cast", "Fury")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    code, _, err = run(capsys, "job", proj, "s01", "ref", "j1", "add", "r001", "--role", "character")
    assert code == 1 and "wanted: it has no file yet" in err
    code, _, err = run(capsys, "ref", proj, "fill", "r001", touch(proj / "fury.wav"))
    assert code == 1 and "wants a image file" in err
    out = ok(capsys, "ref", proj, "fill", "r001", touch(proj / "refs" / "fury.png"), "--surface", "Gemini app",
             "--uses", "3")
    assert "library r001 filled" in out
    e = ledger(proj)["library"][0]
    assert e["path"] == "refs/fury.png" and e["sha1"] and (e["surface"], e["uses"]) == ("Gemini app", 3)
    code, _, err = run(capsys, "ref", proj, "fill", "r001", proj / "refs" / "fury.png")
    assert code == 1 and "already has its file" in err
    ok(capsys, "ref", proj, "set", "r001", "--uses", "", "--route", "krea2")
    e = ledger(proj)["library"][0]
    assert e["uses"] is None and e["route"] == "krea2"
    ok(capsys, "job", proj, "s01", "ref", "j1", "add", "r001", "--role", "character")


def test_readiness_lists_each_shots_needs(capsys, proj):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury", "--sheet", touch(proj / "refs" / "fury.png"), "--voice-id", "v1")
    ok(capsys, "location", proj, "add", "Tavern", "--plate", touch(proj / "refs" / "tavern.png"))
    ok(capsys, "location", proj, "state", "Tavern", "locked")
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4", "--cast", "Fury", "--location", "Tavern")
    ok(capsys, "line", proj, "s01", "add", "--who", "Fury", "--text", "Hold.", "--at", "2")
    ok(capsys, "line", proj, "s01", "add", "--who", "Fury", "--text", "Later.")
    ok(capsys, "ref", proj, "want", "--kind", "image", "--about", "Fury's back", "--cast", "Fury")
    r = fp.readiness(fp.Ledger(str(proj)).load())
    sc = r["films"][0]["scenes"][0]
    sh = sc["shots"][0]
    keys = [x["key"] for x in sh["needs"]]
    assert keys == ["cast:Fury", "place:Tavern", "voice:Fury", "line:s01/l01", "wanted:r003", "prompt:s01_01",
                    "cast:Fury:behaviour", "cast:Fury:voice", "place:Tavern:light", "look:lens",
                    "guide:s01/previs", "guide:s01/blockout", "stills:s01"]  # what it can do without: last
    need = {x["key"]: x for x in sh["needs"]}
    assert [k for k, x in need.items() if x["optional"]] == keys[-7:]
    assert need["look:lens"]["exists"] is False and need["look:lens"]["note"] == "none yet"
    # what it can do without is never missing
    assert sc["counts"]["missing"] == 4 and sc["counts"]["cautions"] == 1
    assert need["cast:Fury"]["exists"] and need["cast:Fury"]["state"] == "draft" and need["cast:Fury"]["own_job"] == "cast sheet"
    assert need["place:Tavern"]["state"] == "locked" and need["wanted:r003"]["own_job"] == "picture"
    assert not need["line:s01/l01"]["exists"] and need["voice:Fury"]["exists"]
    assert sh["earliest"]["key"] == "line:s01/l01"
    assert sh["run"] == {"ready": False, "unmet": ["no take films this shot yet"], "notices": []}
    assert sh["cautions"] == [{"key": "cast:Fury", "label": "Fury's picture", "state": "draft"}]
    assert [x["key"] for x in sc["needs"]] == ["voice:Fury", "line:s01/l02"]  # a line with no time: the scene's
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt", "p"))
    out = ok(capsys, "ready", proj, "--job", "j1")
    assert "s01_01 [take j1] can run | earliest missing: " in out
    assert "      notice  the scene One dance has no beats list, plan" in out
    assert "      none    the fixed words for the lens (optional)" in out and "MISSING the fixed words for the lens" not in out
    assert out.index("have    the prompt") < out.index("none    Fury's fixed words for behaviour (optional)")
    r = json.loads(ok(capsys, "ready", proj, "--scene", "s01", "--json"))
    assert r["films"][0]["counts"]["ready"] == 1
    # a lock that exists keeps its state; locked and absent from the prompt is a notice, never a missing need
    ok(capsys, "lock", proj, "add", "--kind", "lens", "--text", "35mm, soft")
    ok(capsys, "lock", proj, "state", "K001", "locked")
    out = ok(capsys, "ready", proj, "--job", "j1")
    assert "      have    the fixed words for the lens [locked]: lock K001" in out
    assert "      notice: Lock K001 (lens) is locked and its words are not in take j1's prompt v1." in out
    sh = fp.readiness(fp.Ledger(str(proj)).load(), job="j1")["films"][0]["scenes"][0]["shots"][0]
    lens = next(x for x in sh["needs"] if x["key"] == "look:lens")
    assert lens["exists"] and lens["optional"] and sh["needs"].index(lens) < len(sh["needs"]) - 3


def test_readiness_absent_locks_are_never_the_earliest(capsys, proj):
    init(capsys, proj)
    ok(capsys, "scene", proj, "track", "s01", "direct")  # no guide, no stills
    ok(capsys, "cast", proj, "add", "Fury", "--sheet", touch(proj / "refs" / "fury.png"))
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4", "--cast", "Fury")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs" / "j1" / "prompt.txt", "p"))
    r = fp.readiness(fp.Ledger(str(proj)).load())
    sh = r["films"][0]["scenes"][0]["shots"][0]
    assert sh["earliest"] is None and r["films"][0]["counts"]["missing"] == 0
    assert [x["key"] for x in sh["needs"] if x["optional"]] == ["cast:Fury:behaviour", "look:lens"]
    # a speaking character with no voice is a real missing need (the voice, not the voice lock)
    ok(capsys, "line", proj, "s01", "add", "--who", "Fury", "--text", "Hold.", "--at", "1")
    sh = fp.readiness(fp.Ledger(str(proj)).load())["films"][0]["scenes"][0]["shots"][0]
    need = {x["key"]: x for x in sh["needs"]}
    assert not need["voice:Fury"]["exists"] and not need["voice:Fury"]["optional"]
    assert need["cast:Fury:voice"]["optional"] and sh["earliest"]["key"] == "voice:Fury"


def test_symptoms_send_a_rejected_take_back(capsys, proj, monkeypatch):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury")
    ok(capsys, "lock", proj, "add", "--kind", "behaviour", "--owner", "Fury", "--text", "calm")
    out = ok(capsys, "symptoms")
    assert out.splitlines()[0].startswith("identity  assets") and len(out.splitlines()) == 12
    assert list(json.loads(ok(capsys, "symptoms", "--json"))) == list(fp.SYMPTOMS)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4", "--cast", "Fury")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    take = touch(proj / "jobs" / "j1" / "take.mp4", "t1")
    ok(capsys, "take", proj, "j1", "add", take, "--verdict", "rejected", "--symptom", "identity")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / "take2.mp4", "t2"))
    code, _, err = run(capsys, "take", proj, "j1", "2", "approve", "--symptom", "identity")
    assert code == 1 and "Symptoms go with a rejection" in err
    code, _, err = run(capsys, "take", proj, "j1", "2", "reject", "--symptom", "blurry")
    assert code == 1 and "is not one of: identity, place" in err
    out = ok(capsys, "take", proj, "j1", "2", "reject", "--symptom", "identity", "--symptom", "camera")
    notice = ("Same failure twice on j1 (Face or costume drifts from the sheet): change one thing before another version, "
              "or step up one rung.")
    assert "symptoms identity, camera" in out and f"notice: {notice}" in out
    assert ledger(proj)["scenes"][0]["jobs"][0]["takes"][1]["symptoms"] == ["identity", "camera"]
    assert f"  notice: {notice}" in ok(capsys, "status", proj)
    assert ok(capsys, "next", proj).splitlines()[1] == f"notice: {notice}"
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert fp.main(["take", str(proj), "j1", "2", "reject", "--symptom", "identity"]) == 3
    monkeypatch.delenv("FILM_DESK_PANEL")
    d = ledger(proj)
    jb = d["scenes"][0]["jobs"][0]
    route = fp.take_route(d, jb, jb["takes"][1])
    assert [(x["key"], x["step"]) for x in route] == [("identity", "assets"), ("camera", "assets")]
    assert route[0]["points_at"] == ["cast:Fury", "K001"] and route[0]["where"] == "the sheet of Fury; behaviour lock K001"
    assert route[1]["points_at"] == ["rung:s01/blockout"] and route[1]["where"] == "s01's blockout (no version yet): its camera"
    # staging, camera and missing point at the blockout's current version; on the direct track (no blockout), the prompt
    ok(capsys, "art", proj, "s01", "blockout", "add", touch(proj / "blockout" / "guide_v001.mp4", "g"))
    take = {"symptoms": ["staging", "missing", "pacing", "artefact"]}
    d = ledger(proj)
    route = fp.take_route(d, d["scenes"][0]["jobs"][0], take)
    assert [x["where"] for x in route] == [
        "s01's blockout v1: position, scale and facing", "s01's blockout v1: every event the audience must see",
        "s01's plan or beats, then the pre-vis",
        "take j1's prompt: a new version with the same inputs, once; then name it in the prompt's exclusions"]
    assert [x["step"] for x in route] == ["assets", "assets", "storyboard", "shoot"]
    ok(capsys, "scene", proj, "track", "s01", "direct")
    d = ledger(proj)
    route = fp.take_route(d, d["scenes"][0]["jobs"][0], {"symptoms": ["staging", "camera", "missing"]})
    assert [(x["points_at"], x["where"]) for x in route] == [
        (["job:j1"], "take j1's prompt: the measured positions"), (["job:j1"], "take j1's prompt: the camera line"),
        (["job:j1"], "take j1's prompt: the beat line")]
    assert fp.SYMPTOMS["acting"]["label"].endswith("a figure that slides or floats")


# --------------------------------------------------------------------------- review fixes (2026-12-21)
def test_symptoms_belong_to_the_takes_current_rejection(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / "t1.mp4", "t1"))

    def take():
        d = ledger(proj)
        jb = d["scenes"][0]["jobs"][0]
        return jb["takes"][0], fp.take_route(d, jb, jb["takes"][0])

    ok(capsys, "take", proj, "j1", "1", "reject", "--symptom", "identity", "--symptom", "camera")
    assert take()[0]["symptoms"] == ["identity", "camera"] and len(take()[1]) == 2
    ok(capsys, "take", proj, "j1", "1", "approve")
    t, route = take()
    assert "symptoms" not in t and route == []
    ok(capsys, "take", proj, "j1", "1", "reject", "--symptom", "camera")
    assert take()[0]["symptoms"] == ["camera"]  # a new rejection replaces them
    ok(capsys, "take", proj, "j1", "1", "reject")
    t, route = take()
    assert "symptoms" not in t and route == []


def test_the_same_failure_notice_counts_since_the_last_approved_take(capsys, proj):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4")

    def add(n, *verdict):
        ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs" / "j1" / f"t{n}.mp4", f"t{n}"), "--verdict", *verdict)

    def notices():
        return fp.same_failure_notices_job(ledger(proj)["scenes"][0]["jobs"][0])

    add(1, "rejected", "--symptom", "identity")
    assert notices() == []
    add(2, "rejected", "--symptom", "identity", "--symptom", "camera")
    assert len(notices()) == 1 and "Same failure twice on j1" in notices()[0]
    add(3, "approved")
    assert notices() == [] and "notice:" not in ok(capsys, "next", proj)
    add(4, "rejected", "--symptom", "identity")
    assert notices() == []
    add(5, "rejected", "--symptom", "identity")
    assert len(notices()) == 1
    add(6, "approved")  # a later approval supersedes take 3 and clears the count again
    assert notices() == []


def test_readiness_is_the_gates_own_judgement(capsys, proj):
    init(capsys, proj)
    ok(capsys, "scene", proj, "track", "s01", "direct")
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "4", "--grade", "final")
    jd = proj / "jobs" / "j1"

    def final():
        return fp.readiness(fp.Ledger(str(proj)).load())["films"][0]["scenes"][0]["shots"][0]["run"]

    f = final()  # no prompt is the one thing that stops it; the steps before it are notices
    assert (f["ready"], f["unmet"]) == (False, ["take j1 has no prompt yet"]) and not fp.run_gate(jd)[0]
    assert f["notices"] == ["the scene One dance has no beats list, plan or reference pictures yet: a video is generated without them too"]
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(jd / "prompt.txt", "p"))
    f = final()
    assert (f["ready"], f["unmet"], len(f["notices"])) == (True, [], 1)
    okay, line = fp.run_gate(jd)
    assert okay and line == "ledger: take j1 is a final; notices: " + " | ".join(f["notices"])


def test_cast_and_place_lines_show_the_state_as_a_word(capsys, proj):
    init(capsys, proj)
    ok(capsys, "cast", proj, "add", "Fury", "--colour", "green")
    assert ok(capsys, "cast", proj, "state", "Fury", "tested").strip() == "cast Fury state tested (was draft)"  # evidence is optional
    out = ok(capsys, "cast", proj, "set", "Fury", "--about", "the fighter")
    assert out.strip() == "cast Fury [tested]: colour green, about the fighter"
    ok(capsys, "location", proj, "add", "Tavern", "--plate", touch(proj / "refs" / "tavern.png"))
    ok(capsys, "location", proj, "state", "Tavern", "tested", "--evidence", "j1/2")
    out = ok(capsys, "location", proj, "set", "Tavern", "--about", "warm")
    assert out.strip() == "location Tavern [tested]: plate refs/tavern.png, about warm"
    for text in (out, ok(capsys, "cast", proj, "list"), ok(capsys, "location", proj, "list")):
        assert "state_log" not in text and "{" not in text and "[{" not in text


def test_an_unknown_film_is_refused_before_the_scene_or_job(capsys, proj):
    init(capsys, proj)
    ok(capsys, "film", proj, "add", "--title", "Second")
    ok(capsys, "scene", proj, "add", "s02", "--name", "Two", "--film", "f02")
    ok(capsys, "shot", proj, "s02", "add", "s02_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s02", "add", "j1", "--shots", "s02_01", "--duration", "3")
    for args in (["--scene", "s02"], ["--job", "j1"]):
        code, _, err = run(capsys, "ready", proj, *args, "--film", "f09")
        assert code == 1 and err.splitlines()[0] == ("error: There is no film f09 in this world (films: f01 Test "
                                                     "Waltz, f02 Second).")
    code, _, err = run(capsys, "ready", proj, "--scene", "s02", "--film", "f01")
    assert code == 1 and "Scene s02 is not in film f01." in err
    assert "s02_01 [take j1]" in ok(capsys, "ready", proj, "--scene", "s02", "--film", "f02")


def test_status_json_with_a_film_holds_that_film_only(capsys, proj):
    init(capsys, proj)
    ok(capsys, "film", proj, "add", "--title", "Second")
    ok(capsys, "scene", proj, "add", "s02", "--name", "Two", "--film", "f02")
    d = json.loads(ok(capsys, "status", proj, "--json", "--film", "f02"))
    assert [f["id"] for f in d["films"]] == ["f02"] and [sc["id"] for sc in d["scenes"]] == ["s02"]
    assert d["bible"] == ledger(proj)["bible"]  # the world's parts stay whole, as in the text
    whole = json.loads(ok(capsys, "status", proj, "--json"))
    assert [f["id"] for f in whole["films"]] == ["f01", "f02"] and len(whole["scenes"]) == 2
    code, _, err = run(capsys, "status", proj, "--json", "--film", "f09")
    assert code == 1 and "There is no film f09" in err


def test_review_note_and_adopt_default_to_the_only_film_and_refuse_with_several(capsys, proj):
    init(capsys, proj)
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story.md", "# s"))
    ok(capsys, "review", proj, "project", "story", "v1", "keep")  # one film: the default
    ok(capsys, "note", proj, "project", "story", "v1", "--text", "good")
    ok(capsys, "adopt", proj, "project", "story", touch(proj / "story2.md", "# s2"))
    story = ledger(proj)["films"][0]["artifacts"]["story"]["versions"]
    assert [x["verdict"] for x in story] == ["approved", "pending"] and story[0]["notes"][-1]["text"] == "good"
    ok(capsys, "film", proj, "add", "--title", "Second")
    for args in (["review", proj, "project", "story", "v1", "use"],
                 ["note", proj, "project", "story", "v1", "--text", "x"],
                 ["adopt", proj, "project", "story", touch(proj / "story3.md", "# s3")]):
        code, _, err = run(capsys, *args)
        assert code == 1 and "holds 2 films; say which one (f01 Test Waltz, f02 Second)" in err, args
        code, _, err = run(capsys, *args, "--film", "f09")
        assert code == 1 and "There is no film f09" in err, args
    ok(capsys, "adopt", proj, "project", "story", proj / "story3.md", "--film", "f02")
    ok(capsys, "review", proj, "project", "story", "v1", "keep", "--film", "f02")
    ok(capsys, "note", proj, "project", "story", "v1", "--text", "second's", "--film", "f02")
    films = ledger(proj)["films"]
    assert [x["verdict"] for x in films[0]["artifacts"]["story"]["versions"]] == ["approved", "pending"]
    f2 = films[1]["artifacts"]["story"]["versions"]
    assert [x["verdict"] for x in f2] == ["approved"] and f2[0]["notes"][-1]["text"] == "second's"


def test_a_turn_may_not_make_a_final_job_a_draft(capsys, proj, monkeypatch):
    init(capsys, proj)
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "3")
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_01", "--duration", "3")
    ok(capsys, "job", proj, "s01", "grade", "j1", "final")
    raw = (proj / "production.json").read_bytes()
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert fp.main(["job", str(proj), "s01", "grade", "j1", "draft"]) == 3
    assert capsys.readouterr().err == "error: that is the director's to do on the desk: making final take j1 a draft\n"
    code, _, err = run(capsys, "job", proj, "s01", "add", "j1", "--grade", "draft")  # an upsert cannot demote either
    assert code == 1 and "its grade is changed on its own" in err
    assert (proj / "production.json").read_bytes() == raw
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "job", proj, "s01", "grade", "j1", "draft")  # the director may
    assert scene(proj)["jobs"][0]["grade"] == "draft"


def test_a_changed_target_length_or_h3_setting_is_said(capsys, proj):
    init(capsys, proj)
    met_ladder(capsys, proj, "direct")
    h3_job(capsys, proj)
    jd = proj / "jobs" / "d1"
    ok(capsys, "job", proj, "s01", "grade", "d1", "final")

    def said(what):
        ok(capsys, "package", proj, "d1", "--write")
        notices = json.loads(ok(capsys, "sends", proj, "d1", "--json"))["notices"]
        assert f"the {what} changed since prompt v1 was written" in notices, notices
        okay, line = fp.run_gate(jd)
        assert okay and what in line, line

    ok(capsys, "job", proj, "s01", "add", "d1", "--route", "h3-local")  # no change of target or length: nothing
    assert fp.run_gate(jd) == (True, "ledger: take d1 is a final")
    ok(capsys, "job", proj, "s01", "set", "d1", "--duration", "4")
    assert "package.json differs" in fp.run_gate(jd)[1] and not fp.run_gate(jd)[0]  # until it is written again
    said("length")
    ok(capsys, "job", proj, "s01", "set", "d1", "--h3-size", "1280x704")
    said("length and H3 settings")
    ok(capsys, "job", proj, "s01", "set", "d1", "--target", "seedance")
    assert not any("changed since prompt" in x for x in json.loads(ok(capsys, "sends", proj, "d1", "--json"))["notices"])  # it has none yet
    ok(capsys, "review", proj, "d1", "prompt", "v1", "use")  # the other model's, put in use by hand
    notices = json.loads(ok(capsys, "sends", proj, "d1", "--json"))["notices"]
    assert "prompt v1 was written for MiniMax H3 (local ComfyUI)" in notices, notices
    ok(capsys, "job", proj, "s01", "set", "d1", "--target", "h3")  # back again: nothing of it is left to say
    assert not any("target" in x or "written for" in x for x in json.loads(ok(capsys, "sends", proj, "d1", "--json"))["notices"])


def test_a_ledger_with_a_broken_film_is_corrupt(capsys, proj):
    init(capsys, proj)
    good = ledger(proj)
    for mutate, said in ((lambda d: d["films"][0].pop("title"), "film f01 has no title"),
                         (lambda d: d["films"][0]["artifacts"].pop("script"),
                          "film f01: 'artifacts' needs its story and script slots"),
                         (lambda d: d["scenes"][0].update(film="f09"),
                          "scene s01 names film f09, which is not one of the films")):
        d = json.loads(json.dumps(good))
        mutate(d)
        (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
        code, _, err = run(capsys, "status", proj)
        assert code == 2 and "ledger corrupt" in err and said in err and "Traceback" not in err


def test_a_wanted_library_entry_stays_draft_until_it_is_filled(capsys, proj):
    init(capsys, proj)
    ok(capsys, "ref", proj, "want", "--kind", "image", "--about", "Fury, front")
    for state in ("tested", "locked"):
        code, _, err = run(capsys, "ref", proj, "state", "r001", state, "--evidence", "x")
        assert code == 1 and err.splitlines() == ["error: r001 has no file yet. Fill it first.",
                                                  f"fp ref {proj} fill r001 FILE"]
    assert fp.state_of(ledger(proj)["library"][0]) == "draft"
    ok(capsys, "ref", proj, "fill", "r001", touch(proj / "refs" / "fury.png"))
    ok(capsys, "ref", proj, "state", "r001", "tested", "--evidence", "j1/1")


def test_a_place_and_a_cast_member_in_words_alone_want_their_picture(capsys, proj):
    init(capsys, proj)
    for bare in (["add", "Tavern"], ["add", "Tavern", "--about", " "]):
        code, _, err = run(capsys, "location", proj, *bare)
        assert code == 1 and err.splitlines() == [
            "error: The place Tavern needs words that describe it, or its plate picture.",
            f"fp location {proj} add Tavern --about T | --plate P"]
    assert ledger(proj)["bible"]["locations"] == {}
    out = ok(capsys, "location", proj, "add", "Tavern", "--about", "a low room, one hearth")
    assert out.strip() == "location Tavern [draft]: about a low room, one hearth"
    ok(capsys, "cast", proj, "add", "Fury", "--about", "a half-elf ranger")
    ok(capsys, "shot", proj, "s01", "add", "s01_01", "--range", "0", "4", "--cast", "Fury", "--location", "Tavern")

    def needs():
        sc = fp.readiness(fp.Ledger(str(proj)).load())["films"][0]["scenes"][0]
        return {x["key"]: (x["exists"], x["note"]) for x in sc["shots"][0]["needs"]}, sc["counts"]["missing"]

    need, missing = needs()
    assert need["place:Tavern"] == (False, "no plate") and need["cast:Fury"] == (False, "no sheet")
    assert "MISSING Tavern's picture" in ok(capsys, "ready", proj)
    for state in ("tested", "locked"):  # there is no picture to test or to hold
        code, _, err = run(capsys, "location", proj, "state", "Tavern", state, "--evidence", "x")
        assert code == 1 and err.splitlines() == [f"error: The place Tavern cannot be {state} without its plate picture.",
                                                  f"fp location {proj} set Tavern --plate P"]
    code, _, err = run(capsys, "location", proj, "set", "Tavern", "--about", "")
    assert code == 1 and "needs words that describe it" in err
    assert ledger(proj)["bible"]["locations"]["Tavern"] == {"about": "a low room, one hearth", "made_by": {"about": "hand"}}
    ok(capsys, "location", proj, "set", "Tavern", "--plate", touch(proj / "refs" / "tavern.png"))
    ok(capsys, "cast", proj, "set", "Fury", "--sheet", touch(proj / "refs" / "fury.png"))
    need, now_missing = needs()
    assert need["place:Tavern"] == (True, "refs/tavern.png") and now_missing == missing - 2
    ok(capsys, "location", proj, "state", "Tavern", "tested", "--evidence", "j1/1")
    code, _, err = run(capsys, "location", proj, "set", "Tavern", "--plate", "")
    assert code == 1 and "cannot be tested without its plate picture" in err


def test_a_sheet_or_plate_whose_file_is_gone_is_wanted_again(capsys, proj):
    init(capsys, proj)
    hall, new = touch(proj / "refs" / "hall.png"), touch(proj / "refs" / "new.png", "n")
    ok(capsys, "location", proj, "add", "Hall", "--plate", hall)
    ok(capsys, "location", proj, "add", "Yard", "--plate", touch(proj / "refs" / "yard.png", "y"))
    ok(capsys, "location", proj, "state", "Yard", "locked")
    hall.unlink()
    (proj / "refs" / "yard.png").unlink()
    for state in ("tested", "locked"):
        code, _, err = run(capsys, "location", proj, "state", "Hall", state, "--evidence", "x")
        assert code == 1 and err.startswith(f"error: The place Hall cannot be {state}: its plate file refs/hall.png is not there.")
    # a ledger that already holds a locked place whose file is lost still opens, changes and reverts
    ok(capsys, "location", proj, "set", "Yard", "--about", "wet stones")
    ok(capsys, "revert", proj, fp.history(ledger(proj))[0]["n"])
    ok(capsys, "revert", proj, next(s["n"] for s in fp.history(ledger(proj)) if "Yard state locked" in s["events"][0]))
    assert fp.state_of(ledger(proj)["bible"]["locations"]["Yard"]) == "draft"
    # fill gives the missing picture, and only that
    ok(capsys, "location", proj, "fill", "Hall", new)
    assert picture_of(ledger(proj), "Hall", "locations") == "refs/new.png" and ledger(proj)["library"][-1]["sha1"] == fp.file_sha1(new)
    ok(capsys, "location", proj, "state", "Hall", "tested", "--evidence", "x")


def test_filling_never_replaces_a_picture_nor_makes_an_entry(capsys, proj):
    init(capsys, proj)
    a, b, wav = (touch(proj / "refs" / n, n) for n in ("a.png", "b.png", "c.wav"))
    ok(capsys, "cast", proj, "add", "Fury", "--about", "a ranger")
    ok(capsys, "cast", proj, "add", "Zed", "--about", "a smith")
    ok(capsys, "cast", proj, "state", "Zed", "locked")
    for args, said in ((["cast", "Nobody", a], "There is no cast member Nobody in this world."),
                       (["location", "Hall", a], "There is no place Hall in this world."),
                       (["cast", "Zed", a], "Zed is locked. Unlock it first."),
                       (["cast", "Fury", wav], "The sheet of Fury is a picture; c.wav is audio."),
                       (["cast", "Fury", "refs/none.png"], "file not found"), (["cast", "Fury"], "Name the picture file")):
        code, _, err = run(capsys, args[0], proj, "fill", *args[1:])
        assert code == 1 and said in err, (args, err)
    assert ok(capsys, "cast", proj, "fill", "Fury", a).strip() == "cast Fury [draft]: about a ranger, sheet refs/a.png; library r001 added"
    code, _, err = run(capsys, "cast", proj, "fill", "Fury", b)
    assert code == 1 and "The sheet of Fury is there already: refs/a.png." in err
    assert picture_of(ledger(proj), "Fury") == "refs/a.png" and "Hall" not in ledger(proj)["bible"]["locations"]


# --------------------------------------------------------------------------- background on the world and on a film
def test_world_background_is_set_cleared_and_read_from_a_file(capsys, proj):
    init(capsys, proj)
    old = ledger(proj)
    assert "background" not in old and "background" not in old["films"][0]  # a ledger without the key reads as ""
    assert "The world has no background." in ok(capsys, "background", proj)
    assert "background:" not in ok(capsys, "status", proj)
    words = "The city remembers.\n\nThe war ended badly: / nobody says so."
    out = ok(capsys, "project", proj, "set", "--background", words)
    assert out.strip() == f"project set: background ({len(words)} characters)"
    assert ledger(proj)["background"] == words
    assert ledger(proj)["log"][-1]["event"] == f"project set by director: background ({len(words)} characters)"
    assert words in ok(capsys, "background", proj)
    said = json.loads(ok(capsys, "project", proj, "set", "--background", "New.", "--json"))
    assert said["changed"] == ["background"] and said["background_characters"] == {"before": len(words), "after": 4}
    assert words not in json.dumps(said) and "background" not in said["after"]  # counted, never echoed
    touch(proj / "back.md", "From a file.\n\nTwo paragraphs.")
    ok(capsys, "project", proj, "set", "--background-file", proj / "back.md")
    assert ledger(proj)["background"] == "From a file.\n\nTwo paragraphs."
    ok(capsys, "project", proj, "set", "--background", "")
    assert ledger(proj)["background"] == ""


def test_film_background_add_set_read_status_and_facts(capsys, proj):
    init(capsys, proj)
    ok(capsys, "film", proj, "add", "--title", "Second", "--background", "Her brother.\nHis debt.")
    assert ledger(proj)["films"][1]["background"] == "Her brother.\nHis debt."
    L = fp.Ledger(str(proj)).load()
    assert fp.film_facts(L, "f02")["background_characters"] == 22 and fp.film_facts(L, "f01")["background_characters"] == 0
    assert "background" not in fp.film_facts(L, "f02")  # the text is read with `fp background`
    out = ok(capsys, "background", proj)
    assert 'film f02 "Second": 22 characters -> fp background' in out and "Her brother." not in out
    out = ok(capsys, "background", proj, "--film", "f02")
    assert "World background" not in out and 'Background of film f02 "Second"' in out and "His debt." in out
    said = json.loads(ok(capsys, "background", proj, "--film", "f02", "--json"))
    assert said == {"film": "f02", "title": "Second", "background": "Her brother.\nHis debt."}
    said = json.loads(ok(capsys, "background", proj, "--json"))
    assert said == {"world": "", "films": [{"id": "f02", "title": "Second", "characters": 22}]}
    assert "Film f01 has no background." in ok(capsys, "background", proj, "--film", "f01")
    assert "background: f02 22 characters -> fp background" in ok(capsys, "status", proj)
    ok(capsys, "project", proj, "set", "--background", "World.")
    assert "background: world 6 characters, f02 22 characters -> fp background" in ok(capsys, "status", proj)
    ok(capsys, "film", proj, "set", "f02", "--background", "Short.")
    assert ledger(proj)["log"][-1]["event"] == "film f02 set: background (6 characters)"
    touch(proj / "f.md", "Filed.")
    ok(capsys, "film", proj, "set", "f02", "--background-file", proj / "f.md")
    assert ledger(proj)["films"][1]["background"] == "Filed."
    code, _, err = run(capsys, "film", proj, "remove", "f02", "--background", "x")
    assert code == 1 and "takes no field" in err
    code, _, err = run(capsys, "film", proj, "set", "f02")
    assert code == 1 and "--background, --background-file" in err
    ok(capsys, "film", proj, "set", "f02", "--background", "")
    assert ledger(proj)["films"][1]["background"] == ""


def test_background_refusals_write_nothing_and_dated_notes_stay_apart(capsys, proj):
    init(capsys, proj)
    before = ledger(proj)
    for args, said in ((("project", proj, "set", "--background", "x" * (fp.BACKGROUND_MAX + 1)), "too long"),
                       (("film", proj, "set", "f01", "--background", "bell\x07"), "control character"),
                       (("project", proj, "set", "--background", "a", "--background-file", "b"), "not both")):
        code, _, err = run(capsys, *args)
        assert code == 1 and said in err, (args[:3], err)
    assert ledger(proj) == before
    ok(capsys, "film", proj, "set", "f01", "--background", "Mine.")
    ok(capsys, "note", proj, "film:f01", "--text", "a dated one")
    ok(capsys, "note", proj, "project", "--text", "another")
    led = ledger(proj)
    assert led["films"][0]["background"] == "Mine." and led["films"][0]["notes"][0]["text"] == "a dated one"
    assert "background" not in led and led["notes"][0]["text"] == "another"  # `fp note` keeps its own dated list


# --------------------------------------------------------------------------- edit in place and removal of text versions
def texts(capsys, proj, n=1):
    init(capsys, proj)
    for i in range(1, n + 1):
        ok(capsys, "art", proj, "project", "story", "add", touch(proj / f"story/story_v{i:03d}.md", f"text {i}\n"))


def story(proj) -> dict:
    return ledger(proj)["films"][0]["artifacts"]["story"]


def test_amend_rewrites_the_current_version_in_place(capsys, proj, monkeypatch):
    texts(capsys, proj, 2)
    new = touch(proj / "new.md", "better words\n")
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", new)
    assert code == 1 and "only the current version" in err
    ok(capsys, "review", proj, "project", "story", "v2", "keep")
    old_bytes = (proj / "story/story_v002.md").read_bytes()
    out = ok(capsys, "art", proj, "project", "story", "amend", "v2", new, "--note", "tightened")
    entry = story(proj)["versions"][1]
    target = proj / "story/story_v002.md"
    assert target.read_bytes() == new.read_bytes() and entry["verdict"] == "approved" and "amended" in out
    assert entry["sha1"] == fp.file_sha1(target) and entry["bytes"] == target.stat().st_size
    assert entry["edited"] and entry["edited_by"] == "director"
    assert entry["notes"][-1]["text"] == "tightened" and entry["notes"][-1]["by"] == "director"
    events = [e["event"] for e in ledger(proj)["log"]]
    old = hashlib.sha1(old_bytes).hexdigest()
    assert events[-1] == (f"project story v2 amended by director (sha1 {old[:8]} -> {entry['sha1'][:8]}, "
                          f"{len(old_bytes)} -> {target.stat().st_size} bytes): story/story_v002.md")
    assert not [p for p in (proj / "story").iterdir() if p.name.startswith(".")]
    assert "all 2 registered files present and unchanged" in ok(capsys, "verify", proj)
    raw = (proj / "production.json").read_bytes()
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v2", new)
    assert code == 1 and "nothing changed" in err and (proj / "production.json").read_bytes() == raw


def test_a_version_rejected_under_the_old_rule_hands_over_and_is_said(capsys, proj):
    texts(capsys, proj, 3)

    def reject(*vs):  # as an older ledger holds it
        d = ledger(proj)
        for x in d["films"][0]["artifacts"]["story"]["versions"]:
            x["verdict"] = "rejected" if x["v"] in vs else x["verdict"]
        (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")

    def used():
        cur, said = fp.chosen(fp.Ledger(str(proj)).load().data["films"][0]["artifacts"]["story"])
        return cur["v"], said

    assert used() == ("v3", "")
    reject("v2", "v3")
    assert used() == ("v1", "v2, v3 are newer and were rejected earlier, so v1 is the one in use")
    ok(capsys, "review", proj, "project", "story", "v2", "use")  # the director goes back to one: it stays
    assert used() == ("v2", "v3 is newer and was rejected earlier, so v2 is the one in use")
    reject("v1", "v2")
    d = ledger(proj)
    d["films"][0]["artifacts"]["story"]["current"] = "v3"
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    assert used() == ("v3", "v3 is the one in use, though it was rejected earlier: no other version is left")
    assert "notice: the idea: v3 is the one in use" in ok(capsys, "next", proj)
    assert fp.version_words(story(proj)["versions"][2]) == "v3"
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/story_v004.md", "four\n"))
    assert used() == ("v4", "")  # a new version is in use as always


def test_a_plan_keeps_the_track_the_director_chose_and_says_so(capsys, proj):
    init(capsys, proj)
    ok(capsys, "scene", proj, "set", "s01", "--track", "direct")
    plan = touch(proj / "plan.md", "# Plan\n\nTrack: quick\n")
    out = ok(capsys, "plan", proj, "s01", "add", plan)
    assert scene(proj)["track"] == "direct"
    assert "notice: plan v1 of s01 names the track quick; the scene stays on direct, the track you chose" in out
    d = ledger(proj)
    d["scenes"][0]["track_by"] = "plan"  # a track that came from a plan follows the next one
    (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
    ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan2.md", "# Plan 2\n\nTrack: quick\n"))
    assert scene(proj)["track"] == "quick"


def test_a_run_says_which_prompt_it_sends_and_leaves_a_guide_clip_out_on_any_track(capsys, proj):
    init(capsys, proj)
    clip = met_ladder(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance", "--duration", "4",
       "--clip", clip, "--grade", "final")
    jd = proj / "jobs/j1"
    for n in (1, 2):
        ok(capsys, "art", proj, "j1", "prompt", "add", touch(jd / f"prompt_v{n}.txt", f"words {n}"))
    touch(jd / "job.json", json.dumps({"inputs": {"prompt_file": "prompt_v1.txt", "reference_videos": []}}))
    for tr in ("full", "direct"):
        ok(capsys, "scene", proj, "set", "s01", "--track", tr)
        okay, line = fp.run_gate(jd)
        assert okay and "leave out the guide clip: the run does not send it" in line, tr
    f = json.loads(ok(capsys, "sends", proj, "j1", "--json"))
    assert (f["prompt"]["v"], f["prompt"]["path"]) == ("v1", "jobs/j1/prompt_v1.txt")
    assert "the take's inputs name prompt v1: the run sends that, not v2, the one in use" in f["notices"]
    assert len(f["notices"]) == len(set(f["notices"]))
    out = ok(capsys, "sends", proj, "j1")
    assert out.count("the run does not send it") == 1
    touch(jd / "prompt_v1.txt", " \n")
    assert fp.run_gate(jd) == (False, "ledger: take j1 cannot run: prompt v1 of take j1 is empty")


def test_a_ledger_with_odd_entries_still_reads(capsys, proj):
    init(capsys, proj)
    clip = met_ladder(capsys, proj)
    ok(capsys, "job", proj, "s01", "add", "j1", "--shots", "s01_sh010", "--route", "fal-seedance", "--duration", "4",
       "--clip", clip)
    ok(capsys, "art", proj, "j1", "prompt", "add", touch(proj / "jobs/j1/prompt.txt", "words"))
    ok(capsys, "take", proj, "j1", "add", touch(proj / "jobs/j1/take_1.mp4"))
    good = json.dumps(ledger(proj))

    def edits():
        yield lambda sc: sc["shots"][0].setdefault("artifacts", {}).update(board={"current": None, "versions": None})
        yield lambda sc: sc["jobs"][0]["takes"][0].pop("n")
        for odd in (None, "", [], {}, 0, True, "v9", [None], [{}]):
            yield lambda sc, o=odd: sc["artifacts"].update(beats=o)
            yield lambda sc, o=odd: sc["artifacts"]["beats"].update(versions=o)
            yield lambda sc, o=odd: sc["shots"][0].update(artifacts=o)
            yield lambda sc, o=odd: sc["jobs"][0]["prompt"]["versions"][0].update(v=o)

    for i, edit in enumerate(edits()):
        d = json.loads(good)
        edit(d["scenes"][0])
        (proj / "production.json").write_text(json.dumps(d), encoding="utf-8")
        L = fp.Ledger(str(proj)).load()
        fp.send_facts(L, L.data["scenes"][0], L.data["scenes"][0]["jobs"][0])
        assert isinstance(fp.run_gate(proj / "jobs/j1")[0], bool), i


def test_amend_and_remove_refuse_when_the_versions_are_not_what_was_shown(capsys, proj):
    texts(capsys, proj, 3)
    new = touch(proj / "new.md", "better words\n")
    base = story(proj)["versions"][2]["sha1"]
    raw = (proj / "production.json").read_bytes()
    for args, why in ((["amend", "v3", new, "--base", "0" * 40], "This version changed since you opened it; reopen it."),
                      (["remove", "older", "--expect", "v1"], "The versions changed since this was shown; look again."),
                      (["remove", "all", "--expect", "v1,v2"], "The versions changed since this was shown; look again."),
                      (["remove", "v1", "--expect", "v2"], "The versions changed since this was shown; look again."),
                      (["amend", "v3", new, "--expect", "v3"], "only when versions are removed"),
                      (["remove", "v1", "--base", base], "only when it is edited in place")):
        code, _, err = run(capsys, "art", proj, "project", "story", *args)
        assert code == 1 and why in err, args
    assert (proj / "production.json").read_bytes() == raw and len(list((proj / "story").iterdir())) == 3
    ok(capsys, "art", proj, "project", "story", "amend", "v3", new, "--base", base)
    ok(capsys, "art", proj, "project", "story", "remove", "older", "--expect", "v2,v1")
    assert [x["v"] for x in story(proj)["versions"]] == ["v3"]


def in_bible(capsys, proj):
    ok(capsys, "bible", proj, "set", "canon", proj / "story/story_v001.md")


def in_a_cast_sheet(capsys, proj):
    ok(capsys, "cast", proj, "add", "Mara", "--sheet", proj / "story/story_v001.md")


def in_a_registered_folder(capsys, proj):
    ok(capsys, "adopt", proj, "s01", "refs", proj / "story")


def in_gate_evidence(capsys, proj):
    ok(capsys, "gate", proj, "method_proof", "pass", "--evidence", "story/story_v001.md")


@pytest.mark.parametrize("use", [in_bible, in_a_cast_sheet, in_a_registered_folder, in_gate_evidence])
def test_a_file_the_ledger_still_names_is_neither_rewritten_nor_deleted(capsys, proj, use):
    texts(capsys, proj)
    use(capsys, proj)
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", touch(proj / "new.md", "n\n"))
    assert code == 1 and "names story/story_v001.md" in err
    out = ok(capsys, "art", proj, "project", "story", "remove", "all")
    assert out.splitlines() == ["project story v1 removed", "kept v1 (still used elsewhere): story/story_v001.md"]
    assert (proj / "story/story_v001.md").read_text(encoding="utf-8") == "text 1\n" and story(proj)["versions"] == []


def test_words_that_spell_a_folder_are_no_use_of_it(capsys, proj):
    """A flag on the item `story` and a film titled Story do not name the folder story/."""
    texts(capsys, proj, 2)
    ok(capsys, "flag", proj, "add", "--item", "story", "--text", "story", "--cause", "story")
    ok(capsys, "film", proj, "set", "f01", "--title", "Story", "--about", "story")
    ok(capsys, "art", proj, "project", "story", "amend", "v2", touch(proj / "new.md", "n\n"))
    assert "kept" not in ok(capsys, "art", proj, "project", "story", "remove", "v1")
    assert not (proj / "story/story_v001.md").exists()


def test_amend_puts_the_old_words_back_when_the_ledger_cannot_be_saved(capsys, proj, monkeypatch):
    texts(capsys, proj)
    target, raw = proj / "story/story_v001.md", (proj / "production.json").read_bytes()
    old, seen = target.read_bytes(), []

    real = os.replace

    def broken(a, b):
        if Path(b) != proj / "production.json":
            return real(a, b)
        seen.append(target.read_bytes())
        raise OSError("disk full")

    new = touch(proj / "new.md", "new words\n")
    with monkeypatch.context() as m:
        m.setattr(fp.os, "replace", broken)
        with pytest.raises(OSError, match="disk full"):
            fp.main(["art", str(proj), "project", "story", "amend", "v1", str(new)])
    assert seen == [new.read_bytes()] and target.read_bytes() == old
    assert (proj / "production.json").read_bytes() == raw and [p.name for p in (proj / "story").iterdir()] == [target.name]


def test_a_file_that_could_not_be_deleted_or_lies_outside_is_said(capsys, proj, tmp_path, monkeypatch):
    init(capsys, proj)
    outside = touch(tmp_path / "outside.md", "o\n")
    for f in (outside, touch(proj / "story/a.md", "a\n"), touch(proj / "story/b.md", "b\n")):
        ok(capsys, "art", proj, "project", "story", "add", f)

    def held(self, missing_ok=False):
        raise OSError("held open")

    with monkeypatch.context() as m:
        m.setattr(fp.Path, "unlink", held)
        why = fp._delete_file(fp.Ledger(str(proj)), (proj / "story/a.md").resolve(), (set(), set()))
    assert why == "it could not be deleted"
    out = ok(capsys, "art", proj, "project", "story", "remove", "older")
    assert f"kept v1 (outside the project): {outside.resolve().as_posix()}" in out.splitlines()
    assert outside.is_file() and not (proj / "story/a.md").exists()


def test_a_removed_number_is_not_adopted_again(capsys, proj):
    texts(capsys, proj, 3)
    f = touch(proj / "story/again.md", "again\n")
    ok(capsys, "art", proj, "project", "story", "remove", "v2")  # not the highest: v3 stays
    code, _, err = run(capsys, "adopt", proj, "project", "story", f, "--v", "2")
    assert code == 1 and "v2 is not given again" in err and "The next version is v4" in err
    code, _, err = run(capsys, "adopt", proj, "project", "story", f, "--v", "3")
    assert code == 1 and "already registered" in err
    ok(capsys, "art", proj, "project", "story", "remove", "all")
    code, _, err = run(capsys, "adopt", proj, "project", "story", f, "--v", "3")
    assert code == 1 and "v3 is not given again" in err and story(proj)["versions"] == []
    ok(capsys, "adopt", proj, "project", "story", f, "--v", "7")
    assert story(proj)["current"] == "v7"


def test_amend_refuses_retired_outside_and_other_kinds(capsys, proj, tmp_path):
    texts(capsys, proj)
    new = touch(proj / "new.md", "x\n")
    outside = touch(tmp_path / "outside.md", "x\n")
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", outside)
    assert code == 1 and "inside the project" in err
    ok(capsys, "art", proj, "project", "story", "retire", "v1", "--note", "old")
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", new)
    assert code == 1 and "retired" in err
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md", "b\n"))
    for op in (["amend", "v1", new], ["remove", "v1"]):
        code, _, err = run(capsys, "art", proj, "s01", "beats", *op)
        assert code == 1 and "Only the idea, the script and the song brief" in err


def test_the_panel_mark_on_amend_and_remove(capsys, proj, monkeypatch):
    texts(capsys, proj, 2)
    new = touch(proj / "new.md", "words\n")
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    base = ok(capsys, "art", proj, "project", "story", "show", "v2").split()[1]
    ok(capsys, "art", proj, "project", "story", "amend", "v2", new, "--base", base)
    assert story(proj)["versions"][1]["edited_by"] == "claude"
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "review", proj, "project", "story", "v2", "keep")
    raw = (proj / "production.json").read_bytes()
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    for args, what in ((["amend", "v2", touch(proj / "new.md", "other\n")], "writing over a version they kept"),
                       (["remove", "v1"], "removing versions"), (["remove", "older"], "removing versions")):
        code, _, err = run(capsys, "art", proj, "project", "story", *args)
        assert code == 3 and what in err
    assert (proj / "production.json").read_bytes() == raw and (proj / "story/story_v001.md").is_file()


def test_a_turn_never_writes_over_a_kept_version(capsys, proj, monkeypatch):
    texts(capsys, proj)
    ok(capsys, "review", proj, "project", "story", "v1", "keep")
    new, raw = touch(proj / "new.md", "words\n"), (proj / "production.json").read_bytes()
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    for scope in (["project", "story"], ["film:f01", "story"]):
        code, _, err = run(capsys, "art", proj, *scope, "amend", "v1", new)
        assert code == 3 and "writing over a version they kept" in err
    code, _, err = run(capsys, "art", proj, "project", "story", "retire", "v1", "--note", "old")
    assert code == 3 and "taking a version they kept out of use" in err
    monkeypatch.setattr(fp, "stored_verdict", lambda a: "pending")  # kept after the first look
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", new)
    assert code == 1 and "a turn does not write over it" in err
    assert (proj / "production.json").read_bytes() == raw
    assert (proj / "story/story_v001.md").read_text(encoding="utf-8") == "text 1\n"
    code, _, err = run(capsys, "art", proj, "project", "story", "add", proj / "story/story_v001.md")
    assert code == 1 and "a turn does not write over it" in err  # nor does it register its words in the kept file
    code, _, err = run(capsys, "adopt", proj, "project", "story", proj / "story/story_v001.md")
    assert code == 1 and "a turn does not write over it" in err and (proj / "production.json").read_bytes() == raw
    ok(capsys, "art", proj, "project", "story", "add", new)  # a new version is how a turn goes on
    assert story(proj)["current"] == "v2"


def test_a_turn_amends_only_the_words_it_read(capsys, proj, monkeypatch):
    texts(capsys, proj)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    shown = ok(capsys, "art", proj, "project", "story", "show", "v1")
    base = shown.split()[1]
    assert base == fp.file_sha1(proj / "story/story_v001.md") and shown.rstrip().endswith("text 1")
    new = touch(proj / "new.md", "Claude's.\n")
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", new)
    assert code == 1 and "names the words it read" in err and "show v1" in err
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "art", proj, "project", "story", "amend", "v1", touch(proj / "mine.md", "The director's.\n"))
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", new, "--base", base)
    assert code == 1 and "changed since you opened it" in err
    assert (proj / "story/story_v001.md").read_text(encoding="utf-8") == "The director's.\n" and new.is_file()


def test_an_edit_in_place_is_refused_when_the_file_itself_was_written_over(capsys, proj):
    texts(capsys, proj)
    registered = story(proj)["versions"][0]["sha1"]
    target = touch(proj / "story/story_v001.md", "Written over.\n")  # by a turn's file edit: the ledger does not know
    new = touch(proj / "new.md", "Mine.\n")
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v1", new, "--base", registered)
    assert code == 1 and "changed since you opened it" in err and target.read_text(encoding="utf-8") == "Written over.\n"
    ok(capsys, "art", proj, "project", "story", "amend", "v1", new, "--base", fp.file_sha1(target))
    assert story(proj)["versions"][0]["sha1"] == fp.file_sha1(target) and target.read_text(encoding="utf-8") == "Mine.\n"


def test_status_gives_the_next_number_after_a_removal(capsys, proj):
    texts(capsys, proj, 2)
    assert "next is" not in ok(capsys, "status", proj)
    ok(capsys, "art", proj, "project", "story", "remove", "all")
    assert "story - (next is v3)" in ok(capsys, "status", proj)


def test_remove_versions_and_their_files(capsys, proj):
    texts(capsys, proj, 3)
    code, _, err = run(capsys, "art", proj, "project", "story", "remove", "v3")
    assert code == 1 and "current version" in err
    ok(capsys, "art", proj, "project", "story", "remove", "v2")
    assert [x["v"] for x in story(proj)["versions"]] == ["v1", "v3"] and not (proj / "story/story_v002.md").exists()
    assert ledger(proj)["log"][-1]["event"] == "project story v2 removed by director: story/story_v002.md"
    (proj / "story/story_v001.md").unlink()  # a missing file is no error
    ok(capsys, "art", proj, "project", "story", "remove", "older")
    assert [x["v"] for x in story(proj)["versions"]] == ["v3"]
    code, _, err = run(capsys, "art", proj, "project", "story", "remove", "older")
    assert code == 1 and "nothing to remove" in err
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/again.md", "4\n"))
    assert story(proj)["current"] == "v4"


def test_remove_all_empties_the_slot_and_the_numbers_count_on(capsys, proj, monkeypatch):
    texts(capsys, proj, 2)
    ok(capsys, "review", proj, "project", "story", "v2", "keep")
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    code, _, err = run(capsys, "art", proj, "project", "story", "remove", "all")
    assert code == 3 and "removing versions" in err and len(story(proj)["versions"]) == 2
    monkeypatch.delenv("FILM_DESK_PANEL")
    ok(capsys, "art", proj, "project", "story", "remove", "all")
    assert story(proj)["versions"] == [] and story(proj)["current"] is None
    assert not list((proj / "story").iterdir())
    events = [e["event"] for e in ledger(proj)["log"]][-2:]
    assert [e.split(" removed by director")[0] for e in events] == ["project story v1", "project story v2"]
    code, _, err = run(capsys, "art", proj, "project", "story", "remove", "all")
    assert code == 1 and "nothing to remove" in err
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/again.md", "3\n"))
    assert story(proj)["current"] == "v3"


def test_remove_keeps_a_shared_file_and_never_reuses_a_number(capsys, proj):
    texts(capsys, proj)
    ok(capsys, "art", proj, "project", "story", "add", proj / "story/story_v001.md")  # v2 names v1's file
    code, _, err = run(capsys, "art", proj, "project", "story", "amend", "v2", touch(proj / "n.md", "n\n"))
    assert code == 1 and "another registered entry" in err
    ok(capsys, "art", proj, "project", "story", "remove", "v1")
    assert (proj / "story/story_v001.md").is_file()
    ok(capsys, "review", proj, "project", "story", "v2", "keep")
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/c.md", "c\n"))
    ok(capsys, "art", proj, "project", "story", "retire", "v3", "--note", "no")  # current goes back to v2
    ok(capsys, "art", proj, "project", "story", "remove", "v3")
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/d.md", "d\n"))
    assert story(proj)["current"] == "v4"


def test_a_script_is_older_than_an_idea_amended_after_it(capsys, proj, monkeypatch):
    clock = iter(f"2026-01-01T00:00:{i:02d}Z" for i in range(60))
    monkeypatch.setattr(fp, "now", lambda: next(clock))
    texts(capsys, proj)
    ok(capsys, "art", proj, "project", "script", "add", touch(proj / "story/script_v001.md", "s\n"))

    def older():
        return [x["item"] for x in fp.affected(fp.Ledger(str(proj)).load()) if x["kind"] == "older-than"]

    assert older() == []
    ok(capsys, "art", proj, "project", "story", "amend", "v1", touch(proj / "n.md", "n\n"))
    assert older() == ["script"]
    said = [x["text"] for x in fp.affected(fp.Ledger(str(proj)).load()) if x["kind"] == "older-than"]
    assert said == ["the current script was written before the current story was last edited"]
    ok(capsys, "art", proj, "project", "script", "amend", "v1", touch(proj / "n.md", "m\n"))
    assert older() == []
    ok(capsys, "art", proj, "s01", "beats", "add", touch(proj / "beats.md", "1. b\n"))
    ok(capsys, "art", proj, "project", "script", "amend", "v1", touch(proj / "n.md", "k\n"))
    said = [x["text"] for x in fp.affected(fp.Ledger(str(proj)).load()) if x["kind"] == "older-than"]
    assert said == ["s01's current beats were written before the current script was last edited"]
    ok(capsys, "art", proj, "project", "story", "add", touch(proj / "story/story_v002.md", "2\n"))
    said = [x["text"] for x in fp.affected(fp.Ledger(str(proj)).load()) if x["item"] == "script"]
    assert said == ["the current script was registered before the current story"]  # no edit of the story: as it was


# --------------------------------------------------------------------------- the film's picture, shot by shot
def laid(shots, jobs, older=(), **k):
    """lay_shots over a scene s01 of 3 s shots (or their ranges) and jobs {id: (shots, takes' verdicts[, grade])}."""
    sc = {"id": "s01", "shots": [], "jobs": [
        {"id": j, "shots": v[0].split(","), "grade": (v[2:] or ("draft",))[0],
         "takes": [{"n": n, "verdict": x} for n, x in enumerate(v[1].split(","), 1) if x]} for j, v in jobs.items()]}
    data, sc = one_film(sc)
    rows = lambda group: [{"id": f"s01_{n}", "range_s": r} for n, r in group]
    return [(x["job"]["id"], x["take"] and x["take"]["n"], x["start_s"], x["end_s"], x["in_s"])
            for x in fp.lay_shots(data, sc, rows(shots), rows(older), **k)]


THREE = [("sh1", [0, 3]), ("sh2", [3, 6]), ("sh3", [6, 9])]
ALL = "s01_sh1,s01_sh2,s01_sh3"


def test_each_shot_is_carried_by_the_newest_job_with_a_picked_take_of_it():
    assert laid(THREE, {"j1": (ALL, "approved")}) == [("j1", 1, 0, 9, 0)]                      # neighbours are one piece
    assert laid(THREE, {"j1": (ALL, "approved"), "j2": ("s01_sh1", "approved")}) == [("j2", 1, 0, 3, 0), ("j1", 1, 3, 9, 3)]
    assert laid(THREE, {"j1": (ALL, "approved"), "j2": ("s01_sh2", "rejected,approved")}) == [
        ("j1", 1, 0, 3, 0), ("j2", 2, 3, 6, 0), ("j1", 1, 6, 9, 6)]                            # a job in the middle
    assert laid(THREE, {"j2": ("s01_sh2", "approved"), "j1": (ALL, "approved")}) == [("j1", 1, 0, 9, 0)]
    # the grade counts for nothing, a newer try without a picked take takes nothing away, a short id is the same shot
    for grades in (("draft", "final"), ("final", "draft")):
        assert laid(THREE, {"a": ("sh1", "approved", grades[0]), "b": ("s01_sh1", "approved", grades[1])}) == [("b", 1, 0, 3, 0)]
    assert laid(THREE, {"a": ("s01_sh1", "approved"), "b": ("s01_sh1", "pending", "final"), "c": ("s01_sh1", "")}) == [("a", 1, 0, 3, 0)]
    assert laid(THREE, {"a": ("s01_sh1", "pending")}) == []


def test_pieces_across_a_gap_an_overlap_and_shots_the_plan_dropped():
    gap = [("sh1", [0, 3]), ("sh3", [5, 9])]
    assert laid(gap, {"j1": (ALL, "approved")}) == [("j1", 1, 0, 3, 0), ("j1", 1, 5, 9, 3)]    # the file holds them end to end
    assert laid(THREE, {"j1": ("s01_sh1,s01_sh3", "approved")}) == [("j1", 1, 0, 3, 0), ("j1", 1, 6, 9, 3)]  # sh2 is nobody's
    assert laid(THREE, {"w": ("s01_sh1,s01_sh3", "approved"), "m": ("s01_sh2", "approved")}) == [
        ("w", 1, 0, 3, 0), ("m", 1, 3, 6, 0), ("w", 1, 6, 9, 3)]
    over = [("sh1", [0, 4]), ("sh2", [3, 6])]
    assert laid(over, {"a": ("s01_sh1", "approved"), "b": ("s01_sh2", "approved")}) == [("a", 1, 0, 4, 0), ("b", 1, 4, 6, 1)]
    assert laid([("sh1", [0, 9]), ("sh2", [3, 6])], {"b": ("s01_sh2", "approved"), "a": ("s01_sh1", "approved")}) == [("a", 1, 0, 9, 0)]
    # an older world: its approved job holds shots the plan no longer names; they show where no shot of the plan is carried
    old = [("sh8", [0, 5])]
    assert laid(THREE, {"o": ("s01_sh8", "approved"), "n": ("s01_sh1", "pending")}, old) == [("o", 1, 0, 5, 0)]
    assert laid(THREE, {"o": ("s01_sh8", "approved,approved"), "n": ("s01_sh1", "approved")}, old) == [("n", 1, 0, 3, 0), ("o", 2, 3, 5, 3)]
    assert laid([("sh1", None), ("sh2", [3]), ("sh3", [4, 4])], {"j1": (ALL, "approved")}) == []  # no times


def test_a_take_is_laid_as_it_was_made_whatever_became_of_its_shots(capsys, proj):
    """Its file holds the shots it was made with, in that order and at those lengths; Out of date says what changed."""
    init(capsys, proj)
    names = ("sh010", "sh020", "sh030")
    for k, n in enumerate(names):
        ok(capsys, "shot", proj, "s01", "add", n, "--range", 3 * k, 3 * k + 3)
    ok(capsys, "job", proj, "s01", "add", "w", "--shots", ",".join(names), "--duration", "9", "--target", "h3")
    ok(capsys, "art", proj, "w", "prompt", "add", touch(proj / "jobs/w/prompt.txt"))
    ok(capsys, "package", proj, "w", "--write")
    ok(capsys, "take", proj, "w", "add", touch(proj / "jobs/w/take_1.mp4", "w1"))
    ok(capsys, "take", proj, "w", "1", "approve")
    before = (proj / "production.json").read_bytes()

    def times(**ranges):
        (proj / "production.json").write_bytes(before)
        for n, r in ranges.items():
            ok(capsys, "shot", proj, "s01", "set", n, "--range", *r)

    def cut():
        data = fp.Ledger(str(proj)).load().data
        sc = data["scenes"][0]
        return [([fp.short_id(sc, s) for s in x["shots"]], x["start_s"], x["end_s"], x["in_s"]) for x in fp.lay_shots(data, sc, sc["shots"])]

    said = lambda: [x["text"] for x in affected(capsys, proj) if x["item"] == "take:w/1"]
    times()
    assert cut() == [(list(names), 0, 9, 0)] and said() == []
    times(sh010=(10, 13), sh020=(13, 16), sh030=(16, 19))  # all of them later: nothing of the take changed
    assert cut() == [(list(names), 10, 19, 0)] and said() == []
    times(sh030=(0, 3), sh010=(3, 6), sh020=(6, 9))  # another order
    assert cut() == [(["sh030"], 0, 3, 6), (["sh010", "sh020"], 3, 9, 0)]
    assert said() == ["version 1 of w was made as sh010 3 s, sh020 3 s, sh030 3 s; its shots are now sh030 3 s, sh010 3 s, sh020 3 s"]
    times(sh020=(3, 5), sh030=(5, 8))  # one is shorter now: the next still starts at its own place in the file
    assert cut() == [(["sh010", "sh020"], 0, 5, 0), (["sh030"], 5, 8, 6)]
    assert said() == ["version 1 of w was made as sh010 3 s, sh020 3 s, sh030 3 s; its shots are now sh010 3 s, sh020 2 s, sh030 3 s"]
    times()
    ok(capsys, "job", proj, "s01", "set", "w", "--shots", "sh010,sh030")  # one taken out
    assert cut() == [(list(names), 0, 9, 0)]  # the piece plays the take, whose file shows the shot still
    assert said() == ["version 1 of w was made as sh010 3 s, sh020 3 s, sh030 3 s; its shots are now sh010 3 s, sh030 3 s"]
    times()  # one added after the take: its file does not hold it, and an older job's picked take does
    ok(capsys, "shot", proj, "s01", "add", "sh040", "--range", 9, 12)
    ok(capsys, "job", proj, "s01", "set", "w", "--shots", ",".join((*names, "sh040")))
    assert cut() == [(list(names), 0, 9, 0)] and len(said()) == 1
    ok(capsys, "job", proj, "s01", "add", "o", "--shots", "sh040", "--duration", "3")
    ok(capsys, "take", proj, "o", "add", touch(proj / "jobs/o/take_1.mp4", "o1"), "--verdict", "approved")
    assert cut() == [(list(names), 0, 9, 0), (["sh040"], 9, 12, 0)]


def test_a_take_from_before_its_shots_were_kept_keeps_them_when_they_change(capsys, proj):
    """An older take, or one with no package: what its file holds is written down by the save that changes its shots."""
    init(capsys, proj)
    names = ("sh010", "sh020", "sh030")
    for k, n in enumerate(names):
        ok(capsys, "shot", proj, "s01", "add", n, "--range", 3 * k, 3 * k + 3)
    ok(capsys, "job", proj, "s01", "add", "w", "--shots", ",".join(names), "--duration", "9", "--target", "h3")
    ok(capsys, "take", proj, "w", "add", touch(proj / "jobs/w/take_1.mp4", "w1"))
    ok(capsys, "take", proj, "w", "1", "approve")
    take = lambda: ledger(proj)["scenes"][0]["jobs"][0]["takes"][0]
    assert take()["made_with"] is None and "filmed" not in take()
    before = (proj / "production.json").read_bytes()

    def cut():
        data = fp.Ledger(str(proj)).load().data
        sc = data["scenes"][0]
        return [([fp.short_id(sc, s) for s in x["shots"]], x["start_s"], x["end_s"], x["in_s"]) for x in fp.lay_shots(data, sc, sc["shots"])]

    for change, want in (
            ([("job", "set", "w", "--shots", "sh010,sh030")], [(list(names), 0, 9, 0)]),  # one to its own job, which has no take yet
            ([("shot", "set", "sh020", "--range", 3, 5), ("shot", "set", "sh030", "--range", 5, 8)],
             [(["sh010", "sh020"], 0, 5, 0), (["sh030"], 5, 8, 6)]),  # two saves: the first one's shots are the kept ones
            ([("shot", "set", "sh010", "--range", 9, 12)], [(["sh020", "sh030"], 3, 9, 3), (["sh010"], 9, 12, 0)])):
        (proj / "production.json").write_bytes(before)
        for verb, *rest in change:
            ok(capsys, verb, proj, "s01", *rest)
        assert cut() == want and [x["length_s"] for x in take()["filmed"]] == [3, 3, 3]
        assert [x["item"] for x in affected(capsys, proj) if x["kind"] == "stale-take"] == ["take:w/1"]
    n = ledger(proj)["log"][-1]["n"]
    ok(capsys, "revert", proj, n)  # the shots as they were: the take plays whole again, now and after another change
    assert cut() == [(list(names), 0, 9, 0)]
    ok(capsys, "job", proj, "s01", "set", "w", "--shots", "sh010,sh030")
    assert cut() == [(list(names), 0, 9, 0)]


def test_a_shot_with_no_time_of_its_own_takes_the_plans(proj, capsys):
    init(capsys, proj)
    ok(capsys, "plan", proj, "s01", "add", touch(proj / "plan_quick.md", QUICK_PLAN))
    was = json.loads((proj / "production.json").read_text(encoding="utf-8"))  # a ledger from before a plan was read into its shots
    was["scenes"][0]["plan"]["versions"][0].pop("read")
    was["log"] = []
    jb = {"id": "j", "shots": ["sh020", "s01_sh010", "sh099"], "takes": []}
    want = [("sh010", 3), ("sh020", 3)]
    for shots in ([], [{"id": "s01_sh010"}, {"id": "sh020", "range_s": None}], [{"id": "s01_sh010", "range_s": [0, 3]}]):
        was["scenes"][0]["shots"] = [{**fp.new_shot(x["id"]), **x} for x in shots]
        (proj / "production.json").write_text(json.dumps(was), encoding="utf-8")
        L = fp.Ledger(str(proj)).load()
        sc = L.data["scenes"][0]
        sc["jobs"] = [jb]
        got = [(fp.short_id(sc, x["id"]), x["length_s"]) for x in fp.filmed_now(L, sc, jb)]
        assert got == want
        assert [(fp.short_id(sc, x["id"]), x["length_s"]) for x in fp.shots_made(L, jb)] == [*want, ("sh099", None)]


def test_an_open_replacement_is_not_history(capsys, proj):
    sc = {"id": "s01", "shots": [{"id": f"s01_sh{n}"} for n in (1, 2, 3)], "jobs": [
        {"id": "o", "shots": ["sh2"], "takes": []},
        {"id": "w", "shots": ["s01_sh1", "s01_sh2", "s01_sh3"], "takes": [{"n": 1, "verdict": "approved"}]},
        {"id": "m", "shots": ["sh2"], "takes": []}, {"id": "n", "shots": ["s01_sh2", "sh3"], "takes": [{"n": 1, "verdict": "pending"}]}]}
    data, sc = one_film(sc)
    assert {jb["id"]: fp.replacing(data, sc, jb) for jb in sc["jobs"]} == {"o": [], "w": [], "m": ["sh2"], "n": ["sh2", "sh3"]}
    assert [jb["id"] for jb in fp.standing_jobs(data, sc)] == ["w", "m", "n"] and [jb["id"] for jb in fp.ladder_jobs(data, sc)] == ["w"]
    assert fp.rung_met(data, sc, "final")  # the scene keeps its place at Shoot and Cut
    cut_.decide(data, sc, sc["jobs"][3], sc["jobs"][3]["takes"][0], "approved")
    assert fp.replacing(data, sc, sc["jobs"][2]) == [] and [jb["id"] for jb in fp.ladder_jobs(data, sc)] == ["w", "n"]


def test_status_and_next_stand_on_the_same_job_as_the_cut(capsys, proj):
    """The reviewer's two worlds: a newer job for one shot of a longer one, and an older draft against a newer final."""
    init(capsys, proj)
    ok(capsys, "scene", proj, "add", "s01", "--name", "One")
    for n, rng in (("sh010", (0, 3)), ("sh020", (3, 6))):
        ok(capsys, "shot", proj, "s01", "add", n, "--range", *rng)
    for jid, shots, grade in (("j1", "sh010,sh020", "draft"), ("j2", "sh010", "final"), ("j3", "sh010", "draft"), ("j4", "sh010", "final")):
        ok(capsys, "job", proj, "s01", "add", jid, "--shots", shots, "--duration", "3", "--target", "seedance", "--grade", grade)
        ok(capsys, "take", proj, jid, "add", touch(proj / f"jobs/{jid}/take_1.mp4", jid))
        if jid != "j4":
            ok(capsys, "take", proj, jid, "1", "approve")
    data = fp.Ledger(str(proj)).load().data
    sc = data["scenes"][0]
    assert [(x["job"]["id"], x["start_s"], x["end_s"], x["in_s"]) for x in fp.lay_shots(data, sc, sc["shots"])] == [("j3", 0, 3, 0), ("j1", 3, 6, 3)]
    assert [jb["id"] for jb in fp.ladder_jobs(data, sc)] == ["j1", "j3"]
    said = ok(capsys, "status", proj)
    assert said.count("(its shots are carried by another take)") == 1 and "(replaces sh010 once a version of it is final)" in said
    ok(capsys, "take", proj, "j3", "1", "reject")  # the one before it takes its place
    assert carriers(proj) == ["j1", "j2"]


def test_a_rejected_take_is_not_listed_as_out_of_date(capsys, proj):
    init(capsys, proj)
    h3_job(capsys, proj)
    ok(capsys, "take", proj, "d1", "add", touch(proj / "jobs" / "d1" / "take_1.mp4", "t1"))
    ok(capsys, "art", proj, "d1", "prompt", "add", touch(proj / "jobs" / "d1" / "prompt_v2.txt", "words two"))
    assert "take:d1/1" in {x["item"] for x in affected(capsys, proj)}
    data = read_world(proj)
    data["scenes"][0]["jobs"][0]["takes"][0]["verdict"] = "rejected"
    (proj / "production.json").write_text(json.dumps(data), encoding="utf-8")
    assert "take:d1/1" not in {x["item"] for x in affected(capsys, proj)}
