"""Which clip a shot came from, and which stretch of it. Two places say so: the shot itself (`from_clip`: clip_shots.build made it from a video), and the 3D scene that a clip
was laid out in (<world>/blockout3d/<scene>/clip.json, which desk/blockout3d.py writes). Read only: the desk and the ledger both ask here. Stdlib only."""
from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("film-desk")
FOLDER = "blockout3d"
LAID = "clip.json"  # beside scene.json: which clip was laid out there last


def _thing(doc: dict, key: str):
    """An object of a scene, or what a shot's camera does (core/reply.js thing)."""
    kind, _, ident = key.partition(":")
    if kind == "object":
        return next((o for o in doc["objects"] if o["id"] == ident), None)
    shot = next((s for s in doc["shots"] if s["id"] == ident), None)
    line = shot and (doc["timeline"] if ident == doc["shot"] else shot["timeline"])
    return line and [line["keys"], line.get("interp"), line.get("speed")]


def replied(base: Path, sid: str, reply: str) -> dict | None:
    """What a reply changed (core/reply.js recorded): {scene, reply, rows, undone}. undone: the scene is as it was before it, however that came.
    None: it changed nothing, or the scene's folder is gone."""
    folder = base / FOLDER / sid
    try:
        it = json.loads((folder / "replies" / f"{reply}.json").read_text(encoding="utf-8"))
        if not it["rows"]:
            return None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("what a reply changed in the 3D scene %s could not be read", sid, exc_info=True)
        return None
    try:
        now = json.loads((folder / "scene.json").read_text(encoding="utf-8"))
        def off(k):  # as it was, as it was left when the reply was taken back, or taken away by hand since
            at = _thing(now, k)
            return at == _thing(it["was"], k) or ("back" in it and at == _thing(it["back"], k)) or (at is None and _thing(it["now"], k) is not None)
        undone = all(map(off, it["touched"]))
    except (OSError, ValueError, KeyError, TypeError):  # it is being written, or it is no scene: Undo says the rest
        undone = False
    return {"scene": sid, "reply": reply, "rows": it["rows"], "undone": undone}


def added(base: Path, sid: str) -> dict[str, list[dict]]:
    """The layouts that are in the scene, by the clip, as clip_layout.laid gives them: which things came with which stretch of it."""
    try:
        was = json.loads((base / FOLDER / sid / LAID).read_text(encoding="utf-8"))
        back = (replied(base, sid, was["reply"]) or {}).get("undone")
        return {k: [{**{x: float(row[x]) for x in ("from", "to")}, **{x: [str(i) for i in row[x]] for x in ("shots", "set", "cast")},
                      "at": {str(s): [float(a), float(b)] for s, (a, b) in row["at"].items()}} for row in v] for k, v in was["before" if back else "added"].items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        log.warning("which clip was laid out in the 3D scene %s could not be read", sid, exc_info=True)
        return {}


def laid(base: Path, sid: str) -> dict | None:
    """The clip that was laid out here last: {clip, date, scene3d: replied()}. None: none was, or nothing of it is known."""
    try:
        was = json.loads((base / FOLDER / sid / LAID).read_text(encoding="utf-8"))
        return {"clip": was["clip"], "date": was["date"], "scene3d": replied(base, sid, was["reply"])}
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("which clip was laid out in the 3D scene %s could not be read", sid, exc_info=True)
        return None


def stretches(base: Path, sid: str) -> tuple[str | None, dict[str, list[float]]]:
    """(the clip that was laid out in the 3D scene last, None: there is none; {a shot: its stretch of that clip, in seconds})."""
    clip = (laid(base, sid) or {}).get("clip")
    rows = added(base, sid).get(clip) or []
    return (clip if rows else None), {k: v for row in rows for k, v in row["at"].items()}


def stretch(sc: dict) -> dict[str, list]:
    """The shots of a scene that came from a video: {shot: [clip, from, to]}."""
    return {sh["id"]: [x["clip"], x["from"], x["to"]] for sh in sc.get("shots") or [] if isinstance(x := sh.get("from_clip"), dict) and {"clip", "from", "to"} <= x.keys()}


def of(L, sc: dict) -> tuple[str | None, dict[str, list]]:
    """of_scene, for a ledger that was loaded: the files beside the 3D scene are read once per load."""
    if sc["id"] not in L.laid:
        L.laid[sc["id"]] = stretches(Path(L.dir), sc["id"])
    return of_scene(Path(L.dir), sc, L.laid[sc["id"]])


def of_scene(base: Path, sc: dict, laid_: tuple | None = None) -> tuple[str | None, dict[str, list]]:
    """(the clip a scene was laid out from, or its shots came from; {a shot of the scene: [clip, from, to]}, in seconds of that clip). What was laid out last goes before what the shot says itself. laid_: stretches, where the caller has read them."""
    (rid, at), own = laid_ or stretches(base, sc["id"]), stretch(sc)
    if own and not at:
        rid = next(iter(own.values()))[0]
    of = {**own, **{s: [rid, *x] for s, x in at.items()}}
    return rid, {s["id"]: of[s["id"]] for s in sc["shots"] if s["id"] in of}
