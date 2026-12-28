"""MAGI-2 over fal: its price, its prompt check, the job that is aimed at it, and the paid runner from --go to the ledger with its
network replaced. Nothing leaves this PC, and no key file is read."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from test_seedance_http import RUNNER, VIDEO, Answer, do, job_of  # noqa: E402
from test_targets import add_job, build, comp, fp, has, held, load, png, save, targets, touch  # noqa: E402

from film_production import guide_lint, prompt_lint, takes  # noqa: E402
from film_production.core.magi import MODEL as magi  # noqa: E402

MG = dict(target="magi", route="fal-magi", h3=None)
GOOD = """Image 1 is the Baker: keep her face, silver bob and white apron. Image 2 is the shop: keep its layout and light; take nothing else from it.

A 12-second animated film: a baker weighs a parcel and finds that it ticks. Three shots, joined by hard cuts.

Shot 1 | 0-4 seconds | The scale
Wide shot from the door, slow push-in. The Baker, left of the counter, sets the parcel on the scale.
Shot 2 | 4-8 seconds | The tick
Hard cut to a close-up of the Baker. Her lips part. The Baker says, low and dry, to the courier: "Your parcel is ticking."
Shot 3 | 8-12 seconds | The courier
Hard cut to a medium shot of the courier. One corner of his mouth rises. "Right on time," he answers, warm and slow.

Look: hand-painted animation with visible brush strokes, amber lamp light from the left.
Sound: the scale's tick, a clock, rain on the window. No music.
Locks: the same faces, clothes, counter and lamp in every shot; the Baker stays on the left.
"""


def broken(text, *sent, duration=12) -> dict:
    return {r["id"].removeprefix("magi-"): [x["says"] for x in r["hits"]]
            for r in guide_lint.rows("magi", text, *sent, duration=duration) if r["state"] == "broken"}


# --------------------------------------------------------------------------- the prompt check
def test_a_prompt_written_by_the_guide_has_nothing_to_mend():
    assert broken(GOOD, 2) == {}
    assert [x[3:] for x in prompt_lint.timed_shots(GOOD)] == [(0, 4), (4, 8), (8, 12)]


def test_the_form_its_guide_shows_is_the_form_the_check_reads():
    shown = (REPO / magi.guide).read_text(encoding="utf-8").split("```")[1]
    assert [x[3:] for x in prompt_lint.timed_shots(shown)] == [(0, 4), (4, 9)]


@pytest.mark.parametrize("old, new, key, says", [
    ("Image 2 is the shop: keep its layout and light; take nothing else from it.", "", "files", "Image 2 is sent and the prompt never names it"),
    ("4-8 seconds", "5-8 seconds", "times", "shot 2 begins at 5 s and the one before it ends at 4 s"),
    ("8-12 seconds", "8-10 seconds", "times", "the last shot ends at 10 s and the take is 12 s long"),
    (" No music.", "", "sound", "it does not say “No music”"),
    ("Locks: the same faces, clothes, counter and lamp in every shot; the Baker stays on the left.", "", "rules", "no Locks line"),
])
def test_what_breaks_the_guide_is_said(old, new, key, says):
    assert GOOD.count(old) == 1
    got = broken(GOOD.replace(old, new), 2)
    assert key in got and has(got[key], says), got


def test_a_prompt_longer_than_fal_takes_is_said():
    assert has(broken(GOOD + "x" * 15000, 2)["length"], "it is refused")


# --------------------------------------------------------------------------- the job
def test_a_job_is_aimed_at_magi_and_only_the_seconds_made_cost(tmp_path, capsys):
    p = build(tmp_path)
    add_job(p, "j", refs=[("r002", "character"), ("r009", "voice")], target="seedance", route="fal-seedance", h3=None)
    assert do(p, "job", "s01", "set", "j", "--target", "magi") == 0
    assert do(p, "job", "s01", "set", "j", "--quality", "720p") == 1 and "1080p" in capsys.readouterr().err
    assert do(p, "review", "j", "prompt", "v1", "use") == 0
    pkg, problems = comp(p, "j")
    spec = pkg["job_json"]["spec"]
    assert problems == [] and (spec["route"], spec["model"], spec["inputs"]["resolution"]) == ("fal-magi", "sand-ai/magi-2", "1080p")
    assert {k: spec["price"][k] for k in ("billed_seconds", "rate_per_s", "usd")} == {"billed_seconds": 5, "rate_per_s": 0.1, "usd": 0.5}  # its guide clip costs nothing
    assert [r["label"] for r in pkg["refs"] if r["role"] == "character"] == ["Image 1"] and pkg["guide"]["label"] == "Video 1"
    assert takes.price(5, "1080p", 5, "fal-magi") == 0.5 and takes.asked(spec)["guide"] == 0
    assert (takes.model_of("fal-magi"), takes.LOG_ROUTE["fal-magi"], takes.rates_date("fal-magi")) == ("magi-2", "fal-magi", magi.rates_date)


def test_what_magi_takes_and_refuses(tmp_path):
    p = build(tmp_path)
    add_job(p, "bare", clip=False, **MG)
    add_job(p, "long", clip=False, duration=31, **MG)
    add_job(p, "many", clip=False, refs=[("r002", "character")] * 11, **MG)
    assert held(p, "bare")["magi"]["cannot"] == []  # words alone are enough for it
    assert has(held(p, "long")["magi"]["cannot"], "a MAGI-2 take is 4 to 30 seconds") or has(held(p, "long")["magi"]["cannot"], "A MAGI-2 take is 4 to 30 seconds")
    assert has(held(p, "many")["magi"]["cannot"], "MAGI-2 takes at most 10 pictures: this take has 11")


# --------------------------------------------------------------------------- the paid runner, with fal replaced
class Fal:
    """`requests` as the runner uses it, answering as fal does."""

    class RequestException(Exception):
        pass

    def __init__(self):
        self.uploads, self.sent, self.asked = [], [], []

    def Session(self):  # noqa: N802
        return self

    def post(self, url, headers=None, json=None, data=None, timeout=None, allow_redirects=True):
        if "auth/token" in url:
            return Answer({"token": "t", "token_type": "Bearer"})
        if url.endswith("/files/upload"):
            self.uploads.append(headers["X-Fal-File-Name"])
            return Answer({"access_url": f"https://cdn.test/{len(self.uploads)}/{headers['X-Fal-File-Name']}"})
        self.sent.append((url, json))
        return Answer({"request_id": "m1", "status": "IN_QUEUE"})

    def get(self, url, headers=None, timeout=None, stream=False, allow_redirects=True):
        if url == VIDEO:
            return Answer(data=b"the take")
        self.asked.append(url)
        return Answer({"status": "COMPLETED"} if url.endswith("/status") else {"video": {"url": VIDEO}, "seed": 7})


def runner(monkeypatch, net, width=640, seconds="3"):
    spec = importlib.util.spec_from_file_location("magi_live", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setitem(sys.modules, "requests", net)
    monkeypatch.delitem(sys.modules, "fp", raising=False)
    monkeypatch.setenv("FAL_KEY", "test")  # read before any key file
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    monkeypatch.setattr(mod, "probe", lambda f: {"streams": [{"codec_type": "video", "codec_name": "png", "width": width, "height": 640,
                                                              "r_frame_rate": "24/1"}], "format": {"duration": seconds}})
    return mod


def ready(tmp_path, words, **job):
    p = build(tmp_path)
    add_job(p, "j", **job, **MG)
    jd = p / "jobs/j"
    touch(jd / "prompt.txt", words)
    led = load(p)
    led["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["sha1"] = fp.file_sha1(jd / "prompt.txt")
    save(p, led)
    assert do(p, "package", "j", "--write") == 0
    return p, jd


def go(mod, monkeypatch, jd, *args):
    monkeypatch.setattr(sys, "argv", ["seedance_http.py", str(jd), *args])
    try:
        mod.main()
    except SystemExit as e:
        return str(e.code or "")
    return ""


@pytest.mark.parametrize("files", [True, False])
def test_a_take_goes_to_fal_once_as_it_was_written_and_is_registered(tmp_path, monkeypatch, files):
    words = "@image1 is the woman. Video 1 is the camera's path. She opens a door. No music.\n" if files else "A door opens. No music.\n"
    p, jd = ready(tmp_path, words, clip=files, refs=[("r002", "character")] if files else [])
    net = Fal()
    mod = runner(monkeypatch, net)  # the guide clip is 3 s long, the take 5
    job = json.loads((jd / "job.json").read_text(encoding="utf-8"))
    mark = fp.run_mark(jd, job["route"], job, {k: (f, fp.file_sha1(f)) for k, f in fp.job_json_files(jd, job).items()})
    assert go(mod, monkeypatch, jd) == "" and net.sent == net.uploads == []  # the check sends nothing
    assert go(mod, monkeypatch, jd, "--go", "--confirmed=" + json.dumps({"usd": job["price"]["usd"], "mark": mark})) == ""
    (url, body), = net.sent
    assert url == f"https://queue.fal.run/sand-ai/magi-2/{'reference' if files else 'text'}-to-video"
    want = {"duration": 5, "aspect_ratio": "16:9", "generate_audio": True, "enable_prompt_expansion": False}
    assert {k: body[k] for k in want} == want and "resolution" not in body
    if files:
        assert body["prompt"].startswith("Image 1 is the woman.") and len(net.uploads) == 2
        assert [len(body[f"reference_{k}_urls"]) for k in ("image", "video")] == [1, 1] and "reference_audio_urls" not in body
    else:
        assert body["prompt"] == "A door opens. No music." and not any(k.startswith("reference") for k in body)
    assert net.asked == ["https://queue.fal.run/sand-ai/magi-2/requests/m1/status", "https://queue.fal.run/sand-ai/magi-2/requests/m1"]
    take = job_of(p)["takes"][0]
    assert (take["target"], take["request_id"], take["usd"]) == ("magi", "m1", 0.5)


def test_a_picture_too_large_for_it_is_refused_before_anything_is_sent(tmp_path, monkeypatch):
    _, jd = ready(tmp_path, "Image 1 is the woman. No music.\n", clip=False, refs=[("r002", "character")])
    net = Fal()
    said = go(runner(monkeypatch, net, width=30000), monkeypatch, jd, "--go")
    assert "sides 16-10000 px" in said and "16 megapixels" in said and net.sent == net.uploads == []
