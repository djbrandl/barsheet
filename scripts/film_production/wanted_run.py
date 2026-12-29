"""Make every picture a film still wants that costs nothing, one after another. The director starts it; Claude never does.

    python scripts/film_production/wanted_run.py <project folder> [--film F]          # dry run: what would be made, what is left out
    python scripts/film_production/wanted_run.py <project folder> [--film F] --go     # makes them
    add --rough for a quick picture of every shot of the film that has none, in place of what is wanted (rough_stills.py),
    --rev SHA1 (refuse when the ledger is not the one with this mark), --mark MARK (refuse when the list is not the one that was
    shown), --comfy URL, --tool PATH (the program that makes pictures on a plan), --stop-file FILE (end the run when FILE appears)

The list and its order are wanted_list.py's, or rough_stills.py's. Each picture is made by the program that makes it alone, still_run.py or picture_send.py,
in this process, so whatever holds for one holds here. One that cannot be made is left out with its reason and the next one goes on.
Two failures of one maker one after another, ComfyUI closed or busy, or paid credits used on a plan end that maker's part of the list.
Lines the desk reads: `making: {json}` before each picture, theirs, `left: {json}` for each that is left out, `end of list: ...`.

Exit codes: still_run.py's. A run that made some of them ends with 0; the end line and the left lines say what it did not make.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import fp, picture_send, rough_stills, still_run, wanted_list  # noqa: E402
from film_production.core import settings, stills  # noqa: E402
from film_production.still_run import (EXIT_FAILED, EXIT_INPUT, EXIT_LEDGER, EXIT_OK, EXIT_REFUSED, EXIT_STOPPED,  # noqa: E402
                                       EXIT_UNREGISTERED, PANEL_REFUSAL, one_line)

FAILS = 2  # of one maker, one after another: the rest would fail too
NO_SHOT = "Every shot of the film has a picture, or nothing is written yet about the ones that have none."
SAID = ("end: ", "refused: ", "failed: ", "stopped: ", "error: ")


class Both(io.TextIOBase):
    """What a picture's own program prints, passed on and kept."""
    def __init__(self, out):
        self.out, self.text = out, ""

    def write(self, s):
        self.text += s
        return self.out.write(s)

    def flush(self):
        self.out.flush()


def why_of(text: str) -> str:
    """The last thing a picture's program said of itself, without its word."""
    line = next((x for x in reversed(text.splitlines()) if x.startswith(SAID)), "failed: it ended without saying how")
    return line.split(": ", 1)[1].rstrip(".")


def make(a, rid: str, row: dict, sent: list) -> tuple[int, str]:
    """One picture by its own program: (its exit code, what it said)."""
    out = Both(sys.stdout)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        if row["how"] == stills.LOCAL:
            code = still_run.main([a.project, rid, "--go", f"--comfy={a.comfy}", *([f"--stop-file={a.stop_file}"] if a.stop_file else [])], sent)
        else:
            code = picture_send.main([a.project, rid, "--go", *([f"--tool={a.tool}"] if a.tool else [])], sent)
    return code, "it is in the references folder, but the library did not take it" if code == EXIT_UNREGISTERED else why_of(out.text)


def run(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wanted_run.py", description="Make every wanted picture that costs nothing.", allow_abbrev=False)
    ap.add_argument("project", help="the project folder")
    ap.add_argument("--film", help="what this film wants; without it, what the world wants")
    ap.add_argument("--rough", action="store_true", help="a rough still of every shot of the film that has no picture")
    ap.add_argument("--go", action="store_true", help="make them (the director's go); without it, a dry run")
    ap.add_argument("--rev", help="the ledger's sha1 when this was quoted; refuse when it is another one now")
    ap.add_argument("--mark", help="the mark of the list that was shown; refuse when it is another one now")
    ap.add_argument("--stop-file", type=Path, help="end the run when this file appears")
    ap.add_argument("--comfy", default=settings.comfy_url())
    ap.add_argument("--tool", help="the program that makes a picture on a plan, in place of this PC's own")
    a = ap.parse_args(argv)
    if a.go and "FILM_DESK_PANEL" in os.environ:  # set at all, even to nothing; before anything is read
        print(PANEL_REFUSAL)
        return EXIT_REFUSED
    L = fp.Ledger(a.project)
    marks = {still_run.file_mark(L)}  # before and after the reading: what is read is what has the mark
    L.load()
    marks.add(still_run.file_mark(L))
    film = fp.find_film(L.data, a.film)["id"] if a.film else None
    listed = source(a).rows(fp, L, film, a.tool)
    todo, now = listed["make"], wanted_list.mark(listed)
    none = NO_SHOT if a.rough else "Nothing that is wanted can be made by this press."
    n = len(todo)
    if a.go and (a.rev and marks != {a.rev} or a.mark and a.mark != now):
        print("refused: The project changed since this was prepared: prepare the pictures again.")
        return EXIT_REFUSED
    print(f"{'a rough still of every shot without a picture' if a.rough else 'every picture still wanted'} of {film or one_line(L.data.get('project'))}: {n} to make, {len(listed['left'])} left out")
    print("facts: " + json.dumps({**listed, "film": film, "n": n, "mark": now}))
    print(f"writes: {n} picture{'' if n == 1 else 's'} in {fp.posix(L.dir / 'refs')}, each into its own library entry")
    if not n:
        print(f"  blocked: {none}")
    if not a.go:
        print("dry run: nothing started, nothing written")
        return EXIT_OK
    if not n:
        print(f"refused: {none}")
        return EXIT_REFUSED
    try:
        return make_all(a, L.dir, todo)
    finally:
        if a.stop_file:
            a.stop_file.unlink(missing_ok=True)


def source(a):
    """Whose list this run makes."""
    return rough_stills if a.rough else wanted_list


def make_all(a, proj: Path, todo: list[dict]) -> int:
    made, left, over, bad, sent, stopped, apart = 0, 0, {}, {}, {}, False, 0
    held = still_run.comfy_canvas.read(a.comfy) if any(x["how"] == stills.LOCAL for x in todo) else None  # what the go was given over
    for row in todo:
        how = row["how"]
        mine = sent.setdefault(how, [])
        if stopped := stopped or bool(a.stop_file and a.stop_file.exists()):
            why = "you stopped it before its turn"
        elif how in over:
            why = over[how]
        elif how == stills.LOCAL and (gone := still_run.not_free(a.comfy, still_run.comfy_state(a.comfy))
                                      or still_run.yields(a.comfy, mine[-1] if mine else held["id"], not mine and held["holds"] is None)):
            why = over[how] = gone
        else:
            before, taken = len(mine), None
            try:
                taken, why = source(a).take_up(fp, proj, row, a.tool)
                if rid := taken:
                    print("making: " + json.dumps({k: row[k] for k in ("item", "label", "how")} | {"id": rid, "size": size_now(proj, rid)}), flush=True)
                    code, said = make(a, rid, row, mine)
            except Exception:  # one that breaks is left out like one that fails: the others go on, and the list is closed
                traceback.print_exc()
                rid, code, said = row["item"], EXIT_FAILED, "something went wrong with it; the run log has it"
            if rid:
                bad[how] = 0 if code == EXIT_OK else bad.get(how, 0) + 1
                if how != stills.LOCAL and len(mine) > before and mine[-1].last:
                    over[how] = mine[-1].warns[-1].rstrip(".")
                if code == EXIT_OK:
                    made += 1
                    apart += rough_stills.LIBRARY_ONLY in said
                    continue
                if a.rough and taken:
                    rough_stills.let_go(fp, proj, taken)
                why, stopped = said, code == EXIT_STOPPED
                if bad[how] >= FAILS:
                    over[how] = f"{row['maker']} failed {FAILS} times one after another"
        left += 1
        print("left: " + json.dumps({"item": row["item"], "label": row["label"], "kind": wanted_list.NEEDS, "why": one_line(why).rstrip(".")}), flush=True)
    n = len(todo)
    said = f"{made} of {n} pictures are made" if 0 < made < n else f"{'the picture is' if n == 1 else f'all {n} pictures are'} made" if made else "no picture is made"
    if apart:
        said += f"; {apart} of them {'is' if apart == 1 else 'are'} in the library only" if made > 1 else f"; {rough_stills.LIBRARY_ONLY}"
    print(f"end of list: {said}" + ("; you stopped the rest" if stopped else f"; {' and '.join(over.values())}" if over else ""))
    return EXIT_STOPPED if stopped else EXIT_OK if made else EXIT_FAILED


def size_now(proj: Path, rid: str) -> str:
    """Its size as it is made: the pictures that go along are known by now."""
    L = fp.Ledger(str(proj)).load()
    return wanted_list.shown(fp, L, fp.find_ref(L.data, rid))[2]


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
        return EXIT_LEDGER


if __name__ == "__main__":
    sys.exit(main())
