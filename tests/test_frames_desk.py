"""The desk's side of the frames of a clip (desk/static/js/frames.js): the two presses on a take that pull a frame and attach it (job.frame, job.frames), what the page is
told of a take's frames, and the press and its dialog on the take's page. ffmpeg is the real one; nothing is sent."""
from __future__ import annotations

import shutil

import pytest

from test_film_desk import desk, ok, refused  # noqa: F401  (a fixture)
from test_find import NODE
from test_frames import A, B, C, D, HW, SD, add_job, frames, job, load, p, reel, reel_id, run, sends  # noqa: F401  (fixtures)
from test_pictures_page import page  # noqa: F401  (a fixture)
from test_take_page import SHOOT, takes

pytestmark = pytest.mark.skipif(not all(map(shutil.which, ("ffmpeg", "ffprobe"))), reason="ffmpeg is not on this PC")


@pytest.fixture
def world(desk, p):  # noqa: F811
    """The scene of test_frames as the world `beta` of a desk, with a HappyWan take of the shots A, B, C and D, a Seedance take of them and a HappyWan take of D alone."""
    at = desk.projects / "beta"
    shutil.copytree(p, at)
    add_job(at, "hw", shots=[A, B, C, D], **HW)
    add_job(at, "sd", shots=[A, B], **SD)
    add_job(at, "bare", shots=[D], **HW)
    return desk, at


def framed(at, jid="hw"):
    return [(x, role) for x, role in sends(at, jid) if role == "framing"]


def last(at) -> int:
    return load(at)["log"][-1]["n"]


def the_takes(d) -> dict:
    return {x["id"]: x for x in d.get("/api/projects/beta/takes?film=f01")[1]["jobs"]}


def test_one_frame_is_pulled_and_attached_in_one_save_with_one_undo(world):
    d, at = world
    n = last(at)
    out = ok(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": B, "at": 3})
    assert framed(at) == [(B, "framing")] and [e["frame"]["t"] for e in frames(at)] == [2.5]
    assert last(at) == n + 1 and out["change"]["n"] == n + 1 and out["change"]["item"] == "job:hw"
    assert any("pulled" in x for x in out["lines"]) and any("take hw sends the frame of shot sh020 at 2.5 s" in x for x in out["lines"])
    again = ok(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": B, "at": 3})
    assert framed(at) == [(B, "framing")] and len(frames(at)) == 1 and last(at) == n + 1 and again["change"]["n"] is None
    ok(d, {"op": "change.revert", "n": n + 1, "seen": n + 1})
    assert framed(at) == [] and frames(at) == []


def test_a_frame_that_is_there_is_only_attached_also_one_taken_off_by_hand(world):
    d, at = world
    run(at, "shot", "s01", "frame", A)
    (one,) = frames(at)
    ok(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": A})
    assert frames(at) == [one] and framed(at) == [(A, "framing")]
    ok(d, {"op": "job.ref.remove", "scene": "s01", "id": "hw", "ref": one["id"]})
    assert job(at, "hw")["without"] == [f"frame:{one['id']}"]
    ok(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": A})
    assert "without" not in job(at, "hw") and framed(at) == [(A, "framing")]


def test_one_for_each_shot_pulls_those_that_are_missing_and_attaches_all_in_one_save(world):
    d, at = world
    run(at, "shot", "s01", "frame", B, "--at", "2")
    n = last(at)
    ok(d, {"op": "job.frames", "scene": "s01", "id": "hw"})
    assert [e["frame"]["shot"] for e in frames(at)] == [B, A, C] and framed(at) == [(A, "framing"), (B, "framing"), (C, "framing")] and last(at) == n + 1
    ok(d, {"op": "job.frames", "scene": "s01", "id": "hw"})
    assert len(frames(at)) == 3 and last(at) == n + 1
    assert framed(at, "sd") == []


def test_a_press_that_cannot_be_is_refused_in_plain_words_and_changes_nothing(world):
    d, at = world
    was = (at / "production.json").read_bytes()
    for op, more in (("job.frame", {"shot": A}), ("job.frames", {})):
        assert "takes no picture for a shot's framing and poses. Choose HappyWan" in refused(d, {"op": op, "scene": "s01", "id": "sd", **more})
        assert "No shot of take bare came from a clip" in refused(d, {"op": op, "scene": "s01", "id": "bare", **({"shot": D} if more else {})})
    assert "came from no clip" in refused(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": D})
    assert "outside shot" in refused(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": A, "at": 3})
    assert (at / "production.json").read_bytes() == was and not (at / "refs/frames").exists()


def test_the_page_is_told_the_frames_of_a_takes_shots_that_came_from_a_clip(world):
    d, at = world
    run(at, "shot", "s01", "frame", B, "--at", "3.5")
    run(at, "shot", "s01", "frame", B, "--at", "2.5")
    got = the_takes(d)
    early, late = sorted(frames(at), key=lambda e: e["frame"]["t"])
    assert got["hw"]["frames"] == {"clip": reel_id(at), "shots": [{"id": A, "from": 0, "to": 2, "frames": []}, {"id": B, "from": 2, "to": 4, "frames": [early["id"], late["id"]]},
                                                                {"id": C, "from": 4, "to": 6, "frames": []}]}
    assert got["bare"]["frames"] is None
    (row,) = [x for x in d.get("/api/projects/beta/model?film=f01")[1]["library"] if x["id"] == early["id"]]
    assert row["frame"] == early["frame"]


@NODE
def test_the_take_has_the_press_only_for_a_model_that_takes_framing_and_its_dialog_pulls(world, page):  # noqa: F811
    d, at = world
    before = takes(d)
    ok(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": A})
    after = takes(d)
    got = page(SHOOT.replace("Object.assign(job('j_b'), { prompt: prompt('v1'), cap: { usd: 20 } });", "") + """
      const press_ = () => link(el, act('frames_from_clip').words);
      const has = {};
      for (const id of ['sd', 'bare', 'hw']) { await open_(id); has[id] = !!press_(); }
      press_().click();
      await settle();
      const dialog = () => text(over());
      const first = dialog(), each = !!link(over(), act('pull_frames').words), fields = over().all.filter((x) => x.tagName === 'INPUT').map((x) => [x.value, x.getAttribute('min'), x.getAttribute('max')]);
      answer = () => { jobs.splice(0, jobs.length, ...DATA.after.takes.jobs); DATA.model = DATA.after.model; return { change: { n: 7, item: 'job:hw' }, names: DATA.project.names }; };
      link(over(), act('pull_frame').words).click();
      await settle();
      out({ has, first, each, fields, sent, then: dialog(), said: note(), attached: text(el) });
    """.replace("open_(id)", "(id === 'sd' ? open(id) : go(id))"), {**before, "after": after})
    assert got["has"] == {"sd": False, "bare": False, "hw": True}
    assert "Frames from the Clip" in got["first"] and "No frame yet." in got["first"] and got["each"]
    assert got["fields"] == [["1", "0", "2"], ["3", "2", "4"], ["5", "4", "6"]]
    assert got["sent"] == [{"op": "job.frame", "scene": "s01", "id": "hw", "shot": A, "at": 1}]
    assert "At 1 s of the clip, sent" in got["then"]
    assert "Pulled and attached: the frame of" in got["said"] and "at 1 s." in got["said"]
    assert "framing and poses" in got["attached"]


# ----------------------------------------------------------------------------- the dialog while the page goes on
DIALOG = SHOOT.replace("Object.assign(job('j_b'), { prompt: prompt('v1'), cap: { usd: 20 } });", "") + r"""
  answer = () => { jobs.splice(0, jobs.length, ...DATA.after.takes.jobs); DATA.model = DATA.after.model; return { change: { n: 7, item: 'job:hw' }, names: DATA.project.names }; };
  const dialog = async () => { await open('hw'); link(el, act('frames_from_clip').words).click(); await settle(); };
  const pull = async () => { link(over(), act('pull_frame').words).click(); await settle(); };
  const toasts = () => text(document.getElementById('toasts'));
"""


@pytest.fixture
def pulled(world):
    d, at = world
    before = takes(d)
    ok(d, {"op": "job.frame", "scene": "s01", "id": "hw", "shot": A})
    return {**before, "after": takes(d)}


@NODE
@pytest.mark.parametrize("gone, says", [
    ("await go('sd');", "Pulled and attached: the frame of"),  # another take is open by then: what is said is of the take it was pressed on
    ("view.unmount();", "The frame is attached to its take.")])
def test_a_press_that_ends_after_the_dialog_is_closed_is_still_said_with_its_undo(pulled, page, gone, says):  # noqa: F811
    got = page(DIALOG + f"""
      await dialog();
      const free = slow();
      await pull();
      link(over(), 'Close').click();
      {gone}
      free();
      await settle();
      out({{ said: note(), undo: !!link(document.getElementById('note'), 'Undo'), toasts: toasts() }});
    """, pulled)
    assert says in got["said"] and got["undo"] and got["toasts"] == ""


@NODE
def test_a_press_that_fails_says_so_in_the_dialog_or_after_it_in_a_toast(pulled, page):  # noqa: F811
    got = page(DIALOG + """
      const was = globalThis.fetch;
      globalThis.fetch = async (url, init) => (init && init.method === 'POST' ? { ok: false, status: 400, headers: { get: () => 'application/json' }, json: async () => ({ error: 'The clip is gone.' }) } : was(url, init));
      await dialog();
      await pull();
      const open_ = [text(over()), toasts(), link(over(), act('pull_frame').words).disabled];
      const free = slow();
      await pull();
      link(over(), 'Close').click();
      free();
      await settle();
      out({ open_, toasts: toasts(), said: note() });
    """, pulled)
    assert "The clip is gone." in got["open_"][0] and got["open_"][1:] == ["", False] and got["toasts"] == "The clip is gone." and got["said"] == ""


@NODE
def test_a_shot_that_got_no_frame_is_said_in_the_bar(pulled, page):  # noqa: F811
    got = page(DIALOG + """
      const all = answer;
      answer = () => ({ ...all(), lines: ['x', 'notice: No frame of shot s01_sh020 was pulled: The clip r014 has no picture at 2.5 s.'] });
      await dialog();
      link(over(), act('pull_frames').words).click();
      await settle();
      out(note());
    """, pulled)
    assert "Pulled and attached: the frame of" in got and "was pulled: The clip" in got and "has no picture at 2.5 s." in got


@NODE
def test_a_read_that_a_later_one_overtakes_ends_with_what_the_page_shows(pulled, page):  # noqa: F811
    got = page(DIALOG + """
      await dialog();
      const was = globalThis.fetch, gates = [];
      globalThis.fetch = async (url, init) => { if (/[/]takes([?]|$)/.test(String(url)) && !(init && init.method === 'POST')) await new Promise((ok) => gates.push(ok)); return was(url, init); };
      await pull();
      rev += 1; // the world moved on, so this is a read of its own
      const later = view.update(at('hw'));
      await settle();
      const reads = gates.length;
      gates[0]();
      await settle();
      const early = note();
      gates[1]();
      await later;
      await settle();
      out({ reads, early, said: note() });
    """, pulled)
    assert got["reads"] == 2 and got["early"] == "" and "Pulled and attached: the frame of" in got["said"]


@NODE
def test_a_frame_that_goes_in_another_role_is_said_so(world, page):  # noqa: F811
    d, at = world
    run(at, "shot", "s01", "frame", A)
    run(at, "job", "s01", "ref", "hw", "add", frames(at)[0]["id"], "--role", "look")
    got = page(DIALOG + "await dialog(); out(text(over()));", takes(d))
    assert "At 1 s of the clip, sent for the look" in got
