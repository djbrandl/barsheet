// barsheet: every call the page makes to its own server. Errors arrive as ApiError with a message safe to show.

export class ApiError extends Error {
  constructor(message, status, lines) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.lines = lines; // a tool's own refusal lines, when the server sent them
  }
}

import { ai } from "./models.js";
import { filmQuery } from "./nav.js";

const GENERIC = "The desk could not do that. The server log has the reason.";

async function request(method, path, body) {
  const init = { method, headers: {} };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError("The desk server is not answering. Is it still running?", 0);
  }
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const lines = data && Array.isArray(data.lines) ? data.lines.filter((x) => typeof x === "string") : [];
    throw new ApiError((data && typeof data.error === "string" && data.error) || GENERIC, res.status, lines);
  }
  return data;
}

/** `/api/projects/<p><rest>` with the name encoded. */
export function pUrl(project, rest = "") {
  return `/api/projects/${encodeURIComponent(project)}${rest}`;
}

function query(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  return q.toString();
}

export const api = {
  get: (path) => request("GET", path),
  post: (path, body) => request("POST", path, body ?? {}),

  health: () => request("GET", "/api/health"),
  /** Every tool looked at now: {tools: [{id, name, use, wired, reach, key, blocked: [{work, why}]}]}. */
  healthTools: () => request("GET", "/api/health/tools"),
  /** The models of every assistant that is set up, {id: {at, why, old, models}}: asked again where the list is old, or, with `now`, all. */
  assistantLists: (now) => request("GET", `/api/assistants/models${now ? "?now=1" : ""}`),
  /** Those of one, asked now: {models: [{id, name, context, tools, sees, efforts, newest_as, older}], why}. */
  assistantModels: (who) => request("GET", `/api/assistants/models?${query({ who })}`),
  /** Who answers on this PC: `what` is default {model}, set {who, model, url, context, name} or key {who, key}. */
  toolSet: (tool, body) => request("POST", `/api/tools/${tool}`, body),
  assistantSet: (what, body) => request("POST", `/api/assistants/${what}`, body),
  projects: () => request("GET", "/api/projects"),
  /** Takes to pick and runs that failed or are not fetched: {worlds: [{name, title, films, items, error}]}. */
  waiting: () => request("GET", "/api/waiting"),
  /** {queue: {on, why, width, widest}, count, going: [...], rows: [...], films: [...], unread, broken, total}: the run queue of every world (desk/run_queue.py view). */
  queue: () => request("GET", "/api/queue"),
  /** What a local render would replace: {reachable, running, pending, holds, id, lines}. */
  canvas: () => request("GET", "/api/queue/canvas"),
  /** shown: what the page said of it when it was pressed: {mark}, and of a paid take {confirm_usd, notices, over} (takebar.js askPaid). */
  queueAdd: (project, job, shown) => request("POST", "/api/queue/add", { project, job, ...shown }),
  queueStart: () => request("POST", "/api/queue/start", {}),
  /** How many runs go at once. */
  queueWidth: (width) => request("POST", "/api/queue/width", { width }),
  queuePause: () => request("POST", "/api/queue/pause", {}),
  /** canvas: {id, unread}, what the page said a render replaces. */
  queueReplace: (canvas) => request("POST", "/api/queue/replace", { canvas }),
  /** The row to just before or after another: where is {before: id} or {after: id}. */
  queueMove: (id, where) => request("POST", "/api/queue/move", { id, ...where }),
  queueRemove: (id) => request("POST", "/api/queue/remove", { id }),
  /** What every world holds, for the jump box: {worlds: [{name, title, films, items, error}]}. */
  find: () => request("GET", "/api/find"),
  createProject: (body) => request("POST", "/api/projects", body),
  /** Every archive: {folder, archives: [{file, world, title, saved, files, bytes, left_out, error}]}. */
  allBackups: () => request("GET", "/api/backups"),
  /** body: {file, name}: an archive as a new world. */
  openBackup: (body) => request("POST", "/api/backups/open", body),
  /** A world's backups: {folder, bytes, saving, archives, removed: [{id, at, by, n, said, files, bytes}], now}; now
      {files, bytes}, what an archive would hold, only with `measure`. */
  backups: (p, measure = false) => request("GET", pUrl(p, `/backups${measure ? "?measure=1" : ""}`)),
  archive: (p) => request("POST", pUrl(p, "/archive"), {}),
  /** The film's cut as an edit list: {name, text, takes, sounds, length_s, gaps, left_out}. */
  filmFile: (p, film, preview = false) => request("GET", pUrl(p, `/film-file${filmQuery(film)}${preview ? "&preview=1" : ""}`)),
  makeFilmFile: (p, film, preview = false, captions = false) => request("POST", pUrl(p, "/film-file"), { film, preview, ...(captions ? { captions } : {}) }),
  stopFilmFile: (p, film, preview = false) => request("POST", pUrl(p, "/film-file/stop"), { film, preview }),
  editList: (p, film) => request("GET", pUrl(p, "/edit-list" + filmQuery(film))),
  /** Each shot's planned time against the time Gemini's newest watch of the whole cut saw it. */
  cutTimes: (p, film) => request("GET", pUrl(p, "/cut-times" + filmQuery(film))),
  /** The world, or with `film` that film's scenes, waiting and next step. */
  project: (p, film) => request("GET", pUrl(p, filmQuery(film))),
  rev: (p) => request("GET", pUrl(p, "/rev")),
  refs: (p, film) => request("GET", pUrl(p, "/refs" + filmQuery(film))),
  takes: (p, film) => request("GET", pUrl(p, "/takes" + filmQuery(film))),
  files: (p, rel) => request("GET", pUrl(p, "/files?" + query({ path: rel }))),
  /** `url` is a file's `text_url`. */
  text: (url) => request("GET", url),

  review: (p, body) => request("POST", pUrl(p, "/review"), body),
  castAdd: (p, body) => request("POST", pUrl(p, "/cast"), body),
  locationAdd: (p, body) => request("POST", pUrl(p, "/location"), body),
  takeVerdict: (p, body) => request("POST", pUrl(p, "/takes/verdict"), body),
  takeNote: (p, body) => request("POST", pUrl(p, "/takes/note"), body),
  takeJudge: (p, body) => request("POST", pUrl(p, "/takes/judge"), body),
  takeCap: (p, body) => request("POST", pUrl(p, "/takes/cap"), body),
  check: (p, body) => request("POST", pUrl(p, "/check"), body),

  storyboard: (p, film) => request("GET", pUrl(p, "/storyboard" + filmQuery(film))),
  rehearsal: (p, scene, film) => request("GET", pUrl(p, "/rehearsal?" + query({ scene, film }))),
  timeline: (p, scene, film) => request("GET", pUrl(p, "/timeline?" + query({ scene, film }))),
  /** body: {scope, text, t?}; scope = a scene, shot or job id. */
  note: (p, body) => request("POST", pUrl(p, "/note"), body),
  /** body: {shot, file}; file = a project-relative image path. */
  boardAdd: (p, body) => request("POST", pUrl(p, "/board"), body),
  /** body: {scene, file, kind, label?, at?} */
  /** body: {film, file}: the film's finished song; file "" takes it off. */
  filmSong: (p, body) => request("POST", pUrl(p, "/song"), body),
  audioAdd: (p, body) => request("POST", pUrl(p, "/audio"), body),
  // audioAdd's `line`: the spoken line a voice file says
  /** body: {scene, id, label?, at?, in?, gain?, mute?} */
  audioSet: (p, body) => request("POST", pUrl(p, "/audio/set"), body),
  audioRemove: (p, body) => request("POST", pUrl(p, "/audio/remove"), body),

  // The paid take. Only runStart spends, and only from the director's confirmed button.
  run: (p, job = null) => request("GET", pUrl(p, `/run${job ? `?job=${encodeURIComponent(job)}` : ""}`)),
  /** The world's money: {total, takes, costs, unpriced, films: [{id, title, budget_usd, spend, jobs}], loose, other, runs}. */
  spend: (p) => request("GET", pUrl(p, "/spend")),
  /** Session notes and what was drafted from them: {campaign_file, file_problem, sessions: [{id, title, date, notes, candidates, campaign}]}. */
  sessions: (p) => request("GET", pUrl(p, "/sessions")),
  /** The last world consistency read, and what the next one would send; with a film, its check, and `scenes` [ids]: the readings those take. */
  consistency: (p, film = null, scenes = null) => request("GET", pUrl(p, `/consistency${film ? `?film=${encodeURIComponent(film)}` : ""}${film && scenes ? `&scenes=${encodeURIComponent(scenes.join(","))}` : ""}`)),

  runPrepare: (p, body) => request("POST", pUrl(p, "/run/prepare"), body),
  /** What a paid take of a job would send, read offline: {job, route, uploads, upload_count, upload_bytes, sends, gate, notices}. */
  checkFacts: (p, job) => request("GET", pUrl(p, "/takes/check-facts?" + query({ job }))),
  /** body: {quote, confirm_usd, label, changed?} */
  runStart: (p, body) => request("POST", pUrl(p, "/run/start"), body),
  /** body: {job, request_id}; fetches a result already paid for. */
  runNotMade: (p, body) => request("POST", pUrl(p, "/run/not-made"), body),
  runResume: (p, body) => request("POST", pUrl(p, "/run/resume"), body),
  /** params: {seconds, res, guide, runs, route} */
  price: (params) => request("GET", "/api/price?" + query(params)),

  /** Upload one File into the project's inbox. onProgress(fraction 0..1). Resolves with {ok, file}. */
  /** The same, for a file that is put to use at once: when one of its name waits in the inbox it goes beside it. */
  async uploadBeside(p, file, onProgress) {
    for (let n = 1; ; n++) {
      const name = n === 1 ? file.name : file.name.replace(/(\.[^.]+)$/, `_${n}$1`);
      try {
        return await api.upload(p, n === 1 ? file : new File([file], name, { type: file.type }), onProgress);
      } catch (e) {
        if (e.status !== 409 || n > 20) throw e;
      }
    }
  },
  upload(p, file, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", pUrl(p, "/upload?" + query({ name: file.name })));
      xhr.responseType = "json";
      xhr.upload.onprogress = (e) => {
        if (onProgress && e.lengthComputable) onProgress(e.loaded / e.total);
      };
      xhr.onerror = () => reject(new ApiError("The upload did not reach the desk server.", 0));
      xhr.onload = () => {
        const data = xhr.response;
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else reject(new ApiError((data && typeof data.error === "string" && data.error) || GENERIC, xhr.status));
      };
      xhr.send(file);
    });
  },

  // The model and its field saves (one route, one op per save).
  /** body: {op, ...args} -> {ok, lines, rev, change: {id, item, fields}, affected}. */
  set: (p, body) => request("POST", pUrl(p, "/set"), body),
  /** Everything a form needs, and the vocabularies: {scenes, cast, locations, library, learnings, flags, reports, vocab}. */
  model: (p, film) => request("GET", pUrl(p, "/model" + filmQuery(film))),
  /** The world's assets, their states and the readiness by shot (for a film with `film`). */
  assets: (p, film) => request("GET", pUrl(p, "/assets" + filmQuery(film))),
  /** {symptoms: [{key, label, step, first}]} */
  symptoms: () => request("GET", "/api/symptoms"),
  /** {film, scope, story: {versions, current, text}, script: {...}, song: {...}} */
  story: (p, film) => request("GET", pUrl(p, "/story" + filmQuery(film))),
  /** Two versions of a text side by side: {versions, current, a, b, rows}. */
  compare: (p, { scope, kind, a, b }) => request("GET", pUrl(p, "/compare?" + query({ scope, kind, a, b }))),
  /** One job: {job, scene, package, problems, package_error, written, prompt, refs, takes}. */
  job: (p, id) => request("GET", pUrl(p, "/job?" + query({ id }))),
  /** {affected: [{item, kind, text, cause}], flags, by_item: {key: {affected, flags}}} */
  affected: (p) => request("GET", pUrl(p, "/affected")),
  /** {films: [{id, title, steps, held, settle, press: {message, n, of, limit_s}|null}], world}: what is out of date and what follows. */
  /** The scene's 3D canvas, started where it does not run and in step with its shots: {scene, url, why, left, shots, blockout, watch, takes, laid}. */
  blockout3d: (p, scene) => request("POST", pUrl(p, "/blockout3d/open"), { scene }),
  /** Its blockout beside the clip it was laid out from: {scene, v, video, clip: {id, file, from}|null, no_clip, fps, shots: [{id, from, to, clip: [from, to]|null, notes}], why}. */
  /** A scene's reference video ready to be watched: {clip: {id, file, from}, why}. */
  blockout3dReference: (p, scene) => request("POST", pUrl(p, "/blockout3d/reference"), { scene }),
  blockout3dBeside: (p, scene) => request("POST", pUrl(p, "/blockout3d/beside"), { scene }),
  /** The scene as it stands there becomes its next blockout version: {ok, lines, rev, blockout, watch, takes}. */
  blockout3dExport: (p, scene) => request("POST", pUrl(p, "/blockout3d/export"), { scene }),
  /** All that one reply changed in the 3D scene goes back: {ok, also: [what had been changed since, by name], scene3d}. */
  blockout3dUndo: (p, scene, reply) => request("POST", pUrl(p, "/blockout3d/undo"), { scene, reply }),
  /** A video of the library made ready for the scene, cut at `cuts` where they are given: {clip, length, bounds, found, most, stills, shots, cast, why, read}. */
  blockout3dClip: (p, scene, clip, cuts, fresh = false) => request("POST", pUrl(p, "/blockout3d/clip"), { scene, clip, ...(cuts ? { cuts } : fresh ? { fresh } : {}) }),
  /** What was read of a clip goes into the scene: {scene, clip, report, onto, who} -> {ok, laid, same, beside, cameras: [{n, shot, sure, said}]}. */
  /** A stretch of a clip for a take to follow: {clip, kind, start, seconds, caption, act: make|stop} -> {can, length, state, share, why, file, raw, busy}. */
  track: (p, body) => request("POST", pUrl(p, "/track"), body),
  filmShots: (p, clip, cuts = null) => request("POST", pUrl(p, "/film-shots"), { clip, ...(cuts ? { cuts } : {}) }),
  blockout3dLayout: (p, body) => request("POST", pUrl(p, "/blockout3d/layout"), body),
  /** What the film still lacks up to its first prompts: {next: {message, what, step} | null, left, more, cannot}. */
  genesis: (p, film, to) => request("GET", pUrl(p, "/genesis") + filmQuery(film) + (to ? `&to=${to}` : "")),
  outOfDate: (p, film) => request("GET", pUrl(p, "/out-of-date") + filmQuery(film)),
  /** The reports registered on an item: {reports: [{id, by, model, date, path, stale, verified, file}]}. */
  reviews: (p, key) => request("GET", pUrl(p, "/reviews?" + query({ key }))),
  /** An item's changes, newest first: {changes: [{n, at, by, events, fields, elsewhere, reverts, reverted_by, stays}], older, next}. */
  activity: (p, item, before) => request("GET", pUrl(p, "/activity?" + query({ item, before }))),
  /** What undoing change `n` ("last": the newest that stands, of `item` or the world) would put back: {n, at, by, events, refused, seen, fields, texts, notices}; n null: none. */
  revertPreview: (p, n, item = null) => request("GET", pUrl(p, "/activity/preview?" + query({ n, item }))),
  /** A project text file as text: {text, truncated}. */
  projectText: (p, path) => request("GET", pUrl(p, "/text?" + query({ path }))),
  /** The film platform: {inbox, capabilities}. */
  platform: () => request("GET", "/api/platform"),
  /** The director's ruling on a platform learning; `words` are the director's own. */
  platformRule: (body) => request("POST", "/api/platform/rule", body),

  // Discussions: one thread per item; `key` is "project" or "<kind>:<id>".
  /** -> {threads: [{key, kind, id, label, turns, last_at, last_role, proposal}]}, newest first. */
  threads: (p) => request("GET", pUrl(p, "/threads")),
  /** -> {key, kind, id, label, exists, turns, earlier, proposal, contracts}. */
  thread: (p, key) => request("GET", pUrl(p, "/thread?" + query({ key }))),
  /** The film as Ask AI hands it to the conversation about `about`: {text, chars, shortened}. Nothing is written and nothing leaves this PC. */
  snapshot: (p, film, about) => request("GET", pUrl(p, "/snapshot?" + query({ film, about }))),
  threadReset: (p, key) => request("POST", pUrl(p, "/thread/reset"), { key }),
  /** "Do not apply" a waiting proposal. No Claude run: the server answers {ok: true} as plain JSON. */
  claudeDecline: (p, thread) => request("POST", "/api/claude", { project: p, thread, mode: "decline", message: "Do not apply the proposed change." }),

  /**
   * One Claude turn. body: {project, message, thread?, mode?, model?, focus?}; the server keeps the session.
   * mode: do | ask | review | revise | apply (decline goes through claudeDecline).
   * onEvent gets each event object: session, text, tool, denied, done, error.
   * Resolves when the stream ends. Abort with `signal` (and call claudeStop) to stop a turn.
   */
  async claude(body, { onEvent, signal } = {}) {
    let res;
    try {
      res = await fetch("/api/claude", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal,
      });
    } catch (e) {
      if (e && e.name === "AbortError") throw e;
      throw new ApiError("The desk server is not answering. Is it still running?", 0);
    }
    if (!res.ok || !res.body) {
      let data = null;
      try {
        data = await res.json();
      } catch {
        data = null;
      }
      throw new ApiError((data && typeof data.error === "string" && data.error) || GENERIC, res.status);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const emit = (block) => {
      for (const line of block.split("\n")) {
        if (!line.startsWith("data:")) continue;
        let event = null;
        try {
          event = JSON.parse(line.slice(5).trim());
        } catch {
          event = null;
        }
        if (event && onEvent) onEvent(event);
      }
    };
    for (;;) {
      let chunk;
      try {
        chunk = await reader.read();
      } catch (e) {
        if (e && e.name === "AbortError") throw e;
        throw new ApiError(`The connection to the desk server dropped while ${ai()} was answering.`, 0);
      }
      if (chunk.done) break;
      buffer = (buffer + decoder.decode(chunk.value, { stream: true })).replace(/\r\n/g, "\n");
      let cut;
      while ((cut = buffer.indexOf("\n\n")) !== -1) {
        emit(buffer.slice(0, cut));
        buffer = buffer.slice(cut + 2);
      }
    }
    if (buffer.trim()) emit(buffer); // a last event with no blank line after it
  },

  claudeStop: (project) => request("POST", "/api/claude/stop", { project }),

  // The tool runs (local H3 render, Gemini review, voice): prepare quotes exactly what would run; start needs the quote
  // and the confirm its route asks for. The status of all of them is GET run.
  localPrepare: (p, body) => request("POST", pUrl(p, "/local/prepare"), body),
  localStart: (p, body) => request("POST", pUrl(p, "/local/start"), body),
  localStop: (p, body) => request("POST", pUrl(p, "/local/stop"), body),
  /** An H3 run made by hand: its workflow into ComfyUI {folder, name, pictures}; the videos it made there {videos}; one of
      them ({name}) or an uploaded file ({file}) as the run's next take {take, prompt (the words changed there), known}. */
  comfyExport: (p, job) => request("POST", pUrl(p, "/comfy/export"), { job }),
  comfyFound: (p, job) => request("POST", pUrl(p, "/comfy/found"), { job }),
  comfyBring: (p, body) => request("POST", pUrl(p, "/comfy/bring"), body),
  /** The director's own video as a run's next take: {job, file, usd?} -> {take}. */
  ownBring: (p, body) => request("POST", pUrl(p, "/own/bring"), body),
  /** The Krea recipes kept in ComfyUI's folder whose name holds the words: {recipes: [{name, settings}], more, there}. */
  recipes: (words) => request("GET", `/api/recipes?q=${encodeURIComponent(words)}`),
  /** What the Krea guide says goes in each of a prompt's nine fields: {fields: [{key, label, words}], there}. */
  kreaGuide: () => request("GET", "/api/krea-guide"),
  /** The Krea builds on this PC: {builds: [{path, name, gb}], there}. */
  builds: () => request("GET", "/api/builds"),
  /** The Krea LoRAs on this PC whose folder and name hold the words: {loras: [row], more, there}. */
  loras: (words) => request("GET", `/api/loras?q=${encodeURIComponent(words)}`),
  h3Loras: (words) => request("GET", `/api/loras?for=h3&q=${encodeURIComponent(words)}`),
  /** What a shot's own picture would be made from: {prompt, rough: on this PC, as a rough still, replaces: the shot has a real picture, whose place it takes}. */
  shotPicture: (p, id) => request("GET", pUrl(p, `/shot-picture?id=${encodeURIComponent(id)}`)),
  /** One wanted picture, on this PC, on a plan or with a paid model (prepare then gives its price and what is sent): prepare {id, mark: the assets read's, of what the card showed}, or {id: "all", mark: make_all.mark, film?} for all that is wanted and costs nothing, or {id: "rough", film} for a rough still of every shot without a picture, start {quote, confirm: id}, stop {id}. */
  stillPrepare: (p, body) => request("POST", pUrl(p, "/still/prepare"), body),
  stillStart: (p, body) => request("POST", pUrl(p, "/still/start"), body),
  /** Lay out the prompt and the references of a picture made by hand {id, prompt: the words copied} and open their folder: {folder, opened, references}. */
  handPrepare: (p, body) => request("POST", pUrl(p, "/hand/prepare"), body),
  /** A paid picture that got no answer was not made: {id, take}. */
  stillNotMade: (p, body) => request("POST", pUrl(p, "/still/not-made"), body),
  stillStop: (p, body) => request("POST", pUrl(p, "/still/stop"), body),
  reviewPrepare: (p, body) => request("POST", pUrl(p, "/review/prepare"), body),
  reviewStart: (p, body) => request("POST", pUrl(p, "/review/start"), body),
  /** A list of what would go that nobody sends: its place is free again. */
  reviewCancel: (p, body) => request("POST", pUrl(p, "/review/cancel"), body),
  /** Ends the Gemini review that is going in this world. */
  reviewStop: (p) => request("POST", pUrl(p, "/review/stop"), {}),
  /** The reviews on arrival go on after a stop (GET run: review.arrivals). */
  reviewGoOn: (p) => request("POST", pUrl(p, "/review/go-on"), {}),
  voicePrepare: (p, body) => request("POST", pUrl(p, "/voice/prepare"), body),
  voiceStart: (p, body) => request("POST", pUrl(p, "/voice/start"), body),
  /** {voices: [{id, name}], left, fetched, time: what past fetches took}. */
  voices: () => request("GET", "/api/voices"),
  /** Contacts ElevenLabs with the owner's key: {ok, voices: n, left}. */
  voicesRefresh: () => request("POST", "/api/voices/refresh", {}),
  /** {routines: [{name, title, asks}]}. */
  routines: () => request("GET", "/api/routines"),

  /** A waiting PROPOSED LEARNING answered: action keep | platform | drop -> {ok, lines, learning: {text, action}}. */
  threadLearning: (p, key, action) => request("POST", pUrl(p, "/thread/learning"), { key, action }),

  // The platform conversation: one thread, no project.
  platformThread: () => request("GET", "/api/platform/thread"),
  platformThreadReset: () => request("POST", "/api/platform/thread/reset", {}),
  /** action platform | drop. */
  platformLearning: (action) => request("POST", "/api/platform/thread/learning", { action }),
  platformDecline: () => request("POST", "/api/claude", { thread: "platform", mode: "decline", message: "Do not apply the proposed change." }),
  platformStop: () => request("POST", "/api/claude/stop", { thread: "platform" }),
};
