"""The film check: every scene, shot and prompt of one film put side by side, for one reader who did not write them, and what the desk
can tell by itself. The reader names where two places do not agree (PASSES); `gaps` names what a prompt leaves out of its scene, without
a reader. The desk's half is desk/consistency.py; `fp film-check` prints the same for a reader outside the desk. Writes nothing.

A film is read in parts, so its length does not matter: each reading holds the whole film in short (who and what is in it, and of each
scene its light, its people as they are there, what happens and what must be seen), and a few scenes in full with their prompts (`layer`,
`groups`). After a change only the scenes it touched are read so, with the scene before and after each.
"""
from __future__ import annotations

import fp

PASSES = {  # the order they are read in: {id: (its name, what it asks)}
    "characters": ("Characters", "the same face, hair, build and clothes of somebody in every scene and prompt, and as their description and the "
                                 "pictures of them say, unless a scene changes them"),
    "condition": ("Condition", "injuries, blood, dirt, torn clothes and carried things: as the shot and the scene before left them, until the "
                               "story changes them; on the same side of the body, in the same place"),
    "staging": ("Staging", "who is on which side, which way they face, which hand or foot, what is held and by what, where they are when a "
                           "scene ends and the next one goes on"),
    "action": ("Action", "what happens, in which order, by whom, with which times: the scene, its shots, its lines and each prompt of them"),
    "look": ("Look", "the drawing or picture style, the light, the time of day, the colours, the place"),
}
UNREAD = ("why", "intent", "cut_out", "lens", "beats", "colour", "tone", "purpose", "driver", "value")  # what no two places can disagree about here
READ_MAX = 60_000  # characters of the scenes one reading gets in full: some three scenes with their prompts
IN_SHORT = ("action", "details", "range_s")  # what is told of a shot in the film in short
LAWS = ("injuries", "directed")  # the rows of prompt_check that hold a prompt against its scene
ASK = (
    "These are the scenes of one film in the order they play, each with its shots, and the prompts that were written from them; the "
    "prompts go to different video models, which see one prompt each and nothing else. A scene marked 'in short' is there for what comes before "
    "and after, and its prompts are not shown: another reading has it in full, so list nothing that is only between scenes in short. Read them "
    "all, in order, once for each of these:\n"
    + "\n".join(f"- {k}: {asks}." for k, (_, asks) in PASSES.items()) +
    "\nList every place where two statements cannot both hold in this film: between a scene and a prompt of it, between two shots, "
    "between one scene and the next, between two prompts of one scene, or within one prompt. Not one of them: something one text leaves "
    "out, a change the story itself tells, other words for the same thing, what one model's form asks for, a prompt that says more than its "
    "scene without going against it. Left and right are the frame's, and a cut to another angle can turn them. Facts only: no quality judgment, no "
    "fix, no ranking. Answer with one JSON object and nothing else:\n"
    '{"contradictions": [{"pass": "staging", "what": "one plain sentence", "a": {"source": "S1", "quote": "the exact words there"}, '
    '"b": {"source": "S2", "quote": "the exact words there"}}]}\n'
    "pass: " + " | ".join(PASSES) + ". One row for each. A quote is copied letter for letter, long enough to find, at most 200 "
    'characters. With none: {"contradictions": []}')


def film_of(data: dict, fid: str) -> dict:
    film = next((f for f in data.get("films") or [] if f["id"] == fid), None)
    if film is None:
        raise fp.UserError(f"no film {fid}")
    return film


def takes_of(sc: dict) -> list[dict]:
    """The takes of a scene that are still worked with."""
    return [j for j in sc.get("jobs") or [] if not j.get("archived")]


def prompt_of(L, job: dict) -> str | None:
    """The words of a take's prompt in use; None where it has none or its file does not read."""
    try:
        return fp.prompt_text(L, job)[0] if (job.get("prompt") or {}).get("current") else None
    except (OSError, fp.UserError, fp.files_.NotAPath):
        return None


def called(sc: dict, n: int) -> str:
    return f"Scene {n}, {sc.get('name') or sc['id']}"


def facts(part) -> list[str]:
    acts = any(f.key == "action" for f in part.facts)  # its beats say the same once more
    return [f"{f.label}: {f.value}" for f in part.facts if f.key not in UNREAD and not (acts and f.key.startswith("beat "))]


def sources(L, film: dict) -> tuple[list[dict], list[str]]:
    """([{item, label, text, script: whether it is a prompt, scene: the scene it is of or None, brief: a scene in short}], what is not
    there to read, in words), in the film's order: the style, who and what is in it, then each scene with its shots and the prompts of its
    takes. All of it in full: `layer` makes one reading of it."""
    world, out, missing = fp.model.World(fp, L), [], []
    scenes = [world.scene(sc["id"]) for sc in fp.film_scenes(L.data, film)]

    def put(item: str, label: str, lines: list[str], script: bool = False, scene: str | None = None, **more) -> None:
        text = "\n".join(x for x in lines if x)
        if text.strip():
            out.append({"item": item, "label": label, "text": text, "script": script, "scene": scene, **more})

    style = fp.styles.chosen(L.data, film)[0]
    if style:
        put(f"film:{film['id']}", f"The art style {style.get('title') or style['id']}", [str(style.get("words") or "")])
    library = {e["id"]: e for e in L.data.get("library") or [] if e.get("id")}
    sent = [library[i] for i in dict.fromkeys(r.get("ref") for sc in scenes for j in takes_of(sc.row) for r in j.get("refs") or []) if i in library]
    for kind, key, word, book in ((fp.model.Character, "cast", "cast", "cast"), (fp.model.Place, "location", "location", "locations"), (fp.model.Prop, "props", "prop", "props")):
        names = dict.fromkeys(x for sc in scenes for s in sc.shots for x in ([s.value(key)] if key == "location" else s.value(key) or []) if x)
        for name in names:
            one = world.named(kind, name)
            shows = [e for e in sent if name in (e.get(book) or [])]
            put(f"{word}:{name}", f"{'Place' if key == 'location' else word.capitalize()}: {name}",
                [f"name: {name}", *(facts(one.part(name)) if one else []),
                 *(f"A picture of them that is sent: {e.get('name') or e['id']}. {e.get('about') or ''}".strip() for e in shows if e.get("name") or e.get("about"))])
    for n, sc in enumerate(scenes, 1):
        around = [p for p in sc.around(sc.shots) if p.key.startswith(("scene:", "cast:"))]
        here = [x for p in around if p.key.startswith("scene:") for x in facts(p)]
        who = [f"{p.key.partition(':')[2]}: " + "; ".join(f"{f.label.lower()}: {f.value}" for f in p.facts if f.key not in ("about", *UNREAD)) for p in around
               if p.key.startswith("cast:") and any(f.key not in ("about", *UNREAD) for f in p.facts)]
        shots = [f"\nShot {i}\n" + "\n".join(facts(s.part(s.id, s.told()))) for i, s in enumerate(sc.shots, 1)]
        timed = {f.key.partition(" ")[2] for s in sc.shots for f in s.told() if f.key.startswith(("line ", "over "))}
        loose = [f"A line with no shot of its own yet, {ln.get('who') or 'nobody named'}: \"{ln['text']}\"" for ln in sc.row.get("lines") or []
                 if ln.get("text") and ln["id"] not in timed]
        short = [f"Shot {i}: " + "; ".join(str(f.value) if f.key == "action" else f"{f.label.lower()}: {f.value}" for f in s.part(s.id, s.told()).facts if f.key in IN_SHORT)
                 for i, s in enumerate(sc.shots, 1)]
        put(f"scene:{sc.id}", called(sc.row, n), [*here, *who, *shots, *loose], scene=sc.id, brief="\n".join(x for x in (*here, *who, *short) if x))
        for job in takes_of(sc.row):
            if not (job.get("prompt") or {}).get("current"):
                continue
            label = f"{called(sc.row, n)}: the prompt of {job.get('name') or job['id']} ({job.get('target') or job.get('route') or 'no model'}, {job['id']})"
            text = prompt_of(L, job)
            if text and text.strip():
                put(f"job:{job['id']}", label, [text], True, sc.id)
            else:
                missing.append(f"{label}: its file could not be read")
    return out, missing


def scenes_of(rows: list[dict]) -> list[str]:
    """The scenes of a film's sources, in its order."""
    return list(dict.fromkeys(s["scene"] for s in rows if s["scene"]))


def layer(rows: list[dict], full) -> list[dict]:
    """One reading of a film's sources: the scenes `full` as they are, each other scene in short and without its prompts. A scene in short
    keeps its whole text as `whole`, by which a change of it is told."""
    return [s if s["scene"] is None or s["scene"] in full else {**s, "label": f"{s['label']}, in short", "text": s["brief"], "short": True, "whole": s["text"]}
            for s in rows if s["scene"] is None or s["scene"] in full or "brief" in s]


def groups(rows: list[dict], touched=None, together=()) -> list[list[str]]:
    """The scenes that are read in full together, a list for each reading: all of the film, or those touched with the scene before and after
    each. Scenes that follow each other stay together as far as READ_MAX goes; a longer scene is a reading of its own. `together`: pairs of scenes that one reading has to hold both of."""
    order = scenes_of(rows)
    near = set(order) if touched is None else {order[k] for i, sid in enumerate(order) if sid in touched for k in (i - 1, i, i + 1) if 0 <= k < len(order)}
    out, held = [], 0
    for sid in (x for x in order if x in near):
        size = sum(len(s["text"]) for s in rows if s["scene"] == sid)
        if not out or held + size > READ_MAX:
            out.append([])
            held = 0
        out[-1].append(sid)
        held += size
    for a, b in together:
        if {a, b} & near and not any({a, b} <= set(g) for g in out):
            out.append([x for x in order if x in (a, b)])
    return out


def gaps(L, film: dict) -> list[dict]:
    """What the desk tells by itself: [{item, label, says}], a row for each thing a prompt leaves out of its scene or holds alone, and for
    each clash of two scenes' continuity."""
    import targets  # it needs fp whole
    out = []
    scenes = fp.film_scenes(L.data, film)
    clashes = fp.continuity.follow(scenes)
    for n, sc in enumerate(scenes, 1):
        out += [{"item": f"scene:{sc['id']}", "label": called(sc, n), "says": fp.continuity.sentence(sc, x)} for x in (clashes.get(sc["id"]) or {}).get("clashes") or []]
        for job in takes_of(sc):
            text = prompt_of(L, job)
            if not text:
                continue
            # a prompt written by hand for some other purpose is still one of this scene
            rows = (*targets.injuries_row(L, job, text), *targets.directed_row(L, job, text, targets.job_target(job), job.get("duration_s")))
            out += [{"item": f"job:{job['id']}", "label": f"{called(sc, n)}, {job.get('name') or job['id']}", "says": h["says"]}
                    for r in rows if r["id"] in LAWS and r["state"] == "broken" for h in r["hits"]]
    return out


def sheet(L, film: dict, full=()) -> str:
    """One reading as a text, for a reader outside the desk: the film in short, with the scenes `full` in full. With none of them it names
    the readings that the whole film takes."""
    rows, missing = sources(L, film)
    if unknown := [x for x in full if x not in scenes_of(rows)]:
        raise fp.UserError(f"no scene of film {film['id']} that can be read: {', '.join(unknown)}")
    given, found = layer(rows, full), gaps(L, film)
    if not full:
        return "\n\n".join(["The film in short. Its scenes are read in full a few at a time, each reading with this beside them:\n" + "\n".join(
            f"fp film-check {L.cli} --film {film['id']} --scene {','.join(g)}" for g in groups(rows)),
            *(f"=== {s['label']} [{s['item']}]\n{s['text']}" for s in given)]) + "\n"
    return "\n\n".join([ASK, *(f"=== S{i}: {s['label']} [{s['item']}]\n{s['text']}" for i, s in enumerate(given, 1)),
                        *(["=== Not there to read\n" + "\n".join(missing)] if missing else []),
                        "=== Already told by the desk, not to be listed again\n" + ("\n".join(f"- {g['label']}: {g['says']}" for g in found) or "nothing")]) + "\n"
