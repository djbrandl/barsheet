"""A spoken line's own recording: a sound of the library that holds this line and nothing else, cut from a longer recording or a file
of its own. The line names it (`clip`), and the runs that film the line send it as reference audio (casting). It is material
for a run, as a picture is: it is on no cut unless the director lays it there (fp audio add --line). `fp` is the ledger module,
handed in by the caller."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from film_production.core import cut, names, shelf

LINE, WHOLE = "line", "recording"  # the tags: a line's own sound, and one that lines are cut from
FOLDER = "audio/lines"
LEAST_S, MOST_S = 0.2, 30.0  # no paid model takes a longer sound
FILE_S = 2.1  # none takes one under 2 seconds: silence is put behind a shorter line
FADE_S = 0.01  # so that a cut in the middle of a sound does not click
SENT_AS = (".wav", ".mp3")


def of(data: dict, ln: dict) -> dict | None:
    """The library entry of a line's recording."""
    return next((e for e in data.get("library") or [] if ln.get("clip") and e.get("id") == ln["clip"]), None)


def there(fp, L, ln: dict) -> bool:
    e = of(L.data, ln)
    return bool(e) and fp.picture_there(L, shelf.path(e))


def sent_s(entry: dict) -> float:
    """How long its file is, silence and all."""
    return max(float(entry.get("seconds") or 0), FILE_S if entry.get("cut_from") else 0)


def _tool(name: str) -> list[str] | None:
    from film_production import review_run  # it imports fp
    found = os.environ.get(f"FILM_{name.upper()}") or shutil.which(name)
    return review_run.tool_cmd(found) if found else None


def seconds(f: Path) -> float | None:
    from film_production import review_run
    s = (review_run.probe(_tool("ffprobe"), f) or {}).get("duration")
    return round(s, 3) if s else None


def _name(folder: Path, words: str) -> Path:
    stem = re.sub(r"[^\w]+", "-", words.lower()).strip("-")[:60] or "line"
    n, f = 1, folder / f"{stem}.wav"
    while f.exists():
        n += 1
        f = folder / f"{stem}-{n}.wav"
    return f


def cut_file(fp, L, src: Path, start: float, end: float, words: str) -> Path:
    """The seconds of a sound between two times, as a file of its own. The one it is cut from stays as it is."""
    tool = _tool("ffmpeg")
    if not tool:
        raise fp.refusal("ffmpeg is not on this PC, so no recording can be cut. Install it, then cut again.")
    folder = Path(L.dir) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    out, length = _name(folder, words), end - start
    fades = f"afade=t=in:d={FADE_S},afade=t=out:st={max(0.0, length - FADE_S):.3f}:d={FADE_S},apad=whole_dur={FILE_S}"
    try:
        r = subprocess.run([*tool, "-nostdin", "-v", "error", "-n", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src), "-vn", "-af", fades,
                            "-c:a", "pcm_s16le", str(out)], capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        done = r.returncode == 0 and out.is_file() and out.stat().st_size > 44
    except (OSError, subprocess.TimeoutExpired):
        done = False
    if not done:
        out.unlink(missing_ok=True)
        raise fp.refusal(f"{src.name} could not be cut: ffmpeg does not read it as a sound.")
    return out


def source(fp, L, given: str) -> dict:
    """What a line is cut from: a sound of the library, or a file, which joins it."""
    entry = next((e for e in L.data.setdefault("library", []) if e["id"] == given), None)
    if entry is None:
        f = fp.need_file(L, given)
        entry = next((e for e in L.data["library"] if shelf.path(e) == fp.store_path(L, f)), None)
        if entry is None:
            if f.suffix.lower() not in fp.AUDIO_EXT:
                raise fp.refusal(f"{f.name} is not a sound file ({', '.join(fp.AUDIO_EXT)}).")
            entry = fp.library_add(L, f)
            entry["tags"] = [WHOLE]
    if entry.get("kind") != "audio" or shelf.to_make(entry):
        raise fp.refusal(f"Library {entry['id']} is not a recording that is there.")
    if not entry.get("seconds") and (s := seconds(fp.abs_path(L, shelf.path(entry)))):
        entry["seconds"] = s
    return entry


def _words(ln: dict) -> str:
    return f"{ln['who']} {names.short(ln['text'])}"


def _piece(fp, L, ln: dict, src: dict, start: float, end: float) -> dict:
    entry = fp.library_add(L, cut_file(fp, L, fp.need_file(L, shelf.path(src)), start, end, _words(ln)))
    entry.update({"tags": [LINE], "seconds": fp.num(round(end - start, 3)),
                  "cut_from": {"ref": src["id"], "in_s": fp.num(round(start, 3)), "out_s": fp.num(round(end, 3))}})
    return entry


def cut_line(fp, L, sc: dict, ln: dict, given: str, start: float | None, end: float | None) -> str:
    """The line's recording cut from a longer one. What to add to the change's line."""
    src = source(fp, L, given)
    whole = src.get("seconds")
    start, end = start or 0.0, end if end is not None else whole
    if end is None:
        raise fp.refusal("Say where the line ends in the recording.", "--out SEC")
    if whole and end > whole + 0.05:
        raise fp.refusal(f"The recording is {fp.num(whole)} s long: the line cannot end at {fp.num(end)} s.")
    if not (start >= 0 and end - start >= LEAST_S - 1e-6):
        raise fp.refusal(f"A line lasts at least {LEAST_S:g} s: from {fp.num(start)} to {fp.num(end)} s is too short.")
    if end - start > MOST_S + 1e-6:
        raise fp.refusal(f"A line lasts at most {MOST_S:g} s, since no model takes a longer sound. Cut it into two lines.")
    said = f", cut from library {src['id']}, {fp.num(round(start, 3))} to {fp.num(round(end, 3))} s"
    return said + give(fp, L, sc, ln, _piece(fp, L, ln, src, start, end))


def own_file(fp, L, sc: dict, ln: dict, given: str) -> str:
    """A sound that holds the line alone becomes its recording: as it is when a model takes it so, else as a file that one does."""
    known = any(e["id"] == given for e in L.data.get("library") or [])
    entry = source(fp, L, given)
    s = entry.get("seconds")
    if not known and entry["tags"] == [WHOLE]:
        entry["tags"] = [LINE]
    if s and LEAST_S <= s <= MOST_S and (s < 2 or Path(shelf.path(entry)).suffix.lower() not in SENT_AS):
        entry = _piece(fp, L, ln, entry, 0.0, s)
    return f", its recording is library {entry['id']}" + give(fp, L, sc, ln, entry)


def give(fp, L, sc: dict, ln: dict, entry: dict) -> str:
    """The line has this recording now: the runs that sent the one before send this one in its place, and those that film the line
    and send none get it, but for one with a picked take, whose prompt would not name one more: that is said."""
    was, told, held = ln.get("clip"), [], []
    ln["clip"] = entry["id"]
    if ln["who"] in (L.data["bible"].get("cast") or {}):
        entry["cast"] = [ln["who"]]
    for job in sc["jobs"]:
        refs = job.get("refs") or []
        hit = next((r for r in refs if was and r.get("ref") == was and r.get("role") == "voice"), None)
        if hit and was != entry["id"] and not _held(sc, was):
            hit["ref"] = entry["id"]
            told.append(job["id"])
        elif not cut.all_picked(L.data, sc, job) and fp.casting.hear(fp, L, sc, job, [ln]):
            told.append(job["id"])
        elif cut.all_picked(L.data, sc, job) and ("line", f"{sc['id']}/{ln['id']}") in fp.casting.unsent(fp, L, sc, job):
            held.append(job["id"])
    if was and was != entry["id"]:
        _let_go(fp, L, was)
    return "".join(f"; {word} by job{'s' if len(ids) > 1 else ''} {', '.join(ids)}" for word, ids in (("sent", told), ("not sent", held)) if ids)


def shown(said: str) -> str:
    """A change's line as it is printed: the log says by which jobs a recording is sent, a sentence by which takes."""
    return re.sub(r"(; (?:not )?sent by )job(s?) (?=[\w., -]+(?:; not sent by jobs? [\w., -]+)?$)", r"\1take\2 ", said)


def take_off(fp, L, sc: dict, ln: dict) -> None:
    """The line has no recording any more, and no run sends it."""
    was = ln.pop("clip", None)
    if was and not _held(sc, was):
        for job in sc["jobs"]:
            if any(r.get("ref") == was for r in job.get("refs") or []):
                row = fp.casting.seated(job)
                job["refs"] = [r for r in job["refs"] if r.get("ref") != was]
                fp.casting.reseat(job, row)
        _let_go(fp, L, was)


def _held(sc: dict, rid: str) -> bool:
    return any(x.get("clip") == rid for x in (*(sc.get("lines") or []), *(sc.get("lines_gone") or [])))


def _let_go(fp, L, rid: str) -> None:
    """A piece that no line, run or take has a use for leaves the library; its file stays."""
    e = next((x for x in L.data["library"] if x["id"] == rid), None)
    jobs = [jb for sc in L.data["scenes"] for jb in sc["jobs"]]
    used = any(_held(sc, rid) for sc in L.data["scenes"]) or any(
        cut.was_sent(jb, rid) or any(r.get("ref") == rid for r in jb.get("refs") or []) for jb in jobs)
    if e and e.get("cut_from") and not used:
        L.data["library"] = [x for x in L.data["library"] if x is not e]
