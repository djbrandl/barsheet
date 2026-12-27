"""States shown as marks: what a mark says to who cannot see it, and the dropdown whose lines carry marks (picker.js). The desk's own modules
in node on a stand-in page (page_dom.js)."""
from test_find import NODE
from test_pictures_page import page  # noqa: F401  (a fixture)

pytestmark = NODE

SET = """
  const heard = {};
  Object.assign(globalThis, { innerWidth: 1200, addEventListener: (n, f) => { (heard[n] ||= new Set()).add(f); }, removeEventListener: (n, f) => { if (heard[n]) heard[n].delete(f); } });
  const press = (key) => { for (const f of [...(heard.keydown || [])]) f({ key, preventDefault() {}, stopImmediatePropagation() {} }); };
  const kinds = await import('./js/kinds.js');
  const { listPick, versionSelect } = await import('./js/picker.js');
  const { setNames } = await import('./js/names.js');
  const label = (x) => x.getAttribute('aria-label');
  const list = () => document.querySelector('.lp-list');
  const rows = () => list().querySelectorAll('.who-row');
"""


def test_a_mark_alone_is_read_aloud_and_one_beside_its_words_is_not(page):  # noqa: F811
    got = page(SET + """
      setNames({ 'line:s01/l01': { n: 1, name: 'x', state: 'recorded' } });
      const seen = (m) => [m.className, m.title, label(m), m.getAttribute('aria-hidden')];
      out({ alone: seen(kinds.mark('line:s01/l01', true)), beside: seen(kinds.mark('line:s01/l01')), none: kinds.mark('line:s01/l09'),
        bar: label(kinds.meter(1, 4, '1 of 4 recorded')), fill: kinds.meter(1, 4, '').querySelector('i').style.width, key: text(kinds.marksKey()) });
    """)
    assert got["alone"] == ["mk done drawn", "recorded", "recorded", None] and got["beside"][2:] == [None, "true"]
    assert got["none"] is None and got["bar"] == "1 of 4 recorded" and got["fill"] == "25%"
    assert "Waits for you" in got["key"] and "A line: recorded" in got["key"]


def test_a_dropdown_shows_the_marks_of_its_lines_and_answers_the_keys(page):  # noqa: F811
    got = page(SET + """
      const chosen = [];
      const mark = (state) => () => kinds.markOf('line', state, false);
      const p = listPick('Line', [{ value: 'new', words: 'A new line' }, { head: 'Scene 1' },
        { value: 'a', lead: 'Tailor', words: 'Hold still.', said: 'recorded', mark: mark('recorded') },
        { value: 'b', lead: 'Client', words: 'I never move.', said: 'not recorded yet', mark: mark('not_recorded') }], 'a', (v) => chosen.push(v));
      document.body.appendChild(p.el);
      const shut = [label(p.el), p.el.querySelector('.mk').title];
      p.el.fire('click');
      const open = rows().map((x) => [label(x), x.getAttribute('aria-selected'), !!x.querySelector('.mk')]);
      press('ArrowDown');
      const down = label(document.activeElement);
      press('t');
      const typed = label(document.activeElement);
      press('Escape');
      const escaped = [!!list(), document.activeElement === p.el, chosen.length];
      p.el.fire('click'); p.el.fire('click');
      const twice = !!list();
      p.el.fire('click'); rows()[2].click();
      out({ shut, open, down, typed, escaped, twice, chosen, now: [p.value(), label(p.el), !!list()], left: heard.keydown.size });
    """)
    assert got["shut"] == ["Line: Tailor, Hold still., recorded", "recorded"]
    assert got["open"] == [["A new line", "false", False], ["Tailor, Hold still., recorded", "true", True], ["Client, I never move., not recorded yet", "false", True]]
    assert got["down"].startswith("Client") and got["typed"].startswith("Tailor") and got["escaped"] == [False, True, 0] and got["twice"] is False
    assert got["chosen"] == ["b"] and got["now"] == ["b", "Line: Client, I never move., not recorded yet", False] and got["left"] == 0


def test_the_versions_say_by_mark_which_is_in_use_and_which_was_kept(page):  # noqa: F811
    got = page(SET + """
      const el = versionSelect([{ v: 'v3' }, { v: 'v2', mark: 'kept' }, { v: 'v1', mark: 'rejected' }], 'v2', 'v3', 'Versions of the script', () => {});
      document.body.appendChild(el);
      el.fire('click');
      out(rows().map((x) => [text(x), x.querySelectorAll('.mk').map((m) => m.title), label(x)]));
    """)
    assert got == [["Version 3", ["In use"], "Version 3, in use"], ["Version 2", ["Kept"], "Version 2, kept"], ["Version 1", ["Rejected"], "Version 1, rejected"]]
