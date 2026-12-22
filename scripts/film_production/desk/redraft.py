"""What a change made out of date in a film, sorted by what has to happen next, and the turn that redrafts the texts.

`fp affected` is the only judge of what is out of date. This adds what follows from it: a script that is redrafted leaves
every scene's beats behind, those their plans, those the prompts. Three groups: `steps`, texts a routine redrafts, in the
order of the film's steps; `held`, what only the director's press makes again (a take, a guide, a spoken line, a review, a
package); `settle`, facts that need their decision. Reads a loaded ledger; writes nothing.
"""
from __future__ import annotations

import fp
import runs as film_runs

# one routine per text; a routine whose file is not there leaves its text listed, and everything after it waiting
ROUTINES = {"script": "script-from-story", "beats": "beats-from-script", "plan": "plan-from-beats",
            "prompt": "scenes-to-prompt"}
A_TEXT = {"script": "a script", "beats": "beats", "plan": "a plan", "prompt": "a prompt"}
GUIDES = {"stills": "stills", "previs": "pre-vis", "blockout": "blockout"}
HOLD = {"stale-take": "take", "stale-package": "package", "stale-voice": "voice", "stale-report": "review"}


def version(sl: dict) -> dict | None:
    c = fp.current(sl)
    return {k: c.get(k) for k in ("v", "date", "verdict")} if c else None


def plan(L: fp.Ledger, film: dict, found: list[dict], has) -> dict:
    """{steps, held, settle} of one film. found: fp affected's entries of it; has(routine): whether its file is there.

    A step: {key, kind, id, scene, label, current, since, follows, routine, can, why_not}. since: the version it is older
    than {what, v, date, verdict}; follows: the label of the step above that it comes after, when only that one leaves it
    behind. A held row: {key, act: take | package | voice | review | guide, label, why: [text], job}."""
    data, steps, by, held = L.data, [], {}, {}
    older = {x["item"] for x in found if x["kind"] == "older-than"}

    def step(kind, ident, key, stale, sl, label, scene, up_kind, up_id, up_label, up_slot):
        """Adds the step when the text exists and is older than what it is made from, or will be."""
        now, up = version(sl), by.get((up_kind, up_id))
        if now is None or not (stale or up):
            return
        routine = ROUTINES[kind]
        why = None if has(routine) else f"No routine here redrafts {A_TEXT[kind]} yet: change it on its own page."
        if up and not up["can"]:
            why = f"It waits for {up['label']}."
        by[kind, ident] = s = {
            "key": key, "kind": kind, "id": ident, "scene": scene, "label": label, "current": now,
            "since": {"what": up_label, **(version(up_slot) or {})} if stale else None,
            "follows": up["label"] if up else None, "routine": routine, "can": why is None, "why_not": why}
        steps.append(s)

    def hold(key, act, label, why, job=None):
        row = held.setdefault((act, job or key), {"key": key, "act": act, "label": label, "why": [], "job": job})
        if why not in row["why"]:
            row["why"].append(why)

    fid = film["id"]
    story, script = fp.slot("film", film, "story"), fp.slot("film", film, "script")
    step("script", fid, f"film:{fid}/script", "script" in older, script, "the script", None,
         "story", fid, "the idea", story)
    scenes = fp.film_scenes(data, film)
    for sc in scenes:
        sid = sc["id"]
        beats, shots = fp.slot("scene", sc, "beats"), fp.slot("scene", sc, "plan")
        step("beats", sid, f"rung:{sid}/beats", f"rung:{sid}/beats" in older, beats, f"the beats of {sid}", sid,
             "script", fid, "the script", script)
        step("plan", sid, f"rung:{sid}/plan", f"rung:{sid}/plan" in older, shots, f"the plan of {sid}", sid,
             "beats", sid, f"the beats of {sid}", beats)
        for jb in film_runs.runnable_jobs(sc):
            jid = jb["id"]
            step("prompt", jid, f"job:{jid}", f"job:{jid}" in older, fp.slot("job", jb, "prompt"),
                 f"the prompt of {jid}", sid, "plan", sid, f"the plan of {sid}", shots)
    order = list(ROUTINES)
    steps.sort(key=lambda s: order.index(s["kind"]))  # stable: scenes keep their order within a kind

    settle = []
    for x in found:
        act = HOLD.get(x["kind"])
        if x["kind"] == "older-than":
            continue
        if act is None:
            settle.append(x)
        elif act == "take":
            jid = x["item"].partition(":")[2].partition("/")[0]
            hold(f"job:{jid}", act, f"a new take of {jid}", x["text"], jid)
        elif act == "package":
            hold(x["item"], act, f"the package of {x['item'].partition(':')[2]}", x["text"])
        else:
            ident = x["item"].partition(":")[2]
            hold(x["item"], act, f"the voice of line {ident.partition('/')[2]}" if act == "voice" else f"the review of {ident or 'the world'}",
                 x["text"])
    for sc in scenes:  # what a redrafted text leaves behind and no routine makes
        sid = sc["id"]
        if ("plan", sid) in by:
            for kind, word in GUIDES.items():
                c = fp.current(fp.slot("scene", sc, kind))
                if c:
                    hold(f"rung:{sid}/{kind}", "guide", f"the {word} of {sid}", f"{c.get('v')} was made from the plan as it is now")
        for jb in film_runs.runnable_jobs(sc):
            if ("prompt", jb["id"]) in by and jb["takes"] and ("take", jb["id"]) not in held:
                hold(f"job:{jb['id']}", "take", f"a new take of {jb['id']}", "its takes were made with the prompt as it is now",
                     jb["id"])
            if ("prompt", jb["id"]) in by and (L.dir / "jobs" / jb["id"] / "package.json").is_file():
                hold(f"job:{jb['id']}", "package", f"the package of {jb['id']}", "it was written from the prompt as it is now")
    return {"steps": steps, "held": list(held.values()), "settle": settle}


def message(film: dict) -> str:
    """What the press sends; the server reads the steps again from the ledger when the turn begins."""
    return f"Redraft what is out of date in {film['id']}."


def slot_of(L: fp.Ledger, s: dict) -> dict:
    """The versions of a step's text."""
    if s["kind"] == "script":
        return fp.slot("film", fp.find_film(L.data, s["id"]), "script")
    if s["kind"] == "prompt":
        return fp.slot("job", next(j for sc in L.data["scenes"] for j in sc["jobs"] if j["id"] == s["id"]), "prompt")
    return fp.slot("scene", next(sc for sc in L.data["scenes"] if sc["id"] == s["id"]), s["kind"])


def new_path(L: fp.Ledger, s: dict, text_path) -> str:
    """Where a step's next version is written, from the world's folder: a file that is not there yet, whatever an
    earlier turn left behind. text_path: the desk's own (kind, owner, number, film) -> path."""
    n = fp.next_vnum(slot_of(L, s))
    while (L.dir / (path := text_path(s["kind"], s["id"], n, s["kind"] == "script"))).exists():
        n += 1
    return path


def targets(L: fp.Ledger, steps: list[dict], text_path) -> list[tuple[dict, str]]:
    """[(step, the path of its new version)] of the steps a turn can take, in order."""
    return [(s, new_path(L, s, text_path)) for s in steps if s["can"]]


def version_of(s: dict, path: str) -> tuple[str, str, str]:
    """(scope, kind, path): the one version a step registers, as `fp art` names it."""
    return f"film:{s['id']}" if s["kind"] == "script" else s["id"], s["kind"], path


def words(film: dict, taken: list[tuple[dict, str]], folder: str) -> str:
    """What the turn is told. Only ids of the ledger stand in it, never its text."""
    todo = "; ".join(f"{n}. {s['label']} with {s['routine']} into {path}" for n, (s, path) in enumerate(taken, 1))
    return (f"The director pressed Redraft for the film {film['id']}. Redraft these texts, one at a time, in this order: "
            f"{todo}. The routines are the files of those names in {folder}: read each before its first use and follow its "
            "Process for the text that exists, from the current version of what comes before it (the one you have just "
            "written, when it is in this list). Do not put a routine's Asks first question: keep what is on file (length, "
            "track, model, references) and say in the report what you kept. Write each into the new file named "
            "with it, the only files this turn can write (a script too: here its words go into its file, not with the call), and register it once, when its text is done; it stays pending, and the next one follows "
            "without waiting for a verdict. Beside reading, the fp tool takes those registrations and nothing else in this "
            "turn: leave out a routine's other steps (a cast entry, a job's fields, its package), notes, flags and "
            "learnings, and name in the report what they would have been. When one cannot be written, say why and "
            "leave out what follows from it. Start no run. End with the new versions, and what only the director can make "
            "again now.")
