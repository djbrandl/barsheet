"""A film copied as a variant (forks.py, fp film fork): what goes along, what stays the parent's, that neither changes the
other, the undo, a file that is gone, and the desk's op."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import ok, pdesk, put, refused as op_refused  # noqa: E402,F401
from test_fp_mcp import refused, touch, world  # noqa: E402,F401
from test_targets import add_job, build, fp, load, png, save, targets  # noqa: E402
from film_production.core import cuts  # noqa: E402


@pytest.fixture
def p(tmp_path, monkeypatch):
    """A world whose film f01 has an idea and two scenes: s01 with kept beats, a shot, a line, a job with a take."""
    monkeypatch.delenv(fp.PANEL_MARK, raising=False)
    p = build(tmp_path)
    run(p, "art", "project", "story", "add", str(touch(p / "story/story_v001.md", "# one\n")))
    run(p, "review", "project", "story", "v1", "keep")
    run(p, "art", "s01", "beats", "add", str(touch(p / "scenes/s01/beats_v001.md", "1. A door.\n")))
    run(p, "review", "s01", "beats", "v1", "keep")
    run(p, "scene", "add", "s02", "--name", "Two")
    run(p, "line", "s01", "add", "--who", "narrator", "--text", "Once.")
    run(p, "shot", "s01", "add", "s01_sh010", "--range", "0", "5")
    add_job(p, "j1", refs=[("r010", "first")], shots=["s01_sh010"])
    led = load(p)
    led["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["verdict"] = "approved"
    save(p, led)
    run(p, "take", "j1", "add", str(touch(p / "jobs/j1/take_1.mp4", b"take")), "--usd", "4")
    run(p, "film", "set", "f01", "--budget", "20", "--background", "the sea")
    return p


def run(p, cmd, *argv, code=0):
    got = fp.main([cmd, str(p), *argv])
    assert (got or 0) == code, (cmd, argv)


def film(led, fid):
    return next(f for f in led["films"] if f["id"] == fid)


def scenes(led, fid):
    return [s for s in led["scenes"] if s["film"] == fid]


def test_a_variant_starts_as_its_parent_and_names_it(p):
    before = load(p)
    run(p, "film", "fork", "f01")
    led = load(p)
    new = film(led, "f02")
    assert new["title"].endswith(" (variant)") and new["forked_from"]["film"] == "f01" and new["background"] == "the sea"
    assert "budget_usd" not in new and cuts.finished(new) is None
    (a, b), old = scenes(led, "f02"), scenes(before, "f01")
    assert [a["name"], b["name"]] == [s["name"] for s in old] and (a["id"], b["id"]) == ("s03", "s04")
    assert a["artifacts"]["beats"]["versions"][0]["verdict"] == "approved" and a["lines"] == old[0]["lines"]
    jb = a["jobs"][0]
    assert (jb["id"], jb["takes"], jb["grade"], jb["prompt"]["versions"][0]["verdict"]) == ("f02_j1", [], "draft", "approved")
    assert scenes(led, "f01") == scenes(before, "f01") and film(led, "f01") == film(before, "f01")  # the parent is as it was
    assert jb["shots"] == ["s03_sh010"]
    run(p, "verify")  # every registered file is there and as registered
    items = {x["item"] for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "changed-file"}
    assert not items


def test_takes_and_spend_are_not_counted_twice(p):
    was = fp.world_spend(fp.Ledger(str(p)).load())
    run(p, "film", "fork", "f01")
    L = fp.Ledger(str(p)).load()
    assert fp.world_spend(L) == was
    assert fp.film_facts(L, "f02")["spend"]["total"] == 0 and fp.film_facts(L, "f01")["spend"]["total"] == 4
    assert L.data["costs"] == load(p)["costs"]


def test_changing_one_does_not_change_the_other(p):
    run(p, "film", "fork", "f01", "--title", "Second")
    led = load(p)
    paths = {}
    for fid in ("f01", "f02"):
        s = scenes(led, fid)[0]
        paths[fid] = [film(led, fid)["artifacts"]["story"]["versions"][0]["path"],
                      s["artifacts"]["beats"]["versions"][0]["path"], s["jobs"][0]["prompt"]["versions"][0]["path"]]
    assert not set(paths["f01"]) & set(paths["f02"])
    assert all((p / x).read_bytes() == (p / y).read_bytes() for x, y in zip(paths["f01"], paths["f02"]))
    run(p, "art", "film:f02", "story", "amend", "v1", str(touch(p / "new.md", "# two\n")))
    run(p, "scene", "set", "s03", "--name", "Changed")
    run(p, "shot", "s03", "set", scenes(led, "f02")[0]["shots"][0]["id"], "--size", "close")
    after = load(p)
    assert (p / paths["f01"][0]).read_text(encoding="utf-8") == "# one\n"
    assert scenes(after, "f01") == scenes(led, "f01")
    run(p, "art", "film:f01", "story", "remove", "all")
    assert (p / paths["f02"][0]).read_text(encoding="utf-8") == "# two\n"


def test_the_shared_pictures_stay_shared_and_a_scenes_pictures_follow(p):
    led = load(p)
    led["library"][0]["scenes"] = ["s01"]
    save(p, led)
    run(p, "film", "fork", "f01")
    after = load(p)
    assert after["library"][0]["scenes"] == ["s01", "s03"] and len(after["library"]) == len(led["library"])
    assert after["bible"] == led["bible"]
    assert scenes(after, "f02")[0]["jobs"][0]["refs"] == scenes(led, "f01")[0]["jobs"][0]["refs"]


def test_an_old_waiver_and_a_job_that_is_history_stay_behind(p, capsys):
    led = load(p)
    jobs = led["scenes"][0]["jobs"]
    jobs[0].update(grade="final", waiver={"words": "go", "date": "2026-12-01", "unmet": ["beats"]})
    jobs[0]["takes"] = []
    jobs.append({**json.loads(json.dumps(jobs[0])), "id": "j2"})  # the newer final carries the shot: j1 is history
    save(p, led)
    run(p, "film", "fork", "f01")
    assert "1 take(s) that are history stay with f01" in capsys.readouterr().out
    assert [(j["id"], j["grade"], j.get("waiver")) for j in scenes(load(p), "f02")[0]["jobs"]] == [("f02_j2", "draft", None)]
    assert scenes(load(p), "f01")[0]["jobs"][0]["waiver"]["words"] == "go"  # an old waiver is kept where it was given


def test_a_hand_written_job_json_names_its_files_from_the_new_folder(p):
    (p / "jobs/j1/job.json").write_text(json.dumps({"route": "fal-seedance", "inputs": {
        "prompt_file": "prompt.txt", "reference_images": ["../../refs/x.png", "own.png"], "reference_videos": []}}), encoding="utf-8")
    prompt = load(p)["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["path"]
    touch(p / "jobs/j1/prompt.txt", (p / prompt).read_bytes())
    run(p, "film", "fork", "f01")
    inp = json.loads((p / "jobs/f02_j1/job.json").read_text(encoding="utf-8"))["inputs"]
    assert inp["reference_images"] == ["../../refs/x.png", "../j1/own.png"]
    assert (p / "jobs/f02_j1" / inp["prompt_file"]).resolve().parent == (p / "jobs/f02_j1").resolve()


def test_undo_takes_it_away_whole_and_not_once_a_job_ran(p, capsys):
    before = load(p)
    run(p, "film", "fork", "f01")
    n = load(p)["log"][-1]["n"]
    run(p, "revert", str(n))
    led = load(p)
    assert led["scenes"] == before["scenes"] and led["films"] == before["films"] and led["library"] == before["library"]
    run(p, "film", "fork", "f01")  # the ids and files of the first are left alone (s04 never held anything)
    led = load(p)
    assert [s["id"] for s in scenes(led, "f03")] == ["s04", "s05"] and (p / "story/f02").is_dir()
    touch(p / "jobs/f03_j1/take_1.json", "{}")
    capsys.readouterr()
    run(p, "revert", str(led["log"][-1]["n"]), code=1)
    assert "Take f03_j1 was run or is running" in capsys.readouterr().err


def test_a_variant_of_a_variant_and_a_parent_that_is_gone(p):
    run(p, "film", "fork", "f01")
    run(p, "film", "fork", "f02")
    led = load(p)
    assert scenes(led, "f03")[0]["jobs"][0]["id"] == "f03_j1"
    for s in list(scenes(led, "f02")):
        run(p, "scene", "set", s["id"], "--film", "f01")
    run(p, "art", "film:f02", "story", "retire", "v1", "--note", "n")
    run(p, "film", "remove", "f02")
    up = fp.film_facts(fp.Ledger(str(p)).load(), "f03")["forked_from"]
    assert up["film"] == "f02" and up["gone"] is True and up["title"]


def test_missing_files_odd_values_and_a_failed_save(p, capsys, monkeypatch):
    led = load(p)
    beats = led["scenes"][0]["artifacts"]["beats"]["versions"][0]["path"]
    (p / beats).unlink()
    led["films"][0]["forked_from"] = "x"
    save(p, led)
    was = {f for f in p.rglob("*")}
    monkeypatch.setattr(fp.Ledger, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    capsys.readouterr()
    run(p, "film", "fork", "f01", code=1)
    assert "no variant was made" in capsys.readouterr().err
    assert {f for f in p.rglob("*")} == was
    monkeypatch.undo()
    run(p, "film", "fork", "f01")
    assert scenes(load(p), "f02")[0]["artifacts"]["beats"]["versions"][0]["path"] == beats
    for argv, says in ((("fork", "f01", "--title", " "), "needs a title"), (("fork", "f09"), "no film f09"),
                       (("fork", "f01", "--budget", "4"), "only its title is given"), (("fork",), "Name the film")):
        capsys.readouterr()
        run(p, "film", *argv, code=1)
        assert says in capsys.readouterr().err


def test_a_turn_makes_no_variant(world):
    cfg, _, alpha, _, _ = world
    before = (alpha / "production.json").read_bytes()
    assert "making a variant of film f01" in refused(cfg, "fp", ["film", "alpha", "fork", "f01"])
    assert (alpha / "production.json").read_bytes() == before


def test_a_turn_makes_no_scenes_from_a_video(world):
    cfg, _, alpha, _, _ = world
    before = (alpha / "production.json").read_bytes()
    assert "making the scenes of film f01 from a video" in refused(cfg, "fp", ["from-clip", "alpha", "f01", "list.json"])
    assert (alpha / "production.json").read_bytes() == before


def test_no_new_id_is_one_the_world_has(p):
    """A job named as the variant's shot would be: neither is ambiguous, and the shot keeps the part stills name."""
    add_job(p, "s03_sh010", shots=["s01_sh010"])
    run(p, "film", "fork", "f01")
    led = load(p)
    ids = [x["id"] for sc in led["scenes"] for x in (sc, *sc["shots"], *sc["jobs"])]
    assert len(ids) == len(set(ids))
    assert fp.resolve_scope(led, "s03_sh010")[0] == "job"
    assert [s["shots"][0]["id"] for s in scenes(led, "f02") if s["shots"]] == ["s04_sh010"]


def test_a_copied_job_carries_on_from_the_copy(p):
    add_job(p, "j2", shots=["s01_sh010"], h3={"mode": "i2v", "context_from": "j1/1"})
    add_job(p, "j3", shots=["s01_sh010"], h3={"mode": "i2v", "context_from": "gone/2"})
    run(p, "film", "fork", "f01")
    led = load(p)
    h3 = {j["id"]: (j.get("h3") or {}).get("context_from") for sc in led["scenes"] for j in sc["jobs"]}
    assert h3["f02_j2"] == "f02_j1/1" and h3["j2"] == "j1/1" and h3["f02_j3"] == "gone/2"
    assert targets.find_take_ref(led, "j1/1") and not targets.find_take_ref(led, "f02_j1/1")


SHEET = "## Conceit (tide)\n| Shot | Tag | Performance |\n|---|---|---|\n| sh010 | water climbs the stairs | - |\n"


def test_the_hand_off_sheet_is_as_strict_on_the_variant(p, capsys):
    pl = fp.sibling("prompt_lint")
    touch(p / "blockout/s01/handoff_v001.md", SHEET.encode())
    touch(p / "jobs/j1/clip.mp4", b"clip")
    (p / "jobs/j1/jobs.json").write_text(json.dumps({"clips": [{"clip": "clip.mp4", "shots": ["sh010"]}]}), encoding="utf-8")
    (p / "jobs/j1/job.json").write_text(json.dumps({"handoff": "blockout/s01/handoff_v001.md", "inputs": {
        "prompt_file": "prompt.txt", "reference_videos": ["clip.mp4"]}}), encoding="utf-8")
    touch(p / "jobs/j1/prompt.txt", b"She waits.")
    run(p, "film", "fork", "f01")
    both = [pl.job_conceit(p / "jobs" / x) for x in ("j1", "f02_j1")]
    assert both == [{"sh010": "water climbs the stairs"}] * 2
    said = [[f for f in pl.lint("## Action\nShe waits.", conceit=c)["failures"] if "conceit" in f] for c in both]
    assert said[0] and said[0] == said[1]
    twins = [{"clip": "../s02/clip.mp4", "shots": ["sh099"]}, {"clip": "clip.mp4", "shots": ["sh010"]}]
    (p / "jobs/j1/jobs.json").write_text(json.dumps({"clips": twins}), encoding="utf-8")  # the clip sent, not its namesake
    assert [pl.job_conceit(p / "jobs" / x) for x in ("j1", "f02_j1")] == both
    (p / "jobs/j1/jobs.json").write_text(json.dumps({"clips": [{**x, "clip": f"old/{i}/clip.mp4"} for i, x in enumerate(twins)]}),
                                         encoding="utf-8")
    assert "was not checked" in pl.job_conceit(p / "jobs/j1")  # two of that name and neither is it: no guess
    (p / "jobs/j1/jobs.json").write_text("{", encoding="utf-8")
    for gone in ("jobs/j1/jobs.json", "blockout/s01/handoff_v001.md"):  # unreadable, then not there
        for jid in ("j1", "f02_j1"):
            got = pl.job_conceit(p / "jobs" / jid)
            assert "was not checked" in got and any("was not checked" in f for f in pl.lint("x", conceit=got)["failures"])
        (p / gone).unlink()
    (p / "jobs/j1/jobs.json").write_text(json.dumps({"clips": twins[1:]}), encoding="utf-8")
    assert "is not there" in pl.job_conceit(p / "jobs/j1")  # the list reads, only the sheet is gone
    touch(p / "blockout/s01/handoff_v001.md", b"# a sheet that asks for nothing\n")
    assert pl.job_conceit(p / "jobs/f02_j1") == {}


def test_a_job_json_that_does_not_read_is_no_better_on_the_variant(p):
    (p / "jobs/j1/job.json").write_text("{", encoding="utf-8")
    run(p, "film", "fork", "f01")
    assert (p / "jobs/f02_j1/job.json").read_text(encoding="utf-8") == "{"
    assert "cannot be read" in fp.sibling("prompt_lint").job_conceit(p / "jobs/f02_j1")


def test_a_variant_goes_whole_and_comes_back(p, capsys):
    before = load(p)
    before["library"][0]["scenes"] = ["s01"]
    save(p, before)
    run(p, "film", "fork", "f01")
    run(p, "scene", "set", "s03", "--name", "Changed")  # after an edit the making of it no longer reverts
    run(p, "flag", "add", "--item", "scene:s03", "--text", "look", "--by", "director")
    made, files = load(p), {f for f in p.rglob("*") if f.is_file()}
    capsys.readouterr()
    run(p, "film", "remove", "f02")
    assert "film f02 removed with 2 scenes, 1 flag" in capsys.readouterr().out
    led = load(p)
    assert led["scenes"] == before["scenes"] and led["films"] == before["films"] and led["flags"] == []
    assert led["library"][0]["scenes"] == ["s01"] and files <= {f for f in p.rglob("*") if f.is_file()}
    kept = fp.backups.kept(p)[0]
    assert "film f02 removed" in kept["said"][0]
    run(p, "revert", str(led["log"][-1]["n"]))
    back = load(p)

    def plain(x):  # without the note that a version's number is not given again
        return ({k: plain(y) for k, y in x.items() if k not in ("removed_max", "audio_seq", "lines_seq")} if isinstance(x, dict)
                else [plain(y) for y in x] if isinstance(x, list) else x)
    for k in ("films", "scenes", "flags", "library"):
        assert plain(back[k]) == plain(made[k]), k


@pytest.mark.parametrize("what, says", [("going", "A run of film f02 is going (take f02_j1)"), ("carries", "names take f02_j1")])
def test_a_variant_stays_while_a_run_of_it_goes_or_another_film_needs_it(p, capsys, what, says):
    run(p, "film", "fork", "f01")
    if what == "going":
        touch(p / "takes/runs/going.json", json.dumps({"job": "f02_j1"}))
    else:
        add_job(p, "j2", shots=["s01_sh010"], h3={"mode": "i2v", "context_from": "f02_j1/1"})
    was = (p / "production.json").read_bytes()
    capsys.readouterr()
    run(p, "film", "remove", "f02", code=1)
    assert says in capsys.readouterr().err and (p / "production.json").read_bytes() == was


def test_a_turn_removes_no_variant(world):
    cfg, _, alpha, _, _ = world
    run(alpha, "film", "fork", "f01")
    before = (alpha / "production.json").read_bytes()
    assert "removing film f02 with all it holds" in refused(cfg, "fp", ["film", "alpha", "remove", "f02"])
    assert (alpha / "production.json").read_bytes() == before


def test_the_desk_makes_one_and_shows_the_parent(pdesk):
    d = pdesk
    res = ok(d, {"op": "film.fork", "fid": "f01", "title": "Again"})
    assert any(f["field"] == "film f02.title" for f in res["change"]["fields"])
    films = {f["id"]: f for f in d.get("/api/projects/beta")[1]["films"]}
    assert films["f01"]["forked_from"] is None and films["f02"]["forked_from"]["film"] == "f01"
    assert put(d, {"op": "film.fork", "fid": "f09", "title": "x"})[0] == 400
    L, base = d.app.load("beta")
    assert "a variant of film" in "\n".join(d.app.item_film(L, "beta", base, "f02")[1])


def test_the_stills_named_for_the_parents_shots_show_on_the_variants(pdesk):
    d = pdesk
    ok(d, {"op": "shot.add", "scene": "s01", "id": "s01_sh010", "range": [0, 5]}, "alpha")  # its still: s01_sh010_door.png
    ok(d, {"op": "film.fork", "fid": "f01", "title": "Again"}, "alpha")
    for fid, shot in (("f01", "s01_sh010"), ("f02", "s02_sh010")):
        sc = d.get(f"/api/projects/alpha/storyboard?film={fid}")[1]["scenes"][0]
        assert [(x["id"], x["pictures"]["still"]["name"]) for x in sc["shots"]] == [(shot, "s01_sh010_door.png")]


def test_the_whole_line_of_parents_is_asked_for_a_shots_pictures(pdesk):
    d = pdesk
    ok(d, {"op": "shot.add", "scene": "s01", "id": "s01_sh010", "range": [0, 5]}, "alpha")
    seen = d.get("/api/projects/alpha/storyboard?film=f01")[1]["scenes"][0]["shots"]
    jid = next(x["job"] for x in seen if x["short"] == "sh010")
    if not jid:
        ok(d, {"op": "job.add", "scene": "s01", "id": "jx", "duration": 5, "shots": ["s01_sh010"], "target": "h3"}, "alpha")
    touch(d.projects / f"alpha/jobs/{jid['id'] if jid else 'jx'}/refs/r_sh010_plate.png", png(8, 8))
    for fid in ("f01", "f02", "f03"):
        ok(d, {"op": "film.fork", "fid": fid, "title": f"After {fid}"}, "alpha")

    def pictures(fid):
        sc = d.get(f"/api/projects/alpha/storyboard?film={fid}")[1]["scenes"][0]
        x = next(x for x in sc["shots"] if x["short"] == "sh010")["pictures"]
        return x["still"]["name"], x["plate"]["name"]
    was = pictures("f01")
    assert was == ("s01_sh010_door.png", "r_sh010_plate.png")
    assert [pictures(f) for f in ("f02", "f03", "f04")] == [was] * 3
    ok(d, {"op": "film.remove", "fid": "f03"}, "alpha")  # one in between is gone
    assert pictures("f04") == was
    jobs = {j["id"]: j for j in d.get("/api/projects/alpha/takes?film=f02")[1]["jobs"]}
    assert all(j["carries_on"] is None for j in jobs.values())


def test_the_job_says_the_take_it_carries_on_from_is_not_there_yet(pdesk):
    d = pdesk
    L = d.app.load("beta")[0]
    assert d.app.carries_on(L, {"h3": {"context_from": "nope/1"}}) == {"take": "nope/1", "there": False}
    assert d.app.carries_on(L, {"h3": None}) is None and d.app.carries_on(L, {}) is None


def test_nothing_moves_while_a_turn_runs(pdesk, monkeypatch):
    d = pdesk

    def busy(name):
        raise type(d.app).__init__.__globals__["HttpError"](409, "A turn is running.")
    monkeypatch.setattr(d.app, "refuse_during_turn", busy)
    assert put(d, {"op": "film.fork", "fid": "f01", "title": "x"})[0] == 409
