"""A Take, its versions and its archive (core/versions.py, core/standing.py, fp job archive): what the current version is, what is new since
the newest video, what waits for the director, and that a take that is put away is asked for nothing. No network, no GPU."""
import json

import pytest

from test_film_desk import ok, pdesk, refused  # noqa: E402,F401
import app_film  # noqa: E402
from test_forks import p, run  # noqa: E402,F401
from test_targets import add_chain, add_job, comp, fp, load, save, targets, touch, wp  # noqa: E402

from film_production.core import cut, standing, versions  # noqa: E402


def things(p, live=None):
    L = fp.Ledger(str(p)).load()
    return standing.Things(fp, L, live)


def job(t, jid="j1"):
    return cut.job_of(t.data, jid)


def rows(p, jid="j1"):
    t = things(p)
    return [(x["n"], x["take"], x["video"], x["current"], x["state"], x["prompt_v"]) for x in versions.rows(t, *job(t, jid))]


def new(p, jid="j1"):
    t = things(p)
    return t.changed_since(*job(t, jid))


def add(p, n, jid="j1"):
    """A take as the renderer registers it: of the package as it is written now."""
    wp(p, jid)
    run(p, "take", jid, "add", str(touch(p / f"jobs/{jid}/take_{n}.mp4", b"video %d" % n)))


@pytest.fixture
def made(p):
    """j1 with one version that knows what it was made with."""
    led = load(p)
    led["scenes"][0]["jobs"][0]["takes"] = []
    save(p, led)
    add(p, 1)
    return p


# --------------------------------------------------------------------------- versions
def test_the_newest_video_is_the_current_version_until_the_take_changes(made):
    p = made
    assert rows(p) == [(1, 1, True, True, "waits", "v1")] and new(p) == []
    run(p, "art", "j1", "prompt", "add", str(touch(p / "jobs/j1/prompt_v002.txt", "Another door.\n")))
    assert new(p) == ["the prompt"]
    assert rows(p) == [(1, 1, True, False, "waits", "v1"), (2, None, False, True, "no_video", "v2")]
    add(p, 2)
    assert rows(p) == [(1, 1, True, False, "not_picked", "v1"), (2, 2, True, True, "waits", "v2")] and new(p) == []


def test_a_take_with_no_video_has_one_version(p):
    add_job(p, "j2", refs=[("r010", "first")])
    assert rows(p, "j2") == [(1, None, False, True, "no_video", "v1")] and new(p, "j2") == []


@pytest.mark.parametrize("change, words", [
    (("set", "j1", "--duration", "6"), ["the length"]),
    (("set", "j1", "--steps", "14"), ["the steps"]),
    (("set", "j1", "--h3-size", "832x480"), ["the pixel size"]),
    (("set", "j1", "--h3-seed", "7"), ["the seed"]),
    (("set", "j1", "--name", "A name"), []),
    (("set", "j1", "--target", "seedance"), ["the model"]),
    (("ref", "j1", "add", "r002", "--role", "character"), ["Entry r002"]),
])
def test_each_change_makes_a_new_version_and_is_said_in_words(made, change, words):
    op, jid, *rest = change
    run(made, "job", "s01", op, jid, *rest)
    said = new(made)
    assert said[:1] == words if words == ["the model"] else said == words
    assert len(rows(made)) == (2 if words else 1)


def test_a_change_that_is_taken_back_makes_the_video_current_again(made):
    run(made, "job", "s01", "set", "j1", "--duration", "6")
    run(made, "job", "s01", "set", "j1", "--duration", "5")
    assert new(made) == [] and rows(made)[0][3:5] == (True, "waits")


def test_a_picture_that_is_taken_off_and_a_prompt_written_over_are_new(made):
    p = made
    run(p, "job", "s01", "ref", "j1", "remove", "r010")
    said = new(p)
    assert len(said) == 1 and said[0].endswith("taken off")
    led = load(p)
    v = led["scenes"][0]["jobs"][0]["prompt"]["versions"][0]
    f = touch(p / "jobs/j1/prompt.txt", "Written over.\n")
    v["sha1"], v["bytes"] = fp.facts(f)[0], f.stat().st_size
    save(p, led)
    assert new(p)[0] == "the prompt"


def test_a_video_that_does_not_say_what_it_was_made_with_is_moved_on_from_by_its_prompt_alone(p):
    led = load(p)
    jb = led["scenes"][0]["jobs"][0]
    jb["takes"][0]["made_with"] = None
    save(p, led)
    run(p, "job", "s01", "set", "j1", "--duration", "9")
    assert new(p) == [] and len(rows(p)) == 1  # it cannot be told
    led = load(p)
    led["scenes"][0]["jobs"][0]["takes"][0]["made_with"] = {"own": True, "prompt": {"v": "v1"}, "refs": []}
    save(p, led)
    assert new(p) == []
    run(p, "art", "j1", "prompt", "add", str(touch(p / "jobs/j1/prompt_v002.txt", "Another door.\n")))
    assert new(p) == ["the prompt"]


def test_the_settings_read_from_the_ledger_are_those_the_compile_has(p):
    paid = [("a", "seedance", {}), ("b", "seedance", {"sound": False}), ("c", "happywan", {}), ("d", "magi", {})]
    for jid, target, more in paid:
        add_job(p, jid, target=target, route=fp.default_route(target), h3=None, refs=[("r002", "character")], **more)
    add_job(p, "e", h3={"mode": "t2v", "width": 850, "height": 500, "final": True})
    add_job(p, "f", h3={"mode": "t2v", "steps": 12, "seed": 5, "loras": [{"lora": "x.safetensors", "strength": 1}]})
    add_chain(p, "g")
    L = fp.Ledger(str(p)).load()
    for jid in "abcdefg":
        sc, jb = cut.job_of(L.data, jid)
        was, now = versions.settings_of(targets.compile(L, sc, jb)[0]), targets.settings_now(L, jb)
        assert was and set(now) <= set(was) and {k: was[k] for k in now} == now, jid


# --------------------------------------------------------------------------- what waits
def test_only_the_newest_version_waits_and_a_change_of_the_take_does_not_end_it(made):
    p = made
    add(p, 2)
    t = things(p)
    sc, jb = job(t)
    assert [x["n"] for x in t.waits(sc, jb)] == [2] and t.take(sc, jb, jb["takes"][0]) == "not_picked"
    (n,) = [n for n in t.needs_of(sc) if n.act == "watch"]
    assert n.key == "take:j1/2" and n.words.startswith("Version 2 of ") and n.words.endswith("is ready to review")
    assert [what for _, what, _ in fp.open_items(t.L, sc)] == ["j1 take 2"]
    run(p, "job", "s01", "set", "j1", "--duration", "6")
    t = things(p)
    sc, jb = job(t)
    assert [x["n"] for x in t.waits(sc, jb)] == [2] and [t.take(sc, jb, x) for x in jb["takes"]] == ["not_picked", "waits"]
    assert t.job(sc, jb) == t.shot(sc, sc["shots"][0]) == "waits" and [what for _, what, _ in fp.open_items(t.L, sc)] == ["j1 take 2"]
    assert t.news(sc, jb) == "New since Version 2: the length"  # said beside it
    assert [n.key for n in t.needs_of(sc) if n.act == "watch"] == ["take:j1/2"]
    run(p, "take", "j1", "2", "reject")
    t = things(p)
    sc, jb = job(t)
    assert t.waits(sc, jb) == [] and next(n for n in t.needs_of(sc) if n.key == "job:j1").words.startswith("No version of ")


def test_a_video_made_while_the_take_was_edited_waits(made, capsys):
    p = made
    run(p, "take", "j1", "1", "approve")
    wp(p, "j1")
    run(p, "job", "s01", "set", "j1", "--duration", "6")
    run(p, "take", "j1", "add", str(touch(p / "jobs/j1/take_2.mp4", b"video 2")))  # of the package from before the edit
    led = load(p)
    led["scenes"][0]["jobs"][0]["takes"][1]["made_with"]["duration_s"] = 5
    save(p, led)
    t = things(p)
    assert new(p) == ["the length"] and [x["n"] for x in t.waits(*job(t))] == [2]
    capsys.readouterr()
    fp.main(["next", str(p)])
    assert " j1 2 approve" in capsys.readouterr().out


def test_what_no_model_would_get_is_no_change(made):
    p = made
    led = load(p)
    jb = led["scenes"][0]["jobs"][0]
    clip = touch(p / "jobs/j1/clip.mp4", b"clip")
    for k in ("target", "h3"):
        jb.pop(k, None)
    jb.update(route=None, clip={"path": "jobs/j1/clip.mp4", "sha1": fp.facts(clip)[0]})
    jb["takes"][0].update(target=None)
    save(p, led)
    assert "the guide video" not in new(p)
    led["scenes"][0]["jobs"][0]["takes"][0]["made_with"]["guide_sha1"] = "0" * 40
    save(p, led)
    assert "the guide video" in new(p)


# --------------------------------------------------------------------------- archived
def test_an_archived_take_is_asked_for_nothing_and_comes_back_as_it_was(p, capsys):
    was = load(p)["scenes"][0]["jobs"][0]
    capsys.readouterr()
    run(p, "job", "s01", "archive", "j1")
    assert load(p)["scenes"][0]["jobs"][0] == {**was, "archived": True}
    t = things(p)
    sc, jb = job(t)
    assert (t.job(sc, jb), t.shot(sc, sc["shots"][0]), t.waits(sc, jb), t.news(sc, jb)) == ("archived", "no_run", [], "")
    assert cut.stands_on(t.data, sc) == cut.standing(t.data, sc) == cut.takes_of(sc, "s01_sh010") == []
    assert not [n for n in t.needs_of(sc) if "j1" in n.key] and list(fp.open_items(t.L, sc)) == []
    assert not [x for x in fp.affected(t.L) if x["item"] in ("job:j1", "take:j1/1")]
    assert next(n for n in t.needs_of(sc) if n.rung == "prompt").words.endswith("has no take")
    capsys.readouterr()
    fp.main(["status", str(p)])
    assert "[archived]" in next(x for x in capsys.readouterr().out.splitlines() if x.strip().startswith("take j1"))
    may, why = fp.run_gate(p / "jobs/j1")
    assert not may and "This take is archived." in why
    run(p, "job", "s01", "unarchive", "j1")
    assert load(p)["scenes"][0]["jobs"][0] == was


def test_another_take_of_the_shot_carries_it_while_one_is_archived(p):
    add_job(p, "j2", refs=[("r010", "first")], shots=["s01_sh010"])
    run(p, "job", "s01", "archive", "j2")
    t = things(p)
    assert cut.shot_job(t.data, job(t)[0], "s01_sh010")["id"] == "j1"


def pieces(p, *boxes):
    return {x["id"]: (x["take"], x["takes"]) for k in boxes for x in load(p)["films"][0]["cuts"][0][k]}


def undo(p, back=0):
    run(p, "revert", str(sorted(x["n"] for x in fp.history(load(p)) if x["n"])[-1 - back]))


@pytest.fixture
def two(made):
    """j1/1 was final, and j2/1 is, for the same shot."""
    add_job(made, "j2", refs=[("r010", "first")], shots=load(made)["scenes"][0]["jobs"][0]["shots"])
    add(made, 1, "j2")
    run(made, "take", "j1", "1", "approve")
    run(made, "take", "j2", "1", "approve")
    return made


def test_unarchiving_puts_nothing_into_the_cut(two):
    p, was = two, pieces(two, "pieces")
    assert any(x[1] == ["j1/1", "j2/1"] for x in was.values())
    run(p, "job", "s01", "archive", "j1")
    assert not any("j1/1" in x[1] for x in pieces(p, "pieces").values())
    undo(p)
    assert pieces(p, "pieces") == was
    run(p, "job", "s01", "archive", "j1")
    run(p, "take", "j2", "1", "reject")
    run(p, "job", "s01", "unarchive", "j1")
    assert not any(x[0] for x in pieces(p, "pieces").values())


def test_archiving_reaches_the_piece_of_a_removed_shot_and_its_undo_too(two):
    p = two
    run(p, "shot", "s01", "remove", load(p)["scenes"][0]["jobs"][0]["shots"][0])
    was = pieces(p, "gone")
    assert [x[1] for x in was.values()] == [["j1/1", "j2/1"]]
    run(p, "job", "s01", "archive", "j1")
    assert [x[1] for x in pieces(p, "gone").values()] == [["j2/1"]]
    undo(p)
    assert pieces(p, "gone") == was


def test_no_undo_makes_a_version_of_an_archived_take_final(made, capsys):
    p = made
    run(p, "take", "j1", "1", "approve")
    run(p, "take", "j1", "1", "draft")
    run(p, "job", "s01", "archive", "j1")
    raw = (p / "production.json").read_bytes()
    n = max(x["n"] for x in fp.history(load(p)))
    assert "This take is archived. Unarchive it first." in refusal_of(p, capsys, "revert", str(n - 1))
    assert (p / "production.json").read_bytes() == raw
    run(p, "job", "s01", "unarchive", "j1")
    run(p, "take", "j1", "1", "approve")
    n = max(x["n"] for x in fp.history(load(p)))
    assert "is final. Take it back to draft first." in refusal_of(p, capsys, "revert", str(n - 1))  # it would be archived again


def test_an_archived_take_gains_no_work_but_a_paid_video_comes_in(p, capsys, monkeypatch):
    from film_production import comfy_hand
    monkeypatch.setattr(comfy_hand, "is_video", lambda f: True)
    run(p, "job", "s01", "archive", "j1")
    f, said = touch(p / "mine.mp4", b"mine"), "This take is archived. Unarchive it first."
    assert said in refusal_of(p, capsys, "take", "j1", "add", str(f))
    assert said in refusal_of(p, capsys, "job", "s01", "rehearse", "j1")
    assert comfy_hand.main([str(p / "jobs/j1"), "bring", str(f), "--own"]) != 0 and said in "".join(capsys.readouterr())
    assert f.is_file() and len(load(p)["scenes"][0]["jobs"][0]["takes"]) == 1 and len(load(p)["scenes"][0]["jobs"]) == 1
    monkeypatch.setattr(fp.requests_store, "open_of", lambda *a, **k: ["open"])
    monkeypatch.setattr(fp, "answered_by", lambda *a: None)
    run(p, "take", "j1", "add", str(f), "--request-id", "abc")
    assert len(load(p)["scenes"][0]["jobs"][0]["takes"]) == 2


def refusal_of(p, capsys, *argv) -> str:
    capsys.readouterr()
    run(p, *argv, code=1)
    return capsys.readouterr().err


def test_a_take_that_is_final_queued_or_being_made_is_not_archived(p, capsys):
    run(p, "take", "j1", "1", "approve")
    assert "Version 1 of this take is final. Take it back to draft first." in refusal_of(p, capsys, "job", "s01", "archive", "j1")
    run(p, "take", "j1", "1", "reject")
    q = p.parent / ".film_desk_turns/takes/runs/queue.json"
    row = {"id": "0" * 16, "world": p.name, "job": "j1", "at": "x", "run": None, "ended": None}
    touch(q, json.dumps({"entries": [row]}))
    assert "in the queue" in refusal_of(p, capsys, "job", "s01", "archive", "j1")
    touch(q, json.dumps({"entries": [{**row, "ended": {"said": "no", "at": "x"}}, {**row, "world": "other"}]}))
    for name in ("going.json", "going_0a1b.json"):  # alone, or beside another take
        mark = touch(p / "takes/runs" / name, json.dumps({"job": "j1"}))
        assert "is being generated" in refusal_of(p, capsys, "job", "s01", "archive", "j1")
        mark.unlink()
    run(p, "job", "s01", "archive", "j1")
    assert "Unarchive it first" in refusal_of(p, capsys, "take", "j1", "1", "approve")


def test_the_desk_archives_a_take_and_says_so_on_every_read(pdesk):
    d = pdesk
    base = d.projects / "alpha"
    sc, jid = d.ledger()["scenes"][0], "j_a"
    f = touch(base / "jobs" / jid / "take_3.mp4", b"video")
    run(base, "take", jid, "add", str(f))
    at = {"op": "job.archive", "scene": sc["id"], "id": jid}

    def reads():
        whole, shoot = d.get("/api/projects/alpha")[1], d.get("/api/projects/alpha/takes")[1]
        one = next(j for s in whole["scenes"] for j in s["jobs"] if j["id"] == jid)
        two = next(j for j in shoot["jobs"] if j["id"] == jid)
        assert all(one[k] == two[k] for k in ("archived", "versions", "changed_since"))
        return whole, two
    _, two = reads()
    assert two["archived"] is False and set(two["versions"][0]) == {"n", "take", "video", "current", "state", "prompt_v", "date"}
    assert sum(v["current"] for v in two["versions"]) == 1
    assert ok(d, {**at, "on": True}, "alpha")["change"]["item"] == f"job:{jid}"
    whole, two = reads()
    assert two["archived"] is True and whole["names"][f"job:{jid}"]["state"] == "archived"
    assert two["run"]["why_not"] == "This take is archived." and not [w for w in whole["waiting"] if w["job"] == jid]
    status, out = d.post("/api/queue/add", {"project": "alpha", "job": jid})[:2]
    assert status == 409 and out["error"] == "This take is archived."
    ok(d, {**at, "on": False}, "alpha")
    assert reads()[1]["archived"] is False
    refused(d, at, "alpha")


def test_the_activity_list_says_take_and_version_and_the_log_keeps_its_words(pdesk):
    d = pdesk
    base = d.projects / "alpha"
    run(base, "job", d.ledger()["scenes"][0]["id"], "set", "j_a", "--name", "A name")
    run(base, "take", "j_a", "1", "reject", "--note", "the job is not done")
    said = [c["events"][0] for c in d.get("/api/projects/alpha/activity?item=job:j_a")[1]["changes"][:2]]
    assert said[0] == "version 1 of j_a rejected: the job is not done" and said[1].startswith("take j_a set: ")
    logged = [e["event"] for e in d.ledger()["log"][-2:]]
    assert logged[0].startswith("job j_a set: ") and logged[1].startswith("take j_a/1 rejected")
    assert d.get("/api/projects/alpha/activity/preview?n=last&item=job:j_a")[1]["events"] == said[:1]


def test_a_conversation_archives_nothing(p, monkeypatch, capsys):
    monkeypatch.setenv(fp.PANEL_MARK, "claude")
    for op in ("archive", "unarchive"):
        fp.main(["job", str(p), "s01", op, "j1"])
        assert "arch" in capsys.readouterr().err
    assert "archived" not in load(p)["scenes"][0]["jobs"][0]


# --------------------------------------------------------------------------- back to draft, a shot's picture off, what was sent
def refs_of(p):
    return [x["take"] for x in load(p)["films"][0]["cuts"][0]["pieces"]]


def test_a_final_version_goes_back_to_draft_and_its_shot_plays_what_it_played_before(made, capsys):
    p = made
    add(p, 2)
    run(p, "take", "j1", "1", "approve")
    run(p, "take", "j1", "2", "approve")
    assert set(refs_of(p)) == {"j1/2"}
    run(p, "take", "j1", "2", "draft")
    one, two = load(p)["scenes"][0]["jobs"][0]["takes"]
    assert set(refs_of(p)) == {"j1/1"} and two["verdict"] == "pending" and "symptoms" not in two and two["notes"] == []
    assert [r[4] for r in rows(p)] == ["in_cut", "waits"]
    seq = max(x["n"] for x in fp.history(load(p)))
    run(p, "revert", str(seq))                                                       # Undo
    assert set(refs_of(p)) == {"j1/2"}
    run(p, "take", "j1", "2", "reject", "--note", "drifts", "--symptom", next(iter(fp.SYMPTOMS)))
    run(p, "take", "j1", "2", "draft")
    two = load(p)["scenes"][0]["jobs"][0]["takes"][1]
    assert two["verdict"] == "pending" and "symptoms" not in two and [x["text"] for x in two["notes"]] == ["drifts"]
    raw = (p / "production.json").read_bytes()
    run(p, "take", "j1", "2", "draft")
    assert (p / "production.json").read_bytes() == raw                               # a draft already
    assert "no options" in refusal_of(p, capsys, "take", "j1", "1", "draft", "--note", "x")


def test_a_draft_does_not_become_final_again_when_a_removed_shot_comes_back(made):
    p = made
    run(p, "take", "j1", "1", "approve")
    led = load(p)
    c = led["films"][0]["cuts"][0]
    its = [x for x in c["pieces"] if x["take"] == "j1/1"]
    c["pieces"], c["gone"] = [x for x in c["pieces"] if x not in its], its  # as a removed shot's piece is kept
    save(p, led)
    run(p, "take", "j1", "1", "draft")
    assert all("j1/1" not in x["takes"] for x in load(p)["films"][0]["cuts"][0]["gone"])


@pytest.mark.parametrize("draft_first", [True, False])
def test_undoing_a_draft_gives_the_final_back_to_a_removed_shot(made, draft_first):
    p = made
    run(p, "take", "j1", "1", "approve")
    was = pieces(p, "pieces")
    run(p, "shot", "s01", "remove", load(p)["scenes"][0]["jobs"][0]["shots"][0])
    aside = pieces(p, "gone")
    run(p, "take", "j1", "1", "draft")
    assert set(pieces(p, "gone")) == set(aside) and all(x == (None, []) for x in pieces(p, "gone").values())
    n = max(x["n"] for x in fp.history(load(p)))
    for i in (n, n - 1) if draft_first else (n - 1, n):
        run(p, "revert", str(i))
        if i == n and draft_first:
            assert pieces(p, "gone") == aside
    assert pieces(p, "pieces") == was and load(p)["scenes"][0]["jobs"][0]["takes"][0]["verdict"] == "used"


def test_undoing_a_draft_gives_it_back_to_the_cut_its_scene_went_from(made):
    p = made
    run(p, "film", "add", "--title", "Two")
    run(p, "take", "j1", "1", "approve")
    run(p, "scene", "set", "s01", "--film", "f02")
    aside = lambda: [(x["take"], x["takes"]) for x in load(p)["films"][0]["cuts"][0]["away"][0]["pieces"]]  # noqa: E731
    was = aside()
    assert ("j1/1", ["j1/1"]) in was
    run(p, "take", "j1", "1", "draft")
    assert not any(takes for _, takes in aside())
    undo(p)
    assert aside() == was


def test_a_conversation_does_not_take_a_kept_picture_off_a_shot(p, monkeypatch, capsys):
    sh = load(p)["scenes"][0]["shots"][0]["id"]
    run(p, "art", sh, "board", "add", str(touch(p / "refs/own.png", b"png")))
    v = load(p)["scenes"][0]["shots"][0]["artifacts"]["board"]["current"]
    run(p, "review", sh, "board", v, "keep")
    with monkeypatch.context() as m:
        m.setenv(fp.PANEL_MARK, "claude")
        assert "The director kept" in refusal_of(p, capsys, "shot", "s01", "picture-remove", sh)
    run(p, "shot", "s01", "picture-remove", sh)
    assert load(p)["scenes"][0]["shots"][0]["artifacts"]["board"]["current"] is None


def test_the_desk_takes_a_version_back_to_draft_and_a_shots_picture_off(pdesk, monkeypatch, capsys):
    d = pdesk
    base = d.projects / "alpha"
    run(base, "take", "j_a", "1", "approve")
    out = ok(d, {"op": "take.draft", "job": "j_a", "n": 1}, "alpha")
    assert out["change"]["item"] == "take:j_a/1" and d.ledger()["scenes"][0]["jobs"][0]["takes"][0]["verdict"] == "pending"
    refused(d, {"op": "take.draft", "job": "j_a"}, "alpha")
    sc = d.ledger()["scenes"][0]
    sh = f"{sc['id']}_sh900"
    ok(d, {"op": "shot.add", "scene": sc["id"], "id": sh, "range": [900, 903]}, "alpha")
    at = {"op": "shot.picture.remove", "scene": sc["id"], "id": sh}
    slot = lambda: next(x for x in d.ledger()["scenes"][0]["shots"] if x["id"] == sh)["artifacts"]["board"]  # noqa: E731
    f = touch(base / "refs/own.png", b"png")
    run(base, "art", sh, "board", "add", str(f))
    run(base, "ref", "add", str(f))
    rid = d.ledger()["library"][-1]["id"]
    led = d.ledger()
    led["library"][-1]["state"] = "locked"
    save(base, led)
    assert f"Library {rid} is locked. Unlock it first." in d.post("/api/projects/alpha/set", at)[1]["error"]
    led["library"][-1]["state"] = "draft"
    save(base, led)
    v = slot()["current"]
    assert ok(d, at, "alpha")["change"]["item"] == f"shot:{sh}"
    assert slot()["current"] is None and slot()["versions"][-1]["v"] == v and f.is_file() and d.ledger()["library"][-1]["id"] == rid
    assert "This shot has no picture of its own." in d.post("/api/projects/alpha/set", at)[1]["error"]
    run(base, "revert", str(max(x["n"] for x in fp.history(d.ledger()) if x["n"])))
    assert slot()["current"] == v
    monkeypatch.setenv(fp.PANEL_MARK, "claude")
    assert fp.main(["take", str(base), "j_a", "1", "draft"]) == 3 and "the director's" in capsys.readouterr().err


def test_a_version_says_what_it_was_sent_and_nothing_it_did_not_record(made):
    from film_production.desk import server
    t = load(made)["scenes"][0]["jobs"][0]["takes"][0]
    view = app_film.made_with_view(t)
    assert set(view["settings"]) == {"h3_mode", "h3_size", "steps", "h3_final"} and view["target"] == "h3"  # no seed was set, no LoRA was sent
    assert view["prompt"] == "v1" and view["refs"][0]["role"] == "first" and "guide" not in view and "parts" not in view
    old = {"target": "seedance", "made_with": {"prompt": {"v": "v1"}, "refs": [], "guide_sha1": "ab", "duration_s": 5, "resolution": "720p", "draft": True}}
    assert app_film.made_with_view(old)["settings"] == {"quality": "720p draft"} and app_film.made_with_view(old)["guide"] == "ab"
    assert "settings" not in app_film.made_with_view({"made_with": {"prompt": {"v": "v1"}}}) and app_film.made_with_view({}) is None
