"""A picture made on the director's Google plan (core/nano_banana.py ON_PLAN, plan_picture.py, picture_send.py), on a stand-in for Google's
tool: nothing is sent anywhere."""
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
from film_production import fp, plan_picture  # noqa: E402
from film_production.core import stills  # noqa: E402
from film_production.core.nano_banana import ON_PLAN  # noqa: E402
from test_film_desk_runs import FAKE, TOOLS, refused, runs, tool_done  # noqa: E402
from world_file import picture_of  # noqa: E402
from test_making import entry, fp_run, ledger, png  # noqa: E402
from test_stills import end, facts  # noqa: E402

ROUTE, HAND = ON_PLAN.route, stills.by_hand
SEND = REPO / "scripts/film_production/picture_send.py"

# STUB_SAYS, one for each call in turn, the last from then on: ok | reworded | dropped | square | nothing | quota | credits
AGY = r'''
import json, os, sys, uuid
from pathlib import Path
from PIL import Image
log = Path(os.environ["STUB_LOG"])
n = len(log.read_text("utf-8").splitlines()) if log.exists() else 0
says = os.environ.get("STUB_SAYS", "ok").split(",")
say = says[min(n, len(says) - 1)]
msg = json.loads(sys.stdin.readline())
ask = json.loads(msg["message"]["content"])
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps({"argv": sys.argv[1:], "ask": ask, "cwd": os.getcwd(), "agent": Path(".agents/agents/painter.md").read_text("utf-8"),
                         "sizes": [Path(p).stat().st_size for p in ask.get("ImagePaths", [])], "env": sorted(os.environ)}) + "\n")
cid = str(uuid.uuid4())
def out(**x): print(json.dumps({**x, "conversation_id": cid}))
out(event="init", init={})
if say == "quota":
    out(event="result", result={"conversation_id": cid, "status": "ERROR", "error": "RESOURCE_EXHAUSTED: Individual quota reached."})
    sys.exit(1)
args = dict(ask)
if say == "reworded": args["Prompt"] += " In oils."
if say == "dropped": args.pop("ImagePaths", None)
if say == "square": args["AspectRatio"] = "1:1"
home = Path(os.environ["USERPROFILE"]) / ".gemini/antigravity-cli/brain" / cid
logs = home / ".system_generated/logs"
logs.mkdir(parents=True)
made = home / "picture_1.jpg"
rows = [{"type": "USER_INPUT", "content": "Generated image is saved at C:\\elsewhere\\x.jpg."},
        {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "generate_image", "args": args}]}]
if say == "full":
    rows.append({"type": "GENERIC", "content": "Encountered error in step execution: transport error (Unavailable, HTTP 503): No capacity available"})
elif "nothing" not in say:
    Image.new("RGB", (96, 54), (20 * n, 90, 120)).save(made, format="JPEG")
    rows.append({"type": "GENERIC", "content": f"Generated image is saved at {made}."})
if say != "lost": (logs / "transcript_full.jsonl").write_text("\n".join(map(json.dumps, rows)), "utf-8")
else: print("telemetry endpoint unavailable", file=sys.stderr)
if say.startswith("credits"): print("Using paid AI credits for this request.", file=sys.stderr)
out(event="result", result={"conversation_id": cid, "status": "SUCCESS", "response": "done"})
'''


@pytest.fixture
def env(tmp_path, monkeypatch):
    p, tool, log, home = tmp_path / "projects" / "alpha", tmp_path / "agy.py", tmp_path / "asked.jsonl", tmp_path / "home"
    tool.write_text(AGY, encoding="utf-8")
    home.mkdir()
    assert fp.main(["init", str(p), "--title", "Alpha", "--stills", ROUTE]) in (0, None)
    assert fp_run(p, "cast", "add", "Ada", "--about", "A woman of forty. Short grey hair.") == 0
    assert fp_run(p, "picture", "want", "cast:Ada") == 0
    for k in ("FILM_DESK_PANEL", "STUB_SAYS", "FILM_REVIEW_TOOL"):
        monkeypatch.delenv(k, raising=False)
    for k in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(k, str(home))
    monkeypatch.setenv("STUB_LOG", str(log))
    asked = lambda: [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []  # noqa: E731

    def run(rid, *extra, **more):
        r = subprocess.run([sys.executable, str(SEND), str(p), rid, f"--tool={tool}", *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", timeout=60, env={**os.environ, **more})
        assert "Traceback" not in r.stdout, r.stdout
        return r.returncode, r.stdout
    desk = lambda: runs.RunManager(p.parent, [sys.executable, str(FAKE)], TOOLS, reviewer_tool=str(tool))  # noqa: E731
    return SimpleNamespace(p=p, tool=tool, asked=asked, run=run, home=home, desk=desk)


def ring(env, *more):
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada at the bell", "--cast", "Ada", "--route", ROUTE, "--prompt", "Ada rings a bell", *more) == 0


def test_a_dry_run_sends_nothing_and_names_no_price(env):
    before = sorted(str(x) for x in env.p.rglob("*"))
    code, out = env.run("r001")
    f = facts(out)
    assert code == 0 and "blocked" not in out and (f["paid"], f["usd"], f["provider"], f["where"]) == (False, 0.0, "Google", "on your Google plan")
    assert (f["aspect"], f["size"], f["references"]) == ("16:9", "1K", []) and env.asked() == [] and sorted(str(x) for x in env.p.rglob("*")) == before
    assert env.run("r001", "--go", FILM_DESK_PANEL="")[0] == 3 and env.asked() == []


def test_the_picture_is_made_with_the_one_tool_and_costs_nothing(env):
    code, out = env.run("r001", "--go")
    assert code == 0, out
    e, m, (a,) = entry(env.p), fp.shelf.in_use(entry(env.p))["made_with"], env.asked()
    assert fp.shelf.path(e) == f"refs/r001_{ROUTE}_1.jpg" and picture_of(ledger(env.p), "Ada") == fp.shelf.path(e)
    assert (m["by"], m["plan"], m["route"], m["model"], m["width"], m["prompt"]) == ("sent", True, ROUTE, plan_picture.MODEL, 96, a["ask"]["Prompt"])
    assert ledger(env.p)["costs"] == [] and "usd" not in m and a["ask"]["AspectRatio"] == "16:9" and "ImagePaths" not in a["ask"]
    assert "tools: [generate_image]" in a["agent"] and a["argv"][-2:] == ["--agent", "painter"] and not Path(a["cwd"]).exists()
    assert not [k for k in a["env"] if k.endswith(("_KEY", "_TOKEN"))]
    view = fp.looks.made_view(e)
    assert view["sent"] and view["plan"] and end(out).startswith("end: Ada's sheet is made")


def test_the_reference_pictures_go_along_under_numbers(env):
    env.run("r001", "--go")
    ring(env)
    assert [x["what"] for x in facts(env.run("r002")[1])["references"]] == ["Ada's sheet"]
    code, out = env.run("r002", "--go")
    a = env.asked()[-1]["ask"]
    assert code == 0 and [Path(x).name for x in a["ImagePaths"]] == ["01.jpg"] and a["Prompt"] == "Ada rings a bell\n\nImage 1 is Ada, the whole figure."
    assert fp.shelf.in_use(entry(env.p, "r002"))["made_with"]["plain"] == "Ada rings a bell"


def test_more_pictures_than_it_takes_are_never_dropped(env):
    env.run("r001", "--go")
    for i in range(3):
        assert fp_run(env.p, "cast", "add", f"Bo{i}", "--about", "A man.") == 0
        assert fp_run(env.p, "ref", "add", str(png(env.p / f"b{i}.png")), "--about", f"Bo{i}", "--cast", f"Bo{i}") == 0
        assert fp_run(env.p, "cast", "set", f"Bo{i}", "--sheet", ledger(env.p)["library"][-1]["path"]) == 0
    ring(env, "--cast", "Ada,Bo0,Bo1,Bo2")
    code, out = env.run(ledger(env.p)["library"][-1]["id"], "--go")
    assert code == 3 and "4 reference pictures go along, and Nano Banana 3 takes at most 3" in out and len(env.asked()) == 1


@pytest.mark.parametrize("asked, shape, said, near", [("21:9", 21 / 9, "16:9, the closest it makes to 21:9", "16:9"), ("16:9", 16 / 9, "16:9", "16:9"),
                                                      ("as the picture it changes", 0.66, "2:3, as the picture it changes", "2:3")])
def test_a_shape_it_does_not_make_is_the_nearest_and_says_so(asked, shape, said, near):
    got, ratio = ON_PLAN.shape(asked, shape)
    w, h = near.split(":")
    assert got == said and ON_PLAN.aspect_of(got) == near and ratio == int(w) / int(h)


@pytest.mark.parametrize("says, word", [("dropped", "did not send it as it was written"), ("square", "did not send it as it was written"),
                                        ("nothing", "made no picture of it"), ("quota", "plan's limit is used up")])
def test_what_was_not_asked_for_so_is_not_kept(env, says, word):
    env.run("r001", "--go")
    ring(env)
    code, out = env.run("r002", "--go", STUB_SAYS=says)
    assert code == 4 and word in end(out) and fp.shelf.to_make(entry(env.p, "r002")) and len(list((env.p / "refs").iterdir())) == 1, out
    assert env.run("r002", "--go")[0] == 0  # the next press asks again


def test_words_changed_on_the_way_are_on_record(env):
    code, out = env.run("r001", "--go", STUB_SAYS="reworded")
    m = fp.shelf.in_use(entry(env.p))["made_with"]
    assert code == 0 and m["prompt"].endswith("In oils.") and "changed words of the prompt" in end(out)


def test_paid_credits_end_the_run_with_the_picture_kept(env):
    code, out = env.run("r001", "--n", "3", "--go", STUB_SAYS="credits")
    assert len(env.asked()) == 1 and len(entry(env.p)["takes"]) == 1 and "paid AI credits" in end(out)


def test_it_is_not_started_while_its_settings_have_paid_credits_on(env):
    f = env.home / ".gemini/antigravity-cli/settings.json"
    f.parent.mkdir(parents=True)
    f.write_text('{"useG1Credits": true}', encoding="utf-8")
    code, out = env.run("r001", "--go")
    assert code == 3 and "paid AI credits" in out and env.asked() == []


def test_several_to_choose_from_until_stop(env, tmp_path):
    assert env.run("r001", "--n", "2", "--go")[0] == 0
    e = entry(env.p)
    assert fp.shelf.to_make(e) and [c["n"] for c in e["takes"]] == [1, 2] and len({c["path"] for c in e["takes"]}) == 2


@pytest.mark.parametrize("onto", [True, False])
def test_only_the_press_on_the_shot_puts_it_over_a_real_picture(env, onto):
    p, sid = env.p, "sx1"
    for argv in (("scene", "add", "sx", "--name", "The door"), ("shot", "sx", "add", sid, "--range", "0", "2", "--action", "A door opens."),
                 ("art", sid, "board", "add", str(png(p / "mine.png"))), ("shot", "sx", "picture-want", sid)):
        assert fp_run(p, *argv) == 0, argv
    e = fp.rough_stills.begun(ledger(p), sid)["id"]
    assert fp_run(p, "ref", "set", e, "--route", ROUTE) == 0
    code, out = env.run(e, "--go", *([f"--onto={sid}"] if onto else []))
    sh = next(sh for sc in ledger(p)["scenes"] for sh in sc["shots"] if sh["id"] == sid)
    assert code == 0 and ("in the library only" in out) is not onto, out
    assert (fp.current(fp.slot("shot", sh, "board"))["path"] != "mine.png") is onto


def test_without_the_tool_it_says_how_to_get_it(env, monkeypatch):
    monkeypatch.setenv("FILM_REVIEW_TOOL", str(env.home / "none"))
    r = subprocess.run([sys.executable, str(SEND), str(env.p), "r001"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert f"blocked: {plan_picture.NONE}" in r.stdout


# --------------------------------------------------------------------------- the desk
def test_one_press_makes_it_when_it_is_what_the_page_showed(env):
    mgr = env.desk()
    L = fp.Ledger(str(env.p)).load()
    mark = fp.pictures.page_mark(fp, L, fp.pictures.ready(fp, L.data, entry(env.p)))
    q = mgr.still_prepare("alpha", "r001", mark)
    assert (q["paid"], q["one_press"], q["changed"], q["usd"]) == (False, True, False, 0.0)
    assert mgr.still_prepare("alpha", "r001", "older")["one_press"] is False
    q = mgr.still_prepare("alpha", "r001", mark)
    mgr.still_start("alpha", q["quote"], "r001")
    r = tool_done(mgr, "alpha", "still")
    assert (r["state"], r["outcome"], r["away"], r.get("paid", False)) == ("done", "Ada's sheet is made.", True, False) and fp.shelf.path(entry(env.p))


def test_a_picture_made_by_hand_can_be_made_on_the_plan(env):
    hand = next(r for r in stills.STILLS if HAND(r))
    assert fp_run(env.p, "ref", "set", "r001", "--route", hand) == 0
    L = fp.Ledger(str(env.p)).load()
    x = fp.pictures.on_plan(fp, L, L.data["library"][0])
    assert x["route"] == ROUTE and x["blocked"] == []
    assert fp_run(env.p, "picture", "make", "r001", "--route", ROUTE) == 0
    L = fp.Ledger(str(env.p)).load()
    q = env.desk().still_prepare("alpha", "r001", x["mark"])
    assert q["one_press"] and not q["changed"]


def test_a_desk_whose_google_tool_is_not_there_says_so(env, monkeypatch):
    monkeypatch.setenv("FILM_REVIEW_TOOL", str(env.home / "none"))
    mgr = runs.RunManager(env.p.parent, [sys.executable, str(FAKE)], TOOLS)
    assert "Google's tool is not on this PC" in refused(409, mgr.still_prepare, "alpha", "r001").message


def test_a_full_google_is_asked_again_after_a_pause(env):
    code, out = env.run("r001", "--go", STUB_SAYS="full,ok")
    assert code == 0 and len(env.asked()) == 2 and "the next try is in 5 s" in out and fp.shelf.path(entry(env.p))


def test_a_google_that_stays_full_is_said_so(monkeypatch):
    slept, tries = [], []

    def full(*a):
        tries.append(a)
        raise plan_picture.Full(plan_picture.WHY["full"])
    monkeypatch.setattr(plan_picture, "once", full)
    monkeypatch.setattr(plan_picture.time, "sleep", slept.append)
    with pytest.raises(plan_picture.NotMade, match="no room for another picture"):
        plan_picture.make(None, "a bell", [], "16:9")
    assert len(tries) == 3 and slept == [5, 20]


def test_an_unread_record_is_no_reason_to_ask_again(env):
    """Without the tool's own record of a refusal a picture may have been made: it is not asked for a second time."""
    code, out = env.run("r001", "--go", STUB_SAYS="lost")
    assert code == 4 and len(env.asked()) == 1 and "made no picture of it" in end(out)


def test_the_wait_for_google_is_no_part_of_a_pictures_time(env):
    out = env.run("r001", "--go", STUB_SAYS="full,ok")[1]
    assert fp.shelf.in_use(entry(env.p))["made_with"]["seconds"] < 5, out
