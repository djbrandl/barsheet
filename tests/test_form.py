"""A form of properties (thing.js formOf): saved together with one press, taken back together; a control without one saves itself.
The desk's own modules in node on a stand-in page (page_dom.js)."""
from __future__ import annotations

from test_find import NODE, REPO  # noqa: F401
from test_pictures_page import page  # noqa: F401  (a fixture)

pytestmark = NODE

SET = r"""
  const { control, formOf, redraw } = await import('./js/thing.js');
  globalThis.location = { hash: '#/x' };
  Object.getPrototypeOf(document.createElement('input')).select = () => {}; // the stand-in page has none
  const sent = [];
  serve([['/', (body) => { if (body) sent.push(body); return {}; }]]);
  const ctx = { project: 'beta' };
  const F = formOf(ctx);
  const box = document.createElement('div');
  document.body.appendChild(box);
  const body = (field) => (v) => ({ op: 'cast.set', name: 'Mara', [field]: v });
  const rows = (form, parse) => [
    control(ctx, { key: 'about', item: 'cast:Mara', label: 'About', kind: 'area', value: 'sixty', body: body('about'), form }),
    control(ctx, { key: 'age', item: 'cast:Mara', label: 'Age', kind: 'num', value: 60, body: body('age'), parse, form }),
    control(ctx, { key: 'kind', item: 'cast:Mara', label: 'Kind', kind: 'select', value: 'a', options: ['a', 'b'], body: body('kind'), form })];
  const fields = () => box.querySelectorAll('.f');
  const put = (i, v, type = 'input') => { fields()[i].value = v; fields()[i].fire(type); };
"""


def test_fields_of_one_op_are_saved_in_one_call(page):  # noqa: F811
    got = page(SET + """
      redraw(box, 1, () => rows(F));
      put(0, 'older'); put(1, '61'); put(2, 'b', 'change');
      fields()[0].fire('blur'); fields()[0].fire('keydown', { key: 'Enter', ctrlKey: true });
      await settle();
      const before = [sent.length, F.dirty()];
      redraw(box, 2, () => rows(F));
      const kept = [fields().map((f) => f.value), F.dirty()];
      const ok = await F.save();
      const after = F.dirty();
      redraw(box, 3, () => []);
      await settle();
      out({ before, kept, ok, after, sent, gone: [F.dirty(), await F.save()] });
    """)
    assert got["before"] == [0, True] and got["kept"] == [["older", "61", "b"], True]
    assert got["ok"] and not got["after"]
    assert got["sent"] == [{"op": "cast.set", "name": "Mara", "about": "older", "age": "61", "kind": "b"}]
    assert got["gone"] == [False, True]


def test_a_value_that_is_refused_on_the_page_stops_the_save(page):  # noqa: F811
    got = page(SET + """
      redraw(box, 1, () => rows(F, () => { throw new Error('A number.'); }));
      put(0, 'older'); put(1, 'x');
      const ok = await F.save();
      out({ ok, sent, dirty: F.dirty(), said: box.textContent });
    """)
    assert not got["ok"] and got["sent"] == [] and got["dirty"] and "A number." in got["said"]


def test_cancel_takes_every_member_back(page):  # noqa: F811
    got = page(SET + """
      redraw(box, 1, () => rows(F));
      let part = true;
      F.add({ dirty: () => part, save: async () => null, reset: () => { part = false; } });
      put(0, 'older'); put(2, 'b', 'change');
      F.cancel();
      out({ values: fields().map((f) => f.value), dirty: F.dirty(), sent });
    """)
    assert got == {"values": ["sixty", "60", "a"], "dirty": False, "sent": []}


def test_a_control_without_a_form_still_saves_itself(page):  # noqa: F811
    got = page(SET + """
      redraw(box, 1, () => rows());
      put(0, 'older'); fields()[0].fire('blur');
      put(2, 'b', 'change');
      await settle();
      out({ sent });
    """)
    assert [sorted(x) for x in got["sent"]] == [["about", "name", "op"], ["kind", "name", "op"]]


def test_checks_and_words_of_one_s_own_hold_through_a_rebuild(page):  # noqa: F811
    got = page(SET + """
      const rows2 = () => [
        control(ctx, { key: 'shots', item: 'job:1', label: 'Shots', kind: 'checks', value: ['1'], options: ['1', '2'], body: body('shots'), form: F }),
        control(ctx, { key: 'mood', item: 'job:1', label: 'Mood', kind: 'pick', value: 'calm', options: ['calm', 'wild'], body: body('mood'), form: F })];
      redraw(box, 1, rows2);
      box.querySelectorAll('.f-check')[1].fire('click');
      put(0, '\\u0000own', 'change');
      put(0, 'brittle');
      redraw(box, 2, rows2);
      const kept = [fields()[0].value, box.querySelectorAll('.f-check').map((b) => b.classList.contains('on'))];
      await F.save();
      out({ kept, sent, dirty: F.dirty() });
    """)
    assert got["kept"] == ["brittle", [True, True]] and not got["dirty"]
    assert got["sent"] == [{"op": "cast.set", "name": "Mara", "shots": ["1", "2"], "mood": "brittle"}]


def test_the_fields_of_a_form_are_told_as_they_stand_on_the_page(page):  # noqa: F811
    got = page(SET + """
      const more = () => [...rows(F),
        control(ctx, { key: 'place', item: 'cast:Mara', label: 'Place', kind: 'select', value: 'h', options: [['h', 'The hall'], ['', 'None']], body: body('place'), form: F }),
        control(ctx, { key: 'shots', item: 'cast:Mara', label: 'Shots', kind: 'checks', value: ['1'], options: [['1', 'Shot 1'], ['2', 'Shot 2']], body: body('shots'), form: F })];
      redraw(box, 1, more);
      const before = F.fields();
      put(0, 'older ');
      box.querySelectorAll('.f-check')[1].fire('click');
      const after = F.fields();
      F.add({ dirty: () => true, save: async () => null, reset: () => {}, fields: () => [{ key: 'x', label: 'A part', value: '1', saved: '2', changed: true }] });
      const part = F.fields().at(-1);
      redraw(box, 2, () => []);
      out({ before, after, part, gone: F.fields().length, sent });
    """)
    assert [(x["key"], x["label"], x["value"], x["saved"], x["changed"]) for x in got["before"]] == [
        ("about", "About", "sixty", "sixty", False), ("age", "Age", "60", "60", False), ("kind", "Kind", "a", "a", False),
        ("place", "Place", "The hall", "The hall", False), ("shots", "Shots", "Shot 1", "Shot 1", False)]
    assert got["after"][0] == {"key": "about", "label": "About", "value": "older", "saved": "sixty", "changed": True}
    assert got["after"][4] == {"key": "shots", "label": "Shots", "value": "Shot 1, Shot 2", "saved": "Shot 1", "changed": True}
    assert got["part"]["label"] == "A part" and got["gone"] == 1 and got["sent"] == []


def test_a_value_saved_by_another_meanwhile_is_said_at_the_field_and_not_written_over_unasked(page):  # noqa: F811
    got = page(SET + """
      const at = (about, kind, shots) => () => [
        control(ctx, { key: 'about', item: 'cast:Mara', label: 'About', kind: 'area', value: about, body: body('about'), form: F }),
        control(ctx, { key: 'age', item: 'cast:Mara', label: 'Age', kind: 'num', value: 60, body: body('age'), form: F }),
        control(ctx, { key: 'kind', item: 'cast:Mara', label: 'Kind', kind: 'select', value: kind, options: ['a', 'b', 'c'], body: body('kind'), form: F }),
        control(ctx, { key: 'shots', item: 'cast:Mara', label: 'Shots', kind: 'checks', value: shots, options: ['1', '2', '3'], body: body('shots'), form: F })];
      const press = (words) => box.all.find((x) => x.tagName === 'BUTTON' && text(x) === words);
      redraw(box, 1, at('sixty', 'a', ['1']));
      put(0, 'older'); put(1, '61'); put(2, 'b', 'change');
      box.querySelectorAll('.f-check')[1].fire('click');
      redraw(box, 2, at('eighty', 'c', ['1', '3']));
      const shown = [fields().map((f) => f.value), F.clashes(), F.ready(), text(box)];
      const ok = await F.save();
      const first = sent.splice(0);
      const left = [F.ready(), F.dirty(), await F.save(), sent.length];
      press('Keep Mine').click();
      for (let b = press('Take the Saved One'); b; b = press('Take the Saved One')) b.click();
      const now = [fields().map((f) => f.value), F.clashes()];
      await F.save();
      out({ shown, ok, first, left, now, then: sent, dirty: F.dirty() });
    """)
    assert got["shown"][0] == ["older", "61", "b"] and got["shown"][1:3] == [["About", "Kind", "Shots"], True]
    assert "This was changed while you were typing: yours is shown, the saved one is “eighty”." in got["shown"][3]
    assert "This was changed after you chose: yours is shown, the saved one is “1, 3”." in got["shown"][3]
    assert not got["ok"] and got["first"] == [{"op": "cast.set", "name": "Mara", "age": "61"}]
    assert got["left"] == [False, True, False, 0]
    assert got["now"] == [["older", "61", "c"], []]
    assert got["then"] == [{"op": "cast.set", "name": "Mara", "about": "older"}] and not got["dirty"]


def test_what_is_typed_on_during_a_save_is_no_quarrel_with_that_save(page):  # noqa: F811
    got = page(SET + """
      const at = (age) => () => [control(ctx, { key: 'age', item: 'cast:Mara', label: 'Age', kind: 'num', value: age, body: body('age'), form: F })];
      redraw(box, 1, at('5 s'));
      put(0, '6');
      const going = F.save();
      put(0, '6.5');
      await going;
      redraw(box, 2, at('6 s'));
      const on = [fields()[0].value, F.clashes(), F.dirty()];
      await F.save();
      redraw(box, 3, at('6.5 s'));
      out({ on, end: [fields()[0].value, F.dirty()], sent: sent.map((x) => x.age) });
    """)
    assert got == {"on": ["6.5", [], True], "end": ["6.5 s", False], "sent": ["6", "6.5"]}


def test_a_field_that_saves_itself_does_not_write_over_a_newer_value_when_it_is_left(page):  # noqa: F811
    got = page(SET + """
      const at = (about) => () => [control(ctx, { key: 'about', item: 'cast:Mara', label: 'About', kind: 'area', value: about, body: body('about') })];
      redraw(box, 1, at('sixty'));
      put(0, 'older');
      redraw(box, 2, at('eighty'));
      fields()[0].fire('blur');
      await settle();
      const left = sent.length;
      box.all.find((x) => x.tagName === 'BUTTON' && text(x) === 'Keep Mine').click();
      await settle();
      out({ left, sent: sent.map((x) => x.about) });
    """)
    assert got == {"left": 0, "sent": ["older"]}


def test_the_way_back_to_a_refused_field_is_the_page_it_was_saved_on(page):  # noqa: F811
    got = page(SET + """
      const was = globalThis.fetch;
      let answer;
      globalThis.fetch = async () => { await new Promise((ok) => { answer = ok; }); return { ok: false, status: 400, headers: { get: () => 'application/json' }, json: async () => ({ error: 'No.' }) }; };
      redraw(box, 1, () => rows(F));
      put(0, 'older');
      const going = F.save();
      await settle(3);
      box.remove();
      location.hash = '#/y';
      answer();
      const ok = await going;
      await new Promise((done) => setTimeout(done, 700));
      const note = document.getElementById('note');
      const a = note.all.find((x) => x.tagName === 'A');
      out({ ok, said: text(note), to: a && (a.attrs.href || a.href) });
    """)
    assert not got["ok"] and got["to"] == "#/x" and "About was not saved." in got["said"]


PARTLY = SET + """
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'toasts' }));
  const { act } = await import('./js/icons.js');
  const { note } = await import('./js/bar.js');
  let n = 0;
  let no = ''; // the field that is refused
  let stays = 0; // the change that cannot be undone
  const saved = { about: 'sixty', age: 60, kind: 'a' };
  const looked = [];
  const refusal = { ok: false, status: 400, headers: { get: () => 'application/json' }, json: async () => ({ error: 'No such value.' }) };
  serve([['/activity/preview', (b, url) => { const k = Number(/n=(\\d+)/.exec(url)[1]); looked.push(k); return k === stays ? { refused: ['It changed since.'] } : { n: k, refused: null, seen: 100 + sent.length }; }],
    ['/', (b) => { sent.push(b); const [k] = Object.keys(saved).filter((x) => x in b); if (k) saved[k] = b[k]; return { change: { n: ++n } }; }]]);
  const server = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => (no && init.body && no in JSON.parse(init.body) ? refusal : server(url, init));
  let sig = 0;
  // each field is a call of its own
  const each = (key, label, kind, more = {}) => control(ctx, { key, item: 'cast:Mara', label, kind, value: saved[key], body: (v) => ({ op: `${key}.set`, [key]: v }), form: F, ...more });
  const draw = () => redraw(box, sig += 1, () => [each('about', 'About', 'area'), each('age', 'Age', 'num'), each('kind', 'Kind', 'select', { options: ['a', 'b'] })]);
  ctx.refreshAll = async () => draw();
  const strip = document.getElementById('note');
  const undo = () => strip.all.find((x) => x.tagName === 'BUTTON' && text(x) === act('undo').words);
  const words = () => text(strip.querySelector('.note-words'));
  const problems = () => box.querySelectorAll('.hint').filter((x) => x.classList.contains('red')).map(text);
  const type = () => { put(0, 'older'); put(1, '61'); put(2, 'b', 'change'); };
  draw();
"""


def test_a_save_refused_halfway_says_what_was_saved_and_what_was_not(page):  # noqa: F811
    got = page(PARTLY + """
      type();
      no = 'kind';
      const ok = await F.save();
      const late = [words(), fields().map((f) => f.value), F.fields().filter((x) => x.changed).map((x) => x.key), problems()];
      await new Promise((done) => setTimeout(done, 700));
      const still = words() === late[0];
      sent.length = 0;
      undo().click();
      await settle();
      const back = [sent.map((x) => [x.op, x.n, x.seen]), words(), fields()[2].value, problems()];
      no = '';
      await F.save();
      out({ ok, late, still, back, end: [F.dirty(), problems()] });
    """)
    assert not got["ok"] and got["still"]
    assert got["late"] == ["Saved: About, Age. Not saved: Kind (the reason is at the field).", ["older", "61", "b"], ["kind"], ["", "", "No such value."]]
    assert got["back"] == [[["change.revert", 2, 100], ["change.revert", 1, 101]], "Undone.", "b", ["", "", "No such value."]]
    assert got["end"] == [False, ["", "", ""]]


def test_what_comes_after_a_refusal_is_not_sent_and_is_said_too(page):  # noqa: F811
    got = page(PARTLY + """
      type();
      no = 'age';
      await F.save();
      const first = [words(), sent.length, F.fields().filter((x) => x.changed).map((x) => x.key)];
      note(null);
      await F.save(); // the first call of this press is refused: nothing is saved, and it is said at the field alone
      out({ first, none: [problems(), sent.length, strip.hidden] });
    """)
    assert got["first"] == ["Saved: About. Not saved: Age (the reason is at the field), Kind (not sent after that).", 1, ["age", "kind"]]
    assert got["none"] == [["", "No such value.", ""], 1, True]


def test_a_part_that_is_refused_after_the_page_was_left_is_said_with_its_reason_and_the_way_back(page):  # noqa: F811
    got = page(PARTLY + """
      put(0, 'older');
      F.add({ label: 'Prompt', dirty: () => true, reset: () => {}, save: async () => { location.hash = '#/y'; throw new Error('x'); } });
      await F.save();
      const a = strip.all.find((x) => x.tagName === 'A');
      out({ said: words(), to: a && (a.attrs.href || a.href), undo: Boolean(undo()) });
    """)
    assert got["said"].startswith("Saved: About. Not saved: Prompt (Something went wrong on this page.") and got["to"] == "#/x" and got["undo"]


def test_undo_takes_back_every_change_of_a_press_or_none(page):  # noqa: F811
    got = page(PARTLY + """
      type();
      await F.save();
      sent.length = 0;
      stays = 1; // the oldest of the three
      undo().click();
      await settle();
      const none = [sent.length, text(document.getElementById('toasts'))];
      stays = 0;
      undo().click();
      await settle();
      const all = sent.map((x) => x.n);
      type(); put(0, 'oldest'); put(1, '62');
      sent.length = 0;
      serve([['/', () => ({ change: { n: sent.push(1) === 1 ? null : 9 } })]]); // one of them stays on record
      await F.save();
      out({ none, all, calls: sent.length, offered: Boolean(undo()) });
    """)
    assert got["none"] == [0, "It changed since."] and got["all"] == [3, 2, 1]
    assert got["calls"] >= 2 and got["offered"] is False


def test_an_undo_that_is_stopped_halfway_says_so_and_offers_the_rest(page):  # noqa: F811
    got = page(PARTLY + """
      put(0, 'older'); put(1, '61');
      await F.save();
      sent.length = 0;
      const was = globalThis.fetch;
      globalThis.fetch = async (url, init) => { const res = await was(url, init); if (init && init.method === 'POST') stays = 1; return res; };
      undo().click();
      await settle();
      const part = [words(), sent.map((x) => x.n)];
      globalThis.fetch = was;
      stays = 0;
      undo().click();
      await settle();
      out({ part, all: sent.map((x) => x.n), end: words() });
    """)
    assert got["part"] == ["Undone in part: 1 of 2 changes went back. It changed since.", [2]]
    assert got["all"] == [2, 1] and got["end"] == "Undone."
