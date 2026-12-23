"""A film copied as a variant: which parts of the ledger are copied, under which new ids. Pure functions over the ledger's
data; fp.py makes the ids and copies the files (fp film fork).

What the variant gets: the film's idea, script, length, background and scenes, with every version and its mark, each
scene's shots, lines and placed sound, and its current jobs. What stays the parent's alone: takes, their cost and
their reviews, the budget, the switch that sends what arrives to Google, the finish gate, flags, and jobs that are history.
The cast, places, locks and library are the world's: both films use the same ones. Every copied job starts as a draft with no
takes."""
from __future__ import annotations

import copy
import re

TEXT_KINDS = ("beats", "plan")  # a scene's text files; pictures, clips and sounds are never rewritten, so they are shared


def parent(data: dict, film: dict) -> dict | None:
    """What a film is a variant of: {"film", "title", "gone"}, None for a film that is no variant."""
    was = film.get("forked_from")
    if not isinstance(was, dict) or not isinstance(was.get("film"), str):
        return None
    now_ = next((f for f in data.get("films") or [] if f["id"] == was["film"]), None)
    return {"film": was["film"], "title": str((now_ or was).get("title") or was["film"]), "gone": now_ is None}


def line_of(film: dict) -> list[str]:
    """The films a variant comes from, the nearest first, kept with it since one in between may be gone from the world.
    One made before they were kept names the nearest alone."""
    was = film.get("forked_from")
    if not isinstance(was, dict):
        return []
    ids = was.get("films") if isinstance(was.get("films"), list) else [was.get("film")]
    return [x for x in ids if isinstance(x, str)]


def job_name(fid: str, jid: str) -> str:
    """The id of a job's copy: the variant's id first, so that no id starts with another job's. Film ids are never given
    again, so neither is this."""
    return f"{fid}_{re.sub(r'^f[0-9]+_', '', jid)}"


def line(sc: dict) -> list[str]:
    """The scenes a variant's scene comes from, the nearest first ([] for one that is no copy): every one of them, since
    one in between may be gone from the world."""
    was = sc.get("forked_from")
    ids = was.get("scenes") if isinstance(was, dict) else None
    return [x for x in ids if isinstance(x, str)] if isinstance(ids, list) else []


def made_with(sc: dict, fid: str) -> bool:
    """Whether the scene was copied when film fid was made, and not added to it or moved into it since."""
    was = sc.get("forked_from")
    return isinstance(was, dict) and was.get("film") == fid


def shot_names(sc: dict, sid: str) -> dict[str, str]:
    """{shot id: its copy's id} under the scene's new id. <scene>_<shot>: the part after the scene is what plans and
    stills name."""
    out = {}
    for sh in sc["shots"]:
        base = new = f"{sid}_{sh['id'].removeprefix(sc['id'] + '_')}"
        n = 1
        while new in out.values():
            n += 1
            new = f"{base}_{n}"
        out[sh["id"]] = new
    return out


def copy_scene(sc: dict, sid: str, fid: str, jobs: list[dict], names: dict[str, str]) -> dict:
    """The scene under its new id. jobs: those that go along; names: their new ids."""
    out = copy.deepcopy({k: v for k, v in sc.items() if k != "jobs"})
    out.update(id=sid, film=fid, forked_from={"film": fid, "scenes": [sc["id"], *line(sc)]})
    shots = shot_names(sc, sid)
    for sh in out["shots"]:
        sh["id"] = shots[sh["id"]]
    out["jobs"] = [copy_job(jb, names[jb["id"]], shots) for jb in jobs]
    return out


def copy_job(jb: dict, jid: str, shots: dict[str, str]) -> dict:
    out = copy.deepcopy({k: v for k, v in jb.items() if k not in ("takes", "waiver")})
    out.update(id=jid, takes=[], grade="draft", shots=[shots.get(s, s) for s in jb.get("shots") or []])
    return out


def carry_on(jobs: list[dict], names: dict[str, str]) -> None:
    """A copied local job that carries on from a take names the same take of that job's copy: one still to be made. A take
    of a job that has no copy (history, another film) stays the one it is."""
    for jb in jobs:
        h3 = jb.get("h3")
        src, sep, n = str(h3.get("context_from") or "").partition("/") if isinstance(h3, dict) else ("", "", "")
        if sep and src in names:
            h3["context_from"] = f"{names[src]}/{n}"


def texts(film: dict, fid: str, scenes: list[dict]):
    """(version, folder) of every text in a copied film: the file each needs a copy of, since a text is edited in place."""
    for slot in (film.get("artifacts") or {}).values():
        for v in slot.get("versions") or []:
            yield v, f"story/{fid}"
    for sc in scenes:
        slots = [sc.get("plan") or {}, *((sc.get("artifacts") or {}).get(k) or {} for k in TEXT_KINDS)]
        for slot in slots:
            for v in slot.get("versions") or []:
                yield v, f"scenes/{sc['id']}"
        for jb in sc["jobs"]:
            for v in (jb.get("prompt") or {}).get("versions") or []:
                yield v, f"jobs/{jb['id']}"
