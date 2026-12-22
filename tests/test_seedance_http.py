"""The paid runner (pipelines/film/tools/seedance_http.py) from --go to the ledger, with its network replaced: `requests` is a
stand-in that answers as fal does and records what it was sent. Nothing leaves this PC, and no key file is read."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from test_targets import add_job, build, fp, load, png, save, touch  # noqa: E402

RUNNER = REPO / "pipelines" / "film" / "tools" / "seedance_http.py"
VIDEO = "https://cdn.test/out.mp4"
SD = dict(target="seedance", route="fal-seedance", h3=None, clip=False, refs=[("r002", "character")])


def do(p: Path, *argv) -> int:
    return fp.main([argv[0], str(p), *map(str, argv[1:])]) or 0


def job_of(p: Path, jid: str = "j") -> dict:
    return next(j for j in load(p)["scenes"][0]["jobs"] if j["id"] == jid)


def stale(p: Path) -> list[str]:
    return [x["text"] for x in fp.affected(fp.Ledger(str(p)).load()) if x["kind"] == "stale-take"]


def send(p: Path, n: int, rid: str, **sent) -> Path:
    """What the paid runner leaves when it has sent the job as it is now: take_N.json with its record. The video's path."""
    jd = p / "jobs/j"
    spec, pkg = json.loads((jd / "job.json").read_text(encoding="utf-8")), jd / "package.json"
    files = {k: (f, fp.file_sha1(f)) for k, f in fp.job_json_files(jd, spec).items()}
    kept = {"sent": fp.sent_record(jd, spec, files, pkg.read_bytes() if pkg.is_file() else None)} | sent
    touch(jd / f"take_{n}.json", json.dumps({"route": "fal-seedance", "prediction_id": rid, **kept}))
    return touch(jd / f"take_{n}.mp4", rid)


class Answer:
    def __init__(self, body=None, data=b"", status=200):
        self.status_code, self.body, self.data, self.text = status, body, data, json.dumps(body)

    def json(self):
        return self.body

    def raise_for_status(self):
        pass

    def iter_content(self, _):
        yield self.data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


class Net:
    """`requests` as the runner uses it. meanwhile(): called once the paid request is in."""

    class RequestException(Exception):
        pass

    def __init__(self):
        self.uploads, self.sent, self.meanwhile, self.down = [], [], lambda: None, False

    def Session(self):  # noqa: N802
        return self

    def post(self, url, headers=None, json=None, data=None, timeout=None):
        if "auth/token" in url:
            return Answer({"token": "t", "token_type": "Bearer"})
        if url.endswith("/files/upload"):
            self.uploads.append(data.read())
            return Answer({"access_url": f"https://cdn.test/{len(self.uploads)}/{headers['X-Fal-File-Name']}"})
        assert url.startswith("https://queue.fal.run/bytedance/seedance-2.5"), url
        self.sent.append(json)
        self.meanwhile()
        q = f"https://queue.fal.run/x/requests/r{len(self.sent)}"
        return Answer({"request_id": f"r{len(self.sent)}", "status_url": q + "/status", "response_url": q})

    def get(self, url, headers=None, timeout=None, stream=False):
        if url == VIDEO:
            return Answer(data=b"the take")
        if url.endswith("/status"):
            return Answer({"status": "COMPLETED"}) if not self.down else Answer({}, status=404)
        return Answer({"video": {"url": VIDEO}})


@pytest.fixture
def live(tmp_path, monkeypatch):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    jd = p / "jobs/j"
    touch(jd / "prompt.txt", "The woman of image_1 opens a door.\n")
    led = load(p)
    led["scenes"][0]["jobs"][0]["prompt"]["versions"][0]["sha1"] = fp.file_sha1(jd / "prompt.txt")
    save(p, led)
    assert do(p, "package", "j", "--write") == 0
    spec = importlib.util.spec_from_file_location("seedance_http_live", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    net = Net()
    monkeypatch.setitem(sys.modules, "requests", net)
    monkeypatch.setenv("FAL_KEY", "test")  # read before any key file
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    monkeypatch.setattr(mod, "probe", lambda f: {"streams": [{"codec_type": "video", "codec_name": "png", "width": 640,
                                                              "height": 640, "r_frame_rate": "24/1"}],
                                                 "format": {"duration": "5"}})
    sends = lambda: json.loads((jd / "job.json").read_text(encoding="utf-8"))
    picture = fp.job_json_files(jd, sends())["image 1"]

    def confirmed(usd=None, **other) -> str:
        spec = sends()
        mark = fp.run_mark(jd, spec["route"], spec, {k: (f, fp.file_sha1(f)) for k, f in fp.job_json_files(jd, spec).items()})
        return "--confirmed=" + json.dumps({"usd": spec["price"]["usd"] if usd is None else usd, "mark": {**mark, **other}})

    def go(*args) -> str:
        """How the run ended: "" or what it refused with."""
        monkeypatch.setattr(sys, "argv", ["seedance_http.py", str(jd), "--lint-override", "a test", *args])
        try:
            mod.main()
        except SystemExit as e:
            return str(e.code)
        return ""

    def change() -> None:
        """The director works on: another prompt, picture and length, and the package written again."""
        touch(jd / "prompt2.txt", "The woman of image_1 closes a door.\n")
        touch(picture, png(65, 65))
        assert do(p, "art", "j", "prompt", "add", jd / "prompt2.txt") == 0
        assert do(p, "job", "s01", "set", "j", "--duration", "6") == 0
        assert do(p, "package", "j", "--write") == 0

    return SimpleNamespace(p=p, jd=jd, mod=mod, net=net, picture=picture, confirmed=confirmed, go=go, change=change)


def test_what_was_confirmed_is_sent_once_and_the_take_is_made_with_it_whatever_changes_meanwhile(live):
    words, picture = (live.jd / "prompt.txt").read_bytes(), live.picture.read_bytes()
    live.net.meanwhile = live.change
    assert live.go("--go", live.confirmed()) == ""
    assert live.net.uploads == [picture] and len(live.net.sent) == 1
    assert (live.net.sent[0]["prompt"], live.net.sent[0]["duration"]) == (words.decode().strip(), "5")
    take = job_of(live.p)["takes"][0]
    assert (take["target"], take["grade"], take["request_id"]) == ("seedance", "draft", "r1")
    made = take["made_with"]
    assert (made["prompt"], made["duration_s"]) == ({"v": "v1", "sha1": hashlib.sha1(words).hexdigest()}, 5)
    assert made["refs"] == [{"id": "r002", "sha1": hashlib.sha1(picture).hexdigest(), "role": "character"}]
    rec = json.loads((live.jd / "take_1.json").read_text(encoding="utf-8"))
    assert list(rec["local_files"]) == ["../../" + live.picture.relative_to(live.p).as_posix()]  # the job's file, not the copy


def test_a_take_fetched_later_is_made_with_what_its_request_sent(live):
    live.net.down = True
    assert "resume with --resume r1" in live.go("--go", live.confirmed())
    assert job_of(live.p)["takes"] == []
    live.change()
    live.net.down = False
    assert live.go("--resume", "r1") == "" and len(live.net.sent) == 1
    made = job_of(live.p)["takes"][0]["made_with"]
    assert (made["prompt"]["v"], made["duration_s"]) == ("v1", 5)


def test_a_job_changed_after_its_price_was_confirmed_is_not_sent(live):
    was = live.confirmed()
    live.change()
    said = live.go("--go", was)
    assert said.startswith("NOT SENT: the job changed after its price was confirmed (image 1, ")
    assert "the prompt, the run's settings)" in said and "Nothing was uploaded or billed" in said and live.net.uploads == live.net.sent == []
    assert not list(live.jd.glob("take_*"))


@pytest.mark.parametrize("other", [{"the prompt": "0" * 40}, {"the run's settings": None}, {"video 1, clip.mp4": "0" * 40}])
def test_each_file_is_held_to_the_one_that_was_confirmed(live, other):
    assert live.go("--go", live.confirmed(**other)).startswith(f"NOT SENT: the job changed after its price was confirmed ({next(iter(other))})")
    assert live.net.uploads == live.net.sent == []


def test_another_price_than_the_one_confirmed_is_not_sent(live):
    assert live.go("--go", live.confirmed(usd=2.84)) == (
        "NOT SENT: this take costs $2.36 and $2.84 was confirmed. Nothing was uploaded or billed. Start the take again.")
    assert live.net.uploads == live.net.sent == []


def test_a_change_between_the_check_and_the_upload_is_not_what_is_sent(live, monkeypatch):
    picture, real = live.picture.read_bytes(), live.mod.preflight

    def checked(*a):
        out = real(*a)
        live.change()
        return out

    monkeypatch.setattr(live.mod, "preflight", checked)
    monkeypatch.setattr(live.mod, "ledger_gate", lambda *a: (True, "gate"))  # it reads the job as it is by now, and refuses
    assert live.go("--go", live.confirmed()) == ""
    assert live.net.uploads == [picture] and live.net.sent[0]["duration"] == "5"
    assert job_of(live.p)["takes"][0]["made_with"]["duration_s"] == 5


@pytest.mark.parametrize("text", ["", "{}", "[]", '{"usd": "x", "mark": {}}', '{"usd": 1, "mark": 3}', '{"usd": 1e999, "mark": {}}'])
def test_a_confirmation_that_does_not_read_sends_nothing(live, text):
    assert live.go("--go", "--confirmed=" + text) == "2" and live.net.sent == []



# --------------------------------------------------------------------------- the record, whoever registers the take
def test_a_take_is_made_with_its_own_requests_record_and_not_the_job_as_it_is_when_it_arrives(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    assert do(p, "package", "j", "--write") == 0
    one = send(p, 1, "a")
    assert do(p, "job", "s01", "set", "j", "--duration", "6") == 0 and do(p, "package", "j", "--write") == 0
    two, none = send(p, 2, "b"), send(p, 3, "c", sent=None)
    assert do(p, "job", "s01", "grade", "j", "final") == 0
    assert do(p, "job", "s01", "set", "j", "--target", "h3", "--h3-mode", "ref2v") == 0
    for f, rid in ((two, "b"), (one, "a"), (none, "c")):
        assert do(p, "take", "j", "add", f, "--request-id", rid) == 0
    assert do(p, "take", "j", "add", touch(p / "out/by_hand.mp4", b"4"), "--request-id", "d") == 0
    takes = job_of(p)["takes"]
    assert [(t["made_with"] or {}).get("duration_s") for t in takes[:3]] == [6, 5, None]
    assert [(t["target"], t["grade"]) for t in takes[:3]] == [("seedance", "draft"), ("seedance", "draft"), ("seedance", "final")]


def test_a_paid_take_with_no_record_is_made_with_nothing_known(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    assert do(p, "package", "j", "--write") == 0  # a package.json beside it is the job's, not the take's
    assert do(p, "take", "j", "add", touch(p / "jobs/j/take_1.mp4", b"1")) == 0
    f = touch(p / "jobs/j/take_2.mp4", b"2")
    assert "registered" in fp.record_take(p / "jobs/j", f, usd=1, request_id="x", route="fal-seedance")
    assert [t["made_with"] for t in job_of(p)["takes"]] == [None, None]


def test_a_take_of_a_hand_written_job_json_is_held_to_that_file(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", **{**SD, "refs": []})
    touch(p / "jobs/j/hero.png", png(64, 64))
    spec = {"route": "fal-seedance", "inputs": {"prompt_file": "prompt.txt", "duration": 12, "reference_images": ["hero.png"]}}
    touch(p / "jobs/j/job.json", json.dumps(spec))
    assert do(p, "take", "j", "add", send(p, 1, "a"), "--request-id", "a") == 0
    made = job_of(p)["takes"][0]["made_with"]
    assert (made["sent"], made["duration_s"], made["refs"][0]["id"]) == ("hand", 12, "jobs/j/hero.png")
    assert stale(p) == []  # the job's own fields say 5 s and no picture: they were not sent
    touch(p / "jobs/j/job.json", json.dumps({**spec, "inputs": {**spec["inputs"], "duration": 8}}))
    assert stale(p) == ["take 1 of j was made at 12 s; the job is 8 s now"]


def test_the_record_of_a_run_holds_the_bytes_sent_whatever_the_package_beside_it_says(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    jd = p / "jobs/j"
    assert do(p, "package", "j", "--write") == 0
    spec, pkg = json.loads((jd / "job.json").read_text(encoding="utf-8")), (jd / "package.json").read_bytes()
    files = {k: (f, "f" * 40) for k, f in fp.job_json_files(jd, spec).items()}
    got = fp.sent_record(jd, spec, files, pkg)["made_with"]
    assert got["prompt"] == {"v": "jobs/j/prompt.txt", "sha1": "f" * 40}  # no version the ledger holds has these bytes
    assert got["refs"] == [{"id": "r002", "sha1": "f" * 40, "role": "character"}]
    assert fp.sent_record(jd, {**spec, "name": "other"}, files, pkg)["made_with"]["package_sha1"] is None  # another job.json's
    assert fp.sent_record(jd, {}, files, pkg) is None and fp.sent_record(tmp_path, spec, files, pkg) is None
    for bad in ({}, {"sent": 1}, {"sent": {"made_with": {"prompt": {}, "refs": [1], "segments": [], "sent": "job"}}}):
        assert fp.sent_of(bad) == (None, None)
