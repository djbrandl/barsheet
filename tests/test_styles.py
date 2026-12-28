"""Tests for styles: the art style that is added to a picture's prompt when it goes out, where it is chosen, and what a
picture keeps of it. Nothing is sent and no folder is opened."""
from __future__ import annotations

import pytest

from test_looks import add_picture, home, row  # noqa: F401  (home is a fixture; it sets the paths)
from film_production import fp, review_run, styles  # noqa: E402
from test_film_desk import ok, pdesk, refused, touch  # noqa: E402,F401
from test_picture_prompts import hand, prepare, want  # noqa: F401

PHOTO = ("A character reference photograph for a film: the face, front on.\n\nA tall woman, about forty.\n\n"
         "Skin with visible pores and fine lines, real cloth with weight and wear. A real photograph, not a render.\n\n3:4, 2K. No panels.")
INK = "Black ink on rough paper, no outlines."


def style(d, **body) -> str:
    return ok(d, {"op": "style.add", "title": "Ink", **body})["lines"][0].split()[1]


@pytest.mark.parametrize("said, left", [
    (PHOTO, "A character reference picture for a film: the face, front on.\n\nA tall woman, about forty.\n\n3:4, 2K. No panels."),
    ("Real hair with separate strands, real cloth with weight and wear. A real photograph, not a render.", ""),
    ("A real photograph of a mill. Low sun.", "A picture of a mill. Low sun."),
    ("Photorealistic full-body portrait of a tall man.", "Full-body portrait of a tall man."),
    ("A mill. He holds a photograph album.", "A mill. He holds a picture album."),
    ("Real hair falls over one eye. A mill.", "Real hair falls over one eye. A mill.")])
def test_a_style_takes_the_place_of_the_photograph(said, left):
    assert styles.without_photograph(said) == left


def test_the_prompt_as_it_goes_out():
    k = {"words": INK}
    assert styles.applied("A mill", k) == f"A mill. {styles.LEAD} {INK}"
    assert styles.applied(PHOTO, None) == PHOTO and styles.applied(PHOTO, {"words": " "}) == PHOTO and styles.applied("", k) == ""
    one, two = styles.applied(PHOTO, k, 1), styles.applied(PHOTO, k, 2)
    assert one.split("\n\n")[-2:] == [f"{styles.LEAD} {INK}", styles.SHOWN.format(s="", v="s", it="it")]
    assert "The last 2 attached pictures show this art style" in two and "from them" in two


def test_the_first_style_is_in_use_and_a_film_or_a_picture_has_its_own_choice(hand):  # noqa: F811
    d, rid = hand, want(hand, prompt="A mill at eye level.")
    before = row(d, rid)
    sid = style(d, words=INK)
    now = row(d, rid)
    assert d.ledger("beta")["style"] == sid and now["sent"].endswith(INK) and now["prompt"] == before["prompt"] == before["sent"]
    assert now["mark"] != before["mark"]  # a press on the page as it was starts nothing
    other = style(d, title="Oil", words="Oil paint.")
    assert d.ledger("beta")["style"] == sid
    fid = d.ledger("beta")["films"][0]["id"]
    ok(d, {"op": "style.use", "id": other, "film": fid})
    if len(d.ledger("beta")["films"]) == 1:
        assert row(d, rid)["sent"].endswith("Oil paint.") and row(d, rid)["style"]["source"] == "film"
    ok(d, {"op": "style.use", "id": "none", "ref": rid})
    e = row(d, rid)
    assert e["sent"] == e["prompt"] and e["style"]["now"] is None and e["mark"] == before["mark"]
    refused(d, {"op": "style.use", "id": "none", "ref": rid})
    ok(d, {"op": "style.use", "id": "same", "ref": rid})
    ok(d, {"op": "style.remove", "id": other})  # chosen for the film: the choice goes with it
    assert "style" not in d.ledger("beta")["films"][0] and row(d, rid)["sent"].endswith(INK)
    refused(d, {"op": "style.use", "id": "same"})
    ok(d, {"op": "style.use", "id": "none"})
    assert "style" not in d.ledger("beta") and row(d, rid)["sent"] == before["sent"]


def test_an_example_picture_goes_along_last_and_what_was_laid_out_is_kept(hand):  # noqa: F811
    d, p = hand, hand.projects / "beta"
    pic = add_picture(d)
    sid = style(d, words=INK, refs=[pic])
    text = next(x for x in d.ledger("beta")["library"] if x["id"] == d.rid)["prompt"]
    status, got = prepare(d, d.rid)[:2]
    assert got["references"][-1] == f"style only {pic}"
    laid = (p / fp.HAND_DIR / d.rid / "prompt.txt").read_text(encoding="utf-8").strip()
    assert laid == row(d, d.rid)["sent"] and "The last attached picture shows" in laid and INK in laid
    refused(d, {"op": "ref.remove", "id": pic})
    touch(p / "refs/_inbox/laid.png", b"\x89PNG\r\n\x1a\nmade")
    ok(d, {"op": "ref.fill", "id": d.rid, "file": "refs/_inbox/laid.png"})
    made = fp.shelf.in_use(next(x for x in d.ledger("beta")["library"] if x["id"] == d.rid))["made_with"]
    assert made["prompt"] == laid and made["style"] == {"id": sid, "title": "Ink", "plain": text} and "changed" not in made
    again = ok(d, {"op": "ref.another", "id": d.rid})["change"]["item"].split(":")[1]
    e = row(d, again)
    assert e["prompt"] == text and e["sent"].count(INK) == 1 and e["style"]["own"] is None
    ok(d, {"op": "style.use", "id": "none"})  # another take keeps the style its picture was made with
    later = ok(d, {"op": "ref.another", "id": d.rid})["change"]["item"].split(":")[1]
    assert row(d, later)["style"]["own"] == sid and INK in row(d, later)["sent"]


def test_a_new_version_of_a_picture_keeps_the_style_it_starts_from(hand):  # noqa: F811
    d = hand
    style(d, words=INK)
    rid = ok(d, {"op": "cast.newlook", "name": "Mara", "change": "a grey coat", "route": "nano-banana-3"})["change"]["item"].split(":")[1]
    assert INK not in row(d, rid)["sent"]
    ok(d, {"op": "style.use", "id": "ST001", "ref": rid})
    assert INK in row(d, rid)["sent"]


def test_what_is_refused_and_what_is_undone(pdesk):  # noqa: F811
    d, p = pdesk, str(pdesk.projects / "beta")
    refused(d, {"op": "style.add", "title": "Ink", "refs": [want(d)]})  # not there yet
    refused(d, {"op": "style.add", "title": " "})
    refused(d, {"op": "style.add", "title": "Ink", "words": "x" * (styles.WORDS_MAX + 1)})
    n = ok(d, {"op": "style.add", "title": "Ink", "words": INK})["change"]["n"]
    refused(d, {"op": "style.set", "id": "ST001", "title": " "})
    assert fp.main(["revert", p, str(n)]) == 0 and not d.ledger("beta").get("styles") and "style" not in d.ledger("beta")


def test_a_video_prompt_without_the_styles_words_is_a_notice(pdesk):  # noqa: F811
    d = pdesk
    L = fp.Ledger(str(d.projects / "beta")).load()
    job = next(jb for sc in L.data["scenes"] for jb in sc["jobs"] if fp.prompt_text(L, jb)[0])
    was = fp.lock_notices(L, job)
    film = fp.film_of_job(L.data, job)
    (film or L.data)["style"] = "ST001"
    L.data["styles"] = [{"id": "ST001", "title": "Ink", "words": INK}]
    assert [x for x in fp.lock_notices(L, job) if x not in was] == [
        f"The style Ink is in use and its words are not in take {job['id']}'s prompt {fp.prompt_text(L, job)[1]}."]
    (film or L.data)["style"] = "none"
    assert fp.lock_notices(L, job) == was


def test_gemini_is_asked_for_the_style_alone(pdesk, capsys):  # noqa: F811
    d = pdesk
    p, pic = str(d.projects / "beta"), add_picture(d)
    assert review_run.main([p, f"library:{pic}", "--brief", "style"]) == 0
    said = capsys.readouterr().out
    assert "Describe only its art style" in said and "at most 700 characters" in said and "Its description:" not in said
    assert review_run.main([p, "cast:Mara", "--brief", "style"]) != 0


def test_a_first_draft_of_a_styles_words(hand):  # noqa: F811
    sid = style(hand)
    said = hand.app.routine_line("beta", f"Draft the routine style-words for {sid}.")
    assert f"for the style {sid}" in said and "pipelines/film/routines/style-words.md" in said
