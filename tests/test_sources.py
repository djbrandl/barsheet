"""What each thing was made from (core/sources.py): kept by every save, compared by fp affected, and "still right"."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from world_file import read_world  # noqa: E402
from test_film_desk import touch  # first: it puts the scripts on the path

import fp
from film_production.core import sources
from test_film_production import QUICK_PLAN

BEATS = "# Beats\n\n1. A door.\n2. It opens.\n"


@pytest.fixture
def p(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("FILM_DESK_PRESS", "1")
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "doors"
    run("init", p, "--title", "Doors", "--length", "10")
    for kind in ("story", "script"):
        run("art", p, "film:f01", kind, "add", touch(p / f"story/{kind}_v001.md", f"# {kind}\n"))
    run("scene", p, "add", "s01", "--name", "One", "--purpose", "meet")
    run("art", p, "s01", "beats", "add", touch(p / "scenes/s01/beats_v001.md", BEATS))
    run("art", p, "s01", "plan", "add", touch(p / "scenes/s01/plan_v001.md", QUICK_PLAN))
    return p


def run(cmd, p, *args) -> None:
    assert fp.main([cmd, str(p), *map(str, args)]) in (0, None), args


def ledger(p) -> fp.Ledger:
    return fp.Ledger(str(p)).load()


def found(p, *kinds) -> list[tuple[str, str]]:
    return [(x["item"], x["text"]) for x in fp.affected(ledger(p)) if x["kind"] in kinds]


def test_every_version_keeps_what_it_was_made_from(p):
    data = ledger(p).data
    of = lambda owner, kind: sources.slot(owner, kind)["versions"][0]["sources"]  # noqa: E731
    film, sc = data["films"][0], data["scenes"][0]
    assert of(film, "script")["story"]["v"] == "v1" and of(sc, "beats")["script"]["v"] == "v1"
    assert of(sc, "plan")["beats"] == {"v": "v1", "sha1": sources.slot(sc, "beats")["versions"][0]["sha1"]}
    assert not found(p, "older-than", "older-guide")


def test_going_back_a_version_marks_what_was_written_from_the_newer_one(p):
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v002.md", "# another\n"))
    assert [x for x, _ in found(p, "older-than")] == ["rung:s01/beats"]
    run("art", p, "s01", "beats", "add", touch(p / "scenes/s01/beats_v002.md", BEATS + "3. It shuts.\n"))
    assert [x for x, _ in found(p, "older-than")] == ["rung:s01/plan"]
    run("review", p, "film:f01", "script", "v1", "use")
    assert ("rung:s01/beats", "s01's current beats were written from script v2; the script in use is v1 again") in found(p, "older-than")
    run("review", p, "s01", "beats", "v1", "use")  # written from script v1: they agree again, and so does the plan
    assert found(p, "older-than") == []


def test_a_text_written_from_what_is_below_it_leaves_that_in_date_until_it_changes(p):
    late = lambda: time.sleep(1.1)  # noqa: E731  (a version's date is in whole seconds)
    run("film", p, "add", "--title", "Second")
    run("scene", p, "add", "s02", "--name", "Two", "--film", "f02")
    run("art", p, "s02", "beats", "add", touch(p / "scenes/s02/beats_v001.md", BEATS))
    late()
    run("art", p, "film:f02", "script", "add", "--from-below", touch(p / "story/f02/script_v001.md", "# Script\n\n## s02 Two\n"))
    assert found(p, "older-than") == [] and "sources" in ledger(p).data["scenes"][1]["artifacts"]["beats"]["versions"][0]
    run("art", p, "film:f02", "script", "add", touch(p / "story/f02/script_v002.md", "# Script\n\n## s02 Three\n"))
    assert [x for x, _ in found(p, "older-than")] == ["rung:s02/beats"]  # from here on it is judged as any other
    run("art", p, "s01", "beats", "add", "--from-below", touch(p / "scenes/s01/beats_v002.md", BEATS + "3. It shuts.\n"))
    assert [x for x, _ in found(p, "older-than")] == ["rung:s02/beats"]  # the plan it was written from agrees with it
    run("revert", p, last(p))
    assert [x for x, _ in found(p, "older-than")] == ["rung:s02/beats"] and sources.slot(ledger(p).data["scenes"][0], "beats")["current"] == "v1"
    assert fp.main(["art", str(p), "film:f02", "story", "add", "--from-below", str(touch(p / "story/f02/story_v001.md", "# A\n"))]) not in (0, None)


def test_what_is_still_right_leaves_the_list_and_undo_brings_it_back(p):
    run("art", p, "film:f01", "script", "add", touch(p / "story/script_v002.md", "# another\n"))
    run("still-right", p, "rung:s01/beats")
    assert found(p, "older-than") == []
    run("revert", p, last(p))
    assert [x for x, _ in found(p, "older-than")] == ["rung:s01/beats"]


def last(p) -> int:
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as out:
        run("history", p, "--json")
    said = json.loads(out.getvalue())
    return max(x["n"] for x in (said if isinstance(said, list) else said["changes"]))


def test_still_right_is_the_directors_and_needs_something_made(p, monkeypatch, capsys):
    assert fp.main(["still-right", str(p), "scene:s01"]) not in (0, None)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert fp.main(["still-right", str(p), "rung:s01/beats"]) not in (0, None)
    assert "still right as it is" in "".join(capsys.readouterr())


def test_a_sheet_from_before_a_new_description_is_only_worth_a_look(p):
    run("cast", p, "add", "Ada", "--about", "A tall woman.", "--sheet", touch(p / "refs/ada.png", b"\x89PNG\r\n\x1a\n"))
    assert sources.pictures_behind(ledger(p).data) == []
    n = len(fp.affected(ledger(p)))
    run("cast", p, "set", "Ada", "--about", "A short woman.", "--asked")
    assert [x["item"] for x in sources.pictures_behind(ledger(p).data)] == ["cast:Ada"]
    assert len(fp.affected(ledger(p))) == n  # not among what is out of date
    run("still-right", p, "cast:Ada")
    assert sources.pictures_behind(ledger(p).data) == []


def test_a_version_from_before_sources_were_kept_goes_by_its_date(p):
    old = read_world(p)
    for x in old["scenes"][0]["artifacts"]["beats"]["versions"]:
        x.pop("sources")
        x["date"] = "2026-12-01T10:00:00Z"
    (p / "production.json").write_text(json.dumps(old), encoding="utf-8")
    assert found(p, "older-than") == [("rung:s01/beats", "s01's current beats were registered before the current script")]
    run("scene", p, "set", "s01", "--name", "Other")  # an unrelated save says nothing for it
    assert "sources" not in ledger(p).data["scenes"][0]["artifacts"]["beats"]["versions"][0]


SCRIPT = """# Script

## s01 One

Action:
- NED: is not speaking here.

Dialogue:
- ADA: "It shuts." [added]
- NARRATOR: Nobody came.
- (none)

## s02 Two

Dialogue:
- ADA (quietly): It opens.
"""


def test_the_lines_a_script_has_its_people_say():
    from film_production.core import spoken
    said = spoken.lines_of(SCRIPT, ["Ada"])
    assert said == {"s01": [{"who": "Ada", "text": "It shuts."}, {"who": "narrator", "text": "Nobody came."}],
                    "s02": [{"who": "Ada", "text": "It opens."}]}
    assert spoken.waiting(said["s01"], [{"who": "Ada", "text": "It shuts."}]) == said["s01"][1:]


def test_a_line_whose_own_file_was_dropped_in_needs_no_voice(p):
    run("cast", p, "add", "Ada", "--about", "A tall woman.")
    run("line", p, "s01", "add", "--who", "Ada", "--text", "It shuts.")
    assert [x for x, _ in found(p, "missing")] == ["line:s01/l01"]
    run("audio", p, "s01", "add", touch(p / "audio/a.wav", b"RIFF" + bytes(40)), "--kind", "voice", "--line", "l01")
    assert found(p, "missing", "stale-voice") == []
    run("line", p, "s01", "set", "l01", "--text", "It opens.")  # the file says the old words
    assert [x for x, _ in found(p, "stale-voice")] == ["line:s01/l01"]
    run("audio", p, "s01", "add", touch(p / "audio/b.wav", b"RIFF" + bytes(44)), "--kind", "voice", "--line", "l01")
    run("audio", p, "s01", "set", "a01", "--mute", "on")
    assert found(p, "missing", "stale-voice") == []


def test_a_line_that_begins_with_a_name_of_the_scene_is_said_wherever_it_stands():
    from film_production.core import spoken
    text = ("## s01 Night\n\nPlace: The hall\nCast: Mira, The statue\nLength: 15 s\n\nThe torch: a cheap one.\n\nMIRA: My turn. `[added]`\n\n"
            "The Statue (low): Never. [added: that it speaks]\n\nNED: is no one here.\n\n## s02 Day\n\nMIRA: Gone.\n\nADA: Good.\n")
    assert spoken.lines_of(text, ["Ada"]) == {"s01": [{"who": "MIRA", "text": "My turn."}, {"who": "The Statue", "text": "Never."}],
                                              "s02": [{"who": "Ada", "text": "Good."}]}
    assert spoken.lines_of(text, ["Mira"])["s01"][0]["who"] == "Mira"
