"""What a change made out of date in a film, sorted by what has to happen next, and the turn that redrafts the texts.

`fp affected` is the only judge of what is out of date. This adds what follows from it: a script that is redrafted leaves
every scene's beats behind, those their plans, those the prompts. Three groups: `steps`, texts a routine redrafts, in the
order of the film's steps; `held`, what only the director's press makes again (a take, a guide, a spoken line, a review, a
package); `settle`, facts that need their decision. Reads a loaded ledger; writes nothing.
"""
from __future__ import annotations

import fp
from film_production.core import cut

# one routine per text; a routine whose file is not there leaves its text listed, and everything after it waiting
ROUTINES = {"script": "script-from-story", "beats": "beats-from-script", "plan": "plan-from-beats",
            "prompt": "scenes-to-prompt"}
A_TEXT = {"script": "a script", "beats": "beats", "plan": "a plan", "prompt": "a prompt"}
GUIDES = {"stills": "stills", "previs": "pre-vis", "blockout": "blockout"}
HOLD = {"stale-take": "take", "stale-package": "package", "stale-voice": "voice", "stale-report": "review",
        "older-guide": "guide"}


def version(sl: dict) -> dict | None:
    c, said = fp.chosen(sl)
    return {"v": c.get("v"), "date": c.get("date"), "kept": c.get("verdict") in fp.KEEP_MARKS, "said": said} if c else None


def plan(L: fp.Ledger, film: dict, found: list[dict], has) -> dict:
    """{steps, apart, held, settle} of one film. found: fp affected's entries of it; has(routine): whether its file is there.

    A step: {key, kind, id, scene, label, current, since, follows, routine, can, why_not}. since: the version it is older
    than {what, v, date, kept}, or for a prompt {what: the parts of its brief that changed, changed: true}; follows: the label of the step above that it comes after, when only that one leaves it
    behind. An apart row, what the director set by hand under a plan that says otherwise: {scene, label, why: [text], message:
    what has Claude bring the plan to it}. A held row: {key, act: take | package | voice | review | guide, label, why: [text], job}."""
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
        for jb in cut.standing(data, sc):
            jid = jb["id"]
            step("prompt", jid, f"job:{jid}", f"job:{jid}" in older, fp.slot("job", jb, "prompt"),
                 f"the prompt of {jid}", sid, "plan", sid, f"the plan of {sid}", shots)
    order = list(ROUTINES)
    briefs = {x["item"]: x["text"].partition(" was written: ")[2] for x in found if x.get("cause") == "brief"}
    for s in steps:  # a prompt that knows what it was written from: what changed, by name
        if s["kind"] == "prompt" and briefs.get(s["key"]):
            s["since"] = {"what": briefs[s["key"]], "names": briefs[s["key"]].split(", "), "changed": True}
    back = {x["item"] for x in found if x["kind"] == "older-than" and x["text"].endswith(" again")}
    for s in steps:  # written from a version that was gone back from
        if s["key"] in back:
            s["since"]["back"] = True
    steps.sort(key=lambda s: order.index(s["kind"]))  # stable: scenes keep their order within a kind

    settle = []
    for x in found:
        act = HOLD.get(x["kind"])
        if x["kind"] in ("older-than", "apart"):
            continue
        if act is None:
            settle.append(x)
        elif act == "take":
            jid = x["item"].partition(":")[2].partition("/")[0]
            hold(f"job:{jid}", act, f"a new take of {jid}", x["text"], jid)
        elif act == "package":
            hold(x["item"], act, f"the package of {x['item'].partition(':')[2]}", x["text"])
        elif act == "guide":
            sid, _, rung = x["item"].partition(":")[2].partition("/")
            hold(x["item"], act, f"the {GUIDES[rung]} of {sid}", x["text"])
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
        for jb in cut.standing(data, sc):
            if ("prompt", jb["id"]) in by and jb["takes"] and ("take", jb["id"]) not in held:
                hold(f"job:{jb['id']}", "take", f"a new take of {jb['id']}", "its takes were made with the prompt as it is now",
                     jb["id"])
            if ("prompt", jb["id"]) in by and (L.dir / "jobs" / jb["id"] / "package.json").is_file():
                hold(f"job:{jb['id']}", "package", f"the package of {jb['id']}", "it was written from the prompt as it is now")
    apart = []
    for sc in scenes:
        said = [x for x in found if x["kind"] == "apart" and x["item"] == f"rung:{sc['id']}/plan"]
        if said:
            apart.append({"scene": sc["id"], "label": f"the plan of {sc.get('name') or sc['id']}", "why": [x["text"] for x in said],
                          "message": f"Write the next version of the plan of {sc['id']} so that it says what I set by hand: "
                          + "; ".join(x["text"] for x in said) + ". The scene and its shots hold my words (fp brief). Keep the rest of the plan "
                          "as it is. Start nothing."})
    return {"steps": steps, "apart": apart, "held": list(held.values()), "settle": settle}


def message(film: dict) -> str:
    """What the press sends; the server reads the steps again from the ledger when the turn begins."""
    return f"Redraft what is out of date in {film['id']}."


def version_of(s: dict) -> tuple[str, str]:
    """(scope, kind) of the one version a step registers, as `fp art` names it."""
    return f"film:{s['id']}" if s["kind"] == "script" else s["id"], s["kind"]


def words(film: dict, taken: list[dict], folder: str) -> str:
    """What the turn is told. Only ids of the ledger stand in it, never its text."""
    todo = "; ".join(f"{n}. {s['label']} with {s['routine']} as {' '.join(version_of(s))}" for n, s in enumerate(taken, 1))
    return (f"The director pressed Redraft for the film {film['id']}. Redraft these texts, one at a time, in this order: "
            f"{todo}. The routines are the files of those names in {folder}: read each before its first use and follow its "
            "Process for the text that exists, from the current version of what comes before it (the one you have just "
            "written, when it is in this list). Do not put a routine's Asks first question: keep what is on file (length, "
            "track, model, references) and say in the report what you kept. Register each once, when its text is "
            "done: art, the project, the scope and kind named with it, add, -, and its whole words as the call's text. This turn "
            "writes no file. Each is then the one in use, and the next "
            "one follows from it. Beside reading, the fp tool takes those registrations and nothing else in this "
            "turn: leave out a routine's other steps (a cast entry, a job's fields, its package), notes, flags and "
            "learnings, and name in the report what they would have been. When one cannot be written, say why and "
            "leave out what follows from it. Start no run. End with the new versions, and what only the director can make "
            "again now.")
