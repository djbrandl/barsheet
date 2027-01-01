"""What a change touches: which takes, pictures and texts were made from something that is another now."""
from __future__ import annotations

import os
import re

from film_production.core import cut, cuts, files as files_, model, shelf, sources, versions
from film_production.ledger.scenes import NARRATOR, continuity
from film_production.ledger.shots import laid_sounds, line_heard, line_sounds, line_voice, plan_runtime, scene_length, sound_is_current, text_sha1
from film_production.ledger.state import carry_news, film_target
from film_production.ledger.store import (
    Ledger, _to_film, abs_path, current, film_scenes, film_scope, films_in_order, held_in, kept_words, ladder_jobs, library_of, scenes_in_order, shots_without_job, slot,
    standing_jobs)
from film_production.ledger.takes import LENGTH_TOL_S, PACKAGE_UNREADABLE, comparable, load_targets, package_drift, sends_now
from film_production.ledger.words import FILM_KINDS, FILM_SCOPE, KINDS, LEGACY, OWN, PROJECT, UserError, facts, num, the_tool


def facts_drift(then: dict, now_: dict, what: str) -> list[tuple[str, str]]:
    """(text, cause) for each remembered fact that differs from the current compile."""
    out = []
    p0, p1 = then.get("prompt"), now_.get("prompt")
    if then.get("own"):
        return []  # the director's own file: made with nothing of the job's
    if then.get("by_hand") and not p0:
        pass  # rendered by hand with words of its own: there is no version to be behind
    elif not p1:
        pass  # no prompt is in use now: it was cleared, or the job was aimed at another model
    elif (p0 or {}).get("v") != (p1 or {}).get("v"):
        out.append((f"{what} was made with prompt {(p0 or {}).get('v') or 'none'}; the current prompt is "
                    f"{(p1 or {}).get('v') or 'none'}", "prompt"))
    elif (p0 or {}).get("sha1") != (p1 or {}).get("sha1"):
        out.append((f"{what} was made with prompt {(p0 or {}).get('v')} before its file changed", "prompt file"))
    r0, r1 = ({(r["id"], r.get("role")): r for r in x.get("refs") or []} for x in (then, now_))
    turned = versions.moved(r0, r1)
    as_ = lambda x, there: f"{x[0]} as {x[1]}" if any(y[0] == x[0] for y in there) else x[0]  # noqa: E731  (the other side has it in another role)
    for x, r in r0.items():
        rid, now_it = x[0], r1.get(turned.get(x, x))
        if now_it is None:
            out.append((f"{what} was made with {as_(x, r1)}, which the take no longer sends", f"ref {rid}"))
        elif r.get("sha1") != now_it.get("sha1"):
            out.append((f"{what} was made with {rid} before it changed", f"ref {rid}"))
        elif x in turned:
            out.append((f"{what} was made with {rid} as {r.get('role')}; it is {now_it.get('role')} now", f"ref {rid}"))
    for x in r1:
        if x not in r0 and x not in turned.values():
            out.append((f"{what} was made without {as_(x, r0)}, which the take sends now", f"ref {x[0]}"))
    if then.get("guide_sha1") != now_.get("guide_sha1"):
        out.append((f"{what} was made with another guide video than the take's now", "guide"))
    s0, s1 = then.get("segments") or [], now_.get("segments") or []
    for k, (x0, x1) in enumerate(zip(s0, s1), 1):
        if x0.get("panel") != x1.get("panel"):
            out.append((f"{what} was made with {x0.get('panel')} as segment {k}'s panel; it is {x1.get('panel')} now",
                        f"segment {k}"))
        elif x0.get("sha1") != x1.get("sha1"):
            out.append((f"{what} was made with {x0.get('panel')} before it changed", f"ref {x0.get('panel')}"))
        if x0.get("seed") != x1.get("seed"):
            out.append((f"{what} was made with seed {x0.get('seed')} for segment {k}; it is {x1.get('seed')} now",
                        f"segment {k}"))
    if len(s0) != len(s1):
        out.append((f"{what} was made with {len(s0)} segment(s); the take has {len(s1)} now", "segments"))
    c0, c1 = then.get("carries") or {}, now_.get("carries") or {}
    if c0.get("take") != c1.get("take"):
        out.append((f"{what} was made to continue from {c0.get('take') or 'nothing'}; it is {c1.get('take') or 'nothing'} now", "carries"))
    elif c0.get("sha1") != c1.get("sha1"):
        out.append((f"{what} was made to continue from {c0.get('take')} before its file changed", "carries"))
    if then.get("duration_s") != now_.get("duration_s"):
        out.append((f"{what} was made at {then.get('duration_s')} s; the take is {now_.get('duration_s')} s now",
                    "duration"))
    return out


def _world_versions(data):
    """(kind, scope, entry) for each version of the films' story and script, then the world's song."""
    for f in films_in_order(data):
        for kind in FILM_KINDS:
            for x in ((f.get("artifacts") or {}).get(kind) or {}).get("versions", []):
                yield kind, film_scope(data, f), x
    for x in ((data.get("artifacts") or {}).get("song") or {}).get("versions", []):
        yield "song", PROJECT, x


def _entries(data):
    """(item key, where, entry) for every registered file: the desk's thread key of what owns it."""
    for kind, scope, x in _world_versions(data):
        yield kind, f"{scope} {kind} {x.get('v')}", x
    for sc in data["scenes"]:
        sid = sc["id"]
        for kind in KINDS["scene"]:
            for x in slot("scene", sc, kind)["versions"]:
                yield f"rung:{sid}/{kind}", f"{sid} {kind} {x.get('v')}", x
        for sh in sc["shots"]:
            for kind in KINDS["shot"]:
                for x in slot("shot", sh, kind)["versions"]:
                    yield f"shot:{sh['id']}", f"{sh['id']} {kind} {x.get('v')}", x
        for jb in sc["jobs"]:
            for x in slot("job", jb, "prompt")["versions"]:
                yield f"job:{jb['id']}", f"{jb['id']} prompt {x.get('v')}", x
        for kind in LEGACY["scene"]:
            for x in ((sc.get("artifacts") or {}).get(kind) or {}).get("versions", []):
                yield f"rung:{sid}/{kind}", f"{sid} {kind} {x.get('v')}", x
        for jb in sc["jobs"]:
            if jb.get("clip"):
                yield f"job:{jb['id']}", f"{jb['id']} clip", jb["clip"]
            for t in jb["takes"]:
                yield f"take:{jb['id']}/{t.get('n')}", f"version {t.get('n')} of {jb['id']}", t
        for x in cuts.named(data, sc):
            yield f"audio:{sid}/{x.get('id')}", f"{sid} audio {x.get('id')}", x
    for x in library_of(data):
        yield f"library:{x.get('id')}", f"library {x.get('id')}", shelf.flat(x)


def file_problems(L: Ledger) -> list[tuple[str, str, dict, str]]:
    """(item, where, entry, MISSING|CHANGED) for each registered file that is gone or differs from its latest
    registration (what fp verify finds)."""
    latest = {}
    for item, where, x in _entries(L.data):
        if x.get("path"):
            latest[os.path.normcase(str(abs_path(L, x["path"]).resolve()))] = (item, where, x)
    out = []
    for item, where, x in latest.values():
        f = abs_path(L, x["path"])
        if not (f.is_file() or f.is_dir()):
            out.append((item, where, x, "MISSING"))
        elif x.get("sha1") and facts(f)[0] != x["sha1"]:
            out.append((item, where, x, "CHANGED"))
    return out


def affected(L: Ledger, film: dict | None = None) -> list[dict]:
    """Everything that no longer agrees, as facts: [{"item", "kind", "text", "cause"}], in a fixed order. Read-only.
    film: only what belongs to that film (its story, script, scenes and what they hold, its length). It is only ever shown:
    a file that did not change since it was read is not read again (files.for_show)."""
    with files_.for_show(L.dir):
        return _affected(L, film)


def _affected(L: Ledger, film: dict | None) -> list[dict]:
    data, out, world = L.data, [], model.World(the_tool(), L)
    standing = [sc for sc in scenes_in_order(data) if not sc.get("parked")]  # a parked scene is behind nothing

    def add(item, kind, text, cause):
        out.append({"item": item, "kind": kind, "text": text, "cause": cause})

    jobs = [(sc, jb) for sc in standing for jb in sc["jobs"] if not jb.get("archived")]  # one that is put away is behind nothing
    lib = {x["id"]: x for x in library_of(data)}
    try:
        targets = load_targets()
    except UserError:
        targets = None
    for sc, jb in jobs:  # takes whose shots were reordered, re-timed, added or taken out since
        said = lambda rows: ", ".join(f"{sid} {f'{num(s)} s' if s is not None else '(no time)'}" for sid, s in rows)
        now_ = None
        for t in jb["takes"]:
            if t.get("verdict") == "rejected" or not (then := cut.filmed(t).short(sc)):  # a rejected take has no use left to warn of
                continue
            now_ = _to_film(L, sc, jb).short(sc) if now_ is None else now_
            then = [x for x in then if x[1] is not None or x[0] in {sid for sid, _ in now_}]
            if then != now_:
                add(f"take:{jb['id']}/{t['n']}", "stale-take", f"version {t['n']} of {jb['id']} was made as {said(then)}; "
                    f"its shots are now {said(now_) or 'none'}", "shots")
    for sc, jb in jobs:  # takes that continue from a version that is not the one in use, or not what it was
        for text in carry_news(L, sc, jb):
            add(f"job:{jb['id']}", "carried", f"take {jb['id']}: {text}", "carries")
    for sc, jb in jobs:  # stale takes and packages, against what the model compiles to now
        jid, jdir = jb["id"], L.dir / "jobs" / jb["id"]
        if targets is None:
            break
        try:
            pkg, _ = targets.compile(L, sc, jb)
            now_ = sends_now(L, jb, pkg)
        except Exception:  # the executor's own failure: the job is not compared, never a traceback
            continue
        for t in (t for t in jb["takes"] if t.get("verdict") != "rejected"):
            made, aimed = (x if isinstance(x, str) else None for x in (t.get("target"), jb.get("target")))
            if made and aimed and made != aimed and OWN not in (made, aimed):
                was, is_ = ((targets.TARGETS.get(m) or {}).get("label", m) for m in (made, aimed))
                add(f"take:{jid}/{t['n']}", "stale-take", f"version {t['n']} of {jid} was made with {was}; the take is aimed at "
                    f"{is_} now", "model")
            if t.get("made_with") and comparable(t["made_with"], now_):
                for text, cause in facts_drift(t["made_with"], now_, f"version {t['n']} of {jid}"):
                    add(f"take:{jid}/{t['n']}", "stale-take", text, cause)
        drift = package_drift(L, sc, jb, pkg)
        if drift == [PACKAGE_UNREADABLE]:
            add(f"job:{jid}", "stale-package", f"jobs/{jid}/package.json does not parse", "package")
        elif drift:
            add(f"job:{jid}", "stale-package", f"jobs/{jid}/package.json differs from what take {jid} compiles to "
                f"now: {', '.join(drift[:8])}" + (f" and {len(drift) - 8} more" if len(drift) > 8 else ""), "package")
        elif drift is None and any("made_with" in t for t in jb["takes"]):  # takes registered since v4; a v3 take predates packages
            add(f"job:{jid}", "stale-package", f"take {jid} has versions and no jobs/{jid}/package.json", "package")
    users: dict[str, list[str]] = {}  # file item -> the jobs and takes made with it
    for sc, jb in jobs:
        for r in jb.get("refs") or []:
            users.setdefault(f"library:{r.get('ref')}", []).append(f"take {jb['id']}")
        for s_ in (jb.get("h3") or {}).get("segments") or []:
            users.setdefault(f"library:{s_.get('panel')}", []).append(f"take {jb['id']}")
        for t in jb["takes"]:
            mw = t.get("made_with") or {}
            for rid in [r.get("id") for r in mw.get("refs") or []] + [x.get("panel") for x in mw.get("segments") or []]:
                users.setdefault(f"library:{rid}", []).append(f"version {t['n']} of {jb['id']}")
            users.setdefault(f"job:{jb['id']}", []).append(f"version {t['n']} of {jb['id']}")
    for item, where, x, state in file_problems(L):
        used = [] if item.startswith("take:") else sorted(set(users.get(item, [])))
        was = kept_words(L, x) if state != "MISSING" else None
        add(item, "changed-file", f"{where}: {x['path']} " + ("is missing" if state == "MISSING" else
                                                              "differs from the registered file")
            + (f"; the words it was registered with are kept in {was}" if was else "")
            + (f"; used by {', '.join(used)}" if used else ""), "missing" if state == "MISSING" else "sha1")
    for sc in standing:  # lengths
        sid, length = sc["id"], scene_length(sc)
        ranges = {sh["id"]: sh["range_s"] for sh in sc["shots"] if isinstance(sh.get("range_s"), list)}
        for jb in (jb for s, jb in jobs if s is sc):
            span = [ranges[s] for s in jb.get("shots") or [] if s in ranges]
            if span and jb.get("duration_s") is not None:
                total = sum(float(b) - float(a) for a, b in span)
                if abs(total - float(jb["duration_s"])) > LENGTH_TOL_S:
                    add(f"job:{jb['id']}", "length", f"take {jb['id']} runs {num(jb['duration_s'])} s; its shots "
                        f"span {num(round(total, 3))} s", "duration")
        runtime = plan_runtime(L, sc)
        jobs_ = ladder_jobs(data, sc)
        if runtime is not None and jobs_ and not shots_without_job(data, sc):
            total = sum(float(jb.get("duration_s") or 0) for jb in jobs_)
            if abs(total - runtime) > LENGTH_TOL_S:
                add(f"scene:{sid}", "length", f"{sid}'s takes run {num(round(total, 3))} s; the plan runs "
                    f"{num(runtime)} s", "duration")
        length = runtime if runtime is not None else length
        if length is None:
            continue
        for x in laid_sounds(L, sc):
            if float(x.get("at_s") or 0) >= length:
                add(f"audio:{sid}/{x['id']}", "length", f"sound {x['id']} starts at {num(x.get('at_s') or 0)} s, "
                    f"past {sid}'s {num(length)} s", "at")
        for kind, notes in [("scene", sc.get("notes") or [])] + [
                (k, (current(slot("scene", sc, k)) or {}).get("notes") or []) for k in ("previs", "blockout")]:
            for n in notes:
                if n.get("t") is not None and float(n["t"]) > length:
                    add(f"timeline:{sid}", "length", f"a {kind} note at {num(n['t'])} s is past {sid}'s "
                        f"{num(length)} s: {n.get('text')}", "note")
    for f in films_in_order(data):  # what two scenes of one film say of the same thing
        scenes = film_scenes(data, f)
        clashes = continuity.follow(scenes)
        for sc in scenes:
            for x in clashes[sc["id"]]["clashes"]:
                add(f"scene:{sc['id']}", "continuity", continuity.sentence(sc, x), x["field"])
    single = len(data.get("films") or []) == 1
    for f in films_in_order(data):  # each film's scenes against its target length
        scenes = film_scenes(data, f)
        target = film_target(data, f)
        lengths = [x for sc in scenes if (x := plan_runtime(L, sc) or scene_length(sc)) is not None]
        planned = bool(scenes) and all(plan_runtime(L, sc) is not None for sc in scenes)
        whose = "the film's" if single else f"film {f['id']}'s"
        if target and lengths and sum(lengths) > float(target) + LENGTH_TOL_S:
            add(PROJECT, "length", f"the scenes run {num(round(sum(lengths), 3))} s; {whose} target is "
                f"{num(target)} s", "target length")
        elif target and planned and sum(lengths) < float(target) - LENGTH_TOL_S:  # short once every scene is planned
            add(PROJECT, "length", f"every scene is planned and they run {num(round(sum(lengths), 3))} s; "
                f"{whose} target is {num(target)} s", "target length")

    def older(sl, up, up_slot, what, one=True, the="the"):
        """The sentence for a text that was not made from what is in use above it now; None when it was."""
        if not (gone := sources.changed(sl, up, up_slot)):
            return None
        then, now_ = gone
        be, are = ("was", "is") if one else ("were", "is")
        if sources.back(then, now_):
            return f"{what} {be} written from {up} {then['v']}; the {up} in use {'are' if up == 'beats' else are} {now_['v']} again"
        if (now_.get("edited") or "") > (now_.get("date") or ""):
            return f"{what} {be} written before {the} current {up} {'were' if up == 'beats' else 'was'} last edited"
        return f"{what} {be} registered before {the} current {up}"

    for f in films_in_order(data):  # older-than: made from something else than what is in use above it now
        if said := older(slot("film", f, "script"), "story", slot("film", f, "story"), "the current script"):
            add("script", "older-than", said + ("" if single else f" (film {f['id']})"), "story")
    for sc in standing:
        sid = sc["id"]
        plan = max((c := current(slot("scene", sc, "plan")) or {}).get("date") or "", c.get("edited") or "") or None
        if said := older(slot("scene", sc, "beats"), "script", sources.above(data, "beats", sc), f"{sid}'s current beats", one=False):
            add(f"rung:{sid}/beats", "older-than", said, "script")
        if said := older(slot("scene", sc, "plan"), "beats", slot("scene", sc, "beats"), f"{sid}'s current plan", the="its"):
            add(f"rung:{sid}/plan", "older-than", said, "beats")
        for kind in sources.GUIDES:  # one that does not say what it was made from is not judged
            if (gone := sources.changed(slot("scene", sc, kind), "plan", slot("scene", sc, "plan"))) and gone[0]:
                add(f"rung:{sid}/{kind}", "older-guide", f"{sid}'s {kind} {current(slot('scene', sc, kind))['v']} was made from plan "
                    f"{gone[0]['v']}; the plan in use is {gone[1]['v']}" + (", edited since" if gone[0]["v"] == gone[1]["v"] else ""), "plan")
        for jb in standing_jobs(data, sc):
            prompt = max((c := current(slot("job", jb, "prompt")) or {}).get("date") or "", c.get("edited") or "") or None
            if other := world.job(jb["id"]).behind():  # it says what it was written from
                add(f"job:{jb['id']}", "older-than", f"changed since take {jb['id']}'s current prompt was written: {', '.join(other)}",
                    "brief")
            elif plan and prompt and prompt < plan and not isinstance((current(slot("job", jb, "prompt")) or {}).get("brief"), dict):
                add(f"job:{jb['id']}", "older-than", f"take {jb['id']}'s current prompt was registered before "
                    f"{sid}'s current plan", "plan")
    for sc, jb in jobs:  # missing: a shot or a library entry the job names, a role with no file
        known = {sh["id"] for sh in sc["shots"]}
        for s in jb.get("shots") or []:
            if s not in known:
                add(f"job:{jb['id']}", "missing", f"take {jb['id']} names shot {s}, which {sc['id']} no longer has",
                    f"shot {s}")
        for r in jb.get("refs") or []:
            e = lib.get(r.get("ref"))
            if e is None:
                add(f"job:{jb['id']}", "missing", f"take {jb['id']} sends {r.get('ref')}, which is not in the library",
                    f"ref {r.get('ref')}")
            elif not abs_path(L, e.get("path") or "").is_file():
                add(f"job:{jb['id']}", "missing", f"take {jb['id']}'s {r.get('role')} {r.get('ref')} has no file: "
                    f"{e.get('path')}", f"ref {r.get('ref')}")
        for s in ((jb.get("h3") or {}).get("segments") or []):
            if s.get("panel") not in lib:
                add(f"job:{jb['id']}", "missing", f"take {jb['id']}'s chain panel {s.get('panel')} is not in the "
                    f"library", f"ref {s.get('panel')}")
    cast = data["bible"].get("cast") or {}
    for sc in standing:  # spoken lines: a sound made from an older text or voice; a speaker with no voice
        sid, lines = sc["id"], {ln["id"]: ln for ln in sc.get("lines") or []}
        for x in cuts.named(data, sc):
            mf = x.get("made_from")
            if not mf:
                continue
            ln = lines.get(mf.get("line"))
            if ln is None:
                add(f"audio:{sid}/{x['id']}", "missing", f"sound {x['id']} was made from line {mf.get('line')}, which "
                    f"{sid} no longer has", f"line {mf.get('line')}")
                continue
            if x.get("mute") and any(sound_is_current(data, ln, y) for y in line_sounds(data, sc, ln["id"]) if y is not x):
                continue  # it is silent, and another speaks the line as it is
            if mf.get("text_sha1") != text_sha1(ln["text"]):
                add(f"line:{sid}/{ln['id']}", "stale-voice", f"sound {x['id']} was made from an earlier text of line "
                    f"{ln['id']}", "text")
            now_voice = line_voice(data, ln)
            if mf.get("voice_id") != now_voice:
                add(f"line:{sid}/{ln['id']}", "stale-voice", f"sound {x['id']} of line {ln['id']} was spoken with "
                    f"voice {mf.get('voice_id') or 'none'}; the line's voice is {now_voice or 'none'} now", "voice")
        for ln in lines.values():  # one spoken outside the desk, its file dropped in, needs no voice here
            if not line_voice(data, ln) and not line_heard(data, sc, ln):
                who = ln.get("who")
                add(f"line:{sid}/{ln['id']}", "missing", f"line {ln['id']}'s speaker {who} has no voice"
                    + ("" if who == NARRATOR or who in cast else f" ({who} is not in the cast)"), f"voice {who}")
    for r in data.get("reports") or []:
        read = r["of"] if isinstance(r.get("of"), str) else ""
        of = abs_path(L, read)
        if not read or not (of.is_file() or of.is_dir()):
            add(r["item"], "stale-report", f"report {r['id']} ({r.get('by')}): the reviewed file {r.get('of')} is "
                "gone", "missing")
        elif facts(of)[0] != r.get("of_sha1"):
            add(r["item"], "stale-report", f"report {r['id']} ({r.get('by')}) reviewed {r.get('of')} before it "
                "changed", "sha1")
    parked = {i for sc in data["scenes"] if sc.get("parked") for i in held_in(sc)}
    out = [x for x in out if x["item"].partition(":")[2].split("/")[0] not in parked]
    if film is not None:
        out = [x for x in out if item_in_film(data, x["item"], x["text"], film)]
    return out


def item_in_film(data, item: str, text: str, film: dict) -> bool:
    """Whether an item key belongs to the film: its story and script, its scenes and what they hold, its length."""
    scenes = film_scenes(data, film, parked=True)
    sids = {sc["id"] for sc in scenes}
    ids = sids | {x["id"] for sc in scenes for x in (*sc["shots"], *sc["jobs"])}
    if item in ("story", "script"):
        return len(data.get("films") or []) == 1 or f"(film {film['id']})" in text
    if item == PROJECT:
        return len(data.get("films") or []) == 1 or f"film {film['id']}'s" in text
    if item == FILM_SCOPE + film["id"]:
        return True
    m = re.fullmatch(r"(?:scene|timeline|shot|job):(.+)|(?:rung|take|audio|line):([^/]+)/.+", item)
    return bool(m) and (m.group(1) or m.group(2)) in ids
