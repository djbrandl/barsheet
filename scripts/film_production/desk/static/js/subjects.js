// barsheet: the kinds of thing that have pictures of their own and looks: a character, a place, a prop. Each kind's words in what
// the server sends and takes, so that a page asks the kind and never which of the three it is.

/** list: its list in the model, and the library's field for whom a picture shows. assets: its list on Assets. picture: its picture in
 * use (`<picture>_file` in the model). at: how an address names it. role: what its picture is for a run. lock: the fixed words it takes. */
export const OF = {
  cast: { list: "cast", assets: "cast", picture: "sheet", at: "cast", role: "character", lock: "behaviour" },
  location: { list: "locations", assets: "places", picture: "plate", at: "place", role: "location", lock: "light" },
  prop: { list: "props", assets: "props", picture: "picture", at: "prop", role: "prop", lock: "other" },
};
export const SUBJECTS = Object.keys(OF);
