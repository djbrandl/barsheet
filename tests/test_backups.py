"""Tests for what is kept of a world outside its folder (backups.py): the copy before each removal, and a world saved as
one archive and opened again. Every test works on a tmp_path project."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from test_changes import last, undo, world  # noqa: F401
from test_film_production import init, ledger, ok, proj, run, shotlist, touch  # noqa: F401

from film_production import fp  # noqa: E402  (test_film_production puts scripts/ on the path)

backups = fp.backups


def kept(proj) -> list[dict]:
    return backups.kept(proj)


def folder(proj, row):
    return backups.home(proj) / "removed" / row["id"]


# --------------------------------------------------------------------------- where
def test_the_place_is_beside_the_projects_folder_and_never_inside_it(tmp_path, monkeypatch):
    assert backups.home(tmp_path / "projects" / "alpha") == tmp_path / "backups" / "alpha"
    assert backups.home(tmp_path / "alpha") == tmp_path / "backups" / "alpha"  # a world kept anywhere else
    (tmp_path / "alpha").mkdir()
    monkeypatch.chdir(tmp_path / "alpha")
    assert backups.home(Path(".")) == tmp_path / "backups" / "alpha"  # named from inside it
    ignored = (fp.ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/backups/" in ignored  # the repository is public


# --------------------------------------------------------------------------- before a removal
def removing_commands() -> set[tuple]:
    """Every fp command that can take something out, read off fp itself: a new one fails the test below until it is there."""
    sub = next(a for a in fp.build_parser()._actions if isinstance(a.choices, dict))
    out = {(name, op) for name, p in sub.choices.items() for a in p._actions if a.dest == "op"
           for op in a.choices if op in ("remove", "clear", "delete")}
    return out | {("job", *m) for m in re.findall(r"\b(ref|segment) <jid> (remove|clear)\b", fp.JOB_USAGE)}


def test_every_removing_command_first_keeps_the_ledger_and_names_the_files(capsys, world):
    for n in (2, 3):
        ok(capsys, "art", world, "project", "story", "add", touch(world / f"story/story_v00{n}.md", f"words {n}"))
    ok(capsys, "job", world, "s01", "add", "c1", "--shots", "sh020", "--duration", "10", "--target", "h3")
    ok(capsys, "job", world, "s01", "set", "c1", "--h3-mode", "i2v", "--continuity", "chain")
    segment = ("job", world, "s01", "segment", "c1", "add", "--panel", "r001")
    ok(capsys, "ref", world, "add", touch(world / "refs/door.png", "door"))
    data = ledger(world)
    door = next(x for x in data["library"] if str(x.get("path")).endswith("door.png"))
    door["takes"] = [{"n": 1, "path": Path(touch(world / "refs/candidates/door_1.png", "one")).relative_to(world).as_posix()}]
    (world / "production.json").write_text(json.dumps(data), encoding="utf-8")
    steps = [  # (the command it stands for or None, the command, the files of what it takes out; None: it takes nothing)
        (None, segment, None), (None, segment, None),
        (("job", "segment", "remove"), ("job", world, "s01", "segment", "c1", "remove", "2"), []),
        (("job", "segment", "remove"), ("job", world, "s01", "segment", "c1", "remove", "1"), []),  # the last one
        (None, segment, None), (None, segment, None),
        (("job", "segment", "clear"), ("job", world, "s01", "segment", "c1", "clear"), []),
        (("job", "ref", "remove"), ("job", world, "s01", "ref", "j1", "remove", "r001"), []),
        (None, ("job", world, "s01", "ref", "j1", "add", "r001", "--role", "prop"), None),
        (("job", "ref", "clear"), ("job", world, "s01", "ref", "j1", "clear"), []),
        (("picture", "remove"), ("picture", world, "remove", door["id"], "1"), None),  # a mark: the entry and its file stay
        (("ref", "remove"), ("ref", world, "remove", "r001"), ["refs/lamp.png"]),
        (("audio", "remove"), ("audio", world, "s01", "remove", "a01"), ["audio/rain.wav"]),
        (("line", "remove"), ("line", world, "s01", "remove", "l01"), []),
        (None, ("shot", world, "s01", "add", "sh030", "--range", "5", "6"), None),
        (("shot", "remove"), ("shot", world, "s01", "remove", "sh030"), []),
        (None, ("job", world, "s01", "add", "j9", "--duration", "5"), None),
        (("job", "remove"), ("job", world, "s01", "remove", "j9"), []),
        (("lock", "remove"), ("lock", world, "remove", "K001"), []),
        (None, ("look", world, "add", "--title", "dusk"), None),
        (("look", "remove"), ("look", world, "remove", "LK001"), []),
        (None, ("style", world, "add", "--title", "ink"), None),
        (("style", "remove"), ("style", world, "remove", "ST001"), []),
        (None, ("shot", world, "s01", "set", "sh010", "--cast", "", "--location", ""), None),  # cleared fields
        (("cast", "remove"), ("cast", world, "remove", "Ann"), []),  # the picture stays, as an entry of the library
        (("location", "remove"), ("location", world, "remove", "Hall"), []),
        (None, ("prop", world, "add", "Bell", "--about", "bronze"), None),
        (None, ("guise", world, "add", "prop:Bell", "--name", "Cracked"), None),
        (("guise", "remove"), ("guise", world, "remove", "prop:Bell/g02"), []),
        (("prop", "remove"), ("prop", world, "remove", "Bell"), []),
        (None, ("scene", world, "add", "s02", "--name", "Two"), None),
        (("scene", "remove"), ("scene", world, "remove", "s02"), []),
        (None, ("cut", world, "new", "--name", "Short"), None),
        (("cut", "remove"), ("cut", world, "remove", "cut2"), []),
        (None, ("film", world, "add", "--title", "Second"), None),
        (("film", "remove"), ("film", world, "remove", "f02"), []),
        (("art", "remove"), ("art", world, "project", "story", "remove", "v2"), ["story/story_v002.md"]),
        (("art", "remove"), ("art", world, "project", "story", "remove", "all"), ["story/story_v001.md", "story/story_v003.md"]),
        (None, ("session", world, "add", "--title", "Night one", "--file", touch(world / "pasted.txt", "words")), None),
        (("session", "remove"), ("session", world, "remove", "n001"), ["sessions/n001/notes.md"]),
    ]
    assert {c for c, *_ in steps if c} == removing_commands()
    for command, argv, files in steps:
        had, was = len(kept(world)), (world / "production.json").read_bytes()
        words = {f: (world / f).read_bytes() for f in files or []}
        ok(capsys, *argv)
        rows = kept(world)
        if files is None:
            assert len(rows) == had, argv
            continue
        assert len(rows) == had + 1, argv
        row, entry = max(rows, key=lambda r: r["n"]), last(world)
        said = [e["event"] for e in ledger(world)["log"] if e.get("n") == entry["n"]]
        assert (row["n"], row["by"], row["said"]) == (entry["n"], "director", said)
        assert (folder(world, row) / "production.json").read_bytes() == was
        if command in (("art", "remove"), ("session", "remove")):  # these delete files: each is copied first
            assert [f["path"] for f in row["files"]] == files and not any((world / f).exists() for f in files)
            assert {f["path"]: (folder(world, row) / f["kept"]).read_bytes() for f in row["files"]} == words
            continue
        # the file stays in the world, so it is named and not copied
        assert row["files"] == [{"path": f, "kept": None, "stays": True} for f in files], argv
        assert all((world / f).is_file() for f in files) and not (folder(world, row) / "files").exists()
    assert [x["takes"][0]["verdict"] for x in ledger(world)["library"] if x["id"] == door["id"]] == ["rejected"]
    assert (world / "refs/candidates/door_1.png").is_file()
    assert not (world / "backups").exists() and not list(backups.home(world).rglob(".part-*"))


def test_what_is_gone_is_judged_from_the_ledger_however_the_save_wrote_it():
    gone = lambda a, b: [name for name, _ in fp.changes.removed(a, b)]
    job = lambda **h3: {"scenes": [{"id": "s01", "jobs": [{"id": "j1", **h3}]}]}
    segs = [{"panel": "r001", "seed": 1}, {"panel": "r002", "seed": 1}]
    for after in (job(h3={"segments": None}), job(h3={"segments": []}), job(h3={}), job(h3=None), job()):
        assert gone(job(h3={"segments": segs}), after) == ["segments", "segments"], after
    assert gone(job(h3={"segments": segs}), job(h3={"segments": segs[1:]})) == ["segments"]
    assert gone(job(h3={"segments": segs}), job(h3={"segments": [{**segs[0], "seed": 2}, segs[1]]})) == []  # set
    assert gone(job(refs=[segs[0], segs[0]]), job(refs=[segs[0]])) == ["refs"]  # two alike
    slot = {"current": "v1", "versions": [{"v": "v1", "path": "a"}]}
    assert gone({"artifacts": {"song": slot}}, {"artifacts": {}}) == ["v1"]
    assert gone({"bible": {"cast": {"Ann": {}}}}, {"bible": {"cast": {}}}) == ["Ann"]
    assert gone({"gates": {"g": {"state": "met"}}, "title": "x", "tags": ["a"]}, {"gates": {}, "tags": []}) == []


def remove_and_delete(world, *names) -> None:
    """What a command that deletes files does: it names them to the save, and deletes them after it."""
    with fp.ledger_lock(world):
        L = fp.Ledger(str(world)).load()
        L.data["library"] = [x for x in L.data["library"] if x["id"] != "r001"]
        L.save("library r001 removed with its file", deletes=list(names))
        for n in names:
            p = world / n
            shutil.rmtree(p) if p.is_dir() else p.unlink()


def test_the_files_a_removal_deletes_are_copied_first(capsys, world, monkeypatch):
    touch(world / "shots/a/one.png", "1")
    touch(world / "shots/fal_token.txt", A_KEY)
    remove_and_delete(world, "refs/lamp.png", "shots")
    (row,) = kept(world)
    lamp = next(x for x in row["files"] if x["path"] == "refs/lamp.png")
    shots = next(x for x in row["files"] if x["path"] == "shots")
    assert (folder(world, row) / lamp["kept"]).read_text() == "refs/lamp.png" and not (world / "refs/lamp.png").exists()
    assert (folder(world, row) / shots["kept"] / "a/one.png").read_text() == "1"
    assert shots["left_out"] == [{"path": "fal_token.txt", "why": "it reads as a key"}]
    assert row["bytes"] > 0 and not [p for p in folder(world, row).rglob("*") if "token" in p.name]


def test_a_revert_that_takes_something_out_keeps_it_too(capsys, world):
    ok(capsys, "art", world, "s01", "stills", "add", touch(world / "stills/s01/v001/s01_sh010_door.png", "a").parent)
    undo(capsys, world)
    row = kept(world)[0]
    assert row["said"][0].startswith("reverted change")
    assert row["files"] == [{"path": "stills/s01/v001", "kept": None, "stays": True}]


def test_no_copy_no_removal(capsys, world, monkeypatch):
    was = (world / "production.json").read_bytes()

    def full(*a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backups.shutil, "copy2", full)
    code, _, err = run(capsys, "ref", world, "add", touch(world / "refs/second.png"))
    assert code == 0  # nothing goes: nothing to copy
    was = (world / "production.json").read_bytes()
    code, _, err = run(capsys, "line", world, "s01", "remove", "l01")
    assert code == 1 and "nothing was removed" in err and "No space" not in err
    assert (world / "production.json").read_bytes() == was
    assert kept(world) == [] and not list(backups.home(world).rglob(".part-*"))


def test_a_version_whose_copy_fails_or_would_not_be_made_keeps_its_file(capsys, world, monkeypatch):
    old = world / "story/story_v001.md"
    ok(capsys, "art", world, "project", "story", "add", touch(world / "story/story_v002.md", "two"))
    was = (world / "production.json").read_bytes()
    with monkeypatch.context() as m:
        real = backups.shutil.copy2
        m.setattr(backups.shutil, "copy2",
                  lambda a, b: (_ for _ in ()).throw(OSError(28, "full")) if str(a).endswith(".md") else real(a, b))
        for which in ("v1", "older", "all"):
            code, _, err = run(capsys, "art", world, "project", "story", "remove", which)
            assert code == 1 and "nothing was removed" in err
    assert (world / "production.json").read_bytes() == was and old.read_text() == "one" and kept(world) == []
    ok(capsys, "adopt", world, "project", "song", touch(world / "story/my_api_key.txt", A_KEY))
    assert "kept v1 (it reads as a key, so no copy of it is made)" in ok(
        capsys, "art", world, "project", "song", "remove", "all")
    (row,) = kept(world)
    assert row["files"] == [{"path": "story/my_api_key.txt", "kept": None, "stays": True}]
    assert (world / "story/my_api_key.txt").is_file()


def test_a_ledger_that_could_not_be_written_leaves_no_copy_behind(capsys, world, monkeypatch):
    was = (world / "production.json").read_bytes()
    real = fp.os.replace

    def refuse(src, dst):
        if str(dst).endswith("production.json"):
            raise OSError("no")
        return real(src, dst)

    monkeypatch.setattr(fp.os, "replace", refuse)
    with pytest.raises(OSError):
        run(capsys, "line", world, "s01", "remove", "l01")
    assert (world / "production.json").read_bytes() == was and kept(world) == []


def test_a_file_that_is_gone_or_reads_as_a_key_is_said_and_does_not_stop_a_removal(capsys, world):
    (world / "refs/ann.png").unlink()
    ok(capsys, "shot", world, "s01", "set", "sh010", "--cast", "")
    ok(capsys, "line", world, "s01", "remove", "l01")
    ok(capsys, "cast", world, "remove", "Ann")  # her picture is the library's: it goes with its entry
    ok(capsys, "ref", world, "remove", next(x["id"] for x in ledger(world)["library"] if x.get("path") == "refs/ann.png"))
    assert max(kept(world), key=lambda r: r["n"])["files"] == [
        {"path": "refs/ann.png", "kept": None, "why": "it was not there any more"}]
    ok(capsys, "ref", world, "add", touch(world / "refs/my_api_key.txt", A_KEY))
    ok(capsys, "ref", world, "remove", "r004")
    assert max(kept(world), key=lambda r: r["n"])["files"] == [{"path": "refs/my_api_key.txt", "kept": None, "stays": True}]


KEYS = ("fal_token.txt", "elevenlabs_key.txt", ".env", ".env.local", "x.key", "elevenlabs.key", "server.pem",
        "credentials.json", "client_secret.json", "apikey.txt", "api-key.txt", "api-key.json", "secrets_prod.json", "falkey.txt")


A_KEY = "r8_SECRETVALUE" + "aB3d" * 8  # made up
WORK = ("hall_key.psd", "hall_key.svg", "hall_key.fbx", "hall_key.glb", "lost_keys.srt", "shape_keys.json", "color_key.csv", "color_key.json",
        "The_Silver_Key.fountain", "The_Silver_Key.txt", "secret_door.txt", "token_sheet.pdf", "password.txt", "keys/a.txt", "credentials_map.psd")


def test_an_archive_leaves_no_work_out_for_a_word_in_its_name(capsys, world):
    for name in WORK:
        touch(world / "notes" / name, "work")
    touch(world / "notes/plain.md", A_KEY)
    touch(world / "notes/auth.json", "{}")
    touch(world / "notes/named/credentials.txt", "The goblin's credentials, and nothing else.")
    ok(capsys, "ref", world, "add", world / "notes/named/credentials.txt")  # the ledger names it: its name alone is no reason
    out, z = archive(capsys, world)
    with zipfile.ZipFile(z) as f:
        names = {n.partition("/")[2] for n in f.namelist()}
    assert {f"notes/{n}" for n in WORK} | {"notes/named/credentials.txt"} <= names
    (row,) = backups.archives(backups.place(world.parent))
    assert [x for x in row["left_out"] if x["path"].startswith("notes/")] == [
        {"path": f"notes/{n}", "why": "it reads as a key"} for n in ("auth.json", "plain.md")]
    assert "notice: not in it: notes/plain.md (it reads as a key)" in out


def test_a_copy_that_cannot_be_read_is_listed_as_that(capsys, world):
    ok(capsys, "line", world, "s01", "remove", "l01")
    (folder(world, kept(world)[0]) / "removed.json").write_text("{", encoding="utf-8")
    assert kept(world)[0]["said"] == ["What was kept here cannot be read."]


# --------------------------------------------------------------------------- one archive
def archive(capsys, proj):
    out = ok(capsys, "archive", proj)
    return out, next((backups.home(proj) / "archives").glob("*.zip"))


def tree(root) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not p.name.endswith(".lock")}


def test_a_world_saves_to_one_archive_and_opens_again_the_same(capsys, world, tmp_path):
    touch(world / "takes/log.jsonl", "{}\n")
    touch(world / "story/Zoë's idea.md", "ü")
    before = tree(world)
    out, z = archive(capsys, world)
    assert f"{len(before)} files" in out and tree(world) == before
    with zipfile.ZipFile(z) as f:
        assert {n.split("/")[0] for n in f.namelist()} == {"proj", backups.MANIFEST}
    shutil.rmtree(world)  # the world is lost
    ok(capsys, "open-archive", world, z)
    assert tree(world) == before
    assert "all" in ok(capsys, "verify", world)
    ok(capsys, "open-archive", tmp_path / "again", z)  # beside it, under another name
    assert tree(tmp_path / "again") == before
    ok(capsys, "scene", tmp_path / "again", "set", "s01", "--name", "Other")
    assert tree(world) == before
    assert not list(tmp_path.glob(".opening-*"))


def test_a_file_saved_while_an_archive_is_written_is_in_it_when_its_ledger_names_it(capsys, world, monkeypatch):
    real = zipfile.ZipFile.write

    def write(self, name, arcname, *a, **k):
        if arcname == "proj/production.json" and not (world / "refs/late.png").exists():
            ok(capsys, "ref", world, "add", touch(world / "refs/late.png", "late"))  # another window saves just before
        return real(self, name, arcname, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, "write", write)
    _, z = archive(capsys, world)
    with zipfile.ZipFile(z) as f:
        assert b"refs/late.png" in f.read("proj/production.json") and "proj/refs/late.png" in f.namelist()


def test_keys_locks_and_links_stay_out_of_an_archive_and_the_first_and_last_are_named(capsys, world, tmp_path):
    for name in KEYS:
        touch(world / "notes" / name, A_KEY)
    touch(world / "refs/secret_door.png", "a door")
    touch(world / "refs/token_sheet.pdf", "the goblins' counters")
    touch(world / "takes/runs/going.lock", "")
    touch(tmp_path / "elsewhere/private.txt", "SECRETVALUE")
    linked = os.name != "nt" or subprocess.run(["cmd", "/c", "mklink", "/J", str(world / "linked"),
                                                str(tmp_path / "elsewhere")], capture_output=True).returncode == 0
    if os.name != "nt":
        (world / "linked").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    out, z = archive(capsys, world)
    with zipfile.ZipFile(z) as f:
        names = {n.partition("/")[2] for n in f.namelist()}
        assert not any(b"SECRETVALUE" in f.read(n) for n in f.namelist())
    assert {"refs/secret_door.png", "refs/token_sheet.pdf", "production.json"} <= names
    assert not [n for n in names if n.endswith((".lock", ".tmp")) or n.split("/")[-1] in KEYS]
    (row,) = backups.archives(backups.place(world.parent))  # and in the list, from the archive itself
    for name in KEYS:
        assert f"notice: not in it: notes/{name} (it reads as a key)" in out
        assert {"path": f"notes/{name}", "why": "it reads as a key"} in row["left_out"]
    assert not linked or "linked (it is a link to another folder)" in out


def test_a_file_used_from_outside_the_world_is_named(capsys, world, tmp_path):
    song = touch(tmp_path / "music/song.wav", "la")
    ok(capsys, "audio", world, "s01", "add", song, "--kind", "song")
    out, _ = archive(capsys, world)
    assert f"not in it: {song.as_posix()} (the world uses it from outside its own folder)" in out
    (row,) = backups.archives(backups.place(world.parent))
    assert row["left_out"] == [{"path": song.as_posix(), "why": "the world uses it from outside its own folder"}]


def test_no_archive_while_a_run_is_going(capsys, world, monkeypatch):
    from test_film_desk_runs import runs_base as runs
    beside = runs.marker_beside(world, "0a1b").name  # a second take that goes beside the first
    marks = (runs.MARKER, beside, runs.REVIEW_MARKER, runs.VOICE_MARKER)
    for mark in marks:
        f = touch(world / "takes/runs" / mark, "{}")
        code, _, err = run(capsys, "archive", world)
        assert code == 1 and "A run of this world is going" in err
        f.unlink()
    assert not list(backups.home(world).rglob("*.zip"))
    real = zipfile.ZipFile.write

    def write(self, name, arcname, *a, **k):  # a marker written by a program that asks for no lock
        touch(world / "takes/runs/going.json", "{}")
        touch(world / "takes/runs" / beside, "{}")
        return real(self, name, arcname, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, "write", write)
    _, z = archive(capsys, world)
    with zipfile.ZipFile(z) as f:
        assert not [n for n in f.namelist() if "/going" in n]


def test_one_archive_of_a_world_at_a_time_and_a_run_can_see_it(capsys, world, monkeypatch):
    assert fp.archiving(world) is False
    backups.home(world).mkdir(parents=True)
    monkeypatch.setattr(fp.base, "LOCK_WAIT_S", 0.1)
    with fp.archive_lock(world):
        assert fp.archiving(world) is True
        code, _, err = run(capsys, "archive", world)
        assert code == 1 and "is being saved" in err
    assert fp.archiving(world) is False


def test_a_folder_that_cannot_be_read_stops_an_archive_and_a_deletion(capsys, world, monkeypatch):
    touch(world / "renders/deep/a.png")
    real = os.scandir

    def scandir(path):
        if str(path).endswith("deep"):
            raise PermissionError(13, "Access is denied", str(path))
        return real(path)

    monkeypatch.setattr(os, "scandir", scandir)
    code, _, err = run(capsys, "archive", world)
    assert code == 1 and "renders/deep could not be read" in err and "Access is denied" not in err
    assert not list(backups.home(world).rglob("*.zip*"))
    was = (world / "production.json").read_bytes()
    with pytest.raises(fp.UserError, match="nothing was removed"):
        remove_and_delete(world, "renders")
    assert (world / "production.json").read_bytes() == was and (world / "renders/deep").is_dir() and kept(world) == []


def test_an_archive_that_cannot_be_whole_is_not_kept(capsys, world, monkeypatch):
    real = zipfile.ZipFile.write

    def busy(self, name, *a, **k):
        if str(name).endswith("lamp.png"):
            raise PermissionError(13, "in use")
        return real(self, name, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, "write", busy)
    code, _, err = run(capsys, "archive", world)
    assert code == 1 and "refs/lamp.png could not be read" in err and "in use" not in err
    monkeypatch.undo()
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10, 9, 1))
    code, _, err = run(capsys, "archive", world)
    assert code == 1 and "not enough room" in err
    assert list((backups.home(world) / "archives").iterdir()) == []


def test_opening_never_writes_over_a_world_and_a_bad_archive_leaves_nothing(capsys, world, tmp_path):
    _, z = archive(capsys, world)
    before = tree(world)
    code, _, err = run(capsys, "open-archive", world, z)
    assert code == 1 and "already" in err and tree(world) == before

    def bad(name, change):
        f = tmp_path / name
        with zipfile.ZipFile(z) as src, zipfile.ZipFile(f, "w") as dst:
            rows = {n: src.read(n) for n in src.namelist()}
            change(rows)
            for n, data in rows.items():
                dst.writestr(n, data)
        return f

    def manifest(rows, **k):
        rows[backups.MANIFEST] = json.dumps({**json.loads(rows[backups.MANIFEST]), **k}).encode()

    def escape(name):
        def change(rows):
            rows[name] = rows.pop("proj/refs/lamp.png")
        return change

    raw = bytearray(z.read_bytes())
    raw[raw.find(b"audio/rain.wav", 60) + len("audio/rain.wav")] ^= 0xFF  # one byte of a file's content
    files = [(tmp_path / "torn.zip", "damaged"), (tmp_path / "short.zip", "damaged"), (tmp_path / "text.zip", "damaged")]
    files[0][0].write_bytes(raw)
    files[1][0].write_bytes(z.read_bytes()[:-40])
    files[2][0].write_text("no zip", encoding="utf-8")
    files += [(bad("plain.zip", lambda r: r.pop(backups.MANIFEST)), "not a world saved from here"),
              (bad("less.zip", lambda r: r.pop("proj/refs/lamp.png")), "does not hold all"),
              (bad("newer.zip", lambda r: r.update({"proj/production.json": b'{"schema": "film_production/v99"}'})),
               "ledger in this archive cannot be read"),
              *((bad(f"out{i}.zip", escape(n)), "does not belong") for i, n in enumerate(
                  ("proj/../../evil.txt", "/evil.txt", "other/evil.txt", "proj/C:/evil.txt", "proj/refs//evil.txt")))]
    for f, says in files:
        code, _, err = run(capsys, "open-archive", tmp_path / "new", f)
        assert code == 1 and says in err, (f.name, err)
        assert not (tmp_path / "new").exists() and not list(tmp_path.glob(".opening-*")), f.name
    assert not list(tmp_path.rglob("evil.txt"))


def test_an_opened_world_starts_new_sessions_and_leaves_a_sent_request_to_the_world_that_sent_it(capsys, world, tmp_path):
    line = json.dumps({"type": "turn", "role": "claude", "text": "The hall.", "session": "11111111-2222-3333-4444-555555555555"})
    touch(world / "discussions/project.jsonl", '{"type": "thread", "key": "project"}\n' + line)  # its last line is torn off
    sent = lambda rid: json.dumps({"prediction_id": rid})
    touch(world / "jobs/j1/take_1.json", sent("req-unfetched"))
    touch(world / "jobs/j1/take_2.json", sent("req-arrived"))
    touch(world / "jobs/j1/take_2.mp4", "video")
    asked = {"at": "2026-12-20T10:00:00Z", "what": "5 s", "usd": 1}
    touch(world / "jobs/j1/take_3.json", json.dumps({"asked": {"id": "no-answer", **asked}}))
    touch(world / "jobs/j1/take_4.json", json.dumps({"asked": {"id": "not-made", **asked, "cleared": "2026-12-20T11:00:00Z"}}))
    touch(world / "jobs/j1/fal_uploads.json", '{"sha": {"url": "https://elsewhere.test/x.png", "copied": true}}')
    _, z = archive(capsys, world)
    ok(capsys, "open-archive", tmp_path / "copy", z)
    assert not (tmp_path / "copy/jobs/j1/fal_uploads.json").exists()  # an address from there is not sent from here
    text = (tmp_path / "copy/discussions/project.jsonl").read_text(encoding="utf-8").splitlines()
    assert text[1] == line and json.loads(text[2])["type"] == "opened"
    assert fp.requests_elsewhere(tmp_path / "copy") == {"req-unfetched": "proj", "no-answer": "proj"}
    assert fp.requests_elsewhere(world) == {} and "opened" not in (world / "discussions/project.jsonl").read_text()
    shutil.rmtree(world)
    ok(capsys, "open-archive", world, z)  # the lost world again, under its own name: the request is its own
    assert fp.requests_elsewhere(world) == {}
    ok(capsys, "archive", tmp_path / "copy")
    z2 = next((backups.home(tmp_path / "copy") / "archives").glob("*.zip"))
    ok(capsys, "open-archive", tmp_path / "third", z2)  # a copy of the copy still says who sent it
    assert fp.requests_elsewhere(tmp_path / "third") == {"req-unfetched": "proj", "no-answer": "proj"}


def test_an_archive_is_read_once_for_as_long_as_it_is_the_same(capsys, world, monkeypatch):
    archive(capsys, world)
    place, opened = backups.place(world.parent), []
    real = zipfile.ZipFile
    monkeypatch.setattr(backups.zipfile, "ZipFile", lambda p, *a, **k: opened.append(p) or real(p, *a, **k))
    for _ in range(3):
        assert backups.archives(place) == backups.archives(place, "proj") != []
    assert len(opened) == 1 and backups.archives(place, "other") == []


def test_archives_are_listed_with_the_broken_ones_said(capsys, world):
    _, z = archive(capsys, world)
    place = backups.place(world.parent)
    touch(place / "from_elsewhere.zip", "no zip")
    rows = {r["file"]: r for r in backups.archives(place)}
    assert rows[z.relative_to(place).as_posix()]["title"] == ledger(world)["title"]
    assert rows["from_elsewhere.zip"]["error"] == "This archive cannot be read."


def test_a_desk_turn_saves_and_opens_no_archive(capsys, world, tmp_path, monkeypatch):
    _, z = archive(capsys, world)
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert run(capsys, "archive", world)[0] == 3
    assert run(capsys, "open-archive", tmp_path / "new", z)[0] == 3 and not (tmp_path / "new").exists()


def test_an_opened_world_uploads_nothing_by_itself(capsys, proj):
    init(capsys, proj)
    ok(capsys, "film", proj, "set", "f01", "--review-arrivals", "on")
    _, z = archive(capsys, proj)
    shutil.rmtree(proj)
    ok(capsys, "open-archive", proj, z)  # the same folder name, where the go was given
    f = ledger(proj)["films"][0]
    assert "review_arrivals" not in f and "review on arrival off for f01" in ledger(proj)["log"][-1]["event"]
