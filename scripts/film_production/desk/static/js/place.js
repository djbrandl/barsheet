// barsheet: where the director stands in a film: a scene, and in it a shot or a job. Storyboard, Runs, Pick and Cut are
// four ways to look at that place, so going from one to another keeps it. The address says it (a scene, scene:<id>,
// shot:<id>, or a job); what an address leaves out is what was chosen before, as long as it still fits.

import { stepHref } from "./nav.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const NOWHERE = { scene: null, shot: null, job: null };
let here = { key: "", ...NOWHERE };
const keyOf = (project, film) => `${project}\n${film}`;

/** {scene, shot, job}: ids, or null. */
export function placeIn(project, film) {
  return here.key === keyOf(project, film) ? { scene: here.scene, shot: here.shot, job: here.job } : { ...NOWHERE };
}

// The last page they were on in a film, kept over a restart: the Film page says where they stood.
const seenKey = (project, film) => `film-desk.last.${project}|${film}`;
/** {href, words, at}, or null. */
export function lastSeen(project, film) {
  try { return JSON.parse(localStorage.getItem(seenKey(project, film))); } catch { return null; }
}
export function see(project, film, href, words) {
  try { localStorage.setItem(seenKey(project, film), JSON.stringify({ href, words, at: new Date().toISOString() })); } catch { /* private mode: nothing is kept */ }
}

export function stand(project, film, at) {
  here = { key: keyOf(project, film), ...NOWHERE, ...at };
}

/** The job that carries a shot now, of jobs as the desk lists them ({shots, on_ladder, replaces}); the newest one wins. */
export const carrierOf = (jobs, shot) => arr(jobs).filter((j) => j.on_ladder && !j.replaces && arr(j.shots).includes(shot)).pop() || null;

const sceneOfJob = (scenes, jid) => arr(scenes).find((s) => arr(s.jobs).some((j) => j.id === jid)) || null;

/** The scene a shot is of: the one whose job names it, else the one its id begins with. */
export const sceneOfShot = (scenes, shot) => arr(scenes).find((s) => arr(s.jobs).some((j) => arr(j.shots).includes(shot)))
  || arr(scenes).filter((s) => String(shot).startsWith(`${s.id}_`)).sort((a, b) => b.id.length - a.id.length)[0] || null;

/** What an address of a step stands on, given where the director stood; null when it says nothing of a place. */
export function placeOf(step, params, scenes, was = NOWHERE) {
  const [item, second] = arr(params);
  if (!item) return null;
  if (step === "storyboard" || step === "cut") {
    if (arr(scenes).length && !scenes.some((s) => s.id === item)) { // a shot named without its scene
      const of = sceneOfShot(scenes, item);
      return of ? { scene: of.id, shot: step === "storyboard" ? item : null, job: null } : null;
    }
    return { scene: item, shot: (step === "storyboard" && second) || null, job: was.scene === item ? was.job : null }; // the scene alone: no shot of it is chosen
  }
  if (step !== "shots" && step !== "pick") return null;
  if (item.startsWith("test:")) return null;
  if (item.startsWith("scene:")) return { scene: item.slice(6), shot: null, job: null };
  if (item.startsWith("shot:")) {
    const shot = item.slice(5);
    const sc = sceneOfShot(scenes, shot);
    const jb = sc && carrierOf(sc.jobs, shot);
    return { scene: sc ? sc.id : null, shot, job: jb ? jb.id : null };
  }
  const jid = item.replace(/^(job|take|compare):/, "").split("/")[0];
  const sc = sceneOfJob(scenes, jid);
  if (!sc) return null;
  const jb = sc.jobs.find((j) => j.id === jid);
  return { scene: sc.id, shot: arr(jb.shots).includes(was.shot) ? was.shot : null, job: jid };
}

/** A step's item for a place: what stands in the address when the director goes there from another step. */
export function itemAt(step, at) {
  if (step === "storyboard" || step === "cut") return at.scene;
  if (step !== "shots" && step !== "pick") return null;
  return at.job || (at.shot ? `shot:${at.shot}` : at.scene ? `scene:${at.scene}` : null);
}

export function placeHref(project, film, step) {
  const at = placeIn(project, film);
  return stepHref(project, film, step, itemAt(step, at)) + (step === "storyboard" && at.scene && at.shot ? `/${encodeURIComponent(at.shot)}` : "");
}
