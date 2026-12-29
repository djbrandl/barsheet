"""Make one wanted picture on the local ComfyUI with Krea 2. The director starts it; Claude never does.

    python scripts/film_production/still_run.py <project folder> <rNNN>              # dry run: what would be made, ComfyUI's state
    python scripts/film_production/still_run.py <project folder> <rNNN> --go         # makes it
    add --seed N (default: a new one), --comfy URL (env COMFY_URL, default http://localhost:8000), --rev SHA1 (refuse when the
    ledger is not the one with this mark: the desk's quote was read from it), --stop-file FILE (end the run when FILE appears)
    --n N       pictures to choose from, one after another on seeds that count up, kept with the entry (fp picture keep)
    --like N    the same, each starting from that take of the entry and repainting part of it

Reads the wanted library entry: its words are the prompt, its look is what looks.resolve gives. The graph and the check of
what ComfyUI offers are render_recipes.py's, so a picture made here is made like the recipes' own renders. One entry, one
picture: it lands in the project's refs/ folder and fills the entry (fp.record_still), with the whole recipe as sent, the
seed, the look and where it came from. Pictures to choose from land in refs/candidates/ and join the entry
(pictures.record). The graph takes words only, except for an entry with a parent picture (a new look): that one is sent
through the Krea 2 Identity Edit (krea_edit.py).

Between two pictures ComfyUI is asked again. A job there, or one its canvas ran meanwhile, ends the run with what is made:
the next picture would have replaced those results.

--go refuses inside a desk panel turn (FILM_DESK_PANEL set at all), when the entry cannot be made (no words, another route,
locked, already filled, a look that is not whole, a file that is not on this PC), when ComfyUI cannot be reached, its queue
is not empty (asked again right before the job is queued), or it does not offer what the look names. While the picture is
made, ComfyUI is asked for this one job: when ComfyUI closes, or no longer has the job, the run ends and says so; when it is
only too busy to answer, the run waits, without a time limit of its own. A stop takes this job, and no other, out of ComfyUI.
Nothing is written under comfy_home by this script; ComfyUI keeps
its own copy in its output folder. A dry run writes nothing.

Exit codes: 0 done; 1 bad input; 2 ledger missing or corrupt; 3 refused (nothing was started); 4 the render failed;
5 the picture was made but the ledger did not register it; 6 stopped.
"""
from __future__ import annotations

import argparse
import copy
import http.client
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, krea_edit, render_recipes as rr  # noqa: E402
from film_production.core import settings, shelf  # noqa: E402
from film_production.desk import comfy_canvas  # noqa: E402
from film_production.h3_run import (EXIT_FAILED, EXIT_INPUT, EXIT_LEDGER, EXIT_OK, EXIT_REFUSED,  # noqa: E402
                                    EXIT_UNREGISTERED, comfy_state, state_line)

looks, pictures = fp.looks, fp.pictures
PANEL_REFUSAL = "refused: a picture cannot be made from a conversation on the desk. The director starts it."
SEED_MAX = 2 ** 32 - 1
EXIT_STOPPED = 6
POLL_S = 1.0
CLOSED_S = 10  # nothing has taken a connection for this long: ComfyUI is closed (a busy one takes it and answers late)
LOST_POLLS = 3  # it answers and has the job neither in its queue nor in its history
MUTE_S = 60  # it answers with errors, and its queue does not show the job
STOP_WAIT_S = 60  # how long a stopped job may take to leave: it ends at its next step
CANVAS_TRIES = 3  # looks at what ComfyUI holds before a run goes on to its next picture


def one_line(text) -> str:
    return " ".join(str(text or "").split())


def blockers(L, entry: dict, recipe: dict) -> list[str]:
    """Why this entry cannot be made as it stands."""
    rid, out = entry["id"], []
    if entry.get("kind") != "image":
        return [f"Library {rid} wants a {entry.get('kind')} file, not a picture."]
    if not shelf.to_make(entry):
        return [f"Library {rid} already has its picture. Ask for another like it."]
    if fp.state_of(entry) == "locked":
        out.append(f"Library {rid} is locked. Unlock it first.")
    if entry.get("route") != looks.ROUTE:
        out.append(f"Library {rid} is not on the Krea 2 route. Set its route first.")
    if not (entry.get("prompt") or "").strip():
        out.append(f"Library {rid} has no prompt yet. Write one first.")
    unread = pictures.blocked(fp, L, entry)
    out += unread or looks.problems(recipe)
    return out


def lacking(L, recipe: dict, url: str, reachable: bool, edit, start) -> list[str]:
    """The model files and parts a picture needs that this PC does not have: as ComfyUI says, and while it is closed, as its folder does."""
    home = fp.comfy_home()
    if reachable:
        try:
            ready(rr.Specs(rr.Comfy(url)), copy.deepcopy(recipe), edit, start)
            return []
        except rr.NotOffered as e:
            return [not_offered(e.rows) + "."]
        except (OSError, ValueError, LookupError, TypeError):
            pass  # it is asked again before anything is sent, and then its silence is a refusal
    return looks.missing_files(recipe, home) if (home / "models").is_dir() else []


def ready(specs, recipe: dict, edit, start) -> None:
    """NotOffered when this ComfyUI cannot make the picture; else the recipe has its files as ComfyUI names them."""
    if edit:  # any of the edit's own LoRAs will do
        have = specs.options("LoraLoaderModelOnly", "lora_name")
        for x in recipe["loras"]:
            if looks.file_name(x["path"]).startswith(pictures.EDIT_LORAS) and rr.offered(have, x["path"]) is None:
                x["path"] = looks.first_named(have, pictures.EDIT_LORAS) or x["path"]
    rr.check(specs, recipe, recipe["model"].get("shift_node") or looks.SHIFT_NODE, looks.loras_on(recipe))
    if gone := [(x, None, None) for x in krea_edit.needs(edit, start) if specs.c.kind(x) is None]:
        raise rr.NotOffered(gone, f"the server has no {gone[0][0]} node")


def file_mark(L) -> str | None:
    try:
        return fp.file_sha1(L.path)
    except OSError:
        return None


def picture_path(L, rid: str, seed: int, folder: Path | None = None) -> Path:
    """refs/<rid>_<seed>.png, or the next free name: never one that is there."""
    base, k = (folder or L.dir / "refs") / f"{rid}_{seed}", 1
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


HAS_NOT = {"unet_name": "ComfyUI does not list the model build {}", "clip_name": "ComfyUI does not list the text encoder {}",
           "vae_name": "ComfyUI does not list the VAE {}", "lora_name": "ComfyUI does not list the LoRA {}",
           "sampler_name": "ComfyUI does not know the sampler {}", "scheduler": "ComfyUI does not know the scheduler {}"}


def not_offered(rows: list[tuple]) -> str:
    """What this ComfyUI lacks for the look, in the director's words; a part of ComfyUI itself is named in the run log."""
    own = [looks.file_name(x) for x in looks.GUIDE["model"].values()]
    known = [HAS_NOT[name].format(looks.file_name(value)) + (f", which comes from {looks.SOURCE}" if looks.file_name(value) in own else "")
             for _, name, value in rows if name in HAS_NOT]
    if any(cls in krea_edit.ADDON_NODES for cls, _, _ in rows):
        known.append(f"Changing a picture needs an add-on that ComfyUI does not have yet, {krea_edit.ADDON}, and its LoRA. Making it by hand "
                     "works without it")
    return ". ".join(known or ["ComfyUI lacks a part that Krea 2 pictures are made with; the run log names it"])


def in_queue(q, pid: str) -> str | None:
    """running or pending, when this ComfyUI queue holds the job; else None."""
    for part, word in (("queue_running", "running"), ("queue_pending", "pending")):
        if any(isinstance(x, list) and len(x) > 1 and x[1] == pid for x in q.get(part) or []):
            return word
    return None


def cancel(c, q, pid: str, told: set) -> None:
    """Take this job out of ComfyUI and leave any other alone: out of the queue while it waits, stopped while it runs. Each is
    asked once (`told`); called on every round, so a job that began just as it was taken out of the queue is stopped too."""
    where = in_queue(q, pid)
    if where is None or where in told:
        return
    if where == "pending":
        c._post("/queue", {"delete": [pid]})
    else:
        c._post("/interrupt", {"prompt_id": pid})
    told.add(where)


def send(c, nodes: dict) -> str:
    """Queue the graph and give the job's id. The id is ours and goes with it, so when ComfyUI's answer is lost follow() can
    still look whether it has the job. Raises when it was not taken."""
    pid = str(uuid.uuid4())
    try:
        got = c._post("/prompt", {"prompt": nodes, "client_id": getattr(c, "client_id", "barsheet"), "prompt_id": pid})
    except (OSError, http.client.HTTPException, ValueError, RuntimeError) as e:
        code = getattr(e, "code", None) or next((int(m[1]) for m in [re.search(r"-> (\d{3}):", str(e))] if m), None)
        if (code and code < 500) or isinstance(getattr(e, "reason", e), ConnectionRefusedError):
            raise
        print(f"ComfyUI's answer to the job was lost: {type(e).__name__} {one_line(e)[:300]}; looking for the job {pid}")
        return pid
    if not isinstance(got, dict) or "error" in got or not isinstance(got.get("prompt_id"), str):
        raise RuntimeError(f"ComfyUI did not take the job: {one_line(json.dumps(got))[:3000]}")
    return got["prompt_id"]  # its own, from a ComfyUI that does not take ours


def follow(c, pid: str, stop: Path | None) -> tuple[dict | None, str | None, str | None]:
    """Wait for this one job: (ComfyUI's record of it, None, None), else (None, failed | stopped, why)."""
    refused_at = mute_at = asked = None
    told, lost = set(), 0
    while True:
        if stop and asked is None and stop.exists():
            asked = time.monotonic()
        held = None
        try:
            q = c._get("/queue")
            held = in_queue(q, pid)
            if asked:
                cancel(c, q, pid, told)
            hist = c._get(f"/history/{pid}")  # after the queue: a job that just ended is in one of the two
            refused_at = mute_at = None
            if isinstance(hist, dict) and isinstance(hist.get(pid), dict):
                return (None, "stopped", "The picture was stopped") if asked else (hist[pid], None, None)
            lost = 0 if held else lost + 1
            if lost >= LOST_POLLS:
                return (None, "stopped", "The picture was stopped") if asked else (
                    None, "failed", "ComfyUI no longer has this job: it was restarted, or the job was taken out there")
        except (OSError, http.client.HTTPException, ValueError, RuntimeError) as e:
            if isinstance(getattr(e, "reason", e), TimeoutError):  # it holds the connection and is busy
                refused_at = mute_at = None
            elif isinstance(e, (urllib.error.HTTPError, ValueError, RuntimeError)):  # it answers, but not about this job
                refused_at, lost = None, 0
                mute_at = None if held else mute_at or time.monotonic()  # while its queue holds the job, it is being made
                if mute_at and time.monotonic() - mute_at >= MUTE_S and not asked:
                    return None, "failed", "ComfyUI does not answer about this job any more"
            else:
                mute_at = None
                refused_at = refused_at or time.monotonic()
                if time.monotonic() - refused_at >= CLOSED_S:
                    return None, "stopped" if asked else "failed", "ComfyUI was closed while it made the picture"
        if asked and time.monotonic() - asked >= STOP_WAIT_S:
            return None, "stopped", "The run was stopped, but ComfyUI has not let go of the job; look at its queue"
        time.sleep(POLL_S)


def yields(url: str, ours: str | None, unread: bool = False) -> str | None:
    """Why a run does not go on to its next picture: ComfyUI has other work, or its canvas ran a job after `ours`, whose
    results the next picture would replace. Before a run has sent anything `ours` is the job ComfyUI held when it began, and unread says that
    this could not be read then."""
    for i in range(CANVAS_TRIES):
        c = comfy_canvas.read(url)
        if c["running"] or c["pending"]:
            return "ComfyUI got other work, so it stopped there"
        if c["holds"] is False or (c["holds"] and c["id"] == ours):
            return None
        if c["holds"]:
            return "a job ran from ComfyUI's canvas, so it stopped there and left those results"
        time.sleep(POLL_S if i < CANVAS_TRIES - 1 else 0)
    return None if unread else "what ComfyUI holds could not be read, so it stopped there"


def render(url: str, recipe: dict, stem: str, dest: Path, stop: Path | None = None, edit: dict | None = None,
           start: dict | None = None, sent: list | None = None) -> tuple[str | None, str | None]:
    """(None, None) with the picture at dest; else (refused | failed | stopped, why). edit, start: krea_edit's; the id
    ComfyUI gave the job goes to `sent`."""
    c = rr.Comfy(url)
    try:
        ready(rr.Specs(c), recipe, edit, start)
    except rr.NotOffered as e:
        print(f"ComfyUI's own names: {e}")
        return "refused", not_offered(e.rows)
    except (OSError, ValueError, LookupError, TypeError) as e:
        print(f"ComfyUI's node list did not read: {type(e).__name__} {one_line(e)}")
        return "refused", "ComfyUI did not say what it offers"
    try:
        nodes, save = rr.build_graph(recipe, stem, recipe["model"].get("shift_node") or looks.SHIFT_NODE, looks.loras_on(recipe))
        krea_edit.reshape(nodes, *(x and {**x, "path": c.upload(x["path"])} for x in (edit, start)))
        if stop and stop.exists():
            return "stopped", "The run was stopped before anything was sent"
        why = not_free(url, comfy_state(url))  # again: the checks above took a while
        if why:
            return "refused", why
        pid = send(c, nodes)
        if sent is not None:
            sent.append(pid)
        entry, state, why = follow(c, pid, stop)
        if entry is None:
            return state, why
        said = entry.get("status") if isinstance(entry.get("status"), dict) else {}
        if said.get("status_str") == "error" or not said.get("completed", True):
            print(f"ComfyUI's own words: {one_line(json.dumps(said))[:3000]}")
            if any(isinstance(x, list) and x[:1] == ["execution_interrupted"] for x in said.get("messages") or []):
                return "failed", "The picture was stopped in ComfyUI"
            return "failed", "ComfyUI did not finish the picture; the run log has its own words"
        files = c.output_files(entry, save)
        if not files:
            return "failed", "ComfyUI finished without a picture"
        c.fetch(files[0], dest)
    except Exception as e:  # noqa: BLE001 - whatever stopped it, the line below is what the director reads
        print(f"ComfyUI's own words: {type(e).__name__} {one_line(e)}")
        return "failed", "ComfyUI did not finish the picture; the run log has its own words"
    return (None, None) if dest.is_file() else ("failed", "ComfyUI's picture could not be read")


def not_free(url: str, st: dict) -> str | None:
    """Why nothing can be queued on this ComfyUI now."""
    if not st["reachable"]:
        return f"ComfyUI is not reachable at {url}. Start ComfyUI"
    if st["running"] or st["pending"]:
        return (f"ComfyUI's queue is not empty ({st['running']} running, {st['pending']} pending); nothing was queued")
    return None


def named(entry: dict) -> str:
    """An entry in the director's words: "Ada's sheet", else what it shows."""
    what, about = pictures.fills(entry), one_line(entry.get("about"))
    if what and not entry.get("guises"):
        return f"{what[1]}'s {pictures.BOOKS[what[0]][1]}"
    return (f'"{about if len(about) <= 80 else about[:77].rstrip() + "..."}"') if about else f"library {entry['id']}"


def gone_picture(L, x: dict | None) -> list[str]:
    return [f"The picture it starts from, {x['path']}, is not there any more."] if x and not fp.abs_path(L, x["path"]).is_file() else []


def run(argv=None, sent: list | None = None) -> int:
    """sent: ComfyUI's ids of the jobs a longer run has queued, this one's added; that run then takes the stop file away itself."""
    ap = argparse.ArgumentParser(prog="still_run.py", description="Make one wanted picture on the local ComfyUI.",
                                 allow_abbrev=False)  # --g must never mean --go
    ap.add_argument("project", help="the project folder")
    ap.add_argument("entry", help="the wanted library entry, rNNN")
    ap.add_argument("--go", action="store_true", help="make it (the director's go); without it, a dry run")
    ap.add_argument("--seed", type=int, help="the seed (default: a new one)")
    ap.add_argument("--n", type=int, help=f"make this many to choose from, at most {pictures.MOST}")
    ap.add_argument("--like", type=int, help="make them from this version of the entry's picture, by its number")
    ap.add_argument("--rev", help="the ledger's sha1 when this was quoted; refuse when it is another one now")
    ap.add_argument("--stop-file", type=Path, help="end the run, and its job in ComfyUI, when this file appears")
    ap.add_argument("--onto", metavar="SHOT", help="the press was on this shot itself: its picture is replaced, also a real one (said by the desk's start alone, kept nowhere)")
    ap.add_argument("--comfy", default=settings.comfy_url())
    a = ap.parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing; before anything is read
        print(PANEL_REFUSAL)
        return EXIT_REFUSED
    seed = secrets.randbelow(SEED_MAX + 1) if a.seed is None else a.seed
    if not 0 <= seed <= SEED_MAX:
        raise fp.UserError(f"the seed is a whole number from 0 to {SEED_MAX}")
    if a.n is not None and not 1 <= a.n <= pictures.MOST:
        raise fp.refusal(f"One press makes 1 to {pictures.MOST} pictures.")
    choose, n = a.n is not None or a.like is not None, a.n or (pictures.MANY if a.like else 1)
    L = fp.Ledger(a.project)
    marks = {file_mark(L)}  # before and after the reading: what is read is what has the mark
    L.load()
    marks.add(file_mark(L))
    if a.rev and marks != {a.rev}:
        print("refused: The project changed since this was prepared: prepare the picture again.")
        return EXIT_REFUSED
    entry = fp.find_ref(L.data, a.entry)
    rid = entry["id"]
    look, prompt, edit, start = pictures.plan(fp, L, entry, a.like)
    recipe = looks.sent(look["recipe"], prompt, seed)
    if start:
        recipe["sampler"]["denoise"] = start["denoise"]
    blocked = blockers(L, entry, recipe) + gone_picture(L, start)
    out = picture_path(L, rid, seed)
    st = comfy_state(a.comfy)
    blocked = blocked or lacking(L, recipe, a.comfy, st["reachable"], edit, start)
    print(f"picture {rid} of {one_line(L.data.get('project'))}: {one_line(entry.get('about'))}")
    # one line the desk reads whole, in ASCII: a line break of any kind in the words stays inside it
    print("facts: " + json.dumps({"id": rid, "about": entry.get("about"), "seed": seed,
                                  "prompt": recipe["prompts"]["positive"], "negative": recipe["prompts"]["negative"],
                                  "look": looks.said(look),
                                  "settings": looks.facts(recipe), "check": [] if edit else fp.krea_check(L.data, entry),
                                  "mark": pictures.mark(fp, (look, prompt, edit, start)), "n": n, "choose": choose, "edit": edit,
                                  "start": start}))
    print(state_line(a.comfy, st))
    print(f"writes: {n} picture{'s' if n > 1 else ''} to choose from in {fp.posix(L.dir / pictures.FOLDER)}, kept with library "
          f"{rid}; ComfyUI keeps its own copies in its output folder" if choose else
          f"writes: {fp.posix(out)}, which fills library {rid}; ComfyUI keeps its own copy in its output folder")
    for b in blocked:
        print(f"  blocked: {one_line(b)}")
    if not a.go:
        print("dry run: nothing started, nothing written" + (" (--go would be refused)" if blocked else ""))
        return EXIT_OK
    if blocked:
        print(f"refused: {one_line(blocked[0])}" + (f" (and {len(blocked) - 1} more above)" if len(blocked) > 1 else ""))
        return EXIT_REFUSED
    why = not_free(a.comfy, st)
    if why:
        print(f"refused: {why}.")
        return EXIT_REFUSED

    if not choose:
        try:
            state, why, line = one(L, a, entry, recipe, look, prompt, edit, start, None, [] if sent is None else sent)
        finally:
            if a.stop_file and sent is None:
                a.stop_file.unlink(missing_ok=True)
        if state:
            print(f"{state}: {why}.")
            return {"refused": EXIT_REFUSED, "stopped": EXIT_STOPPED}.get(state, EXIT_FAILED)
        if "registered (draft)" not in line:
            return EXIT_UNREGISTERED
        name, more = named(entry), line.split("; ")[1:]
        if more[:1] == [f"it is {name}"]:
            more = more[1:]
        elif pictures.fills(entry):
            name = "the picture"
        print("; ".join([f"end: {name[0].upper()}{name[1:]} is made", *more]))
        return EXIT_OK
    made, sent, state, why, lost = 0, [], None, None, False
    try:
        for i in range(n):
            if i:
                stopped = a.stop_file and a.stop_file.exists()
                state, why = ("stopped", "The run was stopped") if stopped else (None, yields(a.comfy, sent[-1]))
                if why:
                    break
            seed_i = (seed + i) % (SEED_MAX + 1)
            recipe["sampler"]["seed"] = seed_i
            state, why, line = one(L, a, entry, copy.deepcopy(recipe), look, prompt, edit, start, seed_i, sent)
            if state:
                break
            if "registered (draft)" not in line:
                lost, why = True, f"one more is in {pictures.FOLDER}, but the library did not take it"
                break
            made += 1
    finally:
        if a.stop_file:
            a.stop_file.unlink(missing_ok=True)
    of = f"{made} pictures" if made == n > 1 else f"{made} of {n} pictures" if n > 1 else f"{made or 'no'} picture"
    print(f"end: {of} to choose from {'are' if n > 1 else 'is'} made for {named(entry)}" + (f"; {why}" if why else ""))
    if state:
        print(f"{state}: {why}.")
    if state == "stopped":
        return EXIT_STOPPED
    if made:
        return EXIT_UNREGISTERED if lost else EXIT_OK  # what is there is there: the end line says what stopped the rest
    return EXIT_UNREGISTERED if lost else EXIT_REFUSED if state == "refused" else EXIT_FAILED


def one(L, a, entry: dict, recipe: dict, look: dict, prompt: str, edit: dict | None, start: dict | None, choose: int | None,
        sent: list) -> tuple[str | None, str | None, str]:
    """Make one picture and register it: (None, None, the ledger's line), else (refused | failed | stopped, why, "").
    choose: the seed of a picture to choose from; None: this one fills the entry."""
    rid, seed = entry["id"], recipe["sampler"]["seed"]
    folder = L.dir / (pictures.FOLDER if choose is not None else "refs")
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f".{rid}_{seed}.{os.getpid()}.part.png"
    sys.stdout.flush()
    t0 = time.monotonic()

    def whole(x: dict | None) -> dict | None:
        return x and {**x, "path": str(fp.abs_path(L, x["path"]).resolve())}
    try:
        state, why = render(a.comfy, recipe, f"{L.dir.name}_{rid}", part, a.stop_file, whole(edit), whole(start), sent)
        if state:
            return state, why, ""
        try:
            graph = has_graph(part)
        except OSError:
            return "failed", "what ComfyUI handed over is not a picture that reads", ""
        out = picture_path(L, rid, seed, folder)
        fp.files_.move_new(part, out)
    finally:
        part.unlink(missing_ok=True)
    if not graph:
        print("the picture holds no graph (ComfyUI runs with its metadata switched off), so ComfyUI cannot open it as a "
              "workflow; what made it is in the project")
    seconds = round(time.monotonic() - t0, 1)
    made = {"by": "still_run", "date": fp.now(), "route": looks.ROUTE, "recipe": recipe, "prompt": prompt,
            "look": looks.said(look),
            "references": [x["path"] for x in (edit, start) if x], "graph": graph, "seconds": seconds,
            **{k: look[k] for k in ("style",) if look.get(k)}, **({"edit": edit} if edit else {}), **({"start": start} if start else {})}
    line = pictures.record(fp, L.dir, rid, out, made) if choose is not None else fp.record_still(L.dir, rid, out, made, onto=a.onto)
    print(f"picture: {fp.posix(out)}")
    print(f"took: {seconds} s")
    print(line, flush=True)
    return None, None, line


def main(argv=None, sent: list | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        return run(argv, sent)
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
