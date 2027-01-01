"""What a conversation is told of the thing it is about."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import fp  # read only: writes go through fp.py run as a subprocess
import takes
import learnings as platform_learnings  # constants and the inbox's path; written only by learnings.py
import reply_form  # what every assistant is told of its reply, and its WHY lines
from film_production.core import cut, guides, guises, mix, money as money_
from desk_base import (
    BARE_KEYS, CAPABILITIES, HttpError, IMAGE_EXT, Item, LEARNING_ACTIONS, MAX_KEY, MAX_LABEL, PLATFORM, PLATFORM_CONTRACT, PLATFORM_KEY, STAGED, VIDEO_EXT, bad,
    is_hidden_part, log, plural, positive_number, posix, q, resolve_inside, safe_words, stamp)

# how a turn changes a text; the tool's own text (fp_mcp.TOOL_DOCS) and pipelines/film/routines/CONTEXT.md say the same
TEXT_RULE = (
    "The words of an idea, a script, a song brief, a beats list, a plan or a prompt are given whole as text with the fp "
    "tool call, with - in place of the file: art, the project, SCOPE, KIND, add, -. fp names and writes the file; you "
    "cannot write one, and your file tools change only the project's notes (notes.md, md files under notes/) and the copy of "
    "the campaign file that fp session names. A change is a new "
    "version, which is then the one in use; the next text follows from it without waiting for anything. When the director "
    "asks for an edit in place of the idea, script or song brief in use: read it with art and show (a long one comes in "
    "parts, its base with the last), then art with amend, vN, -, --base and the whole new words as text. It is refused when "
    "the director edited the version meanwhile: show it again and start from their words. Writing over a version they kept and removing versions are the director's on the desk.")
LEARNING_TEXT = {"keep": "Keep this learning for the project.", "platform": "Send this learning to the platform.",
                 "drop": "Drop this learning."}
NO_LEARNING = "no learning is waiting for an answer"
REVIEW_VISUAL = ("This item is a picture or a video. Reviews of pictures and video are Gemini's, and no turn uploads "
                 "anything: do not read frames yourself. Read the newest Gemini report named above and report its facts "
                 "against the plan. If there is none, or its file changed since it was written, say so and end with a "
                 "line that is exactly READY review {key}")
DO_STYLE = ("Reply style for this turn: (1) act, through the fp tool and the project's notes only; (2) after the "
            "result: any cost, what is now out of date, what you added on your own and why, a weak spot as a fact (a problem "
            "the checks found, a rule not met), never as an opinion of quality; (3) at most one question, only when a "
            "choice is the director's, asked last: a line that is exactly QUESTION, the question on the next line in one sentence, "
            "then two to four short answers, each on a line that begins with a dash, the recommended one first. The page makes "
            "each a button. Act on a loose request when one "
            "reading is clearly the likeliest and state that reading with the result; ask first only when the "
            "readings would produce different work.")
PLAIN_RULE = ("The director sees pages, never the tool: name no command, option, code field, file path, version code or routine in "
              "what you write to them. Say it as the page does: Wrote the prompt. Size 960 x 544, draft.")
READY_RULE = ("Never start a render, an upload, a review or a voice run yourself. When one is the next step, end the "
              "reply with one line per run that is exactly READY kind key: kind review with the item key (a version, "
              "rung, shot, library entry, cast member or location), local or paid with job:JID, voice with scene:SID. "
              "The desk turns each line into the button the director presses.")
NO_ITEM = "no such item"
MAX_CONTEXT = 1500
# the world's and the open film's background in a turn's prompt, each cut here: the prompt is a command argument, and with
# the house documents the Windows command line has a few thousand characters left
BACKGROUND_IN_PROMPT = 600
DESK_REF = "pipelines/film/references/desk.md"
CRAFT_REF = "pipelines/film/references/craft/CONTEXT.md"
STYLE_REF = "pipelines/film/references/craft/style-words.md"
RUNG_STEP = {"beats": "01-premise", "plan": "01-premise", "stills": "02-inspiration-images",
             "refs": "02-inspiration-images", "previs": "03-previs", "blockout": "03-previs"}


def stage(*folders: str) -> list[str]:
    return [f"pipelines/film/{f}/CONTEXT.md" for f in folders]


# kind -> (the App method that finds the item and builds its label and context, the contract paths for an id).
# A new kind is one row here and one item_<kind> method.
THREAD_KINDS = {
    "scene": ("item_scene", lambda i: stage("01-premise")),
    "rung": ("item_rung", lambda i: stage(RUNG_STEP.get(i.partition("/")[2], "01-premise"))),
    "shot": ("item_shot", lambda i: stage("01-premise")),
    "job": ("item_job", lambda i: stage("06-seedance")),
    "take": ("item_take", lambda i: [*stage("06-seedance"), CRAFT_REF]),
    "timeline": ("item_timeline", lambda i: [DESK_REF]),
    "audio": ("item_audio", lambda i: [DESK_REF]),
    "cast": ("item_cast", lambda i: stage("04-character-sheets")),
    "location": ("item_location", lambda i: stage("05-location-sheets")),
    "prop": ("item_prop", lambda i: stage("04-character-sheets")),
    "ref": ("item_ref", lambda i: stage("02-inspiration-images")),
    "library": ("item_library", lambda i: stage("02-inspiration-images")),
    "look": ("item_look", lambda i: stage("02-inspiration-images")),
    "style": ("item_style", lambda i: [STYLE_REF]),
    "line": ("item_line", lambda i: ["pipelines/film/references/ledger-sound.md"]),
    "film": ("item_film", lambda i: [*stage("01-premise"), PREMISE_STORY]),  # film:<fid>, film:<fid>/story|script
}
PREMISE_STORY = "pipelines/film/01-premise/story.md"


def context_block(lines: list[str]) -> str:
    """The item's facts, filtered for the prompt and capped at MAX_CONTEXT, cut only between facts (a cut inside a
    quoted value would leave the rest of the prompt inside quotes)."""
    out, size = [], 0
    for line in lines:
        text = safe_words(line, MAX_CONTEXT)
        if not text or text.count("'") % 2:
            continue
        if size + len(text) + 2 > MAX_CONTEXT:
            break
        out.append(text)
        size += len(text) + 2
    return "; ".join(out)


class Items:
    def thread_item(self, name: str, key, given: fp.Ledger | None = None) -> Item:
        """The item a thread key names, or 404 `no such item`. The project folder is already known to exist. given: the ledger
        to tell it from, else the world's own as it is now."""
        if (not isinstance(key, str) or not key or len(key) > MAX_KEY
                or any(unicodedata.category(c) in ("Cc", "Cf") for c in key)):
            raise HttpError(404, NO_ITEM)
        if name == PLATFORM:
            if key != PLATFORM_KEY:
                raise HttpError(404, NO_ITEM)
            return self.platform_item()
        if key == "project":
            return Item("project", "project", "", f"Project {name}"[:MAX_LABEL])
        if key in BARE_KEYS:
            L, base = (given, given.dir) if given else self.load(name)
            label, lines = self.item_text(L, name, base, key)
            return Item(key, key, "", label, context_block(lines), [*stage("01-premise"), PREMISE_STORY])
        kind, sep, ident = key.partition(":")
        row = THREAD_KINDS.get(kind) if sep and ident else None
        if row is None:
            raise HttpError(404, NO_ITEM)
        L, base = (given, given.dir) if given else self.load(name)
        found = getattr(self, row[0])(L, name, base, ident)
        if found is None:
            raise HttpError(404, NO_ITEM)
        label, lines = found
        contracts, job, entry = row[1](ident), None, None
        if kind == "library":
            entry = next(x for x in fp.library_of(L.data) if x.get("id") == ident)
        if kind in ("job", "take"):  # the contract of the model the job is aimed at, in place of Seedance's
            job = self.find_job(L, ident.partition("/")[0])[1]
            aimed = fp.load_targets().TARGETS.get(job.get("target"))
            contracts = [aimed["stage"], *contracts[1:]] if aimed else contracts
        return Item(key, kind, ident, label[:MAX_LABEL], context_block(lines), contracts,
                    guides.for_item(kind, ident, fp.load_targets().job_target(job) if job else None, entry))

    @staticmethod
    def scene_of(L: fp.Ledger, sid: str) -> dict | None:
        return next((s for s in L.data["scenes"] if s["id"] == sid), None)

    def path_of(self, name: str, base: Path, stored) -> str:
        """A ledger path as quoted project data (the project-relative path when it is inside)."""
        f = self.file_obj(name, base, stored)
        return "none" if f is None else q(f["path"]) + ("" if f["exists"] else " (missing)")

    def item_scene(self, L, name, base, ident):
        sc = self.scene_of(L, ident)
        if sc is None:
            return None
        rungs = []
        for r in fp.ladder(sc):
            rv = self.rung_view(L, name, base, sc, r)
            cur = rv["current"]
            rungs.append(f"{r} {q(' '.join((cur['v'], cur['mark'])).strip())}" if cur else f"{r} {rv['detail'] or 'none'}")
        return (f"Scene {sc['id']}" + (f" {sc['name']}" if sc.get("name") else ""),
                [f"scene {q(sc['id'])} named {q(sc.get('name') or '')}", f"purpose {q(sc.get('purpose') or '')}",
                 f"track {q(fp.track(sc))}, {fp.scene_step(L, sc)}", "rungs: " + ", ".join(rungs),
                 f"{plural(len(sc['shots']), 'shot')}, {plural(len(sc['jobs']), 'take')}, "
                 f"{plural(len(cut.cuts.sounds(L.data, sc)), 'sound')}", *self.continuity_lines(L, sc)])

    def continuity_lines(self, L, sc) -> list[str]:
        c = self.continuity_view(L, sc)
        said = [f"time of day {q(c['time'])}"] if c["time"] else []
        said += (["a new day"] if c["new_day"] else []) + (
            [f"props nobody carries {q(c['scene_props'])}"] if c["scene_props"] else [])
        keys = (*fp.continuity.FIELDS, "picture")
        said += [f"{q(e['name'])} " + ", ".join(f"{f} {q(e[f])}" for f in keys if e.get(f)) for e in c["cast"] if any(e.get(f) for f in keys)]
        return ([f"continuity: {'; '.join(said)}"] if said else []) + [f"clash: {q(x['text'])}" for x in c["clashes"]]

    def item_rung(self, L, name, base, ident):
        sid, sep, kind = ident.partition("/")
        sc = self.scene_of(L, sid) if sep and kind in fp.KINDS["scene"] else None
        if sc is None:
            return None
        rv = self.rung_view(L, name, base, sc, kind)
        cur = rv["current"]
        lines = [f"scene {q(sid)} {kind}: {plural(rv['versions'], 'version')}"]
        if cur:
            path = (q(cur["file"]["path"]) + ("" if cur["file"]["exists"] else " (missing)")) if cur["file"] else "none"
            lines.append(f"in use {q(' '.join((cur['v'], cur['mark'])).strip())}, dated {q(cur['date'])}, path {path}")
        else:
            lines.append("no version in use")
        return f"{sid} {kind}", lines

    def item_shot(self, L, name, base, ident):
        if len(ident) > 120 or not fp.ID_RE.fullmatch(ident):
            return None
        for sc in fp.scenes_in_order(L.data):
            if not (ident.startswith(sc["id"] + "_") or any(x["id"] == ident for x in sc["shots"])):
                continue
            story = self.story_scene(L, name, base, sc)
            f = next((s for s in (*story["shots"], *story["history"]) if s["id"] == ident), None)
            if f is None:
                continue
            rng = f["range_s"]
            lines = [f"shot {q(f['id'])} in scene {q(sc['id'])}, " + ("in the current plan" if f["in_plan"]
                                                                      else "not in the current plan"),
                     f"range {q(rng[0])} to {q(rng[1])} s" if rng else "no time range",
                     "beats " + q(",".join(str(b) for b in f["beats"])) if f["beats"] else "",
                     ", ".join(f"{k} {q(f[k])}" for k in ("size", "lens", "height", "move") if f.get(k) is not None),
                     f"intent {q(f['intent'])}" if f.get("intent") else "",
                     f"cut {q(f['cut_out'])}" if f.get("cut_out") else "",
                     *(f"{k} {q(f[k])}" for k in ("action", *fp.model.ACTING) if f.get(k)),
                     f"location {q(f['place'])}" if f.get("place") else "",
                     "cast " + ", ".join(q(c) for c in f["cast"]) if f["cast"] else ""]
            jb = f["job"]
            if jb:
                pr = jb["prompt"]
                lines.append(f"take {q(jb['id'])}" + ("" if jb["on_ladder"] else " (history)")
                             + (f", prompt {q(pr['v'] + ' ' + pr['mark'])}" if pr else ", no prompt")
                             + (", versions " + ", ".join(f"{q(t['n'])} {q(t['verdict'])}" for t in jb["takes"])
                                if jb["takes"] else ", no versions"))
            pics = f["pictures"]
            board = pics["board"]
            if board:
                lines.append(f"board {q(board['v'])}"
                             + (f" {q(board['file']['path'])}" if board["file"] else ""))
            for label, obj in (("still", pics["still"]), ("plate", pics["plate"])):
                if obj:
                    lines.append(f"{label} {q(obj['path'])}")
            if pics["previs"]:
                lines.append("pre-vis frames " + ", ".join(q(p["path"]) for p in pics["previs"]))
            return f"Shot {f['id']}", lines
        return None

    def item_job(self, L, name, base, ident):
        found = self.find_job(L, ident)
        if found is None:
            return None
        sc, jb = found
        on = jb["id"] in {j["id"] for j in cut.standing(L.data, sc)}
        sl = fp.slot("job", jb, "prompt")
        cur = fp.current(sl)
        inputs = jb.get("inputs") or {}
        lines = [f"take {q(jb['id'])} in scene {q(sc['id'])}, " + (f"it {fp.replaces_words(new)}" if (new := cut.replacing(L.data, sc, jb)) else
                                                                      f"it is a rehearsal of take {q(jb['rehearses'])}, on this PC" if jb.get("rehearses") else "it is archived" if jb.get("archived") else "it carries its shots" if on else "another take carries its shots"),
                 "shots " + ", ".join(q(s) for s in jb.get("shots") or []),
                 f"route {q(jb.get('route'))}, duration {q(jb.get('duration_s'))} s",
                 (f"prompt {q(fp.version_words(cur))}, {self.path_of(name, base, cur.get('path'))}, "
                  f"{plural(len(sl['versions']), 'version')}") if cur else "no prompt yet",
                 f"guide {self.path_of(name, base, inputs.get('video'))}" if inputs.get("video") else "",
                 f"input images {q(inputs.get('images'))}, audio {q(inputs.get('audio'))}" if inputs else ""]
        cap = takes.cap_record(self.read_log(base), jb["id"])
        lines.append("the take log could not be read" if money_.read_log(base).bad else
                     f"cap {float(cap['usd']):.2f} USD" if cap else "no cap recorded")
        lines.append("versions " + ", ".join(f"{q(t.get('n'))} {q(cut.verdict(L.data, sc, jb, t))}"
                                          + (f" {float(t['usd']):.2f} USD" if positive_number(t.get("usd")) else "")
                                          for t in jb["takes"]) if jb["takes"] else "no versions")
        return f"Take {jb['id']}", lines

    def item_take(self, L, name, base, ident):
        jid, sep, n = ident.partition("/")
        plain = sep and n.isascii() and n.isdigit() and n == str(int(n))  # "²" is a digit to isdigit, not to int
        found = self.find_job(L, jid) if plain else None
        t = cut.take_of(found[1], int(n)) if found else None
        if t is None:
            return None
        sc, jb = found
        cur = fp.current(fp.slot("job", jb, "prompt"))
        lines = [f"version {q(n)} of take {q(jid)} in scene {q(sc['id'])}",
                 f"prompt {q(fp.version_words(cur))}" if cur else "no prompt",
                 f"file {self.path_of(name, base, t.get('path'))}",
                 f"price {float(t['usd']):.2f} USD" if positive_number(t.get("usd")) else "unpriced",
                 f"dated {q(t.get('date'))}, verdict {q(cut.verdict(L.data, sc, jb, t))}"]
        try:
            log_e = next((e for e in takes.merged(self.read_log(base))
                          if e.get("job") == jid and e.get("take") == int(n)), None)
        except HttpError:
            log_e = None
        if log_e:
            lines += [f"logged as {q(log_e.get('label'))}" if log_e.get("label") else "",
                      f"changed {q(log_e.get('changed'))}" if log_e.get("changed") else ""]
        return f"Version {n} of {jid}", lines

    def item_timeline(self, L, name, base, ident):
        if self.scene_of(L, ident) is None:
            return None
        t = self.timeline(name, ident)
        lines = [f"scene {q(ident)} cut, length {q(t['length_s'])} s, {plural(len(t['shots']), 'shot')} on the clock",
                 (f"guide {q(t['guide']['v'])} {q(t['guide']['file']['path'])}"
                  if t["guide"] else "no guide"),
                 f"animatic {q(t['animatic']['file']['path'])}" if t["animatic"] and t["animatic"]["file"] else "",
                 "takes " + ", ".join(f"{q(j['id'])} {q(j['start_s'])} to {q(j['end_s'])} s, "
                                     f"{j['counts']['total']} versions" for j in t["jobs"])
                 if t["jobs"] else "no ladder takes on the clock",
                 "sounds " + ", ".join(f"{q(a['id'])} {q(a['kind'])} at {q(a['at_s'])} s" for a in t["audio"])
                 if t["audio"] else "no sounds", plural(len(t["notes"]), "timed note")]
        return f"{ident} timeline", lines

    def item_audio(self, L, name, base, ident):
        sid, sep, aid = ident.partition("/")
        sc = self.scene_of(L, sid) if sep else None
        x = next((a for a in fp.laid_sounds(L, sc) if a.get("id") == aid), None) if sc else None
        if x is None:
            return None
        lines = [f"sound {q(aid)} in scene {q(sid)}: kind {q(x.get('kind'))}, label {q(x.get('label') or '')}",
                 f"at {q(x.get('at_s') or 0)} s, skip {q(x.get('in_s') or 0)} s, gain {q(x.get('gain_db') or 0)} dB"
                 + mix.said(x), f"file {self.path_of(name, base, x.get('path'))}"]
        mf = self.made_from_view(L.data, sc, x)
        if mf:
            lines.append(f"made from line {q(mf['line'])} with voice {q(mf['voice_id'])}, model {q(mf['model'])}, "
                         + ("still current" if mf["current"] else "out of date: the line or its voice changed since"))
        return f"{sid} sound {aid}" + (f" {x['label']}" if x.get("label") else ""), lines

    def motion_test_line(self, base: Path, L: fp.Ledger, who: str) -> str:
        try:
            st = self.test_state(takes.merged(self.read_log(base)), who, L.data.get("route") or {})
        except HttpError:
            return "the take log could not be read"
        return "no passed motion test" if st["state"] == "none" else \
            f"motion test {q(st['state'])}, dated {q(st['date'])}, model {q(st['model'])}, route {q(st['route'])}"

    def item_cast(self, L, name, base, ident):
        cast = L.data["bible"].get("cast") or {}
        if ident not in cast:
            return None
        row = self.cast_view(name, base, L.data, ident, cast[ident])
        lines = [f"cast member {q(ident)}"]
        for k in ("sheet", "voice"):
            lines.append(f"{k} {q(row[k]['path'])}" + ("" if row[k]["exists"] else " (missing)") if row[k]
                         else f"no {k}")
        lines += [f"{k} {q(row[k])}" for k in ("height", "colour", "lora") if row.get(k)]
        lines.append(self.about_line(cast[ident]))
        lines += self.real_lines(L, name, base, "cast", ident, cast[ident])
        lines.append(self.motion_test_line(base, L, ident))
        return f"Cast {ident}", lines

    @staticmethod
    def about_line(entry) -> str:
        words = (entry or {}).get("about")
        return f"about {q(words, fp.LOOK_MAX)}" if words else "nothing written about it"

    def real_lines(self, L, name, base, kind, ident, entry) -> list[str]:
        return fp.real_designs.facts(kind, ident, entry, L.data, lambda p: self.path_of(name, base, p))

    def item_location(self, L, name, base, ident):
        places = L.data["bible"].get("locations") or {}
        if ident not in places:
            return None
        plate = self.file_obj(name, base, guises.file(L.data, places[ident]))
        lines = [f"location {q(ident)}",
                 f"plate {q(plate['path'])}" + ("" if plate["exists"] else " (missing)") if plate else "no plate",
                 self.about_line(places[ident]), *self.real_lines(L, name, base, "location", ident, places[ident]),
                 self.motion_test_line(base, L, ident)]
        return f"Place {ident}", lines

    def item_prop(self, L, name, base, ident):
        its = L.data["bible"].get("props") or {}
        if ident not in its:
            return None
        pic = self.file_obj(name, base, guises.file(L.data, its[ident]))
        lines = [f"prop {q(ident)}", f"picture {q(pic['path'])}" + ("" if pic["exists"] else " (missing)") if pic else "no picture",
                 self.about_line(its[ident]), *self.real_lines(L, name, base, "prop", ident, its[ident])]
        return f"Prop {ident}", lines

    def ref_path(self, base: Path, ident) -> Path | None:
        """A file of the project named exactly by its project-relative path (as the file system spells it)."""
        if not isinstance(ident, str) or len(ident) > 300:
            return None
        res = resolve_inside(base, ident)
        if res is None or res == base or not res.is_file():
            return None
        rel = res.relative_to(base)
        if rel.as_posix() != ident or any(is_hidden_part(s) for s in rel.parts):
            return None
        return res

    def item_text(self, L, name, base, kind):
        """The project's song, or each film's story or script (fp keeps those per film)."""
        films = fp.films_in_order(L.data)
        if kind not in fp.FILM_KINDS:
            owners = [("the project's", fp.PROJECT, L.data)]
        elif len(films) == 1:
            owners = [("the project's", "film", films[0])]
        else:
            owners = [(f"film {q(f['id'])} {q(f.get('title'))}:", "film", f) for f in films]
        lines = []
        for who, kind_type, obj in owners:
            sl = fp.slot(kind_type, obj, kind)
            cur = fp.current(sl)
            lines.append(f"{who} {kind}: {plural(len(sl['versions']), 'version')}")
            lines.append(f"in use {q(fp.version_words(cur))}, dated {q(cur.get('date'))}, "
                         f"path {self.path_of(name, base, cur.get('path'))}" if cur else "no version in use")
        return kind.capitalize(), lines

    def item_film(self, L, name, base, ident):
        """A film (film:<fid>) or its idea or script (film:<fid>/story, film:<fid>/script)."""
        fid, sep, kind = ident.partition("/")
        film = next((f for f in fp.films_in_order(L.data) if f["id"] == fid), None)
        if film is None or (sep and kind not in fp.FILM_KINDS):
            return None
        facts = fp.film_facts(L, fid)
        lines = [f"film {q(fid)} titled {q(film.get('title'))}, about {q(film.get('about') or '')}, "
                 f"{facts['step']}, {plural(len(facts['scenes']), 'scene')}"]
        if up := facts["forked_from"]:
            lines.append(f"a variant of film {q(up['film'])} {q(up['title'])}" + (", which is gone" if up["gone"] else "")
                         + ": a change here never changes that film")
        for k in ([kind] if sep else fp.FILM_KINDS):
            sl = fp.slot("film", film, k)
            cur = fp.current(sl)
            lines.append(f"{k}: {plural(len(sl['versions']), 'version')}")
            lines.append(f"in use {q(fp.version_words(cur))}, dated {q(cur.get('date'))}, "
                         f"path {self.path_of(name, base, cur.get('path'))}" if cur else "no version in use")
        return self.key_label(f"film:{ident}"), lines

    def item_ref(self, L, name, base, ident):
        res = self.ref_path(base, ident)
        if res is None:
            return None
        f = self.file_obj(name, base, str(res))
        return f"Reference {ident}", [f"file {q(f['path'])}, {f['kind']}, {f['bytes']} bytes"]

    # ---- discussions: the film platform, the desk rules, Review mode on a picture or video

    def thread_base(self, name: str) -> Path:
        """The folder a thread's discussions folder sits in: the project's, or the film platform's."""
        return self.platform_dir if name == PLATFORM else self.proj_dir(name).resolve()

    def platform_item(self) -> Item:
        """The platform conversation: its context is the open inbox entries and the capability list's path."""
        lines = [f"capability list {q(posix(Path(PLATFORM_CONTRACT).parent / CAPABILITIES))}"]
        try:
            state = platform_learnings.current(self.platform_inbox)
        except Exception:  # an unreadable inbox must not stop the conversation; the reason goes to the log
            log.exception("could not read the platform inbox")
            state = None
        if state is None:
            lines.append("the inbox could not be read")
        else:
            waiting = [r for r in state.values() if r.get("state") in ("open", "proposed")]
            lines.append(plural(len(waiting), "open inbox entry", "open inbox entries"))
            for r in waiting[:20]:
                prop = r.get("proposal") or {}
                lines.append(f"{q(r.get('id'))} {q(r.get('state'))} from {q(r.get('project') or 'no project')}: "
                             f"{q(r.get('text') or '')}" + (f", proposal {q(prop.get('outcome'))} {q(prop.get('text'))}"
                                                           if prop else ""))
        return Item(PLATFORM_KEY, PLATFORM_KEY, "", "Film platform", context_block(lines), [PLATFORM_CONTRACT])

    def background_line(self, name: str, item: Item, focus: dict) -> str:
        """The world's background and the open film's (the thread's film, else the one the director is on), for a turn's
        prompt; "" when neither has any, or the ledger does not read (the turn goes on without them)."""
        try:
            L, _ = self.load(name)
            kind, _, ident = item.key.partition(":")
            fid = ident.partition("/")[0] if kind == "film" else focus.get("film")
            film = next((f for f in L.data.get("films") or [] if f.get("id") == fid), None)
            rows = [("The background of the world", fp.background_of(L.data), "")]
            if film:
                rows.append((f"The background of film {film['id']}", fp.background_of(film), f" --film {film['id']}"))
        except Exception:
            log.exception("could not read the background of %s for a turn", name)
            return ""
        parts = []
        for what, text, flag in rows:
            text = " ".join(text.split())
            if text:
                cut = (f" (cut here; read all of it with the fp tool: background {name}{flag})"
                       if len(text) > BACKGROUND_IN_PROMPT else "")
                parts.append(f"{what}, background from the director: {q(text, BACKGROUND_IN_PROMPT)}{cut}.")
        return " ".join(parts)

    def guide_line(self, name: str, item: Item, message: str) -> str:
        """The guides that hold for a turn's work: those of the thread's own item, and in the world's conversation those of
        each run the message names, by the model it is for; with a take set aside, where such a fault goes back to."""
        rows = [("this item", item.guides)] if item.guides else []
        if item.kind == "project":
            try:
                jobs = [jb for sc in self.load(name)[0].data["scenes"] for jb in sc["jobs"]]
            except Exception:
                log.exception("could not read the runs of %s for a turn", name)
                return ""
            said = {x.casefold() for w in re.findall(r"[\w.-]+", message) for x in (w, w.strip("."))}
            named = {}
            for jb in jobs:
                if jb["id"].casefold() in said and (its := guides.for_prompt(fp.load_targets().job_target(jb))):
                    named.setdefault(its, []).append(jb["id"])
            rows = [(f"the prompt of {' and '.join(ids)}", (*its, *((guides.SYMPTOMS,) if re.search(r"\b(take|version) \d", message) else ())))
                    for its, ids in named.items()]
        return safe_words(" ".join(f"Before you write, change or judge the words of {what}, read {', '.join(its)}; what they "
                                   "say of its form holds over your own habit." for what, its in rows), 1800)

    @staticmethod
    def rules_line(name: str, mode: str) -> str:
        """The desk rules every turn is told (9.3): how a learning is noted and a flag filed, that the model changes only
        through the tools, and what is never run from a turn. Every character survives safe_words."""
        if name == PLATFORM:
            rules = ("Desk rules: you cannot run commands or programs here. The platform's learnings change only through "
                     "the learnings tool (add, list, propose, close). To note one: learnings add --text T --by claude "
                     "--source platform. Read a project's ledger with the fp tool (status NAME). Edit only md files "
                     "under pipelines/film-platform/; a change to pipelines/film/ is a proposal in "
                     "the inbox (learnings propose) for the director to rule on. A ruling (accept or decline) "
                     "is the director's click, never yours; every render, upload, review, voice run and spend is the "
                     "director's on the desk's buttons.")
        else:
            rules = (f"Desk rules: you cannot run commands or programs here. The model is changed only through the fp "
                     f"tool (args as the fp command line, e.g. status {name}). {TEXT_RULE} "
                     f"To note a learning: fp learn {name} add --text T --by claude. To file a flag: fp flag {name} add "
                     "--item KEY --text T --cause C --by claude. Marking a version final, keeping a text version or going back to one, changing a take's grade and "
                     "every render, upload, review, voice run and spend are the director's on the desk's buttons; the "
                     "tools refuse them. A change the director asks for in a film that has prompts goes by pipelines/film/routines/change-through-the-film.md: "
                     "read it first, save the change on its thing, then rewrite every prompt it touches.")
        if mode not in STAGED:
            rules += (" To propose a learning, end the reply with a line that is exactly PROPOSED LEARNING and one "
                      "sentence on the next line.")
        if mode in ("do", "review") and name != PLATFORM:
            rules += " " + READY_RULE
        if mode in reply_form.WHY_MODES and name != PLATFORM:
            rules += " " + reply_form.WHY_RULE
        if mode == "do":
            rules += " " + DO_STYLE
        if name != PLATFORM:
            rules += " " + PLAIN_RULE
        return rules

    def visual(self, L: fp.Ledger, base: Path, item: Item) -> bool:
        """Whether the item is a picture or a video (its review is Gemini's)."""
        if item.kind in ("take", "shot", *guises.KINDS):
            return True
        if item.kind == "rung":
            return item.id.partition("/")[2] in ("stills", "previs", "blockout", "refs")
        if item.kind == "library":
            e = next((x for x in fp.library_of(L.data) if x.get("id") == item.id), None)
            return bool(e) and e.get("kind") in ("image", "video")
        if item.kind == "ref":
            res = self.ref_path(base, item.id)
            return res is not None and res.suffix.lower() in {**IMAGE_EXT, **VIDEO_EXT}
        return False

    def review_line(self, name: str, item: Item) -> str:
        """Review mode on a picture or video: the newest Gemini report's facts (or that there is none) and the rule
        that the turn reads it and never the frames. '' for any other item."""
        L, base = self.load(name)
        if not self.visual(L, base, item):
            return ""
        newest = self.newest_gemini(self.reviews(name, item.key)["reports"])
        if newest:
            fact = (f"The newest Gemini report on it: {q(newest['id'])} dated {q(newest['date'])}, path "
                    f"{q(newest['path'])}, file changed since: {'yes' if newest['stale'] else 'no'}, read check "
                    f"verified: {'yes' if newest['verified'] else 'no'}."
                    + (f" It was {fp.review_flags.without_words(newest['unread'])}." if newest["unread"] else ""))
        else:
            fact = "There is no Gemini report on it."
        return safe_words(fact, 700) + " " + safe_words(REVIEW_VISUAL.format(key=item.key), 900)

    def item_library(self, L, name, base, ident):
        e = next((x for x in fp.library_of(L.data) if x.get("id") == ident), None)
        if e is None:
            return None
        used = [jb["id"] for sc in L.data["scenes"] for jb in sc["jobs"]
                if any(r.get("ref") == ident for r in jb.get("refs") or [])
                or any(s.get("panel") == ident for s in (jb.get("h3") or {}).get("segments") or [])]

        def listed(word, xs):
            return f"{word} " + ", ".join(q(x) for x in xs) if xs else ""

        lines = [f"library entry {q(ident)}: {q(e.get('kind'))}, file {self.path_of(name, base, fp.shelf.path(e))}",
                 listed("tags", e.get("tags")) or "no tags", f"about {q(e.get('about'))}" if e.get("about") else "",
                 listed("cast", e.get("cast")), listed("locations", e.get("locations")), listed("props", e.get("props")),
                 listed("scenes", e.get("scenes")), listed("used by takes", used) or "used by no take",
                 *self.real_lines(L, name, base, "library", ident, e),
                 listed("a source picture of", fp.real_designs.source_of(L.data, ident)),
                 *self.making_lines(e)]
        made = fp.looks.made_with(e)
        if made:
            f = fp.looks.facts(made["recipe"])
            lines.append(f"made on this PC with {q(f['build'])}, look {q((made.get('look') or {}).get('title') or 'not recorded')}, "
                         f"seed {q(fp.looks.made_view(e)['seed'])}, prompt {q(made.get('prompt'))}")
        return f"Library {ident}", lines

    @staticmethod
    def making_lines(e) -> list[str]:
        """What a wanted picture is for, what it is a change of, and the pictures made to choose from."""
        p, rows, now = fp.pictures.parent(e), fp.shelf.takes(e), fp.shelf.in_use(e)
        return [f"becomes the sheet or plate of {q(e.get('fills'))}" if fp.shelf.to_make(e) and fp.pictures.fills(e) else "",
                f"a new version of {q(p.get('of'))}, {q(p['path'])}: {q(p.get('change'))}" if p else "",
                f"{len(rows)} {'version' if len(rows) == 1 else 'versions'}: " + ", ".join(str(x["n"]) for x in rows)
                + (f"; version {now['n']} is in use" if now else "") if rows else ""]

    def item_look(self, L, name, base, ident):
        k = next((x for x in L.data.get("looks") or [] if x.get("id") == ident), None)
        if k is None:
            return None
        f = fp.looks.facts(fp.looks.as_dict(k.get("recipe")))
        return f"Look {ident}", [
            f"look {q(ident)}, {q(k.get('title'))}: a saved Krea recipe, started from {q(k.get('source'))}",
            f"model build {q(f['build'])}, {q(f['size'])}, {q(f['steps'])} steps, CFG {q(f['cfg'])}, {q(f['sampler'])} "
            f"{q(f['scheduler'])}", "LoRAs on: " + (", ".join(f"{q(x['name'])} at {q(x['strength'])}" for x in f["loras"]) or "none")]

    def item_style(self, L, name, base, ident):
        k = fp.styles.held(L.data).get(ident)
        if k is None:
            return None
        return f"Style {k.get('title')}", [
            f"style {q(ident)}, {q(k.get('title'))}: an art style of the world's pictures, from {q(k.get('note') or 'nothing noted')}",
            f"in use for {q(', '.join(fp.style_uses(L.data, ident)) or 'nothing yet')}",
            f"its words: {q(k.get('words') or 'none yet')}", f"example pictures: {q(', '.join(fp.styles.refs(k)) or 'none')}"]

    def item_line(self, L, name, base, ident):
        sid, sep, lid = ident.partition("/")
        sc = self.scene_of(L, sid) if sep else None
        ln = next((x for x in sc.get("lines") or [] if x.get("id") == lid), None) if sc else None
        if ln is None:
            return None
        voice = fp.line_voice(L.data, ln)
        sounds, clip = fp.line_sounds(L.data, sc, lid), fp.recordings.of(L.data, ln)
        lines = [f"line {q(lid)} of scene {q(sid)}, spoken by {q(ln.get('who'))}", f"text {q(ln.get('text'))}",
                 (f"voice {q(voice)}" + (" (the line's own)" if ln.get("voice_id") else " (the speaker's)"))
                 if voice else "no voice",
                 f"at {q(ln['at_s'])} s" if ln.get("at_s") is not None else "no time on the scene's clock",
                 f"note {q(ln['note'])}" if ln.get("note") else "",
                 f"its own recording is library {q(clip['id'])}, {q(clip.get('path'))}: the takes that film it send it" if clip else "",
                 ("sounds made from it " + ", ".join(
                     q(x.get("id")) + (" current" if fp.sound_is_current(L.data, ln, x) else " out of date")
                     for x in sounds)) if sounds else "no sound made from it"]
        return f"{sid} line {lid}", lines

    def thread_learning(self, name: str, body: dict) -> dict:
        """The director's answer to a proposed learning: keep (fp learn add --by claude), platform (with --platform; in
        the platform thread learnings.py add) or drop; each writes a director line; 409 when nothing waits."""
        action = body.get("action")
        allowed = ("platform", "drop") if name == PLATFORM else LEARNING_ACTIONS
        if action not in allowed:
            raise bad("action must be one of: " + ", ".join(allowed))
        item = self.platform_item() if name == PLATFORM else self.thread_item(name, body.get("key"))
        lines: list[str] = []
        with self.thread_lock(name):
            st = self.read_thread(name, item.key, keep=1)
            text = st.learning if st else None
            if not text:
                raise HttpError(409, NO_LEARNING)
            if action != "drop":
                if name == PLATFORM:
                    out, err = self.run_checked(None, "learnings.py",
                                                ["add", f"--text={text}", "--by=claude", "--source=platform"])
                    lines = self.tool_lines(None, out, err)
                else:
                    args = ["learn", str(self.proj_dir(name).resolve()), "add", f"--text={text}", "--by=claude",
                            f"--source={item.key}", *(["--platform"] if action == "platform" else [])]
                    with self.project_lock(name):
                        out, err = self.run_checked(name, "fp.py", args)
                    lines = self.tool_lines(name, out, err)
            self.append_thread(name, item, {"type": "turn", "role": "director", "mode": "do",
                                            "text": LEARNING_TEXT[action], "learning": action, "at": stamp()})
        return {"ok": True, "lines": lines, "learning": {"text": text, "action": action}}
