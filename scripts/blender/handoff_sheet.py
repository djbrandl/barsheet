"""handoff_sheet: the blockout hand-off sheet, built from the live scene (vendored template:
vendor/.../scenario-blender-blockout/references/handoff.md). Every number is read off the build: format from the render
settings, the cut list from the bound markers (B.cut_list), colours from the figures' and set's materials, light
events from the keyed light/emission values (a white tear), strobe glitches from the swap and lens-shift keys
(blockout_lib.strobe_glitch), motion states from the camera paths, the figures' parts and the events
registry (blockout_lib.event). The sheet is the Seedance prompt's input.

Called by blockout_lib.deliver, or standalone inside Blender on a saved blockout:
  blender --background <blockout_v001.blend> --python scripts/blender/handoff_sheet.py -- --out handoff.md
          [--guide guide_v001.mp4] [--text-only "a crowd on the platform" ...]
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import blockout_lib as L  # noqa: E402

B, K = L.B, L.K

TIE_BREAKS = [
    "The clip defines the whole camera path, framing, lens feel, easing and every cut; nothing about the camera comes from the text.",
    "If the text and the clip disagree about position, path, timing or a light change, the clip wins; how a body moves "
    "(steps, gestures, a lift, a fall, a bow) comes from the text's Performance lines, never from the placeholders' shapes.",
    "Every placeholder becomes the real thing its position and size imply; colours say who is who, never what anything is made of.",
    "A light change in the clip is a story event: darkness is real darkness in the scene, not a fade, a cut or a missing frame.",
    "Figures shown seated stay seated; figures shown still keep their place (performing in place only as the Performance "
    "lines say). Nobody is added, and nobody leaves unless the clip shows it.",
]


def _slot(text):
    """References in the prompt's service slot form (image_1, video_1, audio_1), never @image1."""
    return re.sub(r"@(image|video|audio)(\d+)", r"\1_\2", text or "")


def _base_colour(mat):
    try:
        p = L._principled(mat)
        return tuple(p.inputs["Base Color"].default_value[:3])
    except StopIteration:
        return tuple(mat.diffuse_color[:3])


def _shots(sc):
    out = []
    for r in B.cut_list(sc):
        cam = bpy.data.objects[r["camera"]]
        out.append({**r, "row": json.loads(cam.get("shot_row", "{}")), "id": cam.get("shot_id", r["camera"])})
    return out


def _span(sc, f0, f1):
    fps = sc.render.fps
    return f"{L.tc(L.time_at(f0, fps))}-{L.tc(L.time_at(f1 + 1, fps))} (frames {f0}-{f1})"


def _figures(sc):
    return [o for o in sc.objects if o.name.startswith("FIG_") and o.get("figure")]


def _unoccluded(sc, cam_name, fig, frame):
    """A ray from the camera to the figure's head centre reaches the figure (or nothing sits in between)."""
    sc.frame_set(frame)
    cam = bpy.data.objects[cam_name]
    dg = L._dg()
    c, _top = L._head_points(fig.name, dg)
    origin = cam.matrix_world.translation
    ok, _loc, _n, _i, obj, _m = sc.ray_cast(dg, origin, (c - origin).normalized())
    if not ok:
        return True
    src = obj.original if hasattr(obj, "original") else obj
    while src is not None:
        if src.name == fig.name:
            return True
        src = src.parent
    return False


def _on_screen(sc, fig, frame, placed_only=False):
    """In frame at this frame and rendered; placed_only: in frame whether or not the guide shows it (a figures_off
    block, hidden from the render but still placed, still described)."""
    sc.frame_set(frame)
    c, _top = L._head_points(fig.name, L._dg())
    u, v, d = L._scr(sc, c)
    return d > 0 and 0 <= u <= 1 and 0 <= v <= 1 and (placed_only or not L._hidden(fig))


def _still(sc, fig, f0, f1, step=2):
    parts = [fig] + [p for p in fig.children_recursive]
    sc.frame_set(f0)
    ref = [p.matrix_world.copy() for p in parts]
    for f in range(f0, f1 + 1, step):
        sc.frame_set(f)
        for p, m in zip(parts, ref):
            w = p.matrix_world
            if (w.translation - m.translation).length > L.EVENT_MIN_M or \
                    math.degrees(w.to_quaternion().rotation_difference(m.to_quaternion()).angle) > L.EVENT_MIN_DEG:
                return False
    return True


def _camera_motion(sc, cam_name, f0, f1):
    sc.frame_set(f0)
    m0 = bpy.data.objects[cam_name].evaluated_get(L._dg()).matrix_world.copy()
    sc.frame_set(f1)
    m1 = bpy.data.objects[cam_name].evaluated_get(L._dg()).matrix_world.copy()
    travel = m1.translation - m0.translation
    turn = math.degrees(m1.to_quaternion().rotation_difference(m0.to_quaternion()).angle)
    if travel.length < L.STATIC_M and turn < L.STATIC_DEG:
        return "holds perfectly still"
    local = m0.to_3x3().transposed() @ travel  # camera axes at the shot's first frame: x right, y up, -z ahead
    words = []
    for value, pos, neg in ((-local.z, "in", "back"), (local.x, "right", "left"), (local.y, "up", "down")):
        if abs(value) >= max(0.25 * travel.length, 0.005):
            words.append(f"{pos if value > 0 else neg} {abs(value):.2f} m")
    turn_txt = f", turning {turn:.1f} deg" if turn >= 0.5 else ""
    return f"moves {', '.join(words) or f'{travel.length:.2f} m'}{turn_txt}, eased in and out"


def _light_sources(sc):
    srcs = [o for o in sc.objects if o.get("light_keyed")]
    return srcs + ([sc.world] if sc.world is not None and sc.world.get("light_keyed") else [])


def _light_spans(sc):
    """Spans where the keyed lights sit off their built level, below (a blackout) or above (a white flash):
    (f0, f1, {name: fraction})."""
    srcs = _light_sources(sc)
    if not srcs:
        return []
    spans, cur = [], None
    for f in range(sc.frame_start, sc.frame_end + 1):
        sc.frame_set(f)
        lv = {}
        for o in srcs:
            base = L.light_base(o)
            lv["WORLD" if isinstance(o, bpy.types.World) else o.name] = round(L._light_value(o) / base, 3) if base else 0.0
        key = tuple(sorted(lv.items()))
        if all(abs(v - 1.0) <= 0.001 for v in lv.values()):
            key = None
        if cur and cur[2] == key:
            cur[1] = f
        else:
            if cur and cur[2] is not None:
                spans.append(cur)
            cur = [f, f, key]
    if cur and cur[2] is not None:
        spans.append(cur)
    return [(a, b, dict(k)) for a, b, k in spans]


def _who(names):
    """Who a light event keys, in words: the world ambient, the lights and fixtures, or both."""
    world = "WORLD" in names
    rest = [n for n in names if n != "WORLD"]
    return "world and lights" if world and rest else ("world" if world else "lights")


def _light_text(sc, e):
    """The line for a light event, read off the keyed levels. A span keyed above the built level is a flash to white
    ("white tear: world and lights to white for 1 frame"), and the key that ends it is folded into that line (None).
    Blackouts, dimming and hand-written light events keep their registered text."""
    names = list(e["obj"])
    if e["kind"] != "light" or f": {', '.join(names)} " not in e["text"]:
        return e["text"]  # not light_event's own wording: written by hand for the prompt, kept as is
    objs = [L.light_target(n) for n in names]
    if any(o is None for o in objs):
        return e["text"]

    def levels(f):
        sc.frame_set(f)
        out = []
        for o in objs:
            base = L.light_base(o)
            out.append(L._light_value(o) / base if base else 0.0)
        return out

    label = re.sub(r"\s*\([^)]*\)\s*$", "", e["text"].split(":", 1)[0])
    if all(v > 1.001 for v in levels(e["frame"])):
        n, f = 0, e["frame"]
        while f <= sc.frame_end and all(v > 1.001 for v in levels(f)):
            n, f = n + 1, f + 1
        return f"{label}: {_who(names)} to white for {n} frame{'' if n == 1 else 's'}"
    if all(v > 1.001 for v in levels(e["frame"] - 1)) and all(abs(v - 1.0) <= 0.001 for v in levels(e["frame"])):
        return None  # the end of a flash: its line already gives the length
    return e["text"]


def _strobe_text(sc, g):
    """The artifact line for a strobe glitch (L.strobe_glitch), read off the keys frame by frame: which state renders
    (its parts' visibility) and the active camera's sideways jolt (lens shift_x, a fraction of the frame width)."""
    f0, f1 = g["frames"]
    names = {k: (g[k][0][4:] if g[k][0].startswith("FIG_") else g[k][0]) for k in ("before", "after")}
    cells, lock = [], f1 + 1
    for f in range(f0, f1 + 2):
        sc.frame_set(f)
        shows = [k for k in ("before", "after") if not L._hidden(bpy.data.objects[g[k][0]])]
        shift = sc.camera.data.shift_x if sc.camera else 0.0
        cell = f"f{f} {names[shows[0]] if len(shows) == 1 else '+'.join(names[k] for k in shows) or 'nothing'}"
        cells.append(cell + (f" jolted {shift:+.0%} of the frame width" if abs(shift) > 1e-6 else " centred"))
    return (f"{_span(sc, f0, f1)} strobe glitch ({f1 - f0 + 1} frames, then locked from frame {lock}): the picture jolts "
            f"sideways and strobes between {names['before']} and {names['after']} every frame, a cut effect keyed in the "
            f"scene (figure visibility swapped per frame, lens shifted sideways with the camera standing still), not a "
            f"render fault, a camera move or a missing frame. Frame by frame: {'; '.join(cells)}. From frame {lock} the "
            f"picture is clean and still on the identical framing.")


def _place(sc, lo, hi):
    """Where a body lying on the floor lies: 'at the foot of <becomes>' for the nearest set mass standing on the floor
    within 1 m (not the floor under it), else 'on the floor'."""
    c = (lo + hi) / 2.0
    best, dg = None, L._dg()
    for o in sc.objects:
        if o.type != "MESH" or not o.name.startswith("ENV_") or not o.get("becomes"):
            continue
        olo, ohi = B._world_box([o], dg)
        if olo.z > 0.05 or (olo.x <= c.x <= ohi.x and olo.y <= c.y <= ohi.y):
            continue  # not standing on the floor, or under the figure (the floor itself)
        gap = math.hypot(max(olo.x - c.x, 0.0, c.x - ohi.x), max(olo.y - c.y, 0.0, c.y - ohi.y))
        if gap <= 1.0 and (best is None or gap < best[0]):
            best = (gap, o["becomes"])
    return f"at the foot of {best[1]}" if best else "on the floor"


def _state(sc, fig, f):
    """(state, box) of a figure at frame f, read off the keys: None while hidden; 'airborne' when its lowest point is
    more than 0.10 m off the floor; 'lying' when on the floor with its body axis past 60 deg from upright; else
    'standing'."""
    sc.frame_set(f)
    if L._hidden(fig):
        return None, None
    parts = [p for p in B._meshes(fig.name) if not L._hidden(p)]
    if not parts:
        return None, None
    lo, hi = B._world_box(parts, L._dg())
    up = (fig.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    if lo.z > 0.10:
        return "airborne", (lo, hi)
    return ("lying" if up.z < 0.5 else "standing"), (lo, hi)


def _pose(sc, fig):
    """The cast table's Pose cell: 'seated on <seat>', or the figure's states over the frames it is shown, read off the
    keys: one word when it never changes ('standing'), else each span ('standing 0.000-4.208 s; airborne ...'); a
    lying span says where it lies ('lying at the foot of a marble pedestal ...')."""
    if fig.get("seated"):
        return f"seated on {fig.get('seated_on', 'a seat')}"
    fps, runs = sc.render.fps, []
    for f in range(sc.frame_start, sc.frame_end + 1):
        state, box = _state(sc, fig, f)
        if state is None:
            continue
        if runs and runs[-1][0] == state and runs[-1][2] == f - 1:
            runs[-1][2], runs[-1][3] = f, box
        else:
            runs.append([state, f, f, box])
    if not runs:
        return "not shown"
    words = []
    for state, f0, f1, (lo, hi) in runs:
        word = f"lying {_place(sc, lo, hi)}" if state == "lying" else state
        whole = len(runs) == 1 and f0 == sc.frame_start and f1 == sc.frame_end
        words.append(word if whole else f"{word} {L.time_at(f0, fps):.3f}-{L.time_at(f1 + 1, fps):.3f} s")
    return "; ".join(words)


def build(meta=None, scene=None):
    """Return the sheet as Markdown. meta (optional): version, guide, labeled, stills_dir, contact, engine,
    engine_warning, text_only [..], song, forced_problems [..]."""
    meta = meta or {}
    sc = scene or bpy.context.scene
    keep = sc.frame_current
    fps, w, h = sc.render.fps, sc.render.resolution_x, sc.render.resolution_y
    n = sc.frame_end - sc.frame_start + 1
    shots = _shots(sc)
    figs = _figures(sc)
    lines = [f"# {sc.get('blk_name', sc.name)} blockout hand-off{' ' + meta['version'] if meta.get('version') else ''}", ""]
    fmt = f"Format: {fps} fps, {w}x{h}, frames {sc.frame_start}..{sc.frame_end} ({n / fps:.3f} s)."
    if meta.get("guide"):
        fmt += f" Guide clip (the video reference, no audio): {meta['guide']}."
    if meta.get("labeled"):
        fmt += f" Director's copy (burnt-in shot and timecode{', with the song' if meta.get('song') else ''}): {meta['labeled']}."
    if meta.get("stills_dir"):
        fmt += f" Stills (first, middle, last frame of every shot): {meta['stills_dir']}/, contact sheet {meta.get('contact', '')}."
    if meta.get("env"):
        fmt += (f" Environment pass (every figure and POV prop hidden; same cameras, timing and light): {meta['env']}, the "
                f"source frames for painted location refs and the fallback guide if figures copy badly.")
    fmt += f" Rendered lit with {meta.get('engine', sc.render.engine)}."
    lines += [fmt, ""]

    # colour legend
    lines += ["## Colour legend", "", "| Colour | Display | Element | Becomes (reference) |", "| --- | --- | --- | --- |"]
    for f in figs:
        rgb = tuple(f.get("colour_rgb", (0.5, 0.5, 0.5)))
        lines.append(f"| {f.get('colour_name', L.colour_name(rgb))} | {L.display_hex(rgb)} | {f.name} ({f['figure']}"
                     f"{', seated' if f.get('seated') else ''}) | {_slot(f.get('becomes', '') or f.get('features_text', ''))} |")
        if f.get("head_colour_rgb"):
            hc = tuple(f["head_colour_rgb"])
            lines.append(f"| {L.colour_name(hc)} | {L.display_hex(hc)} | {f.name}_head | {f.get('cast_name', f.name)}'s head and face |")
    pov = sorted({o for o in sc.objects if o.get("pov")}, key=lambda o: o.name)
    for o in pov:
        if not o.data.materials:
            continue
        c = _base_colour(o.data.materials[0])
        lines.append(f"| {L.colour_name(c)} | {L.display_hex(c)} | {o.name} | held by the POV character: {o.get('becomes', 'a prop')} |")
    groups = {}
    for o in sc.objects:
        if o.type != "MESH" or not o.data.materials or not o.name.startswith(("ENV_", "PRP_")) or o.get("pov"):
            continue
        c = _base_colour(o.data.materials[0])
        emit = o.get("emission_base")
        key = (L.display_hex(c), bool(emit))
        g = groups.setdefault(key, {"rgb": c, "names": [], "becomes": [], "emit": emit})
        g["names"].append(o.name)
        if o.get("becomes") and o["becomes"] not in g["becomes"]:
            g["becomes"].append(o["becomes"])
    if groups:
        lines += ["", "Set palette (near the real palette; light from the fixtures named emissive). Mapping to the prompt: these "
                  "colours feed the environment look only (the set's surfaces, materials and light colour); they never set "
                  "framing, layout or what stands where, which the clip owns.", "",
                  "| Colour | Display | Elements | Becomes |", "| --- | --- | --- | --- |"]
        for (hexv, emit), g in sorted(groups.items(), key=lambda kv: kv[1]["names"][0]):
            tag = f" (emissive, strength {g['emit']:g})" if emit else ""
            lines.append(f"| {L.colour_name(g['rgb'])}{tag} | {hexv} | {', '.join(sorted(g['names']))} | {'; '.join(g['becomes']) or 'set mass as placed'} |")

    # cut list
    lines += ["", "## Cut list (from B.cut_list())", "",
              "| Shot | Camera | Frames | Start | End | Duration | Lens | Size | Move | Cut in |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for s in shots:
        r = s["row"]
        lens = s["lens_mm"]
        lines.append(f"| {s['id']} | {s['camera']} | {s['frames'][0]}-{s['frames'][1]} | {s['start_s']:.3f} | {s['end_s']:.3f} | "
                     f"{s['duration_s']:.3f} s | {lens[0]:g}-{lens[1]:g} mm | {r.get('size', '')} | {r.get('move', '')} | {r.get('cut_in', '')} |")

    # cast
    cast = {c["figure"]: c for c in K.cast(sc)}
    lines += ["", "## Cast (from K.cast())", "", "| Figure | Style | Colour | Height | Pose | Features | Becomes |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for f in figs:
        c = cast.get(f.name, {})
        pose = _pose(sc, f)
        lines.append(f"| {f.name} | {c.get('style', f['figure'])} | {f.get('colour_name', '')} | {c.get('height_m', f['height']):.2f} m | {pose} | "
                     f"{f.get('features_text', '')} | {_slot(f.get('becomes', ''))} |")

    # entities
    blocked = [f"{f.name} = {_slot(f.get('becomes') or f.get('features_text') or f.name)}" for f in figs]
    blocked += [f"{o.name} = {o['becomes']}" for o in sorted(sc.objects, key=lambda o: o.name)
                if o.name.startswith(("ENV_", "PRP_", "LGT_")) and o.get("becomes") and not o.get("pov")]
    lines += ["", "## Entities", "", f"- Blocked as proxies: {'; '.join(blocked)}."]
    if pov:
        cams = sorted({o['pov'] for o in pov})
        held = [f"{o.name} = {o['becomes']}" if o.get("becomes") else o.name for o in pov]
        lines.append(f"- POV held prop in {', '.join(cams)}: {'; '.join(held)}, a block fixed to the camera. The POV character's "
                     f"hands and sleeves are not in the clip: the prompt describes them.")
    tonly = meta.get("text_only") or []
    lines.append(f"- Text only, not in the clip: {'; '.join(tonly) if tonly else 'nothing; nobody and nothing beyond the blocked cast and set'}.")

    # choices: calls the build made where the plan or the brief left room (blockout_lib.choice)
    made = L.choices()
    if made:
        lines += ["", "## Choices", ""] + [f"- {c}" for c in made]

    # artifacts
    lines += ["", "## Artifacts, with timecodes", ""]
    arts = []
    for f0, f1, lv in _light_spans(sc):
        fixtures = {k: v for k, v in lv.items() if k != "WORLD"}
        if fixtures and all(v <= 0.0 for v in fixtures.values()):
            amb = f"; ambient at {lv['WORLD']:.0%}" if "WORLD" in lv else ""
            arts.append(f"- {_span(sc, f0, f1)} near-black frames: a real blackout event in the scene ({', '.join(fixtures)} keyed "
                        f"off{amb}), not a gap for invented content, a fade, a cut or a missing frame.")
        elif lv and all(v > 1.0 for v in lv.values()):
            arts.append(f"- {_span(sc, f0, f1)} white flash: a real light event in the scene ({', '.join(lv)} keyed up "
                        f"{min(lv.values()):.0f}x or more), not a render fault, a fade or a missing frame.")
        else:
            arts.append(f"- {_span(sc, f0, f1)} light levels {', '.join(f'{k} {v:.0%}' for k, v in lv.items())}.")
    for g in L.strobe_glitches(sc):
        arts.append(f"- {_strobe_text(sc, g)}")
    cam_shot = {s["camera"]: s for s in shots}
    for c in sorted({o['pov'] for o in pov}):
        s = cam_shot.get(c)
        if s:
            arts.append(f"- {_span(sc, *s['frames'])} a block at the bottom of frame: the prop the POV character holds, not a "
                        f"second object in the scene; their hands are not in the clip.")
    if meta.get("engine_warning"):
        arts.append(f"- Engine: {meta['engine_warning']}.")
    for p in meta.get("forced_problems") or []:
        arts.append(f"- Audit problem carried by --force: {p}.")
    for p in meta.get("accepted") or []:
        arts.append(f"- Accepted deviation (director): {p}.")
    lines += arts or ["- None: no black frames, grids or tracking aids."]

    # events: every registered event, as the prompt's Events read them
    ev = L.events()
    lines += ["", "## Events (with timecodes)", "", "| Frames | Time | Kind | Event |", "| --- | --- | --- | --- |"]
    for e in ev:
        text = _light_text(sc, e)
        if text is None:
            continue
        end = e["end"] if e["end"] is not None else e["frame"]
        frames = f"{e['frame']}" if end == e["frame"] else f"{e['frame']}-{end}"
        span = L.tc(L.time_at(e["frame"], fps)) if end == e["frame"] else f"{L.tc(L.time_at(e['frame'], fps))}-{L.tc(L.time_at(end + 1, fps))}"
        lines.append(f"| {frames} | {span} | {e['kind']} | {text} |")
    if not ev:
        lines.append("| - | - | - | no registered events |")

    # performance: how the bodies move, in words; never keyed (rule 2), the prompt's input for the action
    perf = L.performances()
    if perf:
        lines += ["", "## Performance (text only, not in the clip)", "",
                  "Nothing below is keyed: the clip only places the figures. The prompt writes these in words and the video "
                  "model performs them.", "", "| Frames | Time | Who | Performance |", "| --- | --- | --- | --- |"]
        for p in perf:
            span = f"{L.tc(L.time_at(p['frame'], fps))}-{L.tc(L.time_at(p['end'] + 1, fps))}"
            who = ", ".join(n[4:] if n.startswith("FIG_") else n for n in p["who"]) or "-"
            lines.append(f"| {p['frame']}-{p['end']} | {span} | {who} | {p['text']} |")

    # conceit: the plan's tag per shot and the Performance line that carries it (the prompt lint reads this table)
    con = L.conceit()
    if con:
        key = con["key"]
        lines += ["", f"## Conceit ({key})", "",
                  f"The scene's one idea, tagged `[{key}: ...]` on the beats, the plan's intent cells and the Performance "
                  "lines. The prompt's Action phase for each shot below states the tagged move as visible action; the lint "
                  "checks it against the Performance cell.", "", "| Shot | Plan tag | Performance |", "| --- | --- | --- |"]
        for s in shots:
            tag = con["shots"].get(s["id"])
            if not tag:
                continue
            f0, f1 = s["frames"]
            carried = [p["text"] for p in L.conceit_performance({"start": f0, "end": f1}, key)]
            lines.append(f"| {s['id']} | {tag} | {' / '.join(carried) if carried else '-'} |")

    # motion states
    # figures in the clip: which blocks the guide shows per shot, and which are hidden (placed by the prompt in words)
    off = L.figures_off()
    if off:
        lines += ["", "## Figures in the clip", "",
                  "The director's staging rule (2026-11-08): a block stays in the guide only where its place in frame must "
                  "hold (a match cut, a hit, an over-the-shoulder, a ledge). A hidden figure keeps its keys: the Motion "
                  "states below still say where it is and goes, and the prompt places it in words (its place in frame, "
                  "its height, its size) for that shot.", "", "| Shot | Shown in the guide | Hidden (placed by the prompt) |",
                  "| --- | --- | --- |"]
        for s in shots:
            f0, f1 = s["frames"]
            hidden = off.get(s["id"], [])
            shown = [f.name[4:] for f in figs if f.name not in hidden and _on_screen(sc, f, (f0 + f1) // 2)
                     and _unoccluded(sc, s["camera"], f, (f0 + f1) // 2)]
            if hidden or shown:
                lines.append(f"| {s['id']} | {', '.join(shown) or '-'} | {', '.join(n[4:] for n in hidden) or '-'} |")

    lines += ["", "## Motion states", ""]
    for s in shots:
        f0, f1 = s["frames"]
        lines.append(f"- {s['id']} camera ({_span(sc, f0, f1)}): {_camera_motion(sc, s['camera'], f0, f1)}.")
        for f in figs:
            if not _on_screen(sc, f, (f0 + f1) // 2, placed_only=f.name in off.get(s["id"], ())):
                continue
            if _still(sc, f, f0, f1):
                sc.frame_set((f0 + f1) // 2)
                lying = (f.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized().z < 0.5  # body axis past 60 deg
                word = "sits" if f.get("seated") else ("lies" if lying else "stands")
                acts = [p for p in perf if p["frame"] <= f1 and p["end"] >= f0
                        and any(f.name in (n, f"FIG_{n}") for n in p["who"])]
                how = "in place, performing as the Performance lines say" if acts else "perfectly still"
                lines.append(f"- {s['id']} {f.name}: {word} {how}.")
            else:
                mine = [e for e in ev if e["kind"] == "motion" and any(o.startswith(f.name) for o in e["obj"]) and f0 <= e["frame"] <= f1]
                for e in mine:
                    end = e["end"] if e["end"] is not None else e["frame"]
                    lines.append(f"- {s['id']} {f.name}: {_span(sc, e['frame'], end)} {e['text']}.")
                if not mine:
                    lines.append(f"- {s['id']} {f.name}: moves (no registered event names the move).")
    lights = {}
    for e in ev:
        text = _light_text(sc, e) if e["kind"] == "light" else None
        if text:
            lights.setdefault(e["frame"], []).append(text)
    for f in sorted(lights):
        lines.append(f"- {L.tc(L.time_at(f, fps))} (frame {f}): {'; '.join(lights[f])}.")

    strobe = ["A strobe glitch in the clip is the cut itself, a story event: the sideways jolt and the alternating figures "
              "belong to those frames only; from its lock frame on the picture is clean and stable, and no shake, tear or "
              "flicker carries past it."] if L.strobe_glitches(sc) else []
    for g in L.strobe_glitches(sc):
        f0, f1 = g["frames"]
        lines.append(f"- {L.tc(L.time_at(f0, fps))}-{L.tc(L.time_at(f1 + 1, fps))} (frames {f0}-{f1}, locked from {f1 + 1}): "
                     f"strobe glitch, the camera standing still; see Artifacts for the frame-by-frame states.")
    lines += ["", "## Tie-breaks", ""] + [f"- {t}" for t in TIE_BREAKS + strobe] + [""]
    sc.frame_set(keep)
    return "\n".join(lines)


def _cli():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(prog="handoff_sheet.py")
    ap.add_argument("--out", required=True)
    ap.add_argument("--guide")
    ap.add_argument("--text-only", nargs="*", default=[])
    a = ap.parse_args(argv)
    Path(a.out).write_text(build({"guide": a.guide, "text_only": a.text_only}), encoding="utf-8")
    print(f"HANDOFF {a.out}")


if __name__ == "__main__":
    _cli()
