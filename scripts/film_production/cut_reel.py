"""A film's whole cut in one piece: its approved takes in scene order with their own sound, the laid sounds and the recorded lines that nothing
else says under them, on one clock that starts at 0 (cut_reel.layout), the ffmpeg commands that join it into one file
(cut_reel.commands), and each shot's time in the plan against the time it was seen at (cut_reel.table).

What stands where is the Cut page's and the edit list's answer (core/cut.py lay), shot by shot, each from its place in its take's
file: the scenes follow one another, a take shorter than its span ends where it ends, and a span with no approved take stays black. Sounds are cut at their scene's ends. Reads the ledger and asks for a file's facts through
`probe`; writes and runs nothing. The file it describes lives in a review's own temp folder and goes with it.
"""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

from film_production import fp
from film_production.core import cut as cut_, film_format, mix

LIST_SUFFIX = ".cut.json"  # beside a report: what the cut held, the plan's times and the times seen (note)
SOUND_BPS = 128_000
LEAST_BPS = 150_000  # under this a picture of 480 lines says little: the film is too long for one review
MOST_BPS = 4_000_000
FULL_BPS = 900_000  # under this, 480 lines in place of 720
PREVIEW_BPS = 800_000  # a quick preview: 480 lines, however short the film
ROOM = 0.9  # of the cap: what the container and the encoder's drift may take
EDGE_S = 0.05  # a time this close is the same
LINE_MAX = 30_000  # characters of one command: Windows takes 32767
CAPTION_MORE_S, CAPTION_LEAST_S = 0.6, 1.0  # how long a caption stays after its line, and at the least
CAPTION_OVER_S = 0.3  # a line that begins this little before the last one ends takes its place
CAPTIONS = "captions.ass"
SWELL_S = 0.08  # a line in a take comes up to its volume, and goes back, over this long
AT_ONCE = (24, 8, 2)  # inputs of one command, when a cut has too many for one


def _num(x, other: float = 0.0) -> float:
    """A number of the ledger, or `other` for a hand edit that is none."""
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else other


def span_of(sh: dict) -> tuple[float, float] | None:
    r = cut_.range_of(sh)
    return r if r and r[0] >= 0 and all(math.isfinite(x) for x in r) else None


def shots_of(L, sc: dict) -> tuple[list[dict], list[dict]]:
    """(the shots of the plan, those that are out of it), as {id, range_s}, as the Cut page has them; with no plan that was read, all of them."""
    own = fp.rows_.planned(sc)
    older = [s for s in sc["shots"] if not any(s is x for x in own)]
    fit = lambda xs: [{"id": s["id"], "range_s": list(r) if (r := span_of(s)) else None} for s in xs]  # noqa: E731
    return fit(own), fit(older)


def _file(L, stored, kind: str) -> Path | None:
    p = fp.abs_path(L, stored) if isinstance(stored, str) and stored else None
    return p if p and p.is_file() and p.suffix.lower() in fp.REF_KINDS[kind] else None


def fps_of(data, film) -> float:
    fps = film_format.of(data, film)["fps"]
    return float(fps) if isinstance(fps, (int, float)) and not isinstance(fps, bool) and 0 < fps <= 240 else 24.0


def _pictured(gaps: list[list], spans: list[tuple], laid: list[dict], fps: float) -> tuple[list[dict], list[list]]:
    """(stills, the gaps that are left): what no version fills shows the picture of the shot that stands there, for a shot that has no video at
    all. spans: (start, end on the film's clock, shot, path, file) in order; the end of a version that is too short stays black."""
    at = lambda s: int(s * fps + 0.5)  # noqa: E731
    bare = [x for x in spans if not any(min(t["end_s"], x[1]) - max(t["at_s"], x[0]) > EDGE_S for t in laid)]
    stills, left = [], []
    for a, b, sid, why in gaps:
        cur, end = at(a), at(b)
        for s, e, shot, path, file in bare:
            x, y = max(cur, at(s)), min(end, at(e))
            if y <= x:
                continue
            if x > cur:
                left.append([cur / fps, x / fps, sid, why])
            stills.append({"scene": sid, "shot": shot, "path": path, "file": file, "at_s": x / fps, "end_s": y / fps, "still": True})
            cur = y
        if end > cur:
            left.append([cur / fps, end / fps, sid, why])
    return stills, left


def _captions(L, sc: dict, said: list[dict], pieces: list[dict], split: list[dict], length: float) -> list[dict]:
    """The words of each line of a scene while it is said, on the scene's clock: {text, aside, at_s, end_s}. One whose sound is muted has none."""
    apart = {i for y in split for i in y["of"]}
    parts = [(cut_.cuts.ref(x["job"], x["take"]), x["in_s"], x["in_s"] + x["end_s"] - x["start_s"], False) for i, x in enumerate(pieces) if i not in apart]
    parts += [(cut_.cuts.ref(y["job"], y["take"]), y["in_s"], y["in_s"] + y["end_s"] - y["start_s"], y["mute"]) for y in split]
    laid = {lid: _num(x.get("at_s")) for x in fp.scene_sounds(L, sc) if not x.get("mute") and (lid := cut_.cuts.made_for(x))}
    out = []
    for x in said:
        mutes = [mute for ref, a, b, mute in parts for y in x["said_by"] if y["take"] == ref and cut_.in_part(y["at_s"], a, b)]
        said_by_it = bool(mutes) and not all(mutes)
        if not said_by_it and (x["laid"] == "muted" or (mutes and not x["laid"])):
            continue
        a = max(0.0, laid.get(x["line"]["id"], x["at_s"]) if x["laid"] and not said_by_it else x["at_s"])
        if a >= length:  # a sound that lies past the end of its scene is not heard
            continue
        out.append({"text": x["line"]["text"], "aside": x["line"].get("who") == fp.model.NARRATOR, "at_s": a, "end_s": a + x["len_s"]})
    out.sort(key=lambda c: c["at_s"])
    for c, after in zip(out, [*out[1:], None]):  # it stays a little, to be read, until the next one; into the next scene only while it is said
        over = after and after["at_s"] < c["end_s"] - CAPTION_OVER_S  # two who speak at once: both are read
        c["end_s"] = min(max(c["end_s"] + CAPTION_MORE_S, c["at_s"] + CAPTION_LEAST_S), max(length, c["end_s"]),
                         *([c["end_s"] if over else max(after["at_s"], c["at_s"] + 0.2)] if after else []))
    return [c for c in out if c["end_s"] > c["at_s"]]


def captions_file(captions: list[dict], w: int, h: int) -> str:
    """The captions as a text file ffmpeg draws from (ASS): white with a dark edge, low in the picture; slanted for a line nobody in it says."""
    clock = lambda s: (lambda c: f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}")(round(s * 100))  # noqa: E731
    plain = lambda t: " ".join(str(t).replace("\\", "/").replace("{", "(").replace("}", ")").split())  # noqa: E731
    size = round(min(w, h) * 0.06)
    return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            + "".join(f"Style: {name},Arial,{size},&H00FFFFFF,&H00000000,&H80000000,-1,{slant},1,{max(1, size / 14):.1f},0,2,{w // 12},{w // 12},{h // 16},1\n" for name, slant in (("Said", 0), ("Aside", -1)))
            + "\n[Events]\nFormat: Layer, Start, End, Style, Text\n"
            + "".join(f"Dialogue: 0,{clock(c['at_s'])},{clock(c['end_s'])},{'Aside' if c['aside'] else 'Said'},{plain(c['text'])}\n" for c in captions))


def layout(L, film: dict, probe=None, also=None) -> dict:
    """{fps, length_s, shots, laid, sounds, gaps, left_out}, every time on the film's clock. shots: {id, scene, plan (start,
    end) or None, takes [{job, n}], covered_s}; laid, one row for each piece of one: {scene, job, n, path, file, src_s, at_s,
    end_s, sound}; own: the takes' own sound where it starts or ends apart from its picture, a row as those of sounds; sounds: {scene, id, label, words, path, file, src_s, at_s, end_s, gain_db, fades}; gaps: [start, end, scene, why
    it is black]; scene_s: each scene's length; held: what the ledger lays on the cut, whatever the files hold.
    lines: the recordings of the lines that nothing else says, as sounds; captions: {text, aside (nobody in the picture says it), at_s, end_s} of each
    line that is not muted. also(scene, shots, older) -> {shot id: the paths of its pictures, the first that is there counts}, for a quick preview: then
    `stills` has a picture for each shot with no video.
    probe(file) -> {duration, sound} or None; without it a take is taken to fill its span and the sounds are not laid."""
    from film_production import spoken  # it reads files with review_run, which needs this module
    data, fps = L.data, fps_of(L.data, film)
    at = lambda s: int(s * fps + 0.5)  # noqa: E731
    out = {"fps": fps, "length_s": 0.0, "shots": [], "laid": [], "sounds": [], "gaps": [], "left_out": [], "held": [],
           "own": [], "scene_s": {}, "lines": [], "captions": [], **({"stills": []} if also else {})}
    off = 0.0
    for sc in fp.film_scenes(data, film):
        sid, (shots, older) = sc["id"], shots_of(L, sc)
        pieces, played = cut_.lay(data, sc, shots, older), cut_.arranged(data, sc, shots)
        ends = [s["range_s"][1] for s in played if s["range_s"]] or [x["end_s"] for x in cut_.lay(data, sc, shots, older, cut_.carried)]
        last = at(max(ends, default=0.0))  # in frames, as everything up to `off`
        length = last / fps
        out["scene_s"][sid] = length
        if not length:
            out["left_out"].append(f"{sid}: no shot of it has a time yet")
        out["held"].append([sid, [[x["job"]["id"], x["take"]["n"], x["take"].get("path"), x["take"].get("sha1"), x["start_s"], x["end_s"], x["in_s"],
                                   *([[x["lead_s"], x["tail_s"]]] if x["lead_s"] or x["tail_s"] else []), *([x["mix"]] if x["mix"] else [])]
                                  for x in pieces],
                            [[*(x.get(k) for k in ("id", "path", "sha1", "at_s", "in_s", "gain_db", "mute")), *([ends] if (ends := mix.differs(x, ("trim_end_s", *mix.FADES))) else [])]
                             for x in fp.scene_sounds(L, sc)]])
        on = {x["job"]["id"] for x in pieces}
        for jb in sc["jobs"]:
            for t in cut_.all_picked(data, sc, jb):
                if not any(x["take"] is t for x in pieces) and (why := cut_.off_the_cut(data, sc, jb, t, on)):
                    out["left_out"].append(f"{sid}: version {t.get('n')} of {jb['id']}: {why}")
        cur, laid, first_gap = 0, [], len(out["gaps"])

        def black(a: int, b: int, why: str = "no final version") -> None:
            last_ = out["gaps"][-1] if out["gaps"] else None
            if last_ and last_[2:] == [sid, why] and abs(last_[1] - off - a / fps) < 0.5 / fps:
                last_[1] = off + b / fps
            elif b > a:
                out["gaps"].append([off + a / fps, off + b / fps, sid, why])

        pictures = also(sc, shots, older) if also and length else {}
        said = spoken.on_cut(L, sc, shots, older) if length and sc.get("lines") else []
        muted = {x["line"]["id"] for x in said if x["heard_in"] == "sound" and x["laid"] == "muted"}
        split = cut_.heard(pieces, length, spoken.swells(said))  # the takes' own sound that is not simply heard with its picture
        apart = {i for y in split for i in y["of"]}
        for i, x in enumerate(pieces):
            t, jid = x["take"], x["job"]["id"]
            name, a, b = f"version {t['n']} of {jid}", max(at(x["start_s"]), cur), min(at(x["end_s"]), last)
            if b <= a:
                continue
            if a - cur > 1:  # a single frame is rounding
                black(cur, a)
            elif a > cur:
                a = cur
            src, f = at(x["in_s"]) + max(0, a - at(x["start_s"])), _file(L, t.get("path"), "video")
            facts, stop, why = (probe(f) if probe and f else None) or {}, b, ""
            if not f:
                stop, why = a, f"the file of {name}, which is approved, is not on this PC"
            elif probe and facts.get("duration") is None:
                stop, why = a, f"{name}, which is approved, cannot be read as a video"
            elif probe:
                stop, why = max(a, min(b, a + at(facts["duration"]) - src)), f"{name} is shorter than its shots and has ended"
            if stop == a and (not f or (probe and facts.get("duration") is None)):
                out["left_out"].append(f"{sid}: {name} " + ("cannot be read as a video" if f else "has no file on this PC"))
            if stop > a:
                laid.append({"scene": sid, "job": jid, "n": t["n"], "path": t["path"], "sha1": t.get("sha1"), "file": f,
                             "src_s": src / fps, "at_s": off + a / fps, "end_s": off + stop / fps,
                             "sound": bool(facts.get("sound")) and i not in apart})
            if b - stop > 1 or stop == a:
                black(stop, b, why)
            elif stop < b:
                laid[-1]["end_s"] = off + b / fps
            cur = b
        if last - cur > 1 or (last > cur and not laid):
            black(cur, last)
        elif last > cur:
            if laid and laid[-1]["end_s"] == off + cur / fps:
                laid[-1]["end_s"] = off + length
            else:
                out["gaps"][-1][1] = off + length
        voices = [(f"{t['job']}/{t['n']}", t["src_s"], t["src_s"] + t["end_s"] - t["at_s"]) for t in laid if t["sound"]]  # what is heard of the takes
        for y in split if probe else []:
            f = _file(L, y["take"].get("path"), "video")
            facts = (probe(f) if f else None) or {}
            b = min(y["end_s"], y["start_s"] + (facts.get("duration") or 0) - y["in_s"])
            if facts.get("sound") and b - y["start_s"] > 0.5 / fps:
                name = f"version {y['take']['n']} of {y['job']['id']}"
                voices.append((cut_.cuts.ref(y["job"], y["take"]), y["in_s"], y["in_s"] + b - y["start_s"]))  # muted too: then its line is silent
                if y["mute"]:
                    out["left_out"].append(f"{sid}: the own sound of {name} is muted" + (f" in {', '.join(s for i in y['of'] for s in pieces[i]['shots'])}"))
                    continue
                out["own"].append({"scene": sid, "label": f"{name}, its own sound", "path": y["take"]["path"],
                                   "sha1": y["take"].get("sha1"), "file": f, "src_s": y["in_s"], "at_s": off + y["start_s"], "end_s": off + b, "gain_db": _num(y["gain_db"]),
                                   "swells": [[off + s, off + e, db] for s, e, db, _ in y["swells"] if s < b], "fades": mix.fades(y, off + y["start_s"], off + b)})
        for sh in [*played, *cut_.left_over(data, sc, shots, older)]:
            s = sh["range_s"]
            on_ = [(t, min(t["end_s"], off + s[1]) - max(t["at_s"], off + s[0])) for t in laid] if s else []
            on_ = [(t, n) for t, n in on_ if n > EDGE_S]
            out["shots"].append({"id": sh["id"], "scene": sid, "plan": [round(off + x, 3) for x in s] if s else None,
                                 "takes": [dict(x) for x in dict.fromkeys((("job", t["job"]), ("n", t["n"])) for t, _ in on_)],
                                 "covered_s": round(sum(n for _, n in on_), 3)})
        for x in fp.scene_sounds(L, sc) if probe and length else []:
            name = f"{sid}: sound {x.get('id')}"
            f = _file(L, x.get("path"), "audio")
            facts = probe(f) if f else None
            if x.get("mute") and (lid := cut_.cuts.made_for(x)) in muted:
                ln = next(y["line"] for y in said if y["line"]["id"] == lid)
                out["left_out"].append(f"{sid}: the line \"{ln.get('who') or 'someone'}: {ln['text']}\" is laid as a sound that is muted, and is not heard")
                continue
            if x.get("mute") or not f or not facts or facts.get("duration") is None:
                out["left_out"].append(f"{name} " + ("is muted" if x.get("mute") else "has no file on this PC" if not f
                                                     else "could not be read"))
                continue
            begins, skip = _num(x.get("at_s")), max(0.0, _num(x.get("in_s")))
            a, src = max(0.0, begins), skip + max(0.0, -begins)
            ends = a + facts["duration"] - src - mix.of(x)["trim_end_s"]
            b = min(length, ends)
            if b - a < 0.5 / fps:
                out["left_out"].append(f"{name} plays outside its scene")
                continue
            runs = x.get("run_s") or [a, b]  # the film's song comes in and goes out once, over all the scenes that have it
            made_from = x.get("made_from") if isinstance(x.get("made_from"), dict) else {}
            line = next((ln for ln in sc.get("lines") or [] if ln.get("id") == made_from.get("line")), None)
            out["sounds"].append({"scene": sid, "id": x.get("id"), "label": x.get("label") or x.get("kind") or "",
                                  "words": f"{line.get('who') or 'someone'}: {line.get('text') or ''}" if line else "", "path": x["path"],
                                  "sha1": x.get("sha1"), "file": f, "src_s": src, "at_s": off + a, "end_s": off + b,
                                  "gain_db": _num(x.get("gain_db")), "fades": mix.fades(x, off + runs[0], off + min(runs[1], ends))})
        if also and length:
            shown = {s: p for s, ps in pictures.items() if (p := next((p for p in ps if _file(L, p, "image")), None))}
            spans = []
            for sh in sorted((s for s in [*played, *cut_.left_over(data, sc, shots, older)] if s["range_s"]), key=lambda s: s["range_s"][0]):
                path = shown.get(sh["id"])
                if path and probe and not (probe(_file(L, path, "image")) or {}).get("size"):
                    out["left_out"].append(f"{sid}: the picture of {sh['id']} cannot be read")
                elif path:
                    spans.append((off + sh["range_s"][0], off + sh["range_s"][1], sh["id"], path, _file(L, path, "image")))
            filmed = {s for x in pieces for s in x["shots"]}
            out["held"].append([sid, [[sh["id"], shown.get(sh["id"])] for sh in played if sh["id"] not in filmed]])
            stills, out["gaps"][first_gap:] = _pictured(out["gaps"][first_gap:], spans, laid, fps)
            out["stills"] += stills
        if said:
            says = [x for x in said if not x["heard_in"]]
            held = [[x["line"]["id"], x["at_s"], x["path"], x["in_s"], mix.num_db(x["line"])] for x in says if _file(L, x["path"], "audio")]
            if held or any(y["swells"] for y in split):
                out["held"].append([sid, "lines", held, [y["swells"] for y in split if y["swells"]]])
            out["captions"] += [{**c, "at_s": off + c["at_s"], "end_s": off + c["end_s"]} for c in _captions(L, sc, said, pieces, split, length)]
            if probe:  # a version that was sent the line and whose file ends before it, or has no sound, does not say it
                says = [x for x in said if not x["laid"] and not any(y["take"] == ref and cut_.in_part(y["at_s"], *part) for y in x["said_by"] for ref, *part in voices)]
            if mute := sum(not _file(L, x["path"], "audio") for x in says):
                out["left_out"].append(f"{sid}: " + ("1 line has no recording and is not heard" if mute == 1 else f"{mute} lines have no recording and are not heard"))
            for x in says if probe else []:
                f = _file(L, x["path"], "audio")
                facts = (probe(f) if f else None) or {}
                b = min(max(length, x["at_s"] + x["len_s"]), x["at_s"] + (facts.get("duration") or 0) - x["in_s"])  # its last word is heard over the next scene
                if b - x["at_s"] > 0.5 / fps:
                    out["lines"].append({"scene": sid, "label": f"{x['line'].get('who') or 'someone'}: {x['line']['text']}", "path": x["path"], "file": f,
                                         "src_s": x["in_s"], "at_s": off + x["at_s"], "end_s": off + b, "gain_db": mix.num_db(x["line"])})
                elif f:
                    out["left_out"].append(f"{sid}: the recording of {x['line']['id']} could not be laid")
        out["laid"] += laid
        off += length
    out["length_s"] = round(off, 3)
    return out


def mark(cut: dict) -> str:
    """What the ledger lays on the cut and the plan's times: a review of another mark is of an earlier cut."""
    return hashlib.sha1(json.dumps([cut["held"], [[s["id"], s["plan"]] for s in cut["shots"]]]).encode("utf-8")).hexdigest()[:12]


def bitrate(length_s: float, cap: int) -> int:
    """The picture's bits a second that keep the file inside the cap."""
    return int(cap * ROOM * 8 / length_s) - SOUND_BPS


def at_most(length_s: float, cap: int) -> int:
    """The bytes the joined file stays under: its rates, with the second of picture the encoder may run ahead."""
    return min(cap, int(1.02 * (picture_bits(length_s, cap) * (length_s + 1) + SOUND_BPS * length_s) / 8))


def picture_bits(length_s: float, cap: int) -> int:
    return min(bitrate(length_s, cap), MOST_BPS)


def cap_of(length_s: float, bits: int) -> int:
    """The cap under which the picture gets these bits a second."""
    return math.ceil((bits + SOUND_BPS) * length_s / 8 / ROOM)


def too_long(length_s: float, cap: int) -> bool:
    return bitrate(length_s, cap) < LEAST_BPS


def longest_s(cap: int) -> int:
    return int(cap * ROOM * 8 / (LEAST_BPS + SOUND_BPS))


def frame_size(aspect, bits: int) -> tuple[int, int]:
    """Width and height: 720 on the short side, 480 when there are few bits for it; 16:9 for an aspect that is not two numbers."""
    try:
        w, h = (float(x) for x in str(aspect).lower().replace("x", ":").replace("/", ":").split(":"))
        ratio = w / h if w > 0 and h > 0 and 0.2 <= w / h <= 5 else 16 / 9
    except (ValueError, ZeroDivisionError):
        ratio = 16 / 9
    side = 720 if bits >= FULL_BPS else 480
    even = lambda x: 2 * round(x / 2)  # noqa: E731
    return (even(side * ratio), side) if ratio >= 1 else (side, even(side / ratio))


def commands(ffmpeg: list[str], cut: dict, aspect, cap: int, out: Path, full: tuple[int, int] | None = None,
             captions: bool = False) -> tuple[list[list[str]], dict[str, str]]:
    """The ffmpeg runs that join the cut into `out`, in order, and the text files they read, by name. One run, or for a cut
    with too many files for one command: its pictures and its sounds in parts, then the parts together. The parts and the text
    files are named without a folder: they are run in a folder of their own. full: the frame of a film to keep (film_file.py), at its
    best and as large as it comes; aspect and cap then say nothing. captions: what is said is written in
    the picture."""
    captions = bool(captions and cut["captions"])
    words = {CAPTIONS: captions_file(cut["captions"], *(full or frame_size(aspect, picture_bits(cut["length_s"], cap))))} if captions else {}
    sounds = _unbroken([*cut.get("own", ()), *cut["sounds"], *cut.get("lines", ())])
    eased = _eased([*(t for t in cut["laid"] if t["sound"]), *sounds])
    whole = _join(ffmpeg, cut, aspect, cap, _pieces(cut), cut["laid"], sounds, out, full, eased, captions)
    if len(subprocess.list2cmdline(whole)) <= LINE_MAX:
        return [whole], words
    pieces, heard = _pieces(cut), [*(t for t in cut["laid"] if t["sound"]), *sounds]
    for n in AT_ONCE:
        some = lambda xs: [xs[i:i + n] for i in range(0, len(xs), n)]  # noqa: B023, E731
        pictures = [_join(ffmpeg, cut, aspect, cap, p, [], [], Path(f"part_{i:03d}.mov"), full) for i, p in enumerate(some(pieces))]
        sounds = [_join(ffmpeg, cut, aspect, cap, [], [x for x in p if "job" in x], [x for x in p if "job" not in x], Path(f"sound_{i:03d}.wav"), full, eased)
                  for i, p in enumerate(some(heard))]
        if max(len(subprocess.list2cmdline(c)) for c in [*pictures, *sounds]) <= LINE_MAX:
            break
    names = [c[-1] for c in sounds]
    mix = "".join(f"[{i}:a:0]" for i in range(1, len(names) + 1)) + f"amix=inputs={len(names)}:duration=first:normalize=0[a]"
    last = [*ffmpeg, *QUIET, "-f", "concat", "-safe", "0", "-i", "parts.txt", *(x for f in names for x in ("-i", f)),
            *(["-filter_complex", ";".join(said)] if (said := [*([f"[0:v:0]ass={CAPTIONS}[v]"] if captions else []), *([mix] if names else [])]) else []),
            "-map", "[v]" if captions else "0:v:0", *(["-map", "[a]"] if names else []),
            *_encode(cut, cap, bool(names), full), str(out)]
    return [*pictures, *sounds, last], {"parts.txt": "".join(f"file '{c[-1]}'\n" for c in pictures), **words}


QUIET = ("-hide_banner", "-loglevel", "error", "-y")
EASE_S = 0.015  # a sound cut inside its file comes in and goes out over this long: cut dead, it clicks wherever the wave is not at rest
NEAR_S = 0.002  # two pieces of one file meet when the clock and the file agree this closely


def _goes_on(a: dict, b: dict) -> bool:
    """Whether b is the same file going on where a stops, at the moment a stops."""
    return (str(a["file"]) == str(b["file"]) and abs(a["end_s"] - b["at_s"]) <= NEAR_S
            and abs(a["src_s"] + a["end_s"] - a["at_s"] - b["src_s"]) <= NEAR_S)


def _alike(a: dict, b: dict) -> bool:
    """Whether two pieces of sound are as loud, and come and go at the same moments."""
    x, y = a.get("fades"), b.get("fades")
    return a.get("gain_db") == b.get("gain_db") and not a.get("swells") and not b.get("swells") and (x == y or bool(x and y) and all(abs(p - q) <= EDGE_S for p, q in zip(x, y)))


def _unbroken(sounds: list[dict]) -> list[dict]:
    """The laid sounds, with one that goes on from scene to scene as one piece: the film's song is laid a scene at a time, and a file
    cut and started again where nothing changes is heard at every such place."""
    out: list[dict] = []
    for x in sorted(sounds, key=lambda x: (str(x["file"]), x["at_s"])):
        if out and _goes_on(out[-1], x) and _alike(out[-1], x):
            out[-1] = {**out[-1], "end_s": x["end_s"]}
        else:
            out.append(x)
    return sorted(out, key=lambda x: x["at_s"])


def _eased(rows: list[dict]) -> dict[int, tuple[bool, bool]]:
    """For each piece of sound, by its id(): whether it comes in gently, and whether it goes out gently. One that starts where its file
    starts comes in as the file does; where the same file goes on in the next piece, neither is touched."""
    return {id(x): (x["src_s"] > NEAR_S and not any(_goes_on(y, x) for y in rows if y is not x),
                    not any(_goes_on(x, y) for y in rows if y is not x)) for x in rows}


def _pieces(cut: dict) -> list[tuple]:
    """(start, end, take or still picture, or None for black), in order."""
    return sorted([(t["at_s"], t["end_s"], t) for t in (*cut["laid"], *cut.get("stills", ()))] + [(g[0], g[1], None) for g in cut["gaps"]], key=lambda p: p[0])


def _encode(cut: dict, cap: int, sound: bool, full=None) -> list[str]:
    if full:
        return [*(["-c:a", "aac", "-b:a", "256000"] if sound else []), "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-movflags", "+faststart"]
    bits = str(picture_bits(cut["length_s"], cap))
    return [*(["-c:a", "aac", "-b:a", str(SOUND_BPS)] if sound else []), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-maxrate", bits, "-bufsize", bits, "-movflags", "+faststart"]


def _join(ffmpeg: list[str], cut: dict, aspect, cap: int, pieces: list[tuple], heard: list[dict], sounds: list[dict], out: Path, full=None,
          eased: dict | None = None, captions: bool = False) -> list[str]:
    """One run: the pieces' pictures one after another, and under them, on the cut's whole clock, the own sound of the takes in
    `heard` and the laid `sounds`. Into a .mov or a .wav it makes a part, whose picture or sound loses next to nothing.
    eased: which pieces of sound come in and go out gently (_eased); without it none does."""
    fps = cut["fps"]
    w, h = full or frame_size(aspect, picture_bits(cut["length_s"], cap))
    frames = lambda s: int(s * fps + 0.5)  # noqa: E731
    args, chains, video, audio = [], [], [], []
    laid = {id(t) for t in heard if t["sound"]}

    def add(x: dict) -> int:
        args.extend(["-loop", "1", "-t", f"{x['end_s'] - x['at_s']:.3f}", "-i", str(x["file"])] if x.get("still") else
                    ["-ss", f"{x['src_s']:.3f}", "-t", f"{x['end_s'] - x['at_s']:.3f}", "-i", str(x["file"])])
        return args.count("-i") - 1

    def lay(i: int, x: dict, gain: str) -> None:
        if x.get("fades"):  # on the clock of what it fades with: a piece of the film's song may start in the middle of it
            start, in_, end, out_ = x["fades"]
            gain += (f",asetpts=PTS+{max(0.0, x['at_s'] - start):.3f}/TB" + (f",afade=t=in:st=0:d={in_:.3f}" if in_ else "")
                     + (f",afade=t=out:st={end - start - out_:.3f}:d={out_:.3f}" if out_ else "") + ",asetpts=PTS-STARTPTS")
        if x.get("swells"):  # in steps of a few ms, on its own clock
            ramp = lambda a, b: f"clip(min((t-{a - x['at_s']:.3f})/{SWELL_S:g},({b - x['at_s']:.3f}-t)/{SWELL_S:g}),0,1)"  # noqa: E731
            gain += ",asetnsamples=n=256:p=0" + "".join(f",volume='1+{10 ** (db / 20) - 1:.4f}*{ramp(a, b)}':eval=frame" for a, b, db in x["swells"])
        comes, goes = (eased or {}).get(id(x), (False, False))
        length = x["end_s"] - x["at_s"]
        if length > 4 * EASE_S:  # a file that ends before its piece does has ended by itself: the way out then changes nothing
            gain += (f",afade=t=in:st=0:d={EASE_S:g}" if comes else "") + (f",afade=t=out:st={length - EASE_S:.3f}:d={EASE_S:g}" if goes else "")
        chains.append(f"[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS{gain},"
                      f"adelay={round(x['at_s'] * 1000)}:all=1[a{len(audio)}]")
        audio.append(f"[a{len(audio)}]")

    for k, (a, b, t) in enumerate(pieces):
        n = frames(b) - frames(a)
        if t is None:
            chains.append(f"color=c=black:s={w}x{h}:r={fps:g},trim=end_frame={n},setsar=1,format=yuv420p[v{k}]")
        else:
            i = add(t)
            chains.append(f"[{i}:v:0]setpts=PTS-STARTPTS,scale={w}:{h}:force_original_aspect_ratio=decrease,"
                          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:g},tpad=stop=-1:stop_mode=clone,"
                          f"trim=end_frame={n},setpts=PTS-STARTPTS,format=yuv420p[v{k}]")
            if id(t) in laid:
                laid.discard(id(t))
                lay(i, t, "")
        video.append(f"[v{k}]")
    for t in heard:  # its picture is in another part
        if id(t) in laid:
            lay(add(t), t, "")
    for x in sounds:
        lay(add(x), x, f",volume={x['gain_db']:g}dB")
    if video:
        chains.append(f"{''.join(video)}concat=n={len(video)}:v=1:a=0" + (f"[bare];[bare]ass={CAPTIONS}[v]" if captions else "[v]"))
    if audio:
        chains.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={cut['length_s']:.3f}[base]")
        chains.append(f"[base]{''.join(audio)}amix=inputs={len(audio) + 1}:duration=first:normalize=0[a]")
    encode = (["-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-bf", "0"] if out.suffix == ".mov"
              else ["-c:a", "pcm_f32le"] if out.suffix == ".wav" else _encode(cut, cap, bool(audio), full))
    return [*ffmpeg, *QUIET, *args, "-filter_complex", ";".join(chains), *(["-map", "[v]"] if video else []),
            *(["-map", "[a]"] if audio else []), *encode, str(out)]


def note(cut: dict, film: dict, seen: dict) -> dict:
    """The list kept beside a report. seen: {shot id: [start, end], or None for a shot said not to be seen}."""
    return {"film": film["id"], "mark": mark(cut), "length_s": cut["length_s"],
            "takes": [{k: t[k] for k in ("scene", "job", "n", "path", "at_s", "end_s")} for t in cut["laid"]],
            "sounds": [{k: x[k] for k in ("scene", "id", "path", "at_s", "end_s")} for x in cut["sounds"]],
            "shots": [{"id": s["id"], "plan": s["plan"], **({"seen": seen[s["id"]]} if s["id"] in seen else {})}
                      for s in cut["shots"]]}


def _pair(x) -> list | None:
    ok = isinstance(x, list) and len(x) == 2 and all(isinstance(y, (int, float)) and not isinstance(y, bool) for y in x)
    return x if ok and x[0] <= x[1] else None


def table(cut: dict, kept: dict | None) -> list[dict]:
    """The film's shots in order, the plan's time against the time seen: the layout's shots, each with `watched` ("seen", "not
    seen", or None: no time was read for it), `seen` and, where the plan's time is still the one it was watched against,
    `starts_s` and `runs_s`: how much later it starts and how much longer it runs than planned."""
    was = {s["id"]: s for s in (kept or {}).get("shots") or [] if isinstance(s, dict) and isinstance(s.get("id"), str)}
    rows = []
    for s in cut["shots"]:
        w = was.get(s["id"]) or {}
        seen, row = _pair(w.get("seen")), {**s, "watched": None, "seen": None, "starts_s": None, "runs_s": None}
        if seen or ("seen" in w and w["seen"] is None):
            row.update(watched="seen" if seen else "not seen", seen=seen)
        if seen and s["plan"] and w.get("plan") == s["plan"]:
            a, b = s["plan"]
            row.update(starts_s=round(seen[0] - a, 2), runs_s=round(seen[1] - seen[0] - (b - a), 2))
        rows.append(row)
    return rows
