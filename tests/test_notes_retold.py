"""What Claude wrote after the world had session notes may retell them: every list of what goes to Google says so beside it, and
nothing is refused for it. Who wrote what is read off the ledger's own log. The notes are made up, Claude and Gemini are
stand-ins, and nothing is sent."""
from __future__ import annotations

import json
import os
import subprocess

import pytest

from test_cut_reel import film_of
from test_film_desk import REPO, touch
from test_film_desk_runs import rw, tool_done  # noqa: F401  (rw is a fixture)
from test_find import DOM, page_code
from test_gemini_turn import SAME, ask, desk, thread  # noqa: F401  (desk is a fixture)
from test_review_run import env, run  # noqa: F401  (env is a fixture)
from test_sessions import given

import fp

LINE = fp.sessions.RETOLD
NOTES = "The party crossed the salt marsh at low water with one lamp between them.\n"
TALE = "# The crossing\n\nThey wade over in the dark, sharing a light. [added]\n\n## Open questions\n\n- Who holds it?\n"


@pytest.fixture
def who(monkeypatch):
    """who("claude"), who("director"): whose the next commands of a terminal are."""
    def be(name):
        monkeypatch.setenv("CLAUDECODE", "1") if name == "claude" else monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    be("director")
    return be


def ok(world, *args) -> None:
    assert fp.main([args[0], str(world), *args[1:]]) in (0, None), args


def text(world, scope, kind, words=TALE) -> None:
    with given(words):
        ok(world, "art", scope, kind, "add", "-")


def notes(world) -> None:
    for f in world.rglob("*"):  # what the tests' worlds came with is from before
        if f.is_file():
            os.utime(f, (1.7e9, 1.7e9))
    ok(world, "session", "add", "--title", "Night one", "--file", str(touch(world.parent / "n.md", NOTES)))


def press(d, **body) -> dict:
    status, out, _ = d.post("/api/projects/alpha/set", body, headers=SAME(d))
    assert status == 200, out
    return out


def flagged(d, key="project") -> list[str]:
    """The rows of the chat's list that carry the line."""
    sent = d.get(f"/api/projects/alpha/gemini-sends?key={key}&film=f01")[1]["sent"]
    return [x.partition(". " + LINE)[0] for x in sent if x.endswith(LINE)]


def script_row(d) -> bool:
    return any("script" in x for x in flagged(d))


# --------------------------------------------------------------------------- the chat, and who wrote it when
def test_the_chats_list_says_it_of_what_claude_wrote_after_the_notes_and_of_nothing_else(desk, who):
    alpha = desk.projects / "alpha"
    who("claude")
    text(alpha, "film:f01", "story")
    who("director")
    assert flagged(desk) == []  # no notes yet
    notes(alpha)
    assert flagged(desk) == []  # written before them
    text(alpha, "film:f01", "script", "# By hand\n")
    assert flagged(desk) == []
    who("claude")
    text(alpha, "film:f01", "script")
    text(alpha, "s01", "beats", "1. They wade over.\n")
    who("director")
    assert len(flagged(desk)) == 1 and script_row(desk)
    assert len(rows := flagged(desk, "scene:s01")) == 2 and any("beats" in x for x in rows)
    ask(desk, "how long is it?", focus={"film": "f01"})  # it goes all the same, and the reply says it too
    assert "sharing a light" in desk.calls()[-1]["text"] and [x for x in thread(desk)["turns"][-1]["tools"] if x.endswith(LINE)]


def test_an_edit_by_the_director_takes_the_line_away_and_its_undo_brings_it_back(desk, who):
    alpha = desk.projects / "alpha"
    notes(alpha)
    who("claude")
    text(alpha, "film:f01", "script")
    who("director")
    now = lambda: fp.current(fp.slot("film", desk.app.load("alpha")[0].data["films"][0], "script"))
    cur = now()
    n = press(desk, op="text.amend", scope="film:f01", kind="script", v=cur["v"], text=TALE + "\nMine.\n", base=cur["sha1"])["change"]["n"]
    assert not script_row(desk)
    press(desk, op="change.revert", n=n, seen=desk.get(f"/api/projects/alpha/activity/preview?n={n}")[1]["seen"])
    assert script_row(desk)
    press(desk, op="text.new", scope="film:f01", kind="script", text="# My own\n")
    assert not script_row(desk)
    (alpha / now()["path"]).write_text("# Written over\n", encoding="utf-8")  # nobody knows by whom
    assert script_row(desk)


@pytest.mark.parametrize("kind", ["script", "beats"])
def test_accepting_what_a_draft_assumed_is_no_edit_of_the_words(desk, who, kind):
    alpha = desk.projects / "alpha"
    notes(alpha)
    who("claude")
    scope = "film:f01" if kind == "script" else "s01"
    text(alpha, scope, kind, TALE if kind == "script" else "SCENE 1\n\n1. They wade over. [added]\n2. The lamp goes out.\n\nCount: 2 beats\n")
    who("director")
    slot = lambda: (lambda L: fp.current(fp.slot(*(("film", L.data["films"][0]) if kind == "script" else ("scene", L.data["scenes"][0])), kind)))(desk.app.load("alpha")[0])
    cur = slot()
    line = next(i for i, x in enumerate((alpha / cur["path"]).read_text(encoding="utf-8").splitlines(), 1) if "[added]" in x)
    press(desk, op="text.settle", scope=scope, kind=kind, v=cur["v"], base=cur["sha1"], accept=[line])
    assert "[added]" not in (alpha / slot()["path"]).read_text(encoding="utf-8")
    assert [x for x in flagged(desk, "scene:s01") if kind in x]


def test_a_variants_copy_says_it_since_its_writer_is_not_known(desk, who):
    alpha = desk.projects / "alpha"
    notes(alpha)
    press(desk, op="text.new", scope="film:f01", kind="script", text="# My own\n")
    fid = press(desk, op="film.fork", fid="f01", title="Another") and desk.app.load("alpha")[0].data["films"][-1]["id"]
    sent = desk.get(f"/api/projects/alpha/gemini-sends?key=project&film={fid}")[1]["sent"]
    assert [x for x in sent if "script" in x and x.endswith(LINE)] and not script_row(desk)


def test_the_ledgers_facts_and_backgrounds_say_it_when_claude_wrote_some(desk, who):
    alpha = desk.projects / "alpha"
    notes(alpha)
    ok(alpha, "scene", "set", "s01", "--purpose", "A purpose of my own here.")
    assert flagged(desk) == []
    who("claude")
    ok(alpha, "scene", "set", "s01", "--purpose", "They wade over in the dark.")
    ok(alpha, "film", "set", "f01", "--background", "A light is shared between them.")
    assert [x.split(":")[0] for x in flagged(desk)] == ["facts from the ledger", "the background of f01"]


# --------------------------------------------------------------------------- the other lists
def test_contradictions_say_it_of_each_text(desk, who):
    alpha = desk.projects / "alpha"
    notes(alpha)
    who("claude")
    text(alpha, "film:f01", "script")
    ok(alpha, "cast", "add", "Mirel", "--about", "Carries the only light.")
    who("director")
    ok(alpha, "cast", "add", "Oswin", "--about", "Asks for nothing.")
    sends = [x for x in desk.get("/api/projects/alpha/consistency")[1]["sends"] if x.endswith(LINE)]
    assert len(sends) == 2 and sends[0].startswith("Cast: Mirel") and sends[1].startswith("Script of ")


@pytest.fixture
def world(env, who):
    """The world of the review tests with session notes, then Claude's prompt and words, and a picture and a clip of the library."""
    L, _ = film_of(env.p)
    (env.p / "production.json").write_text(json.dumps(L.data), encoding="utf-8")
    notes(env.p)
    return env


def request(env, capsys, key, *extra) -> list[str]:
    code, out = run(env, key, *extra, capsys=capsys)
    assert code == 0 and env.calls() == [], out
    return [x.partition(": ")[2].removesuffix(f". {LINE}") for x in out.splitlines() if x.startswith("  in the request: ") and x.endswith(LINE)]


CLIP = "library:r003"


@pytest.mark.parametrize("key,extra,names", [
    ("take:j_a/1", (), ["prompt v2 of j_a", "the description of cast Ana", "the shots of s01"]),
    ("rung:s01/blockout", (), ["the shots of s01"]), ("rung:s01/previs", (), ["the shots of s01"]),
    ("rung:s01/stills", (), ["the description of cast Ana", "the shots of s01"]),
    ("shot:s01_01", (), ["the description of cast Ana", "the shots of s01"]),
    ("cast:Ana", (), ["the description of cast Ana"]), ("location:Hall", (), []),
    ("film:f01", ("--max-mb", "100"), ["the shots of s01"]),
    (CLIP, (), ["the description of r003"]), (CLIP, ("--brief", "arc"), ["the description of r003"]),
    ("cast:Ana", ("--brief", "describe"), [])])  # that request holds no word of the world
def test_every_review_request_names_what_may_retell_them(world, who, capsys, key, extra, names):
    assert request(world, capsys, key, *extra) == []
    who("claude")
    text(world.p, "j_a", "prompt", "They wade over in the dark. The camera follows.\n")
    ok(world.p, "shot", "s01", "set", "s01_01", "--action", "She wades over with the light")
    ok(world.p, "cast", "set", "Ana", "--about", "carries the only light, red hair")
    ok(world.p, "ref", "set", "r003", "--about", "a crossing in the dark")
    who("director")
    assert sorted(request(world, capsys, key, *extra)) == names


def test_the_desk_hands_the_page_what_the_request_names_and_sends_it_all_the_same(rw, who, tmp_path):
    notes(rw.p)
    assert rw.mgr.review_prepare("proj", "take:j_a/1")["retold"] == []
    who("claude")
    text(rw.p, "j_a", "prompt", "They wade over in the dark.\n")
    who("director")
    q = rw.mgr.review_prepare("proj", "take:j_a/1")
    assert q["retold"] == [f"prompt v2 of j_a. {LINE}"] and "They wade over" in q["brief"]
    code = DOM + "const { sendRows } = await import('./js/reviewpanel.js'); out(DATA.map((q) => sendRows(q, 'it').find((r) => r && r[0] === 'Goes to Google')[1].map((x) => (x ? x.textContent : '')).join('|')));"
    with_, without = page_code(tmp_path, code, [q, {**q, "retold": []}])
    assert with_.endswith(f"prompt v2 of j_a. {LINE}") and LINE not in without
    rw.mgr.review_start("proj", q["quote"])
    assert tool_done(rw.mgr, "proj", "review")["state"] == "done" and len(rw.sent()) == 1


def test_review_on_arrival_says_beside_its_switch_how_many_there_are(desk, who):
    alpha = desk.projects / "alpha"
    film = lambda: next(f for f in desk.get("/api/projects/alpha?film=f01")[1]["films"] if f["id"] == "f01")
    assert "retelling" not in film()
    notes(alpha)
    assert film()["retelling"] == 0
    who("claude")
    text(alpha, "film:f01", "script")
    text(alpha, "s01", "beats", "1. They wade over.\n")
    assert film()["retelling"] == 2
    js = (REPO / "scripts/film_production/desk/static/js/arrivals.js").as_uri()
    code = f"import {{ arrivalsField }} from '{js}'; console.log(JSON.stringify([null, 0, 1, 2].map((n) => arrivalsField(n).hint)))"
    said = json.loads(subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True).stdout)
    assert "session notes" not in said[0] and [s.rsplit(": ", 1)[1] for s in said[1:]] == [
        "0 of this film's are such now.", "1 of this film's is such now.", "2 of this film's are such now."]
