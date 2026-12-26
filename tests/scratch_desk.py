"""A scratch barsheet desk for a page check, on throwaway copies: the tests' projects built fresh in a temp folder, a temp
film platform and inbox, the stand-in Claude, and every run kind wired to the tests' stand-ins. Nothing it starts can
reach a real runner, a key, the owner's projects folder or the real platform inbox.

    py -3.13 tests/scratch_desk.py [--port 8791]      # serves until stopped (Ctrl+C, or stop its process)

Seeded: project alpha (the desk tests' fixture) with two films (f01 with a story and script, so its Idea and Script
steps are done; f02 with neither, so they are skipped), locks in each state, a wanted picture with a prompt on
route nano-banana-3, two rejected takes sharing a symptom, a draft job with no guide video, a budget and two costs,
a test only the take log holds, a request of j_d sent and not fetched, a cast member with no picture, two wanted pictures
on the Krea 2 route (one with no prompt); project h3demo (the target tests' fixture) for the local render; project doors,
whose new idea leaves every text after it out of date. The stand-in ComfyUI says its last job was the canvas's. In alpha
a take waits to be picked, and a paid run of j_old was refused by the provider. Alpha holds two session
notes, one with drafts to settle, and its campaign file is campaign/campaign.md in the temp folder.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
import types
from http.server import ThreadingHTTPServer
from pathlib import Path
from world_file import read_world  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SLOW = "import os as _o, time as _t\n_t.sleep(float(_o.environ.get('STUB_SLEEP', '0')))\n"
# every variable that could point a run, a turn or the inbox at something real; the stand-ins' own are set below
CLEARED = ("FILM_DESK_PANEL", "FILM_REVIEW_TOOL", "FILM_H3_RENDER", "COMFY_URL", "FILM_ELEVENLABS_URL",
           "FILM_ELEVENLABS_KEY_FILE", "FILM_ELEVENLABS_VOICES", "FILM_FP", "FAL_KEY", "WAVESPEED_API_KEY",
           "REPLICATE_API_TOKEN", "FAKE_RUNNER_MODE", "FAKE_EDIT",
           "CLAUDECODE")  # the seeded changes read as the director's, whoever starts this desk


def load_tests():
    """The test modules whose builders and stand-ins this desk uses (pytest is only needed for their fixtures)."""
    if "pytest" not in sys.modules:
        try:
            import pytest  # noqa: F401
        except ImportError:
            stub = types.ModuleType("pytest")
            stub.fixture = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f))
            stub.mark = types.SimpleNamespace(parametrize=lambda *a, **k: (lambda f: f),
                                              skipif=lambda *a, **k: (lambda f: f))
            stub.skip = lambda *a, **k: None
            sys.modules["pytest"] = stub
    sys.path.insert(0, str(REPO / "tests"))
    sys.path.insert(0, str(REPO / "scripts"))
    import test_film_desk as tfd
    import test_film_desk_runs as tfr
    import test_targets as tt
    return tfd, tfr, tt


def seed_alpha(tfd, tfr, projects: Path) -> Path:
    fp = tfd.fp
    alpha = tfd.build_alpha(projects)

    def run(*argv):
        assert fp.main([argv[0], str(alpha), *map(str, argv[1:])]) in (0, None), argv

    tfd.touch(alpha / "story_v001.md", "# Story\n\nA door opens on a hall.\n")
    # two films: f01 holds s01, f02 a second scene
    run("film", "add", "--title", "The Hall, Later", "--about", "the same hall, years on")
    run("scene", "add", "s02", "--name", "Years on", "--purpose", "return", "--film", "f02")
    # f01 has its story and script (its Idea and Script steps done); f02 has neither (both skipped)
    tfd.touch(alpha / "script_v001.md", "# Script\n\ns01: the door opens on the hall.\n")
    run("art", "film:f01", "story", "add", alpha / "story_v001.md")
    run("art", "film:f01", "script", "add", alpha / "script_v001.md")
    # the shots the jobs name, with cast and place, so readiness by shot has rows
    run("shot", "s01", "add", "sh005", "--range", "0", "2", "--cast", "Zed", "--location", "Hall")
    run("shot", "s01", "add", "sh010", "--range", "2", "5", "--cast", "Bronson", "--location", "Hall")
    # the money: a budget on f01, a cost of one of its jobs and one of no job
    run("film", "set", "f01", "--budget", "3")
    run("cost", "add", "--usd", "0.4", "--what", "an upscale", "--job", "j_a")
    run("cost", "add", "--usd", "6", "--what", "a sound library")
    # money the ledger does not hold: a test in the take log only, and a request of j_d sent and never fetched
    import takes
    assert takes.main(["log", str(alpha), "add", "--job", "t_look", "--take", "1", "--label", "test", "--seconds", "5",
                       "--usd", "0.42"]) == 0
    # locks in each state: K001 draft, K002 tested, K003 locked
    run("lock", "add", "--kind", "lens", "--title", "house lens", "--text", "a 35mm lens at eye height")
    run("lock", "add", "--kind", "voice", "--owner", "Bronson", "--title", "his voice", "--text", "low gravel, slow")
    run("lock", "state", "K002", "tested", "--evidence", "j_a/1")
    run("lock", "add", "--kind", "light", "--owner", "Hall", "--title", "hall light", "--text", "one warm lamp, left")
    run("lock", "state", "K003", "tested", "--evidence", "j_a/1")
    run("lock", "state", "K003", "locked")
    run("cast", "state", "Bronson", "tested", "--evidence", "j_a/1")
    # a wanted picture, made by hand in Google's app on route nano-banana-3
    run("ref", "want", "--kind", "image", "--about", "the hall at dusk, lamp lit", "--route", "nano-banana-3",
        "--prompt", "a long panelled hall at dusk, one warm lamp on the left, empty, eye-height 35mm")
    # two rejected takes sharing a symptom: j_a/2 (already rejected) and j_a/1
    led = read_world(alpha)
    led["scenes"][0]["jobs"][0]["takes"][1]["symptoms"] = ["camera"]
    (alpha / "production.json").write_text(json.dumps(led, indent=2), encoding="utf-8")
    run("take", "j_a", "1", "reject", "--symptom", "camera", "--symptom", "identity")
    # j_a runnable on the stand-in runner, and a draft job with no guide video
    tfd.touch(alpha / "jobs/j_a/job.json", json.dumps({
        "route": "fal-seedance", "price": {"usd": 1.32},
        "inputs": {"prompt_file": "prompt.txt", "duration": 5, "resolution": "480p", "reference_videos": ["clip.mp4"]}}))
    tfd.edit_ledger_job(alpha, "j_a", sha1=fp.file_sha1(alpha / "jobs/j_a/prompt.txt"))
    tfr.add_no_guide_job(alpha, "j_d", "draft")
    tfd.touch(alpha / "jobs/j_d/take_1.json", json.dumps({"route": "fal-seedance", "prediction_id": "fake-0123456789ab",
                                                          "price_estimate_usd": 1.1}))
    # pictures for this PC: one wanted with a prompt, one without
    run("ref", "want", "--kind", "image", "--about", "the hall by day", "--route", "krea2", "--location", "Hall",
        "--scene", "s01", "--prompt", "a long panelled hall by day, tall windows on the right, empty, eye-height 35mm")
    run("ref", "want", "--kind", "image", "--about", "the cellar", "--route", "krea2")
    run("cast", "add", "Mara", "--about", "the housekeeper, sixty, grey plait")  # no picture yet: under Wanted
    # sound: two lines, Bronson with a voice, a voice sound from line l02, an inbox track
    wav = b"RIFF" + bytes(40)
    run("cast", "set", "Bronson", "--voice-id", "vBronson01", "--voice-name", "Low gravel")
    assert fp.main(["line", str(alpha), "s01", "add", "--who", "narrator", "--text",
                    "The hall was older than the house."]) in (0, None)
    assert fp.main(["line", str(alpha), "s01", "add", "--who", "Bronson", "--text", "Shut the door.", "--at", "4"]) in (0, None)
    tfd.touch(alpha / "audio/s01/l02_take.wav", wav)
    assert fp.main(["audio", str(alpha), "s01", "add", "audio/s01/l02_take.wav", "--kind", "voice", "--line", "l02",
                    "--at", "4"]) in (0, None)
    tfd.touch(alpha / "refs/_inbox/finished_track.wav", wav)
    from test_targets import png
    # what waits: a third take of j_a to pick, and a run of j_old the provider refused (a record and no video)
    run("take", "j_old", "add", tfd.touch(alpha / "jobs/j_old/take_1.json", json.dumps({"error": "refused"})), "--usd", "0")
    run("take", "j_a", "add", tfd.touch(alpha / "jobs/j_a/take_3.mp4", bytes(range(256)) * 3), "--usd", "0.5")
    # texts and pictures, each in use as it is written: a board, the second film's beats, the song brief
    run("art", "sh005", "board", "add", tfd.touch(alpha / "boards/sh005_v001.png", png(64, 36)))
    run("art", "s02", "beats", "add", tfd.touch(alpha / "beats_s02.md", "1. The door is still open.\n"))
    run("art", "project", "song", "add", tfd.touch(alpha / "song_v001.md", "# Song\n\nslow, brushed drums\n"))
    # session notes: one with films, scenes and a change to the campaign file waiting, one with nothing drafted
    from test_sessions import CAMPAIGN, DRAFT, NOTES, given
    camp = tfd.touch(projects.parent / "campaign" / "campaign.md", CAMPAIGN)
    run("project", "set", "--campaign-file", camp)
    notes = tfd.touch(alpha / "pasted.txt", NOTES)
    run("session", "add", "--title", "The salt marsh", "--file", notes)
    run("session", "add", "--title", "The long road", "--file", notes)
    notes.unlink()
    with given(DRAFT):
        run("session", "candidates", "n001", "-")
    run("session", "campaign", "n001")
    copy = alpha / "sessions/n001/campaign_001.md"
    copy.write_text(copy.read_text(encoding="utf-8").replace("- The salt marsh\n", "- The salt marsh, crossed by ferry\n- The ferry\n"),
                    encoding="utf-8", newline="\n")
    run("session", "propose", "n001")
    return alpha


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8791)
    a = ap.parse_args()
    for k in CLEARED:
        os.environ.pop(k, None)
    sys.path.insert(0, str(REPO / "tests"))
    from standin_comfy import StillComfy, workspace
    root = Path(tempfile.mkdtemp(prefix="scratch_desk_"))
    os.environ["BARSHEET_COMFY_HOME"] = str(workspace(root / "comfy"))  # read as fp loads: never the owner's ComfyUI
    tfd, tfr, tt = load_tests()
    import test_redraft as tr
    from test_h3_run import STUB as H3_STUB
    from test_gemini_turn import FAKE_GEMINI, NAMED_CLAUDE
    from test_review_run import FFMPEG, FFPROBE
    from test_voice_run import KEY as VOICE_KEY, Stub as VoiceStub

    projects = root / "projects"
    projects.mkdir()
    plat = root / "platform"
    plat.mkdir()
    (plat / "capabilities.md").write_text("# Capabilities\n\n## Video\n\n- Seedance 2.5 reference-to-video\n",
                                          encoding="utf-8")
    (plat / "learnings.jsonl").write_text("", encoding="utf-8")
    os.environ["FILM_PLATFORM_LEARNINGS"] = str(plat / "learnings.jsonl")
    alpha = seed_alpha(tfd, tfr, projects)
    h3demo = tt.build(projects, "h3demo")
    tt.add_job(h3demo, "j1", refs=[("r001", "first")])
    tt.wp(h3demo, "j1")

    doors = tr.film(projects / "doors")  # approved throughout, then a new idea and a hand-edited plan
    tr.new(doors, "film:f01", "story", "story/story_v002.md")
    tfd.touch(doors / "scenes/s02/plan_v001.md", "edited by hand\n")

    # the stand-ins: nothing renders, nothing is sent, nothing is spent
    tools = root / "tools"
    os.environ["FAKE_FP"] = str(tr.FP_PY)  # the stand-in Claude redrafts with it
    fake_claude = tfd.touch(tools / "fake_claude.py", NAMED_CLAUDE)
    stub = tfd.touch(tools / "stub_h3_render.py", SLOW + H3_STUB)
    from test_plan_picture import AGY as PAINTER
    painter = tfd.touch(tools / "painter_stub.py", PAINTER)
    agy = tfd.touch(tools / "agy_stub.py", SLOW + "import runpy, sys\nif 'painter' in sys.argv:\n"
                    f"    runpy.run_path({str(painter)!r}, run_name='__main__')\n    sys.exit(0)\n" + FAKE_GEMINI)
    os.environ["STUB_LOG"] = str(root / "asked.jsonl")
    os.environ["FILM_FFPROBE"] = str(tfd.touch(tools / "ffprobe_stub.py", FFPROBE))
    os.environ["FILM_FFMPEG"] = str(tfd.touch(tools / "ffmpeg_stub.py", FFMPEG))
    os.environ["USERPROFILE"] = os.environ["HOME"] = str(root / "home")  # the real tool's settings are not read here
    os.environ["STUB_MARKER"] = str(root / "stub_marker.txt")
    os.environ["BARSHEET_STATE"] = str(root / "state")
    os.environ["BARSHEET_LOCAL"] = str(root / "local.json")  # what is set under Tools and keys goes with the folder
    os.environ["STUB_FFMPEG_MARKER"] = str(root / "ffmpeg_marker.txt")
    os.environ["STUB_SLEEP"] = "4"
    os.environ["FAKE_HEARTBEAT"] = str(root / "heartbeat.txt")  # a stand-in turn that starts with "sleep" runs on
    os.environ["FAKE_STEP_S"] = "3"  # one that starts with "slowly" pauses this long at each step ("offer": it proposes a change)
    os.environ["FAKE_RUNNER_MARKER"] = str(root / "runner_marker.txt")
    os.environ["FAKE_RUNNER_SECONDS"] = "4"
    comfy = StillComfy(seconds=4)  # a still takes four seconds, and is a flat colour
    comfy.canvas_ran()
    vsrv = ThreadingHTTPServer(("127.0.0.1", 0), VoiceStub)
    vsrv.daemon_threads = True
    vsrv.calls, vsrv.modes = [], ["ok"]
    threading.Thread(target=vsrv.serve_forever, daemon=True).start()
    key = tfd.touch(root / "secret" / "key.txt", VOICE_KEY + "\n")  # the voice tests' made-up value
    run_options = {"h3_render": str(stub), "comfy": comfy.url, "reviewer_tool": str(agy),
                   "voice_api": f"http://127.0.0.1:{vsrv.server_address[1]}", "voice_key_file": str(key),
                   "voices_file": str(root / "voices.json")}
    server = tfd.server
    app = server.App(projects, a.port, claude_cmd=[sys.executable, str(fake_claude)], media_root=root,
                     runner_cmd=[sys.executable, str(tfd.FAKE_RUNNER)], platform_dir=plat, run_options=run_options)
    assert app.paid.runner == "test", app.paid.runner
    assert app.paid.reviewer_kind() == "test", app.paid.reviewer_kind()
    app.paid.arrivals.watch()
    app.open_folder = lambda folder: print(f"stand-in: would open {folder}", flush=True) or True
    httpd = server.make_server(app)
    print(f"scratch desk on http://127.0.0.1:{app.port}/ (pid {os.getpid()}), files in {root}", flush=True)
    print(f"projects: {alpha.name}, {h3demo.name}; runner {app.paid.runner}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        httpd.server_close()
        comfy.close()
        vsrv.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
