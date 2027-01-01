"""A film as the desk shows it: storyboard, timeline, rehearsal, takes and prices."""
from __future__ import annotations

import math
import re
from pathlib import Path

import fp  # read only: writes go through fp.py run as a subprocess
import takes
import run_times
import film_snapshot  # the film as one text, for a conversation begun with Ask AI
import service_turn  # who can answer here, and a turn by a model that is a service
import assumed  # pure
from film_production import frames, shot_pictures, spoken
from film_production.core import rows as beat_rows
from film_production.core import clip_origin, cut, film_format, guises, money as money_, pace, paid, versions
from desk_base import (
    CLAUDE, CRASH, GENERIC, HttpError, Item, PLATFORM, Turn, as_number, bad, beats_check, is_hidden_part, log, need_id, positive_number, refusal, resolve_inside)

STRUCT_ID = re.compile(r"^\s*(D\d+)\s*[.)]\s+(\S.*)$")
BARS_RE = re.compile(r"\bbars?\s+(\d+)(?:\s*[-\u2013]\s*(\d+))?\b", re.I)
SCENE_RUNGS = ("beats", "plan", "stills", "previs", "blockout")
AUDIO_ORDER = {kind: i for i, kind in enumerate(fp.AUDIO_KINDS)}
MAX_PLAN_BYTES = 1_000_000


def price_route(route: str | None) -> str | None:
    if m := paid.by_route(route):
        return m.log_name(route)
    r = (route or "").lower()
    if "seedance" in r and "fal" in r:
        return "fal"
    if "seedance" in r and "replicate" in r:
        return "replicate"
    return None


def job_price_route(jb: dict) -> str | None:
    """The rates a job's take is priced by: which way a model with several goes is its quality's to say."""
    m, route = paid.PAID.get(jb.get("target")), jb.get("route")
    return m.log_name(m.qualities[m.quality_of(jb)].route) if m and len(m.ways) > 1 else price_route(route)


def made_with_view(t: dict) -> dict | None:
    """What a take was made from, as it was then: {prompt, duration_s, target, refs: [{id, role, sha1}], shots}; None for one added by hand.
    settings: by the job's fields, those the take recorded and no others; guide: the sha1 of its guide video; parts: of a chain;
    carries: the version it continued from; again: {part, from} where only that part was made, the others being version `from`'s."""
    m = t.get("made_with")
    if not m:
        return None
    sent = m.get("settings") or (versions.settings_of_inputs(m) if "draft" in m else {})  # a paid one from before settings were kept
    more = {"carries": (m.get("carries") or {}).get("take"), "again": m.get("again"), "settings": {k: x for k, x in sent.items() if x not in (None, [])}, "guide": m.get("guide_sha1"),
            "parts": [{k: x[k] for k in ("panel", "seed") if x.get(k) is not None} for x in m.get("segments") or []]}
    return {**{k: x for k, x in more.items() if x}, "then": bool(m.get("names")), "prompt": (m.get("prompt") or {}).get("v"), "duration_s": m.get("duration_s"), "target": t.get("target"), "grade": t.get("grade"),
            "by_hand": bool(m.get("by_hand")), "own": bool(m.get("own")),
            "refs": [{"id": r.get("id"), "role": r.get("role"), "sha1": r.get("sha1")} for r in m.get("refs") or []],
            "shots": [x.get("id") for x in m.get("shots") or []]}


class Film:
    def read_project_text(self, base: Path, stored) -> tuple[str | None, str | None]:
        """(text, None) for a text file the ledger names inside the project, else (None, one short reason)."""
        res = resolve_inside(base, stored) if isinstance(stored, str) and stored.strip() else None
        if res is None or res == base or any(is_hidden_part(s) for s in res.relative_to(base).parts):
            return None, "the file is not inside the project"
        try:
            if not res.is_file():
                return None, "the file is missing"
            if res.stat().st_size > MAX_PLAN_BYTES:
                return None, "the file is too large to read"
            return fp.idents.spelled(res.read_bytes(), base).decode("utf-8-sig", "replace"), None
        except OSError:
            log.exception("could not read %s", res)
            return None, "the file could not be read"

    version_folder = staticmethod(shot_pictures.version_folder)

    images_in = staticmethod(shot_pictures.images)

    @staticmethod
    def parse_structure(bc, lines: list[str]) -> list[dict]:
        """`D1. THE DRAGON WAKES - setup - bars 1-4 - frame power: ... - beats 1-3` lines of a beats file."""
        out = []
        for line in lines:
            m = STRUCT_ID.match(line)
            if not m:
                continue
            fields = [f.strip() for f in bc.STRUCT_FIELD.split(m.group(2).rstrip())]
            bars = None
            for f in fields[1:]:
                bm = BARS_RE.search(f)
                if bm:
                    bars = [int(bm.group(1)), int(bm.group(2) or bm.group(1))]
                    break
            em = bc.STRUCT_BEATS.search(line.rstrip())
            nums = bc.parse_beat_spec(em.group(1)) if em else None
            out.append({"id": m.group(1), "title": fields[0], "part": fields[1].lower() if len(fields) > 1 else None,
                        "bars": bars, "beats": [min(nums), max(nums)] if nums else None})
        return out

    def beats_text(self, base: Path, sc: dict) -> tuple[str | None, str]:
        """The scene's beats list in use as text, what it says told by its rows; (None, why) when its file cannot be read."""
        text, why = self.read_project_text(base, fp.current(fp.slot("scene", sc, "beats")).get("path"))
        held = beat_rows.of(sc)
        return (beat_rows.printed(text, held, assumed.beat_lines(text, beats_check())) if text is not None and held else text), why

    def beats_view(self, base: Path, sc: dict) -> dict:
        """The current beats version's structure and numbered beats; a file that does not parse gives empty lists and
        a reason."""
        cur = fp.current(fp.slot("scene", sc, "beats"))
        out = {"structure": [], "beats": [], "beats_problem": None}
        if not cur:
            return out
        text, why = self.beats_text(base, sc)
        if text is None:
            out["beats_problem"] = f"beats {cur.get('v')}: {why}"
            return out
        try:
            bc = beats_check()
            plan = bc.load_plan(text, beats_only=True)
            tag_re = assumed.beat_tags(text, bc)
            out["assumed"] = assumed.find(text)
            added = {x["line"] for x in out["assumed"] if x["is"] == "added"}
            for n, start, _, line in assumed.beat_lines(text, bc):
                tags = [f"{m.group(1).lower()}: {m.group(2)}" if m.group(2) else m.group(1).lower()
                        for m in tag_re.finditer(line)]
                out["beats"].append({"n": n, "text": " ".join(tag_re.sub("", line).split()), "tags": tags,
                                     "added": start + 1 if start + 1 in added else None, "shots": []})
            out["structure"] = self.parse_structure(bc, plan.sections.get("structure", []))
        except Exception:
            log.exception("could not read the beats file %s", cur.get("path"))
            return {"structure": [], "beats": [], "beats_problem": f"beats {cur.get('v')}: the file could not be read"}
        if not out["beats"]:
            out["beats_problem"] = f"beats {cur.get('v')}: no numbered beats under ## Beats"
        return out

    def plan_problem(self, base: Path, sc: dict) -> str | None:
        """Why the text of the plan in use says nothing of the shots; None when it was read into them, or there is no plan."""
        cur = beat_rows.plan_in_use(sc)
        if not cur or cur.get("read"):
            return None
        text, why = self.read_project_text(base, cur.get("path"))
        if text is None:
            return f"plan {cur.get('v')}: {why}"
        try:
            problems, _, _ = beats_check().check(beats_check().load_plan(text))
        except Exception:
            log.exception("could not read the plan %s", cur.get("path"))
            return f"plan {cur.get('v')}: the file could not be read"
        return f"plan {cur.get('v')}: {problems[0][:160]}" if problems else None

    def version_words(self, base: Path, L: fp.Ledger, kind: str, scope: str, entry: dict) -> tuple[str | None, str | None]:
        """read_project_text of a version of a text; a shot plan's as its rows say it."""
        text, why = self.read_project_text(base, entry.get("path"))
        return (fp.plan_words(L, fp.find_scene(L.data, scope), entry) if kind == "plan" and text is not None else text), why

    @staticmethod
    def shot_fields(sc: dict, sh: dict) -> dict:
        """One shot, as the page has it."""
        rng = sh.get("range_s")
        rng = [fp.num(rng[0]), fp.num(rng[1])] if isinstance(rng, list) and len(rng) == 2 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in rng) else None
        return {"id": sh["id"], "short": beat_rows.short(sc, sh), "range_s": rng, "dur_s": fp.num(rng[1] - rng[0]) if rng else None,
                "beats": beat_rows.numbers(sc, sh.get("beats")),
                **{k: sh.get(k) for k in ("size", "lens", "height", "move", "intent", "cut_out")},
                "location": sh.get("location"), "place": guises.place_of(sc, sh), "cast": list(sh.get("cast") or []), "props": guises.props_of(sh),
                "action": sh.get("action"), **{k: sh.get(k) for k in ("why", "staging", *fp.model.ACTING)}}

    def scene_shots(self, base: Path, sc: dict) -> tuple[list[dict], list[dict], str | None]:
        """(the scene's shots, the earlier ones, what is wrong with the plan). The scene's are the plan's and those added by hand beside
        it, in the order of their times; the others are earlier ones. A plan whose text says nothing of the shots leaves them all."""
        mine, v = beat_rows.planned(sc), beat_rows.plan_in_use(sc).get("v")
        rest = [x for x in sc["shots"] if not any(x is y for y in mine)]
        shots = [self.shot_fields(sc, x) for x in mine]
        if added := [self.shot_fields(sc, x) for x in rest if x["beside_plan"] == v]:
            shots = sorted(shots + added, key=lambda f: f["range_s"][0] if f["range_s"] else math.inf)
        return shots, [self.shot_fields(sc, x) for x in rest if x["beside_plan"] != v], self.plan_problem(base, sc)

    def story_scene(self, L: fp.Ledger, name: str, base: Path, sc: dict) -> dict:
        data = L.data
        bar_s = positive_number(film_format.of_scene(data, sc)["bar_s"])
        ladder_ids = {jb["id"] for jb in cut.stands_on(data, sc)}

        def ver(kind):
            return self.menu_view(name, base, fp.slot("scene", sc, kind))

        stills_dir = self.version_folder(base, fp.current(fp.slot("scene", sc, "stills")))
        previs_dir = self.version_folder(base, fp.current(fp.slot("scene", sc, "previs")))
        contact = next((f for f in (self.walk(stills_dir, base, False) if stills_dir else [])
                        if re.fullmatch(r"contact_.+\.jpe?g", f.name, re.I)), None)
        if contact is None and previs_dir:
            contact = next((f for f in self.walk(previs_dir, base)
                            if re.fullmatch(r"contact_sheet.*\.png", f.name, re.I)), None)

        shots, history, plan_problem = self.scene_shots(base, sc)
        ledger_shots = {x["id"]: x for x in sc["shots"]}
        seen = shot_pictures.Scene(fp, base, data, sc)
        for group in (shots, history):
            for f in group:
                in_plan = f in shots and (ledger_shots.get(f["id"]) or {}).get("beside_plan") is None
                self.shot_extras(name, base, sc, f, in_plan, bar_s, ledger_shots.get(f["id"]), ladder_ids, seen, data)
        one = fp.model.World(fp, L).scene(sc["id"])
        objects = {s.id: s for s in one.shots}
        for f in (*shots, *history):  # what the objects say, and who made each property
            if s := objects.get(f["id"]):
                f.update({k: s.words(k) or None for k in ("action", "why", "staging")}, made=s.makers())
        beats = self.beats_view(base, sc)
        by_n = {b["n"]: b for b in beats["beats"]}
        for f in shots:
            for n in f["beats"]:
                if n in by_n:
                    by_n[n]["shots"].append(f["id"])
        out = {"id": sc["id"], "name": sc.get("name"), "parked": bool(sc.get("parked")), "purpose": sc.get("purpose"), "track": fp.track(sc),
               "step": fp.scene_step(L, sc), "rungs": {k: ver(k) for k in SCENE_RUNGS},
               "contact": self.file_obj(name, base, str(contact)) if contact else None,
               "structure": beats["structure"], "beats": beats["beats"], "shots": shots, "history": history,
               "facts": [{"key": k, "label": label, "value": one.words(k), "by": one.by(k)} for k, label, _ in one.PROPS if k != "name"],
               "planned_s": fp.scene_planned_s(L, sc), "continuity": self.continuity_view(L, sc), "location": sc.get("location"),
               "looks": [{"kind": k, "name": n, "look": guises.worn(data, sc, k, n), "looks": [{"id": g["id"], "name": guises.called(g)} for g in guises.rows(guises.member(data, k, n))],
                          "words": guises.words(guises.member(data, k, n), guises.worn(data, sc, k, n))}
                         for k, n in self.in_scene(L, sc)]}
        if beats.get("assumed"):
            out["assumed"] = beats["assumed"]
        if out["rungs"]["beats"]:  # what a change of one beat is made over
            out["rungs"]["beats"]["seen"] = fp.words_mark(base, fp.current(fp.slot("scene", sc, "beats")))
        if not out["rungs"]["beats"] or not out["rungs"]["plan"]:  # what a first one opens with, to be written over
            bc, cur = beats_check(), fp.current(fp.slot("scene", sc, "beats"))
            text = (self.read_project_text(base, cur.get("path"))[0] if cur else None) or bc.BEATS_START
            out["starts"] = {"beats": bc.BEATS_START, "plan": bc.plan_start(text, fp.track(sc))}
        if plan_problem:
            out["plan_problem"] = plan_problem
        if beats["beats_problem"]:
            out["beats_problem"] = beats["beats_problem"]
        return out

    def shot_face(self, p: dict) -> dict | None:
        """The picture a shot is shown by, of shot_extras' `pictures`."""
        return next(iter(self.pictures_of(p)), None)

    def shot_extras(self, name: str, base: Path, sc: dict, f: dict, in_plan: bool, bar_s, led: dict | None,
                    ladder_ids: set, seen: shot_pictures.Scene, data: dict) -> None:
        """Add in_plan, bars, pictures, job and notes to a shot built by shot_fields. data: the world's."""
        f["in_plan"] = in_plan
        rng = f["range_s"]
        f["bars"] = ([math.floor(round(rng[0] / bar_s, 6)) + 1, math.ceil(round(rng[1] / bar_s, 6))]
                     if bar_s and rng else None)

        sh = led or f
        jb = shot_pictures.job_of(data, sc, sc, sh)
        f["job"] = None
        if jb is not None:
            cur = fp.current(fp.slot("job", jb, "prompt"))
            f["job"] = {"id": jb["id"], "on_ladder": jb["id"] in ladder_ids,
                        "takes": [{"n": t.get("n"), "verdict": cut.verdict(data, sc, jb, t)} for t in jb["takes"]],
                        "prompt": {"v": cur["v"], "mark": fp.mark_of(cur, True)} if cur else None}
        board = None
        if led is not None:
            board = self.menu_view(name, base, fp.slot("shot", led, "board"))

        def obj(p):
            return self.file_obj(name, base, str(p))

        still, plate = seen.still(sh), seen.plate(sh)
        f["pictures"] = p = {"still": obj(still) if still else None, "plate": obj(plate) if plate else None,
                             "previs": [obj(x) for x in seen.previs(sh)], "board": board}
        if board and board.get("rough") and self.shot_face(p) is board["file"]:
            p["rough"] = True  # what shows it is a quick one of its own
        f["notes"] = [self.note_view(n)
                      for n in (led or {}).get("notes") or [] if isinstance(n, dict)]

    @staticmethod
    def note_view(n: dict) -> dict:
        return {k: n.get(k) for k in ("id", "text", "by", "date", "t", "for", "on", "done")}

    @staticmethod
    def in_scene(L: fp.Ledger, sc: dict) -> list[tuple[str, str]]:
        """(kind, name) of the characters, places and props of a scene that the world holds."""
        who = fp.casting.who_in(fp, L, sc).values()
        its = [("cast", n) for cast, _ in who for n in cast] + [("cast", ln.get("who")) for ln in sc.get("lines") or []] + \
            [("location", x) for x in (sc.get("location"), *(p for _, p in who)) if x] + [("prop", n) for sh in sc["shots"] for n in guises.props_of(sh)]
        return [x for x in dict.fromkeys(its) if guises.member(L.data, *x) is not None]

    @staticmethod
    def continuity_view(L: fp.Ledger, sc: dict) -> dict:
        """What the scene says of its time of day, of the props nobody carries and of each cast member in it, what the
        film's earlier scenes last said of the same (before) and where the two contradict each other: fp's own reading
        (continuity.py). others: the rest of the cast, who can be added; lines: what it says, a line each."""
        c = fp.continuity
        film = next((f for f in L.data.get("films") or [] if f["id"] == sc.get("film")), None)
        found = c.follow(fp.film_scenes(L.data, film) if film and not sc.get("parked") else [sc])[sc["id"]]
        v, book = c.view(sc), L.data["bible"].get("cast") or {}
        names = [n for sh in sc["shots"] for n in sh.get("cast") or []] + [ln.get("who") for ln in sc.get("lines") or []]
        names = list(dict.fromkeys([*(n for n in names if n in book), *v["cast"]]))
        blank = {k: "" for f in c.FIELDS for k in (f, f"{f}_why")}
        before = lambda n: {f: found["before"].get(f"{n}/{f}") for f in c.FIELDS}
        return {**{k: x for k, x in v.items() if k != "cast"}, "times": list(c.TIMES), "before": found["before"].get("time"),
                "scene_props_before": found["before"].get("scene_props"),
                "cast": [{"name": n, **blank, **v["cast"].get(n, {}), "before": before(n)} for n in names],
                "others": [{"name": n, **blank, "before": before(n)} for n in book if n not in names],
                "lines": c.lines(v, found["clashes"]),
                "clashes": [{"key": x["key"], "text": c.sentence(sc, x)} for x in found["clashes"]]}

    def storyboard(self, name: str, fid: str | None = None) -> dict:
        L, base = self.load(name)
        film = self.film_of(L, name, fid)
        return {"film": film["id"] if film else None,
                "scenes": [self.story_scene(L, name, base, sc) for sc in self.scenes_of(L, film, parked=True)]}

    def take_obj(self, name: str, base: Path, t: dict, verdict: str | None) -> dict | None:
        """A take as the timeline shows it, only when its file is a video that exists."""
        f = self.file_obj(name, base, t.get("path"))
        if not f or not f["exists"] or f["kind"] != "video":
            return None
        return {"n": t.get("n"), "verdict": verdict, "usd": t.get("usd"), "date": t.get("date"), "file": f}

    @staticmethod
    def made_from_view(data: dict, sc: dict, x: dict) -> dict | None:
        """A placed sound's made_from as stored (line, voice_id, model) and `current`: fp's own check that the line's
        text and effective voice are still what the sound was made from (false when the line is gone)."""
        mf = x.get("made_from")
        if not isinstance(mf, dict):
            return None
        ln = next((y for y in sc.get("lines") or [] if y.get("id") == mf.get("line")), None)
        return {"line": mf.get("line"), "voice_id": mf.get("voice_id"), "model": mf.get("model"),
                "current": bool(ln) and fp.sound_is_current(data, ln, x)}

    def film_text(self, name: str, fid, about, cap: int = film_snapshot.CAP) -> dict:
        """The film as it stands, as Ask AI hands it to a conversation about `about` (a thread key): {text, chars, shortened}."""
        L, base = self.load(name)
        film, item = self.film_of(L, name, fid), self.thread_item(name, about or "project", L)
        try:
            text, short = film_snapshot.build(L, film and film["id"], item.key, self.live(name, L, base), cap)
        except film_snapshot.Withheld as exc:
            raise HttpError(409, str(exc))
        except Exception:
            log.exception("the film's text for a conversation about %s in %s could not be put together", item.key, name)
            raise HttpError(500, "The film could not be put together as a text. The desk's log says why.")
        text = self.scrub(text, name)
        return {"text": text, "chars": len(text), "shortened": short}

    def page_shown(self, name: str, focus: dict) -> dict | None:
        """What the page sent with Ask AI, {film, fields}, checked and cut to size; None without it."""
        if focus.get("snapshot") is not True or name == PLATFORM:
            return None
        film = self.film_of(self.load(name)[0], name, focus.get("film"))
        try:
            return {"film": film and film["id"], "fields": film_snapshot.fields_of(focus.get("fields"))}
        except film_snapshot.Withheld as exc:
            raise HttpError(409, str(exc))
        except ValueError as exc:
            raise bad(str(exc))

    def page_given(self, name: str, item: Item, turn: Turn, shown: dict) -> tuple[str, list[tuple[str, str]]]:
        """film_snapshot.handed of a page Ask AI was pressed on, with the film as it is now, for the model of this turn: both together at most
        film_snapshot.CAP, and half of what that model has room for."""
        fid = shown.get("film")
        fid = fid if any(f["id"] == fid for f in self.load(name)[0].data.get("films") or []) else None  # it was removed since
        room = service_turn.room(turn) if turn.who != CLAUDE else 0
        page, left = film_snapshot.shared(shown["fields"], min(film_snapshot.CAP, room * 3 // 2) if room else film_snapshot.CAP)
        return film_snapshot.handed(page, self.film_text(name, fid, item.key, left)["text"])

    def animatic_of(self, name: str, base: Path, sc: dict) -> dict | None:
        """The video of the pre-vis in use: {v, file}; None where it has none."""
        cur = fp.current(fp.slot("scene", sc, "previs"))
        folder = self.version_folder(base, cur)
        found = [p for p in self.walk(folder, base) if re.fullmatch(r"animatic_v.*\.mp4", p.name, re.I)
                 and not re.search(r"_(burnin|env)_", p.name, re.I)] if folder else []
        return {"v": cur.get("v"), "file": self.file_obj(name, base, str(max(found, key=lambda p: p.name.lower())))} if found else None

    def timeline(self, name: str, scene: str | None, fid: str | None = None, held: tuple | None = None) -> dict:
        """held: the world as load() read it, for a caller that asks for many scenes."""
        L, base = held or self.load(name)
        film = self.film_of(L, name, fid)
        scenes = self.scenes_of(L, film)
        if scene is None:
            if not scenes:
                return {"scene": None, "parked": bool(fp.film_scenes(L.data, film, parked=True))}  # the page says that there is nothing to cut yet
            sc = scenes[0]
        else:
            sc = next((s for s in self.scenes_of(L, film, parked=True) if s["id"] == scene), None)
        if sc is None:
            raise HttpError(404, "no such scene")
        fmt = film_format.of_scene(L.data, sc)
        bar_s = positive_number(fmt.get("bar_s"))
        story = self.story_scene(L, name, base, sc)
        data, plan = L.data, story["shots"]
        c = cut.cuts.of(data, sc)
        timed = [{**s, "key": s["piece"]["id"] or s["id"]} for s in cut.arranged(data, sc, plan) if s["range_s"]]  # a shot can be there twice
        off = cut.left_off(data, sc, plan)
        trimmed = [s["key"] for s in timed if cut.cuts.trim(s["piece"])]
        by_hand = {"moved": cut.by_hand(data, sc), "trimmed": trimmed, "off": [s["id"] for s in plan if s["id"] in off]}
        planned = {s["id"]: s["range_s"][1] - s["range_s"][0] for s in plan if s["range_s"]}
        shots = [{"id": s["id"], "piece": s["key"], "short": s["short"], "start_s": s["range_s"][0], "end_s": s["range_s"][1], "planned_s": planned[s["id"]],
                  "size": s["size"], "lens": s["lens"], "move": s["move"], "plays": s["piece"]["take"],
                  "sound": {k: v for k, v in cut.mix.of(cut.cuts.heard_as(s["piece"])).items() if k in cut.mix.OWN},
                  "takes": [cut.cuts.ref(jb, t) for jb, t in cut.takes_of(sc, s["id"]) if t.get("verdict") != "rejected"],
                  "thumb": (face := self.shot_face(s["pictures"])) and {**face, **({"rough": True} if s["pictures"].get("rough") else {})}} for s in timed]
        structure = [{"id": d["id"], "title": d["title"], "part": d["part"], "start_s": fp.num((d["bars"][0] - 1) * bar_s),
                      "end_s": fp.num(d["bars"][1] * bar_s)} for d in story["structure"] if bar_s and d["bars"]]
        made = {jb["id"]: [(t, self.take_obj(name, base, t, cut.verdict(data, sc, jb, t))) for t in sorted(jb["takes"], key=lambda t: t.get("n") or 0, reverse=True)]
                for jb in sc["jobs"]}
        newest_of = lambda jb: next((t for t, o in made[jb["id"]] if o), None)

        def lay(carrier) -> list[dict]:
            """cut.lay as the page plays it: each piece with its take, playable or not."""
            return [{"job": x["job"]["id"], **{k: x[k] for k in ("start_s", "end_s", "in_s", "lead_s", "tail_s", "shots")},
                     "take": x["take"] and {**{k: x["take"].get(k) for k in ("n", "usd", "date")}, "verdict": cut.verdict(data, sc, x["job"], x["take"]),
                                            "file": self.file_obj(name, base, x["take"].get("path"))}}
                    for x in cut.lay(data, sc, plan, story["history"], carrier)]

        said = spoken.on_cut(L, sc, plan, story["history"])

        def heard(length) -> list[dict]:
            """cut.heard of the cut: the takes' own sound that starts or ends apart from its picture."""
            return [{**{k: x[k] for k in ("start_s", "end_s", "in_s", "of", *cut.mix.OWN, "swells")}, "job": x["job"]["id"], "n": x["take"]["n"],
                     "file": self.file_obj(name, base, x["take"].get("path"))}
                    for x in cut.heard(cut.lay(data, sc, plan, story["history"]), length, spoken.swells(said))]

        def trim(s) -> dict | None:
            """The part of its take's file a piece plays, and what the director set by eye; None: no take of it is there."""
            at = cut.source_of(data, sc, plan, s["piece"])
            if not at:
                return None
            jb, t = cut.playing(data, sc, s["piece"])
            f = self.file_obj(name, base, t.get("path"))
            set_ = cut.cuts.trim(s["piece"])
            others = [(x, p) for x in timed if x["key"] != s["key"] and x["piece"]["take"] == s["piece"]["take"] and (p := cut.source_of(data, sc, plan, x["piece"]))]
            return {"job": jb["id"], "n": t["n"], "in_s": at[0], "out_s": at[1], "lead_s": set_.get("lead_s") or 0, "tail_s": set_.get("tail_s") or 0,
                    "set": bool(set_), "file": f, "others": [{"shot": x["id"], "piece": x["key"], "in_s": p[0], "out_s": p[1]} for x, p in others]}

        pieces, by_job = lay(cut.carried), {jb["id"]: jb for jb in sc["jobs"]}
        jobs = []
        for p in pieces:
            jb = by_job[p["job"]]
            clip = (jb.get("clip") or {}).get("path") or (jb.get("inputs") or {}).get("video")
            jobs.append({"id": jb["id"], **{k: p[k] for k in ("start_s", "end_s", "in_s")},
                         "duration_s": jb.get("duration_s") if jb.get("duration_s") is not None else fp.num(p["end_s"] - p["start_s"]),
                         "shots": list(jb.get("shots") or []), "guide": self.file_obj(name, base, clip),
                         "take": p["take"], "newest": next((o for _, o in made[jb["id"]] if o), None),
                         "counts": {**cut.tally(data, [(sc, jb)]), "waits": len(cut.to_pick(data, sc, jb))}})
        guide = None
        cur = fp.current(fp.slot("scene", sc, "blockout"))
        if cur:
            f = self.file_obj(name, base, cur.get("path"))
            if f and f["exists"] and f["kind"] == "video":
                guide = {"v": cur.get("v"), "file": f}
        animatic = self.animatic_of(name, base, sc)
        audio = [{"id": x.get("id"), "kind": x.get("kind"), "label": x.get("label"), "at_s": x.get("at_s") or 0,
                  "in_s": x.get("in_s") or 0, **cut.mix.of(x), "run_s": x.get("run_s"),
                  "made_from": self.made_from_view(L.data, sc, x), "film_song": bool(x.get("film_song")),
                  "file": self.file_obj(name, base, x.get("path"))} for x in fp.scene_sounds(L, sc)]
        audio.sort(key=lambda x: AUDIO_ORDER.get(x["kind"], len(AUDIO_ORDER)))
        notes = sorted(({"t": n["t"], "text": n.get("text"), "by": n.get("by"), "date": n.get("date")}
                        for n in sc.get("notes") or []
                        if isinstance(n, dict) and isinstance(n.get("t"), (int, float)) and not isinstance(n["t"], bool)),
                       key=lambda n: n["t"])
        if timed:
            length = max(s["end_s"] for s in shots)
        elif jobs:
            length = max(j["end_s"] for j in jobs)
        else:
            length = positive_number(fmt["target_length_s"]) or 0
        lines = []
        for x in said:
            f = self.file_obj(name, base, x["path"])
            lines.append({**{k: x["line"].get(k) for k in ("id", "who", "text")}, **{k: x[k] for k in ("at_s", "len_s", "placed", "in_s", "heard_in", "laid", "said_by")},
                          "gain_db": cut.mix.num_db(x["line"]), "sound": f if f and f["exists"] else None})
        return {"scene": {"id": sc["id"], "name": sc.get("name"), "film": sc.get("film")}, "parked": bool(sc.get("parked")), "planned_s": story["planned_s"],
                "film": film["id"] if film else None, "lines": lines,
                "scenes": [{"id": s["id"], "name": s.get("name"), "film": s.get("film")} for s in scenes],
                "fps": fmt.get("fps") or 24, "aspect": fmt.get("aspect"), "bar_s": bar_s, "bpm": fmt.get("bpm"),
                "meter": fmt.get("meter"), "length_s": length, "structure": structure, "shots": shots, "by_hand": by_hand,
                "guide": guide, "animatic": animatic, "jobs": jobs, "cut": lay(cut.plays_it), "heard": heard(length),
                "trims": {s["key"]: x for s in timed if (x := trim(s))},
                "newest": lay(lambda _, sc_, row: cut.newest(sc_, row["id"], newest_of)),
                "cuts": [{"id": x["id"], "name": cut.cuts.called(x), "own": bool(x["name"]), "note": x["note"], "in_use": x is c} for x in (film or {}).get("cuts") or []],
                "audio": audio, "notes": notes}

    def rehearsal(self, name: str, scene: str | None, fid: str | None = None) -> dict:
        """A scene as the storyboard has it, to be played before anything is filmed; with no scene named the whole film, its scenes one after
        the other on one clock. scenes: each with its place on that clock, those without a timed shot too (length_s 0). untimed: the shots that
        have no time, and so no place on it."""
        L, base = self.load(name)
        film = self.film_of(L, name, fid)
        all_ = self.scenes_of(L, film, parked=scene is not None)
        if scene is not None and not (all_ := [s for s in all_ if s["id"] == scene]):
            raise HttpError(404, "no such scene")
        fmt = film_format.of_scene(L.data, all_[0]) if scene is not None else film_format.of(L.data, film)
        out = {"scene": {"id": all_[0]["id"], "name": all_[0].get("name")} if scene is not None else None, "fps": fmt.get("fps") or 24,
               "aspect": fmt.get("aspect"), "bar_s": positive_number(fmt.get("bar_s")), "bpm": fmt.get("bpm"), "meter": fmt.get("meter"),
               "scenes": [], "shots": [], "untimed": [], "lines": [], "sounds": [], "reading": []}
        at = 0
        for sc in all_:
            one = self.rehearsed(L, name, base, sc, at if scene is None else None)
            out["scenes"].append({"id": sc["id"], "name": sc.get("name"), "start_s": at, "length_s": one["length_s"]})
            out["untimed"] += [{"id": x, "scene": sc["id"]} for x in one["untimed"]]
            if scene is None and not one["length_s"]:
                continue  # it has no place on the clock: its words would fall on the next scene
            for k in ("shots", "lines", "sounds", "reading"):
                out[k] += [{**x, "scene": sc["id"], **{t: fp.num(round(x[t] + at, 3)) for t in ("start_s", "end_s", "at_s") if t in x}} for x in one[k]]
            at = fp.num(round(at + one["length_s"], 3))
        joined = []
        for x in out["sounds"]:  # the film's song goes on from scene to scene: one sound, not one a scene
            was = next((y for y in joined if x["film_song"] and y["film_song"] and abs(y["end_s"] - x["at_s"]) < 0.01), None)
            if was:
                was["end_s"] = x["end_s"]
            else:
                joined.append(x)
        return {**out, "sounds": joined, "length_s": at, "target_s": positive_number(fp.film_target(L.data, film)) if film and scene is None else None}

    def rehearsed(self, L, name: str, base: Path, sc: dict, before: float | None) -> dict:
        """One scene of a rehearsal on its own clock: each shot at its planned time, how it is played, its picture and the rehearsal take that
        shows it, and its take; what is said, when, its recorded voice, and whether those takes say it (said_in); the other sounds laid under it; what the clock says of the timing (core/pace.py).
        before: how long the scenes ahead of it last here, when the whole film is played."""
        story = self.story_scene(L, name, base, sc)
        one = fp.model.World(fp, L).scene(sc["id"])
        objects = {s.id: s for s in one.shots}
        # the newest take of each rehearsal, the newest first: the shot as it was played there
        played = sorted(((jb, t, fp.shots_in(L, sc, jb, t).timed()) for jb in sc["jobs"] if jb.get("rehearses") for t in cut.videos(jb)[-1:]),
                        key=lambda x: str(x[1].get("date") or ""), reverse=True)
        shots = []
        for s in sorted((s for s in story["shots"] if s["range_s"]), key=lambda s: s["range_s"][0]):
            p = s["pictures"]
            seen = next(((jb, t, at) for jb, t, starts in played if (at := starts.get(s["id"])) is not None), None)
            shots.append({"id": s["id"], "played": seen and {"job": seen[0]["id"], "n": seen[1]["n"], "in_s": seen[2], "out_s": self.ends(sc, seen[1], s, seen[2]), "file": self.file_obj(name, base, seen[1].get("path"))},
                          "take": self.shown_by(L, name, base, sc, story["shots"], s["id"]),
                          "start_s": s["range_s"][0], "end_s": s["range_s"][1], "picture": self.shot_face(p), "rough": bool(p.get("rough")), **{k: s.get(k) for k in ("action", *fp.model.ACTING)}})
        length = shots[-1]["end_s"] if shots else 0
        lines = [{**{k: x["line"].get(k) for k in ("id", "who", "text", "note")}, **{k: x[k] for k in ("shot", "placed", "at_s", "len_s", "timed", "in_s")},
                  "sound": self.file_obj(name, base, x["path"])} for x in spoken.placed(L, sc, shots)]  # its recording is what the runs are sent
        clips = {ln["id"]: ln.get("clip") for ln in sc.get("lines") or []}
        flat = spoken.flat
        told = {flat(x["text"]) for x in lines}
        for s in shots:  # words that stand in a shot's action alone
            for words in objects[s["id"]].says() if s["id"] in objects else ():
                if flat(words) not in told:
                    told.add(flat(words))
                    lines.append({"id": None, "who": objects[s["id"]].speaker(words), "text": words, "note": None, "shot": s["id"], "placed": False,
                                  "at_s": fp.num(round(spoken.after(lines, s["start_s"] + spoken.GAP_S), 3)), "len_s": pace.line_s(words), "sound": None, "in_s": 0})
        lines.sort(key=lambda x: x["at_s"])
        says, jobs, by = spoken.sent(L, sc), {jb["id"]: jb for jb in sc["jobs"]}, {s["id"]: s for s in shots}
        for x in lines:  # when each video its shot is shown by says it, in that file; None: it does not, and the line is read
            x["said_in"] = {}
            for how in ("take", "played"):
                v = (by.get(x["shot"]) or {}).get(how)
                jb = v and jobs[v["job"]]
                t = v and cut.take_of(jb, v["n"])
                at = spoken.moment(sc, jb, t, story["shots"], x) if t and says({**x, "clip": clips.get(x["id"])}, jb, t) else None
                x["said_in"][how] = at if at is not None and cut.in_part(at, v["in_s"], v["out_s"]) else None
        sounds = []
        for x in fp.scene_sounds(L, sc):
            of = (x.get("made_from") or {}).get("line")
            f = None if x.get("mute") and not x.get("film_song") or any(ln["id"] == of for ln in lines if of) else self.file_obj(name, base, x.get("path"))
            start = x.get("at_s") or 0
            if f and f["exists"] and start < length:  # a line's own sound is heard with the line
                song = bool(x.get("film_song"))
                sounds.append({"kind": x.get("kind"), "label": x.get("label"), "at_s": start, "end_s": length, "gain_db": x.get("gain_db") or 0, "file": f,
                               "in_s": before if song and before is not None else x.get("in_s") or 0, "film_song": song,
                               "trim_end_s": cut.mix.of(x)["trim_end_s"], "mute": cut.mix.of(x)["mute"]})
        return {"length_s": length, "shots": shots, "untimed": [s["id"] for s in story["shots"] if not s["range_s"]], "lines": lines, "sounds": sounds,
                "reading": pace.reading(shots, lines, length)}

    def shown_by(self, L, name: str, base: Path, sc: dict, plan: list[dict], sid: str) -> dict | None:
        """The version a shot is seen in: the one on the cut, else the newest that was not set aside; None while no video of it is there. A rehearsal
        is none. in_s, out_s: where in its file the shot starts and ends, on the cut as it was trimmed. on_cut: whether the cut plays it there; gain_db, mute: its own sound."""
        c = cut.cuts.of(L.data, sc)
        on = next(((*at, p) for p in (*cut.cuts.pieces(c, sc["id"], sid), *cut.cuts.left(c, sc["id"], sid)) if (at := cut.playing(L.data, sc, p))), None)
        rest = [(jb, t, None) for jb, t in cut.takes_of(sc, sid) if not jb.get("rehearses") and t.get("verdict") != "rejected"]
        for jb, t, p in ([on] if on else []) + rest:
            f = self.file_obj(name, base, t.get("path"))
            if f and f["exists"] and f["kind"] == "video":
                in_s, out_s = p and cut.source_of(L.data, sc, plan, p) or (cut.starts_at(sc, jb, t, plan, sid) or 0, None)
                out_s = self.ends(sc, t, next(s for s in plan if s["id"] == sid), in_s) if out_s is None else out_s
                return {"job": jb["id"], "n": t["n"], "in_s": fp.num(round(in_s, 3)), "out_s": fp.num(round(out_s, 3)), "file": f,
                        "on_cut": bool(p) and any(x is p for x in cut.cuts.pieces(c, sc["id"], sid)), **{k: v for k, v in cut.mix.of(cut.cuts.heard_as(p) if p else None).items() if k in ("gain_db", "mute")}}
        return None

    @staticmethod
    def ends(sc: dict, t: dict, shot: dict, in_s: float) -> float:
        """Where in a take's file a shot that starts at in_s ends: as long as it was filmed, else as it is planned."""
        a, b = cut.range_of(shot) or (0, 0)
        return fp.num(round(in_s + (dict(cut.filmed(t).short(sc)).get(cut.short_id(sc, shot["id"])) or b - a), 3))

    @staticmethod
    def plays(piece: dict) -> bool:
        """Whether a piece of the cut has a video to play."""
        f = piece["take"] and piece["take"]["file"]
        return bool(f and f["exists"] and f["kind"] == "video")

    # ---- takes

    def log_view(self, e: dict) -> dict:
        keys = ("job", "take", "logged", "label", "res", "seconds", "guide", "model", "route", "usd", "usd_est", "date",
                "changed", "win", "fail", "verdict", "passed", "judged")
        row = {k: e.get(k) for k in keys}
        row.update({k: list(e.get(k) or []) for k in ("facts", "flags", "assets")})
        row["passed"] = bool(e.get("passed"))
        return row

    @staticmethod
    def carries_on(L: fp.Ledger, jb: dict) -> dict | None:
        """The take a local job carries on from: {take: "job/n", there: whether it exists}."""
        ref = jb["h3"].get("context_from") if isinstance(jb.get("h3"), dict) else None
        return {"take": str(ref), "there": fp.load_targets().find_take_ref(L.data, ref)} if ref else None

    @staticmethod
    def continues(L: fp.Ledger, scenes: list[dict], sc: dict, jb: dict) -> dict | None:
        """What an H3 take in one part continues from and can: {now: "job/n" or null, open: it is to and none is chosen, choices: fp.carry_choices}."""
        h3 = fp.load_targets().settings_view(L, jb).get("h3")
        if not h3 or h3["chain"]:
            return None
        now_ = fp.carry_of(sc, jb)
        mode = (jb.get("h3") or {}).get("continuity") or fp.motion(sc)["mode"]
        return {"now": now_, "open": mode == "context" and not now_, "choices": fp.carry_choices(L, scenes, sc, jb)}

    @staticmethod
    def follows(L: fp.Ledger, jb: dict) -> dict | None:
        """The guide video among what a take sends: {ref, path, track: what it is of a clip, or null, said: that in words, who}."""
        lib = {e["id"]: e for e in fp.library_of(L.data)}
        r = next((r for r in jb.get("refs") or [] if r.get("role") == "guide" and r.get("ref") in lib), None)
        e = r and lib[r["ref"]]
        return {"ref": e["id"], "path": fp.shelf.path(e), "track": e.get("track"), "said": fp.tracks.said(e["track"]) if e.get("track") else None, "who": r.get("who")} if r else None

    @staticmethod
    def frames_of(L: fp.Ledger, sc: dict, jb: dict) -> dict | None:
        """The frames that a take's shots which came from a clip have (frames.of_shots): {clip, shots: [{id, from, to: on the scene's clock, frames: library ids by their time}]}.
        None: none of its shots did, or its model takes no such picture."""
        if fp.casting.FRAMING not in fp.casting.numbered(jb.get("target")):
            return None
        clip, came = clip_origin.of(L, sc)
        by_id = {sh["id"]: sh for sh in sc["shots"]}
        shots = []
        for sid in jb.get("shots") or []:
            if sid not in came or sid not in by_id:
                continue
            a, b = cut.range_of(by_id[sid]) or (None, None)
            shots.append({"id": sid, "from": a, "to": b, "frames": [e["id"] for e in frames.of_shots(L, sc, [sid], came) if fp.picture_there(L, fp.shelf.path(e))]})
        return {"clip": clip, "shots": shots} if shots else None

    def takes(self, name: str, fid: str | None = None) -> dict:
        L, base = self.load(name)
        film = self.film_of(L, name, fid)
        raw = self.read_log(base)
        merged = takes.merged(raw)
        jobs, ledger_jobs = [], {jb["id"] for sc in L.data["scenes"] for jb in sc["jobs"]}
        total_takes, total_usd, all_ = 0, 0.0, self.things(name, L, base)
        scenes = self.scenes_of(L, film, parked=True)
        for sc in scenes:
            ladder_ids = {jb["id"] for jb in cut.standing(L.data, sc)}
            continuity = self.continuity_view(L, sc)["lines"] if sc["jobs"] else []
            in_use = self.guide_in_use(L, sc)
            for jb in sc["jobs"]:
                clip = (jb.get("clip") or {}).get("path") or (jb.get("inputs") or {}).get("video")
                follows = None if clip else self.follows(L, jb)
                cap = takes.cap_record(raw, jb["id"])
                usd, unpriced = money_.paid(jb["takes"])
                logs = {e.get("take"): e for e in merged if e.get("job") == jb["id"]}
                total_takes += len(jb["takes"])
                total_usd += usd
                jobs.append({
                    **self.job_brief(all_, sc, jb, jb["id"] in ladder_ids), "scene": sc["id"], "scene_name": sc.get("name"),
                    "film": sc.get("film"), "grade": fp.job_grade(jb), "made": dict(jb.get("made_by") or {}),
                    "price_route": job_price_route(jb), "settings": fp.load_targets().settings_view(L, jb), "target": jb.get("target"),
                    "same_failure": fp.same_failure_notices_job(jb), "lock_notices": fp.lock_notices(L, jb),
                    "real_notices": fp.real_notices(L.data, jb), "pictures": fp.job_gaps(L, sc, jb), "locks": fp.locks_for_job(L, jb), "run": self.paid.run_view(base.resolve(), L, jb),
                    "guide": self.file_obj(name, base, clip or follows and follows["path"]), "follows": follows, "reference": self.followed(name, base, follows), "anew": self.take_anew(jb, *in_use), "continuity": continuity, "carries_on": self.carries_on(L, jb),
                    "frames": self.frames_of(L, sc, jb),
                    "continues": self.continues(L, scenes, sc, jb),
                    "prompt": self.menu_view(name, base, fp.slot("job", jb, "prompt")),
                    "earlier": [] if fp.current(fp.slot("job", jb, "prompt")) else  # none is in use: the ones to go back to
                    [self.version_view(name, base, x) for x in reversed(fp.slot("job", jb, "prompt")["versions"])],
                    "cap": {"usd": float(cap["usd"]), "date": cap.get("date")} if cap else None,
                    "spend": {"usd": round(usd, 2), "unpriced": unpriced},
                    "takes": [{"n": t.get("n"), "verdict": cut.verdict(L.data, sc, jb, t), "usd": t.get("usd"), "date": t.get("date"),
                               "request_id": t.get("request_id"), "file": self.file_obj(name, base, t.get("path")),
                               "shot_at": fp.shots_in(L, sc, jb, t).timed(),  # where each shot starts in its file
                               "made_with": made_with_view(t), "own_prompt": self.file_obj(name, base, (t.get("made_with") or {}).get("own_prompt")),
                               "failed": bool(t.get("failed")), "error": t.get("error") if t.get("failed") else None,
                               "symptoms": list(t.get("symptoms") or []), "route": fp.take_route(L.data, jb, t),
                               "notes": [{"t": n.get("t"), "text": n.get("text"), "by": n.get("by"),
                                          "date": n.get("date")} for n in t.get("notes") or []],
                               "log": self.log_view(logs[t.get("n")]) if t.get("n") in logs else None}
                              for t in jb["takes"]]})
        return {"caps": {"takes": takes.CAP_TAKES, "note_at": takes.NOTE_AT_TAKES}, "film": film["id"] if film else None,
                "symptoms": self.symptoms()["symptoms"], "jobs": jobs, "layouts": {sc["id"]: x for sc in scenes if sc["jobs"] and (x := self.layouts_of(L, name, base, sc))},
                "tests": [self.log_view(e) for e in merged if e.get("job") not in ledger_jobs],
                "totals": {"takes": total_takes, "usd": round(total_usd, 2)}}

    def spend_view(self, name: str) -> dict:
        """The world's spend page: fp.spend_facts, each job's cap from the take log, the time its runs took."""
        L, base = self.load(name)
        out, raw = fp.spend_facts(L), self.read_log(base)
        for jb in (*(jb for f in out["films"] for jb in f["jobs"]), *out["loose"]):
            cap = takes.cap_record(raw, jb["id"])
            jb["cap_usd"] = float(cap["usd"]) if cap else None
            jb["cap_over"] = fp.over_by(jb.pop("cap_spent"), jb["cap_usd"])  # what the cap check counts
        return {**out, "runs": run_times.totals(base)}

    def price(self, q: dict) -> dict:
        def one(key: str, default: str) -> str:
            return (q.get(key) or [default])[0]

        seconds = as_number(one("seconds", ""), "seconds", 0, 3600, above=True)
        guide = as_number(one("guide", "0"), "guide", 0, 3600)
        runs = as_number(one("runs", "1"), "runs", 1, 1000)
        try:
            each = takes.price(seconds, one("res", "480p"), guide, one("route", "fal"))
        except takes.UserError as exc:
            raise bad(str(exc))
        return {"usd_each": round(each, 4), "usd_total": round(each * int(runs), 4), "rates_date": takes.rates_date(one("route", "fal"))}

    def find_job(self, L: fp.Ledger, job: str) -> tuple[dict, dict] | None:
        found = cut.job_of(L.data, job)
        return found if found[1] else None

    def check(self, name: str, body: dict) -> dict:
        L, base = self.load(name)
        job = need_id(body, "job")
        seconds = as_number(body.get("seconds"), "seconds", 0, 3600, above=True)
        res = body.get("res", "480p")
        if res not in takes.RESOLUTIONS:
            raise bad(f"res must be one of {', '.join(takes.RESOLUTIONS)}")
        found = self.find_job(L, job)
        if found:
            route = job_price_route(found[1])
            if route is None:
                raise bad(f"no rates on file for this take's route ({found[1].get('route')})")
        else:
            route = body.get("route", "fal")
            if route not in takes.RATES:
                raise bad("route must be one of " + ", ".join(takes.RATES))
        args = ["check", str(base), "--uncapped", f"--job={job}", f"--seconds={seconds:g}", f"--res={res}", f"--route={route}"]
        if body.get("guide") is not None:
            args.append(f"--guide={as_number(body['guide'], 'guide', 0, 3600):g}")
        if body.get("cap_usd") is not None:
            args.append(f"--cap-usd={as_number(body['cap_usd'], 'cap_usd', 0, 1e6, above=True):g}")
        assets = body.get("assets") or []
        if not isinstance(assets, list) or len(assets) > 40 or not all(
                isinstance(a, str) and a.strip() and len(a) <= 80 and "," not in a for a in assets):
            raise bad("assets must be a list of names without commas")
        if assets:
            args.append("--assets=" + ",".join(a.strip() for a in assets))
        model = (L.data.get("route") or {}).get("video")
        if isinstance(model, str) and model and takes.model_of(route) == takes.DEFAULT_MODEL:  # the world's own is Seedance's
            args.append(f"--model={model}")
        if found:
            cur = fp.current(fp.slot("job", found[1], "prompt"))
            if cur:
                pf = resolve_inside(base, str(cur.get("path", "")))
                if pf is not None and pf.is_file():
                    args.append(f"--prompt={pf}")
        code, out, err = self.run_tool("takes.py", args)
        lines = [self.scrub(r.rstrip(), name) for r in out.splitlines() if r.strip()]
        if code == 1 and not any(r.startswith("REFUSED") for r in lines):
            # a refusal that is not a REFUSED line: only the tool's own one-line `error: ...`, never raw stderr
            message = refusal(err, out)
            if message is not None and "\n" not in message:
                lines.append("REFUSED: " + self.scrub(message, name))
            else:
                code = 2
        if code > 1 or CRASH.search(out):
            log.error("takes.py check exited %s: %s", code, (err or out).strip()[-800:])
            raise HttpError(500, GENERIC)
        return {"ok": code == 0, "lines": lines}
