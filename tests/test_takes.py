"""Tests for scripts/film_production/takes.py (price planner, take log, pre-generation check).

Every test works on a tmp_path project; nothing under projects/ is read or written.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

from film_production import takes  # noqa: E402


def run(*argv) -> int:
    return takes.main([str(a) for a in argv])


def test_price_matches_the_rate_card():
    assert takes.price(5, "480p") == pytest.approx(1.1025)
    assert takes.price(5, "480p", guide=5) == pytest.approx(1.323)          # 10 billed s x 0.2205 x 0.6
    assert takes.price(10, "720p", guide=10) == pytest.approx(5.676)
    assert takes.price(15, "1080p", guide=15) == pytest.approx(20.952)
    assert takes.price(10, "720p", route="replicate") == pytest.approx(9.676)


@pytest.mark.parametrize("seconds, res, route", [(3, "480p", "fal"), (31, "480p", "fal"), (5.5, "480p", "fal"),
                                                  (10, "1080p", "replicate")])
def test_price_refuses_what_the_route_cannot_render(seconds, res, route):
    with pytest.raises(takes.UserError):
        takes.price(seconds, res, route=route)


def plan_file(tmp_path, **over):
    plan = {"scene": "s01", "cap_usd": 20, "generations": [
        {"id": "g1", "label": "performance", "delivers": "the two lines at the door", "seconds": 8, "guide": 8, "runs": 3},
        {"id": "g2", "label": "action", "delivers": "the leap to the ledge", "seconds": 5, "guide": 5, "res": "720p"},
    ]}
    plan.update(over)
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    return path


def test_plan_prices_drafts_by_default_and_passes_under_its_cap(tmp_path, capsys):
    assert run("plan", plan_file(tmp_path)) == 0
    out = capsys.readouterr().out
    assert "480p" in out and "$6.35" in out          # g1: 16 billed s x 0.1323 = 2.1168 x3
    assert "total $9.19 against a cap of $20.00" in out


def test_plan_is_refused_over_cap_without_cap_or_without_a_label(tmp_path, capsys):
    assert run("plan", plan_file(tmp_path, cap_usd=5)) == 1
    assert "over its cap" in capsys.readouterr().out
    assert run("plan", plan_file(tmp_path, cap_usd=None)) == 1
    assert "dollar cap" in capsys.readouterr().out
    bad = plan_file(tmp_path, generations=[{"id": "g1", "delivers": "x", "seconds": 5}])
    assert run("plan", bad) == 1
    assert "every generation has one job" in capsys.readouterr().out


def add(proj, *extra):
    return run("log", proj, "add", "--job", "j1", "--label", "action", "--seconds", 5, "--guide", 5, *extra)


def test_log_appends_stamps_and_estimates(tmp_path):
    assert add(tmp_path) == 0
    assert add(tmp_path, "--changed", "none", "--fact", "figure reached the door at 00:03.2", "--usd", "1.40") == 0
    lines = (tmp_path / "takes" / "log.jsonl").read_text(encoding="utf-8").splitlines()
    first, second = (json.loads(x) for x in lines)
    assert (first["take"], first["changed"], first["usd_est"]) == (1, "first take", True)
    assert first["usd"] == pytest.approx(1.323) and first["res"] == "480p"
    assert (first["model"], first["route"]) == ("seedance-2.5", "fal") and first["date"].endswith("Z")
    assert (second["take"], second["usd"], second["usd_est"]) == (2, 1.4, False)
    assert second["facts"] == ["figure reached the door at 00:03.2"]


def test_log_refuses_a_second_take_with_no_changed_and_a_pass_with_no_verdict(tmp_path, capsys):
    assert add(tmp_path) == 0
    assert add(tmp_path) == 1
    assert "--changed is required" in capsys.readouterr().err
    assert run("log", tmp_path, "add", "--job", "t1", "--label", "test", "--seconds", 5, "--asset", "bronson",
               "--passed") == 1
    assert "needs --asset and --verdict" in capsys.readouterr().err
    assert add(tmp_path, "--changed", "none", "--take", 1) == 1
    assert "never rewritten" in capsys.readouterr().err


def test_log_find_matches_all_words_across_fields(tmp_path, capsys):
    add(tmp_path, "--flag", "blood on the blade")
    add(tmp_path, "--changed", "removed the word blade", "--fail", "the leap landed short of the ledge")
    capsys.readouterr()
    assert run("log", tmp_path, "find", "ledge", "short") == 0
    out = capsys.readouterr().out
    assert "version 2 of j1" in out and "1 entry matched" in out


def check(proj, *extra):
    return run("check", proj, "--job", "j1", "--seconds", 5, "--guide", 5, *extra)


def test_check_refuses_past_the_dollar_cap_and_never_says_go(tmp_path, capsys):
    add(tmp_path)
    add(tmp_path, "--changed", "none")
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 5) == 0
    assert "This check is not the go" in capsys.readouterr().out
    assert check(tmp_path, "--cap-usd", 3.5) == 1          # 2.646 spent + 1.323 next
    assert "Raising a cap is the director's call" in capsys.readouterr().out


def test_many_versions_are_noted_and_refused_only_at_a_count_that_was_asked_for(tmp_path, capsys):
    add(tmp_path)
    for _ in range(6):
        add(tmp_path, "--changed", "none")
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 100) == 0
    out = capsys.readouterr().out
    assert "7 versions on record" in out and "REFUSED" not in out
    assert check(tmp_path, "--cap-usd", 100, "--cap-takes", 7) == 1
    assert check(tmp_path, "--cap-usd", 9) == 1            # the dollar cap still stops it


def test_check_gates_assets_on_a_passed_test_and_notes_a_stale_stamp(tmp_path, capsys):
    assert check(tmp_path, "--cap-usd", 10, "--assets", "bronson") == 1
    assert "no passed motion test" in capsys.readouterr().out
    assert run("log", tmp_path, "add", "--job", "t_bronson", "--label", "test", "--seconds", 5, "--asset", "bronson",
               "--passed", "--verdict", "holds up in motion", "--model", "seedance-2.0") == 0
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 10, "--assets", "bronson") == 0
    assert "evidence expires" in capsys.readouterr().out


def test_check_points_at_flagged_wording_and_past_fails(tmp_path, capsys):
    add(tmp_path, "--flag", "blood on the blade", "--fail", "refused by the filter")
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("She wipes the Blood on the Blade across her sleeve.", encoding="utf-8")
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 10, "--prompt", prompt) == 0
    out = capsys.readouterr().out
    assert "tripped a filter before" in out and "refused by the filter" in out


def records(proj) -> list[dict]:
    return takes.read_log(Path(proj))


def test_judge_appends_a_record_and_merged_folds_it_into_the_take(tmp_path, capsys):
    add(tmp_path, "--win", "the walk")
    assert run("log", tmp_path, "judge", "--job", "j1", "--take", 1, "--fail", "the leap landed short") == 0
    assert run("log", tmp_path, "judge", "--job", "j1", "--take", 1, "--win", "the walk and the turn") == 0
    raw = records(tmp_path)
    assert [r.get("kind") for r in raw] == [None, "judge", "judge"]
    assert raw[1]["fail"] == "the leap landed short" and raw[1]["win"] is None and raw[1]["passed"] is False
    (m,) = takes.merged(raw)
    assert (m["logged"], m["win"], m["fail"]) == (True, "the walk and the turn", "the leap landed short")
    assert m["judged"] == raw[2]["date"] and m["usd"] == pytest.approx(1.323)
    assert "kind" not in raw[0] and raw[0]["win"] == "the walk"      # the take entry itself is never rewritten


def test_judge_needs_a_field_and_a_pass_needs_a_verdict_and_a_logged_asset(tmp_path, capsys):
    assert run("log", tmp_path, "judge", "--job", "j1", "--take", 1) == 1
    assert "nothing to record" in capsys.readouterr().err
    assert run("log", tmp_path, "judge", "--job", "j1", "--take", 1, "--passed") == 1
    assert "needs --verdict" in capsys.readouterr().err
    add(tmp_path)
    assert run("log", tmp_path, "judge", "--job", "j1", "--take", 1, "--passed", "--verdict", "holds") == 1
    assert "not logged with an asset" in capsys.readouterr().err
    assert run("log", tmp_path, "add", "--job", "t1", "--label", "test", "--seconds", 5, "--asset", "Bronson") == 0
    assert run("log", tmp_path, "judge", "--job", "t1", "--take", 1, "--passed", "--verdict", "holds") == 0
    (test_take,) = [m for m in takes.merged(records(tmp_path)) if m["job"] == "t1"]
    assert test_take["passed"] is True and test_take["verdict"] == "holds"


def test_judge_of_a_ledger_take_that_was_never_logged_is_a_stub_and_not_a_take(tmp_path, capsys):
    assert run("log", tmp_path, "judge", "--job", "j9", "--take", 2, "--fail", "bad hands") == 0
    (stub,) = takes.merged(records(tmp_path))
    assert (stub["logged"], stub["job"], stub["take"], stub["fail"], stub["win"]) == (False, "j9", 2, "bad hands", None)
    assert takes.logged(takes.merged(records(tmp_path))) == []
    capsys.readouterr()
    assert run("log", tmp_path, "show") == 0
    out = capsys.readouterr().out
    assert "version 2 of j9 (not in the log)" in out and "FAIL (director): bad hands" in out and "total: 0 version(s)" in out
    assert run("log", tmp_path, "find", "hands") == 0 and "1 entry matched" in capsys.readouterr().out
    assert run("log", tmp_path, "add", "--job", "j9", "--label", "action", "--seconds", 5) == 0      # take 1, not 2
    assert run("log", tmp_path, "add", "--job", "j9", "--label", "action", "--seconds", 5, "--take", 2,
               "--changed", "none") == 0                                                              # a stub never blocks the log


def test_cap_records_the_last_value_and_show_prints_it(tmp_path, capsys):
    assert run("log", tmp_path, "cap", "--job", "j1", "--usd", 0) == 1
    assert "above 0" in capsys.readouterr().err
    assert run("log", tmp_path, "cap", "--job", "j1", "--usd", 5) == 0
    assert run("log", tmp_path, "cap", "--job", "j1", "--usd", "12.5") == 0
    raw = records(tmp_path)
    assert takes.cap_for(raw, "j1") == 12.5 and takes.cap_for(raw, "other") is None
    assert takes.merged(raw) == []                                  # a cap is not a take
    add(tmp_path)
    capsys.readouterr()
    assert run("log", tmp_path, "show") == 0
    assert "j1: 1 version(s) (1 action), $1.32, cap $12.50" in capsys.readouterr().out


def test_uncapped_notes_that_there_is_no_cap_and_still_holds_one_that_is_set(tmp_path, capsys):
    add(tmp_path)
    capsys.readouterr()
    assert check(tmp_path, "--uncapped") == 0
    out = capsys.readouterr().out
    assert out.startswith("cap: none for j1") and "note: no dollar cap is set for j1" in out and "REFUSED" not in out
    run("log", tmp_path, "cap", "--job", "j1", "--usd", 2)
    capsys.readouterr()
    assert check(tmp_path, "--uncapped") == 1
    assert "over the $2.00 cap" in capsys.readouterr().out


def test_check_uses_the_recorded_cap_unless_cap_usd_is_given(tmp_path, capsys):
    add(tmp_path)
    capsys.readouterr()
    assert check(tmp_path) == 1                                     # neither: refused, and says how to set one
    out = capsys.readouterr().out
    assert "REFUSED: no dollar cap is set for j1" in out and "log <project> cap" in out
    run("log", tmp_path, "cap", "--job", "j1", "--usd", 2)
    capsys.readouterr()
    assert check(tmp_path) == 1                                     # 1.323 spent + 1.323 next > 2
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("cap $2.00 (recorded ") and "over the $2.00 cap" in out
    assert check(tmp_path, "--cap-usd", 3) == 0                     # the given cap wins over the recorded one
    assert capsys.readouterr().out.splitlines()[0] == "cap $3.00 (given with --cap-usd)"


def test_check_reads_a_judged_asset_pass_and_a_stub_fail_from_the_merged_view(tmp_path, capsys):
    run("log", tmp_path, "add", "--job", "t_b", "--label", "test", "--seconds", 5, "--asset", "bronson")
    assert check(tmp_path, "--cap-usd", 10, "--assets", "bronson") == 1
    capsys.readouterr()
    run("log", tmp_path, "judge", "--job", "t_b", "--take", 1, "--passed", "--verdict", "holds up")
    run("log", tmp_path, "judge", "--job", "j1", "--take", 4, "--fail", "the cape clipped the arm")
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 10, "--assets", "bronson") == 0
    assert "version 4: the cape clipped the arm" in capsys.readouterr().out


def test_check_counts_ledger_takes_that_were_never_logged(tmp_path, capsys):
    """A take registered in the production ledger was paid for: it counts toward the cap and the take count."""
    ledger = {"scenes": [{"jobs": [{"id": "j1", "takes": [{"n": 1, "usd": 3.0}, {"n": 2, "usd": None},
                                                            {"n": 3, "usd": 1.0}]},
                                    {"id": "other", "takes": [{"n": 1, "usd": 50.0}]}]}]}
    (tmp_path / "production.json").write_text(json.dumps(ledger), encoding="utf-8")
    assert add(tmp_path, "--take", 3, "--usd", 2) == 0     # logged: the log's charge stands for take 3
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 20) == 0
    out = capsys.readouterr().out
    assert "3 version(s) on record (1 logged, 2 in the ledger only), $5.00 spent" in out
    assert "version(s) 2 have no charge on record" in out
    assert check(tmp_path, "--cap-usd", 6) == 1
    assert "$5.00 spent + $1.32 is over the $6.00 cap" in capsys.readouterr().out
    assert check(tmp_path, "--cap-usd", 20, "--cap-takes", 3) == 1
    assert "3 versions are on record" in capsys.readouterr().out


def test_check_takes_the_runners_price_over_the_rates_held_here(tmp_path, capsys):
    """The runner's dry run is the figure that counts: a quote above the rate card must be able to break the cap."""
    add(tmp_path)                                                   # 1.323 spent
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 3) == 0                     # rates: 1.323 + 1.323 fits
    capsys.readouterr()
    assert check(tmp_path, "--cap-usd", 3, "--price-usd", 1.9) == 1
    out = capsys.readouterr().out
    assert "the next version is $1.90" in out and "the runner's figure" in out and "+ $1.90 is over the $3.00 cap" in out
    assert check(tmp_path, "--cap-usd", 3, "--price-usd", 1.5) == 0


def test_check_refuses_a_take_the_rates_cannot_price_unless_told_cap_and_spend_only(tmp_path, capsys):
    """Replicate 1080p and non-whole seconds are not on the card: check refuses without a price. The desk's first
    stage asks for cap and spend only, which passes while spend is under the cap and never says the take is clear."""
    add(tmp_path)                                                   # 1.323 spent
    capsys.readouterr()
    assert run("check", tmp_path, "--job", "j1", "--seconds", 5, "--res", "1080p", "--route", "replicate",
               "--cap-usd", 3) == 1
    out = capsys.readouterr().out
    assert "REFUSED: the rates on file cannot price this version" in out and "--price-usd" in out
    assert "clear to ask" not in out
    assert run("check", tmp_path, "--job", "j1", "--seconds", 5.5, "--cap-usd", 3, "--cap-and-spend-only") == 0
    out = capsys.readouterr().out
    assert "the next version is not priced here" in out and "the version itself is not priced yet" in out
    assert "clear to ask" not in out
    assert run("check", tmp_path, "--job", "j1", "--seconds", 5.5, "--cap-usd", 1.3, "--cap-and-spend-only") == 1
    assert "has reached the $1.30 cap" in capsys.readouterr().out
    assert run("check", tmp_path, "--job", "j1", "--seconds", 5.5, "--cap-usd", 3, "--price-usd", 2) == 1
    assert run("check", tmp_path, "--job", "j1", "--seconds", 5.5, "--cap-usd", 3, "--price-usd", 1.5) == 0


def test_parallel_log_adds_never_log_one_take_twice(tmp_path):
    import subprocess
    script = Path(takes.__file__)
    cmds = [[sys.executable, str(script), "log", str(tmp_path), "add", "--job", "j1", "--label", "test", "--take", "1",
             "--seconds", "5"] for _ in range(6)]
    procs = [subprocess.Popen(c, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for c in cmds]
    codes = [p.wait(timeout=120) for p in procs]
    for p in procs:
        p.stderr.close()
    assert sorted(codes) == [0, 1, 1, 1, 1, 1]
    assert len([e for e in takes.read_log(tmp_path) if e.get("take") == 1]) == 1
    assert (tmp_path / "takes" / "log.jsonl.lock").is_file()


@pytest.mark.parametrize("usd", ["1e999", "inf", "nan", "-1"])
def test_a_cap_must_be_a_finite_dollar_figure(tmp_path, capsys, usd):
    with pytest.raises(SystemExit):
        run("log", tmp_path, "cap", "--job", "j1", f"--usd={usd}")
    assert takes.cap_for(takes.read_log(tmp_path), "j1") is None


def test_a_non_finite_cap_already_in_the_log_is_not_a_cap(tmp_path):
    (tmp_path / "takes").mkdir()
    takes.log_path(tmp_path).write_text('{"kind": "cap", "job": "j1", "usd": 4}\n{"kind": "cap", "job": "j1", "usd": Infinity}\n',
                                        encoding="utf-8")
    assert takes.cap_for(takes.read_log(tmp_path), "j1") == 4.0


# --------------------------------------------------------------------------- a conversation on the desk (2026-12-21)
@pytest.mark.parametrize("argv,what", [
    (["log", "{p}", "judge", "--job", "j1", "--take", "1", "--verdict", "keep"], "recording a verdict for version 1"),
    (["log", "{p}", "cap", "--job", "j1", "--usd", "50"], "setting the dollar cap for take j1"),
    (["log", "{p}", "add", "--job", "j1", "--label", "test", "--seconds", "5", "--win", "the turn"],
     "recording a verdict with a version of take j1"),
    (["log", "{p}", "add", "--job", "j1", "--label", "test", "--seconds", "5", "--passed"], "recording a verdict"),
    (["check", "{p}", "--job", "j1", "--seconds", "5", "--cap-usd", "99"], "setting the dollar cap for take j1"),
    (["check", "{p}", "--job", "j1", "--seconds", "5", "--uncapped"], "going on without a dollar cap for take j1"),
])
def test_the_panel_mark_refuses_verdicts_and_caps(tmp_path, capsys, monkeypatch, argv, what):
    p = tmp_path / "proj"
    p.mkdir()
    args = [x.replace("{p}", str(p)) for x in argv]
    monkeypatch.setenv("FILM_DESK_PANEL", "")
    assert run(*args) == 3
    err = capsys.readouterr().err
    assert err.startswith("error: that is the director's to do on the desk: " + what) and err.count("\n") == 1
    assert not (p / "takes").exists()  # nothing logged
    monkeypatch.delenv("FILM_DESK_PANEL")
    assert run(*args) in (0, 1)  # without the mark it runs (a check may still refuse on its own facts)
    capsys.readouterr()


def test_the_panel_mark_allows_reads_prices_and_a_pending_take(tmp_path, capsys, monkeypatch):
    p = tmp_path / "proj"
    p.mkdir()
    monkeypatch.setenv("FILM_DESK_PANEL", "1")
    assert run("price", "--seconds", "5") == 0
    assert run("log", p, "add", "--job", "j1", "--label", "test", "--seconds", "5", "--fact", "her hand drifts") == 0
    assert run("log", p, "show") == 0 and run("log", p, "find", "hand") == 0
    assert run("check", p, "--job", "j1", "--seconds", "5", "--cap-takes", "3") in (0, 1)  # it only holds back
    assert "that is the director's" not in capsys.readouterr().err


def test_plan_refuses_a_cap_that_is_no_figure_and_runs_that_are_no_count(tmp_path, capsys):
    assert run("plan", plan_file(tmp_path, cap_usd=True)) == 1  # true is no dollar
    assert "dollar cap" in capsys.readouterr().out
    for runs in (-40, 0, 1.5, True):
        bad = plan_file(tmp_path, generations=[{"id": "g1", "label": "action", "delivers": "x", "seconds": 5, "guide": 5, "runs": runs}])
        assert run("plan", bad) == 1
        assert "'runs' must be a whole number of 1 or more" in capsys.readouterr().out


def test_a_record_is_never_joined_to_a_line_that_was_cut_short(tmp_path):
    proj = tmp_path / "p"
    takes.append_record(proj, {"kind": "cap", "job": "j", "usd": 5})
    path = takes.log_path(proj)
    with open(path, "ab") as fh:
        fh.write(b'{"kind": "cap", "job": "j", "us')  # a write the power cut
    takes.append_record(proj, {"kind": "cap", "job": "j", "usd": 9})
    lines = path.read_bytes().split(b"\n")
    assert json.loads(lines[0])["usd"] == 5 and json.loads(lines[2])["usd"] == 9 and lines[3] == b""
