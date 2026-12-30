"""barsheet's part of the 3D canvas (scripts/blockout/core/barsheet.js): what a scene may hold and how it follows the ledger's shots.
Run in Node, as the canvas's own server runs it."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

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
              " refused(d, { op: 'env', people: 'high' }), refused(d, { op: 'add', type: 'person', pose: 'walk' }), refused(d, { op: 'add', type: 'model', file: 'a.glb' }), refused(d, { op: 'update', id: 'hero', pose: 'stand', h: 2 })]",
              "const d = begun();")
    assert all("blocks" in x for x in got[:5]) and "3D model" in got[5] and got[6] is None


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
