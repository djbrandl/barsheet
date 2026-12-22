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

import home_net
import phone
import server

SAME = {"Sec-Fetch-Site": "same-origin"}
STATIC = REPO / "scripts/film_production/desk/static"
NET = ("192.168.1.1", "aa-aa-aa-aa-aa-aa")
HERE = {"address": "127.0.0.1", "adapter": "Wi-Fi", "offer": True, "home": True, "network": NET}


class Phone:
    def __init__(self, desk, ip="127.0.0.1"):
        self.port, self.cookie, self.ip = desk.app.phone.port, None, ip

    def call(self, method, path, body=None, headers=None, raw=None):
        h = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"} if method == "POST" else {}
        if self.cookie:
            h["Cookie"] = self.cookie
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30, source_address=(self.ip, 0))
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
    d = Desk(tmp_path, phone_options={"addresses": lambda: [HERE], "port": 0})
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
    assert status == 200 and st == {"on": False, "url": None, "code": None, "phones": [], "said": "",
                                    "addresses": [{"address": "127.0.0.1", "adapter": "Wi-Fi", "home": True}]}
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


def adapter(name, ip, gateway=None, kind=home_net.ETHERNET, about="Intel Ethernet", physical=None):
    """physical: what Windows says of the adapter (None: nothing, so its names decide)."""
    return {"name": name, "about": about, "kind": kind, "addresses": [ip], "gateways": [gateway] if gateway else [],
            "hardware": None, "physical": physical}


LAN = adapter("Ethernet", "192.168.1.5", "192.168.1.1")
AIR = adapter("Wi-Fi", "192.168.1.9", "192.168.1.1", home_net.WIFI, "Intel Wi-Fi 6E")
VPNS = [adapter("Local Area Connection", "10.8.0.2", "10.8.0.1", about="TAP-Windows Adapter V9 for OpenVPN Connect"),
        adapter("Work", "10.9.0.2", kind=23, about="WAN Miniport"),
        adapter("wg0", "10.7.0.2", "10.7.0.1", kind=53, about="WireGuard Tunnel")]
MACHINES = [adapter("vEthernet (Default Switch)", "172.20.0.1", about="Hyper-V Virtual Ethernet Adapter"),
            adapter("VirtualBox Host-Only Network", "192.168.56.1", about="VirtualBox Host-Only Ethernet Adapter")]


@pytest.mark.parametrize("rows, offered, home", [
    ([*VPNS, LAN, *MACHINES], ["192.168.1.5"], "192.168.1.5"),
    ([adapter("vEthernet (External)", "192.168.1.6", "192.168.1.1", about="Hyper-V Virtual Ethernet Adapter #2"), *MACHINES],
     ["192.168.1.6"], "192.168.1.6"),  # Hyper-V's outside switch holds the home gateway
    ([LAN, AIR, *VPNS], ["192.168.1.5", "192.168.1.9"], None),  # two ways home: the director chooses
    ([adapter("Ethernet", "192.168.1.5"), *VPNS, *MACHINES], ["192.168.1.5"], None),  # no gateway anywhere real
    ([adapter("Ethernet", "81.2.3.4", "81.2.3.1"), adapter("x", "169.254.3.4"), adapter("y", "172.32.0.1")], [], None),
    (VPNS + MACHINES, [], None), ([], [], None),
    # a VPN no list knows, which shows itself as a network card with a gateway: Windows says it is no hardware
    ([adapter("Quiet Hours", "10.6.0.2", "10.6.0.1", about="Quiet Hours Adapter", physical=False),
      adapter("Ethernet", "192.168.1.5", "192.168.1.1", physical=True)], ["192.168.1.5"], "192.168.1.5"),
    ([adapter("Quiet Hours", "10.6.0.2", "10.6.0.1", about="Quiet Hours Adapter", physical=False)], [], None),
    ([adapter("vEthernet (External)", "192.168.1.6", "192.168.1.1", about="Hyper-V Virtual Ethernet Adapter #2", physical=False),
      adapter("vEthernet (Default Switch)", "172.20.0.1", about="Hyper-V Virtual Ethernet Adapter", physical=False)],
     ["192.168.1.6"], "192.168.1.6"),
    ([adapter("vpn room", "192.168.1.5", "192.168.1.1", physical=True)], ["192.168.1.5"], "192.168.1.5"),  # a card, renamed
    ([adapter("Ethernet 2", "10.8.0.2", "10.8.0.1", about="TAP-Windows Adapter V9", physical=True)], [], None),
])
def test_only_the_home_networks_address_is_offered_and_never_a_vpns(desk, monkeypatch, rows, offered, home):
    monkeypatch.setattr(home_net, "adapters", lambda: rows)
    desk.app.phone.addresses = home_net.home_addresses
    got = desk.get("/api/phone", headers=SAME)[1]["addresses"]
    assert [a["address"] for a in got] == offered and all(a["adapter"] for a in got)
    assert [a["address"] for a in got if a["home"]] == ([home] if home else [])
    for ip in [ip for a in rows for ip in a["addresses"] if ip not in offered]:  # nor opened by a hand-made request
        assert press(desk, "on", {"address": ip})[0] == 400


def test_addresses_whose_adapters_cannot_be_read_are_offered_as_not_known(monkeypatch):
    monkeypatch.setattr(home_net, "adapters", lambda: None)
    monkeypatch.setattr(home_net.socket, "gethostbyname_ex", lambda n: (n, [], ["127.0.0.1", "81.2.3.4", "192.168.7.7"]))
    assert home_net.home_addresses() == [{"address": "192.168.7.7", "adapter": None, "offer": True, "home": False,
                                          "network": None}]


@pytest.mark.skipif(not hasattr(home_net.ctypes, "WinDLL"), reason="Windows only")
def test_this_pcs_adapters_are_read():
    rows = home_net.adapters()
    assert rows is not None and any("127.0.0.1" in a["addresses"] for a in rows)
    assert all(a["name"] and set(a) == {"name", "about", "kind", "addresses", "gateways", "hardware", "physical"} for a in rows)
    assert all(a["physical"] is False for a in rows if a["name"].startswith("Loopback"))
    assert {a["physical"] for a in rows} <= {True, False}  # Windows says it of each: the names are only what is left


def test_only_home_devices_are_answered():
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
    assert [x["name"] for x in phones] == ["iPhone", "iPhone 2"]  # fixed words, never the phone's own text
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
    door.addresses, door.look_at = (lambda: [{**HERE, "offer": False, "home": False}]), 0  # there, though no longer offered
    door.watch(listener)
    assert door.on and door.missing is None
    door.addresses, door.look_at = (lambda: [{**HERE, "network": (None, None)}]), 0  # the router restarts
    door.watch(listener)
    assert door.on and door.missing
    door.addresses, door.look_at, door.missing = (lambda: []), 0, time.monotonic() - phone.GONE_S
    door.watch(listener)
    assert "left that network" in wait_off(desk)


@pytest.mark.parametrize("was, now, stays", [
    (NET, ("192.168.1.254", NET[1]), False), (NET, (NET[0], "bb-bb-bb-bb-bb-bb"), False),  # the same address, elsewhere
    ((None, None), NET, False), (NET, (NET[0], None), True), ((NET[0], None), NET, True), (None, NET, True), (NET, NET, True),
])
def test_another_network_with_the_same_address_is_noticed(desk, was, now, stays):
    door = desk.app.phone
    door.addresses = lambda: [{**HERE, "network": was}]
    turn_on(desk)
    door.addresses, door.look_at = (lambda: [{**HERE, "network": now}]), 0
    if stays:
        time.sleep(1.2)
        assert door.on and door.network == (now if now[1] else was)
    else:
        assert "another network" in wait_off(desk)


def broken_look():
    raise RuntimeError("no adapters today")


@pytest.mark.parametrize("fault", ["the look fails", "the adapters cannot be read", "the loop itself ends"])
def test_whatever_goes_wrong_in_the_watch_closes_the_port_and_the_desk_says_so(paired, monkeypatch, fault):
    desk, p = paired
    door = desk.app.phone
    if fault == "the loop itself ends":
        door.watch = lambda server: broken_look()
    else:
        door.addresses = broken_look if fault == "the look fails" else (lambda: [{**HERE, "network": None}])
        door.look_at = 0
    assert "turned itself off" in wait_off(desk)
    door.addresses = lambda: [HERE]
    st = desk.get("/api/phone", headers=SAME)[1]
    assert (st["on"], st["url"], st["phones"]) == (False, None, []) and closed(p.port)
    assert desk.get("/api/health")[1]["phone"] is False


def test_the_sleep_it_claims_to_notice_is_seconds():
    assert phone.SLEPT_S <= 10 and phone.LOOK_S <= 5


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
    # over plain http a phone's browser sends no Sec-Fetch-Site: every refusal above came without it, from Host and Origin
    for site in ("cross-site", "same-site"):
        assert p.get("/api/phone/takes", headers={"Sec-Fetch-Site": site})[0] == 403
    assert desk.app.phone.code is None  # none of those counted as a try, and the desk does not take the phone's origin
    assert desk.post("/api/projects/alpha/takes/note", {"job": "j_a", "take": 1, "text": "x"},
                     origin=f"http://127.0.0.1:{p.port}")[0] == 403
    assert p.post("/api/phone/pair", raw=b"x" * (phone.MAX_BODY + 1))[0] == 413
    assert p.post("/api/phone/pair", raw=b"[1]")[0] == 400
    assert p.post("/api/phone/pair", {"code": "1"}, headers={"Content-Type": "text/plain"})[0] == 415


def test_a_body_that_is_too_large_is_answered_and_not_cut_off(paired):
    """The refusal goes out before the body is in: closed at once, Windows resets the connection and the answer is lost."""
    _, p = paired
    with socket.create_connection(("127.0.0.1", p.port), timeout=10) as s:
        s.sendall(f"POST /api/phone/pair HTTP/1.1\r\nHost: 127.0.0.1:{p.port}\r\nOrigin: http://127.0.0.1:{p.port}\r\n"
                  f"Content-Type: application/json\r\nContent-Length: {phone.MAX_BODY + 1}\r\n\r\n".encode())
        for part in (phone.MAX_BODY, 1):
            time.sleep(0.4)
            s.sendall(b"x" * part)
        time.sleep(0.4)
        got = b""
        while chunk := s.recv(65536):  # to the end: the connection is closed after a refused body
            got += chunk
    assert b" 413 " in got.split(b"\r\n")[0] and got.endswith(b"the body is too large\"}")


def test_a_phones_key_works_from_the_address_that_paired_and_a_second_one_is_shown(paired):
    desk, p = paired
    thief = Phone(desk, "127.0.0.2")
    t = p.take()
    assert desk.get("/api/health")[1]["phone_alert"] is False
    thief.cookie = p.cookie
    assert thief.get("/api/phone/takes")[0] == 401 and thief.get(t["url"])[0] == 401 and rule(thief, t)[0] == 401
    row = desk.get("/api/phone", headers=SAME)[1]["phones"][0]
    assert row["other"]["address"] == "127.0.0.2" and row["other"]["at"] and "key" not in row
    assert desk.get("/api/health")[1]["phone_alert"] is True
    assert p.take() == t  # the phone itself goes on
    assert press(desk, "remove", {"id": row["id"]})[0] == 200
    assert desk.get("/api/health")[1]["phone_alert"] is False


@pytest.mark.parametrize("target", ["//[x", "//[::1", "http://[\x1bEVIL", "/take/%5B/%00/1?seen=%1b[31m", "/api/projects/%0a/takes/note"])
def test_a_malformed_address_is_not_found_and_reaches_no_log(paired, caplog, target):
    desk, p = paired
    with socket.create_connection(("127.0.0.1", p.port)) as s:
        s.sendall(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{p.port}\r\nConnection: close\r\n\r\n".encode())
        got = s.makefile("rb").read()
    assert got.split(b" ")[1] in (b"404", b"401"), got[:80]
    assert "Traceback" not in caplog.text and "\x1b" not in caplog.text


def test_what_a_phone_sent_is_escaped_in_the_log(paired, caplog):
    desk, p = paired
    desk.app.unread("a\x1b[31m\nb", ValueError("x"))
    assert "'a\\x1b[31m\\nb'" in caplog.text and "\x1b" not in caplog.text


def test_an_aborted_connection_writes_no_traceback(paired, caplog):
    caplog.set_level("INFO")
    desk, p = paired
    for _ in range(3):
        s = socket.create_connection(("127.0.0.1", p.port))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00")  # close with a reset
        s.sendall(b"GET / HT")
        s.close()
    time.sleep(0.5)
    listener = desk.app.phone.server
    for exc in (ConnectionResetError(), TimeoutError(), BrokenPipeError()):
        try:
            raise exc
        except OSError:
            listener.handle_error(None, ("127.0.0.1", 1))
    assert "Traceback" not in caplog.text and "ended early" in caplog.text
    try:
        raise KeyError("a fault of the desk's own")
    except KeyError:
        listener.handle_error(None, ("127.0.0.1", 1))
    assert "Traceback" in caplog.text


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
    for odd in ("bytes=" + "9" * 5000 + "-", "bytes=-" + "9" * 5000, "bytes=0-" + "9" * 5000):  # int() refuses these
        assert p.get(t["url"], headers={"Range": odd})[:2] == (416, b"")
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
    assert status == 200 and set(out) == {"ok", "notices", "route", "same_failure", "undo"} and out["route"][0]["label"]
    take = desk.ledger()["scenes"][0]["jobs"][0]["takes"][0]
    assert take["verdict"] == "rejected" and take["symptoms"] == [key]
    assert (take["notes"][-1]["text"], take["notes"][-1]["by"]) == ("the hand is wrong", "director")
    assert p.get("/api/phone/takes")[1]["worlds"] == []
    assert p.get(t["url"])[0] == 409
    assert rule(p, t)[:2] == (409, {"error": phone.NOT_WAITING})  # it cannot turn a verdict around


def undo(p, key):
    return p.post("/api/phone/undo", {"id": key})[:2]


@pytest.mark.parametrize("verdict, more", [("approve", {}), ("reject", {}), ("reject", {"note": "the hand"})])
def test_a_verdict_is_undone_from_the_phone_that_gave_it_and_the_take_waits_again(paired, verdict, more):
    desk, p = paired
    said = lambda: [desk.ledger()["scenes"][0]["jobs"][0]["takes"][0].get(k) or None for k in ("verdict", "notes", "symptoms")]
    t, was = p.take(), said()
    status, out, _ = rule(p, t, verdict, **more)  # a rejection needs no reason
    assert status == 200 and out["undo"]["seconds"] == phone.UNDO_S
    assert p.get("/api/phone/takes")[1]["worlds"] == []
    assert undo(p, out["undo"]["id"]) == (200, {"ok": True})
    assert said() == was and p.take() == t
    assert [e.get("phone") for e in desk.ledger()["log"][-2:]] == ["iPhone", "iPhone"]
    assert undo(p, out["undo"]["id"]) == (409, {"error": phone.TOO_LATE})  # once
    assert rule(p, t, verdict)[0] == 200


def test_only_the_phones_own_verdict_can_be_undone_and_only_for_a_while(paired):
    desk, p = paired
    q = Phone(desk)
    assert q.pair(press(desk, "code")[1]["code"]["code"])[0] == 200
    key = rule(p, p.take())[1]["undo"]["id"]
    late = (409, {"error": phone.TOO_LATE})
    log = len(desk.ledger()["log"])
    for given in (None, "", 1, [key], str(log), "x" * 5000):  # never a change by its number
        assert undo(p, given) == late
    assert undo(q, key) == late and undo(Phone(desk), key)[0] == 401
    assert p.post("/api/phone/undo", {"id": key}, headers={"Origin": "http://192.168.1.7:8807"})[0] == 403
    desk.app.runs["alpha"] = object()
    try:
        assert undo(p, key) == (409, {"error": phone.TURN_ON_DESK})
    finally:
        desk.app.runs.clear()
    desk.app.phone.undos[key]["until"] = time.monotonic()
    assert undo(p, key) == late and len(desk.ledger()["log"]) == log


def test_a_take_ruled_at_the_desk_since_is_not_undone_from_the_phone(paired):
    desk, p = paired
    key = rule(p, p.take())[1]["undo"]["id"]
    assert desk.post("/api/projects/alpha/takes/verdict", {"job": "j_a", "take": 1, "verdict": "reject"})[0] == 200
    assert undo(p, key) == (409, {"error": phone.TOO_LATE})
    assert desk.ledger()["scenes"][0]["jobs"][0]["takes"][0]["verdict"] == "rejected"


def test_a_removed_phones_undo_goes_with_it(paired):
    desk, p = paired
    door = desk.app.phone
    rule(p, p.take())
    assert len(door.undos) == 1
    door.remove("nobody")
    assert len(door.undos) == 1
    door.remove(next(iter(door.phones)))
    assert door.undos == {}
    q = Phone(desk)
    assert q.pair(press(desk, "code")[1]["code"]["code"])[0] == 200  # it takes the same name
    door.can_undo("iPhone", "alpha", 1)
    door.off()
    assert door.undos == {}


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


def test_the_history_says_which_phone_a_verdict_and_a_note_came_from(paired):
    desk, p = paired
    q = Phone(desk)
    assert q.pair(press(desk, "code")[1]["code"]["code"])[0] == 200
    assert [x["name"] for x in desk.get("/api/phone", headers=SAME)[1]["phones"]] == ["iPhone", "iPhone 2"]
    t = p.take()
    assert q.post("/api/projects/alpha/takes/note", {"job": "j_a", "take": 1, "seen": t["seen"], "text": "there"})[0] == 200
    assert rule(p, t)[0] == 200
    assert desk.post("/api/projects/alpha/takes/note", {"job": "j_a", "take": 1, "text": "at the desk"})[0] == 200
    for item in ("take:j_a/1", "job:j_a", "project"):
        got = desk.get(f"/api/projects/alpha/activity?item={item}")[1]["changes"][:3]
        assert [(c["by"], c["phone"]) for c in got] == [("director", None), ("director", "iPhone"), ("director", "iPhone 2")]
    log = desk.ledger()["log"]
    assert [e.get("phone") for e in log[-3:]] == ["iPhone 2", "iPhone", None]
    assert all("phone" not in e for e in log[:-3])
    code, out, _ = desk.app.run_tool("fp.py", ["history", str(desk.projects / "alpha"), "--item", "job:j_a"])
    assert code == 0 and "director by phone (iPhone): " in out and "director by phone (iPhone 2): " in out


def test_only_a_press_through_the_desk_can_carry_a_phones_name(monkeypatch):
    fp = phone.fp
    monkeypatch.setenv(fp.PHONE_MARK, "iPhone")
    for pressed, turn, want in (("1", None, "iPhone"), (None, None, None), ("1", "1", None)):
        for mark, value in ((fp.PRESS_MARK, pressed), (fp.PANEL_MARK, turn)):
            monkeypatch.setenv(mark, value) if value else monkeypatch.delenv(mark, raising=False)
        assert fp.from_phone() == want


def test_the_dialog_and_the_guide_say_what_windows_keeps_and_how_to_take_it_back():
    dialog = (STATIC / "js/phonedesk.js").read_text(encoding="utf-8")
    guide = (REPO / "pipelines/film/references/desk.md").read_text(encoding="utf-8").split("## Phone review")[1].split("\n## ")[0]
    for text in (dialog, guide):
        for said in ("stays after Turn off", "every program", "every port", "Cancel leaves", "Windows does not ask again",
                     "Allow an app through firewall", "Remove", "guest network"):
            assert said in text, said


def test_a_phones_page_gives_up_on_an_answer_after_twenty_seconds():
    page = (STATIC / "js/phone.js").read_text(encoding="utf-8")
    assert "patience.ms = 20000" in page and "Check at the desk" in page
    others = [f.name for f in (STATIC / "js").rglob("*.js") if "patience.ms =" in f.read_text(encoding="utf-8")]
    assert others == ["phone.js"]  # a run or a check on the desk may take minutes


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


@pytest.mark.parametrize("what", ["remove", "off", "turn"])
def test_what_changes_while_an_undo_waits_its_turn_still_refuses_it(paired, what):
    desk, p = paired
    key = rule(p, p.take())[1]["undo"]["id"]
    before, door = desk.ledger(), desk.app.phone
    act = {"remove": lambda: door.remove(next(iter(door.phones))), "off": door.off, "turn": lambda: desk.app.runs.update(alpha=object())}[what]

    def call():
        try:
            return undo(p, key)[0]
        except (OSError, http.client.HTTPException):  # its connection was cut
            return 0
    try:
        assert held(desk, act, call)[0] in (0, 401, 409)
    finally:
        desk.app.runs.clear()
    assert desk.ledger() == before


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
    idle = [socket.create_connection(("127.0.0.1", desk.app.phone.port)) for _ in range(phone.MAX_EACH + 20)]
    try:
        time.sleep(0.5)
        assert len(desk.app.phone.server.live) == phone.MAX_STRANGER
    finally:
        [s.close() for s in idle]


def test_two_devices_that_hold_every_connection_they_can_leave_room_for_a_new_phone(desk):
    code = turn_on(desk)["code"]["code"]
    idle = [socket.create_connection(("127.0.0.1", desk.app.phone.port), source_address=(ip, 0))
            for ip in ("127.0.0.3", "127.0.0.4") for _ in range(phone.MAX_EACH)]
    try:
        time.sleep(0.5)
        p = Phone(desk)
        assert p.get("/")[0] == 200 and p.pair(code)[0] == 200
    finally:
        [s.close() for s in idle]


def playing(p, t) -> socket.socket:
    """A clip the phone has asked for and reads no further than its first bytes."""
    s = socket.create_connection(("127.0.0.1", p.port), timeout=10)
    s.sendall(f"GET {t['url']} HTTP/1.1\r\nHost: 127.0.0.1:{p.port}\r\nCookie: {p.cookie}\r\n\r\n".encode())
    assert b" 200 " in s.recv(64)
    return s


def the_rest(s: socket.socket) -> int:
    n = 0
    try:
        while got := s.recv(1 << 20):
            n += len(got)
    except ConnectionError:
        pass
    return n


@pytest.fixture
def clip(paired):
    """A clip larger than what the network holds for a phone that does not read."""
    desk, p = paired
    big = 64 << 20
    with open(desk.alpha / "jobs/j_a/take_1.mp4", "wb") as fh:
        fh.truncate(big)
    return desk, p, playing(p, p.take()), big


def test_a_connection_of_a_device_that_is_not_paired_ends_by_itself_and_a_clip_that_plays_goes_on(clip, monkeypatch):
    desk, p, s, big = clip
    monkeypatch.setattr(phone, "STRANGER_S", 0.2)
    with socket.create_connection(("127.0.0.1", p.port), timeout=10) as idle, \
            socket.create_connection(("127.0.0.1", p.port), timeout=10) as slow:
        slow.sendall(b"GET / HT")
        assert idle.recv(1) == slow.recv(1) == b""
    with s:
        assert the_rest(s) > big


@pytest.mark.parametrize("how", ["off", "remove"])
def test_off_and_remove_end_a_clip_that_plays(clip, how):
    desk, p, s, big = clip
    who = desk.get("/api/phone", headers=SAME)[1]["phones"][0]["id"]
    assert press(desk, how, {"id": who})[0] == 200
    with s:
        assert the_rest(s) < big / 2


def test_a_paired_phone_keeps_its_place_in_a_crowd(paired):
    desk, p = paired
    port, crowd = desk.app.phone.port, [f"127.0.0.{n}" for n in range(3, 9)]
    idle = [socket.create_connection(("127.0.0.1", port), source_address=(ip, 0)) for ip in crowd for _ in range(phone.MAX_EACH)]
    try:
        time.sleep(0.5)
        assert len(desk.app.phone.server.live) == phone.MAX_STRANGERS
        assert p.take()["job"] == "j_a"
    finally:
        [s.close() for s in idle]


def test_a_crowd_of_idle_connections_does_not_touch_the_desk(desk):
    turn_on(desk)
    port = desk.app.phone.port
    idle = [socket.create_connection(("127.0.0.1", port)) for _ in range(phone.MAX_STRANGERS + 20)]
    try:
        assert desk.get("/api/health")[0] == 200
        assert press(desk, "off")[0] == 200 and closed(port)
    finally:
        [s.close() for s in idle]
