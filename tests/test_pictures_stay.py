"""What making pictures brings to the texts and files that go to Google: the prompts, the looks, what a picture was made with, the
pictures to choose from, a new look's change, the by-hand folder. Each is held to the same rules as every other text of the
world: words from the director's session notes stay on this PC, what Claude wrote after them is named beside it, and a picture
that was removed does not go. The notes are made up, ComfyUI, Claude and Gemini are stand-ins, and nothing is sent."""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

import test_review_run as rr
from test_arrivals import w  # noqa: F401  (w is a fixture)
from test_film_desk import desk, server, touch  # noqa: F401  (desk is a fixture)
from test_film_desk_runs import rw  # noqa: F401  (a fixture)
from test_making import edit, entry, env, four, fp_run, ledger, no, png  # noqa: F401  (env and four are fixtures)
from test_notes_retold import who  # noqa: F401  (a fixture)
from test_sessions import given

import fp
import gemini_turn as G

LINE = fp.sessions.RETOLD
NOTES = "The keeper of the drowned bell wears a coat of grey eelskin and never lights the second lamp.\n"
OF_NOTES = "keeper of the drowned bell wears a coat of grey eelskin"
review = rr.review_run


def notes(p: Path) -> None:
    f = p.parent.parent / "n.md"
    f.write_text(NOTES, encoding="utf-8")
    assert fp_run(p, "session", "add", "--title", "Night one", "--file", str(f)) == 0


def out(p: Path):
    return fp.sessions.outgoing(fp, fp.Ledger(str(p)).load())


def fields(p: Path, rid: str, **words) -> None:
    assert fp_run(p, "ref", "set", rid, "--fields", json.dumps(words)) == 0


def packet(p: Path, key: str) -> G.Packet:
    app = server.App(p.parent)
    return app.gemini_packet(p.name, app.thread_item(p.name, key), {"film": "f01"}, [], None)


def mark(p: Path, *at) -> None:
    """As a draft from the notes leaves a field."""
    def put(d):
        x = d
        for k in at[:-1]:
            x = x[k]
        x["from_notes"] = [at[-1]]
    edit(p, put)


@pytest.fixture(autouse=True)
def director(who):
    """The commands here are the director's, but where a test says otherwise."""


# --------------------------------------------------------------------------- a prompt put together from the world's words
def test_a_prompt_built_from_a_marked_description_is_marked_and_stays(env):
    notes(env.p)
    mark(env.p, "bible", "cast", "Ada", "about")
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0 and fp_run(env.p, "picture", "want", "location:Hall") == 0
    ada, hall = entry(env.p), entry(env.p, "r002")
    assert ada["from_notes"] == ["prompt"] and "from_notes" not in hall
    assert ada["built_from"]["prompt"] == [["bible", "cast", "Ada", "about"]]
    assert hall["built_from"]["prompt"] == [["bible", "locations", "Hall", "about"], ["locks", "K001", "text"]]
    L = out(env.p)
    ada, hall = L.data["library"]
    assert ada["prompt"] == "" and "prompt_fields" not in ada and "green wool" not in json.dumps(L.data["library"]) and hall["prompt"]
    assert any("the prompt of r001, which comes from your session notes" in x for x in L.withheld("about r001 and more"))
    assert not L.withheld("about r002 and more")


def test_nine_fields_keep_the_mark_until_none_is_as_it_was(env):
    notes(env.p)
    mark(env.p, "bible", "cast", "Ada", "about")
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    had = entry(env.p)["prompt_fields"]
    fields(env.p, "r001", light="Soft light from a high window")
    assert entry(env.p)["from_notes"] == ["prompt"]
    fields(env.p, "r001", **{k: f"My own words for {k}" for k in (*had, "light")})
    assert "from_notes" not in entry(env.p) and "built_from" not in entry(env.p)


def test_a_form_filled_in_from_the_world_and_saved_carries_its_mark(env):
    notes(env.p)
    mark(env.p, "bible", "cast", "Ada", "about")
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada in the hall", "--cast", "Ada", "--route", "krea2") == 0
    app = server.App(env.projects)
    row = app.assets("alpha")["library"][0]
    assert row["write"]["from_notes"] and row["from_notes"] == []
    fields(env.p, "r001", **{k: v for k, v in row["write"]["fields"].items() if v})
    assert entry(env.p)["from_notes"] == ["prompt"]


def test_what_a_picture_was_made_with_keeps_the_mark_and_another_like_it_has_it_too(env):
    notes(env.p)
    mark(env.p, "bible", "cast", "Ada", "about")
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    assert env.run("r001", "--go")[0] == 0
    e = entry(env.p)
    assert e["made_with"]["from_notes"] == ["prompt"] and "green wool coat" in e["made_with"]["prompt"]
    assert fp_run(env.p, "ref", "another", "r001") == 0
    assert entry(env.p, "r002")["from_notes"] == ["prompt"]
    assert "green wool" not in json.dumps(out(env.p).data["library"])
    pk = packet(env.p, "library:r001")
    assert "green wool" not in pk.text("a", "q") and any("the prompt of r001" in x for x in pk.left_out)


def test_the_directors_own_prompt_goes_and_one_that_copies_the_notes_is_cut_there(env):
    notes(env.p)
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "A bell", "--route", "krea2", "--prompt", "A bronze bell on a sill") == 0
    L = out(env.p)
    assert L.clean(L.data["library"][0]["prompt"]) == "A bronze bell on a sill"
    assert fp_run(env.p, "ref", "set", "r001", "--prompt", f"A bell. The {OF_NOTES}. Fog.") == 0
    L = out(env.p)
    said = L.clean(L.data["library"][0]["prompt"])
    assert "eelskin" not in said and fp.sessions.CUT in said


# --------------------------------------------------------------------------- the line beside what may retell them
def retold(p: Path, key: str) -> list[str]:
    L = out(p)
    app = server.App(p.parent)
    item = app.thread_item(p.name, key, L)
    return L.retold("\n".join(item.context) if isinstance(item.context, list) else str(item.context))


def test_a_prompt_from_words_claude_wrote_after_the_notes_says_so_and_one_from_the_directors_does_not(env, who):
    notes(env.p)
    assert fp_run(env.p, "picture", "want", "location:Hall") == 0
    who("claude")
    assert fp_run(env.p, "cast", "set", "Ada", "--about", "A bell keeper in a long grey coat, forty years old") == 0
    who("director")
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0
    L = out(env.p)
    assert [L.retells(["library", r, "prompt"]) for r in ("r001", "r002")] == [False, True]
    assert env.run("r002", "--go")[0] == 0 and env.run("r001", "--go")[0] == 0
    L = out(env.p)
    assert [L.retells(["library", r, "made_with", "prompt"]) for r in ("r001", "r002")] == [False, True]
    assert "the prompt r002 was made with" in retold(env.p, "library:r002")
    assert not [x for x in retold(env.p, "library:r001") if "r001" in x]


def test_a_prompt_the_director_then_wrote_says_nothing_while_the_picture_made_before_does(env, who):
    notes(env.p)
    who("claude")
    assert fp_run(env.p, "cast", "set", "Ada", "--about", "A bell keeper in a long grey coat, forty years old") == 0
    who("director")
    assert fp_run(env.p, "picture", "want", "cast:Ada") == 0 and env.run("r001", "--n", "2", "--go")[0] == 0
    assert fp_run(env.p, "ref", "set", "r001", "--prompt", "A plain wall") == 0
    L = out(env.p)
    assert not L.retells(["library", "r001", "prompt"]) and L.retells(["library", "r001", "candidates", "c01", "made_with", "prompt"])
    assert fp_run(env.p, "picture", "keep", "r001", "c01") == 0
    assert out(env.p).retells(["library", "r001", "made_with", "prompt"])


def test_a_look_and_a_new_looks_change_say_it_when_claude_wrote_them(env, who):
    notes(env.p)
    png(env.p / "refs" / "ada.png")
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/ada.png") == 0
    who("claude")
    assert fp_run(env.p, "picture", "new", "cast:Ada", "--change", "a coat the colour of wet slate, soaked through") == 0
    assert fp_run(env.p, "look", "add", "--title", "Slate and brine at dawn") == 0
    who("director")
    assert "the change in the new look r002" in retold(env.p, "library:r002")
    assert [x for x in retold(env.p, "look:" + ledger(env.p)["looks"][0]["id"]) if x.startswith("the look")]


# --------------------------------------------------------------------------- pictures
@pytest.fixture
def rev(four, tmp_path, monkeypatch):
    """A review with stand-ins for Gemini's tool and ffmpeg, of the world with four pictures to choose from."""
    tools = tmp_path / "rtools"
    monkeypatch.setenv("FILM_REVIEW_TOOL", str(touch(tools / "agy_stub.py", rr.AGY)))
    monkeypatch.setenv("FILM_FFPROBE", str(touch(tools / "ffprobe_stub.py", rr.FFPROBE)))
    monkeypatch.setenv("FILM_FFMPEG", str(touch(tools / "ffmpeg_stub.py", rr.FFMPEG)))
    monkeypatch.setenv("FILM_FP", str(touch(tools / "fp_stub.py", rr.FP)))
    monkeypatch.setenv("STUB_MARKER", str(tmp_path / "agy.jsonl"))
    monkeypatch.setenv("STUB_FP_MARKER", str(tmp_path / "fp.txt"))
    monkeypatch.setenv("STUB_FFMPEG_MARKER", str(tmp_path / "ffmpeg.txt"))
    return four


def reviewed(capsys, p, *argv) -> tuple[int, str]:
    capsys.readouterr()
    code = review.main([str(p), *argv])
    got = capsys.readouterr()
    return code, got.out + got.err


def test_a_picture_to_choose_from_can_be_reviewed_and_a_removed_one_cannot(rev, capsys):
    paths = [c["path"] for c in entry(rev.p)["candidates"]]
    assert "name one with --file" in reviewed(capsys, rev.p, "library:r001")[1]
    code, said = reviewed(capsys, rev.p, "library:r001", "--file", paths[1])
    assert code == 0 and f"{paths[1]} (" in said and paths[0] not in said and "a picture made for library entry r001" in said
    assert fp_run(rev.p, "picture", "remove", "r001", "c02") == 0
    code, said = reviewed(capsys, rev.p, "library:r001", "--file", paths[1])
    assert code != 0 and "would send" not in said
    assert fp_run(rev.p, "picture", "keep", "r001", "c03") == 0
    code, said = reviewed(capsys, rev.p, "library:r001", "--file", paths[1])
    assert code != 0 and "would send" not in said
    assert reviewed(capsys, rev.p, "library:r001", "--file", paths[0])[0] == 0  # another one that still stands


def test_a_folder_of_pictures_goes_without_the_removed_ones_and_one_in_use_goes(rev, capsys):
    paths = [c["path"] for c in entry(rev.p)["candidates"]]
    assert fp_run(rev.p, "picture", "remove", "r001", "c02") == 0
    edit(rev.p, lambda d: d["bible"]["cast"]["Ada"].update(sheet="refs/candidates"))
    code, said = reviewed(capsys, rev.p, "cast:Ada")
    sends = [x for x in said.splitlines() if x.startswith("  refs/candidates/")]
    assert code == 0 and len(sends) == 3 and not [x for x in sends if paths[1] in x]
    assert "not sent: a picture removed from the ones to choose from" in said
    edit(rev.p, lambda d: d["bible"]["cast"]["Ada"].update(sheet=paths[1]))  # removed there, and used here all the same
    assert reviewed(capsys, rev.p, "cast:Ada")[0] == 0


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def test_the_words_comfyui_writes_into_a_picture_do_not_go(rev, capsys, monkeypatch, tmp_path):
    info = PngInfo()
    info.add_text("prompt", json.dumps({"6": {"inputs": {"text": NOTES, "image": "C:/Users/x/projects/alpha/refs/a.png"}}}))
    info.add_text("workflow", NOTES, zip=True)
    info.add_itxt("more", NOTES)
    f = rev.p / "refs" / "made.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(f, pnginfo=info)
    assert fp_run(rev.p, "ref", "add", str(f), "--about", "A bell") == 0
    rid = ledger(rev.p)["library"][-1]["id"]
    seen = {}
    real = review.run_tool

    def tool(cmd, cwd, *a, **k):
        for x in Path(cwd).iterdir():
            seen[x.name] = x.read_bytes()
        return real(cmd, cwd, *a, **k)
    monkeypatch.setattr(review, "run_tool", tool)
    code, said = reviewed(capsys, rev.p, f"library:{rid}", "--go")
    assert code == 0, said
    sent = seen["made.png"]
    assert sent != f.read_bytes() and not [k for k in (b"tEXt", b"zTXt", b"iTXt", b"bell", b"Users") if k in sent]
    (tmp_path / "sent.png").write_bytes(sent)
    with Image.open(tmp_path / "sent.png") as a, Image.open(f) as b:
        assert a.tobytes() == b.tobytes() and not a.info and b.text


def box(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", 8 + len(data)) + kind + data


def test_a_videos_words_become_free_space_and_nothing_else_moves():
    bare = fp.bare_media.without_words
    media = box(b"mdat", b"udta meta frames")
    film = box(b"ftyp", b"isom") + box(b"moov", box(b"mvhd", b"0" * 20) + box(b"trak", box(b"udta", b"secret one")) + box(b"udta", b"secret two")) + media
    got = bare(film)
    assert len(got) == len(film) and b"secret" not in got and got.endswith(media) and got.count(b"free") == 2
    for raw in (b"", b"plain", fp.bare_media.PNG, fp.bare_media.PNG + b"\0\0\0\x05IHDR", box(b"ftyp", b"x") + b"\xff\xff\xff\xffmoov"):
        assert bare(raw) == raw


# --------------------------------------------------------------------------- made by hand, in Google's app
def by_hand(p: Path, prompt: str) -> str:
    assert fp_run(p, "ref", "want", "--kind", "image", "--about", "Ada at the bell", "--cast", "Ada", "--route", "nano-banana-3", "--prompt", prompt) == 0
    return ledger(p)["library"][-1]["id"]


def laid(p: Path, rid: str) -> str:
    return (p / "by_hand" / rid / "prompt.txt").read_text(encoding="utf-8").strip()


def test_the_by_hand_folder_and_the_copied_words_have_none_of_the_notes(env):
    notes(env.p)
    info = PngInfo()
    info.add_text("prompt", NOTES)
    Image.new("RGB", (64, 64)).save(png(env.p / "refs" / "ada.png"), pnginfo=info)
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/ada.png") == 0
    rid = by_hand(env.p, f"Ada, who is the {OF_NOTES}, by a wall.")
    assert fp_run(env.p, "ref", "prepare", rid) == 0
    words = laid(env.p, rid)
    assert "eelskin" not in words and "left out" not in words and words.startswith("Ada") and words.endswith("by a wall.")
    row = server.App(env.projects).assets("alpha")["library"][0]
    assert row["copy"] == {"words": words, "said": ["Words of your session notes are left out of what is copied."]} and "eelskin" in row["prompt"]
    (copy,) = (env.p / "by_hand" / rid).glob("01_*.png")
    assert b"eelskin" not in copy.read_bytes() and b"eelskin" in (env.p / "refs/ada.png").read_bytes()
    assert fp_run(env.p, "ref", "fill", rid, str(png(env.p / "refs" / "hand.png"))) == 0
    made = entry(env.p, rid)["made_with"]
    assert made["prompt"] == words and "changed" not in made  # what was laid out, and the entry's own was not touched since


def test_a_prompt_that_is_a_draft_from_the_notes_is_not_laid_out(env, capsys):
    notes(env.p)
    rid = by_hand(env.p, "A bell on a wet sill")
    mark(env.p, "library", 0, "prompt")
    assert "comes from your session notes" in no(capsys, env.p, "ref", "prepare", rid) and not (env.p / "by_hand" / rid).exists()
    row = server.App(env.projects).assets("alpha")["library"][0]
    assert row["copy"]["words"] == "" and "comes from your session notes" in row["copy"]["said"][0]
    assert fp_run(env.p, "ref", "set", rid, "--prompt", "A bell on a dry sill") == 0 and fp_run(env.p, "ref", "prepare", rid) == 0
    assert laid(env.p, rid) == "A bell on a dry sill"


def test_the_by_hand_press_says_it_when_the_words_may_retell_them(env, who):
    notes(env.p)
    who("claude")
    rid = by_hand(env.p, "A tall keeper by a bell, grey coat, one lamp lit")
    who("director")
    app = server.App(env.projects)
    assert app.assets("alpha")["library"][0]["copy"]["said"] == [LINE]
    assert fp_run(env.p, "ref", "set", rid, "--prompt", "A plain wall") == 0
    assert app.assets("alpha")["library"][0]["copy"] == {"words": "A plain wall", "said": []}


def test_a_kept_picture_is_the_sheet_with_its_contents_marked(four):
    assert fp_run(four.p, "picture", "keep", "r001", "c02") == 0
    ada = ledger(four.p)["bible"]["cast"]["Ada"]
    assert ada["sheet_sha1"] == fp.facts(four.p / ada["sheet"])[0] == entry(four.p)["sha1"]


def test_only_the_kept_picture_arrives_and_it_does_once(w):  # noqa: F811
    w.do("ref", "want", "--kind", "image", "--about", "a lamp", "--scene", "s01", "--route", "krea2")
    rid = w.data()["library"][-1]["id"]
    w.on()
    made = [touch(w.p / f"refs/candidates/{rid}_{i}.png", bytes([64 + i]) * 60) for i in (1, 2)]
    data = w.data()
    data["library"][-1]["candidates"] = [{"id": f"c0{i}", "path": f"refs/candidates/{f.name}", "date": "2026-12-22T10:00:00Z"}
                                         for i, f in enumerate(made, 1)]
    (w.p / fp.LEDGER).write_text(json.dumps(data), encoding="utf-8")
    assert w.look(2)["films"]["f01"]["sent"] == [] and w.items() == []
    assert fp.arrivals._added(["library", rid, "candidates", "c01"], data["library"][-1]["candidates"][0]) is None
    w.do("picture", "keep", rid, "c02")
    w.look(3)
    assert w.items() == [f"library:{rid}"] and w.data()["reports"][-1]["of"] == f"refs/candidates/{rid}_2.png"
