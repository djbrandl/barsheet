"""Tests for two versions of a text side by side: the lines (desk/compare.py) and the desk's GET .../compare."""
from __future__ import annotations

import time

from test_film_desk import ok, pdesk, touch  # noqa: F401  (the desk's fixtures and builders)

from film_production import fp  # noqa: E402  (test_film_desk puts scripts/ on the path)
import compare  # noqa: E402  (test_film_desk loads the server, which puts desk's folder)


def shape(a, b):
    return [r["is"] for r in compare.rows(a, b)]


def side(rows, k):
    return ["".join(words for words, _ in r[k]["text"]) for r in rows if r[k]]


def test_the_lines_of_both_come_back_whole_and_in_order():
    a = "One.\n\nThe door is red.\nShe waits by the door.\nGone soon.\nLast.\n"
    b = "One.\n\nThe door is blue.\nA dog barks at nothing.\nShe waits by the old door.\nLast.\nPost.\n"
    rows = compare.rows(a, b)
    assert side(rows, "a") == a.splitlines() and side(rows, "b") == b.splitlines()
    assert [r["is"] for r in rows] == ["same", "same", "changed", "added", "changed", "removed", "same", "added"]
    assert [r["a"]["n"] for r in rows if r["a"]] == list(range(1, 7))
    door = rows[2]
    assert [t for t, marked in door["a"]["text"] if marked] == ["red"] and [t for t, m in door["b"]["text"] if m] == ["blue"]


def test_a_list_that_is_renumbered_keeps_its_lines_together():
    rows = compare.rows("1. He sits.\n2. The lamp burns on.\n3. Morning.\n",
                        "1. He sits.\n2. Mara watches from the stair.\n3. The lamp burns on.\n4. Morning.\n")
    assert [r["is"] for r in rows] == ["same", "added", "changed", "changed"]
    assert [[t for t, marked in r["b"]["text"] if marked] for r in rows[2:]] == [["3"], ["4"]]


def test_edges():
    assert compare.rows("", "") == [] and compare.rows("x\r\ny\r\n", "x\ny") and set(shape("x\r\ny\r\n", "x\ny")) == {"same"}
    assert shape("", "a\nb\n") == ["added", "added"] and shape("a\n", "") == ["removed"]
    assert shape("alpha beta\n", "wholly other words here\n") == ["removed", "added"]  # not one line changed into the other
    long = "word " * 45_000
    assert shape(long + "a", long + "b") == ["removed", "added"]  # past LONG: whole lines, no word by word


def test_a_very_long_line_is_compared_by_its_sentences_and_in_no_time():
    words = [f"word{i % 977} and more of it" for i in range(1600)]
    for joint, marked in ((". ", ["changed here and more of it. "]), (" ", None)):
        a = joint.join(words)
        b = joint.join([*words[:800], "changed here and more of it", *words[801:]])
        began = time.monotonic()
        rows = compare.rows(a + "\n", b + "\n")
        assert len(a) > 36_000 and time.monotonic() - began < 2
        assert side(rows, "a") == [a] and side(rows, "b") == [b]
        if marked:
            assert [r["is"] for r in rows] == ["changed"] and [t for t, m in rows[0]["b"]["text"] if m] == marked


def test_two_texts_with_nothing_in_common_take_no_time_and_every_line_is_there():
    a, b = ("\n\n".join(f"{x}{i} walks to the door and waits for the rain to end" for i in range(1990)) for x in "pq")
    again = "\n".join(f"line {i % 7}" for i in range(9000))
    for one, other in ((a, b), (again, again[::-1]), (again, "\n".join(f"line {i % 5}" for i in range(9000)))):
        began = time.monotonic()
        rows = compare.rows(one, other)
        assert time.monotonic() - began < 4
        assert side(rows, "a") == one.split("\n") and side(rows, "b") == other.split("\n")


def test_past_the_time_limit_changed_lines_are_whole_and_like_ones_still_stand_together(monkeypatch):
    a, b = "One.\nThe door opens slowly.\nTwo.\n1. Three.\n", "One.\nThe door opens.\nTwo.\n2. Three.\n"
    assert [r["is"] for r in compare.rows(a, b)] == ["same", "changed", "same", "changed"]
    monkeypatch.setattr(compare, "ENOUGH", 0)
    rows = compare.rows(a, b)
    assert [r["is"] for r in rows] == ["same", "removed", "added", "same", "changed"]
    assert rows[-1]["b"]["text"] == [["2. Three.", True]]


def test_every_text_kind_compares_and_a_missing_file_is_said(pdesk):
    d = pdesk
    beta = d.projects / "beta"
    get = lambda q: d.get(f"/api/projects/beta/compare?{q}")[:2]
    for kind in ("story", "script", "song"):
        ok(d, {"op": "text.new", "scope": "project", "kind": kind, "text": "Once.\nThe end.\n"})
    assert get("scope=project&kind=song") == (409, {"error": "There is only one version, so there is nothing to compare it with."})
    for kind in ("story", "script", "song"):
        ok(d, {"op": "text.new", "scope": "project", "kind": kind, "text": "Twice.\nThe end.\n"})
    text = (beta / "scenes/s01/beats_v001.md").read_text(encoding="utf-8")
    for op, name in (("art", "beats"), ("plan", "plan")):
        f = touch(beta / f"scenes/s01/{name}_v002.md", (beta / f"scenes/s01/{name}_v001.md").read_text(encoding="utf-8") + "\nmore\n")
        argv = ["art", str(beta), "s01", "beats", "add", str(f)] if op == "art" else ["plan", str(beta), "s01", "add", str(f)]
        assert fp.main(argv) in (0, None)
    ok(d, {"op": "job.add", "scene": "s01", "id": "j_new", "duration": 4, "shots": ["s01_sh010"], "target": "h3"})
    for n in (1, 2):
        ok(d, {"op": "text.new", "scope": "j_new", "kind": "prompt", "text": f"Shot {n}.\n"})
    for scope, kind in (("film:f01", "story"), ("film:f01", "script"), ("project", "song"), ("s01", "beats"), ("s01", "plan"),
                        ("j_new", "prompt")):
        status, out = get(f"scope={scope}&kind={kind}")
        assert status == 200 and (out["a"]["v"], out["b"]["v"], out["current"]) == ("v1", "v2", "v2"), (kind, out)
        assert any(r["is"] != "same" for r in out["rows"]) and [x["v"] for x in out["versions"]] == ["v1", "v2"]
    assert text  # the first beats list is still there
    ok(d, {"op": "text.new", "scope": "film:f01", "kind": "story", "text": "Thrice.\n"})
    pair = lambda q: tuple(get("scope=film:f01&kind=story" + q)[1][k]["v"] for k in ("a", "b"))
    assert [pair(q) for q in ("", "&a=v1", "&a=v3", "&a=v2&b=v1", "&b=v1")] == [
        ("v2", "v3"), ("v1", "v3"), ("v2", "v3"), ("v2", "v1"), ("v2", "v1")]
    for path in beta.glob("story/story_v001.md"):
        path.unlink()
    out = get("scope=film:f01&kind=story&a=v1")[1]
    assert out["a"]["error"] == "the file is missing" and out["b"]["error"] is None and out["rows"] == []
    assert get("scope=film:f01&kind=story&a=v9")[0] == 404
    for q in ("scope=s01&kind=stills", "kind=story", "scope=nope&kind=beats", "scope=film:f01&kind=beats"):
        assert get(q)[0] == 400, q
    before = (beta / "production.json").read_bytes()
    get("scope=film:f01&kind=story")
    assert (beta / "production.json").read_bytes() == before  # read only
