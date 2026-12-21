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
Blind spot, on purpose: an unspaced "10s", "20s" or "30s" is read as an age or decade ("early 20s"), not a time."""
import argparse
import difflib
import re
import sys
from pathlib import Path

SECTIONS = ["Subject", "Action", "Camera", "Style", "Constraints"]
GROUPS = ["Blockout fidelity and timing", "Reference fidelity", "Character and environmental continuity",
          "Audio and dialogue performance", "Final frame"]  # mechanic groups may sit between Reference fidelity and Final frame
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


def _scan(pattern, lines, flags=0):
    rx = pattern if hasattr(pattern, "finditer") else re.compile(pattern, flags)
    return [(i + 1, m) for i, l in enumerate(lines) for m in rx.finditer(l)]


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


def lint(text, images=0, videos=0, audios=0, duration=None, conceit=None):
    """Return {"ok", "failures": [str], "checks": [(name, ok, [str])], "words", "chars"}. conceit: {shot: the tagged
    move} from the hand-off sheet (conceit_from_sheet / job_conceit); each one must be stated in Action."""
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    counts = {"image": images, "video": videos, "audio": audios}
    attached = [(k, n) for k in KINDS for n in range(1, counts[k] + 1)]
    checks = []

    def add(name, fails, skip=None):
        """skip = reason string when the section this check reads is missing (shown as SKIP, not counted as a failure)."""
        checks.append((name, None if skip else not fails, [skip] if skip else fails))

    # ---- sections
    heads = [(i, m.group(1).strip()) for i, l in enumerate(lines) if (m := HEADING_RE.match(l))]
    fails = []
    names = [h for _, h in heads]
    for s in SECTIONS:
        if names.count(s) == 0:
            fails.append(f"missing section '## {s}'")
        elif names.count(s) > 1:
            fails.append(f"section '## {s}' appears {names.count(s)} times")
    fails += [f"unexpected top-level section '## {h}'" for h in names if h not in SECTIONS]
    seen = [h for h in names if h in SECTIONS]
    if not fails and seen != SECTIONS:
        fails.append("sections out of order: found " + " > ".join(seen) + "; expected " + " > ".join(SECTIONS))
    if heads and any(l.strip() for l in lines[:heads[0][0]]):
        fails.append("text before the first '## ' heading (the prompt opens with '## Subject')")
    add("sections present once, in order", fails)

    sec = {}
    for idx, (start, name) in enumerate(heads):
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        sec.setdefault(name, (start, lines[start + 1:end]))

    # ---- Subject: definitions block
    fails = []
    if "Subject" in sec:
        s0, body = sec["Subject"]
        first = next((l.strip() for l in body if l.strip()), "")
        if not first.startswith("Reference asset definitions") or "exact labels" not in first:
            fails.append("Subject must open with 'Reference asset definitions - use these exact labels throughout the "
                         "generation:'")
        entries = [(int(m.group(2)), m.group(1), i) for i, l in enumerate(body) if (m := ENTRY_RE.match(l))]
        found = {}
        for n, k, i in entries:
            found.setdefault((k, n), []).append(i)
        for k, n in attached:
            c = len(found.get((k, n), []))
            if c != 1:
                fails.append(f"{k}_{n}: {c} definition entries in Subject (need exactly 1, as a bullet starting with "
                             f"`{k}_{n}`)")
        for k in KINDS:
            order = [n for n, kk, _ in entries if kk == k]
            if order != sorted(order):
                fails.append(f"{k} definition entries are not in attachment order ({', '.join(f'{k}_{n}' for n in order)})")
        video_idx = found.get(("video", 1))
        if videos and video_idx:
            m = re.search(r"(\d+(?:\.\d+)?)-second 3D blockout video", body[video_idx[0]])
            if not m:
                fails.append("video_1 entry must name the clip 'the <N>-second 3D blockout video'")
            elif duration is not None and not _same(float(m.group(1)), float(duration)):
                fails.append(f"video_1 entry says {m.group(1)}-second but the job duration is {_num(float(duration))} s")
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
        fails.append(f"label {lab} is not attached ({_where(hits)})")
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
        fails.append(f"old-style tags {', '.join(tags[:5])}{' ...' if len(tags) > 5 else ''} "
                     f"x{sum(len(h) for h in old.values())}; use the bare labels image_1, video_1, audio_1")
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
    if not canon and any(re.match(r"^#{2,3}\s+Spoken language lock", l, re.I) for l in lines):
        fails.append("'Spoken language lock' has no 'Exact spoken dialogue — <Name>:' marker followed by the quoted line")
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
                    fails.append(f"line {i + 1}: quoted line “{q}” differs from the Spoken language lock’s “{c}”; "
                                 f"quote it identically or not at all")
                    break
    add("spoken lines quoted identically wherever they appear", fails)

    # ---- Constraints: groups, reference fidelity, negatives, highest priority
    fails_groups, fails_ref, fails_neg, fails_hi = [], [], [], []
    if "Constraints" in sec:
        c0, body = sec["Constraints"]
        hi_idx = next((i for i, l in enumerate(body) if HIGHEST_RE.match(l)), None)
        groups_body = body if hi_idx is None else body[:hi_idx]
        groups, cur = [], None
        for l in groups_body:
            if _is_group_label(l):
                cur = [_label_name(l), []]
                groups.append(cur)
            elif cur is not None:
                cur[1].append(l)
        gnames = [g[0].lower() for g in groups]
        for g in GROUPS:
            c = gnames.count(g.lower())
            if c == 0:
                fails_groups.append(f"Constraints group '{g}' is missing")
            elif c > 1:
                fails_groups.append(f"Constraints group '{g}' appears {c} times")
        order = [g for g in GROUPS if g.lower() in gnames]
        pos = [gnames.index(g.lower()) for g in order]
        if pos != sorted(pos):
            fails_groups.append("Constraints groups out of order; expected " + " > ".join(GROUPS))
        if "negative prompts" in gnames and "final frame" in gnames and \
                gnames.index("negative prompts") < gnames.index("final frame"):
            fails_groups.append("'Negative prompts' must come after the 'Final frame' group")
        if hi_idx is None:
            fails_hi.append("missing the closing paragraph 'Highest-priority instruction: ...'")
        else:
            hi_text = "\n".join(body[hi_idx:])
            miss = [f"{k}_{n}" for k, n in attached if not re.search(rf"\b{k}_{n}(?!\d)", hi_text)]
            if miss:
                fails_hi.append("Highest-priority instruction does not restate " + ", ".join(miss))
        ref = next((g for g in groups if g[0].lower() == "reference fidelity"), None)
        if ref is not None:
            ref_text = "\n".join(ref[1])
            miss = [f"{k}_{n}" for k, n in attached if not re.search(rf"\b{k}_{n}(?!\d)", ref_text)]
            if miss:
                fails_ref.append("'Reference fidelity' does not restate " + ", ".join(miss))
        elif attached:
            fails_ref.append("no 'Reference fidelity' group to restate the attached files")
        blk = next((g for g in groups if g[0].lower() == "blockout fidelity and timing"), None)
        if blk is not None and duration is not None and videos:
            if not re.search(rf"(?<![\d.]){re.escape(_num(float(duration)))}\s*seconds", "\n".join(blk[1])):
                fails_groups.append(f"'Blockout fidelity and timing' must state 'Total video duration: exactly "
                                    f"{_num(float(duration))} seconds.'")
        neg = next((g for g in groups if g[0].lower() == "negative prompts"), None)
        if neg is None:
            fails_neg.append("missing the 'Negative prompts' paragraph")
        else:
            neg_text = " ".join(l.strip() for l in neg[1] if l.strip()).lower()
            miss = [i for i in NEGATIVE_ITEMS if i not in neg_text]
            if not re.search(r"no changes to the .{0,40}timing", neg_text):
                miss.append("no changes to the blockout timing")
            if miss:
                fails_neg.append("'Negative prompts' lacks: " + ", ".join(miss))
    no_c = None if "Constraints" in sec else "'## Constraints' is missing"
    add("Constraints groups in order", fails_groups, no_c)
    add("Reference fidelity restates every attached file", fails_ref, no_c)
    add("Negative prompts paragraph closes the list", fails_neg, no_c)
    add("Highest-priority paragraph restates every attached file", fails_hi, no_c)

    # ---- Action and Camera delegate to the video
    fails = []
    if "Action" in sec:
        lead = []
        for l in sec["Action"][1]:
            if l.startswith("###"):
                break
            lead.append(l)
        lead_text = " ".join(lead)
        if videos and "absolute authority" not in lead_text:
            fails.append("Action must open by naming the video 'the absolute authority for all animation, action timing, "
                         "...'")
        if "visual content, identity, audio, and performance only" not in lead_text:
            fails.append("Action must state that what follows establishes 'visual content, identity, audio, and "
                         "performance only'")
        heads = [l for l in sec["Action"][1] if l.startswith("###")]
        if not heads:
            fails.append("Action needs '### ' subsections, one per event phase in time order")
        for h in heads:
            if "spoken language lock" not in h.lower() and not STAMP_RE.match(h.lstrip("#").strip()):
                fails.append(f"Action phase heading must open with its timestamp (00:00.000): '{h.strip()[:60]}'")
    if "Camera" in sec and videos and not re.search(r"\bvideo_1\b", "\n".join(sec["Camera"][1])):
        fails.append("Camera must delegate to video_1")
    add("Action and Camera delegate to the video", fails,
        None if "Action" in sec and "Camera" in sec else "'## Action' or '## Camera' is missing")

    # ---- banned words
    fails = []
    for pat, label in BANNED:
        hits = _scan(rf"\b{pat}\b", lines, re.I)
        if hits:
            fails.append(f"banned word '{label}' x{len(hits)} ({_where(hits)})")
    hits = _scan(GREY_RE, lines)
    if hits:
        fails.append(f"banned word 'grey/gray' x{len(hits)} ({_where(hits)}); allowed only before hair, beard, suit, "
                     f"cardigan, coat, dress, sky")
    add("no words about the blockout's look", fails)

    # ---- describe, do not narrate
    fails = []
    for pat, label in NARRATION:
        hits = _scan(rf"\b{pat}\b", lines, re.I)
        if hits:
            fails.append(f"narration '{label}' x{len(hits)} ({_where(hits)}); state what is shown and heard")
    add("describes what to show; no story or narrator phrasing", fails)

    # ---- pose dictation (director 2026-11-08): name the move and its target, never the body's shape between moves.
    # "arms tucked, legs together, spinning about his length" rendered as a ball; the kick with its target rendered.
    fails = []
    if "Action" in sec:
        for pat, label in POSE:
            hits = _scan(r"\b" + pat + r"\b", sec["Action"][1], re.I)
            if hits:
                fails.append(f"pose dictation '{label}' x{len(hits)} ({_where(hits)}); name the move (breakdancing, a "
                             f"pirouette, a kick to the head), not the shape the body holds")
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
            fails.append(f"timestamp {m.group(0)} (line {ln}) is past the {_num(d)} s duration")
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
        fails.append(f"time figure '{tag}' x{len(hits)} ({_where(hits)}); write time only as the video's timestamps "
                     f"(00:02.000)")
    if len(shown) > 8:
        fails.append(f"(+{len(shown) - 8} more distinct time figures)")
    if d is not None:
        totals = [float(m.group(1)) for _, m in _scan(NUM_SEC_RE, lines)]
        if not any(_same(t, d) for t in totals):
            fails.append(f"the total duration '{_num(d)} seconds' is never stated")
    add("time only as the video's timestamps, inside the duration", fails)

    # ---- the scene's conceit: each tagged shot's move is stated in Action as visible action (director 2026-11-08)
    fails = []
    if conceit:
        action = " ".join(sec["Action"][1]).lower() if "Action" in sec else ""
        for shot, spec in conceit.items():
            need = conceit_words(spec)
            if not need:
                continue
            missing = [w for w in need if not re.search(r"\b" + re.escape(w[:5]), action)]
            if len(missing) > len(need) // 3:
                fails.append(f"{shot}: the Action phase does not state the conceit move [{spec[:70]}]; "
                             f"missing {', '.join(missing)}")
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


def conceit_from_sheet(sheet_path, shots):
    """{shot: text} from the hand-off sheet's '## Conceit (<key>)' table for the job's shots: the Performance cell
    (what the prompt carries) when a line carries the tag, else the plan tag. {} when the sheet has no such table."""
    text = Path(sheet_path).read_text(encoding="utf-8-sig")
    m = re.search(r"^## Conceit \([^)]*\)\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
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
    (the clip's shots). {} when either is absent or the job sends no video; a runner passes the result as
    lint(..., conceit=...)."""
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
        clip = videos[0]
        jobs = json.loads((job_dir / "jobs.json").read_text(encoding="utf-8"))
        shots = next((c["shots"] for c in jobs.get("clips", []) if c.get("clip") == clip), [])
        return conceit_from_sheet(sheet_path, shots) if shots else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, IndexError) as exc:
        print(f"warning: job_conceit({job_dir}) failed to parse metadata ({type(exc).__name__}: {exc})", file=sys.stderr)
        return {}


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
    args = ap.parse_args()
    text = Path(args.prompt).read_text(encoding="utf-8-sig")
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
    print("LINT PASS" if res["ok"] else f"LINT FAIL: {len(res['failures'])} failure(s)")
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
