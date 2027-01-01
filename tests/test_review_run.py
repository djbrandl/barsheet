"""Tests for scripts/film_production/review_run.py: the Gemini reviewer, run through Google's `agy` CLI.

Stand-ins only (written into the temp folder): agy (records its arguments, working folder and the files in it, then
answers, fails at sign-in, fails on quota, is soft-denied, or hangs), ffprobe, ffmpeg and fp. The real agy is never
run, nothing is sent anywhere, no GPU, no port 8000.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from world_file import read_world  # noqa: E402
from film_production import gemini_tool, review_run  # noqa: E402

AGY = r'''import json, os, sys, time
args = sys.argv[1:]
cwd = os.getcwd()
rec = {"args": args, "cwd": cwd,
       "env": sorted(os.environ), "files": sorted([n, os.path.getsize(os.path.join(cwd, n))] for n in os.listdir(cwd))}
with open(os.environ["STUB_MARKER"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(rec) + "\n")
mode = os.environ.get("STUB_MODE", "ok")
check = os.environ.get("STUB_CHECK") or "".join(
    f"FILE CHECK: {n}: " + ("duration 8.1 s, sound yes\n" if n.endswith((".mp4", ".mov")) else "opened yes\n")
    for n, _ in sorted(rec["files"], key=lambda f: not f[0].endswith(".mp4")))
asked = "DESCRIPTION | " in args[args.index("-p") + 1] if "-p" in args else False
body = check + ("DESCRIPTION | A woman of about thirty, red hair to the shoulder, green wool coat, brown boots.\n\n" if asked else "") + (
    "REPORT BODY: at 00:01.0 a woman in a green coat walks in.")
seen = os.environ.get("STUB_OPENED", ",".join(n for n, _ in rec["files"]))


def say(**result):  # the real tool's record: one line an event, each file it opened a finished call, the result last
    print(json.dumps({"event": "init", "conversation_id": "c1", "init": {"cwd": cwd, "tools": ["view_file"]}}))
    for i, n in enumerate(x for x in seen.split(",") if x.strip()):
        call = {"name": "view_file", "parameters": {"AbsolutePath": os.path.join(cwd, n)}}
        for state in ("ACTIVE", "DONE"):
            print(json.dumps({"event": "step_update", "step_update": {"conversation_id": "c1", "step_index": i + 1, "state": state,
                                                                      "step_type": "tool", "tool_name": "view_file", "tool_info": call}}))
    print(json.dumps({"event": "result", "result": {"conversation_id": "c1", **result}}))


if mode == "ok":
    say(status="SUCCESS", response=body, error=None, duration_seconds=3, num_turns=1, usage={})
elif mode == "signin":
    sys.stderr.write("Error: authentication required. Run agy login.\n")
    sys.exit(1)
elif mode == "quota":
    say(status="ERROR", response="", error="RESOURCE_EXHAUSTED: quota exceeded")
    sys.exit(1)
elif mode == "busy":
    say(status="ERROR", response="", error="HTTP 429 RESOURCE_EXHAUSTED: Too many requests, see https://x.example/a?key=1")
    sys.exit(1)
elif mode == "credits":
    say(status="SUCCESS", response=body, usage={"consumed_credits": [{"amount": 3}]})
elif mode == "credits-low":
    say(status="ERROR", response="", error="Your AI credits balance is too low to continue.")
    sys.exit(1)
elif mode == "credits-spent":
    sys.stderr.write("notice: using AI credits, the plan's quota is used up\n")
    say(status="ERROR", response="", error="internal")
    sys.exit(1)
elif mode == "denied":
    sys.stderr.write(os.environ.get("STUB_DENIED") or "notice: tool read_file was denied: no approval in headless mode\n")
    say(status="SUCCESS", response=body)
elif mode == "error":
    say(status="ERROR", response="", error="internal")
    sys.exit(1)
elif mode == "canceled":
    say(status="CANCELED", response="partial")
elif mode == "hang":
    time.sleep(60)
'''

FFPROBE = r'''import os, sys
print(os.environ.get("STUB_PROBE") or
      '{"format": {"duration": "8.0"}, "streams": [{"codec_type": "video", "width": 1280, "height": 720},'
      ' {"codec_type": "audio"}]}')
'''

FFMPEG = r'''import os, sys
if any(x and x in " ".join(sys.argv) for x in os.environ.get("STUB_FFMPEG_FAIL", "").split(",")):
    open(sys.argv[-1], "wb").write(b"half")
    sys.exit(1)
with open(os.environ["STUB_FFMPEG_MARKER"], "a", encoding="utf-8") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\n")
open(sys.argv[-1], "wb").write(b"x" * int(os.environ.get("STUB_PROXY_BYTES", "10")))
'''

FP = r'''import os, sys
with open(os.environ["STUB_FP_MARKER"], "a", encoding="utf-8") as fh:
    fh.write("\t".join(sys.argv[1:]) + "\n")
print("report R001 registered on " + sys.argv[sys.argv.index("--item") + 1])
sys.exit(int(os.environ.get("STUB_FP_EXIT", "0")))
'''

QUALITY = re.compile(r"\b(good|clean|best|working)\b", re.I)


def touch(p: Path, data=b"x" * 200) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        p.write_text(data, encoding="utf-8")
    else:
        p.write_bytes(data)
    return p


def ver(path: str, verdict: str = "pending") -> dict:
    return {"current": "v1", "versions": [{"v": "v1", "path": path, "note": "", "date": "2026-12-20T00:00:00Z",
                                           "verdict": verdict, "sha1": "0", "bytes": 1}]}


EMPTY = {"current": None, "versions": []}


def build(tmp: Path) -> Path:
    p = tmp / "proj"
    touch(p / "jobs/j_a/take_1.mp4")
    touch(p / "jobs/j_a/prompt.txt", "A woman with red hair walks to the door. The camera pushes in.")
    touch(p / "refs/ana.png")
    touch(p / "refs/notes.md", "notes")
    touch(p / "refs/clip.mp4")
    touch(p / "blockout/s01/guide_v001.mp4")
    for n in ("animatic_v001.mp4", "animatic_burnin_v001.mp4", "animatic_env_v001.mp4"):
        touch(p / "previs/s01/v001" / n)
    touch(p / "previs/s01/v001/shotlist.md", "x")
    for n in ("s01_01_a.png", "s01_02_a.png", "CONTACT_s01.jpg"):
        touch(p / "stills/s01/v001" / n)
    touch(p / "cast/ana_sheet.png")
    touch(p / "plates/hall.png")
    touch(p / "boards/s01_01.png")
    shot1 = {"id": "s01_01", "range_s": [10, 14], "size": "MS", "move": "slow push in", "location": "Hall",
             "cast": ["Ana"], "action": "Ana walks in", "intent": "her arrival",
             "artifacts": {"board": ver("boards/s01_01.png"), "paint": EMPTY}}
    shot2 = {"id": "s01_02", "range_s": [14, 18], "size": "CU", "move": "hold", "cast": ["Ana"],
             "action": "Ana looks up", "artifacts": {"board": EMPTY, "paint": EMPTY}}
    job = {"id": "j_a", "shots": ["s01_01", "s01_02"], "duration_s": 8, "target": "seedance", "route": "fal-seedance",
           "grade": "draft", "waiver": None, "refs": [{"ref": "r001", "role": "character", "at_s": None}], "h3": None,
           "prompt": ver("jobs/j_a/prompt.txt"),
           "takes": [{"n": 1, "path": "jobs/j_a/take_1.mp4", "verdict": "pending", "sha1": "0", "bytes": 200}]}
    sc = {"id": "s01", "name": "Arrival", "purpose": "Ana arrives at the hall", "order": 1, "track": "full",
          "motion": {"mode": "none", "note": ""}, "plan": EMPTY,
          "artifacts": {"beats": EMPTY, "stills": ver("stills/s01/v001"), "previs": ver("previs/s01/v001"),
                        "blockout": ver("blockout/s01/guide_v001.mp4"), "refs": EMPTY},
          "shots": [shot1, shot2], "jobs": [job]}
    data = {"schema": "film_production/v4", "project": "proj", "scenes": [sc], "costs": [], "gates": {}, "log": [],
            "bible": {"cast": {"Ana": {"sheet": "cast/ana_sheet.png", "height": "1.70 m",
                                       "about": "red hair, green coat"}},
                      "locations": {"Hall": {"plate": "plates/hall.png", "about": "a stone hall with tall windows"}}},
            "artifacts": {"story": EMPTY, "script": EMPTY},
            "library": [{"id": "r001", "path": "refs/ana.png", "kind": "image", "tags": ["character", "ana"],
                         "about": "Ana, red hair, green coat, full figure", "cast": ["Ana"], "locations": []},
                        {"id": "r002", "path": "refs/notes.md", "kind": "text", "tags": [], "about": ""},
                        {"id": "r003", "path": "refs/clip.mp4", "kind": "video", "tags": ["inspiration"],
                         "about": "a short film about a lost dog"}],
            "learnings": []}
    (p / "production.json").write_text(json.dumps(data), encoding="utf-8")
    return p


@pytest.fixture
def env(tmp_path, monkeypatch):
    p = build(tmp_path)
    tools = tmp_path / "tools"
    agy = touch(tools / "agy_stub.py", AGY)
    marker, fmark, ffm = tmp_path / "agy.jsonl", tmp_path / "fp.txt", tmp_path / "ffmpeg.txt"
    monkeypatch.setattr(gemini_tool, "above", lambda: [tmp_path])  # never this PC's own folders
    monkeypatch.setenv("FILM_REVIEW_TOOL", str(agy))
    monkeypatch.setenv("FILM_FFPROBE", str(touch(tools / "ffprobe_stub.py", FFPROBE)))
    monkeypatch.setenv("FILM_FFMPEG", str(touch(tools / "ffmpeg_stub.py", FFMPEG)))
    monkeypatch.setenv("FILM_FP", str(touch(tools / "fp_stub.py", FP)))
    monkeypatch.setenv("STUB_MARKER", str(marker))
    monkeypatch.setenv("STUB_FP_MARKER", str(fmark))
    monkeypatch.setenv("STUB_FFMPEG_MARKER", str(ffm))
    for k in ("STUB_MODE", "STUB_OPENED", "STUB_DENIED", "STUB_FFMPEG_FAIL", "STUB_CHECK", "STUB_PROBE", "STUB_FP_EXIT", "STUB_PROXY_BYTES", "FILM_DESK_PANEL",
              "FILM_DESK_REVIEW"):
        monkeypatch.delenv(k, raising=False)

    def lines(f):
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    return SimpleNamespace(p=p, agy=agy, calls=lambda: [json.loads(x) for x in lines(marker)],
                           fp_calls=lambda: [x.split("\t") for x in lines(fmark)], ffmpeg_calls=lambda: lines(ffm))


def run(e, key, *extra, capsys):
    code = review_run.main([str(e.p), key, *extra])
    out = capsys.readouterr()
    return code, out.out + out.err


def reports(e):
    return sorted((e.p / "reviews").glob("*.md")) if (e.p / "reviews").exists() else []


def prompt_of(call) -> str:
    return call["args"][call["args"].index("-p") + 1]


# --------------------------------------------------------------------------- dry run and the brief
def test_dry_run_prints_the_brief_and_sends_nothing(env, capsys):
    code, out = run(env, "take:j_a/1", capsys=capsys)
    assert code == 0
    assert "- s01_01: 10-14 s on the scene clock (00:00.0-00:04.0 in this file); size MS; camera slow push in" in out
    assert "The camera pushes in." in out  # the prompt text
    assert "r001, role character, image: \"Ana, red hair, green coat, full figure\"" in out
    assert "Purpose: \"Ana arrives at the hall\"" in out and "planned length 8 s" in out
    assert "FILE CHECK: take_1.mp4: duration <seconds> s, sound <yes|no>" in out
    assert "jobs/j_a/take_1.mp4 (0.0 MB) as take_1.mp4, as it is" in out
    assert "--output-format stream-json --print-timeout 10m" in out and "-p <brief>" in out
    assert "dry run: nothing sent, nothing written" in out and "blocked" not in out
    assert env.calls() == [] and not (env.p / "reviews").exists()


def test_brief_words_forbid_judgment_and_hold_no_quality_word(env):
    from film_production import fp
    L = fp.Ledger(str(env.p)).load()
    for key in ("take:j_a/1", "rung:s01/blockout", "rung:s01/previs", "rung:s01/stills", "shot:s01_01",
                "library:r001", "cast:Ana", "location:Hall"):
        item = review_run.resolve(L, key)
        sends, _ = review_run.plan_send(item, 20_000_000)
        brief = review_run.compile_brief(L, item, sends)
        assert not QUALITY.search(brief), key
        for word in ("quality judgment", "a score", "ranking", "keep, reject, redo"):
            assert word in brief, (key, word)
        assert "FILE CHECK:" in brief and "current folder" in brief


def test_guide_brief_lists_the_plan_and_leaves_out_performance(env, capsys):
    code, out = run(env, "rung:s01/blockout", capsys=capsys)
    assert code == 0 and "blockout guide video" in out
    assert "- s01_02: 14-18 s on the scene clock; size CU; camera hold" in out
    assert "do not report missing limbs, faces, acting or performance" in out


def test_previs_takes_the_plain_animatic(env, capsys):
    code, out = run(env, "rung:s01/previs", capsys=capsys)
    assert code == 0 and "as animatic_v001.mp4, as it is" in out and "burnin" not in out.split("would send:")[1]


def test_stills_send_the_panels_matched_to_shots(env, capsys):
    code, out = run(env, "rung:s01/stills", capsys=capsys)
    assert code == 0
    assert "s01_01_a.png:\n- s01_01:" in out and "s01_02_a.png:\n- s01_02:" in out
    assert "CONTACT_s01.jpg" not in out.split("would send:")[1]
    assert "FILE CHECK: s01_01_a.png: opened <yes|no>" in out
    assert "- Ana: height 1.70 m; description \"red hair, green coat\"" in out


def test_library_cast_location_and_board_briefs(env, capsys):
    code, out = run(env, "library:r001", capsys=capsys)
    assert code == 0 and "Its tags: character, ana." in out and "Ana, red hair, green coat, full figure" in out
    code, out = run(env, "cast:Ana", capsys=capsys)
    assert code == 0 and "character sheet of Ana" in out and "Shots that use it: s01_01, s01_02." in out
    code, out = run(env, "location:Hall", capsys=capsys)
    assert code == 0 and "a stone hall with tall windows" in out and "Shots that use it: s01_01." in out
    code, out = run(env, "shot:s01_01", capsys=capsys)
    assert code == 0 and "s01_01.png:\n- s01_01:" in out


@pytest.mark.parametrize("key,words", [("rung:s01/beats", "is text"), ("library:r002", "not a picture"),
                                       ("story:x", "is not one of those"), ("take:j_a/9", "no version 9"),
                                       ("take:nope/1", "no take nope"), ("rung:s01/refs", "no current version")])
def test_bad_items_are_refused_as_input(env, capsys, key, words):
    code, out = run(env, key, capsys=capsys)
    assert code == 1 and words in out


def test_file_must_belong_to_the_item(env, capsys):
    code, out = run(env, "rung:s01/stills", "--file", str(env.p / "refs/ana.png"), capsys=capsys)
    assert code == 1 and "is not a file of rung:s01/stills" in out
    code, out = run(env, "rung:s01/stills", "--file", str(env.p / "stills/s01/v001/s01_02_a.png"), capsys=capsys)
    assert code == 0 and "as s01_02_a.png" in out and "s01_01_a.png" not in out.split("would send:")[1]


def test_more_pictures_than_the_bound_is_refused(env, capsys):
    for i in range(3, 15):
        touch(env.p / f"stills/s01/v001/s01_{i:02d}_a.png")
    code, out = run(env, "rung:s01/stills", capsys=capsys)
    assert code == 0 and "has 14 pictures; one review takes at most 12" in out and "--go would be refused" in out
    code, out = run(env, "rung:s01/stills", "--go", capsys=capsys)
    assert code == 3 and env.calls() == []


def test_missing_tool_is_refused(env, capsys, monkeypatch):
    monkeypatch.setenv("FILM_REVIEW_TOOL", str(env.p / "no_agy.exe"))
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 3 and "agy command-line tool is not installed" in out and not reports(env)


# --------------------------------------------------------------------------- --go
def test_go_writes_the_report_registers_it_and_removes_the_temp_folder(env, capsys):
    code, out = run(env, "take:j_a/1", "--go", "--model", "gemini-3-pro", capsys=capsys)
    assert code == 0, out
    [call] = env.calls()
    # the temp folder held the take, the sheet and the plate of its shots, and nothing else
    assert call["files"] == [["ana_sheet.png", 200], ["hall.png", 200], ["take_1.mp4", 200]]
    assert not Path(call["cwd"]).exists()  # and is gone
    args = call["args"]
    assert args[args.index("--output-format") + 1] == "stream-json" and args[args.index("--print-timeout") + 1] == "10m"
    assert args[args.index("--model") + 1] == "gemini-3-pro"
    assert not any("dangerously" in x or x in ("-y", "--yolo") for x in args)
    brief = prompt_of(call)
    assert "Shots this version covers" in brief and brief.rstrip().endswith("before you answer.")
    [rep] = reports(env)
    assert re.fullmatch(r"take-j_a-1_\d{8}T\d{6}Z\.md", rep.name)
    assert rep.with_suffix(".log").is_file()
    text = rep.read_text(encoding="utf-8")
    assert "- item: take:j_a/1 (version 1 of take j_a (scene s01))" in text
    assert "- reviewed: jobs/j_a/take_1.mp4" in text and "sent the file as it is" in text
    assert "- model: gemini-3-pro" in text and "- read check: matches ffprobe and the tool's own record of what it opened for every file" in text
    assert "## Brief" in text and brief.strip() in text
    assert "- compared with the sheet of Ana, ana_sheet.png: cast/ana_sheet.png, sha1 " in text
    assert text.endswith("## Gemini's report\n\nFILE CHECK: take_1.mp4: duration 8.1 s, sound yes\n"
                         "FILE CHECK: ana_sheet.png: opened yes\nFILE CHECK: hall.png: opened yes\n"
                         "REPORT BODY: at 00:01.0 a woman in a green coat walks in.\n")  # unedited
    [reg] = env.fp_calls()
    assert reg[:9] == ["report", str(env.p), "add", "--item", "take:j_a/1", "--by", "gemini", "--file", str(rep)]
    assert reg[9:] == ["--of", str((env.p / "jobs/j_a/take_1.mp4").resolve()), "--model", "gemini-3-pro", "--flags",
                       str(rep.with_suffix(".flags.json"))]
    assert "report R001 registered on take:j_a/1" in out


def test_a_mismatched_file_check_marks_the_report_not_verified(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: take_1.mp4: duration 12 s, sound yes\n")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 0 and "marked not verified" in out
    text = reports(env)[0].read_text(encoding="utf-8")
    assert "- read check: not verified as having read the file (take_1.mp4: stated" in text
    monkeypatch.setenv("STUB_CHECK", " ")  # an empty value unsets it on Windows
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 0 and "no FILE CHECK line" in reports(env)[-1].read_text(encoding="utf-8")


def test_a_picture_counts_as_read_by_the_tools_own_record_and_never_by_what_the_answer_says(env, capsys, monkeypatch):
    def check():
        assert run(env, "library:r001", "--go", capsys=capsys)[0] == 0
        return re.search(r"^- read check: (.*)$", reports(env)[-1].read_text(encoding="utf-8"), re.M)[1]
    opened = "matches the tool's own record of what it opened for every file"
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: ana.png: it cannot be told (image view does not report pixel dimensions)\n")
    assert check() == opened
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: ana.png: opened no\n")
    assert check() == "not verified as having read the file (ana.png: the reviewer says it did not open it)"
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: ana.png: opened yes\n")
    monkeypatch.setenv("STUB_OPENED", "other.png")
    assert check() == "not verified as having read the file (ana.png: the tool's own record does not show that it was opened)"


def test_only_a_finished_call_that_reads_that_very_file_is_a_record_of_opening_it(tmp_path):
    run_folder = tmp_path / ("film_review_" + "0" * 32)
    touch(run_folder / "a b.png")
    here, there = str(run_folder / "a b.png"), str(tmp_path / "a b.png")

    def seen(state="DONE", tool="view_file", kind="tool", error=None, first=None, **given):
        steps = [first] * bool(first) + [{"state": state, "tool_info": {"name": tool, "parameters": given, "error": error}}]
        out = "\n".join(json.dumps({"event": "step_update", "step_update": {"step_index": 3, "step_type": kind, **s}}) for s in steps)
        return review_run.opened("a notice\n" + out + "\n{half", run_folder, ["a b.png"]) == {"a b.png"}
    uri = (run_folder / "a b.png").as_uri()
    assert "%20" in uri and all((seen(AbsolutePath=here), seen(AbsolutePath=here.replace("\\", "/")), seen(tool="read_file", Path="a b.png"),
                                 seen(AbsolutePath=uri)))
    # what it was given can stand on the call's first line only
    assert seen(first={"state": "ACTIVE", "tool_info": {"name": "view_file", "parameters": {"AbsolutePath": here}}})
    assert not any((seen(state="ACTIVE", AbsolutePath=here), seen(error={"message": "no"}, AbsolutePath=here), seen(AbsolutePath=there),
                    seen(tool="list_dir", DirectoryPath=str(run_folder)), seen(tool="list_dir", AbsolutePath=here),
                    seen(kind="agent_response", AbsolutePath=here), seen(Reason=here), seen(AbsolutePath=str(run_folder)), seen()))


def test_the_report_names_its_files_without_the_way_to_the_temp_folder(env, capsys, monkeypatch, tmp_path):
    stub = touch(tmp_path / "linked.py", """import json, os, pathlib
here = pathlib.Path(os.getcwd()) / "take_1.mp4"
said = (f"FILE CHECK: [take_1.mp4]({here.as_uri()}): duration 8.0 s, sound yes\\nFLAG | s01_01 | 00:01 | cast | in [the take]({here.as_uri()}) "
        f"it is red\\nSee {here}, `{here.as_posix()}` and {os.getcwd()}. [a link](https://x.example/a)")
print(json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": said}}))
""")
    code, out = run(env, "take:j_a/1", "--go", "--reviewer-tool", str(stub), capsys=capsys)
    [rep] = reports(env)
    text = rep.read_text(encoding="utf-8")
    assert code == 0 and "film_review_" not in text and "- read check: matches ffprobe for the reviewed file" in text
    assert text.endswith("FILE CHECK: take_1.mp4: duration 8.0 s, sound yes\nFLAG | s01_01 | 00:01 | cast | in the take it is red\n"
                         "See take_1.mp4, `take_1.mp4` and the run's folder. [a link](https://x.example/a)\n")
    assert json.loads(rep.with_suffix(".flags.json").read_text(encoding="utf-8"))["flags"][0]["text"] == "in the take it is red"
    raw = rep.with_suffix(".log").read_text(encoding="utf-8").split("stdout:")[1].split("stderr:")[0]
    assert "<run folder>/take_1.mp4" in raw and "film_review_" not in raw


def test_a_path_with_spaces_in_a_users_name_goes_whole():
    at = "film_review_" + "a1" * 16
    for given, left in ((rf"Opened C:\Users\Jo Ann\Temp\{at}\a.png now.", "Opened a.png now."), (f"in /tmp/{at}/a.png", "in a.png"),
                        (f"[a.png](file:///C:/Users/Jo%20Ann/{at}/a.png), [](file:///tmp/{at}/b.png)", "a.png, b.png"),
                        ("a film_review_note of C:/x", "a film_review_note of C:/x")):
        assert review_run.plain(given) == left


def test_a_project_named_from_this_folder_is_registered_by_its_whole_path(env, capsys, monkeypatch):
    monkeypatch.chdir(env.p.parent.parent)
    given = f"{env.p.parent.name}/{env.p.name}"
    assert review_run.main([given, "take:j_a/1"]) == 0
    assert f"report {env.p} add" in capsys.readouterr().out
    assert review_run.main([given, "take:j_a/1", "--go"]) == 0
    assert env.fp_calls()[0][:2] == ["report", str(env.p)]  # fp runs in another folder


def test_a_take_with_no_spoken_line_says_so_and_asks_for_a_sound(env, capsys):
    words = 'The plan has no spoken line here: unless words are clearly heard, write "a sound" and what kind, not words.'
    assert words in run(env, "take:j_a/1", capsys=capsys)[1]
    ledger(env, lambda d: d["scenes"][0].update(lines=[{"id": "l01", "who": "Ana", "text": "Hello.", "at_s": None, "note": "", "from": None}]))
    out = run(env, "take:j_a/1", capsys=capsys)[1]
    assert "3. Sound: speech" in out and "no spoken line" not in out


@pytest.mark.skipif(sys.platform != "win32", reason="a console window is Windows' own")
def test_no_program_a_review_starts_opens_a_window(env, capsys, monkeypatch):
    real, flags = review_run.subprocess.Popen, []

    class Popen(real):
        def __init__(self, cmd, *a, **k):
            flags.append((Path(cmd[1] if len(cmd) > 1 else cmd[0]).name, k.get("creationflags", 0)))
            super().__init__(cmd, *a, **k)
    monkeypatch.setattr(review_run.subprocess, "Popen", Popen)
    touch(env.p / "jobs/j_a/take_1.mp4", b"x" * 3000)
    assert run(env, "take:j_a/1", "--go", "--max-mb", "0.002", capsys=capsys)[0] == 0
    monkeypatch.setenv("STUB_MODE", "hang")
    assert run(env, "take:j_a/1", "--go", "--timeout", "1", capsys=capsys)[0] == 4  # and ending its tree
    assert {n for n, _ in flags} >= {"ffprobe_stub.py", "ffmpeg_stub.py", "agy_stub.py", "fp_stub.py", "PID"}, flags
    assert all(f & review_run.subprocess.CREATE_NO_WINDOW for _, f in flags), flags


def test_two_runs_never_share_a_file(env, capsys):
    assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 0
    assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 0
    names = [r.name for r in reports(env)]
    assert len(set(names)) == 2 and len(list((env.p / "reviews").glob("*.log"))) == 2


@pytest.mark.parametrize("mode,code,words", [
    ("signin", 5, "has no sign-in on this PC; the owner runs agy login once"),
    ("quota", 6, "quota is used up for now"), ("credits-low", 6, "quota is used up for now"),
    ("busy", 9, 'Gemini turned the review away for now ("resource exhausted"); try again in a few minutes'),
    ("credits-spent", 8, "used AI credits, which cost money past the plan; it gave no report"),
    ("error", 4, "gave no report (exit 1, status ERROR)"),
    ("canceled", 4, "status CANCELED"),
    ("denied", 4, "not allowed to open the file"),
])
def test_trouble_is_one_generic_sentence_and_raw_text_only_in_the_log(env, capsys, monkeypatch, mode, code, words):
    monkeypatch.setenv("STUB_MODE", mode)
    got, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert got == code and words in out
    for raw in ("authentication required", "RESOURCE_EXHAUSTED", "read_file", "internal", "x.example", "HTTP 429"):
        assert raw not in out
    assert not reports(env) and env.fp_calls() == []
    [log] = list((env.p / "reviews").glob("*.log"))
    assert "stdout:" in log.read_text(encoding="utf-8")
    assert not Path(env.calls()[0]["cwd"]).exists()


@pytest.mark.parametrize("said, why", [
    ("Error 429: too many requests", "turned"), ("rate limit reached", "turned"), ("RESOURCE_EXHAUSTED", "turned"),
    ("Quota exceeded for quota metric 'requests' per minute", "turned"), ("429: you have reached your weekly limit", "quota"),
    ("quota exceeded", "quota"), ("the daily quota is used up", "quota"), ("credits balance is too low", "quota"),
    ("authentication required", "signin"), ("internal", "failed")])
def test_a_limit_of_the_moment_is_not_a_used_up_plan(said, why):
    assert review_run.trouble(said) == why


@pytest.mark.parametrize("answer, code", [
    ({"status": "CANCELED", "response": "The poster on the wall reads: import quota lifted, authentication required."}, 4),
    ({"status": "ERROR", "response": "daily quota", "error": "429 Too Many Requests: slow down"}, 9)])
def test_what_the_answer_says_is_never_taken_for_the_tools_refusal(env, capsys, monkeypatch, tmp_path, answer, code):
    stub = touch(tmp_path / "said.py", f"import json, sys\nprint(json.dumps({answer!r})); sys.exit(1)\n")
    got, out = run(env, "take:j_a/1", "--go", "--reviewer-tool", str(stub), capsys=capsys)
    assert got == code, out


def test_a_library_entry_with_no_file_yet_is_refused_by_name(env, capsys):
    f = env.p / "production.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    d["library"].append({"id": "r777", "kind": "image", "tags": [], "about": "a lamp"})
    f.write_text(json.dumps(d), encoding="utf-8")
    code, out = run(env, "library:r777", capsys=capsys)
    assert code == 1 and "library r777 has no file yet" in out and "would send" not in out


def test_the_tool_gets_no_credits_no_api_key_and_no_paid_login(env, capsys, monkeypatch):
    names = ("AGY_ADC_AUTH", "AGY_LLM_GATEWAY_URL", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT", "GEMINI_API_KEY",
             "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "CLOUD_CODE_URL", "SOME_NEW_VARIABLE")
    for n in names:
        monkeypatch.setenv(n, "1")
    assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 0
    [call] = env.calls()
    given = json.loads(call["args"][call["args"].index("--settings") + 1])
    # whatever the owner's own mode is ("always-proceed"), an action no rule names has to be asked for, and nobody is there
    assert given == {**gemini_tool.PINNED, "toolPermission": "request-review", "permissions": gemini_tool.denied(but=("read_file",))}
    assert given["useG1Credits"] is False
    assert {"--no-server", "--disable-slash-commands"} <= set(call["args"]) and not [x for x in call["args"] if "dangerously" in x]
    got = {k.upper() for k in call["env"]}
    assert not got & set(names) and "PATH" in got
    given = {**dict.fromkeys(names, "1"), "Path": "x", "UserProfile": "y", "STUB_MODE": "ok"}
    assert set(review_run.environment(given)) == {"Path", "UserProfile"}
    assert set(review_run.environment(given, stand_in=True)) == {"Path", "UserProfile", "STUB_MODE"}


def test_nothing_is_sent_while_paid_credits_are_on_or_unknown(env, capsys, monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    kept = touch(home / ".gemini/config/config.json", '{"userSettings": {"useAiCredits": true}}')
    code, out = run(env, "take:j_a/1", capsys=capsys)
    assert code == 0 and "blocked: " in out and "~/.gemini/config/config.json has them on" in out and "would be refused" in out
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 3 and "~/.gemini/config/config.json has them on" in out and env.calls() == [] and not reports(env)
    touch(kept, "{half")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 3 and "cannot be read" in out and env.calls() == []
    touch(kept, "{}")
    said = iter([None, "it was turned on meanwhile"])  # between the check and the start
    monkeypatch.setattr(gemini_tool, "credits_refusal", lambda: next(said))
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 3 and "refused: it was turned on meanwhile; nothing was sent" in out and env.calls() == [] and not reports(env)


def test_a_report_that_cost_credits_is_kept_and_the_run_says_so(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_MODE", "credits")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 8 and out.splitlines()[-1].startswith("credits: ") and "the report is kept" in out
    assert len(reports(env)) == 1 and len(env.fp_calls()) == 1


@pytest.mark.parametrize("notice, code", [("Falling back to AI credits", 8), ("Overage billing is active", 8), ("You can continue with AI credits", 0),
                                          ("AI credits used: 0", 0), ("used the end credits of the film", 0)])
def test_a_notice_that_credits_are_in_use_keeps_the_report_and_says_so(env, capsys, monkeypatch, notice, code):
    monkeypatch.setenv("STUB_MODE", "denied")  # an answer, with this on stderr
    monkeypatch.setenv("STUB_DENIED", notice + "\n")
    got, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert got == code and len(reports(env)) == 1 and len(env.fp_calls()) == 1
    assert ("used AI credits, which cost money past the plan; the report is kept" in out) is (code == 8)


@pytest.mark.parametrize("fields, err, spent", [
    ({"usage": {"credits": 2}}, "", True), ({"credit_cost": 1.5}, "", True), ({"use_ai_credits": True}, "", True),
    ({"credit_usage": {"items": [{"amount": "4"}]}}, "", True), ({}, "AI credits are on, so the model keeps running", True),
    ({"usage": {"credits": 0}}, "", False), ({"use_ai_credits": False}, "", False), ({"remaining_credits": 50}, "", False),
    ({"credit_usage": {"available_credits": 50}}, "", False), ({"usage": {"tokens": 900}}, "", False),
    ({"response": "At 00:07 the end credits roll; she used AI credits."}, "", False)])
def test_what_counts_as_the_tool_reporting_credit_use(fields, err, spent):
    out = json.dumps({"status": "SUCCESS", "response": "x", **fields})
    assert review_run.credits_used(out, err) is spent
    assert review_run.credits_used(json.dumps({"event": "result", "result": json.loads(out)}), err) is spent


def test_what_an_opened_file_says_of_credits_is_not_the_tools_own_word():
    step = {"step_type": "tool", "state": "DONE", "tool_info": {"name": "view_file", "output": "You used 3 AI credits"}}
    assert review_run.credits_used(json.dumps({"event": "step_update", "step_update": step}), "") is False
    assert review_run.credits_used(json.dumps({"event": "step_update", "step_update": {**step, "credits_used": 3}}), "") is True


def test_a_batch_file_in_place_of_the_tool_is_never_run(env, capsys):
    bat = touch(env.agy.with_name("agy.cmd"), "@echo off\n")
    code, out = run(env, "take:j_a/1", "--reviewer-tool", str(bat), "--go", capsys=capsys)
    assert code == 3 and "batch file" in out and env.calls() == [] and not reports(env)


def test_a_hang_is_stopped_at_the_timeout(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_MODE", "hang")
    t0 = time.monotonic()
    code, out = run(env, "take:j_a/1", "--go", "--timeout", "2", capsys=capsys)
    assert code == 4 and "did not answer within 2 s" in out
    assert time.monotonic() - t0 < 30
    assert not Path(env.calls()[0]["cwd"]).exists()


def test_over_the_cap_sends_a_720p_proxy_with_sound(env, capsys, monkeypatch):
    code, out = run(env, "take:j_a/1", "--go", "--max-mb", "0.0001", capsys=capsys)  # cap 100 bytes; file 200
    assert code == 0, out
    ff, *pictures = env.ffmpeg_calls()
    assert "scale=-2:'min(720,ih)'" in ff and "-c:a aac" in ff and len(pictures) == 2
    assert env.calls()[0]["files"] == [["ana_sheet.jpg", 10], ["hall.jpg", 10], ["take_1.mp4", 10]]
    text = reports(env)[0].read_text(encoding="utf-8")
    assert "sent a 720p proxy (1 KB, sound kept; the file is 1 KB, over the 0.0 MB cap)" in text


def test_a_proxy_still_over_the_cap_is_refused(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_PROXY_BYTES", "500")
    code, out = run(env, "take:j_a/1", "--go", "--max-mb", "0.0001", capsys=capsys)
    assert code == 3 and "even with proxies" in out and env.calls() == [] and not reports(env)


def test_not_registered_keeps_the_report(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_FP_EXIT", "1")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 7 and "not registered: the report is written; register it with" in out
    assert len(reports(env)) == 1


def test_a_folder_item_registers_the_folder(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_CHECK", " ")  # an empty value unsets it on Windows
    code, out = run(env, "rung:s01/stills", "--go", capsys=capsys)
    assert code == 0
    assert [n for n, _ in env.calls()[0]["files"]] == ["s01_01_a.png", "s01_02_a.png"]
    reg = env.fp_calls()[0]
    assert reg[reg.index("--of") + 1] == str((env.p / "stills/s01/v001").resolve())


def test_registration_through_the_real_fp(env, capsys, monkeypatch):
    monkeypatch.delenv("FILM_FP")  # the real fp.py writes the report entry into the temp ledger
    code, out = run(env, "take:j_a/1", "--go", "--model", "gemini-3-pro", capsys=capsys)
    assert code == 0, out
    [rep] = read_world(env.p)["reports"]
    assert (rep["item"], rep["by"], rep["model"], rep["of"]) == ("take:j_a/1", "gemini", "gemini-3-pro",
                                                                 "jobs/j_a/take_1.mp4")
    assert rep["path"] == "reviews/" + reports(env)[0].name


# --------------------------------------------------------------------------- what goes with a take (E37)
def ledger(e, change) -> None:
    f = e.p / "production.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    change(data)
    f.write_text(json.dumps(data), encoding="utf-8")


def sent_lines(out: str) -> list[str]:
    return out.rsplit("would send:\n", 1)[1].split("command (")[0].splitlines()


def test_a_take_goes_with_its_sheets_plates_and_shot_list(env, capsys):
    code, out = run(env, "take:j_a/1", capsys=capsys)
    assert code == 0 and sent_lines(out) == [
        "  jobs/j_a/take_1.mp4 (0.0 MB) as take_1.mp4, as it is",
        "  cast/ana_sheet.png (0.0 MB) as ana_sheet.png, as it is; the sheet of Ana",
        "  plates/hall.png (0.0 MB) as hall.png, as it is; the plate of Hall"]
    assert "- s01_01: 10-14 s on the scene clock" in out and "- s01_02: 14-18 s on the scene clock" in out
    assert "- ana_sheet.png: the sheet of Ana\n- hall.png: the plate of Hall\n" in out
    assert "The file to review is in the current folder: take_1.mp4, with the pictures to compare it with: " \
           "ana_sheet.png, hall.png. Open each one" in out
    assert "FILE CHECK: ana_sheet.png: opened <yes|no>" in out


def test_who_has_no_picture_is_named_and_a_picture_the_job_sends_stands_in(env, capsys):
    def change(d):
        d["bible"]["cast"]["Ana"]["sheet"] = "cast/gone.png"  # the job sends r001, a picture of Ana
        d["bible"]["cast"]["Bo"] = {"about": "a tall man"}
        d["bible"]["locations"]["Hall"]["plate"] = "plates/gone.png"
        d["scenes"][0]["shots"][1]["cast"] = ["Ana", "Bo"]
    ledger(env, change)
    code, out = run(env, "take:j_a/1", capsys=capsys)
    assert code == 0 and sent_lines(out)[1:] == [
        "  refs/ana.png (0.0 MB) as ana.png, as it is; a picture of Ana the take sends", "  not sent: Bo has no sheet yet",
        "  not sent: the plate of Hall is not a picture on this PC"]
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 0 and "- not sent: Bo has no sheet yet" in reports(env)[0].read_text(encoding="utf-8")


def test_a_take_with_no_shots_goes_alone_and_one_picture_of_two_goes_once(env, capsys):
    ledger(env, lambda d: d["bible"]["locations"]["Hall"].update(plate="cast/ana_sheet.png"))
    assert sent_lines(run(env, "take:j_a/1", capsys=capsys)[1])[1:] == [
        "  cast/ana_sheet.png (0.0 MB) as ana_sheet.png, as it is; the sheet of Ana, the plate of Hall"]
    ledger(env, lambda d: d["scenes"][0]["jobs"][0].update(shots=[]))
    assert len(sent_lines(run(env, "take:j_a/1", capsys=capsys)[1])) == 1


def test_pictures_never_block_a_review(env, capsys, monkeypatch):
    # the take fits alone: its pictures go as smaller copies, and so does the take when little room is left
    code, out = run(env, "take:j_a/1", "--go", "--max-mb", "0.0005", capsys=capsys)  # 500 bytes for 3 files of 200
    assert code == 0 and "to fit the 0.0 MB cap with the rest" in out, out
    assert env.calls()[-1]["files"] == [["ana_sheet.jpg", 10], ["hall.jpg", 10], ["take_1.mp4", 10]]
    # without ffmpeg what does not fit is left out, and said
    monkeypatch.delenv("FILM_FFMPEG")
    monkeypatch.setattr(review_run.shutil, "which", lambda name, *a, **k: None)
    code, out = run(env, "take:j_a/1", "--max-mb", "0.0005", capsys=capsys)
    assert code == 0 and "blocked" not in out and "hall.png, the plate of Hall: it does not fit in the 0.0 MB cap" in out
    assert [x.split(" as ")[1].split(",")[0] for x in sent_lines(out) if " as " in x] == ["take_1.mp4", "ana_sheet.png"]


def test_more_pictures_than_the_bound_are_left_out_by_name(env, capsys):
    def change(d):
        for i in range(14):
            touch(env.p / f"cast/x{i:02d}.png", bytes([i]) * 50)
            d["bible"]["cast"][f"X{i:02d}"] = {"sheet": f"cast/x{i:02d}.png"}
        d["scenes"][0]["shots"][0]["cast"] = [f"X{i:02d}" for i in range(14)]
        d["scenes"][0]["shots"][1]["cast"] = []
    ledger(env, change)
    lines = sent_lines(run(env, "take:j_a/1", capsys=capsys)[1])
    assert len([x for x in lines if " as " in x and "not sent" not in x]) == 13
    assert lines[-3:] == [f"  not sent: {w}: one review takes at most 12 pictures"
                          for w in ("x12.png, the sheet of X12", "x13.png, the sheet of X13", "hall.png, the plate of Hall")]


def test_everyone_and_every_place_goes_once_before_a_second_picture_of_anyone(env, capsys):
    for i in range(14):
        touch(env.p / f"cast/ana/a{i:02d}.png")
    ledger(env, lambda d: d["bible"]["cast"]["Ana"].update(sheet="cast/ana"))
    lines = sent_lines(run(env, "take:j_a/1", capsys=capsys)[1])
    assert [x.split(" as ")[1].split(",")[0] for x in lines if " as " in x] == [
        "take_1.mp4", "a00.png", "hall.png", *(f"a{i:02d}.png" for i in range(1, 11))]
    assert lines[13:] == [f"  not sent: a{i}.png, the sheet of Ana: one review takes at most 12 pictures" for i in (11, 12, 13)]


@pytest.mark.parametrize("fail, extra, files, why", [
    ("hall", {}, [["ana_sheet.jpg", 10], ["take_1.mp4", 10]], "hall.png, the plate of Hall: a smaller copy of it could not be made"),
    # the take was made smaller only to make room for its pictures: it goes as it is, with what still fits beside it
    ("take_1", {"STUB_PROXY_BYTES": "200"}, [["ana_sheet.jpg", 200], ["take_1.mp4", 200]],
     "hall.png, the plate of Hall: it does not fit in the 0.0 MB cap")])
def test_a_picture_that_cannot_go_is_named_and_the_review_runs(env, capsys, monkeypatch, fail, extra, files, why):
    monkeypatch.setenv("STUB_FFMPEG_FAIL", fail)
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    code, out = run(env, "take:j_a/1", "--go", "--max-mb", "0.0005", capsys=capsys)
    assert code == 0 and f"  not sent: {why}\n" in out, out
    [call] = env.calls()
    assert call["files"] == files and "hall." not in prompt_of(call)  # nor does the request speak of it
    text = reports(env)[0].read_text(encoding="utf-8")
    assert f"- not sent: {why}\n" in text and "hall.jpg" not in text


def test_a_take_that_cannot_be_made_smaller_still_stops_the_review(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_FFMPEG_FAIL", "take_1")
    code, out = run(env, "take:j_a/1", "--go", "--max-mb", "0.0001", capsys=capsys)
    assert code == 4 and "the 720p proxy of take_1.mp4 could not be made" in out and env.calls() == []


@pytest.mark.parametrize("notice, check, code", [
    ("notice: read_file hall.png was denied", None, 0),
    ("notice: read_file take_1.mp4 was denied", None, 4), ("notice: read_file /x/ana_hall.png was denied", None, 4),
    ("notice: tool read_file was denied", "FILE CHECK: take_1.mp4: duration 8.1 s, sound yes\nFILE CHECK: ana_sheet.png: 1280x720\n", 0),
    ("notice: tool read_file was denied", "FILE CHECK: ana_sheet.png: 1280x720\n", 4)])
def test_a_picture_the_reviewer_was_denied_does_not_lose_the_report(env, capsys, monkeypatch, notice, check, code):
    monkeypatch.setenv("STUB_MODE", "denied")
    monkeypatch.setenv("STUB_DENIED", notice + "\n")
    if check:
        monkeypatch.setenv("STUB_OPENED", "take_1.mp4,ana_sheet.png")
        monkeypatch.setenv("STUB_CHECK", check)
    got, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert got == code, out
    assert ["not confirmed as opened: the plate of Hall\n" in r.read_text(encoding="utf-8") for r in reports(env)] == [True] * (code == 0)


def test_a_shot_with_no_time_leaves_the_files_clock_unsaid(env, capsys):
    assert "(00:00.0-00:04.0 in this file)" in run(env, "take:j_a/1", capsys=capsys)[1]
    ledger(env, lambda d: d["scenes"][0]["shots"][0].update(range_s=None))  # where the second starts is not known either
    out = run(env, "take:j_a/1", capsys=capsys)[1]
    assert "in this file)" not in out and "the file's clock starts" not in out and "- s01_02: 14-18 s on the scene clock" in out


def test_half_a_character_pair_in_the_answer_does_not_lose_the_report(env, capsys, monkeypatch):
    assert review_run.parse_answer(json.dumps({"status": "SUCCESS", "response": "a" + chr(0xD83D)}))[0] == "a?"


def test_what_was_shown_is_what_is_sent_or_nothing_is(env, capsys):
    def mark():
        return re.search(r"^expect: ([0-9a-f]{12})$", run(env, "take:j_a/1", capsys=capsys)[1], re.M).group(1)
    first = mark()
    assert first == mark()
    touch(env.p / "cast/ana_sheet.png", b"y" * 200)  # another sheet since the panel was read
    code, out = run(env, "take:j_a/1", "--go", "--expect", first, capsys=capsys)
    assert code == 3 and "changed since it was shown" in out and env.calls() == [] and not (env.p / "reviews").exists()
    second = mark()
    ledger(env, lambda d: d["scenes"][0]["shots"][0].update(action="Ana runs in"))
    assert run(env, "take:j_a/1", "--go", "--expect", second, capsys=capsys)[0] == 3  # the shot list changed
    assert run(env, "take:j_a/1", "--go", "--expect", mark(), capsys=capsys)[0] == 0


def test_a_sheet_not_confirmed_as_opened_is_said_and_the_take_stays_verified(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_OPENED", "take_1.mp4,hall.png")  # though its answer says it opened the sheet too
    assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 0
    assert "- read check: matches ffprobe for the reviewed file; not confirmed as opened: the sheet of Ana\n" in \
        reports(env)[0].read_text(encoding="utf-8")


# --------------------------------------------------------------------------- a desk Claude turn
@pytest.mark.parametrize("review_flag", [None, "1"])  # FILM_DESK_REVIEW has no effect: no exception exists
def test_a_panel_turn_never_uploads_and_is_refused_before_anything_is_read(env, capsys, monkeypatch, review_flag):
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    if review_flag is not None:
        monkeypatch.setenv("FILM_DESK_REVIEW", review_flag)
    code = review_run.main([str(env.p / "no_such_project"), "take:j_a/1", "--go"])  # no ledger: never read
    out = capsys.readouterr().out
    assert code == 3
    assert out == ("refused: a review is started by the director, from the item's Review with Gemini button; "
                   "nothing was sent\n")
    assert env.calls() == [] and not (env.p / "reviews").exists()
    code, out = run(env, "take:j_a/1", capsys=capsys)  # the dry run is always allowed
    assert code == 0 and "dry run: nothing sent" in out and env.calls() == []


def test_an_empty_panel_variable_still_marks_a_panel_turn(env, capsys, monkeypatch):
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 3 and "Review with Gemini button" in out and env.calls() == []


def test_abbreviated_options_are_not_accepted(env, capsys):
    with pytest.raises(SystemExit) as e:
        review_run.main([str(env.p), "take:j_a/1", "--g"])
    capsys.readouterr()
    assert e.value.code == 2 and env.calls() == [] and not (env.p / "reviews").exists()


def test_outside_a_panel_turn_go_needs_no_flag(env, capsys, monkeypatch):
    monkeypatch.setenv("FILM_DESK_REVIEW", "1")  # no effect outside a panel either
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 0, out
    assert len(env.calls()) == 1 and len(reports(env)) == 1


# --------------------------------------------------------------------------- --brief arc
def test_arc_brief_dry_run(env, capsys):
    code, out = run(env, "library:r003", "--brief", "arc", capsys=capsys)
    assert code == 0, out
    assert "brief (arc):" in out and "to be read as a story" in out
    for words in ("1. What happens, in order", "2. The turn", "3. Shots: the number of shots",
                  "4. Words that carry the story", "5. The ending", "6. Total length in seconds",
                  "FILE CHECK: clip.mp4: duration <seconds> s, sound <yes|no>", "quality judgment", "ranking"):
        assert words in out, words
    brief = out.split("brief (arc):")[1].split("would send:")[0]
    assert not QUALITY.search(brief) and env.calls() == []


def test_arc_go_registers_and_names_the_brief(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: clip.mp4: duration 8.0 s, sound yes\n")
    code, out = run(env, "library:r003", "--brief", "arc", "--go", capsys=capsys)
    assert code == 0, out
    text = reports(env)[0].read_text(encoding="utf-8")
    head = text.split("## Brief")[0]
    assert "- brief: arc" in head and "- reviewed: refs/clip.mp4" in head
    assert env.calls()[0]["cwd"] not in head  # the temp folder is never presented as the reviewed file
    reg = env.fp_calls()[0]
    assert reg[reg.index("--item") + 1] == "library:r003"
    assert reg[reg.index("--of") + 1] == str((env.p / "refs/clip.mp4").resolve())


@pytest.mark.parametrize("key", ["take:j_a/1", "library:r001", "rung:s01/blockout", "cast:Ana"])
def test_arc_is_refused_for_anything_but_a_library_video(env, capsys, key):
    code, out = run(env, key, "--brief", "arc", "--go", capsys=capsys)
    assert code == 1 and "--brief arc reads one video from the library" in out and env.calls() == []


def test_default_brief_is_review(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: clip.mp4: duration 8.0 s, sound yes\n")
    assert run(env, "library:r003", "--go", capsys=capsys)[0] == 0
    assert "- brief: review" in reports(env)[0].read_text(encoding="utf-8")


# --------------------------------------------------------------------------- --brief describe
@pytest.mark.parametrize("key, own", [("cast:Ana", "Ana"), ("location:Hall", "tall windows"), ("library:r001", "red hair")])
def test_a_picture_is_described_without_the_words_it_has_now(env, capsys, key, own):
    code, out = run(env, key, "--brief", "describe", capsys=capsys)
    assert code == 0 and "blocked" not in out, out
    brief = out.split("brief (describe):")[1].split("would send:")[0]
    assert "DESCRIPTION | <the description>" in brief and "FLAG |" not in brief and "--flags" not in out
    assert own not in brief.replace("ana_sheet.png", "").replace("ana.png", "") and not QUALITY.search(brief)
    assert "no name of a person" in brief and env.calls() == []


def test_a_description_is_registered_as_one(env, capsys, monkeypatch):
    assert run(env, "location:Hall", "--brief", "describe", "--go", capsys=capsys)[0] == 0
    assert "- brief: describe" in reports(env)[0].read_text(encoding="utf-8").split("## Brief")[0]
    [call] = env.fp_calls()
    assert call[call.index("--item") + 1] == "location:Hall" and call[call.index("--brief") + 1] == "describe" and len(env.calls()[0]["files"]) == 1


@pytest.mark.parametrize("key", ["take:j_a/1", "library:r003", "rung:s01/blockout", "shot:s01_01"])
def test_only_a_picture_of_the_cast_the_places_or_the_library_is_described(env, capsys, key):
    code, out = run(env, key, "--brief", "describe", "--go", capsys=capsys)
    assert code == 1 and "--brief describe reads one picture" in out and env.calls() == []


# --------------------------------------------------------------------------- what an ended run left; a review nobody pressed
def test_what_a_killed_review_left_is_removed_at_the_next_start_and_a_going_ones_is_not(env, capsys, monkeypatch, tmp_path):
    A, B = "a" * 32, "b" * 32
    temp = tmp_path / "temp"
    left, joined = touch(temp / f"film_review_{A}/cut.mp4").parent, touch(temp / f"film_review_{A}_join/part_000.mov").parent
    touch(temp / f"film_review_{A}.lock", "")
    going, other = touch(temp / f"film_review_{B}/cut.mp4").parent, touch(temp / "someone_elses/cut.mp4")
    monkeypatch.setattr(review_run.tempfile, "tempdir", str(temp))
    held = review_run.fp.FileLock(temp / f"film_review_{B}.lock")
    assert held.acquire(0)
    try:
        assert run(env, "take:j_a/1", capsys=capsys)[0] == 0 and left.exists()  # a dry run writes and removes nothing
        assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 0
    finally:
        held.release()
    assert not left.exists() and not joined.exists() and going.exists() and other.exists()
    assert sorted(x.name for x in temp.iterdir()) == [f"film_review_{B}", f"film_review_{B}.lock", "someone_elses"]


def test_a_prompt_file_changed_since_it_was_registered_is_not_in_an_arrivals_request(env, capsys):
    d = read_world(env.p)
    job = d["scenes"][0]["jobs"][0]
    f = env.p / job["prompt"]["versions"][-1]["path"]
    for t in job["takes"]:
        t["sha1"] = review_run.fp.facts(env.p / t["path"])[0]
    job["prompt"]["versions"][-1]["sha1"] = review_run.fp.facts(f)[0]
    (env.p / "production.json").write_text(json.dumps(d), encoding="utf-8")
    words = f.read_text(encoding="utf-8").split("\n")[0]
    assert words in run(env, "take:j_a/1", "--arrival", "f01", capsys=capsys)[1]
    f.write_text(words + " and something private", encoding="utf-8")
    out = run(env, "take:j_a/1", "--arrival", "f01", capsys=capsys)[1]
    assert "private" not in out and "its text is left out" in out and "blocked" not in out
    assert "private" in run(env, "take:j_a/1", capsys=capsys)[1]  # a press shows the whole request before it goes
    code, out = run(env, "take:j_a/1", "--arrival", "f01", "--file", "jobs/j_a/take_1.mp4", capsys=capsys)
    assert code == 1 and "--file does not go with it" in out


KEY = "AIza" + "aB3d_" * 7  # invented, in a key's form


def test_a_prompt_that_no_gemini_turn_would_be_given_refuses_the_review(env, capsys, tmp_path):
    import os
    prompt = lambda path: ledger(env, lambda d: d["scenes"][0]["jobs"][0]["prompt"]["versions"][0].update(path=path))  # noqa: E731
    touch(env.p / "google.key", KEY)
    away = touch(tmp_path / "elsewhere/words.txt", "A door opens, quietly.")
    os.link(away, env.p / "jobs/j_a/linked.txt")
    touch(env.p / "jobs/j_a/long.txt", "A door. " * 3000 + KEY)  # past what is quoted of it
    for path, why in (("google.key", "holds what reads as a key"), ("jobs/j_a/linked.txt", "a hard link"),
                      (away.as_posix(), "lies outside this world"), ("jobs/j_a/long.txt", "holds what reads as a key")):
        prompt(path)
        for more in ([], ["--go"]):
            code, out = run(env, "take:j_a/1", *more, capsys=capsys)
            assert code == (3 if more else 0) and re.search(rf"blocked: the prompt of take j_a .*{why}", out), (path, out)
            assert KEY not in out and "quietly" not in out
    assert env.calls() == []
    prompt("jobs/j_a/prompt.txt")
    assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 0 and len(env.calls()) == 1


@pytest.mark.parametrize("item, change, named", [
    ("take:j_a/1", lambda d: d["scenes"][0]["shots"][0].update(action=f"she types {KEY}"), "the action of shot s01_01"),
    ("take:j_a/1", lambda d: d["library"][0].update(about=KEY), "the description of library entry r001"),
    ("rung:s01/blockout", lambda d: d["scenes"][0].update(purpose=KEY), "the purpose of scene s01"),
    ("rung:s01/stills", lambda d: d["bible"]["locations"]["Hall"].update(about=KEY), "the description of place Hall"),
    ("cast:Ana", lambda d: d["bible"]["cast"]["Ana"].update(about="q7Zp4kWd9xLm2vRt" * 2), "the description of cast member Ana"),  # little else than one string
    ("cast:Ana", lambda d: d["scenes"][0]["shots"][0].update(cast=["Ana", KEY]), None),  # a word that this request does not hold
    (f"cast:{KEY}", lambda d: d["bible"]["cast"].update({KEY: d["bible"]["cast"]["Ana"]}), "the name of a cast member"),
    ("library:r003", lambda d: d["library"][2].update(tags=[KEY]), "the tags of library entry r003")])
def test_words_of_the_ledger_that_read_as_a_key_refuse_the_review_and_are_named(env, capsys, item, change, named):
    ledger(env, change)
    code, out = run(env, item, "--go", capsys=capsys)
    assert code == (3 if named else 0) and (named is None or f"blocked: {named} holds what reads as a key" in out), out
    if named and KEY not in item:
        assert KEY not in out and "q7Zp" not in out
    assert len(env.calls()) == (0 if named else 1)


def test_the_tools_own_hooks_refuse_a_review_and_its_rules_are_listed(env, capsys, monkeypatch, tmp_path):
    for k in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(k, str(tmp_path / "home"))
    rules = touch(tmp_path / "home/.gemini/GEMINI.md", "be brief")
    code, out = run(env, "take:j_a/1", capsys=capsys)
    assert code == 0 and "  sent too: the Gemini tool's own rules, ~/.gemini/GEMINI.md\n" in out and "blocked" not in out
    mark = out.split("expect: ")[1].split()[0]
    assert run(env, "take:j_a/1", "--go", "--expect", mark, capsys=capsys)[0] == 0
    assert "- sent too: the Gemini tool's own rules, ~/.gemini/GEMINI.md\n" in reports(env)[0].read_text(encoding="utf-8")
    rules.unlink()
    assert run(env, "take:j_a/1", "--go", "--expect", mark, capsys=capsys)[0] == 3  # not what was listed
    hooks = touch(tmp_path / "home/.gemini/config/hooks.json", "{}")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 3 and "~/.gemini/config/hooks.json" in out and len(env.calls()) == 1
    hooks.unlink()
    real = review_run.put
    monkeypatch.setattr(review_run, "put", lambda *a: (touch(hooks, "{}"), real(*a))[1])  # it comes while the files are made ready
    assert run(env, "take:j_a/1", "--go", capsys=capsys)[0] == 3 and len(env.calls()) == 1


def test_a_file_that_was_refused_does_not_hide_a_notice_of_paid_credits(env, capsys, monkeypatch):
    monkeypatch.setenv("STUB_MODE", "denied")
    monkeypatch.setenv("STUB_DENIED", "notice: read_file take_1.mp4 was denied\nFalling back to AI credits\n")
    code, out = run(env, "take:j_a/1", "--go", capsys=capsys)
    assert code == 8 and "used AI credits" in out and "not allowed to open the file" in out and reports(env) == []


# --------------------------------------------------------------------------- --brief layout
def laid_ready(env, sha1=None):
    """What the 3D Blockout page leaves of a clip that was chosen there (clip_layout.prepared)."""
    folder = env.p / "blockout3d/_clips/r003"
    folder.mkdir(parents=True)
    stills = [[f"r003_x_shot{n}_{k}.jpg" for k in range(1, 7)] for n in range(1, 9)]
    for name in sum(stills, []):
        (folder / name).write_bytes(name.encode())
    it = {"sha1": sha1 or review_run.fp.facts(env.p / "refs/clip.mp4")[0], "frames": [0.0], "length": 8.0, "aspect": 1.7778, "found": [], "bounds": list(range(9)), "stills": stills,
          "moments": [[[n + k / 10] * 3 for k in range(6)] for n in range(8)]}
    (folder / "clip.json").write_text(json.dumps(it), encoding="utf-8")


def test_layout_sends_the_clip_with_every_still_of_its_shots(env, capsys, monkeypatch):
    laid_ready(env)
    code, out = run(env, "library:r003", "--brief", "layout", capsys=capsys)
    assert code == 0 and "blocked:" not in out and "not sent:" not in out and env.calls() == [], out
    brief = out.split("brief (layout):")[1].split("would send:")[0]
    assert "- shot 8: 7.00 to 8.00 s of the video. Its pictures: 1 at 7.000 s, r003_x_shot8_1.jpg; 2 at 7.100 s (it changes into it from 7.100 to 7.100 s), " in brief and "review" not in brief.split("The files to review")[0] and not QUALITY.search(brief)
    assert len(re.findall(r"picture \d of shot", out)) == 48 and "picture 6 of shot 8" in out
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: clip.mp4: duration 8.0 s, sound yes\n")
    code, out = run(env, "library:r003", "--brief", "layout", "--go", capsys=capsys)
    assert code == 0, out
    assert len(env.calls()[0]["files"]) == 49
    head = reports(env)[0].read_text(encoding="utf-8").split("## Brief")[0]
    assert "- brief: layout" in head and "- reviewed: refs/clip.mp4" in head and "matches ffprobe" in head
    assert env.fp_calls()[0][-2:] == ["--brief", "layout"]


def test_layout_is_refused_before_its_shots_are_laid_out_and_for_anything_but_a_library_video(env, capsys):
    for sha1 in (None, "0" * 40):
        if sha1:
            laid_ready(env, sha1)  # of the file that was there before
        code, out = run(env, "library:r003", "--brief", "layout", "--go", capsys=capsys)
        assert code == 1 and "choose it on the 3D Blockout page first" in out and env.calls() == []
    code, out = run(env, "take:j_a/1", "--brief", "layout", "--go", capsys=capsys)
    assert code == 1 and "--brief layout reads one video from the library" in out


def test_a_picture_the_take_sends_for_its_framing_stands_in_for_nobody(env, capsys):
    def change(d):
        d["bible"]["cast"]["Ana"]["sheet"] = "cast/gone.png"
        next(j for j in d["scenes"][0]["jobs"] if j["id"] == "j_a")["refs"][0]["role"] = "framing"  # r001, a picture of Ana
    ledger(env, change)
    code, out = run(env, "take:j_a/1", capsys=capsys)
    assert code == 0 and "a picture of Ana the take sends" not in out and "  not sent: the sheet of Ana is not a picture on this PC" in sent_lines(out)
