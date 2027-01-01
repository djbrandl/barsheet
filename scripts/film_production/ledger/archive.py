"""A world packed, opened again, checked and handed over."""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path

from film_production.core import cut, cuts, files as files_, guises, requests_store, shelf
from film_production.core import money as money_, rows as rows_
from film_production.ledger.drift import _world_versions
from film_production.ledger.find import job_grade, rejected_words, resolve_scope
from film_production.ledger.history import archive_lock, desk_event, outside_files
from film_production.ledger.ready import lock_notices, real_notices, same_failure_notices
from film_production.ledger.scenes import ref_line
from film_production.ledger.state import (
    arrivals, clip_cell, film_line, format_line, job_gaps, next_step, off_ledger, open_items, project_line, same_failure_notices_job, scene_step, slot_counts,
    spend_parts, status_lines, vcell, world_spend)
from film_production.ledger.store import (
    Ledger, abs_path, archive_leaves, backups, current, film_scenes, films_in_order, find_film, library_of, links, oid, scenes_in_order, slot, track)
from film_production.ledger.takes import load_targets
from film_production.ledger.words import ID_RE, KINDS, LEDGER, LEGACY, LedgerError, SYMPTOMS, UserError, facts, ledger_lock, money, now, num, posix, project_dir, refusal


def cmd_archive(a):
    """The world's folder as one zip, outside projects/ (backups.py). It does not take the ledger's lock: a long copy must
    not hold up the world's other saves."""
    L = Ledger(a.project).load()
    try:
        backups.home(L.dir).mkdir(parents=True, exist_ok=True)
        with archive_lock(L.dir):
            file, facts = backups.save_archive(L.dir, str(L.data.get("title") or L.dir.name), archive_leaves(L),
                                               outside_files(L))
    except backups.Problem as e:
        raise refusal(str(e))
    except OSError:
        raise refusal("The archive could not be written. The disk may be full or read only.")
    print(f"archive saved: {posix(file)}")
    print(f"{facts['files']} files, {facts['bytes'] / 1e6:.1f} MB")
    for x in facts["left_out"]:
        print(f"notice: not in it: {x['path']} ({x['why']})")


OPENED, requests_elsewhere = requests_store.ELSEWHERE, requests_store.elsewhere


def settle_opened(L: Ledger, name: str, came_from: str) -> None:
    """What an opened world may not take over from the one that was archived. Its conversations keep their text, and the
    next turn starts a new Claude session (the old ones are not in the archive). No film uploads what is added to it. A paid request that was sent and never
    fetched stays the world's that sent it, unless this is that world again, under its own name."""
    on = [f for f in L.data["films"] if f.pop(arrivals.FIELD, None) is not None]
    if on:
        with ledger_lock(L.dir):
            L.save(f"opened from an archive: review on arrival off for {', '.join(f['id'] for f in on)}")
    for f in sorted((L.dir / "discussions").glob("*.jsonl")):
        text = f.read_bytes()
        with open(f, "ab") as fh:
            fh.write((b"" if not text or text.endswith(b"\n") else b"\n")
                     + (json.dumps({"type": "opened", "at": now(), "from": came_from}, ensure_ascii=False) + "\n").encode("utf-8"))
    for f in L.dir.glob("jobs/*/*_uploads.json"):  # the addresses of files uploaded there: the next run uploads its own, free
        f.unlink()
    requests_store.leave_behind(L.dir, name, came_from)


def cmd_open_archive(a):
    """An archive as a new world; never over a folder that is there."""
    world = project_dir(a.project)
    if not ID_RE.fullmatch(world.name):
        raise refusal("The folder name needs a letter or digit to start, then only letters, digits, dot, dash and underscore.")
    if world.exists():
        raise refusal(f"There is a folder named {world.name} already. Choose another name.")
    if not Path(a.file).is_file():
        raise refusal("There is no such archive.")

    def check(folder: Path, facts: dict) -> None:
        try:
            L = Ledger(str(folder)).load()
        except LedgerError:
            raise backups.Problem("The ledger in this archive cannot be read here. Nothing was opened.")
        settle_opened(L, world.name, facts["world"])

    try:
        facts = backups.open_archive(Path(a.file), world, check)
    except backups.Problem as e:
        raise refusal(str(e))
    except OSError:
        raise refusal("The archive could not be opened. The disk may be full or read only.")
    print(f"opened as {world.name}: {facts['files']} files, saved {facts.get('saved')}")


def cmd_symptoms(a):
    if a.json:
        print(json.dumps(SYMPTOMS, indent=2, ensure_ascii=False))
        return 0
    for k, s in SYMPTOMS.items():
        print(f"{k:<9} {s['step']:<10} {s['label']} -> {s['first']}")
    return 0


def cmd_package(a):
    """Compile a job's package for its target (scripts/film_production/targets.py); --write puts the files in the job
    folder; --models says instead what each model would make of the job. The ledger is only read."""
    L = Ledger(a.project).load()
    kind_type, job, sc = resolve_scope(L.data, a.jid)
    if kind_type != "job":
        raise UserError(f"{a.jid} is a {kind_type}, not a take")
    try:
        targets = load_targets()
        if a.models:
            print("\n".join(targets.fits_lines(targets.fits(L, sc, job))))
            return 0
        if a.write:
            paths, problems = targets.write_package(L, sc, job)
            package = None
        else:
            package, problems = targets.compile(L, sc, job)
    except (UserError, LedgerError):
        raise
    except Exception:  # the executor's own failure: never a traceback to the director
        raise UserError(f"the {job.get('target') or 'target'} compile failed inside targets.py; nothing written")
    if package is not None:
        print(json.dumps(package, indent=2, ensure_ascii=False))
    for p in problems:
        print(f"problem: {p}")
    try:
        checked = [] if a.write else [*job_gaps(L, sc, job)["lines"],
                                      *targets.prompt_notices(targets.prompt_check(L, job, package))]
    except Exception:  # the check is a notice: its own failure never takes the package down
        checked = ["The prompt could not be checked against the prompt laws."]
    for x in lock_notices(L, job) + same_failure_notices_job(job) + real_notices(L.data, job) + checked:
        print(f"notice: {x}")
    if a.write:
        for p in paths:
            print(f"wrote {posix(p)}")
    print(f"package {job['id']} ({job.get('target') or '-'}, {job_grade(job)}): "
          + (f"{len(problems)} problem(s)" if problems else "no problems"))
    return 0


def registered_entries(data):
    """(where, entry) for every registered file, in registration order; the reference library last."""
    for kind, scope, x in _world_versions(data):
        yield f"{scope} {kind} {x.get('v')}", x
    yield from _scene_entries(data)
    for x in library_of(data):
        yield f"library {x.get('id')}", shelf.flat(x)


def _scene_entries(data):
    for sc in data["scenes"]:
        owners = [("scene", sc)] + [("shot", sh) for sh in sc["shots"]] + [("job", jb) for jb in sc["jobs"]]
        for kind_type, obj in owners:
            for kind in KINDS[kind_type]:
                for x in slot(kind_type, obj, kind)["versions"]:
                    yield f"{oid(obj)} {kind} {x.get('v')}", x
        for kind in LEGACY["scene"]:
            for x in ((sc.get("artifacts") or {}).get(kind) or {}).get("versions", []):
                yield f"{sc['id']} {kind} {x.get('v')}", x
        for jb in sc["jobs"]:
            if jb.get("clip"):
                yield f"{jb['id']} clip", jb["clip"]
            for t in jb["takes"]:
                yield f"version {t.get('n')} of {jb['id']}", t
        for x in cuts.named(data, sc):
            yield f"{sc['id']} audio {x.get('id')}", x


def cmd_verify(a):
    L = Ledger(a.project).load()
    latest = {}
    for where, x in registered_entries(L.data):
        if x.get("path"):
            # a script-rebuilt file overwritten in place is re-registered; only its latest registration must match
            latest[os.path.normcase(str(abs_path(L, x["path"]).resolve()))] = (where, x)
    problems = []
    for where, x in latest.values():
        f = abs_path(L, x["path"])
        if not (f.is_file() or f.is_dir()):
            problems.append(f"MISSING  {where}: {x['path']}")
        elif x.get("sha1") and facts(f)[0] != x["sha1"]:
            problems.append(f"CHANGED  {where}: {x['path']} (sha1 differs from the registered file)")
    for line in problems:
        print(line)
    if problems:
        print(f"verify: {len(problems)} of {len(latest)} registered files missing or changed")
        return 1
    print(f"verify: all {len(latest)} registered files present and unchanged")
    return 0


def cmd_status(a):
    L = Ledger(a.project).load()
    film = find_film(L.data, a.film) if a.film else None
    if a.json:  # with --film: that film and its scenes, as the text shows; the world's parts stay whole
        data = dict(L.data, films=[film], scenes=film_scenes(L.data, film, parked=True)) if film else L.data
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return 0
    print("\n".join(status_lines(L, film=film)))


def cmd_next(a):
    L = Ledger(a.project).load()
    film = find_film(L.data, a.film) if a.film else None
    print(next_step(L, film))
    for x in rejected_words(L, film):
        print(f"notice: {x}")
    for x in same_failure_notices(L.data, film):
        print(f"notice: {x}")


def md_table(headers: list[str], rows: list[list]) -> list[str]:
    def cell(x):
        return "" if x is None else str(x).replace("|", "\\|").replace("\n", " ")
    return (["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
            + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows])


def cmd_board(a):
    L = Ledger(a.project).load()
    data = L.data
    film = find_film(data, a.film) if a.film else None
    spent = world_spend(L)
    unpriced, unread = spent["unpriced"], money_.unread(off_ledger(L))
    out = [f"# {data.get('title')}" + (f" - {film.get('title')}" if film else "") + " - production board", "",
           f"Project `{data.get('project')}`, ledger updated {data.get('updated')}. "
           f"Generated by `fp board` from {LEDGER}; edit the ledger, not this file.", "",
           format_line(data), "",
           f"Spend to date {money(spent['total'])} = {spend_parts(spent)}"
           + (f" ({unpriced} version(s) unpriced)" if unpriced else "")
           + (f"; not known, because it cannot be read: {', '.join(unread)}" if unread else "") + ".", "",
           project_line(data), "",
           *[x for f in ([film] if film else films_in_order(data)) for x in (film_line(L, f), "")],
           "## Scenes", ""]
    scenes = film_scenes(data, film) if film else scenes_in_order(data)
    out += md_table(["id", "name", "order", "step", "status", "track", *KINDS["scene"], "shots", "takes"],
                    [[sc["id"], sc.get("name"), sc.get("order"), "parked" if sc.get("parked") else scene_step(L, sc), sc.get("status"), track(sc),
                      *(vcell(slot("scene", sc, k)) for k in KINDS["scene"]), len(sc["shots"]), len(sc["jobs"])]
                     for sc in scenes]) if scenes else ["(no scenes)"]
    for sc in scenes:
        out += ["", f"## {sc['id']} {sc.get('name', '')}", ""]
        if sc.get("purpose"):
            out += [sc["purpose"], ""]
        history = [f"{k} {slot_counts(sl)}" for k in LEGACY["scene"]
                   if (sl := (sc.get("artifacts") or {}).get(k)) and sl.get("versions")]
        if history:
            out += ["History (retired rungs, off the ladder): " + "; ".join(history), ""]
        refs = [f"{k} {c['v']} {ref_line(c)}" for k in KINDS["scene"]
                if ref_line(c := current(slot("scene", sc, k)))]
        if refs:
            out += ["; ".join(refs), ""]
        out += ["### Shots", ""]
        out += md_table(["id", "range", "beat", "size / angle / move", "location", "cast", "props", "board", "paint"],
                        [[sh["id"],
                          f"{sh['range_s'][0]}-{sh['range_s'][1]} s" if sh.get("range_s") else "",
                          sh.get("beat") or (f"beats {said}" if (said := rows_.shown(sc, sh.get("beats"))) else None),
                          " / ".join(str(sh.get(k) or (sh.get("height") if k == "angle" else None) or "-")
                                     for k in ("size", "angle", "move")),
                          guises.place_of(sc, sh), ", ".join(sh.get("cast") or []), ", ".join(guises.props_of(sh)),
                          vcell(slot("shot", sh, "board")), vcell(slot("shot", sh, "paint"))]
                         for sh in sc["shots"]]) if sc["shots"] else ["(no shots)"]
        out += ["", "### Takes", ""]
        rows = []
        for jb in sc["jobs"]:
            usd = money_.paid(jb["takes"])[0]
            verdicts = ", ".join(f"{t['n']} {cut.verdict(L.data, sc, jb, t)}" for t in jb["takes"]) or "-"
            rows.append([jb["id"], ", ".join(jb.get("shots", [])), jb.get("route"),
                         f"{num(jb.get('duration_s') or 0)} s", vcell(slot("job", jb, "prompt")),
                         f"{len(jb['takes'])} / {money(usd)} / {verdicts}",
                         "direct" if track(sc) == "direct" else clip_cell(sc, jb),
                         job_grade(jb), jb.get("target"),
                         len(jb.get("refs") or [])])
        out += md_table(["id", "shots", "route", "duration", "prompt", "versions: n / usd / verdict", "clip", "grade",
                         "target", "refs"], rows) if rows else ["(no takes)"]
    out += ["", "## Library", ""]
    out += md_table(["id", "kind", "path", "tags", "about", "cast", "locations", "props", "scenes"],
                    [[x["id"], x.get("kind"), shelf.path(x), ", ".join(x.get("tags") or []), x.get("about"),
                      ", ".join(links(x, "cast")), ", ".join(links(x, "locations")), ", ".join(links(x, "props")),
                      ", ".join(links(x, "scenes"))] for x in library_of(data)]) \
        if library_of(data) else ["(no library entries)"]
    learned = data.get("learnings") or []
    out += ["", "## Learnings", ""]
    out += md_table(["id", "state", "by", "text", "source", "platform", "note"],
                    [[x["id"], x.get("state"), x.get("by"), x.get("text"), x.get("source"), x.get("platform"),
                      x.get("note")] for x in learned]) if learned else ["(no learnings)"]
    out += ["", "## Costs", ""]
    out += md_table(["date", "usd", "what", "route", "take"],
                    [[c.get("date"), money(c.get("usd")), c.get("what"), c.get("route"), c.get("job")]
                     for c in data["costs"]]) if data["costs"] else ["(no extra costs; what the versions cost is in the takes tables)"]
    out += ["", "## Log (last 15)", ""] + [f"- {e.get('date')} {desk_event(str(e.get('event')))}" for e in data["log"][-15:]]
    out += ["", "## Next", "", next_step(L, film), ""]
    dest = L.dir / ("production.md" if film is None else f"production_{film['id']}.md")
    files_.swap_in(dest, files_.as_text("\n".join(out)))
    print(f"wrote {posix(dest)}")


def cmd_handoff(a):
    L = Ledger(a.project).load()
    data = L.data
    stamp = datetime.now().astimezone()
    dest = L.dir / f"HANDOFF_{stamp:%Y-%m-%d}.md"
    film = find_film(data, a.film) if a.film else None
    opened = [f"- {sc['id']} version {n} of {jid} -> {cmd}" for sc in (film_scenes(data, film) if film else scenes_in_order(data)) if not sc.get("parked")
              for _rung, what, cmd in open_items(L, sc) for jid, n in [what.split(" take ")]]
    section = [f"## {stamp:%H:%M}", ""] + ([f"Film {film['id']} \"{film.get('title')}\"", ""] if film else [])
    if a.note:
        section += [a.note, ""]
    section += ["### Status", "", "```text", *status_lines(L, with_next=False, film=film), "```", "",
                "### Versions to pick", "", *(opened or ["- none"]), "",
                "### Last 20 log lines", "", *[f"- {e.get('date')} {desk_event(str(e.get('event')))}" for e in data["log"][-20:]], "",
                "### Next", "", next_step(L, film), ""]
    if dest.exists():
        with open(dest, "a", encoding="utf-8") as fh:
            fh.write("\n" + "\n".join(section))
        print(f"appended a {stamp:%H:%M} section to {posix(dest)}")
    else:
        files_.swap_in(dest, files_.as_text(f"# Handoff {stamp:%Y-%m-%d} - {data.get('title')}\n\n" + "\n".join(section)))
        print(f"wrote {posix(dest)}")


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kw):
        kw.setdefault("allow_abbrev", False)
        super().__init__(*args, **kw)

    def error(self, message):
        raise refusal(parse_sentence(message), f"{self.prog}: {message}")


def parse_sentence(message: str) -> str:
    """argparse's complaint as a plain sentence in the director's terms; the raw text follows on line two."""
    m = re.fullmatch(r"argument ([^:]+): (.*)", message, re.S)
    if m:
        names = [x.strip() for x in m.group(1).split("/")]
        name = next((x for x in names if x.startswith("--")), names[0]).lstrip("-").replace("-", " ").replace("_", " ")
        why = m.group(2)
        if c := re.match(r"invalid choice: '?([^'(]*)'? \(choose from (.*)\)", why):
            return f"The {name} '{c.group(1)}' is not one of: {c.group(2).replace(chr(39), '')}."
        if c := re.match(r"(?:not a (?:finite )?number|invalid float value): '?([^']*)'?", why):
            return f"The {name} '{c.group(1)}' is not a number."
        if c := re.match(r"invalid int value: '?([^']*)'?", why):
            return f"The {name} '{c.group(1)}' is not a whole number."
        if why.startswith("time must be >= 0"):
            return f"The {name} must be 0 s or later."
        if why.startswith("expected"):
            return f"The {name} needs a value."
        return f"The {name} could not be read."
    if message.startswith("the following arguments are required: "):
        missing = [x.lstrip("-").replace("-", " ").replace("_", " ")
                   for x in message.split(": ", 1)[1].split(", ")]
        return f"Something is missing: {', '.join(missing)}."
    if message.startswith("unrecognized arguments"):
        return "Some of what was given is not understood here."
    return "The command could not be read."
