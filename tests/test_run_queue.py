"""The desk's run queue (desk/run_queue.py, desk/comfy_canvas.py) against stand-ins only: the fake paid runner, the h3_studio
and ComfyUI stand-ins. No key, no provider, no GPU, no port 8000."""
from __future__ import annotations

import json
import sys
import time
from types import SimpleNamespace

import pytest

import test_film_desk_runs as tfr
from test_film_desk_runs import FAKE, H3_STUB, SLOW, STUB_LT, Comfy, h3_project, touch, until

import fp
import run_queue
import runs
import server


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
    monkeypatch.setenv("LT_OUT", str(tmp_path / "output"))
    for k in ("FAKE_RUNNER_MODE", "FILM_DESK_PANEL", "STUB_FAIL", "STUB_SLEEP", "COMFY_URL"):
        monkeypatch.delenv(k, raising=False)
    app = server.App(projects, 0, claude_cmd=[], runner_cmd=[sys.executable, str(FAKE)], run_options={
        "h3_studio": str(touch(tmp_path / "stub_h3_studio.py", SLOW + H3_STUB)),
        "longtake": str(touch(tmp_path / "stub_run_longtake.py", STUB_LT)), "comfy": comfy.url})
    d = SimpleNamespace(app=app, projects=projects, alpha=alpha, beta=beta, h3=h3, comfy=comfy, path=app.queue.path,
                        add=lambda w, j: app.queue_add({"project": w, "job": j}), view=lambda: run_queue.view(app),
                        started=lambda: "--go" in marker.read_text(encoding="utf-8") if marker.exists() else False)
    yield d
    until(lambda: not app.paid.busy())
    app.shutdown()
    comfy.close()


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
        assert [r["said"] for r in rows] == ([runs.LOCAL_END["stopped"]] if listed else [])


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
    assert refused(409, q.add, "alpha", "j_a").message == "job j_a is in the run queue already"
    assert "there is no job nope" in refused(409, q.add, "alpha", "nope").message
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
    led = json.loads((q.alpha / "production.json").read_text(encoding="utf-8"))
    led["films"][0]["budget_usd"] = "ten"
    (q.alpha / "production.json").write_text(json.dumps(led), encoding="utf-8")
    a, b = q.view()["rows"]
    assert a["cannot"] == "the desk could not read this run, or its film's money"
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
        assert "is going: one paid take" in v["rows"][1]["blocked"]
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
    assert (row["state"], row["said"]) == ("ended", runs.LOCAL_END["failed"]) and q.app.projects()["queued"] == 1
    (row,) = q.add("h3", "j1")["rows"]
    assert (row["state"], row["said"]) == ("waits", None)


def test_a_failed_run_keeps_its_row_when_the_queue_is_full(q, monkeypatch):
    monkeypatch.setattr(run_queue, "MAX", 1)
    q.add("alpha", "j_a")
    monkeypatch.setenv("STUB_FAIL", "1")
    q.app.paid.local_start("h3", q.app.paid.local_prepare("h3", "j1")["quote"], "j1")
    until(lambda: not q.app.paid.busy())
    assert [x["job"] for x in q.app.queue.failed("h3")] == ["j1"]
    assert "holds 1 jobs at most" in refused(409, q.add, "beta", "j_a").message


def test_a_paid_take_that_was_sent_and_not_fetched_says_so_and_leaves_when_it_is_fetched(q, monkeypatch):
    q.add("alpha", "j_a")
    monkeypatch.setenv("FAKE_RUNNER_MODE", "fail")
    pay(q.app)
    until(lambda: not q.app.paid.busy())
    (row,) = q.view()["rows"]
    assert (row["state"], row["said"], row["cannot"]) == ("ended", run_queue.TO_FETCH, runs.UNFETCHED)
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
    assert [x["state"] for x in q.view()["rows"]] == ["ended"]                          # the failed run, no job in line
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
    assert "Claude is working in this world" in q.view()["rows"][0]["blocked"]
    q.app.runs.clear()
    assert q.view()["rows"][0]["blocked"] == fp.ARCHIVING
    q.app.archiving.clear()
    assert q.view()["rows"][0]["blocked"] is None


def test_a_job_or_a_world_that_is_gone_is_said_on_its_row(q):
    q.add("alpha", "j_a")
    q.add("beta", "j_a")
    led = json.loads((q.alpha / "production.json").read_text(encoding="utf-8"))
    led["scenes"][0]["jobs"] = []
    (q.alpha / "production.json").write_text(json.dumps(led), encoding="utf-8")
    (q.beta / "production.json").unlink()
    a, b = q.view()["rows"]
    assert "there is no job j_a" in a["cannot"] and "cannot be read, or is gone" in b["cannot"]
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
    assert (row["state"], row["said"]) == ("ended", run_queue.NOT_SEEN)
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
    q.comfy.history["p2"] = job_of_the_canvas(client_id="longtake")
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


def test_the_top_bar_has_no_queue_link_and_the_world_menu_has_its_count():
    main = (server.STATIC / "js" / "main.js").read_text(encoding="utf-8")
    top, menu = main.split("function renderTop()")[1].split("\nfunction ")[0], main.split("function renderTop()")[0]
    assert "QUEUE_HREF" not in top and "queueLink" not in main
    assert 'menuItem("Runs waiting to start"' in menu and "state.projects.queued" in menu and "String(queued)" in menu
