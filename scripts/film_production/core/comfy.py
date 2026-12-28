"""ComfyUI on this PC, for a job that costs money: a node there asks the provider, with a key this platform never sees. What is
uploaded, queued, looked up and fetched goes through here, to an address of this PC only, past any proxy and following no redirect.
A local render's own job is taken out here too (take_out), and a workflow put in its list (save_workflow).

ComfyUI answers for a job by an id of its own (the prompt id), and forgets it when it restarts: it is no id of the provider."""
from __future__ import annotations

import http.client
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import base, files, sends

WAITING = "it is in the queue"
ENDED = "it has ended"
GONE = "ComfyUI does not know it"


class Unreachable(base.UserError):
    """ComfyUI gave no answer, or not one that reads."""


class Odd(Unreachable):
    """Something answered at ComfyUI's address, and not with what was asked for."""


class _Stays(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def own_address(url: str) -> str:
    """The address of a ComfyUI on this PC as it is used, or UserError."""
    try:
        at = urllib.parse.urlsplit(url.strip())
        here = at.scheme == "http" and (at.hostname or "").lower() in sends.LOOPBACK_HOSTS and at.path in ("", "/") \
            and not (at.username or at.password or at.query or at.fragment) and at.port != 0
    except ValueError:
        here = False
    if not here:
        raise base.UserError("the address of ComfyUI must be one of this PC (http://localhost:8000): nothing was sent")
    return url.strip().rstrip("/")


def direct(url: str) -> str:
    """The address as it is asked: Windows tries another meaning of `localhost` for two seconds first, at every single request."""
    at = urllib.parse.urlsplit(url.strip().rstrip("/"))
    return urllib.parse.urlunsplit(at._replace(netloc=f"127.0.0.1:{at.port or 80}")) if at.hostname == "localhost" else url.strip().rstrip("/")


class Comfy:
    def __init__(self, url: str):
        self.url = own_address(url)
        self.at = direct(self.url)
        self.net = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stays)

    def _ask(self, path: str, data: bytes | None = None, kind: str | None = None, wait_s: float = 60):
        req = urllib.request.Request(self.at + path, data=data, headers={"Content-Type": kind} if kind else {})
        return self.net.open(req, timeout=wait_s)

    def _json(self, *a, **k) -> dict:
        """An answer that reads. Unreachable: none; its text names the kind of failure alone."""
        try:
            with self._ask(*a, **k) as r:
                got = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise Odd(f"ComfyUI answered HTTP {e.code}") from None
        except json.JSONDecodeError:
            raise Odd("ComfyUI gave an answer that does not read") from None
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise Unreachable(f"ComfyUI at {self.url} gave no answer ({type(e).__name__})") from None
        if not isinstance(got, dict):
            raise Odd("ComfyUI gave an answer that does not read")
        return got

    def upload(self, name: str, data: bytes) -> str:
        """`data` as the picture `name` in ComfyUI's input folder, over one that is there; the name a Load Image node takes."""
        mark = secrets.token_hex(16)
        body = (f'--{mark}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
                f'--{mark}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{mark}--\r\n".encode()
        r = self._json("/upload/image", body, f"multipart/form-data; boundary={mark}")
        if not isinstance(r.get("name"), str):
            raise Unreachable("ComfyUI did not say under which name it keeps the picture")
        return f"{r['subfolder']}/{r['name']}" if r.get("subfolder") else r["name"]

    def queue(self, graph: dict, pid: str) -> str:
        """The paid job, once: the id ComfyUI knows it by. pid: the id it is asked to use (an older ComfyUI gives its own).
        NotMade: ComfyUI refused the job, so its node never ran. NoAnswer: anything else."""
        try:
            with self._ask("/prompt", json.dumps({"prompt": graph, "prompt_id": pid, "client_id": "barsheet"}).encode(), "application/json") as r:
                got = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if not 400 <= e.code < 500 or e.code == 408:
                raise self._unsure(f"HTTP {e.code}") from None
            raise sends.NotMade(f"ComfyUI refused the job: HTTP {e.code} {_why(e)} (nothing billed)") from None
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise self._unsure(type(e).__name__) from None
        said = got.get("prompt_id") if isinstance(got, dict) else None
        if not isinstance(said, str) or not said:
            raise self._unsure("an answer without an id")
        return said

    @staticmethod
    def _unsure(why: str) -> sends.NoAnswer:
        return sends.NoAnswer(f"{sends.UNSURE.format('the queue and the history of ComfyUI, and your predictions at replicate.com,')} ({why})")

    def look(self, pid: str) -> tuple[str, dict, dict]:
        """(WAITING | ENDED | GONE, the graph that was queued, ComfyUI's entry of the job once it has ended)."""
        at = "/history/" + urllib.parse.quote(pid, safe="")
        entry = self._json(at, wait_s=30).get(pid)
        if entry is None:
            rows = self.waiting()
            if row := next((x for x in rows if x[1] == pid), None):
                return WAITING, row[2], {}
            entry = self._json(at, wait_s=30).get(pid)  # it may have ended between the two looks
        if not isinstance(entry, dict):
            return GONE, {}, {}
        row = entry.get("prompt")
        return ENDED, row[2] if isinstance(row, list) and len(row) > 2 and isinstance(row[2], dict) else {}, entry

    def waiting(self) -> list[list]:
        """The jobs that run or wait: [number, id, graph, ...]."""
        q = self._json("/queue", wait_s=30)
        return [x for k in ("queue_running", "queue_pending") for x in (q.get(k) if isinstance(q.get(k), list) else [])
                if isinstance(x, list) and len(x) > 2 and isinstance(x[2], dict)]

    def take_out(self, pid: str) -> str | None:
        """Takes this one job out: out of the queue while it waits, stopped while it runs. -> waiting | running, as it was found;
        None: ComfyUI has no such job any more. Any other job is left alone."""
        q = self._json("/queue", wait_s=30)
        for part, word, path, body in (("queue_pending", "waiting", "/queue", {"delete": [pid]}),
                                       ("queue_running", "running", "/interrupt", {"prompt_id": pid})):
            if any(isinstance(x, list) and len(x) > 1 and x[1] == pid for x in q.get(part) or []):
                try:
                    self._ask(path, json.dumps(body).encode(), "application/json", 30).close()
                except (OSError, http.client.HTTPException) as e:
                    raise Unreachable(f"ComfyUI did not take the stop ({type(e).__name__})") from None
                return word
        return None

    def offers(self) -> dict:
        """Every node this ComfyUI has, with its inputs."""
        return self._json("/object_info", wait_s=180)

    def save_workflow(self, name: str, canvas: dict) -> bool:
        """A workflow in ComfyUI's own list, as `name` (folders with /); False: one of that name is there, and it stays."""
        at = "/userdata/" + urllib.parse.quote(f"workflows/{name}.json", safe="") + "?overwrite=false"
        try:
            self._ask(at, json.dumps(canvas, ensure_ascii=False).encode(), "application/json").close()
        except urllib.error.HTTPError as e:
            if e.code == 409:
                return False
            raise Unreachable(f"ComfyUI did not keep the workflow: HTTP {e.code}") from None
        except (OSError, http.client.HTTPException) as e:
            raise Unreachable(f"ComfyUI at {self.url} gave no answer ({type(e).__name__})") from None
        return True

    def fetch(self, file: dict, part: Path) -> None:
        """A file ComfyUI made, whole, as `part`; file: {filename, subfolder, type} as its own answer named it."""
        try:
            with self._ask(self.address(file), wait_s=600) as r:
                size, got = r.headers.get("Content-Length"), 0

                def chunks():
                    nonlocal got
                    while x := r.read(1 << 20):
                        got += len(x)
                        yield x
                files.pour(part, chunks())
        except urllib.error.HTTPError as e:
            raise Unreachable(f"ComfyUI did not give the video: HTTP {e.code}") from None
        except (OSError, http.client.HTTPException) as e:
            raise Unreachable(f"the video could not be fetched from ComfyUI ({type(e).__name__})") from None
        if not got or size is not None and size != str(got):
            raise Unreachable("the video did not arrive whole from ComfyUI")

    def size(self, file: dict) -> int | None:
        """How many bytes a file ComfyUI made has; None when it is not there any more."""
        try:
            with self._ask(self.address(file), wait_s=30) as r:
                return int(r.headers.get("Content-Length") or 0) or None
        except (OSError, http.client.HTTPException, ValueError):
            return None

    @staticmethod
    def address(file: dict) -> str:
        return "/view?" + urllib.parse.urlencode({k: file.get(k) or "" for k in ("filename", "subfolder")} | {"type": file.get("type") or "output"})


def _why(e: urllib.error.HTTPError) -> str:
    """What ComfyUI says is wrong with the job: its own sentence and each node's."""
    try:
        got = json.loads(e.read())
        err, nodes = got.get("error"), got.get("node_errors") or {}
        said = [err.get("message") if isinstance(err, dict) else err]
        said += [f"{x.get('message')}: {x.get('details')}" for n in nodes.values() for x in n.get("errors") or []]
        return "; ".join(str(x) for x in said if x)[:500]
    except (OSError, http.client.HTTPException, ValueError, AttributeError, TypeError):
        return ""


def ending(entry: dict, node: str) -> tuple[dict | None, str | None, bool]:
    """(the video that `node` made, why there is none, whether ComfyUI gave an earlier result again without running the node)."""
    st = entry.get("status") if isinstance(entry.get("status"), dict) else {}
    told = {m[0]: m[1] for m in st.get("messages") or [] if isinstance(m, list) and len(m) > 1 and isinstance(m[1], dict)}
    if st.get("status_str") == "error":
        why = str(told["execution_error"].get("exception_message") or "").strip() if "execution_error" in told else \
            "it was stopped in ComfyUI" if "execution_interrupted" in told else ""
        return None, why[:500] or "ComfyUI names no reason", False
    out = (entry.get("outputs") or {}).get(node)
    made = out.get("gifs") if isinstance(out, dict) else None
    file = made[0] if isinstance(made, list) and made and isinstance(made[0], dict) else {}
    if not isinstance(file.get("filename"), str):
        return None, "ComfyUI ended the job and names no video", False
    return {k: file[k] for k in ("filename", "subfolder", "type") if isinstance(file.get(k), str)}, None, \
        node in (told.get("execution_cached", {}).get("nodes") or [])
