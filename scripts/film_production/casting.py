"""Who and what place a shot shows, and the pictures a job sends for them. A shot holds its cast and place; one that was never
given them is read from the scene's plan. `fp` is the ledger module, handed in by the caller."""
from __future__ import annotations

import copy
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
    in_scene(sc, [sh for sh in sc["shots"] if sh["id"] in told and model.maker(sh, "location") != model.HAND])
    return sum(before[sh["id"]] != is_(sh) for sh in sc["shots"])


def in_scene(sc: dict, shots: list[dict]) -> None:
    """These shots, whose place was just said, hold it only where it is not the scene's. A place that a shot has of its own stays its own
    wherever the scene goes, so nothing else is looked at."""
    for sh in shots:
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
             if fp.picture_there(L, guises.file(L.data, guises.member(L.data, what, x), look_sent(fp, L, sc, what, x)))]
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    style = fp.styles.chosen(L.data, film)[0]
    lib = {e["id"]: e for e in fp.library_of(L.data)}
    return there + [("style", r) for r in (style or {}).get("refs") or [] if r in lib and fp.picture_there(L, lib[r].get("path"))]


def look_sent(fp, L, holder: dict, what: str, name: str) -> str:
    """The look whose picture goes along for a subject of a scene, or of a picture that shows it: the one it has there, with or without a
    picture. Only where one was chosen and its file is gone is it the first."""
    gid, one = guises.worn(L.data, holder, what, name), guises.member(L.data, what, name)
    return guises.FIRST if guises.pid(one, gid) and not fp.picture_there(L, guises.file(L.data, one, gid)) else gid


def pictured(fp, L, sc: dict, what: str, name: str) -> dict | None:
    """The library entry a run of this scene sends for a subject: the picture in use of the look it has there."""
    return fp.owned_entry(L, what, name, look_sent(fp, L, sc, what, name))


def shown(fp, L, sc: dict) -> dict[str, dict]:
    """{job: {subject: the library entry of its picture}} as the scene stands."""
    return {jb["id"]: {x: pictured(fp, L, sc, *x)["id"] for x in subjects(fp, L, sc, jb.get("shots") or []) if x[0] in fp.OWNED} for jb in sc["jobs"]}


# Which picture of a run is whose. A picture is of whoever has it in use in the scene, and of as many as share it. One of them whose picture
# goes leaves a seat, job.seats [{of: cast:Vera, at: 0}]: where in the row of pictures and seats its next one stands. `at` is None for one
# whose picture stayed there for another that shares it: its next one stands at the end.
def seated(job: dict) -> list[dict]:
    """The job's references with the seats among them, each where it is."""
    row, seats = list(job.get("refs") or []), job.get("seats") or []
    for s in sorted((s for s in seats if s.get("at") is not None), key=lambda s: s["at"]):
        row.insert(s["at"], s)
    return row + [s for s in seats if s.get("at") is None]


def seat(job: dict, row: list[dict]) -> None:
    """Store seated() again, after a change."""
    job["refs"] = [r for r in row if "of" not in r]
    seats = [{"of": r["of"], "at": None if r["at"] is None else i} for i, r in enumerate(row) if "of" in r]
    if seats:
        job["seats"] = seats
    else:
        job.pop("seats", None)


def reseat(job: dict, row: list[dict]) -> None:
    """After the references were changed by hand (row: seated() before): each seat stands behind the one it stood behind."""
    out = list(job.get("refs") or [])
    for i, s in enumerate(row):
        if "of" in s:
            ahead = next((x for x in reversed(row[:i]) if x in out), None)
            out.insert(out.index(ahead) + 1 if ahead else 0, s)
    seat(job, out)


def _seat_of(row: list[dict], keys: set[str], here: set[str]) -> dict | None:
    """The seat in a row of one of these (keys): their own, else, for a place, that of a place which the job is not in any more (here:
    those it is in)."""
    return next((s for s in row if s.get("of") in keys), None) or next(
        (s for s in row if any(k.startswith("location:") for k in keys) and str(s.get("of")).startswith("location:") and s["of"] not in here), None)


def _here(fp, L, sc: dict, job: dict) -> set[str]:
    return {key("location", p) for s, (_, p) in who_in(fp, L, sc).items() if p and s in (job.get("shots") or [])}


def _change(fp, L, sc: dict, job: dict, old: dict, new: dict) -> bool:
    """Bring a job from the pictures its subjects had to those they have ({subject: library id}): the one of now stands where the one before
    stood. A take keeps its own record of what it was made with. One the job never sent joins at the end, but for a job whose takes are
    picked, whose prompt would not name one more. Returns whether the job sends something else now."""
    before, row = [dict(r) for r in job.get("refs") or []], seated(job)
    role = lambda x: fp.OWNED[x[0]][2]  # noqa: E731
    sent = {x for x, a in old.items() if any(r.get("ref") == a and r.get("role") == role(x) for r in row)}
    for x in sorted(sent, key=lambda x: x not in new):  # of two that shared one, the one with a picture now stands there
        if new.get(x) == old[x]:
            continue
        i = next((i for i, r in enumerate(row) if r.get("ref") == old[x] and r.get("role") == role(x)), None)
        row = [r for r in row if r.get("of") != key(*x)]
        if i is None or old[x] in new.values():
            row.append({"of": key(*x), "at": None})
        else:
            i = next(n for n, r in enumerate(row) if r.get("ref") == old[x] and r.get("role") == role(x))
            row[i] = {"of": key(*x), "at": i}
    here = _here(fp, L, sc, job)
    add(fp, L, sc, job.get("target"), row, [x for x in new if key(*x) not in (job.get("without") or []) and _seat_of(row, {key(*x)}, here)], here)
    if row or job.get("refs"):
        seat(job, row)
    if not cut.all_picked(L.data, sc, job):
        if came := [x for x in unsent(fp, L, sc, job) if x in new and x not in old]:
            _join(fp, L, sc, job, came)
    return before != (job.get("refs") or [])


def _join(fp, L, sc: dict, job: dict, wanted) -> list[str]:
    """add() to a job."""
    row = seated(job)
    done = add(fp, L, sc, job.get("target"), row, wanted, _here(fp, L, sc, job))[0]
    seat(job, row)
    return done


def put_in(fp, L, sc: dict, job: dict, item: dict) -> int:
    """A reference that is added by hand without a position: in the seat of whom it shows, else at the end. Returns its position."""
    row, e = seated(job), next((x for x in fp.library_of(L.data) if x["id"] == item["ref"]), {})
    whose = {key(kind, n) for kind, (book, _, role) in guises.KINDS.items() if item["role"] == role for n in fp.links(e, book)}
    whose |= {key(kind, n) for kind, n, _ in guises.holders(L.data, item["ref"]) if item["role"] == guises.KINDS[kind][2]}
    _sit(row, item, _seat_of(row, whose, _here(fp, L, sc, job)))
    seat(job, row)
    return next(i for i, r in enumerate(job["refs"], 1) if r is item)


def _sit(row: list[dict], ref: dict, mine: dict | None) -> None:
    """Put a reference in a seat of the row; without one, or with one that says no place, at the end."""
    i = next((i for i, r in enumerate(row) if r is mine), None) if mine else None
    if i is not None and mine["at"] is not None:
        row[i] = ref
        return
    if i is not None:
        del row[i]
    row.append(ref)


def _told(jobs: list[str]) -> str:
    return f"; sent by job{'s' if len(jobs) > 1 else ''} {', '.join(jobs)}" if jobs else ""


def follow(fp, L, sc: dict, was: dict[str, dict]) -> str:
    """After the scene names another place or another look (was: shown() before): its runs send the pictures of now. What to add to the
    change's line."""
    now_ = shown(fp, L, sc)
    return _told([jb["id"] for jb in sc["jobs"] if _change(fp, L, sc, jb, was.get(jb["id"]) or {}, now_[jb["id"]])])


def after_undo(fp, L, was: dict, n: int, found: list[dict]) -> list[str]:
    """After change n was put back in L.data (was: the ledger before that, found: what was put back): each run sends the pictures in use
    now where it sent those of its people, places and props. One whose pictures or shots came back with the Undo sent those that were in use
    before change n; any other those of until now. What was put on a run or left out by hand stays. The runs that changed."""
    saves = [e for e in was.get("log") or [] if type(e.get("n")) is int and e["n"] >= n and e.get("changes")]
    out, before_ = [], copy.copy(L)
    before_.data = was
    prior = {sc["id"]: sc for sc in was["scenes"]}
    for sc in L.data["scenes"]:
        now_ = shown(fp, L, sc)
        until = shown(fp, before_, prior[sc["id"]]) if sc["id"] in prior else {}
        for job in sc["jobs"]:
            old, new = until.get(job["id"]) or {}, now_[job["id"]]
            if any(_came_back(c["path"], sc["id"], job) for c in found):
                sent = {r.get("ref") for r in job.get("refs") or []}
                since = {r.get("ref") for e in saves if e["n"] > n for c in e["changes"] if c["path"] == ["scenes", sc["id"], "jobs", job["id"], "refs"]
                         for r in c.get("after") or [] if r not in (c.get("before") or [])}  # put there after change n
                for x, rid in _then(fp, L, was, saves, sc, job, {*old, *new}).items():
                    if rid in sent and rid not in since or old.get(x) not in sent:
                        old = {**old, x: rid if rid not in since else None}
            if old != new and _change(fp, L, sc, job, old, new):
                out.append(job["id"])
    return out


def _came_back(path: list, sid: str, job: dict) -> bool:
    """Whether a change that was put back holds what a job sends: the job, its references, its shots, or one of those shots itself."""
    if path[:1] != ["scenes"] or path[1:2] != [sid] or len(path) == 3 and path[2] not in ("jobs", "shots"):
        return False
    return len(path) == 2 or path[2:] in (["jobs"], ["shots"]) or path[2] == "jobs" and path[3:4] == [job["id"]] and (
        len(path) == 4 or path[4] in ("refs", "seats", "shots")) or path[2] == "shots" and len(path) == 4 and path[3] in (job.get("shots") or [])


def _then(fp, L, was: dict, saves: list[dict], sc: dict, job: dict, known: set) -> dict:
    """{subject: the library id of its picture in use} for a job's shots as it was before the first of these saves."""
    ask = lambda *path: fp.changes.then(was, saves, list(path))  # noqa: E731
    shots = [sh for sh in sc["shots"] if sh["id"] in (job.get("shots") or [])]
    who, scene = who_in(fp, L, sc), ask("scenes", sc["id"], "location")
    names_ = {x for x in known if x[0] != "location"} | {("cast", n) for sh in shots for n in who[sh["id"]][0]} | {("prop", n) for sh in shots for n in guises.props_of(sh)}
    names_ |= {("location", p) for sh in shots if (p := ask("scenes", sc["id"], "shots", sh["id"], "location") or scene or who[sh["id"]][1]) and isinstance(p, str)}
    out = {}
    for kind, name in names_:
        gid = ask("scenes", sc["id"], "guises", guises.KINDS[kind][0], name) or guises.FIRST
        rid = guises.picture_then(was, saves, kind, name, gid, ask)
        entry = next((x for x in fp.library_of(L.data) if x["id"] == rid), None)
        if rid and gid != guises.FIRST and not (entry and fp.picture_there(L, entry.get("path"))):  # as look_sent()
            rid = guises.picture_then(was, saves, kind, name, guises.FIRST, ask)
        if rid:
            out[kind, name] = rid
    return out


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
        row = seated(job)
        job["refs"] = [r for r in job["refs"] if not (r.get("ref") in clips and r.get("role") == "voice")]
        reseat(job, row)
    return []


def key(what: str, name: str) -> str:
    return f"{what}:{name}"


def shows(fp, L, sc: dict, rid: str) -> set[str]:
    """What a library picture is of for a run of this scene, or which line a recording holds, as keys: whom the library says it shows in
    the look they have there, and whose picture in use there it is."""
    data = L.data
    e = next((x for x in fp.library_of(data) if x["id"] == rid), {})
    if e.get("kind") == "audio":
        return {key("line", f"{sc['id']}/{ln['id']}") for sc in data["scenes"] for ln in sc.get("lines") or [] if ln.get("clip") == rid}
    if e.get("kind") != "image":
        return set()
    said = [(kind, n, guises.worn(data, e, kind, n)) for kind, (book, *_) in guises.KINDS.items() for n in fp.links(e, book)]
    return {key("style", rid), *(key(kind, n) for kind, n, gid in [*said, *guises.holders(data, rid)] if gid == look_sent(fp, L, sc, kind, n))}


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
    sent = set().union(*(shows(fp, L, sc, r.get("ref")) for r in job.get("refs") or [])) | set(job.get("without") or [])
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


def undrawn(fp, L, sc: dict, job: dict) -> list[str]:
    """The further looks that the job's shots show and that have no picture, in words: each is wanted, since a scene has it."""
    who, shots = who_in(fp, L, sc), job.get("shots") or []
    mine, show = [who[s] for s in shots if s in who], [sh for sh in sc["shots"] if sh["id"] in shots]
    all_ = [*(("cast", n) for c, _ in mine for n in c), *(("location", p) for _, p in mine if p), *(("prop", n) for sh in show for n in guises.props_of(sh))]
    out = []
    for what, name in dict.fromkeys(all_):
        one, gid = guises.member(L.data, what, name), look_sent(fp, L, sc, what, name)
        if gid != guises.FIRST and not fp.picture_there(L, guises.file(L.data, one, gid)):
            out.append(f"{name} in the look \"{guises.called(guises.row(one, gid))}\"")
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
    bare = undrawn(fp, L, sc, job) if takes_pictures(sc, job) else []
    full = limit is not None and sum(r.get("role") in PICTURES for r in job.get("refs") or []) >= limit
    lines = []
    if a:
        lines.append(f"This job does not send {', '.join(a)}: " + (
            f"it sends {limit} pictures already, as many as its model takes." if full else "the model makes up what it is not shown."))
    if bare:
        lines.append(f"This job does not send {names.listed(bare)}: no picture of {'that look is' if len(bare) == 1 else 'those looks is'} there yet, so the model makes up what it is not shown.")
    if free := [w for w, why in sounds if not why]:
        lines.append(f"This job does not send {', '.join(free)}: the model makes up how {'they are' if len(free) > 1 else 'it is'} said.")
    lines += [f"This job does not send {w}: {why}." for w, why in sounds if why]
    if b:
        lines.append(f"The prompt never names {', '.join(b)}, so the model is not told what {'they are' if len(b) > 1 else 'it is'} for.")
    return {"unsent": [*([] if full else a), *free], "unnamed": b, "lines": lines}


def add(fp, L, sc: dict, target: str, refs: list[dict], wanted, here: set[str] = frozenset()) -> tuple[list[str], list[str]]:
    """Put the pictures of the subjects, and the recordings of lines, in refs, as many as the model takes: (their words, the pictures
    left). One that has a seat there goes in it (refs: seated(), here: the places the job is in), any other at the end."""
    limit, done, left = fp.picture_limit(sc, target), [], []
    for what, x in wanted:
        if what == "line":
            if not no_room(fp, L, target, refs, x) and not any(r.get("ref") == clip_of(fp, L, x)["id"] for r in refs):
                refs.append({"ref": clip_of(fp, L, x)["id"], "role": "voice", "at_s": None})
                done.append(words(fp, L, what, x))
            continue
        if what == "style":
            ref = {"ref": x, "role": "look", "at_s": None}
        else:
            entry = pictured(fp, L, sc, what, x)
            ref = entry and {"ref": entry["id"], "role": fp.OWNED[what][2], "at_s": None}
        if ref and any(r.get("ref") == ref["ref"] for r in refs):
            refs[:] = [r for r in refs if r.get("of") != key(what, x)]  # it is there, and needs no seat
        elif limit is not None and sum(r.get("role") in PICTURES for r in refs) >= limit:
            left.append(x)
        elif ref:
            _sit(refs, ref, _seat_of(refs, {key(what, x)}, here))
            done.append(words(fp, L, what, x))
    return done, left


def attach(fp, L, sc: dict, job: dict) -> list[str]:
    """Give a job the pictures of its shots it does not send; those already there keep their place and so their number."""
    return _join(fp, L, sc, job, unsent(fp, L, sc, job))


def left_out(fp, L, sc: dict, job: dict, rids=()) -> None:
    """After a reference was removed by hand: what the job then no longer shows is not put back by itself."""
    mine = {key(*x) for x in [*subjects(fp, L, sc, job.get("shots") or [], job), *heard(fp, L, sc, job)]}
    gone = set().union(set(), *(shows(fp, L, sc, r) for r in rids)) & mine
    kept = set().union(set(), *(shows(fp, L, sc, r.get("ref")) for r in job.get("refs") or []))
    out = sorted((set(job.get("without") or []) | gone) - kept)
    if out:
        job["without"] = out
    else:
        job.pop("without", None)


def arrived(fp, L, what: str, name: str, before: str | None, gid: str = guises.FIRST) -> str:
    """The picture of a look is new (before: the library id of the one until now): the jobs of the scenes that have this look send it. What
    to add to the change's line."""
    entry, x, told = fp.owned_entry(L, what, name, gid), (what, name), []
    if not entry:
        return ""
    for sc in L.data["scenes"]:
        if guises.worn(L.data, sc, what, name) != gid:
            continue
        now_ = shown(fp, L, sc)
        for job in sc["jobs"]:
            new = now_[job["id"]]
            old = {y: rid for y, rid in new.items() if y != x}
            if before != entry["id"] and any(r.get("ref") == before and r.get("role") == fp.OWNED[what][2] for r in job.get("refs") or []):
                old[x], new = before, {**new, x: entry["id"]}  # also a job that sends it and has no shot of it
            if _change(fp, L, sc, job, old, new):
                told.append(job["id"])
    return _told(told)
