"""core/files.py: where a path that somebody wrote down leads, what is read there, and what is remembered of a file; core/sends.py: the
bytes that are uploaded are the ones that were confirmed."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from world_file import read_world  # noqa: E402
from test_targets import build, fp, touch  # noqa: E402
from film_production.core import files, sends  # noqa: E402
from film_production.core.files import OutsidePath, WorldPath  # noqa: E402

COMFY = Path(__file__).resolve().parents[1] / "pipelines/film/tools/seedance_comfy.py"


# --------------------------------------------------------------------------- paths
@pytest.fixture
def world(tmp_path):
    touch(tmp_path / "w/jobs/j/prompt.txt", "words")
    touch(tmp_path / "private.txt", "nobody else reads this")
    return tmp_path / "w"


def test_a_path_is_the_worlds_or_an_outside_one_however_it_is_written(world):
    own, other = world / "jobs/j/prompt.txt", world.parent / "private.txt"
    for said, folder in (("jobs/j/prompt.txt", None), ("./jobs/../jobs/j/prompt.txt", None), (str(own), None),
                         ("prompt.txt", world / "jobs/j"), ("../j/prompt.txt", world / "jobs/j")):
        assert files.named(world, said, folder) == WorldPath(own.resolve(), "jobs/j/prompt.txt")
    for said, folder in (("../private.txt", None), (str(other), None), ("../../../private.txt", world / "jobs/j")):
        assert files.named(world, said, folder) == OutsidePath(other.resolve(), str(other.resolve()).replace("\\", "/"))
    assert files.named(world, ".").stored == "." and not files.inside(world, "../w2")
    for said in (7, None, ["a"], b"x"):
        with pytest.raises(files.NotAPath):
            files.named(world, said)


def test_a_link_out_of_the_world_is_outside(world):
    try:
        os.symlink(world.parent, world / "refs", target_is_directory=True)
    except OSError:
        pytest.skip("this PC makes no links without rights for it")
    assert isinstance(files.named(world, "refs/private.txt"), OutsidePath)
    assert files.resolve_inside(world.resolve(), "refs/private.txt") is None and not files.stays_inside(world / "refs", world)


def test_the_words_of_an_outside_file_are_never_read(world):
    assert files.words(files.named(world, "jobs/j/prompt.txt")) == b"words"
    for read in (files.words, files.text):
        with pytest.raises(files.Outside):
            read(files.named(world, "../private.txt"))


def test_every_file_a_job_json_sends_has_its_name(world):
    got = files.job_files(world, world / "jobs/j", {"reference_images": ["a.png", "", 3, "../../../b.png"], "reference_audios": "no list"})
    assert {k: x.stored for k, x in got.items()} == {
        "prompt": "jobs/j/prompt.txt", "image 1": "jobs/j/a.png", "image 4": files.named(world, "../b.png").stored}


def test_the_local_program_refuses_a_prompt_outside_the_world_too(world, monkeypatch):
    spec = importlib.util.spec_from_file_location("seedance_comfy_read", COMFY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    touch(world / "production.json", "{}")
    touch(world / "jobs/j/job.json", json.dumps({"prompt_file": "../../../private.txt"}))
    monkeypatch.setattr(sys, "argv", ["seedance_comfy.py", str(world / "jobs/j")])
    with pytest.raises(SystemExit, match="lies outside this world. Nothing was read or sent"):
        mod.main()


# --------------------------------------------------------------------------- writing
def test_a_new_file_is_whole_and_never_over_another(tmp_path, monkeypatch):
    files.new(tmp_path / "a.txt", b"one")
    for write in (lambda: files.new(tmp_path / "a.txt", b"two"), lambda: files.copy_new(touch(tmp_path / "b", "two"), tmp_path / "a.txt"),
                  lambda: files.move_new(tmp_path / "b", tmp_path / "a.txt")):
        with pytest.raises(FileExistsError):
            write()
    assert (tmp_path / "a.txt").read_bytes() == b"one"
    assert [files.new_named(tmp_path / "d", "p", ".txt", b"x", nth=2).name for _ in range(3)] == ["p.txt", "p_2.txt", "p_3.txt"]
    monkeypatch.setattr(os, "fsync", lambda fd: (_ for _ in ()).throw(OSError(28, "no space left")))
    with pytest.raises(OSError):
        files.new(tmp_path / "c.txt", b"three")
    assert sorted(f.name for f in tmp_path.iterdir()) == ["a.txt", "b", "d"]


def test_a_runs_log_takes_a_name_that_neither_a_log_nor_its_report_has(tmp_path):
    touch(tmp_path / "x.log", "")
    touch(tmp_path / "x_1.md", "")
    log = files.RunLog(tmp_path, "x", but=".md")
    log.add("one\ntwo")
    log.add("")
    assert log.path.name == "x_2.log" and log.path.read_text(encoding="utf-8") == "one\ntwo\n\n"


# --------------------------------------------------------------------------- what is remembered of a file
@pytest.fixture
def read(monkeypatch, tmp_path):
    """The names of the files whose bytes were read for their sha1, in their order."""
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    seen, real = [], files._read_sha1
    monkeypatch.setattr(files, "_read_sha1", lambda f: (seen.append(Path(f).name), real(f))[1])
    return seen


def old(f: Path, s: float = 60) -> Path:
    os.utime(f, (time.time() - s,) * 2)
    return f


def shown(world: Path, f: Path) -> str:
    with files.for_show(world):
        return files.sha1(f)


def test_a_file_is_read_again_only_when_it_changed(world, read):
    f = old(touch(world / "a.png", "one"))
    was = shown(world, f)
    assert shown(world, f) == was and read == ["a.png"]
    old(touch(f, "two"), 30)  # the same size
    assert shown(world, f) != was and read == ["a.png"] * 2
    assert files.sha1(f) == shown(world, f) and read == ["a.png"] * 3  # outside for_show the bytes are always read


def test_a_file_that_just_changed_is_not_remembered(world, read):
    f = touch(world / "a.png", "one")
    assert shown(world, f) == shown(world, f) and len(read) == 2
    old(f, -60)  # nor one from a clock that is ahead
    assert shown(world, f) == shown(world, f) and len(read) == 4


def test_a_file_that_is_gone_is_forgotten_and_nothing_lies_in_the_world(world, read):
    before = sorted(world.rglob("*"))
    a, b = old(touch(world / "a.png", "a")), old(touch(world / "b.png", "b"))
    shown(world, a), shown(world, b)
    a.unlink()
    shown(world, old(touch(world / "c.png", "c")))
    rows = json.loads(files.shown_file(world).read_bytes().partition(b"\n")[2])
    assert sorted(Path(x).name for x in rows) == ["b.png", "c.png"]
    b.unlink(), (world / "c.png").unlink()
    assert sorted(world.rglob("*")) == before
    with pytest.raises(FileNotFoundError):
        shown(world, a)


def test_the_memory_of_a_world_not_looked_at_for_long_goes(world, read):
    f = old(touch(world / "a.png", "a"))
    shown(world, f)
    other, late = files.shown_file(world / "gone"), files.shown_file(world / "late")
    old(touch(other, "x"), 31 * 86400), old(touch(late, "x"), 29 * 86400)
    f.write_text("b"), old(f, 50)
    shown(world, f)
    assert not other.exists() and late.exists() and files.shown_file(world).exists()


@pytest.mark.parametrize("damage", [b"", b"{", b"\xff\xfe", b"0" * 40 + b"\n{}", None, "a folder"])
def test_a_damaged_missing_or_held_memory_changes_no_answer(tmp_path, read, damage):
    p = build(tmp_path)
    for f in p.rglob("*"):
        if f.is_file():
            old(f)
    touch(next((p / "refs").glob("*.png")), "changed")
    say = lambda: fp.affected(fp.Ledger(str(p)).load())
    want, f = say(), files.shown_file(p)
    whole = f.read_bytes()
    f.unlink()
    if damage == "a folder":
        f.mkdir()  # it can neither be read nor written over
    elif damage is not None:
        f.write_bytes(damage)
    assert say() == want
    f.is_dir() or f.write_bytes(whole.replace(b'": [', b'": ["', 1))  # a change of one letter
    assert say() == want


def test_a_memory_with_rows_of_another_shape_loses_those_rows_only(tmp_path, read):
    p = build(tmp_path)
    for f in p.rglob("*"):
        if f.is_file():
            old(f)
    say = lambda: fp.affected(fp.Ledger(str(p)).load())
    want, f = say(), files.shown_file(p)
    good = json.loads(f.read_bytes().partition(b"\n")[2])
    first, row = next(iter(good.items()))
    assert len(good) > 1
    rows = [{**good, first: x} for x in (5, row[:2], [*row[:2], 7], [*row[:2], "x" * 40], ["1", *row[1:]], [True, *row[1:]], None, {"a": 1})]
    for body in (*(json.dumps(r).encode() for r in rows), b"[1, 2]", b"7", b"[" * 200000):
        f.write_bytes(files.hashlib.sha1(body).hexdigest().encode() + b"\n" + body)
        del read[:]
        assert say() == want
        assert set(read) == {Path(first).name} or not body.startswith(b"{")  # the others are still remembered


def test_only_the_memorys_own_files_are_swept(world, read, tmp_path):
    f = old(touch(world / "a.png", "a"))
    shown(world, f)
    seen, late = files.shown_file(world).parent, 31 * 86400
    keep = [old(touch(seen / n, "x"), late) for n in ("notes.txt", "0123456789abcdef.txt", "0123456789ABCDEE.json", "0123.json", "a0123456789abcdef.json")]
    folder = seen / "0123456789abcded.json"
    folder.mkdir(), old(folder, late)
    goes = old(touch(seen / "0123456789abcdef.json", "x"), late)
    f.write_text("b"), old(f, 50)
    shown(world, f)
    assert all(x.exists() for x in keep) and folder.is_dir() and not goes.exists()


@pytest.mark.skipif(os.name != "nt", reason="a junction is a thing of Windows")
def test_nothing_is_swept_through_a_junction(world, read, tmp_path):
    seen, theirs = files.shown_file(world).parent, tmp_path / "theirs"
    f = old(touch(theirs / "0123456789abcdef.json", "x"), 31 * 86400)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(seen), str(theirs)], capture_output=True, check=True)
    shown(world, old(touch(world / "a.png", "a")))
    assert f.exists() and not files.stays_inside(seen, tmp_path) and files.stays_inside(theirs, tmp_path)


def test_a_new_file_on_a_disk_without_hard_links(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "link", lambda *a: (_ for _ in ()).throw(OSError(1, "no links here")))
    f = tmp_path / "a.txt"
    files.new(f, b"one")
    with pytest.raises(FileExistsError):
        files.new(f, b"two")
    assert f.read_bytes() == b"one" and files.new_named(tmp_path, "a", ".txt", b"three").read_bytes() == b"three"
    sync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: sync(fd) if not (tmp_path / "b.txt").exists() else (_ for _ in ()).throw(OSError(28, "full")))
    with pytest.raises(OSError, match="full"):
        files.new(tmp_path / "b.txt", b"half")
    assert sorted(x.name for x in tmp_path.iterdir()) == ["a.txt", "a_1.txt"]


def test_affected_reads_no_file_twice_that_did_not_change(tmp_path, read):
    p = build(tmp_path)
    for f in p.rglob("*"):
        if f.is_file():
            old(f)
    first = fp.affected(fp.Ledger(str(p)).load())
    assert read
    del read[:]
    assert fp.affected(fp.Ledger(str(p)).load()) == first and read == []


def test_what_is_registered_or_sent_is_always_read(tmp_path, read):
    p = build(tmp_path)
    f = touch(p / "refs/new.png", "one")
    at = old(f).stat().st_mtime_ns
    was = shown(p, f)
    touch(f, "two")
    os.utime(f, ns=(at, at))  # what a look alone cannot see
    assert shown(p, f) == was
    assert fp.main(["ref", str(p), "add", str(f), "--about", "new"]) in (0, None)
    entry = read_world(p)["library"][-1]
    assert entry["sha1"] == files._read_sha1(f) == fp._sha_now(f)[0] != was


# --------------------------------------------------------------------------- what is uploaded
def test_other_bytes_than_the_checked_ones_are_not_sent(tmp_path):
    f = touch(tmp_path / "a.png", "one")
    p = sends.piece(f, files.sha1(f))
    touch(f, "two")
    assert (p.data, p.name, p.mime) == (b"one", "a.png", "image/png")
    with pytest.raises(SystemExit, match="not the file that was checked any more"):
        sends.piece(f, files._read_sha1(touch(tmp_path / "b.png", "one")))


def test_two_that_move_to_one_name_at_once_never_both_land(tmp_path):
    import threading
    to, landed, refused = tmp_path / "out.bin", [], []

    def move(k):
        src = tmp_path / f"src{k}"
        src.write_bytes(bytes([k]) * 1000)
        try:
            files.move_new(src, to)
            landed.append(k)
        except FileExistsError:
            refused.append(k)
    threads = [threading.Thread(target=move, args=(k,)) for k in range(16)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(landed) == 1 and len(refused) == 15
    assert to.read_bytes() == bytes([landed[0]]) * 1000


def test_a_folder_moves_to_a_new_name_and_never_over_one(tmp_path):
    (tmp_path / "a").mkdir()
    touch(tmp_path / "a/x.txt", "x")
    files.move_new(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "b/x.txt").read_text() == "x" and not (tmp_path / "a").exists()
    (tmp_path / "c").mkdir()
    touch(tmp_path / "c/y.txt", "y")
    with pytest.raises(FileExistsError):
        files.move_new(tmp_path / "c", tmp_path / "b")
    assert (tmp_path / "c/y.txt").is_file()


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps a file to its user by the folder it is in")
def test_a_key_file_is_its_owners_alone_to_read(tmp_path):
    from film_production.core import settings
    settings.save_key(tmp_path / "tools/key.txt", "k" * 40)
    assert (tmp_path / "tools/key.txt").stat().st_mode & 0o777 == 0o600


def test_settings_written_by_many_at_once_all_stay(tmp_path, monkeypatch):
    import threading
    from film_production.core import settings
    monkeypatch.setenv("BARSHEET_LOCAL", str(tmp_path / "local.json"))
    threads = [threading.Thread(target=settings.change, args=(lambda s, k=k: s.update({f"k{k}": k}),)) for k in range(24)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert settings.local() == {f"k{k}": k for k in range(24)}


def test_the_ledger_lock_of_another_thread_is_not_held_here(tmp_path):
    import threading
    from film_production.core import base
    lock, seen = base.FileLock(tmp_path / "x.lock"), []
    with lock:
        t = threading.Thread(target=lambda: seen.append((base.is_held(lock.path), base.is_held(lock.path, mine=True))))
        t.start()
        t.join()
        assert base.is_held(lock.path, mine=True)
    assert seen == [(True, False)] and not base.is_held(lock.path)


# --------------------------------------------------------------------------- one read for a page
def test_one_read_looks_at_a_file_once_and_a_press_looks_again(world, read):
    f = touch(world / "a.png", "one")  # just written: nothing of it is kept for the next read
    with files.for_show(world):
        was = files.sha1(f)
        assert files.sha1(f) == was and read == ["a.png"]
    touch(f, "two")
    assert files.sha1(f) != was and shown(world, f) == files.sha1(f)


def test_where_a_path_leads_is_followed_once_for_what_is_shown_and_each_time_elsewhere(world, monkeypatch):
    f, asked, real = touch(world / "a.png", "one"), [], Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: (asked.append(self), real(self, strict))[1])
    with files.for_show(world):
        first = [files.real(f) for _ in range(3)]
    with files.for_show(world):
        assert files.real(f) == first[0] and asked == [f]
    files.real(f), files.real(f)
    assert len(asked) == 3
