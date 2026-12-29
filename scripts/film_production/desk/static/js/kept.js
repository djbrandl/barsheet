// barsheet: words typed and not saved yet, kept in this browser until they are: they are there again after another page, a
// refusal or a reload. A key names the world and what the words are for; a value is a text or a small object.

const PREFIX = "film-desk.typed.";
const DAYS = 30;

/** What was typed there, or null. */
export function held(key) {
  try {
    const x = JSON.parse(localStorage.getItem(PREFIX + key));
    return x && Date.now() - x.at < DAYS * 864e5 ? x.what : null;
  } catch { return null; }
}

/** Keep it; an empty one is let go. */
export function hold(key, what) {
  try {
    if (what === null || what === undefined || what === "") localStorage.removeItem(PREFIX + key);
    else localStorage.setItem(PREFIX + key, JSON.stringify({ what, at: Date.now() }));
  } catch { /* private mode: it lasts as long as the page */ }
}
/** The keys that begin with `start` and hold something. */
export function heldKeys(start) {
  try {
    return Object.keys(localStorage).filter((k) => k.startsWith(PREFIX + start)).map((k) => k.slice(PREFIX.length)).filter((k) => held(k) !== null);
  } catch { return []; }
}
export const letGo = (key) => hold(key, null);
