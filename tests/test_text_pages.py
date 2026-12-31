"""The Idea and Script pages as they are drawn: a text is one form with its note, each spoken line is a record in its place, and
the presses are the same ones in every state. The pages' own modules run in node on a stand-in page (page_dom.js), fed with
what a scratch desk answers."""
from __future__ import annotations

import copy

from test_film_desk import ok, pdesk, refused, touch  # noqa: F401  (pdesk is a fixture)
from test_find import NODE
from test_pictures_page import page  # noqa: F401  (a fixture)

pytestmark = NODE

SET = r"""
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'toasts' }));
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'overlays' }));
  const kept = {};
  globalThis.localStorage = { getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = String(v); }, removeItem: (k) => { delete kept[k]; } };
  const { setNames } = await import('./js/names.js');
  setNames(DATA.project.names);
  const el = document.createElement('div');
  document.body.appendChild(el);
  const sent = []; const asked = []; const went = []; const drafts = [];
  let answer = () => ({ change: { n: 7 } });
  const post = (what) => (body) => { sent.push(what ? { [what]: body } : body); return answer(body); };
  serve([['/set', post('')], ['/review', post('review')], ['/song', post('song')], ['/story', () => structuredClone(DATA.story)], ['/model', () => structuredClone(DATA.model)],
    ['/affected', () => ({ affected: [] })], ['/voices', () => ({ voices: [{ id: 'vo1', name: 'Low' }] })],
    ['/refs', () => ({ inbox: [{ name: 'tune.wav', path: 'refs/_inbox/tune.wav', kind: 'audio', exists: true }] })],
    ['/text?', () => ({ text: 'The first words.\n' })], ['/', () => ({})]]);
  let view;
  const at = (item = null, arrival = 1) => ({ project: 'beta', film: 'f01', item, arrival, params: [], data: DATA.project, refreshAll: async () => { await view.update(at(item, arrival)); }, refreshProject: async () => {},
    navigate: (x) => went.push(x), discuss: (...x) => drafts.push(x), askAi: (...x) => asked.push(x), setFocus() {}, builds: () => false });
  const show = async (name, item) => { view = (await import(`./js/views/${name}.js`)).default; await view.mount(el, at(item)); await settle(); };
  const bar = document.getElementById('bar');
  const foot = () => bar.children.filter((x) => x.tagName === 'BUTTON').map((x) => [text(x), x.disabled, x.title]);
  const more = () => bar.querySelector('.more-list').children.map((x) => [text(x), x.disabled, x.title]);
  const state = () => text(bar.querySelector('.bar-state'));
  const press = (words, from = document.body) => find(from, words).click();
  const field = (key) => el.all.find((x) => x.dataset.key === key);
  const put = (key, v) => { field(key).value = v; field(key).fire(field(key).tagName === 'SELECT' ? 'change' : 'input'); };
"""


def answers(d) -> dict:
    get = lambda rest: d.get(f"/api/projects/beta{rest}")[1]  # noqa: E731
    return {"project": get(""), "story": get("/story?film=f01"), "model": get("/model?film=f01")}


def write(d, kind: str, *texts: str) -> None:
    for text in texts:
        ok(d, {"op": "text.new", "scope": "film:f01", "kind": kind, "text": text})


def words(rows) -> list[str]:
    return [r[0] for r in rows]


BAR = ["Update Idea", "Cancel", "Draft Idea", "Ask AI"]


def test_the_page_says_the_same_presses_clean_changed_earlier_and_empty(pdesk, page):  # noqa: F811
    empty = page(SET + "await show('idea'); out({ foot: foot(), more: more(), state: state(), box: field('text:story').value });", answers(pdesk))
    write(pdesk, "story", "One.\n", "Two.\n")
    got = page(SET + """
      await show('idea');
      const clean = [foot(), more(), state()];
      put('text:story', 'Three.'); put('why:story', 'shorter');
      const dirty = [foot(), more(), state()];
      const quiet = sent.length;
      press('Cancel', bar);
      const back = [foot(), field('text:story').value, field('why:story').value, Object.keys(kept).length];
      put('text:story', 'Three.');
      await view.update(at('story:v1', 2)); await settle();
      const boxes = el.querySelectorAll('.st-edit');
      out({ clean, dirty, quiet, back, early: [foot(), more(), state()], box: [boxes.length, Boolean(boxes[0].readOnly || boxes[0].attrs.readOnly), boxes[0].value],
        two: ['Use This Version', 'Delete This Version'].map((w) => find(el, w).disabled) });
    """, answers(pdesk))
    assert words(empty["foot"]) == BAR and "Update makes version 1." in empty["state"] and "Next: Script" in empty["state"]
    assert empty["foot"][0][1:] == [True, "Nothing is changed"]
    for foot, menu, _ in (got["clean"], got["dirty"], got["early"]):
        assert words(foot) == BAR and words(menu) == words(empty["more"])
        assert all(title for _, off, title in [*foot, *menu] if off)  # a press that cannot act says why
    assert [off for _, off, _ in got["clean"][0]] == [True, True, True, False]
    assert [off for _, off, _ in got["dirty"][0]] == [False, False, True, False] and got["quiet"] == 0
    assert got["back"][0] == got["clean"][0] and got["back"][1:] == ["Two.\n", "", 0]
    assert "Version 2 is in use. Update changes version 2. No script was written from it yet." in got["clean"][2]
    assert got["clean"][2] == got["dirty"][2]
    assert [off for _, off, _ in got["early"][0]] == [True, True, True, False] and "What you typed waits" in got["early"][2]
    assert got["box"] == [1, True, "The first words.\n"] and got["two"] == [False, False]


def test_update_changes_the_version_in_use_and_says_what_follows(pdesk, page):  # noqa: F811
    write(pdesk, "story", "One.\n")
    code = SET + """
      await show('idea');
      const said = state();
      put('text:story', 'Three.'); put('why:story', 'shorter');
      press('Update Idea', bar); await settle();
      out({ said, sent });
    """
    data = answers(pdesk)
    seen = data["story"]["story"]["versions"][0]["seen"]
    assert page(code, data)["sent"] == [{"op": "text.amend", "scope": "film:f01", "kind": "story", "text": "Three.", "v": "v1", "base": seen, "note": "shorter"}]
    write(pdesk, "script", "# Script\n")
    data = answers(pdesk)
    assert data["story"]["story"]["used"] is True and "used" not in data["story"]["script"]
    got = page(code, data)
    assert "Update changes version 1. The script was written from it: it will show as out of date." in got["said"]
    assert got["sent"] == [{"op": "text.amend", "scope": "film:f01", "kind": "story", "text": "Three.", "v": "v1", "base": seen, "note": "shorter"}]
    write(pdesk, "story", "Two.\n")
    assert "used" not in answers(pdesk)["story"]["story"]  # the script is from the version before


def test_a_note_alone_and_an_emptied_text_are_not_saved_and_a_refusal_keeps_the_words(pdesk, page):  # noqa: F811
    write(pdesk, "story", "One.\n")
    got = page(SET + """
      const { ApiError } = await import('./js/api.js');
      await show('idea');
      put('why:story', 'because');
      const note = [...foot()[0], state()];
      put('text:story', '');
      press('Update Idea', bar); await settle();
      const none = [sent.length, text(el.querySelector('.st-editor'))];
      const was = globalThis.fetch;
      globalThis.fetch = async (url, init) => (String(url).includes('/set') ? { ok: false, status: 400, headers: { get: () => 'application/json' }, json: async () => ({ error: 'Refused so.' }), text: async () => '{"error": "Refused so."}' } : was(url, init));
      put('text:story', 'Mine.');
      press('Update Idea', bar); await settle();
      out({ note, none, said: text(el.querySelector('.st-editor')), box: field('text:story').value, why: field('why:story').value });
    """, answers(pdesk))
    assert got["note"][:3] == ["Update Idea", True, "Change the text first: the reason goes with it."]
    assert "The reason is saved with a change of the text" in got["note"][3] and "Update changes" not in got["note"][3]
    assert got["none"][0] == 0 and "The text is empty." in got["none"][1]
    assert "Refused so." in got["said"] and (got["box"], got["why"]) == ("Mine.", "because")


def test_words_typed_over_one_version_never_replace_another_ones(pdesk, page):  # noqa: F811
    write(pdesk, "story", "One.\n")
    got = page(SET + """
      await show('idea');
      put('text:story', 'Mine.');
      const before = state();
      Object.assign(DATA.story.story, { text: 'Theirs.', current: 'v2', versions: [...DATA.story.story.versions, { v: 'v2', path: 'x', seen: 'abc' }] });
      await view.update(at()); await settle();
      const waits = [foot()[0], field('text:story').value, text(el.querySelector('.st-editor')).includes('Theirs.')];
      press('Keep Mine', el);
      const says = state();
      press('Update Idea', bar); await settle();
      out({ before, waits, says, sent, kept: Object.keys(kept).length });
    """, answers(pdesk))
    assert got["waits"][0][1] is True and "Changed meanwhile: Idea." in got["waits"][0][2] and got["waits"][1:] == ["Mine.", True]
    assert "Update changes version 1" in got["before"]
    assert "Update makes version 3: you typed over version 1, and version 2 stays as it is." in got["says"]
    assert got["sent"] == [{"op": "text.new", "scope": "film:f01", "kind": "story", "text": "Mine.", "parent": "v1"}] and got["kept"] == 0


def test_words_typed_before_the_first_draft_came_are_a_version_of_their_own(pdesk, page):  # noqa: F811
    got = page(SET + """
      await show('idea');
      put('text:story', 'Mine.');
      Object.assign(DATA.story.story, { text: 'Drafted.', current: 'v1', versions: [{ v: 'v1', path: 'x', seen: 'abc' }] });
      await view.update(at()); await settle();
      press('Keep Mine', el);
      const says = state();
      press('Update Idea', bar); await settle();
      Object.assign(DATA.story.story, { text: 'Mine.', current: 'v2', versions: [...DATA.story.story.versions, { v: 'v2', path: 'y', seen: 'def' }] });
      await view.update(at()); await settle();
      put('text:story', 'Mine, longer.');
      const after = state();
      press('Update Idea', bar); await settle();
      out({ says, after, sent });
    """, answers(pdesk))
    assert "Update makes version 2: you typed before there was a version, and version 1 stays as it is." in got["says"]
    assert got["sent"][0] == {"op": "text.new", "scope": "film:f01", "kind": "story", "text": "Mine."}
    assert "Update changes version 2" in got["after"] and (got["sent"][1]["op"], got["sent"][1]["v"]) == ("text.amend", "v2")


def test_a_text_the_next_one_was_written_from_is_changed_in_place_and_the_line_says_what_follows(pdesk, page):  # noqa: F811
    d = pdesk
    write(d, "story", "A mill.\n\n- It rains. [added]\n")
    write(d, "script", "# Script\n")
    data = answers(d)
    v1 = data["story"]["story"]["versions"][0]
    assert v1["v"] == "v1"
    data["story"]["story"]["used"] = True  # the fixture writes both in one second, which does not count
    got = page(SET + """
      await show('idea');
      put('text:story', 'Mine.');
      const said = state();
      press('Update Idea', bar); await settle();
      out({ said, sent });
    """, data)
    assert "Update changes version 1. The script was written from it: it will show as out of date." in got["said"]
    assert [(b["op"], b.get("v"), b.get("base")) for b in got["sent"]] == [("text.amend", "v1", v1["seen"])]
    ok(d, {"op": "text.settle", "scope": "film:f01", "kind": "story", "v": "v1", "base": v1["seen"], "accept": [], "strike": [3]})
    now = answers(d)["story"]["story"]
    assert [x["v"] for x in now["versions"]] == ["v1"] and "It rains" not in now["text"]
    ok(d, {**got["sent"][0], "base": now["versions"][0]["seen"]})
    assert answers(d)["story"]["story"]["text"] == "Mine."


def test_deleting_the_older_versions_leaves_the_protected_ones_and_says_so(pdesk, page):  # noqa: F811
    d = pdesk
    write(d, "story", "One.\n", "Two.\n", "Three.\n")
    keep = lambda v: d.post("/api/projects/beta/review", {"scope": "film:f01", "kind": "story", "v": v, "act": "keep"})  # noqa: E731
    remove = lambda *vs: {"op": "text.remove", "scope": "film:f01", "kind": "story", "v": "older", "expect": list(vs)}  # noqa: E731
    keep("v1")
    code = SET + """
      await show('idea');
      const row = more().find((x) => x[0] === 'Delete Older Versions');
      if (!row[1]) { press('Delete Older Versions', bar); await settle(); }
      const said = text(document.getElementById('note'));
      press('Wipe All Versions', bar); await settle();
      out({ row, said, sent, all: text(document.getElementById('note')) });
    """
    got = page(code, answers(d))
    assert got["sent"][0] == remove("v2") and "Deleted 1 older version of the idea. Version 1 stays: it is protected." in got["said"]
    assert got["sent"][1]["expect"] == ["v1", "v2", "v3"] and "Version 1 went too, though protected." in got["all"]
    assert "changed since" in refused(d, remove("v1", "v2"))
    ok(d, remove("v2"))
    assert [x["v"] for x in answers(d)["story"]["story"]["versions"]] == ["v1", "v3"]
    assert refused(d, remove("v1")) == "Every older version is protected: nothing was removed."
    assert page(code, answers(d))["row"][1:] == [True, "Every older version is protected."]


def test_ask_ai_has_the_words_and_the_reason_and_the_versions_are_used_and_deleted(pdesk, page):  # noqa: F811
    write(pdesk, "story", "One.\n", "Two.\n")
    got = page(SET + """
      await show('idea');
      put('text:story', 'Three.'); put('why:story', 'shorter');
      press('Ask AI', bar); await settle();
      press('Cancel', bar);
      press('Save as New Version', bar);
      const held = sent.length;
      put('text:story', 'Three.');
      press('Save as New Version', bar); await settle();
      const off = ['Use This Version', 'Delete This Version'].map((w) => [find(el, w).disabled, find(el, w).title]);
      await view.update(at('story:v1', 2)); await settle();
      press('Delete This Version', el); await settle();
      await view.update(at('story:v1', 3)); await settle();
      press('Use This Version', el); await settle();
      press('Wipe All Versions', bar); await settle();
      out({ asked, off, held, sent });
    """, answers(pdesk))
    ((key, _, spec),) = got["asked"]
    assert key == "film:f01/story"
    assert [(f["label"], f["value"], f["saved"], f["changed"]) for f in spec["fields"]] == [("Idea, version 2", "Three.", "Two.\n", True), ("Reason", "shorter", "", True)]
    assert got["off"] == [[True, "This version is the one in use."]] * 2 and got["held"] == 0
    new, gone, use, wiped = got["sent"]
    assert (new["op"], new["parent"]) == ("text.new", "v2")
    assert gone == {"op": "text.remove", "scope": "film:f01", "kind": "story", "v": "v1", "expect": ["v1"]}
    assert use["review"] == {"scope": "film:f01", "kind": "story", "v": "v1", "act": "use"}
    assert (wiped["v"], wiped["expect"]) == ("all", ["v1", "v2"])


def test_the_draft_press_and_what_ai_added(pdesk, page):  # noqa: F811
    write(pdesk, "story", "A mill.\n\n- It rains. [added]\n")
    got = page(SET + """
      await show('script');
      const f = foot();
      press('Draft Script', bar);
      await show('idea');
      const card = text(el.querySelector('.asm'));
      put('text:story', 'x');
      const held = find(el, 'Take It Out').disabled;
      press('Cancel', bar);
      press('Take It Out', el); await settle();
      out({ f, drafts, card, held, sent });
    """, answers(pdesk))
    assert words(got["f"]) == ["Update Script", "Cancel", "Draft Script", "Ask AI"] and got["f"][2][1] is False
    assert got["drafts"][0][2]["text"] == "Draft the routine script-from-story for f01."
    assert "AI added 1 line of its own" in got["card"] and "It rains." in got["card"] and got["held"] is True
    assert [(b["op"], b["strike"]) for b in got["sent"]] == [("text.settle", [3])]


def test_a_film_with_scenes_has_its_script_written_from_them(pdesk, page):  # noqa: F811
    code = SET + "await show('script'); const was = [foot(), more()]; if (!DATA.quiet) press('Write Script from Scenes', bar); out({ was, drafts });"
    got = page(code, answers(pdesk))  # beta has scenes and no idea
    assert words(got["was"][0]) == ["Update Script", "Cancel", "Write Script from Scenes", "Ask AI"] and got["was"][0][2][1] is False
    assert [r[1] for r in got["was"][1] if r[0] == "Draft Script"] == [True] and got["drafts"][0][2]["text"] == "Draft the routine script-from-scenes for f01."
    write(pdesk, "story", "A mill.\n")
    got = page(code, answers(pdesk))  # with an idea too, that is what a script is drafted from first
    assert words(got["was"][0])[2] == "Draft Script" and [r[1] for r in got["was"][1] if r[0] == "Write Script from Scenes"] == [False]
    assert got["drafts"][0][2]["text"] == "Draft the routine script-from-scenes for f01."
    data = {**answers(pdesk), "quiet": True}
    data["project"]["scenes"] = []
    (row,) = [r for r in page(code, data)["was"][1] if r[0] == "Write Script from Scenes"]
    assert row[1:] == [True, "The film has no scenes yet. The script is written from them."]
    write(pdesk, "script", "# Script\n")
    foot, menu = page(code, {**answers(pdesk), "quiet": True})["was"]
    assert foot[2][:2] == ["Draft Script", True] and [r[1] for r in menu if r[0] == "Write Script from Scenes"] == [True]


def test_the_song_file_is_attached_and_removed(pdesk, page):  # noqa: F811
    data = answers(pdesk)
    code = SET + """
      await show('idea');
      const first = find(el.querySelector('.st-song'), 'Replace Song') ? 'Replace Song' : 'Attach'; // it reads Replace Song once there is one
      const two = () => [first, 'Remove'].map((w) => [find(el.querySelector('.st-song'), w).disabled, find(el.querySelector('.st-song'), w).title]);
      const was = two();
      press(first, el.querySelector('.st-song')); await settle();
      const over = document.getElementById('overlays');
      press('Attach', over); await settle();
      if (!was[1][0]) { press('Remove', el.querySelector('.st-song')); await settle(); }
      await show('idea', 'song');
      out({ was, first, sent, song: words(foot()) });
      function words(f) { return f.map((x) => x[0]); }
    """
    got = page(code, data)
    assert got["first"] == "Attach" and got["was"][0][0] is False and got["was"][1] == [True, "No song file is attached."]
    assert got["sent"] == [{"song": {"film": "f01", "file": "refs/_inbox/tune.wav"}}] and got["song"] == ["Update Song Brief", "Cancel", "Ask AI"]
    data["story"]["film_song"] = {"label": "Tune", "seconds": 61, "file": None}
    got = page(code, data)
    assert got["first"] == "Replace Song" and got["sent"][1] == {"song": {"film": "f01", "file": ""}}


LINE = """
  await show('script');
  const row = (n) => el.querySelectorAll('.ln-row')[n];
  const acts = (n) => row(n).all.filter((x) => x.tagName === 'BUTTON' && x.classList.contains('btn') && !x.closest('.more')).map((x) => [text(x), x.disabled, x.title]);
  const open = (n) => row(n).querySelector('.ln-open').click();
"""
ACTS = ["Copy Text", "Update Line", "Cancel", "Delete Line", "Attach", "Remove", "Trim", "Put on the Cut", "Send with the Takes"]


def spoken(d) -> tuple[dict, str, str]:
    data = answers(d)
    sc = data["model"]["scenes"][0]
    line = ok(d, {"op": "line.add", "scene": sc["sid"], "who": "narrator", "text": "It was late."})["change"]["item"].split("/")[1]
    data = answers(d)
    data["model"]["scenes"] = data["model"]["scenes"][:1]
    data["project"]["scenes"] = [s for s in data["project"]["scenes"] if s["id"] == sc["sid"]]
    return data, sc["sid"], line


def test_a_line_is_a_record_in_its_place(pdesk, page):  # noqa: F811
    data, sid, line = spoken(pdesk)
    key = f"f:line:{sid}/{line}"
    got = page(SET + LINE + f"""
      const closed = acts(0);
      open(0);
      const clean = acts(0);
      put('{key}:text', 'It was early.'); put('{key}:voice_id', 'vo1'); put('{key}:at', '2,5');
      const dirty = acts(0);
      open(0);
      const shut = text(row(0));
      open(0);
      press('Ask AI', bar); await settle();
      press('Cancel', row(0));
      const back = [field('{key}:text').value, acts(0)];
      put('{key}:text', ''); press('Update Line', row(0)); await settle();
      const quiet = [sent.length, text(row(0))];
      put('{key}:text', 'It was early.'); put('{key}:voice_id', 'vo1'); put('{key}:at', '2,5');
      press('Update Line', row(0)); await settle();
      press('Delete Line', row(0)); await settle();
      out({{ closed, clean, dirty, shut, back, quiet, sent, asked, foot: foot() }});
    """, data)
    assert words(got["closed"]) == ["Copy Text"]
    assert words(got["clean"]) == words(got["dirty"]) == ACTS
    assert [off for _, off, _ in got["clean"]] == [False, True, True, False, False, True, True, True, True]
    assert all(title for _, off, title in got["clean"] if off)
    assert [off for _, off, _ in got["dirty"]][1:3] == [False, False] and "Changed, not saved" in got["shut"]
    assert got["back"][0] == "It was late." and got["back"][1] == got["clean"]
    assert got["quiet"][0] == 0 and "A line needs words." in got["quiet"][1]
    assert got["sent"][0] == {"op": "line.set", "scene": sid, "id": line, "text": "It was early.", "voice_id": "vo1", "at": 2.5}
    assert got["sent"][1] == {"op": "line.remove", "scene": sid, "id": line, "with_audio": True}
    assert any(f["label"].endswith(", Words") and f["value"] == "It was early." and f["changed"] for f in got["asked"][0][2]["fields"])
    assert words(got["foot"]) == ["Update Script", "Cancel", "Write Script from Scenes", "Ask AI"]


def test_a_lines_sound_goes_on_and_off_by_the_same_presses(pdesk, page):  # noqa: F811
    data, sid, line = spoken(pdesk)
    ln = data["model"]["scenes"][0]["lines"][0]
    code = SET + LINE + """
      open(0);
      const was = acts(0).slice(4);
      const over = document.getElementById('overlays');
      press('Attach', row(0));
      const ways = over.all.filter((x) => x.tagName === 'BUTTON').map(text);
      press('Cut It from a Recording', over);
      for (const w of ['Remove', 'Send with the Takes', 'Trim']) if (!find(row(0), w).disabled) { press(w, row(0)); await settle(); }
      out({ was, ways, sent, went });
    """
    ln["recording"] = {"id": "r009", "file": {"url": "/f/a.wav", "exists": True, "path": "audio/a.wav"}, "seconds": 2}
    got = page(code, data)
    assert words(got["was"]) == ACTS[4:] and [off for _, off, _ in got["was"]] == [False, False, False, False, True]
    assert got["ways"][1:] == ["Choose a File", "Cut It from a Recording", "Cancel"]
    assert got["sent"] == [{"op": "line.set", "scene": sid, "id": line, "clip": ""}] and got["went"][1].replace("%3A", ":").endswith("library:r009")
    ln["recording"] = None
    data["model"]["scenes"][0]["audio"] = [{"id": "a1", "at_s": 1, "mute": False, "made_from": {"line": line, "current": True}, "file": {"url": "/f/b.wav", "exists": True, "path": "audio/b.wav"}}]
    got = page(code, copy.deepcopy(data))
    assert [off for _, off, _ in got["was"]] == [False, True, True, True, False]
    assert got["sent"] == [{"op": "line.set", "scene": sid, "id": line, "clip": "audio/b.wav"}]


def test_a_line_is_added_and_one_of_the_script_alone_has_the_same_presses(pdesk, page):  # noqa: F811
    data, sid, _ = spoken(pdesk)
    data["model"]["scenes"][0]["script_lines"] = [{"who": "Mara", "text": "Wait."}]
    got = page(SET + LINE + """
      open(1);
      const script = acts(1);
      const over = document.getElementById('overlays');
      press('Add New Line', el); await settle();
      const say = over.querySelectorAll('textarea')[0];
      const who = over.querySelectorAll('select')[0];
      const dialog = over.all.filter((x) => x.tagName === 'BUTTON').map(text);
      say.value = 'Go.'; press('Add New Line', over); await settle();
      const none = [sent.length, text(over).includes('Choose who speaks it.')];
      who.value = 'narrator'; press('Add New Line', over); await settle();
      out({ script, dialog, none, sent, speak: find(el, 'Speak These Lines').disabled });
    """, data)
    assert words(got["script"]) == ACTS and [off for _, off, _ in got["script"]] == [False, True, True, True, False, True, True, True, True]
    assert got["dialog"][-2:] == ["Cancel", "Add New Line"] and got["none"] == [0, True]
    assert got["sent"] == [{"op": "line.add", "scene": sid, "who": "narrator", "text": "Go."}] and got["speak"] is False


def test_nothing_sends_a_lines_words_while_they_are_changed_and_not_saved(pdesk, page):  # noqa: F811
    data, sid, line = spoken(pdesk)
    data["model"]["scenes"][0]["lines"][0]["recording"] = {"id": "r009", "file": {"url": "/f/a.wav", "exists": True, "path": "audio/a.wav"}, "seconds": 2}
    key = f"line:{sid}/{line}"
    got = page(SET + LINE + f"""
      const names = ['Speak These Lines', 'Copy Text', 'Put on the Cut'];
      const now = () => names.map((w) => {{ const b = el.all.find((x) => x.tagName === 'BUTTON' && text(x) === w); return b && [b.disabled, b.title]; }});
      open(0);
      const clean = now();
      put('f:{key}:text', 'It was early.');
      const dirty = now();
      open(0);
      const shut = now();
      open(0);
      press('Cancel', row(0));
      const back = now();
      kept['film-desk.typed.beta|{key}|note'] = JSON.stringify({{ what: {{ text: 'low', over: '' }}, at: Date.now() }}); // typed before a reload
      open(0); open(0);
      const again = now();
      out({{ clean, dirty, shut, back, again, sent }});
    """, data)
    assert [off for off, _ in got["clean"]] == [False, False, False] and got["back"] == got["clean"]
    for rows in (got["dirty"], [x for x in got["shut"] if x], got["again"]):
        assert all(off and why.startswith("Update Line first, or Cancel. Changed and not saved: Line 1") for off, why in rows), rows
    assert got["sent"] == []


def test_another_row_is_opened_while_a_new_line_is_being_read(pdesk, page):  # noqa: F811
    data, sid, line = spoken(pdesk)
    got = page(SET + LINE + f"""
      press('Add New Line', el); await settle();
      const over = document.getElementById('overlays');
      over.querySelectorAll('textarea')[0].value = 'Go.';
      over.querySelectorAll('select')[0].value = 'narrator';
      const was = globalThis.fetch;
      let go; const gate = new Promise((x) => {{ go = x; }});
      let voices = 0;
      globalThis.fetch = async (url, init) => {{ if (String(url).includes('/voices')) voices += 1; if (String(url).includes('/model')) await gate; return was(url, init); }};
      press('Add New Line', over); await settle();
      if (!row(0).classList.contains('open')) open(0);
      const during = field('f:line:{sid}/{line}:voice_id').tagName;
      go(); await settle();
      out({{ during, after: field('f:line:{sid}/{line}:voice_id').tagName, voices }});
    """, data)
    assert got["during"] == got["after"] == "SELECT" and got["voices"] >= 1


def test_a_line_moved_while_its_form_is_open_is_saved_as_itself(pdesk, page):  # noqa: F811
    data, sid, line = spoken(pdesk)
    first = data["model"]["scenes"][0]["lines"][0]
    data["model"]["scenes"][0]["lines"].append({**first, "id": "l99", "text": "Then it was not."})
    got = page(SET + LINE + f"""
      open(0);
      put('f:line:{sid}/{line}:text', 'It was early.');
      answer = (body) => {{ if (body.pos) DATA.model.scenes[0].lines.reverse(); return {{ change: {{ n: 7 }} }}; }};
      press('Move Later', row(0)); await settle();
      const order = [row(0), row(1)].map((r) => [r.dataset.line, r.classList.contains('open')]);
      const typed = field('f:line:{sid}/{line}:text').value;
      press('Update Line', row(1)); await settle();
      out({{ at: order, typed, sent }});
    """, data)
    assert got["at"] == [["l99", False], [line, True]] and got["typed"] == "It was early."
    assert got["sent"] == [{"op": "line.set", "scene": sid, "id": line, "pos": 2}, {"op": "line.set", "scene": sid, "id": line, "text": "It was early."}]
