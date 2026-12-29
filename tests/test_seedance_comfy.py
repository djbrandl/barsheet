"""pipelines/film/tools/seedance_comfy.py --go against a stand-in ComfyUI on a port of its own: nothing here reaches the real one, a
provider or a key."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_targets import build, fp, load, png, save, touch  # noqa: E402
from film_production.core import base, comfy, requests_store as store  # noqa: E402

TOOLS = Path(__file__).resolve().parents[1] / "pipelines/film/tools"
VIDEO = b"the take, whole"


class Stand(ThreadingHTTPServer):
    """What ComfyUI does with a job. mode: how /prompt answers; node: how the job ends; view: how the video is given."""
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.input, self.queued, self.history, self.asked = {}, [], {}, []
        self.mode, self.node, self.view, self.looks = "ok", "ok", "ok", 0
        self.uploading, self.renames = lambda: None, False
        self.read = {}  # the files the node reads by their path, as they are when it runs

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def entry(self, pid, graph):
        st = {"status_str": "success", "completed": True, "messages": [["execution_start", {}]]}
        out = {"100": {"gifs": [{"filename": "a b.mp4", "subfolder": "replicate_seedance", "type": "output", "fullpath": "C:/x/a b.mp4"}]}}
        if self.node == "error":
            st, out = {"status_str": "error", "messages": [["execution_error", {"exception_message": "Replicate 402: out of credit"}]]}, {}
        elif self.node == "stopped":
            st, out = {"status_str": "error", "messages": [["execution_interrupted", {}]]}, {}
        elif self.node == "nothing":
            out = {}
        elif self.node == "cached":
            st["messages"].append(["execution_cached", {"nodes": ["1", "100"]}])
        return {"prompt": [1, pid, graph, {}, ["100"]], "status": st, "outputs": out}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def say(self, code, body, **headers):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        s, data = self.server, self.rfile.read(int(self.headers["Content-Length"]))
        s.asked.append(self.path)
        if self.path == "/upload/image":
            s.uploading()
            name = re.search(rb'filename="([^"]+)"', data)[1].decode()
            assert b'name="overwrite"\r\n\r\ntrue' in data
            name = "other.png" if s.renames else name
            mark = b"\r\n--" + self.headers["Content-Type"].partition("boundary=")[2].encode()
            s.input[name] = data.split(b"octet-stream\r\n\r\n", 1)[1].rpartition(mark)[0]
            return self.say(200, {"name": name, "subfolder": "", "type": "input"})
        got = json.loads(data)
        if s.mode == "refuses":
            return self.say(400, {"error": {"message": "Prompt outputs failed validation"}, "node_errors": {
                "100": {"errors": [{"message": "Value not in list", "details": "model: 'x'"}]}}})
        pid = "comfys-own-id" if s.mode == "its own id" else got["prompt_id"]
        s.queued.append((pid, got["prompt"]))
        s.read = {k: Path(v).read_bytes() for k, v in got["prompt"]["100"]["inputs"].items() if re.match("reference_(video|audio)", k)}
        s.history[pid] = s.entry(pid, got["prompt"])
        if s.mode == "gateway":
            return self.say(502, b"<html>Bad gateway</html>")
        if s.mode == "cut":
            return self.connection.close()
        self.say(200, {} if s.mode == "no id" else {"prompt_id": pid, "number": 1, "node_errors": {}})

    def do_GET(self):  # noqa: N802
        s, at = self.server, urllib.parse.urlsplit(self.path)
        s.asked.append(at.path)
        if at.path == "/queue":
            rows = [[1, pid, graph, {}, ["100"]] for pid, graph in s.queued] if s.looks > 0 else []
            s.looks -= 1
            return self.say(200, {"queue_running": rows[:1], "queue_pending": rows[1:]})
        if at.path.startswith("/history/"):
            pid = at.path.rpartition("/")[2]
            return self.say(200, {pid: s.history[pid]} if pid in s.history and s.looks <= 0 else {})
        assert at.path == "/view" and dict(urllib.parse.parse_qsl(at.query)) == {
            "filename": "a b.mp4", "subfolder": "replicate_seedance", "type": "output"}
        if s.view == "gone":
            return self.say(404, b"")
        if s.view == "elsewhere":
            return self.say(302, b"", Location=f"{s.url}/queue")
        self.say(200, VIDEO[:5] if s.view == "half" else VIDEO, **({"Content-Length": str(len(VIDEO))} if s.view == "half" else {}))
        if s.view == "half":
            self.close_connection = True


@pytest.fixture
def ui(tmp_path, monkeypatch):
    stand = Stand()
    threading.Thread(target=stand.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    monkeypatch.setenv("COMFY_URL", stand.url)
    monkeypatch.delenv("FILM_DESK_PANEL", raising=False)
    p = build(tmp_path)
    assert (fp.main(["job", str(p), "s01", "add", "j", "--duration", "5"]) or 0) == 0
    jd = p / "jobs/j"
    a, b = touch(p / "refs/anna/front.png", png(64, 64)), touch(p / "refs/ben/front.png", png(80, 80))
    touch(jd / "prompt.txt", "image_1 meets image_2.\n")
    assert (fp.main(["art", str(p), "j", "prompt", "add", str(jd / "prompt.txt")]) or 0) == 0
    job = {"name": "x", "prompt_file": "prompt.txt", "reference_images": ["refs/anna/front.png", "refs/ben/front.png"], "reference_audios": [],
           "duration": 5, "resolution": "720p", "aspect_ratio": "16:9", "generate_audio": True, "seed": 1, "model": "seedance-2.5"}
    touch(jd / "job.json", json.dumps(job))
    spec = importlib.util.spec_from_file_location("seedance_comfy_live", TOOLS / "seedance_comfy.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.API == stand.url
    monkeypatch.setattr(mod, "POLL_S", 0)
    monkeypatch.setattr(mod.http, "probe", lambda f: {"streams": [{"codec_type": "video", "width": 1280, "height": 720, "r_frame_rate": "24/1"}],
                                                      "format": {"duration": "5"}})

    def run(*args) -> str:
        monkeypatch.setattr(sys, "argv", ["seedance_comfy.py", str(jd), *args])
        try:
            mod.main()
        except SystemExit as e:
            return str(e.code)
        return ""

    def set_job(**more):
        touch(jd / "job.json", json.dumps({**job, **more}))
    yield SimpleNamespace(s=stand, p=p, jd=jd, a=a, b=b, mod=mod, run=run, go=lambda *x: run("--go", "--lint-override", "a test", *x), set_job=set_job,
                          takes=lambda: load(p)["scenes"][0]["jobs"][0]["takes"], record=lambda n=1: json.loads((jd / f"take_{n}.json").read_text(encoding="utf-8")),
                          off=lambda: [(r["take"], r["state"], r["usd"]) for r in fp.off_ledger(fp.Ledger(str(p)).load())])
    stand.shutdown()
    stand.server_close()


USD = 1.16  # 5 s at $0.2312


def test_a_take_is_asked_for_once_and_registered_with_its_price(ui, capsys):
    ui.s.looks = 3
    assert ui.go() == ""
    [(pid, graph)] = ui.s.queued
    out, rec, [t] = capsys.readouterr().out, ui.record(), ui.takes()
    assert (t["path"], t["usd"], t["request_id"], t["verdict"]) == ("jobs/j/take_1.mp4", USD, pid, "pending")
    assert (ui.jd / "take_1.mp4").read_bytes() == VIDEO and not list(ui.jd.glob("*.part"))
    assert (rec["route"], rec["comfy_prompt_id"], rec["asked"]["comfy_prompt_id"], rec["price_estimate_usd"]) == ("replicate-seedance", pid, pid, USD)
    assert "prediction_id" not in rec and "fullpath" not in json.dumps(rec)  # it is not the provider's; no folder of this PC
    assert f"ComfyUI queued it as {pid} -> take_1.json (its own id, not Replicate's" in out
    assert t["made_with"]["duration_s"] == 5 and [r["sha1"] for r in t["made_with"]["refs"]] == [hashlib.sha1(x.read_bytes()).hexdigest() for x in (ui.a, ui.b)]
    assert ui.off() == [] and store.one(ui.jd, 1).state == store.REGISTERED
    assert ui.go() == "" and len(ui.s.queued) == 2 and [x["n"] for x in ui.takes()] == [1, 2]
    one, two = (g["100"]["inputs"] for _, g in ui.s.queued)
    assert one != two and {**one, "timeout_seconds": 0} == {**two, "timeout_seconds": 0}  # or ComfyUI gives the first one's video again
    assert all(900 <= x["timeout_seconds"] < 1900 for x in (one, two))


def test_two_pictures_of_one_name_are_two_and_each_is_what_was_checked(ui):
    was = [x.read_bytes() for x in (ui.a, ui.b)]
    mine = f"barsheet_{hashlib.sha256(was[0]).hexdigest()}.png"
    ui.s.input[mine] = b"what somebody left under that name"
    ui.s.uploading = lambda: (touch(ui.a, png(9, 9)), touch(ui.b, png(9, 9)))  # the director works on meanwhile
    assert ui.go() == ""
    [(_, graph)] = ui.s.queued
    names = [graph[str(i)]["inputs"]["image"] for i in (1, 2)]
    assert names[0] == mine and [ui.s.input[n] for n in names] == was
    assert [graph["100"]["inputs"][f"reference_image_{i}"] for i in (1, 2)] == [["1", 0], ["2", 0]]


def test_the_node_reads_the_checked_copies_of_a_video_and_a_sound(ui, monkeypatch):
    clip, voice = touch(ui.jd / "clip.mp4", b"clip"), touch(ui.p / "refs/voice.mp3", b"voice")
    monkeypatch.setattr(ui.mod, "audio_seconds", lambda f: 3.0)
    touch(ui.jd / "prompt.txt", "image_1 and image_2 as in video_1, audio_1.\n")
    ui.set_job(reference_videos=["clip.mp4"], reference_audios=["refs/voice.mp3"])
    ui.s.uploading = lambda: (touch(clip, "other"), touch(voice, "other"))
    assert ui.go() == "", ui.s.queued
    assert ui.s.read == {"reference_video_1": b"clip", "reference_audio_1": b"voice"}
    assert ui.takes()[0]["usd"] == 4.84 and not Path(ui.s.queued[0][1]["100"]["inputs"]["reference_video_1"]).exists()


def test_a_picture_that_is_kept_under_another_name_stops_the_run(ui):
    ui.s.renames = True
    assert ui.go().startswith("NOT SENT: ComfyUI keeps the picture front.png under another name") and ui.s.queued == [] == list(ui.jd.glob("take_*"))


def test_a_job_that_comfyui_refuses_was_not_asked_for(ui):
    ui.s.mode = "refuses"
    said = ui.go()
    assert said == "ComfyUI refused the job: HTTP 400 Prompt outputs failed validation; Value not in list: model: 'x' (nothing billed)"
    assert list(ui.jd.glob("take_*")) == [] and ui.off() == [] and ui.takes() == []


@pytest.mark.parametrize("mode", ["gateway", "cut", "no id"])
def test_a_job_without_an_answer_is_open_counts_and_stops_the_next_one(ui, mode):
    ui.s.mode = mode
    assert ui.go().startswith("submit outcome unknown: the request may be queued and billed")
    [(pid, _)] = ui.s.queued
    [u] = fp.unanswered(ui.jd)
    assert (u["take"], u["request_id"], ui.off()) == (1, pid, [(1, "asked", USD)])
    ui.s.mode = "ok"
    said = ui.go()
    assert said.startswith("NOT SENT: Version 1 (5 s at 720p, $1.16") and f"seedance_comfy.py <job folder> --resume {pid}" in said and "--go --not-made 1" in said
    assert len(ui.s.queued) == 1
    assert ui.run("--resume", pid) == "" and len(ui.s.queued) == 1  # ComfyUI has it after all
    assert [(t["n"], t["request_id"], t["usd"]) for t in ui.takes()] == [(1, pid, USD)] and fp.unanswered(ui.jd) == [] == ui.off()


def test_a_request_that_was_not_made_is_closed_by_the_directors_word(ui):
    ui.s.mode = "cut"
    ui.go()
    ui.s.history.clear()
    pid = ui.s.queued[0][0]
    assert ui.run("--resume", pid).startswith(f"NOT FETCHED: ComfyUI does not know the id {pid}. Version 1 stays as it is.")
    assert [u["take"] for u in fp.unanswered(ui.jd)] == [1]
    ui.s.mode = "ok"
    assert ui.go("--not-made", "1") == "" and [Path(t["path"]).name for t in ui.takes()] == ["take_2.mp4"] and fp.unanswered(ui.jd) == []


def test_a_run_that_dies_while_it_asks_leaves_the_id(ui, monkeypatch):
    real = comfy.Comfy.queue
    monkeypatch.setattr(comfy.Comfy, "queue", lambda self, *a: (real(self, *a), (_ for _ in ()).throw(KeyboardInterrupt())))
    with pytest.raises(KeyboardInterrupt):
        ui.go()
    assert [u["request_id"] for u in fp.unanswered(ui.jd)] == [ui.s.queued[0][0]]
    assert ui.run("--resume", ui.s.queued[0][0]) == "" and len(ui.takes()) == 1


def test_an_older_comfyui_gives_an_id_of_its_own(ui):
    ui.s.mode = "its own id"
    assert ui.go() == "" and ui.takes()[0]["request_id"] == "comfys-own-id" == store.one(ui.jd, 1).id


def test_a_typed_id_is_taken_only_for_a_seedance_job(ui):
    ui.s.mode = "cut"
    ui.go()
    ui.s.history["picture"] = {"prompt": [1, "picture", {"9": {"class_type": "SaveImage"}}, {}, []], "status": {}, "outputs": {}}
    assert ui.run("--resume", "picture", "--take", "1").startswith("NOT FETCHED: ComfyUI has another kind of job under the id picture. Version 1 stays")
    ui.s.history["typed"] = ui.s.entry("typed", ui.s.queued[0][1])
    assert ui.run("--resume", "typed", "--take", "1") == "" and ui.takes()[0]["request_id"] == "typed"


@pytest.mark.parametrize("view, said", [("gone", "HTTP 404"), ("half", "did not arrive whole"), ("elsewhere", "HTTP 302")])
def test_a_video_that_was_made_and_not_fetched_is_fetched_without_a_new_charge(ui, view, said):
    ui.s.view = view
    end = ui.go()
    assert end.startswith("STOPPED: ") and said in end and "no new charge" in end
    [(pid, _)] = ui.s.queued
    assert not (ui.jd / "take_1.mp4").exists() and ui.takes() == [] and ui.off() == [(1, "sent", USD)]
    ui.s.view = "ok"
    assert ui.run("--resume", pid) == "" and len(ui.s.queued) == 1
    assert (ui.jd / "take_1.mp4").read_bytes() == VIDEO and [(t["usd"], t["request_id"]) for t in ui.takes()] == [(USD, pid)]
    assert ui.run("--resume", pid) == "" and len(ui.takes()) == 1  # again: nothing twice


def test_a_job_that_comfyui_forgot_is_open_until_the_director_looked(ui, tmp_path):
    ui.s.view = "gone"
    ui.go()
    ui.s.history.clear()  # it was restarted
    pid = ui.s.queued[0][0]
    said = ui.run("--resume", pid)
    assert said.startswith(f"NOT FETCHED: ComfyUI does not know {pid} any more") and "--not-made 1" in said and "--asked 1" in said
    assert [(u["take"], u["request_id"]) for u in fp.unanswered(ui.jd)] == [(1, pid)] and ui.off() == [(1, "asked", USD)]
    assert ui.go().startswith("NOT SENT: Version 1") and len(ui.s.queued) == 1
    video = touch(tmp_path / "output/seedance_1.mp4", VIDEO)
    assert (fp.main(["take", str(ui.p), "j", "add", str(video), "--asked", "1", "--request-id", "replicates-id"]) or 0) == 0
    assert [(t["usd"], t["request_id"]) for t in ui.takes()] == [(USD, "replicates-id")] and fp.unanswered(ui.jd) == [] == ui.off()


@pytest.mark.parametrize("node, why", [("error", "Replicate 402: out of credit"), ("stopped", "it was stopped in ComfyUI"),
                                       ("nothing", "ComfyUI ended the job and names no video")])
def test_a_job_that_fails_in_the_node_is_a_failed_run_of_an_unknown_price(ui, node, why):
    ui.s.node = node
    assert ui.go() == f"no version was made: {why}"
    [t] = ui.takes()
    assert (t["path"], t["usd"], t["request_id"]) == ("jobs/j/take_1.json", None, ui.s.queued[0][0]) and why in json.dumps(t["notes"])


def test_an_earlier_result_that_comfyui_gives_again_is_said(ui, capsys):
    ui.s.node = "cached"
    assert ui.go() == "" and "gave the video of an earlier run again; nothing was made or billed" in capsys.readouterr().out
    assert [t["usd"] for t in ui.takes()] == [0] and ui.off() == []


@pytest.mark.parametrize("where", ["reference_images", "reference_videos", "reference_audios"])
def test_a_file_outside_the_world_is_never_sent(ui, tmp_path, where):
    touch(tmp_path / "private/me.png", png(70, 70))
    ui.set_job(**{where: [str(tmp_path / "private/me.png")]})
    assert ui.go() == "NOT READY: me.png, which job.json names, lies outside this world. Nothing was read or sent." and ui.s.asked == []


def test_nothing_goes_out_while_comfyui_is_not_there(ui):
    ui.mod.API = "http://127.0.0.1:9"
    assert ui.go().startswith("STOPPED: ComfyUI at http://127.0.0.1:9 gave no answer") and list(ui.jd.glob("take_*")) == []


def test_a_dry_run_asks_nobody_and_writes_nothing(ui):
    before = sorted(ui.p.rglob("*"))
    assert ui.run() == "" and ui.s.asked == [] and sorted(ui.p.rglob("*")) == before
    ui.set_job(model=None)
    spec = json.loads((ui.jd / "job.json").read_text(encoding="utf-8"))
    del spec["seed"]
    touch(ui.jd / "job.json", json.dumps(spec))
    assert ui.run().startswith("NOT READY: job.json has no seed.")


def test_the_other_runner_does_not_fetch_it_and_says_who_does(ui, monkeypatch):
    ui.s.view = "gone"
    ui.go()
    pid = ui.s.queued[0][0]
    monkeypatch.setattr(sys, "argv", ["seedance_http.py", str(ui.jd), "--resume", pid])
    with pytest.raises(SystemExit) as e:
        ui.mod.http.main()
    assert str(e.value) == f"NOT FETCHED: {store.one(ui.jd, 1).comfy}" and f"seedance_comfy.py <job folder> --resume {pid}" in str(e.value)
    touch(ui.jd / "take_2.json", json.dumps({"route": "fal-seedance", "prediction_id": "req-2"}))
    assert ui.run("--resume", "req-2").startswith("NOT FETCHED: this request did not go out through ComfyUI")
    assert ui.run("--resume", "nobodys").startswith("NOT FETCHED: no request of this take has the id nobodys")


def test_only_an_address_of_this_pc_is_taken_and_no_proxy_is_asked(ui, monkeypatch):
    for url in ("http://example.com:8000", "https://localhost:8000", "http://localhost:8000/x", "http://u:p@localhost", "file:///c", "http://localhost.evil.test", "x"):
        with pytest.raises(base.UserError, match="one of this PC"):
            comfy.Comfy(url)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("no_proxy", "")
    assert comfy.Comfy(ui.s.url).waiting() == []


def test_what_a_projects_canvas_tools_take_from_here_still_works(ui):
    """make_wf_js.py and check_wf.py of a project: a picture under its own name with the prefix, and the rates."""
    assert ui.mod.upload(ui.a) == ui.mod.PREFIX + "front.png" == "barsheet_front.png" and ui.s.input == {"barsheet_front.png": ui.a.read_bytes()}
    assert (ui.mod.RATE["480p"], ui.mod.RATE_VIDEO["720p"]) == (0.1028, 0.9676)
