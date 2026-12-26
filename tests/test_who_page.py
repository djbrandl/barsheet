"""Who does this one: the arrow every press has that hands work to an AI, the list it opens, and how long a choice holds. The desk's own
modules in node on a stand-in page (page_dom.js)."""
from __future__ import annotations

import re

from test_find import NODE, REPO
from test_pictures_page import page  # noqa: F401  (a fixture)

pytestmark = NODE
JS = REPO / "scripts/film_production/desk/static/js"

SET = r"""
  Object.assign(globalThis, { innerWidth: 1200, removeEventListener() {} });
  const heard = {}; globalThis.addEventListener = (n, f) => { (heard[n] ||= []).push(f); };
  const { button, modal, closeOverlays, moreMenu } = await import('./js/ui.js');
  const { act, byAi, plain } = await import('./js/icons.js');
  const models = await import('./js/models.js');
  await import('./js/whopick.js');
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
  models.setAssistants({ answers: 'claude', checks: 'claude', claude_models: ['fable', 'opus', 'sonnet', 'haiku'], default: '', assistants: [
    { id: 'claude', name: 'Claude', title: 'Claude', how: 'program', acts: true, ready: true, why: null, why_named: null, goes_to: 'Anthropic', cost: '', models: [] },
    { id: 'other', name: 'House', title: 'Your model server', how: 'service', acts: true, ready: true, why: null, why_named: null, goes_to: null, cost: 'It stays on this PC and costs nothing.', model: 'm-1', models: [] }] });
  const log = [];
  const rest = (ms = 5) => new Promise((go) => setTimeout(go, ms));
  const put = (label, onClick) => { const b = button(label, { onClick }); document.body.appendChild(b); return b; };
  const arrow = (b) => b.querySelector('.who-arrow');
  const open = (b) => b.fire('click', { target: arrow(b), currentTarget: b });
  const rows = () => document.querySelectorAll('.who-row');
  const tab = (words) => document.querySelectorAll('.who-tab').find((x) => text(x) === words).fire('click');
  const choose = (words) => rows().find((x) => text(x).includes(words)).fire('click');
"""


def test_the_arrow_lists_who_can_do_it_and_the_one_chosen_does_that_press_alone(page):  # noqa: F811
    got = page(SET + """
      const b = put(act('write_ai', 'Have it written'), () => log.push(models.chosenNow()));
      open(b);
      const list = rows().map(text);
      const tabs = document.querySelectorAll('.who-tab').map(text);
      tab('House');
      const foot = document.querySelector('.who-foot').children[0].title;
      const before = log.length;
      tab('House'); choose('m-1');
      const closed = !document.querySelector('.who-list');
      await rest();
      b.fire('click');
      b.fire('keydown', { key: 'ArrowDown' });
      out({ list, tabs, foot, before, closed, log, keys: !!document.querySelector('.who-list'), none: [arrow(put(act('save', 'Save'), () => {})), arrow(put(plain(act('write_ai', 'Open')), () => {}))] });
    """)
    assert got["tabs"] == ["Claude", "House"] and "Account default" in got["list"][0] and "stays on this PC" in got["foot"]
    assert (got["before"], got["closed"], got["keys"]) == (0, True, True)
    assert got["log"][0].startswith("other") and got["log"][1] is None and got["none"] == [None, None]


def test_a_choice_holds_through_the_dialog_the_press_opened_and_no_longer(page):  # noqa: F811
    got = page(SET + """
      let m;
      const b = put(byAi('Say what to change'), () => { m = modal({ title: 'What?', body: 'x', actions: [{ label: act('write_ai', 'Send'), onClick: (close) => { close(); log.push([models.chosenNow(), models.ai()]); } }] }); });
      open(b); tab('House'); choose('m-1');
      await rest(20);
      const meanwhile = models.ai();
      document.body.all.find((x) => x.tagName === 'BUTTON' && text(x) === 'Send').fire('click');
      await rest(20);
      out({ meanwhile, log, after: [models.chosenNow(), models.ai()] });
    """)
    assert got["meanwhile"] == "House" and got["log"][0][0].startswith("other") and got["log"][0][1] == "House"
    assert got["after"] == [None, "Claude"]


def test_a_choice_holds_until_the_work_of_the_press_is_done(page):  # noqa: F811
    got = page(SET + """
      const b = put(byAi('Update'), async () => { await rest(30); log.push(models.chosenNow()); });
      open(b); tab('House'); choose('m-1');
      await rest(60);
      const failing = put(byAi('Fail'), async () => { await rest(5); throw new Error('x'); });
      process.on('unhandledRejection', () => {});
      open(failing); tab('House'); choose('m-1');
      await rest(30);
      out([log[0], models.chosenNow()]);
    """)
    assert got[0].startswith("other") and got[1] is None


def test_every_press_that_hands_work_over_has_the_arrow():
    """A label that names the assistant as the one who acts is one of these; the rest open a box or say who it is."""
    loose = []
    for f in sorted(JS.rglob("*.js")):
        for n, row in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"(button\(|label: |confirmLabel: )(?!byAi|plain)[^,]*`[^`]*(Have|Send to) \$\{ai\(\)\}", row) and "write_ai" not in row:
                loose.append(f"{f.name}:{n}: {row.strip()[:140]}")
    assert loose == []


LISTS = SET + r"""
  const all = ['low', 'medium', 'high'];
  const { openModels, modelPick } = await import('./js/whopick.js');
  models.setLists({ claude: { at: Date.now() / 1000, why: null, old: false, models: [
      { id: 'claude-opus-5-6', name: 'Claude Opus 5.6', tools: true, efforts: [...all, 'max'], newest_as: 'opus' },
      { id: 'claude-opus-5-5', name: 'Claude Opus 5.5', tools: true, efforts: all, older: true },
      { id: 'claude-haiku-4-5', name: 'Claude Haiku 4.5', tools: true, older: true }] },
    other: { at: Date.now() / 1000 - 3 * 86400, why: 'House does not answer.', old: false, models: [{ id: 'm-1' }, { id: 'm-dumb', tools: false }] } });
  const chip = (words) => document.querySelectorAll('.who-effort').find((x) => text(x) === words);
"""


def test_one_assistant_at_a_time_the_newest_first_every_version_behind_a_press_and_an_effort_with_the_choice(page):  # noqa: F811
    got = page(LISTS + """
      const at = put('x', () => {});
      const ask = (model, more = {}) => openModels(at, { title: 'Model', now: model, model, done: (m) => log.push(m), ...more });
      ask('opus');
      const first = rows().map(text);
      chip('High').fire('click'); chip('High').fire('click');   // of the model in effect: at once, the menu stays, and again is nothing
      const stays = !!document.querySelector('.who-list');
      choose('All models'); const every = rows().map(text);
      choose('Opus 5.5');                               // the effort goes along
      ask('opus#max'); choose('All models'); const lacks = rows().map(text).find((x) => x.includes('Opus 5.5')); choose('Opus 5.5');
      ask('other:m-1');
      const why = document.querySelectorAll('.who-why').map(text), main = rows().map(text);
      choose('All models');
      out({ first, stays, all: every, lacks, log, why, main, off: rows().filter((x) => x.disabled).map(text) });
    """)
    assert [x for x in got["first"] if "Opus" in x and "now 5.6" in x] and not any("5.5" in x for x in got["first"]) and len(got["first"]) <= 6
    assert got["stays"] and any("Haiku 4.5" in x for x in got["all"]) and "not at max" in got["lacks"]
    assert got["log"] == ["opus#high", "claude-opus-5-5#high", "claude-opus-5-5"]
    assert not any("m-dumb" in x for x in got["main"]) and ["m-dumb" in x and "questions only" in x for x in got["off"]] == [True]
    assert any("House does not answer." in x and "This is its list of" in x for x in got["why"])


def test_a_line_of_the_page_s_own_is_not_remembered_as_a_model_and_an_empty_list_opens(page):  # noqa: F811
    got = page(LISTS + """
      globalThis.localStorage = (() => { const kept = {}; return { getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = String(v); }, removeItem: (k) => { delete kept[k]; } }; })();
      localStorage.setItem('film-desk.models', JSON.stringify(['step', 'as set', 'claude-opus-5-5']));
      const at = put('x', () => {});
      openModels(at, { title: 'Model', now: 'step', model: '', extra: [['step', 'Default', 'Claude']], done: (m) => log.push(m) });
      const list = rows().map(text);
      choose('Default');
      const kept = localStorage.getItem('film-desk.models');
      models.setLists({});
      openModels(at, { title: 'Model', only: 'other', now: 'other', done: (m) => log.push(m) });
      out({ list, log, kept, open: !!document.querySelector('.who-list') });
    """)
    assert not any("as set" in x or "Step" in x for x in got["list"]) and any("Opus 5.5" in x for x in got["list"])
    assert got["log"] == ["step"] and got["kept"].count("step") == 1 and got["open"]


def test_a_choice_is_named_in_full_and_one_that_is_gone_is_said(page):  # noqa: F811
    got = page(LISTS + """
      const name = (m) => models.modelName(m);
      out({ names: ['', 'opus', 'opus#high', 'claude-opus-5-5#low', 'claude-opus-9', 'other:m-1'].map(name),
            gone: ['opus', 'claude-opus-5-5', 'claude-opus-3', 'other:m-9', 'other:m-1'].map(models.notListed) });
    """)
    assert got["names"][:5] == ["Claude, account default", "Claude Opus", "Claude Opus, high", "Claude Opus 5.5, low", "Claude Opus 9"]
    assert got["names"][5].startswith("House (m-1") and got["gone"] == [False, False, False, True, False]  # Claude Code takes more than it lists
