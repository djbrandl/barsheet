"""What a film still lacks between its idea and its first prompts, in the order it is written: each a first draft by one
routine. It is the film's own needs (core/standing.py), so it and "what is next" never say different things. Writes and renders nothing.

steps(all_, film) -> [{"routine", "id", "what", "step", "cannot"}]; message(step): the turn that writes it."""
from __future__ import annotations

import fp
from film_production.core import kinds, shelf, standing

NO_IDEA = "Write in a line what the film is about first: everything else is built from that."


def asked(x: dict) -> bool:
    """Whether a library entry is a picture the film was said to need; one begun for a single shot (its storyboard) is not."""
    return shelf.to_make(x) and "storyboard" not in (x.get("tags") or [])


ROUTINES = {  # (the rung of a need, the kind of thing it is about): (the routine that writes it, what it writes)
    ("story", "film"): ("story-from-idea", "the idea"),
    ("script", "film"): ("script-from-story", "the script"),
    ("beats", "film"): ("script-to-scenes", "the scenes"),
    ("beats", "scene"): ("beats-from-script", "the beats of {}"),
    ("plan", "scene"): ("plan-from-beats", "the shots of {}"),
    ("prompt", "scene"): ("scenes-to-prompt", "the prompt of {}"),
}


def steps(all_: standing.Things, film: dict) -> list[dict]:
    """What the film's needs (Things.needs) ask to have written, one text after another: every scene's beats, then their shots, then the prompts."""
    data, fid, out = all_.data, film["id"], []

    def add(routine, ident, what, rung, cannot=None):
        if (routine, ident) not in [(x["routine"], x["id"]) for x in out]:
            out.append({"routine": routine, "id": ident, "what": what, "step": kinds.RUNG_STEP[rung], "cannot": cannot})

    asks = [n for n in all_.needs(film) if n.act in ("write", "add") and (not n.passed or n.rung == "prompt")]  # a prompt comes after the shots, and is still to be written
    for rung in ("story", "script", "beats"):
        for n in asks:
            if n.rung == rung and n.key.startswith("film:"):
                told = str(film.get("about") or "").strip() or fp.background_of(film) or fp.background_of(data)
                routine, what = ROUTINES[rung, "film"]
                add(routine, fid, what, rung, NO_IDEA if rung == "story" and not told else None)
    scenes = [n for n in asks if n.scene]
    if (any(n.rung == "prompt" for n in scenes) or not fp.film_scenes(data, film)) and not (
            data["bible"].get("cast") or data["bible"].get("locations") or data["bible"].get("props") or any(asked(x) for x in fp.library_of(data))):
        add("assets-from-script", fid, "the cast, places and pictures it needs", "refs")
    for rung in ("beats", "plan", "prompt"):
        for n in scenes:
            if n.rung == rung and not n.key.startswith("beat:"):  # one beat more in a planned scene is the director's to place
                routine, what = ROUTINES[rung, "scene"]
                add(routine, n.scene, what.format(all_.call(f"scene:{n.scene}")), rung)
    return out


def message(step: dict) -> str:
    return f"Draft the routine {step['routine']} for {step['id']}."


def view(all_: standing.Things, film: dict, to: str | None = None) -> dict:
    """to "storyboard": without the runs and their prompts. {next: {message, what, step} | None, left: [what], more: whether scenes not written yet will add to it, cannot}."""
    todo = [s for s in steps(all_, film) if to != "storyboard" or s["step"] != "shoot"]
    first = todo[0] if todo else None
    return {"next": {"message": message(first), "what": first["what"], "step": first["step"]} if first and not first["cannot"] else None,
            "left": [s["what"] for s in todo], "more": bool(todo) and not fp.film_scenes(all_.data, film),
            "cannot": first["cannot"] if first else None}
