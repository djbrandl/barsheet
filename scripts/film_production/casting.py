"""Who and what place a shot shows, and the pictures a job sends for them. A shot holds its cast and place; one that was never
given them is read from the scene's plan. `fp` is the ledger module, handed in by the caller."""
from __future__ import annotations

import functools
import re

from film_production.core import cut, guises, h3, model, names
from film_production.core.paid import PAID

HEARS = {**PAID, "h3": h3.MODEL}  # the models that can be sent a sound
SAID = {"she": "she", "her": "she", "hers": "she", "herself": "she", "he": "he", "him": "he", "his": "he", "himself": "he",
        "they": "they", "them": "they", "their": "they", "themselves": "they"}
KEYS = ("cast", "location")
PICTURES = ("character", "location", "look", "prop")  # targets.PICTURE_ROLES: what an H3 prompt counts as <Picture N>
ALONE = ("i2v", "fl2v", "t2v")  # H3 modes that take no reference pictures
SOUNDS = ("voice", "music", "sound")  # targets.AUDIO_ROLES


# ----------------------------------------------------------------------------- who is in a shot
def core(name: str) -> str:
    return re.sub(r"^(the|an?)\s+", "", name.strip(), flags=re.I)


def finder(names, whole: str):
    """names_in(text): the names a text says, in the names' order. A name the whole text writes in capitals (as a plan does)
    counts only so; any other counts in any case."""
    rules = []
    for n in sorted(names, key=len, reverse=True):  # a longer name first: the tailor's shop is not the Tailor
        up = re.compile(rf"(?<!\w){re.escape(core(n).upper())}(?!\w)")
        rules.append((n, up if core(n).upper() != core(n) and up.search(whole) else
                      re.compile(rf"(?<!\w){re.escape(core(n))}(?!\w)", re.I)))

    def names_in(text: str) -> list[str]:
        out = []
        for n, rule in rules:
            text, hits = rule.subn(" ", text)
            if hits:
                out.append(n)
        return [n for n in names if n in out]
    return names_in


@functools.lru_cache(maxsize=1)
def _plans(fp):
    return fp.sibling("beats_check")


def from_plan(fp, L, sc: dict, text: str | None = None) -> dict:
    """{shot id: (cast, place)} as the scene's plan in use tells it: the names in the shot's beats and, where its pronouns
    speak of more people than it names, those the scene named before it. A shot note that names them ([sh010 | NAME]) is
    taken at its word. {} with no plan that reads. text: the plan, when its file is not written yet."""
    data = L.data
    people, places = list(data["bible"].get("cast") or {}), list(data["bible"].get("locations") or {})
    cur = fp.current(fp.slot("scene", sc, "plan"))
    if (cur is None and text is None) or not (people or places):
        return {}
    try:
        text = fp.files_.text(fp.files_.named(L.dir, cur["path"]), "replace", L.data) if text is None else text
    except (OSError, fp.files_.Outside):
        return {}
    bc = _plans(fp)
    plan = bc.load_plan(text)
    beats, rows = dict(plan.beats), {r["id"]: r for r in plan.shots if r.get("id")}
    names_in = finder(people + places, text)
    head = names_in(", ".join(bc.location_names("\n".join(plan.head))))
    here = [sc["location"]] if sc.get("location") and model.maker(sc, "location") == model.HAND else [x for x in places if x in head]
    everyone = [x for x in names_in(" ".join(beats.values())) if x in people]
    out, seen, notes = {}, [], model.of_plan(text)[1]
    for sh in sc["shots"]:
        row = rows.get(sh["id"].removeprefix(f"{sc['id']}_")) or {}
        said = " ".join([*(beats.get(n, "") for n in bc.parse_beat_spec(str(sh.get("beats") or row.get("beats") or "")) or []),
                         str(sh.get("intent") or ""), str(sh.get("action") or "")])
        named = names_in(said)
        who = [x for x in people if x in named]
        if noted := [x for x in names_in(notes.get(sh["id"].removeprefix(f"{sc['id']}_"), {}).get("names", "")) if x in people]:
            who = noted
        spoken = set() if noted else {SAID[w] for w in re.findall(r"[a-z]+", said.lower()) if w in SAID}
        if len(spoken) > len(who):
            who = [x for x in people if x in who or x in (seen if len(seen) >= len(spoken) else everyone)]
        seen += [x for x in who if x not in seen]
        there = [x for x in places if x in named] or here
        out[sh["id"]] = (who, there[0] if there else None)
    return out


def who_in(fp, L, sc: dict) -> dict:
    """{shot id: (cast, place)}: what each shot holds, the place of its scene where it has none of its own, and from the plan what it was
    never given."""
    told = None
    out = {}
    for sh in sc["shots"]:
        cast, place = list(sh.get("cast") or []), guises.place_of(sc, sh)
        by = [k for k in KEYS if model.maker(sh, k)]
        if (not cast and "cast" not in by) or (not place and "location" not in by):
            told = from_plan(fp, L, sc) if told is None else told
            mine = told.get(sh["id"]) or ([], None)
            cast = cast or ([] if "cast" in by else mine[0])
            place = place or (None if "location" in by else mine[1])
        out[sh["id"]] = (cast, place)
    return out


def write_down(fp, L, sc: dict, text: str | None = None) -> int:
    """Give the scene's shots the cast and place its plan tells: those never given any, and those the plan before gave. What
    the director set stays, cleared or not. A place they all have is the scene's. Returns how many shots changed."""
    told = from_plan(fp, L, sc, text)
    is_ = lambda sh: (sh.get("cast"), guises.place_of(sc, sh))  # noqa: E731
    before = {sh["id"]: is_(sh) for sh in sc["shots"]}
    for sh in sc["shots"]:
        if sh["id"] not in told:
            continue
        for key, x in zip(KEYS, told[sh["id"]]):
            made = model.maker(sh, key)
            if x and (made == model.AI or made is None and not sh.get(key)):
                sh[key] = x
                model.mark(sh, [key], model.AI)
                L.made.add((id(sh), key))
    there = {guises.place_of(sc, sh) for sh in sc["shots"]}
    if len(there) == 1 and None not in there and sc.get("location") not in there and model.maker(sc, "location") != model.HAND:
        sc["location"] = there.pop()
        model.mark(sc, ["location"], model.AI)
        L.made.add((id(sc), "location"))
    in_scene(sc)
    return sum(before[sh["id"]] != is_(sh) for sh in sc["shots"])


def in_scene(sc: dict) -> None:
    """A shot says its place only where it is not the scene's."""
    for sh in sc["shots"]:
        if sh.get("location") and sh["location"] == sc.get("location"):
            sh["location"] = None


# ----------------------------------------------------------------------------- the pictures of a job
def subjects(fp, L, sc: dict, shots: list[str], job: dict | None = None) -> list[tuple[str, str]]:
    """What the shots show that has a picture: ("cast" | "location" | "prop", name), in that order, then ("style", rNNN) for the
    example pictures of the style in use. With nobody, no place and no prop in any of them, those the job's prompt names."""
    who = who_in(fp, L, sc)
    mine = [who[s] for s in shots if s in who]
    cast, places = [n for c, _ in mine for n in c], [p for _, p in mine if p]
    things = [n for sh in sc["shots"] if sh["id"] in shots for n in guises.props_of(sh)]
    book = L.data["bible"]
    if not cast and not places and not things and job is not None:
        text = fp.prompt_text(L, job)[0] or ""
        known = [*(book.get("cast") or {}), *(book.get("locations") or {}), *(book.get("props") or {})]
        said = finder(known, text)(text)
        cast, places = [x for x in said if x in (book.get("cast") or {})], [x for x in said if x in (book.get("locations") or {})]
        things = [x for x in said if x in (book.get("props") or {})]
    there = [(what, x) for what, x in dict.fromkeys([("cast", x) for x in cast] + [("location", x) for x in places] + [("prop", x) for x in things])
             if fp.picture_there(L, guises.file(L.data, guises.member(L.data, what, x), guises.worn(L.data, sc, what, x)))]
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    style = fp.styles.chosen(L.data, film)[0]
    lib = {e["id"]: e for e in fp.library_of(L.data)}
    return there + [("style", r) for r in (style or {}).get("refs") or [] if r in lib and fp.picture_there(L, lib[r].get("path"))]


def pictured(fp, L, sc: dict, what: str, name: str) -> dict | None:
    """The library entry a run of this scene sends for a subject: the picture in use of the look it has there."""
    return fp.owned_entry(L, what, name, guises.worn(L.data, sc, what, name))


def shown(fp, L, sc: dict) -> dict[str, dict]:
    """{job: {subject: the library entry of its picture}} as the scene stands."""
    return {jb["id"]: {x: pictured(fp, L, sc, *x)["id"] for x in subjects(fp, L, sc, jb.get("shots") or []) if x[0] in fp.OWNED} for jb in sc["jobs"]}


def follow(fp, L, sc: dict, was: dict[str, dict]) -> str:
    """After the scene names another place or another look (was: shown() before): its runs send the picture of now where they sent the one
    before, in the same place among the others, and none where there is none now. A take keeps its own record of what it was made with. A
    run gets one it never sent as arrived() gives it. What to add to the change's line."""
    now_, told = shown(fp, L, sc), []
    for job in sc["jobs"]:
        old, new, refs = was.get(job["id"]) or {}, now_[job["id"]], job.get("refs") or []
        fresh, before = [x for x in new if x not in old], [dict(r) for r in refs]
        for x, rid in old.items():
            hit = next((r for r in refs if r.get("ref") == rid and r.get("role") == fp.OWNED[x[0]][2]), None)
            if not hit or rid in new.values():
                continue
            to = x if x in new else next((y for y in fresh if y[0] == x[0] == "location"), None)
            if to and all(r.get("ref") != new[to] for r in refs):
                hit["ref"] = new[to]
            else:
                refs.remove(hit)
        if not cut.all_picked(L.data, sc, job):
            add(fp, L, sc, job.get("target"), job.setdefault("refs", []), [x for x in unsent(fp, L, sc, job) if x in fresh])
        if before != (job.get("refs") or []):
            told.append(job["id"])
    return f"; sent by job{'s' if len(told) > 1 else ''} {', '.join(told)}" if told else ""


# ----------------------------------------------------------------------------- the recordings of its lines
def takes_sound(job: dict) -> bool:
    """Whether the job's model takes a sound with it, and the job makes one: the only runs a line's recording is of use to."""
    m = HEARS.get(job.get("target"))
    return bool(m and m.most.get("audio")) and job.get("sound") is not False


def beside(target: str, refs: list[dict]) -> bool:
    """H3 takes a sound only beside a reference picture."""
    return target != "h3" or any(r.get("role") in PICTURES for r in refs)


def pinned(fp, L, sc: dict, job: dict) -> dict[str, list[float]]:
    """{library id: the seconds of the job's file at which it is heard}: the recordings an H3 job holds at their line's own moment. H3
    then says them in that voice at that time; one that is only a reference beside the pictures it hardly follows (tried 2026-12-25).
    A line that no shot's time places is sent as a reference."""
    sent = {r.get("ref") for r in job.get("refs") or [] if r.get("role") == "voice"}
    if job.get("target") != "h3" or not sent or not takes_pictures(sc, job):
        return {}
    starts, out = fp._to_film(L, sc, job).timed(), {}
    for ln in sc.get("lines") or []:
        shot = fp.line_shot(sc, ln)
        if ln.get("clip") in sent and shot in starts and shot in (job.get("shots") or []):
            begins = cut.range_of(next(s for s in sc["shots"] if s["id"] == shot))[0]
            out.setdefault(ln["clip"], []).append(round(starts[shot] + float(ln["at_s"]) - begins, 3))
    return out


def recorded(fp, L, sc: dict, shots: list[str]) -> list[dict]:
    """The scene's lines with a recording that are said in these shots: in whose seconds a line starts, else whose words hold it.
    One that nothing places is said in the scene, so a run of the whole scene has it."""
    lines = [ln for ln in sc.get("lines") or [] if fp.recordings.there(fp, L, ln)]
    if not lines:
        return []
    flat = lambda t: model.flat(t).strip(" .,!?")  # noqa: E731
    says = {s.id: {flat(x) for x in s.says()} for s in model.World(fp, L).scene(sc["id"]).shots}
    at = lambda ln: fp.line_shot(sc, ln) or next((k for k, v in says.items() if flat(ln["text"]) in v), None)  # noqa: E731
    return [ln for ln in lines if (hit := at(ln)) in shots or hit is None and set(says) <= set(shots)]


def heard(fp, L, sc: dict, job: dict) -> list[tuple[str, str]]:
    """The recordings of the lines a job films, as subjects()."""
    return [("line", f"{sc['id']}/{ln['id']}") for ln in recorded(fp, L, sc, job.get("shots") or [])] if takes_sound(job) else []


def clip_of(fp, L, name: str) -> dict:
    """The library entry of a line's recording. name: <scene>/<line>."""
    sid, _, lid = name.partition("/")
    return fp.recordings.of(L.data, fp.find_line(fp.find_scene(L.data, sid), lid)) or {}


def placed(fp, L, name: str) -> bool:
    """Whether a line has its moment in one of its scene's shots. name: <scene>/<line>."""
    sc = fp.find_scene(L.data, name.partition("/")[0])
    return fp.line_shot(sc, fp.find_line(sc, name.partition("/")[2])) is not None


def no_room(fp, L, target: str, refs: list[dict], name: str) -> str | None:
    """Why a job's model takes no such recording beside the sounds the job sends already; None when it does."""
    m, lib = HEARS[target], {e["id"]: e for e in fp.library_of(L.data)}
    sent, new = [lib.get(r.get("ref")) or {} for r in refs if r.get("role") in SOUNDS], fp.recordings.sent_s(clip_of(fp, L, name))
    if not beside(target, refs):
        return f"{m.name} takes one only beside a reference picture"
    if target == "h3" and placed(fp, L, name):  # held at its moment, which is no reference
        return None
    if new > m.limits.sound_s[1]:
        return f"it lasts {new:g} s, and {m.name} takes sounds of up to {m.limits.sound_s[1]:g} s"
    if len(sent) >= m.most["audio"]:
        return f"the job sends {len(sent)} sounds already, as many as {m.name} takes"
    most = m.limits.sounds_s or m.limits.sound_s[1]
    return f"{m.name} takes {most:g} s of sound together" if sum(map(fp.recordings.sent_s, sent)) + new > most else None


def hear(fp, L, sc: dict, job: dict, lines: list[dict] | None = None) -> list[str]:
    """Give a job the recordings of its lines (or of these alone) it does not send yet and its model has room for: their words."""
    only = None if lines is None else {f"{sc['id']}/{ln['id']}" for ln in lines}
    want = [x for x in unsent(fp, L, sc, job) if x[0] == "line" and (only is None or x[1] in only)]
    return add(fp, L, sc, job.get("target"), job.setdefault("refs", []), want)[0]


def aimed(fp, L, sc: dict, job: dict) -> list[str]:
    """After another model was chosen: it gets the recordings when it takes sounds, and does not keep them when it takes none."""
    if takes_sound(job) and takes_pictures(sc, job) and beside(job["target"], job.get("refs") or []):
        return hear(fp, L, sc, job)
    clips = {ln.get("clip") for ln in sc.get("lines") or []} - {None}
    if any(r.get("ref") in clips and r.get("role") == "voice" for r in job.get("refs") or []):
        job["refs"] = [r for r in job["refs"] if not (r.get("ref") in clips and r.get("role") == "voice")]
    return []


def key(what: str, name: str) -> str:
    return f"{what}:{name}"


def shows(fp, data, rid: str) -> set[str]:
    """What a library picture is of, or which line a recording holds, as keys."""
    e = next((x for x in fp.library_of(data) if x["id"] == rid), {})
    if e.get("kind") == "audio":
        return {key("line", f"{sc['id']}/{ln['id']}") for sc in data["scenes"] for ln in sc.get("lines") or [] if ln.get("clip") == rid}
    if e.get("kind") != "image":
        return set()
    return {key("style", rid), *(key("cast", n) for n in fp.links(e, "cast")), *(key("location", n) for n in fp.links(e, "locations")), *(key("prop", n) for n in fp.links(e, "props"))}


def takes_pictures(sc: dict, job: dict) -> bool:
    """Whether the job works from reference pictures: not one that starts from a frame or carries a chain's panels."""
    if job.get("target") != "h3":
        return True
    h3 = job.get("h3") or {}
    return (h3.get("continuity") or (sc.get("motion") or {}).get("mode") or "none") != "chain" and h3.get("mode") not in ALONE \
        and not any(r.get("role") in ("first", "last", "anchor") for r in job.get("refs") or [])


def unsent(fp, L, sc: dict, job: dict) -> list[tuple[str, str]]:
    """The subjects of the job's shots that have a picture, and its lines that have a recording, of which the job sends none, but for
    those left out by hand."""
    if not takes_pictures(sc, job):
        return []
    sent = set().union(*(shows(fp, L.data, r.get("ref")) for r in job.get("refs") or [])) | set(job.get("without") or [])
    return [x for x in [*subjects(fp, L, sc, job.get("shots") or [], job), *heard(fp, L, sc, job)] if key(*x) not in sent]


def words(fp, L, what: str, name: str) -> str:
    if what == "line":
        sid, _, lid = name.partition("/")
        return f"the recording of \"{names.short(fp.find_line(fp.find_scene(L.data, sid), lid)['text'])}\""
    return f"the style's example {name}" if what == "style" else f"{name}'s {guises.KINDS[what][1]}"


def unnamed(fp, L, sc: dict, job: dict) -> list[str]:
    """The pictures and sounds an H3 job sends that its prompt never names, as '<Picture 2> (Client)'. One that is not named has no
    use there. Seedance's prompt check has its own rule for this."""
    text = fp.prompt_text(L, job)[0]
    if job.get("target") != "h3" or text is None or not takes_pictures(sc, job):
        return []
    lib, held = {e["id"]: e for e in fp.library_of(L.data)}, pinned(fp, L, sc, job)
    out = []
    for word, roles in (("Picture", PICTURES), ("Audio", SOUNDS)):
        for i, r in enumerate([r for r in job.get("refs") or [] if r.get("role") in roles and r.get("ref") not in held], 1):
            if not re.search(rf"\b{word}\s*{i}\b", text, re.I):
                e = lib.get(r.get("ref")) or {}
                of = ", ".join([*fp.links(e, "cast"), *fp.links(e, "locations"), *fp.links(e, "props")]) or r.get("ref")
                out.append(f"<{word} {i}> ({of})")
    return out


def gaps(fp, L, sc: dict, job: dict) -> dict:
    """What stands between a job and its pictures: {"unsent": [words] it can still take, "unnamed": [labels], "lines": [sentences]}.
    Nothing for a job whose job.json was written by hand: that file says what it sends."""
    reg = fp.load_targets()
    hand = reg.read_job_json(L, job)
    if hand is not None and reg.by_hand(hand):
        return {"unsent": [], "unnamed": [], "lines": []}
    out = unsent(fp, L, sc, job)
    a, b = [words(fp, L, *x) for x in out if x[0] != "line"], unnamed(fp, L, sc, job)
    sounds = [(words(fp, L, *x), no_room(fp, L, job["target"], job.get("refs") or [], x[1])) for x in out if x[0] == "line"]
    limit = fp.picture_limit(sc, job.get("target"), reg) if job.get("target") in reg.TARGETS else None
    full = limit is not None and sum(r.get("role") in PICTURES for r in job.get("refs") or []) >= limit
    lines = []
    if a:
        lines.append(f"This job does not send {', '.join(a)}: " + (
            f"it sends {limit} pictures already, as many as its model takes." if full else "the model makes up what it is not shown."))
    if free := [w for w, why in sounds if not why]:
        lines.append(f"This job does not send {', '.join(free)}: the model makes up how {'they are' if len(free) > 1 else 'it is'} said.")
    lines += [f"This job does not send {w}: {why}." for w, why in sounds if why]
    if b:
        lines.append(f"The prompt never names {', '.join(b)}, so the model is not told what {'they are' if len(b) > 1 else 'it is'} for.")
    return {"unsent": [*([] if full else a), *free], "unnamed": b, "lines": lines}


def add(fp, L, sc: dict, target: str, refs: list[dict], wanted) -> tuple[list[str], list[str]]:
    """Put the pictures of the subjects, and the recordings of lines, at the end of refs, as many as the model takes: (their words,
    the pictures left)."""
    limit, done, left = fp.picture_limit(sc, target), [], []
    for what, x in wanted:
        if what == "line":
            if not no_room(fp, L, target, refs, x) and not any(r["ref"] == clip_of(fp, L, x)["id"] for r in refs):
                refs.append({"ref": clip_of(fp, L, x)["id"], "role": "voice", "at_s": None})
                done.append(words(fp, L, what, x))
            continue
        if limit is not None and sum(r.get("role") in PICTURES for r in refs) >= limit:
            left.append(x)
            continue
        if what == "style":
            ref = {"ref": x, "role": "look", "at_s": None}
        else:
            entry = pictured(fp, L, sc, what, x)
            ref = entry and {"ref": entry["id"], "role": fp.OWNED[what][2], "at_s": None}
        if ref and not any(r["ref"] == ref["ref"] for r in refs):
            refs.append(ref)
            done.append(words(fp, L, what, x))
    return done, left


def attach(fp, L, sc: dict, job: dict) -> list[str]:
    """Give a job the pictures of its shots it does not send; those already there keep their place and so their number."""
    return add(fp, L, sc, job.get("target"), job.setdefault("refs", []), unsent(fp, L, sc, job))[0]


def left_out(fp, L, sc: dict, job: dict, rids=()) -> None:
    """After a reference was removed by hand: what the job then no longer shows is not put back by itself."""
    mine = {key(*x) for x in [*subjects(fp, L, sc, job.get("shots") or [], job), *heard(fp, L, sc, job)]}
    gone = set().union(set(), *(shows(fp, L.data, r) for r in rids)) & mine
    kept = set().union(set(), *(shows(fp, L.data, r.get("ref")) for r in job.get("refs") or []))
    out = sorted((set(job.get("without") or []) | gone) - kept)
    if out:
        job["without"] = out
    else:
        job.pop("without", None)


def arrived(fp, L, what: str, name: str, before: str | None, gid: str = guises.FIRST) -> str:
    """The picture of a look is new (before: the library id of the one until now): the jobs of the scenes that have this look and sent the
    one before it send this one in its place, picked take or not (a take keeps its own record of what it was made with), and those whose
    shots show its subject and send none get it, but for a job with a picked take, whose prompt would not name one more. What to add to
    the change's line."""
    entry = fp.owned_entry(L, what, name, gid)
    if not entry:
        return ""
    old = before if before != entry["id"] else None
    told = []
    for sc in L.data["scenes"]:
        for job in sc["jobs"] if guises.worn(L.data, sc, what, name) == gid else []:
            refs = job.get("refs") or []
            hit = next((r for r in refs if old and r.get("ref") == old and r.get("role") == fp.OWNED[what][2]), None)
            if hit and not any(r.get("ref") == entry["id"] for r in refs):
                hit["ref"] = entry["id"]
                told.append(job["id"])
            elif not cut.all_picked(L.data, sc, job) and (what, name) in unsent(fp, L, sc, job) and add(fp, L, sc, job.get("target"), job.setdefault("refs", []), [(what, name)])[0]:
                told.append(job["id"])
    return f"; sent by job{'s' if len(told) > 1 else ''} {', '.join(told)}" if told else ""
