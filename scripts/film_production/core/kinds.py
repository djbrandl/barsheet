"""The words of the platform, each once: every kind of thing, the states it can be in, its fields, and what can be done with it.
Nothing here reads a ledger. standing.py says which state a thing is in; model.py takes the names of its properties from here;
the desk's pages have the same table as desk/static/js/schema.js, written by `python -m film_production.core.kinds` from this file
(a test holds the two together). A new word is written here and nowhere else."""
from __future__ import annotations

import json

# ----------------------------------------------------------------------------- kinds: the first part of a thread key
KINDS = {  # key: (word, plural, icon, the kind it belongs to)
    "world": ("World", "Worlds", "world", None),
    "film": ("Film", "Films", "film", "world"),
    "scene": ("Scene", "Scenes", "scene", "film"),
    "beat": ("Beat", "Beats", "beat", "scene"),
    "shot": ("Shot", "Shots", "shot", "scene"),
    "job": ("Run", "Runs", "run", "scene"),
    "take": ("Take", "Takes", "take", "job"),
    "cut": ("Cut", "Cuts", "cut", "film"),
    "piece": ("Piece", "Pieces", "take", "cut"),
    "line": ("Line", "Lines", "lines", "scene"),
    "audio": ("Sound", "Sounds", "speaker", "scene"),
    "cast": ("Character", "Characters", "cast", "world"),
    "location": ("Place", "Places", "place", "world"),
    "prop": ("Prop", "Props", "prop", "world"),
    "guise": ("Look", "Looks", "look", "cast"),
    "library": ("Picture", "Pictures", "picture", "world"),
    "style": ("Style", "Styles", "style", "world"),
    "look": ("Recipe", "Recipes", "look", "world"),
    "lock": ("Fixed words", "Fixed words", "lock", "world"),
    "voice": ("Voice", "Voices", "voice", "cast"),
    "recording": ("Recording", "Recordings", "wave", "world"),
    "flag": ("Reminder", "Reminders", "flag", None),
    "story": ("Idea", "Ideas", "idea", "film"),
    "script": ("Script", "Scripts", "script", "film"),
    "song": ("Song brief", "Song briefs", "song", "film"),
    "prompt": ("Prompt", "Prompts", "prompt", "job"),
    "beats": ("Beat list", "Beat lists", "beat", "scene"),
    "plan": ("Shot plan", "Shot plans", "list", "scene"),
    "stills": ("Stills", "Stills", "library", "scene"),
    "previs": ("Pre-vis", "Pre-vis", "storyboard", "scene"),
    "blockout": ("Blockout", "Blockouts", "package", "scene"),
}

# ----------------------------------------------------------------------------- states
MARKS = {  # what a mark says wherever it stands, in the order the pages explain them
    "you": "Waits for you", "going": "Being made now", "failed": "Failed, or its file is missing", "done": "There, or in use",
    "ready": "Begun, or ready for what comes next", "none": "Not there yet", "off": "Set aside, or not in use"}
DRAWN = {"line": {"recorded": "wave", "changed": "stale", "in_take": "take"}}  # states drawn with an icon of their own: what the thing has
STATES = {  # {kind: {state: (words, mark)}}
    "film": {"open": ("in progress", "ready"), "finished": ("finished", "done")},
    "scene": {"going": ("being made", "going"), "failed": ("a run failed", "failed"), "waits": ("waits for you", "you"), "no_beats": ("no beats yet", "none"), "no_shots": ("no shots yet", "none"), "open": ("in progress", "ready"), "in_cut": ("in the cut", "done")},
    "beat": {"no_shot": ("no shot yet", "none"), "has_shot": ("has a shot", "ready")},
    "shot": {"waits": ("a take waits for you", "you"), "in_cut": ("in the cut", "done"), "left_out": ("left out of the cut", "off"), "has_run": ("has a run", "ready"), "no_run": ("no run yet", "none")},
    "job": {"going": ("being made", "going"), "no_answer": ("sent, no answer yet", "you"), "unfetched": ("paid, not here yet", "you"), "failed": ("failed", "failed"), "queued": ("lined up", "going"), "waits": ("a take waits for you", "you"), "replaced": ("replaced", "off"), "in_cut": ("in the cut", "done"), "part": ("partly in the cut", "ready"), "none_picked": ("no take in the cut", "ready"), "rehearsal": ("rehearsed", "off"), "ready": ("ready to start", "ready"), "no_prompt": ("no prompt yet", "none"), "no_video": ("no video yet", "none")},
    "take": {"failed": ("failed", "failed"), "in_cut": ("in the cut", "done"), "not_shown": ("used, but another shows", "off"), "was_in_cut": ("was in the cut", "off"), "aside": ("set aside", "off"), "waits": ("waits for you", "you"), "not_picked": ("not used", "off"), "rehearsal": ("a rehearsal", "off")},
    "cut": {"finished": ("finished", "done"), "in_use": ("in use", "done"), "not_in_use": ("not in use", "off")},
    "line": {"recorded": ("recorded", "done"), "changed": ("changed since it was recorded", "ready"), "in_take": ("said in the take", "done"), "not_recorded": ("not recorded yet", "none")},
    "cast": {"has_picture": ("has a picture", "done"), "no_picture": ("no picture yet", "none")},
    "location": {"has_picture": ("has a picture", "done"), "no_picture": ("no picture yet", "none")},
    "prop": {"has_picture": ("has a picture", "done"), "no_picture": ("no picture yet", "none")},
    "library": {"to_choose": ("waits for your choice", "you"), "not_made": ("not made yet", "none"), "missing": ("file missing", "failed"), "in_use": ("in use", "done"), "not_in_use": ("not in use", "off")},
    "style": {"in_use": ("in use", "done"), "not_in_use": ("not in use", "off")},
    "look": {"in_use": ("in use", "done"), "not_in_use": ("not in use", "off")},
    "audio": {"in_cut": ("in the cut", "done"), "muted": ("muted", "off")},
    "lock": {"in_use": ("in use", "done"), "not_in_use": ("not in use", "off")},
}

# ----------------------------------------------------------------------------- links: how a thing stands to another, on its page
LINKS = {  # {a thing: {what it has to do with: the words before it}}
    "story": {"film": "Written from", "script": "Became"},
    "script": {"story": "Written from", "scene": "Became"},
    "song": {"film": "Heard in"},
    "scene": {"script": "Written from", "shot": "Made of", "job": "Filmed by", "take": "Plays", "audio": "Sounds", "cut": "Plays in"},
    "shot": {"scene": "Belongs to", "beat": "Shows", "job": "Filmed by", "take": "Seen in"},
    "job": {"scene": "Belongs to", "shot": "Films", "cast": "Shows", "job": "Rehearsal of", "take": "Rehearsed in"},
    "take": {"job": "Made by", "shot": "Shows", "library": "Was sent", "cut": "Plays in"},
    "cast": {"shot": "Seen in", "job": "Filmed by", "take": "Made into", "style": "Drawn in", "world": "Belongs to"},
    "library": {"cast": "Shows", "job": "Sent by"},
    "cut": {"film": "Belongs to"},
    "voice": {"cast": "Voice of", "line": "Speaks"},
    "recording": {"line": "Cut into"},
    "audio": {"line": "Comes from", "song": "Comes from"},
}

# how a step of a film stands, on its tab
STEP_STATES = {"done": ("done", "check"), "current": ("what comes next is here", None), "open": ("something is still missing", None),
               "skipped": ("none yet", None), "ahead": ("", None)}

# ----------------------------------------------------------------------------- acts: a press or a menu's row
ACTS = {  # key: (words, icon). A menu has its rows in this order; "remove" is the last of any
    "open": ("Open", "read"),
    "watch": ("Watch", "take"),
    "start": ("Start", "start"),
    "use": ("Use this", "use"),
    "aside": ("Set aside", "aside"),
    "finish": ("Finish film", "finish"),
    "reopen": ("Reopen film", "film"),
    "write": ("Edit", "edit"),
    "write_ai": ("Write with {ai}", "claude"),
    "new": ("New", "add"),
    "add": ("Add", "add"),
    "upload": ("Upload", "upload"),
    "by_hand": ("Make by hand", "model"),
    "fetch": ("Fetch", "inbox"),
    "copy": ("Make a copy", "copy"),
    "move_earlier": ("Move earlier", "earlier"),
    "move_later": ("Move later", "later"),
    "leave_out": ("Leave out", "strike"),
    "put_back": ("Put back", "backup"),
    "again": ("Use it again", "copy"),
    "choose_take": ("Choose take", "take"),
    "cut_line": ("Cut this line", "cut"),
    "start_here": ("Start it here", "startHere"),
    "end_here": ("End it here", "endHere"),
    "lock": ("Lock", "lock"),
    "unlock": ("Unlock", "lock"),
    "ask": ("Ask {ai}", "chat"),
    "check": ("Check with {ai}", "touches"),
    "check_gemini": ("Check with Gemini", "find"),
    "describe": ("Describe picture", "picture"),
    "update": ("Update", "refresh"),
    "price": ("Get price", "money"),
    "budget": ("Set budget", "money"),
    "queue": ("Queue", "queue"),
    "stop": ("Stop", "stop"),
    "compare": ("Compare", "compare"),
    "note": ("Write note", "note"),
    "remind": ("Remind me", "flag"),
    "undo": ("Undo", "revert"),
    "history": ("See history", "history"),
    "settings": ("See settings", "settings"),
    "export": ("Export", "download"),
    "clear": ("Clear text", "clear"),
    "accept": ("Accept", "check"),
    "dismiss": ("Dismiss", "reject"),
    "save": ("Save", "check"),
    "cancel": ("Cancel", "reject"),
    "refresh": ("Refresh", "refresh"),
    "copy_text": ("Copy text", "copy"),
    "send": ("Send", "send"),
    "look_up": ("Look things up online", "world"),
    "show_chat": ("Show chat", "panel"),
    "hide_chat": ("Hide chat", "panel"),
    "more": ("More", "more"),
    "play": ("Play", "start"),
    "rehearse": ("Rehearse it", "start"),
    "pause": ("Pause", "pause"),
    "to_start": ("Back to start", "toStart"),
    "frame_back": ("Frame back", "back"),
    "frame_forward": ("Frame forward", "forward"),
    "loop": ("Loop", "loop"),
    "mute": ("Mute", "mute"),
    "unmute": ("Unmute", "speaker"),
    "zoom_in": ("Zoom in", "zoomIn"),
    "zoom_out": ("Zoom out", "zoomOut"),
    "zoom_fit": ("Fit scene", "fit"),
    "remove": ("Remove", "remove"),
}

# ----------------------------------------------------------------------------- the steps of a film, and which need belongs to which
PAGES = (("film", "Film"), ("idea", "Idea"), ("script", "Script"), ("storyboard", "Storyboard"), ("assets", "Assets"), ("shoot", "Shoot"), ("cut", "Cut"))
STEP_NAMES = tuple(k for k, _ in PAGES if k != "film")
WAS_STEP = {"shots": "shoot", "pick": "shoot"}  # what a ledger or an address of before 2026-12-25 calls a step
RUNG_STEP = {  # what is made on the way (a rung, or a part of a film), and the step it is made on
    "story": "idea", "song": "idea", "script": "script", "beats": "storyboard", "plan": "storyboard", "stills": "storyboard", "board": "storyboard",
    "previs": "assets", "blockout": "assets", "refs": "assets", "paint": "assets", "prompt": "shoot", "draft": "shoot", "final": "shoot", "take": "shoot", "finish": "cut"}
KIND_STEP = {  # the step whose page shows a kind of thing
    "story": "idea", "song": "idea", "script": "script", "line": "script", "scene": "storyboard", "beat": "storyboard", "shot": "storyboard",
    "cast": "assets", "location": "assets", "prop": "assets", "guise": "assets", "voice": "assets", "recording": "assets", "library": "assets", "ref": "assets", "look": "assets", "style": "assets", "lock": "assets",
    "job": "shoot", "take": "shoot", "cut": "cut", "piece": "cut", "timeline": "cut", "audio": "cut"}

# ----------------------------------------------------------------------------- fields
FIELDS = {  # {kind: {field: (label, the one line under it or None)}}
    "world": {
        "title": ("Title", None),
        "background": ("Background", "What {ai} should know before writing"),
        "budget": ("Budget", "The most it may cost, in dollars"),
        "aspect": ("Aspect ratio", "What a new film starts with"),
        "fps": ("Frames per second", "What a new film starts with"),
        "length": ("Length", "What a new film starts with, in seconds"),
        "bpm": ("Tempo", "What a new film starts with, in beats per minute"),
        "meter": ("Metre", "What a new film starts with"),
        "video": ("Video model", None),
        "platform": ("Made for", "Where it will be shown"),
        "stills": ("Picture model", None),
        "previs": ("Pre-vis route", None),
        "bin_days": ("Keep removed for", "Days before a removed thing is gone"),
        "campaign_file": ("Campaign file", None),
    },
    "film": {
        "title": ("Title", None),
        "about": ("About", "In a sentence or two"),
        "aspect": ("Aspect ratio", "Its frame: width to height, such as 16:9 or 9:16"),
        "fps": ("Frames per second", None),
        "length": ("Length", "In seconds"),
        "bpm": ("Tempo", "Of its song, in beats per minute"),
        "meter": ("Metre", "Of its song, such as 3/4"),
        "background": ("Background", "What {ai} should know before writing"),
        "budget": ("Budget", "The most it may cost, in dollars"),
        "arrivals": ("Gemini checks", "Every new take is sent to Google and checked"),
        "review_arrivals": ("Gemini checks", "Every new take is sent to Google and checked"),
        "order": ("Order", None),
        "style": ("Style", None),
    },
    "scene": {
        "name": ("Name", None),
        "purpose": ("Purpose", "What the audience gets from it"),
        "value": ("How it turns", "How it opens, and how it closes"),
        "driver": ("Conflict", "Who wants what, and what stands against it"),
        "tone": ("Tone", None),
        "blocking": ("Blocking", "Who stands and moves where"),
        "location": ("Place", "Where it happens, for each shot that has no place of its own"),
        "order": ("Order", None),
        "film": ("Film", None),
        "track": ("Preparation", "Quick, or full with pre-vis and blockout"),
        "motion": ("Motion source", None),
        "motion_note": ("Motion note", None),
        "time": ("Time of day", None),
        "time_why": ("Reason", None),
        "new_day": ("New day", "It starts a new day"),
        "scene_props": ("Loose props", "Nobody carries them"),
        "scene_props_why": ("Reason", None),
        "wardrobe": ("Wardrobe", None),
        "wardrobe_why": ("Reason", None),
        "props": ("Carried props", None),
        "props_why": ("Reason", None),
        "injuries": ("Injuries", None),
        "injuries_why": ("Reason", None),
    },
    "beat": {
        "text": ("Fact", "The one thing the audience learns"),
        "added": ("Added", "{ai} put it in; the script does not say it"),
        "shots": ("Shots", None),
    },
    "shot": {
        "name": ("Name", None),
        "size": ("Shot size", None),
        "lens": ("Lens", "In mm"),
        "height": ("Camera height", None),
        "angle": ("Camera angle", None),
        "move": ("Camera move", None),
        "staging": ("Camera position", None),
        "location": ("Place", None),
        "cast": ("Characters", None),
        "props": ("Props", None),
        "action": ("Action", "What happens, and how it is played"),
        "want": ("Want", "What they are after in this moment"),
        "turn": ("What changes", "The instant it shifts, and what shows it"),
        "reaction": ("Reaction", "Who takes it in, and what their face does"),
        "pause": ("Pause", "A stillness on purpose: where, and how many seconds"),
        "intent": ("Why this framing", "Why the camera sees it this way"),
        "why": ("Why this shot", "Why the film needs this shot"),
        "cut_out": ("Ends on", "What the cut away from it lands on"),
        "range_s": ("Time in scene", None),
        "range": ("Time in scene", "In seconds, from and to"),
        "length": ("Length", "In seconds"),
        "beats": ("Beats", "Their numbers, like 3, 4"),
        "beat": ("Beat", None),
        "keyframe": ("Keyframe", "A picture of it can start or end a run"),
        "notes": ("Notes", None),
    },
    "job": {
        "name": ("Name", None),
        "target": ("Model", None),
        "duration_s": ("Length", "In seconds"),
        "duration": ("Length", "In seconds"),
        "quality": ("Quality", None),
        "h3_final": ("Quality", "Quick, or full"),
        "aspect": ("Aspect ratio", None),
        "h3_size": ("Pixel size", None),
        "sound": ("Take sound", "The model's own, or silent"),
        "h3_mode": ("Mode", None),
        "steps": ("Steps", "More is slower and finer"),
        "h3_seed": ("Seed", "The same number gives the same chances"),
        "h3_loras": ("LoRAs", "Small add-ons that change the look or the motion"),
        "shots": ("Shots", None),
        "grade": ("Draft or final", None),
        "guide": ("Guide video", None),
        "video": ("Guide video", None),
        "carries": ("Continues from", "The take it goes on from"),
        "context_from": ("Continues from", "The take it goes on from"),
        "continuity": ("Joins on", None),
        "frames_per_segment": ("Frames per part", None),
        "refs": ("Sent with it", "In the order the prompt names them"),
        "pictures": ("Sent with it", "In the order the prompt names them"),
        "images": ("Extra pictures", None),
        "audio": ("Extra sounds", None),
        "route": ("Provider", None),
        "budget": ("Budget", "The most it may cost, in dollars"),
        "prompt": ("Prompt", None),
        "locks": ("Fixed words", "Go into every prompt exactly as written"),
    },
    "take": {
        "model": ("Model", None),
        "usd": ("Cost", None),
        "date": ("Date", None),
        "wrong": ("Problems", None),
        "route": ("Fix in", "The page where it is mended"),
        "notes": ("Notes", None),
        "prompt": ("Prompt", None),
        "shots": ("Shots", None),
        "pictures": ("Sent with it", "In the order the prompt names them"),
    },
    "line": {
        "who": ("Speaker", None),
        "text": ("Words", None),
        "voice_id": ("Voice", "Empty: the character's own"),
        "at": ("Starts at", "Seconds into the scene"),
        "note": ("Delivery", "How it is said"),
        "clip": ("Recording", "Its own sound, sent with the runs that film it"),
        "pos": ("Order", None),
    },
    "cut": {
        "name": ("Name", None),
        "note": ("Note", None),
    },
    "audio": {
        "label": ("Name", None),
        "kind": ("Type", None),
        "at": ("Starts at", "Seconds into the scene"),
        "in": ("Trim start", "Seconds left out at its start"),
        "gain": ("Volume", "In dB; 0 is as the file is"),
        "mute": ("Muted", None),
    },
    "cast": {
        "name": ("Name", None),
        "about": ("About", "Face, hair, build, clothes: what an eye sees"),
        "height": ("Height", None),
        "colour": ("Guide colour", "Its block's colour in a guide video"),
        "sheet": ("Picture", None),
        "voice": ("Voice", None),
        "voice_name": ("ElevenLabs voice", None),
        "voice_id": ("ElevenLabs id", None),
        "locks": ("Fixed words", "Go into every prompt exactly as written"),
        "lora": ("LoRAs", "Small add-ons that change the look or the motion"),
        "real": ("Real source", "The real game or world it belongs to"),
        "real_refs": ("Source pictures", None),
    },
    "location": {
        "name": ("Name", None),
        "about": ("About", "What an eye sees there"),
        "plate": ("Picture", None),
        "locks": ("Fixed words", "Go into every prompt exactly as written"),
        "real": ("Real source", "The real game or world it belongs to"),
        "real_refs": ("Source pictures", None),
    },
    "prop": {
        "name": ("Name", None),
        "about": ("About", "Shape, size, material, colour: what an eye sees"),
        "picture": ("Picture", None),
        "locks": ("Fixed words", "Go into every prompt exactly as written"),
        "real": ("Real source", "The real game or world it belongs to"),
        "real_refs": ("Source pictures", None),
    },
    "voice": {
        "voice_name": ("ElevenLabs voice", None),
        "voice_id": ("ElevenLabs id", None),
        "voice": ("Voice clip", "A short recording that shows how it sounds"),
        "locks": ("Fixed words", "Go into every prompt exactly as written"),
    },
    "library": {
        "name": ("Name", None),
        "about": ("About", "What it shows"),
        "tags": ("Tags", None),
        "kind": ("Type", None),
        "cast": ("Characters", None),
        "locations": ("Places", None),
        "props": ("Props", None),
        "scenes": ("Scenes", None),
        "route": ("Model", None),
        "prompt": ("Prompt", None),
        "surface": ("Made on", None),
        "uses": ("Tries", "How many it took"),
        "change": ("Changes", "Only what is to differ"),
        "real": ("Real source", "The real game or world it belongs to"),
        "real_refs": ("Source pictures", None),
    },
    "style": {
        "title": ("Name", None),
        "words": ("Words", None),
        "note": ("Inspiration", "Where it comes from"),
        "refs": ("Example pictures", None),
    },
    "lock": {
        "title": ("Name", None),
        "text": ("Words", None),
        "kind": ("Type", None),
        "owner": ("Belongs to", None),
    },
    "flag": {
        "text": ("Reminder", "What is wrong or worth a look"),
        "cause": ("Cause", None),
    },
    "text": {
        "version": ("Version", None),
        "written": ("Date", None),
        "why": ("Reason", None),
        "words": ("Words", None),
    },
    "guise": {
        "name": ("Name", None),
        "about": ("What differs", "From how they are described"),
        "picture": ("Picture", None),
    },
    "look": {
        "title": ("Name", None),
        "build": ("Model", None),
        "loras": ("LoRAs", "Small add-ons that change the look or the motion"),
        "size": ("Pixel size", None),
        "steps": ("Steps", "More is slower and finer"),
        "cfg": ("CFG", "How strictly it follows the prompt"),
        "sampler": ("Sampler", None),
        "scheduler": ("Scheduler", None),
        "shift": ("Shift", None),
        "negative": ("Negative prompt", None),
    },
}

PLANNED = {  # what a shot plan says of its scene and of each of its shots: the fields a version of it keeps, and that its print shows
    "scene": ("purpose", "value", "driver", "tone", "blocking"),
    "shot": ("range_s", "beats", "size", "lens", "height", "move", "intent", "cut_out", "action", "want", "turn", "reaction", "pause", "why", "staging",
             "keyframe_candidate", "cast", "location"),
}

SAID = ("who", "text")  # what a script says of a spoken line; all else of the line is said on its own page


def label(kind: str, field: str) -> str:
    return FIELDS[kind][field][0]


def props(kind: str, *fields: tuple) -> tuple:
    """((field, label, wanted), ...) for the object model: fields of (field, wanted)."""
    return tuple((k, label(kind, k), wanted) for k, wanted in fields)


def schema() -> dict:
    """The table as the pages have it."""
    return {
        "KINDS": {k: {"word": w, "plural": p, "icon": i, "of": of} for k, (w, p, i, of) in KINDS.items()},
        "MARKS": MARKS,
        "STATES": {k: {s: {"words": w, "mark": m, **({"icon": i} if (i := DRAWN.get(k, {}).get(s)) else {})} for s, (w, m) in v.items()} for k, v in STATES.items()},
        "LINKS": LINKS,
        "PAGES": dict(PAGES),
        "WAS_STEP": WAS_STEP,
        "RUNG_STEP": RUNG_STEP,
        "KIND_STEP": KIND_STEP,
        "STEP_STATES": {s: {"words": w, "icon": i} for s, (w, i) in STEP_STATES.items()},
        "ACTS": {k: {"words": w, "icon": i} for k, (w, i) in ACTS.items()},
        "FIELDS": {k: {f: {"label": a, **({"help": b} if b else {})} for f, (a, b) in v.items()} for k, v in FIELDS.items()},
    }


def as_js() -> str:
    head = "// Written by `python -m film_production.core.kinds` from scripts/film_production/core/kinds.py: change it there.\n"
    return head + "".join(f"export const {k} = {json.dumps(v, indent=1, ensure_ascii=True)};\n" for k, v in schema().items())


if __name__ == "__main__":
    from pathlib import Path

    from film_production.core import files
    files.swap_in(Path(__file__).parents[1] / "desk/static/js/schema.js", as_js().encode("ascii"))
