"""slice_jobs: cut a guide clip into Seedance job clips on cut boundaries, none longer than --max-seconds, frame-exact.

  python scripts/blender/slice_jobs.py <guide_v001.mp4> <cutlist_v001.json | handoff_v001.md> --max-seconds 15
         --out projects/<p>/jobs/_slices_<blockout vNNN>/      (several clips: a staging folder)
         --out projects/<p>/jobs/<jid>/                         (one clip: straight into its job folder)
         [--shots sh020,sh030,sh040]                            (only these shots: a contiguous run, in story order)

Why: 10 to 15 s guide clips held layout in Scenario's tests (20 to 30 s drifted: lost figures, invented close-ups);
our 9 s job held and our 30 s job drifted. A scene longer than that is several jobs, each one continuous performance,
cut only where the edit already cuts (shot boundaries, which sit on bar lines).

Shots are packed in story order into the fewest clips that respect the cap, then balanced so the longest clip is as
short as it can be. A single shot longer than the cap is refused (exit 2): split it in the plan. Each clip is
re-encoded frame-exact (trim by frame index; libx264 crf 12, yuv420p, faststart, no audio), checked with ffprobe
(frame count, fps, size, no audio), and listed in <out>/jobs.json. Nothing is overwritten: an existing clip or
jobs.json in --out refuses the run. --out must lie outside the blockout folder that holds the guide: the ledger
registers guide_vNNN.mp4 itself, and files written beside it break `fp verify`. Pure Python + ffmpeg/ffprobe.
--shots keeps only a contiguous run of shots (a cheaper job than the whole scene); the clips' frames and start_s stay
in the guide's own numbering, so side_by_side.py maps a take of such a clip through jobs.json as before.

A job folder is ONE job for the runners and the ledger (job.json + take_N, ledger id = folder name). So a scene
that slices into several clips goes to a staging folder (projects/<p>/jobs/_slices_<blockout vNNN>/), and each clip
then gets its own projects/<p>/jobs/<jid>/ whose job.json points at that clip. A single clip slices straight into
its jobs/<jid>/.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MP4_ARGS = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", "-preset", "medium", "-movflags", "+faststart", "-an"]


class Refused(Exception):
    pass


def read_cutlist(path):
    """(fps, [{"id", "frames": [a, b]}]) from deliver's cutlist_v###.json or the hand-off sheet's cut list table."""
    p = Path(path)
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return int(data["fps"]), [{"id": s["id"], "frames": list(s["frames"])} for s in data["shots"]]
    text = p.read_text(encoding="utf-8-sig")
    m = re.search(r"Format:\s*(\d+)\s*fps", text)
    if not m:
        raise Refused(f"{path}: no 'Format: <fps> fps' line")
    fps, lines = int(m.group(1)), text.splitlines()
    try:
        at = next(i for i, ln in enumerate(lines) if ln.startswith("## Cut list"))
    except StopIteration as exc:
        raise Refused(f"{path}: no '## Cut list' section") from exc
    head, shots = None, []
    for ln in lines[at + 1:]:
        if ln.startswith("## "):
            break
        if not ln.strip().startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if head is None:
            head = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        row = dict(zip(head, cells))
        a, b = (int(x) for x in row["frames"].split("-"))
        shots.append({"id": row["shot"], "frames": [a, b]})
    if not shots:
        raise Refused(f"{path}: the cut list table has no rows")
    return fps, shots


def partition(lengths, cap):
    """Contiguous groups of `lengths` (frames), each sum <= cap: the fewest groups, then the smallest largest group.
    Returns [(i0, i1)] index ranges, i1 exclusive."""
    n = len(lengths)
    over = [i for i, x in enumerate(lengths) if x > cap]
    if over:
        raise Refused(f"shots {over} are longer than the cap on their own")
    k, run = 1, 0
    for x in lengths:  # greedy gives the fewest groups
        if run + x > cap:
            k, run = k + 1, 0
        run += x
    pre = [0]
    for x in lengths:
        pre.append(pre[-1] + x)
    inf = float("inf")
    best = [[inf] * (n + 1) for _ in range(k + 1)]  # best[g][j]: smallest max sum splitting the first j into g groups
    cut = [[0] * (n + 1) for _ in range(k + 1)]
    best[0][0] = 0
    for g in range(1, k + 1):
        for j in range(1, n + 1):
            for i in range(g - 1, j):
                seg = pre[j] - pre[i]
                if seg <= cap and best[g - 1][i] < inf:
                    val = max(best[g - 1][i], seg)
                    if val < best[g][j]:
                        best[g][j], cut[g][j] = val, i
    groups, j = [], n
    for g in range(k, 0, -1):
        i = cut[g][j]
        groups.append((i, j))
        j = i
    return groups[::-1]


def ffprobe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                          "stream=codec_type,width,height,r_frame_rate,nb_frames,nb_read_frames,pix_fmt:format=duration",
                          "-of", "json", str(path)], check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    num, den = (int(x) for x in v["r_frame_rate"].split("/"))
    return {"width": v["width"], "height": v["height"], "fps": num / den, "nb_frames": int(v.get("nb_frames", 0) or 0),
            "nb_read_frames": int(v.get("nb_read_frames", 0) or 0), "pix_fmt": v.get("pix_fmt"),
            "duration_s": round(float(data["format"]["duration"]), 3),
            "audio_streams": sum(1 for s in data["streams"] if s["codec_type"] == "audio")}


def select_shots(shots, ids):
    """The shots named in `ids`, which must exist and form one contiguous run in story order."""
    order = [s["id"] for s in shots]
    unknown = [i for i in ids if i not in order]
    if unknown:
        raise Refused(f"--shots {unknown} not in the cut list {order}")
    idx = sorted(order.index(i) for i in ids)
    if len(set(idx)) != len(idx) or idx != list(range(idx[0], idx[0] + len(idx))):
        raise Refused(f"--shots {ids} must be one contiguous run of the cut list {order}, each once")
    return shots[idx[0]:idx[-1] + 1]


def slice_guide(guide, cutlist, max_seconds, out, min_seconds=10.0, select=None):
    guide, out = Path(guide), Path(out)
    home, dest = guide.resolve().parent, out.resolve()
    if dest == home or home in dest.parents:
        raise Refused(f"--out {out} is inside the blockout folder {home}; slice to projects/<p>/jobs/_slices_<vNNN>/ "
                      f"(several clips) or projects/<p>/jobs/<jid>/ (one clip)")
    fps, shots = read_cutlist(cutlist)
    src = ffprobe(guide)
    first = shots[0]["frames"][0]
    total = shots[-1]["frames"][1] - first + 1
    if src["nb_read_frames"] != total:
        raise Refused(f"{guide.name} has {src['nb_read_frames']} frames, the cut list covers {total}")
    if abs(src["fps"] - fps) > 1e-6:
        raise Refused(f"{guide.name} runs at {src['fps']} fps, the cut list at {fps}")
    if select:
        shots = select_shots(shots, select)  # frames stay in guide numbering: `first` is still the guide's first frame
    lengths = [s["frames"][1] - s["frames"][0] + 1 for s in shots]
    cap = int(round(max_seconds * fps))
    over = [f"{s['id']} ({n / fps:.3f} s)" for s, n in zip(shots, lengths) if n > cap]
    if over:
        raise Refused(f"{', '.join(over)} longer than {max_seconds:g} s on their own: split them in the plan (a job clip cuts only on shot boundaries)")
    groups = partition(lengths, cap)
    out.mkdir(parents=True, exist_ok=True)
    names = [f"{guide.stem}_job{i:02d}.mp4" for i in range(1, len(groups) + 1)]
    clash = [n for n in names + ["jobs.json"] if (out / n).exists()]
    if clash:
        raise Refused(f"{out} already holds {clash}; nothing is overwritten, use a new --out")
    clips, warnings = [], []
    for name, (i0, i1) in zip(names, groups):
        a, b = shots[i0]["frames"][0], shots[i1 - 1]["frames"][1]
        s0, s1 = a - first, b - first + 1  # frame indices in the file, end exclusive
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(guide), "-vf", f"trim=start_frame={s0}:end_frame={s1},setpts=PTS-STARTPTS",
                        "-fps_mode", "passthrough"] + MP4_ARGS + [str(out / name)], check=True)
        probe = ffprobe(out / name)
        frames = b - a + 1
        if probe["nb_read_frames"] != frames or probe["audio_streams"] or abs(probe["fps"] - fps) > 1e-6:
            raise Refused(f"{name}: ffprobe {probe} does not match {frames} frames at {fps} fps without audio")
        seconds = frames / fps
        if len(groups) > 1 and seconds < min_seconds:
            warnings.append(f"{name} is {seconds:.3f} s, under the {min_seconds:g} s house minimum for a job clip")
        clips.append({"clip": name, "start_s": round((a - first) / fps, 3), "end_s": round((b - first + 1) / fps, 3),
                      "seconds": round(seconds, 3), "frames": [a, b], "frame_count": frames,
                      "shots": [s["id"] for s in shots[i0:i1]], "shot_frames": [{"id": s["id"], "frames": s["frames"]} for s in shots[i0:i1]],
                      "ffprobe": probe})
    jobs = {"guide": guide.name, "cutlist": Path(cutlist).name, "fps": fps, "max_seconds": max_seconds, "clips": clips, "warnings": warnings}
    if select:
        jobs["selected_shots"] = [s["id"] for s in shots]
    (out / "jobs.json").write_text(json.dumps(jobs, indent=1), encoding="utf-8")
    return jobs


def main(argv=None):
    ap = argparse.ArgumentParser(prog="slice_jobs.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("guide")
    ap.add_argument("cutlist", help="cutlist_v###.json or handoff_v###.md")
    ap.add_argument("--max-seconds", type=float, default=15.0)
    ap.add_argument("--min-seconds", type=float, default=10.0, help="warn below this when a scene splits into several clips")
    ap.add_argument("--out", required=True, help="a new folder outside the blockout folder: projects/<p>/jobs/_slices_<vNNN>/ "
                    "for several clips (each then gets its own jobs/<jid>/ with a job.json pointing at it), or "
                    "projects/<p>/jobs/<jid>/ for a single clip")
    ap.add_argument("--shots", help="comma-separated shot ids: slice only this contiguous run of shots (default: all)")
    a = ap.parse_args(argv)
    try:
        select = [x.strip() for x in a.shots.split(",") if x.strip()] if a.shots else None
        jobs = slice_guide(a.guide, a.cutlist, a.max_seconds, a.out, a.min_seconds, select)
    except Refused as exc:
        print(f"REFUSED {exc}")
        return 2
    for c in jobs["clips"]:
        p = c["ffprobe"]
        print(f"{c['clip']}: {c['start_s']:.3f}-{c['end_s']:.3f} s, frames {c['frames'][0]}-{c['frames'][1]} ({c['frame_count']}), "
              f"shots {','.join(c['shots'])} | ffprobe {p['width']}x{p['height']} {p['fps']:g} fps nb_frames {p['nb_frames']} "
              f"read {p['nb_read_frames']} {p['duration_s']:.3f} s audio {p['audio_streams']}")
    for w in jobs["warnings"]:
        print(f"WARN {w}")
    print(f"JOBS {Path(a.out) / 'jobs.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
