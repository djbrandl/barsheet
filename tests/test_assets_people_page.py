"""The pages of a character, a place, a prop, a look, a voice and a recording on Assets: each is one form with a bar that says the same words
in every state, and what belongs to it is put there and taken off at once. The page's own modules run in node on a stand-in page
(page_dom.js), fed with what a scratch desk answers."""
from __future__ import annotations

import pytest

from test_film_desk import desk, fp, ok, pdesk, refused, touch  # noqa: F401  (fixtures)
from test_find import NODE
from test_pictures_page import PAGE, answers, page  # noqa: F401  (a fixture)

pytestmark = NODE
PNG = b"\x89PNG\r\n\x1a\n"

SET = PAGE + r"""
  for (const id of ['overlays', 'toasts']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
  const sent = [], asked = [], went = [];
  serve([['/set', (b) => { sent.push(b); return { ok: true, lines: [], change: { item: b.op.startsWith('ref') ? 'library:r001' : 'cast:Ana', n: sent.length, fields: [] }, affected: [] }; }],
    ['/voices', {}], ['/assets', () => DATA.assets], ['/refs', () => DATA.refs], ['/model', () => DATA.model]]);
  const at = (item) => ({ ...ctx(item), navigate: (to) => went.push(to), askAi: (key, label, x) => asked.push({ key, label, title: x.title, fields: x.fields.map((f) => [f.label, f.value]) }) });
  const foot = () => bar().children.filter((x) => x.tagName === 'BUTTON').map((x) => [text(x), x.disabled]);
  const words = () => foot().map(([w]) => w);
  const at_bar = (w) => bar().children.find((x) => x.tagName === 'BUTTON' && text(x) === w);
  const row = (label) => { const l = el.all.find((x) => x.classList.contains('props-l') && text(x) === label); return l.parentNode.children[l.parentNode.children.indexOf(l) + 1]; };
  const box = (label) => row(label).querySelector('.f');
  const put = (label, v) => { box(label).value = v; box(label).fire(box(label).tagName === 'SELECT' ? 'change' : 'input'); };
  const labels = () => el.querySelectorAll('.props-l').map(text);
  const cols = () => el.querySelectorAll('.col-p');
  const press = (root, w) => root.all.find((x) => x.tagName === 'BUTTON' && text(x) === w);
  const more = () => bar().querySelectorAll('.more-list .btn').map((x) => [text(x), x.disabled, x.title]);
"""


@pytest.fixture
def ana(pdesk):  # noqa: F811
    """Ana with a picture in use, one more and a second look; a place and a prop."""
    d = pdesk
    for name in ("ana", "side", "gown"):
        touch(d.projects / f"beta/refs/{name}.png", PNG + name.encode())
    ok(d, {"op": "cast.set", "name": "Ana", "about": "a tall woman", "sheet": "refs/ana.png"})
    ok(d, {"op": "ref.add", "file": "refs/side.png", "cast": ["Ana"], "name": "From the side"})
    ok(d, {"op": "guise.add", "of": "cast:Ana", "name": "Gown", "about": "a long green gown"})
    ok(d, {"op": "location.set", "name": "Mill", "about": "an old mill"})
    ok(d, {"op": "prop.set", "name": "Lamp", "about": "a brass lamp"})
    return d


@pytest.mark.parametrize("item,word,op,name,own", [
    ("cast:Ana", "Character", "cast", "Ana", ["Name", "About", "Height", "Guide colour", "LoRAs", "Real source"]),
    ("place:Mill", "Place", "location", "Mill", ["Name", "About", "Real source"]),
    ("prop:Lamp", "Prop", "prop", "Lamp", ["Name", "About", "Real source"])])
def test_a_person_a_place_and_a_prop_are_one_form_with_a_bar_that_stays(ana, page, item, word, op, name, own):  # noqa: F811
    got = page(SET + """
      await page.mount(el, at(DATA.item));
      const clean = foot(), was = box('About').value;
      put('About', 'Quite another.'); put('Name', 'Zed');
      const dirty = foot(), nothing = sent.length;
      at_bar('Ask AI').click();
      at_bar('Cancel').click();
      const back = [foot(), box('About').value === was, box('Name').value, sent.length];
      put('Name', 'Zed'); put('About', 'Quite another.');
      at_bar(DATA.update).click();
      await settle();
      const saved = sent.splice(0);
      put('Name', ''); at_bar(DATA.update).click();
      await settle();
      const empty = [text(row('Name')), sent.length];
      at_bar('Cancel').click();
      at_bar(DATA.drop).click();
      await settle();
      out({ clean, dirty, nothing, back, saved, empty, removed: sent, asked, labels: labels(), left: cols()[1].querySelectorAll('.props').length, right: cols()[2].querySelectorAll('.props').length });
    """, {**answers(ana), "item": item, "update": f"Update {word}", "drop": f"Delete {word}"})
    assert got["clean"] == [[f"Update {word}", True], ["Cancel", True], [f"Add New {word}", False], [f"Delete {word}", False], ["Ask AI", False]]
    assert got["dirty"] == [[w, False] for w, _ in got["clean"]] and got["nothing"] == 0
    assert got["back"] == [got["clean"], True, name, 0]
    assert got["saved"] == [{"op": f"{op}.set", "name": name, "about": "Quite another."}, {"op": f"{op}.rename", "name": name, "to": "Zed"}]  # the name last
    assert "It needs a name." in got["empty"][0] and got["empty"][1] == 0
    assert got["removed"] == [{"op": f"{op}.remove", "name": name}]
    assert got["labels"] == own and (got["left"], got["right"]) == (1, 0)
    ask = got["asked"][0]
    assert (ask["key"], ask["label"], ask["title"]) == (f"{op}:{name}", name, f"this {word.lower()}")
    assert ["Name", "Zed"] in ask["fields"] and ["About", "Quite another."] in ask["fields"]


def test_what_cannot_be_done_now_is_off_and_says_why(ana, page):  # noqa: F811
    ok(ana, {"op": "cast.state", "name": "Ana", "state": "locked"})
    ok(ana, {"op": "lock.add", "kind": "light", "owner": "Mill", "text": "Low sun."})
    got = page(SET + """
      const seen = {};
      await page.mount(el, at('cast:Ana'));
      const say = () => [words(), at_bar('Delete Character') ? at_bar('Delete Character').title : at_bar('Delete Place').title, more()];
      seen.ana = say();
      seen.cards = el.querySelectorAll('.pic-card').map((c) => ['Use This', 'Remove Picture'].map((w) => [press(c, w).disabled, press(c, w).title]));
      await page.update({ ...at('place:Mill'), arrival: 2 });
      seen.mill = say();
      seen.attach = [press(cols()[2], 'Attach').disabled, press(cols()[2], 'Attach').title];
      out(seen);
    """, answers(ana))
    assert got["ana"][0] == ["Update Character", "Cancel", "Add New Character", "Delete Character", "Ask AI"]
    assert "locked" in got["ana"][1] and "Mill" not in got["ana"][1]
    rows = {w: (off, why) for w, off, why in got["ana"][2]}
    assert rows["Lock"][0] and not rows["Unlock"][0] and "locked" in rows["Plan Its Pictures"][1]
    assert got["cards"] == [[[True, "It is in use already."], [True, "Ana is locked. Unlock it first."]],
                            [[True, "Ana is locked. Unlock it first."], [False, "Takes it off Ana. It stays in the library."]]]
    assert got["mill"][1].startswith("Still named by ")
    assert got["attach"] == [True, "Fill in Real source first, and press Update Place."]


def test_the_rows_of_more_are_the_same_in_every_state(ana, page):  # noqa: F811
    code = SET + "await page.mount(el, at('cast:Ana')); out(more().map(([w]) => w));"
    free = page(code, answers(ana))
    ok(ana, {"op": "cast.state", "name": "Ana", "state": "locked"})
    assert page(code, answers(ana)) == free and {"Lock", "Unlock", "Make a Copy", "Choose What to Redo"} <= set(free)
    assert not any("details" in w or "Remove" in w for w in free)


def test_pictures_have_fixed_presses_and_one_is_taken_off_without_being_deleted(ana, page):  # noqa: F811
    ok(ana, {"op": "cast.picture", "name": "Ana", "about": "Her face", "route": "nano-banana-3-plan"})
    data = answers(ana)
    got = page(SET + """
      await page.mount(el, at('cast:Ana'));
      const cards = el.querySelectorAll('.pic-card');
      const shown = cards.map((c) => [c.dataset.item, c.all.filter((y) => y.tagName === 'BUTTON' && !y.classList.contains('pic-open')).map(text)]);
      press(cards[1], 'Remove Picture').click();
      await settle();
      press(cards[1], 'Use This').click();
      await settle();
      out({ shown, sent, right: text(cols()[2]), block: ['Generate Picture', 'Attach Picture'].map((w) => !!press(cols()[2], w)) });
    """, data)
    assert [x[0] for x in got["shown"]] == ["library:r001", "library:r002", "library:r003"]
    assert len({tuple(x[1]) for x in got["shown"]}) == 1 and got["shown"][0][1][:3] == ["Open", "Use This", "Remove Picture"]
    assert got["sent"] == [{"op": "guise.picture.remove", "of": "cast:Ana/g01", "picture": "r002"}, {"op": "guise.set", "of": "cast:Ana/g01", "picture": "r002"}]
    assert got["block"] == [True, True]
    ok(ana, got["sent"][0])
    after = answers(ana)["assets"]
    assert next(x for x in after["library"] if x["id"] == "r002")["cast"] == [] and after["cast"][0]["pictures"] == ["r001", "r003"]


def test_source_pictures_are_attached_and_removed_at_once(ana, page):  # noqa: F811
    ok(ana, {"op": "ref.add", "file": "refs/gown.png", "name": "The box art"})
    ok(ana, {"op": "cast.set", "name": "Ana", "real": "Old Game", "real_refs": ["r002"]})
    got = page(SET + """
      await page.mount(el, at('cast:Ana'));
      const list = cols()[2].querySelector('.tk-refs');
      press(list, 'Remove').click();
      await settle();
      press(cols()[2], 'Attach').click();
      const pick = document.body.querySelectorAll('.sent-pick');
      const offered = pick.map(text);
      pick.find((x) => text(x) === 'The box art').click();
      await settle();
      out({ offered, sent });
    """, answers(ana))
    assert "From the side" not in got["offered"] and "The box art" in got["offered"]
    assert got["sent"] == [{"op": "source.link", "of": "cast:Ana", "picture": "r002", "on": False}, {"op": "source.link", "of": "cast:Ana", "picture": "r003", "on": True}]
    for one in got["sent"]:  # one that was put there by somebody else meanwhile is kept: no page sends the list it was drawn with
        ok(ana, one)
    ok(ana, {"op": "source.link", "of": "cast:Ana", "picture": "r001", "on": True})
    assert answers(ana)["assets"]["cast"][0]["real_refs"] == ["r003", "r001"]
    ok(ana, {"op": "source.link", "of": "cast:Ana", "picture": "r003", "on": False})
    ok(ana, {"op": "source.link", "of": "cast:Ana", "picture": "r001", "on": False})
    assert answers(ana)["assets"]["cast"][0]["real_refs"] == [] and answers(ana)["assets"]["cast"][0]["real"] == "Old Game"


def test_an_open_look_has_its_own_form_and_bar(ana, page):  # noqa: F811
    got = page(SET + """
      location.replace = () => {}; // the address becomes hers
      await page.mount(el, at('cast:Ana/g02'));
      const clean = foot(), state = text(bar().querySelector('.bar-state')), rows = labels();
      put('Name', 'Ball gown'); put('What differs', 'red');
      const dirty = foot();
      at_bar('Ask AI').click();
      at_bar('Update Look').click();
      await settle();
      at_bar('Delete Look').click();
      await settle();
      await page.update({ ...at('cast:Ana'), arrival: 2 }); // as the address says by then
      el.all.find((x) => x.dataset.look === 'g01').click();
      out({ clean, dirty, state, rows, sent, asked, first: words() });
    """, {**answers(ana)})
    assert got["clean"] == [["Update Look", True], ["Cancel", True], ["Add New Look", False], ["Delete Look", False], ["Ask AI", False]]
    assert got["dirty"] == [[w, False] for w, _ in got["clean"]] and got["state"].startswith("A look of Ana.") and got["rows"] == ["Name", "What differs"]
    assert got["sent"] == [{"op": "guise.set", "of": "cast:Ana/g02", "name": "Ball gown", "about": "red"}, {"op": "guise.remove", "of": "cast:Ana/g02"}]
    assert got["asked"][0]["title"] == "this look" and ["Name", "Ball gown"] in got["asked"][0]["fields"]
    assert got["first"][0] == "Update Character"


def test_a_voice_is_a_form_and_its_clip_goes_on_and_off_at_once(ana, page):  # noqa: F811
    code = SET + """
      await page.mount(el, at(DATA.item || 'voice:Ana'));
      const clean = foot(), take = press(cols()[2], 'Remove'), off = [take.disabled, take.title];
      if (DATA.item) { out({ clean, off }); } else {
      put('ElevenLabs voice', 'Low'); put('ElevenLabs id', 'v123');
      const dirty = foot();
      at_bar('Ask AI').click();
      at_bar('Update Voice').click();
      await settle();
      if (!take.disabled) { press(cols()[2], 'Remove').click(); await settle(); }
      out({ clean, dirty, off, sent, asked }); }
    """
    bare = page(code, answers(ana))
    same = ["Update Voice", "Cancel", "Choose Voice", "Ask AI"]
    assert bare["clean"] == [["Update Voice", True], ["Cancel", True], ["Choose Voice", False], ["Ask AI", False]] and [w for w, off in bare["dirty"] if not off] == same
    assert bare["off"] == [True, "It has no clip."]
    assert bare["sent"] == [{"op": "cast.set", "name": "Ana", "voice_name": "Low", "voice_id": "v123"}]
    assert ["ElevenLabs voice", "Low"] in bare["asked"][0]["fields"]
    touch(ana.projects / "beta/audio/ana.wav", b"RIFFana")
    ok(ana, {"op": "cast.set", "name": "Ana", "voice": "audio/ana.wav"})
    assert page(code, answers(ana))["sent"][-1] == {"op": "cast.set", "name": "Ana", "voice": ""}
    other = page(code, {**answers(ana), "item": "voice:narrator"})  # nobody in the cast: the same bar
    assert [w for w, _ in other["clean"]] == same and other["clean"][2][1] and "nobody in the cast" in other["off"][1]


def test_a_recording_is_a_form_and_only_cut_line_cuts(ana, page):  # noqa: F811
    d = ana
    names = ["Update Recording", "Cancel", "Cut Line", "Add New Recording", "Delete Recording", "Ask AI"]
    none = page(SET + "await page.mount(el, at('recording')); out([foot(), at_bar('Cut Line').title]);", answers(d))
    assert none == [[["Update Recording", True], ["Cancel", True], ["Cut Line", True], ["Add New Recording", False], ["Delete Recording", True], ["Ask AI", False]],
                    "There is no recording yet."]
    touch(d.projects / "beta/audio/talk.wav", b"RIFFtalk")
    ok(d, {"op": "recording.add", "file": "audio/talk.wav", "name": "The talk"})
    data = answers(d)
    talk = next(e for e in data["assets"]["library"] if e["kind"] == "audio")
    rid, talk["seconds"] = talk["id"], 12
    data["item"] = f"recording:{rid}"
    got = page(SET + """
      Object.defineProperty(Object.getPrototypeOf(Object.getPrototypeOf(el)), 'pause', { value() {}, configurable: true });
      await page.mount(el, at(DATA.item));
      await settle();
      const clean = foot(), why = at_bar('Cut Line').title;
      put('Name', 'Our talk'); put('Tags', 'recording, room');
      const dirty = foot();
      at_bar('Update Recording').click();
      await settle();
      const saved = sent.splice(0);
      const secs = el.querySelectorAll('.rc-secs');
      secs[0].value = '1'; secs[0].fire('change'); secs[1].value = '2.5'; secs[1].fire('change');
      const words_ = el.querySelectorAll('textarea').find((x) => (x.placeholder || x.getAttribute('placeholder') || '').startsWith('The words'));
      words_.value = 'Hold still.'; words_.fire('input');
      const ready = foot();
      at_bar('Ask AI').click();
      at_bar('Cancel').click();
      const back = [foot(), secs[0].value, sent.length];
      secs[0].value = '1'; secs[0].fire('change'); secs[1].value = '2.5'; secs[1].fire('change');
      const again = el.querySelectorAll('textarea').find((x) => (x.placeholder || x.getAttribute('placeholder') || '').startsWith('The words'));
      again.value = 'Hold still.'; again.fire('input');
      at_bar('Cut Line').click();
      await settle();
      const cut = sent.splice(0);
      at_bar('Delete Recording').click();
      await settle();
      out({ clean, why, dirty, saved, ready, back, cut, removed: sent, asked });
    """, data)
    assert got["clean"] == [["Update Recording", True], ["Cancel", True], ["Cut Line", True], ["Add New Recording", False], ["Delete Recording", False], ["Ask AI", False]]
    assert got["why"] == "Choose a stretch of it first."
    assert [w for w, _ in got["dirty"]] == names and [off for _, off in got["dirty"]] == [False, False, True, False, False, False]
    assert got["saved"] == [{"op": "ref.set", "id": rid, "tags": ["recording", "room"], "name": "Our talk"}]
    assert [w for w, off in got["ready"] if off] == ["Update Recording"]  # a cut is chosen: no Update makes it, Cancel takes it back
    assert got["back"][1:] == ["", 0] and got["back"][0] == got["clean"]
    assert [c["op"] for c in got["cut"]][-1] in ("line.cut", "line.cut_new") and got["cut"][-1]["in"] == 1 and got["cut"][-1]["out"] == 2.5
    assert ["The words said in it", "Hold still."] in got["asked"][0]["fields"] and ["Cut from, in seconds", "1"] in got["asked"][0]["fields"]
    assert got["removed"] == [{"op": "ref.remove", "id": rid}]


def test_a_new_one_is_made_in_a_small_dialog_with_the_same_words(ana, page):  # noqa: F811
    got = page(SET + """
      await page.mount(el, at('cast:Ana'));
      at_bar('Add New Character').click();
      const box_ = document.body.querySelector('.modal');
      const buttons = box_.querySelectorAll('.modal-foot .btn').map(text);
      box_.querySelector('input').value = 'Bo';
      box_.querySelectorAll('input')[1].files = [];
      box_.querySelectorAll('.modal-foot .btn')[1].click();
      await settle();
      out({ buttons, sent, went });
    """, answers(ana))
    assert got["buttons"] == ["Cancel", "Add New Character"] and got["sent"] == [{"op": "cast.set", "name": "Bo"}] and got["went"][0].endswith("cast%3ABo")


def test_a_film_with_nothing_yet_offers_the_same_presses(pdesk, page):  # noqa: F811
    data = answers(pdesk)
    data["assets"].update(cast=[], places=[], props=[], voices=[])
    got = page(SET + """
      await page.mount(el, at(''));
      const a = foot();
      DATA.project.films = DATA.project.films.map((f) => ({ ...f, has_script: false, has_story: false }));
      await page.update({ ...at(''), arrival: 2 });
      out([a.map(([w]) => w), foot()]);
    """, data)
    assert got[0] == ["List What the Film Needs", "Add New Character", "Add New Place", "Add New Prop"] == [w for w, _ in got[1]] and got[1][0][1]


def test_a_picture_is_taken_off_and_put_back_by_undo(ana):  # noqa: F811
    d = ana
    in_use = ok(d, {"op": "guise.picture.remove", "of": "cast:Ana", "picture": "r001"})
    now = answers(d)["assets"]
    assert now["cast"][0]["in_use"] is None and now["cast"][0]["pictures"] == ["r002"] and any(e["id"] == "r001" for e in now["library"])
    assert fp.main(["revert", str(d.projects / "beta"), str(in_use["change"]["n"])]) == 0
    assert answers(d)["assets"]["cast"][0]["in_use"] == "r001"
    ok(d, {"op": "cast.state", "name": "Ana", "state": "locked"})
    assert "locked" in refused(d, {"op": "guise.picture.remove", "of": "cast:Ana", "picture": "r001"})
    assert answers(d)["assets"]["cast"][0]["in_use"] == "r001"  # a locked one keeps its picture
    assert "is not a picture of Mill" in refused(d, {"op": "guise.picture.remove", "of": "location:Mill", "picture": "r002"})


def test_a_picture_in_use_for_another_look_stays_that_one_s(ana):  # noqa: F811
    d = ana
    ok(d, {"op": "guise.set", "of": "cast:Ana/g02", "picture": "r002"})
    ok(d, {"op": "guise.picture.remove", "of": "cast:Ana/g02", "picture": "r002"})
    row = answers(d)["assets"]["cast"][0]
    assert row["guises"][1]["in_use"] is None and row["pictures"] == ["r001"]


def test_a_picture_taken_off_somebody_is_in_no_look_of_theirs_and_one_undo_brings_all_back(ana):  # noqa: F811
    d = ana
    ok(d, {"op": "guise.set", "of": "cast:Ana/g02", "picture": "r001"})
    gone = ok(d, {"op": "guise.picture.remove", "of": "cast:Ana", "picture": "r001"})
    row = answers(d)["assets"]["cast"][0]
    assert [g["in_use"] for g in row["guises"]] == [None, None] and row["pictures"] == ["r002"]
    assert fp.main(["revert", str(d.projects / "beta"), str(gone["change"]["n"])]) == 0
    assert [g["in_use"] for g in answers(d)["assets"]["cast"][0]["guises"]] == ["r001", "r001"]


def test_what_reads_the_saved_thing_waits_until_the_form_is_saved(ana, page):  # noqa: F811
    got = page(SET + """
      location.replace = () => {}; // a look's address moves on to its owner's
      const off = () => { const rows = Object.fromEntries(more().map(([w, , why]) => [w, why]));
        const make = press(cols()[2], 'Generate Picture');
        return [make.disabled ? make.title : '', rows['Plan Its Pictures'], rows['Propose Six Designs'], rows['Make a Copy']]; };
      const seen = [];
      for (const item of ['cast:Ana', 'place:Mill', 'prop:Lamp']) {
        if (!seen.length) await page.mount(el, at(item)); else await page.update({ ...at(item), arrival: item });
        const clean = off();
        put('About', 'Quite another.');
        const dirty = off();
        at_bar('Cancel').click();
        seen.push([clean[0], clean[3], dirty, JSON.stringify(off()) === JSON.stringify(clean)]);
      }
      await page.update({ ...at('cast:Ana/g02'), arrival: 9 });
      put('What differs', 'red');
      const make = press(cols()[2], 'Generate Picture');
      out({ seen, look: [make.disabled, make.title] });
    """, answers(ana))
    for (free, copy, dirty, back), word in zip(got["seen"], ("Character", "Place", "Prop")):
        wait = f"Update {word} first, or Cancel."
        assert not free and not copy and back and [x for x in dirty if x is not None] == [wait] * (4 if word == "Character" else 3)
    assert got["look"] == [True, "Update Look first, or Cancel."]


def test_a_look_and_a_voice_of_a_locked_character_say_why_in_the_words_of_the_refusal(ana, page):  # noqa: F811
    d = ana
    touch(d.projects / "beta/audio/ana.wav", b"RIFFana")
    ok(d, {"op": "cast.set", "name": "Ana", "voice": "audio/ana.wav"})
    ok(d, {"op": "guise.set", "of": "cast:Ana/g02", "picture": "r002"})
    code = SET + """
      location.replace = () => {};
      await page.mount(el, at('cast:Ana/g02'));
      const look = [at_bar('Delete Look').disabled, at_bar('Delete Look').title, more().find(([w]) => w === 'Unlock')[1]];
      await page.update({ ...at('voice:Ana'), arrival: 2 });
      out({ look, clip: ['Attach', 'Remove'].map((w) => press(cols()[2], w)).map((b) => [b.disabled, b.title]) });
    """
    free = page(code, answers(d))
    assert free["look"][0] is False and free["look"][2] is True and [off for off, _ in free["clip"]] == [False, False]
    ok(d, {"op": "cast.state", "name": "Ana", "state": "locked"})
    got = page(code, answers(d))
    said = refused(d, {"op": "guise.remove", "of": "cast:Ana/g02"})
    assert said == refused(d, {"op": "cast.set", "name": "Ana", "voice": ""}) == "Ana is locked. Unlock it first."
    assert got["look"] == [True, said, False] and got["clip"] == [[True, said]] * 2


def test_the_page_after_a_new_name_shows_it_and_nothing_is_left_to_save(ana, page):  # noqa: F811
    before = answers(ana)
    ok(ana, {"op": "cast.rename", "name": "Ana", "to": "Vera"})
    got = page(SET + """
      const moved = [];
      location.replace = (to) => moved.push(to);
      const now = (item) => ({ ...at(item), data: DATA.project, refreshAll: async () => { Object.assign(DATA, DATA.after); await page.update(now(item)); } });
      await page.mount(el, now('cast:Ana'));
      put('Name', 'Vera');
      at_bar('Update Character').click();
      await settle();
      out({ sent, moved, head: text(cols()[1].querySelector('h1') || cols()[1]), box: box('Name').value, foot: foot().slice(0, 2), list: text(cols()[0]) });
    """, {**before, "after": answers(ana)})
    assert got["sent"] == [{"op": "cast.rename", "name": "Ana", "to": "Vera"}] and got["moved"][-1].endswith("cast%3AVera")
    assert got["box"] == "Vera" and got["head"].startswith("Vera") and got["foot"] == [["Update Character", True], ["Cancel", True]]
    assert "Vera" in got["list"] and "Ana" not in got["list"]


def test_a_recording_has_its_source_pictures_and_goes_only_when_no_line_has_it(ana, page):  # noqa: F811
    d = ana
    touch(d.projects / "beta/audio/talk.wav", b"RIFFtalk")
    rid = ok(d, {"op": "recording.add", "file": "audio/talk.wav", "name": "The talk"})["change"]["item"].split(":")[1]
    ok(d, {"op": "ref.set", "id": rid, "real": "Old Game", "real_refs": ["r002"]})
    line = ok(d, {"op": "line.add", "scene": "s01", "who": "Ana", "text": "Hold still."})["change"]["item"].split("/")[1]
    data = answers(d)
    next(e for e in data["assets"]["library"] if e["id"] == rid)["kept_by"] = "Library " + rid + " is the recording of a spoken line."
    got = page(SET + """
      Object.defineProperty(Object.getPrototypeOf(Object.getPrototypeOf(el)), 'pause', { value() {}, configurable: true });
      await page.mount(el, at(DATA.item));
      const block = el.all.find((x) => x.dataset.refs === 'Source pictures');
      press(block, 'Remove').click();
      await settle();
      out({ sent, del: [at_bar('Delete Recording').disabled, at_bar('Delete Recording').title], words: ['Play the Stretch', 'Play All'].map((w) => !!press(el, w)) });
    """, {**data, "item": f"recording:{rid}"})
    assert got["sent"] == [{"op": "source.link", "of": f"library:{rid}", "picture": "r002", "on": False}] and got["words"] == [True, True]
    assert got["del"] == [True, "The talk is the recording of a spoken line."] and line


def test_the_boards_of_shots_guides_and_files_have_a_bar_that_hands_over_what_they_show(ana, page):  # noqa: F811
    touch(ana.projects / "beta/refs/_inbox/lamp.png", PNG + b"lamp")
    got = page(SET + """
      const seen = {};
      await page.mount(el, at('ready'));
      for (const kind of ['ready', 'guides', 'files']) {
        await page.update({ ...at(kind), arrival: kind });
        at_bar('Ask AI').click();
        seen[kind] = [words(), asked[asked.length - 1].fields];
      }
      press(el, 'Use As').click();
      const [role] = document.body.querySelector('.modal').querySelectorAll('select');
      role.value = 'picture'; role.fire('change');
      const names = document.body.querySelector('.modal datalist').children.map((x) => x.value);
      const name = document.body.querySelector('.modal input');
      name.value = 'Lamp'; name.fire('input');
      document.body.querySelector('.modal .btn.primary').click();
      await settle();
      out({ seen, names, sent });
    """, answers(ana))
    assert got["seen"]["ready"][0] == got["seen"]["guides"][0] == ["Ask AI"] and got["seen"]["files"][0] == ["Upload", "Ask AI"]
    assert got["seen"]["ready"][1] and got["seen"]["files"][1][0] == ["Files dropped in", "lamp.png"]
    assert got["names"] == ["Lamp"] and got["sent"] == [{"op": "prop.set", "name": "Lamp", "picture": "refs/_inbox/lamp.png"}]
    ok(ana, got["sent"][0])
    assert answers(ana)["assets"]["props"][0]["picture"]["exists"]
