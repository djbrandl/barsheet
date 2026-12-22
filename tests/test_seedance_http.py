"""The paid runner (pipelines/film/tools/seedance_http.py) from --go to the ledger, with its network replaced: `requests` is a
stand-in that answers as fal does and records what it was sent. Nothing leaves this PC, and no key file is read."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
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
    """`requests` as the runner uses it. uploading(): called before a file is opened for its upload; meanwhile(): once
    the paid request is in; answer: what it gets instead of its id (an Answer, or an exception that is raised)."""

    class RequestException(Exception):
        pass

    def __init__(self):
        self.uploads, self.sent, self.meanwhile, self.down = [], [], lambda: None, False
        self.uploading, self.answer, self.fetched = lambda: None, None, []

    def Session(self):  # noqa: N802
        return self

    def post(self, url, headers=None, json=None, data=None, timeout=None):
        if "auth/token" in url:
            self.uploading()
            return Answer({"token": "t", "token_type": "Bearer"})
        if url.endswith("/files/upload"):
            self.uploads.append(data.read())
            return Answer({"access_url": f"https://cdn.test/{len(self.uploads)}/{headers['X-Fal-File-Name']}"})
        assert url.startswith("https://queue.fal.run/bytedance/seedance-2.5"), url
        self.sent.append(json)
        self.meanwhile()
        if isinstance(self.answer, BaseException):
            raise self.answer
        if self.answer:
            return self.answer
        q = f"https://queue.fal.run/x/requests/r{len(self.sent)}"
        return Answer({"request_id": f"r{len(self.sent)}", "status_url": q + "/status", "response_url": q})

    def get(self, url, headers=None, timeout=None, stream=False):
        if url == VIDEO:
            return Answer(data=b"the take")
        self.fetched.append(url)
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
    for n, r in (("sh1", (0, 2)), ("sh2", (2, 5))):
        assert do(live.p, "shot", "s01", "add", n, "--range", *r) == 0
    assert do(live.p, "job", "s01", "set", "j", "--shots", "sh1,sh2") == 0

    def change():
        live.change()
        assert do(live.p, "shot", "s01", "set", "sh1", "--range", 5, 9) == 0

    live.net.meanwhile = change
    assert live.go("--go", live.confirmed()) == ""
    assert live.net.uploads == [picture] and len(live.net.sent) == 1
    assert (live.net.sent[0]["prompt"], live.net.sent[0]["duration"]) == (words.decode().strip(), "5")
    take = job_of(live.p)["takes"][0]
    assert (take["target"], take["grade"], take["request_id"]) == ("seedance", "draft", "r1")
    made = take["made_with"]
    assert (made["prompt"], made["duration_s"]) == ({"v": "v1", "sha1": hashlib.sha1(words).hexdigest()}, 5)
    assert made["refs"] == [{"id": "r002", "sha1": hashlib.sha1(picture).hexdigest(), "role": "character"}]
    assert made["shots"] == [{"id": "sh1", "length_s": 2}, {"id": "sh2", "length_s": 3}]  # as they were when it was sent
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


def test_the_free_check_uploads_the_bytes_it_hashed_and_the_paid_request_never_carries_others(live):
    shown = live.picture.read_bytes()
    live.net.uploading = lambda: touch(live.picture, png(65, 65))  # another picture lands on the path during the upload
    assert live.go() == "" and live.net.uploads == [shown] and live.net.sent == []
    touch(live.picture, shown)
    assert live.go("--go", live.confirmed()) == ""
    [url] = live.net.sent[0]["image_urls"]
    assert live.net.uploads[int(url.split("/")[3]) - 1] == shown and len(live.net.uploads) == 1  # the check's upload is reused


def test_a_prompt_outside_the_world_is_not_read_or_sent(live, tmp_path):
    """job.json can come out of an archive: the runner itself refuses, for the check and for the take."""
    private = touch(tmp_path / "elsewhere/private.txt", "Nobody else reads this.\n")
    jf, told = live.jd / "job.json", live.confirmed()
    whole = jf.read_text(encoding="utf-8")
    for named in (str(private), os.path.relpath(private, live.jd)):
        spec = json.loads(whole)
        spec["inputs"]["prompt_file"] = named
        jf.write_text(json.dumps(spec), encoding="utf-8")
        for args in ((), ("--go", told), ("--go", live.confirmed())):
            assert live.go(*args) == "NOT READY: the prompt that job.json names lies outside this world. Nothing was read or sent."
    assert live.net.uploads == live.net.sent == [] and not list(live.jd.glob("take_*"))
    jf.write_text(whole, encoding="utf-8")
    assert live.go("--go", told) == "" and len(live.net.sent) == 1


def test_an_upload_remembered_before_that_was_so_is_made_again(live):
    old = {"url": "https://cdn.test/old/x.png", "uploaded_epoch": time.time(), "file": "x.png", "size": 1}
    touch(live.jd / "fal_uploads.json", json.dumps({hashlib.sha256(live.picture.read_bytes()).hexdigest(): old}))
    assert live.go("--go", live.confirmed()) == ""
    assert live.net.sent[0]["image_urls"] == ["https://cdn.test/1/" + live.picture.name]


def test_every_route_checks_and_uploads_one_private_copy(live, monkeypatch):
    seen, w = [], live.mod.WAVESPEED
    monkeypatch.setattr(live.mod, "ws_upload", lambda rq, s, key, p: seen.append(p) or "https://cdn.test/v.mp4")
    monkeypatch.setattr(live.mod, "ws_quote", lambda *a: "a quote")
    clip = touch(live.jd / "clip.mp4", b"clip")
    copies, origin, _ = live.mod.private_copy({"image": [], "video": [clip], "audio": []}, live.p, {})
    ctx = {"videos": copies["video"], "origin": origin, "text": "", "keep": False}
    inp = {"resolution": "720p", "duration": 5, "aspect_ratio": "16:9"}
    assert w.dry_quote(w, live.net, live.net, "k", live.jd, inp, ctx).startswith("a quote")
    assert seen == copies["video"] != [clip]
    [entry] = json.loads((live.jd / "wavespeed_uploads.json").read_text(encoding="utf-8")).values()
    assert entry["file"] == "clip.mp4"


def copies() -> set[str]:
    return {f.name for f in Path(tempfile.gettempdir()).glob("barsheet_send_*")}


def test_a_copy_that_cannot_be_removed_does_not_decide_how_the_run_ends(live, monkeypatch, tmp_path):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    held = []

    def hold():  # a scanner opens the copies (Windows: they cannot be removed while it does)
        held.extend(open(f, "rb") for d in Path(tempfile.gettempdir()).glob("barsheet_send_*") for f in d.rglob("*.png"))
    try:
        live.net.meanwhile = hold
        assert live.go("--go", live.confirmed()) == "" and held
        assert len(job_of(live.p)["takes"]) == 1
        real = live.mod.check_price
        monkeypatch.setattr(live.mod, "check_price", lambda *a: (hold(), real(*a)))
        assert live.go("--go", live.confirmed(usd=2.84)).startswith("NOT SENT: this take costs")
    finally:
        for f in held:
            f.close()


def test_copies_left_by_a_killed_run_go_at_the_next_start_and_a_live_runs_stay(live, monkeypatch, tmp_path):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    dead, going, new = (tmp_path / "temp" / f"barsheet_send_{x}" for x in ("dead", "going", "new"))
    for d in (dead, going, new):
        touch(d / "held")
        touch(d / "image_1" / "a.png")
    for d in (dead, going):
        os.utime(d, (time.time() - 3600,) * 2)
    lock = fp.FileLock(going / "held")
    assert lock.acquire(0)
    try:
        assert live.go() == ""
        assert copies() == {"barsheet_send_going", "barsheet_send_new"} and (going / "image_1" / "a.png").is_file()
    finally:
        lock.release()


# --------------------------------------------------------------------------- a paid request that got no answer
def test_what_is_asked_for_is_on_disk_before_the_request_goes_out(live):
    there = []
    live.net.meanwhile = lambda: there.append(json.loads((live.jd / "take_1.json").read_text(encoding="utf-8")))
    assert live.go("--go", live.confirmed()) == ""
    asked = there[0]["asked"]
    assert (asked["what"], asked["usd"], there[0]["route"]) == ("5 s at 720p", 2.36, "fal-seedance")
    assert "prediction_id" not in there[0] and there[0]["sent"]["made_with"]["duration_s"] == 5
    assert fp.unanswered(live.jd) == []


@pytest.mark.parametrize("how", ["killed", "no answer", "502"])
def test_a_request_without_an_answer_is_named_before_the_next_one_goes_out(live, how):
    live.net.answer = {"killed": KeyboardInterrupt(), "no answer": live.net.RequestException("x"), "502": Answer({"detail": "bad"}, status=502)}[how]
    if how == "killed":
        with pytest.raises(KeyboardInterrupt):
            live.go("--go", live.confirmed())
    else:
        said = live.go("--go", live.confirmed())
        assert said.startswith("submit outcome unknown: the request may be queued and billed") and "nothing billed" not in said
    [open_] = fp.unanswered(live.jd)
    assert re.fullmatch(r"Take 1 \(5 s at 720p, \$2\.36, asked for on \S+ \S+\) got no answer\. This may have been "
                        r"charged: look at fal's own page\.", open_["said"])
    assert [(r["job"], r["state"], r["usd"]) for r in fp.off_ledger(fp.Ledger(str(live.p)).load())] == [("j", "asked", 2.36)]
    live.net.answer = None
    assert live.go("--go", live.confirmed()).startswith("NOT SENT: Take 1 (") and len(live.net.sent) == 1
    assert live.go("--go", "--not-made", "1", live.confirmed()) == "" and len(live.net.sent) == 2
    assert fp.unanswered(live.jd) == [] and fp.off_ledger(fp.Ledger(str(live.p)).load()) == []
    assert Path(job_of(live.p)["takes"][0]["path"]).name == "take_2.mp4"


def test_a_request_found_on_the_providers_page_is_fetched_as_what_was_asked_for(live):
    live.net.answer = live.net.RequestException("x")
    live.go("--go", live.confirmed())
    live.change()
    assert live.go("--resume", "found-1") == "" and len(live.net.sent) == 1
    [take] = job_of(live.p)["takes"]
    assert (take["request_id"], take["usd"], take["made_with"]["duration_s"]) == ("found-1", 2.36, 5)
    assert Path(take["path"]).name == "take_1.mp4" and fp.unanswered(live.jd) == []


def test_a_request_the_provider_refused_was_not_made_and_leaves_nothing_open(live):
    live.net.answer = Answer({"detail": "no such picture"}, status=422)
    assert live.go("--go", live.confirmed()).startswith("submit refused: HTTP 422")
    assert not list(live.jd.glob("take_*")) and fp.unanswered(live.jd) == []


@pytest.mark.parametrize("name, status, made", [("wavespeed", 502, None), ("wavespeed", 400, False), ("replicate", 503, None),
                                                ("replicate", 402, False), ("fal-kling", 500, None), ("fal-kling", 401, False)])
def test_every_route_says_whether_the_request_was_made(live, name, status, made):
    post = SimpleNamespace(post=lambda *a, **k: Answer({"message": "x"}, status=status))
    with pytest.raises(SystemExit) as e:
        live.mod.ROUTES[name].submit(live.net, post, "k", {}, {"version": "v", "model": "m"})
    assert isinstance(e.value, live.mod.NotMade) is (made is False)
    assert ("outcome unknown" in str(e.value)) is (made is None)


@pytest.mark.parametrize("left", ["another route", "no route", "no prompt", "no job.json"])
def test_a_take_is_fetched_from_its_own_record_whatever_the_job_is_now(live, left):
    live.net.down = True
    live.go("--go", live.confirmed())
    spec = json.loads((live.jd / "job.json").read_text(encoding="utf-8"))
    if left == "no job.json":
        (live.jd / "job.json").unlink()
    elif left == "no prompt":
        (live.jd / spec["inputs"]["prompt_file"]).unlink()
    else:
        touch(live.jd / "job.json", json.dumps({**spec, "route": "replicate" if left == "another route" else None}))
    live.net.down, live.net.fetched = False, []
    assert live.go("--resume", "r1") == ""
    assert live.net.fetched[0] == "https://queue.fal.run/x/requests/r1/status"
    assert [(t["request_id"], t["target"]) for t in job_of(live.p)["takes"]] == [("r1", "seedance")]


# --------------------------------------------------------------------------- the record, whoever registers the take
@pytest.mark.parametrize("draft", [False, True])
def test_a_take_remembers_the_size_it_was_sent_at_and_whether_it_was_a_draft(tmp_path, draft):
    p = build(tmp_path)
    add_job(p, "j", **{**SD, "refs": []})
    inp = {"prompt_file": "prompt.txt", "duration": 5, "resolution": "480p" if draft else "720p", **({"draft": True} if draft else {})}
    touch(p / "jobs/j/job.json", json.dumps({"route": "fal-seedance", "inputs": inp}))
    assert do(p, "take", "j", "add", send(p, 1, "a")) == 0
    made = job_of(p)["takes"][0]["made_with"]
    assert (made["resolution"], made["draft"]) == (inp["resolution"], draft)


def test_what_was_sent_while_the_ledger_did_not_read_is_told_when_it_does(live):
    led, real = live.p / "production.json", live.mod.sent_record

    def blind(*a):
        words = led.read_bytes()
        led.write_bytes(b"{")
        try:
            return real(*a)
        finally:
            led.write_bytes(words)
    live.mod.sent_record = blind
    live.net.meanwhile = live.change
    assert live.go("--go", live.confirmed()) == ""
    assert json.loads((live.jd / "take_1.json").read_text(encoding="utf-8"))["sent"]["made_with"] is None
    made = job_of(live.p)["takes"][0]["made_with"]
    assert (made["prompt"]["v"], made["duration_s"], made["refs"][0]["id"], made["sent"]) == ("v1", 5, "r002", "job")


def test_a_take_whose_run_could_not_keep_it_says_so(tmp_path):
    p = build(tmp_path)
    add_job(p, "j", **SD)
    assert do(p, "package", "j", "--write") == 0
    assert do(p, "take", "j", "add", send(p, 1, "a", sent=None)) == 0
    [take] = job_of(p)["takes"]
    assert take["made_with"] is None
    assert [n["text"] for n in take["notes"]] == ["what this take was made with is not known: its run could not keep it"]


def test_a_take_added_without_its_request_id_takes_it_from_the_runs_record(live):
    live.net.down = True
    live.go("--go", live.confirmed())
    touch(live.jd / "take_1.mp4", b"by hand")
    assert do(live.p, "take", "j", "add", live.jd / "take_1.mp4", "--usd", "2.36") == 0
    assert job_of(live.p)["takes"][0]["request_id"] == "r1"
    live.net.down = False
    assert live.go("--resume", "r1") == ""
    assert len(job_of(live.p)["takes"]) == 1
    assert do(live.p, "take", "j", "add", live.jd / "take_1.mp4") == 1 and len(job_of(live.p)["takes"]) == 1


def test_a_take_does_not_remember_a_sound_its_route_drops(live, monkeypatch):
    route, sound = live.mod.REPLICATE, touch(live.jd / "voice.wav", b"voice")
    touch(live.jd / "job.json", json.dumps({"route": "replicate", "model": "m", "version": "v", "inputs": {
        "prompt_file": "prompt.txt", "duration": 5, "resolution": "720p", "aspect_ratio": "16:9",
        "reference_images": ["../../" + live.picture.relative_to(live.p).as_posix()], "reference_audios": [sound.name]}}))
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test")
    monkeypatch.setattr(live.mod, "preflight", lambda r, job, inp, prompt, media, *a: ([], {
        "text": prompt, "usd": 1.0, "keep": None, "images": media["image"], "videos": [], "audios": [], "lint": None, "lint_ok": True}))
    monkeypatch.setattr(live.mod, "ledger_gate", lambda *a: (True, "gate"))
    monkeypatch.setattr(route, "upload", lambda rq, s, key, f: "https://cdn.test/" + f.name)
    monkeypatch.setattr(route, "submit", lambda *a: {"prediction_id": "k1", "poll_url": "https://api.test/k1"})
    monkeypatch.setattr(route, "fetch", lambda *a: ("stop", "x"))
    assert "resume with --resume k1" in live.go("--go")
    made = json.loads((live.jd / "take_1.json").read_text(encoding="utf-8"))["sent"]["made_with"]
    assert [r["id"] for r in made["refs"]] == ["r002"]


def test_a_take_of_another_paid_route_keeps_its_target(live):
    for n, route in enumerate(("replicate", "wavespeed", "fal-kling"), 1):
        assert do(live.p, "take", "j", "add", send(live.p, n, f"req{n}")) == 0  # as its record says, whatever the job is
        rec = json.loads((live.jd / f"take_{n}.json").read_text(encoding="utf-8"))
        touch(live.jd / f"take_{n + 3}.json", json.dumps({**rec, "route": route, "prediction_id": f"k{n}"}))
        assert do(live.p, "take", "j", "add", touch(live.jd / f"take_{n + 3}.mp4", route)) == 0
    assert {t["target"] for t in job_of(live.p)["takes"]} == {"seedance"}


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
