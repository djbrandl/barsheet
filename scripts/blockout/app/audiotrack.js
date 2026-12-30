// The timeline's audio lane: the song as a waveform under the shots, with its beats, so that camera moves and cuts can be paced to it,
// and an Audio button in the bar for how loud it is here. Which song it is and where it starts are barsheet's.

import { h, button, slider, toggle as onOff, panel, icon } from './ui/kit.js';
import { store } from './store.js';
import { audio, trimOf } from './audio.js';

const fmtLen = (s) => (s >= 60 ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` : `${s.toFixed(1)} s`);

export function mountAudioTrack(root, { xA, aAt, axisEnd, scrubTo, spans, playheadA, cutXs, keyXs }) {
  const track = () => store.doc?.audio || null;
  const op = (patch, label) => store.op({ op: 'audio', ...patch }, label).catch(() => {});

  // ---------- bar button ----------
  const btnLabel = h('span.tl-audio-name');
  const btn = h('button.cc-btn.tl-audiobtn', { type: 'button', onClick: () => pop.toggle() }, icon('music'), btnLabel);

  // ---------- lane ----------
  // The lane runs on the action-time axis the shots share (xA: action time → px, aAt: px → action time).
  // The clip is the trimmed part of the file; what is trimmed away shows faintly either side of it.
  const lane = h('canvas.tl-audio', { hidden: true });
  const ctx = lane.getContext('2d');
  let scrubbing = false;
  const fileLen = (a) => audio.buffer?.duration ?? a?.length ?? null;
  /** The track as it is drawn. */
  const live = () => {
    const a = track();
    if (!a) return null;
    const len = fileLen(a), { inT, outT } = trimOf(a, len ?? undefined);
    return { a, offset: a.offset, inT, outT, len };
  };

  lane.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || !track()) return;
    lane.setPointerCapture(e.pointerId);
    scrubbing = true;
    store.set({ playing: false });
    scrubTo(e.offsetX, e);
  });
  lane.addEventListener('pointermove', (e) => { if (scrubbing) scrubTo(e.offsetX, e); });
  lane.addEventListener('pointerup', () => { scrubbing = false; });

  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  function draw() {
    const v = live();
    if (!v || lane.hidden) return;
    const { a } = v;
    const dpr = devicePixelRatio || 1, W = lane.clientWidth, H = lane.clientHeight;
    if (!W || !H) return;
    if (lane.width !== Math.round(W * dpr) || lane.height !== Math.round(H * dpr)) { lane.width = Math.round(W * dpr); lane.height = Math.round(H * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const dim = css('--cc-text-dim'), faint = css('--cc-text-faint'), text = css('--cc-text'), accent = css('--cc-accent'), line = css('--cc-line');
    const mid = H / 2, left = xA(0), right = Math.min(W - 1, xA(axisEnd()));
    ctx.font = `10px ${css('--cc-font')}`; ctx.textBaseline = 'middle';
    // the header column, when the shots have one: the track's name
    if (left > 40) {
      ctx.fillStyle = a.muted ? faint : dim;
      const nm = a.name.replace(/\.[a-z0-9]+$/i, '');
      let label = nm; while (label.length > 1 && ctx.measureText(label).width > left - 26) label = label.slice(0, -1);
      ctx.fillText(label === nm ? label : `${label.trimEnd()}…`, 8, mid);
      ctx.fillStyle = line; ctx.fillRect(left - 14, 0, 1, H);
    }
    // each shot's span of the action, so the audio can be lined up with the cuts
    ctx.fillStyle = text;
    for (const sp of spans()) {
      const x0 = xA(sp.a0), x1 = xA(sp.a1);
      if (sp.active) { ctx.globalAlpha = 0.05; ctx.fillRect(x0, 0, x1 - x0, H); }
      ctx.globalAlpha = 0.18; ctx.fillRect(Math.round(x0), 0, 1, H); ctx.fillRect(Math.round(x1), 0, 1, H);
    }
    ctx.globalAlpha = 1;
    const peaks = audio.peaks, PR = audio.PEAK_RATE;
    if (peaks) {
      const len = peaks.length / PR;
      const c0 = Math.max(left, xA(v.offset + v.inT)), c1 = Math.min(right, xA(v.offset + Math.min(v.outT, len)));
      // the clip: a raised block with handles at its ends
      if (c1 > c0) {
        ctx.fillStyle = css('--cc-surface-solid'); ctx.globalAlpha = 0.7;
        ctx.fillRect(c0, 2, c1 - c0, H - 4); ctx.globalAlpha = 1;
      }
      for (let x = Math.ceil(left); x < right; x++) {
        const f0 = aAt(x) - v.offset, f1 = aAt(x + 1) - v.offset; // file time under this px
        if (f1 <= 0 || f0 >= len) continue;
        const i0 = Math.max(0, Math.floor(f0 * PR)), i1 = Math.min(peaks.length, Math.max(i0 + 1, Math.ceil(f1 * PR)));
        let m = 0; for (let i = i0; i < i1; i++) if (peaks[i] > m) m = peaks[i];
        const inClip = f1 > v.inT && f0 < v.outT;
        ctx.fillStyle = dim; ctx.globalAlpha = inClip ? 0.8 : 0.18;
        const hh = Math.max(0.5, m * (mid - 4));
        ctx.fillRect(x, mid - hh, 1, hh * 2);
      }
      ctx.globalAlpha = 1;
      drawBeats(v, left, right, H);
      if (xA(v.offset + v.outT) > right) { ctx.fillStyle = dim; ctx.fillText('›', right - 8, mid); } // runs on past the axis
    } else {
      ctx.fillStyle = faint;
      ctx.fillText(audio.error ? `Could not read ${a.name}: ${audio.error}` : `Reading ${a.name}…`, left + 6, mid);
    }
    if (a.muted) { ctx.fillStyle = css('--cc-surface-sunk'); ctx.globalAlpha = 0.55; ctx.fillRect(0, 0, W, H); ctx.globalAlpha = 1; }
    // the active shot's camera keys as ticks and its cuts as lines, so beats can be lined up with them
    ctx.fillStyle = faint;
    for (const x of keyXs()) ctx.fillRect(Math.round(x), 0, 1, 3);
    ctx.fillStyle = text; ctx.globalAlpha = 0.5;
    for (const x of cutXs()) ctx.fillRect(Math.round(x) - 0.25, 0, 1.5, H);
    ctx.globalAlpha = 1;
    // playhead
    ctx.fillStyle = accent;
    ctx.fillRect(Math.round(xA(playheadA())), 0, 1.5, H);
  }
  /**
   * The beat grid, when the track shows it: an accent tick at the top and bottom of the lane on each beat,
   * a longer one where a bar starts. Ticks outside the clip are faint; when the beats are too close to
   * read, only the bars are drawn.
   */
  function drawBeats(v, left, right, H) {
    if (!v.a.beats) return;
    const g = audio.grid();
    if (!g || !g.times.length) return;
    const step = xA(v.offset + g.beat) - xA(v.offset);
    const inBar = g.beats || 4;
    if (step * inBar < 8) return;
    const every = step < 6 ? inBar : 1;
    ctx.fillStyle = css('--cc-accent');
    const k0 = Math.max(0, Math.floor((aAt(left) - v.offset - g.times[0]) / g.beat) - 1);
    for (let k = k0; k < g.times.length; k++) {
      const t = g.times[k], x = Math.round(xA(v.offset + t));
      if (x > right) break;
      const bar = (((k - g.bar) % inBar) + inBar) % inBar === 0;
      if (x < left || (!bar && every > 1)) continue;
      const inClip = t >= v.inT - 1e-3 && t <= v.outT + 1e-3;
      const len = bar ? 7 : 4;
      ctx.globalAlpha = (inClip ? 1 : 0.3) * (bar ? 0.9 : 0.6);
      ctx.fillRect(x, 0, bar ? 1.5 : 1, len); ctx.fillRect(x, H - len, bar ? 1.5 : 1, len);
    }
    ctx.globalAlpha = 1;
  }
  new ResizeObserver(draw).observe(lane);
  audio.on(() => { draw(); pop.refresh(); });

  // ---------- settings popover ----------
  const pop = mountAudioSettings({ anchor: btn, op, live });

  function refresh() {
    const a = track();
    const show = !!a;
    if (lane.hidden === show) { lane.hidden = !show; document.body.classList.toggle('has-audio', show); }
    btnLabel.textContent = a ? a.name.replace(/\.[a-z0-9]+$/i, '') : 'Audio';
    btn.title = a ? `${a.name}${a.muted ? ' (muted)' : ''}: volume and beats` : '';
    btn.style.display = a ? '' : 'none';
    btn.classList.toggle('is-muted', !!a?.muted);
    if (!a && pop.open) pop.toggle(false);
    draw(); pop.refresh();
  }
  return { btn, lane, refresh, draw };
}

function mountAudioSettings({ anchor, op, live }) {
  const track = () => store.doc?.audio || null;
  const name = h('span.audio-file.cc-mono');
  const vol = slider({ min: 0, max: 2, step: 0.05, value: 1, precision: 2, onChange: (v) => op({ volume: v }, 'audio volume') });
  const mute = onOff({ title: 'Mute in playback and the export', onChange: (v) => op({ muted: v }, v ? 'mute audio' : 'unmute audio') });
  const beats = onOff({ title: 'Mark the beats on the audio lane (a tick per beat, a longer one per bar), from the film\'s tempo in barsheet, or found in the file where it has none', onChange: (v) => op({ beats: v }, v ? 'show beats' : 'hide beats') });
  const bpm = h('span.cc-label.cc-mono.audio-bpm');
  const foot = h('div.cc-label.cc-mono.shot-foot.audio-foot');

  const p = panel({ title: 'Audio', collapsible: false, actions: [button({ icon: 'close', kind: 'ghost', title: 'Close (Esc)', onClick: () => toggle(false) })] });
  p.classList.add('audio-pop');
  p.hidden = true;
  const rowEl = (label, ...c) => h('div.cc-row', {}, h('span.cc-label', {}, label), ...c);
  p.body.append(
    rowEl('File', name),
    rowEl('Volume', vol),
    rowEl('Mute', mute),
    rowEl('Beats', beats, bpm),
    h('div.cc-divider.cc-divider--h'),
    foot,
  );
  document.body.append(p);

  const api = { open: false, toggle, refresh };
  function place() { const r = anchor.getBoundingClientRect(); p.style.right = `${Math.max(12, innerWidth - r.right)}px`; }
  function toggle(on = p.hidden) {
    api.open = on; p.hidden = !on;
    anchor.classList.toggle('is-open', on);
    if (on) { place(); refresh(); }
  }
  function refresh() {
    const a = track(), v = live();
    if (!api.open || !a || !v) return;
    name.textContent = a.name; name.title = `${a.name} (scene audio/${a.file})`;
    const len = v.len;
    vol.set(a.volume ?? 1);
    mute.set(!!a.muted);
    beats.set(!!a.beats);
    const g = a.beats ? audio.grid() : null;
    bpm.textContent = !a.beats ? '' : g ? `${Math.round(g.tempo)} bpm` : audio.gridFound === false ? 'no steady beat' : audio.error ? '' : 'finding…';
    const n = store.doc.shots.length;
    const s2 = (t) => `${t < 0 ? '−' : ''}${Math.abs(t).toFixed(2)}`;
    foot.textContent = len
      ? `${fmtLen(len)} file · plays ${s2(v.offset + v.inT)}–${s2(v.offset + Math.min(v.outT, len))} s of the action${n > 1 ? `, across all ${n} shots` : ''}`
      : audio.error ? `could not read the file: ${audio.error}` : 'reading the file…';
  }
  addEventListener('pointerdown', (e) => { if (api.open && !p.contains(e.target) && !anchor.contains(e.target)) toggle(false); }, true);
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && api.open) { e.stopPropagation(); toggle(false); } }, true);
  addEventListener('resize', () => { if (api.open) place(); });
  return api;
}
