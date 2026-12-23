"""What came from the director's session notes does not leave this PC: the fields drafted from them, the names of the films and
scenes made from them, and what Claude said once it had them before it. Every text that is put together for Google is built here
and looked at. The notes are made up, Claude and Gemini are stand-ins, and nothing is sent."""
from __future__ import annotations

import json
import sys
import textwrap

import pytest

from test_cut_reel import film_of
from test_film_desk import server, touch
from test_gemini_turn import SAME, ask, desk, said, thread  # noqa: F401  (desk is a fixture)
from test_review_run import env, run  # noqa: F401  (env is a fixture)
from test_sessions import DRAFT, given

import consistency as C
import fp
import gemini_turn as G

sessions = fp.sessions
NOTES = "The party crossed the salt marsh at low water with one lamp between them.\nThe ferryman asked for a name instead of a coin.\n"
PRIVATE = ("salt marsh", "instead of a coin", "costs a name", "find the ferry", "Ferryman", "FERRYMAN", "marsh at dusk", "MARSH AT DUSK", "Night one")

# reads what it is told to, with the real tool's stream shapes, and says it again in its answer
READER = textwrap.dedent('''
    import json, os, sys
    msg = sys.stdin.buffer.read().decode("utf-8")
    out = lambda o: print(json.dumps(o), flush=True)
    out({"type": "system", "subtype": "init", "session_id": "11111111-2222-3333-4444-555555555555", "model": "claude-opus-5-6"})
    way, _, what = msg.partition(": ")
    used = {"file": ("Read", {"file_path": os.path.join(os.getcwd(), *what.split("/"))}), "fp": ("mcp__desk__fp", {"args": what.split()})}.get(way)
    got = ""
    if used:
        if way == "file":
            got = open(used[1]["file_path"], encoding="utf-8").read()
        elif "background" in what:
            got = next(f for f in json.load(open("production.json", encoding="utf-8"))["films"] if f["id"] == "f02")["background"]
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": used[0], "input": used[1]}]}})
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": got}]}]}})
    if way == "notes":
        got = what
    text = "It says: " + got if got else "A plain answer."
    out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}})
    out({"type": "result", "subtype": "success", "is_error": False, "duration_ms": 1})
''')


@pytest.fixture
def d(desk):
    """Alpha with session notes, and film f02 with a scene and a note made from them."""
    alpha = str(desk.projects / "alpha")
    touch(desk.projects.parent / "tools/fake_claude.py", READER)
    put(desk, op="session.add", title="Night one", text=NOTES)
    with given(DRAFT):
        assert fp.main(["session", alpha, "candidates", "n001", "-"]) in (0, None)
    put(desk, op="session.settle", id="n001", accept=["c01", "c02"], strike=[], added=["c01"])
    desk.scene = next(s["id"] for s in ledger(desk)["scenes"] if s["film"] == "f02")
    return desk


def put(d, **body) -> dict:
    status, out, _ = d.post("/api/projects/alpha/set", body, headers=SAME(d))
    assert status == 200, out
    return out


def ledger(d) -> dict:
    return json.loads((d.projects / "alpha/production.json").read_text(encoding="utf-8"))


def none_of(text: str) -> None:
    assert not [x for x in PRIVATE if x in text], text


def packet(d, key="project", film="f02", turns=()) -> G.Packet:
    return d.app.gemini_packet("alpha", d.app.thread_item("alpha", key), {"film": film}, list(turns), None)


def script(d, text: str) -> None:
    put(d, op="text.new", scope="film:f02", kind="script", text=text)


# --------------------------------------------------------------------------- the fields and the names
def test_no_text_for_google_holds_what_was_drafted_from_the_notes(d):
    script(d, "# THE FERRYMAN'S PRICE\n\nThe marsh at dusk\n\nShe steps into \u201cThe Ferryman\u2019s Price\u201d.\n")
    for key in ("project", "film:f02", "film:f02/script", f"scene:{d.scene}"):
        p = packet(d, key)
        text = p.text("Answer.", "Is The Ferryman's Price too long?")
        none_of(text)
        assert "# f02\n" in text and f"\n{d.scene}\n" in text and "Is f02 too long?" in text
        assert [x for x in p.left_out if "from your session notes in f02" in x]
    listed = d.get(f"/api/projects/alpha/gemini-sends?key=project&film=f02")[1]
    none_of(json.dumps(listed))
    assert not [x for x in listed["sent"] if "background of f02" in x] and [x for x in listed["left_out"] if f"in f02, {d.scene}:" in x]


def test_the_contradictions_read_holds_none_of_it_either(d):
    script(d, "# The Ferryman's Price\n\nShe steps off the boat.\n")
    given_, missing = C.sources(*d.app.load("alpha"))
    text = C.packet(given_).text(C.ASK, C.MESSAGE, C.INTRO)
    none_of(text + json.dumps(missing))
    assert "Script of f02 (f02)" in text and [x for x in missing if "from your session notes in f02" in x]
    view = d.get("/api/projects/alpha/consistency")[1]
    none_of(json.dumps(view["sends"]))
    assert not [x for x in view["sends"] if x.startswith("Background of f02")]


def test_what_the_director_writes_goes_and_undo_holds_it_back_again(d):
    before = packet(d).text("a", "q")
    n = put(d, op="film.set", fid="f02", title="The Crossing", background="My own words about it.")["change"]["n"]
    text = packet(d).text("a", "q")
    assert "My own words about it." in text and "The Crossing" in text and "costs a name" not in text
    script(d, "# The Ferryman's Price\n")  # the name from the notes stays out of a text that still has it
    none_of(packet(d).text("a", "q"))
    p = d.get(f"/api/projects/alpha/activity/preview?n={n}")[1]
    put(d, op="change.revert", n=n, seen=p["seen"])
    text = packet(d).text("a", "q")
    none_of(text)
    assert "My own words" not in text and "The Crossing" not in text and "f02" in before
    put(d, op="film.set", fid="f02", title="The Ferryman's Fee", about="About it, by hand.", background="By hand too.")
    put(d, op="scene.set", sid=d.scene, name="First light", purpose="They set off.")
    p = packet(d, f"scene:{d.scene}")
    assert "By hand too." in p.text("a", "q") and "First light" in p.text("a", "q") and "They set off." in p.text("a", "q")
    assert not [x for x in p.left_out if "session notes" in x]


def test_a_variant_of_such_a_film_is_held_to_the_same(d):
    put(d, op="film.fork", fid="f02", title="The Ferryman's Price (variant)")
    text = packet(d, "film:f03", "f03").text("a", "q")
    none_of(text)
    assert "f03" in text


QUOTE = "Said twice: she pays with her name,\nand nobody can call her back to the boat. Then she sleeps.\nThe last line."


def test_a_text_written_later_that_copies_the_notes_is_cut_there_and_keeps_its_lines(d):
    script(d, QUOTE)
    for text, left in ((packet(d).text("a", "q"), packet(d).left_out),
                       (C.packet(C.sources(*d.app.load("alpha"))[0]).text(C.ASK, C.MESSAGE, C.INTRO), C.sources(*d.app.load("alpha"))[1])):
        assert "nobody can call" not in text and "Said twice: " + sessions.CUT + "\n" in text and "Then she sleeps.\nThe last line." in text
        assert "1 passage of what goes: words of your session notes" in left
    source = next(s for s in C.sources(*d.app.load("alpha"))[0] if s["script"])
    assert source["text"].count("\n") == QUOTE.count("\n")
    told = packet(d, turns=[{"role": "director", "text": "The party crossed the salt marsh at low water with one lamp between them."}])
    assert "low water" not in told.text("a", "q") and "in this conversation, 1 passage of what goes: words of your session notes" in told.left_out


def test_a_name_somebody_else_has_is_left_as_it_is():
    film = {"id": "f02", "title": "Mara", "from_notes": ["title"]}
    data = {"title": "Alpha", "films": [film, {"id": "f03", "title": "The long road", "from_notes": ["title"]}], "scenes": [],
            "bible": {"cast": {"Mara": {}}}, "sessions": []}
    clean = sessions.unnamer(data)
    assert clean("Mara walks THE LONG ROAD, the long-road, the_long_road.png; along the long roads") == (
        "Mara walks f03, f03, f03.png; along the long roads")
    data["bible"]["cast"] = {}
    assert sessions.unnamer(data)("Mara, MARA, mara, Maras, Tamara") == "f02, f02, mara, Maras, Tamara"
    assert sessions.unnamer({**data, "films": []})("Mara") == "Mara"


def test_claudes_flags_stay_once_the_world_has_notes_and_are_counted(d, monkeypatch):
    alpha = str(d.projects / "alpha")
    flag = lambda who, text: fp.main(["flag", alpha, "add", "--by", who, "--item", "film:f02", "--text", text])
    assert flag("claude", "Her name was already given to someone.") in (0, None) and flag("director", "Look at the lamp.") in (0, None)
    p = packet(d)
    text = p.text("a", "q")
    assert "Look at the lamp." in text and "already given" not in text
    assert [x for x in p.left_out if x.startswith("1 open flag by Claude")]


# --------------------------------------------------------------------------- the conversation
WAYS = ["file: sessions/n001/notes.md", "fp: session alpha list --json", "fp: background alpha --film f02",
        'Draft the films and scenes from the session notes "Night one".']


@pytest.mark.parametrize("way", WAYS)
def test_what_claude_said_after_it_read_the_notes_stays_with_every_turn_that_goes_on_from_it(d, way):
    if way == WAYS[-1]:
        put(d, op="session.settle", id="n001", strike=["c03", "c04", "c05"])
    plain = lambda q, **b: d.sse({"project": "alpha", "thread": "project", "mode": "do" if q.startswith("Draft") else "ask", "message": q, "focus": {"film": "f01"}, **b})
    assert plain("before it")[0] == 200
    assert plain(way)[0] == 200
    plain("after it")  # the same session: it still holds them
    turns = thread(d)["turns"]
    assert [bool(t.get("from_notes")) for t in turns if t["role"] == "claude"] == [False, True, True]
    listed = d.get("/api/projects/alpha/gemini-sends?key=project&film=f01")[1]
    assert [x for x in listed["left_out"] if x.startswith("2 of this conversation's last replies")]
    assert ask(d, "and you?", focus={"film": "f01"})[0] == 200
    text = d.calls()[-1]["text"]
    none_of(text)
    assert "before it" in text and "after it" not in text and way.partition(": ")[2][:20] not in text.partition("Not included")[0] or way == WAYS[-1]
    d.post("/api/projects/alpha/thread/reset", {"key": "project"}, headers=SAME(d))
    plain("a new start")
    assert "from_notes" not in thread(d)["turns"][-1]


def test_a_turn_that_is_told_the_words_is_one_that_read_them(d):
    """The film's background stands in what every turn about that film is told."""
    d.sse({"project": "alpha", "thread": "film:f02", "mode": "ask", "message": "how long is it?"})
    assert thread(d, "film:f02")["turns"][-1]["from_notes"] is True
    put(d, op="film.set", fid="f02", about="By hand.", background="By hand.")
    d.post("/api/projects/alpha/thread/reset", {"key": "film:f02"}, headers=SAME(d))
    d.sse({"project": "alpha", "thread": "film:f02", "mode": "ask", "message": "how long is it?"})
    assert "from_notes" not in thread(d, "film:f02")["turns"][-1]


def test_no_second_opinion_of_gemini_on_such_a_reply(d):
    d.sse({"project": "alpha", "thread": "project", "mode": "ask", "message": WAYS[0], "focus": {"film": "f01"}})
    at = thread(d)["turns"][-1]["at"]
    status, events = d.sse({"project": "alpha", "thread": "project", "mode": "opinion", "of": at})
    assert status == 409 and "session notes" in events[0]["error"] and d.calls() == []
    status, out, _ = d.get(f"/api/projects/alpha/gemini-sends?key=project&film=f01&of={at}")
    assert status == 409 and "session notes" in out["error"]


def test_a_world_that_cannot_be_read_counts_as_read(d, monkeypatch):
    monkeypatch.setattr(sessions, "notes_words", lambda *a: 1 / 0)
    assert d.app.notes_reader("alpha")(["anything"]) is True


def test_the_platforms_conversation_is_held_to_every_worlds_notes(d, tmp_path):
    d.app.platform_dir = tmp_path / "platform"  # its discussion is written here, never in the repository
    d.app.platform_dir.mkdir()
    d.sse({"thread": "platform", "mode": "ask", "message": "notes: She pays with her name, and nobody can call her back to the boat."})
    d.sse({"thread": "platform", "mode": "ask", "model": "gemini", "message": "Is The Ferryman's Price done?"})
    text = d.calls()[-1]["text"]
    none_of(text)
    assert "pays with her name" not in text and "Is f02 done?" in text


def test_words_are_the_notes_by_eight_in_a_row_or_a_whole_short_text():
    L = type("L", (), {"data": {"films": [{"id": "f02", "about": "A lamp goes out.", "from_notes": ["about"], "background": "one two three four five six seven eight nine"}],
                                "scenes": [{"id": "s02", "purpose": "one two three four five six seven eight nine", "from_notes": ["purpose"]}]}})
    found = sessions.notes_words(fp, L)
    has = lambda text: sessions.has_notes_words(found, text)
    assert has('"x\\nTwo three, four five six seven eight nine"') and not has("two three four five six seven eight")
    assert has("Then a lamp goes out.") and not has("a lamp goes") and has(r"C:\w\sessions\n001\was_001.md") and not has("three sessions n1")


# --------------------------------------------------------------------------- the reviews
def from_notes(data: dict) -> None:
    """The world of the review tests, its film and scenes named and told from session notes, the names in texts of every kind."""
    data["films"][0].update(title="The Ferryman's Price", from_notes=["title"])
    for sc, name in zip(data["scenes"], ("The marsh at dusk", "The salt marsh")):
        sc.update(name=name, purpose="They find the ferry.", from_notes=["name", "purpose"])
        for sh in sc["shots"]:
            sh["action"] = "THE FERRYMAN'S PRICE stands on the bow"
    data["bible"]["cast"]["Ana"]["about"] = "as in The Ferryman's Price"
    data["bible"]["locations"]["Hall"]["about"] = "the marsh at dusk, seen from the hall"
    data["library"][0]["about"] = "a still of The Ferryman's Price"
    data["sessions"], data["sessions_seq"] = [{"id": "n001", "path": "sessions/n001/notes.md"}], 1


@pytest.mark.parametrize("key,extra", [
    ("take:j_a/1", ()), ("rung:s01/blockout", ()), ("rung:s01/previs", ()), ("rung:s01/stills", ()), ("shot:s01_01", ()),
    ("library:r001", ()), ("cast:Ana", ()), ("location:Hall", ()), ("film:f01", ("--max-mb", "100")),
    ("cast:Ana", ("--brief", "describe")), ("library:r001", ("--brief", "describe")), ("library:r002", ("--brief", "arc"))])
def test_no_review_request_holds_any_of_it(env, capsys, key, extra):
    touch(env.p / "jobs/j_a/prompt.txt", "THE FERRYMAN'S PRICE. She walks on. " + NOTES)
    touch(env.p / "sessions/n001/notes.md", NOTES)

    def change(data):
        from_notes(data)
        touch(env.p / "refs/the_ferryman_s_price.mp4", b"x" * 200)
        data["library"] = [data["library"][0], {**data["library"][0], "id": "r002", "path": "refs/the_ferryman_s_price.mp4", "kind": "video"}]
    L, _ = film_of(env.p)
    change(L.data)
    (env.p / "production.json").write_text(json.dumps(L.data), encoding="utf-8")
    code, out = run(env, key, *extra, capsys=capsys)
    assert code == 0, out
    request = out.partition("would send:")[0]
    none_of(request)
    assert "ferryman" not in request.lower()
    if key.startswith(("take", "rung", "shot", "film")):
        assert "from your session notes in " in out.partition("would send:")[2]
    code, out = run(env, key, *extra, "--go", capsys=capsys)
    sent = json.dumps([(c["args"], c["files"]) for c in env.calls()])
    assert sent != "[]" and "low water" not in sent and "ferryman" not in sent.lower() and "find the ferry" not in sent


def test_the_page_says_under_a_field_that_it_came_from_the_notes_and_the_reply_keeps_the_whole_sentence(d):
    film = next(f for f in d.get("/api/projects/alpha?film=f02")[1]["films"] if f["id"] == "f02")
    scene = next(s for s in d.get("/api/projects/alpha/model?film=f02")[1]["scenes"] if s["sid"] == d.scene)
    assert sorted(film["from_notes"]) == ["about", "background", "title"] and sorted(scene["from_notes"]) == ["name", "purpose"]
    ask(d, "how long is it?", focus={"film": "f02"})
    assert [x for x in thread(d)["turns"][-1]["tools"] if x.endswith("the id stands for the name")]
