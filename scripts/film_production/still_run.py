"""Make one wanted picture on the local ComfyUI with Krea 2. The director starts it; Claude never does.

    python scripts/film_production/still_run.py <project folder> <rNNN>              # dry run: what would be made, ComfyUI's state
    python scripts/film_production/still_run.py <project folder> <rNNN> --go         # makes it
    add --seed N (default: a new one), --comfy URL (env COMFY_URL, default http://localhost:8000)

Reads the wanted library entry: its words are the prompt, its look is what looks.resolve gives. The graph and the check of
what ComfyUI offers are render_recipes.py's, so a picture made here is made like the recipes' own renders. One entry, one
picture: it lands in the project's refs/ folder and fills the entry (fp.record_still), with the whole recipe as sent, the
seed, the look and where it came from. No reference picture is sent: the graph takes words only.

--go refuses inside a desk panel turn (FILM_DESK_PANEL set at all), when the entry cannot be made (no words, another route,
locked, already filled, a look that is not whole, a file that is not on this PC), when ComfyUI cannot be reached, its queue
is not empty, or it does not offer what the look names. Nothing is written under comfy_home by this script; ComfyUI keeps
its own copy in its output folder. A dry run writes nothing.

Exit codes: 0 done; 1 bad input; 2 ledger missing or corrupt; 3 refused (nothing was started); 4 the render failed;
5 the picture was made but the ledger did not register it.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp  # noqa: E402
from film_production.h3_run import (DEFAULT_COMFY, EXIT_FAILED, EXIT_INPUT, EXIT_LEDGER, EXIT_OK, EXIT_REFUSED,  # noqa: E402
                                    EXIT_UNREGISTERED, comfy_state, state_line)

looks = fp.looks
PANEL_REFUSAL = "refused: a picture cannot be made from the desk's Claude panel. The director starts it."
SEED_MAX = 2 ** 32 - 1
TIMEOUT_S = 3600


def blockers(L, entry: dict, recipe: dict) -> list[str]:
    """Why this entry cannot be made as it stands."""
    rid, out = entry["id"], []
    if entry.get("kind") != "image":
        return [f"Library {rid} wants a {entry.get('kind')} file, not a picture."]
    if not entry.get("wanted"):
        return [f"Library {rid} already has its picture. Ask for another like it."]
    if fp.state_of(entry) == "locked":
        out.append(f"Library {rid} is locked. Unlock it first.")
    if entry.get("route") != looks.ROUTE:
        out.append(f"Library {rid} is not on the Krea 2 route. Set its route first.")
    if not (entry.get("prompt") or "").strip():
        out.append(f"Library {rid} has no prompt yet. Write one first.")
    out += looks.problems(recipe)
    models = fp.COMFY_HOME / "models"
    if not models.is_dir():
        return [*out, f"The ComfyUI workspace was not found (comfy_home in {fp.LOCAL_CONFIG} names it)."]
    files = [("model build", "diffusion_models", looks.as_dict(recipe.get("model")).get("unet"))]
    files += [("LoRA", "loras", x.get("path")) for x in looks.loras_on(recipe)]
    for word, folder, name in files:
        if isinstance(name, str) and name.strip() and not (models / folder / name.replace("\\", "/")).is_file():
            out.append(f"The {word} {name} is not on this PC.")
    return out


def picture_path(L, rid: str, seed: int) -> Path:
    """refs/<rid>_<seed>.png, or the next free name: never one that is there."""
    base, k = L.dir / "refs" / f"{rid}_{seed}", 1
    out = base.with_name(base.name + ".png")
    while out.exists():
        k += 1
        out = base.with_name(f"{base.name}_{k}.png")
    return out


def has_graph(png: Path) -> bool:
    """Whether the picture carries the graph that made it, which is how ComfyUI opens it."""
    from PIL import Image
    try:
        with Image.open(png) as im:
            im.load()
            graph = json.loads(im.info.get("prompt") or "null")
        return isinstance(graph, dict) and bool(graph)
    except ValueError:
        return False


def render(url: str, recipe: dict, stem: str, dest: Path) -> tuple[str | None, str | None]:
    """(None, None) with the picture at dest; else (refused | failed, why)."""
    try:
        from film_production import render_recipes as rr
    except (ImportError, OSError) as e:
        print(f"the renderer did not load: {e}")
        return "refused", f"the renderer could not be loaded (comfy_home in {fp.LOCAL_CONFIG} names the ComfyUI workspace)"
    c = rr.Comfy(url)
    shift_node = recipe["model"].get("shift_node") or "ModelSamplingAuraFlow"
    loras = looks.loras_on(recipe)
    try:
        rr.check(rr.Specs(c), recipe, shift_node, loras)
    except ValueError as e:
        return "refused", f"ComfyUI does not offer what the look names: {e}"
    except (OSError, KeyError, LookupError, TypeError) as e:
        print(f"ComfyUI's node list did not read: {type(e).__name__} {e}")
        return "refused", "ComfyUI did not say what it offers"
    try:
        nodes, save = rr.build_graph(recipe, stem, shift_node, loras)
        entry = c.wait(c.queue(nodes), timeout=TIMEOUT_S, poll=1.0, label=stem)
        files = c.output_files(entry, save)
        if not files:
            return "failed", "ComfyUI finished without a picture"
        c.fetch(files[0], dest)
    except Exception as e:  # noqa: BLE001 - whatever stopped it, the line below is what the director reads
        print(f"ComfyUI's own words: {type(e).__name__} {e}")
        return "failed", "ComfyUI did not finish the picture; the run log has its own words"
    return (None, None) if dest.is_file() else ("failed", "ComfyUI's picture could not be read")


def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="still_run.py", description="Make one wanted picture on the local ComfyUI.",
                                 allow_abbrev=False)  # --g must never mean --go
    ap.add_argument("project", help="the project folder")
    ap.add_argument("entry", help="the wanted library entry, rNNN")
    ap.add_argument("--go", action="store_true", help="make it (the director's go); without it, a dry run")
    ap.add_argument("--seed", type=int, help="the seed (default: a new one)")
    ap.add_argument("--comfy", default=os.environ.get("COMFY_URL") or DEFAULT_COMFY)
    a = ap.parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing; before anything is read
        print(PANEL_REFUSAL)
        return EXIT_REFUSED
    seed = secrets.randbelow(SEED_MAX + 1) if a.seed is None else a.seed
    if not 0 <= seed <= SEED_MAX:
        raise fp.UserError(f"the seed is a whole number from 0 to {SEED_MAX}")
    L = fp.Ledger(a.project).load()
    entry = fp.find_ref(L.data, a.entry)
    rid, look = entry["id"], looks.resolve(L.data, entry)
    prompt = (entry.get("prompt") or "").strip()
    recipe = looks.sent(look["recipe"], prompt, seed)
    blocked = blockers(L, entry, recipe)
    out = picture_path(L, rid, seed)
    st = comfy_state(a.comfy)
    print(f"picture {rid} of {L.data.get('project')}: {entry.get('about') or ''}")
    # one line the desk reads whole: words with line breaks stay words
    print("facts: " + json.dumps({"id": rid, "about": entry.get("about"), "seed": seed,
                                  "prompt": recipe["prompts"]["positive"], "negative": recipe["prompts"]["negative"],
                                  "look": {k: look[k] for k in ("id", "title", "source", "of")},
                                  "settings": looks.facts(recipe)}, ensure_ascii=False))
    print(state_line(a.comfy, st))
    print(f"writes: {fp.posix(out)}, which fills library {rid}; ComfyUI keeps its own copy in its output folder")
    for b in blocked:
        print(f"  blocked: {b}")
    if not a.go:
        print("dry run: nothing started, nothing written" + (" (--go would be refused)" if blocked else ""))
        return EXIT_OK
    if blocked:
        print(f"refused: {blocked[0]}" + (f" (and {len(blocked) - 1} more above)" if len(blocked) > 1 else ""))
        return EXIT_REFUSED
    if not st["reachable"]:
        print(f"refused: ComfyUI is not reachable at {a.comfy}. Start ComfyUI.")
        return EXIT_REFUSED
    if st["running"] or st["pending"]:
        print(f"refused: ComfyUI's queue is not empty ({st['running']} running, {st['pending']} pending); "
              f"nothing was queued.")
        return EXIT_REFUSED

    out.parent.mkdir(exist_ok=True)
    part = out.with_name(f".{out.stem}.{os.getpid()}.part.png")
    sys.stdout.flush()
    t0 = time.monotonic()
    try:
        state, why = render(a.comfy, recipe, f"{L.dir.name}_{rid}", part)
        if state:
            print(f"{state}: {why}.")
            return EXIT_REFUSED if state == "refused" else EXIT_FAILED
        try:
            graph = has_graph(part)
        except OSError:
            print("failed: what ComfyUI handed over is not a picture that reads.")
            return EXIT_FAILED
        out = picture_path(L, rid, seed)
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    if not graph:
        print("the picture holds no graph (ComfyUI runs with its metadata switched off), so ComfyUI cannot open it as a "
              "workflow; what made it is in the project")
    made = {"by": "still_run", "date": fp.now(), "route": looks.ROUTE, "recipe": recipe, "prompt": prompt,
            "look": {k: look[k] for k in ("id", "title", "source", "of")}, "references": [], "graph": graph,
            "seconds": round(time.monotonic() - t0, 1)}
    line = fp.record_still(L.dir, rid, out, made)
    print(f"picture: {fp.posix(out)}")
    print(line)
    return EXIT_OK if "registered (draft)" in line else EXIT_UNREGISTERED


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        return run(argv)
    except fp.UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_INPUT
    except fp.LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_LEDGER
    except OSError:
        print("error: a file of the project could not be read or written", file=sys.stderr)
        return EXIT_INPUT


if __name__ == "__main__":
    sys.exit(main())
