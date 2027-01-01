"""How a sound of the cut is heard (core/mix.py): trimmed at both ends, muted, louder or quieter, faded in and out; of a laid sound, of the
film's song over all its scenes, and of a shot's own sound. In the ledger with Undo, in the film that is joined, in the edit list, and on the page."""
from __future__ import annotations

import shutil
import subprocess
from array import array

import pytest

from test_cut_reel import film_of, join, lay  # noqa: E402
from test_cuts import full, held, last, load, run, says, will_not  # noqa: E402,F401
from test_film_cut_pages import CUT, cut_answers  # noqa: E402
from test_film_desk import pdesk, server  # noqa: E402,F401
from test_forks import p  # noqa: E402,F401
from test_pictures_page import page  # noqa: E402,F401
from test_review_run import env  # noqa: E402,F401
from test_targets import fp, save, touch  # noqa: E402

from film_production import cut_reel, edit_list
from film_production.core import cut, cuts, film_format, mix

FFMPEG = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg is not on this PC")


def sound(p, aid="a01") -> dict:
    return next(x for x in held(p)["sounds"] if x["id"].endswith(aid))


def heard(p, sid="s01") -> list:
    """(from, to, what of it is not as its file has it, the pieces) of the takes' own sound that is not simply heard with its picture."""
    L = fp.Ledger(str(p)).load()
    sc = fp.find_scene(L.data, sid)
    pieces = cut.lay(L.data, sc, cut_reel.shots_of(L, sc)[0])
    return [(x["start_s"], x["end_s"], mix.differs(x), [pieces[i]["shots"] for i in x["of"]]) for x in cut.heard(pieces, max(x["end_s"] for x in pieces))]


# --------------------------------------------------------------------------- in the ledger
def test_a_laid_sound_is_trimmed_at_its_end_and_faded_and_undo_puts_it_back(full, capsys):
    p = full
    was = dict(sound(p))
    assert "1.5 s off its end, fades in over 0.5 s, fades out over 2 s" in says(p, capsys, "audio", "s01", "set", "a01", "--trim-end", "1.5", "--fade-in", "0.5", "--fade-out", "2")
    assert {k: sound(p)[k] for k in ("trim_end_s", "fade_in_s", "fade_out_s")} == {"trim_end_s": 1.5, "fade_in_s": 0.5, "fade_out_s": 2}
    run(p, "audio", "s01", "set", "a01", "--fade-in", "0")
    assert "fade_in_s" not in sound(p) and sound(p)["fade_out_s"] == 2
    run(p, "revert", last(p))
    assert sound(p)["fade_in_s"] == 0.5
    run(p, "audio", "s01", "set", "a01", "--fade-in", "0", "--fade-out", "0", "--trim-end", "0")
    assert sound(p) == was  # nothing is left behind of what is as the file is
    for wrong in (("--fade-in", "-1"), ("--fade-out", "601"), ("--trim-end", "-0.1")):
        assert "must be from 0" in will_not(p, capsys, "audio", "s01", "set", "a01", *wrong)


def test_a_shots_own_sound_is_the_pieces_whichever_version_plays(full, capsys):
    p = full
    assert heard(p) == []
    run(p, "scene", "cut", "s01", "sound", "--shot", "sh010", "--mute", "on")
    assert heard(p) == [(0, 3, {"mute": True}, [["s01_sh010"]])]
    run(p, "revert", last(p))
    assert heard(p) == [] and not any("mix" in x for x in held(p)["pieces"])
    run(p, "scene", "cut", "s01", "sound", "--shot", "sh020", "--gain", "-6", "--fade-in", "0.5", "--fade-out", "1")
    assert "nothing changed" in says(p, capsys, "scene", "cut", "s01", "sound", "--shot", "sh020", "--gain", "-6")
    mine = {"gain_db": -6, "fade_in_s": 0.5, "fade_out_s": 1}
    assert heard(p) == [(3, 6, mine, [["s01_sh020"]])]
    run(p, "scene", "cut", "s01", "take", "--shot", "sh020", "--take", "j1/2")
    assert heard(p) == [(3, 6, mine, [["s01_sh020"]])]  # another version plays: it is the shot's place in the cut that fades
    run(p, "scene", "cut", "s01", "trim", "--shot", "sh020", "--lead", "0.5")
    assert heard(p) == [(2.5, 6, mine, [["s01_sh020"]])]
    run(p, "scene", "cut", "s01", "off", "--shot", "sh020")
    run(p, "scene", "cut", "s01", "on", "--shot", "sh020")
    assert heard(p)[0][2] == mine
    run(p, "scene", "cut", "s01", "again", "--shot", "sh020")
    assert [x[2] for x in heard(p)] == [mine, mine]
    run(p, "cut", "new", "--film", "f01")
    run(p, "scene", "cut", "s01", "sound", "--shot", "sh020", "--mute", "on")
    a, b = load(p)["films"][0]["cuts"]
    assert [x.get("mix", {}).get("mute") for x in a["pieces"] if x["shot"].endswith("sh020")] == [None, None]  # the cut before keeps its own
    run(p, "scene", "copy", "s01")
    new = load(p)["scenes"][-1]["id"]
    assert not any("mix" in x for x in held(p)["pieces"] if x["scene"] == new)


def test_what_cannot_be_done_to_a_shots_sound_is_said(full, capsys):
    p = full
    assert "Say what changes of the shot's own sound" in will_not(p, capsys, "scene", "cut", "s01", "sound", "--shot", "sh010")
    assert "Say what changes of the shot's own sound" in will_not(p, capsys, "scene", "cut", "s01", "later", "--shot", "sh010", "--mute", "on")
    assert "The volume must be from -60 to 12 dB" in will_not(p, capsys, "scene", "cut", "s01", "sound", "--shot", "sh010", "--gain", "20")
    run(p, "take", "j1", "1", "reject")
    if not any(x["take"] for x in held(p)["pieces"] if x["shot"].endswith("sh020")):
        assert "has no sound of its own" in will_not(p, capsys, "scene", "cut", "s01", "sound", "--shot", "sh020", "--mute", "on")


@pytest.mark.parametrize("odd", ["loud", 3, None, [], {"gain_db": "x", "mute": "yes", "fade_in_s": -1, "fade_out_s": float("nan")}])
def test_a_hand_edit_that_says_nothing_leaves_the_sound_as_it_is(odd):
    assert cuts.heard_as({"mix": odd}) == {} and mix.of(odd if isinstance(odd, dict) else None)["gain_db"] == 0


def test_a_take_that_lies_over_itself_is_heard_once_also_where_its_shots_are_not_alike():
    take, job = {"n": 1}, {"id": "j1"}
    at = lambda a, b, lead=0, tail=0, **m: {"job": job, "take": take, "start_s": a, "end_s": b, "in_s": a, "lead_s": lead, "tail_s": tail, "shots": [], "mix": m}  # noqa: E731
    rows = lambda *xs: [(x["start_s"], x["end_s"], mix.differs(x), x["of"]) for x in cut.heard(list(xs), 10)]  # noqa: E731
    assert rows(at(0, 3), at(3, 6)) == []
    assert rows(at(0, 3, tail=1), at(3, 6)) == [(0, 6, {}, [0, 1])]
    assert rows(at(0, 3, tail=1), at(3, 6, gain_db=-6)) == [(0, 3, {}, [0]), (3, 6, {"gain_db": -6}, [1])]  # not twice in the second they share
    assert rows(at(0, 3, tail=1), at(3, 6, mute=True)) == [(0, 4, {}, [0]), (3, 6, {"mute": True}, [1])]  # what goes on is heard over the silent one
    assert rows(at(0, 3, gain_db=-6), at(3, 6, gain_db=-6, tail=1)) == [(0, 7, {"gain_db": -6}, [0, 1])]


# --------------------------------------------------------------------------- the film's song
def scenes(p, *lengths):
    for i, s in enumerate(lengths, 1):
        run(p, "scene", "add", f"s0{i}", "--name", f"s0{i}", "--film", "f01")
        run(p, "job", f"s0{i}", "add", f"j_{i}", "--duration", str(s))


def song_under(p, sid):
    L = fp.Ledger(str(p)).load()
    return next((x for x in fp.scene_sounds(L, fp.find_scene(L.data, sid)) if x.get("film_song")), None)


def test_the_films_song_comes_in_and_goes_out_once_over_all_its_scenes(tmp_path, capsys):
    p = tmp_path / "w"
    run(p, "init", "--title", "W")
    run(p, "film", "set", "f01", "--song", str(touch(p / "audio/waltz.wav", b"RIFF")))
    scenes(p, 12, 8, 5)
    run(p, "film", "set", "f01", "--song-mute", "on", "--song-trim-end", "3", "--song-fade-in", "1", "--song-fade-out", "4")
    rows = [song_under(p, s) for s in ("s01", "s02", "s03")]
    assert [(x["in_s"], x["run_s"], x["mute"], x["fade_in_s"], x["fade_out_s"], x["trim_end_s"]) for x in rows] == [
        (0, [0, 25], True, 1, 4, 3), (12, [-12, 13], True, 1, 4, 3), (20, [-20, 5], True, 1, 4, 3)]
    run(p, "audio", "s01", "add", str(touch(p / "audio/own.wav", b"RIFF2")), "--kind", "song")
    assert song_under(p, "s02")["run_s"] == [0, 13]  # it is first heard where the film first has it
    led = load(p)
    led["films"][0]["song"]["seconds"] = 22.5
    save(p, led)
    assert song_under(p, "s03") is None and song_under(p, "s02")  # without its last 3 s it is over before the third scene
    was = load(p)["films"][0]["song"]
    new = film_format.with_song({"song": was}, {"path": "audio/b.wav"})
    assert {k: new.get(k) for k in mix.KEYS} == {"gain_db": None, "mute": None, "trim_end_s": None, "fade_in_s": 1, "fade_out_s": 4}
    run(p, "film", "set", "f01", "--song", "")
    assert "has no song" in will_not(p, capsys, "film", "set", "f01", "--song-mute", "on")


# --------------------------------------------------------------------------- the film that is joined
def tone(f, hz, s, picture=False):
    f.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *(["-f", "lavfi", "-i", f"color=red:s=320x240:r=24:d={s}"] if picture else []),
                    "-f", "lavfi", "-i", f"sine={hz}:r=48000:d={s}", *(["-pix_fmt", "yuv420p"] if picture else []), str(f)], check=True)
    return f


def levels(f, hz):
    """top(at): the peak of this tone alone for 40 ms from a moment of the joined film."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(f), "-af", f"bandpass=f={hz}:w=40", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"], capture_output=True, check=True)
    a = array("f", r.stdout)
    return lambda at: max((abs(x) for x in a[int(at * 48000):int(at * 48000) + 1920]), default=0.0)


@FFMPEG
def test_the_joined_film_has_every_trim_fade_volume_and_mute(env, tmp_path):  # noqa: F811
    """Two scenes of 4 s: the song over both, a laid sound under the first, and the own sound of the second scene's shots."""
    def change(d):
        s1, s2 = d["scenes"]
        s1["shots"][0]["range_s"], s1["shots"][1]["range_s"] = [0, 2], [2, 4]
        s2["shots"][0]["range_s"], s2["shots"][1]["range_s"] = [0, 2], [2, 4]
        s1["jobs"][0].update(shots=[x["id"] for x in s1["shots"]], duration_s=4)
        s2["jobs"][0].update(shots=["s02_01", "s02_02"], duration_s=4)
        s1["audio"] = [{"id": "a01", "kind": "sfx", "path": "audio/hit.wav", "label": "hit", "at_s": 0.5, "in_s": 0, "gain_db": 0, "mute": False}]
    L, film = film_of(env.p, change)
    tone(env.p / "audio/hit.wav", 1500, 3)
    tone(env.p / "audio/song.wav", 700, 12)
    for jb, hz in (("j_b", 3000), (next(x["id"] for x in L.data["scenes"][0]["jobs"] if x["takes"]), 3000)):
        for t in next(x for sc in L.data["scenes"] for x in sc["jobs"] if x["id"] == jb)["takes"]:
            tone(env.p / t["path"], hz, 4, picture=True)
    film["song"] = {"path": "audio/song.wav", "label": "song", "sha1": "x", "seconds": 12}
    from film_production import review_run
    tool = review_run.tool_cmd(shutil.which("ffprobe"))
    made = {}

    def build(name):
        c = lay(L, film, lambda f: review_run.probe(tool, f))
        join(c, out := tmp_path / f"{name}.mp4")
        made[name] = c
        return out
    plain = build("plain")
    assert made["plain"]["length_s"] == 8 and not made["plain"]["own"]
    stamp = cut_reel.mark(made["plain"])
    song, hit, own = (levels(plain, hz) for hz in (700, 1500, 3000))
    assert all(song(t) > 0.05 for t in (0.1, 3, 5, 7.8)) and hit(1) > 0.05 and hit(3.3) > 0.05 and own(4.5) > 0.05

    film["song"].update(fade_in_s=2, fade_out_s=6, gain_db=-6)
    c = cuts.in_use(film)
    c["sounds"][0].update(trim_end_s=1, fade_out_s=1)  # 0.5 to 2.5 s
    first, second = [x for x in c["pieces"] if x["scene"] == "s02"]
    first["mix"], second["mix"] = {"mute": True}, {"gain_db": -12.0}
    f = build("mixed")
    assert cut_reel.mark(made["mixed"]) != stamp
    near = lambda got, want: abs(got - want) < 0.06 * max(want, 0.3)  # noqa: E731
    half = 10 ** (-6 / 20)
    now = levels(f, 700)
    for t, part in ((1, 0.5), (1.5, 0.75), (2, 1), (3.5, 4.5 / 6), (4, 4 / 6), (5, 0.5), (7, 1 / 6)):  # it goes out over the last 6 s: through where the scenes meet
        assert near(now(t) / song(t), part * half), (t, now(t) / song(t), part * half)
    now = levels(f, 1500)
    assert near(now(1.2) / hit(1.2), 1) and near(now(2) / hit(2), 0.5) and now(2.6) < 0.03 * hit(2.6)
    now = levels(f, 3000)
    assert near(now(1) / own(1), 1) and now(5) < 0.03 * own(5) and near(now(7) / own(7), 10 ** (-12 / 20))
    assert any("own sound of version 1 of j_b is muted in s02_01" in x for x in made["mixed"]["left_out"])


def test_a_piece_of_the_song_that_starts_in_the_middle_of_a_fade_goes_on_with_it(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is not on this PC")
    f = tone(tmp_path / "s.wav", 700, 8)
    row = lambda a, b: {"file": f, "src_s": float(a), "at_s": float(a), "end_s": float(b), "gain_db": 0.0, "fades": [0, 4, 8, 4]}  # noqa: E731
    c = {"fps": 24.0, "length_s": 8.0, "gaps": [[0.0, 8.0, "s"]], "laid": [], "sounds": [row(0, 1), row(2, 5), row(7, 8)]}  # two scenes have a song of their own
    join(c, out := tmp_path / "o.mp4")
    now, was = levels(out, 700), levels(f, 700)
    assert [round(now(t) / was(t), 1) for t in (0.5, 1.5, 2.5, 4, 4.5, 6, 7.2)] == pytest.approx([0.1, 0, 0.6, 1, 0.9, 0, 0.2], abs=0.1)
    assert len(cut_reel._unbroken([row(0, 1), row(1, 5)])) == 1 and len(cut_reel._unbroken([row(0, 1), {**row(1, 5), "fades": None}])) == 2


def test_an_edit_list_says_how_a_sound_is_heard():
    s = {"id": "a01", "label": "rain", "at_s": 1, "in_s": 0, "file": "C:/r.wav", "dur_s": 5.0, "gain_db": -3, "mute": False, "trim_end_s": 2, "fade_in_s": 0.5, "fade_out_s": 1}
    t = {"job": "j1", "n": 1, "start_s": 0, "end_s": 8, "in_s": 0, "shots": ["sh010"], "file": "C:/t.mp4", "dur_s": 8.0, "sound": True}
    out = edit_list.build("F", 24, [{"id": "s01", "length_s": 8, "takes": [t], "sounds": [s]}])
    assert "01:00:01:00 01:00:04:00" in out["text"] and ", -3 dB, fades in over 0.5 s, fades out over 1 s on the desk (set it in the editor)" in out["text"]


# --------------------------------------------------------------------------- on the page
def test_a_shots_own_sound_has_its_form_and_its_mute(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    key = next(iter(data["timeline"]["trims"]))
    got = page(CUT + f"""
      const f = (k) => `f:sound:${{DATA.timeline.scene.id}}/{key}:${{k}}`;
      await settled(view.mount(el, ctx()));
      lane('shot:{key}').click(); await settle();
      const fields = ['gain', 'fade_in', 'fade_out', 'mute'].map((k) => field(f(k)).value);
      put(f('gain'), '-9'); put(f('fade_out'), '1.5'); await settle();
      const waits = foot().find(([w]) => w === 'Finish Film');
      field('sound:update').click(); await settle();
      const saved = sent.splice(0);
      hit('Mute', el.querySelector('.tl-facts')); await settle();
      out({{ fields, waits, saved, muted: sent }});
    """, data)
    assert got["fields"] == ["0", "0", "0", "no"] and got["waits"][1] and "the sound of " in got["waits"][2]
    (one,), (two,) = got["saved"], got["muted"]
    assert {k: one[k] for k in ("op", "step", "gain", "fade_out")} == {"op": "scene.cut", "step": "sound", "gain": -9, "fade_out": 1.5}
    assert (two["step"], two["mute"]) == ("sound", True) and two.get("piece", two["shot"]) == one.get("piece", one["shot"])


def test_the_level_of_a_fade_is_the_joined_films(page):  # noqa: F811
    got = page("""
      const { levelAt } = await import('./js/cutdata.js');
      const x = { fadeIn: 2, fadeOut: 4 };
      out({ all: [0, 1, 2, 5, 6, 8, 10, 11].map((t) => levelAt(x, 0, 10, t)), short: [0, 1, 2].map((t) => levelAt(x, 0, 2, t)), none: levelAt({ fadeIn: 0, fadeOut: 0 }, 0, 10, 99) });
    """, {})
    assert got == {"all": [0, 0.5, 1, 1, 1, 0.5, 0, 0], "short": [0, 0.25, 0], "none": 1}


def test_a_takes_volume_is_set_in_every_shot_that_plays_it(full, capsys):
    p = full
    run(p, "scene", "cut", "s01", "sound", "--take", "j1/1", "--gain", "4")
    assert heard(p) == [(0, 6, {"gain_db": 4}, [["s01_sh010", "s01_sh020"]])]
    assert "nothing changed" in says(p, capsys, "scene", "cut", "s01", "sound", "--take", "j1/1", "--gain", "4")
    run(p, "scene", "cut", "s01", "sound", "--shot", "sh020", "--mute", "on")
    run(p, "scene", "cut", "s01", "sound", "--take", "j1/1", "--gain", "-3")
    assert [x["mix"] for x in held(p)["pieces"]] == [{"gain_db": -3}, {"gain_db": -3, "mute": True}]
    run(p, "revert", last(p))
    assert [x["mix"]["gain_db"] for x in held(p)["pieces"]] == [4, 4]
    assert "not in the cut" in will_not(p, capsys, "scene", "cut", "s01", "sound", "--take", "j1/2", "--gain", "1")


def test_every_sound_of_the_cut_has_a_volume_in_sight(pdesk, page):  # noqa: F811
    data = cut_answers(pdesk)
    take = next(s["plays"] for s in data["timeline"]["shots"] if s["plays"])
    song = next((a["id"] for a in data["timeline"]["audio"]))
    got = page(CUT + f"""
      await settled(view.mount(el, ctx()));
      const slides = () => [...el.querySelectorAll('input')].filter((x) => String(x.dataset.key).startsWith('vol:'));
      const keys = slides().map((x) => x.dataset.key);
      const move = async (key, v) => {{ const x = slides().find((y) => y.dataset.key === key); x.value = v; x.fire('pointerdown'); x.fire('input'); x.fire('change'); x.fire('pointerup'); await new Promise((r) => setTimeout(r, 300)); await settle(); return [...sent.splice(0), ...wrote.splice(0)]; }};
      const takes = await move('vol:take:{take}', '-6.5');
      const laid = await move('vol:audio:{song}', '3');
      out({{ keys, takes, laid }});
    """, data)
    assert {f"vol:audio:{song}", f"vol:mix:{song}", f"vol:take:{take}"} <= set(got["keys"])
    (one,), (two,) = got["takes"], got["laid"]
    assert {k: one[k] for k in ("op", "step", "take", "gain")} == {"op": "scene.cut", "step": "sound", "take": take, "gain": -6.5}
    assert two["gain"] == 3 or two.get("song_gain") == 3
