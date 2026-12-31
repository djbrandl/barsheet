"""A video as the start of a film: its shots, what a reader is asked about them, and the scenes, shots, beats, cast and places they become.

    found()     the video cut into its shots on this PC, with a picture of each, in <world>/blockout3d/_clips/_shots/<rNNN>/
    asks()      the request: Gemini gets it with the video and sheets of those pictures (review_run.py --brief shots)
    reading()   the answer, checked
    table()     what the director sees and corrects: a row for each shot
    build()     fp from-clip: the scenes and shots of the table, in the film, as one save

Nothing here needs a reading: without one the table has the shots and their lengths, and the director writes the rest. Each shot keeps which stretch of the
video it came from (`from_clip`), which is what 3D Blockout lays it out from."""
from __future__ import annotations

import copy
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from film_production.core.spoken import HEAD
from film_production.clip_layout import FONT, FONTS, FOLDER, NEAR, SHORTEST, No, _onto_cuts, _run, _tool, _turn, _words, bounds_of, cut_up, files_, log, made_anew, shots_at, still_of

SHOTS, KEPT = "_shots", "shots.json"
MOST = 200  # shots of one video
SAID_MOST = 600  # characters of what happens in a shot, and of what it tells
ACROSS, DOWN = 4, 5  # pictures on a sheet
MOST_SHEETS = MOST // (ACROSS * DOWN)
SIZES = ("ews", "wide", "full", "mws", "medium", "mcu", "cu", "ecu")
MOVES = ("HOLD", "push in", "pull back", "pan left", "pan right", "tilt up", "tilt down", "arc left", "arc right", "track left", "track right", "follow", "crane up", "crane down")
WHO = re.compile(r"\{([a-z0-9_-]{1,20})\}")  # somebody, in what is said of a shot: by the id of the answer, so that they are called as the director calls them
SHOT_LINE = "- shot {n}: {a:.2f} to {b:.2f} s"
SHOT_READ = re.compile(r"^- shot (\d+): ([\d.]+) to ([\d.]+) s$", re.M)


# ----------------------------------------------------------------------------- the video: its shots and a picture of each
def folder_of(base: Path, rid: str) -> Path:
    return base / FOLDER / SHOTS / rid


def kept(base: Path, rid: str, sha1: str | None = None) -> dict | None:
    """What found() left of a video: {sha1, length, found, bounds, stills: [a picture for each shot], sheets}, the pictures as names in its folder. None: nothing that fits."""
    folder = folder_of(base, rid)
    try:
        it = json.loads((folder / KEPT).read_text(encoding="utf-8"))
        whole = (not sha1 or it["sha1"] == sha1) and len(it["stills"]) == len(it["bounds"]) - 1 and all((folder / x).is_file() for x in [*it["stills"], *it["sheets"]])
        return it if whole else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("what was kept of the shots of %s could not be read", rid, exc_info=True)
        return None


def found(base: Path, rid: str, clip: Path, sha1: str, bounds: list | None = None) -> dict:
    """kept(), made where it is not there yet or where the director gives other times (bounds)."""
    with _turn:
        was = kept(base, rid, sha1)
        if was and bounds is None:
            return was
        cuts, length = (was["found"], was["length"]) if was else cut_up(clip)[1:]
        bounds = shots_at(cuts, length)[:MOST + 1] if bounds is None else _onto_cuts(bounds_of(bounds, length, MOST), cuts)
        if was and bounds == was["bounds"]:
            return was
        with made_anew(folder_of(base, rid)) as new:
            stamp = new.name[-6:]
            stills = [f"{rid}_{stamp}_{i:03d}.jpg" for i in range(1, len(bounds))]
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda x: still_of(clip, (x[0] + x[1]) / 2, new / x[2], "scale=iw*sar:ih,scale=480:270:force_original_aspect_ratio=decrease,setsar=1"), zip(bounds, bounds[1:], stills)))
            if gone := [x for x in stills if not (new / x).is_file()]:
                log.error("no picture of the video %s: %s", rid, gone)
                raise No("The video has no picture at one of these times. Give times inside it.")
            label = f"drawtext=fontfile={FONT}:text='%{{eif\\:n+1\\:d}}':x=8:y=8:fontsize=34:fontcolor=white:box=1:boxcolor=black@0.75:boxborderw=6," if (FONTS / FONT).is_file() else ""
            _run([_tool("ffmpeg"), "-v", "error", "-y", "-framerate", "1", "-start_number", "1", "-i", (new / f"{rid}_{stamp}_%03d.jpg").resolve(),
                  "-vf", f"pad=480:270:(ow-iw)/2:(oh-ih)/2,{label}tile={ACROSS}x{DOWN}:padding=6", "-q:v", "4", (new / f"{rid}_{stamp}_sheet_%02d.jpg").resolve()], cwd=FONTS if FONTS.is_dir() else None)
            sheets = sorted(x.name for x in new.glob(f"{rid}_{stamp}_sheet_*.jpg"))
            it = {"sha1": sha1, "length": length, "found": cuts, "bounds": bounds, "stills": stills, "sheets": sheets}
            files_.swap_in(new / KEPT, files_.as_json(it))
        return it


# ----------------------------------------------------------------------------- what is asked
FORM = """{
 "people": [{"id": "a", "name": "Woman in a red coat", "looks": "about 40, short grey hair, a long red coat, a silver ring"}],
 "places": [{"id": "hall", "name": "Station Hall", "looks": "a high stone hall with one row of benches, evening light from the left"}],
 "scenes": [{"from": 1, "to": 4, "name": "The Wrong Suitcase", "place": "hall", "purpose": "{a} finds out that the suitcase is not hers"}],
 "shots": [{"n": 1, "goes_on": false, "what": "{a} pulls a suitcase off the belt and reads its label", "beat": "The name on the label is not hers", "size": "medium", "move": "push in", "people": ["a"]}]
}"""


def asks(it: dict, video: str, sheets: dict[str, str]) -> list[str]:
    """The request. sheets: what each sheet of pictures is called where the reader finds it."""
    n, page = len(it["stills"]), ACROSS * DOWN
    lines = ["Read this video as the plan of a film: which scenes it has, and what happens in each of its shots.", "",
             f"It was cut into {n} {'shot' if n == 1 else 'shots'}. Keep these numbers and times:"]
    lines += [SHOT_LINE.format(n=i, a=a, b=b) for i, (a, b) in enumerate(zip(it["bounds"], it["bounds"][1:]), 1)]
    lines += ["", "A picture from the middle of every shot, with the shot's number in its corner:"]
    lines += [f"- {sheets.get(name, 'a sheet that was not sent')}: shots {k * page + 1} to {min(n, (k + 1) * page)}" for k, name in enumerate(it["sheets"])]
    return [*lines, "",
            f"Open {video} and every sheet before you answer, and read each shot with the one before it and the one after.", "",
            "- people: everybody who matters, once, with the same id everywhere. name: a plain name for them by what is seen, or their own when it is said or written in the video. looks: what is seen of them in one line. "
            "Leave out a crowd.",
            "- places: each place once; name, and in looks what is seen of it in one line.",
            "- scenes: shots that follow one another in one place and one stretch of time. from and to are numbers of shots; every shot is in exactly one scene, in order. A cut to somewhere else and back within one action is still the same scene. "
            "name: two to five words. purpose: one sentence, what the scene changes.",
            "- shots: an entry for every one of them. what: who does what, in one or two sentences, only what can be seen. "
            "beat: the one thing the audience learns in it, in one short sentence; \"\" when it goes on with the beat of the shot before.",
            "- goes_on: true when it is no new shot: the same view as in the shot before, in which only a caption, a flash, a drawn effect or the next drawing of the same picture changes. It was cut by a machine, which takes those for cuts.",
            "- In what, beat and purpose write a person as their id in braces, such as {a}, never by name.",
            f"- size: {', '.join(SIZES)} (from an extreme wide shot to an extreme close-up). move: {', '.join(MOVES)}; HOLD when the camera does not move.",
            "- people of a shot: the ids of those who are seen in it.", "",
            "Answer in this form, as one JSON object with nothing left out and no comments in it:", FORM]


# ----------------------------------------------------------------------------- the answer, checked
def _line(v, most: int) -> str:
    return _words(v if isinstance(v, str) else "", most)


def _dicts(v, most: int) -> list[dict]:
    return [x for x in v if isinstance(x, dict)][:most] if isinstance(v, list) else []


def _of(v, there) -> str:
    """One of the words that are there, or ""."""
    return v if isinstance(v, str) and v in there else ""


def _object(answer: str) -> dict:
    for raw in [*re.findall(r"```(?:json)?\s*\n(.*?)```", answer, re.S), answer[answer.find("{"):answer.rfind("}") + 1]]:
        try:
            got = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(got, dict) and isinstance(got.get("shots"), list):
            return got
    raise No("The answer holds no list of shots that can be read. Have the video read again.")


def reading(answer: str, bounds: list[float]) -> dict:
    """What a reader said, with only what holds: {bounds, people: {id: {name, looks}}, places: {id: the same}, scenes: [{from, to, name, place, purpose}], shots: {n: {action, beat, size, move, goes_on, cast}}}."""
    raw, n = _object(answer), len(bounds) - 1
    people, places = _named(raw.get("people")), _named(raw.get("places"))
    whole = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= n else None  # noqa: E731
    shots = {}
    for s in _dicts(raw["shots"], MOST):
        if (k := whole(s.get("n"))) is None or k in shots:
            continue
        shots[k] = {"action": _line(s.get("what"), SAID_MOST), "beat": _line(s.get("beat"), 300), "size": _of(s.get("size"), SIZES), "move": _of(s.get("move"), MOVES),
                    "goes_on": k > 1 and s.get("goes_on") is True, "cast": list(dict.fromkeys(x for x in (s["people"] if isinstance(s.get("people"), list) else []) if _of(x, people)))}
    if not shots:
        raise No("The answer holds no shot of the video. Have it read again.")
    scenes = [{"from": a, "to": whole(x.get("to")) or a, "name": _line(x.get("name"), 80), "place": _of(x.get("place"), places) or None, "purpose": _line(x.get("purpose"), 300)}
              for x in _dicts(raw.get("scenes"), MOST) if (a := whole(x.get("from")))]
    return {"bounds": bounds, "people": people, "places": places, "scenes": sorted(scenes, key=lambda x: x["from"]), "shots": shots}


def _named(v) -> dict:
    out = {}
    for x in _dicts(v, 40):
        if isinstance(i := x.get("id"), str) and WHO.fullmatch(f"{{{i}}}") and i not in out:
            out[i] = {"name": _line(x.get("name"), 60).replace(",", "") or i, "looks": _line(x.get("looks"), 300)}
    return out


def read_report(text: str) -> dict:
    """The reading of a report that Gemini gave (review_run.py), with the shots its request named."""
    brief, _, answer = text.replace("\r\n", "\n").partition("\n## Gemini's report\n")
    rows = SHOT_READ.findall(brief)
    if not rows:
        raise No("The report does not say which shots were read. Have the video read again.")
    return reading(answer, [float(rows[0][1]), *(float(b) for *_, b in rows)])


def _one(said: list[str], most: int) -> str:
    """What was said of several shots, as one text: as many of them, in their order, as fit."""
    out = ""
    for x in dict.fromkeys(x for x in said if x):
        more = f"{out}{'' if not out or out[-1] in '.!?' else '.'} {x}".strip()
        if len(more) > most:
            break
        out = more
    return out


def table(it: dict, read: dict | None) -> list[dict]:
    """A row for each shot as it is cut now: {from, to, scene: the scene that begins with it or None, action, beat, size, move, cast}. A shot that was cut otherwise when it was read
    has what was said of the shots that lie in it, or of the one it lies in."""
    out, last = [], None
    for i, (a, b) in enumerate(zip(it["bounds"], it["bounds"][1:])):
        row = {"from": a, "to": b, "scene": {"name": "", "purpose": "", "place": None} if i == 0 else None, "action": "", "beat": "", "size": "", "move": "", "cast": []}
        if read:
            spans = list(enumerate(zip(read["bounds"], read["bounds"][1:]), 1))
            at = [n for n, (p, q) in spans if a <= (p + q) / 2 < b] or [n for n, (p, q) in spans if p <= (a + b) / 2 < q]
            said = [read["shots"][n] for n in at if n in read["shots"]]
            if said:
                row.update({k: next((x[k] for x in said if x[k]), "") for k in ("size", "move")}, action=_one([x["action"] for x in said], SAID_MOST), beat=_one([x["beat"] for x in said], SAID_MOST),
                           cast=list(dict.fromkeys(c for x in said for c in x["cast"])))
            k = next((k for k, x in enumerate(read["scenes"]) if at and x["from"] <= at[0] <= x["to"]), last)
            if k is not None and k != last:
                row["scene"] = {x: read["scenes"][k][x] for x in ("name", "purpose", "place")}
            last = k
        out.append(row)
    return out


def joined(it: dict, read: dict | None) -> list[float] | None:
    """Where the shots begin when those that only go on with the one before are part of it; None when there is none."""
    on = [read["bounds"][n - 1] for n, x in read["shots"].items() if x["goes_on"]] if read else []
    out = [t for i, t in enumerate(it["bounds"]) if not (0 < i < len(it["bounds"]) - 1 and any(abs(t - x) <= NEAR for x in on))]
    return out if len(out) < len(it["bounds"]) else None


# ----------------------------------------------------------------------------- the film
def _name(v, what: str) -> str:
    v = " ".join(v.split()) if isinstance(v, str) else ""
    if not v or len(v) > 80 or v.startswith("-") or "," in v and what != "Each scene" or any(unicodedata.category(c) in ("Cc", "Cf") for c in v):
        raise No(f"{what} needs a name of 1 to 80 characters{'' if what == 'Each scene' else ', without a comma,'} that does not start with a dash.")
    return v


def build(fp, L, film: dict, plan) -> str:
    """fp from-clip: what the table says, in the film, behind the scenes it has. plan: {clip, cast: [{name, about}], places: [the same], scenes: [{name, purpose, place, shots:
    [{from, to, action, beat, size, move, cast, hand: [what the director wrote themself]}], hand: [the same]}]}. A shot stands in its scene as long as in the video. One save."""
    data, dicts = L.data, lambda v, most: v if isinstance(v, list) and 0 < len(v) <= most and all(isinstance(x, dict) for x in v) else None  # noqa: E731
    if not isinstance(plan, dict) or not (scenes := dicts(plan.get("scenes"), MOST)) or not all(dicts(x.get("shots"), MOST) for x in scenes) or sum(len(x["shots"]) for x in scenes) > MOST:
        raise No(f"There is nothing to make: at least one scene with one shot, and at most {MOST} shots.")
    rid = str(plan.get("clip"))
    if fp.shelf.path(fp.find_ref(data, rid)) is None or fp.find_ref(data, rid).get("kind") != "video":
        raise No(f"{rid} is not a video of the library.")
    text = lambda v, what, most=fp.ABOUT_MAX: fp.free_text(v if isinstance(v, str) else "", what, most)  # noqa: E731
    known = {}
    for key, book, what in (("cast", "cast", "The person"), ("places", "locations", "The place")):
        entries = data["bible"].setdefault(book, {})
        for x in dicts(plan.get(key), 80) or []:
            name = _name(x.get("name"), what)
            if name.casefold() not in {n.casefold() for n in entries}:
                entries[name] = {"about": text(x.get("about"), "the description", fp.LOOK_MAX) or f"As seen in the video {rid}"}
        known[key] = {n.casefold(): n for n in entries}
    names = copy.deepcopy(data.get("names"))
    if fp.idents.held(data):
        fp.idents.give(data)  # the beats name them by their ids; the save gives the same ones, and they are none of its changes

    def one(name, key: str, what: str) -> str:
        if not isinstance(name, str) or (hit := known[key].get(" ".join(name.split()).casefold())) is None:
            raise No(f"{what} {name} is not in this world.")
        return hit

    def whose(row: dict, fields: dict, hand) -> None:
        """What is there of these, on the row: the director's own words as theirs, the others as read."""
        own = {x for x in hand if isinstance(x, str)} if isinstance(hand, list) else set()
        for mine, who in ((True, fp.model.HAND), (False, fp.model.AI)):
            fp.keep(L, row, {k: v for k, v in fields.items() if v and (k in own) is mine}, who)

    taken, made, writes = fp._taken_ids(L), [], []
    for f in data["films"]:  # a scene that a script tells of and nobody has made yet keeps its id, and with it what is said in it
        script = fp.script_raw(L, f, fp.said_.in_use(f)) or b""
        taken.update(m[1].lower() for x in script.decode("utf-8", "replace").splitlines() if (m := HEAD.match(x.strip())))
    for n, x in enumerate(scenes, 1):
        name = _name(x.get("name"), "Each scene")
        sid = fp.free_id(L, [sc["id"] for sc in data["scenes"]], "s01", taken)
        shots = [f"{sid}_sh{k * 10:03d}" for k in range(1, len(x["shots"]) + 1)]
        while not taken.isdisjoint(shots):  # of a scene that was here before
            taken.add(sid)
            sid = fp.free_id(L, [*(sc["id"] for sc in data["scenes"]), sid], "s01", taken)
            shots = [f"{sid}_sh{k * 10:03d}" for k in range(1, len(x["shots"]) + 1)]
        sc = fp.new_scene(data, sid, name, "", film["id"])
        taken.update([sid, *shots])
        whose(sc, {"purpose": text(x.get("purpose"), f"the purpose of scene {n}"), "location": one(x["place"], "places", "The place") if x.get("place") else None}, x.get("hand"))
        at, beats = 0.0, []
        for k, (shot_id, s) in enumerate(zip(shots, x["shots"]), 1):
            where = f"in shot {k} of scene {n}"
            try:
                a, b = (round(float(s[end]), 3) for end in ("from", "to"))
            except (KeyError, TypeError, ValueError, OverflowError):
                raise No("Each shot needs the seconds where it begins and ends in the video.") from None
            if not 0 <= a < 1e6 or not SHORTEST - 1e-6 <= b - a < 1e6:
                raise No(f"A shot begins at 0 s or later and is at least {SHORTEST} s long.")
            shot = fp.new_shot(shot_id)
            shot["from_clip"] = {"clip": rid, "from": a, "to": b}
            sc["shots"].append(shot)
            end = round(at + b - a, 3)
            fp.keep(L, shot, {"range_s": [fp.num(at), fp.num(end)]}, fp.model.HAND)  # they chose to keep the video's timing
            at = end
            if beat := text(s.get("beat"), f"the beat {where}"):
                beats.append(beat)
            size, move = s.get("size") or None, s.get("move") or None
            if size not in (None, *SIZES) or move not in (None, *MOVES):
                raise No("The size and the camera move of a shot are chosen from the list.")
            cast = s.get("cast") if isinstance(s.get("cast"), list) else []
            fields = {"action": text(s.get("action"), f"what happens {where}") or None, "size": size, "move": move, "cast": list(dict.fromkeys(one(c, "cast", "The person") for c in cast)),
                      "beats": [f"b{len(beats):02d}"] if beats else None}
            whose(shot, fields, s.get("hand"))
        if beats:
            words = f"# {name}: beats\n\n## Beats\n\n" + "".join(f"{k}. {b}\n" for k, b in enumerate(beats, 1)) + f"\nCount: {len(beats)} {'beat' if len(beats) == 1 else 'beats'}\n"
            raw, n = fp.as_held(L, words.encode("utf-8")), 1
            while (f := L.dir.resolve() / fp.words_path("beats", n, sid)).exists():
                n += 1
            entry = fp.new_version(L, fp.slot("scene", sc, "beats"), f, note=f"From the video {rid}", raw=raw)
            fp._beats_come(L, sc, entry, raw, [], None)
            writes.append((entry["path"], raw))
        made.append(sc)
    count = sum(len(sc["shots"]) for sc in made)
    said = f"{len(made)} {'scene' if len(made) == 1 else 'scenes'} with {count} {'shot' if count == 1 else 'shots'} from {rid} added to film {film['id']}"
    if names is not None:
        data["names"] = names
    L.save(said, writes=writes)
    print(said)
    return made[0]["id"]


def stretch(sc: dict) -> dict[str, list]:
    """The shots of a scene that came from a video: {shot: [clip, from, to]}."""
    return {sh["id"]: [x["clip"], x["from"], x["to"]] for sh in sc.get("shots") or [] if isinstance(x := sh.get("from_clip"), dict) and {"clip", "from", "to"} <= x.keys()}
