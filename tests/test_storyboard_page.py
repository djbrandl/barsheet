"""The Storyboard page as it is drawn: its properties are one form, and the presses in its bar are the same ones in every state.
The page's own modules run in node on a stand-in page (page_dom.js), fed with what a scratch desk answers."""
from __future__ import annotations

from test_film_desk import beta, desk  # noqa: F401  (fixtures)
from test_find import NODE
import fp  # noqa: E402  (test_film_desk puts the scripts on the path)
from test_pictures_page import page  # noqa: F401  (a fixture)

pytestmark = NODE

SET = r"""
  const view = (await import('./js/views/storyboard.js')).default;
  const { setNames } = await import('./js/names.js');
  setNames(DATA.project.names);
  const el = document.createElement('div');
  document.body.appendChild(el);
  const sent = [];
  serve([['/set', (body) => { sent.push(body); return {}; }], ['/storyboard', () => DATA.board], ['/model', () => DATA.model],
    ['/takes', () => DATA.takes], ['/reviews', () => ({ reports: [], flags: [] })], ['/', () => ({})]]);
  const at = (...params) => ({ project: 'beta', film: 'f01', params, data: DATA.project, refreshAll: async () => {}, refreshProject: async () => {},
    navigate() {}, discuss() {}, setFocus() {}, builds: () => false });
  const bar = document.getElementById('bar');
  const foot = () => bar.children.filter((x) => x.tagName === 'BUTTON' || x.tagName === 'A').map((x) => [text(x), x.disabled]);
  const field = (key) => el.all.find((x) => x.dataset.key === key);
  const put = (key, v) => { field(key).value = v; field(key).fire(field(key).tagName === 'SELECT' ? 'change' : 'input'); };
  const cols = () => el.querySelectorAll('.col-p').map(text);
"""


def answers(d) -> dict:
    get = lambda rest: d.get(f"/api/projects/beta{rest}")[1]  # noqa: E731
    return {"project": get(""), "board": get("/storyboard?film=f01"), "model": get("/model?film=f01"), "takes": get("/takes?film=f01")}


def words(foot) -> list[str]:
    return [w for w, _ in foot]


def test_a_shot_is_one_form_and_its_bar_never_changes_its_words(desk, beta, page):  # noqa: F811
    got = page(SET + """
      await view.mount(el, at('s01', 's01_sh010'));
      await settle();
      const f = (k) => `f:shot:s01_sh010:${k}`;
      const clean = foot();
      put(f('action'), 'The doors shut.'); put(f('want'), 'To get home'); put(f('size'), 'cu');
      const dirty = foot();
      bar.all.find((x) => x.dataset.key === 'bar:cancel').click();
      const back = [foot(), field(f('want')).value, sent.length];
      put(f('action'), 'The doors shut.'); put(f('want'), 'To get home'); put(f('size'), 'cu');
      bar.all.find((x) => x.dataset.key === 'bar:update').click();
      await settle();
      out({ clean, dirty, back, sent, cols: cols() });
    """, answers(desk))
    same = ["Update Shot", "Cancel", "Add New Shot", "Delete Shot", "Ask AI"]
    assert got["clean"] == [["Update Shot", True], ["Cancel", True], ["Add New Shot", False], ["Delete Shot", False], ["Ask AI", False]]
    assert words(got["dirty"]) == same and not any(off for _, off in got["dirty"])
    assert got["back"] == [got["clean"], "", 0]
    assert got["sent"] == [{"op": "shot.set", "scene": "s01", "id": "s01_sh010", "action": "The doors shut.", "want": "To get home", "size": "cu"}]
    left, right = got["cols"]
    assert "How it is played" in left and "In the frame" in left and "More about this shot" in left
    assert "Generate Rough Still" in right and "Attach Picture" in right and "Remove Picture" in right and "no take sends it by itself" in right


def test_a_shots_own_picture_is_removed_by_a_press_that_is_off_without_one(desk, beta, page):  # noqa: F811
    data = answers(desk)
    shots = [s for sc in data["board"]["scenes"] for s in sc["shots"]]
    mine = next(s for s in shots if s["id"] == "s01_sh010")
    bare = SET + """
      await view.mount(el, at('s01', 's01_sh010'));
      await settle();
      const b = el.all.find((x) => x.tagName === 'BUTTON' && text(x) === 'Remove Picture');
      const off = [b.disabled, b.title];
      if (!b.disabled) { b.click(); await settle(); }
      out({ off, sent });
    """
    mine.setdefault("pictures", {})["board"] = None
    assert page(bare, data) == {"off": [True, "This shot has no picture of its own."], "sent": []}
    mine["pictures"]["board"] = {"file": {"url": "/f/own.png", "name": "own.png", "kind": "image", "exists": True}, "versions": []}
    got = page(bare, data)
    assert got["off"][0] is False and got["sent"] == [{"op": "shot.picture.remove", "scene": "s01", "id": "s01_sh010"}]


def test_an_earlier_shot_is_only_read(desk, beta, page):  # noqa: F811
    got = page(SET + """
      await view.mount(el, at('s01', 's01_sh005'));
      await settle();
      out({ foot: foot(), fields: el.querySelectorAll('.f').length, cols: cols() });
    """, answers(desk))
    assert words(got["foot"]) == ["Back to the Scene"] and got["fields"] == 0
    assert "Generate Rough Still" not in got["cols"][1] and "Generate Picture" not in got["cols"][1]


def test_a_scene_and_each_of_its_beats_are_saved_by_their_own_press(desk, beta, page):  # noqa: F811
    got = page(SET + """
      await view.mount(el, at('s01'));
      await settle();
      const clean = foot();
      put('f:scene:s01:beat2', 'The lamps go out.');
      const beat = [1, 2].map((n) => field(`beat:${n}:update`).disabled);
      const still = foot();
      put('f:scene:s01:tone', 'Cold'); put('f:scene:s01:name', 'The car');
      field('beat:2:update').click();
      await settle();
      const first = sent.splice(0);
      bar.all.find((x) => x.dataset.key === 'bar:update').click();
      await settle();
      out({ clean, beat, still, first, then: sent, cols: cols() });
    """, answers(desk))
    assert words(got["clean"]) == ["Update Scene", "Cancel", "Add New Shot", "Add New Beat", "Park Scene", "Ask AI"]
    assert got["beat"] == [True, False] and got["still"] == got["clean"]  # a beat's words are no part of the scene's form
    (b,), (s,) = got["first"], got["then"]
    assert (b["op"], b["n"], b["text"]) == ("beat.set", 2, "The lamps go out.")
    assert s == {"op": "scene.set", "sid": "s01", "name": "The car", "tone": "Cold"}
    assert "Delete Beat" in got["cols"][1] and "Shots" in got["cols"][1]


def test_a_scene_with_shots_and_no_beats_has_them_written_from_its_shots(desk, beta, page):  # noqa: F811
    for args in (["scene", str(beta), "add", "s02", "--name", "Two"], ["shot", str(beta), "s02", "add", "s02_sh010", "--range", "0", "2"]):
        assert fp.main(args) in (0, None)
    got = page(SET + """
      const asked = [];
      const of = (sid) => ({ ...at(sid), discuss: (...x) => asked.push(x[2].text) });
      const rows = () => bar.querySelector('.more-list').children.map(text);
      await view.mount(el, of('s01')); await settle();
      const s01 = rows();
      await view.update(of('s02')); await settle();
      const s02 = rows();
      find(bar, 'Write Beats from Shots').click();
      const { askedFor } = await import('./js/work.js');
      out({ s01, s02, asked, said: [askedFor(asked[0]), askedFor('Draft the routine beats-from-shots for f01.')], cols: cols() });
    """, answers(desk))
    assert "Write Beats from Shots" in got["s02"] and "Write Beats from Shots" not in got["s01"] and "No beats yet." in got["cols"][1]
    assert got["asked"] == ["Draft the routine beats-from-shots for s02."]
    assert got["said"][0][0].startswith("Write the beats of ") and "f01" not in got["said"][1][0]


def test_until_a_new_shot_is_read_the_one_before_it_cannot_be_pressed(desk, beta, page):  # noqa: F811
    got = page(SET + """
      await view.mount(el, at('s01', 's01_sh010'));
      await settle();
      const reading = view.update(at('s01', 's01_sh099'));
      const waits = [text(el), bar.hidden];
      await reading;
      out({ waits });
    """, answers(desk))
    assert got["waits"] == ["Loading the storyboard...", True]


def test_a_shot_with_no_picture_of_its_own_shows_the_newest_version_and_says_so(desk, beta, page):  # noqa: F811
    got = page(SET + """
      await (await import('./js/filmdata.js')).loadFilm('beta', DATA.project, { film: 'f01' }); // the rows above the page read it
      await view.mount(el, at('s01', 's01_sh020'));
      await settle();
      out({ shown: el.querySelector('.pic-big').tagName, said: text(el.querySelector('.st-pic')) });
    """, answers(desk))
    assert got["shown"] == "VIDEO" and "As it came in Version" in got["said"] and "This shot has no picture of its own." in got["said"]


BEATS = SET + """
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'toasts' }));
  let rev = 10;
  const scene = () => DATA.board.scenes.find((s) => s.id === 's01');
  /** The list as it is after a press, a turn or another window: the beats are numbered again. */
  const list = async (...words) => { rev += 1; scene().beats = words.map((w, i) => ({ n: i + 1, text: w, tags: [], added: null, shots: [] })); await view.update({ ...at('s01'), data: { ...DATA.project, rev } }); await settle(); };
  const box = (n) => field(`f:scene:s01:beat${n}`);
  const boxes = () => scene().beats.map((b) => box(b.n).value);
  await view.mount(el, at('s01'));
  await settle();
  await list('One.', 'Two.', 'Three.', 'Four.');
"""


def test_what_is_typed_in_a_beat_follows_the_beat(desk, beta, page):  # noqa: F811
    got = page(BEATS + """
      put('f:scene:s01:beat3', 'Three, and more.');
      box(3).focus();
      await list('One.', 'Three.', 'Four.');
      const removed = [boxes(), field('beat:2:update').disabled, field('beat:3:update').disabled, document.activeElement === box(2)];
      await list('Three.', 'One.', 'Four.');
      const moved = boxes();
      await list('Zero.', 'Three.', 'One.', 'Four.');
      field('beat:2:update').click();
      await settle();
      out({ removed, moved, sent: sent.map((x) => [x.op, x.n, x.text]) });
    """, answers(desk))
    assert got["removed"] == [["One.", "Three, and more.", "Four."], False, True, True]
    assert got["moved"] == ["Three, and more.", "One.", "Four."] and got["sent"] == [["beat.set", 2, "Three, and more."]]


def test_what_is_typed_in_a_beat_that_goes_or_changes_lands_in_no_other(desk, beta, page):  # noqa: F811
    got = page(BEATS + """
      put('f:scene:s01:beat3', 'Mine.');
      await list('One.', 'Two.', 'Three, by the chat.', 'Four.');
      const changed = [boxes(), text(box(3).parentElement), field('beat:3:update').disabled];
      await list('One.', 'Two.', 'Four.');
      out({ changed, gone: boxes(), said: text(document.getElementById('toasts')) });
    """, answers(desk))
    assert got["changed"][0] == ["One.", "Two.", "Mine.", "Four."] and "the saved one is “Three, by the chat.”" in got["changed"][1] and got["changed"][2]
    assert got["gone"] == ["One.", "Two.", "Four."] and "beat 3" in got["said"]


def test_the_bar_of_a_shot_does_not_stay_on_the_next_one_with_its_menu_open(desk, beta, page):  # noqa: F811
    got = page(SET + """
      location.hash = '#/a';
      await view.mount(el, at('s01', 's01_sh010'));
      await settle();
      const menu = bar.querySelector('details.more');
      menu.open = true; menu.all.find((x) => x.tagName === 'BUTTON').focus();
      location.hash = '#/b';
      await view.update(at('s01', 's01_sh020'));
      await settle();
      bar.all.find((x) => x.tagName === 'BUTTON' && text(x) === 'Delete Shot').click();
      await settle();
      out({ same: bar.querySelector('details.more') === menu, sent });
    """, answers(desk))
    assert got["same"] is False and [(x["op"], x["id"]) for x in got["sent"]] == [("shot.remove", "s01_sh020")]


def test_a_menu_read_while_the_form_changes_is_followed_by_a_bar_that_is_true(desk, beta, page):  # noqa: F811
    got = page(SET + """
      await view.mount(el, at('s01', 's01_sh010'));
      await settle();
      const menu = bar.querySelector('details.more');
      menu.open = true; menu.all.find((x) => x.tagName === 'BUTTON').focus();
      await view.update(at('s01', 's01_sh010'));
      const held = bar.querySelector('details.more') === menu;
      menu.closest = () => null; menu.open = false; menu.fire('toggle');
      out({ held, drawn: bar.querySelector('details.more') !== menu, foot: foot().slice(0, 2) });
    """, answers(desk))
    assert got == {"held": True, "drawn": True, "foot": [["Update Shot", True], ["Cancel", True]]}
