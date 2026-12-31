"""How Google's Antigravity CLI (`agy`) is started, in one place: the plan's login, the settings of one session, the variables
that reach it, whether paid AI credits are on, what it brings of its own (hooks, rules, skills), and whether it says it used
credits.

A review (review_run.py) and a Gemini turn of a conversation (desk/gemini_turn.py) both start the tool; what neither may
loosen is here. Nothing here starts it. Only its settings files and its program are read, never a login or a key file.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

if (_scripts := str(Path(__file__).resolve().parents[1])) not in sys.path:
    sys.path.insert(0, _scripts)
from film_production import agy_rules  # noqa: E402
from film_production.core import files as files_  # noqa: E402

# every action the tool takes a rule for; a deny rule holds in every permission mode. escalate_admin is asked by a command that
# wants administrator rights, so the deny on command stops it before that
ACTIONS = ("read_file", "write_file", "command", "escalate_admin", "read_url", "execute_url", "download_url", "mcp")
# the other names its rule parser knows (agy_rules.py reads them from the program), for which a rule would hold nothing back:
# unsandboxed rules are ignored ("no longer a valid rule, use command() instead"), so the deny on command and the pinned sandbox
# hold; custom is a plugin's own action and takes no rule without that plugin's id, and with nobody to ask it is refused by itself
NO_RULE = ("unsandboxed", "custom")
# the programs these lists were compared with (tests/test_gemini_tool.py), by the sha1 of agy.exe. The tool replaces itself without
# asking; another one is held to the same and is named on the Health page
CHECKED = {"09ca60282b3425955ff01d05eb949e01748e6ac5": "1.6.2", "a7cfc28d8608c8a289d1da82b29ae56e500aeaed": "1.6.4",
           "0a452800181318a3c13f06e610984be96298ce3d": "1.6.5", "eb49149e57150bf4aa9fd59f2a6a1d81196637fc": "1.6.7"}
# Held for every session (`--settings`, never saved). `modelProvider` "gemini" would bill an API key in place of the plan's
# login; a shared server would run on its own settings.
PINNED = {"useG1Credits": False, "modelProvider": "", "sharedServer": "off", "agentMode": "", "allowNonWorkspaceAccess": False,
          "enableTerminalSandbox": True, "disableSlashCommands": True}
# what the tool needs to start, to find its login and to write a temp file; nothing else of our environment reaches it, so no
# variable can sign it in to a paid cloud account
ENV_KEEP = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE",
            "HOMEPATH", "HOME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "USERNAME", "USER", "LANG"}

# --------------------------------------------------------------------------- reading what it says of credits
# the setting that lets it go on with paid credits: useG1Credits in its own file, useAiCredits in the shared one
SWITCH = re.compile(r"(?:use|enable|allow)\w*(?:credit|overage)\w*", re.I)
ANSWER = {"response", "text", "text_delta", "content", "thinking", "parameters", "prompt", "title", "name"}  # not its own words
CREDIT = re.compile(r"credit|overage", re.I)
USE = re.compile(r"\b(?:use|uses|used|using|usage|spen[dt]\w*|cost\w*|consum\w*|charg\w*|bill\w*|deduct\w*|paid|paying|enabled)\b", re.I)
LEFT = re.compile(r"remain|availab|balance|\bleft\b|minimum", re.I)
NOTHING = re.compile(r"\s*(?:|[+-]?0+(?:\.0*)?(?:\s*(?:ai|g1|paid)?\s*credits?)?|false|no|none|null|off|disabled|not used|unused|n/?a)\s*", re.I)
KIND = r"(?:AI|G1|Google(?: One)?|paid|purchased|extra)"
LABEL = re.compile(rf"\s*(?:{KIND} )*(?:credits?|overages?)(?: (?:used|spent|consumed|charged|on|enabled|billing))?\s*", re.I)
_USED = (r"(?:used|using|uses|spen[dt]\w*|consum\w+|charg\w+|billed|billing|deduct\w+|cost\w*|paid (?:with|by|from|for)|paying|"
         r"(?:continuing|continued|running|now) (?:on|with)|f[ae]ll\w* back (?:to|on|onto)|switch\w* (?:over )?to|buying|bought)")
_GAP = rf"(?:(?!\b{_USED}\b)(?:[^.,!?;:\n]|\.(?=\d))){{0,60}}?"  # within one clause; a decimal point does not end it
_NOT = r"(?:\bno\b|\bnot\b|n't\b|\bnever\b|\bwithout\b|(?<![\d.])0(?:\.0+)?(?![\d.]))"
_OFFER = re.compile(r"\b(?:can|could|may|might|would|please|if|unless|until|whether|to be)\b", re.I)
_ZERO = re.compile(r"\s*[:=]?\s*0+(?:\.0*)?(?![\d.])")
_FILE = re.compile(r"\S*[/\\]\S*|\S+\.[a-z0-9]{2,5}\b", re.I)  # a path or a file's name says nothing


def _said(credits: str) -> re.Pattern:
    return re.compile(rf"\b{_USED}\b{_GAP}\b{credits}\b|"
                      rf"\b{credits}\b{_GAP}\b(?:used|spent|consumed|charged|billed|deducted|paying|enabled|active|in use|"
                      rf"(?:is|are|now|been|turned|switched) on)\b", re.I)


SAID = _said(rf"(?:{KIND} ){{0,3}}(?:credits?|overages?)")  # in a field of its own output

# In its notices (stderr) a clause that names paid credits says that they are on or in use, unless it is one of these. Many are the
# program's own sentences (1.5.28).
_AI = rf"(?:{KIND} ){{0,3}}(?:credits?|overages?)"
_OFF = r"(?:none|off|disabled|false|no|unused|not (?:used|enabled|active)|n/a)"
_NIL = r"0+(?:\.0*)?(?: of \d+)?(?: credits?)?"
_PAID = re.compile(rf"\b(?:{KIND} credits?|overages?)\b|\b(?:use|enable|allow) (?:\w+ )?credits? ?[:=]", re.I)
_FILM = re.compile(rf"(?<!\bAI )(?<!\bG1 )\b(?:end|opening|closing|title|film|movie|rolling|cast) credits?\b|(?<!\bAI )(?<!\bG1 )\bcredits? (?:roll|sequence|crawl|card)s?\b", re.I)
_IS_ON = re.compile(rf"\bcredits? ?[:=] ?(?:on|true|yes|active|enabled)\b|\b(?:credits?|overages?)\b (?:(?!(?:can|could|may|might|would|to|not|no)\b)\w+ )?"
                    rf"(?:is|are|were|was|been|being|now)(?: being| now)? (?:on|active|enabled|in use|used|charged|spent|billed|consumed|deducted)\b|"
                    rf"\b(?:is|are|was|were|been)(?: now)? {_USED}\b{_GAP}\b{_AI}\b", re.I)
_IF = re.compile(rf"\b(?:if|unless|until|whether)\b.*\b{_AI}\b", re.I)
_NONE = re.compile("|".join((
    rf"\b(?:no|(?<![\d.,])0(?:\.0+)?) {_AI}\b",
    rf"(?:\bnot|n't|\bnever|\bwithout)(?: (?:be|been|being|currently))?(?: {_USED})?(?: you)?(?: for)?(?: any)? {_AI}\b",
    rf"\b{_AI} (?:(?:are|is|were|was|have|has|do|does|will|can)(?: been| be)? ?(?:not\b|n't|never\b|{_OFF}\b)|(?:aren|isn|weren|wasn|haven|hasn|don|won|can)'t\b|not\b)",
    rf"\b{_AI}(?: (?:used|spent|charged))? ?[:=]? ?{_OFF}\s*$", rf"\b{_AI}\b[^:=]{{0,40}}[:=]? ?(?<![\d.,]){_NIL}\s*$",
    rf"\b(?:out of|insufficient|not enough|lack(?:s|ing)?)(?: prepaid)? {_AI}\b",
    rf"\b{_AI}(?: balance)?(?: (?:is|are|has|have))?(?: been)? (?:too low|insufficient|exhausted|depleted)\b")), re.I)
_OFFERED = re.compile(rf"(?:^|\bto continue,? )(?:enable|turn on|buy|purchase|add|get|upgrade)\b.*\b{_AI}\b(?! ?[:=])|^use {_AI} to\b", re.I)
_CLAUSE = re.compile(rf"(?<=[.!?])\s+|[;,\[\]]|:\s+(?=[A-Za-z(])(?!(?:{_OFF}|on|true|yes|active|enabled)\s*[.!]*$)|\s-+\s|\s(?:and|but|so|then|because|while)\s", re.I)
_MORE = re.compile(r"\b(?:buying|bought|purchasing|purchased|topping up|topped up)\b|\b(?:charged|billed|deducted|spent)\W+[$]?0*(?:[1-9]|\.\d*[1-9])", re.I)
_PATH = re.compile(r"(?<!\S)[\"'(]?(?:[A-Za-z]:|~|\.{1,2})?[/\\][^\s,;:]*|"  # and a file's name: neither says anything
                   r"[^\s=:,;()\[\]]{1,200}\.(?:mp4|mov|webm|mkv|m4v|wav|mp3|flac|ogg|m4a|png|jpe?g|webp|gif|md|txt|json)\b", re.I)


def _words(x) -> str:
    """usedG1Credits, G1_CREDITS -> used G1 Credits, G1 CREDITS"""
    return " ".join(re.sub(r"[_\W]+", " ", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(x))).split())


def _notice_says(line: str) -> bool:
    """One line of the tool's stderr. What it says of paid credits in words this does not know counts as used: that costs an
    answer, the other way costs money. Credits not named as paid ones may be the prompt's (a film has credits too), so
    they count only where they are said to be used or on."""
    line = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[_\s]+", " ", _FILM.sub("titles", _PATH.sub("", line))).strip()
    if not CREDIT.search(line):
        return False
    if _MORE.search(line):
        return True
    for clause in (x.strip(" .!()\"'") for x in _CLAUSE.split(line) if x and CREDIT.search(x)):
        named = bool(_PAID.search(clause))
        if not named and not SAID.search(clause) and not _IS_ON.search(clause) or clause.endswith("?") or _IF.search(clause):
            continue
        if len(CREDIT.findall(clause)) == 1 and _NONE.search(clause):
            continue
        used = SAID.search(clause)
        if not _IS_ON.search(clause) and (_OFFERED.search(clause) or _OFFER.search(clause) or LEFT.search(clause) and not used):
            continue
        return True
    return False


def says_credits_used(text: str, notices: bool = False) -> bool:
    """Whether a sentence of the tool says that paid credits were used or are on. An offer of them, a refusal for want of them
    and what is left of them say no such thing. notices: its stderr, read line by line and more strictly (_notice_says); there
    what is left, said twice, must also be the same number."""
    if notices:
        lines = [x for x in (_PATH.sub("", line) for line in (text or "").splitlines()) if CREDIT.search(x)]
        left = {n[1] for x in lines if LEFT.search(x) for n in [re.search(r"(?<![\w.:])0*(\d+)(?![\w.:]\w)", re.sub(r"^[^\]]{0,80}\] ", "", x))] if n}
        return len(left) > 1 or any(map(_notice_says, lines))
    for line in re.split(r"(?<=[.!?;])\s+|\n", text or ""):
        line = re.sub(r"[_\s]+", " ", _FILE.sub(" ", line))
        for m in (*SAID.finditer(line), *_IS_ON.finditer(line)):
            before = re.split(r"[,;:]", line[:m.start()])[-1]
            if (re.search(_NOT, m.group(0), re.I) or re.search(rf"{_NOT}\s+(?:\w+\s+)?$", before, re.I)
                    or _OFFER.search(before + m.group(0)) or _ZERO.match(line, m.end()) or line.rstrip().endswith("?")):
                continue
            return True
    return False


def names_credits(x, trail: tuple = ()) -> bool:
    """Whether a line of the tool's own JSON says it spent credits or has them on, by a field's name or by its words. When a
    field that names credits says neither, it counts as spent. The answer's own words are never read for it."""
    if isinstance(x, dict):
        return any(names_credits(v, (*trail, _words(k))) for k, v in x.items() if str(k).lower() not in ANSWER)
    if isinstance(x, (list, tuple)):
        return any(names_credits(v, trail) for v in x)
    if x is None or x is False or isinstance(x, str) and NOTHING.fullmatch(x):
        return False
    at = next((i for i, k in enumerate(trail) if CREDIT.search(k)), None)
    if at is None:
        return isinstance(x, str) and (bool(LABEL.fullmatch(_words(x))) or says_credits_used(x))
    if isinstance(x, (int, float)) and x == 0:
        return False
    for said in (*([x] if isinstance(x, str) else ()), *reversed(trail[at:])):  # the closest word decides
        if USE.search(said):
            return True
        if LEFT.search(said):
            return False
    return True


# --------------------------------------------------------------------------- whether paid credits are on
def settings_files(home: Path) -> list[Path]:
    """Every file the tool can take the setting from: its own, the ones it inherits from, and each project's, which wins
    over its own. Raises OSError when the projects' folder is there and cannot be listed."""
    root = home / ".gemini"
    try:
        projects = sorted(p for p in (root / "config" / "projects").iterdir() if p.suffix.lower() == ".json")
    except FileNotFoundError:
        projects = []
    return [root / "antigravity-cli" / "settings.json", root / "config" / "config.json", root / "antigravity" / "settings.json", *projects]


def _switched_on(path: Path) -> bool:
    """The setting stands in the file, at any depth, as anything but false. Raises OSError or ValueError when it does not read."""
    seen = []

    def look(pairs):  # each pair as written: a name given twice counts twice
        seen.extend(v for k, v in pairs if SWITCH.fullmatch(k))
        return dict(pairs)
    try:
        kept = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=look)
    except FileNotFoundError:
        return False
    except RecursionError:
        raise ValueError("nested too deep") from None
    if not isinstance(kept, dict):
        raise ValueError("not a settings file")
    return any(v is not False for v in seen)


def credits_refusal(home: Path | None = None) -> str | None:
    """Why the tool may not be started now: the sentence for the director, naming the file, or None when no settings file of
    it has paid credits on. What cannot be read counts as on. Asked before every start: the files change outside the desk."""
    where = ".gemini/config/projects"  # what is being read, for the sentence
    try:
        home = home or Path.home()
        for path in settings_files(home):
            where = path.relative_to(home).as_posix()
            if _switched_on(path):
                return (f"Gemini's tool may go on with paid AI credits once the plan runs out: ~/{where} has them on. Turn Use AI "
                        "Credits off (run agy, then /settings, or the Antigravity app's settings), then try again")
    except (OSError, ValueError, RuntimeError):
        return (f"Gemini's tool may be set to go on with paid AI credits: its settings in ~/{where} cannot be read, so the desk "
                "cannot tell. Put that right, then try again")
    return None


# --------------------------------------------------------------------------- what it brings of its own
HOOKS = ("Gemini's tool has a hooks file of its own, which can run commands: {where}. The desk does not start it with one. Move that "
         "file away, then try again")


def above() -> list[Path]:
    """The folder a run's own one is made in, and those above it: the tool looks upward for rules, skills and hooks."""
    at = Path(tempfile.gettempdir()).resolve()
    return [at, *at.parents]


def own_ways() -> tuple[list[str], list[str]]:
    """(the hooks files the tool may load, its own rules and skills in words), from the places its help names: its folders in
    the home, their plugins, and above(). Looked for, never opened."""
    root, home = Path.home() / ".gemini", Path.home()
    at = [root, root / "config", root / "antigravity-cli"]
    for folder in at[1:]:
        try:
            at += sorted(p for p in (folder / "plugins").iterdir() if p.is_dir())
        except OSError:
            continue
    agents = [d / a for d in above() for a in (".agents", ".agent", "_agents", "_agent")]

    def said(p: Path) -> str:
        at = files_.named(home, p)
        return f"~/{at.stored}" if isinstance(at, files_.WorldPath) else p.name
    hooks = [said(f) for d in (*at, *agents) for f in (d / "hooks.json", d / "hooks" / "hooks.json") if os.path.lexists(f)]
    rules = [f for d in (*at, *above()) for f in (d / "GEMINI.md", d / "AGENTS.md")]
    skills = 0
    for d in (*at, *agents):
        rules += sorted((d / "rules").rglob("*.md"))
        skills += sum(1 for _ in (d / "skills").glob("*/SKILL.md"))
    ours = [f"the Gemini tool's own rules, {said(f)}" for f in dict.fromkeys(rules) if f.is_file() and f.stat().st_size]
    return hooks, [*ours, *([f"the names of the Gemini tool's own skills ({skills})"] if skills else [])]


def not_now() -> str | None:
    """Why the tool may not be started now, in a sentence for the director. Asked when a turn or a review is made
    ready and again right before the start: its files change outside the desk."""
    try:
        hooks = own_ways()[0]
    except (OSError, RuntimeError):
        hooks = ["its folder ~/.gemini cannot be read"]
    return credits_refusal() or (HOOKS.format(where=hooks[0]) if hooks else None)


# --------------------------------------------------------------------------- how it is started
def settings(**more) -> dict:
    """The settings of one session: PINNED, and more that a caller needs. PINNED cannot be changed by a caller."""
    if set(more) & set(PINNED):
        raise ValueError(f"pinned for every session: {', '.join(sorted(set(more) & set(PINNED)))}")
    return {**PINNED, **more}


@functools.lru_cache(maxsize=8)
def _build(program: str, size: int, changed: int) -> tuple[str, frozenset | None]:
    with open(program, "rb") as fh:
        sha1 = hashlib.file_digest(fh, "sha1").hexdigest()
    try:
        return sha1, frozenset(agy_rules.known_actions(Path(program)))
    except agy_rules.Unreadable:
        return sha1, None


def build(program) -> tuple[str, frozenset | None] | None:
    """(the program's sha1, the actions its rules can name or None when they could not be read); None for a program that is
    not there and for a tests' stand-in."""
    if not program or str(program).lower().endswith(".py"):
        return None
    try:
        program = shutil.which(program) or program  # its name alone, on the PATH
        at = os.stat(program)
        return _build(str(program), at.st_size, at.st_mtime_ns)
    except (OSError, ValueError):
        return None


def new_build(program) -> str | None:
    """What Health says of a program that is not one of CHECKED."""
    got = build(program)
    if got is None or got[0] in CHECKED:
        return None
    more = sorted((got[1] or set()) - {*ACTIONS, *NO_RULE})
    return ("Gemini's tool has updated itself to a version this desk was not checked with. It is still held to what barsheet gives it: "
            + ("which actions this version knows could not be read, so only the known ones are refused by name, and any other is "
               "refused for want of someone to ask." if got[1] is None else
               f"what is new in it is refused too ({', '.join(more)})." if more else "it knows no action that is not refused."))


def denied(but: tuple = (), program=None, allow: tuple = ()) -> dict:
    """The permissions that deny every action except those named; nothing is allowed ahead of time but the rules in `allow`. program: the one that is
    started, whose own list is read, so that an action a later version brings is denied by name before anyone here knew of it."""
    if set(but) - set(ACTIONS):
        raise ValueError("no such action")
    more = sorted(((build(program) or ("", None))[1] or set()) - {*ACTIONS, *NO_RULE})
    return {"allow": list(allow), "ask": [], "deny": [f"{a}(*)" for a in (*ACTIONS, *more) if a not in but]}


def arguments(session: dict) -> list[str]:
    """The options that every start carries."""
    return ["--disable-slash-commands", "--no-server", "--settings", json.dumps(session)]


def environment(env) -> dict:
    """What the tool is started with: ENV_KEEP only."""
    return {k: v for k, v in env.items() if k.upper() in ENV_KEEP}
