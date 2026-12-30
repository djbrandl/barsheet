// A chat video shown beside the shot frame. "Beside shot" under a video in the chat puts it in the viewport
// to the right of the shot frame, the two the same height and centred together (viewport.layout places
// both), hides the chat and switches to shot view. The video follows the timeline (videoclock.js): play, pause
// and scrub move it with the playhead. Muted, as the timeline's audio track already plays. The × closes it and
// brings the chat back. A video with an original (an upscale) gets a Wipe / Beside shot switch under the pair.

import { h, button, segmented } from './ui/kit.js';
import { store } from './store.js';
import { followTimeline, playThrough } from './videoclock.js';

export function mountBeside(stage) {
  const video = h('video', { muted: true, playsInline: true, preload: 'auto' });
  video.muted = true;
  const close = button({ icon: 'close', kind: 'ghost', title: 'Close video and show the chat', onClick: () => hide() });
  close.classList.add('beside-close');
  close.setAttribute('aria-label', 'Close video and show the chat');
  const label = h('div.beside-label');
  const el = h('div.beside', { hidden: true }, video, close, label);
  stage.append(el);
  // Wipe / Beside shot, under the pair, for a video that carries its original (an upscale)
  let current = null;
  const api = { onWipe: null };
  const views = segmented({ value: 'beside', options: [{ value: 'wipe', label: 'Wipe', icon: 'wipe' }, { value: 'beside', label: 'Beside shot', icon: 'columns' }],
    onChange: (v) => { if (v === 'wipe' && current?.compare) { views.value = 'beside'; api.onWipe?.(current); } } });
  const switchEl = h('div.cc-panel.view-switch', { hidden: true }, views);
  stage.append(switchEl);

  /** Show a video beside the shot. Reads its size first so the layout can pair it with the frame. */
  let pending = null; // the url being loaded: the latest pick wins over one still loading
  let loaded = null;  // the url the player holds now
  function show(file) {
    const { url, name } = file;
    current = file;
    if (store.state.beside?.url === url && !pending && loaded === url) { store.set({ view: 'shot', chat: false }); return; }
    if (pending === url) return;
    pending = url;
    video.src = url;
    label.textContent = name || '';
    video.onloadedmetadata = () => {
      if (pending !== url) return;
      pending = null; loaded = url;
      const aspect = video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 9 / 16;
      store.set({ beside: { url, name, aspect, compare: !!file.compare }, view: 'shot', chat: false });
      playThrough(video.duration);
      sync(true);
    };
    video.onerror = () => {
      if (pending !== url) return;
      pending = null;
      store.emit('error', `couldn't load ${name || 'the video'}`);
      // keep showing the video that was there: load it again and pick up at the playhead
      const cur = store.state.beside;
      if (cur) { pending = cur.url; video.src = cur.url; label.textContent = cur.name || ''; video.onloadedmetadata = () => { if (pending !== cur.url) return; pending = null; loaded = cur.url; sync(); }; video.onerror = () => { if (pending === cur.url) pending = null; }; video.load(); }
    };
    loaded = null;
    video.load();
  }
  function hide() {
    pending = null; loaded = null; current = null;
    if (!store.state.beside) return;
    video.pause();
    video.removeAttribute('src'); video.load();
    store.set({ beside: null, chat: true });
  }

  // the timeline drives the video (videoclock.js)
  const sync = followTimeline(video, () => !!store.state.beside);

  return Object.assign(api, {
    el, show, hide,
    /** viewport.layout() calls this with the video's rect (or null to hide it) and where the view switch goes. */
    place(r, at) {
      el.hidden = !r;
      if (r) Object.assign(el.style, { left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, height: `${r.h}px` });
      switchEl.hidden = !(r && at && current?.compare);
      if (!switchEl.hidden) Object.assign(switchEl.style, { left: `${at.x}px`, top: `${at.y}px` });
    },
  });
}
