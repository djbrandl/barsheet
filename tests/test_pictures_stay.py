"""What of the pictures does not go to Google: one that was removed from those to choose from, and what ComfyUI writes into
its files (its graph, with paths on this PC). A picture to choose from can be reviewed by itself, and a kept one arrives once.
ComfyUI and Gemini are stand-ins, and nothing is sent."""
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
from test_film_desk import desk, touch  # noqa: F401  (desk is a fixture)
from test_film_desk_runs import rw  # noqa: F401  (a fixture)
from test_making import edit, entry, env, four, fp_run, ledger, png  # noqa: F401  (env and four are fixtures)

import fp

NOTES = "The keeper of the drowned bell wears a coat of grey eelskin.\n"
review = rr.review_run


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


def test_the_copies_for_a_picture_made_by_hand_go_without_them_too(env):
    info = PngInfo()
    info.add_text("prompt", NOTES)
    Image.new("RGB", (64, 64)).save(png(env.p / "refs" / "ada.png"), pnginfo=info)
    assert fp_run(env.p, "cast", "set", "Ada", "--sheet", "refs/ada.png") == 0
    assert fp_run(env.p, "ref", "want", "--kind", "image", "--about", "Ada at the bell", "--cast", "Ada", "--route", "nano-banana-3", "--prompt", "Ada by a wall.") == 0
    rid = ledger(env.p)["library"][-1]["id"]
    assert fp_run(env.p, "ref", "prepare", rid) == 0
    (copy,) = (env.p / "by_hand" / rid).glob("01_*.png")
    assert b"eelskin" not in copy.read_bytes() and b"eelskin" in (env.p / "refs/ada.png").read_bytes()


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
