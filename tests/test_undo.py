"""Undo of an edit in place and of a removal: the words and the files that come back, what stands in the way, the last
change, and the time after which what was kept goes for good. Everything is under tmp."""

from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest

from test_changes import last, refused, undo, world  # noqa: F401
from test_film_production import approve, ledger, ok, proj, run, touch, unordered  # noqa: F401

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


def test_edits_go_back_one_by_one_with_the_verdict_they_changed(capsys, world):
    ok(capsys, "review", world, "project", "story", "v1", "reject")
    first, second = amend(capsys, world, "v1", "two"), amend(capsys, world, "v1", "three")
    assert story(world)["versions"][0]["verdict"] == "pending"
    assert f"by change {second}" in refused(capsys, world, first)
    undo(capsys, world, second)
    assert text(world, 1) == "two"
    undo(capsys, world, first)
    assert text(world, 1) == "one" and story(world)["versions"][0]["verdict"] == "rejected"


def test_a_verdict_given_on_the_new_words_stands_in_the_way(capsys, world):
    add(capsys, world, 2, "two")
    n = amend(capsys, world, "v2", "two, longer")
    approve(capsys, world, "project", "story", "v2")
    judged = last(world)["n"]
    assert f"v2 was approved since, on the words it has now, by change {judged}. Undo that one first." in refused(capsys, world, n)
    undo(capsys, world)
    undo(capsys, world, n)
    assert text(world, 2) == "two" and story(world)["versions"][1]["verdict"] == "pending"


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
    assert "v2 stays the current version" in out and text(world, 1) == "one"
    assert story(world)["current"] == "v2" and [x["v"] for x in story(world)["versions"]] == ["v1", "v2"]
    undo(capsys, world)  # the way back takes v1 out again
    assert [x["v"] for x in story(world)["versions"]] == ["v2"]
    undo(capsys, world)
    assert text(world, 1) == "one" and story(world)["current"] == "v2"


def test_an_approved_version_comes_back_superseded_when_another_is_approved_now(capsys, world):
    ok(capsys, "art", world, "project", "story", "remove", "all")
    wiped = last(world)["n"]
    add(capsys, world, 2, "again")
    approve(capsys, world, "project", "story", "v2")
    assert "comes back as superseded" in ok(capsys, "revert", world, wiped)
    assert [x["verdict"] for x in story(world)["versions"]] == ["superseded", "approved"]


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

    def aged(**ago):
        d = store(world) / f"{(datetime.now() - timedelta(**ago)).strftime(DAY)}_00001"
        d.mkdir()
        return d

    old, young, odd = aged(days=30, minutes=1), aged(days=29, hours=23), store(world) / "notes"
    odd.mkdir()
    ok(capsys, "scene", world, "set", "s01", "--name", "Two")  # 30 days when the world does not say
    assert not old.exists() and young.exists() and odd.exists() and now.exists()
    ok(capsys, "project", world, "set", "--bin-days", "0")
    old = aged(days=4000)
    ok(capsys, "scene", world, "set", "s01", "--name", "Three")
    assert old.exists()  # 0 keeps for good
    ok(capsys, "project", world, "set", "--bin-days", "7")
    assert not old.exists() and not young.exists() and now.exists()  # a shorter time empties at once
    assert [a["file"] for a in fp.backups.archives(fp.backups.place(world.parent), world.name)] == archives and archives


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
    assert said == ["Idea v1 edited in place (it was approved)", f"Undid change {n - 1}: Idea v1 edited in place (it was approved)",
                    f"Undid change {n}: the undo of change {n - 1}", "Idea v1 removed (it was approved)"]
    ok(capsys, "art", world, "film:f01", "script", "add", touch(world / "story/script_v001.md", "one"))
    ok(capsys, "art", world, "film:f01", "script", "remove", "all")
    assert fp.plain_event(last(world)["event"]) == "Script v1 removed, film f01"
    assert fp.plain_event("scene s01 set") == "scene s01 set"
