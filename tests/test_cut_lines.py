"""The spoken lines on the cut (spoken.py: where each is said there, and what says it already), their lane on the Cut page, and the quick
preview of the whole cut (film_file.py). Stand-ins for ffmpeg and ffprobe: nothing is rendered."""
from __future__ import annotations

import json
import threading
import time

import pytest

import test_fp_mcp as tm
from test_cut_reel import film_of
from test_film_cut_pages import CUT, NODE, cut_answers
from test_film_desk import SAME, ok, pdesk  # noqa: F401  (a fixture)
from test_fp_mcp import world  # noqa: F401  (a fixture)
from test_pictures_page import page  # noqa: F401  (a fixture)
from test_review_run import env, touch  # noqa: F401  (a fixture)

from film_production import cut_reel, fp, review_run, spoken
from film_production.desk import film_file

FILM = "/api/projects/beta/film-file"


def fp_(p, *argv):
    assert fp.main([argv[0], str(p), *argv[1:]]) in (0, None), argv


def said(d):
    """Two lines, one in each shot of s01 (0-4 and 4-8 s); the second has a recording. Nothing is laid."""
    sc = d["scenes"][0]
    sc["audio"] = []
    sc["lines"] = [{"id": "l01", "who": "Ana", "text": "Who is there?", "at_s": 1}, {"id": "l02", "who": "Bo", "text": "Only the wind.", "at_s": 6.5, "clip": "r009"}]
    d["library"].append({"id": "r009", "path": "audio/line.wav", "kind": "audio", "tags": ["line"], "about": "", "seconds": 1.2})


@pytest.fixture
def there(env):  # noqa: F811
    film_of(env.p, said)
    return env.p


def lines(p) -> dict:
    L = fp.Ledger(str(p)).load()
    sc = L.data["scenes"][0]
    return {x["line"]["id"]: x for x in spoken.on_cut(L, sc, *cut_reel.shots_of(L, sc))}


# --------------------------------------------------------------------------- where a line is said on the cut
def test_a_line_goes_with_its_shot(there):
    at = lambda: {k: x["at_s"] for k, x in lines(there).items()}  # noqa: E731
    assert at() == {"l01": 1, "l02": 6.5}
    fp_(there, "scene", "cut", "s01", "later", "--shot", "s01_01")
    assert at() == {"l02": 2.5, "l01": 5}
    fp_(there, "scene", "cut", "s01", "off", "--shot", "s01_02")
    assert at() == {"l01": 1}


def test_a_line_whose_moment_is_trimmed_off_stays_inside_its_shot(there):
    fp_(there, "scene", "cut", "s01", "trim", "--shot", "s01_02", "--from", "4", "--to", "6")
    x = lines(there)["l02"]
    assert (x["at_s"], x["len_s"]) == (4.8, 1.2)  # the shot plays from 4 to 6, and the line was 2.5 s into it
    fp_(there, "scene", "cut", "s01", "trim", "--shot", "s01_01", "--from", "0", "--to", "2")
    assert {k: v["at_s"] for k, v in lines(there).items()} == {"l01": 1, "l02": 2.8}


def test_a_line_with_no_time_stands_with_the_shot_that_has_its_words_and_after_what_is_said_there(env):  # noqa: F811
    def words(d):
        said(d)
        d["scenes"][0]["shots"][1]["action"] = 'Bo turns and says: "Only the wind."'
        del d["scenes"][0]["lines"][1]["at_s"]
    film_of(env.p, words)
    x = lines(env.p)["l02"]
    assert (x["at_s"], x["placed"], x["shot"]) == (4.3, False, "s01_02")


# --------------------------------------------------------------------------- what says it already
def change(p, fn):
    f = p / "production.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    fn(d)
    f.write_text(json.dumps(d), encoding="utf-8")


@pytest.mark.parametrize("how, heard", [("nothing", None), ("recording sent", "take"), ("words in its prompt", "take"), ("a silent take", None), ("file gone", None),
                                        ("another take has it", None), ("laid", "sound")])
def test_what_says_a_line_already(env, how, heard):  # noqa: F811
    def make(d):
        said(d)
        jb = d["scenes"][0]["jobs"][0]
        t = jb["takes"][0]
        if how in ("recording sent", "a silent take", "file gone"):
            t["made_with"] = {"refs": [{"id": "r009", "role": "voice"}], "settings": {"sound": how != "a silent take"}}
        if how == "another take has it":
            jb["takes"].append({**t, "n": 2, "verdict": "pending", "path": "jobs/j_a/take_2.mp4", "made_with": {"refs": [{"id": "r009", "role": "voice"}]}})
        if how == "laid":
            d["scenes"][0]["audio"] = [{"id": "a01", "kind": "voice", "path": "audio/line.wav", "label": "", "at_s": 1, "made_from": {"line": "l02"}}]
    film_of(env.p, make)
    if how == "words in its prompt":
        touch(env.p / "jobs/j_a/prompt.txt", "He says: \u201conly the  wind\u201d, and turns.")
    if how == "file gone":
        (env.p / "jobs/j_a/take_1.mp4").unlink()
    x = lines(env.p)
    assert x["l02"]["heard_in"] == heard and x["l01"]["heard_in"] is None
    assert x["l02"]["laid"] == ("heard" if how == "laid" else None)
    assert [(y["take"], y["at_s"]) for y in x["l02"]["said_by"]] == {"another take has it": [("j_a/2", 6.5)], "laid": [], "nothing": [], "a silent take": []}.get(how, [("j_a/1", 6.5)])


@pytest.mark.parametrize("streams, heard", [(["video", "audio"], "take"), (["video"], None), ([], "take")])
def test_a_take_whose_file_holds_no_sound_says_nothing(env, monkeypatch, tmp_path, streams, heard):  # noqa: F811
    """It was sent the line, but its file came with no sound: the line is read or played. A file ffprobe cannot read is taken at its word."""
    film_of(env.p, sent)
    rows = [{"codec_type": k, **({"width": 64, "height": 36} if k == "video" else {})} for k in streams]
    monkeypatch.setenv("FILM_FFPROBE", str(touch(tmp_path / "probe.py", f"print({json.dumps(json.dumps({'streams': rows, 'format': {'duration': '8'}}))})\n")))
    x = lines(env.p)["l02"]
    assert x["heard_in"] == heard and [y["take"] for y in x["said_by"]] == (["j_a/1"] if heard else [])


def sent(d):
    """The second line's recording was sent to the take that plays both shots."""
    said(d)
    d["scenes"][0]["jobs"][0]["takes"][0]["made_with"] = {"refs": [{"id": "r009", "role": "voice"}]}


def labels(p, long=8.0) -> list:
    L = fp.Ledger(str(p)).load()
    c = cut_reel.layout(L, L.data["films"][0], lambda f: {**probe(f), **({"duration": long} if f.suffix == ".mp4" else {})}, also(L))
    assert cut_reel.mark(c) == cut_reel.mark(cut_reel.layout(L, L.data["films"][0], also=also(L)))
    return [(x["label"], x["at_s"]) for x in c["lines"]]


@pytest.mark.parametrize("a, b, heard, at", [("4", "8", "take", 6.5), ("4", "6", None, 4.8), ("5.5", "8", "take", 5), ("7", "8", None, 4), ("4", "6.6", "take", 6.5), ("4", "6.5", None, 5.3)])
def test_a_take_says_a_line_only_where_the_part_that_plays_holds_its_moment(env, a, b, heard, at):  # noqa: F811
    film_of(env.p, sent)
    fp_(env.p, "scene", "cut", "s01", "trim", "--shot", "s01_02", "--from", a, "--to", b)
    x = lines(env.p)["l02"]
    assert (x["heard_in"], x["at_s"]) == (heard, at)
    assert labels(env.p) == ([] if heard else [("Bo: Only the wind.", at)])


def test_a_take_whose_file_ends_before_the_line_does_not_say_it_in_the_preview(env):  # noqa: F811
    film_of(env.p, sent)
    assert labels(env.p) == [] and labels(env.p, 6.0) == [("Bo: Only the wind.", 6.5)]


@pytest.mark.parametrize("a, at", [("5.5", 5.0), ("4.5", 6.0), ("3", 7.5)])
def test_a_line_keeps_its_moment_in_the_picture_as_a_laid_sound_does(env, a, at):  # noqa: F811
    def both(d):
        said(d)
        d["scenes"][0]["audio"] = [{"id": "a01", "kind": "sfx", "path": "audio/line.wav", "label": "", "at_s": 6.5}]
    film_of(env.p, both)
    fp_(env.p, "scene", "cut", "s01", "trim", "--shot", "s01_02", "--from", a, "--to", "8")
    L = fp.Ledger(str(env.p)).load()
    assert lines(env.p)["l02"]["at_s"] == next(x for x in fp.scene_sounds(L, L.data["scenes"][0]) if x["id"] == "a01")["at_s"] == at


def test_a_line_laid_as_a_muted_sound_is_silent_and_is_named(env):  # noqa: F811
    def muted(d):
        said(d)
        d["scenes"][0]["audio"] = [{"id": "a01", "kind": "voice", "path": "audio/line.wav", "label": "", "at_s": 6.5, "mute": True, "made_from": {"line": "l02"}}]
    L, film = film_of(env.p, muted)
    x = lines(env.p)["l02"]
    assert (x["heard_in"], x["laid"]) == ("sound", "muted") and labels(env.p) == []
    out = cut_reel.layout(L, film, probe, also(L))["left_out"]
    assert 's01: the line "Bo: Only the wind." is laid as a sound that is muted, and is not heard' in out and "s01: sound a01 is muted" not in out
    assert cut_reel.layout(L, film, probe)["left_out"] == [x for x in out if "s02" not in x or "picture" not in x]  # the saved film says the same


def test_the_cut_page_and_the_rehearsal_are_told_the_same_lines(pdesk):  # noqa: F811
    d = pdesk
    ok(d, {"op": "line.add", "scene": "s01", "who": "narrator", "text": "Shut the door.", "at": 3})
    (x,) = d.get("/api/projects/beta/timeline?film=f01")[1]["lines"]
    (y,) = [y for y in d.get("/api/projects/beta/rehearsal?scene=s01")[1]["lines"] if y["id"] == x["id"]]
    assert set(x) == {"id", "who", "text", "at_s", "len_s", "placed", "in_s", "heard_in", "laid", "said_by", "gain_db", "sound"}
    assert (x["who"], x["placed"], x["sound"], x["heard_in"], x["len_s"], x["at_s"]) == (y["who"], True, None, None, y["len_s"], y["at_s"])


# --------------------------------------------------------------------------- the quick preview
BOARDS = {"s01_01": ["boards/none.png", "boards/s01_01.png"], "s01_02": ["cast/ana_sheet.png"], "s02_01": ["plates/hall.png"]}


def also(L):
    return lambda sc, shots, older: BOARDS


def probe(f):
    return {"duration": 8.0 if f.suffix == ".mp4" else 1.2, "sound": f.suffix != ".png", "size": None if f.suffix == ".wav" else (1280, 720)}


def none_in(d):
    said(d)
    none_in_it(d)


def none_in_it(d):
    for sc in d["scenes"]:
        for jb in sc["jobs"]:
            jb["takes"] = []


def test_with_no_version_each_shot_shows_its_picture_and_the_rest_is_black(env):  # noqa: F811
    L, film = film_of(env.p, none_in)
    c = cut_reel.layout(L, film, probe, also(L))
    assert [(x["shot"], x["path"], x["at_s"], x["end_s"]) for x in c["stills"]] == [
        ("s01_01", "boards/s01_01.png", 0, 4), ("s01_02", "cast/ana_sheet.png", 4, 8), ("s02_01", "plates/hall.png", 9, 11)]
    assert [g[:2] for g in c["gaps"]] == [[8, 9], [11, 13]] and c["laid"] == [] and c["length_s"] == 13
    assert [(x["label"], x["at_s"], x["end_s"]) for x in c["lines"]] == [("Bo: Only the wind.", 6.5, 7.7)]
    assert "s01: 1 line has no recording and is not heard" in c["left_out"]
    assert cut_reel.mark(c) == cut_reel.mark(cut_reel.layout(L, film, also=also(L)))
    plain = cut_reel.layout(L, film, probe)
    assert "stills" not in plain and plain["lines"] == c["lines"] and [g[:2] for g in plain["gaps"]] == [[0, 8], [8, 13]]


def test_a_shot_with_a_version_shows_no_picture_even_where_the_version_ends_early(there):
    L = fp.Ledger(str(there)).load()
    c = cut_reel.layout(L, L.data["films"][0], lambda f: {**probe(f), "duration": 6.0}, also(L))
    assert c["stills"] == [] and [6, 8] in [g[:2] for g in c["gaps"]]


def test_its_commands_are_small_and_the_saved_films_are_not(env):  # noqa: F811
    L, film = film_of(env.p, said)
    ((cmd,), _) = cut_reel.commands(["ffmpeg"], cut_reel.layout(L, film, probe), None, 0, env.p / "x.mp4", full=(1280, 720))
    assert "-loop" not in cmd and " ".join(cmd).count("line.wav") == 1 and "-preset medium -crf 16" in " ".join(cmd)
    change(env.p, none_in_it)
    L = fp.Ledger(str(env.p)).load()
    c = cut_reel.layout(L, L.data["films"][0], probe, also(L))
    ((cmd,), texts) = cut_reel.commands(["ffmpeg"], c, "16:9", cut_reel.cap_of(c["length_s"], cut_reel.PREVIEW_BPS), env.p / "x.mp4")
    said_ = " ".join(cmd)
    assert "-loop 1 -t 4.000 -i " in said_ and "scale=854:480" in said_ and "-preset veryfast -crf 23 -maxrate 80000" in said_ and texts == {}
    assert "adelay=6500:all=1" in said_ and cmd.count("-i") == 4


def ended(files, L, film, how):
    for _ in range(400):
        if (v := files.view(L, film, how))["state"] != "making":
            return v
        time.sleep(0.05)
    raise AssertionError("it is still being made")


def test_it_is_a_file_of_its_own_and_says_when_the_cut_has_changed(env):  # noqa: F811
    L, film = film_of(env.p, none_in)
    files = film_file.FilmFiles()
    kept = touch(env.p / "cut/f01.mp4", b"the saved film")
    with pytest.raises(film_file.NoFilm, match="No version is in the cut yet"):
        files.make(L, film)
    files.make(L, film, also(L))
    v = ended(files, L, film, also(L))
    assert (v["state"], v["path"], v["changed"], v["making"]) == ("ready", "cut/f01_preview.mp4", False, None), v
    assert sorted(f.name for f in (env.p / "cut").iterdir()) == ["f01.mp4", "f01_preview.json", "f01_preview.mp4"] and kept.read_bytes() == b"the saved film"
    assert any("no version in the cut and no picture" in x for x in v["left_out"])
    (cmd,) = env.ffmpeg_calls()
    assert "-loop 1" in cmd and "-preset veryfast" in cmd and "854:480" in cmd
    change(env.p, lambda d: d["scenes"][0]["lines"][1].update(at_s=7))
    L = fp.Ledger(str(env.p)).load()
    assert files.view(L, L.data["films"][0], also(L))["changed"] is True


@pytest.mark.parametrize("preview", [True, False])
def test_stop_leaves_nothing_and_only_one_is_made_at_a_time(there, monkeypatch, preview):
    sleeper = touch(there.parent / "tools/sleeper.py", "import sys, time\nopen(sys.argv[-1], 'wb').write(b'half')\ntime.sleep(60)\n")
    monkeypatch.setenv("FILM_FFMPEG", str(sleeper))
    files, L = film_file.FilmFiles(), fp.Ledger(str(there)).load()
    film = L.data["films"][0]
    this, other = (also(L), None) if preview else (None, also(L))
    files.make(L, film, this)
    try:
        assert files.view(L, film, this)["state"] == "making" and files.view(L, film, other)["state"] == "none"
        assert files.view(L, film, other)["making"] == ("preview" if preview else "film")
        for how in (this, other):
            with pytest.raises(film_file.NoFilm, match="The quick preview of .* is being made now" if preview else "The saved film of .* is being made now"):
                files.make(L, film, how)
        files.give_up(L, film, not preview)  # the other one's Stop ends nothing
        assert files.view(L, film, this)["state"] == "making"
        for _ in range(200):
            if files._running:
                break
            time.sleep(0.05)
        start = time.monotonic()
        files.give_up(L, film, preview)
        assert time.monotonic() - start < 10
    finally:
        files.stop()
    v = files.view(L, film, this)
    assert (v["state"], v["said"], v["path"]) == ("none", None, None)
    assert not list((there / "cut").iterdir()) if (there / "cut").exists() else True


def test_a_stop_while_the_file_before_is_open_ends_the_wait(there, monkeypatch):
    files, L = film_file.FilmFiles(), fp.Ledger(str(there)).load()
    film, waits = L.data["films"][0], threading.Event()

    def held(part, to):
        waits.set()
        raise PermissionError
    monkeypatch.setattr(film_file.files_, "place", held)
    files.make(L, film, also(L))
    assert waits.wait(20)
    files.give_up(L, film, True)
    assert files.view(L, film, also(L))["state"] == "none" and list((there / "cut").iterdir()) == []


# --------------------------------------------------------------------------- whose press it is
def test_it_starts_from_the_desks_own_page_alone(pdesk, env):  # noqa: F811
    d, body = pdesk, {"film": "f01", "preview": True}
    for path in (FILM, FILM + "/stop"):
        for head in ({}, {"Sec-Fetch-Site": "same-site"}):
            assert d.post(path, body, headers=head)[0] == 403
    assert env.ffmpeg_calls() == [] and d.get(FILM + "?film=f01&preview=1")[1]["state"] == "none"
    got = d.post(FILM, body, headers=SAME)
    assert got[0] == 200, got
    for _ in range(400):
        now = d.get(FILM + "?film=f01&preview=1")[1]
        if now["state"] != "making":
            break
        time.sleep(0.05)
    assert now["state"] == "ready" and now["file"]["path"] == "cut/f01_preview.mp4" and d.get(FILM + "?film=f01")[1]["state"] == "none", now
    assert "-maxrate 800000" in " ".join(env.ffmpeg_calls())
    assert d.post(FILM + "/stop", body, headers=SAME)[1]["state"] == "ready"  # nothing is being made: the one made last stays


def test_an_assistants_tool_has_no_way_to_it(world):  # noqa: F811
    cfg, *_ = world
    for argv in (["cut", "alpha", "preview"], ["film", "alpha", "preview", "f01"], ["preview", "alpha"], ["film-file", "alpha"]):
        text, err = tm.call(cfg, "fp", argv)
        assert err, (argv, text)
    assert not {n for n in map(str, vars(tm.mcp)) if "film_file" in n}


# --------------------------------------------------------------------------- the page
@NODE
def test_the_lane_of_lines_says_which_are_heard_elsewhere_and_plays_the_others(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    t = data["timeline"]
    sound = {**t["audio"][0]["file"], "url": "/f/l.wav"}
    row = {"who": "Ana", "at_s": 0.0, "len_s": 1.5, "placed": True, "in_s": 0, "heard_in": None, "laid": None, "said_by": [], "sound": sound}
    t["cut"] = [{"job": t["jobs"][0]["id"], "start_s": 0, "end_s": 2, "in_s": 3, "lead_s": 0, "tail_s": 0, "shots": [], "take": {"n": 1, "verdict": "approved", "file": {**sound, "url": "/f/v.mp4", "kind": "video"}}}]
    ref = f"{t['jobs'][0]['id']}/1"
    t["lines"] = [{**row, "id": "l01", "text": "Mine"}, {**row, "id": "l02", "text": "Bare", "sound": None, "placed": False}, {**row, "id": "l03", "text": "Taken", "heard_in": "take", "said_by": [{"take": ref, "at_s": 3}]},
                  {**row, "id": "l04", "text": "Laid", "heard_in": "sound", "laid": "heard"},
                  {**row, "id": "l05", "text": "Off", "heard_in": "sound", "laid": "muted"}, {**row, "id": "l06", "text": "Cut away", "said_by": [{"take": ref, "at_s": 5.5}]}]
    got = page(CUT + """
      const read = [];
      globalThis.speechSynthesis = { getVoices: () => [{ localService: false, lang: 'xx' }, { localService: true, lang: 'en' }], speak: (w) => read.push([w.text, w.lang]), cancel: () => read.push('quiet') };
      globalThis.SpeechSynthesisUtterance = class { constructor(t) { this.text = t; } };
      const made = [];
      const create = document.createElement;
      document.createElement = (t) => { const x = create(t); if (t === 'select') Object.defineProperty(x, 'options', { get: () => x.children }); if (t === 'audio') { made.push(x); x.paused = true; x.readyState = 1; x.currentTime = 0; } return x; };
      await settled(view.mount(el, ctx()));
      const chips = DATA.timeline.lines.map((x) => lane(`line:${x.id}`)).map((x) => [text(x), x.classList.contains('bare'), x.classList.contains('heard'), x.title.split('\\n')[1]]);
      const run = () => made.filter((x) => x.src === '/f/l.wav').map((x) => x.paused);
      const still = run();
      hit('Play', el);
      const on = [run(), [...read]];
      const toggle = presses(el).find((x) => text(x) === 'Read the Lines');
      const pressed = toggle.attrs['aria-pressed'];
      toggle.click();
      const off = [run(), toggle.attrs['aria-pressed'], read.at(-1)];
      out({ chips, still, on, pressed, off, at: el.querySelectorAll('.tl-row').map((x) => x.className) });
      """, data)
    assert [x[:3] for x in got["chips"]] == [["Ana Mine", False, False], ["Ana Bare", True, False], ["Ana Taken", False, True], ["Ana Laid", False, True], ["Ana Off", False, True], ["Ana Cut away", False, False]]
    assert [x[3].split(".")[0] for x in got["chips"]] == ["Its recording plays here", "Not recorded yet: a voice of this PC reads it", "Said in the take", "Laid as a sound below", "Laid as a sound below, muted", "Its recording plays here"]
    assert all("moved on the film's Bar Sheet page" in x[3] for x in got["chips"])
    assert got["still"] == [True] * 5 and got["on"] == [[False, True, True, True, False], [["Bare", "en"]]] and got["pressed"] == "true"
    assert got["off"] == [[True] * 5, "false", "quiet"]
    lanes = got["at"]
    assert lanes.index("tl-row tl-lines") == lanes.index("tl-row tl-takes") + 1 < lanes.index("tl-row tl-audio-row")


@NODE
def test_the_quick_preview_is_made_stopped_and_played_from_the_bar(pdesk, page):  # noqa: F811
    got = page(CUT + """
      let state = { state: 'none', making: null, file: null, made: null, left_out: [] };
      const asked_ = [];
      const plain = globalThis.fetch;
      serve([['/film-file/stop', (b) => { asked_.push(['stop', b]); state = { ...state, state: 'none', making: null }; return state; }],
        ['/film-file', (b) => { if (b) { asked_.push(['make', b]); state = { ...state, state: 'making', making: 'preview' }; } return state; }], ['/timeline', () => DATA.timeline], ['/refs', () => ({ inbox: [] })], ['/', () => ({})]]);
      const wait = globalThis.setTimeout;
      globalThis.setTimeout = (f, ms, ...x) => wait(f, ms >= 1000 ? 5 : ms, ...x);
      const rest = async () => { for (let i = 0; i < 5; i++) { await new Promise((go) => wait(go, 8)); await settle(); } };
      const of = () => foot().filter(([w]) => ['Save Film', 'Render Quick Preview', 'Play Quick Preview'].includes(w));
      const line = () => bar.querySelector('.bar-state');
      await settled(view.mount(el, ctx()));
      const before = of();
      hit('Render Quick Preview'); await settle();
      const during = [of(), text(line()), presses(line()).map(text), bar.children.filter((x) => text(x) === 'Render Quick Preview')[0].querySelectorAll('.spinner').length];
      hit('Stop', line()); await rest();
      const stopped = [of(), text(el.querySelector('.fm-out'))];
      hit('Render Quick Preview'); await settle();
      state = { state: 'ready', making: null, made: '2026-12-29T10:00:00Z', length_s: 13, changed: true, left_out: [], file: { url: '/media/beta/cut/f01_preview.mp4' } };
      await rest();
      const after = of();
      hit('Play Quick Preview'); await settle();
      const box = document.getElementById('overlays');
      out({ before, during, stopped, after, asked_, src: box.querySelector('video').attrs.src, says: text(box) });
    """, cut_answers(pdesk))
    off = lambda rows: {w: (x, why) for w, x, why in rows}  # noqa: E731
    assert not off(got["before"])["Render Quick Preview"][0] and off(got["before"])["Play Quick Preview"] == (True, "No quick preview is made yet.")
    assert off(got["during"][0])["Render Quick Preview"][0] and off(got["during"][0])["Save Film"] == (True, "The quick preview is being made.")
    assert got["during"][1].startswith("The quick preview is being made.") and got["during"][2] == ["Stop"] and got["during"][3] == 1
    assert got["stopped"] == [got["before"], "Stopped. Nothing of it is left."]
    assert not off(got["after"])["Play Quick Preview"][0]
    assert got["asked_"] == [["make", {"film": "f01", "preview": True}], ["stop", {"film": "f01", "preview": True}], ["make", {"film": "f01", "preview": True}]]
    assert got["src"].startswith("/media/beta/cut/f01_preview.mp4?made=") and "The cut changed since this was made." in got["says"] and "Made " in got["says"]


# --------------------------------------------------------------------------- a line's volume, and captions
def reel(p):
    L = fp.Ledger(str(p)).load()
    return L, L.data["films"][0], cut_reel.layout(L, L.data["films"][0], probe)


def test_a_recorded_line_is_in_the_saved_film_as_loud_as_it_is_set(there, capsys):
    marks = [cut_reel.mark(reel(there)[2])]
    fp_(there, "line", "s01", "set", "l02", "--gain", "-6")
    L, film, c = reel(there)
    assert [(x["label"], x["at_s"], x["gain_db"]) for x in c["lines"]] == [("Bo: Only the wind.", 6.5, -6)]
    ((cmd,), _) = cut_reel.commands(["ffmpeg"], c, None, 0, there / "x.mp4", full=(1280, 720))
    assert "volume=-6dB" in " ".join(cmd) and "asetnsamples" not in " ".join(cmd)
    marks.append(cut_reel.mark(c))
    fp_(there, "line", "s01", "set", "l02", "--gain", "0")
    assert "gain_db" not in L.data["scenes"][0]["lines"][0] and cut_reel.mark(reel(there)[2]) == marks[0] != marks[1]
    assert fp.main(["line", str(there), "s01", "set", "l02", "--gain", "20"]) and "from -60 to 12 dB" in capsys.readouterr().err


def test_a_line_that_the_take_says_turns_the_takes_sound_for_its_time(env):  # noqa: F811
    film_of(env.p, sent)
    before = reel(env.p)[2]
    assert before["own"] == [] and before["lines"] == []
    fp_(env.p, "line", "s01", "set", "l02", "--gain", "6")
    L, film, c = reel(env.p)
    (own,) = c["own"]
    assert (own["at_s"], own["src_s"], own["gain_db"], c["lines"]) == (0, 0, 0, []) and own["swells"] == [[6.2, 8, 6]]
    assert [x["sound"] for x in c["laid"] if x["scene"] == "s01"] == [False] * len([x for x in c["laid"] if x["scene"] == "s01"])  # heard once, not twice
    ((cmd,), _) = cut_reel.commands(["ffmpeg"], c, None, 0, env.p / "x.mp4", full=(1280, 720))
    assert "volume='1+0.9953*clip(min((t-6.200)/0.08,(8.000-t)/0.08),0,1)':eval=frame" in " ".join(cmd)
    assert cut_reel.mark(c) != cut_reel.mark(before) and cut_reel.mark(c) == cut_reel.mark(cut_reel.layout(L, film))
    fp_(env.p, "line", "s01", "set", "l02", "--at", "5")
    assert cut_reel.mark(reel(env.p)[2]) != cut_reel.mark(c)  # the louder stretch moved with its line
    fp_(env.p, "scene", "cut", "s01", "trim", "--shot", "s01_02", "--from", "7", "--to", "8")
    c = reel(env.p)[2]  # the take does not play that moment any more: its recording is as loud as it is set, and the take as it was
    assert [x["gain_db"] for x in c["lines"]] == [6] and not any(x["swells"] for x in c["own"])


def test_where_a_line_begins_the_volume_of_the_one_before_it_ends():
    row = lambda i, at, db: {"line": {"id": i, "gain_db": db}, "len_s": 1, "heard_in": "take", "said_by": [{"take": "j/1", "at_s": at}]}  # noqa: E731
    got = spoken.swells([row("l01", 0.1, 3), row("l02", 1.5, 0), row("l03", 5, -4)])
    assert [(x["line"], x["from_s"], round(x["to_s"], 3), x["gain_db"]) for x in got] == [("l01", 0, 1.2, 3), ("l03", 4.7, 6.9, -4)]


def test_captions_are_written_when_they_are_asked_for(there, env):  # noqa: F811
    change(there, lambda d: d["scenes"][0]["lines"][0].update(who="narrator", text="Who {is}\nthere?"))
    L, film, c = reel(there)
    assert [(x["text"].split()[0], x["aside"], x["at_s"]) for x in c["captions"]] == [("Who", True, 1), ("Only", False, 6.5)]
    args = (["ffmpeg"], c, None, 0, there / "x.mp4")
    ((cmd,), none) = cut_reel.commands(*args, full=(1280, 720))
    ((with_,), texts) = cut_reel.commands(*args, full=(1280, 720), captions=True)
    assert none == {} and "ass=" not in " ".join(cmd) and "[bare]ass=captions.ass[v]" in " ".join(with_)
    said_ = texts["captions.ass"]
    assert "PlayResX: 1280" in said_ and "Dialogue: 0,0:00:01.00," in said_ and ",Aside,Who (is) there?\n" in said_ and ",Said,Only the wind.\n" in said_
    files = film_file.FilmFiles()
    files.make(L, film, None, True)
    v = ended(files, L, film, None)
    assert (v["state"], v["captions"], v["changed"]) == ("ready", True, False) and files.view(L, film, also(L))["captions"] is True
    change(there, lambda d: d["scenes"][0]["lines"][1].update(text="Only the rain."))
    L = fp.Ledger(str(there)).load()
    assert files.view(L, L.data["films"][0])["changed"] is True  # its words are in the picture
    files.make(L, L.data["films"][0])
    assert ended(files, L, L.data["films"][0], None)["captions"] is False


def test_a_cut_in_parts_has_its_captions_on_the_whole(there, monkeypatch):
    _, _, c = reel(there)
    monkeypatch.setattr(cut_reel, "LINE_MAX", 900)
    runs, texts = cut_reel.commands(["ffmpeg"], c, None, 0, there / "x.mp4", full=(1280, 720), captions=True)
    assert len(runs) > 1 and sum("ass=captions.ass" in " ".join(r) for r in runs) == 1 and "[0:v:0]ass=captions.ass[v]" in " ".join(runs[-1])
    assert set(texts) == {"parts.txt", "captions.ass"}


def test_a_muted_line_has_no_caption(env):  # noqa: F811
    film_of(env.p, sent)
    words = lambda: [x["text"] for x in reel(env.p)[2]["captions"]]  # noqa: E731
    assert words() == ["Who is there?", "Only the wind."]
    fp_(env.p, "scene", "cut", "s01", "sound", "--shot", "s01_02", "--mute", "on")
    assert words() == ["Who is there?"]
    lay = lambda **more: change(env.p, lambda d: d["films"][0]["cuts"][0].update(sounds=[{"id": "s01/a01", "kind": "voice", "path": "audio/line.wav", "label": "", "made_from": {"line": "l02"}, **more}]))  # noqa: E731
    lay(at_s=5)
    assert [(x["text"], x["at_s"]) for x in reel(env.p)[2]["captions"]][1:] == [("Only the wind.", 5)]  # its voice is laid in the take's place
    lay(at_s=30)
    assert words() == ["Who is there?"]
    change(env.p, lambda d: d["films"][0]["cuts"][0].update(sounds=[]))
    change(env.p, lambda d: d["scenes"][0]["lines"][0].update(at_s=6.5, clip="r009"))
    fp_(env.p, "scene", "cut", "s01", "sound", "--shot", "s01_02", "--mute", "off")
    assert [round(x["end_s"] - x["at_s"], 2) for x in reel(env.p)[2]["captions"]] == [1.2, 1.5]  # two at once: both are read


def test_a_line_keeps_its_volume_from_the_page(pdesk):  # noqa: F811
    ok(pdesk, {"op": "line.add", "scene": "s01", "who": "narrator", "text": "Shut the door.", "at": 3})
    now = lambda: pdesk.get("/api/projects/beta/timeline?film=f01")[1]["lines"][0]  # noqa: E731
    assert now()["gain_db"] == 0
    ok(pdesk, {"op": "line.set", "scene": "s01", "id": now()["id"], "gain": 4.5})
    assert now()["gain_db"] == 4.5


@NODE
def test_each_line_has_its_volume_and_the_save_asks_for_captions(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    t = data["timeline"]
    sound = {**t["audio"][0]["file"], "url": "/f/l.wav"}
    row = {"who": "Ana", "at_s": 0.0, "len_s": 1.5, "placed": True, "in_s": 0, "heard_in": None, "laid": None, "said_by": [], "sound": sound, "gain_db": -3}
    t["lines"] = [{**row, "id": "l01", "text": "Mine"}, {**row, "id": "l02", "text": "Bare", "sound": None}, {**row, "id": "l03", "text": "Laid", "heard_in": "sound", "laid": "heard"}]
    got = page(CUT + """
      const asked_ = [];
      serve([['/film-file', (b) => { if (b) asked_.push(b); return { state: 'none', captions: true, left_out: [] }; }], ['/set', (b) => { asked_.push(b); return { ok: true, n: 1, line: '' }; }],
        ['/timeline', () => DATA.timeline], ['/refs', () => ({ inbox: [] })], ['/', () => ({})]]);
      await settled(view.mount(el, ctx()));
      await (await import('./js/cutbar.js')).findPreview((await import('./js/views/cut.js')).T);
      const slide = (id) => el.querySelectorAll('input').find((x) => x.dataset.key === `vol:line:${id}`);
      const rows = ['l01', 'l02', 'l03'].map((id) => [slide(id).value, Boolean(slide(id).disabled), slide(id).title]);
      hit('Save Film'); await settle();
      const box = document.getElementById('overlays');
      const tick = box.querySelectorAll('input').find((x) => x.dataset.key === 'captions');
      const was = tick.attrs.checked; // the stand-in page has no property of that name
      tick.checked = true;
      const none = asked_.length;
      hit('Save Film', box); await settle();
      const { swellAt } = await import('./js/cutdata.js');
      const by = [0.9, 1.04, 2, 3.1].map((x) => Math.round(swellAt({ swells: [{ start: 1, end: 3, db: 6 }] }, x) * 100) / 100);
      out({ rows, was, none, asked_, by });
    """, data)
    assert got["rows"][0][:2] == ["-3", False] and [r[1] for r in got["rows"][1:]] == [True, True]
    assert "no recording yet" in got["rows"][1][2] and "its own volume" in got["rows"][2][2]
    assert str(got["was"]).lower() == "true" and got["none"] == 0 and got["asked_"] == [{"film": "f01", "preview": False, "captions": True}]
    assert got["by"] == [1, 1.5, 2, 1]


def test_a_review_of_the_whole_cut_names_the_recorded_lines_in_it(there, monkeypatch):
    monkeypatch.setattr(review_run, "probe", lambda ffprobe, f: probe(f))
    L = fp.Ledger(str(there)).load()
    item = review_run.resolve(L, f"film:{L.data['films'][0]['id']}")
    (send,), blockers, _ = review_run.plan_cut(L, item, 10**9, "ffprobe", "ffmpeg")
    assert blockers == [] and [x["says"] for x in send["parts"] if x["src"].name == "line.wav"] == ['the recording of "Bo: Only the wind." in s01, 00:06.5-00:07.7']
    brief = "\n".join(review_run.brief_cut(L, item, [send]))
    assert "The recorded lines laid over them:\n- 00:06.5-00:07.7: \"Bo: Only the wind.\"" in brief
