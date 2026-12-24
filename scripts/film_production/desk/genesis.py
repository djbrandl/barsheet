"""What a film still lacks between its idea and its first prompts, in the order it is written: each a first draft by one
routine. A step the director wrote, or went past, is never written again. Reads a loaded ledger; writes and renders nothing.

steps(L, film) -> [{"routine", "id", "what", "step", "cannot"}]; message(step): the turn that writes it."""
from __future__ import annotations

import fp
from film_production.core import cut

NO_IDEA = "Write in a line what the film is about first: everything else is built from that."


def asked(x: dict) -> bool:
    """Whether a library entry is a picture the film was said to need; one begun for a single shot (its storyboard) is not."""
    return bool(x.get("wanted")) and "storyboard" not in (x.get("tags") or [])


def steps(L: fp.Ledger, film: dict) -> list[dict]:
    data, fid, out = L.data, film["id"], []

    def add(routine, ident, what, step, cannot=None):
        out.append({"routine": routine, "id": ident, "what": what, "step": step, "cannot": cannot})

    has = lambda kind_type, obj, kind: fp.current(fp.slot(kind_type, obj, kind)) is not None
    scenes = fp.film_scenes(data, film)
    if not scenes and not has("film", film, "script"):
        if not has("film", film, "story"):
            told = str(film.get("about") or "").strip() or fp.background_of(film) or fp.background_of(data)
            add("story-from-idea", fid, "the idea", "idea", None if told else NO_IDEA)
        add("script-from-story", fid, "the script", "script")
    if not scenes:
        add("script-to-scenes", fid, "the scenes", "script")
    prompted = lambda sc: any(has("job", jb, "prompt") or cut.last_n(jb) for jb in sc["jobs"])
    open_ = [sc for sc in scenes if not prompted(sc)]
    name = lambda sc: sc.get("name") or sc["id"]
    if (open_ or not scenes) and not (data["bible"].get("cast") or data["bible"].get("locations")
                                      or any(asked(x) for x in fp.library_of(data))):
        add("assets-from-script", fid, "the cast, places and pictures it needs", "assets")
    planned = lambda sc: has("scene", sc, "plan") or bool(sc["shots"])
    for sc in open_:
        if not planned(sc) and not has("scene", sc, "beats"):
            add("beats-from-script", sc["id"], f"the beats of {name(sc)}", "storyboard")
    for sc in open_:
        if not planned(sc):
            add("plan-from-beats", sc["id"], f"the shots of {name(sc)}", "storyboard")
    for sc in open_:
        add("scenes-to-prompt", sc["id"], f"the prompt of {name(sc)}", "shots")
    return out


def message(step: dict) -> str:
    return f"Draft the routine {step['routine']} for {step['id']}."


def view(L: fp.Ledger, film: dict, to: str | None = None) -> dict:
    """to "storyboard": without the runs and their prompts. {next: {message, what, step} | None, left: [what], more: whether scenes not written yet will add to it, cannot}."""
    todo = [s for s in steps(L, film) if to != "storyboard" or s["step"] != "shots"]
    first = todo[0] if todo else None
    return {"next": {"message": message(first), "what": first["what"], "step": first["step"]} if first and not first["cannot"] else None,
            "left": [s["what"] for s in todo], "more": bool(todo) and not fp.film_scenes(L.data, film),
            "cannot": first["cannot"] if first else None}
