// Wipe compare: two versions of a video over the canvas area, one each side of a line you drag. "Compare"
// under a chat video that carries a before version (canvas say --attach after.mp4 --compare before.mp4, e.g. an
// upscale) opens it, and so does Wipe on the switch under Beside shot. It covers the canvas area (left of the
// chat, above the timeline) and has no transport of its own: like Beside shot it follows the timeline
// (videoclock.js), so play, pause and scrub there move both videos, and switching between the two views keeps
// the moment. Muted, as the timeline's audio track plays. Drag to move the line, scroll to zoom where the pointer
// is, Shift-drag or right-drag to pan, double-click or 0 to fit; Esc or × closes it.

import { h, button, icon, segmented } from './ui/kit.js';
import { followTimeline, playThrough } from './videoclock.js';

export function mountCompare(stage) {
  const vid = () => { const v = h('video', { muted: true, playsInline: true, preload: 'auto' }); v.muted = true; return v; };
  const vBefore = vid(), vAfter = vid();
  const inner = (v) => h('div.compare-inner', {}, v);
  const after = h('div.compare-layer', {}, inner(vAfter));
  const before = h('div.compare-layer.compare-before', {}, inner(vBefore));
  // The handle: a hairline down the whole view, and a grip fixed at its middle.
  const knob = h('div.compare-knob', { 'aria-hidden': 'true' }, icon('chevronLeft'), icon('chevronRight'));
  const line = h('div.compare-line', {}, knob);
  const labelB = h('div.compare-label.compare-label--before');
  const labelA = h('div.compare-label.compare-label--after');
  const closeBtn = button({ icon: 'close', kind: 'ghost', title: 'Close (Esc)', onClick: () => hide() });
  closeBtn.classList.add('compare-close');
  closeBtn.setAttribute('aria-label', 'Close the comparison');
  // zoomed in: how far, and a click fits it again (so does double-click or 0)
  const zoomBtn = h('button.cc-mono.compare-zoom', { type: 'button', hidden: true, title: 'Fit (0 or double-click)', onClick: () => setZoom(1, 0, 0) });
  const view = h('div.compare-view', { title: 'Drag: move the line · scroll: zoom · Shift-drag: pan · double-click: fit' }, after, before, line, labelB, labelA, zoomBtn, closeBtn);
  for (const b of [closeBtn, zoomBtn]) b.addEventListener('pointerdown', (e) => e.stopPropagation());

  // Wipe / Beside shot, bottom centre under the video, as under Beside shot (main.js wires onBeside)
  let afterFile = null;
  const views = segmented({ value: 'wipe', options: [{ value: 'wipe', label: 'Wipe', icon: 'wipe' }, { value: 'beside', label: 'Beside shot', icon: 'columns' }],
    onChange: (v) => { if (v === 'beside') { views.value = 'wipe'; api.onBeside?.(afterFile); } } });
  const switchEl = h('div.cc-panel.view-switch.compare-switch', {}, views);
  const el = h('div.compare', { hidden: true, role: 'dialog', 'aria-label': 'Compare videos' }, view, switchEl);
  stage.append(el);

  let zoom = 1, px = 0, py = 0, drag = null, last = null;
  const inners = [...el.querySelectorAll('.compare-inner')];
  function setSplit(f) {
    const split = Math.min(1, Math.max(0, f));
    before.style.clipPath = `inset(0 ${(1 - split) * 100}% 0 0)`;
    line.style.left = `${split * 100}%`;
  }
  function setZoom(z, x, y) {
    zoom = z; px = x; py = y;
    if (zoom <= 1.001) { zoom = 1; px = py = 0; }
    for (const n of inners) n.style.transform = `translate(${px}px, ${py}px) scale(${zoom})`;
    zoomBtn.hidden = zoom === 1;
    zoomBtn.textContent = `${zoom < 10 ? zoom.toFixed(1) : Math.round(zoom)}× · Fit`;
  }

  view.addEventListener('contextmenu', (e) => e.preventDefault());
  view.addEventListener('pointerdown', (e) => {
    view.setPointerCapture(e.pointerId);
    drag = e.shiftKey || e.button !== 0 ? 'pan' : 'wipe';
    last = [e.clientX, e.clientY];
    view.classList.toggle('is-panning', drag === 'pan');
    view.classList.toggle('is-wiping', drag === 'wipe');
    if (drag === 'wipe') wipeTo(e.clientX);
  });
  view.addEventListener('pointermove', (e) => {
    if (drag === 'wipe') wipeTo(e.clientX);
    else if (drag === 'pan') { setZoom(zoom, px + e.clientX - last[0], py + e.clientY - last[1]); last = [e.clientX, e.clientY]; }
  });
  const end = () => { drag = null; view.classList.remove('is-panning', 'is-wiping'); };
  view.addEventListener('pointerup', end);
  view.addEventListener('pointercancel', end);
  view.addEventListener('dblclick', () => setZoom(1, 0, 0));
  const wipeTo = (x) => { const r = view.getBoundingClientRect(); setSplit(r.width ? (x - r.left) / r.width : 0.5); };
  view.addEventListener('wheel', (e) => {
    e.preventDefault();
    const r = view.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    const z = Math.min(16, Math.max(1, zoom * Math.exp(-e.deltaY * 0.0015)));
    setZoom(z, mx - (mx - px) * z / zoom, my - (my - py) * z / zoom);
  }, { passive: false });

  // Both videos follow the timeline; the before one is also held to the after one's frame while they play.
  const isOpen = () => !el.hidden;
  const syncAfter = followTimeline(vAfter, isOpen);
  const syncBefore = followTimeline(vBefore, isOpen);
  let raf = 0;
  function tick() {
    if (!vAfter.paused && Math.abs(vBefore.currentTime - vAfter.currentTime) > 0.04) vBefore.currentTime = vAfter.currentTime;
    raf = requestAnimationFrame(tick);
  }
  vAfter.addEventListener('loadedmetadata', () => { if (isOpen()) { playThrough(vAfter.duration); syncAfter(); } });
  vBefore.addEventListener('loadedmetadata', () => { if (isOpen()) syncBefore(); });

  // Space and the arrow keys are the timeline's (main.js); the wipe only takes Esc and 0.
  function onKey(e) {
    if (el.hidden || e.target.closest?.('input, textarea, select, [contenteditable]')) return;
    if (e.key === 'Escape') hide();
    else if (e.key === '0' && !e.metaKey && !e.ctrlKey) setZoom(1, 0, 0);
    else return;
    e.preventDefault(); e.stopImmediatePropagation();
  }
  addEventListener('keydown', onKey, true);

  /** The canvas area: the window left of the chat and above the timeline. */
  function place() {
    if (el.hidden) return;
    const chat = document.getElementById('prompt'), tl = document.getElementById('timeline');
    const cr = chat && chat.offsetWidth && !chat.querySelector('.chat')?.hidden ? chat.getBoundingClientRect() : null;
    const right = cr && cr.width < innerWidth / 2 ? cr.left - 12 : innerWidth;
    const bottom = tl ? tl.getBoundingClientRect().top - 12 : innerHeight;
    const top = 52; // clear of the top-right menu, the same top margin as the shot frame
    Object.assign(el.style, { left: '12px', top: `${top}px`, width: `${Math.max(200, right - 12)}px`, height: `${Math.max(160, bottom - top)}px` });
  }
  addEventListener('resize', place);

  /** Open the comparison: before on the left of the line, after on the right, at the playhead. */
  function show({ before: b, after: a }) {
    afterFile = a;
    switchEl.hidden = !api.onBeside;
    vBefore.src = b.url; vAfter.src = a.url;
    labelB.textContent = b.label || b.name || 'Before';
    labelA.textContent = a.label || a.name || 'After';
    el.hidden = false;
    document.body.classList.add('is-comparing'); // the shot frame's outline would show around the wipe
    setSplit(0.5); setZoom(1, 0, 0); place();
    cancelAnimationFrame(raf); tick();
    requestAnimationFrame(place);
  }
  function hide() {
    if (el.hidden) return;
    el.hidden = true;
    document.body.classList.remove('is-comparing');
    vAfter.pause(); vBefore.pause();
    for (const v of [vAfter, vBefore]) { v.removeAttribute('src'); v.load(); }
    cancelAnimationFrame(raf);
  }
  const api = { el, show, hide, place, onBeside: null, get open() { return !el.hidden; } };
  return api;
}
