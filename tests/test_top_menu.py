"""The top menu: the film and its scenes, each a row of pages (core/kinds.py MODES, nav.js modesFor)."""
from __future__ import annotations

import json

from test_find import NODE, page_code
from test_scene_view import JS
from film_production.core import kinds  # noqa: E402

KEYS = [k for k, _ in kinds.PAGES]


def test_the_groups_hold_every_page_once_each_in_the_order_of_the_pages():
    held = [k for _, _, pages in kinds.MODES for k in pages]
    assert sorted(held) == sorted(KEYS) and len(held) == len(set(held))
    for _, _, pages in kinds.MODES:
        assert list(pages) == [k for k in KEYS if k in pages]
    code = (JS / "main.js").read_text(encoding="utf-8")
    assert f"const IN_SCENE = {json.dumps(list(kinds.MODES[1][2]))};" in code  # the pages that keep the scene and the shot are the ones under Scene
    assert set(kinds.PAGE_IN_MODE) <= set(KEYS)


@NODE
def test_the_menu_marks_the_mode_of_each_page_and_goes_back_to_the_page_last_open(tmp_path):
    got = page_code(tmp_path, """
      const { modesFor, PAGE_LABELS, STEP_LABELS } = await import('./js/nav.js');
      out({
        marked: Object.fromEntries(['', ...DATA.slice(1)].map((t) => [t || 'film', modesFor(t).filter((m) => m.current).map((m) => m.label)])),
        first: modesFor('cut').map((m) => m.go),
        back: modesFor('cut', { film: 'script', scene: 'blockout' }).map((m) => m.go),
        labels: [PAGE_LABELS.film, PAGE_LABELS.shoot, STEP_LABELS.shoot],
      });
    """, KEYS)
    film, scene = ["Film"], ["Scene"]
    assert got["marked"] == {"film": film, "idea": film, "script": film, "assets": film, "storyboard": scene, "blockout": scene, "shoot": scene, "cut": scene}
    assert got["first"] == ["film", "storyboard"] and got["back"] == ["script", "blockout"]
    assert got["labels"] == ["Bar Sheet", "Takes", "Shoot"]
