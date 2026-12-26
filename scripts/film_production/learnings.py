"""The film platform's own learnings: an inbox the platform specialist works and the director rules on.

    python scripts/film_production/learnings.py [--file F] add --text T [--project P] [--source S] [--by director|claude]
    python scripts/film_production/learnings.py [--file F] list [--state S] [--json]
    python scripts/film_production/learnings.py [--file F] propose <id> --outcome covered|rule|app|trial|decline --text T
    python scripts/film_production/learnings.py [--file F] rule <id> accept|decline [--words "<the director's words>"]
    python scripts/film_production/learnings.py [--file F] close <id> --changed p1,p2 --note T

The file is pipelines/film-platform/learnings.jsonl (FILM_PLATFORM_LEARNINGS or --file override it), written only
here: one JSON object per line, appended under a lock (learnings.jsonl.lock beside it, kept), never rewritten. A
learning's current state is its last line. States: open -> proposed (the specialist) -> accepted | declined (the
director) -> closed (an accepted one, once the change is made). `rule` is refused from a conversation on the desk
(FILM_DESK_PANEL set): a ruling is the director's click. The specialist's contract: pipelines/film-platform/CONTEXT.md.
Exit codes: 0 ok, 1 refused or user error, 2 the file is corrupt. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from fp import FileLock, assistants  # noqa: E402  (the ledger's cross-process lock, here on a lock file beside the inbox)

DEFAULT_FILE = ROOT / "pipelines" / "film-platform" / "learnings.jsonl"
ENV_FILE = "FILM_PLATFORM_LEARNINGS"
STATES = ("open", "proposed", "accepted", "closed", "declined")
OUTCOMES = ("covered", "rule", "app", "trial", "decline")
BY = ("director", *assistants.ASSISTANTS)
TEXT_MAX = 1000
WORDS_MAX = 600
ID_RE = re.compile(r"P(\d{4,})")
PANEL_REFUSAL = "refused: a ruling cannot be made from a conversation on the desk. The director rules."


class UserError(Exception):
    """Bad input or a refusal: exit 1, message only."""


class CorruptError(Exception):
    """The file does not read: exit 2."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def inbox(path=None) -> Path:
    """The file: an explicit path, else FILM_PLATFORM_LEARNINGS, else pipelines/film-platform/learnings.jsonl."""
    if path:
        return Path(path)
    return Path(os.environ[ENV_FILE]) if os.environ.get(ENV_FILE) else DEFAULT_FILE


def words(text, what: str, limit: int, required: bool = True) -> str:
    text = "" if text is None else str(text)
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t" for ch in text):
        raise UserError(f"{what} holds a control character")
    text = " ".join(text.split())
    if required and not text:
        raise UserError(f"{what} is empty")
    if len(text) > limit:
        raise UserError(f"{what} is too long: keep it under {limit} characters")
    return text


def read_lines(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        raise CorruptError(f"cannot read {path.as_posix()}")
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            raise CorruptError(f"{path.as_posix()} line {i} is not JSON")
        if not isinstance(rec, dict) or not ID_RE.fullmatch(str(rec.get("id", ""))):
            raise CorruptError(f"{path.as_posix()} line {i} has no learning id")
        out.append(rec)
    return out


def current(path=None) -> dict[str, dict]:
    """id -> the learning as its last line states it, in the order the ids were first filed."""
    state: dict[str, dict] = {}
    for rec in read_lines(inbox(path)):
        state[rec["id"]] = rec
    return state


class _Locked:
    """Held across a write's read, check and append (learnings.jsonl.lock beside the file, kept)."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = FileLock(path.with_name(path.name + ".lock"))

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.lock.acquire():
            raise UserError("the platform learnings file is in use by another command; try again")
        return self

    def __exit__(self, *exc):
        self.lock.release()


def _append(path: Path, rec: dict) -> dict:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def _get(state: dict, ident: str) -> dict:
    rec = state.get(str(ident).strip().upper())
    if rec is None:
        raise UserError(f"no platform learning {ident} (have: {', '.join(state) or 'none'})")
    return dict(rec)


def add(text, project=None, source=None, by="claude", path=None) -> dict:
    """File a new learning, state open; returns its record (with the new id)."""
    text = words(text, "text", TEXT_MAX)
    source = words(source, "source", WORDS_MAX, required=False)
    if by not in BY:
        raise UserError(f"--by is {' or '.join(BY)}")
    project = words(project, "project", 120, required=False) or None
    p = inbox(path)
    with _Locked(p):
        state = current(p)
        n = max((int(ID_RE.fullmatch(k).group(1)) for k in state), default=0) + 1
        stamp = now()
        return _append(p, {"id": f"P{n:04d}", "text": text, "project": project, "source": source, "by": by,
                           "date": stamp, "updated": stamp, "state": "open", "proposal": None, "ruling": None,
                           "changed": [], "note": ""})


def propose(ident, outcome, text, path=None) -> dict:
    """The specialist's proposal on an open (or already proposed) learning -> proposed."""
    if outcome not in OUTCOMES:
        raise UserError(f"--outcome is one of {', '.join(OUTCOMES)}")
    text = words(text, "text", TEXT_MAX)
    p = inbox(path)
    with _Locked(p):
        rec = _get(current(p), ident)
        if rec["state"] not in ("open", "proposed"):
            raise UserError(f"{rec['id']} is {rec['state']}; only an open or proposed learning takes a proposal")
        rec.update({"state": "proposed", "proposal": {"outcome": outcome, "text": text}, "updated": now()})
        return _append(p, rec)


def rule(ident, verdict, said, path=None) -> dict:
    """The director's ruling on a proposed learning -> accepted | declined. Never from a conversation on the desk."""
    if "FILM_DESK_PANEL" in os.environ:
        raise UserError(PANEL_REFUSAL)
    if verdict not in ("accept", "decline"):
        raise UserError("rule takes accept or decline")
    said = words(said, "--words (the director's words)", WORDS_MAX, required=False)
    p = inbox(path)
    with _Locked(p):
        rec = _get(current(p), ident)
        if rec["state"] != "proposed":
            raise UserError(f"{rec['id']} is {rec['state']}; the director rules on a proposed learning")
        stamp = now()
        rec.update({"state": "accepted" if verdict == "accept" else "declined",
                    "ruling": {"words": said, "date": stamp}, "updated": stamp})
        return _append(p, rec)


def close(ident, changed, note, path=None) -> dict:
    """An accepted learning whose change is made -> closed, with the paths it changed."""
    paths = [x.strip().replace("\\", "/") for x in (changed or "").split(",") if x.strip()]
    if not paths:
        raise UserError("--changed names the files the change touched: p1,p2")
    note = words(note, "--note", TEXT_MAX)
    p = inbox(path)
    with _Locked(p):
        rec = _get(current(p), ident)
        if rec["state"] != "accepted":
            raise UserError(f"{rec['id']} is {rec['state']}; only an accepted learning is closed")
        rec.update({"state": "closed", "changed": paths, "note": note, "updated": now()})
        return _append(p, rec)


def line(rec: dict) -> str:
    bits = [f"{rec['id']} [{rec.get('state')}]", rec.get("text") or ""]
    if rec.get("project"):
        bits.append(f"(project {rec['project']})")
    if rec.get("proposal"):
        bits.append(f"| proposal {rec['proposal'].get('outcome')}: {rec['proposal'].get('text')}")
    if rec.get("ruling"):
        bits.append(f"| ruling {rec['ruling'].get('date')}" + (f": \"{rec['ruling']['words']}\"" if rec["ruling"].get("words") else ""))
    if rec.get("changed"):
        bits.append(f"| changed {', '.join(rec['changed'])}")
    return " ".join(bits)


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kw):
        kw.setdefault("allow_abbrev", False)
        super().__init__(*args, **kw)

    def error(self, message):
        raise UserError(f"{self.prog}: {message}")


def build_parser() -> Parser:
    ap = Parser(prog="learnings", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", help="the learnings file (default: FILM_PLATFORM_LEARNINGS, else the platform's)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("add")
    s.add_argument("--text", required=True)
    s.add_argument("--project")
    s.add_argument("--source")
    s.add_argument("--by", choices=BY, default="claude")
    s = sp.add_parser("list")
    s.add_argument("--state", choices=STATES)
    s.add_argument("--json", action="store_true")
    s = sp.add_parser("propose")
    s.add_argument("id")
    s.add_argument("--outcome", required=True, choices=OUTCOMES)
    s.add_argument("--text", required=True)
    s = sp.add_parser("rule")
    s.add_argument("id")
    s.add_argument("verdict", choices=["accept", "decline"])
    s.add_argument("--words", default="")
    s = sp.add_parser("close")
    s.add_argument("id")
    s.add_argument("--changed", required=True)
    s.add_argument("--note", required=True)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        a = build_parser().parse_args(argv)
        if a.cmd == "list":
            recs = [r for r in current(a.file).values() if not a.state or r.get("state") == a.state]
            if a.json:
                print(json.dumps(recs, indent=2, ensure_ascii=False))
            elif not recs:
                print("no platform learnings" + (f" {a.state}" if a.state else ""))
            for r in recs if not a.json else ():
                print(line(r))
            return 0
        if a.cmd == "add":
            rec = add(a.text, a.project, a.source, a.by, a.file)
        elif a.cmd == "propose":
            rec = propose(a.id, a.outcome, a.text, a.file)
        elif a.cmd == "rule":
            rec = rule(a.id, a.verdict, a.words, a.file)
        else:
            rec = close(a.id, a.changed, a.note, a.file)
        print(f"platform learning {rec['id']} {rec['state']}: {rec['text']}")
        return 0
    except UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except CorruptError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
