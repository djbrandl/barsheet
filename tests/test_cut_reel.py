"""Tests for the whole cut as one review (cut_reel.py, review_run.py film:<fid>): what stands where, the file joined for it
and deleted after it, and the time each shot was seen. Stand-ins for agy, ffprobe and fp; the real ffmpeg joins only clips
it made itself, in the temp folder. Nothing is sent.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test_film_desk import server
from test_review_run import env, prompt_of, reports, run, touch  # noqa: F401  (env is a fixture)

from film_production import cut_reel, fp, review_flags, review_run
from film_production.core import cuts


def film_of(p, change=lambda d: None):
    """The world of test_review_run as a film of two scenes: s01 (10-18 s planned from 10) and s02, with a sound."""
    f = p / "production.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    sc = d["scenes"][0]
    sc["track"] = "direct"
    sc["shots"][0]["range_s"], sc["shots"][1]["range_s"] = [0, 4], [4, 8]
    sc["jobs"][0].update(grade="final")
    sc["jobs"][0]["takes"][0]["verdict"] = "approved"
    touch(p / "audio/line.wav")
    sc["lines"] = [{"id": "l01", "who": "Ana", "text": "Who is there?"}]
    sc["audio"] = [{"id": "a01", "kind": "voice", "path": "audio/line.wav", "label": "her line", "at_s": 1, "in_s": 0,
                    "gain_db": -3, "mute": False, "made_from": {"line": "l01"}}]
    touch(p / "jobs/j_b/take_1.mp4")
    shot = {"id": "s02_01", "range_s": [1, 3], "size": "WS", "cast": [], "action": "The hall is empty",
            "artifacts": sc["shots"][1]["artifacts"]}
    d["scenes"].append({**sc, "id": "s02", "name": "After", "order": 2, "shots": [shot, {**shot, "id": "s02_02", "range_s": [3, 5]}],
                        "audio": [], "lines": [], "jobs": [{**sc["jobs"][0], "id": "j_b", "shots": ["s02_01"], "refs": [], "takes": [
                            {"n": 1, "path": "jobs/j_b/take_1.mp4", "verdict": "approved", "sha1": "1", "bytes": 200}]}]})
    change(d)
    f.write_text(json.dumps(d), encoding="utf-8")
    L = fp.Ledger(str(p)).load()
    return L, L.data["films"][0]


def lay(L, film, probe=lambda f: {"duration": 8.0, "sound": True}):
    return cut_reel.layout(L, film, probe)


@pytest.fixture
def cut(env):
    film_of(env.p)
    return env


# --------------------------------------------------------------------------- what stands where
def test_the_scenes_follow_one_another_and_an_empty_span_is_named(env):
    c = lay(*film_of(env.p))
    assert c["length_s"] == 13 and c["scene_s"] == {"s01": 8, "s02": 5}
    assert [(t["job"], t["n"], t["at_s"], t["end_s"]) for t in c["laid"]] == [("j_a", 1, 0, 8), ("j_b", 1, 9, 11)]
    assert c["gaps"] == [[8, 9, "s02", "no final version"], [11, 13, "s02", "no final version"]] and c["left_out"] == []
    assert [(x["id"], x["at_s"], x["end_s"], x["words"]) for x in c["sounds"]] == [("a01", 1, 8, "Ana: Who is there?")]
    assert [(s["id"], s["plan"], len(s["takes"]), s["covered_s"]) for s in c["shots"]] == [
        ("s01_01", [0, 4], 1, 4), ("s01_02", [4, 8], 1, 4), ("s02_01", [9, 11], 1, 2), ("s02_02", [11, 13], 0, 0)]


def test_a_short_take_ends_where_it_ends_and_a_shot_is_its_newest_jobs(env):
    def two(d):
        touch(env.p / "jobs/j_c/take_1.mp4")
        jobs = d["scenes"][0]["jobs"]
        jobs.append({**jobs[0], "id": "j_c", "shots": ["s01_02"], "refs": [], "takes": [{**jobs[0]["takes"][0], "path": "jobs/j_c/take_1.mp4"}]})
    L, film = film_of(env.p, two)
    c = lay(L, film, lambda f: {"duration": 5.0, "sound": False})
    assert [(t["job"], t["at_s"], t["end_s"], t["src_s"]) for t in c["laid"][:2]] == [("j_a", 0, 4, 0), ("j_c", 4, 8, 0)]
    c = lay(L, film, lambda f: {"duration": 3.0, "sound": False})
    assert [(t["job"], t["at_s"], t["end_s"]) for t in c["laid"]] == [("j_a", 0, 3), ("j_c", 4, 7), ("j_b", 9, 11)] and c["left_out"] == []
    def left_out(d):  # of the ledger that is there now
        d["scenes"].pop(1)
        d["scenes"][0]["cut_off"] = ["s01_01"]
    c = lay(*film_of(env.p, left_out))
    assert [t["job"] for t in c["laid"]] == ["j_c", "j_b"] and c["left_out"] == ["s01: version 1 of j_a: its shots are left out of the cut"]


def test_the_review_shows_what_the_desks_edit_list_lays(env, tmp_path):
    """One answer to which take is where, on a cut whose shots were taken again, in another order than the file holds them."""
    def again(d):
        touch(env.p / "jobs/j_c/take_1.mp4")
        sc = d["scenes"][0]
        one = sc["jobs"][0]
        sc["shots"].append({**sc["shots"][1], "id": "s01_03", "range_s": [8, 12]})
        one["shots"] = ["s01_01", "s01_02", "s01_03"]
        one["takes"][0]["filmed"] = [{"id": s, "length_s": 4} for s in ("s01_01", "s01_03", "s01_02")]
        sc["jobs"].append({**one, "id": "j_c", "shots": ["s01_01"], "refs": [], "takes": [
            {"n": 1, "path": "jobs/j_c/take_1.mp4", "verdict": "approved", "sha1": "1", "bytes": 200}]})
    L, film = film_of(env.p, again)
    c = lay(L, film, lambda f: {"duration": 12.0, "sound": True})
    mine = [(t["job"], t["at_s"], t["end_s"], t["src_s"]) for t in c["laid"] if t["scene"] == "s01"]
    assert mine == [("j_c", 0, 4, 0), ("j_a", 4, 8, 8), ("j_a", 8, 12, 4)]
    a = server.App(env.p.parent, 0, claude_cmd=[])
    try:
        rows = a.timeline(env.p.name, "s01", film["id"])["cut"]
    finally:
        a.shutdown()
    assert [(x["job"], x["start_s"], x["end_s"], x["in_s"]) for x in rows] == mine


def test_what_is_no_part_of_the_cut_stays_out(env):
    def odd(d):
        sc = d["scenes"][0]
        sc["jobs"][0]["takes"].append({**sc["jobs"][0]["takes"][0], "n": 2, "path": "jobs/j_a/gone.mp4"})  # its file is gone
        sc["shots"][1]["range_s"] = "4-8"  # a hand edit
        sc["audio"] += [{**sc["audio"][0], "id": "a02", "mute": True}, {**sc["audio"][0], "id": "a03", "path": "audio/no.wav"},
                        {**sc["audio"][0], "id": "a04", "at_s": 60}, {**sc["audio"][0], "id": "a05", "at_s": -2}]
        d["scenes"][1]["shots"] = []
        d["scenes"][1]["jobs"] = []
    c = lay(*film_of(env.p, odd))
    assert c["laid"] == [] and c["length_s"] == 4  # the take in use is the newest approved one: no older one stands in for it
    assert c["shots"][1]["plan"] is None and [(x["id"], x["src_s"], x["at_s"]) for x in c["sounds"]] == [("a01", 0, 1), ("a05", 2, 0)]
    assert c["left_out"] == ["s01: version 2 of j_a has no file on this PC",
                             "s01: sound a02 is muted", "s01: sound a03 has no file on this PC",
                             "s01: sound a04 plays outside its scene", "s02: no shot of it has a time yet"]


def test_each_black_stretch_says_why(env, capsys):
    def odd(d):
        d["scenes"][1]["jobs"][0]["takes"][0]["path"] = "jobs/j_b/gone.mp4"
    L, film = film_of(env.p, odd)
    gone = "the file of version 1 of j_b, which is approved, is not on this PC"
    short = "version 1 of j_a is shorter than its shots and has ended"
    c = lay(L, film, lambda f: {"duration": 5.0, "sound": False})
    assert [(a, b, why) for a, b, _, why in c["gaps"]] == [(5, 8, short), (8, 9, "no final version"), (9, 11, gone), (11, 13, "no final version")]
    c = lay(L, film, lambda f: None)  # a file that is there and is no video: never a join that fails and names nothing
    assert c["laid"] == [] and "s01: version 1 of j_a cannot be read as a video" in c["left_out"]
    assert c["gaps"][0][3] == "version 1 of j_a, which is approved, cannot be read as a video"
    out = run(env, "film:f01", capsys=capsys)[1]
    assert f"- 00:09.0-00:11.0: {gone}\n" in out and f"is black: {gone}\n" in out
    assert "Black at the times listed above comes from the joining" in out


def test_hand_edited_values_do_not_end_it(env):
    def odd(d):
        sc = d["scenes"][0]
        a = sc["audio"][0]
        sc["audio"] = [{**a, "gain_db": "loud", "at_s": "1"}, {**a, "id": "a02", "made_from": "l01", "in_s": -3}, a]
        sc["lines"][0].pop("who")
        sc["shots"][1]["range_s"] = [4, float("inf")]
    c = lay(*film_of(env.p, odd))
    assert c["length_s"] == 9 and c["shots"][1]["plan"] is None
    assert [(x["gain_db"], x["at_s"], x["src_s"], x["words"]) for x in c["sounds"]] == [
        (0, 0, 0, "someone: Who is there?"), (-3, 1, 0, ""), (-3, 1, 0, "someone: Who is there?")]


def many(env, n=125):
    """A film of n shots of 4 s in one scene, each with its approved take."""
    def change(d):
        sc = d["scenes"][0]
        shot, job = sc["shots"][0], sc["jobs"][0]
        d["scenes"] = [sc]
        sc["shots"] = [{**shot, "id": f"s01_{i:03d}", "range_s": [4 * i, 4 * i + 4], "move": "slow push in", "action": "She crosses the hall to the far door " * 4}
                       for i in range(n)]
        sc["jobs"] = [{**job, "id": f"job_{i:03d}", "shots": [f"s01_{i:03d}"], "refs": [], "takes": [
            {**job["takes"][0], "path": fp.posix(touch(env.p / f"jobs/job_{i:03d}/take_1.mp4").relative_to(env.p))}]} for i in range(n)]
    return film_of(env.p, change)


def test_a_film_of_125_shots_is_asked_for_in_one_request_and_joined_in_parts(env, capsys):
    many(env)
    code, out = run(env, "film:f01", "--go", "--max-mb", "100", capsys=capsys)
    assert code == 0, out
    asked = prompt_of(env.calls()[0])
    assert all(f"- s01_{i:03d}: " in asked for i in range(125)) and '"She crosses' in asked and len(asked) < 30_000
    assert len(env.ffmpeg_calls()) > 2 and [n for n, _ in env.calls()[0]["files"]] == ["cut.mp4"]


def test_a_long_cuts_read_is_shown_as_verified(env, capsys, monkeypatch):
    """Its report names one join per part before the read check: the page reads the whole of the tool's own part."""
    many(env)
    real = str(Path(fp.__file__).resolve())
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: cut.mp4: duration 8.0 s, sound yes\nSHOT | s01_001 | 00:04.0-00:08.0\n")
    assert run(env, "film:f01", "--go", "--max-mb", "100", "--fp", real, capsys=capsys)[0] == 0
    assert reports(env)[0].read_text(encoding="utf-8").index("- read check: ") > 8000
    a = server.App(env.p.parent, 0, claude_cmd=[])
    try:
        [r] = a.reviews(env.p.name, "film:f01")["reports"]
        assert (r["verified"], r["brief"], r["stale"]) == (True, "review", False)
    finally:
        a.shutdown()


def test_more_shots_than_a_request_can_name_say_what_to_do(env, capsys, monkeypatch):
    many(env, 40)
    monkeypatch.setattr(review_run, "CMDLINE_MAX", 3000)
    assert "blocked: the film has 40 shots, more than one request can name: review its versions one at a time" in run(env, "film:f01", capsys=capsys)[1]


def test_the_mark_follows_the_ledger_not_the_files_lengths(env):
    L, film = film_of(env.p)
    was = cut_reel.mark(cut_reel.layout(L, film))
    assert was == cut_reel.mark(lay(L, film)) == cut_reel.mark(lay(L, film, lambda f: {"duration": 3.0, "sound": False}))
    cuts.in_use(film)["sounds"][0]["gain_db"] = 0
    assert cut_reel.mark(cut_reel.layout(L, film)) != was


def test_a_film_too_long_for_one_upload_is_known_before_it_is_joined():
    cap = 20_000_000
    n = cut_reel.longest_s(cap)
    assert not cut_reel.too_long(n, cap) and cut_reel.too_long(n + 2, cap)
    assert cut_reel.at_most(5, cap) < cap and cut_reel.at_most(n, cap) <= cap
    assert cut_reel.frame_size("16:9", 4_000_000) == (1280, 720) and cut_reel.frame_size("9:16", 200_000) == (480, 854)
    assert cut_reel.frame_size("wide", 4_000_000) == cut_reel.frame_size(None, 4_000_000) == (1280, 720)


# --------------------------------------------------------------------------- the times seen
def test_the_times_seen_are_read_from_their_own_lines():
    said = ("FILE CHECK: cut.mp4: duration 13 s, sound yes\nSHOT | <shot id> | <mm:ss.s-mm:ss.s>\n"
            "SHOT | s01_01 | 00:00.0-00:04.4\n- **SHOT** | S01_02 | 00:04.4 to 00:08.0 |\nSHOT | s02_01 | not seen\n"
            "SHOT | s02_01 | 00:09.0-00:10.0\nSHOT | s09 | 00:01.0-00:02.0\nSHOT | s02_02 | 00:50.0-00:55.0\n"
            "FLAG | s01_01 | 00:01.0 | sound | a bell rings,\nSHOT | s02_02 | about nine\n")
    ids = ["s01_01", "s01_02", "s02_01", "s02_02"]
    assert review_flags.times(said, ids, 13.0, True) == {"s01_01": [0.0, 4.4], "s01_02": [4.4, 8.0], "s02_01": None}
    assert review_flags.times(said, ids, 13.0, False) == {}
    assert review_flags.read(said, "film:f01", ids, True, 13.0, True)["flags"][0]["text"] == "a bell rings,"


def test_the_table_sets_the_plan_against_what_was_seen(env):
    L, film = film_of(env.p)
    c = lay(L, film)
    kept = json.loads(json.dumps(cut_reel.note(c, film, {"s01_01": [0.0, 4.5], "s01_02": None, "s02_01": [9.0, 11.0]})))
    rows = {r["id"]: r for r in cut_reel.table(c, kept)}
    assert (rows["s01_01"]["starts_s"], rows["s01_01"]["runs_s"]) == (0, 0.5) and rows["s01_02"]["watched"] == "not seen"
    assert rows["s02_02"]["watched"] is None and rows["s02_01"]["runs_s"] == 0
    kept["shots"][0]["plan"], kept["shots"][2]["seen"] = [0, 5], "soon"  # an earlier plan; a hand edit
    rows = {r["id"]: r for r in cut_reel.table(c, kept)}
    assert rows["s01_01"]["seen"] == [0.0, 4.5] and rows["s01_01"]["runs_s"] is None and rows["s02_01"]["watched"] is None
    assert all(r["watched"] is None for r in cut_reel.table(c, None))


# --------------------------------------------------------------------------- the review
def test_the_dry_run_names_every_part_and_the_one_file(cut, capsys):
    code, out = run(cut, "film:f01", capsys=capsys)
    assert code == 0 and "blocked" not in out and cut.calls() == [] and not (cut.p / "reviews").exists()
    assert "  jobs/j_a/take_1.mp4 (0.0 MB) as cut.mp4, joined: version 1 of j_a, 00:00.0-00:08.0\n" in out
    assert "as cut.mp4, joined: sound a01 of s01, 00:01.0-00:08.0" in out and "\n  one file: 00:13.0, at most " in out
    assert "  not sent: 00:08.0-00:09.0 (s02) is black: no final version" in out
    assert "- s02_02: 00:11.0-00:13.0; WS; hold" not in out  # it has no move of its own
    assert '- s02_02: 00:11.0-00:13.0; WS; "The hall is empty"; black in this file' in out
    assert "why:\n- 00:08.0-00:09.0: no final version\n- 00:11.0-00:13.0: no final version\n" in out
    assert "The shots are: s01_01, s01_02, s02_01. For one" in out and 'her line, the line "Ana: Who is there?"' in out
    assert "reviews/<item slug>_<stamp>.cut.json" in out and "reviews/<item slug>_<stamp>.flags.json" in out


def test_a_long_cut_gets_the_time_to_be_watched(env, capsys):
    film_of(env.p, lambda d: d["scenes"][0]["shots"][1].update(range_s=[4, 400]))
    assert "--print-timeout 19m" in run(env, "film:f01", capsys=capsys)[1]


def test_the_cut_is_sent_as_one_file_and_only_its_list_is_kept(cut, capsys, monkeypatch):
    monkeypatch.setenv("STUB_CHECK", "FILE CHECK: cut.mp4: duration 8.0 s, sound yes\nSHOT | s01_01 | 00:00.0-00:04.5\n"
                                     "SHOT | s01_02 | not seen\nFLAG | s02_01 | 00:07.0 | sound | a door slams\n")
    code, out = run(cut, "film:f01", "--go", capsys=capsys)
    assert code == 0, out
    assert [n for n, _ in cut.calls()[0]["files"]] == ["cut.mp4"] and "cut.mp4" in prompt_of(cut.calls()[0])
    assert not list(cut.p.rglob("cut.mp4")) and "concat=n=4" in cut.ffmpeg_calls()[0]
    rep = reports(cut)[0]
    kept = json.loads(rep.with_name(rep.stem + ".cut.json").read_text(encoding="utf-8"))
    assert kept["shots"][0] == {"id": "s01_01", "plan": [0, 4], "seen": [0.0, 4.5]} and kept["shots"][1]["seen"] is None
    assert "seen" not in kept["shots"][2] and len(kept["takes"]) == 2
    call = cut.fp_calls()[0]
    assert call[call.index("--item") + 1] == "film:f01" and call[call.index("--of") + 1].endswith(".cut.json")
    text = rep.read_text(encoding="utf-8")
    assert "- part of cut.mp4: jobs/j_b/take_1.mp4, sha1 " in text and "joined for this review and deleted after it" in text


@pytest.mark.parametrize("change, said", [
    (lambda d: [t.update(verdict="pending") for sc in d["scenes"] for j in sc["jobs"] for t in j["takes"]], "nothing to watch"),
    (lambda d: d["scenes"][0]["shots"][1].update(range_s=[4, 4000]), "one review takes at most")])
def test_a_cut_that_cannot_go_is_refused_in_a_sentence(env, capsys, change, said):
    film_of(env.p, change)
    for go in ([], ["--go"]):
        code, out = run(env, "film:f01", *go, capsys=capsys)
        assert code in (1, 3) and said in out
    assert env.calls() == [] and env.ffmpeg_calls() == []


def test_the_refusals_of_a_whole_cut(cut, capsys, monkeypatch):
    for args, said in ((["film:f09"], "There is no film f09"), (["film:f01", "--file", "jobs/j_a/take_1.mp4"], "goes as one file"),
                       (["film:f01", "--brief", "arc"], "reads one video from the library")):
        code, out = run(cut, *args, capsys=capsys)
        assert code == 1 and said in out
    monkeypatch.setenv("STUB_FFMPEG_FAIL", "cut.mp4")
    code, out = run(cut, "film:f01", "--go", capsys=capsys)
    assert code == 4 and "the cut could not be joined" in out
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    code, out = run(cut, "film:f01", "--go", capsys=capsys)
    assert code == 3 and cut.calls() == []


def test_a_take_replaced_after_the_preview_is_not_sent(cut, capsys):
    _, out = run(cut, "film:f01", capsys=capsys)
    mark = out.split("expect: ")[1][:12]
    touch(cut.p / "jobs/j_b/take_1.mp4", b"y" * 200)
    code, out = run(cut, "film:f01", "--go", "--expect", mark, capsys=capsys)
    assert code == 3 and "changed since it was shown" in out and cut.calls() == []


def test_a_film_keeps_one_reading_of_its_cut_open(tmp_path, env, capsys):
    L, _ = film_of(env.p)
    for i in (1, 2):
        touch(env.p / f"reviews/r{i}.md", "x")
        touch(env.p / f"reviews/r{i}.cut.json", json.dumps({"n": i}))
        flags = touch(env.p / f"reviews/r{i}.flags.json", json.dumps({"answer": "flags", "left": 0, "flags": [
            {"item": "film:f01", "t": 1.0, "t_end": None, "kind": "sound", "text": f"bell {i}"}]}))
        assert fp.main(["report", str(env.p), "add", "--item", "film:f01", "--by", "gemini", "--file", f"reviews/r{i}.md", "--of",
                        f"reviews/r{i}.cut.json", "--flags", str(flags)]) == 0
    data = fp.Ledger(str(env.p)).load().data
    assert [f["state"] for f in data["flags"]] == ["addressed", "open"] and data["flags"][1]["item"] == "film:f01"


# --------------------------------------------------------------------------- the join itself, by the real ffmpeg
def join(c, out):
    runs, texts = cut_reel.commands(["ffmpeg"], c, "16:9", 20_000_000, out)
    for name, text in texts.items():
        (out.parent / name).write_text(text, encoding="utf-8")
    for r in runs:
        assert len(subprocess.list2cmdline(r)) <= cut_reel.LINE_MAX
        subprocess.run(r, check=True, cwd=out.parent)
    return runs


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on this PC")
def test_ffmpeg_joins_125_takes_in_parts_as_it_joins_a_few(tmp_path):
    deep = tmp_path / ("a folder with a long name " * 4).strip()
    deep.mkdir()
    files = []
    for name, tone in (("red", 440), ("blue", 0)):
        f = deep / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color={name}:s=320x240:r=24:d=1", *(
            ["-f", "lavfi", "-i", f"sine={tone}:d=1"] if tone else []), "-pix_fmt", "yuv420p", str(f)], check=True)
        files.append(f)
    step = 5 / 24  # five frames each: a part that is a frame off shows in every take after it
    takes = [{"job": f"j{i}", "file": files[i % 2], "src_s": 0.0, "at_s": i * step, "end_s": (i + 1) * step, "sound": i % 2 == 0} for i in range(125)]
    c = {"fps": 24.0, "length_s": 125 * step, "gaps": [], "laid": takes, "sounds": []}
    out = tmp_path / "cut.mp4"
    runs = join(c, out)
    assert len(runs) > 5 and out.stat().st_size <= cut_reel.at_most(c["length_s"], 20_000_000)
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out), "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True).stdout
    seen = ["red" if r[i] > r[i + 2] else "blue" for i in range(0, len(r), 3)]
    assert seen == [("red", "blue")[i // 5 % 2] for i in range(625)]
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    level = lambda i: max(abs(int.from_bytes(pcm[k:k + 2], "little", signed=True)) for k in range(  # noqa: E731
        2 * int(8000 * (i + 0.3) * step), 2 * int(8000 * (i + 0.7) * step), 2))
    assert all((level(i) > 1000) == (i % 2 == 0) for i in range(125))


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on this PC")
def test_ffmpeg_joins_it_to_the_frame_with_its_sound(tmp_path):
    def make(name, *args):
        f = tmp_path / name
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args, str(f)], check=True)
        return f

    red = make("a b.mp4", "-f", "lavfi", "-i", "color=red:s=320x240:r=30:d=2", "-f", "lavfi", "-i", "sine=440:d=2", "-pix_fmt", "yuv420p")
    blue = make("b.mp4", "-f", "lavfi", "-i", "color=blue:s=200x400:r=24:d=1", "-pix_fmt", "yuv420p")
    wav = make("s.wav", "-f", "lavfi", "-i", "sine=880:d=1")
    c = {"fps": 24.0, "length_s": 5.0, "gaps": [[2.0, 3.0, "s01"], [4.0, 5.0, "s01"]],
         "laid": [{"file": red, "src_s": 0.0, "at_s": 0.0, "end_s": 2.0, "sound": True},
                   {"file": blue, "src_s": 0.0, "at_s": 3.0, "end_s": 4.0, "sound": False}],
         "sounds": [{"file": wav, "src_s": 0.0, "at_s": 3.5, "end_s": 4.5, "gain_db": -6}]}
    out = tmp_path / "cut.mp4"
    join(c, out)
    assert out.stat().st_size <= cut_reel.at_most(5.0, 20_000_000)
    facts = review_run.probe(["ffprobe"], out)
    assert facts["size"] == (1280, 720) and facts["sound"] and abs(facts["duration"] - 5) < 0.1

    def pixel(t):
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-vf",
                            "crop=2:2:640:360", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
        return tuple(x > 100 for x in r.stdout[:3])

    def loud(a, b):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(a), "-t", str(b - a), "-i", str(out), "-af", "volumedetect", "-vn",
                            "-f", "null", "-"], capture_output=True, text=True, check=True)
        return float(r.stderr.split("max_volume: ")[1].split(" dB")[0]) > -50

    assert [pixel(t) for t in (0.5, 1.9, 2.1, 3.1, 3.9, 4.2)] == [
        (True, False, False), (True, False, False), (False,) * 3, (False, False, True), (False, False, True), (False,) * 3]
    assert [loud(*x) for x in ((0.2, 1.8), (2.3, 3.3), (3.7, 4.3), (4.7, 5.0))] == [True, False, True, False]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not on this PC")
def test_a_sound_that_goes_on_is_one_piece_and_one_that_is_cut_goes_out_gently(tmp_path):
    from array import array

    def make(name, *args):
        f = tmp_path / name
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *args, str(f)], check=True)
        return f

    take = make("t.mp4", "-f", "lavfi", "-i", "color=red:s=320x240:r=24:d=3", "-f", "lavfi", "-i", "sine=440:d=3", "-pix_fmt", "yuv420p")  # it runs on after its piece
    song = make("song.mp3", "-f", "lavfi", "-i", "sine=660:d=4")
    row = lambda a, b: {"file": song, "src_s": float(a), "at_s": float(a), "end_s": float(b), "gain_db": -6.0}
    c = {"fps": 24.0, "length_s": 4.0, "gaps": [[2.0, 4.0, "s02"]], "laid": [{"file": take, "src_s": 0.0, "at_s": 0.0, "end_s": 2.0, "sound": True}],
         "sounds": [row(0, 2), row(2, 4)]}  # the film's song, laid a scene at a time
    assert [(x["at_s"], x["end_s"]) for x in cut_reel._unbroken(c["sounds"])] == [(0.0, 4.0)]
    assert len(cut_reel._unbroken([row(0, 2), {**row(2, 4), "src_s": 0.0}])) == 2 and len(cut_reel._unbroken([row(0, 2), {**row(2, 4), "gain_db": 0.0}])) == 2
    whole = cut_reel._unbroken(c["sounds"])
    assert cut_reel._eased([*c["laid"], *whole]) == {id(c["laid"][0]): (False, True), id(whole[0]): (False, True)}
    two = [{"file": take, "src_s": 0.0, "at_s": 0.0, "end_s": 1.0}, {"file": take, "src_s": 1.0, "at_s": 1.0, "end_s": 2.0}, {"file": take, "src_s": 0.5, "at_s": 2.0, "end_s": 3.0}]
    assert list(cut_reel._eased(two).values()) == [(False, False), (False, True), (True, True)]  # one file going on is left alone; a jump in it is not
    out = tmp_path / "cut.mp4"
    runs = join(c, out)
    assert sum(x == str(song) for x in runs[0]) == 1 and "afade=t=out:st=1.985:d=0.015" in runs[0][runs[0].index("-filter_complex") + 1]

    def heard(f, *af):  # the built sound as samples
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(f), *af, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"], capture_output=True, check=True)
        return array("f", r.stdout)

    top = lambda a, at, ms=10: max(abs(x) for x in a[int(at * 48000):int(at * 48000) + ms * 48])  # noqa: E731
    s = heard(out, "-af", "bandpass=f=660:w=60")  # the song alone
    assert top(s, 2.0) > 0.6 * top(s, 1.5) and top(s, 2.02) > 0.6 * top(s, 1.5)  # it does not drop where the scenes meet
    alone = tmp_path / "alone.mp4"
    join({**c, "sounds": []}, alone)
    t = heard(alone)
    assert top(t, 1.5) > 0.05 and top(t, 1.996, 3) < 0.5 * top(t, 1.5) and top(t, 2.1) < 0.1 * top(t, 1.5)  # the take's own sound is down by its cut


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on this PC")
def test_a_trimmed_shots_sound_comes_in_under_the_shot_before_it(env, tmp_path):
    """The next shot is heard half a second before it is seen, in the film that is saved as in the edit list's numbers."""
    def trimmed(d):
        sc = d["scenes"][1]
        sc["shots"][0]["range_s"], sc["shots"][1]["range_s"] = [0, 2], [2, 4]
        sc["jobs"].append({**sc["jobs"][0], "id": "j_c", "shots": ["s02_02"], "refs": [], "takes": [
            {"n": 1, "path": "jobs/j_c/take_1.mp4", "verdict": "approved", "sha1": "1", "bytes": 200,
             "trim": {"02": {"in_s": 1, "out_s": 2, "lead_s": 0.5}}}]})
        d["scenes"] = [{**sc, "order": 1}]
    L, film = film_of(env.p, trimmed)
    for name, tone in (("j_b", "anullsrc=r=48000:cl=stereo:d=3"), ("j_c", "sine=f=440:r=48000:d=3")):
        f = env.p / f"jobs/{name}/take_1.mp4"
        f.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=red:s=320x240:r=24:d=3", "-f", "lavfi", "-i", tone,
                        "-shortest", "-pix_fmt", "yuv420p", str(f)], check=True)
    c = lay(L, film, lambda f: {"duration": 3.0, "sound": True})
    assert c["length_s"] == 3 and [(t["job"], t["at_s"], t["end_s"], t["src_s"], t["sound"]) for t in c["laid"]] == [("j_b", 0, 2, 0, True), ("j_c", 2, 3, 1, False)]
    assert [(x["at_s"], x["end_s"], x["src_s"]) for x in c["own"]] == [(1.5, 3, 0.5)]
    out = tmp_path / "film.mp4"
    join(c, out)

    def loud(a, b):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(a), "-t", str(b - a), "-i", str(out), "-af", "volumedetect", "-vn", "-f", "null", "-"],
                           capture_output=True, text=True)
        return float(r.stderr.split("max_volume: ")[1].split(" dB")[0])
    assert loud(0.2, 1.3) < -60 and loud(1.6, 1.9) > -30 and loud(2.2, 2.8) > -30
    was = cut_reel.mark(c)
    cuts.in_use(film)["pieces"][1]["trims"]["j_c/1"]["lead_s"] = 0.25
    assert cut_reel.mark(lay(L, film)) != was                                             # a saved film knows that the cut has changed
