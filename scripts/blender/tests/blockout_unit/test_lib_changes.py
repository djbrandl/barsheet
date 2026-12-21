"""Unit assertions for the blockout library changes of 2026-11-01 (s00 "Proof: the throw" build), one per change.

  "C:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe" --background --factory-startup --python-exit-code 3 ^
      --python scripts\\blender\\tests\\blockout_unit\\test_lib_changes.py        (or run_tests.cmd beside this file)

Prints PASS/FAIL per assertion and exits 1 on any failure (0 when all pass). About 20 s: the last test renders a
48-frame clip at 960x540. Everything is written under a fresh temp folder that is removed at the end.

  1 parser       a pre-vis measured height "eye:<name> 1.6m" reads as bare metres (no class); "eye 1.77m" still eye
  2 intersect    two figures whose whole-figure boxes overlap but whose meshes never touch: a box lead, not confirmed;
                 the same figures overlapping: confirmed, naming the parts
  3 white flash  a light keyed up for one frame is listed under the sheet's Artifacts as a white flash on that frame
  4 static       two HOLD shots in a row: no problem, one warning naming both shots
  5 lies         a still figure lying on the floor reads "lies perfectly still" in the motion states
  6 choices      L.choice text is listed under the sheet's Choices
  7 relative out deliver() with a relative output folder renders into that folder (cwd-relative), lit in Eevee, and
                 leaves nothing at the drive root
  8 flash line   light_event's own line for a flash reads "<label>: lights to white for 1 frame" (no percentage), and
                 the key that ends the flash adds no second line
  9 cast         the cast table's Pose cell is read off the keys: a figure lying on the floor all clip is "lying on the
                 floor"
 10 block        the default figure is a block: body volume + head sphere only (no limbs), head top at the cast height,
                 standing on the floor; seated, its body stands on the seat top
 11 performance  L.performance lines are listed in time order under "Performance (text only, not in the clip)", add no
                 keys to anything, and a still figure they name "stands in place, performing as the Performance lines say"
 12 block pose   the cast table says "block" and the key-derived states of a block that flies then lies: "airborne
                 0.000-1.000 s; lying on the floor 1.000-2.000 s"
 13 retired      a limbed figure style is refused: blockout figures are blocks (2026-12-07)
 15 pov prop     L.pov_prop puts one block on the camera, no hands; the sheet says the hands are not in the clip
 14 slice shots  slice_jobs --shots keeps one contiguous run of shots, its frames and start_s in the guide's numbering
                 (what side_by_side maps through jobs.json), and refuses an unknown or non-contiguous selection
"""
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
BL = Path(__file__).resolve().parents[2]
if str(BL) not in sys.path:
    sys.path.insert(0, str(BL))
for _m in ("blockout_lib", "handoff_sheet"):
    sys.modules.pop(_m, None)
import bpy  # noqa: E402

import blockout_lib as L  # noqa: E402
import handoff_sheet  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}{': ' + str(detail) if detail else ''}")


def test_parser(tmp):
    data = {"fps": 24, "shots": []}
    for i, h in enumerate(("eye 1.77m", "eye:noble_skull 1.6m")):
        data["shots"].append({"id": f"sh0{i + 1}0", "beats": [i + 1], "size": "wide", "lens": 35, "height_measured": h,
                              "move": "HOLD", "dur": 1, "intent": "", "cut": "hard", "edit_in": 1 + 24 * i, "edit_out": 24 * (i + 1),
                              "subjects": [], "camera": {"loc": [0, -4, 1.6], "aim": [0, 0, 1.2], "lens": 35}})
    p = Path(tmp) / "shots.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    rows = L.parse_shots_json(p)
    check("1 parser: 'eye 1.77m' keeps class eye", rows[0]["height_class"] == "eye" and abs(rows[0]["height_m"] - 1.77) < 1e-9,
          f"{rows[0]['height_class']} {rows[0]['height_m']}")
    check("1 parser: 'eye:noble_skull 1.6m' reads as 1.6 m, no class", rows[1]["height_class"] is None and abs(rows[1]["height_m"] - 1.6) < 1e-9,
          f"{rows[1]['height_class']} {rows[1]['height_m']}")


def build_scene(tmp):
    plan = Path(tmp) / "plan.md"
    plan.write_text("| id | beats | size | lens | height | move | dur | intent | cut |\n|---|---|---|---|---|---|---|---|---|\n"
                    "| sh010 | 1 | wide | 35 | eye 1.5m | HOLD | 1 | neutral | hard |\n"
                    "| sh020 | 2 | wide | 35 | eye 1.5m | HOLD | 1 | neutral | last |\n", encoding="utf-8")
    shots = L.parse_shot_table(plan)
    coll = L.start_scene("unit", "960x540", L.FPS, 2, (0.05, 0.05, 0.05))
    L.build_set({"boxes": [{"name": "floor", "dims": [12, 12, 0.1], "loc": [0, 3, -0.1], "colour": [0.5, 0.45, 0.4]}],
                 "lights": [{"name": "LGT_key", "type": "AREA", "size": [3, 3], "loc": [0, 3, 4], "rotation_deg": [0, 0, 0],
                             "energy": 300, "colour": [1, 0.9, 0.8]}]}, coll)
    for s in shots:
        L.shot_camera(s, (0.0, -1.0, 1.5), (0.0, 4.0, 0.3), coll=coll["cam"])
    L.bind_shots(shots)
    return shots, coll


def test_intersections(coll):
    sc = bpy.context.scene
    # two blocks turned 45 deg, one behind the other along their shared depth axis: the world boxes overlap, the meshes do not
    a = L.figure_for("tall", {"height_m": 2.0, "colour": [0.8, 0.1, 0.1]}, location=(3.0, 0.0), facing_deg=45, coll=coll["fig"])
    b = L.figure_for("short", {"height_m": 1.78, "colour": [0.85, 0.85, 0.8]}, location=(2.682, 0.318), facing_deg=45, coll=coll["fig"])
    sc.frame_set(1)
    leads = L.B.audit_intersections([a, b], frames=[1])
    confirmed = L.confirm_intersections(leads)
    check("2 intersect: close figures give a box lead", len(leads) == 1, f"{len(leads)} leads")
    check("2 intersect: the lead is not confirmed when the meshes are apart", confirmed == [], json.dumps(confirmed))
    bpy.data.objects[b].location = (2.894, 0.106, 0.0)  # walk her into him
    bpy.data.objects[b].keyframe_insert("location", frame=1)
    sc.frame_set(1)
    confirmed = L.confirm_intersections(L.B.audit_intersections([a, b], frames=[1]))
    check("2 intersect: overlapping meshes are confirmed, with the parts named", len(confirmed) == 1 and len(confirmed[0].get("parts", [])) == 2,
          json.dumps(confirmed))
    for name in (a, b):  # out of the way of the rest of the tests
        root = bpy.data.objects[name]
        for o in [root] + list(root.children_recursive):
            bpy.data.objects.remove(o)


def test_sheet_and_static(shots, coll):
    sc = bpy.context.scene
    lier = L.figure_for("lier", {"height_m": 1.7, "colour": [0.8, 0.1, 0.1]}, location=(0.0, 4.0), coll=coll["fig"])
    root = bpy.data.objects[lier]
    root.rotation_euler = (math.radians(85.0), 0.0, 0.0)
    root.location.z = 0.13
    L.light_event("LGT_key", [(1, 1.0), (30, 40.0), (31, 1.0)], label="flash")
    L.choice("unit: the plan's never-swapped sides over a full waltz turn")
    problems = L.qc_continuity(shots)
    warnings = L.MEASURE["continuity"].get("warnings", [])
    check("4 static: two HOLDs in a row raise no problem", problems == [], json.dumps(problems))
    check("4 static: one warning naming both shots", len(warnings) == 1 and "sh010->sh020" in warnings[0], json.dumps(warnings))
    text = handoff_sheet.build({"version": "v000"})
    arts = text.split("## Artifacts, with timecodes", 1)[1].split("## Events", 1)[0]
    check("3 white flash: listed under Artifacts on its frame", "(frames 30-30) white flash" in arts, arts.strip()[:200])
    check("5 lies: a lying still figure 'lies perfectly still'", f"{lier}: lies perfectly still" in text,
          [ln for ln in text.splitlines() if lier in ln and "still" in ln])
    ch = text.split("## Choices", 1)[1].split("##", 1)[0] if "## Choices" in text else ""
    check("6 choices: L.choice text under Choices", "never-swapped sides over a full waltz turn" in ch, ch.strip()[:200])
    events = text.split("## Events (with timecodes)", 1)[1].split("## Motion states", 1)[0]
    flash = [ln for ln in events.splitlines() if ln.startswith("| 30 ")]
    check("8 flash line: the keyed-up light reads as a flash, no percentage",
          len(flash) == 1 and "flash: lights to white for 1 frame" in flash[0] and "%" not in flash[0], flash)
    check("8 flash line: the key ending the flash is folded into it", not any(ln.startswith("| 31 ") for ln in events.splitlines()),
          [ln for ln in events.splitlines() if ln.startswith("| 31 ")])
    cast_row = [ln for ln in text.split("## Cast", 1)[1].split("##", 1)[0].splitlines() if ln.startswith(f"| {lier} ")]
    check("9 cast: a figure lying on the floor all clip reads 'lying on the floor'", len(cast_row) == 1
          and "| lying on the floor |" in cast_row[0], cast_row)
    return lier


def animated_count():
    n = 0
    for o in bpy.data.objects:
        for idb in (o, o.data):
            ad = getattr(idb, "animation_data", None)
            n += sum(len(fc.keyframe_points) for fc in L.B.fcurves(idb)) if ad and ad.action else 0
    return n


def test_blocks(coll):
    sc = bpy.context.scene
    L.build_set({"boxes": [{"name": "unit_bench", "dims": [1.0, 0.5, 0.45], "loc": [6.0, 3.0, 0.0], "colour": [0.1, 0.2, 0.6],
                            "seat": True}]}, coll)
    blk = L.figure_for("blk", {"height_m": 1.8, "colour": [0.2, 0.6, 0.2]}, location=(1.5, 3.0), coll=coll["fig"])
    root = bpy.data.objects[blk]
    kids = sorted(c.name for c in root.children_recursive)
    sc.frame_set(1)
    dg = L._dg()
    lo, hi = L.B._world_box(L.B._meshes(blk), dg)
    body_lo, body_hi = L.B._world_box([bpy.data.objects[f"{blk}_body"]], dg)
    check("10 block: default style is block, body and head only", root.get("figure") == "block" and kids == [f"{blk}_body", f"{blk}_head"],
          f"{root.get('figure')} {kids}")
    check("10 block: on the floor, head top at the cast height", abs(lo.z) < 1e-3 and abs(hi.z - 1.8) < 0.01, f"{lo.z:.3f} {hi.z:.3f}")
    check("10 block: body about shoulder-wide", abs((body_hi.x - body_lo.x) - L.BLOCK_W * 1.8) < 1e-3, f"{body_hi.x - body_lo.x:.3f}")
    sit = L.figure_for("sitter", {"height_m": 1.6, "colour": [0.6, 0.2, 0.2]}, seated_on="ENV_unit_bench", location=(6.0, 3.0),
                       coll=coll["fig"])
    slo, _shi = L.B._world_box([bpy.data.objects[f"{sit}_body"]], L._dg())
    check("10 block: seated, the body stands on the seat top", abs(slo.z - 0.45) < 1e-3 and bpy.data.objects[sit].get("seated"),
          f"{slo.z:.3f}")
    # a block that flies (1 m up) for the first second, then lies on the floor
    fly = L.figure_for("flyer", {"height_m": 1.7, "colour": [0.9, 0.9, 0.85]}, location=(-1.2, 3.5), coll=coll["fig"])
    fr = bpy.data.objects[fly]
    for f in (1, 24):
        fr.location, fr.rotation_euler = (-1.2, 3.5, 1.0), (0.0, 0.0, 0.0)
        fr.keyframe_insert("location", frame=f)
        fr.keyframe_insert("rotation_euler", frame=f)
    for f in (25, 48):
        fr.location, fr.rotation_euler = (-1.2, 3.5, L.BLOCK_D * 1.7 / 2.0), (math.radians(90.0), 0.0, 0.0)
        fr.keyframe_insert("location", frame=f)
        fr.keyframe_insert("rotation_euler", frame=f)
    for fc in L.B.fcurves(fr):
        for k in fc.keyframe_points:
            k.interpolation = "CONSTANT"
    before = animated_count()
    L.performance(5, 20, "unit: she bows low and holds it", who=blk)
    L.performance(2, 4, "unit: she looks up", who=[blk])
    check("11 performance: registering lines adds no keys", animated_count() == before, f"{before} -> {animated_count()}")
    text = handoff_sheet.build({"version": "v000"})
    perf = text.split("## Performance (text only, not in the clip)", 1)[1].split("##", 1)[0] if "## Performance (text only" in text else ""
    rows = [ln for ln in perf.splitlines() if ln.startswith("| ") and "unit:" in ln]
    check("11 performance: listed in time order with who and span", len(rows) == 2 and rows[0].startswith("| 2-4 |")
          and "| blk |" in rows[1] and "she bows low" in rows[1], rows)
    check("11 performance: a still figure it names performs in place",
          f"{blk}: stands in place, performing as the Performance lines say" in text,
          [ln for ln in text.splitlines() if ln.startswith("- sh") and blk in ln])
    cast = text.split("## Cast", 1)[1].split("##", 1)[0].splitlines()
    frow = [ln for ln in cast if ln.startswith(f"| {fly} ")]
    check("12 block pose: Style block, Pose read off the keys", len(frow) == 1 and "| block |" in frow[0]
          and "airborne 0.000-1.000 s; lying on the floor 1.000-2.000 s" in frow[0], frow)
    for name in (fly, sit):  # keep the render test's frame to the scene it had
        r = bpy.data.objects[name]
        for o in [r] + list(r.children_recursive):
            bpy.data.objects.remove(o)


def test_retired(coll):
    try:
        L.figure_for("limbed", {"height_m": 1.7, "colour": [0.5, 0.5, 0.5]}, style="jointed", coll=coll["fig"])
        err = ""
    except ValueError as exc:
        err = str(exc)
    check("13 retired: a limbed figure style is refused", "retired" in err and "FIG_limbed" not in bpy.data.objects, err)
    gone = [n for n in ("pov_hands", "seat_pose", "identity_feature", "animated_by_director") if hasattr(L, n)]
    check("13 retired: the limb and POV-hand functions are gone", gone == [], gone)


def test_pov_prop(coll):
    before = set(bpy.data.objects.keys())
    name = L.pov_prop("CAM_sh020", (25, 48), {"name": "PRP_pov_unit", "size": [0.13, 0.035, 0.09], "colour": [0.55, 0.56, 0.58],
                                              "becomes": "a silver cassette player"}, coll=coll["prp"])
    made = sorted(set(bpy.data.objects.keys()) - before)
    o = bpy.data.objects[name]
    check("15 pov prop: one block on the camera, nothing else built", made == ["PRP_pov_unit"] and o.parent.name == "CAM_sh020", made)
    text = handoff_sheet.build({"version": "v000"})
    ent = [ln for ln in text.splitlines() if ln.startswith("- POV held prop")]
    check("15 pov prop: the sheet names the prop and says the hands are not in the clip",
          len(ent) == 1 and "PRP_pov_unit = a silver cassette player" in ent[0] and "hands and sleeves are not in the clip" in ent[0], ent)
    check("15 pov prop: hidden with the figures in the environment pass", o in L.env_targets())
    bpy.data.objects.remove(o)  # keep the render test's frame to the scene it had


def test_relative_out(tmp, shots, lier):
    rel = f"blk_unit_rel_out_{os.getpid()}"
    stray = Path(Path(tmp).anchor) / rel
    keep, res, err = os.getcwd(), {}, ""
    os.chdir(tmp)
    try:
        qc = {"subjects": {s["id"]: [lier] for s in shots}, "heroes": [lier], "ground": []}
        res = L.deliver(rel, shots, qc, force=True, env_pass=False)  # force: this asserts the output path, not the audits
    except Exception as exc:  # the old failure: frames rendered elsewhere, "rendered 0 frames"
        err = repr(exc)
    finally:
        os.chdir(keep)
    guide = Path(tmp) / rel / "guide_v001.mp4"
    check("7 relative out: the guide lands in the cwd-relative folder", guide.is_file(), f"{guide} {err}".strip())
    check("7 relative out: rendered lit in Eevee (the engine probe found its frame)", res.get("engine") == "BLENDER_EEVEE",
          f"{res.get('engine')} {res.get('engine_warning')}")
    check("7 relative out: nothing written at the drive root", not stray.exists(), str(stray))
    if guide.is_file():
        test_slice_shots(tmp, guide, Path(tmp) / rel / "cutlist_v001.json")
    if stray.exists():  # a regression wrote here: clean up this test's own output
        shutil.rmtree(stray, ignore_errors=True)


def guarded(name, fn, *args):
    """Run one test; an exception is that test's FAIL, and the rest still run."""
    try:
        return fn(*args)
    except Exception as exc:
        check(f"{name}: raised", False, repr(exc)[:300])
        return None


def test_slice_shots(tmp, guide, cutlist):
    sys.modules.pop("slice_jobs", None)
    import slice_jobs  # beside blockout_lib: plain Python + ffmpeg

    out = Path(tmp) / "jobs_sel"
    jobs = slice_jobs.slice_guide(guide, cutlist, 15.0, out, select=["sh020"])
    c = jobs["clips"][0] if jobs["clips"] else {}
    check("14 slice shots: one clip of the selected shot, in guide numbering", len(jobs["clips"]) == 1 and c.get("frames") == [25, 48]
          and c.get("start_s") == 1.0 and c.get("shots") == ["sh020"] and jobs.get("selected_shots") == ["sh020"],
          {k: c.get(k) for k in ("frames", "start_s", "shots")})
    check("14 slice shots: the clip file has exactly those frames, no audio",
          c.get("ffprobe", {}).get("nb_read_frames") == 24 and c.get("ffprobe", {}).get("audio_streams") == 0, c.get("ffprobe"))
    for bad, why in ((["sh030"], "unknown"), (["sh020", "sh020"], "repeated")):
        try:
            slice_jobs.slice_guide(guide, cutlist, 15.0, Path(tmp) / f"jobs_bad_{why}", select=bad)
            refused = False
        except slice_jobs.Refused:
            refused = True
        check(f"14 slice shots: {'an' if why[0] in 'aeiou' else 'a'} {why} selection is refused", refused, bad)


def main():
    tmp = tempfile.mkdtemp(prefix="blk_unit_")
    try:
        guarded("1 parser", test_parser, tmp)
        shots, coll = build_scene(tmp)
        guarded("2 intersect", test_intersections, coll)
        lier = guarded("3-6 sheet and static", test_sheet_and_static, shots, coll)
        guarded("10-12 blocks and performance", test_blocks, coll)
        guarded("13 retired", test_retired, coll)
        guarded("15 pov prop", test_pov_prop, coll)
        if lier:
            guarded("7 relative out", test_relative_out, tmp, shots, lier)
        else:
            check("7 relative out: not run (no figure from tests 3-6)", False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = RESULTS.count(False)
    print(f"BLOCKOUT UNIT {'OK' if not failed else 'FAILED'}: {len(RESULTS) - failed}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        import traceback

        traceback.print_exc()
        rc = 3
    sys.stdout.flush()
    sys.exit(rc)
