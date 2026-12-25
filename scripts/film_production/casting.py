"""Who and what place a shot shows, and the pictures a job sends for them. A shot holds its cast and place; one that was never
given them is read from the scene's plan. `fp` is the ledger module, handed in by the caller."""
from __future__ import annotations

import functools
import re

from film_production.core import cut, model

SAID = {"she": "she", "her": "she", "hers": "she", "herself": "she", "he": "he", "him": "he", "his": "he", "himself": "he",
        "they": "they", "them": "they", "their": "they", "themselves": "they"}
KEYS = ("cast", "location")
PICTURES = ("character", "location", "look", "prop")  # targets.PICTURE_ROLES: what an H3 prompt counts as <Picture N>
ALONE = ("i2v", "fl2v", "t2v")  # H3 modes that take no reference pictures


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
    here = [x for x in places if x in head]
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
    """{shot id: (cast, place)}: what each shot holds, and from the plan what it was never given."""
    told = None
    out = {}
    for sh in sc["shots"]:
        cast, place = list(sh.get("cast") or []), sh.get("location")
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
    the director set stays, cleared or not. Returns how many shots changed."""
    told, n = from_plan(fp, L, sc, text), 0
    for sh in sc["shots"]:
        if sh["id"] not in told:
            continue
        was = (sh.get("cast"), sh.get("location"))
        for key, x in zip(KEYS, told[sh["id"]]):
            made = model.maker(sh, key)
            if x and (made == model.AI or made is None and not sh.get(key)):
                sh[key] = x
                model.mark(sh, [key], model.AI)
                L.made.add((id(sh), key))
        n += was != (sh.get("cast"), sh.get("location"))
    return n


# ----------------------------------------------------------------------------- the pictures of a job
def subjects(fp, L, sc: dict, shots: list[str], job: dict | None = None) -> list[tuple[str, str]]:
    """What the shots show that has a picture: ("cast" | "location", name), the cast first, then ("style", rNNN) for the
    example pictures of the style in use. With nobody and no place in any of them, those the job's prompt names."""
    who = who_in(fp, L, sc)
    mine = [who[s] for s in shots if s in who]
    cast, places = [n for c, _ in mine for n in c], [p for _, p in mine if p]
    book = L.data["bible"]
    if not cast and not places and job is not None:
        text = fp.prompt_text(L, job)[0] or ""
        known = [*(book.get("cast") or {}), *(book.get("locations") or {})]
        said = finder(known, text)(text)
        cast, places = [x for x in said if x in (book.get("cast") or {})], [x for x in said if x in (book.get("locations") or {})]
    there = [(what, x) for what, x in dict.fromkeys([("cast", x) for x in cast] + [("location", x) for x in places])
             if what == "cast" and scene_picture(fp, L, sc, x) or fp.picture_there(L, ((book.get(fp.OWNED[what][0]) or {}).get(x) or {}).get(fp.OWNED[what][1]))]
    film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
    style = fp.styles.chosen(L.data, film)[0]
    lib = {e["id"]: e for e in fp.library_of(L.data)}
    return there + [("style", r) for r in (style or {}).get("refs") or [] if r in lib and fp.picture_there(L, lib[r].get("path"))]


def scene_picture(fp, L, sc: dict, name: str) -> dict | None:
    """The library picture of a cast member the director chose for this scene; None: their sheet, as everywhere."""
    rid = (fp.continuity.view(sc)["cast"].get(name) or {}).get("picture")
    return next((e for e in fp.library_of(L.data) if rid and e["id"] == rid and e.get("kind") == "image" and not e.get("wanted")
                 and name in fp.links(e, "cast") and fp.picture_there(L, e.get("path"))), None)


def pictured(fp, L, sc: dict, what: str, name: str) -> dict | None:
    """The library entry a run of this scene sends for a subject."""
    return (scene_picture(fp, L, sc, name) if what == "cast" else None) or fp.owned_entry(L, what, name)[0]


def swap(fp, L, sc: dict, name: str, was: dict | None) -> list[str]:
    """After another picture was chosen for the scene: its runs send that one where they sent the one before, in the same
    place. A take keeps its own record of what it was made with. Their ids."""
    new, told = pictured(fp, L, sc, "cast", name), []
    for job in sc["jobs"] if new and was and new["id"] != was["id"] else []:
        refs = job.get("refs") or []
        hit = next((r for r in refs if r.get("ref") == was["id"] and r.get("role") == fp.OWNED["cast"][2]), None)
        if hit and not any(r.get("ref") == new["id"] for r in refs):
            hit["ref"] = new["id"]
            told.append(job["id"])
    return told


def key(what: str, name: str) -> str:
    return f"{what}:{name}"


def shows(fp, data, rid: str) -> set[str]:
    """What a library picture is of, as keys."""
    e = next((x for x in fp.library_of(data) if x["id"] == rid), {})
    if e.get("kind") != "image":
        return set()
    return {key("style", rid), *(key("cast", n) for n in fp.links(e, "cast")), *(key("location", n) for n in fp.links(e, "locations"))}


def takes_pictures(sc: dict, job: dict) -> bool:
    """Whether the job works from reference pictures: not one that starts from a frame or carries a chain's panels."""
    if job.get("target") != "h3":
        return True
    h3 = job.get("h3") or {}
    return (h3.get("continuity") or (sc.get("motion") or {}).get("mode") or "none") != "chain" and h3.get("mode") not in ALONE \
        and not any(r.get("role") in ("first", "last", "anchor") for r in job.get("refs") or [])


def unsent(fp, L, sc: dict, job: dict) -> list[tuple[str, str]]:
    """The subjects of the job's shots that have a picture and of which the job sends none, but for those left out by hand."""
    if not takes_pictures(sc, job):
        return []
    sent = set().union(*(shows(fp, L.data, r.get("ref")) for r in job.get("refs") or [])) | set(job.get("without") or [])
    return [x for x in subjects(fp, L, sc, job.get("shots") or [], job) if key(*x) not in sent]


def words(what: str, name: str) -> str:
    return f"the style's example {name}" if what == "style" else f"{name}'s {'sheet' if what == 'cast' else 'plate'}"


def unnamed(fp, L, sc: dict, job: dict) -> list[str]:
    """The pictures an H3 job sends that its prompt never names, as '<Picture 2> (Client)'. A picture that is not named has no
    use there. Seedance's prompt check has its own rule for this."""
    text = fp.prompt_text(L, job)[0]
    if job.get("target") != "h3" or text is None or not takes_pictures(sc, job):
        return []
    lib = {e["id"]: e for e in fp.library_of(L.data)}
    sent = [r for r in job.get("refs") or [] if r.get("role") in PICTURES]
    out = []
    for i, r in enumerate(sent, 1):
        if not re.search(rf"\bpicture\s*{i}\b", text, re.I):
            e = lib.get(r.get("ref")) or {}
            of = ", ".join([*fp.links(e, "cast"), *fp.links(e, "locations")]) or r.get("ref")
            out.append(f"<Picture {i}> ({of})")
    return out


def gaps(fp, L, sc: dict, job: dict) -> dict:
    """What stands between a job and its pictures: {"unsent": [words] it can still take, "unnamed": [labels], "lines": [sentences]}.
    Nothing for a job whose job.json was written by hand: that file says what it sends."""
    reg = fp.load_targets()
    hand = reg.read_job_json(L, job)
    if hand is not None and reg.by_hand(hand):
        return {"unsent": [], "unnamed": [], "lines": []}
    a, b = [words(*x) for x in unsent(fp, L, sc, job)], unnamed(fp, L, sc, job)
    limit = fp.picture_limit(sc, job.get("target"), reg) if job.get("target") in reg.TARGETS else None
    full = limit is not None and sum(r.get("role") in PICTURES for r in job.get("refs") or []) >= limit
    lines = []
    if a:
        lines.append(f"This job does not send {', '.join(a)}: " + (
            f"it sends {limit} pictures already, as many as its model takes." if full else "the model makes up what it is not shown."))
    if b:
        lines.append(f"The prompt never names {', '.join(b)}, so the model is not told what {'they are' if len(b) > 1 else 'it is'} for.")
    return {"unsent": [] if full else a, "unnamed": b, "lines": lines}


def add(fp, L, sc: dict, target: str, refs: list[dict], wanted) -> tuple[list[str], list[str]]:
    """Put the pictures of the subjects at the end of refs, as many as the model takes: (their words, those left)."""
    limit, done, left = fp.picture_limit(sc, target), [], []
    for what, x in wanted:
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
            done.append(words(what, x))
    return done, left


def attach(fp, L, sc: dict, job: dict) -> list[str]:
    """Give a job the pictures of its shots it does not send; those already there keep their place and so their number."""
    return add(fp, L, sc, job.get("target"), job.setdefault("refs", []), unsent(fp, L, sc, job))[0]


def left_out(fp, L, sc: dict, job: dict, rids=()) -> None:
    """After a reference was removed by hand: what the job then no longer shows is not put back by itself."""
    mine = {key(*x) for x in subjects(fp, L, sc, job.get("shots") or [], job)}
    gone = set().union(set(), *(shows(fp, L.data, r) for r in rids)) & mine
    kept = set().union(set(), *(shows(fp, L.data, r.get("ref")) for r in job.get("refs") or []))
    out = sorted((set(job.get("without") or []) | gone) - kept)
    if out:
        job["without"] = out
    else:
        job.pop("without", None)


def arrived(fp, L, what: str, name: str, before: str | None) -> str:
    """A sheet or plate is new: the jobs that sent the one before it send this one in its place, picked take or not (a take
    keeps its own record of what it was made with), and those whose shots show its subject and send none get it, but for a job
    with a picked take, whose prompt would not name one more. What to add to the change's line."""
    entry, _ = fp.owned_entry(L, what, name)
    if not entry:
        return ""
    old = next((e["id"] for e in fp.library_of(L.data) if before and e.get("path") == before and e["id"] != entry["id"]), None)
    told = []
    for sc in L.data["scenes"]:
        for job in sc["jobs"]:
            refs = job.get("refs") or []
            hit = next((r for r in refs if old and r.get("ref") == old and r.get("role") == fp.OWNED[what][2]), None)
            if hit and not any(r.get("ref") == entry["id"] for r in refs):
                hit["ref"] = entry["id"]
                told.append(job["id"])
            elif not cut.all_picked(job) and (what, name) in unsent(fp, L, sc, job) and add(fp, L, sc, job.get("target"), job.setdefault("refs", []), [(what, name)])[0]:
                told.append(job["id"])
    return f"; sent by job{'s' if len(told) > 1 else ''} {', '.join(told)}" if told else ""
