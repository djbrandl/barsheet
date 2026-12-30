"""barsheet's part of the 3D canvas (scripts/blockout/core/barsheet.js): what a scene may hold and how it follows the ledger's shots.
Run in Node, as the canvas's own server runs it."""
from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from made_glb import glb

CANVAS = Path(__file__).resolve().parents[1] / "scripts/blockout"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node is not on this PC")

HEAD = """
import { check, fit, gridOf, tame } from '%s/core/barsheet.js';
import { applyOps, createDoc, migrate, shotList } from '%s/core/doc.js';
import { sampleObject, fovToLens } from '%s/core/curves.js';
const shot = (id, frames, lens) => ({ id, name: id, frames, lens });
const facts = (shots, more = {}) => ({ width: 1280, height: 720, fps: 24, shots, song: null, grid: null, ...more });
const ops = (doc, ...o) => { const n = applyOps(doc, o).doc; check(doc, n); return n; };
const refused = (doc, ...o) => { try { ops(doc, ...o); return null; } catch (e) { return e.message; } };
const x = (doc, id, t) => +sampleObject(doc.objects.find((o) => o.id === id), { duration: Math.max(1, t), speed: 'linear' }, t).position[0].toFixed(2);
const spans = (doc) => shotList(doc).map((s) => [s.id, s.timeline.start || 0, s.timeline.duration]);
const AB = facts([shot('S01_A', 48, 35), shot('S01_B', 72)]);
// Hero walks 0 -> 4 m through the first shot, stands, then 4 -> 10 m in the last second of the second
const begun = () => ops(fit(tame(createDoc()), AB), { op: 'add', type: 'person', name: 'Hero' }, { op: 'anim.key', id: 'hero', t: 0, position: [0, 0, 0], ease: 'linear', shot: 's01-a' },
  { op: 'anim.key', id: 'hero', t: 2, position: [4, 0, 0], ease: 'linear', shot: 's01-a' }, { op: 'anim.key', id: 'hero', t: 2, position: [4, 0, 0], ease: 'linear', shot: 's01-b' },
  { op: 'anim.key', id: 'hero', t: 3, position: [10, 0, 0], ease: 'linear', shot: 's01-b' });
""".replace("%s", CANVAS.as_uri())


def run(body: str):
    done = subprocess.run([NODE, "--input-type=module", "-"], input=HEAD + body, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def say(expr: str, before: str = ""):
    return run(f"{before}\nconsole.log(JSON.stringify({expr}));")


def test_a_new_scene_has_the_ledgers_shots_in_order_with_one_framing_each():
    got = say("{ spans: spans(d), ids: d.controls.barsheet.ids, keys: shotList(d).map((s) => s.timeline.keys.length), lens: fovToLens(shotList(d)[0].timeline.keys[0].fov), people: d.env.people }",
              "const d = fit(tame(createDoc()), AB);")
    assert got["spans"] == [["s01-a", 0, 2], ["s01-b", 2, 3]] and got["ids"] == {"s01-a": "S01_A", "s01-b": "S01_B"}
    assert got["keys"] == [1, 1] and round(got["lens"], 1) == 35 and got["people"] == "low"


def test_a_lens_frames_as_blenders_does():
    # 36 mm wide: a 36 mm lens sees as much across as it is far, whatever the frame's shape
    got = say("[[1280, 720], [720, 1280]].map(([width, height]) => { const d = fit(tame(createDoc()), { ...AB, width, height, shots: [shot('a', 24, 36)] });"
              " return 2 * Math.tan(d.timeline.keys[0].fov * Math.PI / 360) * width / height; })")
    assert [round(x, 2) for x in got] == [1, 1]


def test_a_longer_shot_takes_its_camera_and_what_moves_along():
    got = say("{ spans: spans(e), at: [2, 4, 6, 7].map((t) => x(e, 'hero', t)), key: shotList(e)[0].timeline.keys.at(-1).t }",
              "let d = begun(); d = ops(d, { op: 'key.add', t: 2, position: [1, 1, 1], target: [0, 0, 0], shot: 's01-a' });"
              "const e = fit(d, facts([shot('S01_A', 96), shot('S01_B', 72)]));")
    assert got == {"spans": [["s01-a", 0, 4], ["s01-b", 4, 3]], "at": [2, 4, 4, 10], "key": 4}


def test_shots_that_change_places_take_what_happens_in_them():
    got = say("{ spans: spans(e), b: [0, 2, 2.99].map((t) => x(e, 'hero', t)), a: [3, 4, 5].map((t) => x(e, 'hero', t)), back: [0, 1, 2, 4, 5].map((t) => x(f, 'hero', t)) }",
              "const e = fit(begun(), facts([AB.shots[1], AB.shots[0]])), f = fit(e, AB);")
    assert got["spans"] == [["s01-b", 0, 3], ["s01-a", 3, 2]]
    assert got["b"][:2] == [4, 4] and got["b"][2] > 9.8 and got["a"] == [0, 2, 4]
    assert got["back"] == [0, 2, 4, 4, 10]


def test_a_shot_that_is_gone_has_its_camera_and_moves_again_when_it_is_back():
    got = say("{ gone: [spans(e), x(e, 'hero', 0), x(e, 'hero', 3)], back: [0, 1, 2, 4, 5].map((t) => x(f, 'hero', t)), key: shotList(f)[0].timeline.keys[0].position, parked: Object.keys(f.controls.barsheet.parked) }",
              "let d = begun(); d = ops(d, { op: 'key.add', t: 0, position: [9, 9, 9], target: [0, 0, 0], shot: 's01-a' });"
              "const e = fit(d, facts([AB.shots[1]])), f = fit(e, AB);")
    assert got["gone"] == [[["s01-b", 0, 3]], 4, 10]
    assert got["back"] == [0, 2, 4, 4, 10] and got["key"] == [9, 9, 9] and got["parked"] == []


def test_a_shot_put_between_two_holds_where_everything_stood():
    got = say("[1, 2, 3, 4, 6, 7].map((t) => x(e, 'hero', t))", "const e = fit(begun(), facts([AB.shots[0], shot('new', 48), AB.shots[1]]));")
    assert got == [2, 4, 4, 4, 4, 10]


def test_laying_the_same_shots_again_changes_nothing():
    assert say("[JSON.stringify(fit(d, AB)) === JSON.stringify(d), JSON.stringify(fit(e, S)) === JSON.stringify(e)]",
               "const d = begun(), S = facts([AB.shots[1], AB.shots[0]]), e = fit(d, S);") == [True, True]


def test_a_scene_file_is_read_back_as_it_was_written():
    assert say("JSON.stringify(migrate(JSON.parse(JSON.stringify(d)))) === JSON.stringify(migrate(d)) && spans(migrate(d)).length === 2", "const d = begun();") is True


def test_figures_stay_blocks():
    got = say("[refused(d, { op: 'update', id: 'hero', pose: 'sit' }), refused(d, { op: 'update', id: 'hero', joints: { kneeL: 40 } }), refused(d, { op: 'update', id: 'hero', detail: 'high' }),"
              " refused(d, { op: 'env', people: 'high' }), refused(d, { op: 'add', type: 'person', pose: 'walk' }), refused(d, { op: 'update', id: 'hero', pose: 'stand', h: 2 })]",
              "const d = begun();")
    assert all("blocks" in x for x in got[:5]) and got[5] is None


def test_an_opened_file_with_a_posed_figure_has_a_block():
    got = say("t.objects[0].params", "const { doc } = applyOps(createDoc(), [{ op: 'add', type: 'person', pose: 'sit', joints: { kneeL: 40 }, detail: 'high' }]); const t = tame(doc);")
    assert (got["pose"], got["joints"], got["detail"]) == ("stand", None, None)


def test_a_song_is_heard_from_where_barsheet_starts_it_and_as_loud_until_it_says_otherwise():
    got = say("[a, b, c].map((d) => [d.audio.offset, d.audio.in ?? 0, d.audio.volume, d.audio.muted])",
              "const song = (more) => ({ ...AB, song: { file: 'song-a.mp3', name: 'A', offset: -5, in: 10, volume: 1, muted: false, ...more } });"
              " const a = fit(tame(createDoc()), song()), b = fit(ops(a, { op: 'audio', volume: 0.5 }), song({ offset: 0, in: 0 })), c = fit(b, song({ volume: 0.8, muted: true }));")
    assert got == [[-5, 10, 1, False], [0, 0, 0.5, False], [-5, 10, 0.8, True]]


def test_the_shots_and_the_song_are_changed_in_barsheet_only():
    got = say("[refused(d, { op: 'shot.add' }), refused(d, { op: 'shot.remove' }), refused(d, { op: 'shot.move', to: 2 }), refused(d, { op: 'timeline', duration: 9 }), refused(d, { op: 'timeline', fps: 30 }),"
              " refused(d, { op: 'meta', width: 640 }), refused(d, { op: 'audio', offset: 3 }), refused(d, { op: 'load', doc: createDoc() }), refused(d, { op: 'controls.set', key: 'barsheet', value: 1 }),"
              " refused(d, { op: 'key.add', t: 7 }), refused(d, { op: 'shot.use', id: 's01-b' }), refused(d, { op: 'audio', muted: true })]",
              "const d = fit(begun(), { ...AB, song: { file: 'a.mp3', name: 'A', offset: 0, volume: 1, muted: false } });")
    assert all(x for x in got[:10]) and "past the end of the shot" in got[3] + got[9] and got[10:] == [None, None]


def test_the_films_own_beats_are_counted_from_the_start_of_the_scene():
    # 60 bpm in three, a song that has played 1.5 s before the scene begins: the scene's first beat lies 1.5 s into the file
    got = say("gridOf(d, 10)", "const d = fit(tame(createDoc()), { ...AB, song: { file: 'a.mp3', name: 'A', offset: -1.5, volume: 1, muted: false }, grid: { bpm: 60, beats: 3 } });")
    assert got["times"][:3] == [0.5, 1.5, 2.5] and got["bar"] == 1 and got["beats"] == 3


def test_the_people_of_the_ledger_get_their_height_and_a_colour_of_their_own():
    got = run("const out = (v) => console.log(JSON.stringify(v));" + """
      const cast = (...c) => fit(tame(createDoc()), facts([shot('a', 24)], { cast: c })).controls.barsheet.cast;
      out({ heights: ["6'3\\"", '6 ft', '1,85 m', '185 cm', 'towering', null, '2 m'].map((height) => cast({ name: 'X', height })[0].height),
            colours: cast({ name: 'A', colour: 'a dark red coat' }, { name: 'B' }, { name: 'C', colour: '#102030' }, { name: 'D' }).map((c) => c.colour) });
    """)
    assert got["heights"] == [1.91, 1.83, 1.85, 1.85, None, None, 2]
    assert got["colours"] == ["#e73f3f", "#3f76ed", "#102030", "#3fcb61"]  # nobody has the colour of another


def test_the_papers_of_an_export_count_every_frame_once_and_name_things_as_the_ledger_does():
    got = run("const out = (v) => console.log(JSON.stringify(v));" + """
      const { papers } = await import('%s/core/barsheet.js');
      const doc = ops(begun(), { op: 'add', type: 'box', name: 'The Bar', note: 'a long oak bar' });
      out(papers(doc, 'v003'));
    """ % CANVAS.as_uri())
    cut = got["cutlist"]
    assert [(s["id"], s["frames"]) for s in cut["shots"]] == [("S01_A", [1, 48]), ("S01_B", [49, 120])]
    assert cut["frames"] == [1, 120] and cut["guide"] == "guide_v003.mp4" and cut["shots"][0]["lens_mm"] == [35, 35]
    assert "The Bar: a long oak bar" in got["sheet"] and "Hero" in got["sheet"] and "| S01_B | CAM_S01_B | 49-120 |" in got["sheet"]


# ----------------------------------------------------------------------------- 3D models of the library
# M: a scene that may have a car and a vase (r3), a box in it called Crate; one(d, id): what stands there
MODELS = """
const { sizedModel, modelsOf, modelOf, boxOf, centreOf, objectHeight } = await import('%s/core/doc.js'), { papers } = await import('%s/core/barsheet.js');
const CAR = { file: 'r012.glb', name: 'Car', v: 'aa', w: 1.8, h: 1.5, d: 4.2 }, VASE = { file: 'r3.glb', name: 'Vase', v: 'bb', w: 0.2, h: 0.4, d: 0.2 };
const lib = (...models) => ({ ...AB, models }), LIB = lib(CAR, VASE), one = (d, id) => d.objects.find((o) => o.id === id) || null, size = (o) => [o.params.w, o.params.h, o.params.d];
const M = ops(fit(begun(), LIB), { op: 'add', type: 'box', name: 'Crate', w: 2, h: 3, d: 2.1, position: [5, 0, 1], rotation: [0, 30, 0], color: '#112233', note: 'old', scale: [2, 1, 1] });
""".replace("%s", CANVAS.as_uri())


def test_a_model_is_put_in_with_its_name_and_its_own_size_or_as_large_as_is_said():
    got = say("""[one(ops(M, { op: 'add', type: 'model', file: 'r012.glb', position: [1, 0, 2] }), 'car'),
      ...[{ h: 3 }, { w: 1.8, h: 0.75, d: 9 }, { w: 0, d: 2.1 }, { size: [0.9] }].map((x) => size(one(ops(M, { op: 'add', type: 'model', file: 'r012.glb', name: 'X', ...x }), 'x'))),
      ops(M, { op: 'add', type: 'model', file: 'r012.glb' }, { op: 'add', type: 'model', file: 'r012.glb', name: 'Taxi' }, { op: 'add', type: 'model', file: 'r012.glb' }).objects.slice(-3).map((o) => [o.id, o.name])]""", MODELS)
    assert got[0] == {"id": "car", "name": "Car", "type": "model", "params": {"file": "r012.glb", "w": 1.8, "h": 1.5, "d": 4.2}, "position": [1, 0, 2], "rotation": [0, 0, 0], "scale": [1, 1, 1], "color": "#d8d4cc"}
    assert got[1:5] == [[3.6, 3, 8.4], [0.9, 0.75, 2.1], [0.9, 0.75, 2.1], [0.9, 0.75, 2.1]] and got[5] == [["car", "Car"], ["taxi", "Taxi"], ["car-2", "Car"]]


def test_a_file_drawn_in_centimetres_or_millimetres_gets_its_size_and_a_large_or_small_one_stays_as_it_is():
    got = say("[[180, 150, 420], [1800, 1500, 4200], [18000, 15000, 42000], [0.0018, 0.0015, 0.0042], [60, 6, 1], [0.05, 0.01, 0], [61, 0, 6.1]].map(([w, h, d]) => size(one(ops(fit(M, lib({ ...CAR, w, h, d })), { op: 'add', type: 'model', file: 'r012.glb' }), 'car')))", MODELS)
    assert got == [[1.8, 1.5, 4.2], [1.8, 1.5, 4.2], [0.429, 0.357, 1], [0.429, 0.357, 1], [60, 6, 1], [0.05, 0.01, 0], [0.61, 0, 0.061]]


def test_the_largest_size_inside_a_box_is_not_limited_by_a_side_that_is_not_there():
    got = say("[{ w: 1.8, h: 1.5, d: 2.1 }, { h: 3 }, { w: 0, h: 3, d: null }, {}, { h: 0.0001 }].map((b) => size({ params: sizedModel(CAR, b) }))", MODELS)
    assert got == [[0.9, 0.75, 2.1], [3.6, 3, 8.4], [3.6, 3, 8.4], [1.8, 1.5, 4.2], [0.001, 0.001, 0.001]]


def test_a_block_becomes_a_model_in_the_box_it_filled_and_a_box_again():
    was, now, vase, back = say("""(() => { let d = ops(M, { op: 'anim.move', id: 'crate', shot: 's01-a', to: [6, 0, 1] }), out = [one(d, 'crate')];
      for (const x of [{ type: 'model', file: 'r012.glb' }, { type: 'model', file: 'r3.glb' }, { type: 'box' }]) { d = ops(d, { op: 'update', id: 'crate', ...x }); out.push(one(d, 'crate')); } return out; })()""", MODELS)
    assert now["params"] == {"file": "r012.glb", "w": 0.9, "h": 0.75, "d": 2.1} and vase["params"] == {"file": "r3.glb", "w": 0.375, "h": 0.75, "d": 0.375}
    assert back["params"] == {"w": 0.375, "h": 0.75, "d": 0.375} and [now["type"], vase["type"], back["type"]] == ["model", "model", "box"]
    rest = lambda o: {k: v for k, v in o.items() if k not in ("type", "params", "scale", "anim")} | {"anim": [k["position"] for k in o["anim"]]}  # noqa: E731
    assert rest(was) == rest(now) == rest(vase) == rest(back) and len(was["anim"]) == 2 and was["note"] == "old"
    assert was["scale"] == [2, 1, 1] and now["scale"] == vase["scale"] == back["scale"] == [1, 1, 1] and {tuple(k["scale"]) for k in now["anim"]} == {(1, 1, 1)}


def test_a_model_keeps_its_proportions_however_its_block_or_it_is_scaled():
    fits, path, one_side, back, on_path, new = say("""(() => {
      const box = { op: 'add', type: 'box', name: 'B', w: 1, h: 1, d: 1, scale: [4, 1, 1] }, car = { op: 'update', id: 'b', type: 'model', file: 'r012.glb' }, key = (scale) => ({ op: 'anim.move', id: 'b', shot: 's01-a', by: [1, 0, 0], scale });
      const d = ops(M, box, car), moved = ops(M, box, key([8, 3, 1]), car);
      return [one(d, 'b'), one(moved, 'b').anim.map((k) => k.scale), one(ops(d, { op: 'update', id: 'b', scale: [1, 3, 1] }), 'b').scale, one(ops(d, { op: 'update', id: 'b', scale: [3, 3, 3] }, { op: 'update', id: 'b', scale: [3, 3, 0.5] }), 'b').scale,
        one(ops(d, key([1, 1, 2])), 'b').anim.map((k) => k.scale), one(ops(M, { op: 'add', type: 'model', file: 'r012.glb', name: 'N', scale: [1, 2, 1] }), 'n').scale]; })()""", MODELS)
    # 4 x 1 x 1 m holds a car of 1.8 x 1.5 x 4.2 at 1 / 4.2 of its size
    assert fits["scale"] == [1, 1, 1] and [round(fits["params"][k], 2) for k in "whd"] == [0.43, 0.36, 1]
    assert path == [[1, 1, 1], [1, 1, 1]]  # twice as wide, three times as high, no deeper: it stays inside
    assert one_side == [3, 3, 3] and back == [0.5, 0.5, 0.5] and on_path == [[1, 1, 1], [2, 2, 2]] and new == [2, 2, 2]


def test_a_flat_model_is_not_given_a_height():
    flat = "ops(fit(M, lib({ ...CAR, h: 0 })), { op: 'add', type: 'model', file: 'r012.glb' })"
    said, wide = say("[(() => { try { ops(flat, { op: 'update', id: 'car', h: 3 }); } catch (e) { return e.message; } })(), size(one(ops(flat, { op: 'update', id: 'car', w: 3.6, h: 3 }), 'car'))]", MODELS + f"const flat = {flat};")
    assert "This 3D model is flat" in said and wide == [3.6, 0, 8.4]


def test_every_shape_gives_a_model_the_box_it_fills():
    # a cube of 1 m says in its one size the shortest side of the box that limits it
    got = say("""[{ type: 'sphere', r: 1 }, { type: 'cylinder', r: 1, h: 9 }, { type: 'cylinder', r: 0.5, h: 9, rTop: 2 }, { type: 'torus', r: 1, tube: 0.25 }, { type: 'plane', w: 4, d: 3 },
      { type: 'extrude', pts: [[0, 0], [2, 0], [2, 5]], d: 7 }, { type: 'lathe', pts: [[0, 0], [1.5, 1], [0, 8]] }, { type: 'tube', pts: [[0, 0, 0], [0, 4, 0]], r: 0.5 },
      { type: 'loft', sections: [{ z: -4, w: 3, h: 6 }, { z: 4, w: 1, h: 9 }] }, { type: 'loft', sections: [-4, 4].map((z) => ({ z, pts: [[1, 0], [4.5, 0], [4.5, 6]] })) }]
      .map((x) => one(ops(fit(M, lib({ ...CAR, w: 1, h: 1, d: 1 })), { op: 'add', name: 'A', ...x }, { op: 'update', id: 'a', type: 'model', file: 'r012.glb' }), 'a').params.h)""", MODELS)
    assert got == [2, 2, 4, 0.5, 3, 2, 3, 1, 3, 3.5]


def test_the_size_of_a_model_is_changed_in_proportion():
    got = say("""(() => { const d = ops(M, { op: 'add', type: 'model', file: 'r012.glb' }); return [...[{ h: 3 }, { w: 1.8, h: 0.75, d: 4.2 }, { color: '#ff0000' }, { type: 'model', h: 3 }].map((x) => size(one(ops(d, { op: 'update', id: 'car', ...x }), 'car'))),
      ...[{ h: 0 }, { h: -1 }, { h: 'tall' }, { offset: 1 }].map((x) => refused(d, { op: 'update', id: 'car', ...x }))]; })()""", MODELS)
    assert got[:4] == [[3.6, 3, 8.4], [0.9, 0.75, 2.1], [1.8, 1.5, 4.2], [3.6, 3, 8.4]] and "above 0" in got[4] and "above 0" in got[5] and "must be a number" in got[6] and 'no field or param "offset"' in got[7]


def test_nobody_becomes_a_model_and_a_file_that_is_not_in_the_library_is_not_put_in():
    got = say("""[refused(M, { op: 'update', id: 'hero', type: 'model', file: 'r012.glb' }), refused(M, { op: 'add', type: 'model', file: 'r012.glb', note: 'cast:Hero' }),
      ...['x.glb', '../r012.glb', null, 5, undefined].map((file) => refused(M, { op: 'add', type: 'model', file })), refused(M, { op: 'update', id: 'crate', type: 'model', file: 'x.glb' }), refused(M, { op: 'update', id: 'crate', type: 'model' }),
      refused(M, { op: 'controls.set', key: 'barsheet', value: { ...M.controls.barsheet, models: [] } })]""", MODELS)
    assert all("Figures are blocks" in x for x in got[:2]) and got[2:9] == ["There is no such 3D model in the library."] * 7 and "barsheet's" in got[9]


def test_a_model_whose_file_is_gone_stays_and_can_be_moved_sized_and_taken_out():
    got = say("""(() => { const d = fit(ops(M, { op: 'add', type: 'model', file: 'r012.glb' }), AB), e = tame(migrate(JSON.parse(JSON.stringify(d))));
      const n = ops(e, { op: 'update', id: 'car', move: [1, 0, 0], color: '#ff0000', h: 3 }, { op: 'duplicate', id: 'car' });
      return [modelsOf(e), JSON.stringify(one(e, 'car')) === JSON.stringify(one(d, 'car')), one(n, 'car'), size(one(n, 'car-2')), one(ops(n, { op: 'remove', id: 'car' }), 'car'), refused(e, { op: 'add', type: 'model', file: 'r012.glb' }), refused(e, { op: 'update', id: 'car', type: 'box' })]; })()""", MODELS)
    assert got[:2] == [[], True] and size_of(got[2]) == [3.6, 3, 8.4] == got[3] and got[2]["position"] == [1, 0, 0] and got[4:] == [None, "There is no such 3D model in the library.", None]


def size_of(o: dict) -> list:
    return [o["params"][k] for k in "whd"]


def test_an_opened_file_keeps_its_models_and_drops_what_only_calls_itself_one():
    got = say("""(() => { const d = JSON.parse(JSON.stringify(ops(M, { op: 'add', type: 'model', file: 'r012.glb' }))), car = one(d, 'car');
      const odd = [{ file: null }, { file: '../a.glb' }, { file: 'a.exe' }, { w: 'wide' }, { w: 0, h: 0, d: 0 }, { h: -1 }, { h: null }].map((p, i) => ({ ...car, id: `odd${i}`, params: { ...car.params, ...p } }));
      return tame(migrate({ ...d, objects: [...d.objects, ...odd] })).objects.map((o) => o.id); })()""", MODELS)
    assert got == ["hero", "crate", "car"]


def test_a_scene_follows_a_file_that_was_replaced_and_leaves_a_size_that_was_chosen():
    got = say("""(() => { const d = ops(M, { op: 'add', type: 'model', file: 'r012.glb', h: 0.333 }, { op: 'add', type: 'model', file: 'r3.glb' }), long = fit(d, lib({ ...CAR, v: 'cc', w: 1, h: 1, d: 2 }, VASE));
      const larger = fit(d, lib({ ...CAR, v: 'cc', w: 3.6, h: 3, d: 8.4 }, VASE));
      return [modelsOf(M), JSON.stringify(fit(d, LIB)) === JSON.stringify(d), size(one(d, 'car')), size(one(long, 'car')), size(one(long, 'vase')), modelOf(long, 'r012.glb').v, size(one(larger, 'car')),
        Object.keys(modelsOf(fit(M, lib({ ...CAR, path: 'C:/x' })))[0])]; })()""", MODELS)
    assert [m["file"] for m in got[0]] == ["r012.glb", "r3.glb"] and got[1] is True
    assert got[2] == got[6] == [0.4, 0.333, 0.932] and got[3] == [0.466, 0.466, 0.932] and got[4] == [0.2, 0.4, 0.2] and got[5] == "cc" and got[7] == ["file", "name", "v", "w", "h", "d"]


def test_the_sheet_calls_a_model_by_its_name_and_colour_and_a_camera_finds_its_middle():
    sheet, middle, height = say("""(() => { const d = ops(M, { op: 'add', type: 'model', file: 'r012.glb', name: 'Getaway car', color: '#e73f3f', note: 'parked', position: [0, 0, -9] },
      { op: 'anim.move', id: 'getaway-car', shot: 's01-a', to: [0, 0, -5] }); return [papers(d, 'v001').sheet, centreOf(d, 'getaway-car', 0), objectHeight(one(d, 'getaway-car'))]; })()""", MODELS)
    assert "| red | #e73f3f | Getaway car: parked | 3D model |" in sheet and "Getaway car (parked) 0.00" in sheet and ".glb" not in sheet
    assert middle == [0, 0.75, -9] and height == 1.5


# what the canvas's server measures of a file
def measured(tmp_path, *files: bytes) -> list:
    for i, data in enumerate(files):
        (tmp_path / f"{i}.glb").write_bytes(data)
    return say(f"await Promise.all([...Array({len(files)})].map(async (_, i) => glbInfo(await readFile(new URL(`${{i}}.glb`, '{tmp_path.as_uri()}/')))))",
               f"const {{ glbInfo }} = await import('{CANVAS.as_uri()}/server/index.mjs'), {{ readFile }} = await import('node:fs/promises');")


def near(got, want) -> bool:
    return all(abs(a - b) < 1e-4 for x, y in zip(got, want, strict=True) for a, b in zip(x, y, strict=True))


def words(data: bytes, change) -> bytes:
    """A .glb with its JSON changed."""
    n = struct.unpack_from("<I", data, 12)[0]
    it = json.loads(data[20:20 + n])
    change(it)
    text = json.dumps(it).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + data[20 + n:]
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def test_a_file_is_measured_as_it_stands_at_rest(tmp_path):
    turned = lambda it: it["nodes"][0].update(rotation=[0, math.sin(math.pi / 8), 0, math.cos(math.pi / 8)])  # noqa: E731 45 degrees round y
    lines = lambda it: it["meshes"][0]["primitives"][0].update(mode=1)  # noqa: E731
    got = measured(tmp_path, glb((1.8, 1.5, 4.2)), glb((2, 1, 2), least=(5, -1, 0), scale=0.5), glb((1, 2, 3), moves=True, light=True), glb((1, 2, 3), outside="shape.bin"), words(glb((2, 1, 2)), turned), words(glb(), lines))
    boxes = [x["box"] for x in got]
    assert all(set(x) == {"box"} for x in got) and near(boxes[0], [[-0.9, 0, -2.1], [0.9, 1.5, 2.1]]) and near(boxes[1], [[2.5, -0.5, 0], [3.5, 0, 1]])
    assert near(boxes[2], [[-0.5, 0, -1.5], [0.5, 2, 1.5]]) and near(boxes[3], boxes[2]) and near(boxes[4], [[-2 ** 0.5, 0, -2 ** 0.5], [2 ** 0.5, 1, 2 ** 0.5]]) and boxes[5] is None


def with_rows(data: bytes, rows: list[tuple], change) -> bytes:
    """A .glb with more numbers in it: (type of the numbers, their code in glTF, VEC3 or such, how many, the numbers). change: of its JSON, once their accessors are in it."""
    n = struct.unpack_from("<I", data, 12)[0]
    it, shape = json.loads(data[20:20 + n]), data[28 + n:]
    for code, kind, what, count, numbers in rows:
        more = struct.pack(f"<{len(numbers)}{code}", *numbers)
        it["bufferViews"].append({"buffer": 0, "byteOffset": len(shape), "byteLength": len(more)})
        it["accessors"].append({"bufferView": len(it["bufferViews"]) - 1, "componentType": kind, "count": count, "type": what})
        shape += more + b"\0" * (-len(more) % 4)
    it["buffers"][0]["byteLength"] = len(shape)
    change(it)
    text = json.dumps(it).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(shape), 0x004E4942) + shape
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def test_a_file_is_measured_as_the_page_draws_it(tmp_path):
    cube = glb((1, 1, 1))  # x and z from -0.5 to 0.5, y from 0 to 1
    first = lambda it: it["meshes"][0]["primitives"][0]  # noqa: E731
    twice = with_rows(cube, [("f", 5126, "VEC3", 2, (0, 0, 0, 0, 0, 9))], lambda it: it["nodes"][0].update(extensions={"EXT_mesh_gpu_instancing": {"attributes": {"TRANSLATION": 2}}}))
    taller = [("f", 5126, "VEC3", 8, (0, 3, 0) * 8)]
    risen = with_rows(cube, taller, lambda it: (first(it).update(targets=[{"POSITION": 2}]), it["meshes"][0].update(weights=[0.5])))
    at_rest = with_rows(cube, taller, lambda it: first(it).update(targets=[{"POSITION": 2}]))

    def spare(it):  # a ninth point, 50 m off, that no face uses
        first(it)["attributes"]["POSITION"] = 2
    corners = [v for i in range(8) for v in struct.unpack_from("<3f", cube, 28 + struct.unpack_from("<I", cube, 12)[0] + i * 12)]
    lost = with_rows(cube, [("f", 5126, "VEC3", 9, (*corners, 50, 0, 0))], spare)
    # its point 7, the highest corner, written over: at 4 m
    sparse = with_rows(cube, [("H", 5123, "SCALAR", 1, (7,)), ("f", 5126, "VEC3", 1, (0.5, 4, 0.5))], lambda it: it["accessors"][0].update(sparse={"count": 1, "indices": {"bufferView": 2, "componentType": 5123}, "values": {"bufferView": 3}}))
    deep = words(cube, lambda it: it.update(nodes=[{"children": [i + 1]} for i in range(5000)] + [{"mesh": 0}]))
    boxes = [x and x["box"] for x in measured(tmp_path, twice, risen, at_rest, lost, sparse, deep)]
    plain = [[-0.5, 0, -0.5], [0.5, 1, 0.5]]
    assert near(boxes[0], [[-0.5, 0, -0.5], [0.5, 1, 9.5]]) and near(boxes[1], [[-0.5, 1.5, -0.5], [0.5, 2.5, 0.5]]) and near(boxes[2], plain)
    assert near(boxes[3], plain) and near(boxes[4], [[-0.5, 0, -0.5], [0.5, 4, 0.5]]) and near(boxes[5], plain)


def test_a_file_the_page_could_not_draw_is_not_measured_point_by_point(tmp_path):
    many = 40_000
    heavy = with_rows(glb(), [("f", 5126, "VEC3", many, (0.5,) * 3 * many)], lambda it: (it["meshes"][0]["primitives"][0].pop("indices"), it["meshes"][0]["primitives"][0]["attributes"].update(POSITION=2),
                      it.update(nodes=[{"mesh": 0}] * 1000, scenes=[{"nodes": list(range(1000))}])))
    assert measured(tmp_path, heavy) == [{"box": None}]


def skinned() -> bytes:
    """A 1 m cube whose right side hangs on a joint that stands 2 m further to the right than where it was bound."""
    n, data = struct.unpack_from("<I", glb(), 12)[0], glb()
    it, shape = json.loads(data[20:20 + n]), data[28 + n:]
    corners = [struct.unpack_from("<3f", shape, i * 12) for i in range(8)]
    more = b"".join(struct.pack("<4B", x > 0, 0, 0, 0) for x, _, _ in corners) + struct.pack("<4f", 1, 0, 0, 0) * 8
    it["bufferViews"] += [{"buffer": 0, "byteOffset": len(shape), "byteLength": 32}, {"buffer": 0, "byteOffset": len(shape) + 32, "byteLength": 128}]
    it["accessors"] += [{"bufferView": 2, "componentType": 5121, "count": 8, "type": "VEC4"}, {"bufferView": 3, "componentType": 5126, "count": 8, "type": "VEC4"}]
    it["meshes"][0]["primitives"][0]["attributes"] |= {"JOINTS_0": 2, "WEIGHTS_0": 3}
    it["nodes"] = [{"mesh": 0, "skin": 0, "translation": [50, 0, 0]}, {}, {"translation": [2, 0, 0]}]
    it |= {"skins": [{"joints": [1, 2]}], "scenes": [{"nodes": [0, 1, 2]}], "buffers": [{"byteLength": len(shape + more)}]}
    text = json.dumps(it).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(shape + more), 0x004E4942) + shape + more
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def test_a_shape_that_hangs_on_joints_is_measured_where_they_take_it(tmp_path):
    (got,) = measured(tmp_path, skinned())
    assert near(got["box"], [[-0.5, 0, -0.5], [2.5, 1, 0.5]])


def test_a_broken_file_is_none_and_no_fault(tmp_path):
    whole = glb()
    got = measured(tmp_path, b"", b"glTF", b"not a model at all, only words", glb(version=1), whole[:40], whole[:20] + b"\xff" * 40 + whole[60:], whole[:12] + b"\xff\xff\xff\xff" + whole[16:],
                   words(whole, lambda it: it.clear()), words(whole, lambda it: it.update(nodes=5)), words(whole, lambda it: it["accessors"][0].update(componentType=1)), words(whole, lambda it: it["nodes"][0].update(children=[0])))
    assert got[:7] == [None] * 7 and got[7] == {"box": None} and got[8] in (None, {"box": None}) and got[9] is None and got[10]["box"]
