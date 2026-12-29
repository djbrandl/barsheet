"""serve: the review site's local server. Static files with byte ranges (a browser cannot seek a video without them)
plus the notes and ledger API. Binds 127.0.0.1 only; stdlib only; no call leaves this machine.

  python scripts/film_production/review_site/serve.py <version folder> [--port 8765] [--site <folder>/review]
      [--project <name or project folder>] [--no-open]

The site is built first (build_site.py; the stage runners do it on delivery). The server's root is the folder that
holds the version folder, so a pre-vis compares against its sibling version folders; the page is at
http://127.0.0.1:<port>/<path to the site>/.

GET  /api/status    {served, notes_file, ledger: {ok, reason, project, ledger, v, verdict}}
GET  /api/notes     the notes document (build_site's docstring has the shape); an empty one before the first note
POST /api/notes     replace the notes document (JSON); written atomically to the version's notes file
POST /api/ledger    {"ids": [note id, ...]}: one `fp note <project> <sid> <kind> <vN> --text ... --t SEC --by ...` per
                    note, run through fp.py itself; returns each note's fp output line and the saved document
GET  /api/versions  the sibling versions, listed now (one built later than this site shows up here)
GET  /api/docs      the version's sheets rendered now (picks up a '## Looked at' appended after the build)

The ledger: --project, else the first production.json above the version folder whose project matches the site's,
else the site's project as a bare name (projects/<name>/). The ledger version is the registered one whose file is
this version's guide (blockout) or whose path is this version folder or a file in it (pre-vis). A version the
ledger does not list cannot take ledger notes; the page shows why and the fp command that registers it.
POSTs must be JSON from the page's own origin (a page on another site cannot write notes or ledger entries).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
FP_DIR = HERE.parent
ROOT = FP_DIR.parents[1]
for _p in (str(HERE), str(FP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import build_site  # noqa: E402

TYPES = {".mp4": "video/mp4", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json; charset=utf-8", ".html": "text/html; charset=utf-8", ".png": "image/png",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".md": "text/markdown; charset=utf-8", ".wav": "audio/wav",
         ".mp3": "audio/mpeg"}
MEDIA = {".mp4", ".png", ".jpg", ".jpeg", ".wav", ".mp3"}  # served from the version folders; pages, scripts and data only from the site
CSP = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
MAX_BODY = 64 * 1024 * 1024
MAX_THUMB = 400_000  # characters of a JPEG data URL (a 320 px thumbnail is about 20-40 k)
NOTE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
BY = ("director", "claude")  # fp note --by choices
CHUNK = 256 * 1024


class BadRequest(Exception):
    """A request the API refuses; the message is ours and safe to return."""


def now() -> str:
    """ISO UTC with milliseconds, the same shape as the page's Date.toISOString(), so the two compare as text."""
    d = datetime.now(timezone.utc)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"


def tc(t: float) -> str:
    return build_site.tc(t)


# --------------------------------------------------------------------------- the notes document
def empty_doc(data: dict) -> dict:
    return {"schema": build_site.NOTES_SCHEMA, "kind": data["kind"], "version": data["version"],
            "project": data.get("project"), "sid": data.get("sid"), "notes": [], "beats": {}}


def _num(x, what, lo=0.0):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < lo:
        raise BadRequest(f"{what} must be a number >= {lo}")
    return x


def _str(x, what, limit, allow_none=True):
    if x is None and allow_none:
        return None
    if not isinstance(x, str) or len(x) > limit:
        raise BadRequest(f"{what} must be text of at most {limit} characters")
    return x


def clean_doc(doc, data: dict) -> dict:
    """The notes document as the page sends it, checked field by field; unknown fields are dropped."""
    if not isinstance(doc, dict) or not isinstance(doc.get("notes", []), list) or not isinstance(doc.get("beats", {}), dict):
        raise BadRequest("the body must be {notes: [...], beats: {...}}")
    out = empty_doc(data)
    seen = set()
    for i, n in enumerate(doc.get("notes", [])):
        if not isinstance(n, dict):
            raise BadRequest(f"note {i} is not an object")
        nid = n.get("id")
        if not isinstance(nid, str) or not NOTE_ID.fullmatch(nid) or nid in seen:
            raise BadRequest(f"note {i}: id must be unique letters, digits, _ or -")
        seen.add(nid)
        thumb = _str(n.get("thumb"), f"note {nid} thumb", MAX_THUMB)
        if thumb is not None and not thumb.startswith("data:image/jpeg;base64,"):
            raise BadRequest(f"note {nid}: thumb must be a JPEG data URL")
        by = n.get("by", "director")
        if by not in BY:
            raise BadRequest(f"note {nid}: by must be one of {', '.join(BY)}")
        sent = n.get("sent")
        if sent is not None and not isinstance(sent, dict):
            raise BadRequest(f"note {nid}: sent must be an object or null")
        out["notes"].append({
            "id": nid, "t": round(float(_num(n.get("t"), f"note {nid} t")), 4), "frame": int(_num(n.get("frame"), f"note {nid} frame", 1)),
            "shot": _str(n.get("shot"), f"note {nid} shot", 64), "layer": _str(n.get("layer"), f"note {nid} layer", 120),
            "text": _str(n.get("text"), f"note {nid} text", 20000, allow_none=False), "thumb": thumb, "by": by,
            "created": _str(n.get("created"), f"note {nid} created", 40), "updated": _str(n.get("updated"), f"note {nid} updated", 40),
            "sent": {k: _str(sent.get(k), f"note {nid} sent.{k}", 2000) for k in ("date", "v", "line")} if sent else None})
    for k, b in doc.get("beats", {}).items():
        if not re.fullmatch(r"\d{1,4}", str(k)) or not isinstance(b, dict):
            raise BadRequest(f"beat {k}: keys are beat numbers, values objects")
        out["beats"][str(k)] = {"reads": bool(b.get("reads")),
                                "frame": int(_num(b["frame"], f"beat {k} frame", 1)) if b.get("frame") is not None else None,
                                "t": float(_num(b["t"], f"beat {k} t")) if b.get("t") is not None else None,
                                "layer": _str(b.get("layer"), f"beat {k} layer", 120), "date": _str(b.get("date"), f"beat {k} date", 40)}
    return out


class App:
    def __init__(self, folder: Path, site: Path, port: int, project: str | None):
        self.folder = folder.resolve()
        self.site = site.resolve()
        self.port = port
        self.project_override = project
        data_p = self.site / "data.json"
        if not data_p.is_file():
            raise SystemExit(f"serve: no {data_p}; build the site first: python {HERE / 'build_site.py'} {self.folder}")
        self.data = json.loads(data_p.read_text(encoding="utf-8"))
        self.kind, self.label = self.data["kind"], self.data["version"]
        self.notes = build_site.notes_path(self.folder, self.kind, self.label)
        try:
            self.root = Path(os.path.commonpath([str(self.folder.parent), str(self.site)]))
        except ValueError:
            raise SystemExit(f"serve: the site {self.site} and the version folder {self.folder} are on different drives")
        self.url_path = "/" + self.site.relative_to(self.root).as_posix().strip("/") + "/"
        self.lock = threading.Lock()
        self.send_lock = threading.Lock()
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {f"http://{h}" for h in self.hosts}

    # ---- notes file
    def read_doc(self) -> dict:
        if not self.notes.is_file():
            return empty_doc(self.data)
        return json.loads(self.notes.read_text(encoding="utf-8"))

    def write_doc(self, doc: dict) -> None:
        tmp = self.notes.with_name(self.notes.name + ".tmp")
        tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.notes)

    # ---- ledger
    def project_ref(self) -> str | None:
        if self.project_override:
            return self.project_override
        want = self.data.get("project")
        for d in (self.folder, *self.folder.parents):
            led = d / "production.json"
            if led.is_file():
                try:
                    if json.loads(led.read_text(encoding="utf-8")).get("project") == want:
                        return str(d)
                except (OSError, ValueError):
                    pass
        return want

    def ledger(self) -> dict:
        """Where this version's notes go in the ledger, or why they cannot."""
        sid, kind = self.data.get("sid"), self.kind
        if not (self.data.get("project") and sid):
            return {"ok": False, "reason": "the site was built without --project and --sid, so the scene is unknown; "
                                           "notes stay in the notes file"}
        ref = self.project_ref()
        import fp  # the ledger's own code: resolution and paths exactly as the CLI does them

        try:
            L = fp.Ledger(ref).load()
            sc = fp.find_scene(L.data, sid)
            sl = fp.slot("scene", sc, kind)
        except (fp.UserError, fp.LedgerError) as exc:  # fp's own user-facing messages
            return {"ok": False, "reason": f"ledger: {exc}", "project": ref}
        target = (self.folder / f"guide_{self.label}.mp4") if kind == "blockout" else self.folder
        key = os.path.normcase(str(target.resolve()))
        hits = []
        for x in sl["versions"]:
            p = fp.abs_path(L, x.get("path", "")).resolve()
            pk = os.path.normcase(str(p))
            if kind == "blockout" and (pk == key or (p.is_dir() and (p / target.name).is_file()
                                                      and os.path.normcase(str((p / target.name).resolve())) == key)):
                hits.append(x)
            elif kind == "previs" and (pk == key or os.path.normcase(str(p.parent)) == key):
                hits.append(x)
        if not hits:
            reg = target if kind == "blockout" else self.folder
            return {"ok": False, "project": ref, "ledger": str(L.path),
                    "reason": f"{kind} {self.label} is not registered in the ledger yet: python "
                              f"scripts/film_production/fp.py art {ref} {sid} {kind} add \"{reg}\" --note \"...\""}
        hit = max(hits, key=lambda x: fp.vnum(x["v"]))
        return {"ok": True, "project": ref, "ledger": str(L.path), "v": hit["v"], "verdict": hit.get("verdict")}

    def send(self, ids: list) -> dict:
        info = self.ledger()
        if not info.get("ok"):
            raise BadRequest(info["reason"])
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise BadRequest("ids must be a non-empty list of note ids")
        with self.send_lock:  # one send at a time; the notes stay free to be saved while fp runs
            with self.lock:
                by_id = {n["id"]: n for n in self.read_doc()["notes"]}
            results, marks = [], {}
            for nid in ids:
                n = by_id.get(nid)
                if n is None:
                    results.append({"id": nid, "ok": False, "line": "no such note on disk (save it first)"})
                    continue
                sent = n.get("sent")
                if sent and not (n.get("updated") and n["updated"] > (sent.get("date") or "")):
                    results.append({"id": nid, "ok": True, "skipped": True, "line": sent.get("line")})
                    continue
                where = ", ".join(x for x in (f"{n.get('shot') or 'no shot'} f{n['frame']}", n.get("layer")) if x)
                text = f"[{where}] " + " ".join(str(n["text"]).split())
                cmd = [sys.executable, str(FP_DIR / "fp.py"), "note", info["project"], self.data["sid"], self.kind,
                       info["v"], "--text", text, "--t", f"{float(n['t']):.3f}", "--by", n.get("by", "director")]
                shown = subprocess.list2cmdline(["python", "scripts/film_production/fp.py"] + cmd[2:])
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                       timeout=60, cwd=str(ROOT))
                except (OSError, subprocess.SubprocessError):
                    traceback.print_exc()
                    results.append({"id": nid, "ok": False, "command": shown, "line": "fp did not run; see the serve.py console"})
                    continue
                out = (r.stdout.strip() or r.stderr.strip()).splitlines()
                line = out[-1] if out else ""
                ok = r.returncode == 0
                print(f"LEDGER {'OK' if ok else 'FAIL'} {shown}\n  -> {line}")
                if ok:
                    marks[nid] = {"date": now(), "v": info["v"], "line": line}
                results.append({"id": nid, "ok": ok, "command": shown, "line": line})
            with self.lock:  # the notes as they are now, with what was sent marked
                doc = self.read_doc()
                for n in doc["notes"]:
                    if n["id"] in marks:
                        n["sent"] = marks[n["id"]]
                if marks:
                    self.write_doc(doc)
        return {"results": results, "doc": doc, "ledger": info}


# --------------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "review-site/1"
    app: App = None  # set by main

    def log_message(self, fmt, *args):  # quiet for static files; API calls and errors are printed by the handlers
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") in self.app.hosts and self.headers.get("Sec-Fetch-Site", "").lower() != "cross-site"

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden host", "text/plain")
        path = unquote(urlsplit(self.path).path)
        try:
            if path.startswith("/api/"):
                return self._api_get(path)
            return self._static(path)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return
        except Exception:  # never hand a traceback to the page
            traceback.print_exc()
            return self._json(500, {"error": "server error; see the serve.py console"})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, b"forbidden host", "text/plain")
        if self.headers.get("Origin") not in self.app.origins:  # a page always sends it with a POST
            return self._json(403, {"error": "cross-origin request refused"})
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._json(415, {"error": "send JSON"})
        path = urlsplit(self.path).path
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                raise BadRequest("body missing or too large")
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise BadRequest("the body is not JSON")
            if path == "/api/notes":
                doc = clean_doc(body, self.app.data)
                with self.app.lock:
                    self.app.write_doc(doc)
                print(f"NOTES saved {len(doc['notes'])} notes -> {self.app.notes}")
                return self._json(200, {"ok": True, "file": str(self.app.notes), "count": len(doc["notes"])})
            if path == "/api/ledger":
                return self._json(200, self.app.send(body.get("ids") if isinstance(body, dict) else None))
            return self._json(404, {"error": "no such endpoint"})
        except BadRequest as exc:
            return self._json(400, {"error": str(exc)})
        except Exception:
            traceback.print_exc()
            return self._json(500, {"error": "server error; see the serve.py console"})

    def _api_get(self, path: str):
        a = self.app
        if path == "/api/status":
            return self._json(200, {"served": True, "notes_file": str(a.notes), "ledger": a.ledger()})
        if path == "/api/notes":
            with a.lock:
                return self._json(200, a.read_doc())
        if path == "/api/versions":
            return self._json(200, build_site.siblings(a.folder, a.kind, a.label))
        if path == "/api/docs":
            ids = {s["id"] for s in a.data["shots"]}
            return self._json(200, build_site.docs(a.folder, a.kind, a.label, ids, a.data["fps"]))
        return self._json(404, {"error": "no such endpoint"})

    def _static(self, path: str):
        a = self.app
        if path == "/":
            return self._send(302, b"", "text/plain", {"Location": a.url_path})
        target = (a.root / path.lstrip("/")).resolve()
        if target != a.root and a.root not in target.parents:
            return self._send(404, b"not found", "text/plain")
        if any(x.startswith(".") for x in target.relative_to(a.root).parts):
            return self._send(404, b"not found", "text/plain")
        if target.is_dir():
            if not path.endswith("/"):
                return self._send(301, b"", "text/plain", {"Location": path + "/"})
            target = target / "index.html"
        if not target.is_file():
            return self._send(404, b"not found", "text/plain")
        suffix = target.suffix.lower()
        if suffix not in TYPES or (suffix not in MEDIA and target != a.site and a.site not in target.parents):
            return self._send(404, b"not found", "text/plain")  # no page or script of a version folder is run as this site's
        size = target.stat().st_size
        ctype = TYPES[suffix]
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", rng)
            if not m or (not m.group(1) and not m.group(2)):
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                start = max(size - int(m.group(2)), 0)
            if start >= size or start > end:
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        if suffix == ".html":
            self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-store" if target.suffix.lower() in (".html", ".js", ".css", ".json", ".md") else "no-cache")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(target, "rb") as fh:
            fh.seek(start)
            left = length
            while left > 0:
                chunk = fh.read(min(CHUNK, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="serve.py", description="Serve a version's review site with the notes and ledger API.")
    ap.add_argument("folder", help="the version folder the site was built from")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--site", help="the site folder (default <folder>/review)")
    ap.add_argument("--project", help="ledger project for 'send to ledger' (a bare name or a project folder); "
                                      "default: found from the version folder")
    ap.add_argument("--no-open", action="store_true", help="do not open the browser")
    a = ap.parse_args(argv)
    folder = Path(a.folder).resolve()
    app = App(folder, Path(a.site) if a.site else folder / "review", a.port, a.project)
    Handler.app = app
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as exc:
        print(f"serve: cannot listen on 127.0.0.1:{a.port} ({exc.strerror or exc}); pass --port with a free port")
        return 2
    httpd.daemon_threads = True
    url = f"http://127.0.0.1:{a.port}{app.url_path}"
    led = app.ledger()
    print(f"REVIEW {app.kind} {app.label}: {url}")
    print(f"  notes file: {app.notes}")
    print(f"  ledger: {('notes go to ' + led['project'] + ' ' + str(app.data.get('sid')) + ' ' + app.kind + ' ' + led['v']) if led.get('ok') else led['reason']}")
    print("  Ctrl+C stops the server.")
    sys.stdout.flush()
    if not a.no_open:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
