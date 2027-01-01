"""What a shot and a take still need before they are made."""
from __future__ import annotations

import re
from collections import Counter

from film_production.core import cut, cuts, files as files_, film_format, guises, requests_store, shelf
from film_production.core import money as money_
from film_production.ledger.find import motion, resolve_scope, version_words
from film_production.ledger.shotlist import sibling
from film_production.ledger.shots import line_heard, line_voice
from film_production.ledger.state import film_facts, off_ledger, over_by, same_failure_notices_job, world_spend
from film_production.ledger.store import (
    Ledger, casting, current, film_scenes, films_in_order, find_film, find_scene, library_of, links, orphan_scenes, picture_there, real_designs, scenes_in_order,
    slot, state_of, styles, track)
from film_production.ledger.takes import job_scene, send_facts
from film_production.ledger.words import OWN, SYMPTOMS, refusal, the_tool


def film_budget(L: Ledger, jid: str, adding: float | None) -> dict | None:
    """A job's film against its budget with `adding` dollars more: {film, title, usd (None: no budget set), spent, after,
    over: dollars past the budget or None, unpriced}. None: the job's scene is in no film. It informs, it never refuses:
    the job's cap in the take log is what stops a take."""
    fid = next((sc.get("film") for sc in L.data["scenes"] for jb in sc["jobs"] if jb["id"] == jid), None)
    if not fid:
        return None
    f = film_facts(L, fid)
    usd, spent = f["budget_usd"], f["spend"]["total"]
    after = round(spent + (adding or 0), 2)
    return {"film": fid, "title": f["title"], "usd": usd, "spent": spent, "after": after, "over": over_by(after, usd),
            "unpriced": f["spend"]["unpriced"]}


def spend_facts(L: Ledger) -> dict:
    """The world's money, every dollar in one place: {total, takes, costs, outside_usd, unpriced, films: [film_facts' id,
    title, budget_usd, over, spend + jobs + outside], loose: [jobs of scenes in no film], other: [cost entries that name no
    film's job], outside: [off_ledger's of no known film]}. A job: {id, scene, takes, unpriced, usd, logged_usd (its takes
    only the take log holds), cap_spent (what its cap counts), costs: [its cost entries]}. removed: the films that were removed
    and had takes, {id, title, date, takes, usd, unpriced}. total is the films' totals + loose + removed + other + outside."""
    data = L.data
    whole, off = world_spend(L), off_ledger(L)

    def jobs(scenes: list[dict]) -> list[dict]:
        return [{"id": jb["id"], "scene": sc["id"], "takes": len(jb["takes"]),
                 "unpriced": (own := money_.paid(jb["takes"]))[1], "usd": round(own[0], 2),
                 "logged_usd": round(sum(r["usd"] or 0 for r in off if r["job"] == jb["id"] and r["state"] == "log"), 2),
                 "cap_spent": money_.cap_total(money_.against_cap(data, L.outside, jb["id"])),
                 "costs": [c for c in data["costs"] if c.get("job") == jb["id"]]}
                for sc in scenes for jb in sc["jobs"]]

    films = [{**{k: f[k] for k in ("id", "title", "budget_usd", "over", "spend", "removed")},
              "jobs": jobs(film_scenes(data, find_film(data, f["id"]), parked=True)), "outside": [r for r in off if r["film"] == f["id"]]}
             for f in (film_facts(L, x["id"]) for x in films_in_order(data))]
    loose = jobs(orphan_scenes(data))
    named = {jb["id"] for group in (*(f["jobs"] for f in films), loose) for jb in group} | {
        jb["id"] for x in data.get("removed") or [] if x.get("film") in {f["id"] for f in films} for jb in x["jobs"]}
    known = {f["id"] for f in films}
    return {"total": whole["total"], "takes": whole["takes"], "costs": whole["costs"], "outside_usd": whole["outside"],
            "unpriced": whole["unpriced"], "films": films, "loose": loose, "removed": removed_spend(data),
            "outside": [r for r in off if r["film"] not in known], "other": [c for c in data["costs"] if c.get("job") not in named]}


def removed_spend(data) -> list[dict]:
    """What was removed and had takes, with what those cost: it stays in the world's spend. What was in a film that is still
    there is in that film's spend instead (film_facts)."""
    out, films = [], {f["id"] for f in data.get("films") or []}
    for f in requests_store.removed(data):
        if f.get("film") in films:
            continue
        takes = [t for jb in f["jobs"] for t in jb["takes"]]
        if takes:
            usd, unpriced = money_.paid(takes)
            out.append({**{k: f.get(k) for k in ("id", "title", "date")}, **({"kind": f["kind"]} if f.get("kind") else {}), "takes": len(takes), "usd": round(usd, 2),
                        "unpriced": unpriced})
    return out


def same_failure_notices(data, film: dict | None = None) -> list[str]:
    scenes = film_scenes(data, film) if film else scenes_in_order(data)
    return [x for sc in scenes for jb in sc["jobs"] for x in same_failure_notices_job(jb)]


def job_cast_places(data, job: dict) -> tuple[list[str], list[str]]:
    """The cast names and places of the job's shots, in shot order, each once."""
    sc = job_scene(data, job)
    shots = [sh for sh in sc["shots"] if sh["id"] in (job.get("shots") or [])]
    return (list(dict.fromkeys(n for sh in shots for n in sh.get("cast") or [])),
            list(dict.fromkeys(x for sh in shots if (x := guises.place_of(sc, sh)))))


def job_props(data, job: dict) -> list[str]:
    """The props of the job's shots, each once."""
    return list(dict.fromkeys(n for sh in job_scene(data, job)["shots"] if sh["id"] in (job.get("shots") or []) for n in guises.props_of(sh)))


def prompt_text(L: Ledger, job: dict) -> tuple[str | None, str | None]:
    """(the job's current prompt text, its version); (None, v or None) when there is none or it cannot be read."""
    cur = current(slot("job", job, "prompt"))
    if cur is None:
        return None, None
    try:
        return files_.text(files_.named(L.dir, cur["path"]), "replace", L.data), cur["v"]
    except (OSError, files_.Outside):
        return None, cur["v"]


def lock_goes(data, k: dict, job: dict) -> bool:
    """Whether fixed words belong in a job's prompt: those of its shots' cast, places and props, and the world's own of the lens."""
    cast, places = job_cast_places(data, job)
    owner = k.get("owner")
    return owner in cast or owner in places or owner in job_props(data, job) if owner else k.get("kind") == "lens"


def locks_for_job(L: Ledger, job: dict) -> list[dict]:
    """The locks that apply to a job: those owned by a cast member or place of its shots, plus the world's ownerless
    lens locks; `present`: whether the current prompt holds the lock's words (whitespace collapsed, case kept), None
    with no readable prompt."""
    text, _ = prompt_text(L, job)
    flat = " ".join(text.split()) if text is not None else None
    out = []
    for k in L.data.get("locks") or []:
        if lock_goes(L.data, k, job):
            out.append({"id": k["id"], "kind": k.get("kind"), "owner": k.get("owner"), "title": k.get("title") or "",
                        "state": state_of(k),
                        "present": None if flat is None else " ".join((k.get("text") or "").split()) in flat})
    return out


def film_of_job(data, job: dict) -> dict | None:
    """The film a job's scene is in; in a world with one film, that one."""
    films, fid = data.get("films") or [], (job_scene(data, job) or {}).get("film")
    return next((f for f in films if f["id"] == fid), films[0] if len(films) == 1 else None)


def lock_notices(L: Ledger, job: dict) -> list[str]:
    """A locked lock, or the film's style, whose words are not in the job's prompt: a notice."""
    text, v = prompt_text(L, job)
    style = styles.chosen(L.data, film_of_job(L.data, job))[0]
    words = " ".join(((style or {}).get("words") or "").split())
    said = [f"The style {style['title']} is in use and its words are not in take {job['id']}'s prompt {v}."] \
        if words and text is not None and words not in " ".join(text.split()) else []
    return said + [f"Lock {x['id']} ({x['kind']}" + (f" of {x['owner']}" if x["owner"] else "") + f") is locked and its words "
            f"are not in take {job['id']}'s prompt {v}." for x in locks_for_job(L, job)
            if x["state"] == "locked" and x["present"] is False]


def real_notices(data, job: dict) -> list[str]:
    """A design of the job's shots or references that is from a real game or world and has no source picture: a notice,
    never a gate."""
    return real_designs.missing(data, *job_cast_places(data, job), [r.get("ref") for r in job.get("refs") or []], job_props(data, job))


def take_route(data, job: dict, take: dict) -> list[dict]:
    """For each symptom of a take: its step and where it points: the cast member, place or lock of the job's shots
    when one can be named, else the table's words."""
    cast, places = job_cast_places(data, job)
    sc = job_scene(data, job)
    locks = data.get("locks") or []

    def lk(kind, owners=None):
        return [k["id"] for k in locks if k.get("kind") == kind
                and (k.get("owner") in owners if owners is not None else not k.get("owner"))]

    cur = current(slot("job", job, "prompt"))
    prompt = f"take {job['id']}'s prompt" + (f" {cur['v']}" if cur else "")
    shots = ", ".join(job.get("shots") or [])
    bo = current(slot("scene", sc, "blockout")) if sc and track(sc) != "direct" else None
    blockout = (f"{sc['id']}'s blockout " + (bo["v"] if bo else "(no version yet)")) if sc and track(sc) != "direct" \
        else None
    out = []
    for key in take.get("symptoms") or []:
        s = SYMPTOMS.get(key) or SYMPTOMS["other"]
        items, where = [], None
        if key == "identity" and cast:
            items = [f"cast:{n}" for n in cast] + lk("behaviour", cast)
            where = f"the sheet of {', '.join(cast)}" + (f"; behaviour lock {', '.join(lk('behaviour', cast))}"
                                                        if lk("behaviour", cast) else "")
        elif key == "place" and places:
            items = [f"location:{n}" for n in places] + lk("light", places)
            where = f"the plate of {', '.join(places)}" + (f"; light lock {', '.join(lk('light', places))}"
                                                          if lk("light", places) else "")
        elif key == "look" and (lk("light", places) or lk("lens")):
            items = lk("light", places) + lk("lens")
            where = "light lock " + ", ".join(lk("light", places)) if lk("light", places) else ""
            where = "; ".join(x for x in (where, "lens lock " + ", ".join(lk("lens")) if lk("lens") else "") if x)
        elif key == "voice" and lk("voice", cast):
            items = lk("voice", cast)
            where = f"voice lock {', '.join(items)}, then the lines against the seconds of {shots}"
        elif key in ("staging", "camera", "missing"):
            what = {"staging": "position, scale and facing", "camera": "its camera",
                    "missing": "every event the audience must see"}[key]
            if blockout:
                items, where = [f"rung:{sc['id']}/blockout"], f"{blockout}: {what}"
            else:
                items = [f"job:{job['id']}"]
                where = f"{prompt}: " + {"staging": "the measured positions", "camera": "the camera line",
                                          "missing": "the beat line"}[key]
        elif key == "pacing" and sc:
            items, where = [f"rung:{sc['id']}/plan", f"rung:{sc['id']}/beats"], \
                f"{sc['id']}'s plan or beats, then the pre-vis"
        elif key in ("acting", "artefact"):
            items, where = [f"job:{job['id']}"], f"{prompt}: {s['first'][0].lower()}{s['first'][1:]}"
        elif key == "sound" and sc and (cuts.sounds(data, sc) or any(film_format.song_file(f) for f in data.get("films") or [] if f["id"] == sc.get("film"))):
            items, where = [f"timeline:{sc['id']}"], f"the sound laid under {sc['id']}"
        out.append({"key": key, "label": s["label"], "step": s["step"], "first": s["first"],
                    "where": where or s["first"], "points_at": items})
    return out


NEED_STEP = {"stills": 2, "cast": 3, "place": 3, "prop": 3, "look": 3, "voice": 3, "line": 3, "guide": 3, "wanted": 3,
             "motion": 4, "prompt": 4}  # the need's step (index in STEP_NAMES), for `earliest`


def _need(key, kind, label, exists, state=None, own_job=None, note="", optional=False) -> dict:
    """One need of a shot. `optional`: a lock, stills, a pre-vis or a blockout (a run starts without them): never missing, never the earliest."""
    return {"key": key, "kind": kind, "label": label, "exists": bool(exists), "state": state, "own_job": own_job,
            "note": note, "optional": optional}


def line_shot(sc: dict, ln: dict) -> str | None:
    """The shot whose seconds hold a spoken line's time (the first on a shared edge); None with no time or no shot."""
    t = ln.get("at_s")
    if t is None:
        return None
    return next((sh["id"] for sh in sc["shots"] if isinstance(sh.get("range_s"), list) and len(sh["range_s"]) == 2
                 and float(sh["range_s"][0]) <= float(t) <= float(sh["range_s"][1])), None)


def readiness(L: Ledger, film: str | None = None, scene: str | None = None, job: str | None = None) -> dict:
    """What each shot needs, what exists, its state, what is its own job (a read: writes nothing, blocks nothing).
    {"films": [{"id", "title", "counts", "scenes": [{"id", "name", "track", "counts", "needs", "shots": [...]}]}]};
    per shot its needs in story order, its job, draft and final readiness, the earliest missing need, cautions.
    A lock need is optional: one that does not exist is listed last as none yet and never counts as missing."""
    data = L.data
    only = None
    if film is not None:  # an unknown film is refused first, with the films listed
        find_film(data, film)
    if job is not None:
        kind_type, jb0, sc0 = resolve_scope(data, job)
        if kind_type != "job":
            raise refusal(f"{job} is a {kind_type}, not a take.")
        scene, only = sc0["id"], set(jb0.get("shots") or [])
    if scene is not None:
        sc0 = find_scene(data, scene)
        groups = [(next((f for f in data.get("films") or [] if f["id"] == sc0.get("film")), None), [sc0])]
        if film is not None and (groups[0][0] or {}).get("id") != film:
            raise refusal(f"Scene {scene} is not in film {film}.")
    else:
        groups = [(f, film_scenes(data, f)) for f in ([find_film(data, film)] if film else films_in_order(data))]
        if film is None and orphan_scenes(data):
            groups.append((None, orphan_scenes(data)))
    cast_book, places = data["bible"].get("cast") or {}, data["bible"].get("locations") or {}
    locks = data.get("locks") or []
    rank = {"locked": 0, "tested": 1, "draft": 2}

    def lock_need(key, kind, label, lkind, owner, own_job=None):
        hits = sorted((k for k in locks if k.get("kind") == lkind and (k.get("owner") or None) == owner),
                      key=lambda k: rank.get(state_of(k), 3))
        k = hits[0] if hits else None
        return _need(key, kind, label, k, state_of(k), own_job, f"lock {k['id']}" if k else "none yet", optional=True)

    def voice_needs(sc, ln):
        v, who = line_voice(data, ln), ln.get("who")
        sound = line_heard(data, sc, ln)
        return [_need(f"voice:{who}", "voice", f"{who}'s voice", v or sound, None, None, v or ("its own file" if sound else "no voice")),
                _need(f"line:{sc['id']}/{ln['id']}", "line", f"{who}: {ln['text'][:50]}", sound, None, None,
                      "a current sound" if sound else "no sound made from this text and voice")]

    out_films = []
    for f, scenes in groups:
        f_counts = Counter()
        out_scenes = []
        for sc in scenes:
            tr, sid = track(sc), sc["id"]
            lines = sc.get("lines") or []
            by_shot: dict[str, list[dict]] = {}
            scene_needs = []
            for ln in lines:
                hit = line_shot(sc, ln)
                if hit is None:
                    scene_needs += voice_needs(sc, ln)
                else:
                    by_shot.setdefault(hit, []).append(ln)
            shots_out, who = [], casting.who_in(the_tool(), L, sc)
            for sh in sc["shots"]:
                if only is not None and sh["id"] not in only:
                    continue
                needs, (shown, loc) = [], who[sh["id"]]
                speakers = {ln.get("who") for ln in by_shot.get(sh["id"], [])}
                for n in shown:
                    e = cast_book.get(n)
                    pic = guises.file(data, e, guises.worn(data, sc, "cast", n))
                    note = ("not in the cast" if e is None else "no sheet" if not pic else
                            pic if picture_there(L, pic) else f"sheet file missing: {pic}")
                    needs.append(_need(f"cast:{n}", "cast", f"{n}'s picture", e and picture_there(L, pic),
                                       state_of(e), "cast sheet", note))
                    needs.append(lock_need(f"cast:{n}:behaviour", "cast", f"{n}'s fixed words for behaviour", "behaviour", n))
                    if n in speakers:
                        needs.append(lock_need(f"cast:{n}:voice", "cast", f"{n}'s fixed words for the voice", "voice", n, "voice lock"))
                if loc:
                    e = places.get(loc)
                    pic = guises.file(data, e, guises.worn(data, sc, "location", loc))
                    note = ("not a place of this world" if e is None else "no plate" if not pic else
                            pic if picture_there(L, pic) else f"plate file missing: {pic}")
                    needs.append(_need(f"place:{loc}", "place", f"{loc}'s picture", e and picture_there(L, pic),
                                       state_of(e), "plate", note))
                    needs.append(lock_need(f"place:{loc}:light", "place", f"{loc}'s fixed words for the light", "light", loc))
                for n in guises.props_of(sh):
                    e = (data["bible"].get("props") or {}).get(n)
                    pic = guises.file(data, e, guises.worn(data, sc, "prop", n))
                    needs.append(_need(f"prop:{n}", "prop", f"{n}'s picture", e and picture_there(L, pic), state_of(e), None,
                                       "not a prop of this world" if e is None else "no picture" if not pic else
                                       pic if picture_there(L, pic) else f"picture file missing: {pic}"))
                needs.append(lock_need("look:lens", "look", "the fixed words for the lens", "lens", None))
                seen = set()
                for ln in by_shot.get(sh["id"], []):
                    for x in voice_needs(sc, ln):
                        if x["key"] not in seen:
                            seen.add(x["key"])
                            needs.append(x)
                for rung, own in ((("previs", "pre-vis"), ("blockout", "blockout")) if tr == "full" else
                                  (("blockout", "blockout"),) if tr == "quick" else ()):
                    c = current(slot("scene", sc, rung))
                    needs.append(_need(f"guide:{sid}/{rung}", "guide", f"the scene's {own}", c, None, own,
                                       version_words(c) if c else "no version", optional=True))  # a run starts without it
                if tr in ("quick", "full"):
                    c = current(slot("scene", sc, "stills"))
                    needs.append(_need(f"stills:{sid}", "stills", "the scene's stills", c, None, "stills",
                                       version_words(c) if c else "no version", optional=True))
                jb = cut.shot_job(data, sc, sh["id"])
                h3 = (jb or {}).get("h3") or {}
                mode = h3.get("continuity") or motion(sc)["mode"]
                if mode in ("context", "chain") and jb and jb.get("target") == "h3":
                    if mode == "context":
                        cf = h3.get("context_from")
                        m = re.fullmatch(r"(.+)/(\d+)", cf or "")
                        there = bool(m and cut.take_ref(data, cf))
                        needs.append(_need(f"motion:{jb['id']}", "motion", "the version it carries on from", there, None,
                                           None, (cf if there else f"{cf} is not a version yet") if cf else "none named"))
                    else:
                        segs = h3.get("segments") or []
                        needs.append(_need(f"motion:{jb['id']}", "motion", "the chain's panels", segs, None, None,
                                           f"{len(segs)} panel(s)"))
                for x in library_of(data):
                    if shelf.to_make(x) and x.get("kind") != "model" and (sid in links(x, "scenes")
                                            or set(links(x, "cast")) & set(shown)
                                            or (loc and loc in links(x, "locations"))
                                            or set(links(x, "props")) & set(guises.props_of(sh))):
                        needs.append(_need(f"wanted:{x['id']}", "wanted", x.get("about") or x["id"], False,
                                           state_of(x), "picture" if x.get("kind") == "image" else None,
                                           f"wanted {x.get('kind')}" + (f", route {x['route']}" if x.get("route") else "")))
                cur = current(slot("job", jb, "prompt")) if jb else None
                own_file = bool(jb) and jb.get("target") == OWN
                notices = (lock_notices(L, jb) + same_failure_notices_job(jb)) if jb else []
                notices += real_designs.missing(data, shown, [loc] if loc else [],
                                                [r.get("ref") for r in (jb or {}).get("refs") or []], guises.props_of(sh))
                p_need = _need(f"prompt:{jb['id'] if jb else sh['id']}", "prompt", "the prompt", cur or own_file, None, None,
                               "no take films this shot yet" if jb is None else
                               f"take {jb['id']} uses the director's own video" if own_file else
                               f"take {jb['id']} prompt {version_words(cur)}" if cur else
                               f"take {jb['id']} has no prompt")
                p_need["notices"] = notices
                needs.append(p_need)
                needs = [x for x in needs if x["exists"] or not x["optional"]] + \
                    [x for x in needs if not x["exists"] and x["optional"]]  # absent locks: last
                if jb:  # the runner's own judgement (run_gate): what stops a run, and what is only listed beside it
                    s = send_facts(L, sc, jb)
                    run = {"ready": not s["problems"], "unmet": s["problems"], "notices": s["notices"]}
                else:
                    run = {"ready": False, "unmet": ["no take films this shot yet"], "notices": []}
                missing = sorted((x for x in needs if not x["exists"] and not x["optional"]),
                                 key=lambda x: NEED_STEP[x["kind"]])
                shots_out.append({
                    "shot": sh["id"], "range_s": sh.get("range_s"), "job": jb["id"] if jb else None, "needs": needs,
                    "run": run,
                    "earliest": dict(missing[0]) if missing else None,
                    "cautions": [{"key": x["key"], "label": x["label"], "state": x["state"]} for x in needs
                                 if x["exists"] and x["state"] in ("draft", "tested")]})
            every = [x for s in shots_out for x in s["needs"]] + scene_needs
            counts = Counter({"shots": len(shots_out), "ready": sum(s["run"]["ready"] for s in shots_out),
                              "missing": len({x["key"] for x in every if not x["exists"] and not x["optional"]}),
                              "cautions": len({x["key"] for x in every
                                               if x["exists"] and x["state"] in ("draft", "tested")})})
            f_counts.update(counts)
            out_scenes.append({"id": sid, "name": sc.get("name"), "track": tr,
                               "counts": {k: counts[k] for k in ("shots", "ready", "missing",
                                                                 "cautions")},
                               "needs": scene_needs, "shots": shots_out})
        out_films.append({"id": f["id"] if f else None, "title": f.get("title") if f else "(scenes in no film)",
                          "counts": {k: f_counts[k] for k in ("shots", "ready", "missing",
                                                              "cautions")}, "scenes": out_scenes})
    return {"films": out_films}


looks = sibling("looks")
bare_media = sibling("bare_media")
krea_prompt = sibling("krea_prompt")
guise = sibling("guise")
pictures = sibling("pictures")
