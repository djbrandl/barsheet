"""Smoke scene hooks for blockout_run.py (the worked example of the hook structure).

6 s, two shots, quick track (shots.md). Two passengers sit on a blue bench in a small cream car under one emissive
ceiling strip. Both are plain blocks (rule 4): the clip places them and keys the light; how they move is text.
  sh010 (0-3 s) medium HOLD on both. The strip and its key light black out from 1.5 s to 2.0 s and return (keyed).
        At 2.5 s the commuter (A, yellow) turns her head from the window to the lens (a performance line, not keyed).
  sh020 (3-6 s) cu on the old woman (B, maroon block, grey head) from the viewer's seat, the player the viewer
        holds as one block at the bottom of frame (no hands: those belong to the prompt). From 4.0 s to 5.0 s she
        reaches toward the lens (a performance line); the camera pulls back from the reach (keyed).
Light changes are keyed and registered by light_event; performance is registered with L.performance and never keyed.
"""
import bpy

TALLEST_SH010 = "A"  # visible height is a multiple of the tallest subject's height (plan vocabulary)


def build_set(ctx):
    ctx.L.build_set(ctx.set, ctx.coll)


def build_cast(ctx):
    L = ctx.L
    for name, spec in ctx.cast.items():
        m = L.mark(ctx.set, name)
        ctx.figs[name] = L.figure_for(name, spec, seated_on=m["seated_on"], location=m["location"], facing_deg=m["facing_deg"],
                                      coll=ctx.coll["fig"])  # default style: block


def shot_sh010(ctx, shot):
    L = ctx.L
    a = ctx.figs["A"]
    aim = (0.0, 1.2, 1.0)  # between the two, chest height: waist-up two-shot
    pos = L.previs_camera(shot)[0] if L.previs_camera(shot) else L.position_for(shot, aim, ctx.cast[TALLEST_SH010]["height_m"])
    L.shot_camera(shot, pos, aim, coll=ctx.coll["cam"])

    # the car goes black for half a second: strip and key light off together, the room's ambient down to a trace
    L.light_event(["ENV_ceiling_strip", "LGT_key"], [(1, 1.0), (ctx.F(1.5), 0.0), (ctx.F(2.0), 1.0)], label="blackout")
    L.light_event("WORLD", [(1, 1.0), (ctx.F(1.5), 0.1), (ctx.F(2.0), 1.0)], label="blackout ambient")

    # performance, not keyed: the prompt carries it
    L.performance(ctx.F(2.5), ctx.F(2.5) + 9, "the commuter turns her head from the window to look straight into the lens", who=a)


def shot_sh020(ctx, shot):
    L = ctx.L
    b = ctx.figs["B"]
    root = bpy.data.objects[b]
    aim = (root.location.x, root.location.y, 1.19)  # her face, chin to crown with a little air
    pos = L.previs_camera(shot)[0] if L.previs_camera(shot) else L.position_for(shot, aim, ctx.cast["B"]["height_m"])
    back = (pos[0], pos[1] - 0.15, pos[2])  # the viewer leans back from the reach
    L.shot_camera(shot, pos, aim, end_position=back, coll=ctx.coll["cam"])
    L.pov_prop(f"CAM_{shot['id']}", (shot["start"], shot["end"]),
               {"name": "PRP_pov_player", "size": [0.13, 0.035, 0.09], "colour": [0.55, 0.56, 0.58],
                "becomes": "a silver cassette player"}, coll=ctx.coll["prp"])

    # performance, not keyed: her reach stops short of the lens
    L.performance(ctx.F(4.0), ctx.F(5.0), "the old woman raises her right arm from her lap and reaches toward the lens, elbow "
                  "still bent; her hand stops short of the lens", who=b)


def qc(ctx):
    a, b = ctx.figs["A"], ctx.figs["B"]
    pov = [o.name for o in bpy.data.objects if o.get("pov")]
    return {
        "subjects": {"sh010": [a, b], "sh020": [b]},
        "heroes": [a, b],
        "others": pov,  # the held player stays clear of her block
        "sides": [(a, b, ["sh010"])],
        "ground": [],  # both seated: blocks on the seat, not audited as walkers
        "text_only": ["the rest of the train beyond the dark windows", "the train's sound and the music"],
    }
