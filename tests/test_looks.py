"""Tests for the desk's Pictures page on the server's side: what made a picture, looks as saved recipes, and the
presses that work from them. The ledger is changed through the desk's own ops; the workspace folder is a stand-in."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "tests"))

from film_production import fp, looks  # noqa: E402
from standin_comfy import INK, recipe  # noqa: E402
from test_film_desk import ok, pdesk, refused, touch  # noqa: E402,F401  (pdesk is a fixture)


def patch(d, rid, **fields) -> None:
    path = d.projects / "beta" / fp.LEDGER
    led = json.loads(path.read_text(encoding="utf-8"))
    next(e for e in led["library"] if e["id"] == rid).update(fields)
    path.write_text(json.dumps(led), encoding="utf-8")


def row(d, rid) -> dict:
    return next(e for e in d.get("/api/projects/beta/assets")[1]["library"] if e["id"] == rid)


def add_picture(d, name="made.png", **fields) -> str:
    touch(d.projects / "beta/refs" / name, b"\x89PNG\r\n\x1a\n" + name.encode())
    rid = ok(d, {"op": "ref.add", "file": f"refs/{name}", "about": "the hall"})["change"]["item"].split(":")[1]
    if fields:
        patch(d, rid, **fields)
    return rid


def made(**over) -> dict:
    return {"by": "still_run", "route": "krea2", "recipe": recipe(), "prompt": "a lighthouse", "references": [], "graph": True,
            "look": {"id": None, "title": looks.GUIDE_TITLE, "source": "guide", "of": None}, **over}


# --------------------------------------------------------------------------- E26: what made a picture
def test_a_picture_says_what_made_it_and_an_older_one_what_is_not_recorded(pdesk):  # noqa: F811
    d = pdesk
    old, new = add_picture(d, "old.png"), add_picture(d, made_with=made())
    m = row(d, old)["made"]
    assert m["by_run"] is False and [m[k] for k in ("prompt", "look", "seed", "route", "references", "settings")] == [None] * 6
    m = row(d, new)["made"]
    assert (m["prompt"], m["seed"], m["route"], m["references"], m["graph"]) == ("a lighthouse in fog", 77, "krea2", [], True)
    assert m["look"]["source"] == "guide" and m["settings"]["loras"] == [{"name": "ink_wash", "strength": 0.8}]


def test_the_two_presses_add_wanted_pictures(pdesk):  # noqa: F811
    d = pdesk
    src, old = add_picture(d, made_with=made(), scenes=["s01"]), add_picture(d, "old.png")
    out = ok(d, {"op": "ref.another", "id": src})
    new = row(d, out["change"]["item"].split(":")[1])
    assert (new["wanted"], new["prompt"], new["scenes"], new["like"]) == (True, "a lighthouse", ["s01"], src)
    assert new["look_now"]["source"] == "like" and new["look_now"]["settings"]["steps"] == 12
    out = ok(d, {"op": "ref.samelook", "id": src, "about": "a mill", "prompt": "a mill at noon", "scenes": []})
    new = row(d, out["change"]["item"].split(":")[1])
    assert (new["about"], new["prompt"], new["scenes"], new["look_now"]["of"]) == ("a mill", "a mill at noon", [], src)
    assert "was not recorded" in refused(d, {"op": "ref.samelook", "id": old, "about": "a mill"})
    refused(d, {"op": "ref.samelook", "id": src})
    refused(d, {"op": "ref.another", "id": "r404"})
    refused(d, {"op": "ref.another", "id": "../x"})


def test_a_wanted_picture_shows_the_guides_settings_until_a_look_is_chosen(pdesk):  # noqa: F811
    d = pdesk
    out = ok(d, {"op": "ref.want", "kind": "image", "about": "a car", "route": "krea2"})
    e = row(d, out["change"]["item"].split(":")[1])
    assert e["look_now"]["source"] == "guide" and e["look_now"]["settings"]["size"] == "1344x768" and "made" not in e
    out = ok(d, {"op": "ref.want", "kind": "audio", "about": "rain"})
    assert "look_now" not in row(d, out["change"]["item"].split(":")[1])
