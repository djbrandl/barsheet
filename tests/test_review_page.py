"""The dialogs that send something to Gemini, run in node against a stand-in page and a stand-in desk: one press sends what was
listed, a list nobody sends is given back, what the director typed stays, and an idea asked for still comes when the dialog is
closed. Nothing is sent anywhere."""
from __future__ import annotations

from test_find import NODE, page_code

PAGE = r"""
  const real = setTimeout;
  globalThis.setTimeout = (f, ms, ...a) => real(f, Math.min(ms || 0, 15), ...a);
  const wait = (ms) => new Promise((r) => real(r, ms));
  globalThis.Node = class {
    constructor(tag = '', text = '') { Object.assign(this, { tag, text, kids: [], on: {}, dataset: {}, style: {}, attrs: {}, up: null, value: '', disabled: false,
      checked: false, hidden: false, className: '', open: false, type: '' }); }
    get firstChild() { return this.kids[0]; }
    get isConnected() { return this === document.body || !!(this.up && this.up.isConnected); }
    get classList() { const el = this; return { toggle() {}, add() {}, remove() {}, contains: (c) => el.className.split(' ').includes(c) }; }
    get textContent() { return this.text + this.kids.map((x) => x.textContent).join(''); }
    set textContent(t) { this.kids = []; this.text = t; }
    appendChild(x) { x.remove(); x.up = this; this.kids.push(x); return x; }
    removeChild(x) { this.kids = this.kids.filter((k) => k !== x); x.up = null; return x; }
    remove() { if (this.up) this.up.removeChild(this); }
    setAttribute(k, v) { this.attrs[k] = v; } removeAttribute(k) { delete this.attrs[k]; } getAttribute(k) { return this.attrs[k]; }
    addEventListener(n, f) { (this.on[n] ||= []).push(f); } removeEventListener() {}
    contains(x) { return x === this || this.kids.some((k) => k.contains(x)); }
    all() { return [this, ...this.kids.flatMap((k) => k.all())]; }
    querySelector() { return null; } querySelectorAll() { return []; } focus() {}
    closest(s) { return this.className.split(' ').includes(s.slice(1)) ? this : this.up && this.up.closest(s); }
    getBoundingClientRect() { return { right: 0 }; }
  };
  const [body, overlays, toasts] = [new Node('body'), new Node('div'), new Node('div')];
  globalThis.document = { body, activeElement: body, hidden: false, createElement: (t) => new Node(t), createElementNS: (_, t) => new Node(t), createTextNode: (t) => new Node('', t),
    getElementById: (id) => ({ overlays, toasts })[id], addEventListener() {}, removeEventListener() {} };
  body.appendChild(overlays); body.appendChild(toasts);
  const kept = new Map();
  globalThis.localStorage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) };
  const told = []; const show = toasts.appendChild.bind(toasts);
  toasts.appendChild = (x) => { told.push(x.textContent); return show(x); };
  const calls = []; // [method, path after the world, body]
  let desk = {}; // path -> answer, or a function of the body; an Error: {status, error}
  globalThis.fetch = async (path, init) => {
    const at = decodeURIComponent(path.replace('/api/projects/w', '')); const sent = init.body && JSON.parse(init.body);
    if (init.method === 'POST') calls.push([at, sent]);
    let a = desk[at.split('?')[0]]; if (typeof a === 'function') a = a(sent);
    if (a === undefined) a = {};
    return { ok: !a.status, status: a.status || 200, json: async () => a };
  };
  const find = (tag, words) => overlays.all().find((x) => x.tag === tag && (!words || x.textContent === words));
  const press = async (words) => { for (const f of find('button', words).on.click) f({}); await wait(60); };
  const page = () => overlays.textContent;
  const quote = (n) => ({ quote: `q${n}`, key: 'cast:Ana', brief: `the request ${n}`, brief_kind: 'review', files: [{ name: `ana_${n}.png`, size: '2 KB' }], total_size: '2 KB', not_sent: [], time: 'no run yet' });
  const model = { cast: [{ name: 'Ana', about: 'old words', sheet_file: { url: '/a.png' } }], library: [{ id: 'r002', kind: 'video', path: 'refs/dog.mp4' }], films: [], scenes: [] };
  const asked = [];
  location.hash = '#/p/w/f/f01/idea';
  const ctx = { project: 'w', film: 'f01', data: { films: [{ id: 'f01', title: 'The Dog' }] }, refreshAll: async () => {}, discuss: (key, label, o) => asked.push(o.text) };
  const idle = { review: { run: null, busy: null } };
  const going = (key, brief = 'review') => ({ review: { run: { key, brief, state: 'running', started: new Date().toISOString() }, busy: { key } } });
"""


def played(tmp_path, code):
    return page_code(tmp_path, PAGE + code.replace("out(", "((x) => { out(x); real(() => process.exit(0), 20); })("))


@NODE
def test_the_list_says_what_the_gemini_tool_adds_of_its_own(tmp_path):
    got = played(tmp_path, """
  desk = { '/model': model, '/run': idle, '/review/prepare': { ...quote(1), sent_too: ["the Gemini tool's own rules, ~/.gemini/GEMINI.md"] } };
  const { openRun } = await import('./js/runs.js');
  openRun(ctx, { kind: 'review', item: 'cast:Ana', label: "Ana's sheet" });
  await wait(120);
  out(page());""")
    assert "the Gemini tool's own rules, ~/.gemini/GEMINI.md" in got


@NODE
def test_a_review_opens_with_its_list_and_one_press_sends_it(tmp_path):
    got = played(tmp_path, """
  let n = 0; let st = idle;
  desk = { '/model': model, '/run': () => st, '/review/prepare': () => quote(++n), '/review/start': () => { st = going('cast:Ana'); return { run: st.review.run }; } };
  const { openRun } = await import('./js/runs.js');
  openRun(ctx, { kind: 'review', item: 'cast:Ana', label: "Ana's sheet" });
  await wait(120);
  const listed = [page(), calls.map((c) => c[0])];
  await press('Send to Google');
  out([listed, calls.slice(1), page()]);""")
    (text, before), sent, after = got
    assert "ana_1.png, 2 KB" in text and "the request 1" in text and before == ["/review/prepare"]  # listed, nothing sent
    assert sent == [["/review/start", {"quote": "q1"}]] and "Gemini is at it" in after


@NODE
def test_a_list_that_ran_out_is_shown_again_and_waits_for_its_own_press(tmp_path):
    listed, first, second, closed = played(tmp_path, """
  let n = 0;
  desk = { '/model': model, '/run': idle, '/review/prepare': () => quote(++n), '/review/start': (b) => (b.quote === 'q1' ? { status: 410, error: 'gone' } : { run: {} }) };
  const { openRun } = await import('./js/runs.js');
  openRun(ctx, { kind: 'review', item: 'cast:Ana' });
  await wait(120);
  const listed = page();
  await press('Send to Google');
  const first = [page(), calls.map((c) => c[0])];
  calls.length = 0;
  await press('Close');
  out([listed, first, calls, page()]);""")
    assert "ana_1.png" in listed and "ana_2.png" in first[0] and "Nothing was sent" in first[0]
    assert first[1] == ["/review/prepare", "/review/start", "/review/prepare"]
    assert second == [["/review/cancel", {"quote": "q2"}]] and closed == ""  # nobody sent it: its place is free again


@NODE
def test_a_look_that_fails_keeps_what_was_typed_and_a_save_offers_undo(tmp_path):
    typed, shown, closed, long, saves, told = played(tmp_path, """
  const rep = { id: 'R1', by: 'gemini', brief: 'describe', verified: true, stale: false, words: 'A woman in a red coat.' };
  desk = { '/model': model, '/reviews': { reports: [rep] }, '/run': idle, '/set': { change: { n: 7 } },
    '/activity/preview': { refused: null, seen: 's' } };
  const { openDescribe } = await import('./js/describe.js');
  await openDescribe(ctx, 'cast', 'Ana');
  const box = () => find('textarea');
  box().value = 'My own words.';
  desk['/reviews'] = { status: 500, error: 'The desk could not read that.' };
  await wait(80);
  const typed = [box().value, page()];
  desk['/reviews'] = { reports: [rep] };
  await wait(80);
  const shown = [box().value, page()];
  box().value = 'x'.repeat(3012); for (const f of box().on.input) f();
  const long = [page(), find('button', 'Use These Words').disabled];
  box().value = 'My own words.'; for (const f of box().on.input) f();
  await press('Use These Words');
  const closed = page();
  out([typed, shown, closed, long, calls, told]);""")
    assert typed[0] == shown[0] == "My own words." and "The desk could not read that." in typed[1] and "The desk could not read that." not in shown[1]
    assert "They replace the words it has now. Undo puts those back." in shown[1]
    assert "Too long to save: take out 12 characters." in long[0] and long[1] is True
    assert saves == [["/set", {"op": "cast.set", "name": "Ana", "about": "My own words."}]] and closed == ""
    assert told == ["Ana: the description is saved. Undo"]


UNDO = """
  const rep = { id: 'R1', by: 'gemini', brief: 'describe', verified: true, stale: false, words: 'A woman in a red coat.' };
  const holding = (t) => ({ ...model, cast: [{ ...model.cast[0], about: t }] });
  desk = { '/model': model, '/reviews': { reports: [rep] }, '/run': idle, '/set': (b) => (b.op === 'cast.set' ? { change: { n: 41 } } : {}),
    '/activity': { changes: [{ n: 42, stays: null }] }, '/activity/preview': { refused: null, seen: 9 } }; // 42: a turn's save, just after
  const { openDescribe } = await import('./js/describe.js');
  await openDescribe(ctx, 'cast', 'Ana');
  let undo; const shows = toasts.appendChild; // its toast is gone at once here
  toasts.appendChild = (x) => { undo ||= x.all().find((b) => b.tag === 'button'); return shows(x); };
  await press('Use These Words');
  desk['/model'] = holding(SINCE);
  for (const f of undo.on.click) f({});
  await wait(60);
  out([calls.slice(1), told.slice(1)]);"""


@NODE
def test_undo_puts_back_the_saves_own_change_and_never_goes_over_words_written_since(tmp_path):
    sent, told = played(tmp_path, UNDO.replace("SINCE", "'A woman in  a red coat. '"))
    assert sent == [["/set", {"op": "change.revert", "n": 41, "seen": 9}]] and told == ["Ana: the description is as it was before."]
    (tmp_path / "2").mkdir()
    sent, told = played(tmp_path / "2", UNDO.replace("SINCE", "'mine since'"))
    assert sent == [] and len(told) == 1 and "was changed again since, so it stays as it is now" in told[0]


CLIP = """
  let st = idle; let reports = [];
  desk = { '/model': model, '/run': () => st, '/review/prepare': () => ({ ...quote(1), key: 'library:r002' }), '/reviews': () => ({ reports }),
    '/review/start': () => { st = going('library:r002', 'arc'); return { run: st.review.run }; } };
  const { openClipIdea, clipLine } = await import('./js/clipidea.js');
  await openClipIdea(ctx, 'r002');
  await wait(120);
  if (!TICKED) overlays.all().find((x) => x.type === 'checkbox').checked = false;
  await press('Send to Google');
  await press('Close');
  const quiet = [...asked];
  reports = READ ? [{ id: 'R1', by: 'gemini', brief: 'arc', verified: true, stale: false }] : [];
  st = { review: { run: { key: 'library:r002', brief: 'arc', state: READ ? 'done' : 'failed', outcome: 'Gemini gave no report.' }, busy: null } };
  await wait(200);
  overlays.appendChild(clipLine(ctx, [])); await wait(120);
  const line = page();
  if (READ && !TICKED) await press('Write the Idea');
  out([quiet, line, asked, told]);"""
ASKED = 'Write a new idea for The Dog (f01) from the clip r002, the way Gemini read it.'


@NODE
def test_an_idea_asked_for_comes_when_the_dialog_was_closed(tmp_path):
    quiet, line, asked, told = played(tmp_path, CLIP.replace("TICKED", "true").replace("READ", "true"))
    assert quiet == [] and asked == [ASKED] and "An idea was asked for" in line and any("Claude now writes the idea of The Dog" in x for x in told)


@NODE
def test_an_idea_not_asked_for_is_offered_and_a_read_that_failed_is_said(tmp_path):
    quiet, line, asked, told = played(tmp_path, CLIP.replace("TICKED", "false").replace("READ", "true"))
    assert quiet == [] and "No idea is written from it yet" in line and asked == [ASKED]  # by the page's own press
    (tmp_path / "2").mkdir()
    quiet, line, asked, told = played(tmp_path / "2", CLIP.replace("TICKED", "true").replace("READ", "false"))
    assert asked == [] and "No idea was written from the clip r002. Gemini gave no report." in line


OPENED = CLIP.split("  if (!TICKED)")[0]  # the dialog is open on the clip, its list made
BOX = "overlays.all().find((x) => x.type === 'checkbox')"
READ = "reports = [{ id: 'R1', by: 'gemini', brief: 'arc', verified: true, stale: false }];"


@NODE
def test_the_box_of_a_dialog_opened_again_decides(tmp_path):
    kept, asked, line = played(tmp_path, OPENED + f"""
  await press('Send to Google'); await press('Close');
  await openClipIdea(ctx, 'r002'); await wait(60);
  const boxes = [{BOX}.checked];
  {BOX}.checked = false; for (const f of {BOX}.on.change || []) f();
  await press('Close'); await openClipIdea(ctx, 'r002'); await wait(60);
  boxes.push({BOX}.checked);
  {READ} st = idle;
  await wait(200);
  const n = [...asked]; await press('Close');
  overlays.appendChild(clipLine(ctx, [])); await wait(120);
  out([boxes, n, page()]);""")
    assert kept == [True, False] and asked == [] and "No idea is written from it yet" in line


@NODE
def test_an_ordinary_review_of_the_clip_is_not_taken_for_the_story_read(tmp_path):
    first, listed, sent = played(tmp_path, OPENED.replace("await openClipIdea", "st = going('library:r002'); await openClipIdea") + """
  const first = [page(), calls.length];
  st = idle; await wait(120);
  const listed = page();
  await press('Send to Google');
  out([first, listed, calls.map((c) => c[0])]);""")
    assert "one at a time" in first[0] and "Gemini is at it" not in first[0] and first[1] == 0
    assert "ana_1.png" in listed and sent == ["/review/prepare", "/review/start"]


@NODE
def test_claude_was_asked_only_when_the_message_went(tmp_path):
    got = []
    for i, went in enumerate(("true", "false")):
        (at := tmp_path / str(i)).mkdir()
        got.append(played(at, OPENED + f"""
  ctx.discuss = () => {went};
  await press('Send to Google'); await press('Close'); {READ} st = idle; await wait(200);
  overlays.appendChild(clipLine(ctx, [])); await wait(120);
  out([page(), told]);"""))
    (line, told), (left, said) = got
    assert "An idea was asked for" in line and "Claude now writes" in told[0]
    assert "An idea was asked for" not in left and "No idea is written from it yet" in left and "it waits in the conversation's box" in said[0]


@NODE
def test_an_open_dialog_does_not_ask_again_for_what_another_tab_asked(tmp_path):
    assert played(tmp_path, OPENED + f"""
  await press('Send to Google');
  const at = new Date(Date.now() + 5).toISOString();
  localStorage.setItem('barsheet.clip.w/f01', JSON.stringify({{ id: 'r002', at, asked: at }}));
  {READ} st = idle; await wait(200);
  out([asked, page().includes('Gemini read it as a story')]);""") == [[], True]


@NODE
def test_a_fact_of_sound_says_that_gemini_hears_roughly(tmp_path):
    sound, cast = played(tmp_path, """
  const { factRows } = await import('./js/facts.js');
  out(['sound', 'cast'].map((kind) => factRows([{ id: 'F1', kind, t: 1, item: 'shot:s1', state: 'open', text: 'A voice says hello.' }]).textContent));""")
    assert "Gemini hears roughly: the time can be off, and words may not be what was said." in sound and "roughly" not in cast
LAYOUT = """
  const still = (n, w) => ({ name: `${n}_${w}.jpg`, url: `/${n}_${w}.jpg` });
  const shot = (n, sure, said) => ({ n, from: n - 1, to: n, words: 'slow push in', sure, said });
  const got = (read) => ({ clip: 'r002', length: 5, bounds: [0, 1, 2], found: [1], most: 8, stills: [1, 2].map((n) => [still(n, 'first'), still(n, 'last')]),
    shots: [{ id: 'sh005', length: 2 }, { id: 'sh010', length: 3 }], cast: ['Ana'], why: '', onto: {}, read });
  const read = { id: 'R1', date: null, same: true, things: 3, places: 1, left: [], figures: [{ id: 'a', name: 'Woman in red' }, { id: 'b', name: 'Ana' }], shots: [shot(1, 'sure', 'Measured: within about 0.3 m.'), shot(2, 'guess', 'Hardly more than a guess: within about 2.0 m.')] };
  const { openClipLayout, timesIn } = await import('./js/cliplayout.js');
  const done = []; const say = (words) => page().includes(words);
  desk = { '/model': model, '/run': idle, '/review/prepare': { ...quote(1), brief_kind: 'layout' },
    '/blockout3d/clip': (b) => (b.cuts && b.cuts[0] > 1 ? { status: 400, error: 'The times go up.' } : got(READ ? read : null)),
    '/blockout3d/layout': { ok: true, laid: { clip: 'r002', date: null, scene3d: { scene: 's01', reply: 'c1', rows: [], undone: false } }, cameras: [{ n: 1, shot: 'sh010', sure: 'guess', said: '' }] } };
  const openIt = openClipLayout; await openIt(ctx, { scene: 's01', laid: LAID, onDone: (r) => done.push(!!r) });
  await wait(120);
"""


@NODE
def test_a_clip_is_read_by_a_press_and_wrong_times_stay_to_be_mended(tmp_path):
    sent, words, kept, asked, times = played(tmp_path, LAYOUT.replace("READ", "false").replace("LAID", "{ clip: 'r002', date: null, scene3d: null }") + """
  const box = overlays.all().find((x) => x.tag === 'input' && x.type === 'text');
  const before = calls.map((c) => c[0]); const off = find('button', 'Lay Out').disabled; const words = page();
  box.value = '3, 1'; await press('Use These Times');
  const left = [overlays.all().find((x) => x.tag === 'input' && x.type === 'text').value, say('The times go up.'), off];
  await press('Have Claude Read the Stills');
  out([before, words, left, asked, [timesIn('0, 2.4 5'), timesIn('0, x'), timesIn('')]]);""")
    assert set(sent) == {"/blockout3d/clip", "/review/prepare"}  # nothing starts or goes to Google by itself
    assert "Gemini reads the clip as a rough 3D set" in words and "Shot 2: 1 to 2 s" in words and "What goes where" in words
    assert kept == ["3, 1", True, True]
    assert asked == ["Lay this 3D scene out from the clip r002: read its stills with the scene3d tool, clip r002."] and times == [[0, 2.4, 5], None, None]


@NODE
def test_what_was_read_goes_where_the_director_says_with_an_undo(tmp_path):
    words, sent, done, told, note = played(tmp_path, LAYOUT.replace("READ", "true").replace("LAID", "{ clip: 'r002', date: null, scene3d: null }") + """
  const noted = []; const note = new Node('div'); body.appendChild(note); const by = document.getElementById; document.getElementById = (id) => (id === 'note' ? note : by(id));
  const pick = (label, value) => { const el = overlays.all().find((x) => x.tag === 'select' && x.attrs['aria-label'] === label); el.value = value; for (const f of el.on.change) f({}); };
  const words = page();
  pick('Where shot 1 of the clip goes', 'sh010'); pick('Who Ana is', 'Ana'); pick('Who Woman in red is', 'Ana');
  await press('Lay Out');
  const said = note.textContent;
  for (const f of note.all().find((x) => x.tag === 'button' && x.textContent === 'Undo').on.click) f({}); await wait(60);
  out([words, calls.filter((c) => /layout|undo/.test(c[0])), done, told, said]);""")
    assert "Its camera: hardly more than a guess, within about 2.0 m." in words and "Send to Google" not in words
    assert sent == [["/blockout3d/layout", {"scene": "s01", "clip": "r002", "report": "R1", "onto": {"1": "sh010", "2": ""}, "who": {"a": "Ana", "b": ""}}],
                    ["/blockout3d/undo", {"scene": "s01", "reply": "c1"}]]
    assert done == [True, False] and "Laid out from r002." in note and "sh010" in note and "not sure" in note and told == ["Undone"]
