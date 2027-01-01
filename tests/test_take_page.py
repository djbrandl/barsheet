"""The bar of a take on Shoot (desk/static/js/views/shoot.js barFor): five presses that never move or change their words, each
off with its reason where it cannot act; and the archived takes of a scene (sceneview.js)."""
from __future__ import annotations

from test_film_desk import beta, desk  # noqa: F401  (fixtures)
from test_find import NODE, REPO  # noqa: F401
from test_pictures_page import page  # noqa: F401  (a fixture)
from test_scene_view import job, laid

pytestmark = NODE

BAR = """
  const { barFor } = await import('./js/views/shoot.js');
  const { act } = await import('./js/icons.js');
  const READY = { gen: { off: '', state: 'On this PC, free.', go() {} }, fin: { off: '', onClick() {} } };
  const FIVE = ['update_take', 'cancel', 'generate', 'queue_take', 'mark_final', 'aside'].map((k) => act(k).words);
  const bar = (x) => { const b = barFor({ ...READY, ...x }); return { state: b.state, words: b.buttons.map((y) => y.label.words), off: b.buttons.map((y) => y.disabled), why: b.buttons.map((y) => y.title), more: b.more.map((y) => y[0]), main: b.buttons.map((y) => !!y.main) }; };
"""


def test_a_version_says_the_settings_it_recorded_and_no_others(page):
    got = page("""
      const { sentSettings } = await import('./js/views/take.js');
      out({ h3: sentSettings({ h3_loras: [{ lora: 'a/grain.safetensors', strength: 0.6 }], h3_final: false, h3_size: '1344x768', steps: 8 }),
        paid: sentSettings({ sound: false, aspect: '16:9', quality: '720p draft' }), none: sentSettings(undefined) });
    """)
    assert got["h3"] == [["h3_size", "1344 x 768"], ["h3_final", "Draft, quicker"], ["steps", "8"], ["h3_loras", "grain, 0.6"]]
    assert got["paid"] == [["quality", "720p draft"], ["aspect", "16:9"], ["sound", "Silent"]] and got["none"] == []


def test_the_presses_stay_the_same_whatever_the_state(page):
    got = page(BAR + """
      out({ FIVE, all: [bar({}), bar({ dirty: true }), bar({ busy: true }), bar({ gen: { off: 'x', state: 'x' } }), bar({ gen: { off: 'y', going: true, state: 'y' } }),
        bar({ fin: { off: 'z' } }), bar({ asks: 'Version 2: to review.' })] });
    """)
    assert all(b["words"] == got["FIVE"] and b["main"] == [False, False, True, False, False, False] for b in got["all"])
    assert all(why for b in got["all"] for off, why in zip(b["off"], b["why"]) if off)  # one that is off says why


def test_what_is_not_saved_is_saved_or_taken_back_before_a_video_is_made(page):
    got = page(BAR + "out({ clean: bar({}), dirty: bar({ dirty: true }), going: bar({ dirty: true, gen: { off: 'One is being made now.', going: true, state: 'Being made.' } }) });")
    assert got["clean"]["off"] == [True, True, False, False, False, False]
    assert got["dirty"]["off"] == [False, False, True, True, False, False] and got["dirty"]["why"][2] == got["dirty"]["why"][3] == "Update Take first, or Cancel."
    assert got["going"]["off"][2] and got["going"]["state"] == "Being made."


def test_the_state_line_says_what_waits_unless_something_is_to_be_looked_at_first(page):
    got = page(BAR + """
      const asks = 'Version 2: to review.';
      out([bar({ asks }).state, bar({ asks, gen: { off: '', look: true, state: 'It goes over the budget.' } }).state, bar({}).state]);
    """)
    assert got == ["Version 2: to review.", "It goes over the budget.", "On this PC, free."]


def test_more_keeps_one_order_and_leaves_out_what_does_not_apply(page):
    got = page(BAR + """
      const x = (...keys) => Object.fromEntries(keys.map((k) => [k, [k, () => {}]]));
      out(bar({ own: { ...x('history', 'remove', 'archive', 'copy', 'workflow', 'own', 'queue', 'review', 'write'), rehearse: null, comfy: null }, ver: { ...x('wrong', 'compare'), back: null } }).more);
    """)
    assert got == ["write", "review", "queue", "own", "workflow", "compare", "wrong", "copy", "archive", "remove", "history"]


def test_archived_takes_are_counted_and_stand_on_the_row_only_when_they_are_asked_for():
    jobs = [job("j1", "sh010", archived=True), job("j2", "sh020")]
    ids = lambda got: [x["job"]["id"] for lane in got["lanes"] for x in lane]  # noqa: E731
    shut, shown = laid(jobs), laid(jobs, archived=True)
    assert ids(shut) == ["j2"] and shut["archived"] == 1
    assert sorted(ids(shown)) == ["j1", "j2"]
    assert "sh010" in [s["short"] for x in shut["holes"] for s in x["shots"]]  # an archived take films nothing


def test_the_desks_own_messages_are_known_again_in_todays_words_and_in_those_of_older_conversations(page):
    got = page("""
      const { fillMessage, rehearseMessage } = await import('./js/bar.js');
      const { askedFor, writesPrompt } = await import('./js/work.js');
      const { setNames } = await import('./js/names.js');
      setNames({ 'job:j1': 'Take 1', 'job:j2': 'Take 2', 'take:j1/3': 'Version 3 of Take 1' });
      const now = [fillMessage('j1', 'h3'), rehearseMessage('j1', 'j2'), 'I watched version 3 of take j1, the H3 rehearsal of take j2. Slower.\\n\\nThen write a new version of the prompt of take j1 from its brief.'];
      const old = ['Write a new version of the prompt of job j1, by its guide.\\nIt has no prompt in use: write it. Then choose the H3 settings that suit.', 'Write a new version of the prompt of job j1, by its guide.',
        'I watched take 3 of job j1, the H3 rehearsal of job j2. Slower.\\n\\nThen write a new version of the prompt of job j1 from its brief.'];
      out({ now, said: now.map((m) => askedFor(m)), was: old.map((m) => askedFor(m)), writes: [...now, ...old].map((m) => [writesPrompt(m, { id: 'j1', scene: 's01' }), writesPrompt(m, { id: 'j2', scene: 's01' })]) });
    """)
    assert got["said"] == got["was"] and all(got["said"]) and got["said"][2][0].endswith("Slower.")
    assert got["writes"] == [[True, False]] * 6
    assert not any(" job " in m.replace("fp job set", "").lower() for m in got["now"])


# ---- the page itself, on a scratch desk's answers: two takes, j_b with a prompt and versions, j_h with none
SHOOT = r"""
  for (const id of ['toasts', 'overlays']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
  Object.assign(Object.getPrototypeOf(document.createElement('video')), { pause() {}, load() {}, async play() {} }); // the stand-in page plays nothing
  const kept = new Map();
  globalThis.localStorage = { getItem: (k) => (kept.has(k) ? kept.get(k) : null), setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) };
  const view = (await import('./js/views/shoot.js')).default;
  const { setNames } = await import('./js/names.js');
  const { act } = await import('./js/icons.js');
  setNames(DATA.project.names);
  const el = document.createElement('div');
  document.body.appendChild(el);
  const jobs = DATA.takes.jobs;
  const job = (id) => jobs.find((j) => j.id === id);
  const words = { v1: 'The first prompt.', v2: 'Written by the chat.', h1: 'The other prompt.' };
  const prompt = (v) => ({ v, mark: '', file: { name: 'p.txt', kind: 'text', exists: true, bytes: words[v].length, text_url: `/words/${v}` }, versions: [{ v }] });
  Object.assign(job('j_b'), { prompt: prompt('v1'), cap: { usd: 20 } });
  const sent = [];
  const other = []; // what else was asked of the server that is no read
  const run = { runner: 'test', run: null, busy: null, unfinished: [], unanswered: [] };
  let answer = () => ({ change: { n: 7, item: 'job:j_b' }, names: DATA.project.names });
  let facts = { mark: 'm', gate: { ok: true }, usd: 3, usd_source: 'rates', route: 'fal-seedance', notices: [], seconds: 8 };
  const routes = [['/set', (b) => { sent.push(b); return answer(b); }], ['/words/', (b, url) => ({ text: words[url.split('/').pop()] })],
    ['/run/check', () => facts], ['/check-facts', () => facts], ['/takes/verdict', (b) => { other.push(['verdict', b]); return { ok: true, notices: [], change: 41 }; }],
    ['/run/', (b, url) => { other.push([url.split('/run/').pop(), b]); return { ok: true, quote: { id: 'q', job: b.job, usd: 3, expires_s: 60, take: 5 } }; }],
    ['/run', () => run], ['/model', () => DATA.model], ['/takes', () => ({ ...DATA.takes, jobs: jobs.map((j) => ({ ...j })) })], ['/reviews', () => ({ reports: [], flags: [] })],
    ['/queue', () => ({ rows: [] })], ['/', () => ({})]];
  serve(routes);
  const asked = [];
  let now = [], rev = 1;
  const at = (...params) => ({ project: 'beta', film: 'f01', params: now = params, item: params.join('/'), data: { ...DATA.project, rev }, refreshAll: async () => { rev += 1; await view.update(at(...now)); }, refreshProject: async () => ({ ...DATA.project, rev: ++rev }),
    refreshProjects: async () => {}, navigate(to) { asked.push(['go', to]); }, askAi(...x) { asked.push(x); }, discuss(...x) { asked.push(['discuss', ...x]); }, setFocus() {}, builds: () => false, writesPrompt: () => false });
  const go = async (...params) => { rev += 1; location.hash = `#/p/beta/f/f01/shoot/${params.join('/')}`; const wait = view.update(at(...params)); await wait; await settle(); };
  const open = async (...params) => { location.hash = `#/p/beta/f/f01/shoot/${params.join('/')}`; await view.mount(el, at(...params)); await settle(); };
  const bar = document.getElementById('bar');
  const press = (key) => bar.all.find((x) => x.dataset.key === `bar:${key}`);
  const field = (key) => el.all.find((x) => x.dataset.key === key);
  const put = (key, v) => { const f = field(key); f.value = v; f.fire(f.tagName === 'SELECT' ? 'change' : 'input'); };
  const link = (where, said) => where.all.find((x) => x.tagName === 'BUTTON' && text(x) === said);
  const over = () => document.getElementById('overlays');
  const note = () => text(document.getElementById('note'));
  const NAME = 'f:job:j_b:name', BOX = 'prompt:j_b';
  /** The next save waits until it is let go. */
  const slow = () => { const was = globalThis.fetch; let free; const gate = new Promise((ok) => { free = ok; }); globalThis.fetch = async (url, init) => { if (init && init.method === 'POST') await gate; return was(url, init); }; return () => { globalThis.fetch = was; free(); }; };
"""


def takes(d) -> dict:
    get = lambda rest: d.get(f"/api/projects/beta{rest}")[1]  # noqa: E731
    return {"project": get(""), "model": get("/model?film=f01"), "takes": get("/takes?film=f01")}


def test_a_save_goes_to_the_take_it_was_pressed_on(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      await open('j_b');
      put(NAME, 'The car'); put(BOX, 'Mine for the first take.');
      const free = slow();
      press('update').click();
      await settle(3);
      await go('j_h');
      free();
      await settle();
      out({ sent, dirty: press('update').disabled });
    """, takes(desk))
    assert [(x["op"], x.get("id") or x.get("scope")) for x in got["sent"]] == [("job.set", "j_b"), ("text.new", "j_b")]
    assert got["sent"][1]["text"] == "Mine for the first take." and got["dirty"]


def test_a_new_model_and_the_words_for_the_old_one_are_saved_once_the_words_first(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      await open('j_b');
      put(BOX, 'Mine.'); put('f:job:j_b:target', 'h3');
      const free = slow();
      press('update').click();
      await settle(3);
      const busy = press('update').disabled;
      field(BOX).fire('keydown', { key: 's', ctrlKey: true });
      await go('j_h');
      free();
      await settle();
      out({ busy, sent });
    """, takes(desk))
    assert got["busy"] and [x["op"] for x in got["sent"]] == ["text.new", "job.set"] and got["sent"][1]["target"] == "h3"


def test_the_bar_never_holds_the_presses_of_another_take(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      await open('j_b');
      const menu = () => bar.querySelector('details.more');
      const reads = () => { menu().open = true; menu().all.find((x) => x.tagName === 'BUTTON').focus(); };
      reads();
      const first = menu();
      put(NAME, 'The car');
      await settle();
      const same = [menu() === first, press('update').disabled];
      first.closest = () => null; first.open = false; first.fire('toggle');
      const closed = press('update').disabled;
      reads();
      const second = menu();
      await go('j_h');
      const moved = [menu() === second, menu().open];
      link(menu(), act('archive_take').words).click();
      await settle();
      out({ same, closed, moved, sent });
    """, takes(desk))
    assert got["same"] == [True, True] and got["closed"] is False  # held back while it is read, drawn when it closes
    assert got["moved"] == [False, False] and [x["id"] for x in got["sent"]] == ["j_h"]


def test_a_prompt_written_meanwhile_is_never_written_over_unasked(desk, beta, page):  # noqa: F811
    code = SHOOT + """
      await open('j_b');
      put(BOX, 'Mine.'); put(NAME, 'The car');
      job('j_b').prompt = prompt('v2');
      await go('j_b');
      const said = text(el);
      const state = text(bar.querySelector('.bar-state'));
      press('update').click();
      await settle();
      const first = sent.splice(0).map((x) => x.op);
      const only = press('update').disabled;
      link(el, CHOICE).click();
      await settle();
      const box = field(BOX).value;
      press('update').click();
      await settle();
      out({ said, state, first, only, box, then: sent });
    """
    got = page(code.replace("CHOICE", "'Keep Mine'"), takes(desk))
    assert "This was changed while you were typing: yours is shown, the saved one is “Written by the chat.”" in got["said"]
    assert got["state"].startswith("Changed meanwhile: Prompt.") and got["first"] == ["job.set"] and got["only"]
    assert got["box"] == "Mine." and [x["text"] for x in got["then"]] == ["Mine."]
    got = page(code.replace("CHOICE", "'Take the Saved One'"), takes(desk))
    assert got["box"] == "Written by the chat." and got["then"] == []


def test_ask_ai_takes_the_prompt_along_as_it_stands_in_the_box(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      await open('j_b');
      put(BOX, 'Mine.');
      link(bar, act('ask_ai').words).click();
      out(asked[0][2].fields.filter((x) => x.key === 'prompt'));
    """, takes(desk))
    assert got == [{"key": "prompt", "label": "Prompt", "value": "Mine.", "saved": "The first prompt.", "changed": True}]


PAID = SHOOT + """
  const priced = () => other.map((x) => x[0]);
  const dialog = () => link(over(), act('generate').words);
"""


def test_no_paid_video_starts_while_the_form_is_not_saved(desk, beta, page):  # noqa: F811
    got = page(PAID + """
      run.unanswered = [{ job: 'j_b', take: 5, said: 'No answer came.', request_id: '' }];
      await open('j_b');
      const again = () => el.all.find((x) => x.tagName === 'BUTTON' && text(x).startsWith('It Was Not Made'));
      const clean = [text(again()), again().disabled];
      put(BOX, 'Mine.');
      const dirty = [again().disabled, again().title, press('generate').disabled, press('generate').title];
      press('cancel').click();
      again().click();
      put(BOX, 'Mine.'); // the confirm is open
      dialog().click();
      await settle();
      out({ clean, dirty, asked: priced(), note: note() });
    """, takes(desk))
    assert got["clean"][0] == "It Was Not Made: Generate Again for $3.00" and got["clean"][1] is False
    assert got["dirty"] == [True, "Update Take first, or Cancel."] * 2
    assert got["asked"] == [] and got["note"].startswith("Nothing was started. Update Take first, or Cancel.")


def test_a_form_changed_while_the_price_is_asked_for_stops_the_start(desk, beta, page):  # noqa: F811
    got = page(PAID + """
      await open('j_b');
      press('generate').click();
      const free = slow();
      dialog().click();
      await settle(3);
      put(BOX, 'Mine.');
      free();
      await settle();
      const stopped = [priced(), text(el).includes('Nothing was started. Update Take first, or Cancel.')];
      press('cancel').click();
      press('generate').click(); dialog().click();
      await settle();
      const went = priced();
      facts = { ...facts, usd: null };
      out({ stopped, went });
    """, takes(desk))
    assert got["stopped"] == [["prepare"], True] and got["went"] == ["prepare", "start"]


def test_a_take_with_no_price_on_file_asks_nothing_over_a_form_that_changed(desk, beta, page):  # noqa: F811
    got = page(PAID + """
      facts = { ...facts, usd: null };
      await open('j_b');
      const free = slow();
      press('generate').click();
      await settle(3);
      put(BOX, 'Mine.');
      free();
      await settle();
      out({ asked: priced(), dialog: Boolean(dialog()) });
    """, takes(desk))
    assert got == {"asked": ["prepare"], "dialog": False}


def test_a_render_started_from_a_dialog_waits_for_the_form_of_its_take(desk, beta, page):  # noqa: F811
    got = page(PAID + """
      const { openRun } = await import('./js/runs.js');
      const quote = { mark: 'q', kind: 'local', job: 'j_b', item: 'j_b', changed: [], notices: [], problems: [], sends: { prompt: {}, files: [], refs: [] } };
      serve([['/local/prepare', () => quote], ...routes]);
      await open('j_b');
      put(BOX, 'Mine.');
      await go('j_h');
      const start = async () => { openRun(at('j_h'), { kind: 'local', item: 'j_b' }); await settle(); const b = over().all.find((x) => x.dataset.rn === 'start'); return b && [b.disabled, b.title]; };
      const off = await start();
      out({ off });
    """, takes(desk))
    assert got["off"] == [True, "Update Take first, or Cancel."]


def test_back_to_draft_and_a_verdict_are_undone_by_their_own_number(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      const undone = [];
      serve([['/activity/preview', (b, url) => { undone.push(url.split('?')[1]); return { refused: ['no'] }; }], ...routes]);
      await open('j_b', 2);
      const back = async () => { const b = link(document.getElementById('note'), act('undo').words); if (b) b.click(); await settle(); return Boolean(b); };
      link(bar, act('back_to_draft').words).click();
      await settle();
      const draft = await back();
      answer = () => ({ change: null });
      link(bar, act('back_to_draft').words).click();
      await settle();
      const none = await back();
      await go('j_b', 1);
      press('final').click();
      await settle();
      out({ draft, none, final: await back(), undone, menu: el.all.filter((x) => x.tagName === 'BUTTON').map(text).filter((x) => x.startsWith('Remove This')) });
    """, takes(desk))
    assert got["draft"] and got["final"] and not got["none"]
    assert got["undone"] == ["n=7", "n=41"]
    assert got["menu"] == ["Remove This Version"]


def test_a_deleted_take_says_so_with_its_undo_after_the_page_has_moved(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      const { leaveNote } = await import('./js/bar.js');
      await open('j_b');
      link(bar, act('delete_take').words).click();
      await settle();
      leaveNote(); // what main.js does when the address changed
      out({ sent, went: asked.at(-1)[0], note: note(), undo: Boolean(link(document.getElementById('note'), act('undo').words)) });
    """, takes(desk))
    assert got["sent"] == [{"op": "job.remove", "scene": "s01", "id": "j_b"}] and got["went"] == "go"
    assert got["note"].startswith("Removed:") and got["undo"]


def test_a_prompt_that_is_refused_after_the_name_was_saved_says_both(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      await open('j_b');
      put(NAME, 'The car'); put(BOX, 'Mine.');
      const was = globalThis.fetch;
      globalThis.fetch = async (url, init) => (init && init.body && JSON.parse(init.body).op === 'text.new'
        ? { ok: false, status: 400, headers: { get: () => 'application/json' }, json: async () => ({ error: 'The prompt is too long.' }) } : was(url, init));
      press('update').click();
      await settle();
      const why = () => el.all.filter((x) => x.attrs.role === 'alert').map(text).filter(Boolean);
      const first = [note(), field(BOX).value, why(), press('update').disabled, field(NAME).value];
      put(BOX, 'Shorter.');
      out({ first, after: why(), sent: sent.map((x) => x.op) });
    """, takes(desk))
    assert got["first"][0].startswith("Saved: Name. Not saved: Prompt (the reason is at the field).") and "Undo" in got["first"][0]
    assert got["first"][1:4] == ["Mine.", ["The prompt is too long."], False]
    assert got["after"] == [] and got["sent"] == ["job.set"]


# j_b: its newest video, version 4, waits for the director
CHANGED = SHOOT + """
  job('j_b').versions = [1, 2, 3, 4].map((n) => ({ n, take: n, video: true, current: false })).concat({ n: 5, take: null, video: false, current: true });
  job('j_b').changed_since = ['the prompt', 'the length'];
  for (const n of [1, 2, 3, 4]) job('j_b').takes.find((t) => t.n === n).file ||= { kind: 'video', exists: true, url: `/m/${n}.mp4` };
  const states = (s4) => setNames({ ...DATA.project.names, 'take:j_b/4': { ...DATA.project.names['take:j_b/4'], state: s4 } });
  const seen = () => { const s = field('version'); return s.value; };
  const news = () => el.all.filter((x) => x.classList.contains('tk-news')).map(text);
  const none = () => text(el).includes('This version has no video yet');
"""


def test_a_changed_take_opens_on_the_video_that_waits_and_says_what_changed(desk, beta, page):  # noqa: F811
    got = page(CHANGED + """
      states('waits');
      await open('j_b');
      const first = [seen(), news(), none()];
      const pick = async (v) => { const s = field('version'); s.value = v; s.fire('change'); const to = asked.at(-1)[1]; await go(...to.split('/shoot/')[1].split('/')); };
      await pick(''); // the one with no video has its own address
      const next = [asked.at(-1)[1].split('/').slice(-2), seen(), none(), news()];
      const back = [view.step(-1), asked.at(-1)[1].split('/').slice(-2)];
      await pick('2');
      const older = [seen(), news()];
      out({ first, next, back, older });
    """, takes(desk))
    assert got["first"] == ["4", ["Changed since this was made: the prompt, the length."], False]
    assert got["next"] == [["j_b", "5"], "", True, []] and got["back"] == [None, ["j_b", "4"]]
    assert got["older"] == ["2", []]


def test_a_changed_take_whose_video_was_decided_on_opens_as_it_stands_now(desk, beta, page):  # noqa: F811
    got = page(CHANGED + """
      states('aside');
      await open('j_b');
      const changed = [seen(), none()];
      job('j_b').versions = job('j_b').versions.slice(0, 4);
      job('j_b').versions[3].current = true;
      job('j_b').changed_since = [];
      await go('j_b');
      out({ changed, same: [seen(), none(), news()] });
    """, takes(desk))
    assert got == {"changed": ["", True], "same": ["4", False, []]}


def test_a_prompt_that_a_video_may_have_used_says_why_it_has_no_undo(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      let stays = 'Prompt v2 was used by a run of take j_b, so it stays on record.';
      serve([['/activity?', () => ({ changes: [{ n: 9, stays }] })], ...routes]);
      answer = (b) => ({ change: { n: b.op === 'text.new' ? null : 7, item: 'job:j_b' }, names: DATA.project.names });
      const save = async (t) => { put(BOX, t); press('update').click(); await settle(); return note(); };
      await open('j_b');
      const used = await save('Mine.');
      stays = null; // no number, because another save came in between
      const between = await save('Mine again.');
      put(NAME, 'The car'); press('update').click(); await settle();
      out({ used, between, name: note() });
    """, takes(desk))
    why = "No undo for this: a video of this take may already have used the prompt."
    assert why in got["used"] and "No undo" not in got["between"] and "No undo" not in got["name"] and "Undo" in got["name"]


def test_the_confirm_says_the_model_and_what_is_really_sent(desk, beta, page):  # noqa: F811
    got = page(PAID + """
      const { namePaid } = await import('./js/words.js');
      namePaid({ makers: { seedance: 'Seedance 2.5' }, routes: { 'fal-seedance': 'fal' } });
      const { settings } = job('j_b');
      Object.assign(job('j_b'), { target: null, duration_s: 6, settings: { ...settings, quality: { now: '720p', choices: [['720p', '720p: $0.47 a second']] } } });
      const rows = () => Object.fromEntries(over().all.filter((x) => x.tagName === 'DT').map((x) => [text(x), text(x.parentElement.children[x.parentElement.children.indexOf(x) + 1])]));
      const ask = async () => { press('generate').click(); await settle(); const said = { rows: rows(), all: text(over()) }; link(over(), act('cancel').words).click(); return said; };
      facts = { ...facts, target: 'seedance', seconds: 6, res: '720p', by_hand: false };
      await open('j_b');
      const own = await ask(), form = text(el);
      facts = { ...facts, seconds: 5, res: '480p', by_hand: true, usd: 1.32, mark: 'n' };
      for (const sc of DATA.model.scenes) for (const j of sc.jobs) if (j.id === 'j_b') j.sends_hand = true;
      job('j_b').duration_s = 7; // the facts are read again
      await go('j_b');
      out({ own, form, hand: await ask(), after: text(el) });
    """, takes(desk))
    line = "This take sends its hand-written job.json; the form's settings do not change it."
    own, hand = got["own"]["rows"], got["hand"]["rows"]
    assert (own["Model"], own["Length"], own["Quality"]) == ("Seedance 2.5, over fal", "6 s", "720p: $0.47 a second")
    assert (hand["Model"], hand["Length"], hand["Quality"]) == ("Seedance 2.5, over fal", "5 s", "480p")
    assert "Estimated cost: $1.32" in got["hand"]["all"] and line in got["hand"]["all"] and line in got["after"]
    assert line not in got["own"]["all"] and line not in got["form"]


def test_a_take_without_a_budget_is_made_all_the_same_and_the_warning_leads_to_its_field(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      job('j_b').cap = null;
      const seen = [];
      Object.getPrototypeOf(document.createElement('input')).scrollIntoView = function () { seen.push(this.dataset.key); };
      const held = () => (document.activeElement ? document.activeElement.dataset.key : null);
      await open('j_b');
      const first = { off: press('generate').disabled, queue: press('queue').disabled, bar: text(bar) };
      link(bar, 'Set Budget').click(); await settle();
      first.at = held();
      press('generate').click(); await settle();
      const said = text(over());
      link(over(), 'Set Budget').click(); await settle();
      const back = { open: text(over()), at: held(), sent: other.length };
      press('generate').click(); await settle();
      link(over(), 'Generate Video').click(); await settle();
      const went = other.map((x) => x[0]);
      await go('j_h');
      const { goToField } = await import('./js/shootstate.js');
      goToField('beta', { id: 'j_b', film: 'f01' }, 'budget'); // from another page: its address first, the field once it is shown
      const href = location.hash;
      await go('j_b');
      const landed = held();
      job('j_b').cap = { usd: 20 };
      await go('j_b', 1);
      const with_one = text(bar);
      routes.unshift(['/run/prepare', () => ({ ok: false, stage: 'cap', lines: ["REFUSED: $19.00 spent + $3.00 is over the $20.00 cap. Raising a cap is the director's call."] })]);
      press('generate').click(); await settle();
      link(over(), 'Generate Video').click(); await settle();
      const refused = { off: press('generate').disabled, bar: text(bar) };
      out({ first, said, back, went, href, landed, seen, with_one, refused });
    """, takes(desk))
    field = "f:job:j_b:budget"
    assert got["first"]["off"] is False and got["first"]["queue"] is False
    assert "No budget is set for this take. Set Budget" in got["first"]["bar"] and got["first"]["at"] == field
    assert "No budget is set for this take. You can generate it without one. Set Budget" in got["said"]
    assert got["back"] == {"open": "", "at": field, "sent": 0}
    assert "prepare" in got["went"] and "start" in got["went"]
    assert got["href"] == "#/p/beta/f/f01/shoot/j_b" and got["landed"] == field and got["seen"] == [field] * 3
    assert "No budget is set" not in got["with_one"] and "Set Budget" not in got["with_one"]
    assert got["refused"]["off"] is True  # a budget that is set still holds, and the bar says so whatever the version waits for
    assert "It does not fit in the budget of this take. Check Again Set Budget" in got["refused"]["bar"]


def test_what_a_version_cannot_do_now_stays_in_its_place_with_the_reason(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      const { versionActs } = await import('./js/views/take.js');
      const { takeActs } = await import('./js/takebar.js');
      const said = (x) => Object.fromEntries(Object.entries(x).map(([k, v]) => [k, v && [v[0].words, v[2] || '']]));
      const menus = () => el.all.filter((x) => x.tagName === 'BUTTON' && ['Check with Gemini', 'Save the File', 'Remove This Version'].includes(text(x))).map((x) => [text(x), x.disabled, x.title || '']);
      await open('j_b', 2);
      const final = said(versionActs(job('j_b'), job('j_b').takes.find((t) => t.n === 2)));
      await go('j_b', 1);
      const b = link(bar, act('back_to_draft').words);
      const draft = [b.disabled, b.title];
      await go('j_h');
      out({ final, draft, none: said(versionActs(job('j_h'), null)), paid: said(takeActs(job('j_h'))), h3: said(takeActs({ ...job('j_h'), target: 'h3' })), menus: menus() });
    """, takes(desk))
    assert got["final"]["back"] == ["Back to Draft", ""] and got["draft"] == [True, "Nothing was said of this version yet: it is a draft."]
    none = "This version has no video yet."
    assert got["none"]["back"] == ["Back to Draft", none] and got["none"]["wrong"] == ["Say What Is Wrong", none] and got["none"]["compare"][1]
    assert got["h3"]["workflow"][1] == "" and got["h3"]["rehearse"][1]
    assert got["paid"]["workflow"] == ["Download Workflow", "Only a take on H3 has a ComfyUI workflow."] and got["paid"]["review"][1] == "It has no prompt yet."
    assert got["menus"] == [[w, True, none] for w in ("Check with Gemini", "Save the File", "Remove This Version")]


def test_a_notice_and_a_heading_name_a_version_by_its_take(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      const names = structuredClone(DATA.project.names);
      Object.assign(names['job:j_b'], { name: 'Door close-up', own: true });
      Object.assign(names['take:j_b/1'], { name: 'No action yet', own: false });
      Object.assign(names['take:j_b/2'], { name: 'No action yet', own: false });
      DATA.project.names = names; setNames(names);
      (await import('./js/names.js')).setScene('s01');
      await open('j_b', 1);
      const heading = el.all.filter((x) => x.dataset.key === 'f:take:j_b/1:name').map((x) => x.placeholder || x.getAttribute("placeholder"));
      press('final').click(); await settle();
      const final = note();
      await go('j_b', 2);
      link(bar, act('back_to_draft').words).click(); await settle();
      out({ heading, final, draft: note() });
    """, takes(desk))
    assert got["heading"] == ["Give it a name"]
    assert "Version 1 of Take 1 (Door close-up) is final and in the cut." in got["final"]
    assert "Version 2 of Take 1 (Door close-up) is back to draft." in got["draft"]


def test_ask_ai_says_a_setting_that_is_not_set_as_the_page_does(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      job('j_b').target = null;
      await open('j_b');
      link(bar, act('ask_ai').words).click();
      out(asked[0][2].fields.find((x) => x.key === 'target'));
    """, takes(desk))
    assert (got["value"], got["saved"], got["changed"]) == ("Not set", "Not set", False)


def test_a_conversation_has_the_name_its_thing_has_on_the_pages(desk, beta, page):  # noqa: F811
    keys = ["job:j_b", "take:j_b/2", "shot:s01_sh010", "scene:s01"]
    got = page("""
      for (const id of ['toasts', 'overlays']) document.body.appendChild(Object.assign(document.createElement('div'), { id }));
      globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
      globalThis.window = globalThis.window || globalThis;
      globalThis.addEventListener = globalThis.addEventListener || (() => {});
      const { setNames, titleOf, inWords } = await import('./js/names.js');
      setNames(DATA.names);
      const { mountPanel } = await import('./js/claude.js');
      serve([['/thread', (b, url) => { const key = decodeURIComponent(/key=([^&]+)/.exec(url)[1]); return { key, label: 'Code', turns: [], exists: false }; }], ['/', () => ({})]]);
      const el = document.createElement('div');
      document.body.appendChild(el);
      const panel = mountPanel(el, { health: {}, viewCtx: () => ({ project: 'beta', data: { title: 'Beta' }, projects: { projects: [] } }), threads: () => [], panelShown: () => true, setDock() {}, refreshHealth: async () => {} });
      panel.setProject('beta');
      const said = [];
      for (const key of DATA.keys) {
        panel.discuss(key, 'Code', {});
        await settle();
        said.push([text(el.querySelector('.rev-cl-thread-name')), el.querySelector('textarea').placeholder.includes(`about ${key.startsWith('take:') ? inWords(key) : titleOf(key)} `)]);
      }
      out({ said, want: DATA.keys.map((k) => (k.startsWith('take:') ? inWords(k) : titleOf(k))) });
    """, {"names": takes(desk)["project"]["names"], "keys": keys})
    assert got["said"] == [[w, True] for w in got["want"]] and got["want"][0].startswith("Take 1. ")


def test_build_prompt_stands_by_the_prompt_and_asks_only_for_what_is_saved(desk, beta, page):  # noqa: F811
    """One fixed press by the box has the assistant write the prompt of the model that is saved; over unsaved fields it asks nothing."""
    got = page(SHOOT + """
      await open('j_b');
      const build = () => el.all.find((x) => x.tagName === 'BUTTON' && text(x).includes('Build Prompt'));
      const said = () => asked.filter((x) => x[0] === 'discuss').map((x) => x[3].text);
      const first = text(build());
      build().click();
      await settle();
      const one = said();
      put('f:job:j_b:target', 'h3');
      build().click();
      await settle();
      const held = said().length;
      press('cancel').click();
      await settle();
      build().click();
      await settle();
      out({ first, same: text(build()) === first, one, held, after: said().length });
    """, takes(desk))
    assert "Build Prompt" in got["first"] and got["same"]
    assert len(got["one"]) == 1 and "prompt of take j_b" in got["one"][0]
    assert got["held"] == 1 and got["after"] == 2



def test_a_new_take_from_this_one_stands_under_more_and_is_off_with_its_reason(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      const { takeActs } = await import('./js/takebar.js');
      const real = jobs.map((j) => j.anew);
      Object.assign(job('j_b'), { anew: { v: 'v2', why: '' } });
      answer = () => ({ change: { n: 9, item: 'job:j_h' }, names: DATA.project.names, caused: [], lines: ['notice: The prompt was written for blockout v1, and the guide clip is of v2: the times and moves it names may be the earlier ones.'] });
      await open('j_b');
      const row = link(bar, act('new_take_from').words);
      const off = takeActs({ ...job('j_b'), anew: { v: null, why: 'This scene has no blockout yet.' } }).anew[2];
      const there = !!row && !row.disabled;
      row.click(); row.click(); await settle(); // the second press makes no second take
      out({ real, there, off, sent, asked, said: note() });
    """, takes(desk))
    assert got["there"] and got["off"] == "This scene has no blockout yet." and all(x["why"] for x in got["real"])
    assert got["sent"] == [{"op": "job.anew", "scene": "s01", "id": "j_b"}] and got["asked"] == [["go", "#/p/beta/f/f01/shoot/j_h"]]
    assert "The prompt was written for blockout v1" in got["said"] and "with its clip of v2" in got["said"]


def test_what_is_said_of_a_take_leads_to_no_other_one_by_itself(desk, beta, page):  # noqa: F811
    got = page(SHOOT + """
      const shown = () => field(NAME) ? 'j_b' : 'another';
      await open(`scene:${job('j_b').scene}`);
      const was = shown();
      for (const j of jobs) if (j.id === (was === 'j_b' ? 'j_b' : 'j_h')) j.on_ladder = false; // the scene's address alone would lead to another take now
      rev += 1;
      await view.update(at(...now)); await settle();
      const after = shown();
      await go('j_h'); await go(`scene:${job('j_b').scene}`);
      out({ was, after, anew: shown() });
    """, takes(desk))
    assert got["after"] == got["was"] != got["anew"]  # gone to anew, the address says which


def test_a_page_opens_after_a_save_only_where_it_was_pressed(page):
    got = page("""
      const { stayer } = await import('./js/nav.js');
      location.hash = '#/p/w/f/f01/shoot/a';
      const stayed = stayer(), here = stayed();
      location.hash = '#/p/w/f/f01/cut';
      out([here, stayed()]);
    """)
    assert got == [True, False]
