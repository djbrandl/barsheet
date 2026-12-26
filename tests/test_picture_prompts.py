"""Tests for a wanted picture's words: the nine fields of a Krea 2 prompt, the check against the workspace's guide, and a
picture the director makes by hand. The workspace folder is a stand-in; no folder is opened."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import zipfile

import pytest

from world_file import read_world  # noqa: E402
from test_looks import REPO, add_picture, home, look, patch, row  # noqa: F401  (home is a fixture; it sets the paths)
from film_production import fp, krea_prompt as kp  # noqa: E402
from standin_comfy import recipe  # noqa: E402
from test_film_desk import ok, pdesk, refused, touch  # noqa: E402,F401

SAME = {"Sec-Fetch-Site": "same-origin"}
WORDS = {  # one that passes, written to the guide
    "camera": "Captured from eye level in a medium shot, a 62yo woman bends over a stove.",
    "head": "Her head is turned to the left, her gaze on the pot.", "hair": "Grey hair in one plait over the right shoulder.",
    "skin": "Lined skin, a thin scar on the chin. A stocky build.", "clothing": "She wears a brown wool dress under a linen apron.",
    "arms": "Her right hand holds a ladle, the left rests on the rail.", "background": "A tiled wall behind her, a window on the left.",
    "light": "Daylight falls in from the left and leaves soft shadows on the right.", "capture": "A 35mm film photograph with fine grain."}


def want(d, **fields) -> str:
    body = {"op": "ref.want", "kind": "image", "about": "the kitchen", "route": "krea2", **fields}
    return ok(d, body)["change"]["item"].split(":")[1]


# --------------------------------------------------------------------------- E31: nine fields, one prompt
def test_the_nine_fields_are_saved_and_sent_as_one_prompt(pdesk):  # noqa: F811
    d, rid = pdesk, want(pdesk)
    ok(d, {"op": "ref.set", "id": rid, "fields": WORDS})
    e = row(d, rid)
    assert e["prompt"] == " ".join(WORDS.values()) and e["write"] == {"fields": WORDS, "kept": True, "of": kp.text_mark(e["prompt"]), "check": []}
    ok(d, {"op": "ref.set", "id": rid, "fields": {"light": "One lamp above, hard shadows below"}})  # the others stay
    e = row(d, rid)
    assert e["prompt"].endswith("grain.") and "One lamp above, hard shadows below. A 35mm" in e["prompt"] and WORDS["hair"] in e["prompt"]
    ok(d, {"op": "ref.set", "id": rid, "fields": dict.fromkeys(WORDS, "")})
    left = next(x for x in d.ledger("beta")["library"] if x["id"] == rid)
    assert left["prompt"] is None and "prompt_fields" not in left


def test_a_prompt_changed_as_one_text_is_split_again(pdesk):  # noqa: F811
    d, rid = pdesk, want(pdesk, prompt="A wide shot of a mill at eye level. Low sun from the right. Trees on the left.")
    e = row(d, rid)["write"]
    assert e["kept"] is False and (e["fields"]["camera"], e["fields"]["head"]) == ("A wide shot of a mill at eye level.", "")
    ok(d, {"op": "ref.set", "id": rid, "fields": WORDS})
    ok(d, {"op": "ref.set", "id": rid, "prompt": "A mill."})
    e = row(d, rid)
    assert e["prompt"] == "A mill." and e["write"]["kept"] is False and e["write"]["fields"]["hair"] == ""
    assert "prompt_fields" not in next(x for x in d.ledger("beta")["library"] if x["id"] == rid)


@pytest.mark.parametrize("text", [
    "", "a mill", "A mill. A 34yo man stands. His hair is red. Light falls from the left", "one, two hands, a wall, soft light",
    "Dr. Hale waits. She said \"Go.\" Then left.", "a hall,\none lamp"])
def test_no_word_is_lost_in_the_split(text):
    got = kp.split(text)
    assert sorted(" ".join(got.values()).replace(",", " ").split()) == sorted(text.replace(",", " ").split()) and tuple(got) == kp.FIELDS


def test_an_empty_prompt_is_prefilled_from_what_the_world_says(pdesk):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "The housekeeper, 60yo. Grey hair in a plait. She wears a brown dress."})
    ok(d, {"op": "location.set", "name": "Mill", "about": "A stone mill with a wheel on the left"})
    ok(d, {"op": "lock.add", "kind": "light", "owner": "Mill", "title": "low sun", "text": "low sun from the right"})
    rid = want(d, cast=["Mara"], locations=["Mill"])
    e = row(d, rid)
    f = e["write"]["fields"]
    assert f["camera"].startswith("the kitchen. Mara: The housekeeper") and "Grey hair" in f["hair"] and "brown dress" in f["clothing"]
    assert (f["background"], f["light"], f["capture"]) == ("A stone mill with a wheel on the left", "low sun from the right", "")
    assert (e["prompt"], e["write"]["kept"], e["write"]["check"]) == (None, False, None)  # shown, not saved


def test_the_prefill_takes_what_the_picture_names_and_what_its_scene_says(pdesk):  # noqa: F811
    d = pdesk
    ok(d, {"op": "cast.set", "name": "Mara", "about": "The housekeeper, 60yo. Grey hair in a plait. She wears a brown dress."})
    ok(d, {"op": "location.set", "name": "Mill", "about": "A stone mill. A wheel on the left. Low sun falls through the door."})
    ok(d, {"op": "lock.add", "kind": "lens", "title": "lens", "text": "Shot on a 40mm lens with fine grain"})
    rid = want(d, about="Mara at the mill")  # tagged with neither
    f = row(d, rid)["write"]["fields"]
    assert f["camera"] == "Mara at the mill. Mara: The housekeeper, 60yo." and f["hair"] == "Grey hair in a plait."
    assert (f["background"], f["light"]) == ("A stone mill. A wheel on the left.", "Low sun falls through the door.")
    assert f["capture"] == "Shot on a 40mm lens with fine grain" and f["arms"] == ""
    sid = d.app.load("beta")[0].data["scenes"][0]["id"]
    ok(d, {"op": "continuity.set", "sid": sid, "time": "dusk", "scene_props": "a broken millstone"})
    ok(d, {"op": "continuity.set", "sid": sid, "cast": "Mara", "wardrobe": "a grey oilskin coat", "props": "a storm lantern", "injuries": "a cut on the cheek"})
    ok(d, {"op": "ref.set", "id": rid, "scenes": [sid]})
    f = row(d, rid)["write"]["fields"]
    assert (f["clothing"], f["arms"], f["skin"]) == ("A grey oilskin coat", "With a storm lantern", "A cut on the cheek")
    assert f["light"].startswith("It is dusk. Low sun") and f["background"].endswith("on the left. A broken millstone")
    assert next(x for x in d.ledger("beta")["library"] if x["id"] == rid).get("prompt") is None


SCENE = {"time": "", "scene_props": "", "cast": {}, "places": set()}


@pytest.mark.parametrize("entry, scenes, want_", [
    ({"about": "Millicent waves"}, [], {"camera": "Millicent waves", "background": ""}),                       # a name inside a word
    ({"about": "a door"}, [{**SCENE, "places": {"Mill"}}], {"background": "A mill"}),                          # the one place of its scenes
    ({"about": "a door"}, [{**SCENE, "places": {"Mill", "Hall"}}], {"background": ""}),                       # two: not chosen for them
    ({"about": "a door"}, [{**SCENE, "time": "dusk"}, {**SCENE, "time": "night"}], {"light": ""}),            # they do not agree
    ({"about": "a door"}, [{**SCENE, "time": "Dusk."}, {**SCENE, "time": "dusk"}, SCENE], {"light": "It is dusk."}),
    ({"about": "Hall"}, [], {"background": "A long hall, tall windows", "light": "low sun from the right"}),  # one sentence, by phrase
    ({"about": "Mara and Zed", "cast": ["Mara", 5]}, [], {"hair": "Mara: Grey hair. Zed: Red hair."}),
])
def test_the_prefill_makes_nothing_up(entry, scenes, want_):
    cast = {"Mara": {"about": "A woman. Grey hair."}, "Zed": {"about": "A man. Red hair."}}
    places = {"Mill": {"about": "A mill"}, "Hall": {"about": "A long hall, low sun from the right, tall windows"}}
    got = kp.prefill(entry, cast, places, [], scenes)
    assert {k: got[k] for k in want_} == want_


def test_a_save_of_the_prompt_answers_with_its_check(pdesk):  # noqa: F811
    d, rid = pdesk, want(pdesk)
    assert ok(d, {"op": "ref.set", "id": rid, "fields": WORDS})["check"] == []
    got = ok(d, {"op": "ref.set", "id": rid, "fields": {"light": "a lamp above"}})["check"]
    assert [(x["field"], x["says"]) for x in got] == [("light", "It says nothing about the shadows.")]
    assert "check" not in ok(d, {"op": "ref.set", "id": rid, "tags": ["hall"]})


def test_hair_and_skin_share_one_slot_of_the_guide_and_each_shows_its_part(tmp_path):
    f = tmp_path / kp.GUIDE
    f.parent.mkdir(parents=True)
    slots = ["Camera.", "Head.", "Hair, then skin and what is on it (jewellery, scars).", "Body build.", "Clothing.", "Arms.", "Back.", "Light.", "End."]
    write = lambda: f.write_text("## Order of a new prompt\n\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(slots, 1)), encoding="utf-8")  # noqa: E731
    write()
    got = kp.guide(tmp_path)
    assert (got["hair"], got["skin"]) == ("Hair.", "Skin and what is on it (jewellery, scars). Body build.")
    slots[2] = "Hair and skin."  # said another way: both show the whole line
    write()
    os.utime(f, (1, 1))
    got = kp.guide(tmp_path)
    assert (got["hair"], got["skin"]) == ("Hair and skin.", "Hair and skin. Body build.")


@pytest.mark.parametrize("given, said", [
    ({"camera": "a mill", "mood": "sad"}, "'mood' is not one of the nine fields"), ({"camera": "x" * 1501}, "too long"),
    ({"camera": 5}, "names, each with its words"), ({}, "names, each with its words"), ("a mill", "names, each with its words"),
    ({"camera": "x" * 20000}, "too long")])
def test_fields_that_cannot_be_are_refused(pdesk, given, said):  # noqa: F811
    rid = want(pdesk, prompt="A mill.")
    assert said in refused(pdesk, {"op": "ref.set", "id": rid, "fields": given})
    assert row(pdesk, rid)["prompt"] == "A mill."


def test_another_route_has_no_nine_fields(pdesk):  # noqa: F811
    d, rid = pdesk, want(pdesk, route="nano-banana-3")
    assert row(d, rid)["write"] is None
    assert "not a picture on the Krea 2 route" in refused(d, {"op": "ref.set", "id": rid, "fields": WORDS})
    assert "not both" in refused(d, {"op": "ref.set", "id": want(d), "fields": WORDS, "prompt": "x"})


@pytest.mark.parametrize("odd", [5, [], {"camera": 5}, {"other": "x"}, None, {"camera": ["x"]}])
def test_an_odd_record_of_the_fields_reads_as_the_prompt(pdesk, odd):  # noqa: F811
    rid = want(pdesk, prompt="A mill.")
    patch(pdesk, rid, prompt_fields=odd)
    assert row(pdesk, rid)["write"]["fields"]["camera"] == "A mill."


@pytest.mark.parametrize("odd", [{"prompt": 5}, {"prompt": ["a"]}, {"about": 5}, {"cast": "Mara"}, {"cast": [5]}, {"cast": 5}, {"locations": 5}, {"scenes": 5}, {"scenes": [5]},
                                 {"locations": {"a": 1}}, {"like": "r001"}, {"look": 5}, {"made_with": {"by": "hand", "references": [5]}}])
@pytest.mark.parametrize("route", ["krea2", "nano-banana-3"])
def test_an_odd_value_written_by_hand_stays_with_its_picture(pdesk, route, odd):  # noqa: F811
    d, rid = pdesk, want(pdesk, prompt="A mill.", route=route)
    patch(d, rid, **odd)
    assert row(d, rid)["wanted"] is True and d.get("/api/projects/beta/model")[0] == 200
    d.app.open_folder = lambda folder: True
    for ask in ("hand", "still"):
        code, got, _ = d.post(f"/api/projects/beta/{ask}/prepare", {"id": rid}, headers=SAME)
        assert code in (200, 400, 409) and "Traceback" not in str(got)


def test_another_like_it_keeps_the_fields(pdesk):  # noqa: F811
    d = pdesk
    prompt = kp.join(WORDS)
    src = add_picture(d, prompt=prompt, prompt_fields=WORDS, made_with={
        "by": "still_run", "route": "krea2", "recipe": recipe(), "prompt": prompt, "references": [], "graph": True, "look": {}})
    new = ok(d, {"op": "ref.another", "id": src})["change"]["item"].split(":")[1]
    assert row(d, new)["write"]["kept"] is True and row(d, new)["prompt"] == prompt


# --------------------------------------------------------------------------- E32: the check against the guide
@pytest.mark.parametrize("change, field, says", [
    ({"light": "Soft light, faint shadows."}, "light", "no direction"), ({"light": "Lit from the left."}, "light", "nothing about the shadows"),
    ({"camera": "A 62yo woman at a stove, wide shot."}, "camera", "no camera angle"), ({"camera": "At eye level, a stove."}, "camera", "no framing"),
    ({"background": "A tiled wall."}, "background", "no object a side"), ({"arms": "She stands."}, "arms", "no arm or hand"),
    ({"capture": "A masterpiece, 8k."}, "capture", "names nothing a camera sees"), ({"hair": ""}, "hair", "Nothing is written"),
    ({"camera": "Eye level, medium shot of a 62 year old woman."}, "camera", "like 34yo"), ({"skin": "(freckles:1.3) on the nose"}, "skin", "not tags or weights"),
    ({"capture": "The 8score style."}, "capture", "watermark")])
def test_a_failing_field_is_named(change, field, says):
    assert kp.check(WORDS) == []
    rows = kp.check({**WORDS, **change})
    assert [x["field"] for x in rows] == [field] and says in rows[0]["says"] and not kp.passes(rows)


def test_a_picture_with_nobody_in_it_needs_no_person():
    place = {k: v for k, v in WORDS.items() if k not in kp.PERSON} | {"camera": "A wide shot from eye level of a mill."}
    place["background"] = "A tiled wall, a window on the left."
    assert kp.check(place) == [] and {x["field"] for x in kp.check(place, someone=True)} == set(kp.PERSON)
    r = recipe(sampler={**recipe()["sampler"], "cfg": 1})
    (note,) = kp.check(place, recipe=r)
    assert note["note"] and "negative prompt does nothing" in note["says"] and kp.passes([note])


def test_the_check_is_said_by_the_tool_and_on_the_page(pdesk, capsys):  # noqa: F811
    d, rid = pdesk, want(pdesk, prompt="A mill.")
    lines = ok(d, {"op": "ref.set", "id": rid, "fields": {**WORDS, "light": "Soft."}})["lines"]
    assert any(x.startswith("fails light (Light): It gives the light no direction") for x in lines) and "does not pass the Krea guide" in lines[-1]
    assert {x["field"] for x in row(d, rid)["write"]["check"]} == {"light"}
    p = d.projects / "beta"
    before = (p / fp.LEDGER).read_bytes()
    capsys.readouterr()
    assert fp.main(["ref", str(p), "check", rid]) == 0 and "does not pass" in capsys.readouterr().out
    assert fp.main(["ref", str(p), "check", rid, "--about", "x"]) == 1 and (p / fp.LEDGER).read_bytes() == before
    assert fp.main(["ref", str(p), "check", want(d)]) == 1  # no prompt


def test_the_guides_own_words_stand_under_each_field(pdesk, tmp_path, monkeypatch):  # noqa: F811
    got = pdesk.get("/api/krea-guide")[1]
    words = {x["key"]: x["words"] for x in got["fields"]}
    assert got["there"] and tuple(words) == kp.FIELDS and all(words.values())
    assert words["hair"].startswith("Hair") and "**" not in str(words)
    desks = pdesk.app.krea_guide.__func__.__globals__["fp"].krea_prompt  # the desk's own copy of the module
    own = desks.guide
    monkeypatch.setattr(desks, "guide", lambda: own(tmp_path))
    f = tmp_path / kp.GUIDE
    f.parent.mkdir(parents=True)
    f.write_text("# Prompting Krea 2\n\n## Order of a new prompt\n\n1. One.\n", encoding="utf-8")  # its list changed
    assert pdesk.get("/api/krea-guide")[1]["there"] is False
    f.unlink()
    got = pdesk.get("/api/krea-guide")[1]
    assert got["there"] is False and [x["words"] for x in got["fields"]] == [""] * 9


def test_a_draft_can_be_asked_for_a_wanted_picture(pdesk):  # noqa: F811
    app, rid = pdesk.app, want(pdesk)
    said = app.routine_line("beta", f"Draft the routine krea-prompt for {rid}.")
    assert f"for the wanted picture {rid}" in said and "pipelines/film/routines/krea-prompt.md" in said
    there = add_picture(pdesk)
    with pytest.raises(Exception, match="or wanted picture"):
        app.routine_line("beta", f"Draft the routine krea-prompt for {there}.")


# --------------------------------------------------------------------------- E34: made by hand
@pytest.fixture
def hand(pdesk):  # noqa: F811
    """A wanted picture on the by-hand route with Mara's sheet and the Mill's plate, and what the desk opened."""
    d, p = pdesk, pdesk.projects / "beta"
    d.opened = []
    d.app.open_folder = lambda folder: d.opened.append(folder) or True
    for name in ("mara.png", "mill.png"):
        touch(p / "refs" / name, b"\x89PNG\r\n\x1a\n" + name.encode())
    ok(d, {"op": "cast.set", "name": "Mara", "sheet": "refs/mara.png"})
    ok(d, {"op": "location.set", "name": "Mill", "plate": "refs/mill.png"})
    d.rid = want(d, route="nano-banana-3", prompt="The Mill at dusk, Mara at its door", cast=["Mara"], locations=["Mill"])
    return d


def prepare(d, rid, headers=SAME):
    return d.post("/api/projects/beta/hand/prepare", {"id": rid}, headers=headers)[:2]


def test_one_press_lays_out_the_words_and_the_references(hand):
    d, p = hand, hand.projects / "beta"
    before = (p / fp.LEDGER).read_bytes()
    code, got = prepare(d, d.rid)
    folder = p / "by_hand" / d.rid
    assert code == 200 and got == {"folder": fp.posix(folder), "opened": True, "references": ["Mill's plate", "Mara's sheet"]}  # the prompt's order
    assert d.opened == [folder] and (p / fp.LEDGER).read_bytes() == before
    assert sorted(x.name for x in folder.iterdir()) == ["01_Mill_plate.png", "02_Mara_sheet.png", "prepared.json", "prompt.txt"]
    assert (folder / "prompt.txt").read_text(encoding="utf-8") == "The Mill at dusk, Mara at its door\n"
    assert (folder / "02_Mara_sheet.png").read_bytes() == (p / "refs/mara.png").read_bytes()


@pytest.mark.parametrize("name, data, director, turn", [
    ("fake_api_key.txt", b"FAKE", [], []), ("key.png", b"FAKE", [], []),  # a world that came as an archive names any file of this PC
    ("photo.png", b"\x89PNG\r\n\x1a\nphoto", ["01_Mill_plate.png", "02_Mara_sheet.png"], ["01_Mill_plate.png"])])
def test_only_pictures_go_along_and_a_turn_gets_the_worlds_own(hand, tmp_path, monkeypatch, name, data, director, turn):
    d, p, away = hand, hand.projects / "beta", tmp_path / "away" / name
    touch(away, data)
    led = read_world(p)
    led["bible"]["cast"]["Mara"]["sheet"] = away.as_posix()
    if not director:
        led["bible"]["locations"]["Mill"]["plate"] = away.as_posix()
    (p / fp.LEDGER).write_text(json.dumps(led), encoding="utf-8")
    laid = lambda: sorted(x.name for x in (p / "by_hand" / d.rid).iterdir() if x.name[:2].isdigit())  # noqa: E731
    assert fp.main(["ref", str(p), "prepare", d.rid]) == 0 and laid() == director
    monkeypatch.setenv(fp.PANEL_MARK, "1")
    assert fp.main(["ref", str(p), "prepare", d.rid]) == 0 and laid() == turn


def test_a_second_press_replaces_what_the_first_laid_out_and_nothing_else(hand):
    d, folder = hand, hand.projects / "beta/by_hand" / hand.rid
    prepare(d, d.rid)
    (folder / "from_gemini.png").write_bytes(b"theirs")
    ok(d, {"op": "ref.set", "id": d.rid, "locations": [], "prompt": "Mara alone"})
    assert prepare(d, d.rid)[1]["references"] == ["Mara's sheet"]
    assert sorted(x.name for x in folder.iterdir()) == ["01_Mara_sheet.png", "from_gemini.png", "prepared.json", "prompt.txt"]
    listed = json.loads((folder / "prepared.json").read_text(encoding="utf-8"))
    (folder / "prepared.json").write_text(json.dumps({**listed, "references": [{"what": "x", "path": "x", "copy": "from_gemini.png"},
                                                                               {"what": "x", "path": "x", "copy": "../../production.json"}]}), encoding="utf-8")
    prepare(d, d.rid)
    assert (folder / "from_gemini.png").read_bytes() == b"theirs" and (d.projects / "beta" / fp.LEDGER).is_file()


def test_the_source_pictures_of_a_real_design_go_along(hand):
    d = hand
    src, own = add_picture(d), add_picture(d, "own.png")
    ok(d, {"op": "cast.set", "name": "Mara", "real": "Hollow Harbour", "real_refs": [src]})
    ok(d, {"op": "ref.set", "id": d.rid, "real": "Hollow Harbour", "real_refs": [own, src]})
    want_ = ["Mill's plate", "Mara's sheet", f"source picture {src}", f"source picture {own}"]  # each once
    assert prepare(d, d.rid)[1]["references"] == want_
    assert fp.main(["ref", str(d.projects / "beta"), "another", src]) == 0  # and one like a real design is marked as it is
    assert "real" not in fp.library_of(fp.Ledger(str(d.projects / "beta")).load().data)[-1]
    ok(d, {"op": "ref.set", "id": own, "real": "Hollow Harbour", "real_refs": [src]})
    assert fp.main(["ref", str(d.projects / "beta"), "another", own]) == 0
    new = fp.library_of(fp.Ledger(str(d.projects / "beta")).load().data)[-1]
    assert (new["real"], new["real_refs"]) == ("Hollow Harbour", [src])


def test_the_face_goes_along_with_every_other_picture_of_its_cast_member(hand):
    """The face alone, once it is made; not a wanted one, not one that shows two people, and never with itself."""
    d, p = hand, hand.projects / "beta"
    face = want(d, route="nano-banana-3", prompt="Mara's face", cast=["Mara"], tags=["face", "reference-set"])
    both = add_picture(d)
    ok(d, {"op": "ref.set", "id": both, "cast": ["Mara"], "tags": ["reference-set"]})  # of the set, and no face
    assert prepare(d, d.rid)[1]["references"] == ["Mill's plate", "Mara's sheet"]
    assert prepare(d, face)[1]["references"] == ["Mara's sheet"]
    touch(p / "refs/_inbox/face.png", b"\x89PNG\r\n\x1a\nface")
    ok(d, {"op": "ref.fill", "id": face, "file": "refs/_inbox/face.png"})
    assert prepare(d, d.rid)[1]["references"] == ["Mill's plate", "Mara's face", "Mara's sheet"]


def test_a_draft_of_the_pictures_is_asked_for_one_cast_member_or_place(hand):
    d, line = hand, hand.app.routine_line
    assert d.post("/api/projects/beta/cast", {"name": "The Old Man"}, headers=SAME)[0] == 200
    for who, what in (("cast:The Old Man", "the cast member"), ("location:Mill", "the place")):
        said = line("beta", f"Draft the routine asset-pictures for {who}.")
        assert f"for {what} {who}" in said and "pipelines/film/routines/asset-pictures.md" in said
    with pytest.raises(Exception, match="no such film, scene, cast member, place"):
        line("beta", "Draft the routine asset-pictures for cast:Nobody.")
    want(d, route="nano-banana-3", prompt="his face", cast=["The Old Man"], tags=["face", "reference-set"])
    with pytest.raises(Exception, match="There is a set of pictures already"):
        line("beta", "Draft the routine asset-pictures for cast:The Old Man.")


def test_with_nothing_to_attach_no_folder_is_opened(hand):
    d = hand
    (d.projects / "beta/refs/mara.png").unlink()  # its file is gone
    rid = want(d, route="by-hand", prompt="a mill", cast=["Mara"])
    assert prepare(d, rid)[1]["references"] == [] and prepare(d, rid)[1]["opened"] is False and d.opened == []


def test_what_cannot_be_prepared_is_refused_and_nothing_is_written(hand):
    d = hand
    for rid, said in ((want(d, route="nano-banana-3"), "no prompt yet"), (want(d, prompt="a mill"), "not made by hand"),
                      (add_picture(d), "already has its file"), ("r404", ""), ("../x", "must be an id"), (5, "must be an id")):
        code, got = prepare(d, rid)
        assert code == 400 and said in got["error"], rid
    assert prepare(d, d.rid, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403 and prepare(d, d.rid, headers={})[0] == 403
    assert d.opened == [] and not (d.projects / "beta/by_hand").exists()


def test_words_that_changed_since_the_page_was_read_are_not_put_on_record(hand):
    d = hand
    post = lambda words: d.post("/api/projects/beta/hand/prepare", {"id": d.rid, "prompt": words}, headers=SAME)[:2]  # noqa: E731
    ok(d, {"op": "ref.set", "id": d.rid, "prompt": "Mara alone"})
    code, got = post("The Mill at dusk, Mara at its door")
    assert code == 409 and "changed since the page was read" in got["error"]
    assert d.opened == [] and not (d.projects / "beta/by_hand").exists()
    assert post("Mara alone")[0] == 200


def test_a_copy_open_in_another_program_is_said(hand, monkeypatch):
    d, p = hand, hand.projects / "beta"
    prepare(d, d.rid)
    monkeypatch.setattr(fp.Path, "unlink", lambda self, missing_ok=False: (_ for _ in ()).throw(PermissionError("held")))
    with pytest.raises(fp.UserError, match="open in another program"):
        L = fp.Ledger(str(p)).load()
        fp.prepare_by_hand(L, fp.find_ref(L.data, d.rid))


def test_the_picture_dropped_back_fills_its_entry_and_keeps_what_was_laid_out(hand):
    d, p = hand, hand.projects / "beta"
    prepare(d, d.rid)
    ok(d, {"op": "ref.set", "id": d.rid, "about": "the mill, evening"})
    touch(p / "refs/_inbox/result.png", b"\x89PNG\r\n\x1a\nresult")
    ok(d, {"op": "ref.fill", "id": d.rid, "file": "refs/_inbox/result.png", "surface": "Gemini app", "uses": 3})
    e = row(d, d.rid)
    m = e["made"]
    assert e["wanted"] is False and (m["by_run"], m["by_hand"], m["prompt"], m["route"]) == (False, True, "The Mill at dusk, Mara at its door", "nano-banana-3")
    assert m["references"] == ["refs/mill.png", "refs/mara.png"] and (e["surface"], e["uses"]) == ("Gemini app", 3)
    new = ok(d, {"op": "ref.another", "id": d.rid})["change"]["item"].split(":")[1]
    e = row(d, new)
    assert (e["route"], e["prompt"], e["wanted"]) == ("nano-banana-3", "The Mill at dusk, Mara at its door", True)


def test_a_picture_filled_without_the_press_has_nothing_on_record(hand):
    d, p = hand, hand.projects / "beta"
    prepare(d, d.rid)
    shutil.rmtree(p / "by_hand")  # the folder went, or was never made
    touch(p / "refs/_inbox/result.png", b"\x89PNG\r\n\x1a\nresult")
    ok(d, {"op": "ref.fill", "id": d.rid, "file": "refs/_inbox/result.png"})
    assert row(d, d.rid)["made"]["references"] is None and "made_with" not in next(x for x in d.ledger("beta")["library"] if x["id"] == d.rid)


def test_a_prompt_changed_after_it_was_laid_out_is_said(hand):
    d, p = hand, hand.projects / "beta"
    prepare(d, d.rid)
    ok(d, {"op": "ref.set", "id": d.rid, "prompt": "Mara alone"})
    touch(p / "refs/_inbox/result.png", b"\x89PNG\r\n\x1a\nresult")
    out = ok(d, {"op": "ref.fill", "id": d.rid, "file": "refs/_inbox/result.png"})
    assert any("changed after it was laid out" in x for x in out["lines"])
    m = row(d, d.rid)["made"]
    assert (m["prompt"], m["changed"]) == ("The Mill at dusk, Mara at its door", True)
    new = ok(d, {"op": "ref.another", "id": d.rid})["change"]["item"].split(":")[1]
    assert row(d, new)["prompt"] == m["prompt"]  # what the card shows is what the next one takes


def test_a_copy_that_fails_halfway_leaves_nothing_the_next_press_does_not_take_away(hand, monkeypatch):
    d, p = hand, hand.projects / "beta"
    folder, real = p / "by_hand" / d.rid, fp.files_.swap_in

    def full(f, data, *more):
        if f.name == "02_Mara_sheet.png":
            raise OSError("the disk is full")
        return real(f, data, *more)
    L = fp.Ledger(str(p)).load()
    monkeypatch.setattr(fp.files_, "swap_in", full)
    with pytest.raises(fp.UserError, match="could not be written"):
        fp.prepare_by_hand(L, fp.find_ref(L.data, d.rid))
    monkeypatch.undo()
    assert (folder / "01_Mill_plate.png").is_file() and fp.hand_list(L, d.rid) == {}  # not finished: nothing to go by
    ok(d, {"op": "ref.set", "id": d.rid, "locations": []})
    assert fp.main(["ref", str(p), "prepare", d.rid]) == 0
    assert sorted(x.name for x in folder.iterdir()) == ["01_Mara_sheet.png", "prepared.json", "prompt.txt"]


def test_a_link_in_the_place_of_the_folder_is_not_followed(hand, tmp_path):
    d, p = hand, hand.projects / "beta"
    away = tmp_path / "away"
    away.mkdir()
    (p / "by_hand").mkdir()
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(p / "by_hand" / d.rid), str(away)], capture_output=True) if os.name == "nt" else (
        os.symlink(away, p / "by_hand" / d.rid))
    assert made is None or made.returncode == 0
    assert "leads to another place" in prepare(d, d.rid)[1]["error"] and list(away.iterdir()) == [] and d.opened == []


def test_an_archive_holds_the_folder_made_by_hand(hand, tmp_path):
    d, p = hand, hand.projects / "beta"
    prepare(d, d.rid)
    out, facts = fp.backups.save_archive(p, "Beta", lambda f: False)
    with zipfile.ZipFile(out) as z:
        there = {x.split(f"by_hand/{d.rid}/")[1] for x in z.namelist() if "by_hand/" in x}
    assert there == {"01_Mill_plate.png", "02_Mara_sheet.png", "prepared.json", "prompt.txt"} and not facts["left_out"]
    again = tmp_path / "opened" / "beta2"
    again.parent.mkdir()
    fp.backups.open_archive(out, again, lambda *a: None)
    assert (again / "by_hand" / d.rid / "02_Mara_sheet.png").read_bytes() == (p / "refs/mara.png").read_bytes()


# --------------------------------------------------------------------------- the split changes no words
@pytest.mark.parametrize("text, phrases", [
    ("1,000 people, red light", ["1,000 people", "red light"]),
    ('A sign says "Open. Come in, all." A man waits', ['A sign says "Open. Come in, all." A man waits']),
    ("a hall (long, dark. Very old), soft light", ["a hall (long, dark. Very old)", "soft light"]),
    ("a wall [red, (blue, green)], soft light", ["a wall [red, (blue, green)]", "soft light"]),
    ("Mr. Smith wears a coat. His hair is grey.", ["Mr. Smith wears a coat.", "His hair is grey."]),
    ("J. Smith waits. The light falls from No. 5 above.", ["J. Smith waits.", "The light falls from No. 5 above."]),
    ("It says “No. Go, now.” there. The light is low.", ["It says “No. Go, now.” there.", "The light is low."]),
    ("the sister's coat, a 'red, long' scarf", ["the sister's coat", "a 'red, long' scarf"]),
    ("A hall. She smiles. A red wall behind her.", ["A hall.", "She smiles.", "A red wall behind her."])])
def test_no_phrase_is_cut_or_changed(text, phrases):
    joined = kp.join(kp.split(text))
    assert all(x in joined for x in phrases), joined
    assert sorted(joined.replace(",", " ").replace(".", " ").split()) == sorted(text.replace(",", " ").replace(".", " ").split())


def test_a_split_that_is_saved_as_it_is_leaves_the_prompt_as_it_was(pdesk):  # noqa: F811
    prompt = "1,000 people, red light,  a wall\nshe smiles"
    d, rid = pdesk, want(pdesk, prompt=prompt)
    w = row(d, rid)["write"]
    ok(d, {"op": "ref.set", "id": rid, "fields": w["fields"], "of": w["of"]})
    assert row(d, rid)["prompt"] == prompt and "prompt_fields" not in next(x for x in d.ledger("beta")["library"] if x["id"] == rid)


def test_fields_split_from_a_prompt_that_changed_meanwhile_are_refused(pdesk):  # noqa: F811
    d, rid = pdesk, want(pdesk, prompt="A mill. Low sun from the right.")
    w = row(d, rid)["write"]
    ok(d, {"op": "ref.set", "id": rid, "prompt": "Another mill."})
    said = refused(d, {"op": "ref.set", "id": rid, "fields": {**w["fields"], "hair": "red hair"}, "of": w["of"]})
    assert "changed after it was split" in said and row(d, rid)["prompt"] == "Another mill."
    ok(d, {"op": "ref.set", "id": rid, "fields": {**w["fields"], "hair": "red hair"}, "of": row(d, rid)["write"]["of"]})
    assert "red hair" in row(d, rid)["prompt"]
    empty = want(d)
    mark = row(d, empty)["write"]["of"]
    ok(d, {"op": "ref.set", "id": empty, "prompt": "Now written."})  # a prefill over words that are there by now
    assert "changed after it was split" in refused(d, {"op": "ref.set", "id": empty, "fields": WORDS, "of": mark})
    assert "goes with its nine fields" in refused(d, {"op": "ref.set", "id": empty, "of": mark})


def test_the_page_gets_the_mark_of_what_it_shows(pdesk):  # noqa: F811
    d, rid = pdesk, want(pdesk, prompt="A mill.")
    was = row(d, rid)["mark"]
    ok(d, {"op": "ref.set", "id": rid, "tags": ["mill"]})
    assert row(d, rid)["mark"] == was
    ok(d, {"op": "ref.set", "id": rid, "prompt": "A hall."})
    now = row(d, rid)["mark"]
    ok(d, {"op": "look.add", "title": "dusk"})
    ok(d, {"op": "look.use", "id": "LK001", "ref": rid})
    assert len({was, now, row(d, rid)["mark"]}) == 3
    src = add_picture(d, made_with={"by": "still_run", "route": "krea2", "recipe": recipe(), "prompt": "a lighthouse", "references": [],
                                    "graph": True, "look": {"id": None, "title": "x"}})
    new = ok(d, {"op": "ref.another", "id": src})["change"]["item"].split(":")[1]
    assert row(d, src)["made"]["mark"] == row(d, new)["mark"]
