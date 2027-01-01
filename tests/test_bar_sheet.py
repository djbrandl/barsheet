"""The film's home is its bar sheet: what GET rehearsal says for it (the version a shot is seen in, the shots with no time, the tempo), and the page:
the strip in bars or seconds, a shot chosen on it with its form at the left, an end dragged to a beat, a shot added, and the three ways to begin."""
from __future__ import annotations

import json

import pytest

from test_film_cut_pages import FILM, FILM_BAR, answers
from test_film_desk import beta, desk, fp, ok, pdesk, server  # noqa: F401  (fixtures)
from test_find import NODE
from test_pictures_page import page  # noqa: F401  (a fixture)
from test_rehearsal import cut, paid, rehearse, scene_of  # noqa: F401  (a fixture)

SHOT_BAR = ["Update Shot", "Cancel", "Add New Shot", "Delete Shot", "Ask AI"]


# ---------------------------------------------------------------- what the page reads
def film_a_take(d, jid: str, n: int) -> None:
    L = d.app.load("beta")[0]
    f = L.dir / "jobs" / jid / f"take_{n}.mp4"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"\0" * (60 + n))
    assert fp.main(["take", str(L.dir), jid, "add", str(f), "--usd", "0"]) in (0, None)


def test_a_shot_is_seen_in_the_version_on_the_cut_else_in_its_newest_and_never_in_a_rehearsal(paid):  # noqa: F811
    d = paid
    seen = lambda: [s["take"] and (s["take"]["job"], s["take"]["n"], s["take"]["in_s"]) for s in d.get("/api/projects/beta/rehearsal?film=f01")[1]["shots"]]  # noqa: E731
    was = seen()
    film_a_take(d, rehearse(d)[0]["id"], 1)
    assert seen() == was  # a rehearsal is none
    film_a_take(d, "j_paid", 1)
    film_a_take(d, "j_paid", 2)
    L, sc = scene_of(d)
    on = [cut.on_the_cut(L.data, sc, s) for s in ("s01_sh010", "s01_sh020")]
    assert seen() == was == [(jb["id"], t["n"], i * 4) for i, (jb, t) in enumerate(x[:2] for x in on)]  # the one on the cut, whatever came after it
    assert fp.main(["take", str(d.app.load("beta")[0].dir), "j_paid", "1", "approve"]) in (0, None)
    assert seen() == [("j_paid", 1, 0), ("j_paid", 1, 4)]  # each shot from where it starts in the file
    L = d.app.load("beta")[0]
    data = json.loads(L.path.read_text("utf-8"))
    for c in data["films"][0]["cuts"]:
        c.update(pieces=[], left_out=[])
    L.path.write_text(json.dumps(data), "utf-8")
    assert seen() == [("j_paid", 2, 0), ("j_paid", 2, 4)]  # none on the cut: the newest


def test_a_shot_with_no_time_is_named_and_the_tempo_comes_along(pdesk):  # noqa: F811
    d = pdesk
    get = lambda: d.get("/api/projects/beta/rehearsal?film=f01")[1]  # noqa: E731
    assert get()["untimed"] == []
    ok(d, {"op": "film.set", "fid": "f01", "bpm": 120, "meter": "3/4"})
    L = d.app.load("beta")[0]
    data = json.loads(L.path.read_text("utf-8"))
    next(s for s in data["scenes"][0]["shots"] if s["id"] == "s01_sh020").pop("range_s")
    L.path.write_text(json.dumps(data), "utf-8")
    got = get()
    assert got["untimed"] == [{"id": "s01_sh020", "scene": "s01"}] and [s["id"] for s in got["shots"]] == ["s01_sh010"]
    assert (got["bpm"], got["meter"], got["bar_s"]) == (120, "3/4", 1.5)


# ---------------------------------------------------------------- the clock in bars
@NODE
def test_the_clock_says_the_bar_and_the_beat(page):  # noqa: F811
    got = page("""
      const { tempoOf, barBeat, onBeat } = await import('./js/rehearse.js');
      const { taps } = await import('./js/sheet.js');
      const three = tempoOf({ bar_s: 1.5, bpm: 120, meter: '3/4' });
      const tap = taps();
      const slow = taps();
      out({ three: [0, 0.49, 0.5, 1.4999, 1.5, 3.2].map((t) => barBeat(three, t)), four: barBeat(tempoOf({ bar_s: 2, bpm: 120, meter: '' }), 3.5),
        none: [tempoOf({ bar_s: null, bpm: null, meter: '4/4' }), tempoOf({})], near: [2.2, 2.3, 0.2].map((t) => onBeat(three, t)),
        taps: [0, 500, 1000, 1500, 2000].map(tap), rested: [0, 500, 1000, 9000, 9600, 10200, 10800].map(slow) });
    """)
    assert got["three"] == ["Bar 1 \u00b7 Beat 1", "Bar 1 \u00b7 Beat 1", "Bar 1 \u00b7 Beat 2", "Bar 2 \u00b7 Beat 1", "Bar 2 \u00b7 Beat 1", "Bar 3 \u00b7 Beat 1"]
    assert got["four"] == "Bar 2 \u00b7 Beat 4" and got["none"] == [None, None] and got["near"] == [2, 2.5, 0]
    assert got["taps"] == [None, None, None, 120, 120] and got["rested"] == [None] * 6 + [100]  # a rest begins the count anew


# ---------------------------------------------------------------- the page
SHEET = FILM + r"""
  globalThis.CSS = { escape: String };
  globalThis.Event = class { constructor(type) { this.type = type; } preventDefault() {} };
  const shots = () => el.querySelectorAll('.bs-shot');
  const lanes = () => el.querySelectorAll('.tl-label').map(text);
  const head = () => text(el.querySelector('.th-name'));
  const says = () => text(el.querySelector('.tl-tc'));
  const drag = (node, dx, more = {}) => { node.fire('pointerdown', { button: 0, clientX: 100, pointerId: 1, ...more }); node.fire('pointermove', { clientX: 100 + dx, ...more }); node.fire('pointerup', more); };
  const key = (k) => { for (const fn of document.on.keydown || []) fn({ key: k, target: document.body, preventDefault() {}, stopPropagation() {} }); };
"""


@NODE
def test_the_home_of_a_film_is_its_strip_and_a_shot_chosen_there_has_its_form_at_the_left(pdesk, page):  # noqa: F811
    ok(pdesk, {"op": "film.set", "fid": "f01", "bpm": 120, "meter": "4/4"})
    got = page(SHEET + """
      const picked = [], C = Object.assign(ctx(), { chose: (id) => picked.push(id) });
      await settled(view.mount(el, C));
      const first = { lanes: lanes(), head: head(), bar: words(), says: says(), shots: shots().length, table: el.querySelectorAll('.fl-table').length };
      const act = 'f:shot:s01_sh020:action';
      const second = shots().find((x) => x.dataset.id === 's01_sh020');
      second.click();
      const chosen = { head: head(), bar: words(), says: says(), needs: words(presses(el.querySelector('.bs-needs')).map((x) => [text(x)])), pressed: shots().map((x) => x.getAttribute('aria-pressed')) };
      const in3d = presses(el.querySelector('.bs-needs')).find((x) => text(x) === 'Open in 3D');
      in3d.fire('click');
      put(act, 'She turns.');
      key('Escape');
      const let_go = [head(), words()];
      shots().find((x) => x.dataset.id === 's01_sh020').click();
      const kept = [field(act).value, foot()[0][1]];
      hit('Update Shot');
      await settle();
      out({ first, chosen, let_go, kept, sent, in3d: [in3d.getAttribute('href'), picked] });
    """, answers(pdesk))
    assert got["first"]["lanes"][:3] == ["Bars", "Scenes", "Shots"] and "Lines" in got["first"]["lanes"] and got["first"]["shots"] == 2
    assert got["first"]["bar"] == FILM_BAR and got["first"]["says"].startswith("Bar 1 \u00b7 Beat 1 \u00b7 00:00.0") and got["first"]["table"] == 0
    assert got["chosen"]["head"].startswith("Shot ") and got["chosen"]["bar"] == SHOT_BAR and got["chosen"]["pressed"].count("true") == 1
    assert not got["chosen"]["says"].startswith("Bar 1 \u00b7 Beat 1")  # the clock went to its start
    assert "Generate Rough Still" in got["chosen"]["needs"] and "Add New Shot" in got["chosen"]["needs"]
    assert {"Open Take", "Add New Take"} & set(got["chosen"]["needs"])
    assert got["in3d"] == ["#/p/beta/f/f01/blockout/s01", ["s01_sh020"]]  # the scene, opened on that shot
    assert got["let_go"][1] == FILM_BAR and got["let_go"][0] == got["first"]["head"]
    assert got["kept"] == ["She turns.", False]  # what was typed waited for its shot
    assert got["sent"] == [{"op": "shot.set", "scene": "s01", "id": "s01_sh020", "action": "She turns."}]


@NODE
def test_a_press_on_the_budget_opens_its_field_from_another_page_and_from_a_shots_form(pdesk, page):  # noqa: F811
    got = page(SHEET + """
      const { showBudget } = await import('./js/views/film.js');
      const at = [];
      const watch = () => { const x = field('f:film:f01:budget'); return Boolean(x && document.activeElement === x); };
      showBudget('beta', 'f01');
      await settled(view.mount(el, ctx()));
      at.push(watch());
      shots()[0].click();
      at.push(Boolean(field('f:film:f01:budget')));
      showBudget('beta', 'f01');
      at.push(watch());
      view.update(ctx());
      await settle();
      const link = [...el.querySelectorAll('a')].find((x) => text(x) === 'See what was spent');
      out({ at, link: link.getAttribute('href') });
    """, answers(pdesk))
    assert got == {"at": [True, False, True], "link": "#/p/beta/spend"}


@NODE
@pytest.mark.parametrize("bpm, more, ends", [(100, {}, 0.6), (100, {"altKey": True}, 0.01), (None, {}, 0.1)])
def test_the_end_of_a_shot_goes_from_beat_to_beat_and_freely_with_alt(pdesk, page, bpm, more, ends):  # noqa: F811
    if bpm:
        ok(pdesk, {"op": "film.set", "fid": "f01", "bpm": bpm, "meter": "4/4"})
    else:
        ok(pdesk, {"op": "film.set", "fid": "f01", "bpm": ""})
    data = answers(pdesk)
    shot = data["rehearsal"]["shots"][0]
    got = page(SHEET + f"""
      await settled(view.mount(el, ctx()));
      const label = lanes()[0];
      drag(shots()[0].querySelector('.rh-grip'), 37, {json.dumps(more)});
      await settle();
      out({{ sent, label }});
    """, data)
    (sent,) = got["sent"]
    assert (sent["op"], sent["id"]) == ("shot.set", shot["id"]) and got["label"] == ("Bars" if bpm else "Seconds")
    end = shot["start_s"] + sent["length"]
    assert sent["length"] != shot["end_s"] - shot["start_s"] and abs(end / ends - round(end / ends)) < 0.002


@NODE
def test_a_line_with_no_recording_is_dashed_and_one_with_its_sound_is_not(pdesk, page):  # noqa: F811
    ok(pdesk, {"op": "cast.set", "name": "Ada", "about": "x"})
    ok(pdesk, {"op": "line.add", "scene": "s01", "who": "Ada", "text": "One two.", "at": 1})
    ok(pdesk, {"op": "line.add", "scene": "s01", "who": "Ada", "text": "Three four.", "at": 4})
    data = answers(pdesk)
    lines = data["rehearsal"]["lines"]
    for ln in lines:
        ln["sound"] = None
    lines[0]["sound"] = {"url": "/media/beta/x.wav", "exists": True, "kind": "audio"}
    got = page(SHEET + """
      await settled(view.mount(el, ctx()));
      out({ bare: el.querySelectorAll('.rh-line').map((x) => x.classList.contains('bare')), needs: text(el.querySelector('.bs-needs')) });
    """, data)
    assert got["bare"] == [False] + [True] * (len(lines) - 1)
    n = len(lines) - 1
    assert (f"{n} lines are not recorded" if n > 1 else "1 line is not recorded") in got["needs"]


@NODE
def test_videos_are_shown_when_a_shot_has_one_and_pictures_else(pdesk, page):  # noqa: F811
    data = answers(pdesk)
    look = SHEET + """
      await settled(view.mount(el, ctx()));
      const group = el.querySelector('.tl-seg');
      out({ hidden: Boolean(group.hidden), shown: group.querySelectorAll('button').filter((x) => !x.hidden).map((x) => [text(x), x.getAttribute('aria-pressed')]) });
    """
    for s in data["rehearsal"]["shots"]:
        s["take"] = None
    assert page(look, data)["hidden"] is True
    data["rehearsal"]["shots"][0]["take"] = {"job": "j_a", "n": 1, "in_s": 0, "file": {"url": "/media/beta/x.mp4", "exists": True, "kind": "video"}}
    assert page(look, data) == {"hidden": False, "shown": [["Videos", "true"], ["Pictures", "false"]]}


def test_a_line_is_told_whether_the_video_of_its_shot_says_it_and_a_trimmed_one_where_it_ends(paid):  # noqa: F811
    d = paid
    p = d.app.load("beta")[0].dir
    ok(d, {"op": "cast.set", "name": "Ada", "about": "x"})
    ok(d, {"op": "line.add", "scene": "s01", "who": "Ada", "text": "Shut the door.", "at": 6.5})
    film_a_take(d, "j_paid", 1)
    assert fp.main(["take", str(p), "j_paid", "1", "approve"]) in (0, None)

    def now():
        r = d.get("/api/projects/beta/rehearsal?film=f01")[1]
        s = next(s for s in r["shots"] if s["id"] == "s01_sh020")
        return [x["said_in"]["take"] for x in r["lines"] if x["text"] == "Shut the door."], s["take"]["in_s"], s["take"]["out_s"]

    def made(**k):
        L = d.app.load("beta")[0]
        data = json.loads(L.path.read_text("utf-8"))
        t = next(jb for jb in data["scenes"][0]["jobs"] if jb["id"] == "j_paid")["takes"][0]
        t["made_with"] = {**(t.get("made_with") or {}), **k}
        next(ln for ln in data["scenes"][0]["lines"] if ln["text"] == "Shut the door.")["clip"] = "r900"
        L.path.write_text(json.dumps(data), "utf-8")
    assert now() == ([None], 4, 8)  # never sent the line
    made(own=False, refs=[{"id": "r900", "role": "voice"}])
    assert now() == ([6.5], 4, 8)
    assert fp.main(["scene", str(p), "cut", "s01", "trim", "--shot", "s01_sh020", "--from", "4", "--to", "6"]) in (0, None)
    assert now() == ([None], 4, 6)
    assert fp.main(["scene", str(p), "cut", "s01", "trim", "--shot", "s01_sh020", "--from", "5.5", "--to", "8"]) in (0, None)
    assert now() == ([6.5], 5.5, 8)
    made(settings={"sound": False})
    assert now()[0] == [None]
    made(settings={}, own=True)
    assert now()[0] == [None]


@NODE
def test_a_video_plays_as_far_as_it_was_kept_and_only_its_own_lines_are_not_read(pdesk, page):  # noqa: F811
    data = answers(pdesk)
    r = data["rehearsal"]
    s = r["shots"][0]
    long = s["end_s"] - s["start_s"]
    s.update(picture={"url": "/media/beta/p.png", "exists": True, "kind": "image"}, action="She turns.")
    s["take"] = {"job": "j_a", "n": 1, "in_s": 1, "out_s": 1 + long / 2, "file": {"url": "/media/beta/x.mp4", "exists": True, "kind": "video"}}
    line = {"scene": s["scene"], "shot": s["id"], "who": "Ada", "note": None, "placed": True, "at_s": s["start_s"], "len_s": 1, "timed": False, "in_s": 0, "sound": None}
    r["lines"] = [{**line, "id": "l1", "text": "In it", "said_in": {"take": 1, "played": None}}, {**line, "id": "l2", "text": "Not in it", "said_in": {"take": None, "played": None}},
                  {**line, "id": "l3", "text": "Past the file", "said_in": {"take": 90, "played": None}}]
    look = SHEET + f"""
      const read = [];
      globalThis.speechSynthesis = {{ getVoices: () => [{{ localService: true, lang: 'en' }}], speak: (w) => read.push(w.text), cancel() {{}} }};
      globalThis.SpeechSynthesisUtterance = class {{ constructor(t) {{ this.text = t; }} }};
      const create = document.createElement;
      document.createElement = (t) => {{ const x = create(t); if (t === 'video') Object.assign(x, {{ duration: 60, currentTime: 0, paused: true, play() {{ x.paused = false; return Promise.resolve(); }}, pause() {{ x.paused = true; }} }}); return x; }};
      let clock = 0, next = null;
      performance.now = () => clock;
      globalThis.requestAnimationFrame = (f) => {{ next = f; return 1; }};
      await settled(view.mount(el, ctx()));
      const seen = () => [el.querySelectorAll('.tl-video').some((v) => v.classList.contains('on')), !el.querySelector('.tl-still').hidden, el.querySelectorAll('.tl-video').map((v) => v.currentTime).reduce((a, b) => Math.max(a, b))];
      hit('Play', el);
      const at = [seen()];
      for (const t of [{long * 0.4}, {long * 0.6}, {long * 0.9}]) {{ clock = t * 1000; next(); at.push(seen()); }}
      out({{ at, read }});
    """
    got = page(look, data)
    assert got["read"] == ["Not in it", "Past the file"]
    assert [x[:2] for x in got["at"]] == [[True, False], [True, False], [False, True], [False, True]]
    assert max(x[2] for x in got["at"]) < 1 + long / 2  # nothing of what was cut away


@NODE
def test_a_shot_is_added_at_the_end_of_its_scene_and_is_then_the_one_chosen(pdesk, page):  # noqa: F811
    data = answers(pdesk)
    ok(pdesk, {"op": "shot.add", "scene": "s01", "id": data["model"]["next"]["shots"]["s01"], "after": data["rehearsal"]["shots"][-1]["id"]})
    data["later"] = answers(pdesk)
    got = page(SHEET + """
      await settled(view.mount(el, ctx()));
      const more = ctx({ refreshAll: async () => { const next = DATA.later; delete DATA.later; if (!next) return; Object.assign(DATA, next); setNames(DATA.project.names); await settled(view.update({ ...more, data: DATA.project })); } });
      await settled(view.update(more));
      const before = shots().length;
      el.querySelector('.bs-more').click();
      await settle(80);
      out({ sent, before, after: shots().length, chosen: shots().filter((x) => x.classList.contains('selected')).map((x) => x.dataset.id), bar: words(), gone });
    """, data)
    (sent,) = got["sent"]
    assert sent["op"] == "shot.add" and sent["scene"] == "s01" and sent["after"] == data["rehearsal"]["shots"][-1]["id"]
    assert got["after"] == got["before"] + 1 and got["chosen"] == [sent["id"]] and got["bar"] == SHOT_BAR and got["gone"] == []


@NODE
def test_a_film_with_no_timed_shot_shows_the_ways_to_begin_and_taps_fill_its_tempo(pdesk, page):  # noqa: F811
    data = answers(pdesk)
    data["rehearsal"].update(shots=[], lines=[], sounds=[], reading=[], length_s=0, untimed=[{"id": "s01_sh010", "scene": "s01"}])
    got = page(SHEET + """
      let now = 0;
      performance.now = () => now;
      await settled(view.mount(el, ctx()));
      const tap = presses(el).find((x) => text(x) === 'Tap Tempo');
      for (let i = 0; i < 5; i++) { tap.click(); now += 600; }
      out({ cards: el.querySelectorAll('.bs-card').map((x) => text(x.querySelector('h2'))), strip: Boolean(el.querySelector('.tl-lanes').hidden), offered: !el.querySelector('.bs-cards').hidden,
        song: el.querySelectorAll('.st-song').length, bpm: field('f:film:f01:bpm').value, update: foot()[0], sent, needs: text(el.querySelector('.bs-needs')) });
    """, data)
    assert got["cards"] == ["Start From a Song", "Start From a Script", "Start From a Video", "Start From a Blockout", "Then Play"] and got["strip"] and got["offered"] and got["song"] == 1
    assert got["bpm"] == "100" and got["update"][:2] == ["Update Film", False] and got["sent"] == []  # Update saves it, not the tap
    assert "1 shot has no length yet" in got["needs"]


@NODE
def test_the_old_address_of_the_whole_film_played_goes_to_its_home(page):  # noqa: F811
    main = (server.STATIC / "js" / "main.js").read_text(encoding="utf-8")
    routes = main.split("// ----------------------------------------------------------------------------- routes\n")[1]
    got = page("""
      const { stepHref } = await import('./js/nav.js');
      const W = { films: [{ id: 'f01', scenes: ['s01'] }, { id: 'f02', scenes: [] }] };
      const make = new Function('location', 'state', 'api', 'stepHref', 'pieceHref', 'FILM_PAGES', 'WAS_STEP', `${DATA}\\nreturn { parseHash, legacyTarget };`);
      const at = async (hash) => {
        const { parseHash, legacyTarget } = make({ hash }, { project: 'beta', film: 'f01' }, { project: async () => W }, stepHref, null, ['idea', 'script', 'storyboard', 'assets', 'shoot', 'cut'], {});
        const x = parseHash();
        return x.legacy ? legacyTarget(x.project, x.legacy) : [x.film, x.tab, ...x.params];
      };
      out(await Promise.all(['#/p/beta/f/f02/storyboard/reel', '#/p/beta/f/f01/storyboard/reel', '#/p/beta/f/f02/storyboard/s01/rehearse'].map(at)));
    """, routes.split("/** The open film's facts from")[0])
    assert got == ["#/p/beta/f/f02", "#/p/beta/f/f01", ["f02", "storyboard", "s01", "rehearse"]]
