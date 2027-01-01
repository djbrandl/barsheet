"""The desk's paid take: with its parts beside it (runs_paid, runs_local, runs_tools, runs_facts, runs_base), the only code on the desk that may start a paid video generation.

A quote (prepare) runs the take log's cap check, the runner's dry run, and the cap check again at the runner's price,
and stores the price with the hashes of every input file the job names. A start spends only on that quote, once, after
the director's confirmed click re-states the price to the cent, the job and its files are unchanged and the cap check
still passes. The runner writes to a log file in the project (never a pipe) and is never killed: closing the desk
mid-run must not lose a paid result.

A run is durable: `<project>/takes/runs/going.json` (going_<run>.json for one that goes beside it) is created exclusively before the runner starts and removed only
after the finish step (ledger check, registration, take-log entry). Every entry point first reconciles the markers of
every project under the root: a live runner this manager is not reading is adopted, a dead one is finished from the
evidence on disk. So a relaunched desk, or a second one, sees the run, never starts a second, and never loses its take.

Two more kinds of run sit beside it. A local H3 render (`h3_run.py`, which registers its own take) shares the render
slot and its marker with the paid take: one render at a time on this PC. A Gemini review (`review_run.py`) has its own
slot per project, `<project>/takes/runs/review.json`, and is the one run the director may end while it goes. A local still
(`still_run.py`, one wanted picture on ComfyUI) is a third kind and shares the render slot too: one GPU; its own job can be
stopped. All are quoted by the tool's dry run, started only by the
director's confirm, write their whole output to a run log in takes/runs/, and end in one sentence per exit meaning.

Every refusal is a RunError with a line the director can read; anything unexpected is logged here and answered
generically. Stdlib only; reads may use fp and takes, every ledger or take-log write is fp.py or takes.py run as a
subprocess.
"""
from __future__ import annotations

import ipaddress
import os
import re
import sys
import threading
import urllib.parse
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from runs_base import FETCHED, KINDS, ON_THIS_PC, ROOT, RunError, log, read_marker, review_marker_path, slot_path, usable  # noqa: E402
from runs_facts import Facts  # noqa: E402
from runs_local import Local  # noqa: E402
from runs_paid import Paid  # noqa: E402
from runs_tools import Tools  # noqa: E402
import arrival_runs  # noqa: E402

FAKE = ROOT / "tests" / "fake_seedance_runner.py"
START_FAILED = "the run could not be started"


# --------------------------------------------------------------------------- is a process alive


# --------------------------------------------------------------------------- output lines


# --------------------------------------------------------------------------- the marker


# --------------------------------------------------------------------------- what the director typed, kept


class RunManager(Facts, Paid, Local, Tools):
    def __init__(self, projects_root: Path, runner_cmd: list[str] | None, tools_dir: Path, python: str = sys.executable,
                 lock_for=None, quote_ttl_s: int = 300, h3_render: str | None = None,
                 comfy: str | None = None, comfy_output: str | None = None, reviewer_tool: str | None = None, voice_api: str | None = None,
                 voice_key_file: str | None = None, voices_file: str | None = None,
                 picture_runner: str | None = None):
        self.root = Path(projects_root).resolve()
        # Passed through to h3_run.py / review_run.py / voice_run.py when given; otherwise their own defaults and env.
        self.h3_render, self.comfy, self.reviewer_tool = h3_render, comfy, reviewer_tool
        self.picture_runner = picture_runner  # a stand-in for picture_send.py, which sends a wanted picture to a provider
        self.comfy_output = comfy_output  # where ComfyUI saves; None: the output of its own folder (comfy_hand.py)
        self.voice_api, self.voice_key_file, self.voices_file = voice_api, voice_key_file, voices_file
        self._local_quotes: dict[str, dict] = {}
        self._review_quotes: dict[str, dict] = {}
        self._voice_quotes: dict[str, dict] = {}
        self._still_quotes: dict[str, dict] = {}
        self._voices_lock = threading.Lock()  # one voices refresh at a time
        self._tool_runs: dict[str, dict[str, dict]] = {k: {} for k in KINDS}  # kind -> project -> current or last run
        self._local_runs, self._review_runs = self._tool_runs["local"], self._tool_runs["review"]
        self.runner_cmd = [str(x) for x in runner_cmd] if runner_cmd else None
        self.tools_dir = Path(tools_dir).resolve()
        self.python = python
        self.quote_ttl_s = quote_ttl_s
        self._own_locks: dict[str, threading.Lock] = {}
        self._lock_for = lock_for or self._own_lock
        self._guard = threading.Lock()  # short: the dicts below and a run's fields
        self._op = threading.RLock()  # serializes reconciling, reserving and spawning in this process
        self._quotes: dict[str, dict] = {}
        self._runs: dict[str, dict] = {}  # project -> its current or last RUN seen by this manager
        self._job_runs: dict[tuple, dict] = {}  # (project, job) -> the same of one take: several can go at once
        self.places = lambda: 1  # how many runs may go together (_in_the_way); the desk asks its queue (run_queue.RunQueue.width)
        self._watching: set[str] = set()  # run ids this manager is reading (or reserving) now
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self.on_start = self.on_end = None  # told of every run that starts and ends (the desk's run queue)
        self.on_free = None  # told once the place of a run that ended is free: on_end comes before that
        self.runner = self._runner_kind()
        self.arrivals = arrival_runs.Arrivals(self)  # looks and sends nothing until its watch() is started

    def _runner_kind(self) -> str:
        if not self.runner_cmd:
            return "none"
        scripts = [x for x in self.runner_cmd if x.lower().endswith(".py")]
        try:
            if scripts and os.path.samefile(scripts[-1], FAKE):
                return "test"
        except OSError:
            pass
        return "live"  # anything that is not this workspace's own fake is treated as spending

    def _own_lock(self, project: str) -> threading.Lock:
        with self._guard:
            return self._own_locks.setdefault(project, threading.Lock())

    # ------------------------------------------------------------------ public
    def busy(self, project: str | None = None) -> bool:
        try:
            self._reconcile()
        except Exception:
            log.exception("reconciling the runs failed")
        return any(project is None or pdir.name == project for pdir, _ in self._present())

    def full(self) -> bool:
        """Whether no other run may start now, whatever it is."""
        self.busy()
        return self._in_the_way(None, "paid") is not None

    def on_this_pc(self) -> bool:
        """Whether a render or a picture is going here, or nothing more may start."""
        self.busy()
        return self._in_the_way(None, "local") is not None

    def making_still(self, project: str) -> bool:
        """Whether what is going in this project is a picture for its library, not a take."""
        return any(pdir.name == project and usable(m) and m.get("phase") == "still" for pdir, m in self._present())

    def shutdown(self) -> None:
        """Stops the reader threads. Never touches a runner process: it finishes on its own, and the next desk to look
        finishes its take."""
        self._stop.set()
        for t in list(self._threads):
            t.join(timeout=2)
        self.arrivals.close()

    def status(self, project: str, job: str | None = None) -> dict:
        """job: the take whose page asks. `run` is its own last run, else the world's; `busy` is what keeps a video of it from starting now
        (itself, when it is going), `going` every take and picture that is being made, in every world."""
        pdir = self._pdir(project)
        try:
            self._reconcile()
        except Exception:
            log.exception("reconciling the runs failed")
        try:
            unfinished, open_ = self._unfinished(pdir), self._unanswered(pdir)
        except RunError:
            unfinished = open_ = []
        except Exception:
            log.exception("unfinished requests of %s could not be read", pdir.name)
            unfinished = open_ = []
        open_ = [{**u, "request_id": self._seen_id(pdir, u)} for u in open_]
        def told(found):
            return found and {"project": found[0].name, "job": self._going(found[1]) or "?"}

        def kind(m):
            return m["phase"] if m.get("phase") in ON_THIS_PC else "paid"

        busy, here = told(self._in_the_way(pdir, "paid", job)), self._in_the_way(pdir, "local", job)
        slot = here and {**told(here), "kind": kind(here[1])}
        going_now = [{**told(x), "kind": kind(x[1])} for x in self._present()]
        rm = read_marker(review_marker_path(pdir))
        review_busy = None
        if rm is not None:
            review_busy = {"key": rm.get("key") if usable(rm) else "?"}
        vm = read_marker(slot_path(pdir, "voice"))
        voice_busy = None
        if vm is not None:
            voice_busy = {"scene": vm.get("scene") if usable(vm) else "?"}
        with self._guard:
            run = self._snapshot(self._job_runs.get((pdir.name, job)) or self._runs.get(pdir.name))
            local = self._snapshot(self._local_runs.get(pdir.name))
            review = self._snapshot(self._review_runs.get(pdir.name))
            voice = self._snapshot(self._tool_runs["voice"].get(pdir.name))
            still = self._snapshot(self._tool_runs["still"].get(pdir.name))
            going = self._tool_runs["still"].get(pdir.name)
        if still and going["_m"].get("n"):
            still.update(n=going["_m"]["n"], made=self._made(going["_log"]))
        if still and going["_m"].get("paid"):
            still["paid"] = True
        if still and going["_m"].get("away"):
            still["away"] = True
        fetch = {"fetch_time": self.time_said("fetch", FETCHED)} if unfinished else {}
        return {"runner": self.runner, "run": run, "busy": busy, "going": going_now, "unfinished": unfinished, "unanswered": open_, **fetch,
                "local": {"run": local, "busy": slot},
                "review": {"run": review, "busy": review_busy, "arrivals": self.arrivals.said(pdir.name)},
                "voice": {"run": voice, "busy": voice_busy}, "still": {"run": still, "busy": slot}}

    @staticmethod
    def _made(path: Path) -> int:
        try:
            return sum(x.startswith(b"took: ") for x in path.read_bytes().splitlines())
        except OSError:
            return 0

    def health(self) -> dict:
        """{local: live|test, reviewer: live|test|none, voice: live|test|none} for GET /api/health."""
        return {"local": self.local_kind(), "reviewer": self.reviewer_kind(), "voice": self.voice_kind()}

    def _voice_key_path(self) -> Path:
        return Path(self.voice_key_file or os.environ.get("FILM_ELEVENLABS_KEY_FILE")
                    or ROOT / "pipelines" / "film" / "tools" / "elevenlabs_key.txt")

    def _voices_path(self) -> Path:
        return Path(self.voices_file or os.environ.get("FILM_ELEVENLABS_VOICES")
                    or ROOT / "pipelines" / "film" / "tools" / "elevenlabs_voices.json")

    def voice_kind(self) -> str:
        """none: the key file is not there (an existence check: the file is never opened here); test: a voice_api
        override on a loopback address; live: anything else (the provider itself)."""
        if not self._voice_key_path().is_file():
            return "none"
        if self.voice_api:
            host = urllib.parse.urlsplit(self.voice_api).hostname or ""
            try:
                loop = host == "localhost" or ipaddress.ip_address(host).is_loopback
            except ValueError:
                loop = False
            if loop:
                return "test"
        return "live"

    def local_kind(self) -> str:
        """test only when a renderer is given that is not the platform's own, and the ComfyUI address is given and not port 8000;
        anything else may render on the real ComfyUI: live."""
        if not (self.h3_render and self.comfy):
            return "live"
        p = Path(self.h3_render) if Path(self.h3_render).is_absolute() else ROOT / self.h3_render
        try:
            if not p.is_file() or os.path.samefile(p, ROOT / "scripts/film_production/h3_render.py"):
                return "live"
        except OSError:
            pass
        return self.still_kind()

    def still_kind(self) -> str:
        """test only when a ComfyUI address is given and it is not port 8000; anything else may be the real one: live."""
        port = re.search(r":(\d+)(?:/|$)", (self.comfy or "").split("//", 1)[-1])
        return "live" if port is None or port.group(1) == "8000" else "test"

    def sent_kind(self) -> str:
        """Of a picture that a provider makes for money. test: a stand-in was given; none: this desk makes no paid takes either."""
        return "test" if self.picture_runner else self.runner if self.runner == "live" else "none"

    def reviewer_kind(self) -> str:
        """none: review_run.py finds no tool (its own find_tool, the same rule its --go uses); test: the tool is a .py
        stand-in (the real agy is an executable); live: anything else."""
        try:
            import importlib
            found = importlib.import_module("review_run").find_tool(self.reviewer_tool or os.environ.get(
                "FILM_REVIEW_TOOL"))
        except Exception:
            log.exception("the reviewer tool could not be looked up")
            return "none"
        if not found:
            return "none"
        return "test" if str(found).lower().endswith(".py") else "live"

    def prepare(self, project: str, job: str, mark=None, queued: bool = False) -> dict:
        """queued: the desk's queue asks (start). mark, on every prepare: what the page shows of the run (shown_mark). When it is not that any more, a paid take's
        check does not begin (it would upload), and the others' answers name it in `changed`."""
        try:
            return self._prepare(project, job, mark, queued)
        except RunError:
            raise
        except Exception:
            log.exception("prepare %s %s failed", project, job)
            raise RunError(500, "the video could not be prepared")

    def start(self, project: str, quote: str, confirm_usd, label: str, changed: str | None, queued: bool = False) -> dict:
        """queued: the desk's queue presses, for the director who queued it (run_queue.Runner); it is on record so."""
        try:
            return self._start(project, quote, confirm_usd, label, changed, queued)
        except RunError:
            raise
        except Exception:
            log.exception("start %s failed", project)
            raise RunError(500, START_FAILED)

    def resume(self, project: str, job: str, request_id: str, take: int | None = None) -> dict:
        """take: the request of this take got no answer, and the director found `request_id` on the provider's page."""
        try:
            return self._resume(project, job, request_id, take)
        except RunError:
            raise
        except Exception:
            log.exception("resume %s %s failed", project, job)
            raise RunError(500, START_FAILED)

    def not_made(self, project: str, job: str, take: int) -> dict:
        try:
            return self._not_made(project, job, take)
        except RunError:
            raise
        except Exception:
            log.exception("closing the request of %s %s take %s failed", project, job, take)
            raise RunError(500, "that could not be saved")

    def local_prepare(self, project: str, job, mark=None, part=None, seed=None, queued: bool = False) -> dict:
        """part: only this part of a chained take is made again, with `seed`, or a random one."""
        try:
            return self._local_prepare(project, job, mark, part, seed, queued)
        except RunError:
            raise
        except Exception:
            log.exception("local prepare %s %s failed", project, job)
            raise RunError(500, "the render could not be prepared")

    def local_start(self, project: str, quote, confirm, queued: bool = False) -> dict:
        try:
            return self._local_start(project, quote, confirm, queued)
        except RunError:
            raise
        except Exception:
            log.exception("local start %s failed", project)
            raise RunError(500, START_FAILED)

    def still_prepare(self, project: str, entry, mark=None, n=None, like=None, film=None) -> dict:
        try:
            return self._still_prepare(project, entry, mark, n, like, film)
        except RunError:
            raise
        except Exception:
            log.exception("still prepare %s %s failed", project, entry)
            raise RunError(500, "the picture could not be prepared")

    def still_start(self, project: str, quote, confirm, shot=None) -> dict:
        try:
            return self._still_start(project, quote, confirm, shot)
        except RunError:
            raise
        except Exception:
            log.exception("still start %s failed", project)
            raise RunError(500, START_FAILED)

    def review_prepare(self, project: str, key, file=None, brief="review") -> dict:
        try:
            return self._review_prepare(project, key, file, brief)
        except RunError:
            raise
        except Exception:
            log.exception("review prepare %s %s failed", project, key)
            raise RunError(500, "the review could not be prepared")

    def review_cancel(self, project: str, quote) -> dict:
        """The director closed a list without sending it: its place is free, so reviews on arrival go on."""
        with self._guard:
            q = self._review_quotes.get(project)
            if q is not None and q["id"] == quote:
                del self._review_quotes[project]
        return {"ok": True}

    def review_stop(self, project: str) -> dict:
        try:
            return self._review_stop(project)
        except RunError:
            raise
        except Exception:
            log.exception("review stop %s failed", project)
            raise RunError(500, "the review could not be stopped")

    def voice_prepare(self, project: str, scene, lines=None, mark=None) -> dict:
        try:
            return self._voice_prepare(project, scene, lines, mark)
        except RunError:
            raise
        except Exception:
            log.exception("voice prepare %s %s failed", project, scene)
            raise RunError(500, "the voice run could not be prepared")

    def voice_start(self, project: str, quote, confirm_chars) -> dict:
        try:
            return self._voice_start(project, quote, confirm_chars)
        except RunError:
            raise
        except Exception:
            log.exception("voice start %s failed", project)
            raise RunError(500, START_FAILED)

    def voices_refresh(self) -> dict:
        try:
            return self._voices_refresh()
        except RunError:
            raise
        except Exception:
            log.exception("the voices refresh failed")
            raise RunError(500, "the voices could not be fetched")

    def review_start(self, project: str, quote) -> dict:
        try:
            return self._review_start(project, quote)
        except RunError:
            raise
        except Exception:
            log.exception("review start %s failed", project)
            raise RunError(500, START_FAILED)

    # ------------------------------------------------------------------ snapshots
    @staticmethod
    def _snapshot(run: dict | None) -> dict | None:
        if run is None:
            return None
        out = {k: v for k, v in run.items() if not k.startswith("_")}
        if "lines" in run:
            out["lines"] = list(run["lines"])
        return out

    def _locked_snapshot(self, run: dict) -> dict:
        with self._guard:
            return self._snapshot(run)
