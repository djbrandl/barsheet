"""The fields a form can save (POST set): for each op the command of fp.py it runs, what it takes and what it changes."""
from __future__ import annotations

import re
from dataclasses import dataclass

import fp  # read only: writes go through fp.py run as a subprocess
import consistency  # the world consistency read: its text, its answer
import track_runs  # a stretch of a clip, or its depth, skeleton or motion, for a take to follow
from film_production.core import cut, guises, stills
from desk_base import AUDIO_EXT, Arg, IMAGE_EXT, LEARN_STATES, MAX_KEY, PROJECT_TEXT, TEXT_KINDS, VIDEO_EXT, bad

MAX_VERSION_TEXT = fp.WORDS_MAX
REF_EXTS = tuple(e for exts in fp.REF_KINDS.values() for e in exts)


@dataclass(frozen=True)
class Op:
    """A field op: the fp command (placeholders {P}, the project folder, and {<arg key>}), its arguments, the item
    it changes (values, ledger before, ledger after or None -> thread key), an optional pick of computed placeholders
    and, for an op that is more than one fp command, the App method that runs it."""
    cmd: tuple
    args: tuple
    item: object
    pick: object = None
    run: str | None = None


def _text(key: str, flag: str, limit: int = fp.ABOUT_MAX, **kw) -> Arg:
    return Arg(key, "text", flag, limit=limit, **kw)


SCENE_ARG, JOB_SCENE, JOB_ID = Arg("sid", "id", required=True), Arg("scene", "id", required=True), \
    Arg("id", "id", required=True)
SCENE_FIELDS = (Arg("order", "int", "--order", lo=-100000, hi=100000),
                Arg("track", "choice", "--track", choices=fp.TRACKS), Arg("motion", "choice", "--motion", choices=fp.MOTIONS),
                _text("motion_note", "--motion-note"), _text("value", "--value"), _text("driver", "--driver"), _text("tone", "--tone"),
                _text("blocking", "--blocking"), *(_text(k, f"--{k}") for k in ("light", "sound", "details")), Arg("location", "name", "--location", clear=True))
NOTE_SHOT = Arg("shot", "id", required=True)
TRACK_FIELDS = (Arg("clip", "id", required=True), Arg("kind", "choice", required=True, choices=track_runs.KINDS), Arg("start", "num", required=True),
                Arg("seconds", "num", required=True, hi=60, above=True), _text("caption", None, 20))
CAPTION = re.compile(r"\s*(\d{1,2}|100)\s*(?:%?\s*[-–]|%?\s*to|\s)\s*(\d{1,2}|100)\s*%?\s*")
SHOT_LENGTH = Arg("length", "num", "--length", above=True)
NAME_FIELD = _text("name", "--name", 80)
SHOT_FIELDS = (NAME_FIELD, Arg("range", "range", "--range"), _text("beats", "--beats"), _text("beat", "--beat"),
               _text("size", "--size"), Arg("lens", "num", "--lens", hi=2000, above=True), _text("height", "--height"),
               _text("angle", "--angle"), _text("move", "--move"), _text("intent", "--intent"),
               _text("location", "--location"), Arg("cast", "names", "--cast"), Arg("props", "names", "--props"), _text("action", "--action"),
               _text("why", "--why"), _text("staging", "--staging"), _text("cut_out", "--cut-out"),
               *(_text(k, f"--{k}") for k in fp.model.ACTING), Arg("keyframe", "bool", "--keyframe"))
CAST_FIELDS = (Arg("sheet", "file", "--sheet", exts=tuple(IMAGE_EXT), clear=True),
               Arg("voice", "file", "--voice", exts=tuple(AUDIO_EXT), clear=True), _text("height", "--height", 40),
               _text("colour", "--colour", 40), _text("lora", "--lora", 300), _text("about", "--about", fp.LOOK_MAX),
               _text("voice_id", "--voice-id", 64), _text("voice_name", "--voice-name", 120))
REAL_FIELDS = (_text("real", "--real", fp.real_designs.NAME_MAX), Arg("real_refs", "ids", "--real-refs"))
LINE_FIELDS = (Arg("who", "name", "--who"), _text("text", "--text", fp.LINE_TEXT_MAX),
               _text("voice_id", "--voice-id", 64), Arg("at", "num", "--at", clear=True), _text("note", "--note"),
               Arg("pos", "int", "--pos", lo=1, hi=10000))
LINE_GAIN = Arg("gain", "num", "--gain", lo=fp.AUDIO_GAIN[0], hi=fp.AUDIO_GAIN[1])
LINE_CLIP = Arg("clip", "file", "--clip", exts=tuple(AUDIO_EXT), to="audio", clear=True)
CUT_FROM = (Arg("from", "id", "--from", required=True), Arg("in", "num", "--in", required=True), Arg("out", "num", "--out", required=True))
REF_FIELDS = (_text("name", "--name", 80), Arg("tags", "tags", "--tags"), _text("about", "--about"), Arg("cast", "names", "--cast"),
              Arg("locations", "names", "--location"), Arg("props", "names", "--prop"), Arg("scenes", "ids", "--scene"), Arg("guise", "name", "--guise", limit=200),
              Arg("route", "choice", "--route", choices=fp.LIB_ROUTES, clear=True),
              _text("prompt", "--prompt", fp.PROMPT_MAX), Arg("fields", "words_by_name", "--fields", limit=20000),
              *(Arg(k, "choice", f"--{k}", choices=tuple(dict.fromkeys(v for m in stills.STILLS.values() for v in getattr(m, f"{k}s", ()))), clear=True)
                for k in ("size", "aspect")))
REF_MADE = (_text("surface", "--surface", 200), Arg("uses", "int", "--uses", hi=100000, clear=True))
NEW_LOOK = (_text("change", "--change", fp.pictures.CHANGE_MAX, required=True),
            Arg("route", "choice", "--route", choices=(*fp.STILLS_ROUTES, *(r for r in fp.HAND_ROUTES if r not in fp.STILLS_ROUTES))), _text("seen", "--seen", 400))
STATE_ARGS = (Arg("state", "choice", required=True, choices=fp.ASSET_STATES), _text("evidence", "--evidence"),
              _text("note", "--note"))
FORMAT_FIELDS = (_text("aspect", "--aspect", 20), Arg("fps", "int", "--fps", lo=1, hi=1000), Arg("length", "num", "--length", above=True, clear=True),
                 Arg("bpm", "num", "--bpm", hi=1000, above=True, clear=True), _text("meter", "--meter", 20))  # a film's own, and what the world starts one with
FILM_FIELDS = (_text("about", "--about"), _text("background", "--background", fp.BACKGROUND_MAX),
               *FORMAT_FIELDS,
               Arg("budget", "num", "--budget", hi=1e5, above=True, clear=True),
               Arg("order", "int", "--order", lo=-100000, hi=100000))
LOCK_FIELDS = (Arg("owner", "name", "--owner"), _text("title", "--title", 200))
LOOK_FIELDS = (_text("build", "--build", 300), Arg("loras", "rows", "--loras", limit=20000), Arg("size", "size", "--size"), Arg("steps", "int", "--steps", lo=1, hi=100),
               Arg("cfg", "num", "--cfg", hi=30), _text("sampler", "--sampler", 80), _text("scheduler", "--scheduler", 80),
               Arg("shift", "num", "--shift", hi=100, clear=True), _text("clip", "--clip", 300), _text("vae", "--vae", 300),
               _text("negative", "--negative", fp.PROMPT_MAX))
FILM_ARG = Arg("fid", "id", required=True)
BEAT_ARGS = (Arg("scope", "key", required=True, limit=120), Arg("kind", "choice", required=True, choices=("beats",)),
             Arg("v", "version", required=True), Arg("base", "id", required=True))
JOB_FIELDS = (NAME_FIELD, Arg("shots", "ids", "--shots"), Arg("duration", "num", "--duration", hi=3600, above=True),
              Arg("target", "choice", "--target", choices=fp.JOB_TARGETS), _text("route", "--route", 120),
              Arg("sound", "bool", "--sound"), *(Arg(k, "choice", f"--{k}", choices=tuple(dict.fromkeys(
                  v for one in fp.load_targets().SETTINGS.values() for v in one[k]))) for k in ("quality", "aspect")))
H3_FIELDS = (Arg("video", "file", "--video", exts=tuple(VIDEO_EXT), to=None, clear=True),
             Arg("images", "int", "--images", hi=1000), Arg("audio", "int", "--audio", hi=1000),
             Arg("h3_mode", "choice", "--h3-mode", choices=fp.H3_MODES, clear=True), Arg("h3_size", "size", "--h3-size"),
             Arg("h3_final", "bool", "--h3-final"), Arg("continuity", "choice", "--continuity", choices=fp.MOTIONS),
             Arg("context_from", "context", "--context-from"),
             Arg("frames_per_segment", "int", "--frames-per-segment", lo=1, hi=100000),
             Arg("steps", "int", "--steps", lo=1, hi=1000, clear=True), Arg("h3_seed", "int", "--h3-seed", hi=2 ** 48 - 1, clear=True),
             Arg("h3_loras", "rows", "--h3-loras", limit=20000))
SEG_K = Arg("k", "int", required=True, lo=1, hi=fp.CHAIN_MAX)
SEG_FIELDS = (Arg("panel", "id", "--panel"), Arg("seed", "int", "--seed", hi=2 ** 32 - 1))
P = "{P}"
STYLE_FIELDS = (_text("note", "--note"), _text("words", "--words", fp.styles.WORDS_MAX), Arg("refs", "ids", "--refs"))
ASSET_VOCAB = {"picture_lock": list(fp.LOCK_HOLDS["library"]), "asset_states": list(fp.ASSET_STATES), "lock_kinds": list(fp.LOCK_KINDS),
               "lib_routes": list(fp.LIB_ROUTES), "stills_routes": list(fp.STILLS_ROUTES), "picture_makers": stills.rows(),
               "krea_fields": [[k, v] for k, v in fp.krea_prompt.LABELS.items()], "samplers": list(fp.looks.SAMPLERS), "schedulers": list(fp.looks.SCHEDULERS), "ref_kinds": list(fp.REF_KINDS), "steps": list(fp.STEP_NAMES), "symptoms": list(fp.SYMPTOMS)}


def _scene_key(v, b, a):
    return f"scene:{v['sid']}"


def _cut_key(v, b, a):
    return f"film:{v['fid']}"


def _one(have, x: str, on: str) -> str:
    """A list as the ledger has it now with one thing put on or taken off, as fp takes it."""
    have = list(have or [])
    return ",".join([y for y in have if y != x] if on == "off" else have if x in have else [*have, x])


def _shows(v, L) -> dict:
    """ref.link: whom, where or what a picture shows, or a scene it is for."""
    key = fp.OWNED[v["kind"]][3] if v["kind"] != "scene" else "scenes"
    row = next((x for x in fp.library_of(L.data) if x.get("id") == v["id"]), {})
    return {"set": f"--{v['kind']}=" + _one(fp.links(row, key), v["name"], v["on"])}


def _source(v, L) -> dict:
    """source.link: one source picture of a character, a place, a prop or a picture (of: cast:NAME, library:rNNN)."""
    kind, _, name = v["of"].partition(":")
    if kind not in (*guises.KINDS, "library") or not name:
        raise bad("of must name a character, a place, a prop or a picture")
    row = next((x for x in fp.library_of(L.data) if x.get("id") == name), None) if kind == "library" else guises.member(L.data, kind, name)
    return {"kind": "ref" if kind == "library" else kind, "name": name, "set": "--real-refs=" + _one(fp.real_designs.refs(row or {}), v["picture"], v["on"])}


def _example(v, L) -> dict:
    row = next((x for x in L.data.get("styles") or [] if x.get("id") == v["id"]), {})
    return {"set": "--refs=" + _one(fp.styles.refs(row), v["picture"], v["on"])}


def _guise_key(v, b, a):
    return ":".join(guises.split(v["of"])[:2])


def _job_key(v, b, a):
    return f"job:{v.get('id') or v.get('job')}"


def _added_ref(v, b, a):
    if a is None:
        return None
    before = {x.get("id") for x in fp.library_of(b.data)}
    # the last one: a new version of a sheet may put the sheet itself in the library first
    return next((f"library:{x['id']}" for x in reversed(fp.library_of(a.data)) if x.get("id") not in before), None)


def _flag_item(v, b, a):
    return next((f.get("item") for f in b.data.get("flags") or [] if f.get("id") == v["id"]), "project")


def _text_item(v, b, a):
    kind = v["kind"]
    if kind in PROJECT_TEXT:
        return kind
    return f"rung:{v['scope']}/{kind}" if kind in ("beats", "plan") else f"job:{v['scope']}"


def _line_key(v, b, a):
    return f"line:{v['scene']}/{v['id']}"


def _note_shot(v, b, a):
    return f"shot:{v['shot']}"


def _added_line(v, b, a):
    if a is None:
        return None
    lines_of = lambda L: next((s.get("lines") or [] for s in L.data["scenes"] if s["id"] == v["scene"]), [])
    before = {x.get("id") for x in lines_of(b)}
    return next((f"line:{v['scene']}/{x['id']}" for x in lines_of(a) if x.get("id") not in before), None)


def _added(rows: str, word: str):
    """The key of the scene, shot or job that a copy made."""
    ids = lambda L: [x["id"] for sc in L.data["scenes"] for x in ([sc] if rows == "scenes" else sc[rows])]
    return lambda v, b, a: next((f"{word}:{x}" for x in ids(a) if x not in ids(b)), None) if a is not None else None


def _added_named(book: str, word: str):
    """The key of the character or place that a copy made."""
    of = lambda L: L.data["bible"].get(book) or {}
    return lambda v, b, a: next((f"{word}:{x}" for x in of(a) if x not in of(b)), None) if a is not None else None


def _job_op(*tail, args=(), item=_job_key) -> Op:
    return Op(("job", P, "{scene}", *tail), (JOB_SCENE, JOB_ID, *args), item)


def _changed_item(v, b, a):
    """The innermost item a change touched (its first field's), for the snapshot a revert is shown by."""
    s = next((s for s in fp.history(b.data) if s["n"] == int(v["n"]) and s["changes"]), None)
    keys = [k for k, _ in fp.changes.items_of(s["changes"][0]["path"])] if s else []
    return next((k for k in reversed(keys) if not k.startswith(("timeline:", "lock:", "look:", "style:"))), "project")


def _session_key(v, b, a):
    return f"session:{v['id']}"


def _added_session(v, b, a):
    if a is None:
        return None
    before = {x["id"] for x in b.data.get("sessions") or []}
    return next((f"session:{x['id']}" for x in a.data["sessions"] if x["id"] not in before), None)


def _world(v, b, a):
    return "project"  # films and locks belong to the world: its thread, its snapshot


# op -> fp command. A new field is one row here.
FIELD_OPS = {
    "project.set": Op(("project", P, "set"), (  # fp checks each value (fp.project_fields); "" clears length or bpm
        _text("title", "--title", 200), *FORMAT_FIELDS,
        *(_text(k, f"--{k}", 80) for k in fp.PROJECT_ROUTE), _text("background", "--background", fp.BACKGROUND_MAX),
        Arg("bin_days", "int", "--bin-days", lo=0, hi=fp.BIN_MOST), _text("campaign_file", "--campaign-file", 1000)),
        lambda v, b, a: "project"),
    "project.model": Op(("project", P, "set", "{set}"), (  # who answers a step's conversations first; "" clears
        Arg("step", "choice", required=True, choices=fp.STEP_NAMES),
        Arg("model", "assistant", required=True, clear=True)),
        lambda v, b, a: "project", pick=lambda v, L: {"set": f"--model={v['step']}={v['model']}"}),
    "film.add": Op(("film", P, "add"), (_text("title", "--title", 200, required=True), *FILM_FIELDS), _world),
    "film.set": Op(("film", P, "set", "{fid}"), (FILM_ARG, _text("title", "--title", 200), *FILM_FIELDS,
                                                    Arg("song_gain", "num", "--song-gain", lo=fp.AUDIO_GAIN[0], hi=fp.AUDIO_GAIN[1]),
                                                    Arg("song_mute", "bool", "--song-mute"), Arg("song_end", "num", "--song-trim-end", lo=fp.AUDIO_IN[0], hi=fp.AUDIO_IN[1]),
                                                    *(Arg(f"song_{k}", "num", f"--song-{k.replace('_', '-')}", lo=fp.AUDIO_FADE[0], hi=fp.AUDIO_FADE[1]) for k in ("fade_in", "fade_out")),
                                                    Arg("review_arrivals", "bool", "--review-arrivals")), _world),
    "film.fork": Op(("film", P, "fork", "{fid}"), (FILM_ARG, _text("title", "--title", 200, required=True)), _world),
    "film.remove": Op(("film", P, "remove", "{fid}"), (FILM_ARG,), _world),
    "film.from_clip": Op((), (FILM_ARG, Arg("plan", "object", required=True)), _world, run="film_from_clip"),  # clip_shots.build
    "scene.add": Op(("scene", P, "add", "{sid}"), (SCENE_ARG, _text("name", "--name", required=True),
                                                  _text("purpose", "--purpose"), SCENE_FIELDS[0],
                                                  Arg("film", "id", "--film")), _scene_key),
    "scene.set": Op(("scene", P, "set", "{sid}"), (SCENE_ARG, _text("name", "--name"), _text("purpose", "--purpose"),
                                                  *SCENE_FIELDS, Arg("film", "id", "--film")), _scene_key),
    "scene.copy": Op(("scene", P, "copy", "{sid}"), (SCENE_ARG,), _added("scenes", "scene")),
    "scene.park": Op(("scene", P, "{act}", "{sid}"), (SCENE_ARG, Arg("on", "bool", required=True)), _scene_key,
                     pick=lambda v, L: {"act": "park" if v["on"] == "on" else "unpark"}),
    "scene.remove": Op(("scene", P, "remove", "{sid}"), (SCENE_ARG,), _scene_key),
    "scene.cut": Op(("scene", P, "cut", "{sid}", "{step}"), (SCENE_ARG, Arg("step", "choice", required=True, choices=cut.STEPS), Arg("shot", "id", "--shot"),
                                                             Arg("piece", "id", "--piece"), Arg("take", "name", "--take"), Arg("from", "num", "--from"), Arg("to", "num", "--to"),
                                                             Arg("lead", "num", "--lead", lo=-3600.0), Arg("tail", "num", "--tail", lo=-3600.0),
                                                             Arg("mute", "bool", "--mute"), Arg("gain", "num", "--gain", lo=fp.AUDIO_GAIN[0], hi=fp.AUDIO_GAIN[1]),
                                                             *(Arg(k, "num", f"--{k.replace('_', '-')}", lo=fp.AUDIO_FADE[0], hi=fp.AUDIO_FADE[1]) for k in ("fade_in", "fade_out"))),
                    lambda v, b, a: f"timeline:{v['sid']}"),
    # the cuts of a film; one is in use
    "cut.new": Op(("cut", P, "new", "--film", "{fid}"), (FILM_ARG, _text("name", "--name", 80)), _cut_key),
    "cut.set": Op(("cut", P, "set", "{id}", "--film", "{fid}"), (FILM_ARG, JOB_ID, _text("name", "--name", 80), _text("note", "--note", 500)), _cut_key),
    "cut.use": Op(("cut", P, "use", "{id}", "--film", "{fid}"), (FILM_ARG, JOB_ID), _cut_key),
    "cut.remove": Op(("cut", P, "remove", "{id}", "--film", "{fid}"), (FILM_ARG, JOB_ID), _cut_key),
    # who makes a property: hand (kept as it is) or ai (may be reworked)
    "made.set": Op(("made", P, "{item}", "{keys}", "{by}"), (Arg("item", "name", required=True), Arg("keys", "name", required=True),
                                                          Arg("by", "choice", required=True, choices=(fp.model.HAND, fp.model.AI))),
                   lambda v, b, a: v["item"]),
    # what is out of date and still fits as it is; for a scene: what was set by hand stays beside its plan
    "still.right": Op(("still-right", P, "{item}"), (Arg("item", "name", required=True),), lambda v, b, a: v["item"]),
    "shot.add": Op(("shot", P, "{scene}", "add", "{id}"), (JOB_SCENE, JOB_ID, Arg("after", "id", "--after"), SHOT_LENGTH, *SHOT_FIELDS),
                   lambda v, b, a: f"shot:{v['id']}"),
    "shot.set": Op(("shot", P, "{scene}", "set", "{id}"), (JOB_SCENE, JOB_ID, SHOT_LENGTH, Arg("step", "choice", "--step", choices=("earlier", "later")), *SHOT_FIELDS),
                   lambda v, b, a: f"shot:{v['id']}"),
    # a note at a moment of a shot, and what it is to change (kinds.NOTE_FOR)
    "note.add": Op(("note", P, "{shot}"), (NOTE_SHOT, Arg("for", "choice", "--for", required=True, choices=tuple(fp.kinds.NOTE_FOR)), Arg("t", "num", "--t", required=True),
                                           _text("text", "--text", required=True), Arg("on", "id", "--on")), _note_shot),
    "note.set": Op(("note", P, "{shot}", "change", "{id}"), (NOTE_SHOT, JOB_ID, Arg("for", "choice", "--for", choices=tuple(fp.kinds.NOTE_FOR)), _text("text", "--text"),
                                                             Arg("done", "switch", "--done"), Arg("open", "switch", "--open")), _note_shot),
    "note.remove": Op(("note", P, "{shot}", "remove", "{id}"), (NOTE_SHOT, JOB_ID), _note_shot),
    "shot.copy": Op(("shot", P, "{scene}", "copy", "{id}"), (JOB_SCENE, JOB_ID), _added("shots", "shot")),
    "shot.remove": Op(("shot", P, "{scene}", "remove", "{id}"), (JOB_SCENE, JOB_ID),
                      lambda v, b, a: f"shot:{v['id']}"),
    "shot.picture.remove": Op(("shot", P, "{scene}", "picture-remove", "{id}"), (JOB_SCENE, JOB_ID), lambda v, b, a: f"shot:{v['id']}"),
    "shot.picture.want": Op(("shot", P, "{scene}", "picture-want", "{id}"), (JOB_SCENE, JOB_ID, _text("prompt", "--prompt", fp.PROMPT_MAX)),
                            lambda v, b, a: (e := a and fp.rough_stills.begun(a.data, v["id"])) and f"library:{e['id']}"),
    "cast.set": Op(("cast", P, "{verb}", "{name}"), (Arg("name", "name", required=True), *CAST_FIELDS, *REAL_FIELDS),
                   lambda v, b, a: f"cast:{v['name']}",
                   pick=lambda v, L: {"verb": "set" if v["name"] in (L.data["bible"].get("cast") or {}) else "add"}),
    **{f"{kind}.rename": Op((kind, P, "rename", "{name}", "{to}"), (Arg("name", "name", required=True), Arg("to", "name", required=True)),
                            lambda v, b, a, kind=kind: f"{kind}:{v['to' if a is not None else 'name']}") for kind in guises.KINDS},
    # one word of an earlier name that is this one (naming.settle); at: its mark in the assets' `mentions`
    **{f"{kind}.settle": Op((kind, P, "settle", "{name}", "{at}"), (Arg("name", "name", required=True), Arg("at", "id", required=True)),
                            lambda v, b, a, kind=kind: f"{kind}:{v['name']}") for kind in guises.KINDS},
    "cast.copy": Op(("cast", P, "copy", "{name}"), (Arg("name", "name", required=True),), _added_named("cast", "cast")),
    "cast.remove": Op(("cast", P, "remove", "{name}"), (Arg("name", "name", required=True),),
                      lambda v, b, a: f"cast:{v['name']}"),
    "location.set": Op(("location", P, "{verb}", "{name}"),
                       (Arg("name", "name", required=True),
                        Arg("plate", "file", "--plate", exts=tuple(IMAGE_EXT), clear=True), _text("about", "--about", fp.LOOK_MAX),
                        *REAL_FIELDS),
                       lambda v, b, a: f"location:{v['name']}",
                       pick=lambda v, L: {"verb": "set" if v["name"] in (L.data["bible"].get("locations") or {})
                                          else "add"}),
    # the picture a wanted sheet or plate is filled with; unlike set it never replaces one or makes the entry
    **{f"{kind}.fill": Op((kind, P, "fill", "{name}", "{file}"),
                          (Arg("name", "name", required=True), Arg("file", "file", required=True, exts=tuple(IMAGE_EXT))),
                          lambda v, b, a, kind=kind: f"{kind}:{v['name']}") for kind in guises.KINDS},
    "prop.set": Op(("prop", P, "{verb}", "{name}"),
                   (Arg("name", "name", required=True), Arg("picture", "file", "--picture", exts=tuple(IMAGE_EXT), clear=True), _text("about", "--about", fp.LOOK_MAX),
                    *REAL_FIELDS),
                   lambda v, b, a: f"prop:{v['name']}",
                   pick=lambda v, L: {"verb": "set" if v["name"] in (L.data["bible"].get("props") or {}) else "add"}),
    "prop.copy": Op(("prop", P, "copy", "{name}"), (Arg("name", "name", required=True),), _added_named("props", "prop")),
    "prop.remove": Op(("prop", P, "remove", "{name}"), (Arg("name", "name", required=True),), lambda v, b, a: f"prop:{v['name']}"),
    "prop.state": Op(("prop", P, "state", "{name}", "{state}"), (Arg("name", "name", required=True), *STATE_ARGS), lambda v, b, a: f"prop:{v['name']}"),
    "location.copy": Op(("location", P, "copy", "{name}"), (Arg("name", "name", required=True),), _added_named("locations", "location")),
    "location.remove": Op(("location", P, "remove", "{name}"), (Arg("name", "name", required=True),),
                          lambda v, b, a: f"location:{v['name']}"),
    "cast.state": Op(("cast", P, "state", "{name}", "{state}"), (Arg("name", "name", required=True), *STATE_ARGS),
                     lambda v, b, a: f"cast:{v['name']}"),
    "location.state": Op(("location", P, "state", "{name}", "{state}"),
                         (Arg("name", "name", required=True), *STATE_ARGS), lambda v, b, a: f"location:{v['name']}"),
    "ref.add": Op(("ref", P, "add", "{file}"), (Arg("file", "file", required=True, exts=REF_EXTS), *REF_FIELDS,
                                                *REF_MADE, *REAL_FIELDS), _added_ref),
    "ref.set": Op(("ref", P, "set", "{id}"), (JOB_ID, *REF_FIELDS, _text("of", "--fields-of", 40), *REF_MADE, *REAL_FIELDS), lambda v, b, a: f"library:{v['id']}"),
    # one thing put on or taken off a list as it stands in the ledger: a page never sends the list it was drawn with
    "ref.link": Op(("ref", P, "set", "{id}", "{set}"), (JOB_ID, Arg("kind", "choice", required=True, choices=(*guises.KINDS, "scene")), Arg("name", "name", required=True),
                                                       Arg("on", "bool", required=True)), lambda v, b, a: f"library:{v['id']}", pick=_shows),
    "source.link": Op(("{kind}", P, "set", "{name}", "{set}"), (Arg("of", "name", required=True, limit=200), Arg("picture", "id", required=True), Arg("on", "bool", required=True)),
                      lambda v, b, a: v["of"], pick=_source),
    "style.link": Op(("style", P, "set", "{id}", "{set}"), (JOB_ID, Arg("picture", "id", required=True), Arg("on", "bool", required=True)), _world, pick=_example),
    "ref.remove": Op(("ref", P, "remove", "{id}"), (JOB_ID,), lambda v, b, a: f"library:{v['id']}"),
    "ref.state": Op(("ref", P, "state", "{id}", "{state}"), (JOB_ID, *STATE_ARGS), lambda v, b, a: f"library:{v['id']}"),
    "ref.want": Op(("ref", P, "want"), (Arg("kind", "choice", "--kind", required=True, choices=tuple(fp.REF_KINDS)),
                                        _text("about", "--about", required=True),
                                        *(a for a in REF_FIELDS if a.key != "about"), *REAL_FIELDS), _added_ref),
    "ref.fill": Op(("ref", P, "fill", "{id}", "{file}"),  # the file: one the upload put in the inbox, or the project's
                   (JOB_ID, Arg("file", "file", required=True, exts=REF_EXTS), *REF_MADE),
                   lambda v, b, a: f"library:{v['id']}"),
    # a picture asked for after one that is there: the same again, or its look on another subject
    "ref.another": Op(("ref", P, "another", "{id}"), (JOB_ID,), _added_ref),
    "ref.samelook": Op(("ref", P, "same-look", "{id}"),
                       (JOB_ID, _text("about", "--about", required=True),
                        *(a for a in REF_FIELDS if a.key not in ("about", "route"))), _added_ref),
    # making pictures (pictures.py): one more of a character or place, one's prompt from its own words, a choice
    **{f"{kind}.picture": Op(("picture", P, "add", "{of}"),
                          (Arg("name", "name", required=True), Arg("guise", "id"), _text("about", "--about"), Arg("route", "choice", "--route", choices=fp.LIB_ROUTES)),
                          _added_ref,
                          pick=lambda v, L, kind=kind: {"of": f"{kind}:{v['name']}" + (f"/{v['guise']}" if v.get("guise") else "")}) for kind in fp.pictures.BOOKS},
    # the looks of a character or a place (guise.py); `of` and `look`: cast:NAME/gNN
    "guise.add": Op(("guise", P, "add", "{of}"), (Arg("of", "name", required=True, limit=200), _text("name", "--name", 80, required=True), _text("about", "--about", fp.LOOK_MAX)), _guise_key),
    "guise.set": Op(("guise", P, "set", "{of}"), (Arg("of", "name", required=True, limit=200), _text("name", "--name", 80), _text("about", "--about", fp.LOOK_MAX),
                                                  Arg("picture", "id", "--picture", clear=True)), _guise_key),
    "guise.remove": Op(("guise", P, "remove", "{of}"), (Arg("of", "name", required=True, limit=200),), _guise_key),
    # a picture is no longer one of a look's; it stays in the library
    "guise.picture.remove": Op(("guise", P, "picture-remove", "{of}", "{picture}"), (Arg("of", "name", required=True, limit=200), Arg("picture", "id", required=True)), _guise_key),
    "guise.wear": Op(("guise", P, "wear", "{sid}", "{look}"), (SCENE_ARG, Arg("look", "name", required=True, limit=200)), _scene_key),
    "cast.newlook": Op(("picture", P, "new", "{of}"), (Arg("name", "name", required=True), *NEW_LOOK), _added_ref,
                       pick=lambda v, L: {"of": f"cast:{v['name']}"}),
    "ref.newlook": Op(("picture", P, "new", "{of}"), (JOB_ID, *NEW_LOOK), _added_ref,
                      pick=lambda v, L: {"of": f"library:{v['id']}"}),
    "picture.make": Op(("picture", P, "make", "{id}"), (JOB_ID, Arg("route", "choice", "--route", choices=fp.LIB_ROUTES)),
                       lambda v, b, a: f"library:{v['id']}"),
    **{f"picture.{k}": Op(("picture", P, k, "{id}", "{n}"), (JOB_ID, Arg("n", "int", required=True, lo=1, hi=100000)),
                          lambda v, b, a: f"library:{v['id']}") for k in fp.pictures.DIRECTORS},
    "lock.add": Op(("lock", P, "add"), (Arg("kind", "choice", "--kind", required=True, choices=fp.LOCK_KINDS),
                                        *LOCK_FIELDS, _text("text", "--text", fp.LOCK_TEXT_MAX, required=True)), _world),
    "lock.set": Op(("lock", P, "set", "{id}"), (JOB_ID, Arg("kind", "choice", "--kind", choices=fp.LOCK_KINDS),
                                                *LOCK_FIELDS, _text("text", "--text", fp.LOCK_TEXT_MAX)), _world),
    "lock.state": Op(("lock", P, "state", "{id}", "{state}"), (JOB_ID, *STATE_ARGS), _world),
    "lock.remove": Op(("lock", P, "remove", "{id}"), (JOB_ID,), _world),
    "style.add": Op(("style", P, "add"), (_text("title", "--title", 120, required=True), *STYLE_FIELDS), _world),
    "style.set": Op(("style", P, "set", "{id}"), (JOB_ID, _text("title", "--title", 120), *STYLE_FIELDS), _world),
    # the style of the world, or a film's or a wanted picture's own; id none: no style there; same: no choice of its own
    "style.use": Op(("style", P, "use", "{id}"), (JOB_ID, Arg("film", "id", "--film"), Arg("ref", "id", "--for")),
                    lambda v, b, a: f"library:{v['ref']}" if v.get("ref") else "project"),
    "style.remove": Op(("style", P, "remove", "{id}"), (JOB_ID,), _world),
    "look.add": Op(("look", P, "add"), (_text("title", "--title", 200), _text("recipe", "--recipe", 400), Arg("of", "id", "--of")),
                   _world),
    "look.set": Op(("look", P, "set", "{id}"), (JOB_ID, _text("title", "--title", 200), *LOOK_FIELDS), _world),
    # the look the world's pictures are made with, or a film's or a wanted picture's own; id none: no own look
    "look.use": Op(("look", P, "use", "{id}"), (JOB_ID, Arg("film", "id", "--film"), Arg("ref", "id", "--for")),
                   lambda v, b, a: f"library:{v['ref']}" if v.get("ref") else "project"),
    "look.remove": Op(("look", P, "remove", "{id}"), (JOB_ID,), _world),
    "job.add": _job_op("add", "{id}", args=(*JOB_FIELDS, Arg("grade", "choice", "--grade", choices=fp.GRADES),
                                               Arg("pictures", "rows", "--pictures", limit=20000))),  # those the form showed
    "job.set": _job_op("set", "{id}", args=(*JOB_FIELDS, *H3_FIELDS)),
    "job.rehearse": _job_op("rehearse", "{id}", item=lambda v, b, a: f"job:{next((jb['id'] for sc in (a or b).data['scenes'] for jb in sc['jobs'] if jb.get('rehearses') == v['id']), v['id'])}"),
    "job.guide": Op((), (JOB_SCENE, JOB_ID), _job_key, run="guide_to_take"),  # its shots' stretch of the blockout in use, as its guide clip
    "job.track": Op((), (JOB_SCENE, JOB_ID, *TRACK_FIELDS, Arg("who", "name")), lambda v, b, a: _added("jobs", "job")(v, b, a) or _job_key(v, b, a),
                    run="track_to_take"),  # it follows a stretch of a clip, or a track of it, that was made ready (track_runs.py)
    # a frame of the clip a shot of it came from, pulled and attached to it as its framing; and one for each of its shots that has none
    "job.frame": Op(("shot", P, "{scene}", "frame", "{shot}", "--take", "{id}"), (JOB_SCENE, JOB_ID, Arg("shot", "id", required=True), Arg("at", "num", "--at")), _job_key),
    "job.frames": Op(("shots", P, "{scene}", "frames", "--take", "{id}"), (JOB_SCENE, JOB_ID), _job_key),
    "job.copy": _job_op("copy", "{id}", item=_added("jobs", "job")),
    "job.anew": Op((), (JOB_SCENE, JOB_ID), _added("jobs", "job"), run="new_take_from"),  # a copy of it with that stretch as its guide clip
    "job.remove": _job_op("remove", "{id}"),
    "job.archive": Op(("job", P, "{scene}", "{act}", "{id}"), (JOB_SCENE, JOB_ID, Arg("on", "bool", required=True)), _job_key,
                      pick=lambda v, L: {"act": "archive" if v["on"] == "on" else "unarchive"}),
    "take.remove": Op(("take", P, "{id}", "{n}", "remove"), (JOB_ID, Arg("n", "int", required=True, lo=1, hi=100000)),
                      lambda v, b, a: f"take:{v['id']}/{v['n']}"),
    "take.draft": Op(("take", P, "{job}", "{n}", "draft"), (Arg("job", "id", required=True), Arg("n", "int", required=True, lo=1, hi=100000)),
                     lambda v, b, a: f"take:{v['job']}/{v['n']}"),
    "take.name": Op(("take", P, "{id}", "{n}", "name"), (
        JOB_ID, Arg("n", "int", required=True, lo=1, hi=100000), _text("name", "--name", 80, required=True)),
                    lambda v, b, a: f"take:{v['id']}/{v['n']}"),
    "job.ref.add": _job_op("ref", "{id}", "add", "{ref}", args=(
        Arg("ref", "id", required=True), Arg("role", "choice", "--role", required=True, choices=fp.REF_ROLES),
        Arg("at", "num", "--at"), Arg("pos", "int", "--pos", lo=1, hi=1000))),
    "job.ref.set": _job_op("ref", "{id}", "set", "{ref}", args=(
        Arg("ref", "id", required=True), Arg("role", "choice", "--role", choices=fp.REF_ROLES),
        Arg("new_role", "choice", "--new-role", choices=fp.REF_ROLES), Arg("by", "id", "--by"), Arg("at", "num", "--at", clear=True),
        Arg("pos", "int", "--pos", lo=1, hi=1000))),
    "job.ref.remove": _job_op("ref", "{id}", "remove", "{ref}", args=(
        Arg("ref", "id", required=True), Arg("role", "choice", "--role", choices=fp.REF_ROLES))),
    "job.ref.clear": _job_op("ref", "{id}", "clear"),
    "job.ref.fill": _job_op("ref", "{id}", "fill"),  # the pictures of its shots it does not send yet
    "prompt.clear": Op(("review", P, "{id}", "prompt", "{v}", "unuse"), (JOB_ID, Arg("v", "version", required=True)), _job_key),
    "job.grade": _job_op("grade", "{id}", "{grade}", args=(
        Arg("grade", "choice", required=True, choices=fp.GRADES),)),
    "job.segment.add": _job_op("segment", "{id}", "add", args=(*SEG_FIELDS, Arg("pos", "int", "--pos", lo=1,
                                                                                  hi=fp.CHAIN_MAX))),
    "job.segment.set": _job_op("segment", "{id}", "set", "{k}", args=(SEG_K, *SEG_FIELDS)),
    "job.segment.remove": _job_op("segment", "{id}", "remove", "{k}", args=(SEG_K,)),
    "job.segment.clear": _job_op("segment", "{id}", "clear"),
    "gate.finish": Op(("gate", P, "finish", "{state}", "--film", "{fid}"), (FILM_ARG, Arg("state", "choice", required=True, choices=("pass", "pending")),
                           _text("note", "--evidence")), lambda v, b, a: f"film:{v['fid']}"),
    "continuity.set": Op(("continuity", P, "set", "{sid}"), (
        SCENE_ARG, Arg("time", "choice", "--time", choices=fp.continuity.TIMES, clear=True), Arg("cast", "name", "--cast"),
        Arg("new_day", "bool", "--new-day"), _text("scene_props", "--scene-props", fp.continuity.TEXT_MAX),
        *(_text(f, f"--{f}", fp.continuity.TEXT_MAX) for f in fp.continuity.FIELDS),
        *(_text(f"{f}_why", f"--{f.replace('_', '-')}-why", fp.continuity.TEXT_MAX)
          for f in (*fp.continuity.KEYS, *fp.continuity.FIELDS))), _scene_key),
    "change.revert": Op(("revert", P, "{n}"), (Arg("n", "int", required=True, lo=1, hi=10 ** 9),
                                               Arg("seen", "int", "--seen", required=True, lo=1, hi=10 ** 9)),
                        _changed_item),
    "text.new": Op((), (Arg("scope", "key", required=True, limit=120),
                        Arg("kind", "choice", required=True, choices=TEXT_KINDS),
                        Arg("text", "body", required=True, limit=MAX_VERSION_TEXT), _text("note", "--note"),
                        Arg("parent", "version", "--parent")), _text_item, run="text_new"),
    "text.amend": Op((), (Arg("scope", "key", required=True, limit=120),
                          Arg("kind", "choice", required=True, choices=PROJECT_TEXT),
                          Arg("v", "version", required=True), Arg("base", "id", required=True),
                          Arg("text", "body", required=True, limit=MAX_VERSION_TEXT), _text("note", "--note")),
                     _text_item, run="text_amend"),
    "text.settle": Op((), (Arg("scope", "key", required=True, limit=120),  # what a first draft assumed (assumed.py)
                           Arg("kind", "choice", required=True, choices=("story", "script", "beats")),
                           Arg("v", "version", required=True), Arg("base", "id", required=True),
                           Arg("accept", "lines"), Arg("strike", "lines")), _text_item, run="text_settle"),
    "beat.set": Op((), (*BEAT_ARGS, Arg("n", "int", required=True, lo=1, hi=999), _text("text", "--text", 600, required=True)), _text_item, run="beat_set"),
    "beat.add": Op((), (*BEAT_ARGS, Arg("after", "int", required=True, lo=0, hi=999), _text("text", "--text", 600, required=True)), _text_item, run="beat_add"),
    "beat.first": Op((), (Arg("scope", "key", required=True, limit=120), Arg("kind", "choice", required=True, choices=("beats",)),
                          _text("text", "--text", 600, required=True)), _text_item, run="beat_first"),
    "beat.move": Op((), (*BEAT_ARGS, Arg("n", "int", required=True, lo=1, hi=999),
                         Arg("step", "choice", required=True, choices=("earlier", "later"))), _text_item, run="beat_move"),
    "beat.remove": Op((), (*BEAT_ARGS, Arg("n", "int", required=True, lo=1, hi=999)), _text_item, run="beat_remove"),
    "text.remove": Op((), (Arg("scope", "key", required=True, limit=120),
                           Arg("kind", "choice", required=True, choices=PROJECT_TEXT),
                           Arg("v", "key", required=True, limit=20),
                           Arg("expect", "versions", required=True)), _text_item, run="text_remove"),
    "session.add": Op((), (_text("title", "--title", 200, required=True),
                           Arg("text", "body", required=True, limit=fp.sessions.NOTES_MAX)), _added_session, run="session_add"),
    "session.settle": Op(("session", P, "settle", "{id}"), (JOB_ID, Arg("accept", "ids", "--accept"),
                                                            Arg("strike", "ids", "--strike"),
                                                            Arg("added", "ids", "--added")), _session_key),
    **{f"session.{op}": Op(("session", P, op, "{id}"), (JOB_ID, Arg("seen", "id", "--seen", required=True)), _session_key)
       for op in ("write", "strike")},  # the change to the campaign file that was on screen
    "session.mend": Op(("session", P, "mend"), (Arg("how", "choice", "--how", required=True, choices=("back", "leave")),), _world),
    "session.remove": Op(("session", P, "remove", "{id}"), (JOB_ID,), _session_key),
    "line.add": Op(("line", P, "{scene}", "add"),
                   (JOB_SCENE, Arg("who", "name", "--who", required=True),
                    _text("text", "--text", fp.LINE_TEXT_MAX, required=True), *LINE_FIELDS[2:]), _added_line),
    "line.set": Op(("line", P, "{scene}", "set", "{id}"), (JOB_SCENE, JOB_ID, *LINE_FIELDS, LINE_CLIP, LINE_GAIN), _line_key),
    # a line's recording out of a longer one: of a line that is there, or of a new one
    "line.cut": Op(("line", P, "{scene}", "cut", "{id}"), (JOB_SCENE, JOB_ID, *CUT_FROM, *LINE_FIELDS), _line_key),
    "line.cut_new": Op(("line", P, "{scene}", "cut"), (JOB_SCENE, *CUT_FROM, Arg("who", "name", "--who", required=True),
                                                       _text("text", "--text", fp.LINE_TEXT_MAX, required=True), *LINE_FIELDS[2:]), _added_line),
    "recording.add": Op(("ref", P, "add", "{file}", "--tags=recording"),
                        (Arg("file", "file", required=True, exts=tuple(AUDIO_EXT), to="audio"), _text("name", "--name", 80)), _added_ref),
    "line.copy": Op(("line", P, "{scene}", "copy", "{id}"), (JOB_SCENE, JOB_ID), _added_line),
    "line.remove": Op(("line", P, "{scene}", "remove", "{id}"),
                      (JOB_SCENE, JOB_ID, Arg("keep_audio", "switch", "--keep-audio"),
                       Arg("with_audio", "switch", "--with-audio")), _line_key),
    "package.write": Op(("package", P, "{job}", "--write"), (Arg("job", "id", required=True),), _job_key),
    "learn.add": Op(("learn", P, "add", "--by=director"),
                    (_text("text", "--text", fp.LEARNING_MAX, required=True), _text("source", "--source"),
                     Arg("platform", "switch", "--platform")), lambda v, b, a: "project"),
    "learn.set": Op(("learn", P, "set", "{id}"),
                    (JOB_ID, Arg("state", "choice", "--state", required=True, choices=LEARN_STATES),
                     _text("note", "--note")), lambda v, b, a: "project"),
    "flag.add": Op(("flag", P, "add", "--by=director"),
                   (Arg("item", "key", "--item", required=True, limit=MAX_KEY),
                    _text("text", "--text", required=True), _text("cause", "--cause")),
                   lambda v, b, a: v["item"].strip()),
    "check.flag": Op((), (_text("at", None, 40, required=True), _text("film", None, 40), Arg("n", "int", required=True, lo=1, hi=consistency.MAX_ROWS)),
                     lambda v, b, a: "project", run="check_flag"),  # a row of the consistency read, as Gemini's flag
    "flag.set": Op(("flag", P, "set", "{id}"),
                   (JOB_ID, Arg("state", "choice", "--state", required=True, choices=fp.FLAG_STATES),
                    _text("note", "--note")), _flag_item),
}
