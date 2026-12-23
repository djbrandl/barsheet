// Who can answer a conversation, and who answers this one. No DOM and no import here: claude.js and views/models.js draw it.

export const GEMINI = "gemini";
/** The modes Gemini takes: the ones that change nothing (the server refuses it in any other). */
export const READS = ["ask", "review"];
/** The models by name, as the ledger holds them; "" is Claude with the account's default. */
export const MODELS = ["", "fable", "opus", "sonnet", "haiku", GEMINI];

// the step a conversation belongs to, by the kind its key starts with
const KIND_STEP = {
  story: "idea", song: "idea", script: "script", line: "script",
  scene: "storyboard", shot: "storyboard",
  cast: "assets", location: "assets", library: "assets", ref: "assets", look: "assets", style: "assets",
  job: "shots", take: "pick", timeline: "cut", audio: "cut",
};
// a part of a scene, a shot, a job or a film: rung:s01/beats, film:f01/script
const PART_STEP = {
  story: "idea", script: "script", beats: "storyboard", plan: "storyboard", stills: "storyboard", board: "storyboard",
  previs: "assets", blockout: "assets", refs: "assets", paint: "assets", prompt: "shots",
};

/** The step whose default answers the conversation `key`; `page`: the step on screen, for a conversation about no one step. */
export function stepOf(key, page) {
  const [kind, id = ""] = String(key || "").split(/:(.*)/s);
  const part = id.includes("/") ? id.slice(id.lastIndexOf("/") + 1) : "";
  if (kind === "rung" || kind === "film") return PART_STEP[part] || (kind === "rung" ? "storyboard" : page || null);
  return KIND_STEP[kind] || page || null;
}

/**
 * The model that answers. `choice`: the director's own for this world, null for the step's default; `models`: the
 * world's defaults by step; `gemini`: its tool is on this PC. A mode that can change something is always Claude's.
 */
export function answering({ choice, models, step, mode, gemini }) {
  const wanted = choice !== null && choice !== undefined ? choice : (models && step && models[step]) || "";
  return wanted === GEMINI && (!READS.includes(mode) || !gemini) ? "" : wanted;
}

/** Said wherever Gemini can be chosen. */
export const ALLOWANCE = "It uses the same Pro plan allowance as picture and video reviews: no charge per turn.";
export const UNPROVEN = "Read only is not yet proven on this PC: the check with the real tool has not passed here.";

/** Who gets the words in the box: what answers now (`now`), but words begun for Claude (`was`) never go to Google because the
 *  page under them changed. */
export const goesTo = (was, now) => (now === GEMINI && was !== null && was !== undefined ? was : now);

/** Said beside Send when what answers here is no longer what the typed words were begun for; "" when it is. */
export function switched(was, now, step) {
  if (was === null || was === undefined || was === now) return "";
  const why = `${step ? `${step}'s default answers on this page: ` : ""}${modelName(now)}, not ${modelName(was)}.`;
  return now === GEMINI ? `${why} This message still goes to ${modelName(was)}; choose Gemini in the list to send it to Google.` : why;
}

export const whoOf = (model) => (model === GEMINI ? "Gemini" : "Claude");

/** A model in words: "" -> "Claude, account default", "opus" -> "Claude Opus", "claude-opus-5-6" -> "Claude Opus 5.6". */
export function modelName(model) {
  if (!model) return "Claude, account default";
  if (model === GEMINI) return "Gemini";
  const m = /^(?:claude-)?([a-z]+)((?:-\d{1,2})*)(?:-\d{6,})?(\[.*\])?$/.exec(model);
  if (!m) return `Claude (${model})`;
  const version = m[2].split("-").filter(Boolean).join(".");
  return `Claude ${m[1][0].toUpperCase()}${m[1].slice(1)}${version ? ` ${version}` : ""}`;
}
