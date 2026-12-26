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
  const choose = (words) => rows().find((x) => text(x).includes(words)).fire('click');
"""


def test_the_arrow_lists_who_can_do_it_and_the_one_chosen_does_that_press_alone(page):  # noqa: F811
    got = page(SET + """
      const b = put(act('write_ai', 'Have it written'), () => log.push(models.chosenNow()));
      open(b);
      const list = rows().map(text);
      const before = log.length;
      choose('House');
      const closed = !document.querySelector('.who-list');
      await rest();
      b.fire('click');
      b.fire('keydown', { key: 'ArrowDown' });
      out({ list, before, closed, log, keys: !!document.querySelector('.who-list'), none: [arrow(put(act('save', 'Save'), () => {})), arrow(put(plain(act('write_ai', 'Open')), () => {}))] });
    """)
    assert any(x.startswith("House") and "stays on this PC" in x for x in got["list"]) and "Set up another" in got["list"][-1]
    assert (got["before"], got["closed"], got["keys"]) == (0, True, True)
    assert got["log"][0].startswith("other") and got["log"][1] is None and got["none"] == [None, None]


def test_a_choice_holds_through_the_dialog_the_press_opened_and_no_longer(page):  # noqa: F811
    got = page(SET + """
      let m;
      const b = put(byAi('Say what to change'), () => { m = modal({ title: 'What?', body: 'x', actions: [{ label: act('write_ai', 'Send'), onClick: (close) => { close(); log.push([models.chosenNow(), models.ai()]); } }] }); });
      open(b); choose('House');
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
      open(b); choose('House');
      await rest(60);
      const failing = put(byAi('Fail'), async () => { await rest(5); throw new Error('x'); });
      process.on('unhandledRejection', () => {});
      open(failing); choose('House');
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
