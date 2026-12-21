/* Review site for one pre-vis or blockout version.
   Data: the inline <script id="review-data"> block (data.json; the contract is in build_site.py's docstring).
   Clock: the "characters on" clip (clips.guide). The characters-off clip, the compared version and the sound follow
   it: play/pause and rate are mirrored, a seek re-syncs at once, and every 500 ms a follower that drifted more than
   one frame is put back.
   Network: none, except this page's own serve.py (/api/...) when the page is served over http. From file:// the
   notes live in this browser (localStorage) and leave it only through Export. */
(function () {
  'use strict';

  const D = JSON.parse(document.getElementById('review-data').textContent);
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const FPS = D.fps, FRAMES = D.frames, DUR = D.seconds, SPF = 1 / FPS;
  const SERVED = location.protocol === 'http:' || location.protocol === 'https:';
  const SPEEDS = [0.25, 0.5, 1, 2];
  const PANELS = ['notes', 'sheet', 'audit', 'stills', 'images', 'beats', 'compare'];
  const href = p => D.base + String(p).split('/').map(encodeURIComponent).join('/');
  const NOTES_NAME = String(D.notes_file).split('/').pop().replace(/\.json$/, '');

  const vG = $('#v-guide'), vE = $('#v-env'), vC = $('#v-cmp'), aud = $('#a-song'), stage = $('#stage');
  const S = {
    chars: true, mode: 'single', loop: null, muted: true, speed: 2, cmp: null,
    notes: [], beats: {}, filter: 'all', ledger: null, disk: false, saveTimer: null,
    frame: -1, versions: D.versions || [], doc: 0, results: {}, store: ['', ''],
  };

  // ------------------------------------------------------------------ helpers
  function h(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k === 'html') n.innerHTML = v;
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
      else if (k === 'dataset') Object.assign(n.dataset, v);
      else n.setAttribute(k, v === true ? '' : v);
    }
    for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) n.append(c.nodeType ? c : String(c));
    return n;
  }
  const pad = (n, w) => String(n).padStart(w, '0');
  function tc(t) {
    const ms = Math.round(Math.max(0, t) * 1000);
    return pad(Math.floor(ms / 60000), 2) + ':' + pad(Math.floor(ms / 1000) % 60, 2) + '.' + pad(ms % 1000, 3);
  }
  const frameAt = t => Math.max(1, Math.min(FRAMES, Math.floor(t * FPS + 1e-3) + 1));
  const timeOf = f => (Math.max(1, Math.min(FRAMES, f)) - 1) / FPS;
  const shotById = id => D.shots.find(s => s.id === id) || null;
  function shotAt(t) {
    const f = frameAt(t);
    return D.shots.find(s => f >= s.start && f <= s.end) || D.shots[D.shots.length - 1] || null;
  }
  const nowIso = () => new Date().toISOString();
  const newId = () => 'n' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const where = n => `${n.shot || 'no shot'} @ ${tc(n.t)} f${n.frame}${n.layer ? ', ' + n.layer : ''}`;
  function tail(p, n) {  // the last n parts of a path, for a line that must stay short; the full path goes in a tooltip
    const s = String(p || ''), sep = s.includes('\\') ? '\\' : '/', parts = s.split(/[\\/]/);
    return (parts.length > n ? '...' + sep : '') + parts.slice(-n).join(sep);
  }

  // ------------------------------------------------------------------ video + sync
  vG.src = href(D.clips.guide);
  if (D.clips.env) vE.src = href(D.clips.env);
  if (D.clips.audio) { aud.src = href(D.clips.audio); aud.muted = true; }

  function followers() {
    const f = [];
    if (D.clips.env) f.push(vE);
    if (S.mode === 'compare' && vC.getAttribute('src')) f.push(vC);
    if (D.clips.audio) f.push(aud);
    return f;
  }
  function sync(force) {
    const t = vG.currentTime, playing = !vG.paused;
    for (const m of followers()) {
      if (m.readyState < 1) continue;
      const end = isFinite(m.duration) ? m.duration : Infinity;
      const target = Math.min(t, end);
      if (force || Math.abs(m.currentTime - target) > SPF) m.currentTime = target;
      if (m.playbackRate !== vG.playbackRate) m.playbackRate = vG.playbackRate;
      if (playing && m.paused && target < end) m.play().catch(() => {});
      if (!playing && !m.paused) m.pause();
    }
  }
  vG.addEventListener('play', () => { sync(true); paintPlay(); });
  vG.addEventListener('pause', () => { sync(true); paintPlay(); });
  vG.addEventListener('seeking', () => sync(true));
  vG.addEventListener('seeked', () => sync(true));
  vG.addEventListener('ratechange', () => sync(false));
  vG.addEventListener('ended', () => { if (S.loop) { seek(S.loop.start_s); vG.play().catch(() => {}); } });
  [vE, vC, aud].forEach(m => m.addEventListener('loadedmetadata', () => sync(true)));
  setInterval(() => { if (!vG.paused) sync(false); }, 500);
  vG.addEventListener('error', () => setReason('guide', `The clip ${D.clips.guide} did not load in this browser.`));

  function seek(t) { vG.currentTime = Math.max(0, Math.min(t, DUR)); }
  const seekFrame = f => seek(timeOf(f));
  function seekShot(id) { const s = shotById(id); if (s) seek(s.start_s); }
  function togglePlay() {
    if (vG.paused) {
      if (vG.ended || vG.currentTime >= DUR - SPF / 2) seek(S.loop ? S.loop.start_s : 0);
      vG.play().catch(() => {});
    } else vG.pause();
  }
  function step(n) { vG.pause(); seekFrame(frameAt(vG.currentTime) + n); }
  function shotStep(d) {
    const cur = shotAt(vG.currentTime);
    if (!cur) return;
    let i = D.shots.indexOf(cur);
    if (d < 0 && frameAt(vG.currentTime) > cur.start) i += 1;  // first press goes to this shot's start
    const s = D.shots[Math.max(0, Math.min(D.shots.length - 1, i + d))];
    seek(s.start_s);
  }
  function setSpeed(i) {
    S.speed = Math.max(0, Math.min(SPEEDS.length - 1, i));
    vG.playbackRate = SPEEDS[S.speed];
    $$('[data-speed]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.speed === S.speed)));
    $('#speed-now').textContent = SPEEDS[S.speed] === 1 ? '' : `${SPEEDS[S.speed]}x`;
  }
  function toggleLoop() {
    S.loop = S.loop ? null : shotAt(vG.currentTime);
    $('#b-loop').setAttribute('aria-pressed', String(!!S.loop));
    $('#loop-now').textContent = S.loop ? `looping ${S.loop.id}` : '';
  }
  function setChars(on) {
    if (!D.clips.env) { flashReason('env'); return; }
    sync(true);
    S.chars = on;
    stage.classList.toggle('chars-on', on);
    stage.classList.toggle('chars-off', !on);
    const b = $('#b-chars');
    b.setAttribute('aria-pressed', String(on));
    b.firstChild.textContent = `Characters: ${on ? 'ON' : 'OFF'} `;
    if (S.mode === 'compare') loadCmp();
  }
  function setMode(m) {
    if (m === 'side' && !D.clips.env) { flashReason('env'); return; }
    if (m === 'compare' && !S.versions.length) { showPanel('compare'); return; }
    S.mode = m;
    stage.classList.remove('single', 'side', 'compare');
    stage.classList.add(m);
    $('#b-side').setAttribute('aria-pressed', String(m === 'side'));
    $('#b-compare').setAttribute('aria-pressed', String(m === 'compare'));
    if (m === 'compare') loadCmp(); else vC.pause();
    sync(true);
  }
  function toggleSound() {
    if (!D.clips.audio) { flashReason('audio'); return; }
    S.muted = !S.muted;
    aud.muted = S.muted;
    $('#b-sound').firstChild.textContent = S.muted ? 'Sound off ' : 'Sound on ';
    $('#b-sound').setAttribute('aria-pressed', String(!S.muted));
    sync(true);
  }
  function paintPlay() { $('#b-play').textContent = vG.paused ? '▶' : '❚❚'; }

  // ------------------------------------------------------------------ compare versions
  const cmpVersion = () => S.versions.find(v => v.label === S.cmp) || null;
  function loadCmp() {
    const v = cmpVersion();
    if (!v) return;
    const off = !S.chars && v.env;
    const want = href(off ? v.env : v.guide);
    if (vC.getAttribute('src') !== want) { vC.setAttribute('src', want); vC.load(); }
    $('#tag-cmp').textContent = `${v.label}${S.chars ? '' : off ? ', characters off' : ', characters on (no off clip)'}`;
    renderCompare();
  }
  function nextCmp() {
    if (!S.versions.length) { showPanel('compare'); return; }
    const i = S.versions.findIndex(v => v.label === S.cmp);
    S.cmp = S.versions[(i + 1) % S.versions.length].label;
    $('#cmp-pick').value = S.cmp;
    if (S.mode !== 'compare') setMode('compare'); else loadCmp();
  }

  // ------------------------------------------------------------------ readout, scrub bar, shot strip
  const scrub = $('#scrub'), playhead = $('#playhead');
  function tick() {
    const t = vG.currentTime;
    if (S.loop && !vG.paused && t >= S.loop.end_s - SPF / 4) seek(S.loop.start_s);
    playhead.style.left = (Math.min(t, DUR) / DUR * 100) + '%';
    const f = frameAt(t);
    if (f !== S.frame) {
      S.frame = f;
      const s = shotAt(t);
      $('#tc').textContent = tc(t);
      $('#fr').textContent = `f${f} / ${FRAMES}`;
      $('#shot-now').textContent = s ? [s.id, s.size, s.lens, s.move].filter(Boolean).join(' · ') : '';
      $('#hud-shot').textContent = s ? s.id : '';
      $('#hud-tc').textContent = `${tc(t)}  f${f}`;
      scrub.setAttribute('aria-valuenow', String(f));
      scrub.setAttribute('aria-valuetext', `${tc(t)} frame ${f}${s ? ' ' + s.id : ''}`);
      $$('.shot', $('#shots')).forEach(b => b.classList.toggle('now', !!s && b.dataset.shot === s.id));
      $$('.scrub-shot').forEach(b => b.classList.toggle('now', !!s && b.dataset.id === s.id));
      $$('.note').forEach(li => li.classList.toggle('now', +li.dataset.frame === f));
    }
    requestAnimationFrame(tick);
  }
  let dragging = false;
  function seekX(e) {
    const r = scrub.getBoundingClientRect();
    seekFrame(frameAt(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * DUR));
  }
  scrub.addEventListener('pointerdown', e => { dragging = true; scrub.setPointerCapture(e.pointerId); seekX(e); });
  scrub.addEventListener('pointermove', e => { if (dragging) seekX(e); });
  scrub.addEventListener('pointerup', () => { dragging = false; });
  scrub.setAttribute('aria-valuemax', String(FRAMES));

  function buildShots() {
    const strip = $('#shots'), bar = $('#scrub-shots');
    for (const s of D.shots) {
      const beats = D.beats.filter(b => b.shot === s.id);
      strip.append(h('button', { type: 'button', class: 'shot', role: 'listitem', dataset: { shot: s.id },
                                 title: `Go to ${s.id}, frame ${s.start} (${tc(s.start_s)})` },
        h('b', { text: s.id }),
        h('span', { class: 'sub', text: `${tc(s.start_s)}–${tc(s.end_s)} · f${s.start}-${s.end} · ${(s.end_s - s.start_s).toFixed(2)} s` }),
        h('span', { class: 'sub', text: [s.size, s.lens, s.move].filter(Boolean).join(' · ') }),
        beats.length ? h('span', { class: 'bt', text: beats.map(b => `${b.n}. ${b.text}`).join(' ') }) : null));
      bar.append(h('div', { class: 'scrub-shot', dataset: { id: s.id }, text: s.id,
                            style: `left:${(s.start - 1) / FRAMES * 100}%;width:${(s.end - s.start + 1) / FRAMES * 100}%` }));
    }
  }
  function renderMarks() {
    const box = $('#scrub-marks');
    box.textContent = '';
    const pos = f => `left:${(f - 1) / FRAMES * 100}%`;
    for (const e of D.events || []) box.append(h('div', { class: 'mark event', style: pos(e.frame), title: e.text }));
    for (const [n, b] of Object.entries(S.beats)) if (b && b.frame) box.append(h('div', { class: 'mark beat', style: pos(b.frame), title: `beat ${n}` }));
    for (const n of S.notes) box.append(h('div', { class: 'mark note', style: pos(n.frame), title: n.text }));
  }

  // ------------------------------------------------------------------ status and reasons
  const reasons = {};
  function setReason(key, text) { reasons[key] = text; paintReasons(); }
  function paintReasons() { $('#reasons').textContent = Object.values(reasons).filter(Boolean).join('  '); }
  function flashReason(key) {
    const r = $('#reasons');
    r.style.color = 'var(--accent)';
    setTimeout(() => { r.style.color = ''; }, 900);
    if (!reasons[key]) setReason(key, key === 'env' ? `Characters off: ${D.clips.env_reason}` : `Sound: ${D.clips.audio_reason}`);
  }
  function paintStatus() {
    const chips = [
      [`${D.kind === 'previs' ? 'pre-vis' : 'blockout'} ${D.version}`, ''],
      [`${D.width}x${D.height} · ${FPS} fps · ${DUR.toFixed(3)} s · ${FRAMES} frames`, ''],
      [D.project && D.sid ? `${D.project} / ${D.sid}` : 'scene not given', D.project && D.sid ? '' : 'warn'],
      [SERVED ? (S.disk ? 'notes on disk' : 'notes: disk not reached') : 'notes in this browser only', S.disk ? 'good' : 'warn'],
      [S.ledger && S.ledger.ok ? `ledger ${S.ledger.v}` : 'ledger off', S.ledger && S.ledger.ok ? 'good' : 'warn'],
    ];
    const box = $('#status');
    box.textContent = '';
    chips.forEach(([t, c]) => box.append(h('span', { class: 'chip ' + c, text: t })));
  }
  function setStore(text, cls, full) { const p = $('#store-line'); p.textContent = text; p.className = 'line ' + (cls || ''); p.title = full || ''; }
  function paintLedgerLine(extra) {
    const p = $('#ledger-line');
    let text, cls;
    if (!SERVED) { text = 'Ledger off: open this page through serve.py to send notes to the ledger.'; cls = 'warn'; }
    else if (!S.ledger) { text = 'Ledger: asking serve.py...'; cls = ''; }
    else if (S.ledger.ok) { text = `Ledger: notes go to ${D.sid} ${D.kind} ${S.ledger.v} (${S.ledger.verdict || 'pending'}) in ${tail(S.ledger.ledger, 2)}.`; cls = 'good'; }
    else { text = `Ledger off: ${S.ledger.reason}`; cls = 'warn'; }
    p.textContent = text + (extra ? '  ' + extra : '');
    p.className = 'line ' + cls;
    p.title = S.ledger && S.ledger.ledger ? S.ledger.ledger : '';
    $('#b-send-all').disabled = !(S.ledger && S.ledger.ok);
    paintStatus();
  }

  // ------------------------------------------------------------------ notes: storage
  const doc = () => ({ schema: 'review_notes/v1', kind: D.kind, version: D.version, project: D.project, sid: D.sid,
                       notes: S.notes, beats: S.beats });
  async function api(path, body) {
    const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
    const r = await fetch(path, opt);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
    return j;
  }
  function sortNotes() { S.notes.sort((a, b) => a.t - b.t || String(a.created).localeCompare(String(b.created))); }
  function persist() {
    sortNotes();
    renderNotes(); renderMarks(); renderBeats();
    if (SERVED) {
      clearTimeout(S.saveTimer);
      S.saveTimer = setTimeout(saveDisk, 250);
      setStore('Saving to disk...');
    } else {
      try { localStorage.setItem(D.notes_key, JSON.stringify(doc())); setStore(browserLine(), 'warn'); }
      catch (e) { setStore('This browser refused to store the notes. Export notes.json now to keep them.', 'warn'); }
    }
  }
  const browserLine = () => `Notes are kept in this browser only (page opened from file://). Export notes.json to keep a copy, or run serve.py to save them to disk.`;
  async function saveDisk() {
    clearTimeout(S.saveTimer);
    try {
      const r = await api('/api/notes', doc());
      S.disk = true;
      setStore(`Saved to disk: ${tail(r.file, 3)} (${r.count} note${r.count === 1 ? '' : 's'}).`, 'good', r.file);
    } catch (e) {
      S.disk = false;
      setStore(`Not saved to disk (${e.message}). Export notes.json to keep a copy.`, 'warn');
    }
    paintStatus();
  }
  async function loadNotes() {
    if (SERVED) {
      try {
        const d = await api('/api/notes');
        S.notes = d.notes || []; S.beats = d.beats || {}; S.disk = true;
        const st = await api('/api/status');
        setStore(`Notes save to disk automatically: ${tail(st.notes_file, 3)}`, 'good', st.notes_file);
        S.ledger = st.ledger;
      } catch (e) {
        S.disk = false;
        S.ledger = { ok: false, reason: 'serve.py did not answer' };
        setStore('serve.py did not answer, so notes cannot be saved to disk. Restart it, then reload.', 'warn');
      }
      paintLedgerLine();
    } else {
      try {
        const local = JSON.parse(localStorage.getItem(D.notes_key) || 'null');
        if (local) { S.notes = local.notes || []; S.beats = local.beats || {}; }
      } catch (e) { /* storage blocked: start empty */ }
      setStore(browserLine(), 'warn');
      paintLedgerLine();
    }
    sortNotes();
    renderNotes(); renderMarks(); renderBeats();
  }

  // ------------------------------------------------------------------ notes: capture and edit
  const composer = $('#composer'), compText = $('#comp-text');
  let draft = null;
  function layerLabel() {
    if (S.mode === 'side') return 'side by side';
    const base = S.chars ? 'characters on' : 'characters off';
    return S.mode === 'compare' && S.cmp ? `${base}, beside ${S.cmp}` : base;
  }
  function visibleVideos() {
    if (S.mode === 'side') return [vG, vE];
    const main = S.chars ? vG : vE;
    return S.mode === 'compare' && vC.getAttribute('src') ? [main, vC] : [main];
  }
  function grab() {
    const vids = visibleVideos().filter(v => v.readyState >= 2);
    if (!vids.length) return null;
    const c = $('#grab'), W = 320, w = W / vids.length, hh = Math.round(w * D.height / D.width);
    c.width = W; c.height = hh;
    const g = c.getContext('2d');
    g.fillStyle = '#000'; g.fillRect(0, 0, W, hh);
    vids.forEach((v, i) => g.drawImage(v, i * w, 0, w, hh));
    try { return c.toDataURL('image/jpeg', 0.72); } catch (e) { return null; }  // file:// taints the canvas
  }
  function openComposer() {
    vG.pause();
    showPanel('notes');
    const f = frameAt(vG.currentTime), t = timeOf(f), s = shotAt(t);
    draft = { t, frame: f, shot: s ? s.id : null, layer: layerLabel(), thumb: null };
    $('#comp-meta').textContent = `Note at ${where(draft)}`;
    const img = $('#comp-thumb');
    img.hidden = true;
    compText.value = '';
    composer.hidden = false;
    compText.focus();
    requestAnimationFrame(() => {
      draft.thumb = grab();
      if (draft.thumb) { img.src = draft.thumb; img.hidden = false; }
      else $('#comp-meta').textContent += SERVED ? ' (no thumbnail: the frame was not decoded yet)'
        : ' (no thumbnail: the browser blocks frame capture from file://; serve.py allows it)';
    });
  }
  function closeComposer() { composer.hidden = true; draft = null; }
  function saveDraft() {
    const text = compText.value.trim();
    if (!draft || !text) { compText.focus(); return; }
    S.notes.push({ id: newId(), t: draft.t, frame: draft.frame, shot: draft.shot, layer: draft.layer, text,
                   thumb: draft.thumb, by: $('#comp-by').value, created: nowIso(), updated: null, sent: null });
    closeComposer();
    persist();
  }
  composer.addEventListener('submit', e => { e.preventDefault(); saveDraft(); });
  compText.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); saveDraft(); }
  });
  $('#comp-cancel').addEventListener('click', closeComposer);

  function noteFilterFits(n) {
    return S.filter === 'all' || n.shot === S.filter;
  }
  function renderNotes() {
    const list = $('#note-list');
    list.textContent = '';
    const shown = S.notes.filter(noteFilterFits);
    if (!shown.length) {
      list.append(h('li', { class: 'muted', text: S.notes.length ? 'No notes on this shot.' : 'No notes yet. Press N at the frame you want to talk about.' }));
    }
    for (const n of shown) {
      const res = S.results[n.id];
      const changed = n.sent && n.updated && n.updated > (n.sent.date || '');
      const sendLabel = !n.sent ? 'Send to ledger' : changed ? 'Send update' : 'Sent';
      const li = h('li', { class: 'note', dataset: { id: n.id, frame: n.frame } },
        h('button', { type: 'button', class: 'thumb', dataset: { t: n.t.toFixed(4) }, title: `Go to ${where(n)}` },
          n.thumb ? h('img', { src: n.thumb, alt: `frame ${n.frame}` }) : h('span', { class: 'none', text: 'no thumbnail' })),
        h('div', { class: 'body' },
          h('div', { class: 'meta' },
            h('a', { class: 'seek', href: '#', dataset: { t: n.t.toFixed(4) }, text: `${n.shot || 'no shot'} · ${tc(n.t)} · f${n.frame}` }),
            ` · ${n.layer || ''} · ${n.by}`),
          h('p', { class: 'text', text: n.text }),
          h('div', { class: 'actions' },
            h('button', { type: 'button', onclick: () => editNote(li, n) }, 'Edit'),
            h('button', { type: 'button', class: 'del', onclick: e => deleteNote(e.currentTarget, n) }, 'Delete'),
            h('button', { type: 'button', disabled: !(S.ledger && S.ledger.ok) || (n.sent && !changed),
                          title: S.ledger && S.ledger.ok ? 'fp note with this note\'s time' : (S.ledger ? S.ledger.reason : ''),
                          onclick: () => sendLedger([n.id]) }, sendLabel)),
          n.sent ? h('div', { class: 'sent', text: `Ledger ${n.sent.v}: ${n.sent.line || ''}` }) : null,
          res && !res.ok ? h('div', { class: 'sent fail', text: `Ledger refused: ${res.line}` }) : null));
      list.append(li);
    }
    const sel = $('#note-filter'), keep = S.filter;
    sel.textContent = '';
    sel.append(h('option', { value: 'all', text: `All shots (${S.notes.length})` }));
    for (const s of D.shots) sel.append(h('option', { value: s.id, text: `${s.id} (${S.notes.filter(n => n.shot === s.id).length})` }));
    sel.value = keep;
  }
  function editNote(li, n) {
    const p = $('.text', li), ta = h('textarea', { rows: 3, 'aria-label': 'Edit note' });
    ta.value = n.text;
    const done = save => {
      if (save && ta.value.trim() && ta.value.trim() !== n.text) { n.text = ta.value.trim(); n.updated = nowIso(); persist(); }
      else renderNotes();
    };
    ta.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); done(true); }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(false); }
    });
    p.replaceWith(ta);
    ta.focus();
  }
  function deleteNote(btn, n) {
    if (btn.dataset.armed) {
      S.notes = S.notes.filter(x => x.id !== n.id);
      persist();
      return;
    }
    btn.dataset.armed = '1';
    btn.textContent = 'Confirm delete';
    setTimeout(() => { if (btn.isConnected) { delete btn.dataset.armed; btn.textContent = 'Delete'; } }, 3000);
  }
  function toggleShotFilter() {
    const s = shotAt(vG.currentTime);
    S.filter = S.filter === 'all' && s ? s.id : 'all';
    showPanel('notes');
    renderNotes();
  }
  $('#note-filter').addEventListener('change', e => { S.filter = e.target.value; renderNotes(); });

  // ------------------------------------------------------------------ notes: ledger, export, import
  async function sendLedger(ids) {
    if (!(S.ledger && S.ledger.ok)) { paintLedgerLine(); return; }
    await saveDisk();
    try {
      const r = await api('/api/ledger', { ids });
      const byId = new Map(r.doc.notes.map(n => [n.id, n]));
      S.notes.forEach(n => { const d = byId.get(n.id); if (d) n.sent = d.sent; });
      r.results.forEach(x => { S.results[x.id] = x; });
      const last = r.results[r.results.length - 1];
      const bad = r.results.filter(x => !x.ok).length;
      paintLedgerLine(bad ? `${bad} refused; see the note.` : last ? `fp: ${last.line}` : '');
    } catch (e) {
      paintLedgerLine(`Send failed: ${e.message}`);
    }
    renderNotes();
  }
  function sendAll() {
    const ids = S.notes.filter(n => !n.sent || (n.updated && n.updated > (n.sent.date || ''))).map(n => n.id);
    if (!ids.length) { paintLedgerLine('Every note is already in the ledger.'); return; }
    sendLedger(ids);
  }
  function download(name, text, type) {
    const a = h('a', { href: URL.createObjectURL(new Blob([text], { type })), download: name });
    document.body.append(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
  }
  const exportJson = () => download(`${NOTES_NAME}.json`, JSON.stringify(doc(), null, 1) + '\n', 'application/json');
  function exportMd() {
    const L = [`# Notes: ${D.title}`, '', `${D.width}x${D.height}, ${FPS} fps, ${DUR.toFixed(3)} s (${FRAMES} frames).`, ''];
    for (const n of S.notes) L.push(`- [${where(n)}] ${n.text.replace(/\s+/g, ' ')}${n.by !== 'director' ? ` (${n.by})` : ''}`);
    if (!S.notes.length) L.push('- (no notes)');
    if (D.beats.length) {
      L.push('', '## Beats', '');
      for (const b of D.beats) {
        const st = S.beats[b.n] || {};
        const seen = st.frame ? `; seen at ${tc(st.t)} f${st.frame}` : '';
        L.push(`- [${st.reads ? 'x' : ' '}] ${b.n}. ${b.text}${b.conceit ? ` [${b.conceit_key}: ${b.conceit}]` : ''} (${b.shot || 'no shot'}${seen})`);
      }
    }
    download(`${NOTES_NAME}.md`, L.join('\n') + '\n', 'text/markdown');
  }
  $('#import-file').addEventListener('change', async e => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    try {
      const d = JSON.parse(await f.text());
      if (!Array.isArray(d.notes)) throw new Error('no notes list');
      const have = new Set(S.notes.map(n => n.id));
      const add = d.notes.filter(n => n && typeof n.id === 'string' && !have.has(n.id) && typeof n.t === 'number');
      S.notes.push(...add);
      for (const [k, v] of Object.entries(d.beats || {})) if (!S.beats[k]) S.beats[k] = v;
      persist();
      setStore(`Imported ${add.length} note${add.length === 1 ? '' : 's'} from ${f.name}.`, 'good');
    } catch (err) {
      setStore(`Import failed: ${f.name} is not a notes file (${err.message}).`, 'warn');
    }
  });

  // ------------------------------------------------------------------ beats checklist
  function markBeat(n) {
    const f = frameAt(vG.currentTime);
    S.beats[n] = { reads: true, frame: f, t: timeOf(f), layer: layerLabel(), date: nowIso() };
    persist();
  }
  function markNextBeat() {
    const s = shotAt(vG.currentTime);
    const b = D.beats.find(x => x.shot === (s && s.id) && !(S.beats[x.n] && S.beats[x.n].frame));
    if (!D.beats.length) { showPanel('beats'); return; }
    if (!b) { showPanel('beats'); $('#beats-body').dataset.msg = `Every beat of ${s ? s.id : 'this shot'} is marked.`; renderBeats(); return; }
    markBeat(b.n);
    showPanel('beats');
  }
  function renderBeats() {
    const box = $('#beats-body');
    box.textContent = '';
    if (!D.beats.length) {
      box.append(h('li', { class: 'muted', text: D.kind === 'blockout'
        ? 'No beats: the site was built without the plan (blockout_run passes --shots as --plan).' : 'No beats in shots.json.' }));
      return;
    }
    if (box.dataset.msg) { box.append(h('li', { class: 'muted', text: box.dataset.msg })); delete box.dataset.msg; }
    for (const b of D.beats) {
      const st = S.beats[b.n] || {};
      const cb = h('input', { type: 'checkbox', checked: !!st.reads, 'aria-label': `Beat ${b.n} reads on screen` });
      cb.addEventListener('change', () => { S.beats[b.n] = Object.assign({}, st, { reads: cb.checked, date: nowIso() }); persist(); });
      box.append(h('li', { class: st.reads ? 'reads' : '' },
        h('div', { class: 'head' }, h('span', { class: 'n', text: String(b.n) }),
          b.shot ? h('a', { class: 'seek', href: '#', dataset: { shot: b.shot }, text: b.shot }) : 'no shot',
          b.added ? h('span', { class: 'added', text: 'added beat' }) : null),
        h('p', { text: b.text }),
        b.conceit ? h('p', { class: 'conceit', text: `${b.conceit_key}: ${b.conceit}` }) : null,
        h('div', { class: 'acts' },
          h('label', { class: 'inline' }, cb, b.conceit ? `reads on screen as the ${b.conceit_key}` : 'reads on screen'),
          h('button', { type: 'button', onclick: () => markBeat(b.n), title: 'Store the current frame as where this beat reads (B marks the next one)' }, 'Mark at this frame'),
          st.frame ? h('a', { class: 'seek', href: '#', dataset: { frame: st.frame }, text: `seen at ${tc(st.t)} f${st.frame}` }) : null)));
    }
  }

  // ------------------------------------------------------------------ panels
  function showPanel(name) {
    PANELS.forEach(p => { $('#p-' + p).hidden = p !== name; });
    $$('.tabs [data-panel]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.panel === name)));
    try { localStorage.setItem('review-panel', name); } catch (e) { /* convenience only */ }
  }
  function renderDocs() {
    const pick = $('#doc-pick'), body = $('#doc-body');
    pick.textContent = '';
    if (!D.docs.length) { body.textContent = 'No sheet in this version folder.'; return; }
    D.docs.forEach((d, i) => pick.append(h('button', { type: 'button', 'aria-pressed': String(i === S.doc),
      onclick: () => { S.doc = i; renderDocs(); } }, d.title)));
    body.innerHTML = D.docs[Math.min(S.doc, D.docs.length - 1)].html;
  }
  function renderAudit() {
    $('#audit-body').innerHTML = `<p class="muted">From ${D.audit.name}. Click a shot, frame or time to go there.</p>` + D.audit.html;
  }
  function renderStills() {
    const box = $('#stills-body');
    box.textContent = '';
    if (!D.stills.length) { box.append(h('p', { class: 'muted', text: 'No stills in this version folder.' })); return; }
    let group = null;
    for (const s of D.stills) {
      if (s.group !== group) {
        group = s.group;
        box.append(h('p', { class: 'group-title', text: group === 'events' ? 'Event frames' : 'Shots' }));
      }
      box.append(h('div', { class: 'still-wrap' },
        h('button', { type: 'button', class: 'still', dataset: { frame: s.frame }, title: `Go to frame ${s.frame}` },
          h('img', { src: href(s.src), alt: s.label, loading: 'lazy' }), h('span', { text: s.label })),
        h('button', { type: 'button', class: 'zoom', title: 'Open full size', onclick: () => lightbox(s.src, s.label) }, '⤢')));
    }
  }
  function renderImages() {
    const box = $('#images-body');
    box.textContent = '';
    const m = D.match;   // the pre-vis match frame: the location still beside the grey set from the still's camera
    if (m) {
      box.append(h('section', { class: 'match', 'aria-label': 'Match frame' },
        h('h3', { text: 'Match frame' }),
        h('button', { type: 'button', onclick: () => lightbox(m.src, 'Match frame'), title: 'Open full size' },
          h('img', { src: href(m.src), alt: 'Match frame: the location still, the grey set from its camera, and the two blended', loading: 'lazy' })),
        h('p', { class: 'stamp mono', text: m.stamp }),
        m.image ? h('p', { class: 'muted', text: `Location still: ${m.image}` }) : null));
    }
    if (!D.images.length) { if (!m) box.append(h('p', { class: 'muted', text: 'No sheets in this version folder.' })); return; }
    for (const im of D.images) {
      box.append(h('button', { type: 'button', onclick: () => lightbox(im.src, im.label), title: 'Open full size' },
        h('img', { src: href(im.src), alt: im.label, loading: 'lazy' }), h('span', { text: `${im.label} (${im.src})` })));
    }
  }
  function renderCompare() {
    const sel = $('#cmp-pick'), body = $('#cmp-body');
    const keep = S.cmp;
    sel.textContent = '';
    if (!S.versions.length) {
      sel.append(h('option', { value: '', text: 'no other version' }));
      sel.disabled = true; $('#b-compare').disabled = true;
      body.innerHTML = '';
      body.append(h('p', { class: 'muted', text: D.kind === 'previs'
        ? 'No other pre-vis version folder beside this one yet.' : 'No other blockout version in this folder yet.' }));
      return;
    }
    sel.disabled = false; $('#b-compare').disabled = false;
    S.versions.forEach(v => sel.append(h('option', { value: v.label, text: `${v.label} (${v.seconds.toFixed(2)} s, ${v.shots.length} shots)` })));
    S.cmp = keep && S.versions.some(v => v.label === keep) ? keep : S.versions[S.versions.length - 1].label;
    sel.value = S.cmp;
    const v = cmpVersion(), mine = new Map(D.shots.map(s => [s.id, s])), theirs = new Map(v.shots.map(s => [s.id, s]));
    const ids = [...new Set([...D.shots.map(s => s.id), ...v.shots.map(s => s.id)])];
    const cell = s => s ? `f${s.start}-${s.end} · ${(s.end_s - s.start_s).toFixed(2)} s · ${s.lens || ''}` : '(none)';
    const rows = ids.map(id => {
      const a = mine.get(id), b = theirs.get(id);
      const same = a && b && a.start === b.start && a.end === b.end && (a.lens || '') === (b.lens || '');
      return h('tr', { class: (a ? 'seekrow ' : '') + (same ? '' : 'changed'), tabindex: a ? '0' : null, dataset: a ? { shot: id } : {} },
        h('td', { text: id }), h('td', { text: cell(a) }), h('td', { text: cell(b) }), h('td', { text: same ? '' : 'changed' }));
    });
    body.textContent = '';
    body.append(h('p', { text: `This ${D.version}: ${DUR.toFixed(3)} s, ${FRAMES} frames. ${v.label}: ${v.seconds.toFixed(3)} s, ${v.frames} frames.` }),
      h('table', {}, h('thead', {}, h('tr', {}, h('th', { text: 'Shot' }), h('th', { text: D.version }), h('th', { text: v.label }), h('th', { text: '' }))),
        h('tbody', {}, rows)));
  }
  $('#cmp-pick').addEventListener('change', e => { S.cmp = e.target.value; if (S.mode === 'compare') loadCmp(); else renderCompare(); });
  $('#b-compare').addEventListener('click', () => setMode(S.mode === 'compare' ? 'single' : 'compare'));

  function lightbox(src, label) {
    $('#lb-img').src = href(src);
    $('#lb-img').alt = label;
    $('#lb-cap').textContent = `${label} (${src})`;
    $('#lightbox').hidden = false;
    $('#lb-close').focus();
  }
  const closeLightbox = () => { $('#lightbox').hidden = true; };
  $('#lb-close').addEventListener('click', closeLightbox);
  $('#lightbox').addEventListener('click', e => { if (e.target.id === 'lightbox') closeLightbox(); });

  // ------------------------------------------------------------------ keyboard + help
  const KEYS = [
    ['Playback', [['Space or K', 'play / pause'], ['Left / Right', 'one frame back / forward (pauses)'],
                  ['Shift+Left / Shift+Right', 'ten frames back / forward'], ['Up / Down (PageUp / PageDown)', 'previous / next shot, to its first frame'],
                  ['Home / End', 'first / last frame'], ['1 2 3 4', 'speed 0.25x, 0.5x, 1x, 2x'], ['[ / ]', 'slower / faster'],
                  ['L', 'loop the current shot (again to stop)'], ['M', 'sound on / off (muted at start)']]],
    ['Picture', [['C', 'characters on / off, swapped while playing'], ['S', 'side by side: with and without characters'],
                 ['V', 'compare with another version beside this one (on / off)'], ['Shift+V', 'compare with the next version']]],
    ['Notes', [['N', 'add a note at this frame (captures the visible picture)'], ['Enter / Shift+Enter', 'save the note / new line'],
               ['Esc', 'cancel the note, close a panel'], ['F', 'show only the current shot\'s notes (again for all)'],
               ['B', 'mark the next unmarked beat of this shot at this frame'], ['E / Shift+E', 'export notes.json / notes.md'],
               ['I', 'import a notes.json'], ['G', 'send every unsent note to the ledger (served only)']]],
    ['Panels', [['Shift+1 ... Shift+7', 'Notes, Sheet, Audit, Stills, Images, Beats, Compare'], ['? or H', 'this help'],
                ['Tab / Shift+Tab, Enter', 'reach and press any button, shot, still, seek link or table row']]],
    ['Mouse', [['click the timeline', 'seek; drag to scrub. Yellow pins are notes, blue diamonds marked beats, purple ticks keyed events'],
               ['click a shot, still, time or frame', 'go there']]],
  ];
  function buildHelp() {
    const t = $('#help-keys');
    for (const [sec, rows] of KEYS) {
      t.append(h('tr', { class: 'sec' }, h('td', { colspan: '2', text: sec })));
      rows.forEach(([k, d]) => t.append(h('tr', {}, h('td', {}, h('kbd', { text: k })), h('td', { text: d }))));
    }
  }
  const openHelp = () => { $('#help').hidden = false; $('#help-close').focus(); };
  const closeHelp = () => { $('#help').hidden = true; };
  $('#btn-help').addEventListener('click', openHelp);
  $('#help-close').addEventListener('click', closeHelp);

  function seekFromEl(a) {
    if (a.dataset.t !== undefined) seek(+a.dataset.t);
    else if (a.dataset.frame !== undefined) seekFrame(+a.dataset.frame);
    else if (a.dataset.shot !== undefined) seekShot(a.dataset.shot);
  }
  document.addEventListener('click', e => {
    const a = e.target.closest('[data-t],[data-frame],[data-shot]');
    if (a && !a.closest('.scrub') && !a.closest('.scrub-shots')) {
      if (a.tagName === 'A') e.preventDefault();
      seekFromEl(a);
    }
    const b = e.target.closest('button');
    if (b && e.detail > 0) b.blur();  // after a mouse click, Space plays again instead of re-pressing the button
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      if (!$('#help').hidden) closeHelp();
      else if (!$('#lightbox').hidden) closeLightbox();
      else if (!composer.hidden) closeComposer();
      return;
    }
    if (!$('#help').hidden || !$('#lightbox').hidden) return;
    const t = e.target, tag = t.tagName;
    if (tag === 'TEXTAREA' || tag === 'SELECT' || (tag === 'INPUT' && t.type !== 'checkbox')) return;
    if ((e.key === ' ' || e.key === 'Enter') && (['BUTTON', 'A', 'INPUT', 'SUMMARY'].includes(tag) || t.classList.contains('seekrow'))) {
      if (e.key === 'Enter' && t.classList.contains('seekrow')) { e.preventDefault(); seekFromEl(t); }
      return;  // let the focused control take its own key
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.shiftKey && /^Digit[1-7]$/.test(e.code)) { e.preventDefault(); showPanel(PANELS[+e.code.slice(5) - 1]); return; }
    const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    const act = {
      ' ': togglePlay, k: togglePlay,
      ArrowLeft: () => step(e.shiftKey ? -10 : -1), ArrowRight: () => step(e.shiftKey ? 10 : 1),
      ArrowUp: () => shotStep(-1), PageUp: () => shotStep(-1), ArrowDown: () => shotStep(1), PageDown: () => shotStep(1),
      Home: () => seek(0), End: () => seekFrame(FRAMES),
      1: () => setSpeed(0), 2: () => setSpeed(1), 3: () => setSpeed(2), 4: () => setSpeed(3),
      '[': () => setSpeed(S.speed - 1), ']': () => setSpeed(S.speed + 1),
      l: toggleLoop, c: () => setChars(!S.chars), s: () => setMode(S.mode === 'side' ? 'single' : 'side'),
      v: () => (e.shiftKey ? nextCmp() : setMode(S.mode === 'compare' ? 'single' : 'compare')),
      m: toggleSound, n: openComposer, b: markNextBeat, f: toggleShotFilter,
      e: () => (e.shiftKey ? exportMd() : exportJson()), i: () => $('#import-file').click(), g: sendAll,
      '?': openHelp, h: openHelp,
    }[k];
    if (act) { e.preventDefault(); act(); }
  });

  // ------------------------------------------------------------------ wire buttons, then start
  $('#b-play').addEventListener('click', togglePlay);
  $('#b-back').addEventListener('click', e => step(e.shiftKey ? -10 : -1));
  $('#b-fwd').addEventListener('click', e => step(e.shiftKey ? 10 : 1));
  $('#b-prev-shot').addEventListener('click', () => shotStep(-1));
  $('#b-next-shot').addEventListener('click', () => shotStep(1));
  $$('[data-speed]').forEach(b => b.addEventListener('click', () => setSpeed(+b.dataset.speed)));
  $('#b-loop').addEventListener('click', toggleLoop);
  $('#b-sound').addEventListener('click', toggleSound);
  $('#b-chars').addEventListener('click', () => setChars(!S.chars));
  $('#b-side').addEventListener('click', () => setMode(S.mode === 'side' ? 'single' : 'side'));
  $('#b-note').addEventListener('click', openComposer);
  $('#b-export').addEventListener('click', exportJson);
  $('#b-export-md').addEventListener('click', exportMd);
  $('#b-import').addEventListener('click', () => $('#import-file').click());
  $('#b-send-all').addEventListener('click', sendAll);
  $$('.tabs [data-panel]').forEach(b => b.addEventListener('click', () => showPanel(b.dataset.panel)));

  async function refreshLive() {
    try { S.versions = await api('/api/versions'); renderCompare(); } catch (e) { /* the built list stands */ }
    try { const docs = await api('/api/docs'); if (Array.isArray(docs) && docs.length) { D.docs = docs; renderDocs(); } } catch (e) { /* built copy */ }
  }

  document.title = `Review: ${D.title}`;
  $('#title').textContent = D.title;
  if (!D.clips.env) {
    $('#b-chars').disabled = true; $('#b-side').disabled = true;
    setReason('env', `Characters toggle off: ${D.clips.env_reason}.`);
  }
  if (!D.clips.audio) { $('#b-sound').disabled = true; setReason('audio', `Sound: ${D.clips.audio_reason}.`); }
  buildShots(); buildHelp(); renderDocs(); renderAudit(); renderStills(); renderImages(); renderCompare();
  setSpeed(2); paintPlay(); paintStatus();
  let first = 'notes';
  try { first = localStorage.getItem('review-panel') || 'notes'; } catch (e) { /* convenience only */ }
  showPanel(PANELS.includes(first) ? first : 'notes');
  loadNotes().then(() => { if (SERVED) refreshLive(); });
  requestAnimationFrame(tick);

  // a handle for checks from the browser console or a test driver (the page itself never reads it)
  window.REVIEW = { D, S, vG, vE, vC, aud, seek, seekShot, frameAt };
})();
