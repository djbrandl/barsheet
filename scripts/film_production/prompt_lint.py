"""Lint a Seedance 2.5 prompt against the house grammar (skill seedance-prompt-writing, 2026-11-01).

    python prompt_lint.py <prompt.txt> --images N --videos N --audios N --duration S

Exit 0 when every check passes; exit 1 with one line per failure otherwise. Stdlib only, no network, no GPU, no money.
There is no word cap: the word count is printed for the record only.

What it checks (the grammar is in pipelines/film/06-seedance/prompt.md):
  - the five "## " sections exist once each, in order: Subject, Action, Camera, Style, Constraints
  - Subject opens with the reference-definitions header and holds exactly one `image_k` / `video_k` / `audio_k` entry per
    attached file; Constraints "Reference fidelity" names each one again; no label beyond the attached counts
  - Constraints groups in order, a "Negative prompts" paragraph with the closing items, a "Highest-priority instruction:"
    paragraph that names every attached label
  - no word about the blockout's look (grey, clay, capsule, placeholder, dummy, mannequin, proxy, untextured, low-poly,
    wireframe, box figure); grey/gray is allowed in front of hair, beard, suit, cardigan, coat, dress, sky
  - time is written only as the guide clip's own timestamps, mm:ss.mmm from the job clip's start ("At 00:02.000"), each
    inside the duration; every Action '###' phase heading opens with one (Spoken language lock excepted); no other time
    figure ("3 s", "two seconds") except the total duration, which must equal --duration (director 2026-11-04)
  - no story or narrator phrasing: premise, theme or transition words ("the piece opens", "story", "the truth cuts in")
    (director 2026-11-04: describe what to show, do not tell the model a story)
  - no pose dictation in Action ("arms tucked", "legs together", "knees bending", "one hand touching"): name the move and
    its target, never the body's shape between moves (director 2026-11-08: the tuck rendered as a ball)
  - with --sheet/--shots (or a job.json `handoff`): each tagged shot's conceit move is stated in Action
Every failure names its line; something missing names the line it belongs after, or the heading it belongs under.
Beside the gate, laws() holds the director's prompt laws for a Seedance or an H3 prompt (--target h3). They are notices.
Blind spot, on purpose: an unspaced "10s", "20s" or "30s" is read as an age or decade ("early 20s"), not a time."""
import argparse
import difflib
import re
import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production.core import idents, pace  # noqa: E402
from film_production.core.paid import PAID  # noqa: E402

SECTIONS = ["Subject", "Action", "Camera", "Style", "Constraints"]
GROUPS = ["Blockout fidelity and timing", "Reference fidelity", "Character and environmental continuity",
          "Audio and dialogue performance", "Final frame"]  # mechanic groups may sit between Reference fidelity and Final frame
TIMING = "Timing"  # the first group of a job with no guide clip (prompt.md, With no guide clip)
KINDS = ("image", "video", "audio")
NEGATIVE_ITEMS = ["no subtitles", "no captions", "no text overlays", "no extra shots", "no altered event order"]

LABEL_RE = re.compile(r"\b(image|video|audio)_(\d+)\b")
OLD_TAG_RE = re.compile(r"\[(?:Image|Video|Audio)\d+\]|@(?:image|video|audio)_?\d+", re.I)
# an entry may carry the bracket form as a second binding in parentheses: - `image_1` ([Image1]) — Name: ...
ENTRY_RE = re.compile(r"^\s*\\?[-*]\s+`(image|video|audio)_(\d+)`(?:\s*\([^)\n]*\))?\s*[:—–-]")
QUOTE_RE = re.compile(r"“([^”\n]+)”|\"([^\"\n]+)\"")
MARKER_RE = re.compile(r"^\s*Exact spoken dialogue\b", re.I)
BULLET_RE = re.compile(r"^\s*\\?(?:[-*•]|\d+[.)])\s+")
HEADING_RE = re.compile(r"^##(?!#)\s+(.*?)\s*$")
HIGHEST_RE = re.compile(r"^\s*[*_]*Highest[- ]priority instruction[*_]*\s*:", re.I)

BANNED = [(r"clay", "clay"), (r"capsules?", "capsule"), (r"placeholders?", "placeholder"), (r"dumm(?:y|ies)", "dummy"),
          (r"mannequins?", "mannequin"), (r"prox(?:y|ies)", "proxy"), (r"untextured", "untextured"),
          (r"low[- ]?poly", "low-poly"), (r"wireframes?", "wireframe"), (r"box figures?", "box figure")]
# Flag blockout/stand-in grey phrases only; allow normal colour descriptors (grey stone, grey eyes, grey armor, etc.)
GREY_RE = re.compile(
    r"\b(?:grey|gray)[\s-]+(?:figures?|bod(?:y|ies)|blocks?|box(?:es)?|blockouts?|mannequins?|dumm(?:y|ies)|"
    r"capsules?|prox(?:y|ies)|models?|shapes?|cylinders?|humanoids?|stand-?ins?|clay|sets?|backdrops?)\b",
    re.I,
)

RANGE_RE = re.compile(r"\b\d+(?:\.\d+)?\s*[-–—]\s*\d+(?:\.\d+)?\s*(?:s|secs?|seconds?)\b")
BARE_S_RE = re.compile(r"\b(\d{1,2}(?:\.\d+)?)(\s*)s\b")
CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
CLOCK_OK = {"9:16"}  # the aspect ratio, not a clock
STAMP_RE = re.compile(r"\b(\d{2}):(\d{2})\.(\d{3})\b")  # the guide clip's timestamps: allowed inside the duration
NARRATION = [(r"the piece (?:opens|follows|begins|ends)", "the piece opens/follows"),
             (r"\b(?:the|this|his|her) story\b", "story narration"),
             (r"premise", "premise"), (r"the truth", "the truth"), (r"the atmosphere is", "the atmosphere is"),
             (r"comes an? (?:one-frame|white|hard|cut|flash)", "'comes a ...' transition")]
POSE = [(r"arms? tucked", "arms tucked"),
        (r"legs? (?:together|tucked)", "legs tucked/together"),
        (r"spinning about (?:his|her|their) length", "spinning about the length"),
        (r"chin tucked", "chin tucked"),
        (r"elbows? tucked", "elbows tucked")]
NUM_SEC_RE = re.compile(r"\b(\d+(?:\.\d+)?)[\s-]*(?:seconds?|secs?)\b", re.I)
WORDS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
         "eighteen nineteen twenty").split()
WORD_NUM = {w: i + 1 for i, w in enumerate(WORDS)}
WORD_SEC_RE = re.compile(r"\b(" + "|".join(WORDS) + r")[\s-]+(?:seconds?|secs?)\b", re.I)


def _num(v):
    return f"{v:g}"


def _same(a, b):
    return abs(a - b) < 1e-6


def _where(hits, limit=4):
    nums = sorted({n for n, _ in hits})
    shown = ", ".join(str(n) for n in nums[:limit])
    return f"line{'s' if len(nums) > 1 else ''} {shown}" + (f" (+{len(nums) - limit} more)" if len(nums) > limit else "")


def _scan(pattern, lines, flags=0, first=1):
    """[(line number, match)]; first: the number of lines[0] in the whole prompt."""
    rx = pattern if hasattr(pattern, "finditer") else re.compile(pattern, flags)
    return [(i + first, m) for i, l in enumerate(lines) for m in rx.finditer(l)]


class Said(str):
    """A failure's sentence and the numbers of the prompt's lines that fail (`lines`)."""
    lines: tuple = ()


def _said(text, lines):
    out = Said(text)
    out.lines = tuple(sorted(set(lines)))
    return out


def _hits(text, hits):
    return _said(text, [n for n, _ in hits])


def _at(text, line):
    """A sentence that names its line at the end."""
    return _said(f"{text} (line {line})", [line])


def _norm_quote(s):
    """Quoted text compared word for word: apostrophe style and trailing sentence punctuation are ignored, nothing else."""
    s = s.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", s).strip().rstrip(".,;:!?").strip()


def _words(s):
    return re.findall(r"[a-z0-9']+", s.lower())


def _label_name(line):
    s = re.sub(r"[*_`]+", "", line.strip().lstrip("#")).strip()
    return s.rstrip(":").strip()


def _is_group_label(line):
    s = line.strip()
    if not s or BULLET_RE.match(line):
        return False
    if s.startswith("#"):
        return True
    return len(s.split()) <= 10 and not s.endswith(".")


def narration_fails(lines, first=1):
    out = []
    for pat, label in NARRATION:
        hits = _scan(rf"\b{pat}\b", lines, re.I, first)
        if hits:
            out.append(_hits(f"narration '{label}' x{len(hits)} ({_where(hits)}); state what is shown and heard", hits))
    return out


def pose_fails(lines, first=1):
    out = []
    for pat, label in POSE:
        hits = _scan(rf"\b{pat}\b", lines, re.I, first)
        if hits:
            out.append(_hits(f"pose dictation '{label}' x{len(hits)} ({_where(hits)}); name the move (breakdancing, a "
                             f"pirouette, a kick to the head), not the shape the body holds", hits))
    return out


def lint(text, images=0, videos=0, audios=0, duration=None, conceit=None):
    """Return {"ok", "failures": [str], "checks": [(name, ok, [str])], "words", "chars"}. conceit: {shot: the tagged
    move} from the hand-off sheet (conceit_from_sheet / job_conceit); each one must be stated in Action. A text: why the
    sheet could not be read, which fails."""
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    counts = {"image": images, "video": videos, "audio": audios}
    clock = GROUPS[0] if videos else TIMING  # with no guide clip there is no blockout to be faithful to
    attached = [(k, n) for k in KINDS for n in range(1, counts[k] + 1)]
    asked_groups = [clock, *GROUPS[1:]]
    checks = []

    def add(name, fails, skip=None):
        """skip = reason string when the section this check reads is missing (shown as SKIP, not counted as a failure)."""
        checks.append((name, None if skip else not fails, [skip] if skip else fails))

    # ---- sections
    heads = [(i, m.group(1).strip()) for i, l in enumerate(lines) if (m := HEADING_RE.match(l))]
    fails = []
    names = [h for _, h in heads]
    written = [i + 1 for i, l in enumerate(lines) if l.strip()] or [1]
    last = 1  # the last written line of the sections found so far: where a missing one should follow
    for s in SECTIONS:
        at = [i + 1 for i, h in heads if h == s]
        if not at:
            fails.append(_said(f"missing section '## {s}' (it belongs after line {last})", [last]))
            continue
        if len(at) > 1:
            fails.append(_said(f"section '## {s}' appears {len(at)} times (lines {', '.join(map(str, at))})", at))
        end = next((i for i, _ in heads if i + 1 > at[-1]), len(lines))
        last = max((n for n in written if n <= end), default=1)
    fails += [_at(f"unexpected top-level section '## {h}'", i + 1) for i, h in heads if h not in SECTIONS]
    seen = [h for h in names if h in SECTIONS]
    if not fails and seen != SECTIONS:
        at = [i + 1 for i, h in heads]
        fails.append(_said("sections out of order: found " + " > ".join(f"{h} (line {n})" for h, n in zip(seen, at))
                           + "; expected " + " > ".join(SECTIONS), at))
    if heads and any(l.strip() for l in lines[:heads[0][0]]):
        fails.append(_at("text before the first '## ' heading (the prompt opens with '## Subject')", written[0]))
    add("sections present once, in order", fails)

    sec = {}
    for idx, (start, name) in enumerate(heads):
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        sec.setdefault(name, (start, lines[start + 1:end]))

    # ---- Subject: definitions block
    fails = []
    if "Subject" in sec:
        s0, body = sec["Subject"]
        opens, first = next(((s0 + 2 + i, l.strip()) for i, l in enumerate(body) if l.strip()), (s0 + 1, ""))
        if not first.startswith("Reference asset definitions") or "exact labels" not in first:
            fails.append(_at("Subject must open with 'Reference asset definitions - use these exact labels throughout "
                             "the generation:'", opens))
        entries = [(int(m.group(2)), m.group(1), i) for i, l in enumerate(body) if (m := ENTRY_RE.match(l))]
        found = {}
        for n, k, i in entries:
            found.setdefault((k, n), []).append(i)
        for k, n in attached:
            at = [s0 + 2 + i for i in found.get((k, n), [])] or [s0 + 1]
            c = len(found.get((k, n), []))
            if c != 1:
                fails.append(_said(f"{k}_{n}: {c} definition entries in Subject (need exactly 1, as a bullet starting "
                                   f"with `{k}_{n}`; line{'s' if len(at) > 1 else ''} {', '.join(map(str, at))})", at))
        for k in KINDS:
            order = [n for n, kk, _ in entries if kk == k]
            if order != sorted(order):
                at = next(i for (n, i), m in zip([(n, i) for n, kk, i in entries if kk == k], sorted(order)) if n != m)
                fails.append(_at(f"{k} definition entries are not in attachment order "
                                 f"({', '.join(f'{k}_{n}' for n in order)})", s0 + 2 + at))
        video_idx = found.get(("video", 1))
        if videos and video_idx:
            m = re.search(r"(\d+(?:\.\d+)?)-second 3D blockout video", body[video_idx[0]])
            at = s0 + 2 + video_idx[0]
            if not m:
                fails.append(_at("video_1 entry must name the clip 'the <N>-second 3D blockout video'", at))
            elif duration is not None and not _same(float(m.group(1)), float(duration)):
                fails.append(_at(f"video_1 entry says {m.group(1)}-second but the job duration is "
                                 f"{_num(float(duration))} s", at))
    add("Subject: reference definitions, one entry per attached file", fails,
        None if "Subject" in sec else "'## Subject' is missing")

    # ---- labels beyond the attached counts, old-style tags
    fails = []
    stray = {}
    for ln, m in _scan(LABEL_RE, lines):
        k, n = m.group(1), int(m.group(2))
        if n < 1 or n > counts[k]:
            stray.setdefault(m.group(0), []).append((ln, m))
    for lab, hits in sorted(stray.items()):
        fails.append(_hits(f"label {lab} is not attached ({_where(hits)})", hits))
    old = {}
    entry_ln = set()
    if "Subject" in sec:
        entry_ln = {sec["Subject"][0] + 2 + i for i, l in enumerate(sec["Subject"][1]) if ENTRY_RE.match(l)}
    for ln, m in _scan(OLD_TAG_RE, lines):
        if ln in entry_ln:  # the bracket form is allowed only as a second binding on a definition entry
            continue
        old.setdefault(m.group(0), []).append((ln, m))
    if old:
        tags = sorted(old)
        hits = [x for h in old.values() for x in h]
        fails.append(_hits(f"old-style tags {', '.join(tags[:5])}{' ...' if len(tags) > 5 else ''} x{len(hits)} "
                           f"({_where(hits)}); use the bare labels image_1, video_1, audio_1", hits))
    add("no label beyond the attached files, no old-style tags", fails)

    # ---- spoken lines: the lock's exact line may be quoted again, but identically, never paraphrased
    fails = []
    canon, canon_ln = [], set()  # canon: (line number, normalised text) of each line after "Exact spoken dialogue"
    for i, l in enumerate(lines):
        if MARKER_RE.match(l):
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            while j < len(lines) and lines[j].strip():
                canon += [(j + 1, _norm_quote(m.group(1) or m.group(2))) for m in QUOTE_RE.finditer(lines[j])]
                canon_ln.add(j)
                j += 1
    lock = next((i + 1 for i, l in enumerate(lines) if re.match(r"^#{2,3}\s+Spoken language lock", l, re.I)), None)
    if not canon and lock:
        fails.append(_at("'Spoken language lock' has no 'Exact spoken dialogue — <Name>:' marker followed by the quoted "
                         "line", lock))
    for i, l in enumerate(lines):
        if i in canon_ln:
            continue
        for m in QUOTE_RE.finditer(l):
            q = _norm_quote(m.group(1) or m.group(2))
            if len(q.split()) < 3 or any(q in c for _, c in canon):  # a fragment that is an exact piece of the line is fine
                continue
            qw = _words(q)
            for _, c in canon:
                cw = set(_words(c))
                overlap = sum(w in cw for w in qw) / max(len(qw), 1)
                if overlap >= 0.6 or difflib.SequenceMatcher(None, q, c).ratio() >= 0.6:
                    fails.append(_said(f"line {i + 1}: quoted line “{q}” differs from the Spoken language lock’s “{c}”; "
                                       f"quote it identically or not at all", [i + 1]))
                    break
    add("spoken lines quoted identically wherever they appear", fails)

    # ---- Constraints: groups, reference fidelity, negatives, highest priority
    fails_groups, fails_ref, fails_neg, fails_hi, groups = [], [], [], [], []
    if "Constraints" in sec:
        c0, body = sec["Constraints"]
        hi_idx = next((i for i, l in enumerate(body) if HIGHEST_RE.match(l)), None)
        groups_body = body if hi_idx is None else body[:hi_idx]
        cur = None
        for i, l in enumerate(groups_body):
            if _is_group_label(l):
                cur = [_label_name(l), [], c0 + 2 + i]  # its name, its lines, the number of its label's line
                groups.append(cur)
            elif cur is not None:
                cur[1].append(l)
        gnames = [g[0].lower() for g in groups]
        for g in asked_groups:
            at = [x[2] for x in groups if x[0].lower() == g.lower()]
            if not at:
                fails_groups.append(_at(f"Constraints group '{g}' is missing", c0 + 1))
            elif len(at) > 1:
                fails_groups.append(_said(f"Constraints group '{g}' appears {len(at)} times (lines "
                                          f"{', '.join(map(str, at))})", at))
        order = [g for g in asked_groups if g.lower() in gnames]
        pos = [gnames.index(g.lower()) for g in order]
        if pos != sorted(pos):
            wrong = next(p for p, q in zip(pos, sorted(pos)) if p != q)
            fails_groups.append(_at("Constraints groups out of order; expected " + " > ".join(asked_groups), groups[wrong][2]))
        if "negative prompts" in gnames and "final frame" in gnames and \
                gnames.index("negative prompts") < gnames.index("final frame"):
            fails_groups.append(_at("'Negative prompts' must come after the 'Final frame' group",
                                    groups[gnames.index("negative prompts")][2]))
        if hi_idx is None:
            end = max((c0 + 2 + i for i, l in enumerate(body) if l.strip()), default=c0 + 1)
            fails_hi.append(_said(f"missing the closing paragraph 'Highest-priority instruction: ...' (it belongs after "
                                  f"line {end})", [end]))
        else:
            hi_text = "\n".join(body[hi_idx:])
            miss = [f"{k}_{n}" for k, n in attached if not re.search(rf"\b{k}_{n}(?!\d)", hi_text)]
            if miss:
                fails_hi.append(_at("Highest-priority instruction does not restate " + ", ".join(miss), c0 + 2 + hi_idx))
        ref = next((g for g in groups if g[0].lower() == "reference fidelity"), None)
        if ref is not None:
            ref_text = "\n".join(ref[1])
            miss = [f"{k}_{n}" for k, n in attached if not re.search(rf"\b{k}_{n}(?!\d)", ref_text)]
            if miss:
                fails_ref.append(_at("'Reference fidelity' does not restate " + ", ".join(miss), ref[2]))
        elif attached:
            fails_ref.append(_at("no 'Reference fidelity' group to restate the attached files", c0 + 1))
        blk = next((g for g in groups if g[0].lower() == clock.lower()), None)
        if blk is not None and duration is not None:
            if not re.search(rf"(?<![\d.]){re.escape(_num(float(duration)))}\s*seconds", "\n".join(blk[1])):
                fails_groups.append(_at(f"'{clock}' must state 'Total video duration: exactly "
                                        f"{_num(float(duration))} seconds.'", blk[2]))
        neg = next((g for g in groups if g[0].lower() == "negative prompts"), None)
        if neg is None:
            fails_neg.append(_at("missing the 'Negative prompts' paragraph", c0 + 1))
        else:
            neg_text = " ".join(l.strip() for l in neg[1] if l.strip()).lower()
            miss = [i for i in NEGATIVE_ITEMS if i not in neg_text]
            if not re.search(r"no changes to the .{0,40}timing", neg_text):
                miss.append(f"no changes to the {'blockout' if videos else 'shot'} timing")
            if miss:
                fails_neg.append(_at("'Negative prompts' lacks: " + ", ".join(miss), neg[2]))
    no_c = None if "Constraints" in sec else "'## Constraints' is missing"
    add("Constraints groups in order", fails_groups, no_c)
    add("Reference fidelity restates every attached file", fails_ref, no_c)
    add("Negative prompts paragraph closes the list", fails_neg, no_c)
    add("Highest-priority paragraph restates every attached file", fails_hi, no_c)

    # ---- Action and Camera delegate to the video
    fails = []
    if "Action" in sec:
        a0 = sec["Action"][0] + 2  # the number of the section's first line under its heading
        lead = []
        for l in sec["Action"][1]:
            if l.startswith("###"):
                break
            lead.append(l)
        lead_text = " ".join(lead)
        if videos and "absolute authority" not in lead_text:
            fails.append(_at("Action must open by naming the video 'the absolute authority for all animation, action "
                             "timing, ...'", a0 - 1))
        if videos and "visual content, identity, audio, and performance only" not in lead_text:
            fails.append(_at("Action must state that what follows establishes 'visual content, identity, audio, and "
                             "performance only'", a0 - 1))
        heads = [(a0 + i, l) for i, l in enumerate(sec["Action"][1]) if l.startswith("###")]
        if not heads:
            fails.append(_at("Action needs '### ' subsections, one per event phase in time order", a0 - 1))
        for n, h in heads:
            if "spoken language lock" not in h.lower() and not STAMP_RE.match(h.lstrip("#").strip()):
                fails.append(_at(f"Action phase heading must open with its timestamp (00:00.000): '{h.strip()[:60]}'", n))
    if "Camera" in sec and videos and not re.search(r"\bvideo_1\b", "\n".join(sec["Camera"][1])):
        fails.append(_at("Camera must delegate to video_1", sec["Camera"][0] + 1))
    if not videos:
        fails += [_at(f"this job sends no guide clip, so its prompt cannot name one: '{m.group(0)}'", ln)
                  for ln, m in _scan(r"\b(?:3D )?blockout\b", lines, re.I)]
    add("Action and Camera delegate to the video" if videos else "Action and Camera give the shots themselves", fails,
        None if "Action" in sec and "Camera" in sec else "'## Action' or '## Camera' is missing")

    # ---- banned words
    fails = []
    for pat, label in BANNED:
        hits = _scan(rf"\b{pat}\b", lines, re.I)
        if hits:
            fails.append(_hits(f"banned word '{label}' x{len(hits)} ({_where(hits)})", hits))
    hits = _scan(GREY_RE, lines)
    if hits:
        fails.append(_hits(f"banned word 'grey/gray' x{len(hits)} ({_where(hits)}); allowed only before hair, beard, "
                           f"suit, cardigan, coat, dress, sky", hits))
    add("no words about the blockout's look", fails)

    # ---- describe, do not narrate
    add("describes what to show; no story or narrator phrasing", narration_fails(lines))

    # ---- pose dictation (director 2026-11-08): name the move and its target, never the body's shape between moves.
    # "arms tucked, legs together, spinning about his length" rendered as a ball; the kick with its target rendered.
    fails = pose_fails(sec["Action"][1], sec["Action"][0] + 2) if "Action" in sec else []
    add("names moves, never poses", fails, skip=None if "Action" in sec else "no Action section")

    # ---- timestamps and the total duration
    fails = []
    d = None if duration is None else float(duration)
    stamps = {}
    for ln, m in _scan(RANGE_RE, lines):
        stamps.setdefault(m.group(0), []).append((ln, m))
    for ln, m in _scan(BARE_S_RE, lines):
        v = float(m.group(1))
        if not m.group(2) and v in (10, 20, 30):  # "early 20s", "the 30s": an age or a decade; "20 s" is still flagged
            continue
        if v <= 30 and not (d is not None and _same(v, d)):
            stamps.setdefault(m.group(0), []).append((ln, m))
    for ln, m in _scan(STAMP_RE, lines):
        v = int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / 1000
        if d is not None and v > d + 1e-6:
            fails.append(_said(f"timestamp {m.group(0)} (line {ln}) is past the {_num(d)} s duration", [ln]))
    for ln, m in _scan(CLOCK_RE, lines):
        if m.group(0) not in CLOCK_OK and not STAMP_RE.match(lines[ln - 1], m.start()):
            stamps.setdefault(m.group(0), []).append((ln, m))
    for ln, m in _scan(NUM_SEC_RE, lines):
        if d is None or not _same(float(m.group(1)), d):
            stamps.setdefault(m.group(0), []).append((ln, m))
    for ln, m in _scan(WORD_SEC_RE, lines):
        if d is None or not _same(float(WORD_NUM[m.group(1).lower()]), d):
            stamps.setdefault(m.group(0), []).append((ln, m))
    shown = sorted(stamps.items(), key=lambda kv: min(n for n, _ in kv[1]))
    for tag, hits in shown[:8]:
        fails.append(_hits(f"time figure '{tag}' x{len(hits)} ({_where(hits)}); write time only as "
                           f"timestamps (00:02.000)", hits))
    if len(shown) > 8:
        rest = [x for _, hits in shown[8:] for x in hits]
        fails.append(_hits(f"(+{len(shown) - 8} more distinct time figures, {_where(rest)})", rest))
    if d is not None:
        totals = [float(m.group(1)) for _, m in _scan(NUM_SEC_RE, lines)]
        if not any(_same(t, d) for t in totals):
            at = next((x[2] for x in groups if x[0].lower() == clock.lower()), written[-1])
            fails.append(_at(f"the total duration '{_num(d)} seconds' is never stated; it belongs in '{clock}'", at))
    add("time only as the video's timestamps, inside the duration", fails)

    # ---- the scene's conceit: each tagged shot's move is stated in Action as visible action (director 2026-11-08)
    fails = []
    if isinstance(conceit, str):  # job_conceit: why the sheet could not be read
        add("each tagged shot's conceit move is stated in Action", [_at(conceit, written[-1])])
    elif conceit:
        action = " ".join(sec["Action"][1]).lower() if "Action" in sec else ""
        for shot, spec in conceit.items():
            need = conceit_words(spec)
            if not need:
                continue
            missing = [w for w in need if not re.search(r"\b" + re.escape(w[:5]), action)]
            if len(missing) > len(need) // 3:
                at = sec["Action"][0] + 1 if "Action" in sec else written[-1]
                fails.append(_at(f"{shot}: the Action phase does not state the conceit move [{spec[:70]}]; "
                                 f"missing {', '.join(missing)}", at))
        add("each tagged shot's conceit move is stated in Action", fails,
            skip=None if conceit else "no conceit tags")
    else:
        add("each tagged shot's conceit move is stated in Action", [], skip="no conceit tags for this job")

    failures = [f"{name}: {f}" for name, ok, fs in checks if ok is False for f in fs]
    return {"ok": not failures, "failures": failures, "checks": checks, "words": len(text.split()), "chars": len(text)}


STOP = set("the and with into onto from that this then them they she her his him its for are was were has have had "
           "but not off out over under same more than very across while when where what which who whom whose "
           "their there here both each every other some such only also just like about after before again still "
           "around through between carried carries carry becomes become continue continues continued move moves "
           "moving comes come coming goes going".split())


def conceit_words(spec):
    """The content words of a conceit tag or Performance cell: lowercase, 4+ letters, no stop words, in order."""
    out = []
    for w in re.findall(r"[a-z][a-z'-]{3,}", spec.lower()):
        w = w.strip("'-")
        if len(w) >= 4 and w not in STOP and w not in out:
            out.append(w)
    return out


CONCEIT_TABLE = re.compile(r"^## Conceit \([^)]*\)\s*$(.*?)(?=^## |\Z)", re.M | re.S)


def conceit_from_sheet(sheet_path, shots):
    """{shot: text} from the hand-off sheet's '## Conceit (<key>)' table for the job's shots: the Performance cell
    (what the prompt carries) when a line carries the tag, else the plan tag. {} when the sheet has no such table."""
    text = idents.read(sheet_path)
    m = CONCEIT_TABLE.search(text)
    if not m:
        return {}
    want = {s.strip() for s in shots}
    out = {}
    for line in m.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or cells[0] in ("Shot", "---") or cells[0] not in want:
            continue
        shot, tag, perf = cells
        out[shot] = tag if perf in ("", "-") else perf
    return out


def job_conceit(job_dir):
    """The conceit texts for a job folder: job.json `handoff` (the sheet, relative to the project folder) and jobs.json
    (the clip's shots; in the job's folder, or beside a clip that is kept elsewhere, as a variant's is). {} when the job
    names no sheet or sends no video. When it does both and the sheet or the clip's shots cannot be read, a sentence that
    says so: lint(..., conceit=...) then fails, since what the sheet asks for was not checked."""
    import json
    job_dir = Path(job_dir)
    try:
        job = json.loads((job_dir / "job.json").read_text(encoding="utf-8"))
        sheet = job.get("handoff")
        if not sheet:
            return {}
        sheet_path = Path(sheet) if Path(sheet).is_absolute() else job_dir.parents[1] / sheet
        videos = (job.get("inputs") or {}).get("reference_videos") or []
        if not videos:  # a job with no guide video (a draft, the direct track): no clip, so no clip's shots
            return {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError, TypeError, IndexError) as exc:
        print(f"warning: job_conceit({job_dir}): {type(exc).__name__}: {exc}", file=sys.stderr)
        return "the job's job.json cannot be read, so nothing the hand-off sheet asks for was checked"
    not_checked = f"the hand-off sheet {Path(str(sheet)).name} was not checked: "
    try:
        if not CONCEIT_TABLE.search(sheet_path.read_text(encoding="utf-8-sig")):
            return {}
    except (OSError, ValueError) as exc:
        print(f"warning: job_conceit({job_dir}): {type(exc).__name__}: {exc}", file=sys.stderr)
        return not_checked + "it is not there, or it cannot be read"
    clip, shots = job_dir / str(videos[0]), None
    for f in dict.fromkeys((job_dir / "jobs.json", clip.parent / "jobs.json")):
        try:
            clips = json.loads(f.read_text(encoding="utf-8"))["clips"]
            mine = [c for c in clips if (f.parent / str(c.get("clip"))).resolve() == clip.resolve()]
            named = [c for c in clips if Path(str(c.get("clip"))).name == clip.name]
            if mine or len(named) == 1:  # by its name alone only when no other clip has it
                shots = (mine or named)[0]["shots"]
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, AttributeError, TypeError) as exc:
            print(f"warning: job_conceit({job_dir}): {type(exc).__name__}: {exc}", file=sys.stderr)
        if shots:
            break
    if not isinstance(shots, list) or not shots:
        return not_checked + f"no jobs.json that can be read, in the job's folder or beside the clip, says which shots {clip.name} holds"
    return conceit_from_sheet(sheet_path, map(str, shots))


# --------------------------------------------------------------------------- the director's prompt laws
# One home for them: the video prompt laws (2026-12-01, extended 12-08) and what pipelines/film/rules.md says of every
# prompt. They are notices: nothing here changes what lint() refuses. A law no text check can judge says so ("read").
BUZZWORDS = [r"cinematic(?:ally)?", r"breathtaking(?:ly)?", r"stunning(?:ly)?", r"masterpieces?", r"8k",
             r"hyper-?\s?realis(?:tic|m)", r"dramatic lighting", r"epic", r"dynamic camera", r"energetic(?:ally)?"]
FEELINGS = [r"feels?", r"feelings?", r"sad(?:ly|ness)?", r"ang(?:ry|rily|er)", r"happ(?:y|ily|iness)", r"afraid",
            r"fear(?:s|ful|less|lessly)?", r"determin(?:ed(?! (?:\w+ )?by\b)|ation)", r"proud(?:ly)?", r"confiden(?:t|tly|ce)",
            r"furious(?:ly)?", r"emotion(?:s|al|ally)?", r"mood(?:s|y)?", r"menac(?:e|ing|ingly)", r"rage", r"fury",
            r"joy(?:ful|fully)?", r"nervous(?:ly|ness)?", r"anxious(?:ly)?", r"hopeful(?:ly)?", r"lonel(?:y|iness)",
            r"melanchol(?:y|ic)"]
AUDIBLE = re.compile(r"(?:\W+\w+){0,3}\W+(?:voice|tone|delivery|drawl)\b", re.I)  # how a line is said is heard, not felt
# ... and so is what a voice or a breath sounds like: "her breathing becomes nervous", "a gasp of fear"
HEARD = re.compile(r"\b(?:voice|tone|delivery|breath(?:s|ing)?|gasps?|laugh(?:s|ter)?|screams?|cry|cries|sobs?|sighs?)"
                   r"(?: \w+){0,8} $", re.I)
SHOWN = re.compile(r" (?:in|on|across) (?:his|her|its|their|the) (?:face|smile|eyes|expression|features)\b|"  # on a face
                   r" (?:[\w-]+ ){0,2}(?:masks?|statues?|dolls?|puppets?|posters?|paintings?|makeup|tattoos?|signs?)\b|"
                   r" (?:linework|lines?|strokes?|brush\s?strokes?|brushwork|lettering)\b", re.I)  # or a thing drawn so
TOUCH = re.compile(r" (?:the|an?|his|her|its|their|for|along|around|like (?:an?|the)|physically|real)\b", re.I)
NEGATIVES = re.compile(r"\b(?:no(?!-(?!one\b)\w)(?!\.? ?\d)|not|never|without|avoid|nothing|nobody|none|cannot|(?:do|does|is|are|was|ca|wo)n't)\b",
                       re.I)
GUARDS = re.compile(r"\bno (?:dialogue|music|cuts)\b", re.I)  # the long-take runner's own words (its procedure.md)
# one entry per camera job; the words that would also name something else are held to their camera form
MOVE = re.compile(r"\b(?:push(?:es|ing)?[- ]in|pull(?:s|ing)?[- ](?:out|back)|zoom(?:s|ing)?(?:[- ](?:in|out))?|"
                  r"pan(?:s|ning)? (?:left|right|across|over|to|with|along|slowly|quickly|around)|whip[- ]pans?|"
                  r"tilt(?:s|ing)? (?:up|down|to|toward)|truck(?:s|ing)? (?:left|right|in|out|with|along|past)|"
                  r"doll(?:y|ies|ying)(?: (?:in|out|back|left|right|forward))?|tracking shot|"
                  r"track(?:s|ing)? (?:left|right|with|the|along|after|him|her|them|it|behind|past|alongside|beside)|"
                  r"arc shot|arc(?:s|ing)? (?:around|left|right|past|over)|orbit(?:s|ing)?|circl(?:es|ing)|"
                  r"cran(?:es|ing|e) (?:up|down|over)|pedestal(?:s|ing)? (?:up|down)|"
                  r"roll(?:s|ing)? (?:clockwise|counter-?clockwise)|shak(?:es|ing) (?:slightly|strongly)|"
                  r"static shot|locked[- ]off)\b", re.I)
STILL_CAMERA = re.compile(r"static shot|locked", re.I)
# in a sentence that does not name the camera only its own words count: a person also circles, tracks and pulls back
SHOT_WORDS = re.compile(r"\b(?:zoom(?:s|ing)?[- ](?:in|out)|whip[- ]pans?|(?<!frying )pan(?:s|ning)? (?:left|right|across|around)|"
                        r"doll(?:y|ies|ying) (?:in|out|back|left|right|forward|shot)|tracking shot|arc shot|static shot|"
                        r"locked[- ]off)\b", re.I)
PLAIN_MOVE = re.compile(r"(?:push|pull|orbit|arc|crane|truck|track|tilt|roll|zoom|pedestal)\b", re.I)
AS_A_THING = re.compile(r"(?:^\W*|\b(?:an?|one|slow(?:ly)?|fast|quick(?:ly)?|smooth|gentle|steady|subtle|gradual|long|short|"
                        r"single)\s+)$", re.I)
NEXT_MOVE = re.compile(r"(?:[,;:]|\bthen|\band|\binto)\s+$", re.I)
# what is forbidden, to the end of its list: "Do not ...", "No independent pushes, zooms, extra turns", "Prohibited: ..."
REFUSED_MOVE = re.compile(r"(?:(?:^\W*|[;:]\s*)(?:(?:do not|don't|never|avoid)\b|(?:prohibit(?:ed|ions?)|forbidden)\b[^:.;\n]*:?)|"
                          r"(?:^\W*|[;:,]\s*(?:and\s+)?)no\b(?![- ]one\b))"
                          r"(?:(?!\b(?:but|instead|then)\b|(?:,|\b(?:as|while|and))\s+(?:it|the camera)\b|[;:]).)*", re.I | re.S)
# ... but a "no" that names no move ends where a move is asked for: "No cuts, push in, pan left"
MOVE_NAMED = re.compile(r"\b(?:camera|mov(?:e|ing)|push|pull|pan|tilt|truck|track|doll|cran|arc|orbit|zoom|roll|pedestal)", re.I)
ASKED_NEXT = re.compile(r",\s+(?:and\s+)?(?:with\s+the camera\b|(?:(?:an?|one|slow(?:ly)?|fast|quick(?:ly)?|smooth|gentle|steady|"
                        r"subtle)\s+)*(?:push|pull|pan|tilt|truck|track|dolly|crane|arc|orbit|zoom|roll)(?:n?ing)?\b)", re.I)
REFUSED_LIST = re.compile(r"^\W*(?:prohibit(?:ed|ions?)|forbidden|do not|never|avoid|no)\b[^:\n]*:\W*$", re.I)  # its bullets follow
ASKED_AFTER = re.compile(r"(?:^|\n)\W*(?=the camera \w+s\b|(?:shot|phase) \d)", re.I)  # where such a list has ended
# a part of the Camera section that says which shot it is of: a heading, "Shot 2", a time, a labelled bullet
PART = re.compile(r"^\W*(?:shot|phase) \d|^#|\b\d{2}:\d{2}\.\d{3}\b|^(?:[-*•]|\\-) [^.:\n]{1,40}:", re.I)
# someone else moves from here on: "... as she turns"
OTHER_SUBJECT = re.compile(r"\b(?:as|while|when|until)\s+(?!\w+ing\b|it\b|the camera\b)", re.I)
HOLD = re.compile(r"\b(?:(?:holds?|holding)(?= (?:still|there|on|steady|position|"
                  r"(?:his|her|its|their|the|this) (?:pose|position|stance|gaze|look))\b|\s*[.,;]|\s*$)|"
                  r"stays?(?! (?:those|attached|connected|open|closed|in focus|visible)\b)|"
                  r"hangs(?! (?:on|from|over|above|behind|beside) )|"
                  r"remains?(?= (?:still|motionless|frozen|silent|seated|standing|facing|in|on|at|there|where)\b)|"
                  r"waits|pauses|freezes|lingers|stands? (?:still|straight|motionless)|"
                  r"(?:is|are|still) pressed|motionless)\b", re.I)
A_HOLD = re.compile(r"\b(?:waltz|dance|dancing|ballroom|tango|closed|open|promenade)\s+$|"  # the noun: how two dancers stand
                    r"\b(?:an?|in|into)\s+(?:(?!they\b|we\b|both\b|and\b)[\w-]+\s+){0,2}$", re.I)
BOUNDED = re.compile(r"\bfor (?:(?:a|one) (?:third|quarter|half)|half)(?: of)?(?: an?)? second\b|\bfor 0?\.[1-5]\d* ?s(?:ec(?:onds?)?)?\b|"
                     r"\b1/[2-9](?: of)?(?: a)? second\b", re.I)
LIPS = re.compile(r"\blips?\b|\bmouth\b", re.I)
KEEPS = re.compile(r"\b(?:preserv\w+|unchanged|identical|consistent|constant|the same)\b", re.I)
_BREAK = r"\n\s*\n|\n\s*(?:[-*•#]|\[)"  # a blank line, a bullet, a heading or a [tag] ends a sentence too
SENTENCE = re.compile(rf"\S(?:(?!{_BREAK}).)*?(?:[.!?](?=\s|$)|(?={_BREAK})|\Z)", re.S)
H3_BODY = ("integrated_multimodal_description", "detailed_description")
H3_FIELDS = ("subject_definitions", "summary", "retention_analysis", *H3_BODY, "overall_soundscape", "non_diegetic_music")
H3_FIELD_RE = re.compile(rf"^[ \t]*({'|'.join(H3_FIELDS)})[ \t]*:", re.M)
H3_SHOT_RE = re.compile(r"\[Shot (\d+)\](?!\))")
CHAIN_RE = re.compile(r"^[ \t]*\[(header|footer|segment[ \t]+\d+)\][ \t]*$", re.I | re.M)
CUT_RE = re.compile(r"\s*At (\d{2}):(\d{2}\.\d{3})")
MARK_RE = re.compile(r"\b(\d{2}):(\d{2}\.\d{3})\b")
SPOKEN_RE = re.compile(r"<d>(.*?)</d>", re.S | re.I)
SPEAKER_RE = re.compile(r"\(S\d+(?:\s*,\s*S\d+)*\)")
MUSIC_RE = re.compile(r"\b(?:music|musical score|soundtrack|background song)\b", re.I)
SAID_PLAIN = re.compile(r"\b(?:says|shouts|yells|screams|whispers|asks|replies|answers)\b[^.<\n“\"]{0,60}[:,]\s*([“\"])")
SOFT_LENGTH = 5500  # characters: a denser H3 prompt drops details from its start (director's research, 2026-12-01)
SLACK_S = 1.0
SEEDANCE_OWNS = "the Seedance grammar decides this: "


def _blank_spoken(text):
    """The text with every spoken or quoted word blanked, each character's place kept: what is said is not description."""
    blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    return QUOTE_RE.sub(blank, SPOKEN_RE.sub(blank, text.replace("’", "'")))


_T = r"(\d{1,2}:\d{2}(?:\.\d+)?|\d{1,3}(?:\.\d+)?)[ \t]*(s(?:ec(?:onds?|s)?)?\b)?"
TAIL = r"(?:look|style|visual style|lighting|sound|audio|music|rules|locks?|consistency|continuity|constraints)"
# a time range that opens a shot of a timed prompt (HappyWan, MAGI-2): "0-4s:", "Shot 1 | 0-4 seconds | title", "00:00-00:04 Shot 1,", "Shot 3 (8-17.5s):", "Setup (0-3 s):"
TIMED = re.compile(rf"(?:^[ \t>*_#-]*(?!{TAIL}\b)(?:\d{{1,2}}[ \t]+(?=\())?(?:[a-z][\w' -]{{0,30}}?[ \t]*)?[(\[:,|]*[ \t]*|(?<=[.!?\"”)])[ \t]+)"
                   rf"\**{_T}[ \t]*(?:[-–—]|to\b)[ \t]*{_T}[)\]*]*[ \t]*(?:[:|]|[-–—][ \t]|(?=(?:shot|beat)\b))", re.I | re.M)
TAIL_LINE = re.compile(rf"^[ \t>*_#-]*{TAIL}\b[ \t*_]*(?::|[-–—]|$)", re.I | re.M)


def _secs(t):
    m, _, s = t.rpartition(":")
    return int(m or 0) * 60 + float(s)


def timed_shots(text):
    """The shots of a prompt written in time ranges: [(where the range begins, where its words begin, where they end, from second,
    to second)], in the order they stand."""
    marks = [m for m in TIMED.finditer(text) if ":" in m.group(1) + m.group(3) or m.group(2) or m.group(4)]
    tails = [m.start() for m in TAIL_LINE.finditer(text)]
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out.append((m.start(1), m.end(), min([t for t in tails if t >= m.end()] + [end]), _secs(m.group(1)), _secs(m.group(3))))
    return out


class _Prompt:
    """A prompt cut into what the laws ask about: its fields, its shots, its sentences, each by its place in the text."""

    def __init__(self, text, target, duration):
        self.text, self.words = text, _blank_spoken(text)
        self.target, self.duration = target, duration
        self.end = len(text.rstrip())
        self.chain = [m for m in CHAIN_RE.finditer(text)] if target == "h3" else []
        marks = list(H3_FIELD_RE.finditer(text)) if target == "h3" else []
        self.fields = {m.group(1): (m.end(), marks[i + 1].start() if i + 1 < len(marks) else self.end, m.start())
                       for i, m in enumerate(marks)}
        self.body = next((self.fields[k][:2] for k in H3_BODY if k in self.fields), (0, self.end))
        self.shots = self._shots()

    def line(self, at):
        return self.text.count("\n", 0, at) + 1

    def start(self, line):
        """The place a line's first word is at."""
        at = sum(len(x) + 1 for x in self.text.split("\n")[:line - 1])
        return at + len(self.text[at:]) - len(self.text[at:].lstrip(" \t"))

    def last(self, a, b):
        """The place the last written line between two places starts at."""
        return self.start(self.line(a + max(len(self.text[a:b].rstrip()) - 1, 0)))

    def words_at(self, at):
        """The prompt's own words around a place, on its line: a line of an H3 prompt can hold a whole shot."""
        a, b = self.text.rfind("\n", 0, at) + 1, self.text.find("\n", at)
        b = len(self.text) if b < 0 else b
        lo, hi = max(a, at - 40), min(b, at + 70)
        lo = lo if lo == a else self.text.find(" ", lo, at + 1) + 1 or at
        hi = hi if hi == b else max(self.text.rfind(" ", at, hi), at + 1)
        return ("... " if lo > a else "") + self.text[lo:hi].strip() + (" ..." if hi < b else "")

    def blocks(self):
        ends = [m.start() for m in self.chain[1:]] + [self.end]
        return {re.sub(r"\s+", " ", m.group(1).lower()): (m.end(), max(b, m.end())) for m, b in zip(self.chain, ends)}

    def _shots(self):
        """[(name, start, end, first second or None, last second or None)]"""
        if self.chain:
            return [(k, a, b, None, None) for k, (a, b) in self.blocks().items() if k.startswith("segment")]
        if self.target == "seedance":
            m = re.search(r"^##[ \t]+Action[ \t]*$(.*?)(?=^##[ \t]|\Z)", self.text, re.M | re.S)
            a, b = (0, 0) if m is None else m.span(1)
            heads = list(re.finditer(r"^###(?!#)[^\n]*$", self.text[a:b], re.M))
            ends = [a + x.start() for x in heads[1:]] + [b]
            return [(f"phase {i}", a + x.end(), end, None, None) for i, (x, end) in enumerate(zip(heads, ends), 1)]
        if self.target in PAID and PAID[self.target].timed:
            timed = timed_shots(self.text)
            if timed:
                return [(f"shot {i}", a, b, t0, t1) for i, (_, a, b, t0, t1) in enumerate(timed, 1)]
            tail = TAIL_LINE.search(self.text)
            return [("the shot", 0, tail.start() if tail else self.end, 0.0, self.duration)]
        a, b = self.body
        opens = lambda m: (self.text[a:m.start()].rstrip(" \t") or "\n")[-1] in '.!?>”"\n' or CUT_RE.match(self.text, m.end())
        marks = [m for m in H3_SHOT_RE.finditer(self.text, a, b) if opens(m)]  # "as in [Shot 1]" only names a shot
        if not marks:
            return [("shot 1", a, b, 0.0, self.duration)]
        starts = []
        for i, m in enumerate(marks):
            c = CUT_RE.match(self.text, m.end())
            starts.append(0.0 if i == 0 else int(c.group(1)) * 60 + float(c.group(2)) if c else None)
        return [(f"shot {m.group(1)}", m.end(), marks[i + 1].start() if i + 1 < len(marks) else b, starts[i],
                 starts[i + 1] if i + 1 < len(marks) else self.duration) for i, m in enumerate(marks)]

    def sentences(self, a, b):
        return [(m.start(), m.group(0)) for m in SENTENCE.finditer(self.words, a, b)]


def _law_words(p, patterns, spans, keep=None):
    rx = re.compile(rf"\b(?:{'|'.join(patterns)})\b", re.I)
    out = []
    for a, b in spans:
        for m in rx.finditer(p.words, a, b):
            if keep is None or keep(m):
                out.append((m.start(), f"“{p.text[m.start():m.end()]}”"))
    return out


DENIED = re.compile(r"\b(?:no|not|never|without)\b[^,.;]{0,20}$", re.I)


def _felt(p, m):
    """Whether a word of FEELINGS names a feeling here, and not a touch, a thing that is drawn so, or a sound."""
    said, before = m.group(0).lower(), p.words[p.words.rfind("\n", 0, m.start()) + 1:m.start()]
    if AUDIBLE.match(p.words, m.end()) or HEARD.search(before) or SHOWN.match(p.words, m.end()):
        return False
    return not (said in ("feel", "feels", "feeling") and TOUCH.match(p.words, m.end()))


def _refused_moves(s):
    """The spans of a sentence that forbid moves."""
    for m in REFUSED_MOVE.finditer(s):
        a, b = m.span()
        first = re.match(r"\W*(?:and\s+)?no\b[^,]*", m.group(0), re.I)
        if first and not MOVE_NAMED.search(first.group(0)):
            asked = ASKED_NEXT.search(s, a + 1, b)
            b = asked.start() if asked else b
        yield a, b


def _camera_moves(s, whole):
    """The camera moves a sentence asks for. whole: every sentence here is about the camera (the Camera section)."""
    no, c = list(_refused_moves(s)), re.search(r"\bcamera\b", s, re.I)
    out, end = [], len(s)
    for m in MOVE.finditer(s):
        if any(x <= m.start() < y for x, y in no) or DENIED.search(s[:m.start()]):
            continue
        if not c and not whole:
            before = s[:m.start()]
            if not SHOT_WORDS.match(s, m.start()) and not (
                    PLAIN_MOVE.match(m.group(0)) and (AS_A_THING.search(before) or (out and NEXT_MOVE.search(before)))):
                continue
        if not out:  # the camera's own part of the sentence ends where someone else's starts
            cut = OTHER_SUBJECT.search(s, c.end() if c else m.end())
            end = cut.start() if cut else end
        if m.start() < end:
            out.append(m)
    return out


def _one_move(a, b):
    """Whether two wordings name one move: "push-in" and "pushes in", "tracking shot" and "trucking right"."""
    a, b = (re.sub(r"^(\w+?)(?:es|ing|s)?(?=\W|$)", r"\1", x.replace("-", " ")) for x in (a, b))
    along = [x for x in (a, b) if re.match(r"tr[au]ck", x)]
    return a == b or (len(along) == 2 and "track shot" in along)


def _law_camera(p):
    """One camera job in a shot; for H3 a move also says how far and how fast. A Seedance prompt has its Camera section
    too: each part of it that says which shot it is of is a shot's, and the rest is read as one."""
    out = []
    spans = [(name, a, b, False) for name, a, b, _, _ in p.shots]
    if p.target == "seedance":
        m = re.search(r"^##[ \t]+Camera[ \t]*$(.*?)(?=^##[ \t]|\Z)", p.text, re.M | re.S)
        spans += [("the Camera section", *m.span(1), True)] if m else []
    for name, a, b, whole in spans:
        first, refused = None, False
        for at, s in p.sentences(a, b):
            if whole and PART.search(s):
                first = None
            refused = bool(REFUSED_LIST.match(s)) or (refused and bool(re.match(r"[-*•]", s)))
            if refused:
                asked = ASKED_AFTER.search(s)
                if not asked:
                    continue
                refused, at, s = False, at + asked.end(), s[asked.end():]
            jobs = _camera_moves(s, whole)
            for m in jobs:
                said = m.group(0).lower()
                if first is None:
                    first = said
                elif not (STILL_CAMERA.search(first) and STILL_CAMERA.search(said)) and not _one_move(first, said):
                    out.append((at + m.start(), f"{name} already has “{first}”, and “{said}” is a second camera job"
                                + (": say which shot each is of" if whole and len(p.shots) > 1 else "")))
            moves = [m for m in jobs if not STILL_CAMERA.search(m.group(0))]
            lacks = [w for w in ("amplitude", "speed") if w not in s.lower()]
            if p.target == "h3" and moves and lacks:
                out.append((at + moves[0].start(), f"“{moves[0].group(0).lower()}” has no {' and no '.join(lacks)}"))
    return out


def _law_anchors(p):
    if p.target == "seedance":
        if re.search(r"^\W*Character and environmental continuity\W*$", p.text, re.M | re.I):
            return []
        return [(p.last(0, p.end), "no 'Character and environmental continuity' group after this line")]
    a, b = p.blocks().get("footer", (0, 0)) if p.chain else p.body
    if p.chain:  # the header and the footer go to every segment
        spans = [p.blocks()[k] for k in ("header", "footer") if k in p.blocks()]
        if any(KEEPS.search(p.words, *x) or "one continuous take" in p.words[slice(*x)].lower() for x in spans):
            return []
        a, b = spans[-1] if spans else (0, p.end)
    elif any(KEEPS.search(s) for _, s in p.sentences(a, b)[-2:]):
        return []
    return [(p.last(a, b), "no closing line after this one that keeps wardrobe, props, layout and light "
                                "(“Preserve across every cut: ...”)")]


def _law_audio(p, music):
    out = []
    if p.target == "seedance":
        for at, s in p.sentences(0, p.end) if not music else []:
            m = MUSIC_RE.search(s)
            if m and not NEGATIVES.search(s):
                out.append((at + m.start(), f"“{m.group(0)}”: the song is laid in the cut, not asked for here"))
        return out
    if p.chain:
        a, b = p.blocks().get("footer", (0, p.end))
        if not music and not re.search(r"\bno music\b|\bN/A\b", p.text[a:b], re.I):
            out.append((p.last(a, b), "the footer does not say there is no music"))
        return out
    for k, most in (("overall_soundscape", 4), ("non_diegetic_music", 3)):
        if k not in p.fields:
            out.append((p.last(0, p.end), f"no {k} field after this line"))
            continue
        a, b, _ = p.fields[k]
        said = p.text[a:b].strip()
        at = a + len(p.text[a:b]) - len(p.text[a:b].lstrip()) if said else p.fields[k][2]
        n = len(p.sentences(a, b))
        if said == "N/A":
            continue
        empty = not said or re.fullmatch(r"(?:n/?a|none|no music|silence|silent)\.?", said, re.I)
        if empty:
            out.append((at, f"{k} says {f'“{said}”' if said else 'nothing'}: write N/A, exactly"))
        elif n > most:
            out.append((at, f"{k} has {n} sentences, {most} at most"))
        if k == "non_diegetic_music" and not empty and not music:
            out.append((at, "a score is written: N/A unless you asked for one"))
    return out


def _law_dead_time(p, pauses=()):
    """pauses: how long each shot of the job may hold still on purpose, in its order; where the prompt's shots are not those one
    by one, the longest holds for any."""
    out = []
    may = lambda k: pauses[k] if len(pauses) == len(p.shots) else max(pauses, default=0)  # noqa: E731
    shots = p.shots[:-1] if p.target == "seedance" else p.shots  # its last phase is the hold the grammar asks for
    for k, (name, a, b, start, end) in enumerate(shots):
        action = [(at, s) for at, s in p.sentences(a, b) if not re.search(r"\bcamera\b", s, re.I) and not KEEPS.search(s)]
        if p.chain and k:
            action = action[1:]  # a later segment opens on the state the one before it left (the runner's procedure.md)
        still = may(k)
        for at, s in action:
            if still and (n := pace.seconds(s)) is not None and n <= still + pace.SLACK_S + 1e-6:
                continue  # the pause the shot asks for
            for m in HOLD.finditer(s) if not BOUNDED.search(s) else ():
                if m.group(0).lower() == "hold" and A_HOLD.search(s[:m.start()]):
                    continue
                if re.search(r"\b(?:lips?|mouth)\b[^.,;]*$", s[:m.start()], re.I):
                    continue  # the lips of someone who does not speak
                out.append((at + m.start(), f"“{m.group(0).lower()}”: " + (
                    f"say how long, {still:g} s at most: that is the shot's pause" if still else
                    "write the next motion, or give the stillness its length, half a second at most; a longer one goes in the shot's Pause")))
        marks = [(int(m.group(1)) * 60 + float(m.group(2)), m.start()) for m in MARK_RE.finditer(p.words, a, b)]
        if p.target == "h3" and marks and start is not None and end is not None:
            last, at = max(marks)
            if last > start and end - last > SLACK_S + still + 1e-6:
                out.append((at, f"the last thing timed in {name} is at {last:g} s and it runs to {end:g} s: "
                                f"{end - last:.1f} s with nothing timed"))
    return out


def _law_lean(p):
    out = []
    if p.chain:
        whole = p.blocks()
        shared = sum(len(p.text[slice(*whole[k])].strip()) for k in ("header", "footer") if k in whole)
        for name, (a, b) in whole.items():
            n = shared + len(p.text[a:b].strip())
            if name.startswith("segment") and n > SOFT_LENGTH:
                out.append((a - 1, f"{name} is sent as {n:,} characters with the header and footer, over "
                                   f"{SOFT_LENGTH:,}"))
        return out
    if p.end > SOFT_LENGTH:
        out.append((SOFT_LENGTH, f"the prompt passes {SOFT_LENGTH:,} characters on this line ({p.end:,} in all): "
                                 f"details at its start get dropped"))
    for k, (_, _, at) in p.fields.items():
        if at and not re.search(r"\n[ \t]*\n[ \t]*$", p.text[:at]) and p.text[:at].strip():
            out.append((at, f"no blank line before {k}"))
    return out


def _law_timing(p):
    out, was = [], 0.0
    for m in MARK_RE.finditer(p.words):
        v = int(m.group(1)) * 60 + float(m.group(2))
        if p.duration is not None and v > p.duration + 1e-6:
            out.append((m.start(), f"{m.group(0)} is past the {'segment' if p.chain else 'job'}'s {p.duration:g} s"))
    if not p.chain:
        for i, (name, a, _, start, _) in enumerate(p.shots):
            if i and start is None:
                out.append((a, f"{name} does not open with its time (“At 00:03.500, ...”)"))
            elif i and start <= was:
                out.append((a, f"{name} starts at {start:g} s, not after the cut before it"))
            was = start if start is not None else was
    return out


def _law_speakers(p):
    out, speaking = [], set()
    for m in SPOKEN_RE.finditer(p.text):
        lead = p.text[max(0, m.start() - 300):m.start()]
        near = SPEAKER_RE.findall(re.split(r"</d>|\n\s*\n", lead)[-1])
        if not near:
            out.append((m.start(), "a spoken line with no speaker id before it, like (S1)"))
        else:
            speaking.update(re.findall(r"S\d+", near[-1]))
        if not re.match(r"\s*(?:<\w+>\s*)?\[[A-Z][A-Za-z -]+\]", m.group(1)):
            out.append((m.start(), "a spoken line with no language tag, like [English]"))
        if re.search(r"off-screen voice-?\s?over", lead[-120:], re.I) and not LIPS.search(p.text[m.end():m.end() + 200]):
            out.append((m.end(), "a voice-over, and nothing says the lips on screen stay closed"))
    for m in SAID_PLAIN.finditer(p.text):
        out.append((m.start(1), "a spoken line in plain quotes: write it as (S1) says: <d>[English] ...</d>"))
    seen = {}
    for m in SPEAKER_RE.finditer(p.text):
        for sid in re.findall(r"S\d+", m.group(0)):
            seen.setdefault(sid, m.start())
    for _, s in p.sentences(0, p.end):  # a voice on the supplied soundtrack is spoken by lips, with no <d> line
        if LIPS.search(s) or re.search(r"\bvoice\b|\bsings?\b", s, re.I):
            speaking.update(re.findall(r"S\d+", " ".join(SPEAKER_RE.findall(s))))
    out += [(at, f"{sid} has a speaker id and never speaks") for sid, at in seen.items() if sid not in speaking]
    return out


def laws(text, target=None, duration=None, music=False, pauses=()):
    """The director's prompt laws against one prompt: [{"id", "law", "state": ok | broken | other, "why", "hits":
    [{"line", "words", "says"}], "read", "listed"}]. state other: something else decides, and why says what. words: the
    prompt's own, around the place. read: the part of the law no text check can judge. listed: the law is only looked up
    in a list of words, so ok means none of them was found and not that the law is kept.

    target: h3, a paid model of core/paid.py (one whose prompt is timed has its own rules in guide_lint.py) or None (only the laws that hold for any prompt); duration: the job's seconds (a chain's: one
    segment's); music: the job sends a music reference, so a score was asked for; pauses: how long each shot of the job holds
    still on purpose, in seconds. Notices only: lint() is the gate."""
    text = text.replace("\r\n", "\n")
    p = _Prompt(text, target, None if duration is None else float(duration))
    lines = text.split("\n")
    whole = [(0, p.end)]
    described = whole
    if target == "seedance":  # how a line is spoken belongs to the lock and the audio group
        lock = re.search(r"^\W*(?:Constraints|Spoken language lock)\W*$", text, re.M | re.I)
        described = [(0, lock.start())] if lock else whole
    rows = []

    def row(key, law, hits=(), other=None, read=None, listed=False):
        hits = [{"line": p.line(at), "words": p.words_at(at), "says": s} for at, s in sorted(dict.fromkeys(hits))]
        rows.append({"id": key, "law": law, "state": "other" if other else "broken" if hits else "ok", "why": other,
                     "hits": [] if other else hits, "read": read, "listed": listed})

    def shared(fails):
        return [(p.start(n), str(f)) for f in fails for n in f.lines]

    row("buzzwords", "No buzzwords", _law_words(p, BUZZWORDS, whole), listed=True)
    row("seen", "Only what a camera sees: no feelings, no moods",
        _law_words(p, FEELINGS, described, lambda m: _felt(p, m)), listed=True)
    row("camera", "One camera job per shot" + (": the move, how far, how fast, toward what" if target == "h3" else ""),
        _law_camera(p), listed=True)
    if target in ("h3", "seedance"):
        row("anchors", "Wardrobe, props, layout and light locked in Shot 1 and kept to the end", _law_anchors(p),
            read="what Shot 1 locks")
        row("audio", "Audio on purpose: exact sounds, no music unless you asked for a score", _law_audio(p, music),
            read="whether each sound is exact, and whether the picture shows what makes it", listed=target == "seedance")
    row("dead-time", "No dead time: nothing holds, stays or waits" + (", but for the pause a shot asks for" if any(pauses) else ""),
        _law_dead_time(p, tuple(pauses)), listed=True)
    if target != "seedance":  # lint() asks these two of a Seedance prompt, and a paid take is refused for them
        row("describe", "Describes what to show, tells no story", shared(narration_fails(lines)), listed=True)
        row("moves", "Names moves, never poses", shared(pose_fails(lines)), listed=True)
    if target == "h3":
        row("timing", "Written against the job's exact length, cuts in order", _law_timing(p))
        row("speakers", "Speaker id and language on every spoken line, on nobody else", _law_speakers(p))
        row("lean", f"Lean: {SOFT_LENGTH:,} characters at most, a blank line between fields", _law_lean(p))
        row("positive", "Says what is there, never what is not", [
            (m.start(), f"“{m.group(0).lower()}”: write the positive state")
            for m in NEGATIVES.finditer(p.words) if not (p.chain and GUARDS.match(p.words, m.start()))], listed=True)
    elif target == "seedance":
        row("lean", "Lean", other=SEEDANCE_OWNS + "no cap on the length")
        row("positive", "Says what is there, never what is not",
            other=SEEDANCE_OWNS + "it asks for its Negative prompts paragraph")
    row("one-block", "A reported fault changes only the block that caused it",
        other="yours to read, against the version before")
    return rows


def law_lines(rows):
    """One sentence per broken law and line, for a terminal or a notice."""
    return [f"{r['law']}: line {h['line']}, {h['says']}" for r in rows if r["state"] == "broken" for h in r["hits"]]


def summary_lines(res, indent="  "):
    head = ("PASS" if res["ok"] else f"FAIL ({len(res['failures'])})") + \
        f" - {res['words']} words, {res['chars']} chars, no word cap"
    return [f"{indent}prompt lint: {head}"] + [f"{indent}  [FAIL] {f}" for f in res["failures"]]


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("prompt", help="the prompt text file (jobs/<jid>/prompt.txt)")
    ap.add_argument("--images", type=int, default=0)
    ap.add_argument("--videos", type=int, default=0)
    ap.add_argument("--audios", type=int, default=0)
    ap.add_argument("--duration", type=float, required=True, help="job duration in seconds")
    ap.add_argument("--sheet", help="the blockout hand-off sheet; its '## Conceit' table gives each tagged shot's move")
    ap.add_argument("--shots", help="comma-separated shot ids of the job clip (with --sheet)")
    ap.add_argument("--target", choices=["seedance", "h3"], default="seedance",
                    help="h3: the prompt laws only (the Seedance grammar is not asked of an H3 prompt)")
    ap.add_argument("--music", action="store_true", help="the job sends a music reference: a score was asked for")
    args = ap.parse_args()
    text = idents.read(args.prompt)
    broken = law_lines(laws(text, args.target, args.duration, args.music or args.audios > 0 and args.target == "h3"))
    laws_said = [f"  prompt laws: {len(broken) or 'none'} broken (notices, they refuse nothing)",
                 *(f"    - {x}" for x in broken)]
    if args.target == "h3":
        print(args.prompt, *laws_said, sep="\n")
        sys.exit(0)
    con = conceit_from_sheet(args.sheet, args.shots.split(",")) if args.sheet and args.shots else None
    if args.sheet and not args.shots:
        con = job_conceit(Path(args.prompt).parent)
    res = lint(text, args.images, args.videos, args.audios, args.duration, conceit=con)
    print(f"{args.prompt}\n  attached: {args.images} images, {args.videos} videos, {args.audios} audios; "
          f"duration {args.duration:g} s")
    for name, ok, fs in res["checks"]:
        print(f"  [{'SKIP' if ok is None else 'OK' if ok else 'FAIL'}] {name}")
        for f in fs if ok is not True else []:
            print(f"         - {f}")
    print(f"  words {res['words']}, chars {res['chars']} (no word cap; for the record)")
    print(*laws_said, sep="\n")
    print("LINT PASS" if res["ok"] else f"LINT FAIL: {len(res['failures'])} failure(s)")
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
