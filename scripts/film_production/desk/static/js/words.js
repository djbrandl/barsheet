// barsheet: the words the camera's properties are said with. The model holds the short form of a size (cu); the desk says it.

export const SIZES = [["ews", "Extreme wide"], ["wide", "Wide"], ["full", "Full figure"], ["mws", "Medium wide"], ["medium", "Medium"], ["mcu", "Medium close-up"], ["cu", "Close-up"], ["ecu", "Extreme close-up"]];
export const LENSES = [["18", "18 mm, very wide"], ["24", "24 mm, wide"], ["35", "35 mm"], ["50", "50 mm, as the eye"], ["85", "85 mm, portrait"], ["135", "135 mm, long"]];
export const HEIGHTS = [["ground", "On the ground"], ["low", "Low, looking up"], ["eye", "Eye height"], ["high", "High, looking down"], ["overhead", "Overhead"]];
export const MOVES = [["HOLD", "Holds still"], ["push in", "Pushes in"], ["pull back", "Pulls back"], ["pan left", "Pans left"], ["pan right", "Pans right"], ["tilt up", "Tilts up"], ["tilt down", "Tilts down"],
  ["arc left", "Arcs left"], ["arc right", "Arcs right"], ["track left", "Tracks left"], ["track right", "Tracks right"], ["follow", "Follows them"], ["crane up", "Rises"], ["crane down", "Sinks"]];
export const MODELS = { h3: "H3 on this PC", own: "My own video" };  // the paid ones are the server's to say (namePaid)
export const PAYS = {};  // a paid route -> whom it pays
/** The paid models and their providers, as GET /api/health lists them: they stand between this PC's and the director's own. */
export function namePaid({ makers = {}, routes = {} } = {}) {
  const { own } = MODELS;
  delete MODELS.own;
  Object.assign(MODELS, makers, { own });
  Object.assign(PAYS, routes);
}

export const sizeWords = (v) => (SIZES.find(([k]) => k === String(v || "").toLowerCase()) || [])[1] || v || "";
