"""How Google's Antigravity CLI (`agy`) is started, in one place: the plan's login, the settings of one session, the variables
that reach it, whether paid AI credits are on, and whether it says it used some.

A review (review_run.py) and a Gemini turn of a conversation (desk/gemini_turn.py) both start the tool; what neither may
loosen is here. Nothing here starts it. Only its settings files are read, never a login or a key file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# every action the tool's own rule parser knows; a deny rule holds in every permission mode
ACTIONS = ("read_file", "write_file", "command", "unsandboxed", "read_url", "execute_url", "download_url", "mcp")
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
         r"(?:continuing|continued|running|now) (?:on|with))")
_GAP = rf"(?:(?!\b{_USED}\b)(?:[^.,!?;:\n]|\.(?=\d))){{0,60}}?"  # within one clause; a decimal point does not end it
_NOT = r"(?:\bno\b|\bnot\b|n't\b|\bnever\b|\bwithout\b|(?<![\d.])0(?:\.0+)?(?![\d.]))"
_OFFER = re.compile(r"\b(?:can|could|may|might|would|please|if|unless|until|whether|to be)\b", re.I)
_ZERO = re.compile(r"\s*[:=]?\s*0+(?:\.0*)?(?![\d.])")
_FILE = re.compile(r"\S*[/\\]\S*|\S+\.[a-z0-9]{2,5}\b", re.I)  # a path or a file's name says nothing


def _said(credits: str) -> re.Pattern:
    return re.compile(rf"\b{_USED}\b{_GAP}\b{credits}\b|"
                      rf"\b{credits}\b{_GAP}\b(?:used|spent|consumed|charged|billed|deducted|paying|enabled|"
                      rf"(?:is|are|now|been|turned|switched) on)\b", re.I)


SAID = _said(rf"(?:{KIND} )*(?:credits?|overages?)")  # in a field of its own output
# In its notices (stderr) every line that names credits says so, but for these whole lines: none used, none on, or none left.
# Most are the program's own words (1.5.28).
_AI = rf"(?:{KIND} )*credits?"
HARMLESS = re.compile("|".join((
    rf"(?:no|0) {_AI}(?: (?:were|was|are|is))?(?: (?:used|spent|charged|needed))?(?: for this (?:turn|run|request))?",
    rf"(?:use )?{_AI}(?: used| spent| charged)?(?: ?[:=])? ?(?:0|none|off|disabled|false|not used)",
    rf"{_AI} (?:are|is) (?:off|disabled|not enabled|not used)", rf"{_AI} not enabled(?: \(enable in /settings\))?",
    rf"{_AI} aren't available for this account", "no credit information is available for this account",
    rf"(?:your organization is )?out of (?:prepaid )?{_AI}", rf"your {_AI} balance is too low to continue",
    rf"(?:quota reached\. )?enable {_AI} to keep using the model",
    rf"(?:you have )?\d+ {_AI} (?:available|remaining|left)", rf"(?:available|remaining) {_AI}: ?\d+")), re.I)
_STAMP = re.compile(r"(?:[^\]\n]{0,80}\] |(?:notice|info|warn(?:ing)?|error): )+", re.I)  # what a log puts before the words
_NAMED = re.compile(r"[^\s=:,;()\[\]]{1,200}\.(?:mp4|mov|webm|mkv|m4v|wav|mp3|flac|ogg|m4a|png|jpe?g|webp|gif|md|txt|json)\b", re.I)  # a file's name


def _words(x) -> str:
    """usedG1Credits, G1_CREDITS -> used G1 Credits, G1 CREDITS"""
    return " ".join(re.sub(r"[_\W]+", " ", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(x))).split())


def harmless(line: str) -> bool:
    stamp = _STAMP.match(line)
    said = line[stamp.end():] if stamp and not (CREDIT.search(stamp.group(0)) or USE.search(stamp.group(0))) else line
    return bool(HARMLESS.fullmatch(re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[_\s]+", " ", said).strip().rstrip(".!")))


def says_credits_used(text: str, notices: bool = False) -> bool:
    """Whether a sentence of the tool says that paid credits were used or are on. An offer of them, a refusal for want of them
    and what is left of them say no such thing. notices: its stderr, where any line that names them does, but for HARMLESS;
    what is left, said twice, must be the same number."""
    if notices:
        lines = [x for x in (_NAMED.sub("", line) for line in (text or "").splitlines()) if CREDIT.search(x)]
        counts = {int(n) for x in lines if LEFT.search(x) for n in re.findall(r"(?<![\w.])\d+(?![\w.])", _STAMP.sub("", x, count=1))}
        return len(counts) > 1 or not all(map(harmless, lines))
    for line in re.split(r"(?<=[.!?;])\s+|\n", text or ""):
        line = re.sub(r"[_\s]+", " ", _FILE.sub(" ", line))
        for m in SAID.finditer(line):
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


# --------------------------------------------------------------------------- how it is started
def settings(**more) -> dict:
    """The settings of one session: PINNED, and more that a caller needs. PINNED cannot be changed by a caller."""
    if set(more) & set(PINNED):
        raise ValueError(f"pinned for every session: {', '.join(sorted(set(more) & set(PINNED)))}")
    return {**PINNED, **more}


def denied(but: tuple = ()) -> dict:
    """The permissions that deny every action except those named; nothing is allowed ahead of time."""
    if set(but) - set(ACTIONS):
        raise ValueError("no such action")
    return {"allow": [], "ask": [], "deny": [f"{a}(*)" for a in ACTIONS if a not in but]}


def arguments(session: dict) -> list[str]:
    """The options that every start carries."""
    return ["--disable-slash-commands", "--no-server", "--settings", json.dumps(session)]


def environment(env) -> dict:
    """What the tool is started with: ENV_KEEP only."""
    return {k: v for k, v in env.items() if k.upper() in ENV_KEEP}
