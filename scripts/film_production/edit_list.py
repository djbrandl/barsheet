"""A film's cut as an edit list: CMX 3600 text, the plain list a video editor reads to lay the same files on a timeline.
Pure: the desk hands over what its Cut page shows and gets the text back. Nothing is rendered, copied or written.

The film's scenes follow one another from 01:00:00:00. A scene's takes come as pieces already laid shot by shot (core/cut.py lay),
in order, as the page plays them; a span with no approved take stays empty and is named. A take with sound
goes on the picture track and on A1; the laid sounds go on A2, A3 and A4, cut at the scene's ends."""
from __future__ import annotations

from film_production.core import mix

HOUR = 3600
SOUND_TRACKS = (2, 3, 4)  # A1 is the takes' own sound; the format has four
# the format's own way to name a sound track: 3 and 4 stand on a line of their own under the event
CHANNEL = {1: "A", 2: "A2", 3: "NONE", 4: "NONE"}


def timecode(frame: int, fps: int) -> str:
    s, f = divmod(frame, fps)
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}:{f:02d}"


def _line(text) -> str:
    return " ".join(str(text or "").split())


def _s(x: float) -> str:
    return f"{round(x, 2):g}"


def build(title: str, fps: float, scenes: list[dict]) -> dict:
    """scenes: [{"id", "length_s", "takes": [{"job", "n", "start_s", "end_s", "in_s", "shots", "file", "dur_s", "sound"}], "sounds":
    [{"id", "label", "at_s", "in_s", "gain_db", "mute", "file", "dur_s", and of mix.KEYS what there is}]}], times on the scene's own clock, in_s where a
    piece starts in its file, end_s of a sound (when it has one) where it is cut off; shots the names of those it shows, dur_s None when a file's length is not known, file None
    when it is not there; sound is whether a take has any.
    -> {"text", "takes", "sounds", "length_s", "gaps": [sentence], "left_out": [sentence]}."""
    fps = max(1, round(fps))
    at = lambda s: int(s * fps + 0.5)
    events, gaps, left, reels = [], [], [], {}
    busy = dict.fromkeys(SOUND_TRACKS, 0)
    off = laid = 0
    shown = set()  # (job, take): one take in two pieces is one take

    def event(kind: str, channel: str, x: dict, src: int, rec: int, n: int, name: str, extra=()) -> None:
        reel = reels.setdefault(x["file"], f"{kind}{len(reels) + 1:03d}")
        tc = [timecode(f, fps) for f in (src, src + n, HOUR * fps + rec, HOUR * fps + rec + n)]
        head = f"{len(events) + 1:03d}  {reel:<8} {channel:<5} C        {' '.join(tc)}"
        events.append("\n".join([head, *extra, f"* FROM CLIP NAME: {_line(x['file'].rsplit('/', 1)[-1])}",
                                 f"* SOURCE FILE: {_line(x['file'])}", f"* COMMENT: {_line(name)}"]))

    for sc in scenes:
        sid, end = sc["id"], at(sc["length_s"] or 0)
        if end <= 0:
            left.append(f"{sid}: it has no length yet (no shot with times and no take).")
            continue
        cur = 0

        def gap(a: int, b: int) -> None:
            if b - a > 1:  # a single frame is rounding
                gaps.append(f"{sid}, {_s(a / fps)} to {_s(b / fps)} s")

        for t in sc["takes"]:
            if not t["file"]:
                left.append(f"{sid}: version {t['n']} of {t['job']}: its file is not there.")
                continue
            a, b = max(at(t["start_s"]), cur), min(at(t["end_s"]), end)
            src = at(t["in_s"]) + a - at(t["start_s"])
            if t["dur_s"] is not None:
                b = min(b, a + int(t["dur_s"] * fps + 0.5) - src)  # a take shorter than its span ends where it ends
            if b <= a:
                left.append(f"{sid}, {', '.join(t['shots'])}: version {t['n']} of {t['job']} has nothing to show there.")
                continue
            gap(cur, a)
            event("T", "B" if t["sound"] else "V", t, src, off + a, b - a, f"{sid}, version {t['n']} of {t['job']}")
            cur = b
            shown.add((t["job"], t["n"]))
        gap(cur, end)
        for x in sorted(sc["sounds"], key=lambda x: (x["at_s"], str(x["id"]))):
            name = f"{sid}: sound {x['id']}" + (f" ({_line(x['label'])})" if x["label"] else "")
            if x["mute"]:
                left.append(f"{name} is muted.")
                continue
            if not x["file"] or x["dur_s"] is None:
                left.append(f"{name}: {'its length could not be read' if x['file'] else 'its file is not there'}.")
                continue
            heard = mix.of(x)
            a = max(at(x["at_s"]), 0) if x["at_s"] > 0 else 0
            src = at(x["in_s"] + max(0.0, -x["at_s"]))
            b = min(end if x.get("end_s") is None else min(end, at(x["end_s"])), a + int((x["dur_s"] - heard["trim_end_s"]) * fps + 1e-6) - src)
            if b <= a:
                left.append(f"{name} plays outside the scene.")
                continue
            track = next((k for k in SOUND_TRACKS if busy[k] <= off + a), None)
            if track is None:
                left.append(f"{name}: three other sounds play at that moment, and an edit list holds no more.")
                continue
            extra = [f"AUD   {track}"] if CHANNEL[track] == "NONE" else []
            how = [*([f"{x['gain_db']:g} dB"] if x["gain_db"] else []), *(f"{word} over {_s(heard[k])} s" for k, word in zip(mix.FADES, ("fades in", "fades out")) if heard[k]),
                   *(f"{db:+g} dB from {_s(a)} to {_s(b)} s of the scene, for a line" for a, b, db, _ in x.get("swells") or ())]
            gain = f", {', '.join(how)} on the desk (set it in the editor)" if how else ""
            event("S", CHANNEL[track], x, src, off + a, b - a, name + gain, extra)
            busy[track], laid = off + b, laid + 1
        off += end
    head = f"TITLE: {_line(title)[:70]}\nFCM: NON-DROP FRAME\n"
    return {"text": head + "".join(f"\n{e}\n" for e in events), "takes": len(shown), "sounds": laid,
            "length_s": round(off / fps, 3), "gaps": gaps, "left_out": list(dict.fromkeys(left))}
