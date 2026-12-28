// barsheet: what Claude suggests about a take's prompt, kept from the turn that ends in the conversation to the take's page.

const TIPS = new Map(); // "<project>\n<job>" -> {going, rows: [{why, old, new, done}]}
const heard = new Set();
const key = (project, job) => `${project}\n${job}`;
const tell = (project, job) => { for (const fn of heard) fn(project, job); };

export const tipsOf = (project, job) => TIPS.get(key(project, job)) || null;

/** rows: what the review suggests; null: it is being read. */
export function setTips(project, job, rows) {
  TIPS.set(key(project, job), rows ? { going: false, rows: rows.map((x) => ({ ...x, done: false })) } : { going: true, rows: [] });
  tell(project, job);
}

export function dropTips(project, job) {
  if (TIPS.delete(key(project, job))) tell(project, job);
}

/** fn(project, job) after each change; the answer stops it. */
export function onTips(fn) {
  heard.add(fn);
  return () => heard.delete(fn);
}
