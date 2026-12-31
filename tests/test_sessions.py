"""Tests for session notes (sessions.py): films and scenes drafted from them, and the change to the campaign file, which
is the director's own file outside the world. Every test works on a tmp_path project and a campaign file made there."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import stat
import sys
import time
from types import SimpleNamespace
from unittest import mock

import pytest

from test_changes import last, refused, undo  # noqa: F401
from test_film_desk import FAKE_CLAUDE, Desk, one_waits, server
import turn_events  # noqa: E402
from test_film_production import init, ledger, ok, proj, run, touch  # noqa: F401

from film_production import fp  # noqa: E402  (test_film_production puts scripts/ on the path)

sessions = fp.sessions
NOTES = "The party crossed the salt marsh.\nThe ferryman asked for a name instead of a coin.\n"
DRAFT = """## Film: The Ferryman's Price
Strength: strong
Why: She pays with her name, and nobody can call her back to the boat.
About: A crossing that costs a name.
He asked for a name instead of a coin.
Added: The ferry has no oars.

### Scene: The marsh at dusk
Purpose: They find the ferry.
The party crossed the salt marsh.
Fog lies on the water. [added]

### Scene: The price
Purpose: One of them gives a name away.

## Film: Salt
Strength: weaker
Why: The marsh gives back what it took, seen as the water falls.
About: The marsh and what it keeps.

## In film f01: the first one
### Scene: A name is missing
Strength: strong
Purpose: Somebody cannot be called.
"""
CAMPAIGN = "# Campaign\n\n## Places\n- The salt marsh\n\n## Open\n- Who is the ferryman?\n"


@pytest.fixture
def world(capsys, proj):
    init(capsys, proj)
    return proj


@pytest.fixture
def camp(capsys, world, tmp_path):
    """A campaign file beside the world, set in it."""
    f = tmp_path / "outside" / "campaign.md"
    f.parent.mkdir()
    f.write_bytes(CAMPAIGN.encode("utf-8"))
    ok(capsys, "project", world, "set", "--campaign-file", f)
    return f


def add(capsys, world, text=NOTES, title="Night one") -> str:
    (world / "pasted.txt").write_bytes(text.encode("utf-8"))
    ok(capsys, "session", world, "add", "--title", title, "--file", world / "pasted.txt")
    return ledger(world)["sessions"][-1]["id"]


@contextlib.contextmanager
def given(text: str):
    """The words that go with a command itself."""
    with mock.patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(text.encode("utf-8")), isatty=lambda: False)):
        yield


def draft(capsys, world, text=DRAFT, nid="n001") -> list[dict]:
    with given(text):
        ok(capsys, "session", world, "candidates", nid, "-")
    return ledger(world)["sessions"][0]["candidates"]


def no(capsys, world, *argv) -> str:
    """A command that is refused with one plain sentence and changes nothing."""
    before = (world / "production.json").read_bytes()
    code, _, err = run(capsys, *argv)
    assert code == 1 and (world / "production.json").read_bytes() == before, err
    return err


def edited(capsys, world, camp, change=lambda t: t.replace("- The salt marsh\n", "- The salt marsh\n- The ferry\n")) -> dict:
    """A change drafted and handed in; the session as the page has it."""
    if not ledger(world).get("sessions"):
        add(capsys, world)
    ok(capsys, "session", world, "campaign", "n001")
    c = ledger(world)["sessions"][0]["campaign"][-1]
    f = world / c["new"]["path"]
    f.write_bytes(change(f.read_bytes().decode("utf-8")).encode("utf-8"))
    ok(capsys, "session", world, "propose", "n001")
    return shown(world)


def shown(world) -> dict:
    L = fp.Ledger(str(world)).load()
    return sessions.facts(fp, L, L.data["sessions"][0])["campaign"]


def write(world, seen=None) -> tuple:
    return "session", world, "write", "n001", "--seen", seen or shown(world)["mark"]


def kept(world) -> list[dict]:
    return fp.backups.kept(world)


# --------------------------------------------------------------------------- the notes
def test_notes_are_kept_as_pasted_and_an_id_is_not_given_again(capsys, world):
    add(capsys, world, "one\r\n\r\ntwo\x07 – ü\r\n")
    s = ledger(world)["sessions"][0]
    assert (world / s["path"]).read_bytes() == "one\n\ntwo – ü\n".encode("utf-8")
    assert (s["id"], s["title"], s["sha1"]) == ("n001", "Night one", hashlib.sha1((world / s["path"]).read_bytes()).hexdigest())
    ok(capsys, "session", world, "remove", "n001")
    assert not (world / "sessions/n001").exists() and ledger(world)["sessions"] == []
    assert add(capsys, world) == "n002"
    undo(capsys, world, last(world)["n"] - 1)  # the removal: the notes and their file come back
    assert [x["id"] for x in ledger(world)["sessions"]] == ["n001", "n002"] and (world / s["path"]).is_file()


def test_notes_whose_save_was_cut_off_are_not_in_the_way_of_the_next(capsys, world):
    left = touch(world / "sessions/n001/notes.md", "written, and the ledger was not")
    assert add(capsys, world) == "n002" and add(capsys, world) == "n003"
    assert left.read_text(encoding="utf-8") == "written, and the ledger was not"
    assert [s["id"] for s in ledger(world)["sessions"]] == ["n002", "n003"]


def test_notes_that_are_empty_too_long_or_without_a_title_are_refused(capsys, world):
    for text, title, said in (("  \n", "T", "empty"), ("x" * (sessions.NOTES_MAX + 1), "T", "too long"), ("x", " ", "title")):
        f = touch(world / "pasted.txt", text)
        assert said in no(capsys, world, "session", world, "add", "--title", title, "--file", f)
    (world / "pasted.txt").write_bytes(b"\xff\xfe\x00a")
    assert "UTF-8" in no(capsys, world, "session", world, "add", "--title", "T", "--file", world / "pasted.txt")
    add(capsys, world, "x" * sessions.NOTES_MAX)
    assert "no session notes n009" in no(capsys, world, "session", world, "propose", "n009")


def test_an_older_ledger_has_no_sessions_and_an_odd_one_is_said(capsys, world):
    assert "sessions" not in ledger(world)
    assert "session notes: 0; campaign file not set" in ok(capsys, "session", world, "list")
    data = ledger(world)
    data["sessions"] = [{"id": "n001", "candidates": [3, {"id": "c01"}, {"id": "c02", "is": "film", "title": 4}],
                         "campaign": [{"id": "001", "was": "x"}, None]}]
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    (row,) = json.loads(ok(capsys, "session", world, "list", "--json"))
    assert (row["title"], row["candidates"], row["campaign"]) == ("n001", [], None)
    data["sessions"] = {"n001": {}}
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    assert run(capsys, "session", world, "list")[0] == 2


# --------------------------------------------------------------------------- films and scenes
def test_the_form_of_a_draft():
    found = sessions.parse(DRAFT.replace("\n", "\r\n"))
    assert [(x["is"], x["title"], x.get("of"), x.get("film")) for x in found] == [
        ("film", "The Ferryman's Price", None, None), ("scene", "The marsh at dusk", 0, None), ("scene", "The price", 0, None),
        ("film", "Salt", None, None), ("scene", "A name is missing", None, "f01")]
    assert found[0]["about"] == "A crossing that costs a name." and found[0]["said"] == "He asked for a name instead of a coin."
    assert found[0]["why"].startswith("She pays") and [x["strong"] for x in found] == [True, True, True, False, True]
    assert [x["added"] for x in found[:3]] == ["The ferry has no oars.", "Fog lies on the water.", ""]
    assert found[1]["said"] == "The party crossed the salt marsh."  # a line marked as added is never among the notes' words
    for text, said in (("", "no film and no scene"), ("### Scene: A\nPurpose: b", "Line 1: a scene stands under no film"),
                       ("## Film: \nAbout: x", "has no name"), ("## Film: A\nwords", "The film A has no About line"),
                       ("## Film: A\nAbout: x\nStrength: strong", "The film A has no Why line"),
                       ("## Film: A\nAbout: x\nWhy: y", "The film A has no Strength line"),
                       ("words\n\n# Film: B\n## In film f01\nmore\n### Scene: A\nPurpose: x\nStrength: strong", "Not understood: lines 1, 3, 5"),
                       ("## Film: A\nStrength: good", "Line 2: Strength is strong or weaker"),
                       ("## In film f01\n### Scene: B\nPurpose: y", "The scene B has no Strength line"),
                       ("## Film: A\nAbout: x\nWhy: y\nStrength: strong\n### Scene: B\nAbout: y", "The scene B has no Purpose line"),
                       ("## Film: A\nAbout: x\n## Notes\n", "Not understood: line 3")):
        with pytest.raises(ValueError, match=said):
            sessions.parse(text)
    (_, weak, strong) = sessions.parse("## Film: A\nAbout: x\nWhy: y\nStrength: weaker\n### Scene: B\nPurpose: y\nStrength: strong\n"
                                       "## In film f01\n### Scene: C\nPurpose: y\nStrength: Strong.\n")
    assert (weak["strong"], strong["strong"]) == (False, True)  # a scene is not ticked without its film


def test_what_the_writer_added_stands_apart_and_is_kept_only_as_a_note_that_says_so(capsys, world):
    add(capsys, world)
    draft(capsys, world)
    ok(capsys, "session", world, "settle", "n001", "--accept", "c01,c02", "--added", "c01")
    now = ledger(world)
    film, scene = now["films"][-1], now["scenes"][-1]
    assert film["background"] == "He asked for a name instead of a coin."
    assert [n["text"] for n in film["notes"]] == ["Added by the assistant, not in the session notes: The ferry has no oars."]
    assert [n["text"] for n in scene["notes"]] == ["The party crossed the salt marsh."]  # left out: its tick was taken
    assert "[added]" not in json.dumps(now) and "Fog" not in json.dumps([now["films"], now["scenes"]])
    ok(capsys, "status", world)


def test_accept_and_strike_in_one_save_and_one_undo_takes_it_back(capsys, world):
    add(capsys, world)
    before = [c["id"] for c in draft(capsys, world)]
    assert before == ["c01", "c02", "c03", "c04", "c05"] and [f.name for f in (world / "sessions/n001").iterdir()] == ["notes.md"]
    was = ledger(world)
    ok(capsys, "session", world, "settle", "n001", "--accept", "c05,c02,c01", "--strike", "c03,c04")
    now = ledger(world)
    film = now["films"][-1]
    assert (film["id"], film["title"], film["about"], film["background"]) == (
        "f02", "The Ferryman's Price", "A crossing that costs a name.", "He asked for a name instead of a coin.")
    made = {sc["name"]: sc for sc in now["scenes"]}
    assert made["The marsh at dusk"]["film"] == "f02" and made["A name is missing"]["film"] == "f01"
    assert made["The marsh at dusk"]["purpose"] == "They find the ferry."
    assert made["The marsh at dusk"]["notes"][0]["text"] == "The party crossed the salt marsh."
    assert [c["state"] for c in now["sessions"][0]["candidates"]] == ["accepted", "accepted", "struck", "struck", "accepted"]
    ok(capsys, "status", world)
    undo(capsys, world)
    back = ledger(world)
    assert back["films"] == was["films"] and [sc["id"] for sc in back["scenes"]] == [sc["id"] for sc in was["scenes"]]
    assert back["sessions"] == was["sessions"]


def test_a_scene_goes_with_its_film(capsys, world):
    add(capsys, world)
    draft(capsys, world)
    settle = ("session", world, "settle", "n001")
    assert "belongs to a film that is left out" in no(capsys, world, *settle, "--accept", "c02", "--strike", "c01")
    for args in ((), ("--accept", "c01", "--strike", "c01"), ("--accept", "c99"), ("--accept", "")):
        no(capsys, world, *settle, *args)
    ok(capsys, *settle, "--strike", "c01")
    assert [c["state"] for c in ledger(world)["sessions"][0]["candidates"]] == ["struck", "struck", "struck", "waiting", "waiting"]
    assert "saved or drafted again" in no(capsys, world, *settle, "--accept", "c01")


def test_a_scene_left_waiting_goes_into_the_film_that_was_made_and_not_into_one_that_is_gone(capsys, world):
    add(capsys, world)
    draft(capsys, world)
    ok(capsys, "session", world, "settle", "n001", "--accept", "c01,c04")
    ok(capsys, "session", world, "settle", "n001", "--accept", "c02")
    assert ledger(world)["scenes"][-1]["film"] == "f02"
    ok(capsys, "scene", world, "remove", ledger(world)["scenes"][-1]["id"])
    ok(capsys, "film", world, "remove", "f02")
    assert "no film f02" in no(capsys, world, "session", world, "settle", "n001", "--accept", "c03")
    L = fp.Ledger(str(world)).load()
    rows = sessions.facts(fp, L, L.data["sessions"][0])["candidates"]
    assert [(c["id"], c["gone"]) for c in rows if c["made"]] == [("c01", True), ("c02", True), ("c04", False)]


def test_a_new_draft_replaces_only_what_waits(capsys, world):
    add(capsys, world)
    draft(capsys, world)
    ok(capsys, "session", world, "settle", "n001", "--accept", "c04", "--strike", "c05")
    found = draft(capsys, world, "## Film: Reeds\nAbout: Tall ones.\nWhy: They part.\nStrength: strong\n")
    assert [(c["id"], c["state"]) for c in found] == [("c04", "accepted"), ("c05", "struck"), ("c06", "waiting")]


def test_a_draft_that_cannot_be_read_changes_nothing(capsys, world):
    add(capsys, world)
    many = "".join(f"## Film: F{i}\nAbout: x\n" for i in range(sessions.MOST + 1))
    for text in ("words", "## In film f09\n### Scene: A\nPurpose: b\n", many, "## Film: A\nAbout: x\n" + "y" * 4001):
        with given(text):
            no(capsys, world, "session", world, "candidates", "n001", "-")
    f = touch(world / "story/mine.md", DRAFT)
    assert "go with the call itself" in no(capsys, world, "session", world, "candidates", "n001", f) and f.is_file()


# --------------------------------------------------------------------------- the campaign file's place
def test_the_setting_takes_a_text_file_outside_the_platform_and_says_what_is_wrong(capsys, world, tmp_path):
    good = touch(tmp_path / "c.md", CAMPAIGN)
    for value, said in (("c.md", "full path"), ("//nas/share/c.md", "full path"), ("\\\\nas\\share\\c.md", "full path"),
                        (tmp_path / "nope.md", "no file at the path"), (tmp_path, "no file at the path"),
                        (touch(tmp_path / "c.docx", "x"), "text file"), (touch(tmp_path / "my_api_key.txt", "x"), "reads as a key"),
                        (touch(world / "c.md", "x"), "outside this platform"), (fp.ROOT / "README.md", "outside this platform"),
                        (touch(tmp_path / "big.md", "x" * (sessions.CAMPAIGN_BYTES + 1)), "1 MB")):
        assert said in no(capsys, world, "project", world, "set", "--campaign-file", value), value
    (tmp_path / "u16.txt").write_bytes("words".encode("utf-16"))
    assert "not UTF-8" in no(capsys, world, "project", world, "set", "--campaign-file", tmp_path / "u16.txt")
    ok(capsys, "project", world, "set", "--campaign-file", f'"{good}"')  # as Windows copies a path
    assert ledger(world)["campaign_file"] == good.resolve().as_posix()
    ok(capsys, "project", world, "set", "--campaign-file", "")
    assert ledger(world)["campaign_file"] == "" and good.read_text() == CAMPAIGN
    add(capsys, world)
    assert "No campaign file is set" in no(capsys, world, "session", world, "campaign", "n001")


# --------------------------------------------------------------------------- the change, and its write
def test_a_change_is_drafted_on_a_copy_and_written_once_on_the_press(capsys, world, camp):
    c = edited(capsys, world, camp)
    assert (c["state"], c["texts"][0]) == ("ready", CAMPAIGN) and camp.read_bytes() == CAMPAIGN.encode()
    stat0 = camp.stat().st_ino
    ok(capsys, *write(world))
    assert camp.read_text(encoding="utf-8") == CAMPAIGN.replace("marsh\n", "marsh\n- The ferry\n", 1)
    assert camp.stat().st_ino == stat0 and list(camp.parent.iterdir()) == [camp]  # the same file, nothing beside it
    (row,) = kept(world)
    (f,) = row["files"]
    assert row["edit"] and (fp.backups.home(world) / "removed" / row["id"] / f["kept"]).read_bytes() == CAMPAIGN.encode()
    assert shown(world)["state"] == "written"
    assert "no drafted change" in no(capsys, world, "session", world, "write", "n001", "--seen", c["mark"])


def test_undo_puts_the_campaign_file_back_and_undo_of_that_writes_it_again(capsys, world, camp):
    edited(capsys, world, camp)
    ok(capsys, *write(world))
    new, n = camp.read_bytes(), last(world)["n"]
    undo(capsys, world, n)
    assert camp.read_bytes() == CAMPAIGN.encode() and shown(world)["state"] == "ready"
    undo(capsys, world)
    assert camp.read_bytes() == new and shown(world)["state"] == "written"
    camp.write_bytes(new + b"more\n")
    assert "changed since" in refused(capsys, world) and camp.read_bytes() == new + b"more\n"
    camp.unlink()
    assert "no file at the path" in refused(capsys, world)


def test_undo_is_refused_when_the_file_is_another_one_the_notes_are_gone_or_the_copy_is(capsys, world, camp, tmp_path):
    edited(capsys, world, camp)
    ok(capsys, *write(world))
    n, new = last(world)["n"], camp.read_bytes()
    ok(capsys, "project", world, "set", "--campaign-file", touch(tmp_path / "other.md", "other\n"))
    assert "another one now" in refused(capsys, world, n)
    ok(capsys, "project", world, "set", "--campaign-file", camp)
    ok(capsys, "session", world, "remove", "n001")
    refused(capsys, world, n)
    undo(capsys, world)
    for row in kept(world):
        fp.backups.drop(fp.backups.home(world) / "removed" / row["id"])
    assert "No copy of the campaign file" in refused(capsys, world, n)
    assert camp.read_bytes() == new and (tmp_path / "other.md").read_text() == "other\n"


def refusals(capsys, world, camp, tmp_path):
    """(name, what happens between the look and the press, what the refusal says)."""
    new = world / "sessions/n001/campaign_001.md"
    return {
        "changed": (lambda: camp.write_bytes(b"theirs\n"), "changed since"),
        "gone": (camp.unlink, "no file at the path"),
        "no setting": (lambda: ok(capsys, "project", world, "set", "--campaign-file", ""), "No campaign file is set"),
        "another file": (lambda: ok(capsys, "project", world, "set", "--campaign-file",
                                    touch(tmp_path / "o.md", CAMPAIGN)), "names another file"),
        "not text": (lambda: camp.write_bytes(b"\xff\xfe\x00"), "not UTF-8"),
        "rewritten after it was handed in": (lambda: new.write_bytes(b"other\n"), "edited after Claude finished it"),
        "draft gone": (new.unlink, "not there any more"),
        "struck": (lambda: ok(capsys, "session", world, "strike", "n001", "--seen", shown(world)["mark"]), "no drafted change"),
        "handed in again": (lambda: (new.write_bytes(b"other\n"), ok(capsys, "session", world, "propose", "n001")),
                            "drafted this change again"),
        "read only": (lambda: os.chmod(camp, stat.S_IREAD), "cannot be written now"),
    }


@pytest.mark.parametrize("name", ["changed", "gone", "no setting", "another file", "not text",
                                  "rewritten after it was handed in", "draft gone", "struck", "handed in again", "read only"])
def test_a_write_is_refused_with_nothing_written(capsys, world, camp, tmp_path, name):
    mark = edited(capsys, world, camp)["mark"]
    act, said = refusals(capsys, world, camp, tmp_path)[name]
    act()
    was, copies = camp.read_bytes() if camp.exists() else None, len(kept(world))
    try:
        assert said in no(capsys, world, "session", world, "write", "n001", "--seen", mark)
        assert (camp.read_bytes() if camp.exists() else None) == was and len(kept(world)) == copies
    finally:
        if camp.exists():
            os.chmod(camp, stat.S_IWRITE)


@pytest.mark.skipif(os.name != "nt", reason="a program that holds a file open is Windows' case")
def test_a_file_another_program_holds_is_refused_with_nothing_written(capsys, world, camp):
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    mark = edited(capsys, world, camp)["mark"]
    for share, said in ((0, "cannot be read"), (1, "cannot be written now")):  # shared with nobody; to read only
        h = k.CreateFileW(str(camp), 0x80000000, share, None, 3, 0, None)
        assert h not in (None, wintypes.HANDLE(-1).value)
        try:
            assert said in no(capsys, world, "session", world, "write", "n001", "--seen", mark)
        finally:
            k.CloseHandle(wintypes.HANDLE(h))
    assert camp.read_bytes() == CAMPAIGN.encode() and kept(world) == []
    ok(capsys, "session", world, "write", "n001", "--seen", mark)
    h = k.CreateFileW(str(camp), 0x80000000, 1, None, 3, 0, None)
    try:
        now, copies = camp.read_bytes(), len(kept(world))
        assert "cannot be written now" in refused(capsys, world)  # an undo of the write
        assert camp.read_bytes() == now and len(kept(world)) == copies
    finally:
        k.CloseHandle(wintypes.HANDLE(h))


def test_no_copy_no_write_and_a_save_that_fails_puts_the_file_back(capsys, world, camp, monkeypatch):
    mark = edited(capsys, world, camp)["mark"]
    press = ("session", world, "write", "n001", "--seen", mark)
    full = OSError(28, "No space left on device")

    def fail(*a, **k):
        raise full

    with monkeypatch.context() as m:
        m.setattr(fp.backups.shutil, "copy2", fail)
        err = no(capsys, world, *press)
        assert "nothing was changed" in err and "No space" not in err
    real = fp.os.replace
    with monkeypatch.context() as m:  # the file is written, then the ledger cannot be
        m.setattr(fp.os, "replace", lambda a, b: fail() if str(b).endswith("production.json") else real(a, b))
        err = no(capsys, world, *press)
        assert "Nothing was changed" in err and "No space" not in err
    assert camp.read_bytes() == CAMPAIGN.encode() and kept(world) == []


def test_a_change_that_is_none_is_empty_or_was_not_copied_is_not_handed_in(capsys, world, camp):
    add(capsys, world)
    propose = ("session", world, "propose", "n001")
    assert "no copy" in no(capsys, world, *propose)
    ok(capsys, "session", world, "campaign", "n001")
    f = world / "sessions/n001/campaign_001.md"
    assert "no change to hand in" in no(capsys, world, *propose)
    for raw, said in ((b" \n", "empty"), (b"\xff\xfe", "UTF-8"), (b"x" * (sessions.CAMPAIGN_BYTES + 1), "1 MB")):
        f.write_bytes(raw)
        assert said in no(capsys, world, *propose)
    f.write_bytes(CAMPAIGN.encode() + b"more\n")
    ok(capsys, *propose)
    assert "already" in no(capsys, world, *propose)
    n = len(ledger(world)["log"])
    ok(capsys, "session", world, "campaign", "n001")  # the same file still: the copy is carried on
    assert len(ledger(world)["log"]) == n
    camp.write_bytes(b"theirs\n")
    ok(capsys, "session", world, "campaign", "n001")  # another text: a new copy, the earlier one stays on record
    assert [c["id"] for c in ledger(world)["sessions"][0]["campaign"]] == ["001", "002"]
    assert (world / "sessions/n001/campaign_002.md").read_bytes() == b"theirs\n"


@pytest.mark.parametrize("raw, new, want", [
    (b"a\r\nb\r\n", "a\nc\n", b"a\r\nc\r\n"),
    (b"\xef\xbb\xbfa\nb", "a\nb\nc\n", b"\xef\xbb\xbfa\nb\nc"),
    (b"a\nb\n\n\n", "a\nx", b"a\nx\n\n\n"),
    (b"a\r\nb\nc\r\nd\r\n", "a\nb\nnew\nc\nd\n", b"a\r\nb\nnew\r\nc\r\nd\r\n"),  # each line that stays keeps its own end
    (b"a\n\nb\r\n\nc\n", "\nb\n\nc\nz\n", b"\nb\r\n\nc\nz\n"),
    (b"one line", "two\nlines", b"two\nlines"),
    (b"a\r\nb", "a", b"a"),
])
def test_the_file_keeps_its_line_ends_its_mark_and_its_last_blank_lines(raw, new, want):
    assert sessions.as_it_was_kept(raw, new) == want


def test_the_largest_file_with_mixed_line_ends_is_quick():
    lines = [f"- entry {i % 700}" if i % 2 else "" for i in range(90_000)]
    raw = "".join(x + ("\r\n" if i % 3 else "\n") for i, x in enumerate(lines)).encode("utf-8")
    new = [*lines[:200], "new", *lines[200:80_000], "- changed", *lines[80_001:]]
    began = time.monotonic()
    out = sessions.as_it_was_kept(raw, "\n".join(new) + "\n")
    assert time.monotonic() - began < 10
    assert sessions.words(out) == "\n".join(new) + "\n" and out[:200] == raw[:200] and out[-200:] == raw[-200:]


def test_a_draft_is_started_only_when_there_is_room_for_it(capsys, world, camp):
    def why(routine):
        L = fp.Ledger(str(world)).load()
        return sessions.not_now(fp, L, L.data["sessions"][0], routine)

    add(capsys, world)
    assert why("films-from-notes") is None and why("campaign-from-notes") is None
    draft(capsys, world)
    edited(capsys, world, camp)
    assert "drafted already" in why("films-from-notes") and "drafted already" in why("campaign-from-notes")
    camp.write_bytes(b"theirs\n")
    assert why("campaign-from-notes") is None and shown(world)["state"] == "blocked"  # that change is of no use any more
    camp.unlink()
    assert "no file at the path" in why("campaign-from-notes")


# --------------------------------------------------------------------------- the desk
@pytest.fixture
def desk(tmp_path, monkeypatch):
    """The desk on the world alpha, with the stand-in Claude and a campaign file beside its projects folder."""
    d = Desk(tmp_path, claude_cmd=[sys.executable, str(touch(tmp_path / "fake_claude.py", FAKE_CLAUDE))])
    d.camp = tmp_path / "outside/campaign.md"
    d.camp.parent.mkdir()
    d.camp.write_bytes(CAMPAIGN.encode("utf-8"))
    yield d
    d.close()


def save(d, **body) -> dict:
    status, out, _ = d.post("/api/projects/alpha/set", body)
    assert status == 200, out
    return out


def said_no(d, code=400, **body) -> str:
    before = (d.alpha / "production.json").read_bytes()
    status, out, _ = d.post("/api/projects/alpha/set", body)
    assert status == code and (d.alpha / "production.json").read_bytes() == before, out
    assert "session alpha" not in out["error"] and str(d.tmp) not in out["error"]
    return out["error"]


def read(d) -> dict:
    status, out, _ = d.get("/api/projects/alpha/sessions")
    assert status == 200, out
    return out


def test_the_desk_takes_notes_and_settles_what_was_drafted(desk):
    d = desk
    assert read(d) == {"campaign_file": "", "file_problem": None, "cut_short": None, "sessions": []}
    out = save(d, op="session.add", title="Night one", text=NOTES)
    assert out["change"]["item"] == "session:n001" and not list(d.alpha.glob(".desk-*"))
    save(d, op="session.add", title="Night two", text="--file=x\n- a dash first")
    assert [s["title"] for s in read(d)["sessions"]] == ["Night two", "Night one"]
    s = read(d)["sessions"][1]
    assert d.get(s["notes"]["text_url"])[1]["text"] == NOTES and s["candidates"] == [] and s["campaign"] is None
    assert "too long" in said_no(d, op="session.add", title="T", text="x" * (sessions.NOTES_MAX + 1))
    assert "required" in said_no(d, op="session.add", title="T", text=" \n")
    assert "need a title" in said_no(d, op="session.add", title=" ", text="x")
    with given(DRAFT):
        assert fp.main(["session", str(d.alpha), "candidates", "n001", "-"]) in (0, None)
    one_waits(d)  # a video for the director: only the newest of a take waits, and this world's newest is decided
    waiting = d.get("/api/waiting")[1]
    out = save(d, op="session.settle", id="n001", accept=["c02"], strike=["c04"])  # a scene takes its film along
    rows = {c["id"]: c for c in read(d)["sessions"][1]["candidates"]}
    assert (rows["c01"]["made"], rows["c02"]["made_film"], rows["c04"]["state"], rows["c05"]["state"]) == (
        "f02", "f02", "struck", "waiting")
    assert d.get("/api/waiting")[1]["worlds"][0]["items"] == waiting["worlds"][0]["items"]  # not verdicts
    p = d.get("/api/projects/alpha/activity/preview?n=last&item=session:n001")[1]
    assert p["refused"] is None and any("film f02" in f["field"] for f in p["fields"]) and p["n"] == out["change"]["n"]
    save(d, op="change.revert", n=p["n"], seen=p["seen"])
    assert [f["id"] for f in d.ledger()["films"]] == ["f01"]
    save(d, op="session.remove", id="n002")
    assert [s["id"] for s in read(d)["sessions"]] == ["n001"]
    rows = d.get("/api/projects/alpha/activity?item=session:n001")[1]["changes"]
    told = json.dumps(rows)
    assert not re.search(r"n001|\bc0\d|waiting|sha1|sessions/", told), told  # plain words, no machinery
    assert ['From the session notes "Night one": made the film "The Ferryman\'s Price", the scene "The marsh at dusk"; '
            'left out the film "Salt"'] in [r["events"] for r in rows]
    made = next(r for r in rows if r["fields"] and r["reverted_by"])["fields"]
    assert {"field": 'Film "The Ferryman\'s Price"', "before": "found", "after": "made"} in made
    assert {"field": 'Film "Salt"', "before": "found", "after": "left out"} in made


@pytest.mark.parametrize("odd", ["a note by hand", {"event": "x"}, {"event": "x", "date": "2026-01-01T00:00:00Z", "n": "5"}])
def test_a_save_beside_an_odd_line_of_the_log_is_answered_as_saved(desk, odd):
    data = desk.ledger()
    data["log"].append(odd)
    (desk.alpha / "production.json").write_text(json.dumps(data), encoding="utf-8")
    out = save(desk, op="session.add", title="Night one", text="x")
    assert out["change"]["n"] == desk.ledger()["log"][-1]["n"]


@pytest.mark.parametrize("odd", [5, ["story_v001.md"], {"a": 1}, None])
def test_a_report_on_what_is_no_path_reads_as_out_of_date(desk, odd):
    data = desk.ledger()
    data["reports"] = [{"id": "R001", "item": "film:f01", "by": "gemini", "path": "none.md", "sha1": "0", "of": odd, "of_sha1": "0",
                        "date": "2026-12-22T00:00:00Z"}]
    (desk.alpha / "production.json").write_text(json.dumps(data), encoding="utf-8")
    status, got = desk.get("/api/projects/alpha/reviews?key=film:f01")[:2]
    assert status == 200 and [r["stale"] for r in got["reports"]] == [True]
    assert desk.get("/api/projects/alpha/cut-times?film=f01")[0] == 200


def test_the_desk_shows_the_change_beside_the_file_and_writes_it_on_the_press(desk):
    d = desk
    save(d, op="session.add", title="Night one", text=NOTES)
    assert "outside this platform" in said_no(d, op="project.set", campaign_file=str(d.alpha / "notes.md"))
    save(d, op="project.set", campaign_file=str(d.camp))
    assert d.get("/api/projects/alpha")[1]["campaign_file"] == d.camp.resolve().as_posix()
    c = lambda: read(d)["sessions"][0]["campaign"]
    assert fp.main(["session", str(d.alpha), "campaign", "n001"]) in (0, None)
    assert (c()["state"], c()["rows"]) == ("drafting", [])
    touch(d.alpha / "sessions/n001/campaign_001.md", CAMPAIGN + "- What does he do with the names?\n")
    assert fp.main(["session", str(d.alpha), "propose", "n001"]) in (0, None)
    now = c()
    assert now["state"] == "ready" and [r["is"] for r in now["rows"] if r["is"] != "same"] == ["added"]
    assert "drafted this change again" in said_no(d, op="session.write", id="n001", seen="0" * 40)
    d.camp.write_bytes(b"theirs\n")
    assert c()["state"] == "blocked" and "changed since" in c()["why"] and c()["rows"]
    assert "changed since" in said_no(d, op="session.write", id="n001", seen=now["mark"])
    assert d.camp.read_bytes() == b"theirs\n"
    d.camp.write_bytes(CAMPAIGN.encode())
    save(d, op="session.write", id="n001", seen=now["mark"])
    assert d.camp.read_text() == CAMPAIGN + "- What does he do with the names?\n" and c()["state"] == "written"
    p = d.get("/api/projects/alpha/activity/preview?n=last")[1]
    assert p["events"] == ['The campaign file changed, from the session notes "Night one"']
    assert p["fields"] == [{"field": "Change to the campaign file", "before": "written", "after": "drafted"}]
    assert p["refused"] is None and [r["is"] for r in p["texts"][0]["rows"] if r["is"] != "same"] == ["removed"]
    save(d, op="change.revert", n=p["n"], seen=p["seen"])
    assert d.camp.read_bytes() == CAMPAIGN.encode() and c()["state"] == "ready"
    save(d, op="session.strike", id="n001", seen=c()["mark"])
    assert c()["state"] == "struck"
    d.camp.unlink()
    assert "no file at the path" in read(d)["file_problem"] and c()["state"] == "struck"


def test_the_directors_acts_go_on_while_a_turn_runs_and_an_old_press_is_refused(desk):
    d = desk
    save(d, op="session.add", title="Night one", text=NOTES)
    with given(DRAFT):
        assert fp.main(["session", str(d.alpha), "candidates", "n001", "-"]) in (0, None)
    with d.app.guard:
        d.app.runs["alpha"] = server.ClaudeRun()
    try:
        save(d, op="session.settle", id="n001", accept=["c01"])
        with given(DRAFT):  # the turn hands its list in again
            assert fp.main(["session", str(d.alpha), "candidates", "n001", "-"]) in (0, None)
        assert said_no(d, op="session.settle", id="n001", accept=["c04"]) == sessions.SETTLED
        assert "no drafted change" in said_no(d, op="session.write", id="n001", seen="x")
        save(d, op="project.set", campaign_file=str(d.camp))
        save(d, op="session.remove", id="n001")
    finally:
        with d.app.guard:
            d.app.runs.pop("alpha")


def test_a_draft_from_notes_names_them_and_is_refused_when_one_waits_or_there_is_no_file(desk):
    d = desk
    save(d, op="session.add", title="Night one", text="older")
    save(d, op="session.add", title="Night one", text=NOTES)
    films, change = "Draft the films and scenes from", "Draft the change to the campaign file from"
    send = lambda text: d.sse({"project": "alpha", "message": text})
    for text, nid in ((f'{films} the session notes "Night one".', "n002"), (f'{films} the session notes "Night one" (n001).', "n001")):
        status, events = send(text)
        prompt = " ".join(json.dumps(e) for e in events)
        assert status == 200 and f"first draft from the session notes {nid} with the routine films-from-notes" in prompt
        assert "routines/films-from-notes.md" in prompt and NOTES.splitlines()[0] not in prompt
    # both in one turn: the campaign file is not set, so only the first is drafted, and the report says so
    prompt = json.dumps(send(f'{films} the session notes "Night one", then the change to the campaign file.')[1])
    assert "with the routine films-from-notes:" in prompt and "Not drafted now, say so in the report: No campaign file is set" in prompt
    for text, code, error in ((f'{films} the session notes "Night nine".', 404, "no session notes with that title"),
                              (f'{films} the session notes "Night one" (n009).', 404, "no session notes with that title"),
                              ("Draft the routine story-from-idea for n001.", 404, "no such film, scene, cast member, place, style or wanted picture"),
                              (f'{change} the session notes "Night one".', 409, "No campaign file is set")):
        status, events = send(text)
        assert status == code and error in events[0]["error"], events
    save(d, op="project.set", campaign_file=str(d.camp))
    prompt = json.dumps(send(f'{films} the session notes "Night one" (n001), then the change to the campaign file.')[1])
    assert "the routines films-from-notes and then campaign-from-notes, the first whole and handed in" in prompt
    assert "routines/campaign-from-notes.md" in prompt and "Not drafted now" not in prompt
    with given(DRAFT):
        assert fp.main(["session", str(d.alpha), "candidates", "n001", "-"]) in (0, None)
    status, events = send(f'{films} the session notes "Night one" (n001).')
    assert status == 409 and events[0]["error"].endswith("ask Claude. No first draft was started.")


def test_a_turn_may_write_its_drafts_and_neither_the_notes_nor_the_copy(desk):
    rules = desk.app.turn_settings("alpha")["permissions"]
    edits = [x for x in rules["allow"] if x.startswith("Edit(") and "/sessions/" in x]
    assert sorted(x.rsplit("/", 1)[1] for x in edits) == ["campaign_*.md)"]
    assert "session notes" in turn_events.fp_words(["session", "alpha", "list"]) and turn_events.fp_words(
        ["session", "alpha", "propose", "n001"]) == "Updating the session notes"
