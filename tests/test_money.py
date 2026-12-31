"""What is spent (core/money.py): each dollar once, and what cannot be read counted as not known and named."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from world_file import read_world  # noqa: E402
from test_requests_store import base, fp, jd, lock, put, short_waits, store, touch, world  # noqa: E402, F401
from film_production.core import money  # noqa: E402

takes = fp.sibling("takes")


def outside(world: Path) -> list[tuple]:
    return [(r["job"], r["take"], r["state"], r["usd"]) for r in fp.off_ledger(fp.Ledger(str(world)).load())]


def spent(world: Path) -> tuple[float, int]:
    s = fp.world_spend(fp.Ledger(str(world)).load())
    return s["total"], s["unpriced"]


def add_log(world: Path, *lines) -> Path:
    return touch(world / "takes/log.jsonl", "".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines))


@pytest.mark.parametrize("x, usd", [(1, 1.0), (0, 0.0), (2.5, 2.5), (-1, None), (True, None), ("3", None), (None, None),
                                    (float("nan"), None), (float("inf"), None), (1e7, None), ([], None)])
def test_a_figure_that_cannot_be_one_is_not_known(x, usd):
    assert base.dollars(x) == usd


@pytest.mark.parametrize("state, rows, total", [
    (store.NOTHING, [], (0, 0)), (store.ASKED, [("j", 1, "asked", 2.5)], (2.5, 0)), (store.UNCLEAR, [("j", 1, "asked", 2.5)], (2.5, 0)),
    (store.ANSWERED, [("j", 1, "sent", 2.5)], (2.5, 0)), (store.FAILED, [("j", 1, "sent", 2.5)], (2.5, 0)),
    (store.FETCHED, [("j", 1, "here", 2.5)], (2.5, 0)), (store.REGISTERED, [], (2.5, 0)), (store.NOT_MADE, [], (0, 0)),
    (store.HELD, [("j", 1, "unread", None)], (0, 1)), (store.DAMAGED, [("j", 1, "unread", None)], (0, 1)), (store.OTHER, [], (0, 0))])
def test_a_request_counts_once_in_every_state(world, jd, lock, capsys, state, rows, total):  # noqa: F811
    put(jd, lock, state)
    assert (outside(world), spent(world)) == (rows, total)
    capsys.readouterr()
    assert fp.main(["status", str(world)]) in (0, None)
    assert ("cannot be read: version 1 of j" in capsys.readouterr().out) == (state in (store.HELD, store.DAMAGED))
    assert takes.main(["check", str(world), "--job", "j", "--seconds", "5", "--cap-usd", "3", "--price-usd", "1"]) == (total[0] > 0)


def test_a_line_of_the_log_that_does_not_read_is_not_known_and_the_others_count(world, capsys):  # noqa: F811
    good = {"job": "j", "take": 1, "usd": 0.5, "usd_est": False}
    add_log(world, good, "not json", '{"half": ', "7", {"kind": "cap", "job": "j", "usd": 9})
    assert outside(world) == [("j", 1, "log", 0.5), (money.THE_LOG, None, "unread", None)] and spent(world) == (0.5, 1)
    assert fp.main(["status", str(world)]) in (0, None)
    assert "not known, because it cannot be read: the take log" in capsys.readouterr().out
    with pytest.raises(takes.UserError, match="line 2 is not JSON"):  # whoever needs all of it is told
        takes.read_log(world)


def test_a_log_that_is_not_text_is_not_an_empty_one(world):  # noqa: F811
    touch(world / "takes/log.jsonl", b"\xff\xfe\x00")
    assert spent(world) == (0, 1)


def test_when_nobody_can_say_whose_the_requests_are_they_count_here_and_it_is_said(world, jd, lock):  # noqa: F811
    put(jd, lock, store.ANSWERED)
    touch(world / "takes/runs" / store.ELSEWHERE, json.dumps({"req-1": "other"}))
    assert outside(world) == [] and spent(world) == (0, 0)
    touch(world / "takes/runs" / store.ELSEWHERE, "{")
    assert outside(world) == [("j", 1, "sent", 2.5), (money.WHOSE, None, "unread", None)]


def test_a_figure_of_the_ledger_that_cannot_be_read_breaks_nothing_and_is_not_known(world, jd, lock):  # noqa: F811
    put(jd, lock, store.REGISTERED)
    led = read_world(world)
    led["scenes"][0]["jobs"][0]["takes"][0]["usd"] = "a lot"
    led["costs"] = [{"usd": 4, "what": "a plugin"}, {"usd": -1, "what": "money back"}, {"what": "no figure"}]
    touch(world / "production.json", json.dumps(led))
    assert spent(world) == (3, 2)


def test_the_cap_counts_what_was_paid_for_and_never_arrived(world, jd, lock, capsys):  # noqa: F811
    put(jd, lock, store.UNCLEAR)
    capsys.readouterr()
    assert takes.main(["check", str(world), "--job", "j", "--seconds", "5", "--cap-usd", "3", "--price-usd", "1"]) == 1
    said = capsys.readouterr().out
    assert "0 version(s) on record (0 logged, 1 paid for and not in the ledger), $2.50 spent" in said
    assert "$2.50 spent + $1.00 is over the $3.00 cap" in said


def test_the_spend_page_and_the_cap_check_say_the_same_of_a_job(world, jd, lock):  # noqa: F811
    put(jd, lock, store.REGISTERED)
    add_log(world, {"job": "j", "take": 1, "usd": 3}, {"job": "j", "take": 2, "usd": 1})
    touch(jd / "take_3.json", json.dumps({"prediction_id": "req-3", "price_estimate_usd": 0.5}))
    touch(jd / "take_2.json", json.dumps({"prediction_id": "req-2", "price_estimate_usd": 0.1}))  # the higher charge stands
    L = fp.Ledger(str(world)).load()
    [jb] = fp.spend_facts(L)["films"][0]["jobs"]
    assert jb["cap_spent"] == 4.5 == money.cap_total(money.against_cap(L.data, L.outside, "j"))


@pytest.mark.parametrize("logged, counts", [(0, 2.5), (1, 2.5), (None, 2.5), (4, 4)])
def test_the_higher_charge_of_a_take_counts_against_its_cap(world, jd, lock, logged, counts):  # noqa: F811
    put(jd, lock, store.REGISTERED)
    add_log(world, {"job": "j", "take": 1, "usd": logged})
    L = fp.Ledger(str(world)).load()
    assert money.against_cap(L.data, money.read(L.data, world), "j") == [{"take": 1, "where": "log", "usd": counts}]


def test_a_cost_of_the_take_counts_against_its_cap_and_is_no_version(world, jd, lock, capsys):  # noqa: F811
    put(jd, lock, store.REGISTERED)
    for argv in (["--usd", "2", "--what", "upscale", "--job", "j"], ["--usd", "9", "--what", "a plugin"], ["--usd", "9", "--what", "other", "--job", "k"]):
        assert fp.main(["cost", str(world), "add", *argv]) in (0, None)
    L = fp.Ledger(str(world)).load()
    [jb] = [x for x in fp.spend_facts(L)["films"][0]["jobs"] if x["cap_spent"]]
    was = money.cap_total([r for r in money.against_cap(L.data, money.read(L.data, world), "j") if r["where"] != "cost"])
    assert jb["cap_spent"] == was + 2
    check = ["check", str(world), "--job", "j", "--seconds", "5", "--price-usd", "1", "--cap-usd"]
    capsys.readouterr()
    assert takes.main([*check, str(was + 2.5)]) == 1
    said = capsys.readouterr().out
    assert "1 version(s) on record" in said and f"${was + 2:.2f} spent with 1 other cost;" in said
    assert takes.main([*check, str(was + 3)]) == 0


@pytest.mark.parametrize("line", ['{"job": ["a"], "take": 1, "usd": 1}', '{"job": "j", "take": {"a": 1}, "usd": 1}',
                                  '{"kind": "judge", "job": {}, "take": 1}', "[" * 200000],
                         ids=["job", "take", "judge", "deep"])
def test_a_line_of_a_shape_no_command_writes_does_not_read(world, capsys, line):  # noqa: F811
    add_log(world, line, {"job": "j", "take": 1, "usd": 0.5})
    assert outside(world) == [("j", 1, "log", 0.5), (money.THE_LOG, None, "unread", None)] and spent(world) == (0.5, 1)
    capsys.readouterr()
    assert fp.main(["status", str(world)]) in (0, None)
    assert "not known, because it cannot be read: the take log" in capsys.readouterr().out
    with pytest.raises(takes.UserError, match="line 1 is"):
        takes.read_log(world)


def test_lines_without_a_number_are_each_a_take(world):  # noqa: F811
    add_log(world, {"job": "j", "usd": 0.5}, {"job": "j", "usd": 0.25}, {"job": "j", "usd": "?"}, {"job": "j", "take": 1, "usd": None})
    assert spent(world) == (0.75, 2)
    L = fp.Ledger(str(world)).load()
    assert money.cap_total(money.against_cap(L.data, money.read(L.data, world), "j")) == 0.75
    assert takes.main(["check", str(world), "--job", "j", "--seconds", "5", "--cap-usd", "3", "--price-usd", "1"]) == 0


def test_a_request_with_the_number_of_another_take_counts_beside_it(world, jd, lock, capsys):  # noqa: F811
    """Takes 1 and 2 of the ledger came from elsewhere; the request that was never fetched is file no. 1."""
    for n in (1, 2):
        assert fp.main(["take", str(world), "j", "add", str(touch(world / f"other/x{n}.mp4", b"%d" % n)), "--usd", "1"]) in (0, None)
    touch(jd / "take_1.json", json.dumps({"price_estimate_usd": 2.36, "asked": {"id": "a", "usd": 2.36}}))
    add_log(world, {"job": "j", "take": 1, "usd": 1.5})  # the log goes by the ledger's numbers
    L = fp.Ledger(str(world)).load()
    rows = money.against_cap(L.data, money.read(L.data, world), "j")
    assert sorted((r["take"], r["where"], r["usd"]) for r in rows) == [(1, "asked", 2.36), (1, "log", 1.5), (2, "ledger", 1.0)]
    [jb] = fp.spend_facts(L)["films"][0]["jobs"]
    assert jb["cap_spent"] == pytest.approx(4.86)
    capsys.readouterr()
    assert takes.main(["check", str(world), "--job", "j", "--seconds", "5", "--cap-usd", "5", "--price-usd", "1"]) == 1
    assert "$4.86 spent + $1.00 is over the $5.00 cap" in capsys.readouterr().out
