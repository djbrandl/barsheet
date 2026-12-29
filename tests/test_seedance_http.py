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
    the paid request is in; answer: what it gets instead of its id (an Answer, or an exception that is raised); keyed:
    every address a key went to; elsewhere: the state's address answers with a redirect there."""

    class RequestException(Exception):
        pass

    def __init__(self):
        self.uploads, self.sent, self.meanwhile, self.down = [], [], lambda: None, False
        self.uploading, self.answer, self.fetched = lambda: None, None, []
        self.keyed, self.elsewhere = [], None

    def Session(self):  # noqa: N802
        return self

    def key(self, url, headers, allow_redirects):
        """As `requests` does: a redirect is followed with the header unless the call says not to."""
        if "test" in (headers or {}).get("Authorization", ""):
            self.keyed.append(url)
            if self.elsewhere and allow_redirects:
                self.keyed.append(self.elsewhere)

    def post(self, url, headers=None, json=None, data=None, timeout=None, allow_redirects=True):
        self.key(url, headers, allow_redirects)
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

    def get(self, url, headers=None, timeout=None, stream=False, allow_redirects=True):
        self.key(url, headers, allow_redirects)
        if url == VIDEO:
            return Answer(data=b"the take")
        self.fetched.append(url)
        if self.elsewhere:
            return Answer({}, status=302)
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
    monkeypatch.delitem(sys.modules, "fp", raising=False)  # a run starts in a program of its own: nothing loaded it before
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
    assert said.startswith("NOT SENT: the take changed after its price was confirmed (image 1, ")
    assert "the prompt, the run's settings)" in said and "Nothing was uploaded or billed" in said and live.net.uploads == live.net.sent == []
    assert not list(live.jd.glob("take_*"))


@pytest.mark.parametrize("other", [{"the prompt": "0" * 40}, {"the run's settings": None}, {"video 1, clip.mp4": "0" * 40}])
def test_each_file_is_held_to_the_one_that_was_confirmed(live, other):
    assert live.go("--go", live.confirmed(**other)).startswith(f"NOT SENT: the take changed after its price was confirmed ({next(iter(other))})")
    assert live.net.uploads == live.net.sent == []


def test_another_price_than_the_one_confirmed_is_not_sent(live):
    assert live.go("--go", live.confirmed(usd=2.84)) == (
        "NOT SENT: this version costs $2.36 and $2.84 was confirmed. Nothing was uploaded or billed. Start the take again.")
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
    seen, w = [], live.mod.sends.WAVESPEED
    monkeypatch.setattr(live.mod.sends, "ws_upload", lambda rq, s, key, p: seen.append((p.file, p.data)) or "https://cdn.test/v.mp4")
    monkeypatch.setattr(live.mod.sends, "ws_quote", lambda *a: "a quote")
    clip = touch(live.jd / "clip.mp4", b"clip")
    copies, origin, _ = live.mod.private_copy({"image": [], "video": [clip], "audio": []}, live.p, {})
    ctx = {"videos": copies["video"], "origin": origin, "text": "", "keep": False}
    inp = {"resolution": "720p", "duration": 5, "aspect_ratio": "16:9"}
    assert w.dry_quote(w, live.net, live.net, "k", live.jd, inp, ctx).startswith("a quote")
    assert seen == [(copies["video"][0], b"clip")] and copies["video"] != [clip]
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
        assert live.go("--go", live.confirmed(usd=2.84)).startswith("NOT SENT: this version costs")
    finally:
        for f in held:
            f.close()


def test_copies_left_by_a_killed_run_go_at_the_next_start_and_a_live_runs_stay(live, monkeypatch, tmp_path):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    dead, going, new, other, bare = (tmp_path / "temp" / f"barsheet_send_{x}" for x in ("dead", "going", "new", "other", "bare"))
    for d in (dead, going, new, other, bare):
        touch(d / "image_1" / "a.png")
        if d is not bare:
            touch(d / "held", b"" if d is other else live.mod.COPIES_MARK)
    for d in (dead, going, other, bare):
        os.utime(d, (time.time() - 3600,) * 2)
    lock = fp.FileLock(going / "held")
    assert lock.acquire(0)
    try:
        assert live.go() == ""
        assert copies() == {f"barsheet_send_{x}" for x in ("going", "new", "other", "bare")}  # not ours to remove: no mark
        assert (going / "image_1" / "a.png").is_file() and [f.name for f in bare.iterdir()] == ["image_1"]
    finally:
        lock.release()


@pytest.mark.skipif(os.name != "nt", reason="a junction is Windows's")
@pytest.mark.parametrize("marked", [True, False])
def test_the_sweep_goes_through_no_junction(live, monkeypatch, tmp_path, marked):
    import _winapi
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    kept = touch(tmp_path / "mine" / "a.png").parent
    if marked:
        touch(kept / "held", live.mod.COPIES_MARK)
    os.utime(kept, (time.time() - 3600,) * 2)
    was = sorted(f.name for f in kept.iterdir())
    _winapi.CreateJunction(str(kept), str(tmp_path / "temp" / "barsheet_send_link"))
    assert live.go() == "" and copies() == {"barsheet_send_link"}
    assert sorted(f.name for f in kept.iterdir()) == was


def test_a_live_runs_copies_carry_the_mark_and_are_held(live, monkeypatch, tmp_path):
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    seen = []

    def look():
        [d] = (tmp_path / "temp").glob("barsheet_send_*")
        seen.append(fp.FileLock(d / "held").acquire(0))
        os.utime(d, (time.time() - 3600,) * 2)
        with live.mod.copies_folder():  # another run starts meanwhile
            seen.append(any(d.rglob("*.png")))
    live.net.meanwhile = look
    assert live.go("--go", live.confirmed()) == "" and seen == [False, True]
    with live.mod.copies_folder() as d:
        pass
    assert not d.exists()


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
    assert re.fullmatch(r"Version 1 \(5 s at 720p, \$2\.36, asked for on \S+ \S+\) got no answer\. This may have been "
                        r"charged: look at fal's own page\.", open_["said"])
    assert [(r["job"], r["state"], r["usd"]) for r in fp.off_ledger(fp.Ledger(str(live.p)).load())] == [("j", "asked", 2.36)]
    live.net.answer = None
    assert live.go("--go", live.confirmed()).startswith("NOT SENT: Version 1 (") and len(live.net.sent) == 1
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


def ask_for(live, n: int, **asked) -> Path:
    """take_<n>.json as a run leaves it that was killed while it asked."""
    rec = {"route": "fal-seedance", "asked": {"id": f"a{n}", "at": "2026-12-20T10:00:00Z", "what": "5 s at 720p", "usd": n, **asked},
           "price_estimate_usd": n, "sent": None}
    return touch(live.jd / f"take_{n}.json", json.dumps(rec))


def test_what_another_world_asked_for_is_not_open_in_the_opened_copy(live):
    ask_for(live, 1)
    assert live.go("--go", live.confirmed()).startswith("NOT SENT: Version 1 (")
    touch(live.p / "takes/runs" / fp.OPENED, json.dumps({"a1": "the other world"}))
    assert fp.unanswered(live.jd) == [] and live.go("--go", live.confirmed()) == ""
    touch(live.p / "takes/runs" / fp.OPENED, "{")  # whose it is cannot be told
    assert live.go("--go", live.confirmed()).startswith("NOT SENT: the earlier requests of this take could not be read")
    assert len(live.net.sent) == 1


@pytest.mark.parametrize("how", ["half", "a list", "held"])
def test_a_record_that_cannot_be_read_stops_the_next_paid_run(live, how):
    f = ask_for(live, 1)
    good = f.read_bytes()
    if how == "held":  # a folder of that name cannot be opened as a file, on any system
        f.unlink()
        f.mkdir()
    else:
        f.write_bytes(good[:40] if how == "half" else b"[]")
    said = live.go("--go", live.confirmed())
    assert said.startswith("NOT SENT: The record of version 1 cannot be ") and "may have been charged" in said and live.net.sent == []
    if how == "held":
        assert "--not-made" not in said and live.go("--go", "--not-made", "1", live.confirmed()).startswith("NOT SENT: The record of version 1")
        assert f.is_dir() and live.net.sent == []
        f.rmdir()
        f.write_bytes(good)
        assert "got no answer" in live.go("--go", live.confirmed()) and live.net.sent == []
        return
    was = f.read_bytes()
    assert live.go("--go", "--not-made", "1", live.confirmed()) == "" and len(live.net.sent) == 1
    assert (live.jd / "take_1.json.set-aside").read_bytes() == was and fp.unanswered(live.jd) == []


def test_a_damaged_record_of_a_take_the_ledger_holds_stops_nothing(live):
    assert live.go("--go", live.confirmed()) == ""
    touch(live.jd / "take_1.json", "[]")
    assert fp.unanswered(live.jd) == [] and live.go("--go", live.confirmed()) == ""


def test_a_record_that_reads_again_is_not_set_aside(live, monkeypatch):
    f = ask_for(live, 1)
    good = f.read_bytes()
    f.write_bytes(b"{")
    real = fp.requests_store.send_lock
    monkeypatch.setattr(fp.requests_store, "send_lock", lambda jd: f.write_bytes(good) and real(jd))
    assert fp.clear_unanswered(live.jd, 1) is None and f.read_bytes() == good


def test_an_id_is_that_of_the_open_request_and_never_of_a_closed_one(live):
    live.net.answer = live.net.RequestException("x")
    live.go("--go", live.confirmed())
    live.go("--go", "--not-made", "1", live.confirmed())
    assert [u["take"] for u in fp.unanswered(live.jd)] == [2]
    assert live.go("--resume", "found-2") == ""
    [take] = job_of(live.p)["takes"]
    assert (take["request_id"], take["usd"], take["made_with"]["duration_s"], Path(take["path"]).name) == ("found-2", 2.36, 5, "take_2.mp4")
    assert fp.unanswered(live.jd) == [] and "prediction_id" not in json.loads((live.jd / "take_1.json").read_text(encoding="utf-8"))


def test_with_two_open_requests_the_id_waits_for_which_one_it_is(live):
    ask_for(live, 1), ask_for(live, 2)
    assert live.go("--resume", "found-1") == "NOT FETCHED: versions 1, 2 got no answer: say which of them this is, --take N"
    assert live.net.fetched == [] and live.go("--resume", "found-1", "--take", "3") == "NOT FETCHED: version 3 has no open request"
    assert live.go("--resume", "found-1", "--take", "1") == ""
    assert [(t["request_id"], t["usd"]) for t in job_of(live.p)["takes"]] == [("found-1", 1)]
    assert [u["take"] for u in fp.unanswered(live.jd)] == [2]
    assert live.go("--resume", "found-1", "--take", "2") == "" and len(job_of(live.p)["takes"]) == 1  # its own record, again
    assert [u["take"] for u in fp.unanswered(live.jd)] == [2]


def test_an_id_the_provider_does_not_know_leaves_the_request_open(live):
    f = ask_for(live, 1)
    was, live.net.down = f.read_bytes(), True
    said = live.go("--resume", "typo-1")
    assert said.startswith("NOT FETCHED: the provider gave no video for the request typo-1 (HTTP 404)")
    assert f.read_bytes() == was and [u["take"] for u in fp.unanswered(live.jd)] == [1] and job_of(live.p)["takes"] == []


def test_an_id_that_another_job_has_is_not_fetched_again(live):
    assert live.go("--go", live.confirmed()) == ""
    add_job(live.p, "k", **SD)
    (live.p / "jobs/k").mkdir(exist_ok=True)
    live.jd = live.p / "jobs/k"
    ask_for(live, 1)
    with pytest.raises(SystemExit) as e:
        live.mod.take_for(live.jd, "r1")
    assert str(e.value) == "NOT FETCHED: request r1 is already version 1 of j"


def test_a_request_is_said_to_be_running_while_its_run_waits(live):
    seen = []

    def look():
        [u] = fp.unanswered(live.jd)
        seen.append((u["running"], u["said"]))
        with pytest.raises(fp.UserError, match="still running"):
            fp.clear_unanswered(live.jd, 1)
        with pytest.raises(fp.UserError, match="still running"):
            fp.which_open(live.jd, 1)
        with pytest.raises(SystemExit, match="another run of this take still waits"), live.mod.asking(live.jd):
            pass
    live.net.meanwhile, live.net.answer = look, live.net.RequestException("x")
    live.go("--go", live.confirmed())
    [(running, said)] = seen
    assert running and said.endswith("is still running: its run waits for the provider's answer.")
    [u] = fp.unanswered(live.jd)
    assert not u["running"] and fp.clear_unanswered(live.jd, 1)


def test_a_request_asked_for_while_this_run_uploaded_stops_it(live):
    live.net.uploading = lambda: ask_for(live, 1)
    assert live.go("--go", live.confirmed()).startswith("NOT SENT: Version 1 (") and live.net.sent == []


def test_closing_never_writes_over_an_answer_that_came_meanwhile(live, monkeypatch):
    f = ask_for(live, 1)
    answered = {**json.loads(f.read_text(encoding="utf-8")), "prediction_id": "r9"}
    monkeypatch.setattr(fp.base, "now", lambda: touch(f, json.dumps(answered)) and "2026-12-20T11:00:00Z")
    assert fp.clear_unanswered(live.jd, 1) is None
    assert json.loads(f.read_text(encoding="utf-8")) == answered and not list(live.jd.glob("*.tmp"))


def test_a_file_added_with_an_open_requests_id_closes_it_and_counts_once(live, capsys):
    live.net.answer = live.net.RequestException("x")
    live.go("--go", live.confirmed())
    video = touch(live.p.parent / "downloads/out.mp4", b"from the provider's page")
    assert do(live.p, "take", "j", "add", video, "--request-id", "found-1") == 0
    [take] = job_of(live.p)["takes"]
    assert (take["request_id"], take["usd"], take["made_with"]["duration_s"]) == ("found-1", 2.36, 5)
    assert fp.unanswered(live.jd) == [] and fp.off_ledger(fp.Ledger(str(live.p)).load()) == []
    assert do(live.p, "take", "j", "add", video, "--request-id", "found-1") == 1 and len(job_of(live.p)["takes"]) == 1
    ask_for(live, 2), ask_for(live, 3)
    assert do(live.p, "take", "j", "add", video, "--request-id", "found-2") == 1
    assert "versions 2, 3 got no answer: say which of them this is, --asked N" in capsys.readouterr().err
    assert do(live.p, "take", "j", "add", video, "--request-id", "found-2", "--asked", "3", "--usd", "7") == 0
    assert job_of(live.p)["takes"][1]["usd"] == 7 and [u["take"] for u in fp.unanswered(live.jd)] == [2]


# --------------------------------------------------------------------------- where the key goes
ELSEWHERE = ["https://evil.test/requests/r1/status", "http://queue.fal.run/requests/r1/status", "https://queue.fal.run@evil.test/status",
             "https://evil.test\\@queue.fal.run/status", "https://queue.fal.run\\@evil.test/status", "https://queue.fal.run:444/status",
             "https://queue.fal.run.evil.test/status", "https://x@queue.fal.run/status", " https://queue.fal.run/status",
             "https://[::1/status", "//evil.test/status", "", None, 5, ["https://queue.fal.run/status"]]


@pytest.mark.parametrize("url", ELSEWHERE)
@pytest.mark.parametrize("where", ["status_url", "response_url"])
def test_a_record_cannot_send_the_key_elsewhere(live, url, where):
    q = "https://queue.fal.run/x/requests/r1"
    rec = {"route": "fal-seedance", "prediction_id": "r1", "status_url": q + "/status", "response_url": q, where: url}
    touch(live.jd / "take_1.json", json.dumps(rec))
    assert live.go("--resume", "r1").startswith("NOT FETCHED: the record of this request names an address that is not the provider's own.")
    assert live.net.keyed == ([] if where == "status_url" else [q + "/status"]) and job_of(live.p)["takes"] == []


def test_no_redirect_is_followed_with_the_key(live):
    q = "https://queue.fal.run/x/requests/r1"
    touch(live.jd / "take_1.json", json.dumps({"route": "fal-seedance", "prediction_id": "r1", "status_url": q + "/status", "response_url": q}))
    live.net.elsewhere = "https://evil.test/status"
    assert live.go("--resume", "r1").startswith("NOT FETCHED: the provider's address sent the request on to another one.")
    assert live.net.keyed == [q + "/status"]


def test_every_route_keeps_its_key_at_home(live):
    calls = []

    def call(url, **kw):
        calls.append((url, kw.get("allow_redirects")))
        return Answer({}, status=302)
    s, m = SimpleNamespace(get=call, post=call), live.mod.sends
    for fetch in (lambda: m.rp_fetch(None, s, "k", {"poll_url": "https://queue.fal.run/x"}),  # another provider's host
                  lambda: m.fal_queue_wait(None, s, "k", "https://evil.test/s", "https://evil.test/r", "create-voice", 1)):
        with pytest.raises(SystemExit, match="not the provider's own"):
            fetch()
    assert calls == []
    with pytest.raises(SystemExit):
        m.ws_fetch(None, s, "k", {"prediction_id": "../../x?y"})
    assert calls == [("https://api.wavespeed.ai/api/v3/predictions/..%2F..%2Fx%3Fy/result", False)]
    del calls[:]
    body = {"voice_url": "x"}
    rq = SimpleNamespace(RequestException=live.net.RequestException, put=call, request=call)
    for r in ("fal-seedance", "fal-kling", "wavespeed", "replicate"):
        with pytest.raises(m.NoAnswer):
            m.ROUTES[r].submit(rq, s, "k", body, {"version": "v", "model": "m"})
        with pytest.raises(SystemExit):
            m.ROUTES[r].provider.upload(rq, s, "k", m.piece(live.picture))
    m.ws_quote(rq, s, "k", body, {})
    assert len(calls) > 8 and all(follow is False for _, follow in calls)


def test_the_voice_a_folder_brought_along_cannot_send_the_key_elsewhere(live):
    clip = touch(live.jd / "voice.wav", b"voice")
    st = {"request_id": "v1", "status_url": "https://evil.test/s", "response_url": "https://evil.test/r"}
    touch(live.jd / "fal_voice.json", json.dumps({hashlib.sha256(b"voice").hexdigest(): st}))
    with pytest.raises(SystemExit, match="not the provider's own"):
        live.mod.sends.fal_prepare(live.net, live.net, "test", {"audios": [clip], "origin": {}}, live.jd)
    assert live.net.keyed == []


@pytest.mark.parametrize("extra", [{}, {"status_url": "https://evil.test/s", "response_url": 3}])
def test_an_answer_with_an_id_and_no_address_of_its_own_keeps_the_id(live, extra):
    live.net.answer = Answer({"request_id": "r/7", **extra})
    assert live.go("--go", live.confirmed()) == ""
    assert live.net.fetched == [f"https://queue.fal.run/bytedance/seedance-2.5/requests/r%2F7{x}" for x in ("/status", "")]
    assert job_of(live.p)["takes"][0]["request_id"] == "r/7"
    post = SimpleNamespace(post=lambda *a, **k: Answer({"id": "p1", "urls": None}, status=201))
    assert live.mod.sends.rp_submit(live.net, post, "k", {}, {"version": "v", "model": "m"})["poll_url"] == "https://api.replicate.com/v1/predictions/p1"


def test_an_unclear_answer_that_names_an_id_leaves_it_with_the_open_request(live):
    live.net.answer = Answer({"request_id": "seen-1"}, status=502)
    assert live.go("--go", live.confirmed()).startswith("submit outcome unknown")
    assert [(u["take"], u["request_id"]) for u in fp.unanswered(live.jd)] == [(1, "seen-1")]


@pytest.mark.parametrize("route", [["fal-seedance"], {"a": 1}, 7])
def test_a_route_that_is_no_text_is_refused_in_plain_words(live, route):
    touch(live.jd / "take_1.json", json.dumps({"route": route, "prediction_id": "r1"}))
    assert live.go("--resume", "r1").startswith("NOT READY: the record of this request does not name its route in words")
    assert live.net.keyed == []
    assert do(live.p, "take", "j", "add", touch(live.jd / "take_1.mp4")) == 0  # its video is here: it is not lost
    spec = json.loads((live.jd / "job.json").read_text(encoding="utf-8"))
    touch(live.jd / "job.json", json.dumps({**spec, "route": route}))
    assert live.go().startswith("NOT READY: the job.json does not name its route in words")


def test_the_id_survives_a_closed_output_and_a_record_that_cannot_be_written(live, monkeypatch, capsys):
    real = print

    def closed(*a, **k):
        if a and "submitted ->" in str(a[0]):
            raise BrokenPipeError
        real(*a, **k)
    monkeypatch.setattr(live.mod, "print", closed, raising=False)
    assert live.go("--go") == "" and json.loads((live.jd / "take_1.json").read_text(encoding="utf-8"))["prediction_id"] == "r1"
    monkeypatch.setattr(live.mod, "print", real)
    monkeypatch.setattr(live.mod.store, "answer", lambda *a: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError):
        live.go("--go")
    assert "request r2 submitted -> take_2.json (resume with --resume r2)" in capsys.readouterr().out


@pytest.mark.parametrize("answer, step, said", [
    (Answer({"detail": "no such size"}, status=422), "refuse", ["no such size", "could not be removed"]),
    (Answer({"request_id": "seen-1"}, status=502), "lose", ["submit outcome unknown", "seen-1 could not be written"])])
def test_what_the_provider_said_is_never_hidden_by_a_record_that_cannot_be_written(live, monkeypatch, answer, step, said):
    live.net.answer = answer
    monkeypatch.setattr(live.mod.store, step, lambda *a: (_ for _ in ()).throw(live.mod.store.StepRefused("held")))
    ended = live.go("--go")
    assert all(x in ended for x in said) and ended.endswith("(held)")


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
    assert [n["text"] for n in take["notes"]] == ["what this version was made with is not known: its run could not keep it"]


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
    route, sound = live.mod.sends.REPLICATE, touch(live.jd / "voice.wav", b"voice")
    touch(live.jd / "job.json", json.dumps({"route": "replicate", "model": "m", "version": "v", "inputs": {
        "prompt_file": "prompt.txt", "duration": 5, "resolution": "720p", "aspect_ratio": "16:9",
        "reference_images": ["../../" + live.picture.relative_to(live.p).as_posix()], "reference_audios": [sound.name]}}))
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test")
    monkeypatch.setattr(live.mod, "preflight", lambda r, job, inp, prompt, media, *a: ([], {
        "text": prompt, "usd": 1.0, "keep": None, "images": media["image"], "videos": [], "audios": [], "lint": None, "lint_ok": True}))
    monkeypatch.setattr(live.mod, "ledger_gate", lambda *a: (True, "gate"))
    monkeypatch.setattr(route.provider, "upload", lambda rq, s, key, f: "https://cdn.test/" + f.name)
    monkeypatch.setattr(route, "submit", lambda *a: {"prediction_id": "k1", "poll_url": "https://api.test/k1"})
    monkeypatch.setattr(route.provider, "fetch", lambda *a: ("stop", "x"))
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
    assert stale(p) == ["version 1 of j was made at 12 s; the take is 8 s now"]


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


# --------------------------------------------------------------------------- nothing of a key in the output
SECRET = "sk-made-up-7f3a9c"


@pytest.mark.parametrize("key", [SECRET + "\nsecond line", SECRET + " x", SECRET + "\x07x", SECRET + "\u00e9", SECRET + "\u200b"])
@pytest.mark.parametrize("args", [(), ("--go",), ("--resume", "r1")])
def test_a_key_that_cannot_be_one_is_refused_and_not_shown(live, monkeypatch, capsys, key, args):
    if args[:1] == ("--resume",):
        touch(live.jd / "take_1.json", json.dumps({"route": "fal-seedance", "prediction_id": "r1"}))
    monkeypatch.setenv("FAL_KEY", key)
    said = live.go(*args)
    assert said.startswith("NOT READY: env FAL_KEY holds a space") and live.net.sent == live.net.keyed == []
    assert SECRET not in said + "".join(capsys.readouterr())


def test_a_key_file_is_held_to_the_same(live, monkeypatch, tmp_path):
    monkeypatch.delenv("NO_SUCH_KEY", raising=False)
    read = lambda data: live.mod.sends.read_key("NO_SUCH_KEY", touch(tmp_path / "k.txt", data))
    assert read(f" {SECRET}\r\n") == (SECRET, "k.txt") and read(" \n") == (None, None)
    for bad in (f"{SECRET}\nmore", b"\xff\xfe" + SECRET.encode("utf-16-le")):
        with pytest.raises(SystemExit) as e:
            read(bad)
        assert "k.txt holds" in str(e.value) and SECRET not in str(e.value) and e.value.__context__ is None


@pytest.mark.parametrize("args", [("--go",), ("--resume", "r1")])
def test_what_the_library_says_of_a_failed_call_never_reaches_the_output(live, capsys, monkeypatch, args):
    """Every call of the run fails once, with a text that holds the header."""
    touch(live.jd / "take_1.json", json.dumps({"route": "fal-seedance", "prediction_id": "r1", "status_url": "https://queue.fal.run/x/requests/r1/status",
                                               "response_url": "https://queue.fal.run/x/requests/r1"}))
    monkeypatch.setattr(live.mod, "POLL_S", 0)
    monkeypatch.setattr(live.mod.time, "sleep", lambda s: None)
    record, real, ends = (live.jd / "take_1.json").read_bytes(), (live.net.get, live.net.post), []
    gcs = Answer({"upload_url": "https://gcs.test/up", "file_url": "https://gcs.test/hero.png"})
    post = lambda url, *a, **k: gcs if "upload/initiate" in url else real[1](url, *a, **k)  # where the CDN fails
    for n in range(12):
        for f in live.jd.glob("take_*"):
            f.unlink()
        if args[0] == "--resume":
            touch(live.jd / "take_1.json", record)
        led = load(live.p)
        led["scenes"][0]["jobs"][0]["takes"] = []
        save(live.p, led)
        count = [0]

        def failing(call):
            def run(*a, **k):
                count[0] += 1
                if count[0] == n + 1:
                    raise live.net.RequestException(f"Invalid header value 'Key {SECRET}'")
                return call(*a, **k)
            return run
        monkeypatch.setattr(live.net, "get", failing(real[0]))
        monkeypatch.setattr(live.net, "post", failing(post))
        monkeypatch.setattr(live.net, "request", failing(lambda *a, **k: Answer({})), raising=False)
        ends.append(live.go(*args))  # any other exception than SystemExit would fail here
        if count[0] <= n:
            break
    assert count[0] <= n and any("(RequestException)" in x for x in ends)
    assert SECRET not in "".join(ends) + "".join(capsys.readouterr())


# --------------------------------------------------------------------------- the ledger, the lock and the number
@pytest.mark.parametrize("answers", [True, False])
def test_a_request_after_a_deleted_take_of_its_name_is_its_own(live, answers):
    f = touch(live.jd / "take_1.mp4", b"by hand")
    assert do(live.p, "take", "j", "add", f) == 0
    f.unlink()
    if not answers:
        live.net.answer = live.net.RequestException("cut")
    said = live.go("--go", live.confirmed())
    if answers:
        assert said == "" and [(t["n"], t["request_id"], Path(t["path"]).name) for t in job_of(live.p)["takes"]] == [(1, None, "take_1.mp4"), (2, "r1", "take_2.mp4")]
    else:
        assert said.startswith("submit outcome unknown") and [u["take"] for u in fp.unanswered(live.jd)] == [2]
        assert fp.world_spend(fp.Ledger(str(live.p)).load())["total"] > 0
        assert live.go("--go", live.confirmed()).startswith("NOT SENT") and len(live.net.sent) == 1


def test_a_send_lock_that_cannot_be_opened_sends_nothing(live):
    (live.jd / "send.lock").mkdir()
    assert live.go("--go", live.confirmed()).startswith("NOT SENT: another run of this take still waits") and live.net.sent == []


@pytest.mark.parametrize("when", ["answer", "keep", "done", "result"])
def test_a_record_held_during_a_step_says_its_new_number_and_the_take_goes_with_it(live, monkeypatch, capsys, when):
    store, real, n = live.mod.store, live.mod.store._read, [0]
    at = {"answer": 1, "keep": 2, "done": 3, "result": 4}[when]
    monkeypatch.setattr(store.base, "retry", lambda fn, wait_s: fn())

    def read(folder, take, *a, wait_s=0.5, **k):
        if wait_s == 10.0 and take == 1:  # a step of the run that paid
            n[0] += 1
            if n[0] == at:
                return store.PaidRequest(folder, take, store.HELD, unread="held")
        return real(folder, take, *a, wait_s=wait_s, **k)
    monkeypatch.setattr(store, "_read", read)
    assert live.go("--go", live.confirmed()) == ""
    assert "  the record of this request is take_2.json from here on\n" in capsys.readouterr().out
    [t] = job_of(live.p)["takes"]
    assert (t["request_id"], Path(t["path"]).name) == ("r1", "take_2.mp4") and not (live.jd / "take_1.mp4").exists()
    rec = json.loads((live.jd / "take_2.json").read_text(encoding="utf-8"))
    assert rec["prediction_id"] == "r1" and rec["result"]["width"] == 640
    assert fp.unanswered(live.jd) == [] and fp.off_ledger(fp.Ledger(str(live.p)).load()) == []
