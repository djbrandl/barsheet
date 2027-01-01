"""What a take sends, its gate, its record and its cost."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from film_production.core import assistants, base, cut, cuts, files as files_, idents, requests_store, shelf, versions
from film_production.core import rows as rows_
from film_production.ledger.find import KEEP_MARKS, add_note, check_date, find_take, job_grade, new_version, norm_v, resolve_scope, scope_owner, shots_made
from film_production.ledger.scenes import not_over_kept, plan_track, previs_inputs, things, use_plan
from film_production.ledger.shotlist import sibling
from film_production.ledger.state import _sha_now, carry_of, missing_before, same_failure_notices_job
from film_production.ledger.store import (
    Ledger, _plans_in, abs_path, current, id_owners, library_of, naming, need_file, need_version, no_model, oid, pick_film, route_target, slot, store_path)
from film_production.ledger.texts import _beats_come, _script_use, check_turn_file, in_world, prompt_brought_in, save_or_drop
from film_production.ledger.words import (
    LEDGER, LedgerError, OWN, ROOT, SYMPTOMS, UserError, facts, file_sha1, ledger_lock, money, now, num, posix, refusal, the_tool, writer)


def job_scene(data, job: dict) -> dict:
    return next(sc for c, o, sc in id_owners(data, job["id"]) if c == "job" and o is job)


def outside_prompt(L: Ledger, job: dict) -> str | None:
    """Why the job's current prompt is not read, shown or sent: a world that came as an archive can name any file of this
    PC. None: it lies in the world, or there is none."""
    cur = current(slot("job", job, "prompt"))
    return None if cur is None or in_world(L, cur["path"]) else \
        f"The prompt of {job['id']} lies outside this world. Write a new version."


review_flags = sibling("review_flags")
ARCHIVED = "This take is archived."  # why nothing of it is started, said by every way to start one
ARCHIVED_FIRST = f"{ARCHIVED} Unarchive it first."  # why it gets no video, no rehearsal and no verdict


def own_made(L: Ledger, job: dict) -> dict:
    """What is known of a take that is the director's own file: the shots it stands for, and that nothing of the job made it."""
    return {"prompt": None, "refs": [], "guide_sha1": None, "duration_s": None, "segments": [], "shots": shots_made(L, job), "own": True}


def add_take(job: dict, f: Path, L: Ledger, usd=None, request_id=None, date=None, verdict="pending",
             note=None, t=None, route=None) -> tuple[dict, list[dict]]:
    """Append take N+1 with its file facts; a picked one supersedes as in cut.decide(). route: the one its run was sent
    over, when the caller knows it. A paid take is made with what its run's record says was sent, and with nothing known
    when there is none: the job may have changed since. One request is one take, whether or not the caller knew its id.
    Returns (take, superseded)."""
    sha, size, _ = facts(f)
    n = cut.last_n(job) + 1
    r = requests_store.of_take(L.dir / "jobs" / job["id"], f, request_id)
    if r and r.id:
        request_id, route = r.id, r.route
    if dup := cut.take_of_request(job, request_id):
        raise UserError(f"request {request_id} is already version {dup['n']} of {job['id']}")
    if r:
        requests_store.step(r.state, "register")
    rec = r.record if r else {}
    was = rec["sent"] if isinstance(rec.get("sent"), dict) else {}
    now_ = None if rec and job.get("target") == "h3" else job.get("target")  # a paid run's take is never a local one
    target = (route_target(route) if route else None) or was.get("target") or now_
    grade, mw = (None, made_with(L, job, f)) if target == "h3" else (None, own_made(L, job)) if target == OWN else sent_of(rec, L, job)
    take = {"n": n, "path": store_path(L, f), "usd": usd, "date": date or now(), "request_id": request_id,
            "verdict": "pending", "notes": [], "sha1": sha, "bytes": size, "grade": grade or job_grade(job),
            "target": target, "made_with": mw}
    job["takes"].append(take)
    sup = cut.decide(L.data, job_scene(L.data, job), job, take, verdict) if verdict != "pending" else []
    if verdict == "approved":  # used in the film: a run like any other
        job.pop("rehearses", None)
    if note:  # a decided take's note is the director's verdict note; a pending take's is the registrar's
        add_note(take, note, t, "director" if verdict != "pending" else writer(), date)
    if r and target not in ("h3", OWN) and mw is None:
        add_note(take, "what this version was made with is not known: its run could not keep it", None, writer(), date)
    return take, sup


def lint_fact(lint) -> str:
    if not lint:
        return "prompt lint: not run on this route"
    if lint.get("ok"):
        return "prompt lint: pass"
    return f"prompt lint: {len(lint.get('failures') or [])} finding(s), gone on with: {lint.get('override')}"


def job_ledger(job_dir: Path) -> tuple[Ledger | None, dict | None, dict | None]:
    """(ledger, job, scene) for a runner's job folder: the ledger is the first production.json above it, the job id is
    the folder's name. (None, None, None) without a ledger; (L, None, None) when the ledger has no such job."""
    proj = next((d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file()), None)
    if proj is None:
        return None, None, None
    bare = proj.parent.resolve() == (ROOT / "projects").resolve()  # typed as a bare name in suggested commands
    L = Ledger(proj.name if bare else str(proj)).load()
    hit = next(((o, sc) for c, o, sc in id_owners(L.data, job_dir.name) if c == "job"), (None, None))
    return L, hit[0], hit[1]


SEND_CANNOT_KNOW = [
    "whether the director looked at each file this sends",
    "a change made by editing production.json or its log by hand",
    "whether a file job.json sends has changed when it is not in the project library (it has no registered "
    "sha1; `registered_sha1` is null and `changed` is null)",
    "files a runner sends beyond job.json's inputs, the take's clip and its library references",
    "a file changed and changed back to the same bytes (only the sha1 is compared)",
]


def send_facts(L: Ledger, sc: dict, job: dict) -> dict:
    """What a start of this job would send, as facts; read-only. The shape: ledger-commands.md (`fp sends`).
    problems: plain sentences, each one a reason the run cannot be made (a file that is gone, no prompt). notices: what
    is missing before it (missing_before), what a hand-written job.json leaves out, and what changed since the job last
    ran, or since its prompt in use was written. They stop nothing. package_drift: the generated package no longer
    matches the job; the desk writes it again before a run, and a run by hand stops on it (run_gate)."""
    jid, sid, data = job["id"], sc["id"], L.data
    log = data.get("log") or []
    cur = current(slot("job", job, "prompt"))
    problems: list[str] = []
    notices: list[str] = missing_before(L, sc, job)
    jf = L.dir / "jobs" / jid / "job.json"  # a Seedance job's inputs: what seedance_* uploads
    try:
        spec = json.loads(jf.read_text(encoding="utf-8")) if jf.is_file() else {}
        ji = spec.get("inputs")
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        spec, ji = {}, None
        problems.append(f"jobs/{jid}/job.json does not parse: what the run sends cannot be read")
    if job.get("archived"):
        problems.insert(0, ARCHIVED)
    ji = ji if isinstance(ji, dict) else None
    prompt = None
    at, since = None, {"date": None, "what": None}  # the log entry changes are counted from
    if cur is None:
        problems.append(f"take {jid} has no prompt yet")
    else:
        marks = tuple([f"{jid} prompt {cur['v']} {x}" for x in ("registered", "approved", "kept", "in use")]
                      + [f"adopt {jid} prompt {cur['v']} "])
        runs = tuple(f"take {jid}/{t.get('n')} added" for t in job["takes"]
                     if isinstance(t, dict) and not (t.get("made_with") or {}).get("own"))  # the director's own file sent nothing
        at = next((i for i in range(len(log) - 1, -1, -1)
                   if str(log[i].get("event", "")).startswith(marks + runs)), None)
        if at is not None:
            event = str(log[at].get("event"))
            since = {"date": log[at].get("date"),
                     "what": f"version {event.split('/', 1)[1].split()[0]}" if event.startswith("take ") else
                     f"prompt {cur['v']} was written"}
        at_, x, path = files_.named(L.dir, cur["path"]), cur, cur["path"]
        named = (ji or {}).get("prompt_file") if job.get("target") != "h3" else None
        if isinstance(named, str) and named and (other := files_.named(L.dir, named, jf.parent)).file != at_.file:
            at_ = other  # the run sends the file job.json names, whichever version is in use
            path = at_.stored if isinstance(at_, files_.WorldPath) else at_.file.name
            x = next((x for x in job["prompt"]["versions"] if isinstance(x, dict) and isinstance(x.get("path"), str)
                      and files_.named(L.dir, x["path"]).file == at_.file), {})
            notices.append(f"the take's inputs name {'prompt ' + str(x.get('v')) if x else path}: the run sends that, not "
                           f"{cur.get('v')}, the one in use")
        outside = outside_prompt(L, job) or (None if isinstance(at_, files_.WorldPath) else
                                             f"jobs/{jid}/job.json names a prompt outside this world: name one inside it")
        sha, size, exists = (None, None, at_.file.is_file()) if outside else _sha_now(at_.file)
        said = x.get("v") or path
        prompt = {"path": path, "v": x.get("v"), "kept": x.get("verdict") in KEEP_MARKS,
                  "registered_sha1": x.get("sha1"), "sha1_now": sha, "bytes": size, "exists": exists,
                  "matches_registered": (sha == x.get("sha1")) if sha and x.get("sha1") else None}
        sends = None  # the words that go out, once they were read
        if outside:
            problems.append(outside)
        elif not exists:
            problems.append(f"prompt {said} of take {jid} is missing on disk: {path}. Write a new version")
        elif not (sends := files_.words(at_, L.data)).strip():
            problems.append(f"prompt {said} of take {jid} is empty")
        elif idents.left_open(sends.decode("utf-8", "replace")):
            problems.append(f"prompt {said} of take {jid} speaks of somebody who is not in this world any more ({idents.left_open(sends.decode('utf-8', 'replace'))}). "
                            "Write their name in it")
        elif x.get("sha1") and sha != x["sha1"]:
            notices.append(f"the prompt's file was edited after it was saved as {said}: the run sends the edited words")

    def later(prefixes) -> list[dict]:
        """Log entries after `at`, in order (the log is append-only; same-second entries keep their order)."""
        return [] if at is None else [e for e in log[at + 1:] if str(e.get("event", "")).startswith(prefixes)]

    left = []  # what a job.json written by hand does not send
    listed = {name: x for name, x in files_.job_files(L.dir, jf.parent, ji or {}).items() if name != "prompt"}  # job.json's own
    by_hand = {x.file for x in listed.values()} \
        if ji is not None and job.get("target") != "h3" and not spec.get("written_by") else None

    def leaves_out(path) -> bool:
        return by_hand is not None and files_.real(abs_path(L, path or "")) not in by_hand

    files = []
    lib = {x["id"]: shelf.flat(x) for x in library_of(data)}
    clip = job.get("clip") or {}
    guide = clip.get("path") or (job.get("inputs") or {}).get("video")
    if guide and leaves_out(guide):
        left.append("the guide clip")
    elif guide:
        sha, size, exists = _sha_now(abs_path(L, guide))
        reg = clip.get("sha1") if clip.get("path") == guide else None
        files.append({"role": "guide", "ref": None, "path": guide, "bytes": size, "exists": exists,
                      "registered_sha1": reg, "sha1_now": sha,
                      "changed": (sha != reg) if exists and reg else (None if exists else True),
                      # a job with a prompt version refuses a new clip (it must be a new job)
                      "changed_since": False if at is not None else None})
    if ref := carry_of(sc, job):
        t = cut.take_ref(data, ref) or {}
        sha, size, exists = _sha_now(abs_path(L, t["path"])) if t.get("path") else (None, None, False)
        render, says = load_targets().h3_render, None
        if exists:
            try:
                says = load_targets().carried_said(f"version {ref.split('/')[1]} of {ref.split('/')[0]}", render.tail_of(abs_path(L, t["path"]))["sound"])
            except render.Refused:
                pass  # the package says why
        files.append({"role": "opening", "ref": None, "says": says,
                      "path": t.get("path"), "bytes": size, "exists": exists, "registered_sha1": t.get("sha1"), "sha1_now": sha,
                      "changed": (sha != t["sha1"]) if exists and t.get("sha1") else (None if exists else True), "changed_since": None})
        if prompt and sends:
            prompt["as_sent"] = render.carried_words(sends.decode("utf-8", "replace").strip())
    entries = [(r.get("ref"), r.get("role")) for r in job.get("refs") or []]
    if job.get("target") == "h3":
        entries += [(x.get("panel"), "panel") for x in (job.get("h3") or {}).get("segments") or []]
    for rid, role in entries:
        e = lib.get(rid)
        if e is None:
            files.append({"role": role, "ref": rid, "path": None, "bytes": None, "exists": False,
                          "registered_sha1": None, "sha1_now": None, "changed": True, "changed_since": None})
            problems.append(f"{role} {rid} is not in the project library: remove it from take {jid} or add the file")
            continue
        if leaves_out(e.get("path")):
            left.append(f"{role} {rid}")
            continue
        sha, size, exists = _sha_now(abs_path(L, e.get("path") or ""))
        hit = later((f"job {jid} ref {rid} ", f"job {jid} segment"))
        hit = [x for x in hit if f" {rid} " in f" {x.get('event')} ".replace(":", " ").replace(",", " ")
               .replace(".", " ")]
        item = {"role": role, "ref": rid, "path": e.get("path"), "bytes": size, "exists": exists,
                "registered_sha1": e.get("sha1"), "sha1_now": sha,
                "changed": (sha != e.get("sha1")) if exists else True,
                "changed_since": bool(hit) if at is not None else None}
        files.append(item)
        if not exists:
            problems.append(f"{role} {rid} is missing on disk: {e.get('path')}")
        elif item["changed"]:
            notices.append(f"{role} {rid}: the file {e.get('path')} changed since it was added to the library")
        elif hit:
            notices.append(f"{role} {rid} was added or changed since {since['what']}")
    if left:
        notices.append(f"the take's inputs were written by hand and leave out {', '.join(left)}: the run does not send "
                       f"{'it' if len(left) == 1 else 'them'}")
    by_path = {}
    for x in lib.values():
        try:
            by_path[files_.real(abs_path(L, shelf.path(x) or ""))] = shelf.flat(x)
        except OSError:
            pass
    sent = {files_.real(abs_path(L, x["path"])) for x in files if x.get("path")}
    for name, x in listed.items():
        if x.file in sent:
            continue
        sent.add(x.file)
        e, role = by_path.get(x.file), name.split(" ")[0]
        sha, size, exists = _sha_now(x.file)
        reg = e.get("sha1") if e else None
        item = {"role": role, "ref": e["id"] if e else None, "path": x.stored, "bytes": size, "exists": exists,
                "registered_sha1": reg, "sha1_now": sha,
                "changed": (sha != reg) if exists and reg else (None if exists else True), "changed_since": None}
        files.append(item)
        if not exists:
            problems.append(f"job.json sends {item['path']}, which is missing on disk")
        elif item["changed"]:
            notices.append(f"{role} {e['id']}: the file {item['path']} changed since it was added to the library")
    for f in files:
        if f["role"] == "guide" and f["exists"] is False:
            problems.append(f"the guide video {f['path']} is missing on disk")
        elif f["role"] == "guide" and f["changed"]:
            notices.append(f"the guide video {f['path']} changed since the take was made")
    gone = [e for e in later((f"job {jid} ref ", f"job {jid} refs cleared", f"job {jid} segments cleared"))
            if "removed" in str(e.get("event")) or "cleared" in str(e.get("event"))]
    if gone:
        notices.append(f"a reference was removed since {since['what']}")
    mine = (cur or {}).get("for")  # a prompt is written for one model, and each model has its own
    if mine and mine != job.get("target"):
        notices.append(f"prompt {cur['v']} was written for {load_targets().TARGETS.get(mine, {}).get('label', mine)}")
    moved = []  # the job's target, length and H3 settings (its h3 block, segments included)
    for e in later((f"job {jid} set: ", f"job {jid} updated ", f"job {jid} segment ")):
        text = str(e.get("event"))
        parts = text.split("set: ", 1)[1].split("; ") if "set: " in text else []
        what = [name for name, pre in (("target", "target "), ("length", "duration "), ("H3 settings", "h3 "))
                if any(p.startswith(pre) for p in parts)]
        if text.startswith(f"job {jid} segment "):
            what.append("H3 settings")
        moved += [x for x in what if x != "target" or not mine]
    if moved:
        notices.append(f"the {' and '.join(dict.fromkeys(moved))} changed since {since['what']}")
    sent_by = {"refs": "references", "target": "target", "duration_s": "length", "route": "route", "quality": "quality", "h3": "H3 settings",
               "shots": "shots", "clip": "clip", "inputs": "inputs"}  # a revert is known by what it changed, not its words
    back = [sent_by[c["path"][4]] for e in ([] if at is None else log[at + 1:]) if e.get("reverts")
            for c in e.get("changes") or [] if c["path"][:4] == ["scenes", sid, "jobs", jid] and c["path"][4:5]
            and c["path"][4] in sent_by]
    if back:
        notices.append(f"the {' and '.join(dict.fromkeys(back))} went back to an earlier state since {since['what']}")
    try:
        drift = package_drift(L, sc, job)
    except UserError as e:
        drift = None
        problems.append(f"the package of take {jid} could not be compiled ({e})")
    return {"job": jid, "scene": sid, "target": job.get("target"), "route": job.get("route"),
            "grade": job_grade(job), "duration_s": job.get("duration_s"), "prompt": prompt, "since": since,
            "files": files, "package_drift": drift, "problems": problems, "notices": notices, "cannot_know": SEND_CANNOT_KNOW}


def cmd_sends(a):
    L = Ledger(a.project).load()
    kind_type, job, sc = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a take")
    f = send_facts(L, sc, job)
    if a.json:
        print(json.dumps(f, indent=2, ensure_ascii=False))
        return 0
    pr = f["prompt"]
    print(f"take {f['job']} ({f['scene']}): {f['grade']}, target {f['target']}, route {f['route']}, "
          f"{num(f['duration_s'] or 0)} s")
    print("prompt: " + ("none" if pr is None else
                        f"{pr['v'] or 'the file'}{' kept' if pr['kept'] else ''} {pr['path']}, file "
                        + {True: "matches", False: "DIFFERS", None: "not checked"}[pr["matches_registered"]]
                        ))
    for x in f["files"]:
        print(f"  {x['role']:<9} {x['ref'] or '-':<5} {x['path']}  {x['bytes'] if x['bytes'] is not None else '?'} "
              f"bytes" + ("  CHANGED" if x["changed"] else "") + ("  new since the last run or prompt" if x["changed_since"] else ""))
    if f["package_drift"] is not None:
        print("package: " + ("matches the compile" if not f["package_drift"] else
                             "differs: " + ", ".join(f["package_drift"][:6])))
    for p_ in f["problems"]:
        print(f"problem: {p_}")
    for n_ in f["notices"]:
        print(f"notice: {n_}")
    print(f"sends: {len(f['files'])} file(s), {len(f['problems'])} problem(s)")
    return 0


def run_gate(job_dir, strict: bool = False) -> tuple[bool, str]:
    """Runner preflight for --go: (may it start, one line). A run does not start when send_facts finds a problem, or
    when the generated package no longer matches the job (it would send what the job was). What is missing or changed is
    listed in the line and stops nothing. The grade and the approvals are not read. strict=True makes a folder with no
    ledger, or a job the ledger does not list, fail closed. Never raises."""
    try:
        job_dir = Path(job_dir).resolve()
        L, job, sc = job_ledger(job_dir)
        if L is None:
            return (False, f"ledger: no {LEDGER} above {posix(job_dir)}; strict gate refused") if strict else (
                True, f"ledger: no {LEDGER} above {posix(job_dir)}; nothing to check"
            )
        if job is None:
            if strict:
                return False, f"ledger: {L.data.get('project')} has no registered take {job_dir.name}; strict gate refused"
            return True, (f"ledger: {L.data.get('project')} has no take {job_dir.name}; nothing to check, and a video will "
                          f"not be registered")
        jid, grade, s = job["id"], job_grade(job), send_facts(L, sc, job)
        problems, notes = list(s["problems"]), s["notices"]
        if s["package_drift"]:
            problems.append(f"jobs/{jid}/package.json differs from what the take compiles to now "
                            f"({', '.join(s['package_drift'][:6])}): fp package {L.cli} {jid} --write")
        if problems:
            more = f" ({len(problems) - 1} more: fp sends {L.cli} {jid})" if len(problems) > 1 else ""
            return False, f"ledger: take {jid} cannot run: {problems[0]}{more}"
        return True, f"ledger: take {jid} is a {grade}" + (f"; notices: {' | '.join(notes)}" if notes else "")
    except (UserError, LedgerError, OSError) as e:
        return False, f"ledger: {e}; --go waits until the ledger reads"
    except Exception:  # an entry with a shape no command writes
        return False, f"ledger: the entry of take {Path(job_dir).name} does not read; --go waits until it does"


def named_in(world: Path, f: Path) -> dict[str, str]:
    """{id: name} of who and what a prompt's file speaks of, as they are called now, and {scene/line: its words} of the lines it has said; {} when its words
    are as they stand."""
    try:
        raw = f.read_bytes()
    except OSError:
        return {}
    ids, said = idents.ids_in(raw), idents.said_in(raw)
    names, lines = idents.world_names(world) if ids else {}, idents.world_lines(world) if said else {}
    return {**{i: names[i]["name"] for i in ids if i in names}, **{k: lines[k]["text"] for k in said if k in lines}}


def digest(x) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def run_mark(job_dir: Path, route: str, spec: dict, files: dict[str, tuple[Path, str | None]]) -> dict[str, str]:
    """Everything a paid run of job.json `spec` sends, as {what it is: a hash}. files: {"prompt", "image 1", ...: (the
    file, its sha1)}. The desk gives it to the page with what it shows, the press sends it back, and the runner, handed
    it with the price, sends only what it marks."""
    proj = next(d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file())
    inp = spec["inputs"] if isinstance(spec.get("inputs"), dict) else {}
    lists = {"prompt_file", "reference_images", "reference_videos", "reference_audios"}
    settings = [route, {k: v for k, v in inp.items() if k not in lists}, {k: spec[k] for k in ("model", "version") if k in spec}]
    rel = lambda f: x.stored if isinstance(x := files_.named(proj, f), files_.WorldPath) else f.name  # noqa: E731
    called = named_in(proj, files["prompt"][0])
    return {"the prompt": str(files["prompt"][1]), "the run's settings": digest(settings),
            **({"the names and lines in the prompt": digest(called)} if called else {}),
            **{f"{name}, {rel(f)}": str(sha) for name, (f, sha) in files.items() if name != "prompt"}}


def job_json_files(jdir: Path, spec: dict) -> dict[str, Path]:
    """The files a job.json sends, by the names of run_mark."""
    return {name: x.file for name, x in files_.job_files(base.world_of(jdir) or jdir, jdir, spec["inputs"]).items()}


def sent_facts(L: Ledger, job: dict, spec: dict, files: dict[str, tuple[Path, str | None]],
               package: bytes | None = None) -> dict:
    """What a run of job.json `spec` sends, as a take remembers it (package_facts); files: as run_mark, each with the
    sha1 of the bytes sent. The package.json next to it names the references only where it holds this same job.json."""
    prompt, sent = files["prompt"], [x for name, x in files.items() if name != "prompt"]
    sha, base = dict(sent), {"package_sha1": None, "compiled": None}
    hand = spec.get("written_by") != load_targets().WRITTEN_BY
    try:
        pkg = json.loads(package.decode("utf-8")) if package and not hand else {}
        pkg = pkg if pkg.get("job_json", {}).get("spec") == spec else {}
    except (ValueError, TypeError, AttributeError):
        pkg = {}
    part = pkg.get("prompt") or {}
    v = next((x.get("v") for x in reversed((job.get("prompt") or {}).get("versions") or [])
              if abs_path(L, x["path"]).resolve() == prompt[0] and x.get("sha1") in (None, prompt[1])), None)
    if v is None:
        v = part.get("v") if part.get("sha1") == prompt[1] else store_path(L, prompt[0])
    if pkg:
        base = {"package_sha1": hashlib.sha1(package).hexdigest(), "compiled": pkg.get("compiled")}
        refs = [{"id": r.get("id"), "sha1": sha.get(abs_path(L, r["path"]).resolve(), r.get("sha1")), "role": r.get("role")}
                for r in pkg.get("refs") or []]
        guide = abs_path(L, pkg["guide"]["path"]).resolve() if pkg.get("guide") else None
    else:
        library = {abs_path(L, shelf.path(e)).resolve(): e["id"] for e in library_of(L.data) if shelf.path(e)}
        roles: dict[str, list] = {}  # one picture may be sent in two
        for r in job.get("refs") or []:
            roles.setdefault(r.get("ref"), []).append(r.get("role"))
        clip = (job.get("clip") or {}).get("path") or (job.get("inputs") or {}).get("video")
        clip = abs_path(L, clip).resolve() if clip else None
        guide = clip if clip in sha else next((f for name, (f, _) in files.items() if name.startswith("video ")), None)
        ids = [(library.get(f) or store_path(L, f), h) for f, h in sent if f != clip]
        refs = [{"id": i, "sha1": h, "role": (x.pop(0) if len(x) > 1 else x[0]) if (x := roles.get(i)) else None} for i, h in ids]
    called = named_in(L.dir, prompt[0])
    return {**base, "prompt": {"v": v, "sha1": prompt[1]}, **({"names": called} if called else {}), "refs": refs, "guide_sha1": sha.get(guide),
            "duration_s": spec["inputs"].get("duration"), "resolution": spec["inputs"].get("resolution"),
            "draft": bool(spec["inputs"].get("draft")), "settings": versions.settings_of_inputs(spec["inputs"]), "segments": [], "sent": "hand" if hand else "job",
            "shots": shots_made(L, job)}


def sent_record(job_dir, spec: dict, files: dict, package: bytes | None) -> dict | None:
    """Runner hook, before anything is sent: what take_N.json keeps of it, beside the request's id, for whoever registers
    the take, whenever that is. None: it could not be told. Never raises."""
    try:
        L, job, _ = job_ledger(Path(job_dir).resolve())
        return {"grade": job_grade(job), "target": job.get("target"),
                "made_with": sent_facts(L, job, spec, files, package)} if job else None
    except Exception:  # a record is no reason to stop a run
        return None


# the paid requests of a job's folder: core/requests_store.py
send_lock, sending = requests_store.send_lock, requests_store.sending
clear_unanswered, answer_request, which_open = requests_store.clear, requests_store.find, requests_store.which_open


def open_request(r: requests_store.PaidRequest) -> dict:
    """An open request as a page gets it; request_id: the provider's id, when its run saw one."""
    return {"take": r.take, "said": r.said, "running": r.state == requests_store.ASKED,
            "unread": "held" if r.state == requests_store.WHOSE else r.unread, "request_id": r.seen_id}


def unanswered(jdir: Path) -> list[dict]:
    """The paid requests of a job folder that are open here."""
    return [open_request(r) for r in requests_store.open_of(jdir)]


def request_held(jdir: Path, rid: str) -> str | None:
    """Where the world of this job folder has the provider's request `rid` already, in words: a take, or a run's record.
    Raises when it is in none of them and one cannot be opened now."""
    L = job_ledger(jdir)[0]
    if L is None:
        return None
    for jb in (jb for sc in L.data["scenes"] for jb in sc["jobs"]):
        if t := cut.take_of_request(jb, rid):
            return f"request {rid} is already version {t['n']} of {jb['id']}"
    r = requests_store.by_id(requests_store.of_world(L.dir, away={}), rid)
    return f"request {rid} is already the one in {r.file.name} of {r.folder.name}" if r else None


def sent_of(rec: dict, L: Ledger | None = None, job: dict | None = None) -> tuple[str | None, dict | None]:
    """(the job's grade when it was sent, what the take was made with) as a run's record holds them; (None, None): none.
    With L, a record written while the ledger did not read (`unread`: the run's bare facts) is told now."""
    s = rec["sent"] if isinstance(rec.get("sent"), dict) else {}
    mw, bare = s.get("made_with"), s.get("unread")
    if mw is None and L and job and isinstance(bare, dict):
        try:
            jdir, package = L.dir / "jobs" / job["id"], bare.get("package")
            mw = sent_facts(L, job, bare["spec"], {k: ((jdir / f).resolve(), sha) for k, (f, sha) in bare["files"].items()},
                            package.encode("utf-8") if package else None)
        except (KeyError, TypeError, ValueError, AttributeError):  # not a shape the runner writes
            mw = None
    if not (isinstance(mw, dict) and isinstance(mw.get("prompt"), dict) and mw.get("sent") in ("hand", "job")
            and all(isinstance(mw.get(k), list) and all(isinstance(x, dict) for x in mw[k]) for k in ("refs", "segments"))):
        return None, None
    return s.get("grade"), naming.sent_then(L, job, mw) if L and job else mw


def sends_now(L: Ledger, job: dict, pkg: dict) -> dict | None:
    """What a run of the job would send now, to hold a take against: its compile's facts, or a hand-written job.json's
    own, which is what is sent then. None: that file does not read."""
    if (pkg.get("job_json") or {}).get("by") != "hand":
        return package_facts(pkg)
    jdir = L.dir / "jobs" / job["id"]
    try:
        spec = json.loads((jdir / "job.json").read_text(encoding="utf-8"))
        return sent_facts(L, job, spec, {k: (f, file_sha1(f) if f.is_file() else None)
                                         for k, f in job_json_files(jdir, spec).items()})
    except (OSError, ValueError, TypeError, KeyError, AttributeError, UserError):
        return None


def comparable(mw: dict, now_: dict | None) -> bool:
    """A take whose record is of the job's own fields says nothing of what a hand-written job.json sent."""
    return bool(now_) and (now_.get("sent") != "hand" or bool(mw.get("sent")))


def record_take(job_dir, take_path, *, usd, request_id, route, lint=None, error=None) -> str:
    """Runner hook: register a downloaded take, or a failed paid request's record, as a pending take of the job named
    by its folder, in the ledger found above that folder. Never raises: a ledger problem must not lose a paid take;
    the returned line says what happened. A request id already in the job's takes is not added twice."""
    try:
        job_dir = Path(job_dir).resolve()
        proj = next((d for d in (job_dir, *job_dir.parents) if (d / LEDGER).is_file()), None)
        if proj is None:
            return f"ledger: no {LEDGER} above {posix(job_dir)}; version not registered"
        with ledger_lock(proj):
            return _record_take(job_dir, Path(take_path).resolve(), usd, request_id, route, lint, error)
    except (UserError, LedgerError, OSError) as e:
        return f"ledger: {e}; version not registered"
    except Exception:  # an entry with a shape no command writes
        return f"ledger: the entry of take {Path(job_dir).name} does not read; version not registered"


def _record_take(job_dir: Path, f: Path, usd, request_id, route, lint, error) -> str:
    """record_take's body, under the ledger lock."""
    L, job, _ = job_ledger(job_dir)
    if L is None:
        return f"ledger: no {LEDGER} above {posix(job_dir)}; version not registered"
    if job is None:
        return (f"ledger: {L.data.get('project')} has no take {job_dir.name}; version not registered (register it: "
                f"fp job {L.cli} <sid> add {job_dir.name} ..., then fp take {L.cli} {job_dir.name} add {posix(f)})")
    try:
        take, _ = add_take(job, f, L, usd=usd, request_id=request_id, route=route)
    except UserError as e:
        return f"ledger: {e}; nothing added"
    note = f"runner {route}, request {request_id}"
    if usd is not None:
        note += f"; usd {money(usd)} is the runner's price estimate"
    note += f"; {lint_fact(lint)}"
    if error:
        note += (f"; FAILED at the provider: {error}; no video; billing not confirmed: check the dashboard, then "
                 f"fp take {L.cli} {job['id']} {take['n']} price --usd X")
    add_note(take, note, None, writer())
    L.save(f"take {job['id']}/{take['n']} added by the {route} runner (pending): {take['path']} {money(usd)}"
           + (" FAILED" if error else ""))
    return f"ledger: version {job['id']}/{take['n']} registered (pending) {money(usd)} in {L.data.get('project')}"


def answered_by(L: Ledger, job: dict, request_id: str | None, n: int | None) -> float | None:
    """`take add --request-id` of a paid request that got no answer: the id closes it, so the money counts once and the take
    is made with what that request sent. Returns its price; None: this id belongs to no open request."""
    jdir = L.dir / "jobs" / job["id"]
    if n is not None and not request_id:
        raise UserError("--asked goes with --request-id: the id of the request that version N asked for")
    if not request_id or request_held(jdir, request_id):  # add_take refuses it, or has its record
        return None
    try:
        n = which_open(jdir, n)
        r = answer_request(jdir, n, request_id) if n is not None else None
    except OSError:
        raise UserError("the paid requests of this take could not be read; the video was not added")
    if n is not None and not r:
        raise UserError(f"the request of version {n} is not open any more; look again")
    return r.usd if r else None


def _paid_for(L: Ledger, job: dict, given: list[str], request_id: str | None) -> bool:
    """Whether a video given to `take add` is what a request of the job was asked for: that one comes in, whatever became of the job."""
    jdir = L.dir / "jobs" / job["id"]
    return bool(given and requests_store.of_take(jdir, abs_path(L, given[0]), request_id) or request_id and requests_store.open_of(jdir))


def cmd_take(a):
    L = Ledger(a.project).load()
    kind_type, job, _ = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a take")
    args = a.args
    if a.t is not None and not a.note:
        raise UserError("--t anchors a --note; give the note too")
    symptoms = take_symptoms(a.symptom)
    rejecting = (args[0] == "add" and a.verdict == "rejected") or (len(args) == 2 and args[1] == "reject")
    check_symptoms(symptoms, "rejected" if rejecting else None, f"fp take {L.cli} {job['id']} N reject --symptom K")
    if job.get("archived") and (a.verdict == "approved" or args[1:] == ["approve"] or args[0] == "add" and not _paid_for(L, job, args[1:], a.request_id)):
        raise refusal(ARCHIVED_FIRST)
    if args[0] == "add":
        if len(args) != 2:
            raise UserError("fp take <p> <jid> add <path> [--usd X] [--request-id ID [--asked N]] [--note ... [--t SEC]] "
                            "[--date ISO] [--verdict approved|rejected|pending]")
        if a.usd is not None and a.usd < 0:
            raise UserError("--usd must be >= 0")
        check_date(a.date)
        verdict = a.verdict or "pending"
        f = no_model(need_file(L, args[1]))
        known = answered_by(L, job, a.request_id, a.asked)
        a.usd = known if a.usd is None else a.usd
        take, sup = add_take(job, f, L, a.usd, a.request_id, a.date, verdict, a.note, a.t)
        if symptoms:
            take["symptoms"] = symptoms
        n = take["n"]
        tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
        tail += f"; symptoms {', '.join(symptoms)}" if symptoms else ""
        L.save(f"take {job['id']}/{n} added ({verdict}): {take['path']} {money(a.usd)}"
               + (f" ({a.note})" if a.note else "") + tail)
        print(f"version {job['id']}/{n} registered ({verdict}{tail.replace('superseded take', 'superseded version')}) {money(a.usd)}: {take['path']}")
        return 0
    if len(args) == 2 and args[1] == "price":  # a failed run's billing confirmed later, from the dashboard
        if a.usd is None or a.usd < 0:
            raise UserError("fp take <p> <jid> <N> price --usd X (X >= 0) [--note ...]")
        if a.request_id is not None or a.date or a.verdict or a.t is not None:
            raise UserError("take price takes --usd and --note only")
        take = find_take(job, args[0])
        was = take.get("usd")
        take["usd"] = a.usd
        if a.note:
            add_note(take, a.note, None, writer())
        L.save(f"take {job['id']}/{take['n']} price {money(a.usd)} (was {money(was)})"
               + (f": {a.note}" if a.note else ""))
        print(f"version {job['id']}/{take['n']} price {money(a.usd)} (was {money(was)})")
        return 0
    if len(args) == 2 and args[1] == "name":
        if a.name is None:
            raise UserError("fp take <p> <jid> <N> name --name \"...\"")
        take = find_take(job, args[0])
        take["name"] = a.name.strip() or None
        L.save(f"take {job['id']}/{take['n']} named {take['name'] or '-'}")
        print(f"version {job['id']}/{take['n']} named {take['name'] or '-'}")
        return 0
    if len(args) == 2 and args[1] == "remove":
        return things.remove_take(the_tool(), L, job_scene(L.data, job), job, find_take(job, args[0]))
    if len(args) == 2 and args[1] == "draft":
        return _draft_take(L, a, job, find_take(job, args[0]))
    if len(args) != 2 or args[1] not in ("approve", "reject"):
        raise UserError("fp take <p> <jid> <N> approve|reject [--note ...] [--t SEC]   |   <N> draft   |   <N> price --usd X   |   <N> remove")
    if a.usd is not None or a.request_id is not None or a.date or a.verdict:
        raise UserError("--usd, --request-id, --date and --verdict apply to take add")
    take = find_take(job, args[0])
    verdict = "approved" if args[1] == "approve" else "rejected"
    sup = cut.decide(L.data, job_scene(L.data, job), job, take, verdict)
    if verdict == "approved" and job.pop("rehearses", None):  # used in the film after all: a run like any other
        print(f"take {job['id']} is one of the film's takes now, no rehearsal")
    if symptoms:  # symptoms belong to the take's current rejection: a new verdict replaces or clears them
        take["symptoms"] = symptoms
    else:
        take.pop("symptoms", None)
    if a.note:
        add_note(take, a.note, a.t, "director")
    if verdict == "rejected":  # approved, its flags stay open: nothing they name was addressed
        review_flags.close(L.data, f"take:{job['id']}/{take['n']}", "the version was rejected", [take.get("path") or ""])
    tail = f"; superseded take {', '.join(str(x['n']) for x in sup)}" if sup else ""
    tail += f"; symptoms {', '.join(symptoms)}" if symptoms else ""
    L.save(f"take {job['id']}/{take['n']} {verdict}" + (f": {a.note}" if a.note else "") + tail)
    print(f"version {job['id']}/{take['n']} {verdict}{tail.replace('superseded take', 'superseded version')}")
    for x in same_failure_notices_job(job) if verdict == "rejected" else ():
        print(f"notice: {x}")


def _draft_take(L: Ledger, a, job: dict, take: dict) -> int:
    """fp take N draft: no word on it any more, neither final nor set aside. It leaves every cut, as one that is set aside does."""
    if a.usd is not None or a.request_id is not None or a.date or a.verdict or a.note or a.t is not None:
        raise UserError("take draft takes no options")
    n = take["n"]
    if cut.no_video(take):
        raise refusal(f"Version {n} has no video, so it cannot be a draft.")
    if take.get("verdict") in (None, "pending"):
        print(f"version {job['id']}/{n} is a draft already")
        return 0
    cut.decide(L.data, job_scene(L.data, job), job, take, "pending")
    take.pop("symptoms", None)
    L.save(f"take {job['id']}/{n} back to draft")
    print(f"version {job['id']}/{n} back to draft")
    return 0


def check_symptoms(symptoms, verdict: str | None, how: str | None = None) -> None:
    if symptoms and verdict != "rejected":
        raise refusal("Symptoms go with a rejection: they say why the version failed.", how)


def take_symptoms(given) -> list[str]:
    """--symptom as given (repeatable), each once, in the order given; unknown keys refused with the list."""
    keys = list(dict.fromkeys(given or []))
    unknown = [k for k in keys if k not in SYMPTOMS]
    if unknown:
        raise refusal(f"The symptom {', '.join(unknown)} is not one of: {', '.join(SYMPTOMS)}.")
    return keys


def cmd_cost(a):
    L = Ledger(a.project).load()
    if a.usd < 0:
        raise UserError("--usd must be >= 0")
    entry = {"date": now(), "usd": a.usd, "what": a.what}
    if a.route:
        entry["route"] = a.route
    if a.job:
        entry["job"] = a.job
    L.data["costs"].append(entry)
    L.save(f"cost {money(a.usd)}: {a.what}")
    print(f"cost {money(a.usd)} recorded: {a.what}")


def cmd_gate(a):
    """A world gate (method_proof, ...), or a film's finish gate: the film named by --film, else the only film."""
    L = Ledger(a.project).load()
    state = {"pass": "passed", "fail": "failed", "pending": "pending"}[a.state]
    gate = {"state": state, "date": now()}
    if a.evidence:
        gate["evidence"] = a.evidence
    if a.name == "finish":
        film = pick_film(L.data, a.film)
        c = cuts.in_use(cuts.start(film))
        c["finished"] = {**{k: v for k, v in (c["finished"] or {}).items() if k == "evidence"}, **gate}
        where = f" for film {film['id']}" if len(L.data.get("films") or []) > 1 else ""
    elif a.film is not None:
        raise refusal("Only the finish gate belongs to a film; the other gates are the world's.")
    else:
        L.data["gates"][a.name] = gate
        where = ""
    L.save(f"gate {a.name} {state}{where}" + (f": {a.evidence}" if a.evidence else ""))
    print(f"gate {a.name} {state}{where}")


def cmd_adopt(a):
    L = Ledger(a.project).load()
    kind_type, obj, _ = resolve_scope(L.data, a.scope)
    kind_type, obj = scope_owner(L.data, a, kind_type, obj, a.kind)
    sl = slot(kind_type, obj, a.kind)
    check_date(a.date)
    f = need_version(L, a.kind, a.path)
    check_turn_file(L, a.kind, f)
    not_over_kept(L, f)
    inputs, was, before = previs_inputs(L, a.kind, f), rows_.of(obj) if a.kind == "beats" else [], sl.get("current")
    entry = new_version(L, sl, f, note=a.note, v=norm_v(a.v) if a.v else None, date=a.date)
    copy = prompt_brought_in(L, obj, a.kind, entry)
    if inputs:
        entry["inputs"] = inputs
    events = []
    if a.verdict != "pending":
        entry["verdict"] = a.verdict
        if a.verdict == "approved":
            sl["current"] = entry["v"]
    if a.kind == "beats":
        _beats_come(L, obj, entry, f.read_bytes(), was, None)
    if a.kind == "plan" and sl["current"] == entry["v"]:
        entry["track"] = plan_track(f)
        events = use_plan(L, obj, entry, before)
    elif a.kind == "plan":  # beside the one in use: its rows are its file's
        _plans_in(L, L.data)
    writes = _script_use(L, obj, entry, before) if a.kind == "script" and kind_type == "film" and sl["current"] == entry["v"] else []
    save_or_drop(L, copy, f"adopt {oid(obj)} {a.kind} {entry['v']} ({a.verdict}): {entry['path']}", *events, writes=writes)
    print(f"{oid(obj)} {a.kind} {entry['v']} adopted ({a.verdict}); current {sl['current']}: {entry['path']}")


FLAG_BY = (*assistants.ASSISTANTS, "director", "platform")
FLAG_STATES = ("open", "addressed", "task", "ignored")
REPORT_BY = tuple(assistants.ASSISTANTS)  # who looked at a picture or a video
LENGTH_TOL_S = 0.5

PACKAGE_VOLATILE = ("compiled", "written_by", "generated_by", "grade", "verdict")  # stamps and marks: never a difference
# in what the run sends (verdict: the prompt's, in packages written before it was dropped)
PACKAGE_UNREADABLE = "(package.json does not parse)"


def _diff_paths(a, b, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k in PACKAGE_VOLATILE:
                continue
            out += _diff_paths(a.get(k), b.get(k), f"{path}.{k}" if path else str(k))
        return out
    return [] if a == b else [path or "(whole)"]


def package_drift(L: Ledger, sc: dict, job: dict, compiled: dict | None = None) -> list[str] | None:
    """Whether jobs/<jid>/package.json is what the job compiles to now (targets.compile), field by field, ignoring
    only PACKAGE_VOLATILE. None: no package written; []: it matches; else the differing fields as dotted paths
    ("h3.steps", "prompt.sha1", "continuity.segments"), or [PACKAGE_UNREADABLE]. The one check behind
    `fp affected` stale-package, the desk's written.stale and h3_run's ledger-changed check. Raises UserError when
    targets.py is missing or its compile fails."""
    f = L.dir / "jobs" / job["id"] / "package.json"
    if not f.is_file():
        return None
    try:
        written = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return [PACKAGE_UNREADABLE]
    if not isinstance(written, dict):
        return [PACKAGE_UNREADABLE]
    if compiled is None:
        try:
            compiled, _ = load_targets().compile(L, sc, job)
        except UserError:
            raise
        except Exception:  # the executor's failure: one sentence, never its text
            raise UserError(f"the compile of take {job['id']} failed inside targets.py")
    now_ = json.loads(json.dumps(compiled, default=str))  # the form it would be written in
    return _diff_paths(written, now_)


def package_facts(pkg: dict) -> dict:
    """The fields of a compiled package a take remembers and `fp affected` compares: prompt version and sha1, each
    ref's id, sha1 and role, the guide's sha1, the duration, a chain's segments (panel id, its sha1, seed), and the version it continues
    from with its sha1 (carries; none: nothing). settings: read by versions.changed alone."""
    prompt = pkg.get("prompt") if isinstance(pkg.get("prompt"), dict) else None
    guide = pkg.get("guide") if isinstance(pkg.get("guide"), dict) else None
    cont = pkg.get("continuity") if isinstance(pkg.get("continuity"), dict) else {}
    carries = cont.get("carries")
    segs = cont.get("segments") if cont.get("mode") == "chain" and isinstance(cont.get("segments"), list) else []
    return {"prompt": {"v": prompt.get("v"), "sha1": prompt.get("sha1")} if prompt else None,
            "refs": [{"id": r.get("id"), "sha1": r.get("sha1"), "role": r.get("role")}
                     for r in pkg.get("refs") or [] if isinstance(r, dict)],
            "guide_sha1": guide.get("sha1") if guide else None, "duration_s": pkg.get("duration_s"), "settings": versions.settings_of(pkg),
            "segments": [{"panel": x.get("panel"), "sha1": x.get("sha1"), "seed": x.get("seed")}
                         for x in segs if isinstance(x, dict)],
            **({"carries": {"take": carries.get("take"), "sha1": carries.get("sha1")}} if carries else {})}


def again_of(L: Ledger, job: dict, video: Path | None) -> dict:
    """{"again": {part, from}} of a video that was made by making one part of an earlier version again: the parts kept beside it say so."""
    render = load_targets().h3_render
    try:
        got = render.read_parts(render.parts_folder(video), whole=False) if video else {}
    except render.Refused:
        return {}
    if not got.get("again"):
        return {}
    was = next((t["n"] for t in job["takes"] if t.get("path") and render.parts_folder(abs_path(L, t["path"])).name == got.get("kept")), None)
    return {"again": {"part": got["again"], "from": was}}


def made_with(L: Ledger, job: dict, video: Path | None = None) -> dict | None:
    """A take's snapshot of jobs/<jid>/package.json at registration; None when there is none or it does not parse.
    Never raises (record_take must not lose a paid take)."""
    try:
        f = L.dir / "jobs" / job["id"] / "package.json"
        if not f.is_file():
            return None
        pkg = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(pkg, dict):
            return None
        called = named_in(L.dir, abs_path(L, pkg["prompt"]["path"])) if (pkg.get("prompt") or {}).get("path") else {}
        return {"package_sha1": file_sha1(f), **package_facts(pkg), **({"names": called} if called else {}), "compiled": pkg.get("compiled"),
                "shots": shots_made(L, job), **again_of(L, job, video)}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, StopIteration):
        return None


def load_targets():
    """The target registry and compile (targets.py, beside this file), loaded when a package is asked for."""
    if not (Path(__file__).parents[1] / "targets.py").is_file():
        raise UserError("scripts/film_production/targets.py is not there yet; no package compiled")
    return sibling("targets")
