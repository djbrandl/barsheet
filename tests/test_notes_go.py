"""What was made from session notes goes to Google like any other text of the world: a turn of Gemini, the contradictions, a
second opinion. The notes themselves and the campaign file are in nothing that goes, and a ledger with the marks an earlier
desk left opens as any other. The notes are made up, Claude and Gemini are stand-ins, and nothing is sent."""
from __future__ import annotations

import json
import textwrap

import pytest

from world_file import read_world  # noqa: E402
from test_film_desk import touch
from test_gemini_turn import SAME, ask, desk, thread  # noqa: F401  (desk is a fixture)
from test_sessions import DRAFT, given

import consistency as C
import fp

NOTES = "The party crossed the salt marsh at low water.\nOnly the notes say that the bell was cracked.\n"
OF_NOTES = "Only the notes say"

# answers with the notes' own words, as a turn that read them may
READER = textwrap.dedent('''
    import json, sys
    sys.stdin.buffer.read()
    out = lambda o: print(json.dumps(o), flush=True)
    out({"type": "system", "subtype": "init", "session_id": "11111111-2222-3333-4444-555555555555", "model": "claude-opus-5-6"})
    out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "They crossed the salt marsh at low water."}}})
    out({"type": "result", "subtype": "success", "is_error": False, "duration_ms": 1})
''')


@pytest.fixture
def d(desk, tmp_path):  # noqa: F811
    """Alpha with session notes and a campaign file, and film f02 with a scene made from the notes."""
    touch(desk.projects.parent / "tools/fake_claude.py", READER)
    camp = touch(tmp_path / "my campaign" / "camp.md", "# Campaign\n\nKept to myself.\n")
    put(desk, op="project.set", campaign_file=str(camp))
    put(desk, op="session.add", title="Night one", text=NOTES)
    with given(DRAFT):
        assert fp.main(["session", str(desk.projects / "alpha"), "candidates", "n001", "-"]) in (0, None)
    put(desk, op="session.settle", id="n001", accept=["c01", "c02"], strike=[], added=["c01"])
    put(desk, op="text.new", scope="film:f02", kind="script", text="# The Ferryman's Price\n\nShe steps off the boat.\n")
    return desk


def put(d, **body) -> dict:
    status, out, _ = d.post("/api/projects/alpha/set", body, headers=SAME(d))
    assert status == 200, out
    return out


def ledger(d) -> dict:
    return read_world(d.projects / "alpha")


def made(d) -> list[str]:
    """What the film and its scene took from the notes."""
    film = ledger(d)["films"][-1]
    scene = next(s for s in ledger(d)["scenes"] if s["film"] == "f02")
    return [film["title"], *film["background"].split("\n")[:1], scene["name"], scene["purpose"]]


def whole(d, text: str) -> None:
    flat = " ".join(text.split())
    assert not [x for x in made(d) if " ".join(x.split()) not in flat], text
    assert OF_NOTES not in text and "Kept to myself" not in text and "my campaign" not in text and "notes.md" not in text


def test_the_text_for_a_model_with_no_tools_holds_what_was_made_from_the_notes_and_not_the_notes(d):
    p = d.app.packet("alpha", d.app.thread_item("alpha", "project"), {"film": "f02"}, [], None)
    assert "the background of f02" in p.sent and not [x for x in p.sent + p.left_out if "notes" in x]
    whole(d, p.text("ask", "q"))


def test_gemini_is_told_what_was_said_with_the_notes_before_it(d):
    d.sse({"project": "alpha", "thread": "project", "mode": "ask", "message": "what happened?", "focus": {"film": "f02"}})
    assert ask(d, "Is The Ferryman's Price too long?", focus={"film": "f02"})[0] == 200
    (call,) = d.calls()
    assert OF_NOTES not in call["text"] and "Is The Ferryman's Price too long?" in call["text"]
    assert "They crossed the salt marsh at low water." in call["text"]  # what Claude said with the notes before it


def test_a_second_opinion_on_a_reply_that_had_the_notes_goes_whole(d):
    d.sse({"project": "alpha", "thread": "project", "mode": "do", "message": 'Draft the change to the campaign file from the session notes "Night one".', "focus": {"film": "f02"}})
    at = thread(d)["turns"][-1]["at"]
    assert d.sse({"project": "alpha", "thread": "project", "mode": "opinion", "of": at})[0] == 200
    assert "They crossed the salt marsh at low water." in d.calls()[-1]["text"]


def test_the_contradictions_are_looked_for_in_the_words_themselves(d):
    given_, missing = C.sources(*d.app.load("alpha"))
    text = C.packet(given_).text(C.ASK, C.MESSAGE, C.INTRO)
    assert "Background of The Ferryman's Price (f02)" in text and "She steps off the boat." in text and OF_NOTES not in text
    assert not [x for x in missing if "notes" in x]


def test_a_ledger_and_a_conversation_with_the_marks_of_an_earlier_desk_open(d):
    f = d.projects / "alpha/production.json"
    assert fp.main(["ref", str(f.parent), "want", "--kind", "image", "--about", "A bell", "--route", "krea2", "--prompt", "A bell on a sill"]) in (0, None)
    data = ledger(d)
    film, scene = data["films"][-1], next(s for s in data["scenes"] if s["film"] == "f02")
    film["from_notes"], scene["from_notes"] = ["about", "background", "title"], ["name", "purpose"]
    data["library"][0].update(from_notes=["prompt"], built_from={"prompt": [["films", "f02", "about"]]})
    f.write_text(json.dumps(data), encoding="utf-8")
    d.sse({"project": "alpha", "thread": "project", "mode": "ask", "message": "one", "focus": {"film": "f02"}})
    talk = next(p for p in f.parent.rglob("*.jsonl") if '"role"' in p.read_text(encoding="utf-8"))
    lines = [json.loads(x) for x in talk.read_text(encoding="utf-8").splitlines()]
    talk.write_text("".join(json.dumps({**x, **({"from_notes": True} if x.get("role") == "claude" else {})}) + "\n" for x in lines), encoding="utf-8")
    assert d.get("/api/projects/alpha")[0] == 200 and d.get("/api/projects/alpha/assets")[0] == 200
    assert thread(d)["turns"][-1]["text"] == "They crossed the salt marsh at low water."
    put(d, op="film.set", fid="f02", about="By hand.")
    assert ask(d, "and now?", focus={"film": "f02"})[0] == 200 and "They crossed the salt marsh at low water." in d.calls()[-1]["text"]
    n = max(x["n"] or 0 for x in fp.history(ledger(d)))  # what a load brought into shape has no number
    assert fp.main(["revert", str(d.projects / "alpha"), str(n)]) in (0, None) and ledger(d)["films"][-1]["about"] == film["about"]
