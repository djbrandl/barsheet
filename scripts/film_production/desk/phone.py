"""Phone review: the takes waiting on the director, on a phone in the same home, away from the desk (E51).

The desk itself answers this PC only. This is a second listener with its own short list of answers, off until the
director turns it on from the desk's own page: it binds one home address of this PC, answers home addresses only, and
gives a phone nothing before it is paired with the code the desk shows.

  GET  /                                   the phone's page, and the files in PAGE_FILES (code and styles, no data)
  POST /api/phone/pair                     {code} -> the phone's cookie
  GET  /api/phone/takes                    {worlds: [{name, title, error, takes: [{job, take, film, scene_name, gemini,
                                           notes, name, url, seen}]}], symptoms}: the takes that wait, no other
  GET  /take/<world>/<job>/<n>?seen=       the clip of a take that waits; no path ever comes from the phone
  POST /api/projects/<p>/takes/verdict     {job, take, verdict, note?, symptoms?, seen}
  POST /api/projects/<p>/takes/note        {job, take, text, t?, seen}
  POST /api/phone/undo                     {id}: takes back a verdict this same phone gave, for UNDO_S after it

Anything else is 404: no run, spend, form, conversation or other file is named here, so none can be reached. `seen` is
the mark of the file the phone was shown: a take ruled or replaced meanwhile refuses the verdict. Verdicts and notes go
through the desk's own take_verdict and take_note, and the world's history names the phone. A verdict answers a random id
to undo it with; which change that is stays here, so no other change can be named from a phone. A phone's key works from the
address it paired from only. Codes and phones live in memory only: turning it off, or closing the
desk, forgets them. What passes is plain http, under the Wi-Fi's own encryption.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
import socket
import socketserver
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import fp
from home_net import HOME_NETS, home_addresses
from runs import RunError

log = logging.getLogger("film-desk.phone")

LOOPBACK = ipaddress.ip_network("127.0.0.0/8")
CODE_S = 600  # a code is open this long, for one phone
CODE_TRIES = 5  # wrong tries, from any phone, before it closes
MAX_BODY = 64 * 1024
READ_OFF = 4 * MAX_BODY  # of a refused body, read and thrown away: closed on unread bytes, Windows may drop the answer
UNDO_S = 300  # a verdict can be undone from its phone this long
MAX_EACH = 12  # connections from one device: a browser opens six
MAX_STRANGERS = 20  # and from all devices that are not paired: a paired phone's own are always free for it
MAX_STRANGER = 8  # of those from one device, so two cannot take them all
STRANGER_S = 15  # a connection no paired phone has spoken on ends after this, idle or not (each carries one request)
GONE_S = 30  # the address, or its gateway, missing this long: the PC left the network
SLEPT_S = 10  # the listener looks twice a second; a gap this long means the PC slept
LOOK_S = 2
COOKIE = "barsheet_phone"
PAGE_FILES = ("/static/css/base.css", "/static/css/review.css", "/static/css/phone.css", "/static/js/phone.js",
              "/static/js/verdicts.js", "/static/js/ui.js", "/static/js/api.js", "/static/js/form.js",
              "/static/js/nav.js")
WRONG = "That code is not right, or it is no longer open. The PC can show a new one."
UNPAIRED = "This phone is not paired. Enter the code the PC shows."
TURN_ON_DESK = "Claude is working in a conversation on the desk, so a verdict has to wait. Try again when it has ended."
TOO_LATE = "This verdict can no longer be undone from here. Change it at the desk."
NOT_WAITING = "This take no longer waits as it was shown here: it was ruled, removed or replaced. Nothing was saved."


def phone_name(agent: str) -> str:
    """What to call a phone, from fixed words: the text it sends is never shown."""
    for mark, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android phone"), ("Windows", "Windows PC"),
                       ("Macintosh", "Mac or iPad")):
        if mark in agent:
            return name
    return "Another device"


class Listener(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # on Windows reuse would let two programs hold one port

    def __init__(self, at: tuple[str, int], handler, door: Door):
        self.door = door
        self.nets = HOME_NETS + ([LOOPBACK] if ipaddress.ip_address(at[0]) in LOOPBACK else [])
        self.live: dict = {}  # open connection -> [its device's address, its phone's id once known, since when]
        self.guard = threading.Lock()
        super().__init__(at, handler)

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)  # not HTTPServer's: it asks the network for this PC's name
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, request, client_address) -> bool:
        ip = ipaddress.ip_address(client_address[0])
        return any(ip in net for net in self.nets)

    def process_request(self, request, client_address) -> None:
        ip, paired = client_address[0], self.door.paired_addresses()
        with self.guard:
            there = [x[0] for x in self.live.values()]
            room = there.count(ip) < (MAX_EACH if ip in paired else MAX_STRANGER) and (
                ip in paired or sum(x not in paired for x in there) < MAX_STRANGERS)
            if room:
                self.live[request] = [ip, None, time.monotonic()]
        if not room:
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._done(request)
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._done(request)

    def _done(self, request) -> None:
        with self.guard:
            self.live.pop(request, None)

    def tag(self, request, phone_id: str) -> None:
        with self.guard:
            if request in self.live:
                self.live[request][1] = phone_id

    def cut(self, phone_id: str | None = None) -> None:
        """End every open connection, or one phone's: a clip that is playing stops too."""
        with self.guard:
            self._end([r for r, x in self.live.items() if phone_id in (None, x[1])])

    def cut_idle(self) -> None:
        old = time.monotonic() - STRANGER_S
        with self.guard:
            self._end([r for r, x in self.live.items() if x[1] is None and x[2] < old])

    @staticmethod
    def _end(connections: list) -> None:
        for s in connections:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, OSError):  # a phone that walks away, or a clip that is let go: every day's business
            log.info("a connection from %s ended early", client_address[0])
        else:
            log.error("a connection from %s failed", client_address[0], exc_info=exc)

    def service_actions(self) -> None:
        self.cut_idle()
        self.door.watch(self)


class Door:
    """Whether phones can reach the takes, the open code and the paired phones."""

    def __init__(self, app, desk_handler, addresses=home_addresses, port: int | None = None):
        """desk_handler() is the desk's handler class, reused for its sending and reading only. addresses: as
        home_net.home_addresses. port None: the desk's port plus one (0 picks a free one)."""
        self.app, self.desk_handler, self.addresses, self.want_port = app, desk_handler, addresses, port
        self.lock = threading.RLock()
        self.server: Listener | None = None
        self.address = ""
        self.network: tuple | None = None  # as home_net.home_addresses gives it: where it was turned on
        self.port = 0
        self.code: dict | None = None  # {code, until, wrong}
        # id -> {key: the cookie's hash, name, ip: where it paired from, paired, last, other: {address, at} that tried its key}
        self.phones: dict[str, dict] = {}
        self.undos: dict[str, dict] = {}  # id -> {phone: its name, world, change, until}
        self.said = ""  # why it, or its code, closed by itself
        self.beat = self.look_at = 0.0
        self.missing: float | None = None

    @property
    def on(self) -> bool:
        return self.server is not None

    @property
    def alert(self) -> bool:
        """Another address tried a paired phone's key: shown until that phone is removed."""
        with self.lock:
            return any(p["other"] for p in self.phones.values())

    def paired_addresses(self) -> set[str]:
        with self.lock:
            return {p["ip"] for p in self.phones.values()}

    # ---- the desk's side: the director's presses
    def act(self, what: str, body: dict) -> dict:
        if what == "on":
            self.turn_on(body.get("address"))
        elif what == "off":
            self.off()
        elif what == "code":
            self.new_code()
        elif what == "remove":
            self.remove(body.get("id"))
        else:
            raise RunError(404, "no such endpoint")
        return self.state()

    def state(self) -> dict:
        here = self.offered()
        with self.lock:
            left = self.code["until"] - time.monotonic() if self.code else 0
            return {"on": self.on, "url": f"http://{self.address}:{self.port}" if self.on else None, "addresses": here,
                    "code": {"code": self.code["code"], "seconds": round(left)} if left > 0 else None,
                    "phones": [{"id": k, **{x: p[x] for x in ("name", "paired", "last", "other")}}
                               for k, p in self.phones.items()], "said": self.said}

    def offered(self) -> list[dict]:
        return [{k: x[k] for k in ("address", "adapter", "home")} for x in self.addresses() if x["offer"]]

    def turn_on(self, address) -> None:
        at = next((x for x in self.addresses() if x["offer"] and x["address"] == address), None)
        if at is None:
            raise RunError(400, "This PC does not have that address on a home network now. Close this and open it again.")
        with self.lock:
            if self.on:
                raise RunError(409, "Phone review is already on.")
            port = self.app.port + 1 if self.want_port is None else self.want_port
            try:
                server = Listener((address, port), make_handler(self, self.desk_handler()), self)
            except (OSError, OverflowError) as exc:
                log.warning("phone review could not listen on %s:%s: %s", address, port, exc)
                raise RunError(409, f"Phone review could not open port {port} on this PC: another program may be using it.")
            self.beat, self.look_at, self.missing = time.time(), 0.0, None
            self.server, self.address, self.port, self.network = server, address, server.server_port, at["network"]
            try:
                threading.Thread(target=self._serve, args=(server,), daemon=True).start()
            except RuntimeError:
                self.server = None
                server.server_close()
                raise
            self.new_code()

    def _serve(self, server: Listener) -> None:
        """However the listener ends, the port is closed and the desk says off."""
        try:
            server.serve_forever()
        except Exception:
            log.exception("phone review's listener ended")
        self.off("Phone review met a problem and turned itself off.", server)

    def off(self, why: str = "", server: Listener | None = None) -> None:
        """Close the port and forget every phone. `server`: only when that one is still the one open."""
        with self.lock:
            now = self.server
            if now is None or (server is not None and server is not now):
                return
            self.server, self.code, self.said = None, None, why
            self.phones.clear()
            self.undos.clear()
        now.shutdown()
        now.server_close()
        now.cut()

    def new_code(self) -> None:
        with self.lock:
            if not self.on:
                raise RunError(409, "Phone review is off. Turn it on first.")
            self.code = {"code": f"{secrets.randbelow(10 ** 6):06d}", "until": time.monotonic() + CODE_S, "wrong": 0}
            self.said = ""

    def remove(self, phone_id) -> None:
        with self.lock:
            gone = self.phones.pop(phone_id, None) if isinstance(phone_id, str) else None
            self.undos = {k: u for k, u in self.undos.items() if not gone or u["phone"] != gone["name"]}
            server = self.server
        if gone and server:
            server.cut(phone_id)

    def watch(self, server: Listener) -> None:
        """Called by the listener twice a second: off by itself once the PC has slept, left the network, or cannot tell."""
        try:
            why = self._gone()
        except Exception:
            log.exception("phone review could not look at the network")
            why = "The desk could no longer check this PC's network, so phone review turned itself off."
        if why:  # not from here: closing waits for the loop this runs in
            threading.Thread(target=self.off, args=(why, server), daemon=True).start()

    def _gone(self) -> str:
        """Why it has to close now, or nothing."""
        now = time.time()
        slept, self.beat = now - self.beat > SLEPT_S, now
        if slept:
            return "The PC slept, so phone review turned itself off."
        now = time.monotonic()
        if now < self.look_at:
            return ""
        self.look_at = now + LOOK_S
        at = next((x for x in self.addresses() if x["address"] == self.address), None)
        was, net = self.network, at and at["network"]
        if at and net is None and was is not None:
            raise OSError("this PC's network adapters could not be read")
        if at is None or (net and was and was[0] and not net[0]):  # a cable out or a router restarting is given a moment
            self.missing = self.missing or now
            return "The PC left that network, so phone review turned itself off." if now - self.missing >= GONE_S else ""
        self.missing = None
        if net and was and (net[0] != was[0] or (net[1] and was[1] and net[1] != was[1])):
            return "The PC is on another network now, so phone review turned itself off."
        if net and (was is None or net[1]):  # the gateway's hardware address can become known a little later
            self.network = net
        return ""

    # ---- the phone's side
    def pair(self, given, agent: str, ip: str) -> str:
        """The new phone's key for the right code; a code pairs one phone."""
        digits = re.sub(r"[^0-9]", "", given[:40]) if isinstance(given, str) else ""
        with self.lock:
            if self.code and self.code["until"] <= time.monotonic():
                self.code = None
            if not self.on or not self.code:
                raise RunError(403, WRONG)
            if not hmac.compare_digest(digits, self.code["code"]):
                self.code["wrong"] += 1
                if self.code["wrong"] >= CODE_TRIES:
                    self.code = None
                    self.said = f"The code was closed after {CODE_TRIES} wrong tries. Make a new one."
                raise RunError(403, WRONG)
            self.code = None
            key = secrets.token_urlsafe(32)
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            name, taken, n = phone_name(agent), {p["name"] for p in self.phones.values()}, 1
            while (own := name if n == 1 else f"{name} {n}") in taken:  # two phones of one kind are told apart
                n += 1
            self.phones[secrets.token_hex(4)] = {"key": self._hash(key), "name": own, "ip": ip, "paired": now, "last": now,
                                                 "other": None}
            return key

    @staticmethod
    def _hash(key: str) -> str:
        return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()

    def knows(self, cookie: str, ip: str, connection=None) -> str | None:
        """The paired phone's name when the cookie is its own and comes from the address it paired from, else None; its
        connection is then known as that phone's, for Remove. The key from another address is refused and shown on the
        PC: what passes is not encrypted, so it can be read on the Wi-Fi."""
        key = next((v for k, _, v in (c.strip().partition("=") for c in cookie.split(";")) if k == COOKIE and v), None)
        if not key:
            return None
        mine = self._hash(key)
        with self.lock:
            for phone_id, p in self.phones.items():
                if hmac.compare_digest(p["key"], mine):
                    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    if ip != p["ip"]:
                        p["other"] = {"address": ip, "at": now}
                        return None
                    p["last"] = now
                    if connection is not None and self.server:
                        self.server.tag(connection, phone_id)
                    return p["name"]
        return None

    def waiting(self, L, world: str, base: Path) -> list[dict]:
        return [w for w in self.app.waiting_view(L, world, base) if w["take"]]

    @staticmethod
    def clip(base: Path, w: dict) -> tuple[Path, str] | None:
        """A waiting take's video in its own world's folder, and its mark; None when there is none."""
        f = w["file"]
        if not f or not f["url"] or f["kind"] != "video":
            return None
        try:
            path = (base / f["path"]).resolve()
            st = path.stat()
        except (OSError, ValueError):
            return None
        if not path.is_relative_to(base):
            return None
        return path, f"{st.st_mtime_ns:x}-{st.st_size:x}"

    def shown(self, world: str, job, n, seen) -> Path:
        """The clip of a take that waits and is still the one the phone was shown; else refused."""
        try:
            L, base = self.app.load(world)
            w = next((x for x in self.waiting(L, world, base) if (x["take"]["job"], x["take"]["n"]) == (job, n)), None)
            clip = self.clip(base, w) if w else None
        except Exception as exc:  # no such world, or one that cannot be read: the phone is not told which
            self.app.unread(str(world), exc)
            clip = None
        if clip is None or clip[1] != seen:
            raise RunError(409, NOT_WAITING)
        return clip[0]

    def takes(self) -> dict:
        out = []
        for name in self.app.world_names()[0]:
            row = {"name": name, "title": name, "error": False, "takes": []}
            try:
                L, base = self.app.load(name)
                title = L.data.get("title")
                row["title"] = title if isinstance(title, str) and title else name
                row["takes"] = [self.take_row(L, name, base, w) for w in self.waiting(L, name, base)]
            except Exception as exc:
                self.app.unread(name, exc)  # logged there; the phone is told only that it is not listed
                row.update(error=True, takes=[])
            if row["takes"] or row["error"]:
                out.append(row)
        out.sort(key=lambda w: (w["title"].casefold(), w["name"]))
        return {"worlds": out, "symptoms": self.app.symptoms()["symptoms"]}

    def take_row(self, L, world: str, base: Path, w: dict) -> dict:
        job, n = w["take"]["job"], w["take"]["n"]
        films = fp.films_in_order(L.data)
        film = next((f for f in films if f["id"] == w["film"]), None) if len(films) > 1 else None
        clip = self.clip(base, w)
        _, jb, _ = fp.resolve_scope(L.data, job)
        notes = fp.find_take(jb, n).get("notes")
        return {"job": job, "take": n, "film": (film.get("title") or film["id"]) if film else None,
                "scene_name": next((s.get("name") or s["id"] for s in L.data["scenes"] if s["id"] == w["scene"]), None),
                "gemini": self.app.take_report(L, w["take"]), "name": (w["file"] or {}).get("name"),
                "notes": [{k: x.get(k) for k in ("t", "text", "by", "date")} 
                          for x in (notes if isinstance(notes, list) else []) if isinstance(x, dict)],
                "url": f"/take/{quote(world, safe='')}/{quote(job, safe='')}/{n}?seen={clip[1]}" if clip else None,
                "seen": clip[1] if clip else None}

    def verdict(self, world: str, body: dict, paired) -> dict:
        """`paired` gives the phone's name and refuses one that is no longer paired: asked again at the last moment, as is
        everything else."""
        def still():
            paired()
            self.no_turn()
            self.shown(world, body.get("job"), body.get("take"), body.get("seen"))

        still()
        name = paired()
        res = self.app.take_verdict(world, {k: body.get(k) for k in ("job", "take", "verdict", "note", "symptoms")}, still, name)
        return {**{k: res[k] for k in ("ok", "notices", "route", "same_failure")}, "undo": self.can_undo(name, world, res["change"])}

    def no_turn(self) -> None:
        try:
            self.app.refuse_during_turn()
        except Exception as exc:  # the desk's sentence offers its Stop, which a phone does not have
            raise RunError(409, TURN_ON_DESK) from exc

    def can_undo(self, name: str, world: str, change: int | None) -> dict | None:
        now, key = time.monotonic(), secrets.token_urlsafe(16)
        with self.lock:
            self.undos = {k: u for k, u in self.undos.items() if u["until"] > now}
            if change is None or name not in {p["name"] for p in self.phones.values()}:  # removed while it was saved
                return None
            self.undos[key] = {"phone": name, "world": world, "change": change, "until": now + UNDO_S}
        return {"id": key, "seconds": UNDO_S}

    def undo(self, body: dict, paired) -> dict:
        """Put back what one verdict of this phone changed: the take waits again. The history keeps both."""
        key = body.get("id")

        def mine() -> dict:
            name = paired()
            with self.lock:
                u = self.undos.get(key) if isinstance(key, str) else None
            if u is None or u["phone"] != name or u["until"] <= time.monotonic():
                raise RunError(409, TOO_LATE)
            return u

        def still():
            mine()
            self.no_turn()

        u = mine()
        base = self.app.proj_dir(u["world"]).resolve()
        try:
            self.app.write(u["world"], "fp.py", ["revert", str(base), str(u["change"])], still, u["phone"])
        except Exception as exc:
            if getattr(exc, "code", None) == 400:  # fp's own: the take was changed again since
                raise RunError(409, TOO_LATE) from exc
            raise
        with self.lock:
            self.undos.pop(key, None)
        return {"ok": True}

    def note(self, world: str, body: dict, paired) -> dict:
        def still():
            paired()
            self.shown(world, body.get("job"), body.get("take"), body.get("seen"))

        still()
        self.app.take_note(world, {k: body.get(k) for k in ("job", "take", "text", "t")}, still, paired())
        return {"ok": True}


def make_handler(door: Door, desk_handler: type) -> type:
    class PhoneHandler(desk_handler):
        """The desk handler's sending, reading and byte ranges; both ways in are replaced, so none of its routes is here."""
        server_version = "barsheet"
        sys_version = ""

        def do_HEAD(self):
            self._answer(self._get)

        def do_GET(self):
            self._answer(self._get)

        def do_POST(self):
            self._answer(self._post)

        def _answer(self, act) -> None:
            raw = self.headers.get("Content-Length") or ""
            self._left = int(raw) if re.fullmatch(r"[0-9]{1,12}", raw) else 0
            try:
                if self.headers.get("Host", "") != f"{door.address}:{door.port}":
                    return self._send(403, b"forbidden host", "text/plain")
                # over plain http a browser leaves Sec-Fetch-Site out, so on a phone Host (above), Origin (every POST) and
                # the cookie's SameSite are what hold; this only adds to them where it is sent
                if self.headers.get("Sec-Fetch-Site", "none").lower() not in ("none", "same-origin"):
                    return self._send(403, b"cross-site request refused", "text/plain")
                try:
                    url = urlsplit(self.path)
                except ValueError:  # not an address at all, such as //[
                    raise RunError(404, "not found")
                act(url)
            except (ConnectionError, TimeoutError):
                self._left, self.close_connection = 0, True
            except Exception as exc:
                try:
                    self._fail(exc)
                except OSError:
                    pass
            finally:
                if self._left > MAX_BODY:
                    self._left, self.close_connection = min(self._left, READ_OFF), True
                self._drain()

        def _paired(self) -> str:
            name = door.knows(self.headers.get("Cookie", ""), self.client_address[0], self.connection)
            if not name:
                raise RunError(401, UNPAIRED)
            return name

        def _get(self, url) -> None:
            if url.path == "/":
                return self._static("/static/phone.html")
            if url.path in PAGE_FILES:
                return self._static(url.path)
            if url.path == "/api/phone/takes":
                self._paired()
                return self._json(200, door.takes())
            m = re.fullmatch(r"/take/([^/]+)/([^/]+)/([0-9]{1,6})", url.path)
            if not m:
                raise RunError(404, "not found")
            self._paired()
            path = door.shown(unquote(m[1]), unquote(m[2]), int(m[3]), (parse_qs(url.query).get("seen") or [""])[0])
            self._file(path, VIDEO_TYPES.get(path.suffix.lower(), "application/octet-stream"), "no-store")

        def _post(self, url) -> None:
            if self.headers.get("Origin") != f"http://{door.address}:{door.port}":
                raise RunError(403, "cross-origin request refused")
            if self._left > MAX_BODY:
                raise RunError(413, "the body is too large")
            if url.path == "/api/phone/pair":
                key = door.pair(self._body().get("code"), self.headers.get("User-Agent", ""), self.client_address[0])
                return self._send(200, b'{"ok": true}', "application/json; charset=utf-8",
                                  {"Set-Cookie": f"{COOKIE}={key}; Path=/; HttpOnly; SameSite=Strict; Max-Age=604800"})
            if url.path == "/api/phone/undo":
                self._paired()
                return self._json(200, door.undo(self._body(), self._paired))
            m = re.fullmatch(r"/api/projects/([A-Za-z0-9_.-]+)/takes/(verdict|note)", url.path)
            if not m:
                raise RunError(404, "not found")
            self._paired()
            self._json(200, (door.verdict if m[2] == "verdict" else door.note)(m[1], self._body(), self._paired))

    return PhoneHandler


VIDEO_TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/x-m4v"}
