"""A shot list or a cut list read from a file."""
from __future__ import annotations

import functools
import importlib.util
import json
import re
from pathlib import Path

from film_production.core import film_format, model
from film_production.ledger.words import UserError, num


def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def parse_time(cell: str):
    m = re.match(r"^\s*([^()]*?)\s*(?:\((.*)\))?\s*$", cell)
    span, beat = (m.group(1), m.group(2)) if m else (cell, None)
    nums = re.findall(r"\d+(?:\.\d+)?", span)
    rng = [num(nums[0]), num(nums[-1])] if nums and len(nums) <= 2 else None
    return rng, (beat.strip() or None) if beat else None


@functools.lru_cache(maxsize=None)
def sibling(name: str):
    """A module beside this file (beats_check), by path: works as a script, a package import and a runner import. Loaded once:
    a page asks for the same ones for every shot."""
    spec = importlib.util.spec_from_file_location(f"fp_{name}", Path(__file__).parents[1] / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_plan_shots(text: str) -> tuple[list[dict], list[str]]:
    """The Director's Plan `## Shots` table (cinematic-director plan-format.md), via beats_check; the plan must pass
    the check. Ranges are cumulative seconds from `dur`, as the check's cut list prints them."""
    bc = sibling("beats_check")
    plan = bc.load_plan(text)
    problems, warnings, _ = bc.check(plan)
    if problems:
        raise UserError(f"plan fails beats_check ({len(problems)}): " + "; ".join(problems[:3])
                        + (" ..." if len(problems) > 3 else ""))
    rows = []
    for row, (_, a, b, _) in zip(plan.shots, bc.cut_list(plan)):
        lens = re.match(r"\d+", row["lens"])
        rows.append({"nn": row["id"], "fields": {
            "range_s": [a, b], "beats": row["beats"], "size": row["size"], "lens": int(lens.group(0)),
            "height": row["height"], "move": row["move"], "intent": row["intent"], "cut_out": row["cut"]}})
    notes = model.of_plan(text)[1]
    for r in rows:
        r["fields"].update({k: v for k, v in notes.get(r["nn"], {}).items() if k != "names"})
    return rows, warnings


def parse_cutlist(text: str) -> tuple[list[dict], list[str]]:
    """A blockout cutlist_vNNN.json: {"fps", "shots": [{"id", "start_s", "end_s", "lens_mm": [a, b]}]}."""
    try:
        data = json.loads(text)
        shots = data["shots"]
        rows = []
        for s in shots:
            lens = sorted({num(x) for x in s.get("lens_mm") or []})
            fields = {"range_s": [num(s["start_s"]), num(s["end_s"])]}
            if lens:
                fields["lens"] = lens[0] if len(lens) == 1 else lens
            rows.append({"nn": str(s["id"]), "fields": fields})
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
        raise UserError(f"not a blockout cut list (expected {{\"fps\", \"shots\": [{{\"id\", \"start_s\", "
                        f"\"end_s\"}}]}}): {e}")
    return rows, []


def parse_shotlist(text: str) -> tuple[list[dict], list[str]]:
    """The legacy house shotlist.md table (| # | time | size / angle / move | ...), kept for old projects."""
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        if line.lstrip().startswith("|") and re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*\|?\s*", lines[i + 1]):
            header = [h.lower() for h in split_row(line)]
            if "#" in header or any(h.startswith("time") for h in header):
                break
    else:
        raise UserError("no shot table found (expected the plan table | id | beats | size | lens | height | move | dur "
                        "| intent | cut |, a blockout cutlist .json, or the legacy | # | time | ... | table)")

    def col(*keys):
        return next((j for j, h in enumerate(header) if any(h == k or h.startswith(k) for k in keys)), None)

    cols = {"nn": col("#", "shot"), "time": col("time"), "sam": col("size"), "location": col("location"),
            "who": col("who", "cast"), "action": col("action"), "cut_out": col("cut")}
    if cols["nn"] is None:
        raise UserError("shot table has no # column")
    rows, warnings = [], []
    for line in lines[i + 2:]:
        if not line.lstrip().startswith("|"):
            break
        cells = split_row(line)
        if len(cells) > len(header):  # a stray pipe inside the last column
            cells = cells[:len(header) - 1] + ["|".join(cells[len(header) - 1:])]
        cells += [""] * (len(header) - len(cells))
        get = {k: (cells[j] if j is not None else None) for k, j in cols.items()}
        nn = get["nn"].strip()
        if not nn:
            continue
        nn = f"{int(nn):02d}" if nn.isdigit() else nn
        row = {"nn": nn, "fields": {}}
        fl = row["fields"]
        if get["time"] is not None:
            rng, beat = parse_time(get["time"])
            if rng is None:
                warnings.append(f"shot {nn}: no time range in '{get['time']}'")
            else:
                fl["range_s"] = rng
            fl["beat"] = beat
        if get["sam"] is not None:
            parts = [x.strip() or None for x in get["sam"].split("/", 2)] + [None, None]
            fl["size"], fl["angle"], fl["move"] = parts[:3]
        if get["location"] is not None:
            fl["location"] = get["location"] or None
        if get["who"] is not None:
            who = re.sub(r"\[[^\]]*\]", "", get["who"])
            fl["cast"] = [w.strip() for w in who.split(",") if w.strip()]
        for k in ("action", "cut_out"):
            if get[k] is not None:
                fl[k] = get[k] or None
        rows.append(row)
    return rows, warnings


PROJECT_FORMAT = film_format.FIELDS
PROJECT_ROUTE = ("video", "platform", "stills", "previs")
