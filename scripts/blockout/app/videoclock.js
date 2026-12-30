// A video of the timeline (a render or an export) driven by the timeline: where the playhead is, in seconds of
// the video, and keeping a <video> there while the timeline plays, pauses and scrubs. Beside shot and the wipe
// compare both use it, so the timeline at the bottom is their only transport.
// A render of the whole timeline lines up with every shot in order; a video as long as the active shot alone
// (a single-shot export) lines up with that shot.

import { store } from './store.js';
import { shotList } from '/core/doc.js';

/** Does a video this long cover the whole timeline of several shots (rather than one shot)? */
export function spansShots(dur) {
  const doc = store.doc;
  if (!doc) return false;
  const shots = shotList(doc);
  const total = shots.reduce((a, s) => a + s.timeline.duration, 0);
  return shots.length > 1 && !(Math.abs(dur - doc.timeline.duration) < 0.1 && Math.abs(dur - total) >= 0.1);
}

/** Where the playhead is, in seconds of a video `dur` seconds long. */
export function videoTime(dur) {
  const doc = store.doc, t = store.state.time;
  if (!doc || !spansShots(dur)) return t;
  let before = 0;
  for (const s of shotList(doc)) { if (s.active) break; before += s.timeline.duration; }
  return before + t;
}

/** Keep `video` at the playhead: playing, let it run and pull it back only when it drifts; paused, hold the frame. */
export function follow(video, force = false) {
  if (!video.duration) return;
  const want = Math.min(videoTime(video.duration), Math.max(0, video.duration - 0.001));
  if (store.state.playing && want < video.duration - 0.05) {
    if (video.paused) { video.currentTime = want; video.play().catch(() => {}); }
    else if (force || Math.abs(video.currentTime - want) > 0.15) video.currentTime = want;
  } else {
    if (!video.paused) video.pause();
    if (force || Math.abs(video.currentTime - want) > 1e-3) video.currentTime = want;
  }
}

/** Follow the timeline while `active()` holds. Returns a function that re-syncs now. */
export function followTimeline(video, active) {
  const sync = (force) => { if (active()) follow(video, force); };
  store.on('state', (c) => { if (c.time || c.playing) sync(!!c.playing); });
  store.on('doc', () => sync(true));
  return () => sync(true);
}

/** A video of the whole timeline plays on through the cuts: turn Play all on while one is shown. */
export function playThrough(dur) {
  if (spansShots(dur) && !store.state.playAll) store.set({ playAll: true });
}
