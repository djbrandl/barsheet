"""The process of an assistant's turn: started so that all it starts ends with it, and how it is ended."""
from __future__ import annotations

import os
import signal
import subprocess
import threading
from pathlib import Path

from desk_base import CLAUDE, log

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]


    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    class _BasicLimits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes",
                                                    "OtherBytes")]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def attach_job(proc: subprocess.Popen) -> int | None:
    """Windows: put the process in a Job Object that kills everything in it when closed (the turn's end, or the desk's
    own end however it ends), so grandchildren die with it. None elsewhere (a process group, killed by kill_run).
    Raises OSError (logged) when the job cannot be made: the caller does not let the turn run without one."""
    if os.name != "nt":
        return None
    job = None
    try:
        job = _k32.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        info = _ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        handle = _k32.OpenProcess(0x0101, False, proc.pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not _k32.AssignProcessToJobObject(job, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _k32.CloseHandle(handle)
        return int(job)
    except OSError:
        if job:
            _k32.CloseHandle(job)
        log.error("could not put a Claude turn in a Job Object", exc_info=True)
        raise


class ClaudeRun:
    """One running turn for a project: a `claude -p` child, or Gemini's."""

    def __init__(self, who: str = CLAUDE):
        self.who = who
        self.mode = ""  # the turn's, once it started
        self.folder: Path | None = None  # a temp folder removed with the turn: it holds what the assistant's program reads there
        self.proc: subprocess.Popen | None = None
        self.created: int | None = None  # the child's creation time (the turn marker's check against pid reuse)
        self.job: int | None = None
        self.lock = threading.Lock()
        self.attached = False  # a request handler owns it (from the start) and frees the slot itself
        self.stopped = False
        self.timed_out = False
        self.stderr: list[str] = []
        self.stderr_read: threading.Thread | None = None  # fills it, and ends with the child


def kill_run(run: ClaudeRun) -> None:
    """Kill the process and everything it started, whether or not the parent is still alive."""
    with run.lock:
        job, run.job = run.job, None
    if job is not None:
        _k32.TerminateJobObject(job, 1)
        _k32.CloseHandle(job)
    proc = run.proc
    if proc is None:
        return
    try:
        if os.name == "nt":
            if job is None and proc.poll() is None:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass
