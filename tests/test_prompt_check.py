"""The prompt check: the director's prompt laws (prompt_lint.laws), the line every failure of the Seedance lint names,
and the check a job shows (targets.prompt_check, fp package, GET job). No network, no GPU."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts" / "film_production"), str(ROOT / "scripts")]
sys.path.insert(0, str(ROOT / "tests"))
import prompt_lint as pl  # noqa: E402
from film_production.core import pace  # noqa: E402
from test_targets import CHAIN_TEXT, add_chain, add_job, comp, fp, load, proj, save, targets, touch  # noqa: E402,F401

GOOD_H3 = """integrated_multimodal_description: [Shot 1] A woman in a red wool coat, short black hair, stands at a tiled
counter at night under one bare bulb. The camera pushes in with small amplitude at slow speed toward her hands as
she lifts a steel kettle. At 00:01.500 she pours the water into a white cup. At 00:02.600 she (S1) says: <d>[English] No
music tonight, it feels epic.</d> [Shot 2] At 00:03.000, cut to a static shot of the cup from above. At 00:04.200 she
drops a tea bag into it. Preserve across the cut: the red wool coat, the white cup, the tiled counter, the bare bulb.

overall_soundscape: Water hits china. The kettle's handle clicks.

non_diegetic_music: N/A
"""


def broken(text, target="h3", duration=5, **kw):
    """{law id: [(line, says)]} for the laws that fail."""
    return {r["id"]: [(h["line"], h["says"]) for h in r["hits"]]
            for r in pl.laws(text, target, duration, **kw) if r["state"] == "broken"}


def change(old, new):
    assert GOOD_H3.count(old) == 1, old
    return GOOD_H3.replace(old, new)


def test_a_prompt_that_keeps_the_laws_breaks_none_and_spoken_words_are_not_judged():
    assert broken(GOOD_H3) == {}
    assert broken(GOOD_H3.replace("\n", "\r\n")) == {}


@pytest.mark.parametrize("old, new, law, line, says", [
    ("under one bare bulb", "under dramatic lighting", "buzzwords", 2, "dramatic lighting"),
    ("she lifts a steel kettle", "she angrily lifts a steel kettle", "seen", 3, "angrily"),
    ("toward her hands as", "toward her hands, then pans left as", "camera", 2, "already has “pushes in”"),
    (" with small amplitude", "", "camera", 2, "has no amplitude"),
    (" Preserve across the cut: the red wool coat, the white cup, the tiled counter, the bare bulb.", "", "anchors", 5,
     "no closing line"),
    ("non_diegetic_music: N/A", "non_diegetic_music: none", "audio", 9, "write N/A, exactly"),
    ("non_diegetic_music: N/A", "non_diegetic_music: A slow piano at 60 BPM.", "audio", 9, "unless you asked for one"),
    ("The kettle's handle clicks.", "One. Two. Three. Four.", "audio", 7, "5 sentences, 4 at most"),
    ("she pours the water into a white cup", "she stands still", "dead-time", 3, "stands still"),
    ("At 00:04.200 she\ndrops", "At 00:03.200 she\ndrops", "dead-time", 4, "1.8 s with nothing timed"),
    ("At 00:04.200", "At 00:05.500", "timing", 4, "past the job's 5 s"),
    ("[Shot 2] At 00:03.000, cut", "[Shot 2] Cut", "timing", 4, "does not open with its time"),
    ("she (S1) says: <d>[English] No", "she says: <d>No", "speakers", 3, "no speaker id"),
    ("a white cup. At", "a white cup, without a sound. At", "positive", 3, "without"),
    ("\n\noverall_soundscape", "\noverall_soundscape", "lean", 6, "no blank line before overall_soundscape"),
    ("she lifts a steel", "her story opens, she lifts a steel", "describe", 3, "story narration"),
])
def test_each_law_names_its_line(old, new, law, line, says):
    got = broken(change(old, new))
    assert law in got, got
    assert any(n == line and says in s for n, s in got[law]), got[law]


CAMERA = "The camera pushes in with small amplitude at slow speed toward her hands as"


@pytest.mark.parametrize("asked, found", [
    ("Slow push-in on her hands, then a whip pan left, then an orbit around her as", ["whip pan", "orbit"]),
    ("Slow push-in on her hands. Tracking shot along the counter as", ["tracking shot"]),
    ("The frame is close. She circles the counter, tracks the steam and pulls back the curtain as", []),
    ("Do not pan left, zoom in or orbit the table; a slow push-in on her hands as", []),
    ("Slow push-in on her hands. The camera keeps pushing in as", []),
])
def test_a_move_counts_without_the_word_camera_and_a_persons_does_not(asked, found):
    got = broken(change(CAMERA, asked)).get("camera", [])
    assert [x for x in found if not any(f"“{x}” is a second camera job" in s for _, s in got)] == []
    assert sum("second camera job" in s for _, s in got) == len(found), got


def seedance(camera, action="### 00:00.000 One\nShe lifts the cup.\n"):
    return f"## Subject\nx\n\n## Action\nLead.\n{action}\n## Camera\n{camera}\n\n## Style\nFilm.\n"


@pytest.mark.parametrize("camera, lines", [
    ("The camera pushes in on her. It then pans left to the door.", 1),
    ("Slow push-in, then an orbit.", 1),
    ("- Opening: the camera pushes in.\n- Reveal: the camera pans right.", 0),
    ("At 00:00.000 the camera pushes in. At 00:03.000 the camera pans left.", 0),
    ("At 00:00.000 the camera pushes in, then pans left. At 00:03.000 it tilts up.", 1),
    ("Use `video_1` as the camera reference. Do not independently introduce camera pushes, dramatic zooms, orbits.", 0),
    ("Follow video_1. No independent pushes, zooms, handheld shake, extra turns, orbits.", 0),
    ("Prohibited: independent push-ins, zooms, orbits, lens changes.", 0),
    ("Prohibitions: no independent push-ins, zooms, orbits.", 0),
    ("The camera follows video_1, no zooms, orbits, pans left.", 0),
    ("Prohibited:\n- push-ins\n- zooms\n- orbits", 0),
    ("No zooms, orbits. The camera pushes in, then pans left.", 1),
    ("No cuts, the camera pushes in, then pans left.", 1),
    ("The camera pushes in, no cuts, then pans left.", 1),
    ("Prohibited:\n- zooms\n- orbits\n\nThe camera pushes in, then pans left.", 1),
    ("No cuts, push in, pan left, tilt up.", 2),  # a "no" that names no move forbids no move asked for after it
    ("No handheld shake, slow push in and pan left.", 1),
    ("No cuts, with the camera pushing in and panning left.", 1),
    ("No cuts:\n- the camera pushes in, then pans left", 1),
    ("Prohibited:\n- zooms\n- orbits\nThe camera pushes in, then pans left.", 1),
    ("Prohibited:\n- zooms\n- orbits\n\n- Shot 1: the camera pushes in, then pans left.", 1),
    ("No cuts, zooms, orbits.", 0),
    ("No push in, pan left, tilt up.", 0),
    ("Do not push in, pan left, tilt up.", 0),
])
def test_the_seedance_camera_section_is_judged(camera, lines):
    got = broken(seedance(camera), "seedance", 5).get("camera", [])
    assert len(got) == lines and all("the Camera section already has" in s for _, s in got), got


@pytest.mark.parametrize("words, law", [
    ("she feels the wall with one hand", "seen"), ("a man in a sad clown mask", "seen"), ("thin, confident linework", "seen"),
    ("the pair in closed waltz hold, turning", "dead-time"), ("a red no-entry sign", "positive"),
    ("her breathing becomes nervous", "seen"), ("an involuntary gasp of fear", "seen"),
    ("the metal should feel physically real", "seen")])
def test_words_that_name_what_is_seen_or_heard_are_no_hits(words, law):
    assert law not in broken(change("At 00:01.500 she", f"{words[0].upper()}{words[1:]}. At 00:01.500 she"))


@pytest.mark.parametrize("words, law", [
    ("she feels lost", "seen"), ("a sad woman", "seen"), ("a confident man", "seen"), ("the two hold still", "dead-time"),
    ("she waits and they hold", "dead-time"), ("no one is there", "positive"), ("with no sign", "positive")])
def test_the_tightened_lists_still_find_the_rest(words, law):
    assert law in broken(change("At 00:01.500 she", f"{words[0].upper()}{words[1:]}. At 00:01.500 she"))


def test_the_houses_own_example_names_no_feeling():
    text = re.search(r"```text\n(.*?)```", SUBWAY, re.S).group(1)
    got = broken(text, "seedance", 21)
    assert "seen" not in got and "camera" not in got


def test_a_law_that_is_a_word_list_says_so():
    rows = {r["id"]: r for r in pl.laws(GOOD_H3, "h3", 5)}
    assert all(r["state"] in ("ok", "other") for r in rows.values())
    assert {k for k, r in rows.items() if r["listed"]} == {"buzzwords", "seen", "camera", "dead-time", "describe", "moves", "positive"}


def test_a_pause_the_shot_asks_for_is_let_through_up_to_its_length():
    still = change("she pours the water into a white cup.", "she stands still for 1.5 seconds, then pours into a white cup.")
    assert "dead-time" in broken(still) and "Pause" in broken(still)["dead-time"][0][1]
    assert "dead-time" not in broken(still, pauses=[1.5, 0])
    assert "2" not in broken(still, pauses=[1, 0])["dead-time"][0][1] and "1 s at most" in broken(still, pauses=[1, 0])["dead-time"][0][1]
    assert "dead-time" in broken(still, pauses=[0, 1.5])                                 # it is another shot's
    assert "dead-time" not in broken(still, pauses=[1.5])                                # one text for shots it does not divide
    assert "dead-time" in broken(change("she pours the water into a white cup", "she stands still"), pauses=[1.5, 0])  # with no length


@pytest.mark.parametrize("text, s", [("1.5 s after the clasp shuts", 1.5), ("half a second", 0.5), ("a half second", 0.5), ("two seconds, then", 2),
                                     ("one and a half seconds", 1.5), ("a full second", 1), ("a 2-second hold", 2), ("0,8 sec", 0.8), (".5s", 0.5),
                                     ("At 00:03.500, cut", None), ("the 2 sisters", None), ("after the second knock", None), ("", None), (None, None)])
def test_a_length_is_read_from_words(text, s):
    assert pace.seconds(text) == s


def test_the_edges_that_are_allowed():
    still = change("she pours the water into a white cup.", "she stands still for half a second, then pours into a white cup.")
    assert "dead-time" not in broken(still)
    assert "dead-time" not in broken(change("she lifts a steel kettle", "she holds a steel kettle"))
    assert "seen" not in broken(change("she (S1) says:", "she (S1) says in a nervous voice:"))
    assert "timing" not in broken(change("At 00:04.200", "At 00:05.000"))  # exactly the job's length
    assert "audio" not in broken(change("non_diegetic_music: N/A", "non_diegetic_music: A slow piano."), music=True)
    long = "a" * (pl.SOFT_LENGTH - len(GOOD_H3.rstrip()))
    assert "lean" not in broken(change("a red wool coat, short", f"a red wool coat{long}, short"))
    assert "lean" in broken(change("a red wool coat, short", f"a red wool coat{long}b, short"))


@pytest.mark.parametrize("text", ["", "\n\n", "[Shot 1]", "[footer]\n[header]", "non_diegetic_music:", "## Action\n###", "“", "<d>"])
@pytest.mark.parametrize("target", ["h3", "seedance", None])
def test_odd_texts_are_judged_without_a_crash(text, target):
    rows = pl.laws(text, target, None)
    assert all(h["line"] >= 1 for r in rows for h in r["hits"])
    assert {r["id"] for r in rows} >= {"buzzwords", "seen", "camera", "dead-time", "one-block"}


def test_the_chain_blocks_are_read_as_one_prompt():
    assert broken(CHAIN_TEXT) == {}
    loud = CHAIN_TEXT.replace(" No music.", "")
    assert broken(loud) == {"audio": [(4, "the footer does not say there is no music")]}


def test_the_seedance_grammar_overrules_two_laws_and_says_so():
    rows = {r["id"]: r for r in pl.laws("## Subject\nx\n", "seedance", 10)}
    assert rows["lean"]["state"] == rows["positive"]["state"] == "other"
    assert "Seedance grammar" in rows["positive"]["why"]


# ---------------------------------------------------------------- the gate: unchanged, and every failure has its line
SUBWAY = (ROOT / "pipelines/film/06-seedance/references/example-haunted-subway.md").read_text(encoding="utf-8")


def test_every_failure_of_the_lint_names_a_line_that_exists():
    text = re.search(r"```text\n(.*?)```", SUBWAY, re.S).group(1)
    wrecks = [("", {}), ("hello", {}), (text, {}), (text, dict(images=2, audios=1, duration=9)),
              (text.replace("## Camera", "## Kamera"), {}), (re.sub(r"(?m)^#+ .*$", "", text), {}),
              (text.replace("Highest-priority", "Some"), {}), (text.replace("Negative prompts", "Negatives"), {}),
              (text.replace("Reference fidelity", "Files"), {}), (text + "\n<<<image_1>>> at 3.5 seconds, grey, 0:07\n", {}),
              (text + "\n## Subject\n", {})]
    for t, kw in wrecks:
        res = pl.lint(t, **{"images": 4, "videos": 1, "audios": 0, "duration": 21, **kw})
        for name, ok, said in res["checks"]:
            for x in said if ok is False else []:
                assert getattr(x, "lines", None), (name, x)
                assert all(1 <= n <= max(t.count("\n") + 1, 1) for n in x.lines), (name, x)


def test_a_pose_is_named_by_its_line_in_the_file():
    text = "## Subject\nx\n\n## Action\nLead.\n### 00:00.000 One\nShe turns, chin tucked, over it.\n"
    name, ok, said = next(c for c in pl.lint(text)["checks"] if c[0].startswith("names moves"))
    assert ok is False and said[0].lines == (7,) and "line 7" in said[0]


# ---------------------------------------------------------------- on a job
def check(p, jid):
    L = fp.Ledger(str(p)).load()
    job = next(j for j in L.data["scenes"][0]["jobs"] if j["id"] == jid)
    return targets.prompt_check(L, job, comp(p, jid)[0]), L, job


def write_prompt(p, jid, text):
    f = touch(p / f"jobs/{jid}/prompt.txt", text)
    led = load(p)
    v = next(j for j in led["scenes"][0]["jobs"] if j["id"] == jid)["prompt"]["versions"][0]
    v["sha1"], v["bytes"] = fp.facts(f)[0], f.stat().st_size
    save(p, led)


def test_an_h3_job_is_checked_against_the_laws_only(proj, capsys):
    add_job(proj, "j1", refs=[("r010", "first")])
    write_prompt(proj, "j1", GOOD_H3.replace("under one bare bulb", "under epic light"))
    got, _, _ = check(proj, "j1")
    assert got["v"] == "v1" and got["broken"] == 1 and not any(r["gate"] for r in got["rows"])
    capsys.readouterr()
    fp.main(["package", str(proj), "j1"])
    out = capsys.readouterr().out
    assert "notice: prompt v1, No buzzwords: line 2, “epic”" in out


def test_a_seedance_job_shows_the_gate_beside_the_laws(proj):
    add_job(proj, "j2", target="seedance", route="fal-seedance", h3=None, duration=5)
    write_prompt(proj, "j2", "## Subject\nA stunning kitchen.\n")
    got, L, job = check(proj, "j2")
    gate = [r for r in got["rows"] if r["gate"]]
    assert any(r["state"] == "broken" for r in gate)
    assert next(r for r in got["rows"] if r["id"] == "buzzwords")["hits"][0] == {
        "line": 2, "words": "A stunning kitchen.", "says": "“stunning”"}
    # a package that does not compile: the laws still answer, the grammar says why it does not
    got = targets.prompt_check(L, job, None)
    assert [r["state"] for r in got["rows"] if r["gate"]] == ["other"]


def test_an_older_job_with_a_seedance_route_and_no_target_is_held_to_the_grammar(proj):
    add_job(proj, "j4", target=None, route="fal-seedance", h3=None)
    touch(proj / "jobs/j4/job.json", '{"route": "fal-seedance", "inputs": {"duration": 7, "reference_images": ["a.png"]}}')
    got, _, _ = check(proj, "j4")
    said = [h["says"] for r in got["rows"] if r["gate"] for h in r["hits"]]
    assert any("missing section" in x for x in said)
    touch(proj / "jobs/j4/job.json", '{"inputs": [1]}')  # hand-edited into something unreadable
    assert [r["state"] for r in check(proj, "j4")[0]["rows"] if r["gate"]] == ["other"]


def test_a_check_that_fails_takes_no_package_down(proj, capsys, monkeypatch):
    add_job(proj, "j1", refs=[("r010", "first")])
    monkeypatch.setattr(targets, "prompt_check", lambda *a: 1 / 0)
    monkeypatch.setattr(fp, "load_targets", lambda: targets)
    capsys.readouterr()
    assert fp.main(["package", str(proj), "j1"]) in (0, None)
    out = capsys.readouterr().out
    assert "notice: The prompt could not be checked" in out and "ZeroDivisionError" not in out


def test_no_prompt_and_a_prompt_file_that_is_gone(proj):
    add_job(proj, "j1", prompt=False)
    assert check(proj, "j1")[0] is None
    add_job(proj, "j3")
    (proj / "jobs/j3/prompt.txt").unlink()
    got, L, job = check(proj, "j3")
    assert got == {"v": "v1", "rows": [], "broken": 0, "gone": True}
    assert targets.prompt_notices(got) == ["prompt v1 could not be checked: its file is gone or does not read."]


def test_with_a_hand_written_job_json_the_file_the_runner_reads_is_checked(proj):
    add_job(proj, "j2", target="seedance", route="fal-seedance", h3=None, duration=5)
    sent = lambda name: touch(proj / "jobs/j2/job.json", json.dumps({"inputs": {"prompt_file": name, "duration": 5}}))
    touch(proj / "jobs/j2/prompt_v2.txt", "## Subject\nA stunning kitchen.\n")
    sent("prompt_v2.txt")
    got = check(proj, "j2")[0]
    assert got["v"] == "jobs/j2/prompt_v2.txt" and next(r for r in got["rows"] if r["id"] == "buzzwords")["hits"]
    sent("prompt.txt")  # the current version's own file
    got = check(proj, "j2")[0]
    assert got["v"] == "v1" and not next(r for r in got["rows"] if r["id"] == "buzzwords")["hits"]
    sent("gone.txt")
    assert check(proj, "j2")[0] == {"v": "jobs/j2/gone.txt", "rows": [], "broken": 0, "gone": True}
    touch(proj.parent / "outside.txt", "secret")
    sent("../../../outside.txt")
    got = check(proj, "j2")[0]
    assert got["gone"] and "outside the project" in got["v"]


def test_a_chain_job(proj):
    add_chain(proj)
    got, _, _ = check(proj, "c1")
    assert got["broken"] == 0, targets.prompt_notices(got)
