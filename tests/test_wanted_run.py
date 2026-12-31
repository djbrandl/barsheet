"""Every wanted picture in one press (wanted_list.py, wanted_run.py, the desk's still run of ALL): on a stand-in ComfyUI and a stand-in for
Google's tool. No GPU, port 8000 is never touched, nothing is sent anywhere."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))
from film_production import fp, picture_send, wanted_list, wanted_run  # noqa: E402
from film_production.core import stills  # noqa: E402
from standin_comfy import StillComfy, workspace  # noqa: E402
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done, until  # noqa: E402
from world_file import picture_of  # noqa: E402
from test_making import entry, fp_run, ledger, png, server  # noqa: E402
import runs_local  # noqa: E402
import runs_tools  # noqa: E402
from test_plan_picture import AGY, ROUTE as PLAN  # noqa: E402
from test_stills import facts  # noqa: E402

HAND, PAID = next(r for r in stills.STILLS if stills.by_hand(r)), next(r for r in stills.STILLS if stills.sent(r))


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Ada has no picture yet; r001 shows her on the plan, r002 and r003 are for this PC, r004 is by hand, r005 paid."""
    p, tool, log, home = tmp_path / "projects" / "alpha", tmp_path / "agy.py", tmp_path / "asked.jsonl", tmp_path / "home"
    tool.write_text(AGY, encoding="utf-8")
    home.mkdir()
    assert fp.main(["init", str(p), "--title", "Alpha", "--stills", "krea2"]) in (0, None)
    assert fp_run(p, "cast", "add", "Ada", "--about", "A woman of forty. Short grey hair.") == 0
    want = lambda about, route, *more: fp_run(p, "ref", "want", "--kind", "image", "--about", about, "--route", route, "--prompt", f"{about}, wide", *more)  # noqa: E731
    assert [want("Ada at the bell", PLAN, "--cast", "Ada"), want("the hall", "krea2"), want("the yard", "krea2"), want("the bell", HAND), want("the car", PAID)] == [0] * 5
    comfy = StillComfy()
    for k in ("FILM_DESK_PANEL", "COMFY_URL", "STUB_SAYS", "FILM_REVIEW_TOOL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(workspace(tmp_path / "comfy")))
    monkeypatch.setenv("FILM_REVIEW_TOOL", str(tool))  # what the page's read looks for: never this PC's own
    for k in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(k, str(home))
    monkeypatch.setenv("STUB_LOG", str(log))
    asked = lambda: [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []  # noqa: E731

    def run(*extra, **more):
        r = subprocess.run([sys.executable, str(TOOLS / "wanted_run.py"), str(p), f"--comfy={comfy.url}", f"--tool={tool}", *extra], text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=100, env={**os.environ, **more})
        assert "Traceback" not in r.stdout, r.stdout
        return r.returncode, r.stdout
    desk = lambda: runs.RunManager(p.parent, [sys.executable, str(FAKE)], TOOLS, comfy=comfy.url, reviewer_tool=str(tool))  # noqa: E731
    yield SimpleNamespace(p=p, tool=tool, comfy=comfy, run=run, asked=asked, desk=desk, projects=p.parent)
    comfy.close()


def end(out: str) -> str:
    """The list's own end line, without its first words."""
    return out.splitlines()[-1].removeprefix("end of list: ")


def items(rows) -> list[str]:
    return [x["item"] for x in rows]


def left(out: str) -> dict:
    return {x["item"]: x["why"] for x in (json.loads(y[6:]) for y in out.splitlines() if y.startswith("left: {"))}


def test_the_list_has_what_costs_nothing_this_pc_first_and_says_why_the_rest_is_not_on_it(env):
    before = sorted(str(x) for x in env.p.rglob("*"))
    code, out = env.run()
    f = facts(out)
    assert code == 0 and items(f["make"]) == ["cast:Ada", "library:r002", "library:r003", "library:r001"]
    assert [x["how"] for x in f["make"]] == ["local"] * 3 + ["plan"]
    why = {x["item"]: x["why"] for x in f["left"]}
    assert set(why) == {"library:r004", "library:r005"} and "by hand" in why["library:r004"] and "it is paid" in why["library:r005"]
    assert sorted(str(x) for x in env.p.rglob("*")) == before and env.asked() == [] and env.comfy.graphs == []


def test_one_run_makes_them_all_and_the_new_picture_goes_along_with_the_next(env):
    code, out = env.run("--go")
    assert code == 0 and end(out) == "all 4 pictures are made", out
    assert len(env.comfy.graphs) == 3 and [e["id"] for e in ledger(env.p)["library"] if fp.shelf.to_make(e)] == ["r004", "r005"]
    sheet = picture_of(ledger(env.p), "Ada")
    assert fp.shelf.path(entry(env.p, "r006")) == sheet and fp.shelf.in_use(entry(env.p))["made_with"]["references"] == [sheet]
    assert "Image 1 is Ada" in env.asked()[0]["ask"]["Prompt"] and ledger(env.p)["costs"] == []
    code, out = env.run("--go")
    assert code == 3 and "Nothing that is wanted" in out


def test_a_picture_waits_for_one_that_goes_along_and_is_not_on_the_list(env):
    assert fp_run(env.p, "picture", "want", "cast:Ada", "--route", "nano-banana-3") == 0  # her sheet is made by hand now
    f = facts(env.run()[1])
    why = {x["item"]: x["why"] for x in f["left"]}
    assert items(f["make"]) == ["library:r002", "library:r003"] and "library:r001" in why


def test_the_face_comes_before_the_pictures_that_are_matched_to_it(env):
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada's face", "--cast", "Ada", "--tags", "face,reference-set", "--route", PLAN, "--prompt", "her face") == 0
    assert items(facts(env.run()[1])["make"]) == ["cast:Ada", "library:r002", "library:r003", "library:r006", "library:r001"]


def test_comfyui_closed_leaves_its_pictures_out_and_the_others_go_on(env):
    assert fp_run(env.p, "ref", "add", str(png(env.p / "ada.png")), "--about", "Ada", "--cast", "Ada") == 0
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", fp.shelf.path(entry(env.p, "r006"))) == 0
    code, out = env.run("--go", "--comfy=http://127.0.0.1:9")
    assert code == 0 and end(out).startswith("1 of 3 pictures are made; ComfyUI is not reachable")
    assert set(left(out)) == {"library:r002", "library:r003"} and fp.shelf.path(entry(env.p))


def test_two_failures_in_a_row_end_that_part_and_paid_credits_end_it_at_once(env):
    for about in ("a mill", "a barn", "a well"):
        assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", about, "--route", PLAN, "--prompt", about) == 0
    code, out = env.run("--go", STUB_SAYS="nothing")
    assert code == 0 and len(env.asked()) == 2 and len(left(out)) == 4 and "failed 2 times" in end(out)
    code, out = env.run("--go", STUB_SAYS="credits")
    assert len(env.asked()) == 3 and end(out).startswith("1 of 4") and "paid AI credits" in end(out)
    code, out = env.run("--go", STUB_SAYS="nothing,nothing,nothing,credits-nothing")
    assert code == 4 and len(env.asked()) == 4 and "paid AI credits" in end(out)  # credits used and no picture: nothing more is asked for


def test_a_stop_keeps_what_is_made(env, tmp_path):
    stop = tmp_path / "stop"
    env.comfy.seconds = 1.5
    with open(tmp_path / "out.txt", "w", encoding="utf-8") as log:  # a file, as the desk does: nobody reads a pipe while this waits
        p = subprocess.Popen([sys.executable, str(TOOLS / "wanted_run.py"), str(env.p), f"--comfy={env.comfy.url}", f"--stop-file={stop}", "--go"],
                             stdout=log, stderr=subprocess.STDOUT)
    until(lambda: len(env.comfy.graphs) == 2)
    stop.touch()
    p.wait(timeout=60)
    out = (tmp_path / "out.txt").read_text(encoding="utf-8")
    assert p.returncode == 6 and "you stopped the rest" in end(out) and len(left(out)) == 3 and not stop.exists(), out
    assert len(env.comfy.graphs) == 2 and env.asked() == []


def test_one_that_changed_after_the_press_is_left_out(env):
    L = fp.Ledger(str(env.p)).load()
    row = next(x for x in wanted_list.rows(fp, L)["make"] if x["item"] == "library:r002")
    assert fp_run(env.p, "ref", "set", "r002", "--prompt", "another hall") == 0
    assert wanted_list.take_up(fp, env.p, row) == (None, wanted_list.CHANGED)


def test_a_picture_that_became_a_paid_one_meanwhile_is_not_paid_for(env, monkeypatch, capsys):
    L = fp.Ledger(str(env.p)).load()
    monkeypatch.setattr(picture_send, "go", lambda *a: pytest.fail("a paid picture was started"))
    assert fp_run(env.p, "ref", "set", "r001", "--route", PAID) == 0
    assert picture_send.main([str(env.p), "r001", "--go"], []) == 3 and "which is paid" in capsys.readouterr().out and L


def test_pictures_the_plan_cannot_make_now_are_not_promised(env, tmp_path):
    f = facts(env.run(f"--tool={tmp_path / 'gone.exe'}")[1])
    assert "library:r001" not in items(f["make"]) and "not on this PC" in {x["item"]: x["why"] for x in f["left"]}["library:r001"]


def test_one_that_breaks_is_left_out_and_the_list_is_closed(env, monkeypatch, capsys):
    was = wanted_list.take_up
    monkeypatch.setattr(wanted_list, "take_up", lambda fp_, p, row, tool=None: 1 / 0 if row["item"] == "library:r002" else was(fp_, p, row, tool))
    assert wanted_run.main([str(env.p), f"--comfy={env.comfy.url}", f"--tool={env.tool}", "--go"]) == 0
    out = capsys.readouterr().out
    assert end(out) == "3 of 4 pictures are made" and left(out) == {"library:r002": "something went wrong with it; the run log has it"}


def test_a_list_that_ends_without_its_end_line_is_not_done():
    lines = ["making: {}", "picture: refs/a.png", "ledger: library r002 registered (draft): refs/a.png", 'end: "the hall" is made']
    assert runs_tools.tool_end_list(lines) == ("unknown", None) and runs_tools.tool_end_list([*lines, "end of list: 1 of 4 pictures are made"])[0] == "done"


def test_a_film_leaves_out_what_only_another_film_shows(env):
    assert fp_run(env.p, "film", "add", "--title", "Two") == 0
    assert fp_run(env.p, "scene", "add", "s01", "--name", "One", "--film", "f01") == 0 and fp_run(env.p, "scene", "add", "s02", "--name", "Two", "--film", "f02") == 0
    assert fp_run(env.p, "ref", "set", "r002", "--scene", "s02") == 0
    f = facts(env.run("--film", "f01")[1])
    assert {x["item"]: x["kind"] for x in f["left"]}["library:r002"] == "film" and "library:r003" in items(f["make"])


def test_it_never_starts_from_a_conversation_nor_on_another_list(env):
    assert env.run("--go", FILM_DESK_PANEL="")[0] == 3
    code, out = env.run("--go", "--mark=older")
    assert code == 3 and "changed since" in out and env.comfy.graphs == [] and env.asked() == []


# --------------------------------------------------------------------------- the desk
def test_the_desk_makes_them_and_keeps_each_ones_time(env):
    mgr = env.desk()
    q = mgr.still_prepare("alpha", runs_local.ALL)
    assert (q["n"], q["paid"], q["one_press"], q["time"], q["problems"]) == (4, False, False, "no run yet", [])
    mgr.still_start("alpha", q["quote"], runs_local.ALL)
    r = tool_done(mgr, "alpha", "still")
    assert (r["state"], r["outcome"], r["left"], r["n"], r["made"]) == ("done", "All 4 pictures are made.", [], 4, 4) and "away" not in r
    rows = [json.loads(x) for x in (env.p / "takes/runs/times.jsonl").read_text("utf-8").splitlines()]
    assert len(rows) == 4 and rows[-1]["size"] == "Nano Banana 3, 1K, 1 pictures sent" and len({x["size"] for x in rows}) == 2
    # the next list like it is known, so what the page showed starts at once
    for about in ("a mill", "a barn"):
        assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", about, "--route", "krea2", "--prompt", about) == 0
    mark = wanted_list.mark(wanted_list.rows(fp, fp.Ledger(str(env.p)).load()))
    q = mgr.still_prepare("alpha", runs_local.ALL, mark)
    assert q["one_press"] and not q["changed"] and q["time"].startswith("at most")
    refused(409, mgr.still_prepare, "alpha", "every")


def test_the_page_reads_the_list_with_its_reasons(env):
    a = server.App(env.projects).assets("alpha")["make_all"]
    assert items(a["make"]) == ["cast:Ada", "library:r002", "library:r003", "library:r001"] and a["mark"] and a["time"] == "no run yet"
    assert items(a["left"]) == ["library:r004", "library:r005"]
