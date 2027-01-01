"""Where a film stands: what is made, what is missing, the next step, and the status text."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from film_production.core import cut, cuts, film_format, model, names as names_, paid, standing
from film_production.core import money as money_
from film_production.ledger.find import RUNG_WORDS, chosen, job_grade, motion, replaces_words, replacing, version_words, words_hint
from film_production.ledger.scenes import OWNED, ref_line
from film_production.ledger.shotlist import sibling
from film_production.ledger.shots import line_counts, scene_planned_s
from film_production.ledger.store import (
    Ledger, MARK_WORDS, abs_path, current, film_flag, film_scenes, film_scope, films_in_order, find_film, find_scene, ladder, ladder_jobs, library_of, next_vnum,
    orphan_scenes, shots_without_job, slot, state_of, track)
from film_production.ledger.words import (
    ASSET_STATES, AUDIO_KINDS, FILM_KINDS, KINDS, LADDER, LEGACY, OWN, PROJECT, STEPS, SYMPTOMS, TARGETS, file_sha1, money, num, the_tool)


def step(rung: str) -> str:
    """The director's name for a rung: 'step 3/6 storyboard'."""
    return f"step {STEPS[rung]}"


def step_key(text: str) -> str:
    """'step 3/6 storyboard' -> 'storyboard'."""
    return text.rsplit(" ", 1)[-1]


def scene_step(L: Ledger, sc: dict, live: dict | None = None) -> str:
    """The step the scene is on: that of its first need (step 6/6 cut once it has none)."""
    return step(next((n.rung for n in standing.Things(the_tool(), L, live).needs_of(sc) if not n.passed), "finish"))


def job_gaps(L: Ledger, sc: dict, job: dict) -> dict:
    """What stands between a job and its brief (model.Job.gaps)."""
    return model.World(the_tool(), L).job(job["id"]).gaps()


def carry_of(sc: dict, job: dict) -> str | None:
    """The version a take continues from, "<job>/<n>"; None: it continues from nothing. Whether that version is there is not asked."""
    h3 = job.get("h3") or {}
    held = (h3.get("continuity") or motion(sc)["mode"]) == "context"
    return h3.get("context_from") if held and job.get("target") == "h3" else None


def carry_in_use(L: Ledger, sc: dict, job: dict, t: dict) -> tuple[dict, dict, str | None]:
    """(job, version, shot) in use where this version ends: the one of the last shot it films. A take with no place in the film stands for
    itself, with no shot."""
    held = {x for x, _ in cut.filmed(t).short(sc)} or {cut.short_id(sc, x) for x in job.get("shots") or []}
    last = next((s["id"] for s in reversed(names_.in_order(sc)) if cut.short_id(sc, s["id"]) in held), None)
    if last and not job.get("rehearses") and (on := cut.in_use(L.data, sc, last)):
        return (*on, last)
    return job, next(reversed(cut.videos(job)), t), None


def carry_choices(L: Ledger, scenes: list[dict], sc: dict, job: dict) -> list[dict]:
    """The versions of these scenes that a take can continue from: [{take, before}], the version in use of the shot just before the take's
    first, in its scene, at the top (before), then the others as they come. None of an archived take, nor of the take itself."""
    rows = [f"{jb['id']}/{t['n']}" for s in scenes for jb in s["jobs"] if jb is not job and not jb.get("archived")
            for t in reversed(cut.videos(jb)) if t.get("path")]
    order = [cut.short_id(sc, s["id"]) for s in names_.in_order(sc)]
    first = min((order.index(x) for x in (cut.short_id(sc, s) for s in job.get("shots") or []) if x in order), default=0)
    on = cut.in_use(L.data, sc, order[first - 1]) if first else None
    top = f"{on[0]['id']}/{on[1]['n']}" if on else None
    return [{"take": x, "before": x == top} for x in sorted(rows, key=lambda x: x != top)]


def carry_news(L: Ledger, sc: dict, job: dict) -> list[str]:
    """Why the version a take continues from is not what it was, as sentences: another one is in use now, or its file changed or is gone."""
    ref = carry_of(sc, job)
    if not ref:
        return []
    jid, _, n = ref.partition("/")
    theirs, src = cut.job_of(L.data, jid)
    t = cut.take_ref(L.data, ref)
    said = f"version {n} of {jid}"
    if t is None:
        return [f"it continues from {said}, which is not there any more"]
    out, (used, now_, shot) = [], carry_in_use(L, theirs, src, t)
    if now_ is not t and used.get("id") != job.get("id"):  # a take that also films that shot is no other version of it
        out.append(f"it continues from {said}; version {now_['n']} of {used['id']} is the one in use" + (f" for {shot}" if shot else ""))
    sha, _, there = _sha_now(abs_path(L, t["path"])) if t.get("path") else (None, None, False)
    if not there:
        out.append(f"it continues from {said}, whose file is gone")
    elif t.get("sha1") and sha != t["sha1"]:
        out.append(f"it continues from {said}, whose file changed since it was made")
    return out


def missing_before(L: Ledger, sc: dict, job: dict) -> list[str]:
    """What is missing or older than what is in use when this job runs, as sentences: listed beside the button, never a
    reason to refuse. What the scene simply does not have is one line, the last."""
    out, without = [], []
    for r in ladder(sc):
        if LADDER.index(r) >= LADDER.index("prompt"):
            break
        cur, said = chosen(slot("scene", sc, r))
        if said:
            out.append(f"the {RUNG_WORDS[r]} of the scene {sc.get('name') or sc['id']}: {said}")
        if not cur and not (r == "refs" and job.get("refs")):  # the job's own pictures are pictures too
            without.append(RUNG_WORDS[r])
    if said := chosen(slot("job", job, "prompt"))[1]:
        out.append(f"this take's prompt: {said}")
    out += carry_news(L, sc, job)
    out += job_gaps(L, sc, job)["lines"]
    if not job.get("shots"):
        out.append("this take names no shots, so its video has no place in the cut")
    clip, bo = job.get("clip"), current(slot("scene", sc, "blockout"))
    if track(sc) == "direct":
        clip = bo = None
    elif not clip:
        without.append("guide clip")
    if bo and clip and clip.get("blockout") != bo["v"]:
        out.append(f"the guide clip was cut from blockout {clip.get('blockout')}; {bo['v']} is the one in use")
    if other := model.other_guide(job):
        out.append(other)
    if without:
        out.append(f"the scene {sc.get('name') or sc['id']} has no {names_.listed(without, 'or')} yet: a video is generated without them too")
    return out


def open_items(L: Ledger, sc: dict):
    """The take of each job that waits for the director: (rung, what, command). Nothing else waits on them in the ledger."""
    p = L.cli
    for jb in sc["jobs"]:
        for t in cut.to_pick(L.data, sc, jb):
            yield ("take", f"{jb['id']} take {t['n']}",
                   f'fp take {p} {jb["id"]} {t["n"]} approve|reject [--note "..."] [--t SEC]')


def next_step(L: Ledger, film: dict | None = None, picks: bool = True, live: dict | None = None) -> str:
    """next_work as a line: 'NEXT: step N/6 <the step> | <scene> <rung>: <what to do>'."""
    rung, what = next_work(L, film, picks, live)
    return f"NEXT: {step(rung)} | {what}" if rung else f"NEXT: {what}"


def film_step(L: Ledger, film: dict, live: dict | None = None) -> str:
    """The film's step: the step of its next work, so the film line and the next line cannot differ (cut once the film
    is done)."""
    return step(next_work(L, film, live=live)[0] or "finish")


def next_work(L: Ledger, film: dict | None = None, picks: bool = True, live: dict | None = None) -> tuple[str | None, str]:
    """(rung, '<scene> <rung>: <what to do>') for the world (film None: films in order, what waits for the director first
    everywhere; picks False: what comes next beside it) or one film: standing.Things.needs, with how each is done from the command
    line. The rung is None once everything is done. live: standing.Things."""
    all_ = standing.Things(the_tool(), L, live)
    films = [film] if film else films_in_order(L.data)
    strays = [] if film else orphan_scenes(L.data)
    if not films and not strays:
        return "story", f"(no film): fp film {L.cli} add --title T"
    needs = [n for f in films for n in all_.needs(f)] + [n for sc in strays for n in all_.needs_of(sc)]
    asks = [n for n in needs if n.act in ("watch", "look", "fetch")]
    for n in (asks if picks else []) + [n for n in needs if n not in asks and not n.passed]:
        return n.rung, how_to(L, n)
    if coming := all_.coming([sc for f in films for sc in film_scenes(L.data, f)] + strays):
        return "draft", f"{', '.join(coming)} is being made: nothing to do until it is here"
    return None, "done: every scene has its versions in the cut and the film is finished"


def how_to(L: Ledger, need: standing.Need) -> str:
    """How a need is met from the command line."""
    p, data, rung = L.cli, L.data, need.rung
    kind, _, ident = need.key.partition(":")
    film = next((f for f in data.get("films") or [] if f["id"] == need.film), None)
    flag = film_flag(data, film) if film else ""
    if rung in FILM_KINDS:
        scope, what = film_scope(data, film), {"story": "the story in prose", "script": "the script, scene by scene"}[rung]
        return f"{scope} {rung}: write {what} (markdown), then fp art {p} {scope} {rung} add {words_hint(rung + '.md')}"
    if rung == "finish":
        where = "(all scenes)" if not flag else f"(film {film['id']}, all scenes)"
        return (f"{where} finish: every shot is in the cut; when the film is done the director presses \"This film is finished\" on Cut "
                f"(fp gate {p} finish pass{flag})")
    if kind == "film":
        return (f'(no scenes) beats: add the first scene: fp scene {p} add s01 --name "..."{flag} then '
                f"/cinematic-director stage 1 and fp art {p} s01 beats add {words_hint('beats.md')}")
    sid = need.scene
    sc = find_scene(data, sid)
    say = lambda rest: f"{sid} {rung}{rest}"  # noqa: E731
    if need.act == "watch":
        jid, _, n = ident.rpartition("/")
        return say(f": the director picks version {n} of {jid} -> "
                   + next(cmd for _, what, cmd in open_items(L, sc) if what == f"{jid} take {n}"))
    if need.act in ("look", "fetch"):
        return say(f": {ident} {standing.ASKS[next((k for k, (act, w) in standing.ASKS.items() if need.words.endswith(w)), 'failed')][1]}"
                   f"{'. ' + need.why if need.why else ''}")
    if rung == "beats":
        return say(f": /cinematic-director stage 1 (purpose card + beats), beats_check.py --beats-only, "
                   f"then fp art {p} {sid} beats add {words_hint('beats.md')}")
    if rung == "plan":
        if kind == "beat":
            return say(f": beat {ident.rpartition('/')[2]} is in no shot: fp shot {p} {sid} add ... --beats N, or fp shot {p} {sid} set <shot> --beats N,M")
        return say(f": /cinematic-director stage 2 (shot table, floor plan, runtime, Track), "
                   f"beats_check.py, then fp plan {p} {sid} add {words_hint('plan.md')}")
    if rung == "stills":
        return say(f": shot stills and the location look rendered with Krea 2 from the plan "
                   f"(render_recipes.py --out stills/{sid}/vNNN), one note at a time with the director, "
                   f"then fp art {p} {sid} stills add stills/{sid}/vNNN")
    if rung == "previs":
        return say(f" (track full): /blender-previs from the stills then fp art {p} {sid} "
                   f"previs add <previs/{sid}/vNNN>; the director judges the contact sheet and animatic, notes with --t")
    if rung == "blockout":
        return say(f" (track {track(sc)}): /blender-blockout then fp art {p} {sid} blockout add "
                   f"<blockout/{sid}/guide_vNNN.mp4>; the director watches the labelled copy with the hand-off sheet")
    if rung == "refs":
        return say(f": a picture of {ident} (a location plate: pipelines/film/05-location-sheets/plate-workflow.md): fp {kind} {p} set \"{ident}\" "
                   f"--{OWNED[kind][1]} <file>, or a set for the scene: fp art {p} {sid} refs add <refs folder>")
    if rung == "prompt" and need.act == "add":
        bare = shots_without_job(L.data, sc)
        cover = f" for {', '.join(bare)}" if bare else ""
        cur = current(slot("scene", sc, "blockout"))
        if cur is None:
            return say(f" (track {track(sc)}): fp job {p} {sid} add <jid> --shots ... --duration S "
                       f"--target {'|'.join(TARGETS)}{cover}, then the target's prompt skill and "
                       f"fp art {p} <jid> prompt add {words_hint('prompt.txt')}")
        return say(f": slice blockout {cur['v']} (slice_jobs.py, 10-15 s clips; --out jobs/<jid> for "
                   f"one clip, jobs/_slices_{sid}_vNNN for several, each then its own jobs/<jid>/) "
                   f"then fp job {p} {sid} add <jid> --clip <clip.mp4> --shots ... --route ... --duration S{cover}")
    target = next(jb for jb in sc["jobs"] if jb["id"] == ident).get("target")
    if rung == "prompt":
        m = paid.PAID.get(target)
        if m and m.timed:
            return say(f": /{m.skill} from fp brief {p} {ident}, then fp art {p} {ident} prompt add {words_hint('prompt.txt')}")
        return say(f": /seedance-prompt-writing from the hand-off sheet, prompt_lint.py, then "
                   f"fp art {p} {ident} prompt add {words_hint('prompt.txt')}")
    if rung == "draft":
        if target == OWN:
            return say(f": {ident} takes the director's own video, which they add to it on the desk's Takes page")
        return say(f": dry-run {ident} for the price line, run it on the user's go-word; the runner "
                   f"registers the version (by hand: fp take {p} {ident} add <take.mp4> --usd X --request-id ID)")
    if need.why:
        return say(f": {ident} needs a new version ({need.why.rstrip('.')}): run it again on the user's go-word (the runner registers the version)")
    return say(f": no version of {ident} is in the cut; apply the fix-ladder rung from the last "
               f"rejection, then run it again on the user's go-word (the runner registers the version)")


def over_by(spent: float, limit: float | None) -> float | None:
    """Dollars past a budget or a cap, or None: within it, on it, or none set. The one comparison behind every "over" that
    is shown: both sides to the cent first, so a sum of floats never puts a film a hair past its budget."""
    past = 0 if limit is None else round(round(spent, 2) - round(limit, 2), 2)
    return past if past > 0 else None


def off_ledger(L: "Ledger") -> list[dict]:
    """What is paid for and the ledger does not hold (money.outside)."""
    if L.outside is None:
        L.outside = money_.read(L.data, L.dir)
    return money_.outside(L.data, L.outside)


def world_spend(L: "Ledger") -> dict:
    """The world's money to the cent: {takes, costs, outside (off_ledger), total, unpriced}."""
    return money_.of_world(L.data, off_ledger(L))


def spend_parts(s: dict) -> str:
    return (f"versions {money(s['takes'])} + other costs {money(s['costs'])}"
            + (f" + versions not in the ledger {money(s['outside'])}" if s["outside"] else ""))


def format_line(data) -> str:
    r = data.get("route") or {}
    return (f"a new film starts with {film_format.words(film_format.of(data, None))} | route video {r.get('video')} via {r.get('platform')}, "
            f"stills {r.get('stills')}, previs {r.get('previs')}")


def vcell(sl: dict) -> str:
    c = current(sl)
    return version_words(c) if c else "-"


def vnext(sl: dict) -> str:
    """The next version's number where the list alone would mislead, since a removed number is not given again."""
    return f" (next is v{next_vnum(sl)})" if next_vnum(sl) != next_vnum({"versions": sl["versions"]}) else ""


def vline(sl: dict) -> str:
    return vcell(sl) + vnext(sl)


def take_summary(data, sc: dict, jb: dict) -> str:
    return ", ".join(f"#{t['n']} {cut.verdict(data, sc, jb, t)} {money(t.get('usd'))}" for t in jb["takes"])


def slot_counts(sl: dict) -> str:
    n = Counter(x.get("verdict") for x in sl["versions"])
    rest = [f"{MARK_WORDS.get(k, k)} {n[k]}" for k in ("approved", "superseded", "rejected", "retired") if n[k]]
    return f"current {vcell(sl):<12} versions {len(sl['versions'])}" + (f": {', '.join(rest)}" if rest else "")


def clip_cell(sc: dict, jb: dict) -> str:
    c, bo = jb.get("clip"), current(slot("scene", sc, "blockout"))
    if not c:
        return "no blockout clip"
    return (f"clip {Path(c['path']).name} (blockout {c.get('blockout')}"
            + (f"; {bo['v']} is in use)" if bo and bo["v"] != c.get("blockout") else ")"))


def project_line(data) -> str:
    """'project: story v1 kept | script - | song - | library 3 | learnings 1 open, 2 kept, 0 dropped'; the story
    and script are the only film's (with several films each film's line carries its own)."""
    n = Counter(x.get("state") for x in data.get("learnings") or [])
    films = data.get("films") or []
    own = (f"story {vline(slot('film', films[0], 'story'))} | script {vline(slot('film', films[0], 'script'))} | "
           if len(films) == 1 else "")
    return (f"project: {own}song {vline(slot(PROJECT, data, 'song'))} | "
            f"library {len(data.get('library') or [])} | learnings {n['open']} open, {n['kept']} kept, "
            f"{n['dropped']} dropped")


def song_against_plan(song_s, planned_s) -> str:
    """' (7.2 s longer than the plan)' where a film's finished song and its planned shots differ by a second or more."""
    if not song_s or not planned_s or abs(d := float(song_s) - float(planned_s)) < 1:
        return ""
    return f" ({num(round(abs(d), 1))} s {'longer' if d > 0 else 'shorter'} than the plan)"


def film_line(L: Ledger, film: dict) -> str:
    """'film f01 "Title"  [step 3/6 storyboard | 2 scene(s), 12 s planned of 36 s | story v1 | script - |
    finish -]'."""
    f = film_facts(L, film["id"])
    target = f" of {num(f['target_length_s'])} s" if f["target_length_s"] else ""
    return (f"film {film['id']} \"{film.get('title')}\"  [{f['step']} | {len(f['scenes'])} scene(s), "
            f"{num(round(f['planned_s'], 3))} s planned{target} | story {vline(slot('film', film, 'story'))} | "
            f"script {vline(slot('film', film, 'script'))} | finish {(cuts.finished(film) or {}).get('state') or '-'}"
            f" | spend {money(f['spend']['total'])}"
            + (f" of {money(f['budget_usd'])} budget" if f["budget_usd"] is not None else "")
            + (f" | finished song \"{song['label']}\"" + (f", {num(song['seconds'])} s" if song.get("seconds") else "")
               + song_against_plan(song.get("seconds"), f["planned_s"]) if (song := film_format.song_file(film)) else "")
            + f" | format {film_format.words(film_format.of(L.data, film), 'target_length_s')}"
            + f" | waiting {f['waiting']}]")


def status_lines(L: Ledger, with_next: bool = True, film: dict | None = None) -> list[str]:
    """The world's status grouped by film (film None), or one film's."""
    data = L.data
    spent = world_spend(L)
    unpriced, unread = spent["unpriced"], money_.unread(off_ledger(L))
    out = [f"{data.get('title')} [{data.get('project')}]  updated {data.get('updated')}",
           format_line(data),
           f"spend {money(spent['total'])} to date = {spend_parts(spent)} "
           f"(a version's usd is spend; cost entries are extra items, summed once)"
           + (f"; {unpriced} version(s) unpriced" if unpriced else "")
           + (f"; not known, because it cannot be read: {', '.join(unread)}" if unread else "")]
    bible = data["bible"]
    out.append(f"bible: cast {', '.join(bible.get('cast') or {}) or '-'} | "
               f"locations {', '.join(bible.get('locations') or {}) or '-'}")
    states = asset_counts(data)
    out.append("assets: " + " | ".join(f"{what} " + (", ".join(f"{n[s]} {s}" for s in ASSET_STATES if n[s]) or "0")
                                       for what, n in states.items()))
    out.append(project_line(data))
    gates = [f"{k} {g.get('state')}" for k, g in data["gates"].items()]
    gates += [f"finish{'' if len(data.get('films') or []) == 1 else ' ' + f['id']} {done.get('state')}"
              for f in films_in_order(data) if (done := cuts.finished(f))]
    if gates:
        out.append("gates: " + ", ".join(gates))
    noted = [f"{who} {len(text)} characters" for who, text in
             [("world", background_of(data))] + [(f["id"], background_of(f)) for f in ([film] if film else films_in_order(data))]
             if text]
    if noted:
        out.append(f"background: {', '.join(noted)} -> fp background {L.cli} [--film F]")
    groups = [(f, film_scenes(data, f, parked=True)) for f in ([film] if film else films_in_order(data))]
    if not film and orphan_scenes(data):
        groups.append((None, orphan_scenes(data)))
    for owner, scenes in groups:
        out.append(film_line(L, owner) if owner else "(scenes in no film)")
        out += _scene_status(L, scenes)
    if with_next:
        out.append(next_step(L, film))
    return out


def _scene_status(L: Ledger, scenes: list[dict]) -> list[str]:
    data, out = L.data, []
    for sc in scenes:
        if sc.get("parked"):
            out.append(f"{sc['id']} {sc.get('name', '')}  [parked: kept, not in the film -> fp scene {L.cli} unpark {sc['id']}]")
            continue
        tr = sc.get("track") or "unset (full by default)"
        out.append(f"{sc['id']} {sc.get('name', '')}  [{scene_step(L, sc)} | status {sc.get('status', 'setup')} | "
                   f"track {tr}]")
        for kind in KINDS["scene"]:
            sl = slot("scene", sc, kind)
            if not sl["versions"]:
                out.append(f"  {kind:<8} -{vnext(sl)}" + ("" if kind in ladder(sc) else "  (skipped: quick track)"
                                                 if track(sc) == "quick" else "  (optional on the direct track)"))
                continue
            out.append(f"  {kind:<8} {slot_counts(sl)}{vnext(sl)}")
            if ref_line(current(sl)):
                out.append(f"  {'':<8} {sl['current']} {ref_line(current(sl))}")
        for kind in LEGACY["scene"]:
            sl = (sc.get("artifacts") or {}).get(kind)
            if sl and sl.get("versions"):
                out.append(f"  History: {kind} (retired rung, off the ladder) {slot_counts(sl)}")
        shots = sc["shots"]
        parts = []
        for kind, label in (("board", "boards"), ("paint", "paint")):
            sls = [slot("shot", sh, kind) for sh in shots]
            parts.append(f"{label} {sum(1 for s in sls if s['versions'])}/{len(shots)} "
                         f"kept {sum(1 for s in sls if (current(s) or {}).get('verdict') == 'approved')}")
        out.append(f"  shots    {len(shots)}: " + " | ".join(parts) if shots else "  shots    0")
        sound = Counter(x.get("kind") for x in cuts.sounds(data, sc))
        if sound:
            out.append("  audio: " + ", ".join(f"{sound[k]} {k}" for k in AUDIO_KINDS if sound[k]))
        mo = motion(sc)
        out.append(f"  motion   {mo['mode']}" + (f": {mo['note']}" if mo["note"] else ""))
        n_lines, n_cur = line_counts(data, sc)
        if n_lines:
            out.append(f"  lines    {n_lines} ({n_cur} with a current sound)")
        live = {jb["id"] for jb in ladder_jobs(data, sc)}
        for jb in sc["jobs"]:
            out.append(f"  take {jb['id']} [{','.join(jb.get('shots', []))}] {job_grade(jb)} "
                       f"{jb.get('target') or '-'} {jb.get('route')} {num(jb.get('duration_s') or 0)} s  "
                       + ("" if track(sc) == "direct" else clip_cell(sc, jb) + "  ")
                       + f"refs {len(jb['refs']) if isinstance(jb.get('refs'), list) else 0}  prompt {vcell(slot('job', jb, 'prompt'))}  "
                       f"versions {len(jb['takes'])}" + (f": {take_summary(data, sc, jb)}" if jb["takes"] else "")
                       + ("  [archived]" if jb.get("archived") else "" if jb["id"] in live else f"  ({replaces_words(open_)})" if (open_ := replacing(data, sc, jb))
                          else f"  (a rehearsal of {jb['rehearses']})" if jb.get("rehearses")
                          else "  (its shots are carried by another take)" if jb.get("shots")
                          else "  (names no shots)"))
        for jb in sc["jobs"]:
            out += [f"  notice: {x}" for x in same_failure_notices_job(jb)]
        if not sc["jobs"]:
            out.append("  takes    -")
    return out


def film_facts(L: Ledger, fid: str) -> dict:
    """What a film adds up to: its scenes in order, planned seconds (the sum of scene_planned_s), spend (takes of its
    jobs + costs naming its jobs + its jobs' takes the ledger does not hold), over (dollars past its budget), takes waiting on the director, its step."""
    data = L.data
    film = find_film(data, fid)
    scenes, whole = film_scenes(data, film), film_scenes(data, film, parked=True)  # what a parked scene cost stays the film's
    out = [jb for x in data.get("removed") or [] if x.get("film") == fid for jb in x["jobs"]]  # what it cost stays the film's
    jids = {jb["id"] for sc in whole for jb in sc["jobs"]} | {jb["id"] for jb in out}
    takes = [t for jb in (*(jb for sc in whole for jb in sc["jobs"]), *out) for t in jb["takes"]]
    spent = money_.add_up(takes, [c for c in data["costs"] if c.get("job") in jids],
                          [r for r in off_ledger(L) if r["film"] == film["id"]])
    waiting = sum(1 for sc in scenes for _ in open_items(L, sc))
    st = film_step(L, film)
    return {"id": film["id"], "title": film.get("title"), "about": film.get("about") or "", "order": film.get("order"),
            "background_characters": len(background_of(film)), "forked_from": forks.parent(data, film),
            "target_length_s": film_target(data, film), "format": film_format.of(data, film), "budget_usd": film.get("budget_usd"),
            "over": over_by(spent["total"], film.get("budget_usd")), "scenes": [sc["id"] for sc in scenes], "parked": [sc["id"] for sc in whole if sc.get("parked")],
            "review_arrivals": reviews_arrivals(L, film),
            "planned_s": num(round(sum(scene_planned_s(L, sc) or 0 for sc in scenes), 3)),
            "spend": spent, "removed": {"takes": (n := sum(len(jb["takes"]) for jb in out)),
                                        "usd": round(money_.paid([t for jb in out for t in jb["takes"]])[0], 2)} if out else None,
            "waiting": waiting, "step": st, "step_key": step_key(st), "finish": cuts.finished(film)}


def reviews_arrivals(L: Ledger, film: dict) -> str | None:
    """Since when what the director adds to the film goes to Gemini by itself, or None: the switch is off."""
    return film[arrivals.FIELD].get("on_since") if arrivals.since(L.data, film, L.dir) is not None else None


def film_target(data, film: dict) -> float | None:
    """The film's target length; None when it has none."""
    return film_format.of(data, film)["target_length_s"]


def asset_counts(data) -> dict:
    """{"cast"|"places"|"props"|"locks"|"library": Counter of states}."""
    bible = data["bible"]
    return {what: Counter(state_of(x) for x in items) for what, items in (
        ("cast", (bible.get("cast") or {}).values()), ("places", (bible.get("locations") or {}).values()),
        ("props", (bible.get("props") or {}).values()),
        ("locks", data.get("locks") or []), ("library", library_of(data)))}


def same_failures(job: dict) -> list[str]:
    """The symptoms two or more rejected takes of the job share since its most recent approved take (an approval,
    later superseded or not, clears the count), in table order."""
    n = Counter(k for t in cut.since_picked(job) if t.get("verdict") == "rejected"
                for k in dict.fromkeys(t.get("symptoms") or []))
    return [k for k in SYMPTOMS if n[k] >= 2]


def same_failure_notices_job(job: dict) -> list[str]:
    return [f"Same failure twice on {job['id']} ({SYMPTOMS[k]['label']}): change one thing before another version, or "
            f"step up one rung." for k in same_failures(job)]


arrivals = sibling("arrivals")
forks = sibling("forks")


def background_of(owner: dict) -> str:
    """The world's or a film's background: backstory and context in the director's words ("" when absent). Apart from
    `notes`, which everywhere is a list of dated notes."""
    v = owner.get("background")
    return v if isinstance(v, str) else ""


def _sha_now(f: Path) -> tuple[str | None, int | None, bool]:
    try:
        if f.is_file():
            return file_sha1(f), f.stat().st_size, True
    except OSError:
        pass
    return None, None, False
