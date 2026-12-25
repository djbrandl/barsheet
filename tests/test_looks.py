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

from world_file import read_world  # noqa: E402
from film_production import fp, looks  # noqa: E402
from standin_comfy import BUILD, BUILDS, GRAIN, INK, ZOOM, recipe, workspace  # noqa: E402
from test_film_desk import fields, ok, pdesk, refused, touch  # noqa: E402,F401  (pdesk is a fixture)


def patch(d, rid, **fields) -> None:
    path = d.projects / "beta" / fp.LEDGER
    led = read_world(path)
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


# --------------------------------------------------------------------------- E28: the workspace's recipes as looks
@pytest.fixture
def home(tmp_path, monkeypatch):
    h = workspace(tmp_path / "comfy")
    monkeypatch.setenv("BARSHEET_COMFY_HOME", str(h))
    monkeypatch.setattr(fp, "COMFY_HOME", h)
    return h


def look(d, lid) -> dict:
    return next(k for k in d.get("/api/projects/beta/assets")[1]["looks"] if k["id"] == lid)


def test_the_workspaces_krea_recipes_are_found_by_name(pdesk, home):  # noqa: F811
    got = pdesk.get("/api/recipes?q=")[1]
    assert [r["name"] for r in got["recipes"]] == ["krea/bare", "krea/lighthouse"] and got["there"] and not got["more"]
    assert [r["name"] for r in pdesk.get("/api/recipes?q=light%20KREA")[1]["recipes"]] == ["krea/lighthouse"]
    assert pdesk.get("/api/recipes?q=other")[1]["recipes"] == []  # another family's recipe
    (home / "user").rename(home / "gone")
    assert pdesk.get("/api/recipes?q=")[1] == {"recipes": [], "more": False, "there": False}


def test_a_search_stops_at_its_limit_and_sees_a_changed_file(home):
    root = home / looks.RECIPES / "many"
    root.mkdir()
    for i in range(looks.FOUND_MAX + 1):
        (root / f"r{i:03}.json").write_text(json.dumps(recipe()), encoding="utf-8")
    got = looks.find_recipes(home, "many")
    assert len(got["recipes"]) == looks.FOUND_MAX and got["more"] is True
    (root / "r000.json").write_text(json.dumps(recipe(size={"width": 512, "height": 512}, notes="changed")), encoding="utf-8")
    assert looks.find_recipes(home, "r000")["recipes"][0]["settings"]["size"] == "512x512"


def test_a_recipe_opens_as_a_look_with_everything_but_its_prompt_and_seed(pdesk, home):  # noqa: F811
    d, f = pdesk, home / looks.RECIPES / "krea/lighthouse.json"
    before = f.read_bytes()
    out = ok(d, {"op": "look.add", "recipe": "krea/lighthouse"})
    assert out["change"]["item"] == "project"
    k, r = look(d, "LK001"), recipe()
    assert (k["title"], k["source"], k["problems"]) == ("lighthouse", "recipe krea/lighthouse", [])
    assert k["recipe"]["model"] == r["model"] and k["recipe"]["loras"] == [
        {**r["loras"][0], "trigger": "inkwash style"}, {**r["loras"][1], "trigger": "grainy film, 35mm"}] and k["recipe"]["size"] == r["size"]
    assert k["recipe"]["prompts"] == {"positive": "", "negative": "text"} and "seed" not in k["recipe"]["sampler"]
    assert f.read_bytes() == before
    (c,) = d.get("/api/projects/beta/activity?item=look:LK001")[1]["changes"]
    assert c["events"][0].startswith("look LK001 added")
    for left in (0, 1):  # taken back, then the taking back taken back
        n = d.get("/api/projects/beta/activity?item=look:LK001")[1]["changes"][0]["n"]
        seen = d.get(f"/api/projects/beta/activity/preview?n={n}")[1]["seen"]
        ok(d, {"op": "change.revert", "n": n, "seen": seen})
        assert len(d.get("/api/projects/beta/assets")[1]["looks"]) == left
    ok(d, {"op": "look.remove", "id": "LK001"})
    assert ok(d, {"op": "look.add", "recipe": "krea\\lighthouse.json", "title": "fog"}) and look(d, "LK002")["title"] == "fog"


def test_a_recipe_that_lacks_things_says_what_was_filled_in(pdesk, home):  # noqa: F811
    out = ok(pdesk, {"op": "look.add", "recipe": "krea/bare"})
    assert any("taken from the guide" in x for x in out["lines"])
    assert look(pdesk, "LK001")["settings"]["build"] == looks.file_name(BUILD)
    r, notes = looks.from_recipe(recipe(size={"width": 1000, "height": 768}, loras=[
        {"path": INK, "strength": 1, "on": True, "curve": [[0, 1]], "smooth": True}, "odd", {"strength": 1}]))
    assert r["size"] == {"width": 992, "height": 768} and r["loras"] == [{"path": INK, "strength": 1, "on": True}]
    assert len(notes) == 5 and not looks.problems(r)  # the size, the curve, the two odd rows, the setting no look has


def test_what_a_recipe_holds_that_a_look_cannot_is_left_out_and_said(pdesk, home):  # noqa: F811
    def put(name, **over):
        (home / looks.RECIPES / f"krea/{name}.json").write_text(json.dumps(recipe(**over)), encoding="utf-8")
        return f"krea/{name}"

    m, s = recipe()["model"], recipe()["sampler"]
    odd = put("odd", graph={"1": 2}, prompts={"positive": ["7", 0], "negative": "text"}, sampler={**s, "steps": "8", "denoise": 0.6, "eta": 1},
              model={**m, "vae": ["3", 0], "shift": "3"}, loras=[
                  {"path": INK, "strength": 0.8, "on": True, "block_weights": "x"}, {"path": INK, "strength": 0.3, "on": True},
                  {"path": GRAIN, "strength": "much", "on": "yes", "trigger": ["a"]}, {"path": 5}])
    out = ok(pdesk, {"op": "look.add", "recipe": odd})
    said = " ".join(out["lines"])
    for words in ("guide: VAE", "guide: steps", "shift is not a number", "The denoise 0.6 is left out",
                  "ink_wash is in the recipe twice. The later one, at 0.3, is left out", "film_grain is neither on nor off", "strength of the LoRA film_grain",
                  "trigger words of the LoRA film_grain", "row 4 names no file", "no such setting: graph, sampler eta, LoRA block_weights."):
        assert words in said, words
    k = look(pdesk, "LK001")
    assert k["problems"] == [] and k["recipe"]["prompts"] == {"positive": "", "negative": "text"} and k["recipe"]["sampler"]["denoise"] == 1
    assert [(x["path"], x["strength"], x["on"]) for x in k["recipe"]["loras"]] == [(INK, 0.8, True), (GRAIN, 1, False)]
    wire, node = put("wire", prompts={"negative": ["12", 0]}), put("node", model={**m, "shift_node": "ExecuteAnything"})
    assert "comes from another node" in refused(pdesk, {"op": "look.add", "recipe": wire})
    assert "in a way the desk does not know" in refused(pdesk, {"op": "look.add", "recipe": node})
    many = put("many", loras=[{"path": f"krea2\\x{i}.safetensors", "strength": 1, "on": True} for i in range(5000)])
    assert "at most 30 LoRAs, and this recipe has 5000" in refused(pdesk, {"op": "look.add", "recipe": many})
    long = put("long", prompts={"positive": "", "negative": "x" * 8001})
    assert "The negative prompt is text of at most 8000" in refused(pdesk, {"op": "look.add", "recipe": long})
    assert len(pdesk.ledger("beta")["looks"]) == 1
    found = {r["name"]: r for r in pdesk.get("/api/recipes?q=")[1]["recipes"]}  # each is listed, with why it cannot be opened
    assert all(found[x]["settings"] is None and found[x]["why"] for x in (wire, node, many)) and found[odd]["settings"]


@pytest.mark.parametrize("over", [{"prompts": {"negative": ["1", 0]}}, {"loras": [{"path": INK, "strength": 1, "on": "no"}]},
                                  {"loras": [{"path": INK, "strength": 1, "on": True}] * 2}, {"loras": [{"path": f"{i}", "strength": 1} for i in range(31)]},
                                  {"model": {**recipe()["model"], "shift_node": "ExecuteAnything"}}])
def test_a_recipe_put_in_a_look_by_hand_is_not_sent(over):
    assert looks.problems(looks.sent(recipe(**over), "a mill", 1))


def test_everything_that_is_sent_is_shown(pdesk, home):  # noqa: F811
    d = pdesk
    assert looks.facts(looks.GUIDE)["also"] == []
    other = recipe(model={**recipe()["model"], "clip": "enc\\other_te.safetensors", "vae": "other_vae.safetensors"})
    also = ["shift 3.0", "text encoder other_te", "VAE other_vae"]
    rid = add_picture(d, made_with=made(recipe=other))
    assert (row(d, rid)["made"]["settings"]["also"], row(d, rid)["made"]["negative"]) == (also, "text")
    out = ok(d, {"op": "ref.another", "id": rid})
    e = row(d, out["change"]["item"].split(":")[1])
    assert (e["look_now"]["settings"]["also"], e["look_now"]["negative"], e["like_look"]) == (also, "text", True)
    ok(d, {"op": "look.add", "of": rid})
    assert look(d, "LK001")["settings"]["also"] == also


def test_another_like_a_picture_with_no_record_promises_no_look(pdesk, home):  # noqa: F811
    out = ok(pdesk, {"op": "ref.another", "id": add_picture(pdesk, "old.png")})
    e = row(pdesk, out["change"]["item"].split(":")[1])
    assert (e["like_look"], e["look_now"]["source"], e["prompt"]) == (False, "guide", None)


@pytest.mark.parametrize("name", ["krea/none", "../../../secret", "flux/other", "krea/broken", "/etc/passwd", "."])
def test_what_is_no_krea_recipe_is_refused(pdesk, home, name):  # noqa: F811
    refused(pdesk, {"op": "look.add", "recipe": name})
    assert pdesk.ledger("beta").get("looks", []) == []


def test_a_look_naming_a_file_that_is_gone_says_so(pdesk, home):  # noqa: F811
    ok(pdesk, {"op": "look.add", "recipe": "krea/lighthouse"})
    (home / "models/loras" / INK.replace("\\", "/")).unlink()
    assert look(pdesk, "LK001")["problems"] == [f"The LoRA {INK} is not on this PC."]


@pytest.mark.parametrize("odd", [{"id": "LK001"}, {"id": "LK001", "recipe": "x", "title": 3},
                                 {"id": "LK001", "recipe": {"loras": "x", "size": [], "model": None}}])
def test_a_hand_edited_look_shows_its_problems_and_can_be_removed(pdesk, home, odd):  # noqa: F811
    path = pdesk.projects / "beta" / fp.LEDGER
    path.write_text(json.dumps({**pdesk.ledger("beta"), "looks": [odd]}), encoding="utf-8")
    assert look(pdesk, "LK001")["problems"]
    ok(pdesk, {"op": "look.remove", "id": "LK001"})


# --------------------------------------------------------------------------- E27: a look is saved, named, chosen
def now(d, rid="r001") -> dict:
    return row(d, rid)["look_now"]


def test_a_look_is_edited_copied_and_named(pdesk, home):  # noqa: F811
    d = pdesk
    ok(d, {"op": "look.add", "title": "New look"})
    assert look(d, "LK001")["source"] == "the Krea guide's settings" and look(d, "LK001")["settings"]["size"] == "1344x768"
    out = ok(d, {"op": "look.set", "id": "LK001", "title": "Dusk", "size": "1024x576", "steps": 12, "cfg": 1.5,
                 "sampler": "er_sde", "scheduler": "simple", "shift": 1.15, "negative": "text, logo"})
    assert fields(out)["look LK001.size"] == ("1344x768", "1024x576") and fields(out)["look LK001.negative"][1] == "text, logo"
    s = look(d, "LK001")["settings"]
    assert (s["size"], s["steps"], s["cfg"], s["sampler"], s["scheduler"], s["shift"]) == ("1024x576", 12, 1.5, "er_sde", "simple", 1.15)
    ok(d, {"op": "look.set", "id": "LK001", "shift": ""})
    assert look(d, "LK001")["settings"]["shift"] is None
    ok(d, {"op": "look.add", "of": "LK001"})
    ok(d, {"op": "look.set", "id": "LK002", "steps": 20})
    assert look(d, "LK002")["source"] == "look LK001" and look(d, "LK001")["settings"]["steps"] == 12


@pytest.mark.parametrize("bad", [{"size": "1000x768"}, {"size": "wide"}, {"size": "0x32"}, {"steps": 0}, {"steps": 101},
                                 {"cfg": -1}, {"cfg": 31}, {"title": " "}, {"sampler": " "}, {}, {"steps": 8}])
def test_a_look_that_cannot_be_made_with_is_refused_and_stays(pdesk, home, bad):  # noqa: F811
    ok(pdesk, {"op": "look.add", "title": "L"})
    before = pdesk.ledger("beta")["looks"]
    refused(pdesk, {"op": "look.set", "id": "LK001", **bad})
    assert pdesk.ledger("beta")["looks"] == before


def test_the_picture_comes_before_its_film_and_the_film_before_the_world(pdesk, home):  # noqa: F811
    d = pdesk
    for name in ("world", "film", "picture"):
        ok(d, {"op": "look.add", "title": name})
    ok(d, {"op": "ref.want", "kind": "image", "about": "the hall", "route": "krea2", "prompt": "a hall"})
    fid = d.get("/api/projects/beta")[1]["films"][0]["id"]
    assert (now(d)["source"], now(d)["id"]) == ("guide", None)
    ok(d, {"op": "look.use", "id": "LK001"})
    assert (now(d)["source"], now(d)["title"]) == ("world", "world")
    ok(d, {"op": "look.use", "id": "LK002", "film": fid})
    assert (now(d)["source"], now(d)["of"], now(d)["id"]) == ("film", fid, "LK002")
    out = ok(d, {"op": "look.use", "id": "LK003", "ref": "r001"})
    assert out["change"]["item"] == "library:r001" and (now(d)["source"], now(d)["id"]) == ("picture", "LK003")
    assert [k["used_by"] for k in d.get("/api/projects/beta/assets")[1]["looks"]] == [["the world"], [f"film {fid}"], ["library r001"]]
    # a second film: a picture that names no scene is of neither, one that names a scene is of its film
    ok(d, {"op": "film.add", "title": "Second"})
    ok(d, {"op": "look.use", "id": "none", "ref": "r001"})
    assert now(d)["source"] == "world"
    ok(d, {"op": "ref.set", "id": "r001", "scenes": ["s01"]})
    assert now(d)["source"] == "film"


def test_a_chosen_look_is_not_removed_and_choosing_says_what_is_wrong(pdesk, home):  # noqa: F811
    d = pdesk
    ok(d, {"op": "look.add", "title": "L"})
    ok(d, {"op": "look.use", "id": "LK001"})
    assert "the world" in refused(d, {"op": "look.remove", "id": "LK001"})
    for body in ({"id": "LK001"}, {"id": "LK009"}, {"id": "LK001", "film": "f99"}, {"id": "LK001", "ref": "r999"},
                 {"id": "none", "film": d.get("/api/projects/beta")[1]["films"][0]["id"]}):
        refused(d, {"op": "look.use", **body})
    ok(d, {"op": "look.use", "id": "none"})
    ok(d, {"op": "look.remove", "id": "LK001"})


def test_a_look_named_by_hand_that_is_gone_is_passed_over_and_reported(pdesk, home):  # noqa: F811
    d, path = pdesk, pdesk.projects / "beta" / fp.LEDGER
    ok(d, {"op": "ref.want", "kind": "image", "about": "the hall", "route": "krea2", "prompt": "a hall"})
    for odd in ("LK777", 5, ["LK001"], {"a": 1}):
        path.write_text(json.dumps({**d.ledger("beta"), "look": odd}), encoding="utf-8")
        assert now(d)["source"] == "guide"
        L = fp.Ledger(str(path.parent)).load()
        assert ("look", "the world", str(odd)) in fp.ledger_problems(L, L.data)
    ok(d, {"op": "look.use", "id": "none"})


def test_a_picture_made_here_gives_its_look(pdesk, home):  # noqa: F811
    d = pdesk
    add_picture(d, made_with=made(recipe=recipe(size={"width": 512, "height": 512})))
    ok(d, {"op": "look.add", "of": "r001"})
    k = look(d, "LK001")
    assert k["source"] == "picture r001" and k["settings"]["size"] == "512x512"
    assert "seed" not in k["recipe"]["sampler"] and k["recipe"]["prompts"]["positive"] == ""


# --------------------------------------------------------------------------- E29: the builds on this PC
def test_only_the_krea_builds_on_this_pc_are_offered_and_taken(pdesk, home):  # noqa: F811
    d = pdesk
    got = d.get("/api/builds")[1]
    assert got["there"] and [b["path"] for b in got["builds"]] == sorted(BUILDS, key=str.lower)  # no other family's
    ok(d, {"op": "look.add", "title": "L"})
    out = ok(d, {"op": "look.set", "id": "LK001", "build": BUILDS[2]})
    assert fields(out)["look LK001.build"] == ("krea2_turbo_fp8_scaled", "krea2_other")
    for bad in ("flux\\flux_dev.safetensors", "krea\\none.safetensors", "..\\krea\\krea2_raw_fp8.safetensors", "krea/merges/krea2_other.safetensors", ""):
        assert "not among the Krea builds" in refused(d, {"op": "look.set", "id": "LK001", "build": bad})
    # its file goes: the look says so, and its other settings can still be changed
    (home / "models/diffusion_models" / BUILDS[2].replace("\\", "/")).unlink()
    ok(d, {"op": "look.set", "id": "LK001", "build": BUILDS[2], "steps": 9})
    assert look(d, "LK001")["problems"] == [f"The model build {BUILDS[2]} is not on this PC."]
    (home / "models").rename(home / "gone")
    assert d.get("/api/builds")[1] == {"builds": [], "there": False} and look(d, "LK001")["problems"] == []


def test_the_lists_of_this_pc_by_command(pdesk, home, capsys):  # noqa: F811
    p = str(pdesk.projects / "beta")
    assert fp.main(["look", p, "list", "builds", "--words", "krea2 other"]) == 0
    assert capsys.readouterr().out.strip() == BUILDS[2]
    assert fp.main(["look", p, "list", "recipes"]) == 0 and "krea/lighthouse" in capsys.readouterr().out
    assert fp.main(["look", p, "list", "keys"]) != 0


# --------------------------------------------------------------------------- E30: the LoRA stack
def test_the_installed_loras_are_found_with_their_trigger_words_and_strength(pdesk, home):  # noqa: F811
    d = pdesk
    got = d.get("/api/loras?q=")[1]
    rows = {x["path"]: x for x in got["loras"]}
    assert set(rows) == {INK, GRAIN, ZOOM} and got["there"] and not got["more"]  # another family's is not offered
    assert (rows[INK]["on"], rows[INK]["strength"], rows[INK]["trigger"], rows[INK]["about"]) == (True, 0.7, "inkwash style", "ink lines")
    assert (rows[GRAIN]["on"], rows[GRAIN]["strength"], rows[GRAIN]["trigger"]) == (False, 1, "grainy film, 35mm")
    assert (rows[ZOOM]["on"], rows[ZOOM]["trigger"]) == (False, "")
    assert [x["path"] for x in d.get("/api/loras?q=grain%20realism")[1]["loras"]] == [GRAIN]
    for f in ("models/loras/LORA_INDEX.md", "user/default/lora_profiles.json"):  # neither reads: the files are still offered
        (home / f).write_text("{[", encoding="utf-8")
    rows = {x["path"]: x for x in d.get("/api/loras?q=")[1]["loras"]}
    assert (rows[INK]["strength"], rows[INK]["trigger"], rows[GRAIN]["trigger"]) == (1, "inkwash style", "")
    (home / "models/loras" / INK.replace("\\", "/")).with_suffix(".txt").write_text("x" * 201, encoding="utf-8")
    words, unclear = looks.trigger_of(home, INK)
    assert words == "" and unclear  # a whole prompt, not trigger words


@pytest.mark.parametrize("note, words, clear", [  # the shapes of the workspace's own notes
    ("none", "", True), ("(none)", "", True), ("(none -- style is unconditional)", "", True), ("(infer)", "", True), ("(dial)", "", True),
    ("none (describe the expression in the prompt)", "", True), ("[]", "", True), ("--", "", True), ("``", "", True), ("-4 to 6", "", True),
    ("(none; prompts name `Nikki`)", "", False), ("(none) — prompt `dcau art style`", "", False), ("(see note)", "", False),
    ("(no trigger) Krea 2 Turbo LoRA on Hugging Face. Its workflow applies it early.", "", True),
    ("`(no trigger) Krea 2 Turbo LoRA on Hugging Face`", "", False), ("Follow the prompt template I left in the workflow.", "", False),
    ("Shirts: always under the coat", "", False), ("`wearing {jeans/skirt}`", "", False), ("(Pantone:1.2), Swatches", "", False),
    ("`Chiaroscuro Lighting Style (Krea 2)`", "", False), ("Skin tone slider", "", False), ("Ri-mix - Style LORA v1.0", "", False),
    ("# Film Grain / v1", "", False), ("`Oops` (general) + `slip` / `side`", "", False), ("`a b` posts open with it", "", False),
    ("`grainy film`, `35mm`", "grainy film, 35mm", True), ("`3D-Stylized` (+ the long block)", "3D-Stylized", True),
    ("`vibrant_outline` (also `multichrome`, `monochrome`)", "vibrant_outline", True), ("`okuragon_(style), okuragon`", "okuragon_(style), okuragon", True),
    ("igkr (optional)", "igkr", True), ("inkwash style,", "inkwash style", True), ("`inline-skin-lora`, `detailed skin`", "inline-skin-lora, detailed skin", True),
    ("J4ck3rmanStyleKrea2", "J4ck3rmanStyleKrea2", True), ("M1cr0_v1, coat", "M1cr0_v1, coat", True), ("x" * 201, "", False)])
def test_remarks_in_the_notes_are_told_from_trigger_words(note, words, clear):
    assert looks._words_in(note) == (words, clear)


def test_unclear_notes_put_nothing_in_the_prompt_and_are_said(pdesk, home):  # noqa: F811
    index = home / "models/loras/LORA_INDEX.md"
    index.write_text(index.read_text(encoding="utf-8") + "| `krea2/style/ink_wash.safetensors` | krea2 | (none; posts lead with `inky`) | 0.8 | |\n", encoding="utf-8")
    row = pdesk.get("/api/loras?q=ink")[1]["loras"][0]
    assert (row["trigger"], row["unclear"]) == ("", "(none; posts lead with `inky`)")
    out = ok(pdesk, {"op": "look.add", "recipe": "krea/lighthouse"})
    assert any("notes on the LoRA ink_wash do not say clearly" in x for x in out["lines"])
    assert "trigger" not in look(pdesk, "LK001")["recipe"]["loras"][0]
    index.write_text("| `krea2/style/ink_wash.safetensors` | krea2 | (long, see .txt) | 0.8 | |\n", encoding="utf-8")
    assert looks.trigger_of(home, INK) == ("inkwash style", "")  # the row sends the reader to the file beside it


def test_the_stack_is_edited_as_a_whole_and_keeps_what_it_does_not_show(pdesk, home):  # noqa: F811
    d = pdesk
    ok(d, {"op": "look.add", "recipe": "krea/lighthouse"})
    out = ok(d, {"op": "look.set", "id": "LK001", "loras": [
        {"path": ZOOM, "strength": -5, "on": True, "trigger": ""}, {"path": INK, "strength": 0.8, "on": False, "trigger": "ink"}]})
    assert "look LK001.loras" in fields(out) and fields(out)["look LK001.loras_off"][1] == "ink_wash"
    zoom, ink = look(d, "LK001")["recipe"]["loras"]
    assert zoom == {"path": ZOOM, "strength": -5, "strength_clip": -5, "on": True, "trigger": ""}
    assert ink == {"path": INK, "strength": 0.8, "strength_clip": 0.8, "on": False, "trigger": "ink"}
    ok(d, {"op": "look.set", "id": "LK001", "loras": []})
    assert look(d, "LK001")["recipe"]["loras"] == []


@pytest.mark.parametrize("rows,said", [
    ([{"path": "krea2\\style\\none.safetensors"}], "not among"), ([{"path": "h3\\motion\\other_family.safetensors"}], "not among"),
    ([{"path": "..\\loras\\krea2\\style\\ink_wash.safetensors"}], "not among"), ([{"path": ZOOM}, {"path": ZOOM}], "twice"),
    ([{"path": ZOOM, "strength": 101}], "strength"), ([{"path": ZOOM, "strength": "1"}], "strength"),
    ([{"path": ZOOM, "strength": True}], "strength"), ([{"path": ZOOM, "on": "yes"}], "on or off"),
    ([{"path": ZOOM, "trigger": "x" * 201}], "trigger words"), ([{"path": ZOOM, "trigger": 5}], "trigger words"),
    ([{"path": 5}], "list"), ([{}] * 31, "list"), ("x", "list"), ([1], "list"), ([{"path": ZOOM}] * 31, "at most")])
def test_a_stack_that_cannot_be_is_refused_and_the_look_stays(pdesk, home, rows, said):  # noqa: F811
    ok(pdesk, {"op": "look.add", "recipe": "krea/lighthouse"})
    before = pdesk.ledger("beta")["looks"]
    assert said in refused(pdesk, {"op": "look.set", "id": "LK001", "loras": rows})
    assert pdesk.ledger("beta")["looks"] == before


def test_a_lora_that_left_this_pc_can_be_kept_or_taken_out(pdesk, home):  # noqa: F811
    ok(pdesk, {"op": "look.add", "recipe": "krea/lighthouse"})
    (home / "models/loras" / INK.replace("\\", "/")).unlink()
    ok(pdesk, {"op": "look.set", "id": "LK001", "loras": [{"path": INK, "strength": 0.5, "on": True}, {"path": GRAIN}]})
    assert len(look(pdesk, "LK001")["problems"]) == 1
    ok(pdesk, {"op": "look.set", "id": "LK001", "loras": [{"path": GRAIN, "strength": 1, "on": True}]})
    assert look(pdesk, "LK001")["problems"] == []


@pytest.mark.parametrize("prompt,sent", [
    ("a mill", "inkwash style, grainy film, a mill"), ("a mill, Inkwash Style", "grainy film, a mill, Inkwash Style"),
    ("inkwash stylex", "inkwash style, grainy film, inkwash stylex")])
def test_the_trigger_words_of_what_is_on_come_first_and_once(prompt, sent):
    rows = [{"path": INK, "strength": 1, "on": True, "trigger": "inkwash style"},
            {"path": GRAIN, "strength": 1, "on": True, "trigger": "grainy film, "},
            {"path": "x", "strength": 1, "on": True, "trigger": "Grainy Film"},
            {"path": ZOOM, "strength": 1, "on": False, "trigger": "zoomed"}, {"path": "y", "strength": 1, "on": True, "trigger": 7}]
    assert looks.sent(recipe(loras=rows), prompt, 1)["prompts"]["positive"] == sent


def test_one_odd_recipe_file_does_not_stop_the_search(pdesk, home):  # noqa: F811
    root = home / looks.RECIPES / "krea"
    deep = json.dumps(recipe(notes="HERE")).replace('"HERE"', "[" * 200000 + "]" * 200000)
    (root / "deep.json").write_text(deep, encoding="utf-8")
    (root / "half.json").write_text(json.dumps(recipe(prompts={"positive": "", "negative": "bad \ud800"})), encoding="utf-8")
    (root / "keys.json").write_text(json.dumps(recipe(**{"odd\ud800": 1})), encoding="utf-8")
    code, got = pdesk.get("/api/recipes?q=krea")[:2]
    rows = {r["name"]: r for r in got["recipes"]}
    assert code == 200 and set(rows) == {"krea/bare", "krea/lighthouse", "krea/half", "krea/keys"}
    assert rows["krea/half"]["settings"] is None and "broken character" in rows["krea/half"]["why"]
    assert "krea/deep" in refused(pdesk, {"op": "look.add", "recipe": "krea/deep"})
    assert "broken character" in refused(pdesk, {"op": "look.add", "recipe": "krea/half"})
    assert any("no such setting: odd" in x for x in ok(pdesk, {"op": "look.add", "recipe": "krea/keys"})["lines"])


def test_a_strength_for_the_text_encoder_is_said_not_to_be_sent():
    row_ = {"path": INK, "strength": 0.8, "on": True}
    assert any("not sent" in x and "0.3" in x for x in looks.from_recipe(recipe(loras=[{**row_, "strength_clip": 0.3}]))[1])
    assert looks.from_recipe(recipe(loras=[{**row_, "strength_clip": 0.8}]))[1] == []


def test_a_variant_changes_no_pictures_look(pdesk, home):  # noqa: F811
    d, p = pdesk, str(pdesk.projects / "beta")
    ids = [f["id"] for f in d.ledger("beta")["films"]]
    assert len(ids) == 1
    ok(d, {"op": "look.add", "title": "dusk"})
    ok(d, {"op": "look.use", "id": "LK001", "film": ids[0]})
    new = lambda **more: ok(d, {"op": "ref.want", "kind": "image", "about": "a car", "route": "krea2", **more})["change"]["item"].split(":")[1]  # noqa: E731
    free, tied = new(), new(scenes=[d.ledger("beta")["scenes"][0]["id"]])
    now_ = lambda rid: (row(d, rid)["look_now"]["id"], row(d, rid)["look_now"]["of"])  # noqa: E731
    assert now_(free) == now_(tied) == ("LK001", ids[0])
    assert fp.main(["film", p, "fork", ids[0]]) == 0
    v1 = d.ledger("beta")["films"][-1]["id"]
    assert fp.main(["film", p, "fork", v1]) == 0
    v2 = d.ledger("beta")["films"][-1]["id"]
    ok(d, {"op": "look.add", "title": "noon"})
    ok(d, {"op": "look.use", "id": "LK002", "film": v1})
    assert now_(free) == now_(tied) == ("LK001", ids[0])
    of = lambda fid: next(s["id"] for s in d.ledger("beta")["scenes"] if s["film"] == fid)  # noqa: E731
    assert now_(new(scenes=[of(v1)])) == ("LK002", v1)       # the film it is made in
    assert now_(new(scenes=[of(v1), of(v2)])) == ("LK002", v1)  # the one the other was made from
    both = new(scenes=[of(ids[0]), of(v2)])
    assert now_(both) == now_(free) == ("LK001", ids[0])
    assert fp.main(["film", p, "remove", v1]) == 0           # the one in between goes: the line to the first stays
    assert now_(both) == now_(free) == ("LK001", ids[0])
    ok(d, {"op": "film.add", "title": "Another film"})
    assert now_(free) == (None, None) and now_(tied) == ("LK001", ids[0])  # two films: neither is meant
