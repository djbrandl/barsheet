"""The top menu: three modes, each a row of pages (core/kinds.py MODES, nav.js modesFor)."""
from __future__ import annotations

from test_find import NODE, page_code
from film_production.core import kinds  # noqa: E402

KEYS = [k for k, _ in kinds.PAGES]


def test_the_modes_hold_every_page_once_and_follow_the_order_of_the_pages():
    held = [k for _, _, pages in kinds.MODES for k in pages]
    assert sorted(held) == sorted(KEYS) and len(held) == len(set(held))
    at = 0  # each mode is the next stretch of PAGES; inside one the row has its own order (Takes before Assets)
    for _, _, pages in kinds.MODES:
        assert set(pages) == set(KEYS[at:at + len(pages)])
        at += len(pages)
    assert set(kinds.PAGE_IN_MODE) <= set(KEYS)


@NODE
def test_the_menu_marks_the_mode_of_each_page_and_goes_back_to_the_page_last_open(tmp_path):
    got = page_code(tmp_path, """
      const { modesFor, PAGE_LABELS, STEP_LABELS } = await import('./js/nav.js');
      out({
        marked: Object.fromEntries(['', ...DATA.slice(1)].map((t) => [t || 'film', modesFor(t).filter((m) => m.current).map((m) => m.label)])),
        first: modesFor('cut').map((m) => m.go),
        back: modesFor('cut', { write: 'script', shoot: 'assets' }).map((m) => m.go),
        labels: [PAGE_LABELS.film, PAGE_LABELS.shoot, STEP_LABELS.shoot],
      });
    """, KEYS)
    write, shoot = ["Write & Board"], ["Shoot"]
    assert got["marked"] == {"film": write, "idea": write, "script": write, "storyboard": write, "assets": shoot, "blockout": shoot, "shoot": shoot, "cut": ["Cut & Ship"]}
    assert got["first"] == ["film", "shoot", "cut"] and got["back"] == ["script", "assets", "cut"]
    assert got["labels"] == ["Bar Sheet", "Takes", "Shoot"]
