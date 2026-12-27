"""What the desk's jump box finds in a world (GET /api/find): its films, scenes, shots, jobs, cast, places, takes and
versions. Read only. A take's row has the shape of a row of Waiting on you (server.waiting_view), so the page names it
and addresses it the same way."""
from __future__ import annotations

import fp


def rows(L: fp.Ledger, file_of) -> list[dict]:
    """file_of(stored path) -> the API's {file}: asked only for a version its own page does not show, which the page
    opens over it."""
    data = L.data
    out = [{"kind": "film", "id": f["id"], "name": f.get("title"), "film": f["id"]} for f in fp.films_in_order(data)]
    scenes = fp.scenes_in_order(data)
    out += [{"kind": "scene", "id": sc["id"], "name": sc.get("name"), "scene": sc["id"], "film": sc.get("film")}
            for sc in scenes]
    bible = data["bible"]
    out += [{"kind": kind, "name": name} for kind, book in (("cast", "cast"), ("place", "locations"), ("prop", "props"))
            for name in bible.get(book) or {}]
    for sc in scenes:
        at = {"scene": sc["id"], "film": sc.get("film")}
        out += [{"kind": "shot", "id": sh["id"], **at} for sh in sc["shots"]]
        out += [{"kind": "job", "id": jb["id"], **at} for jb in sc["jobs"]]
        out += [{"kind": "take", "take": {"job": jb["id"], "n": t.get("n")}, "verdict": fp.cut.verdict(data, sc, jb, t), **at}
                for jb in sc["jobs"] for t in jb["takes"]]

    def versions(kind_type: str, owner: dict, kind: str, scope: str, at: dict, shown: str) -> None:
        """shown: which versions the page shows by itself: every one (a dropdown), the current one, or none."""
        sl = fp.slot(kind_type, owner, kind)
        for x in reversed(sl["versions"]):
            is_current = x.get("v") == sl["current"]
            on_page = shown == "every" or (shown == "current" and is_current)
            out.append({"kind": "version", "rung": kind, "review": {"scope": scope, "kind": kind, "v": x.get("v")},
                        "mark": fp.mark_of(x, is_current), "current": is_current,
                        "file": None if on_page else file_of(x.get("path")), **at})

    for f in fp.films_in_order(data):
        for kind in fp.FILM_KINDS:
            versions("film", f, kind, fp.FILM_SCOPE + f["id"], {"scene": None, "film": f["id"]}, "every")
    versions(fp.PROJECT, data, "song", fp.PROJECT, {"scene": None, "film": None}, "every")
    for sc in scenes:
        at = {"scene": sc["id"], "film": sc.get("film")}
        for kind in fp.KINDS["scene"]:
            versions("scene", sc, kind, sc["id"], at, "every" if kind == "refs" else "current")
        for sh in sc["shots"]:
            for kind in fp.KINDS["shot"]:
                versions("shot", sh, kind, sh["id"], at, "current" if kind == "board" else "none")
        for jb in sc["jobs"]:
            versions("job", jb, "prompt", jb["id"], at, "current")
    return out
