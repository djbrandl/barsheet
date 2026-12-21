"""Orbit into the reference, headless: the grey set alone (no mannequins), seen by one camera that turns once around
the room and lands on the location still's camera, stacked under the still in one MP4. It shows the director the set
against the still it was built from. --still renders only the landing frame, as the match frame's reference | grey |
50/50 sheet, for tuning the set file's boxes and reference camera in seconds.

  blender --background --factory-startup --python-exit-code 3 --python scripts/blender/previs_orbit.py --
      --set <set.json> --out <folder> [--seconds 14] [--hold 2] [--fps 24] [--aim <box | x,y,z>] [--still] [--force]

--aim: where the camera looks at the start (a box: its centre at 0.4 of its height; default the footprint centre
1.5 m up); the look-at then eases to the reference aim. Needs the set file's `reference` block (house-rules.md, set.json reference); its marks are read but nobody is placed.
--out must be new or empty; --force rewrites this tool's files in it and clears orbit/frame_*.png first.
  orbit_v_reference.mp4   the still on top, the orbit below, stamped; the hold frames end in "| MATCH" (H.264)
  orbit/frame_NNNN.png    the stamped orbit frames, the MP4's bottom panel
  orbit_still.png         --still only: reference | grey set from the reference camera | 50/50 blend (| grey + the
                          still's lines, when the reference names `lines`)
  orbit.json              render size, frames, camera path, the reference block as resolved, the landing and MP4 checks
Exit codes: 0 delivered, 1 reference audit problems (nothing rendered) or the MP4 check failed, 2 contract or usage
error, 3 unexpected crash (traceback printed).
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True   # no __pycache__ in the vendored toolkit or the repo from Blender's Python


def _repo():
    for d in Path(__file__).resolve().parents:
        if (d / "scripts" / "blender" / "previs_lib.py").is_file():
            return d
    raise SystemExit(f"previs_orbit: no scripts/blender/previs_lib.py above {__file__}")


sys.path.insert(0, str(_repo() / "scripts" / "blender"))
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402
import previs_lib as L  # noqa: E402

P = L.P
ORBIT_W = 1344              # render width cap; the height follows the still's aspect; both even (H.264 yuv420p)
START_R = 0.42              # start radius = this x the shorter footprint side, so the start stays inside the room
START_Z = 0.55              # start height = this x the tallest box, a high look-down ...
CEILING_GAP = 0.3           # ... kept this far under the highest box top
START_AIM_Z = 1.5           # the start aim: the footprint centre at this height (no --aim)
START_BOX_H = 0.4           # --aim <box>: the box's centre at this fraction of its height
START_LENS = 35.0           # mm at the start; the lens eases to the reference lens
LANDING_TOL = (1e-4, 1e-4, 0.01)   # landing check: metres, mm, degrees off the reference camera
MP4_ARGS = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-movflags", "+faststart",
            "-an"]          # side_by_side.py's encode, no audio


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="previs_orbit.py")
    ap.add_argument("--set", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seconds", type=float, default=14.0, help="length of the turn")
    ap.add_argument("--hold", type=float, default=2.0, help="hold on the reference camera after the turn")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--aim", help="the orbit's starting look-at: a set box (its centre at 0.4 of its height) or x,y,z "
                                  "(--aim=-3,2,1 for a leading minus); default the footprint centre + 1.5 m")
    ap.add_argument("--still", action="store_true", help="render only the landing frame as orbit_still.png")
    ap.add_argument("--force", action="store_true", help="write into a folder that already holds files")
    a = ap.parse_args(argv)
    if a.fps < 1 or a.seconds <= 0 or a.hold < 0:
        ap.error("--fps must be >= 1, --seconds > 0 and --hold >= 0")
    if round(a.seconds * a.fps) < 2:
        ap.error("--seconds x --fps must give at least 2 orbit frames")
    return a


def render_size(iw, ih):
    """The still's size capped at ORBIT_W wide, height by aspect, both even."""
    w = min(ORBIT_W, iw) // 2 * 2
    if w < 2:
        raise L.PrevisError(f"reference image is {iw}x{ih}; the orbit needs one at least 2 pixels wide")
    return w, max(2, int(w * ih / iw / 2 + 0.5) * 2)


def _v(v, nd=4):
    return [round(x, nd) + 0.0 for x in v]


def parse_aim(text, stage):
    """--aim: 'x,y,z' -> ("point", (x, y, z)); a set box name -> ("box", name); None -> None (the default)."""
    if text is None:
        return None
    parts = [p.strip() for p in text.split(",")]
    if len(parts) == 3:
        try:
            return "point", tuple(float(p) for p in parts)
        except ValueError:
            pass
    names = [b["name"] for b in stage["boxes"]]
    if text not in names:
        raise L.PrevisError(f"--aim '{text}' is neither x,y,z nor a box in {stage['source']} "
                            f"(boxes: {', '.join(names) or 'none'})")
    return "box", text


def start_aim(aim, c, props):
    """The orbit's look-at at s = 0 -> (point, rule). Default: the footprint centre START_AIM_Z up. A box: its centre
    from the reference aim's resolver, raised or lowered to 0.4 of its height (from its evaluated bounds)."""
    if aim is None:
        return c + Vector((0.0, 0.0, START_AIM_Z)), f"footprint centre + {START_AIM_Z} m"
    kind, val = aim
    if kind == "point":
        return Vector(val), "--aim point"
    o = props[val]
    zs = [(o.matrix_world @ Vector(b)).z for b in o.bound_box]
    p = L._aim_point({"box": val}, {}, props)
    p.z = min(zs) + START_BOX_H * (max(zs) - min(zs))
    return p, f"--aim box {val}: its centre at {START_BOX_H} of its height"


def orbit_path(stage, props, n, aim=None):
    """The camera at each of n orbit frames: [(loc, aim, lens)], plus the path's parameters for orbit.json.
    C = the footprint's XY centre at z 0; R, A, lens = the reference camera. t = i / (n - 1), s = 1 - (1 - t)^3; the
    angle about C runs from ref_az + 360 deg down to ref_az, the radius from r0 to |C R|, the height from z0 to R.z,
    the aim from the start aim (start_aim: C + 1.5 m by default, or --aim) to A, the lens from 35 mm to the reference
    lens. The last frame is R, A, lens exactly."""
    fp = L._footprint()
    if fp is None:
        raise L.PrevisError(f"{stage['source']}: the set has no boxes; the orbit needs a set to turn around")
    lo_x, hi_x, lo_y, hi_y = fp
    ref = stage["reference"]
    c = Vector(((lo_x + hi_x) / 2, (lo_y + hi_y) / 2, 0.0))
    r = Vector(ref["camera"]["loc"])
    a = L.ref_aim_point(ref, {}, props)
    lens = ref["camera"]["lens"]
    if (a - r).length < 1e-3:
        raise L.PrevisError(f"{stage['source']}: reference.camera.aim is the camera's own loc; the camera needs a direction")
    ref_az = math.atan2(r.y - c.y, r.x - c.x)
    r_ref = (r.xy - c.xy).length
    short = min(hi_x - lo_x, hi_y - lo_y)
    r0 = START_R * short
    tallest = max(b["dims"][2] for b in stage["boxes"])
    top = max(b["loc"][2] + b["dims"][2] for b in stage["boxes"])
    z0 = min(START_Z * tallest, top - CEILING_GAP)
    aim0, aim_rule = start_aim(aim, c, props)
    keys = []
    for i in range(n):
        s = 1 - (1 - i / (n - 1)) ** 3
        ang = ref_az + 2 * math.pi * (1 - s)
        rad = r0 + (r_ref - r0) * s
        keys.append((Vector((c.x + rad * math.cos(ang), c.y + rad * math.sin(ang), z0 + (r.z - z0) * s)),
                     aim0.lerp(a, s), START_LENS + (lens - START_LENS) * s))
    keys[-1] = (r.copy(), a.copy(), lens)
    if (aim0 - keys[0][0]).length < 1e-3:
        raise L.PrevisError(f"the start aim {_v(aim0)} is the orbit's start position; pick another --aim")
    params = {"centre": _v(c), "footprint": {"x": _v((lo_x, hi_x)), "y": _v((lo_y, hi_y))},
              "ref_azimuth_deg": round(math.degrees(ref_az), 3), "ref_radius_m": round(r_ref, 4),
              "start": {"loc": _v(keys[0][0]), "aim": _v(aim0), "aim_rule": aim_rule, "lens": START_LENS,
                        "radius_m": round(r0, 4),
                        "radius_rule": f"{START_R} x the shorter footprint side ({short:.2f} m)", "z_m": round(z0, 4),
                        "z_rule": f"{START_Z} x the tallest box ({tallest:.2f} m), at most the highest box top "
                                  f"({top:.2f} m) - {CEILING_GAP} m"},
              "end": {"loc": _v(r), "aim": _v(a), "lens": lens},
              "ease": "s = 1 - (1 - t)^3, t = orbit frame index / (orbit frames - 1)",
              "turn": "one revolution about the centre, angle = ref_az + 360 deg x (1 - s), decreasing (clockwise from "
                      "above); radius, height, aim and lens lerp start -> end by s",
              "look_at": "aim - loc as a quaternion (track -Z, up Y; Z up), keyed every frame, no constraint"}
    return keys, params


def key_camera(sc, keys, n_hold):
    """One camera keyed at every frame: the orbit keys, then n_hold copies of the last (the hold)."""
    cd = bpy.data.cameras.new("CAM-orbit")
    cam = bpy.data.objects.new("CAM-orbit", cd)
    P.coll(sc, "CA-cameras").objects.link(cam)
    cd.sensor_fit, cd.sensor_width = "HORIZONTAL", P.SENSOR_W      # as the match frame's camera
    cd.clip_start, cd.clip_end = 0.01, 200.0
    cam.rotation_mode = "QUATERNION"
    sc.camera = cam
    prev = None
    for f, (loc, aim, lens) in enumerate(keys + [keys[-1]] * n_hold, start=1):
        q = (aim - loc).to_track_quat("-Z", "Y")     # P.look_at's rotation
        if prev is not None and prev.dot(q) < 0:
            q.negate()                                # same rotation, no sign flip between keys
        prev = q
        cam.location, cam.rotation_quaternion, cd.lens = loc, q, lens
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_quaternion", frame=f)
        cd.keyframe_insert("lens", frame=f)
    return cam


def landing(sc, cam, frames, loc, aim, lens):
    """The evaluated camera at the given frames against the reference camera; off by more than LANDING_TOL is a bug."""
    want = (aim - loc).normalized()
    rows = []
    for f in frames:
        sc.frame_set(f)
        m = cam.matrix_world
        view = -(m.to_3x3() @ Vector((0.0, 0.0, 1.0)))
        row = {"frame": f, "loc": _v(m.translation), "lens": round(cam.data.lens, 4),
               "loc_error_m": (m.translation - loc).length, "lens_error_mm": abs(cam.data.lens - lens),
               "view_error_deg": math.degrees(view.angle(want, 0.0))}
        if any(e > t for e, t in zip((row["loc_error_m"], row["lens_error_mm"], row["view_error_deg"]), LANDING_TOL)):
            raise RuntimeError(f"orbit camera at frame {f} is not the reference camera: {row}")
        rows.append({k: (round(v, 6) if isinstance(v, float) else v) for k, v in row.items()})
    return rows


def render_orbit(sc, frames_dir, n, n_hold, texts, font):
    """Workbench PNG frames with the stamp burned in (the toolkit's _stamp, as the animatic burn-in): texts[0] on the
    orbit frames, texts[1] on the hold."""
    P.activate(sc)
    r = sc.render
    r.image_settings.media_type = "IMAGE"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.filepath = str(frames_dir / "frame_####")
    for (f0, f1), text in (((1, n), texts[0]), ((n + 1, n + n_hold), texts[1])):
        if f1 < f0:
            continue
        P._stamp(r, text, size=font)
        sc.frame_start, sc.frame_end = f0, f1
        bpy.ops.render.render(animation=True, scene=sc.name)
    sc.frame_start, sc.frame_end = 1, n + n_hold


def compose(ref_path, frames_dir, mp4, w, top_h, fps, total):
    """ffmpeg: the still scaled to the render width (padded to an even height) over the orbit frames, vstack."""
    flt = (f"[0:v]scale={w}:{top_h},pad={w}:ceil(ih/2)*2,setsar=1[top];[1:v]setsar=1[bot];"
           "[top][bot]vstack=inputs=2:shortest=1[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(fps), "-i", str(ref_path),
                    "-framerate", str(fps), "-start_number", "1", "-i", str(frames_dir / "frame_%04d.png"),
                    "-filter_complex", flt, "-map", "[v]", "-frames:v", str(total), "-r", str(fps), *MP4_ARGS,
                    str(mp4)], check=True, capture_output=True, text=True)


def probe(mp4, want):
    """ffprobe facts and the checks: size, fps, frame count, yuv420p. -> (facts, problems)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,pix_fmt,width,height,r_frame_rate,nb_read_frames:format=duration",
                        "-of", "json", str(mp4)], capture_output=True, text=True)
    if r.returncode:
        return {"error": r.stderr.strip()}, [f"{mp4.name}: ffprobe could not read it"]
    d = json.loads(r.stdout)
    v = (d.get("streams") or [{}])[0]
    facts = {"codec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"), "size": [v.get("width"), v.get("height")],
             "fps": v.get("r_frame_rate"), "frames": int(v.get("nb_read_frames") or 0),
             "duration_s": round(float(d.get("format", {}).get("duration") or 0), 3)}
    got = {"size": facts["size"], "fps": facts["fps"], "frames": facts["frames"], "pix_fmt": facts["pix_fmt"]}
    bad = [f"{mp4.name}: {k} is {got[k]}, expected {want[k]}" for k in want if got[k] != want[k]]
    return facts, bad


def main():
    t0 = time.time()
    a = _args()
    n, n_hold = round(a.seconds * a.fps), round(a.hold * a.fps)
    total = n + n_hold
    stage = L.load_set(a.set, None)
    ref = stage.get("reference")
    if not ref:
        raise L.PrevisError(f"{stage['source']}: no 'reference' block; the orbit needs a reference (the location still, "
                            "its scale anchor and its camera; house-rules.md, set.json reference)")
    if "mark" in ref["camera"]["aim"]:
        raise L.PrevisError(f"{stage['source']}: reference.camera.aim names the mark '{ref['camera']['aim']['mark']}'; "
                            "the orbit renders the set alone, with no mannequin eye to aim at. Aim at a box or [x, y, z]")
    aim_arg = parse_aim(a.aim, stage)
    out = Path(a.out).resolve()
    if out.exists() and (not out.is_dir() or (any(out.iterdir()) and not a.force)):
        raise L.PrevisError(f"{out} is not an empty folder; pass --force to rewrite this orbit's files in it, or use a "
                            "new folder")
    if not a.still:
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                raise L.PrevisError(f"{tool} is not on PATH; it builds and checks orbit_v_reference.mp4")
    sc = P.setup_scene("orbit", res=(ORBIT_W, ORBIT_W * 9 // 16), fps=a.fps, pct=100)   # resized from the still below
    if bpy.app.background and "Scene" in bpy.data.scenes and bpy.data.scenes["Scene"] != sc:
        bpy.data.scenes.remove(bpy.data.scenes["Scene"])                   # factory cube/light/camera stay out
    props = L.build_set(sc, stage)
    sc.frame_set(sc.frame_current)       # evaluate: matrix_world (the footprint, the aim) is identity until then
    problems, warnings, size = L.reference_audit(stage)
    for w_ in warnings:
        print(f"ORBIT WARN {w_}")
    if problems:
        for p_ in problems:
            print(f"ORBIT AUDIT {p_}")
        print("ORBIT REFUSED: the reference audit has problems (above); nothing rendered")
        return 1
    w, h = render_size(*size)
    sc.render.resolution_x, sc.render.resolution_y = w, h
    keys, params = orbit_path(stage, props, n, aim_arg)
    aim = L.ref_aim_point(ref, {}, props)
    text = f"previs orbit -> reference camera | {L.ref_stamp(ref, aim)}"
    texts = (text, text + " | MATCH")
    font = max(10, min(max(12, h // 24), int(w / (0.62 * (len(texts[1]) + 2)))))   # match_sheet's strip font rule
    out.mkdir(parents=True, exist_ok=True)
    a_ = ref["anchor"]
    box = next(b for b in stage["boxes"] if b["name"] == a_["box"])
    facts = {"mode": "still" if a.still else "orbit", "set": stage["source"].replace("\\", "/"),
             "blender": bpy.app.version_string, "render_size": [w, h], "fps": a.fps,
             "frames": {"orbit": n, "hold": n_hold, "total": total, "seconds": round(total / a.fps, 3),
                        "rendered": 1 if a.still else total},
             "camera_path": params,
             "reference": {"image": ref["image"], "image_resolved": ref["path"].resolve().as_posix(),
                           "image_size": list(size),
                           "anchor": {**a_, "measured": box["dims"]["xyz".index(a_["axis"])]},
                           "camera": {"loc": list(ref["camera"]["loc"]), "aim": ref["camera"]["aim_given"],
                                      "aim_point": _v(aim), "lens": ref["camera"]["lens"], "sensor_width_mm": P.SENSOR_W},
                           "kept": ref["kept"], "simplified": ref["simplified"]},
             "audit": {"problems": [], "warnings": warnings}, "stamp": list(texts), "stamp_font_px": font}
    files, code = [], 0
    if a.still:
        png = out / "orbit_still.png"
        facts["still"] = L.match_sheet(sc, sc.frame_current, stage, {}, props, png, size, (w, h))
        files.append(png)
    else:
        frames_dir = out / "orbit"
        frames_dir.mkdir(exist_ok=True)
        for f in frames_dir.glob("frame_*.png"):     # --force: the sequence is this run's alone
            f.unlink()
        cam = key_camera(sc, keys, n_hold)
        facts["landing"] = landing(sc, cam, sorted({n, total}), *keys[-1])
        render_orbit(sc, frames_dir, n, n_hold, texts, font)
        rendered = len(list(frames_dir.glob("frame_*.png")))
        if rendered != total:
            raise RuntimeError(f"Blender wrote {rendered} orbit frames, expected {total}")
        top_h = (w * size[1] + size[0] // 2) // size[0]
        mp4 = out / "orbit_v_reference.mp4"
        try:
            compose(ref["path"], frames_dir, mp4, w, top_h, a.fps, total)
        except subprocess.CalledProcessError as e:
            print(f"ORBIT MP4 FAILED: ffmpeg exit {e.returncode}: {(e.stderr or '').strip()[-800:]}")
            return 1
        want = {"size": [w, top_h + top_h % 2 + h], "fps": f"{a.fps}/1", "frames": total, "pix_fmt": "yuv420p"}
        facts["mp4"], bad = probe(mp4, want)
        facts["mp4_check"] = bad or "ok"
        for b in bad:
            print(f"ORBIT MP4 CHECK FAILED: {b}")
        code = 1 if bad else 0
        files += [mp4, frames_dir]
    js = out / "orbit.json"
    js.write_text(json.dumps(facts, indent=1, default=str), encoding="utf-8")
    files.append(js)
    print(f"ORBIT {'DONE' if code == 0 else 'MP4 CHECK FAILED'} {out} in {time.time() - t0:.1f} s")
    for f in files:
        print(f"  {f}{f'{os.sep} ({total} frames)' if f.is_dir() else ''}")
    if "mp4" in facts:
        m = facts["mp4"]
        print(f"  mp4: {m.get('codec')} {m.get('pix_fmt')} {m.get('size')} {m.get('fps')} fps {m.get('frames')} frames "
              f"{m.get('duration_s')} s")
    return code


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        rc = main()
    except L.PrevisError as e:
        print(f"ORBIT ERROR: {e}")
        rc = 2
    except Exception:                         # Blender would exit 0 on an uncaught error and look delivered
        import traceback
        traceback.print_exc()
        print("ORBIT CRASH: unexpected error above; nothing in the output folder is a delivery")
        rc = 3
    sys.stdout.flush()
    sys.exit(rc)
