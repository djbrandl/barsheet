"""What answers.py puts under every Python process it starts, before anything else runs (sitecustomize): a clock that
stands still, a list of the random values that were handed out, and a fence.

The clock: datetime.now, time.time and their kin say the time in <home>/clock, which answers.py moves on by hand. A date in
an answer is therefore the same in every copy and need not be masked, so a wrong date shows. time.monotonic goes on: locks
and time limits stand on it.
The random values: what secrets and uuid gave is written down, and those values, no others, are masked. A hash never is.
The fence: no address but this run's stand-in on 127.0.0.1, no key file, no world outside the run's folder, nothing
written outside it, no program but Python. What was tried is refused, written down, and ends answers.py with 2."""
import datetime as _dt
import os
import re
import secrets
import sys
import time
import uuid

HOME = os.environ["ANSWERS_HOME"]  # this process's part of the run: clock, randoms, refused
RUN = os.path.normcase(os.path.abspath(os.environ["ANSWERS_RUN"]))  # the run's whole folder: the only place written to
PORT = int(os.environ["ANSWERS_PORT"])  # the stand-in for ComfyUI and the voices


def _add(name: str, line: str) -> None:
    fd = os.open(os.path.join(HOME, f"{name}.{os.getpid()}"), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
    try:
        os.write(fd, (line + "\n").encode("utf-8", "replace"))
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- the clock
def clock() -> float:
    fd = os.open(os.path.join(HOME, "clock"), os.O_RDONLY)
    try:
        return float(os.read(fd, 40))
    finally:
        os.close(fd)


class datetime(_dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(clock(), tz)

    @classmethod
    def today(cls):
        return cls.now()

    @classmethod
    def utcnow(cls):
        return cls.now(_dt.timezone.utc).replace(tzinfo=None)


def _at(real):
    return lambda secs=None: real(clock() if secs is None else secs)


_dt.datetime = datetime
_strftime, _localtime = time.strftime, time.localtime
time.time, time.time_ns = clock, lambda: int(clock() * 1e9)
time.gmtime, time.localtime = _at(time.gmtime), _at(time.localtime)
time.strftime = lambda form, t=None: _strftime(form, _localtime(clock()) if t is None else t)

# --------------------------------------------------------------------------- the random values
_hex, _url, _uuid4 = secrets.token_hex, secrets.token_urlsafe, uuid.uuid4


def _noted(value: str) -> str:
    _add("randoms", value)
    return value


def _new_uuid():
    x = _uuid4()
    _add("randoms", f"{x.hex}\n{x}\n{x.hex[:12]}")  # the desk uses the first 12 on their own
    return x


secrets.token_hex = lambda n=None: _noted(_hex(n))
secrets.token_urlsafe = lambda n=None: _noted(_url(n))
uuid.uuid4 = _new_uuid

# --------------------------------------------------------------------------- the fence
_KEY = re.compile(r"[^/\\]*(token[^/\\]*|_key|apikey)\.txt$", re.I)
_WRITES = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
_CHANGES = {"os.remove": (0,), "os.rename": (0, 1), "os.rmdir": (0,), "os.mkdir": (0,), "os.link": (1,), "os.symlink": (1,),
            "os.truncate": (0,), "os.utime": (0,), "shutil.rmtree": (0,)}
_PYTHON = re.compile(r"(python|pythonw|py)[\d.]*(\.exe)?", re.I)


def _refuse(what: str):
    _add("refused", what)
    raise PermissionError(f"answers.py: {what}")


def _place(path) -> str | None:
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    return os.path.normcase(os.path.abspath(path)) if isinstance(path, (str, os.PathLike)) else None


def _mine(p: str) -> bool:
    return p.startswith(RUN + os.sep) or p == RUN


def _watch(event: str, args) -> None:
    if event == "open":
        p = _place(args[0])
        if p is None or _mine(p):
            return
        mode, flags = args[1], args[2] or 0
        writes = any(c in mode for c in "wax+") if isinstance(mode, str) else bool(flags & _WRITES)
        if _KEY.fullmatch(os.path.basename(p)):
            _refuse(f"a key file was to be opened: {p}")
        if os.path.basename(p).startswith("production.json"):
            _refuse(f"a ledger outside the run was to be opened: {p}")
        if writes and "__pycache__" not in p and p not in (r"\\.\nul", "/dev/null"):
            _refuse(f"a file outside the run was to be written: {p}")
    elif event in _CHANGES:
        for i in _CHANGES[event]:
            p = _place(args[i])
            if p is not None and not _mine(p) and "__pycache__" not in p:
                _refuse(f"{event} outside the run: {p}")
    elif event == "socket.connect":
        at = args[1]
        if not (isinstance(at, tuple) and at[0] in ("127.0.0.1", "::1", "localhost") and at[1] == PORT):
            _refuse(f"a connection to {at}")
    elif event == "socket.getaddrinfo":
        if args[0] not in (None, "", "127.0.0.1", "::1", "localhost"):
            _refuse(f"a look-up of {args[0]}")
    elif event == "subprocess.Popen":
        line = args[1] if isinstance(args[1], str) else " ".join(map(str, args[1][:1]))
        first = str(args[0] or (line[1:].split('"')[0] if line[:1] == '"' else line.split(" ")[0]))
        if not _PYTHON.fullmatch(os.path.basename(first)):
            _refuse(f"another program was to be started: {os.path.basename(first)}")


sys.addaudithook(_watch)
