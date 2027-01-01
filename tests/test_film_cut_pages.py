"""The Film, World, All worlds and Cut pages, and the row presses of For you, as they are drawn: a page's fields are one form, and the
presses in its bar are the same ones, in the same words, in every state. The page's own modules run in node on a stand-in page
(page_dom.js), fed with what a scratch desk answers."""
from __future__ import annotations

import json

from test_film_desk import beta, desk, ok, pdesk, touch  # noqa: F401  (fixtures)
from test_find import NODE
from test_pictures_page import page  # noqa: F401  (a fixture)

pytestmark = NODE

SET = r"""
  for (const id of ['view', 'toasts', 'overlays']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
  for (const f of ['pause', 'load']) Object.getPrototypeOf(document.body)[f] = function () { this.paused = true; };
  Object.getPrototypeOf(document.body).play = async function () { this.paused = false; };
  document.fonts = null;
  globalThis.cancelAnimationFrame = () => {};
  const { setNames } = await import('./js/names.js');
  setNames(DATA.project.names);
  const el = document.getElementById('view');
  const [sent, asked, gone, wrote] = [[], [], [], []];
  const post = (list) => (body, url) => { if (body) list.push(body); return { n: 7, change: { n: 7, fields: [] } }; };
  serve([['/set', (body, url) => { (url.includes('/audio/') ? wrote : sent).push(body); return url.includes('/audio/') ? { n: 7 } : { change: { n: 7, fields: [{ field: 'film f09.title' }] } }; }],
    ['/audio/remove', (body) => { wrote.push(body); return { n: 8 }; }], ['/timeline', () => DATA.timeline], ['/rehearsal', () => DATA.rehearsal],
    ['/storyboard', () => DATA.board], ['/model', () => DATA.model], ['/takes', () => DATA.takes], ['/spend', () => DATA.spend],
    ['/refs', () => ({ inbox: [] })], ['/waiting', () => DATA.waiting], ['/activity', () => ({ changes: [] })],
    ['/consistency', () => ({ sends: [], cut: [], last: null })], ['/backups', () => ({ archives: [], removed: [], days: 30, bytes: 0, folder: 'x' })], ['/', () => ({})]]);
  const ctx = (more = {}) => ({ project: 'beta', film: 'f01', params: [], data: DATA.project, projects: { projects: [] }, refreshAll: async () => {}, refreshProject: async () => {},
    refreshProjects: async () => ({ projects: [] }), navigate: (to) => gone.push(to), discuss() {}, setFocus() {}, place: { shot: null }, chose() {}, builds: () => false, checkGoesOn: () => false, buildRest() {}, askAi: (key, title, more) => asked.push([key, more.fields.map((f) => [f.label, f.value, f.changed])]), ...more });
  const bar = document.getElementById('bar');
  const presses = (box) => box.all.filter((x) => (x.tagName === 'BUTTON' || (x.tagName === 'A' && x.classList.contains('btn'))));
  const foot = () => bar.children.filter((x) => x.tagName === 'BUTTON' || x.tagName === 'A').map((x) => [text(x), Boolean(x.disabled), x.title || '']);
  const words = (rows = foot()) => rows.map(([w]) => w);
  const field = (key) => document.body.all.find((x) => x.dataset.key === key);
  const put = (key, v) => { const f = field(key); f.value = v; f.fire(f.tagName === 'SELECT' ? 'change' : 'input'); };
  const hit = (words, box = bar) => presses(box).find((x) => text(x) === words).click();
  const settled = async (what) => { await what; await settle(); };
"""


def answers(d, **more) -> dict:
    get = lambda rest: d.get(f"/api/projects/beta{rest}")[1]  # noqa: E731
    return {"project": get("?film=f01"), "board": get("/storyboard?film=f01"), "model": get("/model?film=f01"), "takes": get("/takes?film=f01"),
            "spend": get("/spend"), "timeline": get("/timeline?film=f01"), "rehearsal": get("/rehearsal?film=f01"), **more}


FILM = SET + "const view = (await import('./js/views/film.js')).default;\n"
FILM_BAR = ["Update Film", "Cancel", "Add New Film", "Delete Film", "Ask AI"]


def test_a_film_is_one_form_and_its_bar_never_changes_its_words(pdesk, page):  # noqa: F811
    got = page(FILM + """
      await settled(view.mount(el, ctx()));
      const clean = foot();
      put('f:film:f01:title', 'The mill'); put('f:film:f01:fps', '25'); put('f:film:f01:budget', '12.5'); put('f:film:f01:order', '3'); put('f:film:f01:review_arrivals', 'on');
      const dirty = foot();
      hit('Ask AI');
      hit('Cancel');
      const back = [foot(), field('f:film:f01:title').value === field('f:film:f01:title').defaultValue, sent.length];
      put('f:film:f01:title', 'The mill'); put('f:film:f01:fps', '25'); put('f:film:f01:budget', ''); put('f:film:f01:review_arrivals', 'on');
      hit('Update Film');
      await settle();
      const saved = sent.splice(0);
      put('f:film:f01:fps', '2.5');
      hit('Update Film');
      await settle();
      const refused = [sent.length, el.querySelectorAll('.hint.red').map(text).filter(Boolean)];
      hit('Cancel');
      hit('Delete Film');
      await settle();
      out({ clean, dirty, back, saved, refused, removed: sent, asked, gone, labels: el.querySelectorAll('.props-l').map(text), state: text(bar.querySelector('.bar-state')), link: bar.querySelector('.bar-state a').attrs });
    """, answers(pdesk))
    assert [x[:2] for x in got["clean"]] == [["Update Film", True], ["Cancel", True], ["Add New Film", False], ["Delete Film", False], ["Ask AI", False]]
    assert got["clean"][0][2] == "Nothing is changed"
    assert [x[0] for x in got["dirty"]] == FILM_BAR and not any(x[1] for x in got["dirty"])
    assert got["back"] == [got["clean"], True, 0]
    assert len(got["saved"]) == 1 and got["saved"][0] | {"title": "The mill", "fps": 25, "review_arrivals": True} == got["saved"][0]
    assert got["saved"][0]["op"] == "film.set" and got["saved"][0]["fid"] == "f01"
    assert got["refused"] == [0, ["A whole number above 0."]]
    assert got["removed"] == [{"op": "film.remove", "fid": "f01"}] and got["gone"] == ["#/p/beta"]
    ((key, fields),) = got["asked"]
    assert key == "film:f01" and ["Title", "The mill", True] in fields and ["Budget", "12.5", True] in fields
    assert got["labels"][:11] == ["Title", "About", "Aspect ratio", "Frames per second", "Length", "Tempo", "Metre", "Background", "Budget", "Order", "Gemini checks"]
    assert "Next: " in got["state"]


def test_what_an_ai_can_write_of_a_film_is_the_same_three_presses_with_and_without_work(pdesk, page):  # noqa: F811
    look = FILM + """
      const three = () => presses(el).filter((x) => ['Draft Next Step', 'Write up to the Shots', 'Build the Rest'].includes(text(x))).map((x) => [text(x), Boolean(x.disabled), Boolean(x.title)]);
      const names = Object.keys((await import('./js/schema.js')).ACTS);
      await settled(view.mount(el, ctx()));
      const free = three();
      await settled(view.update(ctx({ builds: () => true })));
      out({ free, busy: three(), foot: words() });
    """
    data = answers(pdesk)
    for build in (None, {"next": {"what": "x"}, "left": ["the idea", "the script"], "more": True}):
        data["project"]["build"] = build
        got = page(look, data)
        assert [x[0] for x in got["free"]] == [x[0] for x in got["busy"]] == ["Draft Next Step", "Write up to the Shots", "Build the Rest"]
        assert all(off and why for _, off, why in got["busy"]) and all(why for _, off, why in got["free"] if off)
        assert got["foot"] == FILM_BAR


def test_the_world_is_one_form_with_a_bar_that_stays(pdesk, page):  # noqa: F811
    got = page(SET + """
      const view = (await import('./js/views/world.js')).default;
      await settled(view.mount(el, ctx({ film: null })));
      const clean = foot();
      put('f:project:title', 'North'); put('f:project:bin_days', '0'); put('f:project:length', ''); put('f:project:background', 'It rains.');
      const dirty = foot();
      await settled(view.update(ctx({ film: null, data: { ...DATA.project, rev: 'another' } })));
      const kept = [field('f:project:title').value, foot()];
      hit('Ask AI');
      hit('Update World');
      await settle();
      const saved = sent.splice(0);
      put('f:project:video', 'x');
      hit('Cancel');
      const back = [field('f:project:video').value === field('f:project:video').defaultValue, sent.length];
      hit('Add New Film');
      const box = document.getElementById('overlays');
      const dialog = presses(box.querySelector('.modal-foot')).map(text);
      box.querySelector('input').value = 'Second';
      hit('Add New Film', box);
      await settle();
      out({ clean, dirty, kept, saved, back, dialog, added: sent, asked, gone, labels: el.querySelectorAll('.props-l').map(text), budgets: presses(el).filter((x) => text(x) === 'Set Budget').length });
    """, answers(pdesk))
    assert [x[:2] for x in got["clean"]] == [["Update World", True], ["Cancel", True], ["Add New Film", False], ["Ask AI", False]]
    assert [x[0] for x in got["dirty"]] == [x[0] for x in got["clean"]] and not any(x[1] for x in got["dirty"])
    assert got["kept"] == ["North", got["dirty"]]  # what is typed stays through a refresh
    (body,) = got["saved"]
    assert body | {"op": "project.set", "title": "North", "bin_days": 0, "background": "It rains."} == body
    assert got["back"] == [True, 0] and got["dialog"] == ["Cancel", "Add New Film"]
    assert got["added"] == [{"op": "film.add", "title": "Second"}] and got["gone"] == ["#/p/beta/f/f09"]  # a new film opens on its bar sheet
    assert got["asked"][0][0] == "project" and ["Title", "North", True] in got["asked"][0][1]
    assert {"Title", "Folder", "Background", "Video model", "Made for", "Picture model", "Pre-vis route", "Campaign file", "Keep removed for", "Budget",
            "Aspect ratio", "Frames per second", "Length", "Tempo", "Metre"} <= set(got["labels"])
    assert got["budgets"] == len(answers(pdesk)["spend"]["films"])


def test_a_new_world_has_one_name_for_its_press(desk, beta, page):  # noqa: F811
    got = page(SET + """
      const view = (await import('./js/views/board.js')).default;
      await settled(view.mount(el, ctx({ project: null, film: null })));
      hit('Add New World');
      const box = document.getElementById('overlays');
      out({ foot: words(), dialog: presses(box.querySelector('.modal-foot')).map(text), title: text(box.querySelector('.modal-head')) });
    """, answers(desk))
    assert got["foot"] == ["Add New World"] and got["dialog"] == ["Cancel", "Add New World"] and got["title"].startswith("Add New World")


# ----------------------------------------------------------------------------- the cut
CUT = SET + """
  const view = (await import('./js/views/cut.js')).default;
  const lane = (key) => el.querySelector('.tl-rows').all.find((x) => x.dataset.key === key);
  const besides = () => { const r = el.querySelectorAll('.tl-facts').flatMap((x) => x.all).filter((x) => /^(beside|sound):/.test(x.dataset.key || '')); return r.map((x) => [text(x), Boolean(x.disabled), x.title || '']); };
"""
CUT_BAR = ["Update Cut", "Cancel", "Add New Cut", "Add New Sound", "Save Film", "Render Quick Preview", "Play Quick Preview", "Finish Film", "Delete Cut", "Ask AI"]


def cut_answers(d) -> dict:
    """The scene with one sound of its own and the film's song beside it, whatever the fixture holds."""
    data = answers(d)
    t = data["timeline"]
    sound = {"id": "a01", "kind": "sfx", "label": "Rain", "at_s": 1.0, "in_s": 0.0, "gain_db": 0, "mute": False, "file": {"path": "a.wav", "name": "a.wav", "url": "/f/a.wav", "kind": "audio", "exists": True}}
    t["audio"] = [sound, {**sound, "id": "film", "kind": "song", "label": "Song", "film_song": True}]
    return data


def test_the_bar_of_the_cut_is_the_cuts_whatever_is_chosen(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    shots = [s.get("piece") or s["id"] for s in data["timeline"]["shots"]]
    assert len(shots) > 1 and data["timeline"]["jobs"]
    got = page(CUT + """
      await settled(view.mount(el, ctx()));
      const seen = [[words(), besides()]];
      for (const key of [...DATA.timeline.shots.map((s) => `shot:${s.piece || s.id}`), 'song']) {
        const b = key === 'song' ? lane('audio:film') : lane(key);
        if (key === 'song') b.fire('click'); else b.click();
        await settle();
        seen.push([words(), besides()]);
      }
      const take = el.querySelector('.tl-take');
      take.click();
      await settle();
      seen.push([words(), besides()]);
      out({ seen, foot: foot(), more: bar.querySelectorAll('.more-list .btn').map(text) });
    """, data)
    assert all(foot == CUT_BAR for foot, _ in got["seen"])
    of_shots = [x for _, x in got["seen"][1:1 + len(shots)]]
    assert {tuple(w for w, _, _ in x) for x in of_shots} == {("Move Earlier", "Move Later", "Leave Out", "Use It Again", "Choose Version", "Open Storyboard",
                                                             "Update Sound", "Cancel", "Mute")}
    assert of_shots[0][0] == ["Move Earlier", True, "It is the first shot already."] and of_shots[-1][1] == ["Move Later", True, "It is the last shot already."]
    song, take = got["seen"][-2][1], got["seen"][-1][1]
    assert [w for w, _, _ in song] == ["Update Sound", "Cancel", "Replace Song", "Delete Sound", "Place in This Scene", "Open Idea"] and song[3][1] and song[3][2] and not song[2][1]
    assert [w for w, _, _ in take] == ["Open Take", "Open Version"]
    assert got["foot"][8] == ["Delete Cut", True, "It is the film's only cut."]
    assert "Write Note Here" in got["more"] and "Save Edit List" in got["more"]


def test_a_cut_is_named_noted_chosen_added_and_deleted(pdesk, page):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cut.new", "fid": "f01", "name": "Short"})
    data = cut_answers(d)
    cuts = data["timeline"]["cuts"]
    now, other = next(c for c in cuts if c["in_use"]), next(c for c in cuts if not c["in_use"])
    got = page(CUT + """
      const now = DATA.timeline.cuts.find((c) => c.in_use), other = DATA.timeline.cuts.find((c) => !c.in_use);
      await settled(view.mount(el, ctx()));
      const clean = foot();
      put(`f:cut:f01/${now.id}:name`, 'Shorter'); put(`f:cut:f01/${now.id}:note`, 'No rain');
      const dirty = [foot(), sent.length];
      hit('Ask AI');
      hit('Cancel');
      const back = [foot(), field(`f:cut:f01/${now.id}:name`).value];
      put(`f:cut:f01/${now.id}:name`, 'Shorter'); put(`f:cut:f01/${now.id}:note`, 'No rain');
      hit('Update Cut');
      await settle();
      put('cut-in-use', other.id);
      await settle();
      hit('Add New Cut');
      hit('Add New Cut', document.getElementById('overlays'));
      await settle();
      hit('Finish Film');
      await settle();
      hit('Delete Cut');
      await settle();
      out({ clean, dirty, back, sent, asked });
    """, data)
    assert [x[0] for x in got["clean"]] == [x[0] for x in got["dirty"][0]] == CUT_BAR
    assert [x[1] for x in got["clean"][:2]] == [True, True] and [x[1] for x in got["dirty"][0][:2]] == [False, False] and got["dirty"][1] == 0
    assert got["back"] == [got["clean"], "Short"]
    save, use, new, finish, drop = got["sent"]
    assert save == {"op": "cut.set", "fid": "f01", "id": now["id"], "name": "Shorter", "note": "No rain"}
    assert use == {"op": "cut.use", "fid": "f01", "id": other["id"]}
    assert new["op"] == "cut.new" and new["name"] == "Short, copy"
    assert finish == {"op": "gate.finish", "fid": "f01", "state": "pass"} and drop == {"op": "cut.remove", "fid": "f01", "id": now["id"]}
    ((key, fields),) = got["asked"]
    assert key.startswith("timeline:") and ["Name", "Shorter", True] in fields and ["Pressed on the lanes", "Nothing", False] in fields


def test_a_sound_has_its_own_form_beside_it_and_goes_in_one_request(pdesk, page):  # noqa: F811
    got = page(CUT + """
      const key = `audio:${DATA.timeline.scene.id}/a01`;
      const f = (k) => `f:${key}:${k}`;
      await settled(view.mount(el, ctx()));
      const block = lane('audio:a01');
      block.fire('keydown', { key: 'Enter' });
      await settle();
      const clean = besides();
      put(f('label'), 'Storm'); put(f('gain'), '-6'); put(f('mute'), 'yes');
      await settle();
      const dirty = [besides(), foot(), wrote.length];
      hit('Ask AI');
      field('sound:cancel').click();
      const back = [field(f('label')).value, field(f('mute')).value, besides()];
      put(f('label'), 'Storm'); put(f('gain'), '-6'); put(f('mute'), 'yes');
      field('sound:update').click();
      await settle();
      const saved = wrote.splice(0);
      put(f('at'), 'soon'); 
      field('sound:update').click();
      await settle();
      const refused = [wrote.length, el.querySelectorAll('.hint.red').map(text).filter(Boolean)];
      field('sound:cancel').click();
      hit('Delete Sound', el);
      await settle();
      out({ clean, dirty, back, saved, refused, removed: wrote, asked });
    """, cut_answers(pdesk))
    assert [x[:2] for x in got["clean"]] == [["Update Sound", True], ["Cancel", True], ["Delete Sound", False], ["See History", False]]
    dirty, foot, wrote = got["dirty"]
    assert [x[0] for x in dirty] == [x[0] for x in got["clean"]] and not any(x[1] for x in dirty) and wrote == 0
    assert [x[0] for x in foot] == CUT_BAR and foot[0][1] and foot[1][1]  # a sound's words are no part of the cut's form
    assert got["back"] == ["Rain", "no", got["clean"]]
    (body,) = got["saved"]
    assert {k: v for k, v in body.items() if k != "scene"} == {"id": "a01", "label": "Storm", "gain": -6, "mute": True}
    assert got["refused"][0] == 0 and got["refused"][1][0].startswith("A number from -600")
    assert got["removed"][-1]["id"] == "a01"
    assert ["Name", "Storm", True] in got["asked"][0][1] and ["Pressed on the lanes", "Rain", False] in got["asked"][0][1]


def test_a_film_with_no_scene_has_the_same_bar_all_of_it_off(pdesk, page):  # noqa: F811
    data = answers(pdesk) | {"timeline": {"scene": None}}
    got = page(CUT + "await settled(view.mount(el, ctx())); out({ foot: foot(), way: presses(el).map(text) });", data)
    assert [x[0] for x in got["foot"]] == CUT_BAR and all(x[1] and x[2] for x in got["foot"][:-1]) and got["way"] == ["Open Storyboard"]


def test_a_row_of_for_you_has_the_same_two_presses_whatever_waits(desk, beta, page):  # noqa: F811
    items = [{"kind": k, "scene": "s01", "film": "f01", "job": "j_b", "asked": 2, "take": {"job": "j_b", "n": 1} if k in ("take", "failed") else None, "title": k, "place": "Scene 1", "queue": None} for k in ("take", "failed", "unfetched", "unanswered")]
    items.append({**items[-1], "state": "sent", "asked": 3})
    got = page(SET + """
      const view = (await import('./js/views/waiting.js')).default;
      await settled(view.mount(el, ctx({ project: null, film: null })));
      out({ rows: el.querySelectorAll('.fl-row').map((r) => presses(r).map((x) => [text(x), Boolean(x.disabled), Boolean(x.title)])), said: text(el) });
    """, answers(desk) | {"waiting": {"worlds": [{"name": "beta", "title": "Beta", "films": [{"id": "f01"}], "items": items}]}})
    assert [[w for w, _, _ in r] for r in got["rows"]] == [["Set Aside", "Open"]] * 5
    assert [r[0][1] for r in got["rows"]] == [True, False, True, False, True] and all(why for r in got["rows"] for w, off, why in r if off)
    assert "only when it was not made" in got["said"]
    json.dumps(got)


def test_nothing_is_made_of_the_film_while_a_sound_or_the_cut_is_changed_and_not_saved(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    data["timeline"]["cut"] = data["timeline"].get("cut") or []
    now = next(c["id"] for c in data["timeline"]["cuts"] if c["in_use"])
    got = page(CUT + f"""
      const f = (k) => `f:audio:${{DATA.timeline.scene.id}}/a01:${{k}}`;
      const makes = () => [...foot().filter(([w]) => ['Save Film', 'Finish Film'].includes(w)), ...bar.querySelectorAll('.more-list .btn').filter((x) => text(x) === 'Save Edit List').map((x) => [text(x), Boolean(x.disabled), x.title || ''])];
      const press = () => {{ lane('audio:a01').fire('keydown', {{ key: 'Enter' }}); }};
      const row = () => text(el.querySelectorAll('.tl-audio-label')[1]);
      await settled(view.mount(el, ctx()));
      const clean = [makes(), row()];
      press(); await settle();
      put(f('label'), 'Storm'); await settle();
      const dirty = [makes(), row()];
      press(); await settle();
      const away = [makes(), row(), field(f('label')) === undefined];
      press(); await settle();
      field('sound:cancel').click(); await settle();
      const back = [makes(), row()];
      put('f:cut:f01/{now}:note', 'No rain'); await settle();
      const cut = makes();
      hit('Cancel'); await settle();
      out({{ clean, dirty, away, back, cut, after: makes() }});
    """, data)
    finish = lambda rows: {w: (off, why) for w, off, why in rows}  # noqa: E731
    assert not finish(got["clean"][0])["Finish Film"][0] and not finish(got["clean"][0])["Save Edit List"][0]
    for rows in (got["dirty"][0], got["away"][0]):
        assert all(finish(rows)[w] == (True, "Changed and not saved: Rain. Update or Cancel there first.") for w in ("Finish Film", "Save Edit List"))
        assert finish(rows)["Save Film"][0]
    assert "Changed, not saved" not in got["clean"][1] + got["dirty"][1] + got["back"][1] and "Changed, not saved" in got["away"][1] and got["away"][2]
    assert got["back"] == got["clean"] and got["after"] == got["clean"][0]
    assert finish(got["cut"])["Finish Film"][0] and "Changed and not saved: " in finish(got["cut"])["Finish Film"][1]


def test_a_sound_dragged_while_its_form_is_changed_asks_about_its_start_alone(pdesk, page):  # noqa: F811
    got = page(CUT + """
      Object.defineProperty(Object.getPrototypeOf(document.body), 'options', { get() { return this.children; } });
      const f = (k) => `f:audio:${DATA.timeline.scene.id}/a01:${k}`;
      await settled(view.mount(el, ctx()));
      lane('audio:a01').fire('keydown', { key: 'Enter' }); await settle();
      put(f('label'), 'Storm'); put(f('at'), '4'); await settle();
      DATA.timeline.audio[0] = { ...DATA.timeline.audio[0], at_s: 2.5 }; // it was dragged
      await settled(view.update(ctx()));
      const asks = el.querySelectorAll('.linkish').map(text).filter((x) => x === 'Keep Mine').length;
      const off = field('sound:update').disabled;
      field('sound:update').click(); await settle();
      const first = wrote.splice(0);
      el.querySelectorAll('.linkish').find((x) => text(x) === 'Keep Mine').click(); await settle();
      field('sound:update').click(); await settle();
      out({ asks, off, first, then: wrote, said: text(document.getElementById('note')) });
    """, cut_answers(pdesk))
    assert got["asks"] == 1 and got["off"] is False
    assert [{k: v for k, v in b.items() if k != "scene"} for b in got["first"]] == [{"id": "a01", "label": "Storm"}]
    assert got["then"][-1]["at"] == 4


def test_a_finished_film_is_opened_again(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    data["project"]["films"][0]["finish"] = {"state": "passed", "date": "2026-12-28"}
    got = page(CUT + "await settled(view.mount(el, ctx())); hit('Reopen Film'); await settle(); out({ foot: words(), sent });", data)
    assert got["foot"] == ["Reopen Film" if w == "Finish Film" else w for w in CUT_BAR]
    assert got["sent"] == [{"op": "gate.finish", "fid": "f01", "state": "pending"}]


def test_a_film_is_not_deleted_while_something_of_it_runs(pdesk, page):  # noqa: F811
    d = pdesk
    look = FILM + "await settled(view.mount(el, ctx())); const f = foot()[3]; hit('Delete Film'); await settle(); out({ f, sent, gone, said: text(document.getElementById('toasts')) });"
    assert "going" not in answers(d)["project"]["films"][0]
    job = next(j["id"] for s in answers(d)["project"]["scenes"] for j in s["jobs"])
    mark = touch(d.projects / "beta/takes/runs/going.json", json.dumps({"job": job}))
    data = answers(d)
    assert data["project"]["films"][0]["going"] == f"take {job}"
    status, out = d.post("/api/projects/beta/set", {"op": "film.remove", "fid": "f01"})[:2]
    assert status == 400 and "is going" in out["error"]
    assert page(look, data)["f"] == ["Delete Film", True, "Something of this film is being made or read now. Delete it when that has ended."]
    mark.unlink()
    refused = look.replace("await settled(view.mount", """globalThis.fetch = ((was) => async (url, init) => (String(url).includes('/set')
      ? { ok: false, status: 400, headers: { get: () => 'application/json' }, json: async () => ({ error: 'Refused so.' }), text: async () => '' } : was(url, init)))(globalThis.fetch);
      await settled(view.mount""")
    got = page(refused, answers(d))
    assert got["f"][1] is False and got["gone"] == [] and "Refused so." in got["said"]  # it stays on the page and says why


def test_a_films_style_opens_its_own_page(pdesk, page):  # noqa: F811
    ok(pdesk, {"op": "style.add", "title": "Ink", "words": "Black ink on wet paper."})
    data = answers(pdesk)
    sid = data["model"]["styles"][0]["id"]
    got = page(FILM + "await settled(view.mount(el, ctx())); out({ hrefs: el.all.filter((x) => x.tagName === 'A').map((x) => x.href || x.getAttribute('href')) });", data)
    assert [x for x in got["hrefs"] if x and "assets/style" in x] == [f"#/p/beta/f/f01/assets/style%3A{sid}"]
