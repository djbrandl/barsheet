"""Every name the page's own modules use is there: a name that is declared nowhere fails only when the press that needs it is pressed. Read with the
parser that node carries (js_names.cjs), so no package is needed."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from test_find import NODE, REPO

pytestmark = NODE


def read(folder) -> dict:
    done = subprocess.run(["node", "--expose-internals", "--no-warnings", str(Path(__file__).with_name("js_names.cjs")), str(folder)], capture_output=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_no_module_of_the_page_uses_a_name_that_is_nowhere():
    got = read(REPO / "scripts/film_production/desk/static/js")
    assert got["undefined"] == [] and got["missing"] == []


def test_the_reading_finds_a_name_that_is_nowhere_and_one_nobody_uses(tmp_path):
    (tmp_path / "a.js").write_text("import { b, gone } from './b.js';\nconst idle = 1;\nexport const go = ({ x = b } = {}) => { for (const y of x) lost(y, gone); };\n", encoding="utf-8")
    (tmp_path / "b.js").write_text("export const b = [];\nexport function never() {}\n", encoding="utf-8")
    got = read(tmp_path)
    assert [x.split()[-1] for x in got["undefined"]] == ["lost"] and len(got["missing"]) == 1 and [x.split()[-1] for x in got["unused"]] == ["idle"]
    assert any("never" in x for x in got["alone"])
