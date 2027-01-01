"""What a film is made in: its frame size, frames a second, length, and the tempo and metre of its song. Each film holds its
own; the world's `format` is what a new film starts with, and what a scene in no film has. of() is the one answer, and
everything asks it.

On a film: `aspect`, `fps`, `target_length_s` (null: none is set) and `song`: {bpm, meter} and, once there is a file of it, its
path and facts (song_file). The length of a bar follows from tempo and metre and is not stored there. Pure functions over the
ledger's data: nothing here reads or writes a file."""
from __future__ import annotations

import copy
import math
import re

from . import mix
from .base import UserError, num

FIELDS = ("aspect", "fps", "target_length_s", "bpm", "meter")
TEMPO = ("bpm", "meter")
METRE = re.compile(r"0*([1-9]\d*)/0*[1-9]\d*")
MOVED = "migrate: frame size, frames per second, length, tempo and metre"  # how the migration's log line begins


# ----------------------------------------------------------------------------- what a film answers
def of(data: dict, film: dict | None) -> dict:
    """{aspect, fps, target_length_s, bpm, meter, bar_s} of a film; of None: the world's."""
    if film is None:
        own = data.get("format") or {}
        return {k: own.get(k) for k in (*FIELDS, "bar_s")}
    song = film.get("song") or {}
    out = {k: (song if k in TEMPO else film).get(k) for k in FIELDS}
    return {**out, "bar_s": bar_seconds(out["bpm"], out["meter"])}


def of_scene(data: dict, sc: dict) -> dict:
    return of(data, next((f for f in data.get("films") or [] if f["id"] == sc.get("film")), None))


def of_job(data: dict, job: dict) -> dict:
    return of_scene(data, next((sc for sc in data["scenes"] if any(jb["id"] == job.get("id") for jb in sc["jobs"])), {}))


def of_scenes(data: dict, sids) -> dict:
    """For a picture, which belongs to the world: that of the one film the scenes it is for are in, or of the only film there
    is; else the world's."""
    films, named = data.get("films") or [], {sc.get("film") for sc in data["scenes"] if sc["id"] in sids}
    its = [f for f in films if f["id"] in named] if named else films
    return of(data, its[0] if len(its) == 1 else None)


def song_file(film: dict | None) -> dict | None:
    """The film's finished song; None while there is no file of it."""
    song = (film or {}).get("song")
    return song if song and song.get("path") else None


def bar_seconds(bpm, meter) -> float | None:
    """The length of a bar: the metre's beats at the tempo; None without a tempo, or where one of them cannot be read."""
    beats = METRE.fullmatch(str(meter))
    if not beats or not isinstance(bpm, (int, float)) or isinstance(bpm, bool) or not math.isfinite(bpm) or bpm <= 0:
        return None
    return num(round(int(beats[1]) * 60 / bpm, 4))


def words(form: dict, *without: str) -> str:
    units = {"aspect": "{}", "fps": "{} fps", "target_length_s": "{} s", "bpm": "{} bpm", "meter": "{}", "bar_s": "bar {} s"}
    figure = lambda x: num(x) if isinstance(x, (int, float)) else x  # noqa: E731  (typed by hand it may be anything)
    return ", ".join(u.format(figure(form[k])) for k, u in units.items() if form.get(k) and k not in without)


# ----------------------------------------------------------------------------- what is set
def checked(key: str, x):
    """One of FIELDS as the ledger holds it, or the refusal. None clears the length and the tempo."""
    if key == "meter":
        if not METRE.fullmatch(str(x or "")):
            raise UserError(f"The metre '{x}' is not beats over a note value, such as 3/4.")
        return x
    if key == "aspect":
        if not re.fullmatch(r"[1-9]\d*:[1-9]\d*", str(x or "")):
            raise UserError(f"The aspect '{x}' is not width:height, such as 16:9.")
        return x
    if key == "fps":
        if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x <= 0 or x != int(x):
            raise UserError("The frame rate must be a whole number above 0.")
        return num(x)
    if x is not None and (not math.isfinite(x) or x <= 0):
        raise UserError(f"The {'target length' if key == 'target_length_s' else 'tempo (bpm)'} must be a number above 0.")
    return num(x) if x is not None else None


def typed(key: str, text: str):
    """checked() of one of FIELDS as it is typed: "" clears the length and the tempo."""
    if key in ("aspect", "meter"):
        return checked(key, text.strip())
    if key != "fps" and not text.strip():
        return None
    try:
        x = float(text)
    except ValueError:
        what = {"fps": "frame rate", "bpm": "tempo (bpm)"}.get(key, "target length")
        raise UserError(f"The {what} '{text}' is not a number.") from None
    return checked(key, x)


def put(film: dict, **values) -> None:
    """Set some of FIELDS on a film."""
    for k, v in values.items():
        (film.setdefault("song", {}) if k in TEMPO else film)[k] = v


def started(data: dict) -> dict:
    """The fields a new film starts with: the world's."""
    film: dict = {}
    put(film, **{k: v for k, v in of(data, None).items() if k in FIELDS})
    return film


def with_song(film: dict, file: dict | None) -> dict:
    """The film's song with this file, or with none: its tempo and metre stay, and a file that takes another's place is as loud and comes and goes
    as that one did. What was cut off the other's end, and that it was muted, were of that file."""
    was = film.get("song") or {}
    return {**{k: was.get(k) for k in TEMPO}, **({k: was[k] for k in ("gain_db", *mix.FADES) if was.get(k) is not None} if file else {}), **(file or {})}


# ----------------------------------------------------------------------------- ledgers from when these were the world's
def _filled(data: dict, film: dict) -> dict:
    """A film from then as it is now: what it left to the world is its own. One that has its own is returned as it is."""
    if "aspect" in film:
        return film
    own, song = started(data), film.get("song") or {}
    length = film.get("target_length_s") or own["target_length_s"]
    return {**film, **own, "target_length_s": length, "song": {**own["song"], **song}}


def migrate(data: dict) -> list[str]:
    """Every film gets what the world answers for it today, in place. Returns the log lines: none when each has its own."""
    moved = []
    for film in data.get("films") or []:
        if "aspect" not in film:
            film.update(_filled(data, film))
            moved.append(film["id"])
    return [f"{MOVED} are now each film's own, as the world had them: {', '.join(moved)}"] if moved else []


def from_before(data: dict, n: int, unsaved: list[str]) -> bool:
    """Whether change n was made while these were the world's. unsaved: the migration's lines that are not in the log yet."""
    if not any(x.startswith(MOVED) for x in (*unsaved, *(str(e.get("event")) for e in data["log"]))):
        return False  # a world that began with this
    for e in data["log"]:
        if e.get("n") == n:
            return True
        if str(e.get("event")).startswith(MOVED):
            return False
    return False


def as_now(data: dict, found: list[dict], before: bool) -> list[dict]:
    """The changes of a save as they read in today's shape, so that they can be put back: a film that came or went, its song that
    was one value, its length that was left to the world. before: from_before() of the save."""
    out = []
    for c in found:
        p, c = c["path"], dict(c)
        if p[0] == "films" and len(p) == 2:
            for side in ("before", "after"):
                if isinstance(c.get(side), dict):
                    c[side] = _filled(data, copy.deepcopy(c[side]))
        elif p[0] == "films" and p[2:] == ["song"]:
            film = next((f for f in data.get("films") or [] if f["id"] == p[1]), None)
            if film is not None:
                for side in ("before", "after"):
                    c[side] = with_song(film, c.get(side))
        elif before and p[0] == "films" and p[2:] == ["target_length_s"]:
            for side in ("before", "after"):
                if side in c and c[side] is None:
                    c[side] = of(data, None)["target_length_s"]
        out.append(c)
    return out


def notice(found: list[dict], before: bool) -> list[str]:
    """What putting back a change of the world's from then does not do."""
    if before and any(c["path"][0] == "format" for c in found):
        return ["This went back on the world, which gives it to a new film. The films there are have their own by now and keep it."]
    return []
