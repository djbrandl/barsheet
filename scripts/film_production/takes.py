"""Price a generation plan, keep the take log, and check a job before a paid take.

    python scripts/film_production/takes.py price --seconds 10 [--res 480p] [--guide 10] [--runs 3] [--route fal]
    python scripts/film_production/takes.py plan <plan.json>
    python scripts/film_production/takes.py log <project> add --job J --label performance|action|test --seconds S
            [--res 480p] [--guide G] [--changed "..."] [--fact "..."]... [--flag "..."]... [--win "..."] [--fail "..."]
            [--verdict "..."] [--asset NAME]... [--passed] [--usd X] [--take N] [--model M] [--route fal]
    python scripts/film_production/takes.py log <project> judge --job J --take N [--win T] [--fail T] [--verdict T]
            [--passed] [--change N]
    python scripts/film_production/takes.py log <project> cap --job J --usd X
    python scripts/film_production/takes.py log <project> show [--job J]
    python scripts/film_production/takes.py log <project> find <word>...
    python scripts/film_production/takes.py check <project> --job J [--cap-usd X] --seconds S [--res 480p] [--guide G]
            [--prompt prompt.txt] [--assets a,b] [--cap-takes 7] [--model M] [--route fal]

Method: pipelines/film/references/craft/generation-method.md. Commands: pipelines/film/references/craft/takes-tool.md.
<project> is a bare name (projects/<name>/) or a path to the project folder. The log is <project>/takes/log.jsonl, one
JSON object per line, appended and never rewritten. A record without "kind" is a take entry. Two more kinds are
appended later: "judge" (the director's WIN, FAIL, verdict or pass for a take, which may be a ledger take that was
never logged; with "change", the ledger's change its words came with: undone, they go with it) and "cap" (the dollar cap
the director set for a job). merged() folds the judge records into the take
entries; show, find and check read that merged view. check uses --cap-usd when given, else the recorded cap, else
refuses and asks the director to set one.
Exit codes: 0 ok, 1 refused or user error, 3 the director's act refused inside the desk's Claude panel. Stdlib only; no GPU, no network, no money.
It never runs a generation, never picks a take, never raises a cap. WIN, FAIL, a verdict and --passed are recorded only
as the director gave them; the assistant's own entries are --changed, --fact and --flag.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from fp import FileLock, history  # noqa: E402  (the ledger's cross-process lock, here on a lock file beside the log; fp finds core)
from film_production.core import happywan  # noqa: E402
from film_production.core import money as money_  # noqa: E402  (`money` is a figure in words here)

LABELS = ("performance", "action", "test")
RESOLUTIONS = ("480p", "720p", "1080p")
# Seedance 2.5, 16:9, dollars per second. fal: pipelines/film/references/research/2026-10-31-fal-seedance25-api.md.
# With a guide video fal bills guide seconds plus output seconds at 0.6 of the rate. Replicate: per output second.
RATES = {
    "fal": {"480p": 0.2205, "720p": 0.4730, "1080p": 1.164},
    "replicate": {"480p": 0.4304, "720p": 0.9676},
    **happywan.RATES,
}
RATES_DATE = "2026-10-31"
FAL_GUIDE_FACTOR = 0.6
DEFAULT_MODEL = "seedance-2.5"
NOTE_AT_TAKES = 5
CAP_TAKES = 7
LOG_ROUTE = {"fal-seedance": "fal", "replicate": "replicate", **{r: r for r in happywan.MODELS}}  # job.json's route -> the log's; no other has rates on file
TEXT_FIELDS = ("changed", "win", "fail", "verdict")
LIST_FIELDS = ("facts", "flags", "assets")


class UserError(Exception):
    """Bad input or a refusal: exit 1, message only."""


def rates_date(route: str) -> str:
    return happywan.RATES_DATE if route in happywan.RATES else RATES_DATE


def model_of(route: str) -> str:
    """The model a take of the route is made with, when nobody names one."""
    return route if route in happywan.MODELS else DEFAULT_MODEL


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def money(x: float) -> str:
    return f"${x:.2f}"


def project_dir(ref: str) -> Path:
    if os.path.isabs(ref) or "/" in ref or "\\" in ref or ref.startswith("."):
        return Path(ref).resolve()
    return ROOT / "projects" / ref


def price(seconds: float, res: str, guide: float = 0.0, route: str = "fal") -> float:
    """Dollars for one generation of `seconds` output at `res`, with `guide` seconds of guide video attached."""
    if route not in RATES:
        raise UserError(f"no rates on file for route '{route}' (known: {', '.join(RATES)})")
    if res not in RATES[route]:
        raise UserError(f"no {route} rate on file for {res} (known: {', '.join(RATES[route])})")
    if seconds <= 0 or guide < 0:
        raise UserError("seconds must be above 0 and guide seconds 0 or more")
    if route == "fal" and not (4 <= seconds <= 30 and float(seconds).is_integer()):
        raise UserError(f"fal renders 4 to 30 whole seconds; got {seconds:g}")
    if route in happywan.MODELS and not (float(seconds).is_integer() and int(seconds) in happywan.DURATIONS):
        raise UserError(f"HappyWan makes {happywan.DURATIONS[0]} to {happywan.DURATIONS[-1]} whole seconds; got {seconds:g}")
    rate = RATES[route][res]
    if route in happywan.MODELS:
        return happywan.billed(route, seconds, guide) * rate
    if route == "fal" and guide > 0:
        return (seconds + guide) * rate * FAL_GUIDE_FACTOR
    return seconds * rate


def real_num(x) -> float | None:
    """x as a finite number; None for anything else (a bool, text, nothing)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    try:
        x = float(x)
    except OverflowError:
        return None
    return x if math.isfinite(x) else None


def asked(spec: dict) -> dict:
    """What a job.json asks its runner for: {route, seconds (None: no number), res, guide: seconds of guide video}."""
    inp = spec.get("inputs") if isinstance(spec.get("inputs"), dict) else {}
    seconds, videos = real_num(inp.get("duration")), inp.get("reference_videos")
    return {"route": spec.get("route"), "seconds": seconds, "res": inp.get("resolution") or "480p",
            "guide": (seconds or 0.0) if isinstance(videos, list) and videos else 0.0}


def a_price(x) -> float | None:
    """x as a take's price, to the cent; None for what cannot be one (nothing, under a cent, absurd)."""
    v = real_num(x)
    return round(v, 2) if v is not None and 0 < round(v, 2) and v <= 1e6 else None


def price_on_file(spec: dict) -> tuple[float | None, str | None]:
    """A take's price without asking the runner: the job.json's own ("job"), else the rates here ("rates"). (None, None):
    neither, or the file names a figure that is no price."""
    pr, ask = spec.get("price"), asked(spec)
    v = real_num(pr.get("usd")) if isinstance(pr, dict) else None
    if v is not None:
        v = a_price(v)
        return v, "job" if v is not None else None
    route = LOG_ROUTE.get(ask["route"]) if isinstance(ask["route"], str) else None
    if route and ask["seconds"] is not None and isinstance(ask["res"], str):
        try:
            return price(ask["seconds"], ask["res"], ask["guide"], route), "rates"
        except UserError:
            pass
    return None, None


# --------------------------------------------------------------------------- the log
log_path = money_.log_path


class log_lock:
    """Held across a write's read, check and append of the take log (takes/log.jsonl.lock, kept)."""

    def __init__(self, proj: Path):
        self.path = log_path(proj).with_name("log.jsonl.lock")
        self.lock = FileLock(self.path)

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.lock.acquire():
            raise UserError("the take log is in use by another command; try again")
        return self

    def __exit__(self, *exc):
        self.lock.release()


def read_log(proj: Path) -> list[dict]:
    log = money_.read_log(proj)
    if log.bad:
        raise UserError(log.bad)
    return standing(proj, list(log.entries))


def standing(proj: Path, entries: list[dict]) -> list[dict]:
    """The entries without what the director said with a verdict that is undone in the ledger."""
    if not any(type(e.get("change")) is int for e in entries):
        return entries
    undone = {s["n"] for s in history({"log": [], **ledger_of(proj)}) if s["reverted_by"]}
    return [e for e in entries if type(e.get("change")) is not int or e["change"] not in undone]


def job_entries(entries: list[dict], job: str) -> list[dict]:
    return [e for e in entries if e.get("job") == job]


def merged(entries: list[dict]) -> list[dict]:
    """The take entries in file order with the judge records folded in; a judge record with no take entry becomes a
    stub (`logged` false) after the real entries. Stubs are not takes and carry no spend."""
    out: list[dict] = []
    by_key: dict[tuple, dict] = {}
    for e in entries:
        if e.get("kind") is None:
            m = {**e, "logged": True, "judged": None}
            out.append(m)
            by_key[(m.get("job"), m.get("take"))] = m
    for e in entries:
        if e.get("kind") != "judge":
            continue
        key = (e.get("job"), e.get("take"))
        m = by_key.get(key)
        if m is None:
            m = {"job": key[0], "take": key[1], "logged": False, "win": None, "fail": None, "verdict": None,
                 "passed": False, "judged": None}
            out.append(m)
            by_key[key] = m
        for field in ("win", "fail", "verdict"):
            if e.get(field):
                m[field] = e[field]
        m["passed"] = bool(m.get("passed") or e.get("passed"))
        m["judged"] = e.get("date")
    return out


def logged(entries: list[dict]) -> list[dict]:
    """The real take entries of a merged view (no stubs)."""
    return [e for e in entries if e.get("logged")]


def cap_record(entries: list[dict], job: str) -> dict | None:
    caps = [e for e in entries if e.get("kind") == "cap" and e.get("job") == job
            and isinstance(e.get("usd"), (int, float)) and math.isfinite(e["usd"])]  # a cap is a real dollar figure
    return caps[-1] if caps else None


def cap_for(entries: list[dict], job: str) -> float | None:
    """The dollar cap the director last set for the job."""
    rec = cap_record(entries, job)
    return float(rec["usd"]) if rec else None


def spent(entries: list[dict]) -> float:
    return money_.paid(entries)[0]


def ledger_of(proj: Path) -> dict:
    """The production ledger, for what its takes cost; one without a scene when there is none."""
    path = proj / "production.json"
    if not path.exists():
        return {"scenes": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        money_.of_world({"costs": [], **data}, [])  # it has the shape a ledger has
        return data
    except json.JSONDecodeError as e:
        raise UserError(f"{path} is not JSON ({e.msg})")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise UserError(f"{path} does not read as a ledger")


def entry_line(e: dict) -> str:
    if not e.get("logged", True):
        rows = [f"{e['job']} take {e['take']} (not in the log) judged {(e.get('judged') or '?')[:10]}"]
        if e.get("passed"):
            rows.append("    asset test: passed")
        for key, name in (("win", "WIN"), ("fail", "FAIL"), ("verdict", "verdict")):
            if e.get(key):
                rows.append(f"    {name} (director): {e[key]}")
        return "\n".join(rows)
    guide = f" + {e['guide']:g} s guide" if e.get("guide") else ""
    est = " est" if e.get("usd_est") else ""
    head = (f"{e['job']} take {e['take']} [{e['label']}] {e['seconds']:g} s{guide} {e['res']} "
            f"{money(float(e.get('usd') or 0))}{est} | {e.get('model', '?')} via {e.get('route', '?')} | {e['date'][:10]}")
    rows = [head]
    if e.get("assets"):
        rows.append(f"    asset test: {', '.join(e['assets'])}: {'passed' if e.get('passed') else 'no pass recorded'}")
    if e.get("changed"):
        rows.append(f"    changed: {e['changed']}")
    for f in e.get("facts", []):
        rows.append(f"    fact: {f}")
    for key, name in (("win", "WIN"), ("fail", "FAIL"), ("verdict", "verdict")):
        if e.get(key):
            rows.append(f"    {name} (director): {e[key]}")
    for f in e.get("flags", []):
        rows.append(f"    FLAG wording: {f}")
    return "\n".join(rows)


def cmd_log_add(a) -> int:
    proj = project_dir(a.project)
    if not proj.is_dir():
        raise UserError(f"no project folder: {proj}")
    with log_lock(proj):  # the duplicate check and the append are one step across processes
        return _log_add(a, proj)


def _log_add(a, proj: Path) -> int:
    mine = job_entries(logged(merged(read_log(proj))), a.job)
    take = a.take if a.take is not None else len(mine) + 1
    if any(e.get("take") == take for e in mine):
        raise UserError(f"{a.job} take {take} is already logged; the log is never rewritten")
    if mine and not a.changed:
        raise UserError('--changed is required after the first take: the one variable changed, or "none" for a rerun')
    if a.passed and not (a.asset and a.verdict):
        raise UserError("--passed records the director's pass of an asset test: it needs --asset and --verdict")
    if a.asset and a.label != "test":
        raise UserError("--asset belongs to a test generation: use --label test")
    estimated = a.usd is None
    usd = price(a.seconds, a.res, a.guide, a.route) if estimated else a.usd
    entry = {
        "job": a.job, "take": take, "label": a.label, "seconds": a.seconds, "guide": a.guide, "res": a.res,
        "route": a.route, "model": a.model or model_of(a.route), "usd": round(usd, 4), "usd_est": estimated, "date": now(),
        "changed": a.changed or "first take", "facts": a.fact, "flags": a.flag, "win": a.win, "fail": a.fail,
        "verdict": a.verdict, "assets": a.asset, "passed": bool(a.passed),
    }
    path = log_path(proj)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    mine.append(entry)
    print(entry_line(entry))
    print(f"{a.job}: {len(mine)} take(s), {money(spent(mine))} so far")
    if len(mine) >= NOTE_AT_TAKES:
        print(f"note: {len(mine)} takes on {a.job}. The method's cap is about {NOTE_AT_TAKES} per usable clip; "
              f"at {CAP_TAKES} stop and splice the takes in hand.")
    return 0


def cmd_log_show(a) -> int:
    raw = read_log(project_dir(a.project))
    entries = merged(raw)
    if a.job:
        entries = job_entries(entries, a.job)
    caps = {e["job"]: cap_for(raw, e["job"]) for e in raw
            if e.get("kind") == "cap" and (not a.job or e["job"] == a.job)}
    if not entries and not caps:
        print("no takes logged")
        return 0
    for e in entries:
        print(entry_line(e))
    print()
    jobs: dict[str, list[dict]] = {}
    for e in entries:
        jobs.setdefault(e["job"], []).append(e)
    for job in caps:
        jobs.setdefault(job, [])
    for job, es in jobs.items():
        es = logged(es)
        labels = ", ".join(f"{sum(1 for e in es if e['label'] == lab)} {lab}" for lab in LABELS
                           if any(e["label"] == lab for e in es))
        cap = f", cap {money(caps[job])}" if caps.get(job) is not None else ""
        print(f"{job}: {len(es)} take(s)" + (f" ({labels})" if labels else "") + f", {money(spent(es))}{cap}")
    real = logged(entries)
    print(f"total: {len(real)} take(s), {money(spent(real))}")
    return 0


def cmd_log_find(a) -> int:
    words = [w.lower() for w in a.words]
    hits = 0
    for e in merged(read_log(project_dir(a.project))):
        hay = " ".join([str(e.get(k) or "") for k in TEXT_FIELDS] +
                       [" ".join(e.get(k) or []) for k in LIST_FIELDS]).lower()
        if all(w in hay for w in words):
            print(entry_line(e))
            hits += 1
    print(f"{hits} entr{'y' if hits == 1 else 'ies'} matched")
    return 0


def append_record(proj: Path, record: dict) -> None:
    path = log_path(proj)
    path.parent.mkdir(parents=True, exist_ok=True)
    with log_lock(proj), open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def cmd_log_judge(a) -> int:
    proj = project_dir(a.project)
    if not proj.is_dir():
        raise UserError(f"no project folder: {proj}")
    text = {k: (getattr(a, k) or "").strip() or None for k in ("win", "fail", "verdict")}
    if not (any(text.values()) or a.passed):
        raise UserError("nothing to record: give at least one of --win, --fail, --verdict, --passed")
    if a.take < 1:
        raise UserError("--take must be 1 or more")
    if a.passed:
        if not text["verdict"]:
            raise UserError("--passed records the director's pass of an asset test: it needs --verdict")
        entry = next((e for e in logged(merged(read_log(proj))) if e["job"] == a.job and e["take"] == a.take), None)
        if entry is None or not entry.get("assets"):
            raise UserError(f"{a.job} take {a.take} is not logged with an asset: --passed belongs to a logged "
                            "asset test")
    record = {"kind": "judge", "job": a.job, "take": a.take, **text, "passed": bool(a.passed), "date": now(),
              **({"change": a.change} if a.change else {})}
    append_record(proj, record)
    said = [name for name, on in (("WIN", text["win"]), ("FAIL", text["fail"]), ("verdict", text["verdict"]),
                                  ("pass", a.passed)) if on]
    print(f"{a.job} take {a.take}: director's {', '.join(said)} recorded")
    return 0


def cmd_log_cap(a) -> int:
    proj = project_dir(a.project)
    if not proj.is_dir():
        raise UserError(f"no project folder: {proj}")
    if not a.usd > 0:
        raise UserError("--usd must be above 0")
    append_record(proj, {"kind": "cap", "job": a.job, "usd": round(a.usd, 4), "date": now()})
    print(f"{a.job}: dollar cap set to {money(a.usd)}")
    return 0


# --------------------------------------------------------------------------- plan and price
def cmd_price(a) -> int:
    each = price(a.seconds, a.res, a.guide, a.route)
    guide = f" with a {a.guide:g} s guide video" if a.guide else ""
    print(f"{a.seconds:g} s at {a.res}{guide} on {a.route}: {money(each)} a run; {a.runs} run(s) = "
          f"{money(each * a.runs)}  (rates of {rates_date(a.route)}; the runner's dry-run price line is the figure that counts)")
    return 0


def cmd_plan(a) -> int:
    path = Path(a.plan)
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise UserError(f"no plan file: {path}")
    except json.JSONDecodeError as e:
        raise UserError(f"{path} is not JSON ({e.msg}, line {e.lineno})")
    gens = plan.get("generations") or []
    route = plan.get("route", "fal")
    problems: list[str] = []
    if not gens:
        problems.append("the plan has no generations")
    cap = plan.get("cap_usd")
    if not isinstance(cap, (int, float)) or cap <= 0:
        problems.append("cap_usd is missing: the director sets a dollar cap with the plan")
    seen, total, rows = set(), 0.0, []
    for i, g in enumerate(gens, 1):
        gid = str(g.get("id") or f"#{i}")
        if gid in seen:
            problems.append(f"{gid}: the id is used twice")
        seen.add(gid)
        if g.get("label") not in LABELS:
            problems.append(f"{gid}: label must be one of {', '.join(LABELS)} (every generation has one job)")
        if not str(g.get("delivers") or "").strip():
            problems.append(f"{gid}: 'delivers' is empty: say what this generation must deliver")
        runs = g.get("runs", 1)
        res = g.get("res", "480p")
        try:
            each = price(float(g.get("seconds", 0)), res, float(g.get("guide", 0)), route)
        except UserError as e:
            problems.append(f"{gid}: {e}")
            continue
        total += each * runs
        rows.append(f"  {gid:<10} {str(g.get('label')):<12} {float(g['seconds']):>4g} s  {res:<6} "
                    f"guide {float(g.get('guide', 0)):>3g} s  x{runs}  {money(each)} each  {money(each * runs)}")
    print(f"plan {path.name} ({plan.get('scene', 'no scene named')}), route {route}, rates of {rates_date(route)}")
    for r in rows:
        print(r)
    print(f"  total {money(total)}" + (f" against a cap of {money(cap)}" if isinstance(cap, (int, float)) else ""))
    if isinstance(cap, (int, float)) and total > cap:
        problems.append(f"the plan costs {money(total)}, over its cap of {money(cap)}")
    for p in problems:
        print(f"REFUSED: {p}")
    return 1 if problems else 0


# --------------------------------------------------------------------------- the check before a paid take
def cmd_check(a) -> int:
    proj = project_dir(a.project)
    raw = read_log(proj)
    entries = merged(raw)
    refusals: list[str] = []
    notes: list[str] = []

    rec = cap_record(raw, a.job)
    if a.cap_usd is not None:
        cap, source = a.cap_usd, "given with --cap-usd"
    elif rec:
        cap, source = float(rec["usd"]), f"recorded {str(rec.get('date'))[:10]}"
    else:
        print(f"cap: none for {a.job}")
        print(f"REFUSED: no dollar cap is set for {a.job}. The director sets one "
              f"(takes.py log <project> cap --job {a.job} --usd X).")
        return 1
    print(f"cap {money(cap)} ({source})")
    quoted = a.price_usd is not None  # the runner's own figure beats the rates held here
    unrated = None  # the take is not priced: --cap-and-spend-only (the desk's first stage, before the dry run)
    if quoted:
        nxt = a.price_usd
    elif a.cap_and_spend_only:
        nxt, unrated = 0.0, "--cap-and-spend-only"
    else:
        try:
            nxt = price(a.seconds, a.res, a.guide, a.route)
        except UserError as e:
            print(f"REFUSED: the rates on file cannot price this take ({e}); give the runner's price with "
                  "--price-usd X.")
            return 1
    ledger = ledger_of(proj)
    rows = money_.against_cap(ledger, money_.read(ledger, proj), a.job)  # what was asked for and never arrived costs too
    sent = [r for r in rows if r["where"] not in ("log", "ledger")]
    count = len(rows) - len([r for r in sent if r["where"] != "here"])  # the takes in hand
    done = money_.cap_total(rows)
    unpriced = sorted((r["take"] for r in rows if r["usd"] is None), key=lambda n: (not isinstance(n, int), str(n).zfill(6)))
    only_ledger = sum(r["where"] == "ledger" for r in rows)
    where = (f"{sum(r['where'] == 'log' for r in rows)} logged" + (f", {only_ledger} in the ledger only" if only_ledger else "")
             + (f", {len(sent)} paid for and not in the ledger" if sent else ""))
    nxt_text = "not priced here" if unrated else money(nxt)
    print(f"{a.job}: {count} take(s) on record ({where}), {money(done)} spent; the next take is {nxt_text} "
          f"({a.seconds:g} s {a.res}" + (f", {a.guide:g} s guide" if a.guide else "")
          + (", the runner's figure" if quoted else "") + f"); cap {money(cap)}")
    if unpriced:
        notes.append(f"take(s) {', '.join(map(str, unpriced))} have no charge on record: the true spend is higher "
                     f"than {money(done)}.")
    if unrated:
        notes.append("cap and spend only: the next take is not priced here; check again with the runner's figure "
                     "(--price-usd) before the go.")
        if done >= cap - 1e-9:
            refusals.append(f"{money(done)} spent has reached the {money(cap)} cap. Raising a cap is the director's "
                            "call.")
    elif done + nxt > cap + 1e-9:
        refusals.append(f"{money(done)} spent + {money(nxt)} is over the {money(cap)} cap. "
                        "Raising a cap is the director's call.")
    if count >= a.cap_takes:
        refusals.append(f"{count} takes are on record: stop and splice the best parts of the takes in hand "
                        f"(--cap-takes on the director's word).")
    elif count >= NOTE_AT_TAKES:
        notes.append(f"{count} takes on record; the method's cap is about {NOTE_AT_TAKES} per usable clip.")

    for asset in [s.strip() for s in (a.assets or "").split(",") if s.strip()]:
        tests = [e for e in entries if asset in (e.get("assets") or []) and e.get("passed")]
        if not tests:
            refusals.append(f"asset '{asset}' has no passed motion test on record (log one with --label test "
                            "--asset --passed on the director's verdict).")
            continue
        last = tests[-1]
        model = a.model or model_of(a.route)
        if (last.get("model"), last.get("route")) != (model, a.route):
            notes.append(f"asset '{asset}' was tested on {last.get('model')} via {last.get('route')}, not "
                         f"{model} via {a.route}: evidence expires, retest it.")

    if a.prompt:
        try:
            text = Path(a.prompt).read_text(encoding="utf-8").lower()
        except FileNotFoundError:
            raise UserError(f"no prompt file: {a.prompt}")
        for e in entries:
            for flag in e.get("flags") or []:
                if flag.lower() in text:
                    notes.append(f"the prompt holds wording that tripped a filter before: \"{flag}\" "
                                 f"({e['job']} take {e['take']}).")

    fails = [e for e in job_entries(entries, a.job) if e.get("fail")][-3:]
    if fails:
        print("read before writing (the director's FAIL notes on this job):")
        for e in fails:
            print(f"  take {e['take']}: {e['fail']}  [changed: {e.get('changed') or 'not logged'}]")
    for n in notes:
        print(f"note: {n}")
    for r in refusals:
        print(f"REFUSED: {r}")
    if not refusals:
        print("cap and spend are within limits; the take itself is not priced yet. This check is not the go."
              if unrated else "clear to ask the director for the go. This check is not the go.")
    return 1 if refusals else 0


# --------------------------------------------------------------------------- cli
def positive(text: str) -> float:
    try:
        x = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}")
    if not (x >= 0 and math.isfinite(x)):
        raise argparse.ArgumentTypeError(f"must be a number of 0 or more: {text}")
    return x


def add_shape(p, need_seconds: bool = True) -> None:
    p.add_argument("--seconds", type=positive, required=need_seconds, help="output seconds")
    p.add_argument("--res", choices=RESOLUTIONS, default="480p", help="draft (480p) unless stated")
    p.add_argument("--guide", type=positive, default=0.0, help="seconds of guide video attached")
    p.add_argument("--route", default="fal", choices=sorted(RATES))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="takes.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("price", help="price one generation")
    add_shape(p)
    p.add_argument("--runs", type=int, default=1)
    p.set_defaults(fn=cmd_price)

    p = sub.add_parser("plan", help="price a plan of generations against its dollar cap")
    p.add_argument("plan")
    p.set_defaults(fn=cmd_plan)

    lg = sub.add_parser("log", help="the take log")
    lg.add_argument("project")
    lsub = lg.add_subparsers(dest="log_cmd", required=True)
    p = lsub.add_parser("add")
    p.add_argument("--job", required=True)
    p.add_argument("--label", required=True, choices=LABELS)
    add_shape(p)
    p.add_argument("--take", type=int)
    p.add_argument("--changed", help='the one variable changed since the last take, or "none" for a rerun')
    p.add_argument("--fact", action="append", default=[], help="an observed fact about the take (repeatable)")
    p.add_argument("--flag", action="append", default=[], help="exact wording that tripped a content filter")
    p.add_argument("--win", help="the director's words: what worked, and which part of the prompt")
    p.add_argument("--fail", help="the director's words: what went wrong, and the likely cause")
    p.add_argument("--verdict", help="the director's verdict, verbatim")
    p.add_argument("--asset", action="append", default=[], help="an asset this test generation exercises")
    p.add_argument("--passed", action="store_true", help="the director passed the asset test")
    p.add_argument("--usd", type=positive, help="the charge, when known; otherwise estimated from the rates")
    p.add_argument("--model", help="default: the route's own")
    p.set_defaults(fn=cmd_log_add)
    p = lsub.add_parser("judge", help="record the director's WIN, FAIL, verdict or pass for a take")
    p.add_argument("--job", required=True)
    p.add_argument("--take", type=int, required=True)
    p.add_argument("--win", help="the director's words: what worked, and which part of the prompt")
    p.add_argument("--fail", help="the director's words: what went wrong, and the likely cause")
    p.add_argument("--verdict", help="the director's verdict, verbatim")
    p.add_argument("--passed", action="store_true", help="the director passed the asset test (needs --verdict)")
    p.add_argument("--change", type=int, help="the ledger change (the verdict) these words came with")
    p.set_defaults(fn=cmd_log_judge)
    p = lsub.add_parser("cap", help="record the dollar cap the director set for a job")
    p.add_argument("--job", required=True)
    p.add_argument("--usd", type=positive, required=True)
    p.set_defaults(fn=cmd_log_cap)
    p = lsub.add_parser("show")
    p.add_argument("--job")
    p.set_defaults(fn=cmd_log_show)
    p = lsub.add_parser("find")
    p.add_argument("words", nargs="+")
    p.set_defaults(fn=cmd_log_find)

    p = sub.add_parser("check", help="refuse a take past the dollar cap, the take cap or an untested asset")
    p.add_argument("project")
    p.add_argument("--job", required=True)
    p.add_argument("--cap-usd", type=positive, help="the director's dollar cap (default: the recorded cap)")
    p.add_argument("--price-usd", type=positive, help="the runner's dry-run price of the next take (default: the rates here)")
    p.add_argument("--cap-and-spend-only", action="store_true",
                   help="check the cap, the spend and the take count only; the take is not priced (the desk's "
                        "first stage, before the runner's dry run gives the price)")
    add_shape(p)
    p.add_argument("--prompt")
    p.add_argument("--assets", help="comma-separated assets the shot uses")
    p.add_argument("--cap-takes", type=int, default=CAP_TAKES)
    p.add_argument("--model", help="default: the route's own")
    p.set_defaults(fn=cmd_check)
    return ap


def panel_refusal(a) -> str | None:
    """Inside the desk's Claude panel (FILM_DESK_PANEL present, any value) the director's acts are refused: a
    verdict (WIN, FAIL, --verdict, --passed, log judge) and anything that sets or raises a spend cap (log cap, check
    --cap-usd, check --cap-takes above the default). Reads, pricing and logging a pending take stay allowed."""
    if "FILM_DESK_PANEL" not in os.environ or a.cmd not in ("log", "check"):
        return None
    if a.cmd == "check":
        if a.cap_usd is not None:
            return f"setting the dollar cap for job {a.job} (--cap-usd)"
        if a.cap_takes > CAP_TAKES:
            return f"raising the take cap for job {a.job} to {a.cap_takes}"
        return None
    if a.log_cmd == "judge":
        return f"recording a verdict for take {a.take} of job {a.job}"
    if a.log_cmd == "cap":
        return f"setting the dollar cap for job {a.job}"
    if a.log_cmd == "add" and (a.win or a.fail or a.verdict or a.passed):
        return f"recording a verdict with a take of job {a.job} (--win, --fail, --verdict or --passed)"
    return None


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = parser().parse_args(argv)
    refusal = panel_refusal(a)
    if refusal:
        print(f"error: that is the director's to do on the desk: {refusal}", file=sys.stderr)
        return 3
    try:
        return a.fn(a)
    except UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
