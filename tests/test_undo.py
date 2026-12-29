"""Undo of an edit in place and of a removal: the words and the files that come back, what stands in the way, the last
change, and the time after which what was kept goes for good. Everything is under tmp."""

from __future__ import annotations

import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_changes import last, refused, undo, world  # noqa: F401
from test_film_production import ledger, ok, proj, run, touch  # noqa: F401

from film_production import fp  # noqa: E402  (test_film_production puts scripts/ on the path)

DAY = "%Y-%m-%d_%H%M%S"


def story(world) -> dict:
    return ledger(world)["films"][0]["artifacts"]["story"]


def amend(capsys, world, v, words) -> int:
    ok(capsys, "art", world, "project", "story", "amend", v, touch(world / "new.md", words))
    return last(world)["n"]


def add(capsys, world, n, words) -> None:
    ok(capsys, "art", world, "project", "story", "add", touch(world / f"story/story_v{n:03}.md", words))


def text(world, n) -> str:
    return (world / f"story/story_v{n:03}.md").read_text(encoding="utf-8")


def store(world):
    return fp.backups.home(world) / "removed"


def aged(world, what, **ago):
    """A copy kept that long ago, as backups.keep names and describes one."""
    d = store(world) / f"{(datetime.now() - timedelta(**ago)).strftime(DAY)}_00001"
    d.mkdir(parents=True)
    (d / "removed.json").write_text(json.dumps({"at": "2026-01-01T00:00:00Z", "by": "director", "n": 1, "said": [f"{what} removed"],
                                                "files": [], "bytes": 0}), encoding="utf-8")
    return d


def test_edits_go_back_one_by_one_and_leave_the_mark(capsys, world):
    ok(capsys, "review", world, "project", "story", "v1", "unkeep")
    first, second = amend(capsys, world, "v1", "two"), amend(capsys, world, "v1", "three")
    assert f"by change {second}" in refused(capsys, world, first)
    ok(capsys, "review", world, "project", "story", "v1", "keep")  # a mark given on the new words stands in nothing's way
    undo(capsys, world, second)
    assert text(world, 1) == "two"
    undo(capsys, world, first)
    assert text(world, 1) == "one" and fp.mark_of(story(world)["versions"][0]) == "kept"


def test_words_written_over_outside_the_ledger_are_not_lost_to_an_undo(capsys, world):
    n = amend(capsys, world, "v1", "two")
    touch(world / "story/story_v001.md", "by hand")
    assert "written over since, outside the ledger" in refused(capsys, world, n)
    assert text(world, 1) == "by hand"


def test_a_wipe_goes_back_beside_what_was_written_since(capsys, world):
    ok(capsys, "art", world, "project", "story", "remove", "all")
    wiped = last(world)["n"]
    add(capsys, world, 2, "again")
    out = ok(capsys, "revert", world, wiped)
    assert "v2 stays the version in use" in out and text(world, 1) == "one"
    assert story(world)["current"] == "v2" and [x["v"] for x in story(world)["versions"]] == ["v1", "v2"]
    undo(capsys, world)  # the way back takes v1 out again
    assert [x["v"] for x in story(world)["versions"]] == ["v2"]
    undo(capsys, world)
    assert text(world, 1) == "one" and story(world)["current"] == "v2"


def test_a_kept_version_comes_back_kept_beside_the_one_kept_since(capsys, world):
    ok(capsys, "art", world, "project", "story", "remove", "all")
    wiped = last(world)["n"]
    add(capsys, world, 2, "again")
    ok(capsys, "review", world, "project", "story", "v2", "keep")
    ok(capsys, "revert", world, wiped)
    assert [fp.mark_of(x, x["v"] == story(world)["current"]) for x in story(world)["versions"]] == ["kept", "kept"]


@pytest.mark.parametrize("what", ("edit", "removal"))
def test_what_is_not_kept_any_more_is_said_and_changes_nothing(capsys, world, what):
    if what == "edit":
        n, said = amend(capsys, world, "v1", "two"), "The words this edit replaced are not kept"
    else:
        ok(capsys, "art", world, "project", "story", "remove", "all")
        n, said = last(world)["n"], "The file of v1 is not kept any more"
    for d in store(world).iterdir():
        fp.backups.drop(d)
    assert said in refused(capsys, world, n)


def test_an_undo_that_cannot_be_saved_leaves_the_words_and_the_copies_as_they_were(capsys, world, monkeypatch):
    n = amend(capsys, world, "v1", "two")
    before, copies = (world / "production.json").read_bytes(), sorted(os.listdir(store(world)))
    real = os.replace

    def broken(a, b):
        if str(b).endswith("production.json"):
            raise OSError("disk full")
        return real(a, b)

    with monkeypatch.context() as m:
        m.setattr(fp.os, "replace", broken)
        with pytest.raises(OSError, match="disk full"):
            fp.main(["revert", str(world), str(n)])
    assert text(world, 1) == "two" and (world / "production.json").read_bytes() == before
    assert sorted(os.listdir(store(world))) == copies
    ok(capsys, "art", world, "project", "story", "remove", "all")
    n = last(world)["n"]
    with monkeypatch.context() as m:
        m.setattr(fp.os, "replace", broken)
        with pytest.raises(OSError, match="disk full"):
            fp.main(["revert", str(world), str(n)])
    assert not (world / "story/story_v001.md").exists()  # what the failed undo brought back is not left behind


def test_no_copy_no_edit(capsys, world, monkeypatch):
    def full(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(fp.backups, "keep", full)
    code, _, err = run(capsys, "art", world, "project", "story", "amend", "v1", touch(world / "new.md", "two"))
    assert code == 1 and "nothing was changed" in err and text(world, 1) == "one"


def test_the_last_change_is_the_newest_that_stands(capsys, world):
    def of(item=None):
        return (fp.last_change(ledger(world), item) or {}).get("n")

    title = last(world)["n"]
    n = amend(capsys, world, "v1", "two")
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    m = last(world)["n"]
    assert (of(), of("film:f01/story")) == (m, n)
    undo(capsys, world)
    assert of() == n  # one further back, and the undo itself is not what the next one undoes
    undo(capsys, world)
    assert of() == m  # the undo was undone: the change stands again
    undo(capsys, world, m)
    undo(capsys, world, n)
    assert of() == title


def test_what_was_kept_goes_after_the_worlds_time_and_an_archive_never(capsys, world):
    amend(capsys, world, "v1", "two")
    ok(capsys, "archive", world)
    archives = [a["file"] for a in fp.backups.archives(fp.backups.place(world.parent), world.name)]
    (now,) = store(world).iterdir()

    old, young = aged(world, "Old", days=30, minutes=1), aged(world, "Young", days=29, hours=23)
    theirs = [store(world) / "notes", old.with_name(old.name + " my copy"), old.with_name(old.name[:17]), old.with_name(old.name[:10])]
    for d in theirs:  # not named by the tool, whatever they look like
        d.mkdir()
    ok(capsys, "history", world)
    assert old.exists()  # reading empties nothing
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")  # 30 days when the world does not say
    assert not old.exists() and young.exists() and all(d.exists() for d in theirs) and now.exists()
    (said,) = [e for e in ledger(world)["log"] if "emptied" in e["event"]]
    assert said["event"] == "emptied after 30 days: Old removed (change 1)" and said["n"] == last(world)["n"]
    assert [s["events"] for s in fp.history(ledger(world))][0] == ["scene s01 set: name \"Two\"", said["event"]]
    ok(capsys, "project", world, "set", "--bin-days", "0")
    old = aged(world, "Older", days=4000)
    ok(capsys, "scene", world, "set", "s01", "--name", "Three")
    assert old.exists()  # 0 keeps for good
    ok(capsys, "project", world, "set", "--bin-days", "7")  # a shorter time takes nothing at once
    ok(capsys, "scene", world, "set", "s01", "--name", "Four")
    assert old.exists() and young.exists() and now.exists()
    since = datetime.fromisoformat(ledger(world)["bin_since"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
    assert fp.backups.goes(old.name, 7, ledger(world)["bin_since"]) == since + timedelta(days=7)
    data = ledger(world)
    data["bin_since"] = (datetime.now(timezone.utc) - timedelta(days=7, minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    ok(capsys, "scene", world, "set", "s01", "--name", "Five")
    assert not old.exists() and not young.exists() and now.exists()
    assert last(world)["event"].startswith("emptied after 7 days: Older removed (change 1); Young")
    assert [a["file"] for a in fp.backups.archives(fp.backups.place(world.parent), world.name)] == archives and archives


def test_an_undo_that_makes_the_time_shorter_takes_nothing_at_once(capsys, world):
    ok(capsys, "project", world, "set", "--bin-days", "0")
    n = last(world)["n"]
    old = aged(world, "Old", days=31)
    undo(capsys, world, n)
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    assert old.exists() and fp.bin_days(ledger(world)) == 30


def test_what_is_emptied_comes_back_when_the_save_fails(capsys, world, monkeypatch):
    old = aged(world, "Old", days=31)
    real = os.replace
    monkeypatch.setattr(fp.os, "replace", lambda a, b: (_ for _ in ()).throw(OSError("disk full")) if str(b).endswith("production.json") else real(a, b))
    with pytest.raises(OSError, match="disk full"):
        fp.main(["scene", str(world), "set", "s01", "--name", "Two"])
    assert old.is_dir() and not (world / "production.json.tmp").exists()


def test_on_a_full_disk_the_half_written_ledger_makes_room_and_no_copy_is_lost(capsys, world, monkeypatch):
    ledger_tmp, real_write, room = world / "production.json.tmp", Path.write_text, []

    def half(self, data, *a, **k):
        if self.name != ledger_tmp.name:
            return real_write(self, data, *a, **k)
        real_write(self, data[:100], *a, **k)
        raise OSError(28, "disk full")

    real_swap = fp.files_.swap_in
    new = touch(world / "new.md", "two")

    def swap(target, raw, **k):
        if raw == b"one":
            room.append(ledger_tmp.exists())
        return real_swap(target, raw, **k)

    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", half)
        m.setattr(fp.files_, "swap_in", swap)
        with pytest.raises(OSError):
            fp.main(["art", str(world), "project", "story", "amend", "v1", str(new)])
    assert room == [False] and text(world, 1) == "one" and not ledger_tmp.exists() and not list(store(world).iterdir())

    def fails(target, raw, **k):
        if raw == b"one":
            raise OSError(28, "disk full")
        return real_swap(target, raw, **k)

    before = (world / "production.json").read_bytes()
    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", half)
        m.setattr(fp.files_, "swap_in", fails)
        code, _, err = run(capsys, "art", world, "project", "story", "amend", "v1", new)
    (kept,) = store(world).iterdir()  # the only place the old words are now: it stays, and is named
    assert code == 1 and "could not be put back into story/story_v001.md" in err and kept.name in err
    assert [f.read_text(encoding="utf-8") for f in (kept / "files").iterdir()] == ["one"]
    assert (world / "production.json").read_bytes() == before and not ledger_tmp.exists()


def test_an_edit_of_a_version_that_is_not_in_use_any_more_names_what_came_after(capsys, world):
    n = amend(capsys, world, "v1", "one, longer")
    add(capsys, world, 2, "two")
    m = last(world)["n"]
    said = refused(capsys, world, n)
    assert "v1 is not the version in use any more" in said and f"change {m} came after it" in said and "Undo that one first." in said
    undo(capsys, world, m)
    undo(capsys, world, n)
    assert text(world, 1) == "one"


def test_the_newest_change_that_can_be_undone_is_found_past_a_spend(capsys, world):
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    n = last(world)["n"]
    ok(capsys, "cost", world, "add", "--usd", "1", "--what", "an upscale")
    L = fp.Ledger(str(world)).load()
    spent = fp.last_change(L.data)["n"]
    assert spent > n and fp.next_undo(L, None, spent)[0]["n"] == n
    assert fp.next_undo(L, "scene:s01", spent)[0]["n"] == n


def test_new_words_are_given_with_the_command(capsys, world, monkeypatch):
    def say(words):
        monkeypatch.setattr(fp.sys, "stdin", io.TextIOWrapper(io.BytesIO(words.encode("utf-8")), encoding="utf-8"))

    touch(world / "story/story_v002.md", "somebody's file")
    say("two\r\n")
    ok(capsys, "art", world, "project", "story", "add", "-", "--note", "said")
    entry = story(world)["versions"][-1]
    assert (entry["v"], entry["path"], entry["note"]) == ("v2", "story/story_v003.md", "said")
    assert text(world, 2) == "somebody's file" and (world / entry["path"]).read_bytes() == b"two\n"
    assert entry["sha1"] == fp.file_sha1(world / entry["path"]) and entry["bytes"] == 4
    say("a script")
    ok(capsys, "art", world, "film:f01", "script", "add", "-")
    assert (world / "story/f01/script_v001.md").read_text(encoding="utf-8") == "a script"
    (world / entry["path"]).write_bytes(b"two\r\nlines\r\n")
    say("three\nlines\n")
    ok(capsys, "art", world, "project", "story", "amend", "v2", "-")
    assert (world / entry["path"]).read_bytes() == b"three\r\nlines\r\n"  # the file's own line ends
    for args, words, why in ((("project", "story", "add", "-"), " \n", "empty"), (("s01", "refs", "add", "-"), "x", "Only the words of a text"),
                             (("project", "story", "add", "-"), "x" * 200_001, "longer than 200000")):
        say(words)
        code, _, err = run(capsys, "art", world, *args)
        assert code == 1 and why in err


def test_a_save_never_replaces_a_new_versions_file_that_came_meanwhile(capsys, world, monkeypatch):
    monkeypatch.setattr(fp.sys, "stdin", io.TextIOWrapper(io.BytesIO(b"the tool's"), encoding="utf-8"))
    before, keep = (world / "production.json").read_bytes(), fp.backups.take
    monkeypatch.setattr(fp.backups, "take", lambda *a: (touch(world / "story/story_v002.md", "theirs"), keep(*a))[1])
    with pytest.raises(OSError):
        fp.main(["art", str(world), "project", "story", "add", "-"])
    assert (world / "story/story_v002.md").read_text(encoding="utf-8") == "theirs"
    assert (world / "production.json").read_bytes() == before


def test_an_edit_never_replaces_words_written_at_the_last_moment(capsys, world, monkeypatch):
    before, keep = (world / "production.json").read_bytes(), fp.backups.take
    new = touch(world / "new.md", "mine")
    monkeypatch.setattr(fp.backups, "take", lambda *a: (touch(world / "story/story_v001.md", "theirs"), keep(*a))[1])
    assert "changed since" in refused_run(capsys, "art", world, "project", "story", "amend", "v1", new)
    assert text(world, 1) == "theirs" and (world / "production.json").read_bytes() == before


def refused_run(capsys, *args) -> str:
    code, _, err = run(capsys, *args)
    assert code == 1
    return err


def test_what_was_put_in_a_kept_folder_is_named_when_it_goes(capsys, world):
    old = aged(world, "Old", days=31)
    touch(old / "mine/list.md", "x")
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")
    assert not old.exists()
    assert [e["event"] for e in ledger(world)["log"]][-1] == (
        "emptied after 30 days: Old removed (change 1), with what was put in its folder since: mine/list.md")


def test_an_edit_that_was_cut_off_says_where_the_words_before_are(capsys, world):
    amend(capsys, world, "v1", "two")
    before = (world / "production.json").read_bytes()
    amend(capsys, world, "v1", "three")
    (world / "production.json").write_bytes(before)  # the file was written, the ledger was not
    (row,) = [x for x in fp.affected(fp.Ledger(str(world)).load()) if x["kind"] == "changed-file"]
    kept = row["text"].split("the words it was registered with are kept in backups/")[1]
    assert (fp.backups.home(world).parent / kept).read_text(encoding="utf-8") == "two"


@pytest.mark.parametrize("odd", ("30", -1, True, None, 10 ** 6, 2.5))
def test_a_time_that_cannot_be_read_empties_nothing(odd):
    assert fp.bin_days({"bin_days": odd}) is None and fp.bin_days({}) == 30


def test_the_time_is_the_directors_and_has_bounds(capsys, world, monkeypatch):
    for n in ("-1", "3651"):
        code, _, err = run(capsys, "project", world, "set", f"--bin-days={n}")
        assert code == 1 and "1 to 3650 days, or 0 for good" in err
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    code, _, err = run(capsys, "project", world, "set", "--bin-days", "1")
    assert code == 3 and "bin_days" not in ledger(world)


def test_the_logged_words_are_said_without_marks_and_paths(capsys, world):
    amend(capsys, world, "v1", "two")
    said = [fp.plain_event(last(world)["event"])]
    undo(capsys, world)
    said.append(fp.plain_event(last(world)["event"]))
    n = last(world)["n"]
    undo(capsys, world)
    said.append(fp.plain_event(last(world)["event"]))
    ok(capsys, "art", world, "project", "story", "remove", "all")
    said.append(fp.plain_event(last(world)["event"]))
    assert said == ["Idea v1 edited in place", f"Undid change {n - 1}: Idea v1 edited in place",
                    f"Undid change {n}: the undo of change {n - 1}", "Idea v1 removed (it was kept)"]
    assert fp.plain_event("project story v1 amended by director (was approved, sha1 0 to 1)") == "Idea v1 edited in place (it was kept)"  # an older log
    ok(capsys, "art", world, "film:f01", "script", "add", touch(world / "story/script_v001.md", "one"))
    ok(capsys, "art", world, "film:f01", "script", "remove", "all")
    assert fp.plain_event(last(world)["event"]) == "Script v1 removed, film f01"
    assert fp.plain_event("scene s01 set") == "scene s01 set"


@pytest.mark.parametrize("logged, said", [
    ("job j1 set: duration 6 (was 5)", "take j1 set: duration 6 (was 5)"),
    ("job j1 archived", "take j1 archived"),
    ("job j3 set: duration as job j1; job j4 added, a rehearsal of j1", "take j3 set: duration as take j1; take j4 added, a rehearsal of j1"),
    ("take j1/2 back to draft", "version 2 of j1 back to draft"),
    ("take j1/2 approved: job done, better than take j1/1; superseded take 1", "version 2 of j1 approved: job done, better than take j1/1; superseded version 1"),
    ("take j1/2 added (pending): jobs/j1/take_2.mp4 $1.00", "version 2 of j1 added (pending): jobs/j1/take_2.mp4 $1.00"),
    ("note on j1 take 2 at 3 s by director: the job of take 2", "note on version 2 of j1 at 3 s by director: the job of take 2"),
    ("cut of s01: sh010 plays take j1/2", "cut of s01: sh010 plays version 2 of j1"),
    ("flag F001 on take:j1/2 by claude: job x", "flag F001 on version 2 of j1 by claude: job x"),
    ("reverted change 4: take j1/2 approved", "Undid change 4: version 2 of j1 approved"),
    ("library r001 take 2 made by Krea 2: a.png", "library r001 version 2 made by Krea 2: a.png"),
    ("library r001 is take 2 now: a.png", "library r001 is version 2 now: a.png"),
    ("take j1/2 approved; superseded take 1", "version 2 of j1 approved; superseded version 1"),
    ("film f02 removed with 1 scene, 2 takes, 1 flag: The door", "film f02 removed with 1 scene, 2 versions, 1 flag: The door"),
    ("film f02 removed with 1 take", "film f02 removed with 1 version"),
    ("scene s01 removed with 2 jobs, 3 takes, 1 flag", "scene s01 removed with 2 takes, 3 versions, 1 flag"),
    ("scene s01 removed with 1 job", "scene s01 removed with 1 take"),
    ("scene s01 removed with 1 flag", "scene s01 removed with 1 flag"),
    ("job j1 removed with 1 rehearsal, 1 take", "take j1 removed with 1 rehearsal, 1 version"),
    ("reverted change 17: job j1 removed with 2 takes", "Undid change 17: take j1 removed with 2 versions"),
    ("line l01 set on s01: Ana: sent by job, she says; sent by jobs j1, j2; not sent by job j3", "line l01 set on s01: Ana: sent by job, she says; sent by takes j1, j2; not sent by take j3"),
    ("emptied after 30 days: take j1/2 removed (change 5); job j3 removed (change 6)", "emptied after 30 days: version 2 of j1 removed (change 5); take j3 removed (change 6)"),
    ("j1 prompt v2 registered: jobs/j1/prompt_v002.txt", "j1 prompt v2 registered: jobs/j1/prompt_v002.txt")])
def test_the_desk_says_take_and_version_where_the_log_says_job_and_take(logged, said):
    assert fp.desk_event(logged) == said == fp.desk_event(said) and (logged.startswith("reverted") or fp.plain_event(logged) == logged)


def test_the_words_of_a_file_outside_the_world_are_not_shown(capsys, world, tmp_path):
    away = touch(tmp_path / "away" / "fake_api_key.txt", "FAKE-SECRET-123")
    data = ledger(world)
    slot = next(x["artifacts"]["story"] for x in (data, *data["films"]) if (x.get("artifacts") or {}).get("story"))
    slot["versions"][0]["path"] = Path(away).as_posix()
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    code, out, err = run(capsys, "art", world, "project", "story", "show", slot["versions"][0]["v"])
    assert code == 1 and "outside this world" in err and "FAKE-SECRET" not in out + err


@pytest.mark.parametrize("field", ("cast", "locations", "scenes"))
@pytest.mark.parametrize("odd", (5, [5], "Ann", {"a": 1}))
def test_an_odd_value_in_the_library_stops_no_undo(capsys, world, field, odd):
    ok(capsys, "cast", world, "set", "Ann", "--about", "tall")
    data = ledger(world)
    data["library"][0][field] = odd
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    undo(capsys, world, last(world)["n"])
    assert ledger(world)["bible"]["cast"]["Ann"].get("about") != "tall"


@pytest.mark.parametrize("odd", (5, [5], {"a": 1}, True))
def test_an_odd_sheet_is_no_picture(world, odd):
    assert fp.picture_there(fp.Ledger(str(world)).load(), odd) is False


@pytest.mark.parametrize("to", ["Yard", ""])
def test_a_plan_from_before_looks_names_the_place_that_was_set_since(capsys, proj, to):  # noqa: F811
    from test_casting import PLAN
    from test_guises import old_shape
    from test_film_production import init
    w = proj
    init(capsys, w)
    ok(capsys, "cast", w, "add", "Tailor", "--about", "a tailor")
    ok(capsys, "cast", w, "add", "Client", "--about", "a client")
    ok(capsys, "location", w, "add", "the shop", "--about", "a small shop")
    ok(capsys, "location", w, "add", "Yard", "--about", "a yard")
    ok(capsys, "scene", w, "add", "s09", "--name", "Fitting")
    ok(capsys, "plan", w, "s09", "add", touch(w / "plan_in.md", PLAN))
    given = last(w)["n"]
    old_shape(w)
    data = ledger(w)
    save = next(e for e in data["log"] if e.get("n") == given)
    save["changes"] = [c for c in save["changes"] if c["path"][-1] != "location"]
    scene = next(s for s in data["scenes"] if s["id"] == "s09")
    for sh in [*scene["shots"], *(c["after"] for c in save["changes"] if c["path"][2] == "shots" and c["path"][3] != "(order)")]:
        sh["location"] = "the shop"
    (w / fp.LEDGER).write_text(json.dumps(data), encoding="utf-8")
    ok(capsys, "scene", w, "set", "s09", "--location", to)
    placed = last(w)["n"]
    said = refused(capsys, w, given)
    assert f"by change {placed} " in said and "Undo that one first" in said
    undo(capsys, w, placed)
    undo(capsys, w, given)
    assert next(s for s in ledger(w)["scenes"] if s["id"] == "s09")["shots"] == []
