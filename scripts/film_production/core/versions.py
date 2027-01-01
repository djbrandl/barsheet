"""The versions of a Take, worked out and never stored. Each video made of a job (and each request that failed) is a version, numbered as its
entry `n`; the job as it stands now is the current one. Where nothing was changed since the newest entry was made, that entry is the current
version; else the current one has no video yet and the next number. What waits for the director does not follow from it: the newest video does,
whatever was changed since (cut.to_pick).

What a take was made with is what it remembers (fp.made_with, fp.sent_facts); the job is read from the ledger, and nothing is compiled. `fp` is
the ledger's module, handed in by the caller."""
from __future__ import annotations

import re

from . import cut, files, idents, kinds, names, shelf
from .paid_model import FRAMING

NO_VIDEO = "no_video"  # the state of a current version that nothing was made of yet
PARTS = "its parts"  # what changed of a chained take: a panel, a seed, or how many
SETTINGS = ("h3_mode", "quality", "h3_final", "aspect", "h3_size", "sound", "steps", "h3_seed", "h3_loras", "frames_per_segment")  # fields of a job


# --------------------------------------------------------------------------- the settings a take remembers
def settings_of_inputs(inputs: dict) -> dict:
    """The settings of a paid run's inputs, by the job's fields; only those they hold."""
    out = {}
    if inputs.get("resolution"):
        out["quality"] = f"{inputs['resolution']}{' draft' if inputs.get('draft') else ''}"
    return {**out, **{k: inputs[x] for k, x in (("aspect", "aspect_ratio"), ("sound", "generate_audio")) if x in inputs}}


def settings_of(pkg: dict) -> dict:
    """The settings of a compiled package."""
    h3 = pkg.get("h3")
    if not isinstance(h3, dict):
        spec = (pkg.get("job_json") or {}).get("spec") or {}
        return settings_of_inputs(spec.get("inputs") or {})
    out = {"h3_mode": h3.get("mode"), "h3_size": f"{h3.get('width')}x{h3.get('height')}", "steps": h3.get("steps")}
    if h3.get("mode") == "chain":
        return {**out, "frames_per_segment": h3.get("frames")}
    return {**out, "h3_final": bool(h3.get("final")), "h3_seed": h3.get("seed"), "h3_loras": h3.get("loras") or []}


# --------------------------------------------------------------------------- what is new since a take was made
def whose(fp, L, rid: str, role: str | None = None) -> str:
    """A file of the library in the director's words: whose picture it is, else its name; its name too where it is sent for its framing alone."""
    e = next((x for x in L.data.get("library") or [] if x.get("id") == rid), None)
    if e and role != FRAMING and e.get("kind") != "audio" and (of := [n for k in ("cast", "locations", "props") for n in fp.links(e, k)]):
        return f"{of[0]}'s picture"
    return (names.book(L.data).get(f"library:{rid}") or {}).get("name") or "a file"


def _file_differs(fp, L, sha: str | None, path: str | None) -> bool:
    """Whether the file in use is not the one that was sent, by what it holds now: one can be painted or typed over on the disk."""
    if not sha or not path:
        return False
    try:
        return files.sha1(fp.abs_path(L, path)) != sha
    except OSError:
        return False  # a file that is gone is said elsewhere


def _refs(fp, L, jb: dict, mw: dict) -> list[str]:
    was = {(r.get("id"), r.get("role")): r for r in mw.get("refs") or []}
    if not all(re.fullmatch(r"r\d+", str(i)) for i, _ in was):
        return []  # sent by their paths: which entries of the library they were is not known
    now, lib = [(r.get("ref"), r.get("role")) for r in jb.get("refs") or []], {e.get("id"): shelf.flat(e) for e in L.data.get("library") or []}
    new = [x for x in now if x not in was or _file_differs(fp, L, was[x].get("sha1"), (lib.get(x[0]) or {}).get("path"))]
    turned = moved(was, now)
    return list(dict.fromkeys([*(whose(fp, L, *x) for x in new), *(f"{whose(fp, L, *x)} taken off" for x in was if x not in now and x not in turned)]))


def moved(was, now) -> dict[tuple, tuple]:
    """The references, as (library id, role), that are sent in another role now: {as it was: as it is}. One picture may be sent in two."""
    out, free = {}, [x for x in now if x not in was]
    for x in was:
        if x not in now and (y := next((y for y in free if y[0] == x[0]), None)):
            out[x] = y
            free.remove(y)
    return out


def _guide(L, jb: dict, mw: dict, aimed: str | None) -> list[str]:
    clip, was = jb.get("clip") or {}, mw.get("guide_sha1")
    lib = {e.get("id"): shelf.flat(e) for e in L.data.get("library") or []}
    sent = next((lib.get(r.get("ref")) or {} for r in jb.get("refs") or [] if r.get("role") == "guide"), None)
    there = clip.get("path") or (jb.get("inputs") or {}).get("video") or sent is not None
    now = clip.get("sha1") if clip.get("path") else None if (jb.get("inputs") or {}).get("video") else (sent or {}).get("sha1")
    if not there:
        return ["the guide video taken off"] if was else []
    if not was:  # new where the take says that it was made with none, and the job names the model that would get one now
        return ["the guide video"] if aimed and "guide_sha1" in mw else []
    return ["the guide video"] if now and now != was else []


def changed(fp, L, sc: dict, jb: dict, t: dict) -> list[str]:
    """What of the job is not what this take was made with, in the director's words; [] when nothing is, or when it cannot be told: of a take that
    does not say (an older one, the director's own video) only its prompt's version counts, where it names one."""
    with files.for_show(L.dir):  # a file that did not change since it was read is not read again
        return _changed(fp, L, sc, jb, t)


def _changed(fp, L, sc: dict, jb: dict, t: dict) -> list[str]:
    mw, slot = t.get("made_with") or {}, fp.slot("job", jb, "prompt")
    use, had = fp.current(slot), mw.get("prompt") or {}
    if not mw or mw.get("own") or mw.get("sent") == "hand":
        named = any(x.get("v") == had.get("v") for x in slot["versions"]) if had.get("v") else False
        return ["the prompt"] if named and use and use.get("v") != had["v"] else []
    targets, out = fp.load_targets(), []
    aimed = targets.job_target(jb)
    if t.get("target") and aimed != t["target"]:
        out.append("the model")
    if had and not use:
        out.append("the prompt taken off")
    elif had and use.get("v") != had.get("v"):
        out.append("the prompt")
    elif had and _file_differs(fp, L, fp.naming.sent_then(L, jb, mw)["prompt"].get("sha1"), use.get("path")):
        out.append("the prompt")
    said = {k: x for k, x in (mw.get("names") or {}).items() if "/" in k}
    lines = idents.lines_in(L.data) if said else {}
    if any(k in lines and lines[k].get("text") != x for k, x in said.items()):
        out.append("the words of a line")
    out += _refs(fp, L, jb, mw)
    if not out[:1] == ["the model"] and aimed != "h3":  # H3 takes no guide video
        out += _guide(L, jb, mw, aimed)
    parts = lambda rows: [(x.get("panel"), x.get("seed")) for x in rows or []]  # noqa: E731
    now = targets.settings_now(L, jb)
    if now.get("h3_mode") == "chain" and parts(mw.get("segments")) != parts((jb.get("h3") or {}).get("segments")):
        out.append(PARTS)
    if (held := cut.filmed(t)) and {x for x, _ in held.short(sc)} != {cut.short_id(sc, s) for s in jb.get("shots") or []}:
        out.append("the shots")
    if aimed == "h3" and "the model" not in out:
        then, ref = mw.get("carries") or {}, fp.carry_of(sc, jb)
        if then.get("take") != ref or ref and _file_differs(fp, L, then.get("sha1"), (cut.take_ref(L.data, ref) or {}).get("path")):
            out.append("what it continues from")
    if mw.get("duration_s") is not None and mw["duration_s"] != jb.get("duration_s"):
        out.append("the length")
    if "the model" not in out:  # each model has settings of its own
        was = mw.get("settings") or (settings_of_inputs({k: mw[k] for k in ("resolution", "draft")}) if "draft" in mw else {})
        for k in SETTINGS:
            if k in was and k in now and was[k] != now[k]:
                word = kinds.label("job", k)
                out.append(f"the {word if word == 'LoRAs' else word[:1].lower() + word[1:]}")
    return list(dict.fromkeys(out))


def changed_since(fp, L, sc: dict, jb: dict) -> list[str]:
    """What is new since the newest video of a job was made; [] when nothing is, or when there is none."""
    made = cut.videos(jb)
    return changed(fp, L, sc, jb, made[-1]) if made else []


def rows(things, sc: dict, jb: dict) -> list[dict]:
    """[{n, take, video, current, state, prompt_v, date}], the oldest first; things: standing.Things. take: the entry's number, None of a current
    version that nothing was made of. state: of a take (kinds.STATES), or NO_VIDEO."""
    fp, L = things.fp, things.L
    out = [{"n": t.get("n"), "take": t.get("n"), "video": not cut.no_video(t), "current": False, "state": things.take(sc, jb, t),
            "prompt_v": ((t.get("made_with") or {}).get("prompt") or {}).get("v"), "date": t.get("date")} for t in jb["takes"]]
    if out and not changed(fp, L, sc, jb, jb["takes"][-1]):
        out[-1]["current"] = True
        return out
    use = fp.current(fp.slot("job", jb, "prompt")) or {}
    return [*out, {"n": cut.last_n(jb) + 1, "take": None, "video": False, "current": True, "state": NO_VIDEO,
                   "prompt_v": use.get("v"), "date": use.get("edited") or use.get("date")}]
