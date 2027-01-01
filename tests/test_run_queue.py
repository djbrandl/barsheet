"""The desk's run queue (desk/run_queue.py, desk/comfy_canvas.py) against stand-ins only: the fake paid runner, the H3 renderer
and ComfyUI stand-ins. No key, no provider, no GPU, no port 8000."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from world_file import read_world  # noqa: E402
import test_film_desk_runs as tfr
from test_film_desk import desk  # noqa: F401  (a fixture)
from test_pictures_page import page  # noqa: F401  (a fixture)
from test_film_desk_runs import FAKE, H3_STUB, SLOW, Comfy, h3_project, touch, until

import fp
import run_queue
import runs
import runs_base  # noqa: E402
import runs_facts  # noqa: E402
import server
import desk_base  # noqa: E402
import takes


ONE = {"width": 1, "widest": run_queue.WIDEST}  # nothing was set: one at a time


@pytest.fixture
def q(tmp_path, monkeypatch):
    """Worlds alpha and beta with the paid job j_a, h3 with the local job j1; an App wired to the stand-ins."""
    projects = tmp_path / "projects"
    projects.mkdir()
    alpha, beta, h3 = tfr.build(projects, "alpha"), tfr.build(projects, "beta"), h3_project(projects, "h3")
    marker, comfy = tmp_path / "marker.txt", Comfy()
    monkeypatch.setenv("FAKE_RUNNER_MARKER", str(marker))
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "0.3")
    monkeypatch.setenv("STUB_MARKER", str(tmp_path / "stub.txt"))
    for k in ("FAKE_RUNNER_MODE", "FILM_DESK_PANEL", "STUB_FAIL", "STUB_SLEEP", "COMFY_URL"):
        monkeypatch.delenv(k, raising=False)
    app = server.App(projects, 0, claude_cmd=[], runner_cmd=[sys.executable, str(FAKE)], run_options={
        "h3_render": str(touch(tmp_path / "stub_h3_render.py", SLOW + H3_STUB)), "comfy": comfy.url})
    d = SimpleNamespace(app=app, projects=projects, alpha=alpha, beta=beta, h3=h3, comfy=comfy, path=app.queue.path,
                        add=lambda w, j: app.queue_add(asked(app, w, j)), view=lambda: run_queue.view(app),
                        started=lambda: "--go" in marker.read_text(encoding="utf-8") if marker.exists() else False)
    yield d
    until(lambda: not app.paid.busy())
    app.shutdown()
    comfy.close()


def asked(app, world: str, job: str) -> dict:
    """What the page sends: a paid take with everything its dialog showed (static/js/takebar.js askPaid)."""
    body = {"project": world, "job": job}
    try:
        f = app.check_facts(world, job)
    except runs.RunError:  # a render here, or a take that cannot run
        return body
    if "mark" not in f:
        return body
    found = next((r["found"] for r in run_queue.view(app)["rows"] if (r["world"], r["job"]) == (world, job)), [])
    b = f["budget"]
    over = max(0, round(b["after"] + f["queue_ahead"] - b["usd"], 2)) if b and b["usd"] is not None else 0
    return {**body, "confirm_usd": f["usd"], "mark": f["mark"], "notices": [*f["notices"], *f["lock_notices"], *found], "over": over}


def refused(code: int, fn, *args) -> runs.RunError:
    with pytest.raises(runs.RunError) as e:
        fn(*args)
    assert e.value.code == code, e.value.message
    return e.value


def test_a_stopped_render_makes_no_row_and_keeps_the_one_it_has(q, monkeypatch):
    monkeypatch.setenv("STUB_SLEEP", "30")
    q.comfy.stops = []
    for listed in (False, True):
        if listed:
            q.add("h3", "j1")
        quote = q.app.paid.local_prepare("h3", "j1")["quote"]
        q.app.local_start("h3", {"quote": quote, "confirm": "j1"})
        assert q.view()["going"][0]["what"] == "j1"
        q.app.local_stop("h3", {"job": "j1"})
        until(lambda: not q.app.paid.busy())
        rows = q.view()["rows"]
        assert [r["said"] for r in rows] == ([runs_base.LOCAL_END["stopped"]] if listed else [])


def order(v: dict) -> list[tuple]:
    return [(r["world"], r["job"]) for r in v["rows"]]


def pay(app, world="alpha", ident=None):
    ident = ident or app.paid.prepare(world, "j_a")["quote"]["id"]
    return app.run_start(world, {"quote": ident, "confirm_usd": 1.32, "label": "test"})["run"]


def test_jobs_of_every_world_wait_in_the_directors_order_with_their_cost_and_time_and_nothing_starts(q):
    q.add("alpha", "j_a")
    q.add("h3", "j1")
    v = q.add("beta", "j_a")
    assert order(v) == [("alpha", "j_a"), ("h3", "j1"), ("beta", "j_a")] and v["going"] == []
    paid, local, _ = v["rows"]
    assert (paid["kind"], paid["usd"], paid["usd_source"], paid["state"], paid["cannot"], paid["blocked"]) == \
        ("paid", 1.32, "job", "waits", None, None)
    assert (local["kind"], local["usd"]) == ("local", None)
    assert paid["time"] == local["time"] == "no run yet"
    assert v["total"] == {"usd": 2.64, "priced": 2, "unpriced": 0} and q.app.projects()["queued"] == 3
    ids = [r["id"] for r in v["rows"]]
    v = q.app.queue_move({"id": ids[2], "before": ids[0]})
    assert order(v) == [("beta", "j_a"), ("alpha", "j_a"), ("h3", "j1")]
    v = q.app.queue_move({"id": ids[2], "after": ids[0]})
    assert order(v) == [("alpha", "j_a"), ("beta", "j_a"), ("h3", "j1")]
    v = q.app.queue_remove({"id": ids[0]})
    assert order(v) == [("beta", "j_a"), ("h3", "j1")]
    assert refused(409, q.app.queue.move, ids[2], ids[0], True).message == run_queue.GONE  # another window removed it
    assert order(q.view()) == order(v)
    time.sleep(0.5)
    assert not q.started() and q.app.paid.going() == []


def test_what_cannot_be_queued_is_refused_with_the_reason(q):
    q.add("alpha", "j_a")
    assert refused(409, q.add, "alpha", "j_a").message == "take j_a is in the run queue already"
    assert "there is no take nope" in refused(409, q.add, "alpha", "nope").message
    (q.beta / "jobs/j_a/job.json").unlink()
    with pytest.raises(server.HttpError) as e:
        q.add("beta", "j_a")
    assert e.value.code == 409 and "are not written yet: open it on Shoot" in e.value.message
    assert refused(409, lambda: q.app.queue_remove({"id": "0" * 16})).message == run_queue.GONE
    for past in ({}, {"before": None}, {"after": 7}, {"before": "../x"}):
        with pytest.raises(server.HttpError):
            q.app.queue_move({"id": "0" * 16, **past})


def test_a_move_changes_one_row_whatever_the_page_has_not_seen(q):
    """Two windows, or a row whose run is going and which the page shows elsewhere: every other row keeps its place."""
    for w, j in (("alpha", "j_a"), ("beta", "j_a"), ("h3", "j1")):
        q.add(w, j)
    a, b, h = (r["id"] for r in q.view()["rows"])
    q.app.queue.started({"id": "r1", "phase": "paid", "project": "alpha", "job": "j_a"})  # the first is going
    q.app.queue_move({"id": h, "before": b})
    assert [x["id"] for x in q.app.queue.read()[0]] == [a, h, b]
    q.app.queue_move({"id": h, "after": b})
    assert [x["id"] for x in q.app.queue.read()[0]] == [a, b, h]


def test_a_job_is_not_queued_while_its_own_run_is_going(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "2")
    pay(q.app)
    assert "is going now" in refused(409, q.add, "alpha", "j_a").message
    assert q.add("beta", "j_a")["rows"][0]["state"] == "waits"
    until(lambda: not q.app.paid.busy())
    assert order(q.add("alpha", "j_a")) == [("beta", "j_a"), ("alpha", "j_a")]


def test_a_fetch_that_starts_while_the_job_is_being_queued_is_seen(q, monkeypatch):
    going, estimate, real = [], q.app.paid.estimate, q.app.paid.going

    def slow(*args):
        going.append({"world": "alpha", "what": "j_a", "kind": "fetch", "run": "r1"})  # it starts meanwhile
        return estimate(*args)
    monkeypatch.setattr(q.app.paid, "estimate", slow)
    monkeypatch.setattr(q.app.paid, "going", lambda: [*real(), *going])
    assert "is going now" in refused(409, q.add, "alpha", "j_a").message


def test_one_odd_ledger_value_stays_with_its_row(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    led = read_world(q.alpha)
    led["films"][0]["budget_usd"] = "ten"
    (q.alpha / "production.json").write_text(json.dumps(led), encoding="utf-8")
    a, b = q.view()["rows"]
    assert a["cannot"] == "the desk could not read this take, or its film's money"
    assert (b["cannot"], b["usd"]) == (None, 1.32)


def test_a_take_that_is_going_or_sent_counts_once_in_the_budget_of_the_next(q, monkeypatch):
    assert fp.main(["film", str(q.alpha), "set", "f01", "--budget", "20"]) in (0, None)
    tfr.add_no_guide_job(q.alpha, "j_d", "draft")
    before = fp.film_facts(fp.Ledger(str(q.alpha)).load(), "f01")["spend"]["total"]
    q.add("alpha", "j_a")
    price = q.add("alpha", "j_d")["rows"][1]["usd"]
    due = round(before + 1.32 + price, 2)
    budget = lambda: next(r for r in q.view()["rows"] if r["job"] == "j_d")["budget"]["after"]  # noqa: E731
    assert budget() == due
    seen, was = [], fp.off_ledger
    L = fp.Ledger(str(q.alpha)).load()
    run = {"what": "j_a", "take": 3, "file_n": 3}
    assert run_queue.in_flight(L, run) == ("f01", False)  # pressed, its request not sent yet
    monkeypatch.setattr(fp, "off_ledger", lambda L: [{"job": "j_a", "take": 3, "film": "f01", "usd": 1.32}])
    assert run_queue.in_flight(L, run) == ("f01", True)
    monkeypatch.setattr(fp, "off_ledger", was)
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "2")
    pay(q.app)
    while q.app.paid.busy():
        seen.append(budget())
        time.sleep(0.1)
    assert seen and set(seen) == {due}, seen  # going: before its request is on record, and after
    row = next(r for r in q.view()["rows"] if r["job"] == "j_a")
    assert row["said"] == run_queue.TO_FETCH and row["budget"] is None
    spent = fp.film_facts(fp.Ledger(str(q.alpha)).load(), "f01")["spend"]["total"]
    assert budget() == round(spent + price, 2)  # sent and not fetched: in what is spent, not counted again


def test_the_budget_line_counts_the_takes_queued_before_it(q):
    assert fp.main(["film", str(q.alpha), "set", "f01", "--budget", "2"]) in (0, None)
    before = fp.film_facts(fp.Ledger(str(q.alpha)).load(), "f01")["spend"]["total"]
    row = q.add("alpha", "j_a")["rows"][0]
    assert row["budget"]["after"] == round(before + 1.32, 2)
    tfr.add_no_guide_job(q.alpha, "j_d", "draft")
    row = q.add("alpha", "j_d")["rows"][1]
    assert row["usd"] and row["budget"]["after"] == round(before + 1.32 + row["usd"], 2)


def test_a_row_leaves_when_its_take_arrives_wherever_the_run_was_pressed(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    run = pay(q.app)
    v = q.view()
    if v["rows"][0]["world"] == "alpha":  # it may have ended already
        assert v["rows"][0]["state"] == "going" and v["going"][0]["run"] == run["id"]
        assert "is going: one at a time" in v["rows"][1]["blocked"]
        assert "is going" in refused(409, lambda: q.app.queue_remove({"id": v["rows"][0]["id"]})).message
    until(lambda: not q.app.paid.busy())
    v = q.view()
    assert order(v) == [("beta", "j_a")] and v["rows"][0]["blocked"] is None
    assert v["rows"][0]["time"].startswith("the last run like this took")


def test_a_row_whose_run_gave_no_take_stays_with_the_reason_and_can_wait_again(q, monkeypatch):
    q.add("h3", "j1")
    monkeypatch.setenv("STUB_FAIL", "1")
    quote = q.app.paid.local_prepare("h3", "j1")
    q.app.paid.local_start("h3", quote["quote"], "j1")
    until(lambda: not q.app.paid.busy())
    (row,) = q.view()["rows"]
    assert (row["state"], row["said"]) == ("failed", runs_base.LOCAL_END["failed"]) and q.app.projects()["queued"] == 1
    (row,) = q.add("h3", "j1")["rows"]
    assert (row["state"], row["said"]) == ("waits", None)


def test_a_failed_run_keeps_its_row_when_the_queue_is_full(q, monkeypatch):
    monkeypatch.setattr(run_queue, "MAX", 1)
    q.add("alpha", "j_a")
    monkeypatch.setenv("STUB_FAIL", "1")
    q.app.paid.local_start("h3", q.app.paid.local_prepare("h3", "j1")["quote"], "j1")
    until(lambda: not q.app.paid.busy())
    assert [x["job"] for x in q.app.queue.failed("h3")] == ["j1"]
    assert "holds 1 takes at most" in refused(409, q.add, "beta", "j_a").message


def test_a_paid_take_that_was_sent_and_not_fetched_says_so_and_leaves_when_it_is_fetched(q, monkeypatch):
    q.add("alpha", "j_a")
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    pay(q.app)
    until(lambda: not q.app.paid.busy())
    (row,) = q.view()["rows"]
    assert (row["state"], row["said"], row["cannot"]) == ("failed", run_queue.TO_FETCH, runs_facts.UNFETCHED)
    assert row["budget"] is None
    monkeypatch.delenv("FAKE_RUNNER_MODE")
    (u,) = q.app.paid.status("alpha")["unfinished"]
    q.app.paid.resume("alpha", "j_a", u["request_id"])
    until(lambda: not q.app.paid.busy())
    assert q.view()["rows"] == []


def test_a_job_is_not_queued_while_its_take_is_being_fetched(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    pay(q.app)
    until(lambda: not q.app.paid.busy())
    monkeypatch.delenv("FAKE_RUNNER_MODE")
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "2")
    (u,) = q.app.paid.status("alpha")["unfinished"]
    q.app.paid.resume("alpha", "j_a", u["request_id"])
    assert [g["kind"] for g in q.app.paid.going()] == ["fetch"]
    assert "is going now" in refused(409, q.add, "alpha", "j_a").message
    assert [x["state"] for x in q.view()["rows"]] == ["failed"]                         # the failed run, no job in line
    assert order(q.add("beta", "j_a")) == [("alpha", "j_a"), ("beta", "j_a")]
    until(lambda: not q.app.paid.busy())
    assert order(q.add("alpha", "j_a")) == [("beta", "j_a"), ("alpha", "j_a")]


def test_a_queued_paid_take_whose_price_ran_out_is_not_sent(q):
    q.add("alpha", "j_a")
    ident = q.app.paid.prepare("alpha", "j_a")["quote"]["id"]
    q.app.paid._quotes["alpha"]["expires"] = 0
    assert "expired" in refused(410, pay, q.app, "alpha", ident).message
    assert not q.started() and q.view()["rows"][0]["state"] == "waits"
    pay(q.app)  # checked again, it goes


def test_a_conversation_and_an_archive_are_shown_and_hold_the_checks(q):
    q.add("alpha", "j_a")
    q.app.runs["beta"] = SimpleNamespace(proc=None)
    q.app.archiving.add("alpha")
    v = q.view()
    assert {(g["kind"], g["world"]) for g in v["going"]} == {("turn", "beta"), ("archive", "alpha")}
    assert v["rows"][0]["blocked"] == fp.ARCHIVING  # a conversation in another world holds nothing up
    q.app.runs["alpha"] = SimpleNamespace(proc=None)
    assert "A conversation is running in this world" in q.view()["rows"][0]["blocked"]
    q.app.runs.clear()
    assert q.view()["rows"][0]["blocked"] == fp.ARCHIVING
    q.app.archiving.clear()
    assert q.view()["rows"][0]["blocked"] is None


def test_a_job_or_a_world_that_is_gone_is_said_on_its_row(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    led = read_world(q.alpha)
    led["scenes"][0]["jobs"] = []
    (q.alpha / "production.json").write_text(json.dumps(led), encoding="utf-8")
    (q.beta / "production.json").unlink()
    a, b = q.view()["rows"]
    assert "there is no take j_a" in a["cannot"] and "cannot be read, or is gone" in b["cannot"]
    assert q.app.queue_remove({"id": b["id"]})["rows"][0]["id"] == a["id"]


def test_a_hand_edited_file_never_breaks_the_page_and_an_unreadable_one_is_kept_aside(q):
    q.add("alpha", "j_a")
    good = json.loads(q.path.read_text(encoding="utf-8"))["entries"][0]
    odd = [good, good, 7, {**good, "id": "1" * 16, "world": "../x"}, {**good, "id": "2" * 16, "job": "j_z", "ended": "no"}]
    q.path.write_text(json.dumps({"entries": odd}), encoding="utf-8")
    v = q.view()
    assert order(v) == [("alpha", "j_a")] and v["unread"] == 4 and not v["broken"]
    for text in ("{", "[]", '{"entries": 3}', "\xff"):
        q.path.write_bytes(text.encode("latin-1"))
        assert q.view()["broken"] and q.view()["rows"] == [] and q.app.projects()["queued"] == 0
    q.add("alpha", "j_a")
    assert not q.view()["broken"] and q.path.with_name("queue.unreadable.json").read_bytes() == b"\xff"


def test_a_run_no_desk_saw_end_is_said_and_the_next_desks_sweep_leaves_the_queue(q):
    q.add("alpha", "j_a")
    q.app.queue.started({"id": "gone", "phase": "paid", "project": "alpha", "job": "j_a"})
    (row,) = q.view()["rows"]
    assert (row["state"], row["said"]) == ("failed", run_queue.NOT_SEEN)
    q.app.sweep_turns()
    assert len(q.view()["rows"]) == 1


def job_of_the_canvas(at=1766300000000, **extra) -> dict:
    return {"prompt": [1, "p", {}, {"client_id": "a-browser", "extra_pnginfo": {"workflow": {}}, **extra}, []],
            "status": {"messages": [["execution_start", {"timestamp": at}]]}}


def test_a_render_says_what_it_would_replace_on_the_canvas_before_the_press(q):
    prepare = lambda: q.app.paid.local_prepare("h3", "j1")  # noqa: E731
    assert prepare()["problems"] == []  # ComfyUI ran nothing yet
    q.comfy.history["p1"] = {"prompt": [1, "p1", {}, {"client_id": "x"}, []]}  # a render of the desk's own
    assert prepare()["problems"] == []
    quote = prepare()
    q.comfy.history["p3"] = job_of_the_canvas()  # the director rendered on the canvas after the check
    e = refused(409, q.app.paid.local_start, "h3", quote["quote"], "j1")
    assert "from its canvas after this check" in e.message
    refused(410, q.app.paid.local_start, "h3", quote["quote"], "j1")
    (line,) = prepare()["problems"]
    assert line.startswith("A render replaces what the ComfyUI canvas holds")
    q.comfy.running = [["x"]]
    assert "working on 1 job now" in prepare()["problems"][0]
    q.comfy.running = []
    q.comfy.history["p4"] = {"prompt": "odd"}
    assert "could not be read" in prepare()["problems"][0]
    q.comfy.history.popitem()
    quote = prepare()  # told, the director presses all the same
    assert q.app.paid.local_start("h3", quote["quote"], "j1")["run"]["state"] == "running"
    assert q.comfy.other == []


def test_a_render_never_starts_over_a_job_comfyui_has_or_a_history_it_cannot_read(q):
    prepare = lambda: q.app.paid.local_prepare("h3", "j1")  # noqa: E731
    start = lambda quote: refused(409, q.app.paid.local_start, "h3", quote["quote"], "j1").message  # noqa: E731
    for busy in ("running", "pending"):
        quote = prepare()
        setattr(q.comfy, busy, [["x"]])
        assert start(quote).startswith("ComfyUI is working on 1 job now")
        setattr(q.comfy, busy, [])
        refused(410, q.app.paid.local_start, "h3", quote["quote"], "j1")
    quote = prepare()
    q.comfy.history["odd"] = {"prompt": "odd"}
    assert "could not be read just now" in start(quote)
    assert q.app.paid.going() == []
    quote = prepare()  # the check says it cannot be read; the director presses knowing it
    assert "could not be read" in quote["problems"][0]
    assert q.app.paid.local_start("h3", quote["quote"], "j1")["run"]["state"] == "running"


def test_the_top_bar_has_the_queue_link_with_its_count_and_no_menu_repeats_it():
    main = (server.STATIC / "js" / "main.js").read_text(encoding="utf-8")
    top, before = main.split("function renderTop()")[1].split("\nfunction ")[0], main.split("function renderTop()")[0]
    link = before.split("function queueLink()")[1].split("\n}")[0]
    assert "queueLink()," in top and "href: QUEUE_HREF" in link and "state.projects.queued" in link and "String(n)" in link
    assert main.count("QUEUE_HREF") == 2 and "Waiting to generate" not in main  # its import and the link: one way to the queue


# ---- the queue starts its takes while the director has it on
def go(q) -> dict:
    return q.app.queue_start({})


def rows(q) -> dict:
    return {(r["world"], r["job"]): (r["state"], r["said"]) for r in q.view()["rows"]}


def starts(q) -> list[str]:
    """The paid starts, by the runner's own marker file, and the renders."""
    f = q.projects.parent / "marker.txt"
    paid = [x for x in f.read_text(encoding="utf-8").splitlines() if "--go" in x] if f.exists() else []
    g = q.projects.parent / "stub.txt"
    return paid + (g.read_text(encoding="utf-8").splitlines() if g.exists() else [])


def still(q) -> bool:
    """Whether nothing waits and nothing goes."""
    return not q.app.paid.busy() and all(s not in ("waits", "going") for s, _ in rows(q).values())


def test_the_queue_starts_its_takes_one_after_the_other_in_order_and_they_leave(q):
    order_, tell = [], q.app.paid.on_start
    q.app.paid.on_start = lambda run: (order_.append((run["project"], run["job"])), tell(run))
    for w, j in (("beta", "j_a"), ("h3", "j1"), ("alpha", "j_a")):
        q.add(w, j)
    assert not q.view()["queue"]["on"] and not q.app.runner.step() and not starts(q)  # paused: nothing
    assert go(q)["queue"] == {"on": True, "why": None, "local": None, **ONE}
    until(lambda: rows(q) == {} and not q.app.paid.busy(), timeout=60)
    assert order_ == [("beta", "j_a"), ("h3", "j1"), ("alpha", "j_a")] and q.view()["queue"]["on"]
    for world, job in order_:
        said = q.app.activity(world, f"job:{job}", None)["changes"]
        assert any(fp.FROM_QUEUE in c["events"] for c in said), (world, said[:2])
    q.add("beta", "j_a")  # it is on: one that joins the line runs in its turn
    until(lambda: len(order_) == 4 and rows(q) == {}, timeout=30)


def test_a_take_the_director_starts_is_not_said_to_be_from_the_queue(q):
    pay(q.app)
    until(lambda: not q.app.paid.busy())
    assert not any(fp.FROM_QUEUE in c["events"] for c in q.app.activity("alpha", "job:j_a", None)["changes"])


def test_pause_lets_the_one_that_goes_finish_and_starts_nothing_more(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "1.5")
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    go(q)
    until(lambda: rows(q)["alpha", "j_a"][0] == "going" and q.app.paid.going())
    a, b = q.view()["rows"]
    assert "is going" in refused(409, lambda: q.app.queue_remove({"id": a["id"]})).message
    assert refused(409, lambda: q.app.queue_move({"id": b["id"], "before": a["id"]})).message == run_queue.KEEPS
    assert refused(409, lambda: q.app.queue_move({"id": a["id"], "after": b["id"]})).message == run_queue.KEEPS
    assert q.app.queue_pause({})["queue"] == {"on": False, "why": None, "local": None, **ONE}
    until(lambda: not q.app.paid.busy())
    time.sleep(0.7)
    assert rows(q) == {("beta", "j_a"): ("waits", None)} and len(starts(q)) == 1


def test_a_desk_that_is_opened_again_has_its_queue_paused_and_says_so(q):
    q.add("alpha", "j_a")
    q.app.queue.turn_on()
    again = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    try:
        assert run_queue.view(again)["queue"] == {"on": False, "why": run_queue.RESTARTED, "local": None, **ONE}
        again.runner.begin()
        assert again.runner.step() is False
        time.sleep(0.3)
        assert starts(q) == [] and rows(q)["alpha", "j_a"][0] == "waits"
        again.queue_start({})
        until(lambda: rows(q) == {} and not again.paid.busy())
    finally:
        again.shutdown()


def test_a_take_going_when_the_desk_closes_is_not_started_again_by_the_next(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "2")
    q.add("alpha", "j_a")
    go(q)
    until(lambda: q.app.paid.going())
    q.app.shutdown()
    again = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    try:
        assert run_queue.view(again)["rows"][0]["state"] == "going"
        again.queue_start({})
        until(lambda: not again.paid.busy())
        time.sleep(0.5)
        assert run_queue.view(again)["rows"] == [] and len(starts(q)) == 1
    finally:
        again.shutdown()


def test_a_start_the_desk_did_not_live_to_see_is_never_pressed_again_by_itself(q):
    q.add("alpha", "j_a")
    q.app.queue.turn_on()
    (row,) = q.app.queue.mine()
    assert q.app.queue.claim(row) and q.view()["rows"][0]["state"] == "going"
    assert q.app.queue.claim(row) is None  # nobody else may take it
    again = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    try:
        assert [(r["state"], r["said"]) for r in run_queue.view(again)["rows"]] == [("failed", run_queue.NOT_KNOWN)]
        again.queue.turn_on()
        assert again.runner.step() is False and starts(q) == []
        again.queue_add(asked(again, "alpha", "j_a"))  # the director looked, and queues it again
        assert again.queue.mine()[0]["run"] is None
    finally:
        again.shutdown()


def test_a_paid_take_that_is_not_as_it_was_confirmed_is_held_and_the_next_one_goes(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    (q.alpha / "jobs/j_a/prompt.txt").write_text("other words\n", encoding="utf-8")
    go(q)
    until(lambda: still(q))
    assert rows(q) == {("alpha", "j_a"): ("held", run_queue.CHANGED)} and len(starts(q)) == 1
    v = q.view()
    assert v["count"] == {"waits": 0, "going": 0, "held": 1, "failed": 0} and q.app.queue.failed("alpha") == []
    assert v["films"] == [] and v["total"]["usd"] == 0
    time.sleep(0.5)
    assert len(starts(q)) == 1  # a held one waits for the director


def test_a_price_over_what_was_confirmed_holds_the_take_and_the_next_one_goes(q, monkeypatch):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    real = q.app.paid.prepare

    def dearer(world, job, mark=None, **kw):  # the provider asks another price than the one on file
        out = real(world, job, mark, **kw)
        if world == "alpha":
            out["quote"]["usd"] = q.app.paid._quotes["alpha:queue"]["usd"] = 1.40
        return out
    monkeypatch.setattr(q.app.paid, "prepare", dearer)
    go(q)
    until(lambda: still(q))
    assert rows(q) == {("alpha", "j_a"): ("held", "The price is now $1.40; you confirmed $1.32. Queue it again.")}
    assert len(starts(q)) == 1
    asks = lambda usd: run_queue.Runner._against({"usd": 1.32, "over": 0, "shown": []}, usd, None, [])  # noqa: E731
    assert asks(1.10) is None and asks(1.32) is None and asks(1.33)


def test_a_take_over_a_budget_is_held_and_one_the_director_was_told_of_goes(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    assert takes.main(["log", str(q.alpha), "cap", "--job", "j_a", "--usd", "0.5"]) == 0  # the take's own budget
    assert fp.main(["film", str(q.beta), "set", "f01", "--budget", "1"]) in (0, None)  # its film's
    go(q)
    until(lambda: still(q))
    got = rows(q)
    assert got["alpha", "j_a"] == ("held", run_queue.NOT_SENT["cap"])
    assert got["beta", "j_a"][0] == "held" and "over the budget of" in got["beta", "j_a"][1] and starts(q) == []
    q.add("beta", "j_a")  # queued again, it says so in the dialog
    until(lambda: ("beta", "j_a") not in rows(q) and not q.app.paid.busy())
    assert len(starts(q)) == 1


def test_what_only_the_check_finds_holds_the_take_until_it_has_been_read(q, monkeypatch):
    real = q.app.paid.prepare

    def finds(*args, **kw):
        out = real(*args, **kw)
        out["quote"]["notices"] = [*out["quote"]["notices"], "The prompt names a picture that is not sent."]
        return out
    monkeypatch.setattr(q.app.paid, "prepare", finds)
    q.add("alpha", "j_a")
    go(q)
    until(lambda: rows(q)["alpha", "j_a"][0] == "held")
    assert rows(q)["alpha", "j_a"][1].startswith("The check found something") and starts(q) == []
    q.add("alpha", "j_a")
    until(lambda: rows(q) == {} and not q.app.paid.busy())
    assert len(starts(q)) == 1


def test_comfyui_away_has_the_renders_wait_and_they_go_on_by_themselves(q):
    q.add("h3", "j1")
    q.add("alpha", "j_a")
    url, q.app.paid.comfy = q.app.paid.comfy, "http://127.0.0.1:9"  # nothing listens there
    try:
        go(q)
        until(lambda: ("alpha", "j_a") not in rows(q) and not q.app.paid.busy(), timeout=40)  # a paid one behind it goes
        q.app.runner.step()
        assert rows(q) == {("h3", "j1"): ("waits", None)}
        assert q.view()["queue"] == {"on": True, "why": None, "local": {"said": "Local takes wait: ComfyUI does not answer.", "ask": None}, **ONE}
    finally:
        q.app.paid.comfy = url
    q.app.runner.nudge()
    until(lambda: rows(q) == {} and not q.app.paid.busy())


def test_what_the_canvas_holds_has_the_renders_wait_until_the_director_lets_them_replace_it(q):
    q.add("h3", "j1")
    q.add("alpha", "j_a")
    q.comfy.history["p1"] = job_of_the_canvas()
    said = go(q)["queue"]["local"]  # asked at once, and the queue is on
    assert said["said"].startswith("Local takes wait: ComfyUI's canvas holds results since ") and said["ask"]["id"] == "p1" and said["ask"]["lines"]
    until(lambda: ("alpha", "j_a") not in rows(q) and not q.app.paid.busy())
    q.app.runner.step()
    assert rows(q) == {("h3", "j1"): ("waits", None)} and q.view()["queue"]["on"]
    q.app.queue_replace({"canvas": {"id": "p0", "unread": False}})  # another one than what is there
    q.app.runner.step()
    assert rows(q) == {("h3", "j1"): ("waits", None)}
    q.comfy.running = [["x"]]
    assert q.app.queue_replace({"canvas": {"id": "p1", "unread": False}})["queue"]["local"]["said"] == "Local takes wait: ComfyUI is working on another job."
    assert q.app.runner.step() is False and rows(q)["h3", "j1"] == ("waits", None)
    q.comfy.running = []
    q.app.runner.nudge()
    until(lambda: rows(q) == {} and not q.app.paid.busy())


def test_a_canvas_job_that_ran_while_the_render_was_checked_has_it_wait(q, monkeypatch):
    q.add("h3", "j1")
    real = q.app.local_prepare

    def late(*args, **kw):
        out = real(*args, **kw)
        q.comfy.history["p9"] = job_of_the_canvas()
        return out
    monkeypatch.setattr(q.app, "local_prepare", late)
    q.app.queue.turn_on()
    q.app.runner.step()
    assert q.view()["queue"]["local"]["ask"]["id"] == "p9" and q.view()["queue"]["on"]
    assert rows(q)["h3", "j1"] == ("waits", None) and starts(q) == []


def test_a_failure_stays_with_its_reason_and_the_next_one_goes(q, monkeypatch):
    monkeypatch.setenv("STUB_FAIL", "1")
    q.add("h3", "j1")
    q.add("alpha", "j_a")
    go(q)
    until(lambda: still(q))
    assert rows(q) == {("h3", "j1"): ("failed", runs_base.LOCAL_END["failed"])}
    n = len(starts(q))
    q.app.runner.step()
    assert len(starts(q)) == n


def test_a_request_without_an_answer_is_never_sent_again(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_MODE", "noanswer")
    q.add("alpha", "j_a")
    go(q)
    until(lambda: still(q))
    assert rows(q)["alpha", "j_a"] == ("failed", run_queue.NO_ANSWER)
    assert (q.view()["queue"]["on"], q.view()["queue"]["why"]) == (False, run_queue.MAYBE_CHARGED)
    with pytest.raises((server.HttpError, runs.RunError)):
        q.add("alpha", "j_a")
    time.sleep(0.5)
    assert len(starts(q)) == 1


def test_a_stop_pauses_the_queue(q, monkeypatch):
    monkeypatch.setenv("STUB_SLEEP", "30")
    q.comfy.stops = []
    q.add("h3", "j1")
    q.add("alpha", "j_a")
    go(q)
    until(lambda: rows(q)["h3", "j1"][0] == "going" and q.app.paid.going())
    q.app.local_stop("h3", {"job": "j1"})
    until(lambda: not q.app.paid.busy(), timeout=40)
    time.sleep(0.7)
    assert rows(q) == {("h3", "j1"): ("failed", runs_base.LOCAL_END["stopped"]), ("alpha", "j_a"): ("waits", None)} and starts(q) == []
    assert (q.view()["queue"]["on"], q.view()["queue"]["why"]) == (False, run_queue.STOPPED)


def test_a_world_with_a_conversation_or_an_archive_waits_and_another_goes_first(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    q.app.runs["alpha"] = SimpleNamespace(proc=None)
    go(q)
    until(lambda: list(rows(q)) == [("alpha", "j_a")] and not q.app.paid.busy())
    q.app.runner.step()
    assert rows(q)["alpha", "j_a"] == ("waits", None)
    q.app.runs.clear()
    q.app.archiving.add("alpha")
    q.app.runner.step()
    assert rows(q)["alpha", "j_a"] == ("waits", None) and len(starts(q)) == 1
    q.app.archiving.clear()
    q.app.runner.nudge()
    until(lambda: rows(q) == {} and not q.app.paid.busy())


def test_nothing_starts_twice_when_every_look_comes_at_once(q, monkeypatch):
    """The hook, the tick and the director's own press at the same moment: one run for each take."""
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "1")
    for w in ("alpha", "beta"):
        q.add(w, "j_a")
    q.app.queue.turn_on()
    mine = q.app.paid.prepare("alpha", "j_a")["quote"]["id"]
    other = run_queue.Runner(q.app)  # its own lock: only the file and the slot stand between the two

    def press():
        try:
            pay(q.app, "alpha", mine)
        except runs.RunError:
            pass  # the queue was first
    for _ in range(3):
        threads = [threading.Thread(target=f) for f in (q.app.runner.step, other.step, q.app.runner.step, press)]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        assert len([g for g in q.app.paid.going() if g["kind"] == "paid"]) <= 1
        until(lambda: not q.app.paid.busy())
    q.app.runner.begin()
    until(lambda: still(q))
    assert rows(q) == {} and len(starts(q)) == 2


def test_a_take_the_director_starts_while_the_queue_checks_it_is_started_once(q, monkeypatch):
    q.add("alpha", "j_a")
    q.app.queue.turn_on()
    real, ident = q.app.run_start, []

    def first(*args, **kw):  # the director's press gets in after the queue took the row
        monkeypatch.setattr(q.app, "run_start", real)
        ident.append(pay(q.app)["id"])
        return real(*args, **kw)
    monkeypatch.setattr(q.app, "run_start", first)
    q.app.runner.step()
    (row,) = q.app.queue.read()[0] or [None]
    assert row is None or row["run"] == ident[0]  # the row is the director's run
    until(lambda: not q.app.paid.busy())
    q.app.runner.step()
    assert rows(q) == {} and len(starts(q)) == 1


def test_a_row_removed_or_queued_again_while_it_is_checked_is_not_started(q, monkeypatch):
    q.add("alpha", "j_a")
    q.app.queue.turn_on()
    real = q.app.run_prepare

    def meanwhile(*args, **kw):
        out = real(*args, **kw)
        q.app.queue_remove({"id": q.view()["rows"][0]["id"]})
        return out
    monkeypatch.setattr(q.app, "run_prepare", meanwhile)
    q.app.runner.step()
    assert rows(q) == {} and starts(q) == [] and q.app.paid.going() == []


def test_a_paid_take_is_queued_only_for_what_the_page_showed(q):
    body = asked(q.app, "alpha", "j_a")
    add = lambda **x: refused(x.pop("code", 409), q.app.queue_add, {**body, **x}).message  # noqa: E731
    assert "amount confirmed" in refused(400, q.app.queue_add, {"project": "alpha", "job": "j_a"}).message
    assert add(confirm_usd=1.0) == runs_facts.MOVED and "amount confirmed" in add(confirm_usd="1.32", code=400)
    assert runs_facts.MOVED == add(mark={**body["mark"], "the prompt": "0"})
    assert takes.main(["log", str(q.alpha), "cap", "--job", "j_a", "--usd", "0.5"]) == 0
    assert "does not fit in the budget" in add()
    assert q.view()["rows"] == [] and starts(q) == []


def test_only_the_desks_own_page_queues_a_take_or_starts_the_queue(q, monkeypatch):
    with pytest.raises(server.HttpError) as e:
        q.app.queue_add(asked(q.app, "alpha", "j_a"), own=False)
    assert e.value.code == 403
    q.app.runs["alpha"] = SimpleNamespace(proc=None)
    with pytest.raises(server.HttpError) as e:  # what is confirmed is not a text that is being written now
        q.add("alpha", "j_a")
    assert e.value.message == desk_base.TURN_RUNNING
    q.app.runs.clear()
    q.app.archiving.add("alpha")
    with pytest.raises(server.HttpError) as e:
        q.add("alpha", "j_a")
    assert e.value.message == fp.ARCHIVING
    q.app.archiving.clear()
    q.add("alpha", "j_a")
    q.app.archiving.add("alpha")
    with pytest.raises(server.HttpError) as e:
        go(q)
    assert e.value.message == fp.ARCHIVING
    q.app.archiving.clear()
    monkeypatch.setenv("FILM_DESK_PANEL", "claude")  # as in a turn's own processes
    with pytest.raises(server.HttpError) as e:
        go(q)
    assert e.value.code == 403
    refused(403, q.app.paid.to_queue, "alpha", "j_a", {})
    assert not q.view()["queue"]["on"]


def test_the_queues_routes_take_no_other_page(desk):  # noqa: F811
    own = {"Sec-Fetch-Site": "same-origin"}
    for path in ("add", "remove", "move", "start", "pause", "replace", "width"):
        for headers in ({"Sec-Fetch-Site": "none"}, {}):
            got = desk.post(f"/api/queue/{path}", {"project": "alpha", "job": "j_a"}, headers=headers)
            assert got[0] in (403, 409), (path, got)
            assert path == "add" or got[0] == 403, (path, got)
    assert desk.post("/api/queue/pause", {}, headers=own)[1]["queue"] == {"on": False, "why": None, "local": None, **ONE}
    assert desk.post("/api/queue/%73tart", {}, headers=own)[0] == 404
    got = desk.post("/api/queue/start", {}, headers=own)
    assert got[0] == 200 and got[1]["queue"]["on"]


def test_what_a_conversation_can_do_to_a_queued_take(q, tmp_path):
    """It can change the take, which holds it; it cannot archive it, take it out, or reach the queue."""
    import fp_mcp
    cfg = fp_mcp.Config(q.projects, "h3", tmp_path / "learnings.jsonl")
    turn = lambda *args: fp_mcp.call(cfg, "fp", {"args": list(args)})  # noqa: E731
    q.add("h3", "j1")
    before = q.path.read_bytes()
    said, err = turn("job", "h3", "s01", "archive", "j1")
    assert err and "the director's to do" in said, said
    for args in (("queue", "h3"), ("queue", "remove", "j1"), ("take", "h3", "j1", "queue")):
        assert turn(*args)[1], args
    assert q.path.read_bytes() == before and set(fp_mcp.TOOL_DOCS) == {"fp", "learnings", "beats_check", "look_up", "scene3d"}
    said, err = turn("job", "h3", "s01", "set", "j1", "--duration", "8")
    assert not err, said
    go(q)
    until(lambda: still(q))
    assert rows(q)["h3", "j1"] == ("held", run_queue.CHANGED) and starts(q) == []


# ---- a review of the running queue: each of these failed before its fix
def held_lock(q) -> fp.FileLock:
    q.path.parent.mkdir(parents=True, exist_ok=True)
    lock = fp.FileLock(q.path.with_name("queue.lock"))
    assert lock.acquire(5)
    return lock


def test_a_take_whose_start_the_queue_could_not_note_is_not_paid_twice(q):
    q.add("alpha", "j_a")
    lock = held_lock(q)
    try:
        pay(q.app)  # the director's own press; neither its start nor its end reaches the queue's file
        until(lambda: not q.app.paid.busy(), timeout=40)
        time.sleep(0.2)
    finally:
        lock.release()
    assert json.loads(q.path.read_text(encoding="utf-8"))["entries"][0]["run"] is None
    go(q)
    until(lambda: rows(q) == {} and not q.app.paid.busy())
    assert len(starts(q)) == 1


@pytest.mark.parametrize("mode, seconds", [("ok", "0.2"), ("ok", "3"), ("noanswer", "0.2"), ("fail", "0.2")])
def test_a_desk_that_dies_between_the_start_and_its_note_never_pays_twice(q, monkeypatch, mode, seconds):
    monkeypatch.setenv("FAKE_RUNNER_MODE", mode)
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", seconds)
    q.add("alpha", "j_a")
    q.app.paid.on_start = q.app.paid.on_end = None
    pay(q.app)
    q.app.shutdown()
    again = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    again.paid.on_start = again.paid.on_end = None  # by the records alone
    try:
        again.queue_start({})
        until(lambda: not again.paid.busy(), timeout=40)
        again.queue_start({})
        again.runner.step()
        until(lambda: not again.paid.busy(), timeout=40)
        got = [(r["state"], r["said"]) for r in run_queue.view(again)["rows"]]
        assert got == {"ok": [], "noanswer": [("failed", run_queue.NO_ANSWER)], "fail": [("failed", run_queue.TO_FETCH)]}[mode]
        assert len(starts(q)) == 1
    finally:
        again.shutdown()


# ---- several at once
def wide(q, n: int, *more: str) -> list[str]:
    """The queue lets n go together; alpha has the paid jobs j_a and `more`. -> the jobs of alpha."""
    for jid in more:
        tfr.add_no_guide_job(q.alpha, jid, "draft")
    assert q.app.queue_width({"width": n})["queue"]["width"] == n
    return ["j_a", *more]


def now_going(q) -> list[tuple]:
    return sorted((g["world"], g["what"]) for g in q.app.paid.going())


def takes_of(world: Path) -> dict:
    return {jb["id"]: [t["n"] for t in jb["takes"]] for sc in read_world(world)["scenes"] for jb in sc["jobs"]}


def left_over(q) -> list[str]:
    return [f.name for d in (q.alpha, q.beta, q.h3) for f in runs_base.marker_paths(d) if f.exists()]


def test_as_many_go_at_once_as_the_director_set_in_one_world_and_across_worlds_and_each_gives_its_take(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "6")
    before = takes_of(q.alpha)
    jobs = wide(q, 3, "j_d", "j_e")
    for j in jobs:
        q.add("alpha", j)
    q.add("beta", "j_a")
    go(q)
    until(lambda: len(now_going(q)) == 3)
    v = q.view()
    assert now_going(q) == [("alpha", "j_a"), ("alpha", "j_d"), ("alpha", "j_e")]  # in their order; the fourth waits
    assert [r["state"] for r in v["rows"]] == ["going"] * 3 + ["waits"] and v["rows"][3]["blocked"].startswith("3 are going")
    assert [r["blocked"] for r in v["rows"][:3]] == [None] * 3
    assert {m["run_id"] for _, m in q.app.paid._present()} == {g["run"] for g in v["going"]}
    for j in jobs:  # the page of each take follows its own run, and only its own
        st = q.app.paid.status("alpha", j)
        assert (st["run"]["job"], st["run"]["state"], st["busy"]["job"], len(st["going"])) == (j, "running", j, 3)
    until(lambda: rows(q) == {} and not q.app.paid.busy(), timeout=60)
    after = takes_of(q.alpha)
    assert {j: len(after[j]) - len(before.get(j, [])) for j in jobs} == dict.fromkeys(jobs, 1)
    assert len(starts(q)) == 4 and left_over(q) == [] and q.view()["queue"]["on"]
    logged = takes.logged(takes.merged(takes.read_log(q.alpha)))
    assert sorted(e["job"] for e in logged if e["job"] in jobs)[-3:] == sorted(jobs)


def test_a_render_goes_beside_a_paid_take_and_never_beside_another_render(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "6")
    monkeypatch.setenv("STUB_SLEEP", "5")
    wide(q, 3)
    for w, j in (("h3", "j1"), ("h3", "c1"), ("alpha", "j_a")):
        q.add(w, j)
    go(q)
    until(lambda: now_going(q) == [("alpha", "j_a"), ("h3", "j1")])
    v = {(r["world"], r["job"]): r for r in q.view()["rows"]}
    assert v["h3", "c1"]["state"] == "waits" and "one at a time on this PC" in v["h3", "c1"]["blocked"]
    assert refused(409, q.app.paid.local_prepare, "h3", "c1").message == "a run is going for j1"
    assert q.app.paid.status("h3")["local"]["busy"] == {"project": "h3", "job": "j1", "kind": "local"}
    q.app.queue_remove({"id": v["h3", "c1"]["id"]})
    until(lambda: still(q), timeout=60)
    assert rows(q) == {} and left_over(q) == []


def test_there_is_room_for_the_directors_own_press_but_never_for_a_second_run_of_one_take(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "5")
    wide(q, 2, "j_d")
    pay(q.app)
    assert refused(409, q.app.paid.prepare, "alpha", "j_a").message == "a run is going for j_a"
    assert "is going now" in refused(409, q.add, "alpha", "j_a").message
    st = q.app.paid.status("alpha", "j_d")
    assert st["busy"] is None and st["going"] == [{"project": "alpha", "job": "j_a", "kind": "paid"}]  # room for one more
    pay(q.app, "beta")
    assert refused(409, q.app.paid.prepare, "alpha", "j_d").message == "a run is going for j_a"
    assert q.app.paid.status("alpha", "j_d")["busy"] == {"project": "alpha", "job": "j_a"}
    until(lambda: not q.app.paid.busy())
    assert len(starts(q)) == 2 and left_over(q) == []


def test_two_desks_that_press_together_start_one_take_once_and_keep_to_the_number(q, monkeypatch):
    """Only the markers stand between two desks: each has its own locks."""
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "3")
    wide(q, 2, "j_d")
    other = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    try:
        assert other.paid.places() == 2
        quotes = [(a, a.paid.prepare("alpha", "j_a")["quote"]["id"]) for a in (q.app, other)]

        def press(a, ident):
            try:
                pay(a, "alpha", ident)
            except runs.RunError:
                pass
        threads = [threading.Thread(target=press, args=x) for x in quotes]
        [t.start() for t in threads]
        [t.join(60) for t in threads]
        assert len(now_going(q)) <= 1
        until(lambda: not q.app.paid.busy())
        assert len(starts(q)) <= 1 and left_over(q) == []
    finally:
        other.shutdown()


def test_every_take_that_was_going_when_the_desk_closed_is_finished_by_the_next(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "4")
    before = takes_of(q.alpha)
    jobs = wide(q, 2, "j_d")
    for j in jobs:
        q.add("alpha", j)
    go(q)
    until(lambda: len(now_going(q)) == 2)
    q.app.shutdown()
    again = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    try:
        assert [r["state"] for r in run_queue.view(again)["rows"]] == ["going", "going"]
        until(lambda: not again.paid.busy())
        assert run_queue.view(again)["rows"] == [] and len(starts(q)) == 2
        after = takes_of(q.alpha)
        assert {j: len(after[j]) - len(before.get(j, [])) for j in jobs} == dict.fromkeys(jobs, 1) and left_over(q) == []
    finally:
        again.shutdown()


def test_the_money_of_a_take_that_goes_beside_it_counts_before_its_request_is_on_record(q, monkeypatch):
    spent = fp.film_facts(fp.Ledger(str(q.alpha)).load(), "f01")["spend"]["total"]
    assert fp.main(["film", str(q.alpha), "set", "f01", "--budget", str(round(spent + 1.5, 2))]) in (0, None)
    wide(q, 2, "j_d")
    q.add("alpha", "j_d")  # alone it fits
    (row,) = [x for x in q.app.queue.read()[0] if x["job"] == "j_d"]
    assert row["over"] == 0
    monkeypatch.setenv("FAKE_RUNNER_PRE_SECONDS", "25")  # j_a uploads: nothing of it is on record yet
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "0.3")
    pay(q.app)
    go(q)
    until(lambda: rows(q).get(("alpha", "j_d"), ("", ""))[0] == "held", timeout=24)
    assert "over the budget" in rows(q)["alpha", "j_d"][1]
    until(lambda: not q.app.paid.busy(), timeout=40)
    assert len(starts(q)) == 1  # j_a alone


def test_the_number_is_kept_and_fewer_lets_those_that_go_finish(q, monkeypatch):
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "4")
    for bad in (0, run_queue.WIDEST + 1, "3", 2.0, True, None):
        with pytest.raises(server.HttpError) as e:
            q.app.queue_width({"width": bad})
        assert e.value.code == 400
    assert q.view()["queue"]["width"] == 1
    jobs = wide(q, 2, "j_d")  # before the queue was ever started
    for w, j in (*(("alpha", j) for j in jobs), ("beta", "j_a")):
        q.add(w, j)
    go(q)
    until(lambda: len(now_going(q)) == 2)
    assert q.app.queue_width({"width": 1})["queue"]["width"] == 1 and len(now_going(q)) == 2
    most = []
    while rows(q):
        if ("beta", "j_a") in now_going(q):
            most.append(len(now_going(q)))
        time.sleep(0.1)
    assert most and max(most) == 1  # the third waited for both
    again = server.App(q.projects, 0, claude_cmd=[], runner_cmd=q.app.paid.runner_cmd)
    try:
        q.app.queue_width({"width": 4})
        assert run_queue.view(again)["queue"]["width"] == again.paid.places() == 4
        monkeypatch.setenv("FILM_DESK_PANEL", "1")  # a conversation cannot set it
        with pytest.raises(server.HttpError) as e:
            again.queue_width({"width": 2})
        assert e.value.code == 403 and q.view()["queue"]["width"] == 4
    finally:
        monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
        again.shutdown()


def test_the_budget_go_is_for_the_amount_that_was_shown(q):
    assert fp.main(["film", str(q.alpha), "set", "f01", "--budget", "1"]) in (0, None)
    body = asked(q.app, "alpha", "j_a")
    spent = fp.film_facts(fp.Ledger(str(q.alpha)).load(), "f01")["spend"]["total"]
    assert body["over"] == round(spent + 1.32 - 1, 2) > 0
    assert refused(409, q.app.queue_add, {**body, "over": 0}).message == runs_facts.MOVED
    q.app.queue_add(body)
    assert fp.main(["film", str(q.alpha), "set", "f01", "--budget", "0.5"]) in (0, None)
    go(q)
    until(lambda: still(q))
    state, said = rows(q)["alpha", "j_a"]
    assert state == "held" and starts(q) == []
    assert f"goes ${body['over'] + 0.5:.2f} over" in said and f"you confirmed ${body['over']:.2f} over" in said


def test_the_second_take_of_a_film_is_shown_over_with_the_first_counted(q):
    spent = fp.film_facts(fp.Ledger(str(q.alpha)).load(), "f01")["spend"]["total"]
    assert fp.main(["film", str(q.alpha), "set", "f01", "--budget", str(round(spent + 1.5, 2))]) in (0, None)
    tfr.add_no_guide_job(q.alpha, "j_d", "draft")
    assert asked(q.app, "alpha", "j_d")["over"] == asked(q.app, "alpha", "j_a")["over"] == 0
    q.add("alpha", "j_a")
    f = q.app.check_facts("alpha", "j_d")
    assert f["queue_ahead"] == 1.32 and asked(q.app, "alpha", "j_d")["over"] == round(1.32 + f["usd"] - 1.5, 2)
    q.add("alpha", "j_d")
    go(q)
    until(lambda: rows(q) == {} and not q.app.paid.busy(), timeout=40)
    assert len(starts(q)) == 2


def test_a_notice_the_dialog_did_not_show_is_never_taken_as_read(q, monkeypatch):
    real, more = q.app.paid.check_facts, []

    def facts(*args):
        f = real(*args)
        return {**f, "notices": [*f["notices"], *more]}
    monkeypatch.setattr(q.app.paid, "check_facts", facts)
    body = asked(q.app, "alpha", "j_a")
    more.append("A picture is out of date.")  # while the dialog was open
    assert refused(409, q.app.queue_add, body).message == runs_facts.MOVED and q.view()["rows"] == []
    q.add("alpha", "j_a")
    more.append("Its sound is missing.")  # while it waited
    go(q)
    until(lambda: still(q))
    (row,) = q.view()["rows"]
    assert row["state"] == "held" and "Its sound is missing." in row["said"] and row["found"] == ["Its sound is missing."] and starts(q) == []


def test_two_failures_in_a_row_pause_the_queue_with_both_reasons(q, monkeypatch):
    monkeypatch.setenv("STUB_FAIL", "1")
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    for w, j in (("h3", "j1"), ("alpha", "j_a"), ("beta", "j_a")):
        q.add(w, j)
    go(q)
    until(lambda: not q.view()["queue"]["on"] and not q.app.paid.busy(), timeout=40)
    time.sleep(0.5)
    assert rows(q)["beta", "j_a"] == ("waits", None) and len(starts(q)) == 2
    why = q.view()["queue"]["why"]
    assert why == f"Two takes in a row failed: {runs_base.LOCAL_END['failed']} {run_queue.TO_FETCH} Start Queue when you have looked."


def test_a_local_take_changed_after_it_was_queued_is_held_and_queued_again_in_its_place(q):
    q.add("h3", "j1")
    q.add("beta", "j_a")
    q.app.archiving.add("beta")  # it stays behind the first
    assert fp.main(["job", str(q.h3), "s01", "set", "j1", "--duration", "10"]) in (0, None)
    q.app.queue.turn_on()
    q.app.runner.step()
    assert rows(q)["h3", "j1"] == ("held", run_queue.CHANGED) and starts(q) == []
    assert order(q.add("h3", "j1")) == [("h3", "j1"), ("beta", "j_a")]
    q.app.runner.step()
    until(lambda: ("h3", "j1") not in rows(q) and not q.app.paid.busy())
    q.app.archiving.clear()


def test_queueing_uploads_nothing_and_a_start_that_had_to_wait_checks_once(q, monkeypatch):
    marker = Path(os.environ["FAKE_RUNNER_MARKER"])
    seen = lambda: marker.read_text(encoding="utf-8").splitlines() if marker.exists() else []  # noqa: E731  (a check is an empty line)
    q.add("alpha", "j_a")
    assert seen() == []
    real, answers = q.app.run_may_start, [True, False, True, False]
    monkeypatch.setattr(q.app, "run_may_start", lambda name: answers.pop(0) if answers else real(name))
    q.app.queue.turn_on()
    assert q.app.runner.step() is False and q.app.runner.step() is False
    assert rows(q)["alpha", "j_a"] == ("waits", None) and len(seen()) == 1
    q.app.runner.step()
    until(lambda: rows(q) == {} and not q.app.paid.busy())
    assert len(seen()) == 2 and len(starts(q)) == 1  # the one check and the one start


def test_the_queues_check_leaves_the_directors_own_quote(q, monkeypatch):
    tfr.add_no_guide_job(q.alpha, "j_d", "draft")
    q.add("alpha", "j_d")
    mine = q.app.paid.prepare("alpha", "j_a")["quote"]["id"]
    q.app.queue.turn_on()
    real, answers = q.app.run_may_start, [True, False]
    monkeypatch.setattr(q.app, "run_may_start", lambda name: answers.pop(0) if answers else real(name))
    q.app.runner.step()  # checked, not started
    assert "alpha:queue" in q.app.paid._quotes
    pay(q.app, "alpha", mine)
    until(lambda: not q.app.paid.busy())
    assert len(starts(q)) == 1


def test_a_queue_file_that_cannot_be_opened_now_is_not_taken_for_a_broken_one(q, monkeypatch):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    before, real = q.path.read_bytes(), Path.read_bytes

    def locked(self):
        if self == q.path:
            raise PermissionError(13, "in use")
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", locked)
    assert refused(409, q.app.queue.remove, "x", lambda: set()).message == run_queue.BUSY
    refused(409, q.app.queue_add, {"project": "h3", "job": "j1"})
    assert q.app.projects()["queued"] == 2  # as it was when it was last read
    monkeypatch.undo()
    assert q.path.read_bytes() == before and not q.path.with_name("queue.unreadable.json").exists()


# ---- the pages
PAGE = """
  for (const id of ['toasts', 'overlays']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
  const queue = (await import('./js/views/queue.js')).default;
  const row = (id, state, more) => ({ id, world: 'beta', title: 'Beta', film: 'f01', film_title: 'One', scene: 's01', job: id, name: `Take ${id}`, state, said: null, kind: 'paid', route: 'fal-seedance',
    grade: 'draft', usd: 1.4, confirmed: 1.32, usd_source: 'rates', time: null, budget: null, cannot: null, blocked: null, ...more });
  const film = { world: 'beta', title: 'Beta', film: 'f01', film_title: 'One', waiting: 1, confirmed: 1.32, budget: { usd: 10, spent: 2, after: 3.32, over: 0, film: 'f01', title: 'One' } };
  const d = { queue: { on: false, why: 'A reason.', width: 2, widest: 10, local: { said: 'Local takes wait: a line.', ask: { id: 'p7', unread: false, lines: ['A render replaces what the canvas holds.'] } } }, count: { waits: 2, going: 1, held: 1, failed: 1 }, going: [], unread: 0, broken: false, films: [film], total: { usd: 1.32, priced: 1, unpriced: 0 },
    rows: [row('g', 'going'), row('a', 'waits'), row('b', 'waits', { kind: 'local', confirmed: null }), row('c', 'held', { said: 'The price is now $1.40.' }), row('e', 'failed', { said: 'No video.' })] };
  const sent = [];
  serve([['/queue/replace', (b) => { sent.push(['replace', b]); d.queue.local = null; return JSON.parse(JSON.stringify(d)); }],
    ['/queue/start', (b) => { sent.push(['start', b]); d.queue = { ...d.queue, on: true, why: null }; return JSON.parse(JSON.stringify(d)); }],
    ['/queue/width', (b) => { sent.push(['width', b]); d.queue = { ...d.queue, ...b }; return JSON.parse(JSON.stringify(d)); }],
    ['/queue/pause', () => { sent.push(['pause']); d.queue = { ...d.queue, on: false, why: null }; return JSON.parse(JSON.stringify(d)); }], ['/queue', () => JSON.parse(JSON.stringify(d))]]);
  const el = document.createElement('div');
  document.body.appendChild(el);
  queue.mount(el, { refreshProjects: async () => {}, navigate() {} });
  await settle();
  const by = (fk) => el.all.find((x) => x.dataset.fk === fk);
"""


def test_the_queue_page_has_one_toggle_and_a_fixed_word_for_each_row(page):  # noqa: F811
    got = page(PAGE + """
      const first = text(el), word = text(by('queue toggle'));
      by('queue toggle').fire('click');
      await settle();
      by('queue replace').fire('click');
      await settle();
      const asked = text(document.getElementById('overlays')), before = sent.length;
      document.getElementById('overlays').all.filter((x) => x.tagName === 'BUTTON' && text(x) === 'Replace Results')[0].fire('click');
      await settle();
      const on = text(el), then = text(by('queue toggle'));
      by('queue toggle').fire('click');
      await settle();
      out({ first, word, asked, before, on, then, sent, off: ['g up', 'g down', 'g remove', 'a up', 'a down', 'a remove', 'c remove', 'g queue', 'a queue', 'c queue', 'e queue'].map((k) => by(k).disabled) });
      queue.unmount();
    """)
    assert got["word"] == "Start Queue" and got["then"] == "Pause Queue"
    assert "Paused: 2 waiting, 1 held, 1 failed. A reason. Finished videos are under For you." in got["first"]
    for said in ("Going", "Waiting", "Held", "Failed", "The price is now $1.40.", "You confirmed $1.32 at most", "Local takes wait: a line.", "One: $1.32 confirmed for 1 paid take that waits; $3.32 of its $10.00 budget with that.", "Remove from Queue"):
        assert said in got["first"], said
    assert "A render replaces what the canvas holds." in got["asked"] and got["before"] == 1
    assert "Running: 2 waiting" in got["on"]
    assert got["sent"] == [["start", {}], ["replace", {"canvas": {"id": "p7", "unread": False}}], ["pause"]]
    assert got["off"] == [True, True, True, True, False, False, False, True, True, False, False]


def test_the_queue_page_sets_how_many_go_at_once(page):  # noqa: F811
    got = page(PAGE + """
      const pick = by('queue width'), was = [pick.children.length, pick.value];
      pick.value = '4';
      pick.fire('change');
      await settle();
      out({ was, sent, now: by('queue width').value, said: text(el) });
      queue.unmount();
    """)
    assert got["was"] == [10, "2"] and got["sent"] == [["width", {"width": 4}]] and got["now"] == "4"
    assert "At once" in got["said"]


def test_the_dialog_sends_back_exactly_what_it_showed_and_says_true_things(page):  # noqa: F811
    got = page("""
      for (const id of ['toasts', 'overlays']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
      const { askPaid } = await import('./js/takebar.js');
      const over = document.getElementById('overlays');
      const job = { id: 'j', target: 'seedance', duration_s: 5, settings: {}, cap: { usd: 9 }, spend: { usd: 0 } };
      const facts = { usd: 1.32, route: 'fal-seedance', seconds: 5, mark: { a: 'b' }, notices: ['One.'], lock_notices: ['Two.'], upload_count: 2, queue_ahead: 3,
        budget: { usd: 5, spent: 2, after: 3.32, over: 0, film: 'f01', title: 'One' } };
      const said = [];
      const ask = (x, opts) => { let got; askPaid(job, x, (s) => { got = s; }, opts); const words = text(over);
        over.all.filter((b) => b.tagName === 'BUTTON' && ['Queue Take', 'Generate Video'].includes(text(b)))[0].fire('click'); said.push([words, got]); };
      ask(facts, { queued: true, found: ['Three.'] });
      ask({ ...facts, usd: 1.3 }, { facts, queued: true });
      ask({ ...facts, usd: 1.3 }, { facts });
      ask(facts, {});
      out(said);
    """)
    (queued, shown), (held, _), (gen, none), (plain, _) = got
    assert shown == {"confirm_usd": 1.32, "mark": {"a": "b"}, "notices": ["One.", "Two.", "Three."], "over": 1.32}
    assert all(x in queued for x in ("One.", "Two.", "Three.", "$1.32", "With $3.00 queued before it.")) and none is None
    assert "Nothing is sent or charged before that." in queued and "Nothing is sent or charged before you confirm." in plain
    for x in (held, gen):  # its files are with the provider already
        assert "Its 2 files went to" in x and "Nothing is sent or" not in x


def test_queue_take_stands_in_the_bar_and_says_why_it_is_off(page):  # noqa: F811
    got = page("""
      const { barFor } = await import('./js/views/shoot.js');
      const bar = (x) => barFor({ gen: { off: '', go() {} }, fin: { off: '' }, ...x }).buttons.find((b) => b.key === 'queue');
      const of = (x) => { const b = bar(x); return [b.label.words, b.disabled, b.title]; };
      out([of({ queue: { off: '', title: 't' } }), of({ dirty: true, queue: { off: '' } }), of({ queue: { off: 'It is in the queue already.' } })]);
    """)
    assert got == [["Queue Take", False, "t"], ["Queue Take", True, "Update Take first, or Cancel."], ["Queue Take", True, "It is in the queue already."]]
