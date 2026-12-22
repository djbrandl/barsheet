"""Tests for phone review (desk/phone.py): what a phone reaches, how it is paired, and how the door closes. Every listener
here is on 127.0.0.1: no home address is ever opened by a test."""
from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from test_film_desk import REPO, Desk, touch

import phone
import server

SAME = {"Sec-Fetch-Site": "same-origin"}
STATIC = REPO / "scripts/film_production/desk/static"


class Phone:
    def __init__(self, desk):
        self.port, self.cookie = desk.app.phone.port, None

    def call(self, method, path, body=None, headers=None, raw=None):
        h = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"} if method == "POST" else {}
        if self.cookie:
            h["Cookie"] = self.cookie
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=raw if raw is not None else json.dumps(body).encode() if body is not None else None, headers=h)
            r = conn.getresponse()
            data = r.read()
            hdrs = {k.lower(): v for k, v in r.getheaders()}
            return r.status, json.loads(data) if data and "json" in hdrs.get("content-type", "") else data, hdrs
        finally:
            conn.close()

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, {} if body is None else body, **kw)

    def pair(self, code):
        status, out, hdrs = self.post("/api/phone/pair", {"code": code}, headers={"User-Agent": "x iPhone <b>"})
        if status == 200:
            self.cookie = hdrs["set-cookie"].split(";")[0]
        return status, out, hdrs

    def take(self, world="alpha", n=0):
        status, got, _ = self.get("/api/phone/takes")
        assert status == 200
        return next(w for w in got["worlds"] if w["name"] == world)["takes"][n]


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path, phone_options={"addresses": lambda: ["127.0.0.1"], "port": 0})
    yield d
    d.close()


def press(desk, what, body=None, headers=SAME):
    return desk.post(f"/api/phone/{what}", body, headers=headers)


def turn_on(desk) -> dict:
    status, st, _ = press(desk, "on", {"address": "127.0.0.1"})
    assert status == 200, st
    return st


@pytest.fixture
def paired(desk):
    code = turn_on(desk)["code"]["code"]
    p = Phone(desk)
    assert p.pair(code)[0] == 200
    return desk, p


def rule(p, take, verdict="approve", world="alpha", **more):
    return p.post(f"/api/projects/{world}/takes/verdict",
                  {"job": take["job"], "take": take["take"], "verdict": verdict, "seen": take["seen"], **more})


def closed(port) -> bool:
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(("127.0.0.1", port)) != 0


# --------------------------------------------------------------------------- the desk's side
def test_it_is_off_until_the_directors_press_on_the_desks_own_page(desk):
    status, st, _ = desk.get("/api/phone", headers=SAME)
    assert status == 200 and st == {"on": False, "url": None, "addresses": ["127.0.0.1"], "code": None, "phones": [], "said": ""}
    assert desk.get("/api/health")[1]["phone"] is False
    for h in ({}, {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "cross-site"}):
        assert desk.get("/api/phone", headers=h)[0] == 403
        assert press(desk, "on", {"address": "127.0.0.1"}, headers=h)[0] == 403
    assert desk.post("/api/%70hone/on", {"address": "127.0.0.1"}, headers=SAME)[0] == 404
    for what in ("code", "nonsense"):
        assert press(desk, what)[0] in (404, 409)
    assert not desk.app.phone.on
    st = turn_on(desk)
    assert st["on"] and re.fullmatch(r"\d{6}", st["code"]["code"]) and 0 < st["code"]["seconds"] <= phone.CODE_S
    assert desk.get("/api/health")[1]["phone"] is True
    assert press(desk, "on", {"address": "127.0.0.1"})[0] == 409


@pytest.mark.parametrize("address", ["0.0.0.0", "", None, "8.8.8.8", "::", 5, ["127.0.0.1"], "localhost"])
def test_only_an_address_this_pc_has_at_home_can_be_opened(desk, address):
    assert press(desk, "on", {"address": address})[0] == 400 and not desk.app.phone.on


def test_the_addresses_offered_are_home_ones_and_only_home_devices_are_answered(monkeypatch):
    monkeypatch.setattr(phone.socket, "gethostbyname_ex",
                        lambda n: (n, [], ["127.0.0.1", "169.254.3.4", "100.64.0.9", "81.2.3.4", "192.168.7.7", "172.32.0.1"]))
    got = phone.home_addresses()
    assert "192.168.7.7" in got and all(phone.is_home(a) for a in got)
    assert not any(a in got for a in ("127.0.0.1", "169.254.3.4", "100.64.0.9", "81.2.3.4", "172.32.0.1"))
    lan = phone.Listener.__new__(phone.Listener)
    lan.nets = phone.HOME_NETS
    assert lan.verify_request(None, ("192.168.1.9", 1)) and lan.verify_request(None, ("10.1.2.3", 1))
    assert not any(lan.verify_request(None, (ip, 1)) for ip in ("8.8.8.8", "100.64.0.9", "127.0.0.1", "169.254.3.4"))


def test_a_taken_port_is_said_in_a_sentence(desk):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        desk.app.phone.want_port = s.getsockname()[1]
        status, out, _ = press(desk, "on", {"address": "127.0.0.1"})
    assert status == 409 and "another program" in out["error"] and not desk.app.phone.on


def test_turning_it_on_waits_for_a_turn_but_closing_never_does(desk):
    turn_on(desk)
    desk.app.runs["alpha"] = object()
    try:
        assert press(desk, "code")[0] == 409
        assert press(desk, "off")[0] == 200
        assert press(desk, "on", {"address": "127.0.0.1"})[0] == 409
    finally:
        desk.app.runs.clear()


def test_off_closes_the_port_and_forgets_every_phone(paired):
    desk, p = paired
    port = p.port
    st = press(desk, "off")[1]
    assert not st["on"] and st["phones"] == [] and st["code"] is None and closed(port)
    desk.app.phone.want_port = port  # the same port opens again at once
    turn_on(desk)
    assert p.get("/api/phone/takes")[0] == 401
    assert desk.get("/api/health")[0] == 200
    desk.app.shutdown()
    assert closed(port)


def test_a_removed_phone_is_out_and_the_others_stay(paired):
    desk, p = paired
    q = Phone(desk)
    assert q.pair(press(desk, "code")[1]["code"]["code"])[0] == 200
    phones = desk.get("/api/phone", headers=SAME)[1]["phones"]
    assert [x["name"] for x in phones] == ["iPhone", "iPhone"]  # fixed words, never the phone's own text
    assert press(desk, "remove", {"id": "nobody"})[0] == press(desk, "remove", {"id": 5})[0] == 200
    assert len(press(desk, "remove", {"id": phones[0]["id"]})[1]["phones"]) == 1
    assert (p.get("/api/phone/takes")[0], q.get("/api/phone/takes")[0]) == (401, 200)


def wait_off(desk) -> str:
    for _ in range(100):
        if not desk.app.phone.on:
            return desk.app.phone.said
        time.sleep(0.05)
    raise AssertionError("it stayed on")


def test_it_turns_itself_off_after_a_sleep(paired):
    desk, _ = paired
    desk.app.phone.beat = time.time() - phone.SLEPT_S - 5
    assert "slept" in wait_off(desk)
    assert "slept" in desk.get("/api/phone", headers=SAME)[1]["said"]
    turn_on(desk)
    assert desk.app.phone.said == ""


def test_it_turns_itself_off_when_the_pc_left_the_network_but_not_on_a_short_drop(paired):
    desk, _ = paired
    door, listener = desk.app.phone, desk.app.phone.server
    door.addresses = lambda: []
    door.look_at = 0
    door.watch(listener)
    assert door.on and door.missing
    door.addresses, door.look_at = (lambda: ["127.0.0.1"]), 0
    door.watch(listener)
    assert door.on and door.missing is None
    door.addresses, door.look_at, door.missing = (lambda: []), 0, time.time() - phone.GONE_S
    door.watch(listener)
    assert "left that network" in wait_off(desk)


# --------------------------------------------------------------------------- pairing
def test_an_unpaired_phone_gets_the_page_and_nothing_of_a_film(desk):
    st = turn_on(desk)
    p = Phone(desk)
    status, page, hdrs = p.get("/")
    assert status == 200 and b"phone.js" in page and "frame-ancestors 'none'" in hdrs["content-security-policy"]
    assert "python" not in hdrs["server"].lower()
    for f in phone.PAGE_FILES:
        assert p.get(f)[0] == 200, f
    assert p.get("/api/phone/takes")[:2] == (401, {"error": phone.UNPAIRED})
    assert p.get("/take/alpha/j_a/1?seen=x")[0] == 401
    for sub in ("verdict", "note"):
        assert p.post(f"/api/projects/alpha/takes/{sub}", {"job": "j_a", "take": 1})[0] == 401
    for cookie in ("barsheet_phone=", "barsheet_phone=x; a", ";;=", "barsheet_phone=" + "a" * 5000, st["code"]["code"]):
        assert p.get("/api/phone/takes", headers={"Cookie": cookie})[0] == 401


def test_a_code_pairs_one_phone_and_its_key_is_kept_from_scripts(desk):
    code = turn_on(desk)["code"]["code"]
    p, q = Phone(desk), Phone(desk)
    status, out, hdrs = p.pair(f" {code[:3]} {code[3:]} ")
    assert status == 200 and out == {"ok": True} and "HttpOnly" in hdrs["set-cookie"] and "SameSite=Strict" in hdrs["set-cookie"]
    key = p.cookie.split("=", 1)[1]
    assert len(key) >= 40 and key not in repr(desk.app.phone.phones)
    assert q.pair(code)[:2] == (403, {"error": phone.WRONG})
    assert desk.get("/api/phone", headers=SAME)[1]["code"] is None


def test_wrong_tries_close_the_code_for_everyone(desk):
    code = turn_on(desk)["code"]["code"]
    wrong = f"{(int(code) + 1) % 10 ** 6:06d}"
    for i, bad in enumerate((wrong, None, "", {"a": 1}, wrong)):
        assert desk.app.phone.code["wrong"] == i
        assert Phone(desk).pair(bad)[:2] == (403, {"error": phone.WRONG})
    assert Phone(desk).pair(code)[0] == 403
    st = desk.get("/api/phone", headers=SAME)[1]
    assert st["code"] is None and "wrong tries" in st["said"]
    st = press(desk, "code")[1]
    assert st["said"] == "" and Phone(desk).pair(st["code"]["code"])[0] == 200


def test_many_wrong_tries_at_once_get_no_more_than_five(desk):
    code = turn_on(desk)["code"]["code"]
    tries = []
    real = phone.hmac.compare_digest
    phone.hmac.compare_digest = lambda a, b: tries.append(1) or real(a, b)
    try:
        ts = [threading.Thread(target=Phone(desk).pair, args=(f"{(int(code) + 1 + i) % 10 ** 6:06d}",)) for i in range(20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    finally:
        phone.hmac.compare_digest = real
    assert len(tries) == phone.CODE_TRIES and desk.app.phone.code is None


def test_a_code_runs_out(desk):
    code = turn_on(desk)["code"]["code"]
    desk.app.phone.code["until"] = time.monotonic()
    assert desk.get("/api/phone", headers=SAME)[1]["code"] is None
    assert Phone(desk).pair(code)[0] == 403


# --------------------------------------------------------------------------- what a phone reaches
def test_nothing_else_of_the_desk_answers_a_paired_phone(paired):
    desk, p = paired
    gets = ["/api/health", "/api/health/tools", "/api/projects", "/api/waiting", "/api/find", "/api/phone", "/api/backups",
            "/api/platform", "/api/platform/thread", "/api/routines", "/api/voices", "/api/symptoms", "/api/price",
            "/media/alpha/jobs/j_a/take_1.mp4", "/media/alpha/production.json", "/media-root/x.mp4", "/static/index.html",
            "/static/js/main.js", "/static/js/claude.js", "/static/../server.py", "/index.html", "/static/phone.html"]
    gets += [f"/api/projects/alpha{s}" for s in ("", "/rev", "/run", "/text?path=notes.md", "/files", "/refs", "/takes",
             "/storyboard", "/timeline", "/threads", "/thread?key=project", "/model", "/story", "/assets", "/job?id=j_a",
             "/affected", "/spend", "/backups", "/edit-list", "/reviews", "/activity", "/activity/preview")]
    for path in gets:
        assert p.get(path)[0] == 404, path
        assert p.call("HEAD", path)[0] == 404, path
    before = desk.ledger()
    posts = ["/api/claude", "/api/claude/stop", "/api/projects", "/api/backups/open", "/api/platform/rule", "/api/phone/on",
             "/api/phone/off", "/api/phone/code", "/api/voices/refresh", "/api/platform/thread/reset", "/"]
    posts += [f"/api/projects/alpha/{s}" for s in ("review", "upload?name=a.png", "cast", "location", "note", "board", "audio",
              "takes/judge", "takes/cap", "check", "set", "archive", "run/prepare", "run/start", "run/resume", "local/prepare",
              "local/start", "review/prepare", "review/start", "voice/prepare", "voice/start", "thread/reset", "thread/learning",
              "takes/%76erdict", "takes/verdict/")]
    for path in posts:
        assert p.post(path, {}, headers=SAME)[0] == 404, path
    for method in ("PUT", "DELETE", "PATCH", "OPTIONS"):
        assert p.call(method, "/api/phone/takes")[0] == 501
    assert desk.ledger() == before


def test_every_way_into_the_desks_handler_is_replaced_and_the_page_has_all_its_files():
    base = server.make_handler(SimpleNamespace(socket_timeout=1))
    mine = phone.make_handler(None, base)
    assert [n for n in dir(base) if n.startswith("do_") and n not in vars(mine)] == []
    todo, seen = ["phone.js"], set()
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        todo += re.findall(r'from "\./([\w./]+)"', (STATIC / "js" / f).read_text(encoding="utf-8"))
    assert {f"/static/js/{f}" for f in seen} == {f for f in phone.PAGE_FILES if f.endswith(".js")}


def test_a_wrong_host_origin_or_site_is_refused(paired):
    desk, p = paired
    for host in ("evil.example", f"localhost:{p.port}", f"127.0.0.1:{desk.port}", ""):
        assert p.get("/api/phone/takes", headers={"Host": host})[0] == 403
        assert p.post("/api/phone/pair", {"code": "1"}, headers={"Host": host})[0] == 403
    for origin in (None, "null", "http://evil.example", f"http://127.0.0.1:{desk.port}"):
        assert p.post("/api/phone/pair", {"code": "1"}, headers={"Origin": origin})[0] == 403
        assert p.post("/api/projects/alpha/takes/note", {}, headers={"Origin": origin})[0] == 403
    for site in ("cross-site", "same-site"):
        assert p.get("/api/phone/takes", headers={"Sec-Fetch-Site": site})[0] == 403
    assert desk.app.phone.code is None  # none of those counted as a try, and the desk does not take the phone's origin
    assert desk.post("/api/projects/alpha/takes/note", {"job": "j_a", "take": 1, "text": "x"},
                     origin=f"http://127.0.0.1:{p.port}")[0] == 403
    assert p.post("/api/phone/pair", raw=b"x" * (phone.MAX_BODY + 1))[0] == 413
    assert p.post("/api/phone/pair", raw=b"[1]")[0] == 400
    assert p.post("/api/phone/pair", {"code": "1"}, headers={"Content-Type": "text/plain"})[0] == 415


# --------------------------------------------------------------------------- the takes
def test_the_phone_lists_the_takes_that_wait_and_plays_only_those(paired):
    desk, p = paired
    waits = [w["take"] for x in desk.get("/api/waiting")[1]["worlds"] for w in x["items"] if w["take"]]
    status, got, _ = p.get("/api/phone/takes")
    assert status == 200 and [(w["name"], w["title"], w["error"]) for w in got["worlds"]] == [("alpha", "Alpha Film", False)]
    t = got["worlds"][0]["takes"][0]
    assert [{"job": x["job"], "n": x["take"]} for x in got["worlds"][0]["takes"]] == waits == [{"job": "j_a", "n": 1}]
    assert t["notes"] == [] and t["gemini"] is None and [s["key"] for s in got["symptoms"]]
    assert str(desk.tmp).replace("\\", "/").lower() not in json.dumps(got).replace("\\\\", "/").lower()
    data = (desk.alpha / "jobs/j_a/take_1.mp4").read_bytes()
    status, clip, hdrs = p.get(t["url"])
    assert (status, clip, hdrs["content-type"], hdrs["cache-control"]) == (200, data, "video/mp4", "no-store")
    status, part, hdrs = p.get(t["url"], headers={"Range": "bytes=2-5"})
    assert (status, part, hdrs["content-range"]) == (206, data[2:6], f"bytes 2-5/{len(data)}")
    for path in ("/take/alpha/j_a/2?seen=" + t["seen"], "/take/alpha/j_a/1", "/take/alpha/j_a/1?seen=0-0", "/take/alpha/j_z/1?seen=x",
                 "/take/alpha/..%2f..%2fproduction.json/1?seen=x", "/take/nope/j_a/1?seen=x", "/take/..%2falpha/j_a/1?seen=x",
                 "/take/%00/j_a/1?seen=x"):
        assert p.get(path)[0] in (404, 409), path


def test_a_verdict_from_the_phone_is_the_directors_and_the_take_leaves(paired):
    desk, p = paired
    t = p.take()
    key = p.get("/api/phone/takes")[1]["symptoms"][0]["key"]
    assert rule(p, t, "reject", symptoms=["nonsense"], note="x")[0] == 400
    status, out, _ = rule(p, t, "reject", note="the hand is wrong", symptoms=[key])
    assert status == 200 and set(out) == {"ok", "notices", "route", "same_failure"} and out["route"][0]["label"]
    take = desk.ledger()["scenes"][0]["jobs"][0]["takes"][0]
    assert take["verdict"] == "rejected" and take["symptoms"] == [key]
    assert (take["notes"][-1]["text"], take["notes"][-1]["by"]) == ("the hand is wrong", "director")
    assert p.get("/api/phone/takes")[1]["worlds"] == []
    assert p.get(t["url"])[0] == 409
    assert rule(p, t)[:2] == (409, {"error": phone.NOT_WAITING})  # it cannot turn a verdict around


def test_a_take_ruled_or_replaced_meanwhile_is_not_ruled_again(paired):
    desk, p = paired
    t = p.take()
    for seen in (None, "", "0-0", 5):
        assert rule(p, {**t, "seen": seen})[0] == 409
    assert rule(p, {**t, "take": 2})[0] == 409
    clip = desk.alpha / "jobs/j_a/take_1.mp4"
    clip.write_bytes(clip.read_bytes() + b"more")
    assert rule(p, t)[0] == 409 and p.get(t["url"])[0] == 409
    t = p.take()
    assert desk.post("/api/projects/alpha/takes/verdict", {"job": "j_a", "take": 1, "verdict": "reject", "note": "no"})[0] == 200
    assert rule(p, t)[0] == 409
    assert desk.ledger()["scenes"][0]["jobs"][0]["takes"][0]["verdict"] == "rejected"


def test_two_phones_ruling_at_once_leave_one_verdict(paired):
    desk, p = paired
    t, got = p.take(), []
    ts = [threading.Thread(target=lambda v=v: got.append(rule(p, t, v, note="n")[0])) for v in ("approve", "reject")]
    [x.start() for x in ts]
    [x.join() for x in ts]
    assert sorted(got) == [200, 409]


def test_a_verdict_waits_for_a_running_turn(paired):
    desk, p = paired
    t = p.take()
    desk.app.runs["alpha"] = object()
    try:
        assert rule(p, t)[:2] == (409, {"error": phone.TURN_ON_DESK})
    finally:
        desk.app.runs.clear()
    assert rule(p, t)[0] == 200


def test_a_note_is_kept_at_its_moment(paired):
    desk, p = paired
    t = p.take()
    url, body = "/api/projects/alpha/takes/note", {"job": "j_a", "take": 1, "seen": t["seen"]}
    assert p.post(url, {**body, "text": "--t=9 \"hold\" <b>", "t": 1.25})[:2] == (200, {"ok": True})
    assert p.post(url, {**body, "text": "  "})[0] == 400
    assert p.post(url, {**body, "text": "x", "t": -1})[0] == 400
    assert p.post(url, {**body, "text": "x" * 4001})[0] == 400
    assert p.post(url, {**body, "take": 2, "text": "x"})[0] == 409
    assert [(n["t"], n["text"], n["by"]) for n in p.take()["notes"]] == [(1.25, '--t=9 "hold" <b>', "director")]
    assert p.take()["seen"] == t["seen"]  # a note does not change the card


def test_a_take_without_a_video_here_is_named_and_not_ruled(paired):
    desk, p = paired
    path = desk.alpha / "production.json"
    outside = touch(desk.tmp.parent / f"{desk.tmp.name}_outside.mp4", b"x")
    for stored in ("jobs/j_a/gone.mp4", "refs/hall.png", "notes.md", "production.json", "", None, 7, "../..", str(outside)):
        led = json.loads(path.read_text(encoding="utf-8"))
        led["scenes"][0]["jobs"][0]["takes"][0]["path"] = stored
        path.write_text(json.dumps(led), encoding="utf-8")
        status, got, _ = p.get("/api/phone/takes")
        assert status == 200, stored
        w = got["worlds"][0]
        if not w["error"]:
            t = w["takes"][0]
            assert t["url"] is None and t["seen"] is None, stored
            assert rule(p, t)[0] == 409 and p.get("/take/alpha/j_a/1?seen=")[0] == 409, stored
    outside.unlink()


def test_a_world_that_cannot_be_read_is_named_without_its_reason(paired):
    desk, p = paired
    touch(desk.projects / "broken/production.json", "{not json")
    got = {w["name"]: w for w in p.get("/api/phone/takes")[1]["worlds"]}
    assert got["broken"] == {"name": "broken", "title": "broken", "error": True, "takes": []} and got["alpha"]["takes"]


def held(desk, act, call):
    """call() waits at the world's lock while act() happens; its answer."""
    got = []
    with desk.app.project_lock("alpha"):
        t = threading.Thread(target=lambda: got.append(call()))
        t.start()
        time.sleep(0.5)
        act()
    t.join(30)
    return got


@pytest.mark.parametrize("what", ["remove", "off", "turn", "replaced"])
def test_what_changes_while_a_verdict_waits_its_turn_still_refuses_it(paired, what):
    desk, p = paired
    t, before = p.take(), desk.ledger()
    door = desk.app.phone
    act = {"remove": lambda: door.remove(next(iter(door.phones))), "off": door.off,
           "turn": lambda: desk.app.runs.update(alpha=object()),
           "replaced": lambda: (desk.alpha / "jobs/j_a/take_1.mp4").write_bytes(b"another")}[what]

    def call():
        try:
            return rule(p, t)[0]
        except (OSError, http.client.HTTPException):  # its connection was cut
            return 0
    try:
        assert held(desk, act, call)[0] in (0, 401, 409)
    finally:
        desk.app.runs.clear()
    assert desk.ledger() == before


def test_a_note_of_a_phone_removed_meanwhile_is_not_kept(paired):
    desk, p = paired
    t, before = p.take(), desk.ledger()
    door = desk.app.phone

    def call():
        try:
            return p.post("/api/projects/alpha/takes/note", {"job": "j_a", "take": 1, "text": "x", "seen": t["seen"]})[0]
        except (OSError, http.client.HTTPException):
            return 0
    assert held(desk, lambda: door.remove(next(iter(door.phones))), call)[0] in (0, 401)
    assert desk.ledger() == before


def test_removing_a_phone_cuts_only_its_own_connections(paired):
    desk, p = paired
    q = Phone(desk)
    assert q.pair(press(desk, "code")[1]["code"]["code"])[0] == 200
    t = q.take()
    door = desk.app.phone
    got = held(desk, lambda: door.remove(next(iter(door.phones))), lambda: rule(q, t)[0])
    assert got == [200] and p.get("/api/phone/takes")[0] == 401


def test_a_world_that_is_missing_or_broken_answers_alike_and_leaks_nothing(paired):
    desk, p = paired
    touch(desk.projects / "broken/production.json", "{not json")
    (desk.projects / "plain").mkdir()
    for world in ("broken", "plain", "nope"):
        assert p.get(f"/take/{world}/j_a/1?seen=x")[:2] == (409, {"error": phone.NOT_WAITING}), world
        for sub in ("verdict", "note"):
            assert p.post(f"/api/projects/{world}/takes/{sub}", {"job": "j_a", "take": 1, "seen": "x", "text": "x",
                          "verdict": "approve"})[:2] == (409, {"error": phone.NOT_WAITING}), world


@pytest.mark.parametrize("notes", ["words", ["words", None, 3], {"text": "x"}, None])
def test_odd_notes_do_not_hide_a_world(paired, notes):
    desk, p = paired
    path = desk.alpha / "production.json"
    led = json.loads(path.read_text(encoding="utf-8"))
    led["scenes"][0]["jobs"][0]["takes"][0]["notes"] = notes
    path.write_text(json.dumps(led), encoding="utf-8")
    assert p.take()["notes"] == []


def test_a_clip_outside_its_own_world_is_not_played(paired):
    desk, p = paired
    touch(desk.projects / "beta/jobs/x.mp4", b"x")
    path = desk.alpha / "production.json"
    led = json.loads(path.read_text(encoding="utf-8"))
    led["scenes"][0]["jobs"][0]["takes"][0]["path"] = "../beta/jobs/x.mp4"
    path.write_text(json.dumps(led), encoding="utf-8")
    assert p.take()["url"] is None


def test_one_device_cannot_hold_every_connection(desk):
    turn_on(desk)
    idle = [socket.create_connection(("127.0.0.1", desk.app.phone.port)) for _ in range(phone.MAX_CONNECTIONS + 5)]
    try:
        time.sleep(0.5)
        assert len(desk.app.phone.server.live) == phone.MAX_EACH
    finally:
        [s.close() for s in idle]


def test_a_crowd_of_idle_connections_does_not_touch_the_desk(desk):
    turn_on(desk)
    port = desk.app.phone.port
    idle = [socket.create_connection(("127.0.0.1", port)) for _ in range(phone.MAX_CONNECTIONS + 5)]
    try:
        assert desk.get("/api/health")[0] == 200
        assert press(desk, "off")[0] == 200 and closed(port)
    finally:
        [s.close() for s in idle]
