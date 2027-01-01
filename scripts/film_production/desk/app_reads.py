"""What the forms and pages read: the model of a film, assets, stories, versions side by side, one take, its reviews."""
from __future__ import annotations

import json
import re
from pathlib import Path

import fp  # read only: writes go through fp.py run as a subprocess
import compare  # pure
import assumed  # pure
import arrivals  # pure
from film_production import wanted_list  # reads a loaded ledger
from film_production.core import rows as beat_rows
from film_production.core import cut, files as files_, film_format, guises, mix, paid, spoken as spoken_
from desk_base import GENERIC, HttpError, LEARN_STATES, MAX_KEY, PROJECT_TEXT, TEXT_KINDS, bad, log, refusal, targets_package_name
from fields import ASSET_VOCAB


class Reads:
    def model(self, name: str, fid: str | None = None) -> dict:
        """Everything a form needs, straight from the ledger, and the vocabularies from fp's and targets' constants."""
        L, base = self.load(name)
        data = L.data
        film = self.film_of(L, name, fid)
        used: dict[str, list] = {}
        for sc in data["scenes"]:  # a library entry is used by any job of the world
            for jb in sc["jobs"]:
                for rid in [r.get("ref") for r in jb.get("refs") or []] + \
                        [s.get("panel") for s in (jb.get("h3") or {}).get("segments") or []]:
                    if jb["id"] not in used.setdefault(rid, []):
                        used[rid].append(jb["id"])
        reg, world = fp.load_targets(), fp.model.World(fp, L)
        spoken = {f["id"]: self.said_in(base, data, f) for f in data.get("films") or [] if film is None or f is film}
        scenes = []
        for sc in self.scenes_of(L, film, parked=True):
            one, said = world.scene(sc["id"]), spoken.get(sc.get("film")) or {}
            jobs, who, who_made = [], one.who, {s.id: s for s in one.shots}
            for jb in sc["jobs"]:
                jobs.append({"id": jb["id"], "target": jb.get("target"), "archived": bool(jb.get("archived")), "rehearses": jb.get("rehearses"), "grade": fp.job_grade(jb),
                             "duration": jb.get("duration_s"), "shots": jb.get("shots") or [],
                             "route": jb.get("route"), "refs": jb.get("refs") or [], "held": fp.casting.pinned(fp, L, sc, jb), "h3": jb.get("h3"),
                             **({"again": self.paid.part_view(L, sc, jb)} if jb.get("target") == "h3" and ((jb.get("h3") or {}).get("continuity") or fp.motion(sc)["mode"]) == "chain" else {}),
                             "inputs": jb.get("inputs") or {}, "by_hand": self.by_hand(reg, L, jb), "sends_hand": reg.sends_hand(L, jb),
                             "takes": [{"n": t.get("n"), "refs": [r.get("id") for r in (t.get("made_with") or {}).get("refs") or []]} for t in jb["takes"]]})
            shots = [{"id": sh["id"], "beats": beat_rows.shown(sc, sh.get("beats")) or None, **{k: sh.get(k) for k in ("range_s", "beat", "size", "lens", "height",
                                                                "angle", "move", "intent", "location", "action",
                                                                "cut_out", "why", "staging", *fp.model.ACTING)},
                      "made": who_made[sh["id"]].makers(), "told": {k: who_made[sh["id"]].words(k) for k in ("action", "why", "staging", *fp.model.ACTING)},
                      "cast": sh.get("cast") or [], "props": guises.props_of(sh),
                      "shows": {"cast": who[sh["id"]][0], "location": who[sh["id"]][1], "props": guises.props_of(sh)},
                      "keyframe": bool(sh.get("keyframe_candidate"))} for sh in sc["shots"]]
            wears = {f"{k}:{n}": self.file_obj(name, base, guises.file(data, guises.member(data, k, n), g)) for k, n in self.in_scene(L, sc)
                     if (g := guises.worn(data, sc, k, n)) != guises.FIRST}
            scenes.append({"sid": sc["id"], "wears": wears, "film": sc.get("film"), "parked": bool(sc.get("parked")), "name": sc.get("name"), "purpose": sc.get("purpose"),
                           "order": sc.get("order"), **{k: one.words(k) for k in ("value", "driver", "tone", "blocking", "light", "sound", "details")},
                           "track": fp.track(sc), "motion": fp.motion(sc), "shots": shots, "jobs": jobs,
                           "pictures": {t: fp.picture_limit(sc, t, reg) for t in fp.TARGETS},  # how many a new job can send
                           "lines": [{**ln, "voice": fp.line_voice(data, ln), "recording": self.recording_view(name, base, data, ln)} for ln in sc.get("lines") or []],
                           "script_lines": spoken_.waiting(said.get(str(sc["id"]).lower()) or [], sc.get("lines") or []),
                           "audio": [{"id": x.get("id"), "kind": x.get("kind"), "label": x.get("label"),
                                      "at_s": x.get("at_s") or 0, "in_s": x.get("in_s") or 0,
                                      **mix.of(x),
                                      "made_from": self.made_from_view(data, sc, x),
                                      "file": self.file_obj(name, base, x.get("path"))}
                                     for x in fp.laid_sounds(L, sc)]})
        bible = data["bible"]
        cast = [{"name": who, **(e or {}), **fp.real_designs.view(e), "sheet": guises.file(data, e), "sheet_file": self.file_obj(name, base, guises.file(data, e)),
                 "voice_file": self.file_obj(name, base, (e or {}).get("voice"))}
                for who, e in (bible.get("cast") or {}).items()]
        places = [{"name": where, **(e or {}), **fp.real_designs.view(e), "plate": guises.file(data, e), "plate_file": self.file_obj(name, base, guises.file(data, e))}
                  for where, e in (bible.get("locations") or {}).items()]
        props = [{"name": n, **(e or {}), **fp.real_designs.view(e), "picture": guises.file(data, e), "picture_file": self.file_obj(name, base, guises.file(data, e))}
                 for n, e in (bible.get("props") or {}).items()]
        library = [self.library_row(name, base, L, x, used) for x in fp.library_of(data)]
        labels = {**{k: t.get("label") for k, t in reg.TARGETS.items()}, fp.OWN: "My own video"}
        roles = {k: list(t.get("roles") or []) for k, t in reg.TARGETS.items()}
        h3_modes = list(reg.H3_MODES)
        vocab = {"tracks": list(fp.TRACKS), "motion_modes": list(fp.MOTIONS), "targets": list(fp.JOB_TARGETS),
                 "target_labels": labels, "target_roles": roles, "follows": {m.id: {"as_long": m.guide_is_length, "tried": m.follows_clip, "name": m.name, "least": m.limits.clip_s[0], "most": m.limits.clip_s[1]} for m in paid.PAID.values() if m.most.get("video")}, "grades": list(fp.GRADES), "roles": list(fp.REF_ROLES),
                 "h3_modes": h3_modes, "continuity": list(fp.MOTIONS), "flag_states": list(fp.FLAG_STATES),
                 "learning_states": list(LEARN_STATES), "text_kinds": list(TEXT_KINDS), "audio_kinds": list(fp.AUDIO_KINDS),
                 **ASSET_VOCAB}
        return {"film": film["id"] if film else None, "films": self.films_view(L, name, base, self.waiting_view(L, name, base), self.things(name, L, base)),
                "scenes": scenes, "cast": cast,
                "locations": places, "props": props, "library": library, "locks": data.get("locks") or [],
                "looks": [self.look_row(data, k) for k in data.get("looks") or []], "styles": data.get("styles") or [],
                "route": data.get("route") or {}, "learnings": data.get("learnings") or [], "flags": data.get("flags") or [],
                "reports": data.get("reports") or [], "vocab": vocab, "next": self.next_ids(L, base)}

    def next_ids(self, L: fp.Ledger, base: Path) -> dict:
        """The next free id of a scene, a job and each scene's shots, as an add's form opens with it."""
        world, taken, shots = L.data["scenes"], fp._taken_ids(L), {}
        own = {sc["id"]: [x["id"] for group in self.scene_shots(base, sc)[:2] for x in group] for sc in world}
        taken.update(x for ids in own.values() for x in ids)
        for sc in world:  # a scene without a shot counts as the first shot of the world does, under its own id
            like = next((ids[0] for ids in own.values() if ids), "")
            named = next((x["id"] for x in world if like.startswith(f"{x['id']}_")), None)
            first = f"{sc['id']}{like.removeprefix(named)}" if named else like
            shots[sc["id"]] = fp.free_id(L, own[sc["id"]], first if re.search(r"[0-9]$", first) else f"{sc['id']}_sh1", taken)
        return {"scene": fp.free_id(L, [x["id"] for x in world], "s01", taken),
                "job": fp.free_id(L, [jb["id"] for sc in world for jb in sc["jobs"]], "j1", taken), "shots": shots}

    def recording_view(self, name: str, base: Path, data: dict, ln: dict) -> dict | None:
        """A line's own recording: its file, how long the line lasts in it, and where it was cut from."""
        e = fp.recordings.of(data, ln)
        return e and {"id": e["id"], "file": self.file_obj(name, base, fp.shelf.path(e)), "seconds": e.get("seconds"), "cut_from": e.get("cut_from")}

    def library_row(self, name: str, base: Path, L, x: dict, used: dict) -> dict:
        data = L.data
        f = self.file_obj(name, base, fp.shelf.path(x))
        return {"id": x.get("id"), "path": fp.shelf.path(x), "url": f["url"] if f else None, "file": f,
                "kind": x.get("kind"), "seconds": x.get("seconds"), "cut_from": x.get("cut_from"), "frame": x.get("frame"), "name": x.get("name") or "", "tags": x.get("tags") or [], "about": x.get("about") or "",
                "cast": x.get("cast") or [], "locations": x.get("locations") or [], "props": x.get("props") or [],
                "scenes": x.get("scenes") or [], "used_by": used.get(x.get("id"), []), "kept_by": fp.why_not(fp.check_ref_free, L, x), "closed": fp.why_not(fp.pictures.check_choice, fp, L, x),
                "to_make": fp.shelf.to_make(x), "take": x.get("take"), "route": x.get("route"), "surface": x.get("surface"),
                "prompt": x.get("prompt"), "uses": x.get("uses"), "track": x.get("track"), **fp.real_designs.view(x), "state": fp.state_of(x),
                "state_log": x.get("state_log") or [], **self.picture_facts(data, x),
                **fp.pictures.view(fp, L, x, lambda path: self.file_obj(name, base, path))}

    @staticmethod
    def look_facts(k: dict) -> dict:
        """A look's settings as its page and its history name them."""
        recipe = fp.looks.as_dict(k.get("recipe"))
        m = fp.looks.as_dict(recipe.get("model"))
        rows = fp.looks.loras_of(recipe)
        return {**fp.looks.facts(recipe), "loras_off": [fp.looks.file_name(x["path"]) for x in rows if not x.get("on")],
                "triggers": [x["trigger"] for x in fp.looks.loras_on(recipe) if x.get("trigger")], "shift": m.get("shift"), "clip": m.get("clip"), "vae": m.get("vae"),
                "negative": fp.looks.negative_of(recipe)}

    @classmethod
    def look_row(cls, data: dict, k: dict) -> dict:
        """A look for its page: its recipe, its settings in short, and what stops a picture from being made with it."""
        recipe = fp.looks.as_dict(k.get("recipe"))
        home = fp.comfy_home()
        gone = fp.looks.missing_files(recipe, home) if (home / "models").is_dir() else []
        return {**{x: k.get(x) for x in ("id", "title", "source", "by", "date")}, "recipe": recipe,
                "settings": cls.look_facts(k), "used_by": fp.look_uses(data, k["id"]),
                "problems": [*fp.looks.problems(recipe), *gone]}

    @staticmethod
    def picture_facts(data: dict, x: dict) -> dict:
        """What made a library picture (made: a fact never recorded is null), or for a wanted one the look it would be
        made with and where that comes from."""
        if x.get("kind") != "image":
            return {}
        like = fp.looks.as_dict(x.get("like")).get("of")
        if not fp.shelf.to_make(x):
            return {"made": fp.looks.made_view(x), "like": like}
        look, write = fp.looks.resolve(data, x), None
        if x.get("route") == fp.looks.ROUTE:
            words, kept = fp.krea_fields(data, x)
            write = {"fields": words, "kept": kept, "of": fp.krea_prompt.text_mark(fp.krea_prompt.words_of(x)), "check": fp.krea_check(data, x) if fp.krea_prompt.words_of(x) else None}
        return {"write": write, "look": x.get("look"),
                "look_now": {**{k: look[k] for k in fp.looks.SAID}, "settings": fp.looks.facts(look["recipe"]),
                             "negative": fp.looks.negative_of(look["recipe"])},
                "like": like, "like_look": isinstance(fp.looks.as_dict(x.get("like")).get("recipe"), dict)}

    def assets(self, name: str, fid: str | None = None) -> dict:
        """The world's assets in one read: cast, places, locks, the library (wanted first), the voices, each with its
        state and state log; the readiness of the film's (or the world's) shots, as fp reads it; and each scene's guide
        rungs (pre-vis and blockout), the work of their own jobs."""
        L, base = self.load(name)
        data = L.data
        film = self.film_of(L, name, fid)
        bible = data["bible"]
        locks = data.get("locks") or []

        def owned(owner, kinds):
            return [k["id"] for k in locks if k.get("owner") == owner and k.get("kind") in kinds]

        def state(e):
            return {"state": fp.state_of(e or {}), "state_log": (e or {}).get("state_log") or []}

        ids = {(i[0], x["name"]): (i, x.get("was") or []) for i, x in fp.idents.names_of(data).items()}

        def called(kind, n):
            """Its id, its earlier names, and where the word of one still stands."""
            i, was = ids.get((fp.naming.LETTER[kind], n), (None, []))
            return {"id": i, "was": was, "mentions": fp.naming.mentions(fp, L, kind, n) if was else []}

        world = fp.model.World(fp, L)
        in_look = lambda x, g: {**g, **fp.guise.facts(fp, L, x.WHAT, x.id, g["id"]), "file": self.file_obj(name, base, guises.file(data, x.row, g["id"]))}
        pictures = lambda kind, n: {**x.pictures(), "guises": [in_look(x, g) for g in x.looks()]} if (x := world.named(kind, n)) else {"pictures": [], "in_use": None, "to_make": None, "guises": []}
        makers = lambda kind, n: x.makers() if (x := world.named(kind, n)) else {}
        cast = [{"name": who, **called("cast", who), "made": makers(fp.model.Character, who), "about": (e or {}).get("about") or "", "height": (e or {}).get("height"),
                 "colour": (e or {}).get("colour"), "lora": (e or {}).get("lora"), "named_by": fp.named_by(data, "cast", who), "sheet": self.file_obj(name, base, guises.file(data, e)),
                 **fp.real_designs.view(e), **state(e), "locks": owned(who, ("behaviour", "voice", "other")), **pictures(fp.model.Character, who)}
                for who, e in (bible.get("cast") or {}).items()]
        places = [{"name": where, **called("location", where), "made": makers(fp.model.Place, where), "about": (e or {}).get("about") or "", "named_by": fp.named_by(data, "location", where),
                   "plate": self.file_obj(name, base, guises.file(data, e)), **fp.real_designs.view(e), **state(e),
                   "locks": owned(where, ("light", "other")), **pictures(fp.model.Place, where)}
                  for where, e in (bible.get("locations") or {}).items()]
        props = [{"name": n, **called("prop", n), "made": makers(fp.model.Prop, n), "about": (e or {}).get("about") or "", "named_by": fp.named_by(data, "prop", n),
                  "picture": self.file_obj(name, base, guises.file(data, e)), **fp.real_designs.view(e), **state(e),
                  "locks": owned(n, ("other",)), **pictures(fp.model.Prop, n)}
                 for n, e in (bible.get("props") or {}).items()]
        voices = [{"name": who, **dict(zip(("id", "was"), ids.get(("c", who), (None, [])))), "voice_id": (e or {}).get("voice_id"), "voice_name": (e or {}).get("voice_name"),
                   "voice": self.file_obj(name, base, (e or {}).get("voice")), "state": fp.state_of(e or {}), "closed": fp.why_not(fp.check_unlocked, "cast", who, e, ["voice"]),
                   "locks": owned(who, ("voice",))}
                  for who, e in (bible.get("cast") or {}).items()]
        used: dict[str, list] = {}
        for sc in data["scenes"]:
            for jb in sc["jobs"]:
                for rid in [r.get("ref") for r in jb.get("refs") or []]:
                    used.setdefault(rid, []).append(jb["id"])
        library = sorted((self.library_row(name, base, L, x, used) for x in fp.library_of(data)),
                         key=lambda r: not r["to_make"])  # those still to be made first, each group in the library's order
        guides = []
        for sc in self.scenes_of(L, film, parked=True):
            tr = fp.track(sc)
            need = {"full": ("previs", "blockout"), "quick": ("blockout",)}.get(tr, ())
            rungs = {}
            for kind in ("previs", "blockout"):
                sl = fp.slot("scene", sc, kind)
                cur = fp.current(sl)
                rungs[kind] = {"needed": kind in need, "own_job": "pre-vis" if kind == "previs" else "blockout",
                               "versions": len(sl["versions"]),
                               "current": self.version_view(name, base, cur) if cur else None}
            guides.append({"scene": sc["id"], "name": sc.get("name"), "film": sc.get("film"), "track": tr,
                           "rungs": rungs})
        listed = wanted_list.rows(fp, L, film["id"] if film else None, self.paid.reviewer_tool)
        models = {f"library:{x['id']}" for x in fp.library_of(data) if x.get("kind") == "model"}  # wanted among the 3D models, not among the pictures
        listed["left"] = [x for x in listed["left"] if x["item"] not in models]
        all_ = {"make": [{k: x[k] for k in ("item", "label", "maker")} for x in listed["make"]], "left": listed["left"], "mark": wanted_list.mark(listed),
                "time": self.paid.list_time(listed["make"])[1]}
        return {"film": film["id"] if film else None, "counts": fp.asset_counts(data), "cast": cast, "make_all": all_,
                "places": places, "props": props, "locks": locks, "library": library, "voices": voices,
                "looks": [self.look_row(data, k) for k in data.get("looks") or []],
                "look_use": {"world": data.get("look"), "films": [
                    {"id": f["id"], "title": f.get("title"), "look": f.get("look")} for f in fp.films_in_order(data)]},
                "styles": [{**k, "refs": fp.styles.refs(k), "used_by": fp.style_uses(data, k["id"])} for k in data.get("styles") or []],
                "style_use": {"world": data.get("style"), "films": [
                    {"id": f["id"], "title": f.get("title"), "style": f.get("style")} for f in fp.films_in_order(data)]},
                "readiness": fp.readiness(L, film=film["id"] if film else None), "guides": guides,
                "vocab": ASSET_VOCAB}

    def story_view(self, name: str, fid: str | None = None) -> dict:
        """The film's story and script (the film named, else the world's only film) and the world's song."""
        L, base = self.load(name)
        try:
            film = self.film_of(L, name, fid) or fp.pick_film(L.data, None)
        except fp.UserError as exc:
            raise self.film_refusal(exc, name)
        song = film_format.song_file(film)
        out = {"film": film["id"], "scope": fp.FILM_SCOPE + film["id"], "film_song": song and {
            "label": song.get("label"), "seconds": song.get("seconds"), "file": self.file_obj(name, base, song.get("path"))}}
        for kind in PROJECT_TEXT:
            sl = fp.slot("film", film, kind) if kind in fp.FILM_KINDS else fp.slot(fp.PROJECT, L.data, kind)
            cur, said = fp.chosen(sl)
            out[kind] = {"said": said, "versions": [{**{k: x.get(k) for k in ("v", "path", "date", "sha1")}, "note": fp.version_note(x),
                                       "mark": fp.mark_of(x, x is cur), "seen": fp.words_mark(base, x),
                                       **{k: x[k] for k in ("edited", "edited_by", "looked_up") if x.get(k)},
                                       **({"notes": [{"date": n.get("date"), "text": n.get("text")} for n in x["notes"]]}
                                          if x.get("notes") else {})}
                                      for x in sl["versions"]],
                         "current": sl.get("current"),
                         "text": self.read_project_text(base, cur.get("path"))[0] if cur else None}
            if cur and kind in fp.FILM_KINDS and fp.sources.wrote_from(L.data, film, kind, cur):
                out[kind]["used"] = True  # the next text was written from the version in use
            if kind in fp.FILM_KINDS and out[kind]["text"]:
                found = assumed.find(out[kind]["text"])
                if found:
                    out[kind]["assumed"] = found
            if sl.get("removed_max"):  # removed numbers are not given again: the next one is not the highest + 1
                out[kind]["next"] = fp.next_vnum(sl)
        return out

    def compare_view(self, name: str, scope, kind, a, b) -> dict:
        """Two versions of a text side by side. Read only."""
        L, base = self.load(name)
        if kind not in TEXT_KINDS or not isinstance(scope, str) or len(scope) > 200:
            raise bad(f"kind must be one of {', '.join(TEXT_KINDS)}, with its scope")
        _, _, sl = self.text_slot(name, L, kind, scope)
        vs = sorted(sl["versions"], key=lambda x: fp.vnum(x.get("v", "")))
        if len(vs) < 2:
            raise HttpError(409, "There is only one version, so there is nothing to compare it with." if vs else
                            "There is no version yet.")
        names = [x["v"] for x in vs]
        b = b or sl.get("current") or names[-1]
        for v in filter(None, (a, b)):
            if v not in names:
                raise HttpError(404, "One of these versions is not there any more.")
        if not a or a == b:
            i = names.index(b)
            a = names[i - 1] if i else names[1]
        sides = {v: self.version_words(base, L, kind, scope, next(x for x in vs if x["v"] == v)) for v in (a, b)}
        found = [text for text, _ in sides.values()]
        return {"scope": scope, "kind": kind, "current": sl.get("current"),
                "versions": [{**{k: x.get(k) for k in ("v", "date", "edited")}, "mark": fp.mark_of(x, x is fp.current(sl)),
                              "note": fp.version_note(x)} for x in vs],
                **{side: {"v": v, "error": sides[v][1]} for side, v in (("a", a), ("b", b))},
                "rows": compare.rows(*found) if None not in found else []}

    def job_view(self, name: str, jid) -> dict:
        L, base = self.load(name)
        found = self.find_job(L, jid) if isinstance(jid, str) and len(jid) <= 120 and fp.ID_RE.fullmatch(jid) else None
        if found is None:
            raise HttpError(404, "no such take")
        sc, jb = found
        package, problems, package_error = None, [], None
        code, out, err = self.run_tool("fp.py", ["package", str(base), jid])
        if code == 0:
            text = out.lstrip()
            try:
                package, end = json.JSONDecoder().raw_decode(text)
            except ValueError:
                log.error("fp package %s printed no package: %s", jid, out[-400:])
                raise HttpError(500, GENERIC)
            problems = [r[len("problem: "):].strip() for r in text[end:].splitlines()
                        if r.startswith("problem: ")]
        else:
            message = refusal(err, out) if code == 1 else None
            if message is None:
                log.error("fp package %s exited %s: %s", jid, code, (err or out).strip()[-800:])
                raise HttpError(500, GENERIC)
            package_error = self.scrub(message.splitlines()[0], name)
        try:
            stale = any(x["item"] == f"job:{jid}" and x["kind"] == "stale-package" for x in self.affected_list(name))
        except HttpError:
            stale = None
        try:  # what a start of this job would send, as fp reads it (None when it cannot be read now; logged)
            sends = fp.send_facts(L, sc, jb)
        except Exception:
            log.exception("could not read what job %s would send", jid)
            sends = None
        try:  # the prompt against its grammar and the director's laws (None when it could not be run; logged)
            check = fp.load_targets().prompt_check(L, jb, package) or {}
        except Exception:
            log.exception("could not check the prompt of job %s", jid)
            check = None
        targets = fp.load_targets()
        problems = [self.scrub(targets.plain(L, p), name) for p in problems]
        try:  # the same job against every model (None when it could not be compared; logged)
            models = targets.fits(L, sc, jb, package)
            for m in models:
                m.update({k: [self.scrub(x, name) for x in m[k]] for k in ("problems", "cannot", "shared", "leaves", "money")})
                m["note"] = m["note"] and self.scrub(m["note"], name)
            problems = next((m["problems"] for m in models if m["now"]), problems)  # one list and one count on the page
        except Exception:
            log.exception("could not hold job %s against each model", jid)
            models = None
        cur = fp.current(fp.slot("job", jb, "prompt"))
        lib = {x.get("id"): x for x in fp.library_of(L.data)}
        refs = []
        for r in jb.get("refs") or []:
            e = lib.get(r.get("ref")) or {}
            f = self.file_obj(name, base, fp.shelf.path(e))
            refs.append({"id": r.get("ref"), "role": r.get("role"), "at_s": r.get("at_s"), "kind": e.get("kind"),
                         "path": fp.shelf.path(e), "url": f["url"] if f else None, "about": e.get("about") or ""})
        takes_out = [{"n": t.get("n"), "verdict": cut.verdict(L.data, sc, jb, t), "usd": t.get("usd"), "date": t.get("date"),
                      "grade": t.get("grade"), "target": t.get("target"), "made_with": t.get("made_with"),
                      "file": self.file_obj(name, base, t.get("path")), "failed": bool(t.get("failed")),
                      "error": t.get("error") if t.get("failed") else None} for t in jb["takes"]]
        return {"job": {k: x for k, x in jb.items() if k != "takes"}, "scene": sc["id"], "package": package,
                "problems": problems, "package_error": package_error,
                "written": {"exists": (base / "jobs" / jid / targets_package_name()).is_file(), "stale": stale},
                "prompt": {"v": cur.get("v"), "text": self.read_project_text(base, cur.get("path"))[0]} if cur else None,
                "prompt_check": check, "models": models, "refs": refs, "takes": takes_out, "sends": sends, "film": sc.get("film"),
                "run": self.paid.run_view(base.resolve(), L, jb),
                "locks": fp.locks_for_job(L, jb), "lock_notices": fp.lock_notices(L, jb),
                "real_notices": fp.real_notices(L.data, jb), "same_failure": fp.same_failure_notices_job(jb)}

    def reviews(self, name: str, key) -> dict:
        """The reports registered on an item: who, when, whether the reviewed file changed since (stale) and whether
        the reviewer's read check matched the file (verified, from the report's own header, as is its brief). answer, left and flags: the
        facts it lists, as filed (review_flags.py); answer is null on a report kept as text only. unread: the sheets and
        plates it did not confirm opening; a flag that leans on one names it (without). The top-level flags are
        what reviews of other items filed on this one (a shot's, from its takes), each with the item reviewed (of).
        words: the description a report made with the brief "describe" or "style" gives. A report on a cast member, a place or a library
        entry is stale too when its picture is another file by now."""
        L, base = self.load(name)
        if not isinstance(key, str) or not key or len(key) > MAX_KEY:
            raise bad("key must be an item key")
        out, about, filed = [], {r.get("id"): r.get("item") for r in L.data.get("reports") or []}, {}
        for f in L.data.get("flags") or []:
            if isinstance(f.get("report"), str) and f["report"] in about:
                filed.setdefault(f["report"], []).append({k: f.get(k) for k in ("id", "item", "state", "text", "note", "kind",
                                                                                "t", "t_end", "report")}
                                                      | ({"without": f["without"]} if f.get("without") else {}))
        kind, _, ident = key.partition(":")
        book = guises.KINDS[kind][0] if kind in guises.KINDS else None
        entry = (guises.picture(L.data, ((L.data.get("bible") or {}).get(book) or {}).get(ident)) if book else
                 next((x for x in fp.library_of(L.data) if x.get("id") == ident), None) if kind == "library" else None) or {}
        for r in L.data.get("reports") or []:
            if r.get("item") != key:
                continue
            try:
                read = r["of"] if isinstance(r.get("of"), str) else ""
                of = fp.abs_path(L, read)
                gone = kind in (*guises.KINDS, "library") and not ((at := fp.shelf.path(entry)) and arrivals.covers(at, read))
                with files_.for_show(base):
                    stale = gone or not read or not (of.is_file() or of.is_dir()) or fp.facts(of)[0] != r.get("of_sha1")
            except (OSError, ValueError, fp.UserError):
                stale = True
            text, _ = self.read_project_text(base, r.get("path"))
            text = (text or "").replace("\r\n", "\n")
            head = text.partition("\n## ")[0]  # the tool's own part, however many files it names
            m = re.search(r"^- read check: (.*)$", head, re.M)
            brief = re.search(r"^- brief: ([a-z]+)\s*$", head, re.M)
            by_itself = re.search(r"^- sent by: the review on arrival\b", head, re.M)
            said = text.partition("\n## Gemini's report\n")[2] if brief and brief.group(1) in ("describe", "style") else ""
            out.append({"id": r.get("id"), "by": r.get("by"), "model": r.get("model"), "date": r.get("date"),
                        "words": fp.review_flags.words(said),
                        "path": r.get("path"), "stale": bool(stale),
                        "verified": bool(m and m.group(1).startswith("matches")), "brief": brief and brief.group(1), "arrival": bool(by_itself),
                        "answer": r.get("answer"), "left": r.get("left") or 0, "unread": r.get("unread") or [],
                        "flags": filed.get(r.get("id")) or [],
                        "file": self.file_obj(name, base, r.get("path"))})
        return {"reports": out, "flags": [{**f, "of": about[rid]} for rid, fs in filed.items() for f in fs
                                          if f["item"] == key and about[rid] != key]}
