"""Beat-to-shot check for a cinematic-director plan: no beat dropped, duplicated or reordered.

    python scripts/film_production/beats_check.py <plan.md>
    python scripts/film_production/beats_check.py --beats-only <plan.md>    # stage 1: no shots table yet
    python scripts/film_production/beats_check.py <plan.md> --against <beats_vNNN.md>   # plan's beats == that file's

Contract (sections, table columns, value grammar): pipelines/film/01-premise/references/plan-format.md
Reads: header (Location, Track, clip length), ## Structure, ## Beats, ## Shots, ## Floor plan, ## Runtime.
Prints one line per problem and exits 1; on a pass prints the summary and the cut list (id start end dur, seconds).
Exit codes: 0 pass, 1 plan problems, 2 file missing or unreadable. Stdlib only; importable (load_plan, check, cut_list).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

COLUMNS = ["id", "beats", "size", "lens", "height", "move", "dur", "intent", "cut"]
SIZES = {"ews", "wide", "full", "mws", "medium", "mcu", "cu", "ecu"}
HEIGHTS = {"eye", "low", "high", "between"}
CLOSE = {"cu", "ecu"}
QUICK_MAX_SECONDS, QUICK_MAX_SHOTS = 15, 4
TRACKS = ("quick", "full", "direct")  # direct: no stills, pre-vis or blockout; the prompt and references carry the take
BUDGET = (1.6, 1.9)  # seconds per beat for a cinematic cut

BEAT_LINE = re.compile(r"^\s{0,3}(\d+)[.)]\s+(\S.*)$")
COUNT_LINE = re.compile(r"^\s*\**count\**\s*:\s*\**(\d+)\**\s*beats?\b", re.I)
STRUCT_LINE = re.compile(r"^\s*(D\d+)\s*[.)]\s+\S")
STRUCT_BEATS = re.compile(r"\bbeats?\s+(\d[\d,\s\-–]*)\s*$", re.I)
TURN_LINE = re.compile(r"^\s*TURN\s*=\s*(\S.*?)\s*$", re.I)
# The header patterns fp.py reads from here too (fp.plan_track, fp.quick_problems). [ \t], never \s: a blank
# "Location:" or "Track:" line must not reach into the next line and read it as the value.
TRACK_LINE = re.compile(r"^[ \t]*Track[ \t]*:[ \t]*(\S+)", re.I | re.M)
LOCATION_LINE = re.compile(r"^[ \t]*Locations?[ \t]*:[ \t]*(\S.*?)[ \t]*$", re.I | re.M)
CLIP_LEN = re.compile(r"\bclip\s+(\d+(?:\.\d+)?)\s*s\b", re.I)
RANGE = re.compile(r"^(\d+)\s*[-–]\s*(\d+)$")
HEIGHT_CELL = re.compile(r"^(eye|low|high|between)(?:\s+\(?(\d+(?:\.\d+)?)\s*m\)?)?$", re.I)
LENS_CELL = re.compile(r"^(\d{1,3})\s*(?:mm)?$", re.I)
SHOT_ID = re.compile(r"^sh(\d{3,})$")
RT_TOTAL = re.compile(r"\btotal\s*:\s*(\d+(?:\.\d+)?)\s*s\b", re.I)
RT_BEATS = re.compile(r"\bbeats\s*:\s*(\d+)\b", re.I)
RT_PER = re.compile(r"\bper beat\s*:\s*(\d+(?:\.\d+)?)\s*s\b", re.I)
# The scene's conceit (director 2026-11-08): an optional header line `Conceit (<key>): <sentence> | Test: <sentence>`.
# When present, action beats carry `[<key>: <the move on both sides of the cut>]`, every development block of
# ## Structure holds at least one tagged beat (or opts out with `<key>: none (<why>)` on its D line), and every shot
# whose beats carry a tag carries one in its intent cell. The tag travels on to the blockout's Performance lines, the
# hand-off sheet, the prompt lint and the review site's beats checklist.
CONCEIT_LINE = re.compile(r"^[ \t]*Conceit[ \t]*\(([A-Za-z][\w-]*)\)[ \t]*:[ \t]*(\S.*?)[ \t]*$", re.I | re.M)
CONCEIT_TEST = re.compile(r"\|\s*Test\s*:\s*(\S.*)$", re.I)
STRUCT_FIELD = re.compile(r"\s[—–-]\s")
CONCEIT_BLOCKS = {"development"}


def conceit_tag_re(key: str) -> re.Pattern:
    return re.compile(r"\[\s*" + re.escape(key) + r"\s*:\s*([^\]]*)\]", re.I)


def conceit(head_text: str) -> dict | None:
    """{"key", "sentence", "test"} from the header's Conceit line, or None. `test` is "" when the line has no '| Test:'."""
    m = CONCEIT_LINE.search(head_text)
    if not m:
        return None
    rest = m.group(2)
    t = CONCEIT_TEST.search(rest)
    return {"key": m.group(1).lower(), "sentence": (rest[:t.start()] if t else rest).strip(" |"),
            "test": t.group(1).strip() if t else ""}


def conceit_tags(key: str, text: str) -> list[str]:
    return [t.strip() for t in conceit_tag_re(key).findall(text)]


class Plan:
    """What the parser found. Cells stay raw strings; check() judges them."""

    def __init__(self) -> None:
        self.sections: dict[str, list[str]] = {}
        self.head: list[str] = []
        self.beats: list[tuple[int, str]] = []
        self.shots: list[dict] = []
        self.parse_problems: list[str] = []


def _split_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    head: list[str] = []
    sections: dict[str, list[str]] = {}
    cur = head
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            cur = sections.setdefault(m.group(1).strip().lower(), [])
        else:
            cur.append(line)
    return head, sections


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_beat_spec(spec: str) -> list[int] | None:
    """'1-3', '4,5', '1-3, 5' -> [1,2,3] ... ; None when any token is not a number or a range."""
    nums: list[int] = []
    for tok in spec.split(","):
        tok = tok.strip()
        if tok.isdigit():
            nums.append(int(tok))
            continue
        m = RANGE.match(tok)
        if not m or int(m.group(1)) > int(m.group(2)):
            return None
        nums.extend(range(int(m.group(1)), int(m.group(2)) + 1))
    return nums or None


def load_plan(text: str, beats_only: bool = False) -> Plan:
    plan = Plan()
    plan.head, plan.sections = _split_sections(text)
    for line in plan.sections.get("beats", []):
        m = BEAT_LINE.match(line)
        if m:
            plan.beats.append((int(m.group(1)), m.group(2).strip()))
    if beats_only:
        return plan
    rows = [ln for ln in plan.sections.get("shots", []) if ln.strip().startswith("|")]
    if not rows:
        plan.parse_problems.append("no table under ## Shots")
        return plan
    header = [c.lower() for c in _cells(rows[0])]
    if header != COLUMNS:
        plan.parse_problems.append("## Shots header must be exactly: | " + " | ".join(COLUMNS) + " |")
        return plan
    body = rows[1:]
    if body and all(re.fullmatch(r":?-{3,}:?", c) for c in _cells(body[0])):
        body = body[1:]
    for line in body:
        cells = _cells(line)
        if len(cells) != len(COLUMNS):
            plan.parse_problems.append(f"shots row has {len(cells)} cells, expected {len(COLUMNS)}: {line.strip()[:60]}")
            continue
        plan.shots.append(dict(zip(COLUMNS, cells)))
    return plan


def _spans(nums: list[int]) -> str:
    out, i = [], 0
    nums = sorted(set(nums))
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ", ".join(out)


def _check_cover(groups: list[tuple[str, list[int]]], n: int, where: str, problems: list[str]) -> None:
    """Every beat 1..n exactly once, groups in ascending beat order."""
    seen: dict[int, list[str]] = {}
    for label, nums in groups:
        for b in nums:
            seen.setdefault(b, []).append(label)
        if nums != sorted(nums):
            problems.append(f"{label} beats are not ascending inside the {where}")
        unknown = sorted({b for b in nums if not 1 <= b <= n})
        if unknown:
            problems.append(f"{label} lists beat {_spans(unknown)} but the beats list has {n} beats")
    missing = [b for b in range(1, n + 1) if b not in seen]
    if missing:
        problems.append(f"beat {_spans(missing)} missing from the {where}")
    for b in sorted(seen):
        if len(seen[b]) > 1:
            same = len(set(seen[b])) == 1
            problems.append(f"beat {b} appears {'twice in ' + seen[b][0] if same else 'in more than one place (' + ', '.join(seen[b]) + ')'} in the {where}")
    prev_label, prev_max = None, 0
    for label, nums in groups:
        if nums and prev_label and min(nums) <= prev_max and not any(len(seen.get(b, [])) > 1 for b in nums):
            problems.append(f"{label} (beats {_spans(nums)}) comes after {prev_label} (beat {prev_max}): the {where} must run in ascending beat order")
        if nums:
            prev_label, prev_max = label, max(prev_max, max(nums))


def _shot_problems(plan: Plan, n: int, problems: list[str]) -> list[tuple[str, int]]:
    """Per-row checks; returns [(id, dur)] for rows with a usable id and duration."""
    groups: list[tuple[str, list[int]]] = []
    durs: list[tuple[str, float]] = []
    prev_num = None
    for row in plan.shots:
        sid = row["id"]
        m = SHOT_ID.match(sid)
        if not m or int(m.group(1)) % 10:
            problems.append(f"shot id '{sid}' must be sh followed by a multiple of ten (sh010, sh020, ...)")
        else:
            num = int(m.group(1))
            if prev_num is not None and num <= prev_num:
                problems.append(f"{sid} follows sh{prev_num:03d}: shot ids must ascend in tens")
            prev_num = num
        nums = parse_beat_spec(row["beats"])
        if nums is None:
            problems.append(f"{sid} beats cell '{row['beats']}' is not a range or list of beat numbers (1-3 or 4,5)")
        else:
            groups.append((sid, nums))
        size = row["size"].lower()
        if size not in SIZES:
            problems.append(f"{sid} size '{row['size']}' is not one of {', '.join(sorted(SIZES))}")
        lm = LENS_CELL.match(row["lens"])
        if not lm or not 8 <= int(lm.group(1)) <= 400:
            problems.append(f"{sid} lens '{row['lens']}' must be a focal length in mm (35 or 35mm)")
        hm = HEIGHT_CELL.match(row["height"])
        if not hm:
            problems.append(f"{sid} height '{row['height']}' must be eye, low, high or between, optionally with metres (low 0.6m)")
        move = row["move"]
        is_hold = move.strip().upper() == "HOLD"
        if not is_hold and not move.strip():  # a move the director set by hand needs no reason in parentheses
            problems.append(f"{sid} move is empty: HOLD or a named move")
        if not (d := seconds(row["dur"])):
            problems.append(f"{sid} dur '{row['dur']}' must be a number of seconds (4 or 2.5, not 4s)")
        else:
            durs.append((sid, d))
        intent = row["intent"].strip()
        hclass = hm.group(1).lower() if hm else "eye"
        non_neutral = [why for why, hit in (
            (f"size {size}", size in CLOSE),
            (f"height {hclass}", hclass != "eye"),
            ("a move", not is_hold),
        ) if hit]
        if not intent:
            problems.append(f"{sid} intent is empty: write the reason, or 'neutral' when every choice is neutral")
        elif intent.lower().rstrip(".") == "neutral" and non_neutral:
            problems.append(f"{sid} intent is 'neutral' but the shot has {' and '.join(non_neutral)}: state the reason")
        if not row["cut"].strip():
            problems.append(f"{sid} cut is empty: write the cut trigger and type, or how the shot ends")
    _check_cover(groups, n, "shot table", problems)
    return durs


def _runtime_problems(plan: Plan, total: int, n: int, problems: list[str]) -> None:
    text = " ".join(plan.sections.get("runtime", []))
    if not text.strip():
        problems.append("## Runtime is missing: 'Total: N s | Beats: N | Per beat: N s | Budget: 1.6-1.9 s per beat'")
        return
    t, b, p = RT_TOTAL.search(text), RT_BEATS.search(text), RT_PER.search(text)
    if not (t and b and p):
        problems.append("## Runtime must carry Total: N s, Beats: N and Per beat: N s")
        return
    if float(t.group(1)) != total:
        problems.append(f"## Runtime says Total {t.group(1)} s but the shot durations add up to {total} s")
    if int(b.group(1)) != n:
        problems.append(f"## Runtime says Beats {b.group(1)} but the beats list has {n}")
    if n and total and abs(float(p.group(1)) - total / n) > 0.06:
        problems.append(f"## Runtime says Per beat {p.group(1)} s but {total}/{n} = {total / n:.2f} s")


def location_names(head_text: str) -> list[str]:
    """The places the header's Location line names (plan-format.md): comma-separated, so no comma inside a name; the
    same name twice counts once. Lowercased, in order; [] when there is no Location line."""
    lm = LOCATION_LINE.search(head_text)
    return list(dict.fromkeys(x.strip().lower() for x in lm.group(1).split(",") if x.strip())) if lm else []


def check(plan: Plan, beats_only: bool = False) -> tuple[list[str], list[str], dict]:
    """-> (problems, warnings, facts). facts: beats, added, shots, total, per_beat, track."""
    problems, warnings = list(plan.parse_problems), []
    facts: dict = {"beats": len(plan.beats), "added": sum("[added]" in t.lower() for _, t in plan.beats)}
    n = len(plan.beats)
    head_text = "\n".join(plan.head)

    # beats list
    if not n:
        problems.append("no numbered beats under ## Beats")
    elif [k for k, _ in plan.beats] != list(range(1, n + 1)):
        problems.append("## Beats numbering must run 1..N in order without gaps (found " + ",".join(str(k) for k, _ in plan.beats) + ")")
    count = next((int(m.group(1)) for ln in plan.sections.get("beats", []) if (m := COUNT_LINE.match(ln))), None)
    if count is None:
        problems.append("no count line under ## Beats ('Count: N beats')")
    elif count != n:
        problems.append(f"count line says {count} beats but the list has {n}")

    # dramatic structure
    struct = plan.sections.get("structure", [])
    labels: list[tuple[str, list[int]]] = []
    for ln in struct:
        sm = STRUCT_LINE.match(ln)
        if not sm:
            continue
        bm = STRUCT_BEATS.search(ln.rstrip())
        nums = parse_beat_spec(bm.group(1)) if bm else None
        if nums is None:
            problems.append(f"{sm.group(1)} in ## Structure does not end with 'beats <range or list>'")
        else:
            labels.append((sm.group(1), nums))
    if not labels:
        problems.append("## Structure has no dramatic beat lines (D1. ... beats 1-2)")
    elif n:
        _check_cover(labels, n, "structure", problems)
    turn = next((m.group(1) for ln in struct if (m := TURN_LINE.match(ln))), None)
    if turn is None:
        problems.append("## Structure has no TURN line ('TURN = D5', or 'TURN = none' for a breath scene)")
    elif turn.lower() != "none" and turn not in {lab for lab, _ in labels}:
        problems.append(f"TURN = {turn} names no dramatic beat in ## Structure")

    # location: the places the scene plays in, comma-separated, no commas inside a name
    names = location_names(head_text)
    if not names:
        problems.append("header has no 'Location: <name>[, <name>...]' line")

    # conceit: the scene's one idea, tagged on the beats and carried by every development block
    con = conceit(head_text)
    tagged: set[int] = set()
    if con:
        key = con["key"]
        facts["conceit"] = key
        if not con["test"]:
            problems.append(f"Conceit ({key}) line has no '| Test: <one sentence>' part")
        tag_re = conceit_tag_re(key)
        for k, t in plan.beats:
            tags = tag_re.findall(t)
            if any(not x.strip() for x in tags):
                problems.append(f"beat {k} has an empty [{key}: ] tag")
            if tags:
                tagged.add(k)
        facts["tagged"] = len(tagged)
        for ln in struct:
            sm = STRUCT_LINE.match(ln)
            if not sm:
                continue
            fields = [f.strip() for f in STRUCT_FIELD.split(ln.rstrip())]
            function = fields[1].lower() if len(fields) > 1 else ""
            if function not in CONCEIT_BLOCKS:
                continue
            if re.search(r"\b" + re.escape(key) + r"\s*:\s*none\b", ln, re.I):
                continue
            bm = STRUCT_BEATS.search(ln.rstrip())
            nums = parse_beat_spec(bm.group(1)) if bm else None
            if nums and not any(b in tagged for b in nums):
                problems.append(f"{sm.group(1)} is a development block (beats {_spans(nums)}) with no [{key}: ...] tag on any "
                                f"of its beats; tag the move on both sides of the cut, or write '{key}: none (<why>)' on the D line")
    elif any(re.search(r"\[(?!added)[A-Za-z][\w-]*\s*:\s*[^\]]*\]", t, re.I) for _, t in plan.beats):
        problems.append("beats carry [<key>: ...] tags but the header has no 'Conceit (<key>): ... | Test: ...' line")

    clip = CLIP_LEN.search(head_text)
    if beats_only:
        if clip and n:
            facts["per_beat"] = float(clip.group(1)) / n
        _budget_warning(facts, warnings)
        return problems, warnings, facts

    # track
    tm = TRACK_LINE.search(head_text)
    track = tm.group(1).lower() if tm else None
    facts["track"] = track
    if track not in TRACKS:
        problems.append("header has no 'Track: quick', 'Track: full' or 'Track: direct' line")

    # floor plan: the staging the pre-vis and the blockout build from; a direct plan has no guide clip to build
    if track != "direct" and not any(ln.strip() for ln in plan.sections.get("floor plan", [])):
        problems.append("## Floor plan is missing or empty")

    # shots
    durs = _shot_problems(plan, n, problems) if plan.shots else []
    if not plan.shots and not plan.parse_problems:
        problems.append("## Shots table has no rows")
    total = _whole(sum(d for _, d in durs))
    facts.update(shots=len(plan.shots), total=total)
    if con and tagged:
        tag_re = conceit_tag_re(con["key"])
        for row in plan.shots:
            nums = parse_beat_spec(row["beats"]) or []
            if any(b in tagged for b in nums) and not tag_re.search(row["intent"]):
                problems.append(f"{row['id']} carries a tagged beat ({_spans([b for b in nums if b in tagged])}) but its intent "
                                f"cell has no [{con['key']}: ...] tag")
    if n and total:
        facts["per_beat"] = total / n
    if clip and total and float(clip.group(1)) != total:
        problems.append(f"header says clip {clip.group(1)} s but the shot durations add up to {total} s")
    if track == "quick" and len(names) > 1:
        problems.append(f"Track: quick allows one location but Location names {len(names)}: {', '.join(names)}")
    if track == "quick" and (total > QUICK_MAX_SECONDS or len(plan.shots) > QUICK_MAX_SHOTS):
        problems.append(f"Track: quick allows at most {QUICK_MAX_SECONDS} s and {QUICK_MAX_SHOTS} shots (this plan: {total} s, {len(plan.shots)} shots)")
    if durs and len(durs) == len(plan.shots):
        _runtime_problems(plan, total, n, problems)
    _budget_warning(facts, warnings)
    return problems, warnings, facts


def _budget_warning(facts: dict, warnings: list[str]) -> None:
    pb = facts.get("per_beat")
    if pb is not None and not BUDGET[0] <= round(pb, 2) <= BUDGET[1]:
        warnings.append(f"{pb:.2f} s per beat is outside the {BUDGET[0]}-{BUDGET[1]} s budget for a cinematic cut "
                        "(a warning only: music videos run to the song)")


def _whole(x: float) -> int | float:
    """Seconds to the thousandth: shot lengths in frames (1.708, 0.542) add up to the number that is written, never to
    9.957999999999998."""
    x = round(x, 3)
    return int(x) if x == int(x) else x


def seconds(cell) -> int | float | None:
    """A dur cell as seconds: whole stays whole (4), a part is kept (2.5); None when it is no length above nothing."""
    if not re.fullmatch(r"\d+(?:\.\d+)?", str(cell).strip()) or float(cell) <= 0:
        return None
    return _whole(float(cell))


def cut_list(plan: Plan) -> list[tuple[str, float, float, float]]:
    """[(id, start, end, dur)] in cumulative seconds, table order."""
    out, t = [], 0
    for row in plan.shots:
        d = seconds(row["dur"])
        out.append((row["id"], t, _whole(t + d), d))
        t = _whole(t + d)
    return out


def compare_beats(plan: Plan, beats: Plan) -> list[str]:
    """The plan's beats must be the beats file's: same count, numbers and text (whitespace-normalised)."""
    def norm(s: str) -> str:
        return " ".join(s.split())
    if not beats.beats:
        return ["beats file has no numbered beats under ## Beats"]
    for (k1, t1), (k2, t2) in zip(plan.beats, beats.beats):
        if k1 != k2 or norm(t1) != norm(t2):
            return [f"beat {k2} differs from the beats file: plan has {k1}. '{norm(t1)}', the file has {k2}. '{norm(t2)}'"]
    a, b = len(plan.beats), len(beats.beats)
    if a != b:
        k, t = (plan.beats[b] if a > b else beats.beats[a])
        return [f"plan has {a} beats but the beats file has {b}; first extra beat is {k}. '{norm(t)}'"]
    return []


BEATS_START = """Location: the place

Purpose: what this scene is for

## Structure
D1. opens - setup - beat 1
D2. builds - development - beat 2
D3. turns - turn - beat 3
D4. ends - button - beat 4
TURN = D3

## Beats
1. What we see or learn first.
2. What comes next: one fact a line.
3. The moment it changes.
4. Where it ends.

Count: 4 beats
"""


def plan_start(beats_text: str, track: str) -> str:
    """The outline a scene's first plan starts from: its beats as they are, and a shot for each part of their structure,
    to be written over. Beats that do not read are taken as BEATS_START."""
    text = beats_text.replace("\r\n", "\n")
    if check(load_plan(text, True), True)[0]:
        text = BEATS_START
    beats = load_plan(text, True)
    parts = [m[1].strip() for ln in beats.sections["structure"] if STRUCT_LINE.match(ln) and (m := STRUCT_BEATS.search(ln.rstrip()))]
    clip, n = CLIP_LEN.search("\n".join(beats.head)), len(parts)
    total = max(int(clip[1]), n) if clip else 3 * n
    secs = [total // n + (i < total % n) for i in range(n)]
    con = conceit("\n".join(beats.head))
    tagged = {k: tag for k, t in beats.beats for tag in (conceit_tags(con["key"], t) if con else [])}
    if not TRACK_LINE.search("\n".join(beats.head)):
        text = LOCATION_LINE.sub(lambda m: f"{m[0]}\n\nTrack: {track}", text, count=1)
    rows = []
    for i, (part, s) in enumerate(zip(parts, secs), 1):
        tag = next((f" [{con['key']}: {tagged[k]}]" for k in parse_beat_spec(part) if k in tagged), "") if con else ""
        rows.append(f"| sh{i:02d}0 | {part} | medium | 35 | eye | HOLD | {s} | neutral{tag} | hard cut |")
    table = "\n".join(["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS), *rows])
    return (f"{text.rstrip()}\n\n## Shots\n{table}\n\n## Floor plan\nWho stands where, and where the camera is.\n\n"
            f"## Runtime\nTotal: {total} s | Beats: {len(beats.beats)} | Per beat: {total / len(beats.beats):.2f} s\n")


def words(path) -> str:
    """The text of a plan or a beats file, with the names of the characters and places it speaks of (core/idents.py). A world's shot plan
    says what the shots say now, whatever its file came as (fp.plan_words)."""
    if (up := str(Path(__file__).resolve().parents[1])) not in sys.path:
        sys.path.append(up)
    from film_production.core import base, idents
    text, world = idents.read(path), base.world_of(Path(path).resolve().parent)
    if world is None:
        return text
    from film_production import fp
    try:
        said = fp.plan_at(fp.Ledger(str(world)).load(), path)
    except (fp.LedgerError, fp.UserError):  # a folder whose ledger does not read: its files do
        return text
    return text if said is None else said


def _read(path: str) -> str | None:
    try:
        if path == "-":
            return sys.stdin.buffer.read().decode("utf-8-sig")
        return words(path)
    except OSError as e:
        print(f"cannot read {path}: {e.strerror}", file=sys.stderr)
        return None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="beats_check.py", add_help=True)
    ap.add_argument("plan", help="plan_vNNN.md (or beats_vNNN.md with --beats-only); - for standard input")
    ap.add_argument("--beats-only", action="store_true", help="stage 1: check header, Structure and Beats only")
    ap.add_argument("--against", metavar="beats_vNNN.md", help="a beats file; the plan's beats must match it")
    ns = ap.parse_args(argv)  # a usage error exits 2
    beats_only = ns.beats_only
    text = _read(ns.plan)
    beats_text = _read(ns.against) if ns.against else ""
    if text is None or beats_text is None:
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    plan = load_plan(text, beats_only)
    problems, warnings, f = check(plan, beats_only)
    if ns.against:
        problems += compare_beats(plan, load_plan(beats_text, True))
    if problems:
        for p in problems:
            print(f"FAIL {p}")
        return 1
    added = f"{f['added']} added"
    if f.get("conceit"):
        added += f" | conceit '{f['conceit']}' on {f.get('tagged', 0)} beats"
    if beats_only:
        pb = f" | {f['per_beat']:.2f} s per beat" if "per_beat" in f else " | runtime not checked (no 'clip N s' in the header)"
        print(f"PASS beats only: {f['beats']} beats ({added}){pb}")
    else:
        print(f"PASS shots {f['shots']} | beats {f['beats']} ({added}) | total {f['total']} s | "
              f"{f['per_beat']:.2f} s per beat | track {f['track']}")
    if ns.against:
        print(f"OK beats match the file {Path(ns.against).name}")
    for w in warnings:
        print(f"WARN {w}")
    if not beats_only:
        print("cut list (id start end dur, seconds)")
        for sid, a, b, d in cut_list(plan):
            print(f"{sid} {a} {b} {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
