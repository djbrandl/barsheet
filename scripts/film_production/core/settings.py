"""This PC's settings: barsheet.local.json at the root, never in the repository, and the files its keys are in. The one place that
reads and writes them. What it holds: who answers (core/assistants.py), and where ComfyUI is:
  "comfy_home": ComfyUI's own folder, for the lists of its models and the videos made there by hand; pictures and takes do without it
  "comfy_url": its address, when it is not the usual one
A key is never in there: it is in a file of its own, which git ignores too. The environment goes before each of them."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import base, comfy, files

FILE = Path(__file__).resolve().parents[3] / "barsheet.local.json"
COMFY_HOME, COMFY_URL = "BARSHEET_COMFY_HOME", "COMFY_URL"  # the variables
USUAL_COMFY, OTHER_COMFY = "http://localhost:8000", "http://localhost:8188"  # the desktop app's, and that of one started by hand


def local_file() -> Path:
    return Path(os.environ.get("BARSHEET_LOCAL") or FILE)


def local() -> dict:
    """What it holds, {} when it is not there or does not read."""
    try:
        got = json.loads(local_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def change(how) -> None:
    """how(settings) in the file, with whatever else it holds kept. A file that does not read is not written over."""
    f = local_file()
    with base.FileLock(f.with_name(f.name + ".lock"), "the settings are being written by another press; try again"):
        _change(f, how)  # one writer at a time, of this program's threads and of every other program


def _change(f: Path, how) -> None:
    while True:
        try:
            was = f.read_bytes()
        except FileNotFoundError:
            was = None
        try:
            now = json.loads(was.decode("utf-8-sig")) if was else {}
        except ValueError:
            now = None
        if not isinstance(now, dict):
            raise ValueError(f"{f.name} does not read as settings, so nothing was written to it.")
        how(now)
        if files.swap_in(f, files.as_json(now) + os.linesep.encode(), was):
            return


def save_key(file: Path, key: str) -> None:
    """A key in its own file; "" removes it. What was there is not read."""
    from . import sends  # its rule of what can be a key
    key = key.strip()
    if key and not (sends.can_be_a_key(key) and 8 <= len(key) <= 500):
        raise ValueError("That is no key: a key is one long word with no space in it.")
    if key:
        file.parent.mkdir(parents=True, exist_ok=True)
        files.swap_in(file, key.encode("ascii"), private=True)
    else:
        file.unlink(missing_ok=True)


def _said(name: str) -> str:
    x = local().get(name)
    return x.strip() if isinstance(x, str) else ""


def comfy_home() -> Path | None:
    """ComfyUI's folder, None when nothing names one."""
    given = os.environ.get(COMFY_HOME) or _said("comfy_home")
    return Path(given).resolve() if given else None


def comfy_python() -> Path | None:
    """The Python that ComfyUI runs on: its own environment, or the one beside a portable ComfyUI."""
    home = comfy_home()
    return next((f for x in (".venv/Scripts/python.exe", "venv/Scripts/python.exe", "../python_embeded/python.exe", ".venv/bin/python", "venv/bin/python")
                 if (f := home / x).is_file()), None) if home else None


def comfy_url() -> str:
    return os.environ.get(COMFY_URL) or _said("comfy_url") or USUAL_COMFY


def set_comfy(folder: str, url: str) -> None:
    """Where ComfyUI is; "" takes one away. ValueError with the sentence for the page."""
    folder, url = folder.strip().strip('"').strip(), url.strip().rstrip("/")  # Windows copies a path with its quotation marks
    if folder:
        at = Path(folder)
        try:
            there = at.is_absolute() and at.is_dir()
            models = there and (at / "models").is_dir()
        except (OSError, ValueError):
            there = models = False
        if not there:
            raise ValueError("There is no such folder on this PC. Give its whole path, as in C:/Users/you/Documents/ComfyUI.")
        if not models:
            raise ValueError("That is not ComfyUI's folder: it has no folder named models in it.")
        folder = at.resolve().as_posix()
    if url:
        try:
            comfy.own_address(url)
        except base.UserError:
            raise ValueError("The address is one of this PC, as in http://localhost:8188.") from None

    def put(now: dict) -> None:
        for name, value in (("comfy_home", folder), ("comfy_url", "" if url == USUAL_COMFY else url)):
            now.pop(name, None)
            if value:
                now[name] = value
    change(put)
