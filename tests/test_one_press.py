"""What goes on one press and comes back whole: a film with all it holds, a line with its sounds. And what comes along by
itself: a sheet's or plate's library entry, and the pictures a new job starts with."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_film_desk import log_add, ok, pdesk, put, refused  # noqa: E402,F401
from test_guises import old_shape
from test_forks import p, run  # noqa: E402,F401
from test_targets import fp, load, png, save, touch  # noqa: E402

from film_production.core import cuts  # noqa: E402
import patch_fp  # noqa: E402

# numbers that only count on, so that nothing is numbered twice
COUNTS = ("removed_max", "audio_seq", "lines_seq", "films_seq", "scenes_seq", "library_seq", "flags_seq", "reports_seq", "pieces_seq")


def plain(x):
    return ({k: plain(y) for k, y in x.items() if k not in (*COUNTS, "log", "updated")} if isinstance(x, dict)
            else [plain(y) for y in x] if isinstance(x, list) else x)


def files(p: Path) -> dict:
    return {f.relative_to(p).as_posix(): f.read_bytes() for f in p.rglob("*") if f.is_file() and f.name != "production.json"}


def money(p: Path) -> dict:
    s = fp.spend_facts(fp.Ledger(str(p)).load())
    return {k: s[k] for k in ("total", "takes", "costs", "outside_usd", "unpriced")}


def last(p: Path) -> str:
    return str(load(p)["log"][-1]["n"])


@pytest.fixture
def full(p, tmp_path):
    """The film f01 of test_forks with a take of $4, and all else a film can hold; a second film beside it."""
    run(p, "audio", "s01", "add", str(touch(p / "audio/door.wav", b"RIFF")), "--kind", "sfx")
    run(p, "flag", "add", "--item", "job:j1", "--text", "look", "--by", "director")
    run(p, "flag", "add", "--item", "film:f01", "--text", "mend this", "--by", "director")
    run(p, "flag", "set", "F002", "--state", "task")
    run(p, "report", "add", "--item", "take:j1/1", "--by", "gemini", "--file", str(touch(tmp_path / "r.md", b"seen")), "--of",
        str(p / "jobs/j1/take_1.mp4"))
    run(p, "take", "j1", "add", str(touch(p / "jobs/j1/take_2.mp4", b"two")))  # no price on record
    run(p, "cost", "add", "--usd", "1.5", "--what", "a voice", "--job", "j1")
    log_add(p, "--job", "j1", "--take", "1", "--usd", "4", "--label", "action", "--seconds", "5")
    run(p, "film", "add", "--title", "Second")
    run(p, "scene", "add", "s09", "--name", "Other", "--film", "f02")
    return p


# --------------------------------------------------------------------------- a film goes whole
def test_a_film_with_all_it_holds_goes_and_undo_brings_every_part_back(full, capsys):
    p = full
    was, there, paid = load(p), files(p), money(p)
    capsys.readouterr()
    run(p, "film", "remove", "f01")
    assert "film f01 removed with 2 scenes, 2 versions, 2 flags, 1 report" in capsys.readouterr().out
    led = load(p)
    assert [f["id"] for f in led["films"]] == ["f02"] and [s["id"] for s in led["scenes"]] == ["s09"]
    assert led["flags"] == [] and led["reports"] == []
    now = files(p)
    assert {k: now[k] for k in there if not k.startswith("backups/")} == {k: v for k, v in there.items() if not k.startswith("backups/")}
    assert money(p) == paid  # not lost with the film, and not counted twice
    (row,) = fp.spend_facts(fp.Ledger(str(p)).load())["removed"]
    assert (row["id"], row["takes"], row["usd"], row["unpriced"]) == ("f01", 2, 4, 1)
    run(p, "revert", last(p))
    assert plain(load(p)) == plain(was) and money(p) == paid
    assert fp.spend_facts(fp.Ledger(str(p)).load())["removed"] == []


def test_the_ids_of_a_removed_film_are_not_given_again_so_undo_always_fits(full, capsys):
    p = full
    run(p, "film", "remove", "f01")
    n = last(p)
    run(p, "scene", "add", "s01", "--name", "Again", "--film", "f02", code=1)
    run(p, "job", "s09", "add", "j1", "--duration", "5", code=1)
    assert "is of the removed film f01, which can be put back" in capsys.readouterr().err
    run(p, "film", "add", "--title", "Third")
    run(p, "scene", "set", "s09", "--name", "Changed since")
    run(p, "revert", n)
    led = load(p)
    assert {f["id"] for f in led["films"]} == {"f01", "f02", "f03"}
    assert next(s for s in led["scenes"] if s["id"] == "s09")["name"] == "Changed since"


def test_undo_of_a_removal_keeps_the_links_made_since(full, capsys):
    p = full
    pic = str(touch(p / "refs/one.png", b"one"))
    run(p, "ref", "add", pic, "--scene", "s01")
    rid = load(p)["library"][-1]["id"]
    run(p, "film", "remove", "f01")
    n = last(p)
    run(p, "ref", "set", rid, "--scene", "s09")
    run(p, "revert", n)
    assert next(x for x in load(p)["library"] if x["id"] == rid)["scenes"] == ["s01", "s09"]


def test_undo_takes_no_film_away_while_a_run_of_it_goes(full, capsys):
    p = full
    run(p, "film", "remove", "f01")  # another one stays removed
    run(p, "film", "remove", "f02")
    run(p, "revert", last(p))
    touch(p / "takes/runs/voice.json", json.dumps({"scene": "s09"}))
    capsys.readouterr()
    run(p, "revert", last(p), code=1)
    assert "A run of film f02 is going" in capsys.readouterr().err and "f02" in {f["id"] for f in load(p)["films"]}


@pytest.mark.parametrize("held", ["flag", "background"])
def test_a_turn_removes_no_film_that_holds_anything(full, capsys, monkeypatch, held):
    p = full
    run(p, "film", "add", "--title", "Third")
    fid = load(p)["films"][-1]["id"]
    if held == "flag":
        run(p, "flag", "add", "--item", f"film:{fid}", "--text", "look here")
    else:
        run(p, "film", "set", fid, "--background", "what came before")
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    capsys.readouterr()
    run(p, "film", "remove", fid, code=3)
    assert fid in {f["id"] for f in load(p)["films"]}


def test_undo_brings_the_film_back_when_one_of_its_files_is_gone(full, capsys):
    p = full
    run(p, "film", "remove", "f01")
    (p / "audio/door.wav").unlink()
    run(p, "revert", last(p))
    assert "door.wav" in "".join(capsys.readouterr())
    assert load(p)["films"][0]["id"] == "f01" or load(p)["films"][-1]["id"] == "f01"


@pytest.mark.parametrize("mark, body", [("going.json", {"job": "j1"}), ("voice.json", {"scene": "s02"}),
                                        ("review.json", {"key": "take:j1/1"}), ("going.json", None)])
def test_a_film_stays_while_a_run_of_it_goes(full, capsys, mark, body):
    p = full
    touch(p / "takes/runs" / mark, "{" if body is None else json.dumps(body))
    was = (p / "production.json").read_bytes()
    run(p, "film", "remove", "f01", code=1)
    assert "A run of film f01 is going" in capsys.readouterr().err and (p / "production.json").read_bytes() == was
    if body is not None:
        run(p, "film", "remove", "f02")  # the other film is not held up by it


def test_the_desk_removes_a_film_and_undoes_it_on_one_press_each(pdesk):
    d = pdesk
    before = d.get("/api/projects/beta/spend")[1]
    was = fp.Ledger(str(d.projects / "beta")).load().data
    out = ok(d, {"op": "film.remove", "fid": "f01"})
    after = d.get("/api/projects/beta/spend")[1]
    assert after["total"] == before["total"] and d.get("/api/projects/beta")[1]["films"] == []
    n = out["change"]["n"]
    status, seen = d.get(f"/api/projects/beta/activity/preview?n={n}")[:2]
    assert status == 200 and seen["refused"] is None
    ok(d, {"op": "change.revert", "n": n, "seen": seen["seen"]})  # its job j_b names a shot that is not there, now as before
    assert plain(d.ledger("beta")) == plain(was)


# --------------------------------------------------------------------------- a line and its sounds
def test_a_line_goes_with_its_sounds_in_one_change_and_comes_back(p):
    run(p, "audio", "s01", "add", str(touch(p / "audio/l01.wav", b"RIFF")), "--kind", "voice")
    led = load(p)
    cuts.in_use(led["films"][0])["sounds"][0]["made_from"] = {"line": "l01", "text_sha1": fp.text_sha1("Once.")}
    save(p, led)
    was, n = load(p), len(load(p)["log"])
    run(p, "line", "s01", "remove", "l01", code=1)  # neither way was said
    run(p, "line", "s01", "remove", "l01", "--with-audio")
    led = load(p)
    assert led["scenes"][0]["lines"] == [] and cuts.in_use(led["films"][0])["sounds"] == [] and (p / "audio/l01.wav").is_file()
    assert len(led["log"]) == n + 1
    run(p, "revert", last(p))
    assert plain(load(p)["scenes"]) == plain(was["scenes"]) and plain(load(p)["films"]) == plain(was["films"])


# --------------------------------------------------------------------------- the library entry of a sheet or plate
def test_a_sheet_and_a_plate_get_their_entry_in_the_same_save_and_never_two(p, capsys):
    had = len(load(p)["library"])
    n = len(load(p)["log"])
    run(p, "cast", "add", "Ann", "--about", "a smith", "--sheet", str(touch(p / "refs/ann.png", png(8, 8))))
    led = load(p)
    e = led["library"][-1]
    assert len(led["log"]) == n + 1 and len(led["library"]) == had + 1
    assert (e["path"], e["cast"], e["tags"], e["scenes"], e["about"]) == ("refs/ann.png", ["Ann"], ["character"], [], "a smith")
    run(p, "cast", "set", "Ann", "--about", "older")
    run(p, "location", "add", "Yard", "--about", "wet stone")
    run(p, "location", "fill", "Yard", str(touch(p / "refs/yard.png", png(8, 9))))
    led = load(p)
    assert led["library"][-1]["locations"] == ["Yard"] and len(led["library"]) == had + 2
    run(p, "location", "add", "Gate", "--plate", str(p / "refs/yard.png"))  # the same file: the same entry
    assert len(load(p)["library"]) == had + 2
    run(p, "cast", "add", "Zed", "--sheet", str(p / load(p)["library"][0]["path"]))
    assert len(load(p)["library"]) == had + 2


def test_a_cast_member_whose_sheet_has_its_entry_can_still_be_removed_and_undone(p):
    run(p, "cast", "add", "Ann", "--sheet", str(touch(p / "refs/ann.png", png(8, 8))))
    was = load(p)
    run(p, "cast", "remove", "Ann")
    led = load(p)
    assert "Ann" not in led["bible"]["cast"] and led["library"][-1]["cast"] == [] and led["library"][-1]["path"] == "refs/ann.png"
    run(p, "revert", last(p))
    assert plain(load(p)) == plain(was)


# --------------------------------------------------------------------------- the pictures a new job starts with
@pytest.fixture
def drawn(p):
    """s01's shot shows Ann in the Yard, both drawn, and Bob, who has words only."""
    run(p, "cast", "add", "Ann", "--sheet", str(touch(p / "refs/ann.png", png(8, 8))))
    run(p, "cast", "add", "Bob", "--about", "a guard")
    run(p, "location", "add", "Yard", "--plate", str(touch(p / "refs/yard.png", png(8, 9))))
    run(p, "shot", "s01", "set", "s01_sh010", "--cast", "Ann,Bob", "--location", "Yard")
    return p


def job(p, jid):
    return next(j for s in load(p)["scenes"] for j in s["jobs"] if j["id"] == jid)


def named(p, jid):
    by = {e["id"]: e["path"] for e in load(p)["library"]}
    return [(by[r["ref"]], r["role"]) for r in job(p, jid)["refs"]]


def test_a_new_job_starts_with_the_sheets_and_plates_of_its_shots(drawn, capsys):
    p = drawn
    had = job(p, "j1")
    run(p, "job", "s01", "add", "j2", "--duration", "5", "--shots", "s01_sh010")
    assert named(p, "j2") == [("refs/ann.png", "character"), ("refs/yard.png", "location")]
    run(p, "job", "s01", "add", "j3", "--duration", "5")  # no shots: nothing to go by
    assert job(p, "j3")["refs"] == []
    run(p, "job", "s01", "add", "j1", "--duration", "6")
    run(p, "job", "s01", "set", "j1", "--shots", "s01_sh010")
    assert job(p, "j1")["refs"] == had["refs"]  # a job that is there is not touched


def test_a_new_job_sends_what_was_left_ticked_and_nothing_else(drawn, capsys):
    p = drawn
    add = ("job", "s01", "add")
    run(p, *add, "j2", "--duration", "5", "--shots", "s01_sh010", "--pictures", '[{"location": "Yard"}]')
    assert named(p, "j2") == [("refs/yard.png", "location")]
    run(p, *add, "j3", "--duration", "5", "--shots", "s01_sh010", "--pictures", "[]")
    assert job(p, "j3")["refs"] == []
    was = (p / "production.json").read_bytes()
    for bad in ('[{"cast": "Bob"}]', '[{"cast": "Nobody"}]', "[1]", "{", '[{}]'):
        run(p, *add, "j4", "--duration", "5", "--shots", "s01_sh010", "--pictures", bad, code=1)
    run(p, *add, "j2", "--duration", "5", "--pictures", "[]", code=1)  # it is there already
    assert (p / "production.json").read_bytes() == was


def test_what_the_model_does_not_take_is_left_out_and_said(drawn, capsys, monkeypatch):
    p = drawn
    limit = fp.picture_limit
    patch_fp.put(monkeypatch, "picture_limit", lambda sc, target: 1 if target == "seedance" else limit(sc, target))
    capsys.readouterr()
    run(p, "job", "s01", "add", "j2", "--duration", "5", "--shots", "s01_sh010")
    assert named(p, "j2") == [("refs/ann.png", "character")]
    assert "notice: The model takes 1 reference picture for this take, so these are not sent: Yard." in capsys.readouterr().out
    run(p, "scene", "set", "s01", "--motion", "chain")
    run(p, "job", "s01", "add", "j3", "--duration", "5", "--shots", "s01_sh010", "--target", "h3")
    assert job(p, "j3")["refs"] == [] and "not sent: Ann, Yard." in capsys.readouterr().out


def test_a_picture_whose_entry_is_missing_gets_it_with_the_job(drawn):
    p = drawn
    led = old_shape(p)  # a world from before a sheet got its entry by itself
    led["library"] = [e for e in led["library"] if e["path"] not in ("refs/ann.png", "refs/yard.png")]
    save(p, led)
    run(p, "job", "s01", "add", "j2", "--duration", "5", "--shots", "s01_sh010")
    assert named(p, "j2") == [("refs/ann.png", "character"), ("refs/yard.png", "location")]


def test_an_older_world_reads_as_it_was_and_is_not_written(drawn, capsys):
    p = drawn
    led = old_shape(p)
    led["library"] = [e for e in led["library"] if e["path"] != "refs/ann.png"]
    assert "removed_films" not in led
    save(p, led)
    was = (p / "production.json").read_bytes()
    for cmd in (("status",), ("next",), ("ready",), ("verify",), ("film", "list"), ("affected",)):
        run(p, cmd[0], *cmd[1:])
    assert fp.spend_facts(fp.Ledger(str(p)).load())["removed"] == [] and (p / "production.json").read_bytes() == was


def test_the_form_knows_what_a_new_job_can_send(pdesk):
    d = pdesk
    sc = d.get("/api/projects/beta/model")[1]["scenes"][0]
    assert sc["pictures"]["seedance"] == fp.load_targets().PICTURES_MAX["seedance"] and "h3" in sc["pictures"]
    assert all(j["by_hand"] is False for j in sc["jobs"])
    jid = sc["jobs"][0]["id"]
    touch(d.projects / f"beta/jobs/{jid}/job.json", json.dumps({"route": "fal-seedance", "inputs": {}}))
    assert d.get("/api/projects/beta/model")[1]["scenes"][0]["jobs"][0]["by_hand"] is True
