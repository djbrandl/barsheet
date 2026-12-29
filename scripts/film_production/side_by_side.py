"""side_by_side: put one version of a Seedance take beside its guide clip and write the facts the director judges from. No verdicts.

  python scripts/film_production/side_by_side.py <guide.mp4> <take.mp4> --out projects/<p>/jobs/<jid>/review_N/
         [--cutlist cutlist_v001.json | handoff_v001.md] [--jobs jobs.json --clip <clip.mp4> | --start-offset SEC]
         [--height 540] [--threshold 0.3]

The guide is what the take was made from: the whole guide clip, or one job clip of it. For a job clip, --jobs and
--clip (preferred) read that clip's frame range and shots from the slicer's jobs.json and re-time the cut list to the
clip (clip time = guide time - the clip's start); --start-offset SEC does the same from a plain offset and needs
--cutlist. Without either, the guide is taken to start at the cut list's first frame.

Writes into --out (refuses to overwrite an existing review):
  side_by_side.mp4        guide | take at equal height, both at the guide's fps, the take's audio kept if it has one
  sheet_01.png, ...       the side-by-side swept at 2 fps (fps=2, scale=800:-2, tile=4x6)
  pairs/<shot>_pair.png   per shot: the guide's first frame | the take's frame at the same time
  FACTS.md                durations, sizes, fps, frame counts, audio; scene changes detected in the take (ffmpeg scene
                          score > threshold) against the guide's cut list; the pair images

The fix ladder reads these facts: a camera, framing or cut miss goes back to the blockout; an identity or look miss to
the refs or the prompt; a rhythm miss to the pre-vis.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
from slice_jobs import Refused, ffprobe, read_cutlist  # noqa: E402

OUT_ARGS = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-movflags", "+faststart"]


def _run(args):
    return subprocess.run(["ffmpeg", "-v", "error", "-y"] + [str(a) for a in args], check=True, capture_output=True, text=True)


def scene_changes(path, threshold):
    """Times (s) where ffmpeg's scene score exceeds `threshold`."""
    res = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"],
                         capture_output=True, text=True)
    return [round(float(t), 3) for t in re.findall(r"pts_time:\s*([0-9.]+)", res.stderr)]


def artifact_spans(handoff):
    """(start_s, end_s, text) of the sheet's artifacts with timecodes (blackouts, POV spans)."""
    spans = []
    for ln in Path(handoff).read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"- (\d+):(\d+\.\d+)-(\d+):(\d+\.\d+) \(frames [^)]*\) (.*)", ln.strip())
        if m:
            spans.append((int(m.group(1)) * 60 + float(m.group(2)), int(m.group(3)) * 60 + float(m.group(4)), m.group(5).split(":")[0]))
    return spans


def facts_line(name, p):
    return (f"{name}: {p['width']}x{p['height']}, {p['fps']:g} fps, {p['nb_read_frames']} frames, {p['duration_s']:.3f} s, "
            f"audio streams {p['audio_streams']}")


def clip_scope(rows, guide_frames, fps, jobs=None, clip=None, start_offset=None):
    """(first, last, rows, note) for the guide clip under review: the guide frames it covers, the shot rows inside it
    (frames in guide numbering) and a sentence for FACTS. rows may be None when jobs.json carries the shots."""
    if jobs:
        if not clip:
            raise Refused("--jobs needs --clip <clip filename>")
        data = json.loads(Path(jobs).read_text(encoding="utf-8-sig"))
        entry = next((c for c in data["clips"] if c["clip"] == Path(clip).name), None)
        if entry is None:
            raise Refused(f"{jobs} has no clip {Path(clip).name!r}; it lists {[c['clip'] for c in data['clips']]}")
        first, last = entry["frames"]
        if rows is None:
            if "shot_frames" not in entry:
                raise Refused(f"{jobs} predates per-shot frames: pass the blockout's --cutlist too")
            rows = entry["shot_frames"]
        note = f"{entry['clip']} = guide {entry['start_s']:.3f}-{entry['end_s']:.3f} s (frames {first}-{last}), shots {', '.join(entry['shots'])}"
    elif start_offset is not None:
        if rows is None:
            raise Refused("--start-offset needs --cutlist")
        first = rows[0]["frames"][0] + int(round(start_offset * fps))
        last = first + guide_frames - 1
        note = f"guide clip starts {start_offset:.3f} s into the cut list (frames {first}-{last})"
    else:
        if rows is None:
            return None, None, None, None
        first, last = rows[0]["frames"][0], rows[-1]["frames"][1]
        note = None
    inside = [r for r in rows if r["frames"][1] >= first and r["frames"][0] <= last]
    if not inside:
        raise Refused(f"no shot of the cut list falls inside frames {first}-{last}")
    return first, last, inside, note


def review(guide, take, out, cutlist=None, height=540, threshold=0.3, jobs=None, clip=None, start_offset=None):
    guide, take, out = Path(guide), Path(take), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "side_by_side.mp4").exists() or (out / "FACTS.md").exists():
        raise Refused(f"{out} already holds a review; nothing is overwritten, use a new --out")
    g, t = ffprobe(guide), ffprobe(take)
    fps = g["fps"]
    sbs = out / "side_by_side.mp4"
    _run(["-i", guide.resolve(), "-i", take.resolve(), "-filter_complex",
          f"[0:v]fps={fps:g},scale=-2:{height},setsar=1[a];[1:v]fps={fps:g},scale=-2:{height},setsar=1[b];[a][b]hstack=inputs=2[v]",
          "-map", "[v]", "-map", "1:a?", "-c:a", "aac", "-b:a", "192k"] + OUT_ARGS + [sbs.resolve()])
    _run(["-i", sbs.resolve(), "-vf", "fps=2,scale=800:-2,tile=4x6", (out / "sheet_%02d.png").resolve()])
    sheets = sorted(p.name for p in out.glob("sheet_*.png"))

    shots, spans, rows, scope = [], [], None, None
    cfps = fps
    if cutlist:
        cfps, rows = read_cutlist(cutlist)
    if jobs and not cutlist:
        cfps = json.loads(Path(jobs).read_text(encoding="utf-8-sig"))["fps"]
    guide_first = rows[0]["frames"][0] if rows else 1  # house guides start on frame 1
    first, last, inside, scope = clip_scope(rows, g["nb_read_frames"], cfps, jobs, clip, start_offset)
    if inside:
        shots = [{"id": r["id"], "t": round(max(0, r["frames"][0] - first) / cfps, 3), "frame": max(r["frames"][0], first)} for r in inside]
        if cutlist and Path(cutlist).suffix.lower() == ".md":
            shift = (first - guide_first) / cfps
            spans = [(a - shift, b - shift, txt) for a, b, txt in artifact_spans(cutlist) if b - shift > 0 and a - shift < g["duration_s"]]
    else:
        shots = [{"id": "start", "t": 0.0, "frame": 1}] + [{"id": f"cut{i}", "t": c, "frame": round(c * fps) + 1}
                                                            for i, c in enumerate(scene_changes(guide, threshold), 1)]
    take_cuts = scene_changes(take, threshold)
    pairs_dir = out / "pairs"
    pairs_dir.mkdir(exist_ok=True)
    pair_rows = []
    for s in shots:
        name = f"{s['id']}_pair.png"
        if s["t"] >= t["duration_s"]:
            pair_rows.append((s, None, "the version ends before this time"))
            continue
        _run(["-ss", f"{s['t']:.3f}", "-i", guide.resolve(), "-ss", f"{s['t']:.3f}", "-i", take.resolve(), "-filter_complex",
              f"[0:v]scale=-2:{height},setsar=1[a];[1:v]scale=-2:{height},setsar=1[b];[a][b]hstack=inputs=2", "-frames:v", "1",
              (pairs_dir / name).resolve()])
        pair_rows.append((s, f"pairs/{name}", ""))

    dt = t["duration_s"] - g["duration_s"]
    guide_cuts = ", ".join("%.3f s (%s, frame %d)" % (s["t"], s["id"], s["frame"]) for s in shots[1:]) or "none"
    take_txt = ", ".join("%.3f s" % c for c in take_cuts) or "none"
    source = Path(cutlist).name if cutlist else (Path(jobs).name if jobs else f"detected in the guide, scene score > {threshold}")
    lines = ["# Side-by-side facts", "", f"Guide: {guide.name}. Version: {take.name}. Left is the guide, right is the version.", "",
             "## Files", "", f"- {facts_line('Guide', g)}", f"- {facts_line('Version', t)}",
             f"- Version minus guide: {dt:+.3f} s ({round(dt * fps):+d} frames at {fps:g} fps); "
             f"frames {t['nb_read_frames'] - g['nb_read_frames']:+d}.",
             f"- Side-by-side: {sbs.name}; sheets at 2 fps: {', '.join(sheets)}.", "",
             "## Cuts", ""] + ([f"Clip under review: {scope}. Times below are clip time (0.000 s = the clip's first frame); "
                                f"frames are guide frames.", ""] if scope else []) + [
             "Shots in the guide clip: " + (", ".join("%s from %.3f s (frame %d)" % (s["id"], s["t"], s["frame"]) for s in shots) or "none") + ".",
             f"Guide cuts ({source}): {guide_cuts}.",
             f"Scene changes detected in the version (scene score > {threshold}): {take_txt}.", "",
             "| Guide cut | Shot in | Nearest change in the version | Offset |", "| --- | --- | --- | --- |"]
    for s in shots[1:]:
        if take_cuts:
            near = min(take_cuts, key=lambda c: abs(c - s["t"]))
            off = near - s["t"]
            lines.append(f"| {s['t']:.3f} s (frame {s['frame']}) | {s['id']} | {near:.3f} s | {off:+.3f} s ({round(off * fps):+d} frames) |")
        else:
            lines.append(f"| {s['t']:.3f} s (frame {s['frame']}) | {s['id']} | none detected | - |")
    if not shots[1:]:
        lines.append("| none inside this clip | - | - | - |")
    extra = [c for c in take_cuts if all(abs(c - s["t"]) > 0.5 for s in shots[1:])]
    extra_txt = ", ".join("%.3f s" % c for c in extra) or "none"
    lines += ["", f"Changes in the version with no guide cut within 0.5 s: {extra_txt}."]
    for c in extra:
        hit = [sp for sp in spans if abs(c - sp[0]) <= 1.5 / fps or abs(c - sp[1]) <= 1.5 / fps]
        if hit:
            lines.append(f"- {c:.3f} s sits on the edge of the sheet's artifact {hit[0][0]:.3f}-{hit[0][1]:.3f} s ({hit[0][2]}).")
    lines += ["", "## Shot pairs (guide first frame | version at the same time)", "", "| Shot | Time | Pair |", "| --- | --- | --- |"]
    for s, img, note in pair_rows:
        lines.append(f"| {s['id']} | {s['t']:.3f} s | {img or note} |")
    lines.append("")
    (out / "FACTS.md").write_text("\n".join(lines), encoding="utf-8")
    return {"side_by_side": str(sbs), "sheets": sheets, "pairs": [r[1] for r in pair_rows if r[1]], "facts": str(out / "FACTS.md"),
            "take_changes": take_cuts}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="side_by_side.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("guide")
    ap.add_argument("take")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cutlist", help="cutlist_v###.json or handoff_v###.md from the blockout")
    ap.add_argument("--jobs", help="the slicer's jobs.json, when the guide is one take's clip (with --clip)")
    ap.add_argument("--clip", help="that clip's filename in jobs.json")
    ap.add_argument("--start-offset", type=float, help="fallback: seconds into the cut list where the guide clip starts")
    ap.add_argument("--height", type=int, default=540)
    ap.add_argument("--threshold", type=float, default=0.3)
    a = ap.parse_args(argv)
    try:
        if a.jobs and a.start_offset is not None:
            raise Refused("use --jobs/--clip or --start-offset, not both")
        res = review(a.guide, a.take, a.out, a.cutlist, a.height, a.threshold, a.jobs, a.clip, a.start_offset)
    except Refused as exc:
        print(f"REFUSED {exc}")
        return 2
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
