"""The command line: every command's arguments, what the desk's panel may not do, and main()."""
from __future__ import annotations

import argparse
import os
import sys

from film_production.core import assistants, cut, film_format, kinds, model, paid
from film_production.ledger.archive import Parser, cmd_archive, cmd_board, cmd_handoff, cmd_next, cmd_open_archive, cmd_package, cmd_status, cmd_symptoms, cmd_verify
from film_production.ledger.films import cmd_background, cmd_film, cmd_film_check, cmd_ready
from film_production.ledger.find import KEEP_MARKS, get_version, job_grade, norm_v, resolve_scope, scope_owner
from film_production.ledger.flags import cmd_affected, cmd_flag, cmd_report, cmd_still_right
from film_production.ledger.history import cmd_history, cmd_revert, item_path
from film_production.ledger.jobs import cmd_job
from film_production.ledger.lines import cmd_line
from film_production.ledger.looks import cmd_learn, cmd_lock, cmd_look, cmd_style, find_lock
from film_production.ledger.ready import guise, krea_prompt, pictures
from film_production.ledger.refs import cmd_ref
from film_production.ledger.scenes import OWNED, cmd_continuity, cmd_cut, cmd_scene, continuity
from film_production.ledger.shotlist import PROJECT_ROUTE
from film_production.ledger.shots import cmd_audio, cmd_brief, cmd_from_clip, cmd_made, cmd_note, cmd_review, cmd_shot, cmd_shots
from film_production.ledger.store import BIN_DAYS, BIN_MOST, Ledger, film_scenes, find_film, find_ref, find_scene, sessions, slot, slots_of, state_of
from film_production.ledger.takes import FLAG_BY, FLAG_STATES, REPORT_BY, cmd_adopt, cmd_cost, cmd_gate, cmd_sends, cmd_take
from film_production.ledger.texts import cmd_art, cmd_plan
from film_production.ledger.words import (
    ASSET_STATES, BIBLE_KEYS, FILM_KINDS, GRADES, H3_MODES, JOB_TARGETS, KIND_SAID, LIB_ROUTES, LOCK_KINDS, LedgerError, MOTIONS, PANEL_MARK, REF_KINDS, REF_ROLES,
    SYMPTOMS, TRACKS, UserError, finite, ledger_lock, project_dir, seconds, the_tool)
from film_production.ledger.world import TURN_MODELS, cmd_bible, cmd_cast, cmd_guise, cmd_init, cmd_location, cmd_names, cmd_project, cmd_prop


def count_or_none(text: str):
    return int(text) if text else ""


def asked_flag(s) -> None:
    s.add_argument("--asked", action="store_true", help="the director asked for this change in words: what they set by hand may be changed")


def real_flags(s) -> None:
    s.add_argument("--real", help="the real game or world it belongs to; \"\" clears it and its source pictures")
    s.add_argument("--real-refs", help="its source pictures: library ids, comma separated; \"\" clears")


def build_parser() -> Parser:
    ap = Parser(prog="fp", description=the_tool().__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    def sub(name, fn, *positionals):
        s = sp.add_parser(name)
        s.add_argument("project")
        for p in positionals:
            s.add_argument(p)
        s.set_defaults(fn=fn)
        return s

    s = sub("init", cmd_init)
    s.add_argument("--title", required=True)
    s.add_argument("--aspect", default="16:9")
    s.add_argument("--fps", type=int, default=24)
    s.add_argument("--length", type=finite)
    s.add_argument("--bpm", type=finite)
    s.add_argument("--meter", default="3/4")
    s.add_argument("--video", default="seedance-2.5")
    s.add_argument("--platform", default="fal")
    s.add_argument("--stills", default="krea2")
    s.add_argument("--previs", default="blender-clay")

    s = sub("project", cmd_project)
    s.add_argument("op", choices=["set"])
    for k in ("title", "aspect", "fps", "length", "bpm", "meter", *PROJECT_ROUTE):
        s.add_argument(f"--{k}")
    s.add_argument("--background", help="the world's backstory and context, in the director's words; \"\" clears")
    s.add_argument("--background-file", help="a text file holding the background")
    s.add_argument("--model", action="append", metavar="STEP=MODEL",
                   help=f"who answers a conversation about a step first ({TURN_MODELS}); \"STEP=\" clears")
    s.add_argument("--bin-days", type=int, help=f"how long what was removed or edited over is kept, 1 to {BIN_MOST} "
                                                f"days, 0 for good (default {BIN_DAYS}); the director's")
    s.add_argument("--campaign-file", help="the campaign file outside the world, its whole path; \"\" clears; the director's")
    s.add_argument("--json", action="store_true")

    s = sub("bible", cmd_bible)
    s.add_argument("op", choices=["set"])
    s.add_argument("key", choices=list(BIBLE_KEYS))
    s.add_argument("value")

    s = sub("cast", cmd_cast)
    s.add_argument("op", choices=["add", "set", "rename", "mentions", "settle", "copy", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the sheet's file; rename: the new name; "
                   "settle: the mark of one of its mentions")
    for flag in ("--sheet", "--voice", "--height", "--colour", "--lora", "--about", "--voice-id", "--voice-name",
                 "--evidence", "--note"):
        s.add_argument(flag)
    asked_flag(s)
    real_flags(s)

    s = sub("location", cmd_location)
    s.add_argument("op", choices=["add", "set", "rename", "mentions", "settle", "copy", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the plate's file; rename: the new name; "
                   "settle: the mark of one of its mentions")
    s.add_argument("--plate")
    s.add_argument("--about")
    asked_flag(s)
    real_flags(s)
    s.add_argument("--evidence", help="state tested: what was run (a version as jid/n, or words)")
    s.add_argument("--note")

    s = sub("prop", cmd_prop)
    s.add_argument("op", choices=["add", "set", "rename", "mentions", "settle", "copy", "fill", "remove", "list", "state"])
    s.add_argument("name", nargs="?")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}; fill: the picture's file; rename: the new name; "
                   "settle: the mark of one of its mentions")
    for flag in ("--picture", "--about", "--evidence", "--note"):
        s.add_argument(flag)
    asked_flag(s)
    real_flags(s)

    s = sub("names", cmd_names)
    s.add_argument("--convert", action="store_true", help="hold them by id from now on (once, for a world from before that)")

    s = sub("session", lambda a: sessions.command(the_tool(), a))
    s.add_argument("op", choices=["add", "list", "candidates", "settle", "campaign", "propose", "strike", "write", "remove", "mend"])
    s.add_argument("nid", nargs="?", help="the session notes, nNNN")
    s.add_argument("path", nargs="?", help=f"candidates: -, the drafted films and scenes come with the command, in the form {sessions.FORM}")
    s.add_argument("--title")
    s.add_argument("--file", help="add: the notes, a text file")
    s.add_argument("--accept", help="settle: the candidates to make films and scenes of, c01,c02 (the director's)")
    s.add_argument("--strike", help="settle: the candidates to leave out (the director's)")
    s.add_argument("--added", help="settle: of those made, the ones that keep what the writer added, as a note (the director's)")
    s.add_argument("--how", choices=["back", "leave"], help="mend: after a write of the campaign file that was cut short, put the "
                   "text from before back or leave the file as it is (the director's)")
    s.add_argument("--seen", help="strike, write: the mark of the change that was shown (the director's)")
    s.add_argument("--json", action="store_true")

    s = sub("film", cmd_film)
    s.add_argument("op", choices=["add", "set", "fork", "remove", "list"])
    s.add_argument("fid", nargs="?", help="set, fork, remove: the film id fNN")
    s.add_argument("--title")
    s.add_argument("--about")
    s.add_argument("--aspect", help="its frame size, width:height; a new film starts with the world's, as with the next four")
    s.add_argument("--fps", help="its frames per second, a whole number")
    s.add_argument("--length", help="the film's target length in seconds; \"\" clears")
    s.add_argument("--bpm", help="the tempo of its song, in beats per minute; \"\" clears; the length of a bar follows")
    s.add_argument("--meter", help="the metre of its song, such as 3/4")
    s.add_argument("--budget", help="the film's budget in dollars (the director's; it warns, a take's cap refuses); \"\" clears")
    s.add_argument("--song", help="set: the film's finished song, a sound file; it plays under every scene that has no song "
                                  "of its own; \"\" takes it off")
    s.add_argument("--song-gain", type=float, metavar="DB", help="set: how loud the film's song plays, in dB: 0 as the file is, minus is quieter")
    s.add_argument("--song-mute", choices=["on", "off"], help="set: whether the film's song is heard in the cut")
    s.add_argument("--song-trim-end", type=finite, metavar="SEC", help="set: seconds left out at the end of the film's song")
    s.add_argument("--song-fade-in", type=finite, metavar="SEC", help="set: seconds the film's song comes in over; 0 for none")
    s.add_argument("--song-fade-out", type=finite, metavar="SEC", help="set: seconds the film's song goes out over, up to where the film has it last; 0 for none")
    s.add_argument("--order", type=int)
    s.add_argument("--review-arrivals", choices=["on", "off"], help="set: each version and picture the director adds from now "
                   "on is uploaded to Google for Gemini's facts (the director's alone)")
    s.add_argument("--background", help="the film's backstory and context; \"\" clears")
    s.add_argument("--background-file", help="a text file holding the background")
    s.add_argument("--json", action="store_true")

    s = sub("continuity", cmd_continuity)
    s.add_argument("op", choices=["set", "list"])
    s.add_argument("sid", nargs="?", help="set: the scene id")
    s.add_argument("--time", help=f"the scene's time of day: {', '.join(continuity.TIMES)}; \"\" clears")
    s.add_argument("--cast", help="the cast member the wardrobe, props and injuries are of")
    for field in continuity.FIELDS:
        s.add_argument(f"--{field}", help=f"their {field} in this scene, a few words; \"\" clears")
    s.add_argument("--new-day", choices=["on", "off"], help="the scene starts another day: its time of day runs from there")
    s.add_argument("--scene-props", help="the props in the scene that nobody carries, a few words; \"\" clears")
    for field in (*continuity.KEYS, *continuity.FIELDS):
        s.add_argument(f"--{field.replace('_', '-')}-why",
                       help=f"why the {field.replace('_', ' ')} changes in this scene (the director's); \"\" clears")
    s.add_argument("--film", help="list: only this film")
    s.add_argument("--json", action="store_true")

    s = sub("background", cmd_background)
    s.add_argument("--film", help="that film's background, not the world's")
    s.add_argument("--json", action="store_true")

    s = sub("lock", cmd_lock)
    s.add_argument("op", choices=["add", "set", "state", "remove", "list"])
    s.add_argument("target", nargs="?", help="set, state, remove: the lock id KNNN")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)}")
    s.add_argument("--kind", choices=LOCK_KINDS)
    s.add_argument("--owner", help="light: a place; voice, behaviour: a cast name; lens: none; other: optional")
    s.add_argument("--title")
    s.add_argument("--text", help="the exact words")
    s.add_argument("--file", help="a text file holding the exact words")
    s.add_argument("--evidence")
    s.add_argument("--note")
    s.add_argument("--json", action="store_true")

    s = sub("style", cmd_style)
    s.add_argument("op", choices=["add", "set", "use", "remove", "list"])
    s.add_argument("target", nargs="?", help="set, use, remove: the style id STNNN; use none: no style there; use same (a film, a "
                                               "picture): no choice of its own")
    s.add_argument("--title")
    s.add_argument("--note", help="where it comes from: a show, a picture, an idea")
    s.add_argument("--words", help="the style in words: what an eye sees, not a name")
    s.add_argument("--file", help="the words, from a text file")
    s.add_argument("--refs", help="its example pictures: library ids, comma separated; \"\" clears")
    s.add_argument("--film", help="use: for this film; list: the one in use there")
    s.add_argument("--for", dest="picture", help="use: for this wanted picture, rNNN")
    s.add_argument("--json", action="store_true")

    s = sub("look", cmd_look)
    s.add_argument("op", choices=["add", "set", "use", "remove", "list"])
    s.add_argument("target", nargs="?", help="set, use, remove: the look id LKNNN; use none: no look of its own; "
                                               "list builds, list loras, list recipes: what is on this PC")
    s.add_argument("--words", help="list builds, loras, recipes: only those whose folder and name hold these words")
    s.add_argument("--build", help="the Krea build's file, as list builds names it")
    s.add_argument("--loras", help="the whole LoRA stack, JSON: [{\"path\", \"strength\", \"on\", \"trigger\"}], files as list loras names them")
    s.add_argument("--film", help="use: for this film, not the world")
    s.add_argument("--for", dest="picture", help="use: for this wanted picture, rNNN")
    s.add_argument("--title")
    s.add_argument("--clip", help="the text encoder's file")
    s.add_argument("--vae", help="the VAE's file")
    s.add_argument("--shift", help="the sampling shift; \"\" for none")
    s.add_argument("--steps")
    s.add_argument("--cfg")
    s.add_argument("--sampler")
    s.add_argument("--scheduler")
    s.add_argument("--size", help="WxH, each a multiple of 32")
    s.add_argument("--negative", help="the negative prompt")
    s.add_argument("--recipe", help="add: a recipe by its name in ComfyUI's recipe folder")
    s.add_argument("--of", help="add: the look a library picture was made with, rNNN, or a copy of a look, LKNNN")
    s.add_argument("--json", action="store_true")

    s = sub("film-check", cmd_film_check)
    s.add_argument("--film", required=True)
    s.add_argument("--scene", help="the scenes of one reading, in full with their prompts: s01,s02")
    s.add_argument("--gaps", action="store_true", help="only what the desk tells by itself: what a prompt leaves out of its scene, clashes of two scenes")

    s = sub("ready", cmd_ready)
    s.add_argument("--film")
    s.add_argument("--scene")
    s.add_argument("--job")
    s.add_argument("--json", action="store_true")

    s = sp.add_parser("symptoms")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_symptoms, project="")

    s = sub("scene", cmd_scene)
    s.add_argument("op", choices=["add", "set", "copy", "remove", "park", "unpark", "list", "track", "cut"])
    s.add_argument("sid", nargs="?")
    s.add_argument("value_", metavar="value", nargs="?", help=f"track: {' | '.join(TRACKS)} | cut: {' | '.join(cut.STEPS)}, on the cut alone")
    s.add_argument("--shot", help="cut: the shot to move, leave out, trim or put back")
    s.add_argument("--piece", help="cut: which piece of the shot, when the cut has it twice (pcN)")
    s.add_argument("--take", help="cut take: the version the piece plays, JOB/N")
    s.add_argument("--from", dest="from_", type=finite, help="cut trim: where it starts in its version's file, in seconds")
    s.add_argument("--to", type=finite, help="cut trim: where it ends in its version's file")
    s.add_argument("--lead", type=finite, help="cut trim: its own sound is heard this long before its picture (minus: it starts later)")
    s.add_argument("--tail", type=finite, help="cut trim: its own sound goes on this long after its picture (minus: it ends sooner)")
    s.add_argument("--gain", dest="gain_db", type=finite, help="cut sound: how loud the shot's own sound is, in dB: 0 as its version has it")
    s.add_argument("--mute", choices=["on", "off"], help="cut sound: whether the shot's own sound is heard")
    s.add_argument("--fade-in", dest="fade_in_s", type=finite, help="cut sound: seconds it comes in over; 0 for none")
    s.add_argument("--fade-out", dest="fade_out_s", type=finite, help="cut sound: seconds it goes out over; 0 for none")
    s.add_argument("--name")
    s.add_argument("--purpose")
    s.add_argument("--value", help="what turns in the scene: how it opens -> how it closes")
    s.add_argument("--driver", help="who wants what in it")
    s.add_argument("--tone")
    s.add_argument("--blocking", help="who stands where, and which way they look")
    s.add_argument("--light", help="where its light comes from, its colour, and how it changes")
    s.add_argument("--sound", help="what is heard in it, in order, without the spoken lines")
    s.add_argument("--details", help="what must be seen in every shot of it; parts between semicolons")
    s.add_argument("--location", help="set: the place it happens in, for each of its shots that has none of its own; \"\" clears")
    asked_flag(s)
    s.add_argument("--order", type=int)
    s.add_argument("--track", choices=TRACKS)
    s.add_argument("--motion", choices=MOTIONS)
    s.add_argument("--motion-note")
    s.add_argument("--film", help="add: the film the scene is in (default: the only film); set: move it")

    s = sub("cut", cmd_cut)
    s.add_argument("op", choices=["list", "new", "use", "set", "remove"])
    s.add_argument("cut", nargs="?", help="use, set, remove: the cut, cutN")
    s.add_argument("--name", help="new, set: what it is called; empty: by its number")
    s.add_argument("--note", help="new, set")
    s.add_argument("--film")

    s = sub("ref", cmd_ref)
    s.add_argument("op", choices=["add", "set", "remove", "list", "state", "want", "fill", "another", "same-look", "check", "prepare"])
    s.add_argument("target", nargs="?", help="add: the file | set, remove, state, fill, another, same-look, check, prepare: the library id rNNN")
    s.add_argument("--fields", help="a Krea 2 prompt as its nine fields, JSON {name: words}; those not named stay: "
                                    + ", ".join(krea_prompt.FIELDS))
    s.add_argument("--fields-of", metavar="MARK", help="with --fields: the mark of the prompt they were split from; "
                                                       "refused when it is another one now")
    s.add_argument("value", nargs="?", help=f"state: {' | '.join(ASSET_STATES)} | fill: the file")
    for flag in ("--name", "--tags", "--about", "--cast", "--location", "--prop", "--scene", "--surface", "--prompt", "--prompt-file",
                 "--evidence", "--note"):
        s.add_argument(flag)
    s.add_argument("--guise", metavar="KIND:NAME/gNN", help="which look of somebody or a place in it the picture shows; without /gNN the first")
    s.add_argument("--kind", choices=list(REF_KINDS), help="want: the kind of file wanted")
    s.add_argument("--route", help="how it is or will be made: " + " | ".join(LIB_ROUTES) + "; \"\" clears")
    s.add_argument("--uses", help="how many generations it took; \"\" clears")
    for k in ("size", "aspect"):
        s.add_argument(f"--{k}", help=f"the {k} of a picture that a paid model makes; \"\" clears")
    real_flags(s)
    s.add_argument("--tag", help="list: only entries with this tag")

    s = sub("guise", cmd_guise)
    guise.flags(the_tool(), s)

    s = sub("picture", lambda a: pictures.command(the_tool(), a))
    s.add_argument("op", choices=pictures.OPS)
    s.add_argument("target", help="want, add: cast:NAME | location:NAME; make: the wanted entry rNNN; new: cast:NAME | library:rNNN; "
                                  "keep, remove, restore: the library entry rNNN")
    s.add_argument("value", nargs="?", help="keep, remove, restore: the number of the version")
    s.add_argument("--about", help="add: what the picture shows of them; without it their sheet or plate")
    s.add_argument("--change", help="new: what is different in the new picture")
    s.add_argument("--seen", help="new: the picture it starts from, as it was shown; refused when it is another one now")
    s.add_argument("--route", help="want, add, make, new: how it is made: " + " | ".join(LIB_ROUTES))

    s = sub("learn", cmd_learn)
    s.add_argument("op", choices=["add", "set", "list"])
    s.add_argument("target", nargs="?", help="set: the learning id LNNN")
    s.add_argument("--text")
    s.add_argument("--source")
    s.add_argument("--by", choices=["director", *assistants.ASSISTANTS], default="claude")
    s.add_argument("--platform", action="store_true", help="also file it in the platform's inbox")
    s.add_argument("--state", choices=["kept", "dropped"])
    s.add_argument("--note")

    s = sub("package", cmd_package, "jid").add_mutually_exclusive_group()
    s.add_argument("--write", action="store_true")
    s.add_argument("--models", action="store_true")

    s = sub("sends", cmd_sends, "jid")
    s.add_argument("--json", action="store_true")

    s = sub("affected", cmd_affected)
    s.add_argument("--json", action="store_true")
    s.add_argument("--film")

    s = sub("flag", cmd_flag)
    s.add_argument("op", choices=["add", "set", "list"])
    s.add_argument("target", nargs="?", help="set: the flag id FNNN")
    s.add_argument("--item", help="the item's key: scene:<sid>, job:<jid>, take:<jid>/<n>, rung:<sid>/<kind>, ...")
    s.add_argument("--text")
    s.add_argument("--cause")
    s.add_argument("--by", choices=FLAG_BY, default="claude")
    s.add_argument("--state", choices=FLAG_STATES)
    s.add_argument("--note")
    s.add_argument("--json", action="store_true")

    s = sub("report", cmd_report)
    s.add_argument("op", choices=["add", "list"])
    s.add_argument("--item")
    s.add_argument("--by", choices=REPORT_BY)
    s.add_argument("--file", help="add: the report file")
    s.add_argument("--of", help="add: the reviewed file")
    s.add_argument("--model")
    s.add_argument("--brief", choices=("arc", "describe", "style", "layout", "shots"), help="add: what Gemini was asked for, when it was not facts")
    s.add_argument("--flags", help="add: the facts the review lists (review_run.py's flags file), filed as flags")
    s.add_argument("--json", action="store_true")

    s = sub("plan", cmd_plan, "sid")
    s.add_argument("op", choices=["add", "print"], help="print: the plan in use (or a version, vN) as text, as the shots are now")
    s.add_argument("path", nargs="?")
    s.add_argument("--to", metavar="FILE", help="print: write it there")
    s.add_argument("--note")
    s.add_argument("--looked-up", metavar="FILE", help="what was looked up online for it; the desk adds this by itself")

    s = sub("from-clip", cmd_from_clip)
    s.add_argument("fid", metavar="film")
    s.add_argument("file", help="JSON: {clip, cast, places, scenes: [{name, purpose, place, shots: [{from, to, action, beat, size, move, cast}]}]}")

    s = sub("shots", cmd_shots, "sid")
    s.add_argument("op", choices=["import", "frames"], help="frames: a frame of its clip for every shot that came from one and has none yet")
    s.add_argument("shotlist", nargs="?", help="import: the plan, cut list or shot list")
    s.add_argument("--boards-dir")
    s.add_argument("--take", metavar="JID", help="frames: of this take's shots only, and attach them to it")

    s = sub("brief", cmd_brief)
    s.add_argument("item", help="a scene, shot or take id, or cast:<name>, location:<name>")
    s.add_argument("--json", action="store_true")

    s = sub("still-right", cmd_still_right)
    s.add_argument("item", help="script, film:<fid> (its script), rung:<sid>/<kind>, job:<jid> (its prompt), "
                                "shot:<id>, cast:<name>, location:<name> (their pictures)")

    s = sub("made", cmd_made)
    s.add_argument("item", help="scene:<sid>, shot:<id>, job:<jid>, cast:<name>, location:<name>")
    s.add_argument("keys", nargs="?", help="the properties, comma-separated")
    s.add_argument("by", nargs="?", choices=[model.HAND, model.AI])
    s.add_argument("--json", action="store_true")
    asked_flag(s)

    s = sub("shot", cmd_shot, "sid")
    s.add_argument("op", choices=["add", "set", "copy", "remove", "picture-remove", "picture-want", "frame"])
    s.add_argument("shot_id")
    s.add_argument("--prompt", help="picture-want: what its picture is made from (default: the shot's own words); nothing is made by it")
    s.add_argument("--at", type=finite, metavar="S", help="frame: the second of the scene's clock whose frame of the clip is pulled (default: the shot's middle)")
    s.add_argument("--take", metavar="JID", help="frame: attach it to this take")
    s.add_argument("--range", nargs=2, type=finite, metavar=("A", "B"), help="required on add")
    s.add_argument("--name", help="what it is called on the page, in a few words")
    s.add_argument("--after", help="add: after this shot; the ones behind it move along")
    s.add_argument("--length", type=finite, help="its seconds (with --after, or set: the shots behind it move along)")
    s.add_argument("--step", choices=["earlier", "later"], help="set: change places with the shot before or after it")
    for flag in ("--beat", "--beats", "--size", "--angle", "--height", "--move", "--location", "--cast", "--props", "--action",
                 "--intent", "--cut-out"):
        s.add_argument(flag)
    s.add_argument("--why", help="why this shot: what it is for in the scene")
    s.add_argument("--staging", help="where the camera stands")
    s.add_argument("--want", help="its acting: what they are after in this moment")
    s.add_argument("--turn", help="its acting: what changes, at which instant, and what shows it")
    s.add_argument("--reaction", help="its acting: who takes it in, and what their face does")
    s.add_argument("--pause", help="its acting: a stillness on purpose, where it falls and how many seconds, like \"1.5 s after the door shuts\"")
    s.add_argument("--windup", help="before a blow or a launch: how far it pulls back, how long it holds, how fast it lets go")
    s.add_argument("--impact", help="what takes over the picture when the blow lands: when, its shape, its colours")
    s.add_argument("--details", help="what must be seen in it: which hand holds what, what is there, what is gone; parts between semicolons")
    asked_flag(s)
    s.add_argument("--lens", type=finite)
    s.add_argument("--keyframe", nargs="?", const="on", choices=["on", "off"])

    film_flag_ = {"help": "project story|script: the film (default: the only film)"}
    s = sub("art", cmd_art, "scope", "kind")
    s.add_argument("op", choices=["add", "retire", "amend", "remove", "show"])
    s.add_argument("path", help="add: the file or folder, or - for words given on standard input (story, script, song) | "
                                "retire, amend, show: the version, vN | remove: vN, older or all")
    s.add_argument("file", nargs="?", help="amend: the text file whose words replace the version's, or - as for add")
    s.add_argument("--rest", help="show, in a desk turn: the mark the part before ended with")
    s.add_argument("--base", help="amend: the sha1 of the version's file when it was read (show prints it); refused when it "
                                  "changed since, and required of a desk turn")
    s.add_argument("--rows", metavar="IDS", help="add, beats: whose each beat of the text is, by the ids of the list in use, - for a new one (b01,-,b02); "
                                                 "without it the beats that match keep theirs")
    s.add_argument("--from-below", action="store_true", help="add, script or beats: it was written from the scenes or the shots that are there, which "
                                                             "agree with it as they are")
    s.add_argument("--looked-up", metavar="FILE", help="add, amend: what was looked up online for it; the desk adds this by itself")
    s.add_argument("--expect", help="remove: the versions that go, v1,v2; refused when they are not exactly these")
    s.add_argument("--note")
    s.add_argument("--parent")
    s.add_argument("--film", **film_flag_)

    s = sub("review", cmd_review, "scope", "kind", "v")
    s.add_argument("act", choices=["keep", "unkeep", "use", "unuse"], help="keep: the director likes this version (optional) | "
                   "use: make it the version in use, to go back to an earlier one | unuse: a take's prompt, cleared until another is written")
    s.add_argument("--note")
    s.add_argument("--t", type=seconds)
    s.add_argument("--film", **film_flag_)

    s = sub("note", cmd_note, "scope")
    s.add_argument("target", nargs="*", help="<kind> <vN> | take <N> (omit for a note on the scope itself) | of a shot: change <nN> | remove <nN> | list")
    s.add_argument("--text")
    s.add_argument("--t", type=seconds, help="of a shot's note: seconds into the shot")
    s.add_argument("--for", dest="about", choices=list(kinds.NOTE_FOR), help="a shot's note: what it is to change")
    s.add_argument("--on", help="a shot's note: the blockout version it was written over")
    state = s.add_mutually_exclusive_group()
    state.add_argument("--done", action="store_const", const=True)
    state.add_argument("--open", dest="done", action="store_const", const=False)
    s.add_argument("--by", choices=["director", *assistants.ASSISTANTS], default="director")
    s.add_argument("--film", **film_flag_)

    s = sub("audio", cmd_audio, "sid")
    s.add_argument("op", choices=["add", "set", "remove", "list"])
    s.add_argument("target", nargs="?", help="add: the sound file | set, remove: the audio id")
    s.add_argument("--kind")
    s.add_argument("--label")
    s.add_argument("--at", dest="at_s", type=finite, help="seconds on the scene's clock where the sound starts")
    s.add_argument("--in", dest="in_s", type=finite, help="seconds skipped at the head of the file")
    s.add_argument("--gain", dest="gain_db", type=finite, help="dB")
    s.add_argument("--mute", choices=["on", "off"])
    s.add_argument("--trim-end", dest="trim_end_s", type=finite, help="set: seconds left out at the end of the file")
    s.add_argument("--fade-in", dest="fade_in_s", type=finite, help="set: seconds it comes in over; 0 for none")
    s.add_argument("--fade-out", dest="fade_out_s", type=finite, help="set: seconds it goes out over, up to where it is heard last; 0 for none")
    s.add_argument("--line", help="add: the spoken line lNN this voice sound was made from")
    s.add_argument("--voice-id", help="add --line: the voice it was spoken with (default: the line's voice now)")
    s.add_argument("--model", help="add --line: the provider's model")

    s = sub("line", cmd_line, "sid")
    s.add_argument("op", choices=["add", "set", "cut", "copy", "remove", "list"])
    s.add_argument("lid", nargs="?", help="set, copy, remove: the line id lNN | cut: the line that gets the recording; without it a new line")
    s.add_argument("--who", help="a cast name or narrator")
    s.add_argument("--text")
    s.add_argument("--voice-id", help="this line's voice, over the speaker's; \"\" clears")
    s.add_argument("--at", dest="at_s", help="seconds on the scene's clock; \"\" clears")
    s.add_argument("--note")
    s.add_argument("--pos", type=int)
    s.add_argument("--from", dest="source", help="cut: the recording, a library sound rNNN or a sound file")
    s.add_argument("--in", dest="in_s", type=finite, help="cut: where the line starts in the recording, in seconds")
    s.add_argument("--out", dest="out_s", type=finite, help="cut: where it ends")
    s.add_argument("--clip", help="set: the line's own recording, a library sound rNNN or a sound file; \"\" takes it off")
    s.add_argument("--gain", dest="gain_db", type=finite, help="set: how loud it is in the cut, in dB: 0 as its recording, or the version that says it, is")
    keep = s.add_mutually_exclusive_group()
    keep.add_argument("--keep-audio", action="store_true", help="remove: the sounds made from the line stay placed")
    keep.add_argument("--with-audio", action="store_true", help="remove: they leave the timeline too")
    s.add_argument("--json", action="store_true")

    s = sub("job", cmd_job, "sid")
    s.add_argument("op", choices=["add", "set", "copy", "remove", "ref", "grade", "segment", "rehearse", "archive", "unarchive", "track"])
    s.add_argument("jid")
    s.add_argument("rest", nargs="*", help="ref: add <rNNN> | remove <rNNN> | clear; grade: draft | final; "
                                           "segment: add | set <k> | remove <k> | clear")
    s.add_argument("--name", help="what the take is called on the page, in a few words")
    s.add_argument("--shots", help="optional on a draft")
    s.add_argument("--pictures", metavar="JSON", help="add: which cast sheets and plates of its shots a new take starts with, "
                                                      "[{\"cast\": NAME}, {\"location\": NAME}] (default: all)")
    s.add_argument("--route", help="the provider route (default from the target: " + " | ".join([*(m.route for m in paid.PAID.values()), "h3-local"]) + ")")
    s.add_argument("--quality", help="a paid take's: " + "; ".join(f"{m.name}'s {', '.join(m.qualities)} (default: {m.quality})" for m in paid.PAID.values()))
    s.add_argument("--aspect", metavar="W:H", help="a paid take's picture shape")
    s.add_argument("--sound", choices=["on", "off"], help="a paid take's: whether the model makes sound too (default: on)")
    s.add_argument("--duration", type=finite)
    s.add_argument("--target", choices=JOB_TARGETS, help="the model, or own: its versions are the director's own video files")
    s.add_argument("--grade", choices=GRADES, help="add: draft (default) or final, what its versions are meant for")
    s.add_argument("--video")
    s.add_argument("--clip", help="the blockout slice (slice_jobs.py) this take sends as its guide video")
    s.add_argument("--blockout", help="the blockout version the clip was cut from (inferred from jobs.json)")
    s.add_argument("--track", choices=kinds.TRACKS, help="track: what FILE is of the clip")
    s.add_argument("--of", help="track: the clip in the library, rNNN")
    s.add_argument("--start", type=finite, help="track: where its stretch begins in that clip, in seconds; --duration is how long it is")
    s.add_argument("--who", help="track: whose the motion is, by name")
    s.add_argument("--images", type=int)
    s.add_argument("--audio", type=int)
    s.add_argument("--h3-mode", choices=(*H3_MODES, ""))
    s.add_argument("--h3-size", metavar="WxH")
    s.add_argument("--h3-final", choices=["on", "off"])
    s.add_argument("--continuity", choices=MOTIONS)
    s.add_argument("--context-from", metavar="JID/N")
    s.add_argument("--frames-per-segment", type=int, help="chain: frames per segment (default 209)")
    s.add_argument("--steps", type=count_or_none, help="H3: sampler steps (\"\": the usual, 10, final and chain 20)")
    s.add_argument("--h3-seed", metavar="N", help="H3: the seed of every version (\"\": another each time)")
    s.add_argument("--h3-loras", metavar="JSON", help="H3: LoRAs in order, [{\"lora\": FILE under models/loras, \"strength\": 1}] ([]: none)")
    s.add_argument("--panel", help="segment add|set: the library entry rNNN the segment starts from")
    s.add_argument("--seed", type=int, help="segment add|set|again: the segment's seed")
    s.add_argument("--from", dest="from_version", type=int, metavar="N", help="segment again: the version whose other parts are kept (default: the newest that can be)")
    s.add_argument("--role", help="ref add: the role; ref set, remove: which entry. " + "|".join(REF_ROLES))
    s.add_argument("--at", help="ref add|set, role anchor: seconds into the take; ref set: \"\" clears")
    s.add_argument("--pos", type=int, help="ref add|set: 1-based position in the take's refs")
    asked_flag(s)
    s.add_argument("--new-role", help="ref set: the entry's new role, " + "|".join(REF_ROLES))
    s.add_argument("--by", help="ref set: the library entry (rNNN) that is sent in its place")

    s = sub("take", cmd_take, "jid")
    s.add_argument("--name", help="with <N> name: what the version is called on the page")
    s.add_argument("args", nargs="+", help="add <path> | <N> approve|reject|draft | <N> name | <N> price | <N> remove")
    s.add_argument("--usd", type=finite)
    s.add_argument("--request-id")
    s.add_argument("--asked", type=int, metavar="N", help="add: --request-id is that of version N, which got no answer")
    s.add_argument("--note")
    s.add_argument("--t", type=seconds)
    s.add_argument("--date")
    s.add_argument("--verdict", choices=["approved", "rejected", "pending"])
    s.add_argument("--symptom", action="append", help="with a rejection, repeatable: " + " | ".join(SYMPTOMS))

    s = sub("cost", cmd_cost)
    s.add_argument("op", choices=["add"])
    s.add_argument("--usd", type=finite, required=True)
    s.add_argument("--what", required=True)
    s.add_argument("--route")
    s.add_argument("--job")

    s = sub("gate", cmd_gate, "name")
    s.add_argument("state", choices=["pass", "fail", "pending"])
    s.add_argument("--evidence")
    s.add_argument("--film", help="finish: the film (default: the only film); the other gates are the world's")

    s = sub("adopt", cmd_adopt, "scope", "kind", "path")
    s.add_argument("--v")
    s.add_argument("--note")
    s.add_argument("--verdict", choices=["approved", "rejected", "pending"], default="pending")
    s.add_argument("--date")
    s.add_argument("--film", **film_flag_)

    sub("verify", cmd_verify)
    s = sub("status", cmd_status)
    s.add_argument("--json", action="store_true")
    s.add_argument("--film")
    s = sub("next", cmd_next)
    s.add_argument("--film")
    s = sub("board", cmd_board)
    s.add_argument("--film")
    s = sub("history", cmd_history)
    s.add_argument("--item", help="one item and what is inside it: scene:s01, job:j1, film:f01/story ...")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")
    s = sub("revert", cmd_revert)
    s.add_argument("n", type=int, help="the change's number (fp history)")
    s.add_argument("--seen", type=int, help="how many entries the log held when it was looked at; refused when it moved")
    sub("archive", cmd_archive)
    sub("open-archive", cmd_open_archive, "file")
    s = sub("handoff", cmd_handoff)
    s.add_argument("--note")
    s.add_argument("--film")
    return ap


READS = ("brief", "film-check", "status", "verify", "next", "affected", "sends", "ready", "symptoms", "background", "history",
         "archive")  # commands that only read the ledger (archive writes outside the project folder)
LIST_OPS = ("cast", "location", "prop", "scene", "ref", "learn", "flag", "report", "audio", "line", "film", "cut", "lock", "look", "style",
            "session", "continuity", "guise")  # `list`


def is_read(a) -> bool:
    """A command that reads the ledger and writes nothing in the project folder. board and handoff write their
    files; package --write writes the job's package; both stay under the lock with every other write."""
    return (a.cmd in READS or (a.cmd == "package" and not a.write) or (a.cmd == "art" and a.op == "show") or (a.cmd == "plan" and a.op == "print" and a.to is None)
            or (a.cmd == "made" and a.keys is None) or (a.cmd in LIST_OPS and getattr(a, "op", None) == "list") or (a.cmd == "ref" and a.op == "check")
            or (a.cmd in OWNED and a.op == "mentions") or (a.cmd == "names" and not a.convert))


def panel_refusal(a) -> str | None:
    """What a Claude turn inside the desk may not do (the director's acts): pick or reject a take, keep a version or go
    back to one, change a job's grade (what its takes are meant for), keep or drop a learning, mark a flag addressed or
    ignored. None: allowed. Reads and field edits are always allowed; a turn may add a flag, set it to task or open, and
    propose."""
    if PANEL_MARK not in os.environ:
        return None
    if a.cmd == "scene" and a.op == "cut" and a.value_ == "take" or a.cmd == "cut" and a.op in ("use", "remove"):
        return "choosing what plays in the film"
    if a.cmd == "review":
        return (f"going back to a version ({a.scope} {a.kind} {a.v})" if a.act == "use" else
                f"marking a version kept or not ({a.scope} {a.kind} {a.v})")
    if a.cmd == "art" and a.op == "remove":
        return f"removing versions ({a.scope} {a.kind} {a.path})"
    if a.cmd == "art" and a.op == "amend" and stored_verdict(a) in KEEP_MARKS:
        return f"writing over a version they kept ({a.scope} {a.kind} {a.path})"
    if a.cmd == "art" and a.op == "retire" and stored_verdict(a) in KEEP_MARKS:
        return f"taking a version they kept out of use ({a.scope} {a.kind} {a.path})"
    if a.cmd == "take":
        args = list(a.args)
        if len(args) >= 2 and args[1] in ("approve", "reject", "draft"):
            return f"recording a verdict (version {args[0]} of take {a.jid}: {args[1]})"
        if len(args) >= 2 and args[1] == "remove":
            return f"removing version {args[0]} of take {a.jid}"
        if a.verdict in ("approved", "rejected"):
            return f"recording a verdict (a version registered as {a.verdict})"
    if a.cmd == "adopt" and a.verdict in ("approved", "rejected"):
        return f"marking a version ({a.kind} adopted as {a.verdict})"
    if a.cmd == "job" and ((a.op == "grade" and a.rest == ["final"]) or (a.op == "add" and a.grade == "final")):
        return f"making take {a.jid} final"
    if a.cmd == "job" and a.op == "grade" and a.rest == ["draft"] and stored_job_grade(a) == "final":
        return f"making final take {a.jid} a draft"
    if a.cmd == "job" and a.op in ("archive", "unarchive"):
        return f"archiving take {a.jid}" if a.op == "archive" else f"taking take {a.jid} out of the archive"
    if a.cmd == "revert":  # it can put back a verdict, a lock or a grade as easily as a title
        return f"undoing change {a.n}"
    if a.cmd == "job" and a.op == "track":
        return f"having take {a.jid} follow a clip"
    if a.cmd == "from-clip":
        return f"making the scenes of film {a.fid} from a video"
    if a.cmd == "still-right":
        return f"saying that {a.item} is still right as it is"
    if a.cmd == "archive":
        return "saving an archive of the world"
    if a.cmd == "open-archive":
        return "opening an archive as a world"
    if a.cmd == "film" and a.budget is not None:
        return "setting a film's budget"
    if a.cmd == "project" and a.model is not None:  # a Gemini default sends the world's text to Google
        return "choosing who answers a step"
    if a.cmd == "project" and a.bin_days is not None:
        return "setting how long removed things are kept"
    if a.cmd == "project" and a.campaign_file is not None:
        return "setting the campaign file"
    if a.cmd == "session" and a.op in sessions.DIRECTORS:
        return sessions.DIRECTORS[a.op]
    if a.cmd == "film" and a.review_arrivals is not None:
        return "turning a film's review on arrival on or off"
    if a.cmd == "continuity" and any(getattr(a, f"{f}_why") is not None for f in (*continuity.KEYS, *continuity.FIELDS)):
        return "ruling that a change between scenes is meant"
    if a.cmd == "film" and a.op == "fork":  # the parent's verdicts go along
        return f"making a variant of film {a.fid}"
    if a.cmd == "film" and a.op == "remove" and stored_film_held(a):  # it goes with its scenes and their verdicts
        return f"removing film {a.fid} with all it holds"
    if a.cmd in ("scene", "job") and a.op == "copy":  # the verdicts on its texts go along
        return f"copying {KIND_SAID.get(a.cmd, a.cmd)} {a.sid if a.cmd == 'scene' else a.jid}"
    if a.cmd in ("scene", "shot", "job") and a.op == "remove" and (held := stored_held(a)):
        return f"removing {held}"
    if a.cmd == "gate":  # every gate write is the director's (2026-12-21); a gate is read through status
        return f"recording gate {a.name} as {a.state}"
    if a.cmd == "picture" and a.op in pictures.DIRECTORS:
        return f"choosing between the pictures made for library {a.target}"
    if a.cmd == "learn" and a.op == "set" and a.state is not None:
        return f"marking learning {a.target} {a.state}"
    if a.cmd == "flag" and a.op == "set" and a.state in ("addressed", "ignored"):
        return f"marking flag {a.target} {a.state}"
    if a.cmd == "report" and a.op == "add" and a.flags:  # it closes the flags of the item's earlier reviews
        return "filing a review's facts as flags"
    if a.cmd in (*OWNED, "ref", "lock") and getattr(a, "op", None) == "state":
        name = a.name if a.cmd in OWNED else a.target
        if a.value == "locked":
            return f"locking {a.cmd} {name}"
        if stored_state(a) == "locked":
            return f"unlocking {a.cmd} {name}"
    return None


def stored_job_grade(a) -> str | None:
    """The grade the ledger holds now for the job a `fp job` command names (None when it cannot be read: the command
    itself then says why)."""
    try:
        sc = find_scene(Ledger(a.project).load().data, a.sid)
        jb = next((x for x in sc["jobs"] if x["id"] == a.jid), None)
        return job_grade(jb) if jb else None
    except (UserError, LedgerError, OSError):
        return None


def stored_verdict(a) -> str | None:
    """The verdict the ledger holds now for the version an `fp art` command names (None when it cannot be read: the
    command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        kind_type, obj, _ = resolve_scope(data, a.scope)
        kind_type, obj = scope_owner(data, a, kind_type, obj, a.kind)
        return get_version(slot(kind_type, obj, a.kind), norm_v(a.path)).get("verdict")
    except (UserError, LedgerError, OSError):
        return None


def stored_film_held(a) -> bool:
    """Whether the film a command names holds anything (False when it cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        film = find_film(data, a.fid)
        on_it = [x for k in ("flags", "reports") for x in data.get(k) or []
                 if (item_path(data, x.get("item")) or [None, None])[:2] == ["films", film["id"]]]
        return (bool(film_scenes(data, film, parked=True) or on_it or film.get("background") or film.get("budget_usd") or film_format.song_file(film))
                or any(slot("film", film, k)["versions"] for k in FILM_KINDS))
    except (UserError, LedgerError, OSError):
        return False


def stored_held(a) -> str | None:
    """The scene, shot or job a command names with what it holds that is not only settings, in words; None when it holds nothing
    (or cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        sc = find_scene(data, a.sid)
        at = ["scenes", sc["id"]] + ([] if a.cmd == "scene" else [f"{a.cmd}s", a.shot_id if a.cmd == "shot" else a.jid])
        x = sc if a.cmd == "scene" else next((y for y in sc[at[2]] if y["id"] == at[3]), {"id": at[3]})
        held = [kind for key, sl in slots_of(data) if key.split("/")[0] == x["id"] and sl.get("versions") for kind in [key.split("/")[-1]]]
        if a.cmd == "scene":
            held += [f"{len(sc[k])} {'takes' if k == 'jobs' else k}" for k in ("shots", "jobs") if sc[k]] + [k for k in ("audio", "lines", "continuity") if sc.get(k)]
        held += [f"{len(x['takes'])} versions"] if x.get("takes") else []
        held += [f["id"] for f in data.get("flags") or [] if (item_path(data, f.get("item")) or [])[:len(at)] == at and not f.get("report")]
        return f"{KIND_SAID.get(a.cmd, a.cmd)} {x['id']}, which holds {', '.join(dict.fromkeys(held))}" if held else None
    except (UserError, LedgerError, OSError):
        return None


def stored_state(a) -> str | None:
    """The state the ledger holds now for the cast member, place, library entry or lock a command names (None when it
    cannot be read: the command itself then says why)."""
    try:
        data = Ledger(a.project).load().data
        if a.cmd in OWNED:
            entry = (data["bible"].get(OWNED[a.cmd][0]) or {}).get(a.name)
        elif a.cmd == "ref":
            entry = find_ref(data, a.target)
        else:
            entry = find_lock(data, a.target)
        return state_of(entry)
    except (UserError, LedgerError, OSError):
        return None


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        a = build_parser().parse_args(argv)
        refusal = panel_refusal(a)
        if refusal:
            print(f"error: that is the director's to do on the desk: {refusal}", file=sys.stderr)
            return 3
        proj = project_dir(a.project) if (a.project or "").strip() else None
        if proj is not None and a.cmd == "init":
            proj.mkdir(parents=True, exist_ok=True)
        if proj is None or not proj.is_dir() or is_read(a):
            # nothing to guard: no project folder, or a read. A read takes no lock, so it leaves the project folder
            # exactly as it was; it is safe because every save is written beside and swapped whole (os.replace)
            return a.fn(a) or 0
        with ledger_lock(proj):  # every write, from before it reads the ledger until after it saves
            return a.fn(a) or 0
    except UserError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except LedgerError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
