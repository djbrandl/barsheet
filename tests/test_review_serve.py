"""review_site/serve.py: what the review server hands out and whose requests it takes."""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/film_production/review_site"))
import serve  # noqa: E402


@pytest.fixture
def site(tmp_path):
    """A pre-vis version folder with its built site, a sibling version, and the server on a free port."""
    folder, other = tmp_path / "previs/v002", tmp_path / "previs/v001"
    for f, text in ((folder / "review/index.html", "<p>site</p>"), (folder / "review/app.js", "1"), (folder / "stills/a.png", "png"),
                    (other / "animatic.mp4", "mp4"), (other / "evil.html", "<script>1</script>"), (other / "evil.svg", "<svg/>"),
                    (other / "shots.json", "{}"), (other / ".hidden/a.png", "png"), (other / "notes.py", "1")):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    (folder / "review/data.json").write_text(json.dumps({"kind": "previs", "version": "v002", "shots": [], "fps": 24}), encoding="utf-8")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    port = httpd.server_address[1]
    serve.Handler.app = serve.App(folder, folder / "review", port, None)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield f"http://127.0.0.1:{port}", serve.Handler.app
    httpd.shutdown()
    httpd.server_close()


def get(url, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def post(url, body, **headers):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_only_the_site_runs_as_a_page_and_the_version_folders_give_media(site):
    at, _ = site
    code, head, _ = get(at + "/v002/review/")
    assert code == 200 and head["X-Content-Type-Options"] == "nosniff" and "script-src" not in head["Content-Security-Policy"]
    assert "default-src 'self'" in head["Content-Security-Policy"]
    assert get(at + "/v002/review/app.js")[0] == 200 and get(at + "/v002/review/data.json")[0] == 200
    code, head, body = get(at + "/v001/animatic.mp4")
    assert (code, head["Content-Type"], head["X-Content-Type-Options"], body) == (200, "video/mp4", "nosniff", b"mp4")
    assert get(at + "/v002/stills/a.png")[0] == 200
    for path in ("/v001/evil.html", "/v001/evil.svg", "/v001/shots.json", "/v001/notes.py", "/v001/.hidden/a.png"):
        assert get(at + path)[0] == 404, path


def test_a_request_from_another_site_is_refused(site):
    at, app = site
    doc = {"notes": [], "beats": {}}
    assert post(at + "/api/notes", doc, Origin=at)[0] == 200
    assert post(at + "/api/notes", doc)[0] == 403  # no page sends a POST without saying where it is from
    assert post(at + "/api/notes", doc, Origin=at.replace("http://", "https://"))[0] == 403
    assert post(at + "/api/notes", doc, Origin="http://evil.example")[0] == 403
    assert get(at + "/api/notes", **{"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert get(at + "/api/notes", **{"Sec-Fetch-Site": "same-origin"})[0] == 200


def test_a_number_that_json_cannot_hold_is_refused(site):
    at, app = site
    note = {"id": "n1", "t": 1.0, "frame": 1, "text": "x"}
    assert post(at + "/api/notes", {"notes": [note], "beats": {}}, Origin=at)[0] == 200
    for bad in (b'{"notes": [{"id": "n1", "t": Infinity, "frame": 1, "text": "x"}], "beats": {}}',
                b'{"notes": [{"id": "n1", "t": NaN, "frame": 1, "text": "x"}], "beats": {}}'):
        assert post(at + "/api/notes", bad, Origin=at)[0] == 400
    assert json.loads(app.notes.read_text(encoding="utf-8"))["notes"][0]["t"] == 1.0
