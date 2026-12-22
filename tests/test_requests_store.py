"""The states of a paid request (core/requests_store.py): every step that may be taken, every one that may not, and what is
said when a record cannot be read. No network, no runner."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "film_production"))
import fp  # noqa: E402
from film_production.core import base, files, requests_store as store  # noqa: E402

STATES = [store.NOTHING, store.ASKED, store.UNCLEAR, store.ANSWERED, store.FETCHED, store.FAILED, store.REGISTERED,
          store.NOT_MADE, store.HELD, store.WHOSE, store.DAMAGED, store.OTHER]


def touch(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    real = base.retry
    monkeypatch.setattr(base, "retry", lambda fn, wait_s: real(fn, min(wait_s, 0.2)))


@pytest.fixture
def world(tmp_path) -> Path:
    p = tmp_path / "w"
    for args in (["init", p, "--title", "World"], ["scene", p, "add", "s01", "--name", "One"], ["job", p, "s01", "add", "j", "--duration", "5"]):
        assert (fp.main([str(x) for x in args]) or 0) == 0
    (p / "jobs/j").mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture
def jd(world) -> Path:
    return world / "jobs/j"


@pytest.fixture
def lock(jd):
    """The send lock, as a run holds it; let go of at the end whatever happened."""
    lock = store.send_lock(jd)
    yield lock
    lock.release()


def takes(world: Path) -> list[dict]:
    return json.loads((world / "production.json").read_text(encoding="utf-8"))["scenes"][0]["jobs"][0]["takes"]


def put(jd: Path, lock, state: str) -> store.PaidRequest:
    """Take 1 in `state`, by the steps that lead there."""
    f = jd / "take_1.json"
    if state == store.HELD:  # a folder of that name cannot be opened as a file, on any system
        f.mkdir()
    elif state == store.DAMAGED:
        touch(f, "{")
    elif state == store.OTHER:
        store.note(jd, {"route": "replicate"})
    elif state != store.NOTHING:
        assert lock.acquire(0)
        r = store.ask(jd, "fal-seedance", "5 s at 720p", 2.5, None)
        if state == store.ASKED:
            return store.one(jd, 1)
        if state not in (store.UNCLEAR, store.NOT_MADE):
            r = store.answer(r, "req-1", {"status_url": "x"})
        lock.release()
        if state == store.NOT_MADE:
            assert store.clear(jd, 1).state == state
        elif state == store.FAILED:
            store.fail(r, "ERROR", "no", None)
        elif state in (store.FETCHED, store.REGISTERED):
            store.fetch(store.done(r, "https://x", None), touch(jd / "take_1.mp4.part", b"video"))
        elif state == store.WHOSE:
            touch(jd.parents[1] / "takes/runs" / store.ELSEWHERE, "{")
        if state == store.REGISTERED:
            assert "registered" in fp.record_take(jd, r.video, usd=2.5, request_id="req-1", route="fal-seedance")
    r = next((r for r in store.of_job(jd) if r.take == 1), store.one(jd, 1))
    assert r.state == state
    return r


def registered(jd: Path, _r) -> bool:
    before = len(takes(jd.parents[1]))
    said = fp.record_take(jd, touch(jd / "take_1.mp4", b"video"), usd=None, request_id=None, route="fal-seedance")
    assert ("registered (pending)" in said) == (len(takes(jd.parents[1])) == before + 1)
    return "registered (pending)" in said


DOORS = {  # step -> what takes it
    "answer": lambda jd, r: store.answer(r, "req-9", {}),
    "refuse": lambda jd, r: store.refuse(r) or True,
    "lose": lambda jd, r: store.lose(r, "seen-1"),
    "keep": lambda jd, r: store.keep(r, {"result": 1}),
    "done": lambda jd, r: store.done(r, "https://y", None),
    "fail": lambda jd, r: store.fail(r, "ERROR", "no", None),
    "fetch": lambda jd, r: store.fetch(r, touch(jd / "part", b"again")),
    "note": lambda jd, r: store.note(jd, {"comfy_prompt_id": "c"}, 1),
    "clear": lambda jd, r: store.clear(jd, 1),
    "set aside": lambda jd, r: store.clear(jd, 1),
    "find": lambda jd, r: store.find(jd, 1, "req-9"),
    "register": registered,
}


def test_the_table_names_every_state_and_every_step_has_a_door():
    assert set(store.STEPS) == set(STATES) == {to for steps in store.STEPS.values() for to in steps.values()} | {store.HELD, store.WHOSE, store.DAMAGED}
    assert {name for steps in store.STEPS.values() for name in steps} == {*DOORS, "ask", "adopt"}
    for state in STATES:
        for name in {*DOORS, "ask", "adopt", "anything"}:
            if name in store.STEPS[state]:
                assert store.step(state, name) == store.STEPS[state][name]
            else:
                with pytest.raises(store.StepRefused):
                    store.step(state, name)


@pytest.mark.parametrize("name", DOORS)
@pytest.mark.parametrize("state", STATES)
def test_a_step_is_taken_as_the_table_says_or_changes_nothing(jd, lock, state, name):
    if (state, name) == (store.NOTHING, "register"):
        pytest.skip("a video without a record is a take like any other: no request is asked about it")
    r = put(jd, lock, state)
    was, to = {f.name: f.read_bytes() for f in jd.iterdir() if f.is_file() and f.suffix != ".lock"}, store.STEPS[state].get(name)
    if name == "clear" and state == store.DAMAGED:
        to = store.NOTHING  # to clear a damaged record is to set it aside
    if name == "set aside" and state == store.UNCLEAR:
        to = store.NOT_MADE
    try:
        done = DOORS[name](jd, r)
    except store.StepRefused:
        done = None
    if to is None:
        assert not done
        left = {f.name: f.read_bytes() for f in jd.iterdir() if f.is_file() and f.suffix != ".lock"}
        assert {k: v for k, v in left.items() if k not in ("part", "take_1.mp4")} == {k: v for k, v in was.items() if k != "take_1.mp4"}
    else:
        assert done
        if isinstance(done, store.PaidRequest) and to != store.WHOSE:  # the run that has it in hand knows whose it is
            assert done.state == to
        lock.release()  # the run ended
        assert next((r.state for r in store.of_job(jd) if r.take == 1), store.NOTHING) == to
    assert not list(jd.glob("*.tmp"))


@pytest.mark.parametrize("state", STATES)
def test_a_new_request_goes_out_only_when_none_is_open(jd, lock, state):
    put(jd, lock, state)
    lock.acquire(0)
    if state in store.OPEN:
        with pytest.raises(store.StepRefused, match="Take 1|take 1"):
            store.ask(jd, "fal-seedance", "x", 1, None)
        assert store.next_take(jd) == 2
    else:
        r = store.ask(jd, "fal-seedance", "x", 1, None)
        assert (r.take, r.state) == (1 if state == store.NOTHING else 2, store.ASKED)


def test_nothing_is_asked_for_without_the_send_lock(jd, lock):
    with pytest.raises(store.StepRefused):
        store.ask(jd, "fal-seedance", "x", 1, None)
    assert list(jd.glob("take_*")) == []


def test_an_id_from_the_providers_page_gets_a_record_of_its_own(jd, lock):
    put(jd, lock, store.ANSWERED)
    r = store.adopt(jd, {"route": "fal-seedance", "prediction_id": "req-5"})
    assert (r.take, r.state, store.one(jd, 2).id) == (2, store.ANSWERED, "req-5")


# --------------------------------------------------------------------------- a paid answer is never lost
@pytest.mark.parametrize("how, take", [("gone", 1), ("damaged", 1), ("another's", 2), ("held", 2), ("cleared", 1)])
def test_an_answer_is_kept_whatever_became_of_its_file(jd, lock, how, take):
    lock.acquire(0)
    r = store.ask(jd, "fal-seedance", "5 s", 2.5, {"grade": "draft"})
    f = r.file
    if how in ("gone", "held"):
        f.unlink()
    if how == "held":
        f.mkdir()
    if how == "damaged":
        touch(f, "[")
    if how == "another's":
        touch(f, json.dumps({"prediction_id": "req-0"}))
    if how == "cleared":
        touch(f, json.dumps({**r.record, "asked": {**r.record["asked"], "cleared": "now"}}))
    r = store.answer(r, "req-1", {})
    assert (r.take, r.state) == (take, store.ANSWERED)
    kept = json.loads((jd / f"take_{take}.json").read_text(encoding="utf-8"))
    assert (kept["prediction_id"], kept["price_estimate_usd"], kept["sent"]) == ("req-1", 2.5, {"grade": "draft"})


@pytest.mark.parametrize("seen", [None, "req-1"])
def test_one_asking_in_two_files_is_one_request(world, jd, lock, seen):
    """The answer found its file held and went under the next number; later the first file opens again."""
    lock.acquire(0)
    r = store.ask(jd, "fal-seedance", "5 s", 2.5, None)
    good = r.file.read_bytes()
    r.file.unlink()
    r.file.mkdir()
    r = store.lose(r, seen) if seen else store.answer(r, "req-1", {})
    assert r.take == 2
    lock.release()
    (jd / "take_1.json").rmdir()
    touch(jd / "take_1.json", good)
    assert [x.take for x in store.of_job(jd)] == [2] and store.next_take(jd) == 3
    [row] = fp.off_ledger(fp.Ledger(str(world)).load())
    assert (row["take"], row["usd"]) == (2, 2.5)
    if seen:  # still open, once: closing the one that stands closes the asking
        assert [x.take for x in store.open_of(jd)] == [2]
        assert store.clear(jd, 2).state == store.NOT_MADE
    assert store.open_of(jd) == []


def test_a_write_reaches_the_disk_and_a_leftover_is_no_failure(tmp_path, monkeypatch):
    f, synced, real = tmp_path / "a.json", [], os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(f.exists()), real(fd)))
    monkeypatch.setattr(Path, "unlink", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
    assert files.swap_in(f, b"one") and f.read_bytes() == b"one" and synced == [False]
    assert files.swap_in(f, b"two", b"other") is False and f.read_bytes() == b"one"


def test_it_all_works_while_the_ledger_does_not_read(world, jd, lock):
    led = world / "production.json"
    good = led.read_bytes()
    led.write_bytes(b"{")
    r = put(jd, lock, store.FETCHED)
    assert fp.record_take(jd, r.video, usd=2.5, request_id="req-1", route="fal-seedance").endswith("take not registered")
    assert store.one(jd, 1).state == store.FETCHED
    led.write_bytes(good)
    assert "registered (pending) $2.50" in fp.record_take(jd, r.video, usd=2.5, request_id="req-1", route="fal-seedance")
    assert store.one(jd, 1).state == store.REGISTERED


def test_registering_says_what_is_wrong_and_never_raises(world, jd, lock):
    r = put(jd, lock, store.FETCHED)
    led = json.loads((world / "production.json").read_text(encoding="utf-8"))
    led["scenes"][0]["jobs"][0]["takes"] = [3]  # a shape no command writes
    touch(world / "production.json", json.dumps(led))
    assert "take not registered" in fp.record_take(jd, r.video, usd=1, request_id="req-1", route="x")
    assert store.one(jd, 1).state == store.FETCHED


# --------------------------------------------------------------------------- "cannot be read" is not "nothing there"
def test_a_record_that_is_held_waits_and_loses_nothing(world, jd, lock):
    r = put(jd, lock, store.FETCHED)
    good = r.file.read_bytes()
    r.file.unlink()
    r.file.mkdir()
    for rid in ("req-1", None):
        said = fp.record_take(jd, r.video, usd=2.5, request_id=rid, route="fal-seedance")
        assert "cannot be opened at this moment" in said and takes(world) == []
    with pytest.raises(base.Unreadable):
        fp.request_held(jd, "req-1")
    r.file.rmdir()
    r.file.write_bytes(good)
    assert "registered" in fp.record_take(jd, r.video, usd=2.5, request_id="req-1", route="fal-seedance")
    assert takes(world)[0]["request_id"] == "req-1"


def test_a_take_with_a_damaged_record_is_registered_and_says_what_is_not_known(world, jd, lock):
    r = put(jd, lock, store.FETCHED)
    touch(r.file, "{")
    assert "registered" in fp.record_take(jd, r.video, usd=2.5, request_id="req-1", route="fal-seedance")
    [t] = takes(world)
    assert t["made_with"] is None and any("made with is not known" in n["text"] for n in t["notes"])
    assert store.one(jd, 1).state == store.REGISTERED


def test_whose_a_request_is_is_asked_only_of_one_that_is_not_settled(world, jd, lock):
    put(jd, lock, store.WHOSE)
    [r] = store.open_of(jd)
    assert "does not read" in r.said and fp.open_request(r)["unread"] == "held"
    for ask in (lambda: store.clear(jd, 1), lambda: store.which_open(jd)):
        with pytest.raises(base.UserError, match="does not read"):
            ask()
    touch(r.video)  # its video is here: whoever sent it, this one is ours to register
    assert store.open_of(jd) == []
    with pytest.raises(base.Unreadable):
        store.elsewhere(world)


def test_what_stays_the_other_worlds_when_an_archive_is_opened(world, jd, lock):
    put(jd, lock, store.ANSWERED)
    touch(jd / "take_2.json", json.dumps({"asked": {"id": "a2"}}))
    touch(jd / "take_3.json", json.dumps({"prediction_id": "req-3"}))
    touch(jd / "take_3.mp4")  # its video came along
    touch(jd / "take_4.json", "{")  # nothing says whose it is: it stays, and is shown as damaged
    store.leave_behind(world, "copy", "w")
    assert store.elsewhere(world) == {"req-1": "w", "a2": "w"}
    assert [r.take for r in store.open_of(jd)] == [4]
    store.leave_behind(world, "w", "w")
    assert store.elsewhere(world) == {} and [r.take for r in store.open_of(jd)] == [2, 4]


def test_one_take_stands_in_the_ledger_once_whatever_it_is_registered_by(world, jd, lock):
    put(jd, lock, store.UNCLEAR)
    video = touch(jd / "take_1.mp4", b"video")
    assert fp.main(["take", str(world), "j", "add", str(video)]) in (0, None)
    assert store.one(jd, 1).state == store.REGISTERED and store.open_of(jd) == []
    assert fp.main(["take", str(world), "j", "add", str(video)]) == 1 and len(takes(world)) == 1
