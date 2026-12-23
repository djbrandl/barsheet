"""Tests for the write of the campaign file (sessions.py, Ledger.save): another program's save in every gap, a program
that is ended at every step, and what the next look makes of it. The campaign file is one made in tmp_path."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_changes import last, refused, undo  # noqa: F401
from test_film_production import REPO, init, ledger, ok, proj, run, touch  # noqa: F401
from test_sessions import CAMPAIGN, NOTES, Desk, add, camp, desk, draft, edited, kept, no, read, said_no, save, shown, world, write  # noqa: F401

from film_production import fp  # noqa: E402

sessions = fp.sessions
OLD, THEIRS = CAMPAIGN.encode(), b"# Campaign\n\nsaved by another program just now\n"
SHORTER = lambda t: t.replace("# Campaign\n", "# Campaign, so far\n").replace("\n## Open\n- Who is the ferryman?\n", "")


def press(capsys, world, what: str) -> tuple[list, bytes, bytes]:
    """(the command that writes the file, what it holds before, what it is to hold): a write, or the undo of one."""
    if what == "write":
        mark = edited(capsys, world, None, SHORTER)["mark"]
        return ["session", str(world), "write", "n001", "--seen", mark], OLD, SHORTER(CAMPAIGN).encode()
    edited(capsys, world, None, SHORTER)
    ok(capsys, *write(world))
    return ["revert", str(world), str(last(world)["n"])], SHORTER(CAMPAIGN).encode(), OLD


# --------------------------------------------------------------------------- another program's save, in every gap
@pytest.mark.parametrize("what", ["write", "undo"])
@pytest.mark.parametrize("gap", ["read", "ready", "copied", "marked"])
def test_a_save_of_another_program_is_never_written_over(capsys, world, camp, monkeypatch, what, gap):
    argv, _, _ = press(capsys, world, what)
    name, at = {"read": (sessions, "ready"), "ready": (fp.backups, "keep"), "copied": (sessions, "open_mark"),
                "marked": (sessions, "write_over")}[gap]
    real = getattr(name, at)

    def theirs_first(*a, **k):
        camp.write_bytes(THEIRS)
        return real(*a, **k)

    copies = len(kept(world))
    monkeypatch.setattr(name, at, theirs_first)
    assert "changed since" in no(capsys, world, *argv)
    assert camp.read_bytes() == THEIRS and len(kept(world)) == copies and sessions.OPEN not in ledger(world)


def test_a_copy_that_does_not_hold_what_was_read_stops_the_write(capsys, world, camp, monkeypatch):
    argv, _, _ = press(capsys, world, "write")
    real = fp.backups.keep

    def in_between(*a, **k):  # another program's text is there only while the copy is made
        camp.write_bytes(THEIRS)
        out = real(*a, **k)
        camp.write_bytes(OLD)
        return out

    monkeypatch.setattr(fp.backups, "keep", in_between)
    assert "changed since" in no(capsys, world, *argv)
    assert camp.read_bytes() == OLD and kept(world) == []


def test_a_write_that_is_interrupted_keeps_its_mark_and_the_copy(capsys, world, camp, monkeypatch):
    argv, _, _ = press(capsys, world, "write")

    def stopped(h, raw):
        h.seek(0)
        h.write(raw[:20])
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(fp.files_, "_fill", stopped)
        with pytest.raises(KeyboardInterrupt):
            fp.main(argv)
    assert copy_named(world).read_bytes() == OLD and camp.read_bytes() != OLD
    ok(capsys, "session", world, "mend", "--how", "back")
    assert camp.read_bytes() == OLD


def test_a_save_after_the_write_stands_and_the_write_is_on_record(capsys, world, camp, monkeypatch):
    argv, _, new = press(capsys, world, "write")
    real = fp.files_._fill
    monkeypatch.setattr(fp.files_, "_fill", lambda h, raw: (real(h, raw), camp.write_bytes(THEIRS)))
    ok(capsys, *argv)
    assert camp.read_bytes() == THEIRS and shown(world)["state"] == "written" and sessions.OPEN not in ledger(world)


def failing(times: int, then=lambda: None):
    """_fill that finds the disk full: half way on its first call, at once on the others up to `times`."""
    real, calls = fp.files_._fill, []

    def fill(h, raw):
        calls.append(1)
        if len(calls) > times:
            return real(h, raw)
        if len(calls) == 1:
            h.seek(0)
            h.write(raw[:len(raw) // 2])
            then()
        raise OSError(28, "No space left on device")
    return fill


@pytest.mark.parametrize("what", ["write", "undo"])
def test_a_write_that_fails_half_way_is_put_back_and_nothing_changed(capsys, world, camp, monkeypatch, what):
    argv, old, _ = press(capsys, world, what)
    copies = len(kept(world))
    monkeypatch.setattr(fp.files_, "_fill", failing(1))
    err = no(capsys, world, *argv)
    assert "Nothing was changed" in err and "No space" not in err
    assert camp.read_bytes() == old and len(kept(world)) == copies


@pytest.mark.parametrize("what", ["write", "undo"])
@pytest.mark.parametrize("theirs", [False, True])
def test_a_half_written_file_that_cannot_be_put_back_is_said_and_theirs_is_left(capsys, world, camp, monkeypatch, what, theirs):
    argv, old, _ = press(capsys, world, what)
    with monkeypatch.context() as m:
        m.setattr(fp.files_, "_fill", failing(1, lambda: camp.write_bytes(THEIRS)) if theirs else failing(2))
        code, _, err = run(capsys, *argv)
    assert code == 1 and "cut short" in err and "Nothing was changed" not in err and "No space" not in err
    held = camp.read_bytes()
    assert (held == THEIRS) is theirs
    assert f"backups/{world.name}/removed/" in err and copy_named(world).read_bytes() == old
    L = fp.Ledger(str(world)).load()
    assert sessions.cut(fp, L) in err
    ok(capsys, "session", world, "mend", "--how", "back")
    assert camp.read_bytes() == old and sessions.OPEN not in ledger(world)
    assert any(held == f.read_bytes() for f in (fp.backups.home(world) / "removed").glob("*/files/*"))  # kept first


def copy_named(world) -> Path:
    return fp.backups.home(world) / "removed" / Path(*ledger(world)[sessions.OPEN]["kept"])


def test_a_ledger_that_cannot_be_put_back_keeps_the_copy_and_the_next_look_settles_it(capsys, world, camp, monkeypatch):
    argv, _, _ = press(capsys, world, "write")
    real = sessions.write_over

    def full(fp_, L, o, was):
        camp.write_bytes(THEIRS)
        with monkeypatch.context() as m:
            m.setattr(fp.files_, "swap_in", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "full")))
            return real(fp_, L, o, was)

    monkeypatch.setattr(sessions, "write_over", full)
    code, _, err = run(capsys, *argv)
    assert code == 1 and "changed since" in err and camp.read_bytes() == THEIRS
    assert copy_named(world).read_bytes() == OLD


# --------------------------------------------------------------------------- a program that is ended at every step
KILLED = """
import os, sys
sys.path.insert(0, sys.argv[1])
from film_production import fp
step, seen = sys.argv[2], []
def then_end(home, name, times=1):
    real = getattr(home, name)
    def f(*a, **k):
        out = real(*a, **k)
        seen.append(1)
        if len(seen) == times:
            os._exit(9)
        return out
    setattr(home, name, f)
def part(h, raw):
    h.seek(0)
    h.write(raw if step == "not cut to length" else raw[:len(raw) // 2])
    os._exit(9)
if step == "copied": then_end(fp.backups, "keep")
elif step == "marked": then_end(fp.Ledger, "_write")
elif step == "whole": then_end(fp.files_, "_fill")
elif step == "closed": then_end(fp.Ledger, "_write", 2)
else: fp.files_._fill = part
sys.exit(fp.main(sys.argv[3:]))
"""


def killed(argv, step: str) -> None:
    done = subprocess.run([sys.executable, "-c", KILLED, str(REPO / "scripts"), step, *map(str, argv)], capture_output=True, text=True)
    assert done.returncode == 9, done.stderr


@pytest.mark.parametrize("what", ["write", "undo"])
@pytest.mark.parametrize("step", ["copied", "marked", "half", "not cut to length", "whole", "closed"])
def test_a_program_that_is_ended_at_any_step_leaves_a_file_that_is_accounted_for(capsys, world, camp, step, what):
    argv, old, new = press(capsys, world, what)
    was = ledger(world)["sessions"]
    killed(argv, step)
    held = camp.read_bytes()
    whole = held in (old, new)
    assert whole or step in ("half", "not cut to length")
    if whole:
        ok(capsys, "session", world, "mend")  # what the page asks for, and every other fp session does first
        now = ledger(world)
        assert sessions.OPEN not in now and camp.read_bytes() == held
        assert (now["sessions"] == was) is (held == old)  # the ledger says what the file holds
        ok(capsys, *(argv if held == old else ["revert", world, str(last(world)["n"])]))  # and it goes on from there
        assert camp.read_bytes() == (new if held == old else old)
        return
    L = fp.Ledger(str(world)).load()
    why = sessions.cut(fp, L)
    assert "neither the text from before nor the whole new one" in why and copy_named(world).read_bytes() == old
    assert "/".join(ledger(world)[sessions.OPEN]["kept"]) in why
    # the half-written file is not taken for a new start by anything
    for argv_ in (("session", world, "campaign", "n001"), ("session", world, "remove", "n001"), ("revert", world, last(world)["n"])):
        assert "cut short" in no(capsys, world, *argv_)
    ok(capsys, "session", world, "mend", "--how", "back")
    now = ledger(world)
    assert camp.read_bytes() == old and now["sessions"] == was and sessions.OPEN not in now
    ok(capsys, *argv)
    assert camp.read_bytes() == new


def test_putting_back_that_is_cut_short_itself_is_put_back_again(capsys, world, camp):
    argv, old, _ = press(capsys, world, "write")
    was = ledger(world)["sessions"]
    killed(argv, "not cut to length")
    for step in ("marked", "half"):
        killed(["session", world, "mend", "--how", "back"], step)
        assert copy_named(world).read_bytes() == old and sessions.cut(fp, fp.Ledger(str(world)).load())
    ok(capsys, "session", world, "mend", "--how", "back")
    assert camp.read_bytes() == old and ledger(world)["sessions"] == was


def test_a_file_put_right_by_hand_or_left_as_it_is_settles_it(capsys, world, camp):
    argv, old, new = press(capsys, world, "write")
    killed(argv, "half")
    camp.write_bytes(THEIRS)
    ok(capsys, "session", world, "mend", "--how", "leave")
    assert camp.read_bytes() == THEIRS and sessions.OPEN not in ledger(world)
    assert "nothing to put right" in no(capsys, world, "session", world, "mend", "--how", "back")
    assert "was changed since" in refused(capsys, world, last(world)["n"] - 1)  # an undo of the write does not go over it


def test_the_copy_an_open_write_names_is_not_emptied(capsys, world, camp):
    argv, old, _ = press(capsys, world, "write")
    killed(argv, "half")
    held = copy_named(world)
    aged = held.parent.parent.with_name("2020" + held.parent.parent.name[4:])
    held.parent.parent.rename(aged)
    data = ledger(world)
    data[sessions.OPEN]["kept"][0] = aged.name
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    assert fp.backups.due(world, 30) and not fp.backups.due(world, 30, None, aged.name)
    ok(capsys, "film", world, "add", "--title", "Another")
    assert copy_named(world).read_bytes() == old
    ok(capsys, "session", world, "mend", "--how", "back")
    ok(capsys, "film", world, "add", "--title", "One more")
    assert camp.read_bytes() == old and not aged.exists()


def test_the_page_settles_what_it_can_and_offers_the_rest_in_one_press(desk):
    d = desk
    save(d, op="session.add", title="Night one", text=NOTES)
    save(d, op="project.set", campaign_file=str(d.camp))
    assert fp.main(["session", str(d.alpha), "campaign", "n001"]) in (0, None)
    touch(d.alpha / "sessions/n001/campaign_001.md", SHORTER(CAMPAIGN))
    assert fp.main(["session", str(d.alpha), "propose", "n001"]) in (0, None)
    argv = ["session", d.alpha, "write", "n001", "--seen", read(d)["sessions"][0]["campaign"]["mark"]]
    killed(argv, "marked")
    assert sessions.OPEN in d.ledger()
    now = read(d)
    assert (now["cut_short"], now["sessions"][0]["campaign"]["state"]) == (None, "ready") and sessions.OPEN not in d.ledger()
    killed(argv, "half")
    now = read(d)
    assert "cut short" in now["cut_short"] and now["file_problem"] is None and str(d.tmp) not in now["cut_short"]
    save(d, op="session.mend", how="back")
    now = read(d)
    assert d.camp.read_bytes() == OLD and (now["cut_short"], now["sessions"][0]["campaign"]["state"]) == (None, "ready")
    killed(argv, "whole")
    assert read(d)["sessions"][0]["campaign"]["state"] == "written" and sessions.OPEN not in d.ledger()
    assert "one of: back, leave" in said_no(d, op="session.mend", how="x")


# --------------------------------------------------------------------------- where the file may be, and the world's own files
def link(at: Path, to: str) -> None:
    try:
        os.symlink(to, at, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")


@pytest.mark.skipif(os.name != "nt", reason="drives and shares are Windows' case")
def test_a_network_place_is_refused_through_a_link_and_never_touched(capsys, world, camp, tmp_path, monkeypatch):
    link(tmp_path / "far", r"\\nowhere.invalid\share")
    link(tmp_path / "near", "far")  # a link to that link
    link(tmp_path / "home", str(camp.parent))
    real = {k: getattr(Path, k) for k in ("resolve", "is_file", "stat", "read_bytes")}
    touched = []
    for k, f in real.items():
        monkeypatch.setattr(Path, k, lambda self, *a, _k=k, _f=f, **kw: (
            touched.append((_k, str(self))) if {"far", "near"} & set(self.parts) else None, _f(self, *a, **kw))[1])
    for where in ("far", "near"):
        value = (tmp_path / where / "c.md").as_posix()
        assert "leads to a network drive" in no(capsys, world, "project", world, "set", "--campaign-file", value)
        data = ledger(world)
        data["campaign_file"] = value  # set while it was a folder of this PC
        (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(fp.UserError, match="network drive"):
            sessions.read_campaign(fp, fp.Ledger(str(world)).load())
    assert touched == []
    ok(capsys, "project", world, "set", "--campaign-file", tmp_path / "home" / "campaign.md")  # a link on this PC is fine
    assert ledger(world)["campaign_file"] == camp.resolve().as_posix()
    monkeypatch.setattr(fp.files_, "_far_drive", lambda anchor: True)  # a mapped drive
    assert "network drive" in no(capsys, world, "project", world, "set", "--campaign-file", camp)


def test_a_link_into_the_platform_or_the_world_is_no_way_round(capsys, world, camp, tmp_path):
    touch(world / "c.md", "x\n")
    link(tmp_path / "in", str(world))
    link(tmp_path / "platform", str(fp.ROOT / "pipelines"))
    for f in (tmp_path / "in" / "c.md", tmp_path / "platform" / "film" / "CONTEXT.md"):
        assert f.is_file() and "outside this platform's folder" in no(capsys, world, "project", world, "set", "--campaign-file", f)


def test_undo_of_the_setting_is_held_to_what_the_setting_takes(capsys, world, camp, tmp_path):
    ok(capsys, "project", world, "set", "--campaign-file", touch(tmp_path / "other.md", "x\n"))
    n = last(world)["n"]
    camp.unlink()
    assert "no file at the path" in refused(capsys, world, n)
    camp.write_bytes(OLD)
    undo(capsys, world, n)
    assert ledger(world)["campaign_file"] == camp.resolve().as_posix()


def test_a_world_whose_story_folder_is_a_link_is_written_as_before(capsys, world, tmp_path, monkeypatch):
    (tmp_path / "elsewhere").mkdir()
    link(world / "story", str(tmp_path / "elsewhere"))
    f = touch(world / "words.md", "A story.\n")
    monkeypatch.setattr(fp, "called_words", lambda: "A story.\n")
    ok(capsys, "art", world, "film:f01", "story", "add", "-")
    (made,) = (tmp_path / "elsewhere").rglob("*.md")
    assert made.read_text(encoding="utf-8") == "A story.\n" and not list(made.parent.glob("*.tmp"))


def test_words_another_program_saved_are_left_when_a_save_fails(capsys, world, monkeypatch):
    f = touch(world / "story/story_v001.md", "First.\n")
    ok(capsys, "art", world, "film:f01", "story", "add", f)
    new = touch(world / "words.md", "Second.\n")

    def theirs(self, text):
        f.write_text("Theirs.\n", encoding="utf-8")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(fp.Ledger, "_write", theirs)
    err = no(capsys, world, "art", world, "film:f01", "story", "amend", "v1", new)
    assert "Another program saved story/story_v001.md meanwhile" in err and "No space" not in err
    assert f.read_text(encoding="utf-8") == "Theirs.\n"
    (row,) = kept(world)
    assert (fp.backups.home(world) / "removed" / row["id"] / row["files"][0]["kept"]).read_text(encoding="utf-8") == "First.\n"


# --------------------------------------------------------------------------- the lines a change leaves alone
def test_odd_line_ends_of_lines_that_stay_are_kept_byte_for_byte(capsys, world, camp):
    raw = b"a\r\r\nb\r\r\nc\r\nd\n\r\r\ne\r"
    camp.write_bytes(raw)
    assert sessions.words(sessions.words(raw).encode()) == sessions.words(raw) == "a\nb\nc\nd\n\ne\r"
    edited(capsys, world, camp, lambda t: t.replace("c\n", "c\nnew\n"))
    ok(capsys, *write(world))
    assert camp.read_bytes() in (raw.replace(b"c\r\n", b"c\r\nnew" + end) for end in (b"\r\r\n", b"\r\n", b"\n"))


# --------------------------------------------------------------------------- what goes with an undo, and what may leave the PC
def test_undo_of_added_notes_takes_their_files_away_and_undo_of_that_brings_them_back(capsys, world, camp):
    add(capsys, world)
    n = last(world)["n"]
    undo(capsys, world, n)
    assert not (world / "sessions/n001").exists() and any(f["path"] == "sessions/n001/notes.md" for f in kept(world)[0]["files"])
    undo(capsys, world, last(world)["n"])
    assert (world / "sessions/n001/notes.md").read_text(encoding="utf-8") == NOTES


def test_undo_of_a_removal_brings_a_draft_back_that_was_not_handed_in(capsys, world, camp):
    add(capsys, world)
    ok(capsys, "session", world, "campaign", "n001")
    f = touch(world / "sessions/n001/campaign_001.md", CAMPAIGN + "- half done\n")
    was = f.read_bytes()
    ok(capsys, "session", world, "remove", "n001")
    assert not f.exists()
    undo(capsys, world)
    assert f.read_bytes() == was and (world / "sessions/n001/was_001.md").read_bytes() == OLD
    ok(capsys, "session", world, "propose", "n001")


def test_a_number_that_is_no_number_is_counted_anew(capsys, world):
    add(capsys, world)
    data = ledger(world)
    data["sessions"][0]["candidates_seq"], data["sessions"][0]["campaign_seq"], data["sessions_seq"] = "3", [1], {}
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    assert [c["id"] for c in draft(capsys, world)][0] == "c01"
    assert add(capsys, world) == "n002"


def test_words_from_the_notes_do_not_leave_until_the_director_writes_them(capsys, world, monkeypatch):
    add(capsys, world)
    draft(capsys, world)
    ok(capsys, "session", world, "settle", "n001", "--accept", "c01,c02", "--added", "c01")
    film = lambda: ledger(world)["films"][-1]
    scene = lambda: next(s for s in ledger(world)["scenes"] if s["film"] == "f02")
    went = lambda: [sessions.may_leave(film(), "about"), sessions.may_leave(film(), "background"),
                    sessions.may_leave(scene(), "purpose"), *(sessions.may_leave(n, "text") for n in film()["notes"] + scene()["notes"])]
    assert film()["background"] and scene()["purpose"] and went() == [""] * 5
    set_ = ("film", world, "set", "f02")
    monkeypatch.setattr(fp, "actor", lambda: "claude")
    ok(capsys, *set_, "--background", "Drafted again from the notes.")
    assert went() == [""] * 5  # a turn's words may come from the notes still
    monkeypatch.setattr(fp, "actor", lambda: "director")
    ok(capsys, *set_, "--about", film()["about"], "--background", "My own words.")
    assert went() == ["", "My own words.", "", "", ""]  # a field saved as it was is not written by hand
    ok(capsys, *set_, "--about", "Mine.")
    ok(capsys, "scene", world, "set", scene()["id"], "--purpose", "Mine too.")
    assert went() == ["Mine.", "My own words.", "Mine too.", "", ""] and film()["from_notes"] == ["title"] and scene()["from_notes"] == ["name"]
    assert (sessions.may_leave(film(), "title"), sessions.may_leave(scene(), "name")) == ("f02", scene()["id"])
    assert sessions.may_leave({"background": "x"}, "background") == "x" and sessions.may_leave({}, "background") == ""
