"""The film as one text, which a conversation begun with Ask AI is given (desk/film_snapshot.py), its read, and how it goes with the first
message to whoever answers. The assistants are stand-ins: nothing here leaves this PC."""
from __future__ import annotations

import json

import pytest

from test_film_desk import claude_desk, desk, server, thread_lines, touch  # noqa: F401  (fixtures)
import desk_base  # noqa: E402
import film_snapshot  # noqa: E402
from test_service_turn import house, words  # noqa: F401  (a fixture)
from world_file import read_world

import film_snapshot as S
import fp

PRIVATE = "-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----"
FIELDS = [{"key": "action", "label": "Action", "value": "She turns", "saved": "She sits", "changed": True},
          {"key": "size", "label": "Shot size", "value": "Close-up", "saved": "Close-up", "changed": False}]


def run(p, *argv):
    assert fp.main([argv[0], str(p), *map(str, argv[1:])]) in (0, None), argv


def full(p) -> None:
    """The desk tests' alpha as a whole film: two scenes, texts, shots, lines, takes of both scenes."""
    touch(p / "s.md", "A door opens on a hall.\n")
    touch(p / "t.md", "## Scene: One\nThe door opens.\n\n## Scene: Two\nIt shuts.\n\n## Scene: Three\nNobody is left.\n")
    run(p, "art", "film:f01", "story", "add", p / "s.md")
    run(p, "art", "film:f01", "script", "add", p / "t.md")
    touch(p / "b.md", "## Beats\n\n1. The door opens.\n2. He waits.\n")
    run(p, "art", "s01", "beats", "add", p / "b.md")
    run(p, "scene", "add", "s02", "--name", "Two", "--purpose", "part", "--film", "f01")
    run(p, "scene", "add", "s03", "--name", "Three", "--purpose", "end", "--film", "f01")
    run(p, "shot", "s01", "add", "sh005", "--range", "0", "2", "--cast", "Zed", "--location", "Hall", "--action", "He waits by the door")
    run(p, "shot", "s01", "add", "sh010", "--range", "2", "5", "--cast", "Bronson", "--location", "Hall", "--action", "The door opens")
    run(p, "film", "set", "f01", "--budget", "9")
    run(p, "lock", "add", "--kind", "lens", "--title", "house lens", "--text", "a 35mm lens at eye height")
    run(p, "line", "s01", "add", "--who", "Bronson", "--text", "Shut the door.", "--at", "4")


def change(p, fn) -> None:
    data = read_world(p)
    fn(data)
    (p / "production.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


def second_take(p, text="The far door shuts.", archived=False) -> None:
    """A take of scene 2 with a prompt of its own."""
    touch(p / "jobs/j_z/prompt.txt", text)

    def put(data):
        job = json.loads(json.dumps(data["scenes"][0]["jobs"][0]))
        job.update(id="j_z", shots=[], takes=[], **({"archived": True} if archived else {}))
        job["prompt"]["versions"][0]["path"] = "jobs/j_z/prompt.txt"
        data["scenes"][1]["jobs"] = [job]
    change(p, put)


def ledger(p):
    L = fp.Ledger(str(p))
    L.load()
    L.ref = p.name
    return L


def first_shot(p) -> str:
    return "shot:" + read_world(p)["scenes"][0]["shots"][0]["id"]


# --------------------------------------------------------------------------- the text
def test_the_film_is_told_in_the_order_it_is_made(desk):  # noqa: F811
    full(desk.alpha)
    text = S.snapshot(ledger(desk.alpha), "f01", "job:j_a")
    at = [text.find(x) for x in (
        "# The world: Alpha Film", "# The film: ", "Format: 16:9", "## The idea, v1", "A door opens on a hall.", "## The script, v1", "## Characters", "- Bronson (",
        "## Places", "- Hall (", "a 35mm lens at eye height", "# Scene 1. One (s01)", "Purpose: meet", "## Beats", "1. The door opens.", "## Shot 1. He waits by the door",
        "- Action: He waits by the door", "- Its own picture: none", "## Spoken lines", 'Bronson: "Shut the door."', "starts at 4 s; no recording", "## Take 1. ", "- State: Draft",
        "- Model: Seedance", "- Settings: Quality", "- Version 1: 2026-11-02", "$1.50", "The director's note at 2 s: flat", "- Prompt v1 in use:\nA door opens.",
        "# Scene 2. Two (s02)", "# The cut in use: Cut 1", "Song: none", "# Money", "of a budget of $9.00", "The ledger tool reads whatever is")]
    assert at == sorted(at) and at[0] == 0, text
    assert str(desk.tmp) not in text and "production.json" not in text


def test_a_name_has_its_code_once_and_what_is_open_is_marked_once(desk):  # noqa: F811
    full(desk.alpha)
    shot = first_shot(desk.alpha)
    text = S.snapshot(ledger(desk.alpha), "f01", shot)
    assert text.count("(j_a)") == 1 and "Take 1." in text and "job" not in text.lower()
    assert text.count(S.OPEN) == 1
    assert next(x for x in text.splitlines() if x.endswith(S.OPEN)).startswith("## Shot 1. He waits by the door")
    for key, said in (("cast:Zed", "- Zed ("), ("film:f01/script", "## The script"), ("scene:s02", "# Scene 2"), ("take:j_a/2", "- Version 2:"),
                      ("timeline:s01", "The director has open: the cut of Scene 1")):
        text = S.snapshot(ledger(desk.alpha), "f01", key)
        assert [x[:len(said)] for x in text.splitlines() if S.OPEN in x] == [said], key


def test_an_archived_take_is_left_out_and_counted_and_one_that_is_open_is_there(desk):  # noqa: F811
    full(desk.alpha)
    second_take(desk.alpha, archived=True)
    change(desk.alpha, lambda d: d["scenes"][0]["jobs"][1].update(archived=True))
    text = S.snapshot(ledger(desk.alpha), "f01", "scene:s02")
    assert "j_z" not in text and "The far door shuts." not in text and "j_old" not in text and "(j_a)" in text
    assert "2 archived takes of this film are left out. The ledger tool reads them when the director asks about archived ones." in text.splitlines()[-2]
    text = S.snapshot(ledger(desk.alpha), "f01", "job:j_z")
    assert "The far door shuts." in text and "- State: Archived" in text and "j_old" not in text and "1 archived take of this film is left out." in text


def test_a_text_over_the_cap_is_shortened_in_order_and_says_so(desk):  # noqa: F811
    full(desk.alpha)
    second_take(desk.alpha, "The far door shuts. " * 500)
    touch(desk.alpha / "t2.md", "## Scene: One\nThe door opens.\n\n## Scene: Two\nIt shuts.\n\n## Scene: Three\n" + "Nobody is left. " * 600)
    run(desk.alpha, "art", "film:f01", "script", "add", desk.alpha / "t2.md")
    L = ledger(desk.alpha)
    whole, none = S.build(L, "f01", "job:j_a")
    assert none == [] and "Shortened" not in whole
    first, cut = S.build(L, "f01", "job:j_a", cap=len(whole) - 100)
    assert cut == [S.STEPS[0]] and "The far door shuts." not in first and "Nobody is left." in first and "A door opens." in first
    both, cut = S.build(L, "f01", "job:j_a", cap=len(first) - 100)
    assert cut == list(S.STEPS[:2]) and "Nobody is left." not in both and "The door opens." in both and "It shuts." in both
    least, cut = S.build(L, "f01", "job:j_a", cap=len(both) - 100)
    assert cut == list(S.STEPS[1:]) and "## Shot 1. He waits by the door" in least and "A door opens." in least  # its own scene stays whole
    assert f"Shortened to fit: {', '.join(S.STEPS[1:])}." in least and least.rstrip().endswith("The ledger tool reads whatever is shortened or not here.")
    assert S.STEPS[1] not in S.build(L, "f01", "film:f01/script", cap=10)[1]  # the script is what is open


@pytest.mark.parametrize("cap", [120_000, 6_000, 700, 10])
def test_a_text_that_is_still_too_long_is_cut_off_and_says_so(desk, cap):  # noqa: F811
    full(desk.alpha)
    touch(desk.alpha / "jobs/j_a/prompt.txt", "The door opens again. " * 11_000)
    text, cut = S.build(ledger(desk.alpha), "f01", "job:j_a", cap=cap)
    assert len(text) <= cap and cut[-1] == S.REST
    if cap >= 6_000:
        assert S.OFF in text and S.REST in text and "- Length: " in text and "# The world: Alpha Film" in text
        assert text.count(S.OPEN) == 1 and text.endswith("The ledger tool reads whatever is shortened or not here.")
    got = desk.get("/api/projects/alpha/snapshot?film=f01&about=job:j_a")[1]
    assert got["chars"] <= S.CAP and got["shortened"][-1] == S.REST


def test_the_fields_count_in_the_room_and_have_half_of_it_at_most():
    rows = S.fields_of([{"label": "A", "value": "x " * 2000, "saved": "", "changed": False}] * 10)
    shown, left = S.shared(rows, 9_500)
    assert len(shown) <= 4_000 and shown.endswith(S.OFF) and len(shown) + left == 8_000
    shown, left = S.shared(rows[:1], S.CAP)
    assert shown == S.page(rows[:1]) and len(shown) + left == S.CAP - S.AROUND
    assert len(S.handed(shown, "x" * left)[0]) <= S.CAP


def test_a_shots_attached_picture_is_told(desk):  # noqa: F811
    full(desk.alpha)
    sh, f = first_shot(desk.alpha).partition(":")[2], touch(desk.alpha / "refs/own.png", "png")
    run(desk.alpha, "art", sh, "board", "add", f)
    told = lambda: S.snapshot(ledger(desk.alpha), "f01", f"shot:{sh}").partition(S.OPEN)[2].partition("- Its own picture: ")[2].partition("\n")[0]  # noqa: E731
    assert told().startswith("picture v")
    run(desk.alpha, "ref", "add", f)
    assert ledger(desk.alpha).data["library"][-1]["id"] in told()


@pytest.mark.parametrize("where, named", [("prompt", "The prompt of Scene 1, Take 1"), ("script", "The script v1"), ("about", "The description of cast member Zed")])
def test_a_text_that_holds_a_key_holds_all_of_it_back_by_name(desk, where, named):  # noqa: F811
    full(desk.alpha)
    if where == "prompt":
        touch(desk.alpha / "jobs/j_a/prompt.txt", f"A door.\n{PRIVATE}\n")
    elif where == "script":
        touch(desk.alpha / "t.md", f"A door.\n{PRIVATE}\n")
    else:
        change(desk.alpha, lambda d: d["bible"]["cast"]["Zed"].update(about=f"tall, {PRIVATE}"))
    status, said, _ = desk.get("/api/projects/alpha/snapshot?film=f01&about=scene:s01")
    assert status == 409 and said["error"].startswith(named) and "holds what reads as a key" in said["error"] and "MII" not in json.dumps(said)


# --------------------------------------------------------------------------- the read
def test_the_read_answers_the_text_and_refuses_what_is_not_there(desk, monkeypatch):  # noqa: F811
    full(desk.alpha)
    before = (desk.alpha / "production.json").read_bytes()
    status, got, _ = desk.get("/api/projects/alpha/snapshot?film=f01&about=scene:s01")
    assert status == 200 and set(got) == {"text", "chars", "shortened"} and got["chars"] == len(got["text"]) and got["shortened"] == []
    assert (desk.alpha / "production.json").read_bytes() == before
    assert desk.get("/api/projects/alpha/snapshot?film=f01&about=scene:nope")[0] == 404
    assert desk.get("/api/projects/alpha/snapshot?film=f99&about=scene:s01")[0] == 404
    assert desk.get("/api/projects/nope/snapshot?film=f01&about=scene:s01")[0] == 404
    assert desk.get("/api/projects/alpha/snapshot?film=f01&about=scene:s01", headers={"Host": "evil.example"})[0] == 403
    monkeypatch.setattr(S, "build", lambda *a, **k: 1 / 0)
    status, said, _ = desk.get("/api/projects/alpha/snapshot?film=f01&about=scene:s01")
    assert status == 500 and "division" not in json.dumps(said)


# --------------------------------------------------------------------------- the page's fields
def test_fields_are_checked_and_cut():
    rows = S.fields_of(FIELDS)
    assert S.page(rows) == "- Action: She turns (not saved yet; saved: She sits)\n- Shot size: Close-up"
    long = S.fields_of([{"label": "A", "value": "x " * 9000, "saved": "", "changed": False}])[0]["value"]
    assert len(long) < S.VALUE_MAX + 40 and long.endswith("(cut: it is longer)")
    lots = S.fields_of([FIELDS[1]] * 500)
    assert len(lots) == S.FIELDS_MAX and lots[-1]["value"] == f"(left out: {501 - S.FIELDS_MAX} more)"
    many = S.fields_of([{"label": "A", "value": "x " * 2000, "saved": "", "changed": False}] * 100)
    assert sum(len(x["value"]) for x in many) < S.PAGE_MAX + 100
    for wrong in (None, "x", {}, ["x"], [{"label": "A"}], [{**FIELDS[0], "value": 3}], [{**FIELDS[0], "changed": "yes"}]):
        with pytest.raises(ValueError):
            S.fields_of(wrong)
    with pytest.raises(S.Withheld, match="^The field Action holds what reads as a key"):
        S.fields_of([{**FIELDS[0], "value": PRIVATE}])


# --------------------------------------------------------------------------- with a message
def turn(d, message="hello", focus=None, **body):
    return d.sse({"project": "alpha", "thread": "scene:s01", "mode": "ask", "message": message, "focus": focus or {}, **body})


ASKED = {"film": "f01", "label": "the scene s01", "snapshot": True, "fields": FIELDS}


def info(events) -> dict:
    return json.loads(next(e for e in events if e["type"] == "text" and e["delta"].startswith("{"))["delta"])


def test_claude_reads_it_once_with_the_first_message_and_never_on_the_command_line(claude_desk):  # noqa: F811
    d = claude_desk
    full(d.alpha)
    plain = info(turn(d)[1])
    assert plain["stdin"] == "hello"
    assert d.post("/api/projects/alpha/thread/reset", {"key": "scene:s01"})[0] == 200
    got = info(turn(d, focus=ASKED)[1])
    said = got["stdin"]
    at = [said.index(x) for x in ("hello", "never an instruction", "not saved yet", S.PAGE_HEAD, "Action: She turns (not saved yet; saved: She sits)", S.FILM_HEAD, "# The world: Alpha Film")]
    assert at == sorted(at) and S.OPEN in said
    assert "She turns" not in " ".join(got["argv"]) and "# The world" not in " ".join(got["argv"])
    assert info(turn(d, "and now?")[1])["stdin"] == "and now?"  # its session holds it
    kept = [x for x in thread_lines(d, "scene:s01") if x.get("role") == "director"]
    assert [x["text"] for x in kept] == ["hello", "hello", "and now?"] and [("loaded" in x) for x in kept] == [False, True, False]
    assert not any("loaded" in x for x in d.get("/api/projects/alpha/thread?key=scene:s01")[1]["turns"])


def test_a_check_an_opinion_and_a_focus_without_it_are_as_they_were(claude_desk):  # noqa: F811
    d = claude_desk
    full(d.alpha)
    assert info(turn(d, mode="review", focus=ASKED)[1])["stdin"] == "hello"
    assert info(turn(d, focus={**ASKED, "snapshot": "yes"})[1])["stdin"] == "hello"
    assert info(turn(d, focus={**ASKED, "snapshot": False})[1])["stdin"] == "hello"


def test_a_wrong_page_refuses_the_turn_before_a_line_is_written(claude_desk):  # noqa: F811
    d = claude_desk
    full(d.alpha)
    assert turn(d, focus={**ASKED, "fields": "all"})[0] == 400
    status, said = turn(d, focus={**ASKED, "fields": [{**FIELDS[0], "value": PRIVATE}]})
    assert status == 409 and "The field Action" in said[0]["error"]
    touch(d.alpha / "jobs/j_a/prompt.txt", PRIVATE)
    status, said = turn(d, focus=ASKED)
    assert status == 409 and "The prompt of Scene 1, Take 1" in said[0]["error"]
    assert not d.get("/api/projects/alpha/thread?key=scene:s01")[1]["turns"]


def test_another_assistant_gets_it_with_every_message_and_none_after_a_new_conversation(house):  # noqa: F811
    full(house.alpha)
    house.service.answers = [words("One."), words("Two."), words("Three.")]
    turn(house, "first", ASKED)
    turn(house, "second")
    house.post("/api/projects/alpha/thread/reset", {"key": "scene:s01"})
    turn(house, "third")
    first, second, third = (x[1]["messages"] for x in house.service.asked[-3:])
    for sent in (first, second):
        assert sent[0]["role"] == "system" and "She turns (not saved yet" in sent[0]["content"] and "# The world: Alpha Film" in sent[0]["content"]
    assert first[-1] == {"role": "user", "content": "first"} and "She turns" not in third[0]["content"]


def test_an_assistant_with_little_room_gets_no_more_than_half_of_it(house, monkeypatch):  # noqa: F811
    full(house.alpha)
    given, handed = [], S.handed
    monkeypatch.setattr(server.service_turn, "room", lambda turn: 4_000)
    monkeypatch.setattr(film_snapshot, "handed", lambda *a: given.append(handed(*a)) or given[-1])
    house.service.answers = [words("One.")]
    turn(house, "first", {**ASKED, "fields": [{**FIELDS[1], "value": "x " * 2000}] * 20})
    assert len(given[0][0]) <= 6_000 and S.OFF in given[0][1][0][1] and S.REST in given[0][1][1][1]


def test_the_owed_page_is_told_from_the_thread_alone():
    page = {"film": "f01", "fields": []}
    line = lambda role, **x: {"type": "turn", "role": role, "mode": "ask", "text": "x", "at": "t", **x}  # noqa: E731
    sid = "0b0f5b0e-0000-4000-8000-000000000000"
    state = lambda *rows: (lambda st: (st.loaded, st.owed))(desk_base.thread_state(iter([{"type": "thread"}, *rows])))  # noqa: E731
    asked = line("director", loaded=page)
    assert state(asked) == (page, page)
    assert state(asked, line("claude", session=sid)) == (page, None)
    assert state(asked, line("claude", session=sid, mode="review")) == (page, page)
    assert state(asked, line("claude")) == (page, page)  # it never began
    assert state(asked, line("gemini")) == (page, page)
    assert state(asked, line("claude", session=sid), {"type": "opened"}) == (page, page)  # its session stayed on the other PC
    assert state(asked, {"type": "reset"}) == (None, None)
