// barsheet: how a sound file looks: its loudness over time, read once per file and kept across visits, and drawn on a canvas.

import { h } from "./ui.js";

const PPS = 100; // peaks per second of sound
const MAX_PX = 8000;
const WAVES = new Map(); // "<url>|<bytes>" -> Promise<{dur, pps, peaks} | null>

/** The wave of a file; null when the browser cannot read it. `rate`: a lower one reads a long recording in less memory. */
export function waveFor(url, bytes, rate = 44100) {
  const key = `${url}|${bytes}`;
  if (!WAVES.has(key)) WAVES.set(key, decode(url, rate).catch(() => null));
  return WAVES.get(key);
}

async function decode(url, rate) {
  const OAC = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  if (!OAC) return null;
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) return null;
  const buf = await new OAC(1, 1, rate).decodeAudioData(await res.arrayBuffer());
  const n = Math.max(1, Math.ceil(buf.duration * PPS));
  const peaks = new Float32Array(n);
  const per = buf.sampleRate / PPS;
  for (let ch = 0; ch < Math.min(buf.numberOfChannels, 2); ch++) {
    const s = buf.getChannelData(ch);
    for (let i = 0; i < s.length; i++) {
      const k = Math.min(n - 1, Math.floor(i / per));
      const v = s[i] < 0 ? -s[i] : s[i];
      if (v > peaks[k]) peaks[k] = v;
    }
  }
  return { dur: buf.duration, pps: PPS, peaks };
}

/** The wave between two seconds of the file, `px` wide. `gain` makes a quiet one easier to see. */
export function drawWave(wave, from, to, px, { height = 40, gain = 1, colour = "#8a9099" } = {}) {
  const w = Math.max(1, Math.min(Math.round(px), MAX_PX));
  const c = h("canvas", { class: "tl-wave", width: w, height });
  const g = c.getContext("2d");
  const span = to - from;
  if (!g || !(span > 0)) return c;
  g.fillStyle = colour;
  for (let x = 0; x < w; x++) {
    const a = Math.floor((from + (x / w) * span) * wave.pps);
    const b = Math.max(a + 1, Math.floor((from + ((x + 1) / w) * span) * wave.pps));
    let m = 0;
    for (let i = a; i < b && i < wave.peaks.length; i++) if (wave.peaks[i] > m) m = wave.peaks[i];
    const y = Math.min(1, m * gain) * (height / 2);
    g.fillRect(x, height / 2 - y, 1, Math.max(1, y * 2));
  }
  return c;
}

const PAUSE_S = 0.45; // a silence this long stands between two things said
const HEAD_S = 0.08; // kept before the first sound of each, and after its last
const TAIL_S = 0.18;

/** The stretches somebody speaks in: [{in, out}], cut at the pauses. What counts as silence is measured in the file itself. */
export function stretches({ peaks, pps, dur }) {
  const sorted = Float32Array.from(peaks).sort();
  const at = (q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] || 0;
  const loud = at(0.95);
  if (loud < 0.003) return [];
  const least = Math.min(Math.max(at(0.1) * 2.5, loud * 0.08), loud * 0.35);
  const runs = [];
  for (let i = 0; i < peaks.length; i++) {
    if (peaks[i] < least) continue;
    const last = runs[runs.length - 1];
    if (last && (i - last.b) / pps < PAUSE_S) last.b = i;
    else runs.push({ a: i, b: i });
  }
  const said = runs.filter((r) => (r.b - r.a) / pps >= 0.12).map((r) => ({ in: r.a / pps, out: (r.b + 1) / pps }));
  return said.map((r, i) => {
    const before = i ? (said[i - 1].out + r.in) / 2 : 0;
    const after = i < said.length - 1 ? (r.out + said[i + 1].in) / 2 : dur;
    return { in: Math.max(before, r.in - HEAD_S), out: Math.min(after, r.out + TAIL_S) };
  });
}
