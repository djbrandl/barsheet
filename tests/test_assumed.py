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
    ("## Open questions\n- Who? [left open]\n", []),
    ("## Open questions\n\nThese are yours to settle.\n\n- Who?\n- Why?\n\nNothing else is open.\n", ["Who?", "Why?"]),
    ("## Open questions\n\nThe boat is hired for one night only.\nWho pays for it?\nWhen?\n\nIs it winter?\n",
     ["Who pays for it?", "When?", "Is it winter?"]),
    ("## Open questions\n\nMara's coat is not settled.\nThe dog has no name.\n", ["Mara's coat is not settled.", "The dog has no name."]),
    ("**Open questions:** none\n\nWhat a night?\n", []), ("## Open questions\n\nNone.\n\nWhat a night?\n", []),
    ("## Open questions\n- None.\n\nWhat a night?\n", []), ("**Open questions**\n\nnone yet\n\nWhat a night?\n", []),
    ("## Open questions\n\nNone yet.\n\n- Who sent the dog?\n", ["Who sent the dog?"]),
    ("Open questions:\nWho owns the boat?\nIs Mara alive?\nLength: 30 s\n", ["Who owns the boat?", "Is Mara alive?"]),
    ("## Open questions\n\nNone.\n\nLength: 30 s\n", [])])
def test_open_questions_in_the_ways_they_are_written(text, said):
    assert [x["text"] for x in assumed.find(text)] == said


def test_accept_keeps_and_strike_removes():
    out = assumed.settle(STORY, "story", {3, 16}, {8, 9, 17})
    assert out == """# The Hall

Logline: a door keeper lets nobody in.

## Outline

1. The empty hall, one lamp.
   - his shadow first
2. Morning.

## Open questions

- Who sent the dog? [left open]
"""
    assert assumed.find(out) == []
    rest = assumed.settle(STORY, "story", {3}, set())
    assert [x[0] for x in found(rest)] == [8, 9, 16, 17] and rest.replace("in.\n", "in. [added]\n", 1) == STORY


def test_a_paragraph_wrapped_before_a_capital_is_one_and_lines_of_their_own_are_not():
    text = ("The keeper climbs the long stair of the lighthouse and\nMara comes up behind, and neither of them speaks. [added]\n\n"
            "Bronson waits by the door for the dog to come back home.\nMara lights the second lamp at the head of the stair. [added]\n"
            "Place: the hall\nCast: Mara [added]\n")
    assert found(text) == [
        (1, "added", "The keeper climbs the long stair of the lighthouse and Mara comes up behind, and neither of them speaks.", 0),
        (5, "added", "Mara lights the second lamp at the head of the stair.", 0), (7, "added", "Cast: Mara", 0)]
    assert assumed.settle(text, "script", set(), {1}).startswith("\nBronson waits")


@pytest.mark.parametrize("text, said, left", [
    ("The hall is empty.\niPhone light on the wall. [added]\n", ["iPhone light on the wall."], "The hall is empty.\n"),
    ("Mara leaves. [added]\ne-mail arrives.\n", ["Mara leaves."], "e-mail arrives.\n"),
    ("Rain\nvan Gogh light on the wall. [added]\n", ["van Gogh light on the wall."], "Rain\n"),
    ("Mara crosses the hall and finds the lamp still burning low\nJonas waits outside in the rain [added]\n",
     ["Jonas waits outside in the rain"], "Mara crosses the hall and finds the lamp still burning low\n"),
    ("Mara crosses the hall and finds the lamp and turns it on\nvan Gogh light on the wall [added]\n",
     ["van Gogh light on the wall"], "Mara crosses the hall and finds the lamp and turns it on\n"),
    ("- a lamp\n  that gutters [added]\n- a door\n", ["a lamp that gutters"], "- a door\n")])
def test_a_strike_takes_no_words_of_the_line_beside_it(text, said, left):
    assert [x["text"] for x in assumed.find(text)] == said
    assert assumed.settle(text, "script", set(), {assumed.find(text)[0]["line"]}) == left


def test_a_question_on_its_labels_line_leaves_the_label():
    text = "7. **Open questions**: Who sent the dog?\n"
    out = assumed.settle(text, "story", set(), {1})
    assert out == "7. **Open questions**: none\n" and assumed.find(out) == []


def test_a_strike_takes_its_own_line_and_nothing_under_it():
    text = "## s01 The hall\nPurpose: x\n\n## s02 The dog [added]\nPurpose: y\n\nHe barks. [added]\n\n## s03 Morning\nPurpose: z\n"
    assert found(text) == [(4, "added", "s02 The dog", 2), (7, "added", "He barks.", 0)]
    assert assumed.settle(text, "script", {7}, {4}) == text.replace("## s02 The dog [added]\n", "").replace(" [added]", "")
    assert assumed.settle(text, "script", set(), {4, 7}) == "## s01 The hall\nPurpose: x\n\nPurpose: y\n\n## s03 Morning\nPurpose: z\n"
    assert assumed.settle("1. A knock. [added]\n   - twice\n   - the bell [added]\n2. Morning.\n", "story", {3}, {1}) == (
        "   - twice\n   - the bell\n1. Morning.\n")  # an accepted line and an unmarked one stay when the one above goes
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
    with pytest.raises(ValueError, match="It is all there is of this part of the scene: D1"):
        assumed.settle(BEATS, "beats", set(), {first, second}, beats_check)


def test_windows_line_ends_are_read():
    assert found(STORY.replace("\n", "\r\n")) == found(STORY)


def test_a_mark_that_says_what_was_added_is_one_and_a_line_about_the_mark_is_not():
    text = ("From story v1. A line marked `[added]` is not in the story.\n\nHis arms hang. `[added: the arms]`\n\n"
            "MIRA: My turn. `[added]`\n\nShe waits. [added: how long]\n")
    assert found(text) == [(3, "added", "His arms hang.", 0), (5, "added", "MIRA: My turn.", 0), (7, "added", "She waits.", 0)]
    assert assumed.settle(text, "script", set(), {5}).count("My turn") == 0


def test_an_added_item_says_where_it_ends():
    assert [(x["line"], x["end"]) for x in assumed.find(STORY)][:3] == [(3, 3), (8, 8), (9, 10)]


def test_a_beat_over_two_lines_is_changed_whole_and_words_in_brackets_are_words():
    text = "## Beats\n1. The door [creaking] opens and\n   she looks up. [added]\n2. Night.\n"
    assert [(n, w) for n, _, _, w in assumed.beat_lines(text, beats_check)] == [(1, "The door [creaking] opens and she looks up. [added]"), (2, "Night.")]
    assert assumed.reword(text, 1, "The door opens.", beats_check) == "## Beats\n1. The door opens.\n2. Night.\n"


def test_one_beat_gets_new_words_and_keeps_its_tags():
    text = "Conceit (echo): each move is answered\n\n## Structure\n1. not a beat\n\n## Beats\n1. A lamp.\n2. A knock. [added] [echo: a bark]\n\nCount: 2 beats\n"
    now = assumed.reword(text, 2, "  Three\nknocks. ", beats_check)
    assert now == text.replace("2. A knock. [added] [echo: a bark]", "2. Three knocks. [echo: a bark]")
    assert assumed.reword(text, 1, "Two lamps.", beats_check).splitlines()[3] == "1. not a beat"
    with pytest.raises(ValueError, match="needs words"):
        assumed.reword(text, 1, " ", beats_check)
    with pytest.raises(ValueError, match="no beat 3"):
        assumed.reword(text, 3, "x", beats_check)
