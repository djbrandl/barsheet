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
from test_targets import SD, add_job, build, do, fp, job_of, load, png, save, touch  # noqa: E402

RUNNER = REPO / "pipelines" / "film" / "tools" / "seedance_http.py"
VIDEO = "https://cdn.test/out.mp4"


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
    add_job(p, "j", clip=False, refs=[("r002", "character")], **SD)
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
    picture = next(iter(fp.job_json_files(jd, json.loads((jd / "job.json").read_text(encoding="utf-8")))["image"]))

    def confirmed(usd=None, **other) -> str:
        price = json.loads((jd / "job.json").read_text(encoding="utf-8"))["price"]["usd"]
        files = {"job.json": jd / "job.json", "prompt": jd / "prompt.txt", "image 1": picture}
        return "--confirmed=" + json.dumps({"usd": price if usd is None else usd,
                                            "files": {**{k: fp.file_sha1(f) for k, f in files.items()}, **other}})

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
    assert said.startswith("NOT SENT: the job changed after its price was confirmed (image 1, job.json, prompt)")
    assert "Nothing was uploaded or billed" in said and live.net.uploads == live.net.sent == []
    assert not list(live.jd.glob("take_*"))


@pytest.mark.parametrize("other", [{"prompt": "0" * 40}, {"image 1": None}, {"video 1": "0" * 40}])
def test_each_file_is_held_to_the_one_that_was_confirmed(live, other):
    assert live.go("--go", live.confirmed(**other)).startswith(f"NOT SENT: the job changed after its price was confirmed ({next(iter(other))})")
    assert live.net.uploads == live.net.sent == []


def test_another_price_than_the_one_confirmed_is_not_sent(live):
    assert live.go("--go", live.confirmed(usd=2.84)) == (
        "NOT SENT: this take costs $2.36 and $2.84 was confirmed. Nothing was uploaded or billed. Prepare the take again.")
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


@pytest.mark.parametrize("text", ["", "{}", "[]", '{"usd": "x", "files": {}}', '{"usd": 1, "files": 3}', '{"usd": 1e999, "files": {}}'])
def test_a_confirmation_that_does_not_read_sends_nothing(live, text):
    assert live.go("--go", "--confirmed=" + text) == "2" and live.net.sent == []


def test_each_route_makes_the_model_the_ledger_names(live):
    models = {"seedance-2.5": "seedance", "kwaivgi/kling-v4.0": "kling"}
    assert fp.ROUTE_MODELS == {name: models[r.model] for name, r in live.mod.ROUTES.items()}
