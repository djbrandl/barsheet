"""What a first draft assumed (desk/assumed.py): found in the forms the routines write, accepted and struck."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "film_production" / "desk"))
sys.path.insert(0, str(ROOT / "scripts" / "film_production"))

import assumed  # noqa: E402
import beats_check  # noqa: E402

STORY = """# The Hall

Logline: a door keeper lets nobody in. [added]

## Outline

1. The empty hall, one lamp.
2. A knock. [added]
3. Bronson crosses the floor,
   slowly, lamp in hand. [ADDED]
   - his shadow first
4. Morning.

## Open questions

- Who sent the dog?
- Is it winter,
  or autumn?
"""
EXAMPLE = (ROOT / "pipelines/film/01-premise/references/example-tavern.md").read_text(encoding="utf-8")
BEATS = EXAMPLE[EXAMPLE.index("SCENE 1"):EXAMPLE.index("\n## Shots\n") + 1].replace("Track: full\n\n", "")


def found(text):
    return [(x["line"], x["is"], x["text"], x["under"]) for x in assumed.find(text)]


def test_the_added_lines_and_the_questions_are_found_whole():
    assert found(STORY) == [
        (3, "added", "Logline: a door keeper lets nobody in.", 0), (8, "added", "A knock.", 0),
        (9, "added", "Bronson crosses the floor, slowly, lamp in hand.", 1), (16, "question", "Who sent the dog?", 0),
        (17, "question", "Is it winter, or autumn?", 0)]
    assert found("nothing here\n") == found("") == []


@pytest.mark.parametrize("text, said", [
    ("7. **Open questions**: Who sent the dog?\n", ["Who sent the dog?"]),
    ("**Open questions**\n- Who?\n- Why?\n\n**Cast**\n- Ann\n", ["Who?", "Why?"]),
    ("7. **Open questions**:\n   - Who?\n8. More.\n", ["Who?"]),
    ("### Open question\nWho sent the dog?\n### Cast\nAnn\n", ["Who sent the dog?"]),
    ("## Open questions\n\nNone.\n", []), ("Open questions: none yet\n", []), ("Open questions:\n", []),
    ("## Open questions\n- Who? [left open]\n", [])])
def test_open_questions_in_the_ways_they_are_written(text, said):
    assert [x["text"] for x in assumed.find(text)] == said


def test_accept_keeps_and_strike_removes():
    out = assumed.settle(STORY, "story", {3, 16}, {8, 9, 17})
    assert out == """# The Hall

Logline: a door keeper lets nobody in.

## Outline

1. The empty hall, one lamp.
2. Morning.

## Open questions

- Who sent the dog? [left open]
"""
    assert assumed.find(out) == []
    rest = assumed.settle(STORY, "story", {3}, set())
    assert [x[0] for x in found(rest)] == [8, 9, 16, 17] and rest.replace("in.\n", "in. [added]\n", 1) == STORY


def test_a_question_on_its_labels_line_leaves_the_label():
    text = "7. **Open questions**: Who sent the dog?\n"
    out = assumed.settle(text, "story", set(), {1})
    assert out == "7. **Open questions**: none\n" and assumed.find(out) == []


def test_a_struck_scene_takes_its_lines_and_no_other_scenes_id():
    text = "## s01 The hall\nPurpose: x\n\n## s02 The dog [added]\nPurpose: y\n\nHe barks. [added]\n\n## s03 Morning\nPurpose: z\n"
    assert found(text) == [(4, "added", "s02 The dog", 2), (7, "added", "He barks.", 0)]
    assert assumed.settle(text, "script", {7}, {4}) == "## s01 The hall\nPurpose: x\n\n## s03 Morning\nPurpose: z\n"
    assert assumed.settle(text, "script", {4}, {7}) == text.replace("\n\nHe barks. [added]", "").replace(" [added]", "")


@pytest.mark.parametrize("accept, strike", [({1}, set()), ({8}, {8}), (set(), set()), (set(), {99})])
def test_a_line_that_is_not_one_of_them_is_refused(accept, strike):
    with pytest.raises(ValueError, match="Look again"):
        assumed.settle(STORY, "story", accept, strike)


def test_nothing_left_is_refused():
    with pytest.raises(ValueError, match="nothing of the text"):
        assumed.settle("A knock. [added]\n", "story", set(), {1})


def test_struck_beats_keep_the_count_and_the_structure_in_order():
    first, second, eighth, last = (x["line"] for x in assumed.find(BEATS))
    out = assumed.settle(BEATS, "beats", {second}, {first, eighth, last}, beats_check)
    plan = beats_check.load_plan(out, True)
    assert beats_check.check(plan, True)[0] == [] and "Count: 8 beats" in out
    assert [n for n, _ in plan.beats] == list(range(1, 9)) and "[added]" not in out
    ends = [x.rsplit("beat", 1)[1] for x in plan.sections["structure"] if x.startswith("D")]
    assert ends == [" 1", " 2", "s 3-4", "s 5-6", " 7", " 8"]


def test_beats_that_would_leave_a_part_of_the_structure_empty_are_refused():
    first, second, *_ = (x["line"] for x in assumed.find(BEATS))
    with pytest.raises(ValueError, match="D1 of the structure holds no beat"):
        assumed.settle(BEATS, "beats", set(), {first, second}, beats_check)


def test_windows_line_ends_are_read():
    assert found(STORY.replace("\n", "\r\n")) == found(STORY)
