"""HappyWan over Replicate: its prices, its prompt check, the job that is aimed at it, the paid runner from --go to the ledger
with its network replaced, and the desk's run. Nothing leaves this PC, and no key file is read."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from test_seedance_http import RUNNER, VIDEO, Answer, do, job_of  # noqa: E402
from test_targets import add_job, build, comp, fp, has, held, load, png, save, targets, touch  # noqa: E402

from film_production import guide_lint, prompt_lint, takes  # noqa: E402
from film_production.core.happywan import MODEL as happywan  # noqa: E402
from film_production.core.paid import PAID  # noqa: E402

HW = dict(target="happywan", route="happywan", h3=None)
GOOD = """Image 1 is the Baker: keep her face, silver bob and white apron. Image 2 is the shop: keep its layout and light.

A 12-second animated film: a baker weighs a parcel and finds that it ticks. Three shots, joined by hard cuts.

0-4s: Wide shot from the door, slow push-in. The Baker, left of the counter, sets the parcel on the scale. It ends on her eyes dropping to the string.
4-8s: Hard cut to a close-up of the Baker. Her lips part. "Your parcel is ticking," she says, low and dry.
8-12s: Hard cut to a medium shot of the courier. One corner of his mouth rises. "Right on time," he answers, warm and slow.

Look: hand-painted animation with visible brush strokes, amber lamp light from the left.
Sound: the scale's tick, a clock, rain on the window. No music.
Rules: the same faces, clothes, counter and lamp in every shot.
"""


def broken(text, *sent, duration=12, music=False) -> dict:
    return {r["id"].removeprefix("happywan-"): [x["says"] for x in r["hits"]]
            for r in guide_lint.rows("happywan", text, *sent, duration=duration, music=music) if r["state"] == "broken"}


# --------------------------------------------------------------------------- the prompt check
def test_a_prompt_written_by_the_guide_has_nothing_to_mend():
    assert broken(GOOD, 2) == {}
    assert [x[3:] for x in prompt_lint.timed_shots(GOOD)] == [(0, 4), (4, 8), (8, 12)]


@pytest.mark.parametrize("old, new, key, says", [
    ("Image 2 is the shop: keep its layout and light.", "", "files", "Image 2 is sent and the prompt never names it"),
    ("Image 2 is the shop", "Image 3 is the shop", "files", "Image 3 is named, and the job sends 2 images"),
    ("Image 2 is the shop: keep its layout and light.", "Image 2 beside her.", "jobs", "nothing says what Image 2 is for"),
    ("4-8s:", "5-8s:", "times", "shot 2 begins at 5 s and the one before it ends at 4 s"),
    ("8-12s:", "8-10s:", "times", "the last shot ends at 10 s and the job is 12 s long"),
    ('"Right on time," he answers, warm and slow.', '"Right on time."', "speech", "nothing says who speaks it"),
    ("No music.", "", "sound", "it does not say “No music”"),
    ("Sound: the scale's tick, a clock, rain on the window. No music.\n", "", "sound", "no Sound line"),
    ("Rules: the same faces, clothes, counter and lamp in every shot.", "", "rules", "no Rules line"),
    ("visible brush strokes", "visible brush strokes, photoreal skin", "style", "it pulls a drawn look to live action"),
])
def test_what_breaks_the_guide_is_said_where_it_stands(old, new, key, says):
    assert GOOD.count(old) == 1
    got = broken(GOOD.replace(old, new), 2)
    assert key in got and has(got[key], says), got


@pytest.mark.parametrize("words, ok", [
    ('She says:\n"Come in."', True), ('"Come in," says the Baker.', True), ('The Baker (dry): "Come in."', True),
    ('The Baker turns.\n"Come in."', False)])
def test_who_speaks_is_read_from_the_lines_own_shot(words, ok):
    got = broken(f"0-4s: He says, \"Is it late?\"\n4-8s: {words}\nSound: rain. No music.\nRules: the same room.", duration=8)
    assert ("speech" not in got) == ok, got


def test_a_score_that_was_asked_for_and_words_that_are_seen_are_no_faults():
    assert "sound" not in broken(GOOD.replace("No music.", "Slow piano music."), 2, music=True)
    assert "speech" not in broken(GOOD.replace('"Right on time," he answers, warm and slow.', 'The sign reads "OPEN LATE".'), 2)


@pytest.mark.parametrize("text, times", [
    ("00:00-00:02 Shot 1, close: he drives.\nHard cut.\n00:02-00:04 Shot 2, wide.", [(0, 2), (2, 4)]),
    ("Setup (0–3 s): wide shot.\nImpact (3–10 s): he turns.\nRules: one", [(0, 3), (3, 10)]),
    ("0–5s | Wide, slow push-in.\n5–12s | Hard cut", [(0, 5), (5, 12)]),
    ("0-4s: She waits 2-3 s then goes. 4-9s: He runs.", [(0, 4), (4, 9)]),
])
def test_the_ways_a_shot_is_timed_are_read(text, times):
    assert [x[3:] for x in prompt_lint.timed_shots(text)] == times


# --------------------------------------------------------------------------- prices and quality
def test_each_quality_has_its_price_and_a_guide_adds_its_seconds():
    usd = {q: happywan.price(x.route, x.res, 10, 0)["usd"] for q, x in happywan.qualities.items()}
    assert usd == {"480p": 0.5, "720p": 1.0, "1080p": 2.0, "prime-480p": 0.68, "prime-720p": 1.4, "prime-1080p": 2.8}
    assert happywan.price("happywan", "480p", 10, 10)["usd"] == 1.0
    for q, x in happywan.qualities.items():  # one owner of the rates: the take log says the same
        assert takes.price(10, x.res, 0, x.route) == pytest.approx(usd[q])
    with pytest.raises(takes.UserError):
        takes.price(46, "480p", 0, "happywan")
    assert (takes.rates_date("happywan"), takes.model_of("happywan-prime"), takes.model_of("fal")) == \
        (happywan.rates_date, "happywan-prime", takes.DEFAULT_MODEL)


def test_a_job_is_aimed_at_happywan_and_its_quality_is_chosen(tmp_path, capsys):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=[("r002", "character")], target="seedance", route="fal-seedance", h3=None)
    assert do(p, "job", "s01", "set", "j", "--quality", "1080p") == 1 and "720p, 480p-preview" in capsys.readouterr().err
    assert do(p, "job", "s01", "set", "j", "--target", "happywan") == 0
    assert (job_of(p)["route"], happywan.quality_of(job_of(p))) == ("happywan", "480p")
    assert has(comp(p, "j")[1], "no prompt version yet")  # the other model's prompt stays with it
    assert do(p, "review", "j", "prompt", "v1", "use") == 0
    pkg, problems = comp(p, "j")
    spec = pkg["job_json"]["spec"]
    assert problems == [] and (spec["route"], spec["model"], spec["price"]["usd"]) == ("happywan", "alibaba/happywan", 0.25)
    assert (spec["inputs"]["resolution"], spec["inputs"]["aspect_ratio"], spec["inputs"]["generate_audio"]) == ("480p", "16:9", True)
    assert do(p, "job", "s01", "set", "j", "--quality", "prime-1080p") == 0
    spec = comp(p, "j")[0]["job_json"]["spec"]
    assert (spec["route"], spec["inputs"]["resolution"], spec["price"]["usd"]) == ("happywan-prime", "1080p", 1.4)
    assert job_of(p)["route"] == "happywan"  # the version is the quality's, not a second setting


def test_what_happywan_takes_and_refuses(tmp_path):
    p = build(tmp_path)
    add_job(p, "bare", clip=False, **HW)
    add_job(p, "long", clip=False, duration=46, **HW)
    add_job(p, "held", clip=False, refs=[("r002", "anchor", 2)], **HW)
    add_job(p, "all", refs=[("r002", "character"), ("r009", "voice")], **HW)
    assert held(p, "bare")["happywan"]["cannot"] == []  # words alone are enough for it
    assert has(held(p, "long")["happywan"]["cannot"], "2 to 45 seconds")
    assert has(held(p, "held")["happywan"]["cannot"], "HappyWan does not take a picture held at a set time")
    pkg = comp(p, "all")[0]
    assert [r["label"] for r in pkg["refs"] if r["role"] == "character"] == ["Image 1"] and pkg["audio"][0]["label"] == "Audio 1" and pkg["guide"]["label"] == "Video 1"
    assert pkg["job_json"]["spec"]["price"]["usd"] == 0.5  # five seconds out, five of the guide
    touch(p / "jobs/bare/job.json", json.dumps({"route": "fal-seedance", "inputs": {}}))
    assert has(held(p, "bare")["happywan"]["cannot"], "written by hand")


def test_its_prompt_is_held_to_its_own_guide_and_not_to_seedances(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=[("r002", "character")], **HW)
    got = held(p, "j")
    check = targets.prompt_check(fp.Ledger(str(p)).load(), job_of(p), comp(p, "j")[0])
    assert {"happywan-files", "happywan-sound"} <= {x["id"] for x in check["rows"]} and check["grammar"] == "HappyWan's prompt guide"
    assert got["happywan"]["prompt"] != got["seedance"]["prompt"]


def test_a_shot_told_by_its_time_is_not_left_out(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", clip=False, duration=12, **HW)
    for n, r in (("sh1", (0, 4)), ("sh2", (4, 8)), ("sh3", (8, 12))):
        assert do(p, "shot", "s01", "add", n, "--range", *r) == 0
    assert do(p, "job", "s01", "set", "j", "--shots", "sh1,sh2,sh3") == 0
    job = lambda: fp.model.World(fp, fp.Ledger(str(p)).load()).job("j")
    assert job().unsaid(GOOD) == [] and job().unsaid(GOOD.split("8-12s:")[0]) == ["shot sh3"]


# --------------------------------------------------------------------------- the paid runner, with Replicate replaced
class Replicate:
    """`requests` as the runner uses it, answering as Replicate does."""

    class RequestException(Exception):
        pass

    def __init__(self):
        self.uploads, self.sent = [], []

    def Session(self):  # noqa: N802
        return self

    def post(self, url, headers=None, json=None, files=None, timeout=None, allow_redirects=True, **_):
        if url == "https://api.replicate.com/v1/files":
            self.uploads.append(files["content"][0])
            return Answer({"urls": {"get": f"https://api.replicate.com/v1/files/f{len(self.uploads)}"}}, status=201)
        self.sent.append((url, json))
        return Answer({"id": "p1", "status": "starting", "urls": {"get": "https://api.replicate.com/v1/predictions/p1"}}, status=201)

    def get(self, url, headers=None, timeout=None, stream=False, allow_redirects=True):
        return Answer(data=b"the take") if url == VIDEO else Answer({"id": "p1", "status": "succeeded", "output": VIDEO})


@pytest.mark.parametrize("quality, refs", [("480p", [("r002", "character")]), ("prime-720p", [])])
def test_a_take_goes_to_replicate_once_and_is_registered(tmp_path, monkeypatch, quality, refs):
    p = build(tmp_path)
    add_job(p, "j", clip=False, refs=refs, quality=quality, **HW)
    jd = p / "jobs/j"
    touch(jd / "prompt.txt", "@image1 is the woman. She opens a door. No music.\n" if refs else "A door opens. No music.\n")
    led = load(p)
    led["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["sha1"] = fp.file_sha1(jd / "prompt.txt")
    save(p, led)
    assert do(p, "package", "j", "--write") == 0
    spec = importlib.util.spec_from_file_location("happywan_live", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    net = Replicate()
    monkeypatch.setitem(sys.modules, "requests", net)
    monkeypatch.delitem(sys.modules, "fp", raising=False)
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test")  # read before any key file
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    monkeypatch.setattr(mod, "probe", lambda f: {"streams": [{"codec_type": "video", "codec_name": "png", "width": 640,
                                                              "height": 640, "r_frame_rate": "24/1"}], "format": {"duration": "5"}})
    job = json.loads((jd / "job.json").read_text(encoding="utf-8"))
    mark = fp.run_mark(jd, job["route"], job, {k: (f, fp.file_sha1(f)) for k, f in fp.job_json_files(jd, job).items()})

    def go(*args):
        monkeypatch.setattr(sys, "argv", ["seedance_http.py", str(jd), *args])
        try:
            mod.main()
        except SystemExit as e:
            return str(e.code or "")
        return ""

    assert go() == "" and net.sent == net.uploads == []  # the check sends nothing
    assert go("--go", "--confirmed=" + json.dumps({"usd": job["price"]["usd"], "mark": mark})) == ""
    (url, body), = net.sent
    route, res = happywan.qualities[quality].route, happywan.qualities[quality].res
    assert url == f"https://api.replicate.com/v1/models/{happywan.ways[route].model}/predictions"
    sent = body["input"]
    assert (sent["resolution"], sent["duration"], sent["generate_audio"]) == (res, 5, True)
    if refs:
        assert sent["prompt"].startswith("Image 1 is the woman.") and sent["task_type"] == "reference"
        assert sent["reference_images"] == ["https://api.replicate.com/v1/files/f1"] and len(net.uploads) == 1
    else:
        assert sent["task_type"] == "auto" and not any(k.startswith("reference") for k in sent)
    take = job_of(p)["takes"][0]
    assert (take["target"], take["request_id"], take["usd"]) == ("happywan", "p1", job["price"]["usd"])


# --------------------------------------------------------------------------- the desk
@pytest.fixture
def desk(tmp_path, monkeypatch):
    import test_film_desk_runs as tr
    p = build(tmp_path / "projects")
    add_job(p, "j", clip=False, refs=[("r002", "character")], **HW)
    assert do(p, "package", "j", "--write") == 0
    assert takes.main(["log", str(p), "cap", "--job", "j", "--usd", "5"]) == 0
    monkeypatch.setenv("FAKE_RUNNER_SECONDS", "0.1")
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    mgr = tr.runs.RunManager(tmp_path / "projects", [sys.executable, str(tr.FAKE)], tr.TOOLS)
    yield SimpleNamespace(p=p, mgr=mgr, until=tr.until, runs=tr.runs)
    tr.until(lambda: not mgr.busy(), timeout=30)
    mgr.shutdown()


def test_the_desk_starts_a_happywan_take_and_logs_it_at_its_own_rates(desk):
    f = desk.mgr.check_facts("alpha", "j")
    assert (f["route"], f["usd"], f["upload_count"]) == ("happywan", 0.25, 0)  # its check uploads nothing
    r = desk.mgr.prepare("alpha", "j", f["mark"])
    assert r["ok"], r
    desk.mgr.start("alpha", r["quote"]["id"], r["quote"]["usd"], "test", None)
    desk.until(lambda: not desk.mgr.busy(), timeout=30)
    assert job_of(desk.p)["takes"][0]["target"] == "happywan"
    entry = [json.loads(x) for x in (desk.p / "takes/log.jsonl").read_text(encoding="utf-8").splitlines()][-1]
    assert (entry["route"], entry["model"], entry["usd"]) == ("happywan", "happywan", 0.25)


def test_a_missing_key_is_said_beside_start_and_nothing_starts(desk, monkeypatch, tmp_path):
    provider = desk.runs.sends_.ROUTES["happywan"].provider
    monkeypatch.setattr(provider, "key_file", tmp_path / "replicate_token.txt")
    desk.mgr.runner = "live"
    said = "Replicate's key is missing, and nothing starts without it: put it in pipelines/film/tools/replicate_token.txt"
    f = desk.mgr.check_facts("alpha", "j")
    assert f["notices"][0] == said
    r = desk.mgr.prepare("alpha", "j", f["mark"])
    assert (r["ok"], r["stage"], r["lines"]) == (False, "dry", [said])
    touch(tmp_path / "replicate_token.txt", "not a real key")
    assert said not in desk.mgr.check_facts("alpha", "j")["notices"]


def test_another_models_file_is_never_started_as_happywan(desk):
    spec = json.loads((desk.p / "jobs/j/job.json").read_text(encoding="utf-8"))
    touch(desk.p / "jobs/j/job.json", json.dumps({**spec, "route": "fal-seedance"}))
    with pytest.raises(desk.runs.RunError):
        desk.mgr._job(desk.p, "j")


@pytest.mark.parametrize("was", PAID)
@pytest.mark.parametrize("now", PAID)
def test_a_run_moved_to_another_paid_model_can_start_there(desk, was, now):
    """The job.json of the model it had is written again when the run is opened; until then nothing is said to stand in its way."""
    for t in (was, now):
        if job_of(desk.p)["target"] != t:
            assert do(desk.p, "job", "s01", "set", "j", "--target", t) == 0
        if not job_of(desk.p)["prompt"]["current"]:  # each model has a prompt of its own
            assert do(desk.p, "review", "j", "prompt", "v1", "use") == 0
        if t == was:
            assert do(desk.p, "package", "j", "--write") == 0
    L = fp.Ledger(str(desk.p)).load()
    assert desk.mgr.run_view(desk.p.resolve(), L, job_of(desk.p)) == {"kind": "paid", "route": PAID[now].route, "why_not": None}
    r = desk.mgr.prepare("alpha", "j")
    assert r["ok"] and json.loads((desk.p / "jobs/j/job.json").read_text(encoding="utf-8"))["route"] == PAID[now].route, r


def test_a_shots_acting_is_in_its_brief_and_a_pause_the_prompt_forgets_is_said(tmp_path, capsys):
    p = build(tmp_path)
    add_job(p, "j", clip=False, duration=5, **HW)
    assert do(p, "shot", "s01", "add", "sh1", "--range", "0", "5", "--want", "To be asked to stay", "--turn", "Her smile goes",
              "--reaction", "His hands stop", "--pause", "1.5 s after the clasp shuts") == 0
    assert do(p, "job", "s01", "set", "j", "--shots", "sh1") == 0
    capsys.readouterr()
    assert do(p, "brief", "j") == 0
    said = capsys.readouterr().out
    assert all(x in said for x in ("Want: To be asked to stay", "What changes: Her smile goes", "Reaction: His hands stop", "1.5 s after the clasp shuts"))
    assert "every pause, at its place and with its length" in said
    job = lambda: fp.model.World(fp, fp.Ledger(str(p)).load()).job("j")
    assert job().unsaid("0-5s: She looks up.") == ["the pause of shot sh1"]
    assert job().unsaid("0-5s: She looks up. For 1.5 seconds neither moves.") == [] == job().unsaid("0-5s: A 1.5 second pause.")
    rows = lambda text: {r["id"]: r["state"] for r in targets.prompt_check(fp.Ledger(str(p)).load(), job_of(p), comp(p, "j")[0], text)["rows"]}
    assert rows("0-5s: She stands still for 1.5 seconds, then turns.")["dead-time"] == "ok"
    assert do(p, "shot", "s01", "set", "sh1", "--pause", "") == 0
    assert rows("0-5s: She stands still for 1.5 seconds, then turns.")["dead-time"] == "broken"
