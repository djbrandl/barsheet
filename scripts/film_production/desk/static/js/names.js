// barsheet: what each thing is called: its place in the order and its name, never its code. The server says it (core/names.py)
// in every read of the world and in the answer to every save; a sentence the tool wrote with codes in it is said with names.

import { KINDS } from "./schema.js";

let book = {};
let codes = null; // the pattern of every code a sentence can hold
let shorts = new Map(); // "sh040" -> the keys of the shots called so, one per scene
let here = null; // the scene on screen: a thing of another scene is said with its scene in front
const WORDS = Object.fromEntries(["scene", "beat", "shot", "job", "take", "line"].map((k) => [k, KINDS[k].word])); // the kinds that stand in an order
const SPOKEN = ["scene", "shot", "job", "library", "lock", "film"]; // kinds whose bare code is said with a name

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const kindOf = (key) => String(key).slice(0, String(key).indexOf(":"));
const idOf = (key) => String(key).slice(String(key).indexOf(":") + 1);

/** Whether the names of a world are read: words said before that still hold its codes. */
export const named = () => !!codes;

export function setNames(names) {
  if (!names || typeof names !== "object") return;
  book = names;
  shorts = new Map();
  const ids = [];
  for (const key of Object.keys(book)) {
    const [kind, id] = [kindOf(key), idOf(key)];
    if (!SPOKEN.includes(kind)) continue;
    ids.push(id);
    if (kind !== "shot") continue;
    const short = id.replace(/^[^_]*_/, "");
    if (short !== id) {
      shorts.set(short, [...(shorts.get(short) || []), key]);
      ids.push(short);
    }
  }
  const any = [...new Set(ids)].sort((a, b) => b.length - a.length).map(esc).join("|");
  codes = any ? new RegExp(`(?<![\\w/.-])(?:(take|version) (\\d+) of (?:(?:take|job) )?|(?:(shot|job|take|version|scene|lock|film|picture|library) )?)(${any})(?:/(\\d+))?(?![\\w/-]|\\.\\w)`, "gi") : null;
}

/** What build() makes, said with the names of another world. */
export function withNames(names, build) {
  const was = book;
  setNames(names);
  try {
    return build();
  } finally {
    setNames(was);
  }
}

export const setScene = (sid) => { here = sid || null; };

/** {n, name, own, scene, state, why} of a thing by its thread key, or null. */
export const known = (key) => (Object.hasOwn(book, key) ? book[key] : null);

/** The name alone; `spare` when the thing is not known. */
export const nameOf = (key, spare = "") => (known(key) || {}).name || spare;

/** "Take 1", or the name of a thing that stands in no order. */
export function numberOf(key) {
  const x = known(key);
  if (!x) return idOf(key);
  return x.n !== null && WORDS[kindOf(key)] ? `${WORDS[kindOf(key)]} ${x.n}` : x.name;
}

/** The take a version is of: "take:j1/2" -> "job:j1". */
const runOf = (key) => `job:${idOf(key).replace(/\/[^/]*$/, "")}`;
/** "Take 1. The whole scene", as a heading or a row says it; a version says its take: "Version 7 of Take 1. The whole scene". */
export function titleOf(key) {
  const x = known(key);
  if (!x) return idOf(key);
  if (kindOf(key) === "take" && known(runOf(key))) return [`${numberOf(key)} of ${numberOf(runOf(key))}`, x.name].filter(Boolean).join(". ");
  return x.n !== null && WORDS[kindOf(key)] ? [`${WORDS[kindOf(key)]} ${x.n}`, x.name].filter(Boolean).join(". ") : x.name;
}

/** As titleOf, with its scene in front when that is not the one on screen: "Scene 2, Take 1. The whole scene". */
export function placed(key) {
  const x = known(key);
  return x && x.scene && x.scene !== here && known(`scene:${x.scene}`) ? `${numberOf(`scene:${x.scene}`)}, ${titleOf(key)}` : titleOf(key);
}

/** "1. The whole scene", where the word before it is said already. */
export function shortTitle(key) {
  const x = known(key);
  return x ? [x.n, x.name].filter((p) => p !== null && p !== "").join(". ") : idOf(key);
}

/** "Scene 2, Take 1 (The whole scene)", as a sentence says it; the scene only when it is not the one on screen. */
export function inWords(key) {
  const x = known(key);
  if (!x) return idOf(key);
  const at = x.scene && x.scene !== here && known(`scene:${x.scene}`) ? `Scene ${known(`scene:${x.scene}`).n}, ` : "";
  if (x.n === null || !WORDS[kindOf(key)]) return x.name;
  if (kindOf(key) === "take" && known(runOf(key))) return `${numberOf(key)} of ${inWords(runOf(key))}`;
  return `${at}${WORDS[kindOf(key)]} ${x.n}${x.name ? ` (${x.name})` : ""}`;
}

const keyFor = (id, scene) => {
  const kind = SPOKEN.find((k) => Object.hasOwn(book, `${k}:${id}`));
  if (kind) return `${kind}:${id}`;
  const all = shorts.get(id) || [];
  return all.length === 1 ? all[0] : all.find((k) => book[k].scene === scene) || null;
};

/** A sentence with each code in it said by name. `scene`: whose shots a bare "sh040" means, when the sentence names none. */
export function say(text, scene = null) {
  if (typeof text !== "string" || !codes) return text;
  let of = scene || here;
  for (const m of text.matchAll(codes)) { // the first thing named that is of one scene says which
    const key = keyFor(m[4], null);
    const x = key && known(key);
    if (x && (x.scene || kindOf(key) === "scene")) { of = x.scene || idOf(key); break; }
  }
  return text.replace(codes, (whole, take, n, word, id, slash) => {
    const key = keyFor(id, of);
    if (!key) return whole;
    const nth = n || slash;
    if (nth && kindOf(key) === "job") return `Version ${nth} of ${inWords(key)}`;
    if (slash) return whole;
    if (take && take.toLowerCase() === "version") return `${take} ${n} of ${inWords(key)}`; // of a thing that has no videos
    return inWords(key);
  });
}

/** A sentence the tool wrote: its codes by name, and a "job" by the name it has here, a take. Never the director's own words. */
export const told = (text, scene = null) => (typeof text === "string" ? say(text, scene).replace(/(?<![\w/.:-])(j)ob(s?)(?![\w/:-]|\.\w)/gi, (m, j, s) => `${j === "J" ? "T" : "t"}ake${s}`) : text);
