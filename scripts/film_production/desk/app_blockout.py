"""The 3D Blockout, a clip read into scenes and shots, and the guide a take is given: a blockout's stretch, or a clip it follows."""
from __future__ import annotations

import json
import math
import re
import secrets
import tempfile
import uuid
from types import SimpleNamespace
from pathlib import Path

import fp  # read only: writes go through fp.py run as a subprocess
import track_runs  # a stretch of a clip, or its depth, skeleton or motion, for a take to follow
from film_production import clip_layout, clip_shots  # a clip of the library read as a 3D scene, or as scenes and shots
import blockout3d  # the 3D canvas beside the desk: its processes, and what they export
from film_production.core import cut, film_format, files as files_
from desk_base import GENERIC, HttpError, Item, MAX_LABEL, PLATFORM, REPLY_ID, TURN_EXTRAS, Turn, bad, check_arg, log, need_id, q, safe_words, thread_state
from fields import CAPTION, TRACK_FIELDS

SCENE_MODES = ("do", "apply", "ask", "review", "revise")  # the turns that have the 3D scene they are asked from
SCENE_WRITES = ("do", "apply")
SCENE_LINE = ("The director asks this from the 3D Blockout page of scene {scene}: its set, its people and its cameras as blocks, where they look at shot {shot} at {time} s "
              "with {selected}. Words such as this, here, now and the camera mean what they look at there. The tool scene3d reads that scene: call it first, without ops, "
              "since they change it by hand too. {may} Figures there are blocks that stand and move as a whole; what a body does, a pose or a gesture, belongs to a take's prompt. "
              "You have seen no picture of it: say what stands where and what the camera frames, as the tool gives it, never how it looks or that it is good.")
SCENE_MAY = {"do": "A change to the set, to where someone stands or goes, or to a camera there is made with its ops, at once: it is no new blockout version, and fp has no part in it. "
                   "All you change in this turn goes back with one Undo. Which shots there are, their order and their lengths are changed with fp, and the scene follows.",
             "apply": "The change you proposed for that scene is made with its ops.",
             "revise": "In this mode it only reads: for a change to that scene, answer with the PROPOSED CHANGE list, in the words the ops would carry out.",
             "": "In this mode it only reads."}
SCENE_READ_ONLY = "This turn only reads the 3D scene. Nothing was changed. The director asks for a change with Do It, or applies one you propose."
SCENE_IN_EXPORT = "The video of this scene is being made, so it takes no changes now. Nothing was changed. Say so to the director."


class Blockouts:
    def blockout3d_scene(self, name: str, body: dict):
        """(ledger, its folder, the scene, what the 3D canvas follows, the shots it leaves out)."""
        sid = need_id(body, "scene")
        L, base = self.load(name)
        sc = next((s for s in L.data["scenes"] if s["id"] == sid), None)
        if sc is None:
            raise HttpError(404, "no such scene")
        return L, base, sc, *blockout3d.facts(L, sc, self.scene_shots(base, sc)[0])

    def blockout3d_open(self, name: str, body: dict) -> dict:
        """The scene's 3D canvas, started where it does not run and in step with the ledger; what its page shows beside it. No canvas: `why`."""
        L, base, sc, now, left = self.blockout3d_scene(name, body)
        out = {"scene": sc["id"], "url": None, "why": None, "left": left, "shots": len(now["shots"]) if now else 0,
               "blockout": self.menu_view(name, base, fp.slot("scene", sc, "blockout")), "watch": self.guide_shown(L, name, base, sc), "takes": self.guide_takes(L, sc),
               "laid": blockout3d.laid(base, sc["id"]), "from_clip": next((x[0] for x in clip_shots.stretch(sc).values()), None)}
        if now is None:
            return {**out, "why": "No shot of this scene has a time yet. Add one here, or give the shots their lengths on Storyboard."}
        try:
            return {**out, "url": self.canvases.open(base, sc["id"], now, self.origins).url}
        except blockout3d.No as exc:
            return {**out, "why": str(exc)}

    def blockout3d_beside(self, name: str, body: dict) -> dict:
        """The blockout in use beside the clip its scene was laid out from: both videos, and each shot's stretch of the one and of the other, in seconds, with its notes. clip: {id, file: a copy of the stretch
        that is seen here, from: where that begins in the clip}; None where none was laid out, or it cannot be shown (`no_clip`). A shot that got none of it has `clip` None."""
        L, base = self.load(name)
        sc = next((s for s in L.data["scenes"] if s["id"] == need_id(body, "scene")), None)
        if sc is None:
            raise HttpError(404, "no such scene")
        cur = fp.current(fp.slot("scene", sc, "blockout"))
        guide = fp.abs_path(L, cur["path"]) if cur else None
        out = {"scene": sc["id"], "v": cur and cur["v"], "video": self.guide_shown(L, name, base, sc), "clip": None, "shots": [], "why": None}
        if cur is None:
            return {**out, "why": "This scene has no blockout yet. Export one in 3D, and it stands here."}
        cut_ = blockout3d.cut_of(guide)
        if cut_ is None:
            return {**out, "why": "This blockout has no cut list beside it, so its shots cannot be told apart. Export it again in 3D."}
        clip, no_clip, at = self.clip_shown(L, name, base, sc, cut_[0])
        shots = {s["id"]: [self.note_view(n) for n in s.get("notes") or [] if n.get("for")] for s in sc["shots"]}
        return {**out, "clip": clip, "no_clip": no_clip, "fps": cut_[0],
                "shots": [{"id": sid, "from": a, "to": b, "clip": at.get(sid) if clip else None, "notes": shots[sid]} for sid, a, b in cut_[1] if sid in shots]}

    @staticmethod
    def clip_of_scene(base: Path, sc: dict) -> tuple[str | None, dict[str, list[float]]]:
        """(the clip a scene was laid out from, or its shots came from; {a shot of the scene: its stretch of that clip, in seconds})."""
        rid, at = blockout3d.stretches(base, sc["id"])
        if own := clip_shots.stretch(sc):  # shots that came from a video: those not laid out from it stand beside their own stretch
            rid = rid if at else next(iter(own.values()))[0]
            at = {**{s: x[1:] for s, x in own.items() if x[0] == rid}, **at}
        return rid, {s["id"]: at[s["id"]] for s in sc["shots"] if s["id"] in at}

    def clip_shown(self, L: fp.Ledger, name: str, base: Path, sc: dict, fps: float) -> tuple[dict | None, str | None, dict]:
        """({id, file: a copy of the scene's stretch of its clip, made once, from: where that begins in the clip}, why there is none to show, clip_of_scene's stretches)."""
        rid, at = self.clip_of_scene(base, sc)
        if not at:
            return None, None, at
        first, last = min(a for a, _ in at.values()), max(b for _, b in at.values())
        try:
            f = blockout3d.copy_of(base, sc["id"], *clip_layout.clip_of(L, rid), first, last, fps)
            return {"id": rid, "file": self.file_obj(name, base, f"{blockout3d.FOLDER}/{sc['id']}/{f.name}"), "from": first}, None, at
        except (blockout3d.No, clip_layout.No) as exc:
            return None, str(exc), at

    def shown_rate(self, L: fp.Ledger, sc: dict) -> float:
        """The rate a scene's clip is copied at: its blockout's, else the film's."""
        cur = fp.current(fp.slot("scene", sc, "blockout"))
        own = blockout3d.cut_of(fp.abs_path(L, cur["path"])) if cur else None
        return own[0] if own else film_format.of_scene(L.data, sc).get("fps") or 24

    def blockout3d_reference(self, name: str, body: dict) -> dict:
        """The reference video of a scene ready to be watched beside a take: {clip: clip_shown's, why: there is none}."""
        L, base = self.load(name)
        sc = next((s for s in L.data["scenes"] if s["id"] == need_id(body, "scene")), None)
        if sc is None:
            raise HttpError(404, "no such scene")
        clip, why, _ = self.clip_shown(L, name, base, sc, self.shown_rate(L, sc))
        return {"clip": clip, "why": None if clip else why or "No clip was laid out in this scene."}

    # ---- a clip as a 3D scene (clip_layout.py)

    def clip_read(self, name: str, rid: str, report: str | None = None, brief: str = "layout", bounds: list | None = None) -> tuple[dict | None, str]:
        """(Gemini's newest reading of a clip as a 3D set that can be used, or the one named: {id, date, read}, why there is none, or none newer). brief: shots, as scenes and shots.
        bounds: only one that was read at these times."""
        said_ = clip_shots.read_report if brief == "shots" else clip_layout.read_report
        rows = [r for r in self.reviews(name, f"library:{rid}")["reports"] if r["brief"] == brief and r["by"] == "gemini" and (report is None or r["id"] == report)]
        why = ""
        for r in reversed(rows):
            if r["stale"]:
                why = why or "The clip's file changed since Gemini read it. Have it read again."
            elif not r["verified"]:
                why = why or "Gemini answered, but nothing in its answer shows that it opened the clip. Have it read again."
            else:
                try:
                    text, _ = self.read_project_text(self.proj_dir(name), r["path"])
                    read = said_(text or "")
                    if bounds is None or read["bounds"] == [round(x, 2) for x in bounds]:
                        return {"id": r["id"], "date": r["date"], "read": read}, why
                except clip_layout.No as exc:
                    why = why or str(exc)
        return None, why

    def blockout3d_clip(self, name: str, body: dict) -> dict:
        """A video of the library made ready to be laid out in a scene: its shots (`cuts`: the director's own times for them), the stills a reader gets, and what Gemini read of it."""
        L, base, sc, now, _ = self.blockout3d_scene(name, body)
        rid = need_id(body, "clip")
        own = {sid: x for sid, x in clip_shots.stretch(sc).items() if x[0] == rid}  # the shots that were made from this video: its stretch of it is known
        cuts = body.get("cuts")
        if body.get("fresh") is True and own:  # as the dialog opens: the shots that have nothing yet
            there = blockout3d.stretches(base, sc["id"])
            todo = [x for sid, x in own.items() if there[0] != rid or sid not in there[1]] or list(own.values())
            cuts = sorted({t for x in todo[:clip_layout.MOST_SHOTS] for t in x[1:]})[:clip_layout.MOST_SHOTS + 1]
        try:
            it = clip_layout.prepared(base, rid, *clip_layout.clip_of(L, rid), cuts)
        except clip_layout.No as exc:
            raise bad(str(exc))
        got, why = self.clip_read(name, rid, bounds=it["bounds"] if own else None)
        read = got and got["read"]
        cams = {c["n"]: c for c in clip_layout.cameras(read, it["aspect"])} if read else {}
        at = f"{clip_layout.FOLDER}/{rid}"
        return {"clip": rid, "length": it["length"], "bounds": it["bounds"], "found": it["found"], "most": clip_layout.MOST_SHOTS, "stills": [[self.file_obj(name, base, f"{at}/{x}") for x in pair] for pair in it["stills"]],
                "shots": [{"id": s["id"], "length": round(s["frames"] / now["fps"], 3)} for s in now["shots"]] if now else [], "cast": [c["name"] for c in now["cast"]] if now else [],
                "onto": {str(n): sid for n, (a, b) in enumerate(zip(it["bounds"], it["bounds"][1:]), 1) for sid, (_, p, q) in own.items() if abs(a - p) < clip_layout.NEAR and abs(b - q) < clip_layout.NEAR},
                "why": why, "read": read and {"id": got["id"], "date": got["date"], "same": read["bounds"] == [round(x, 2) for x in it["bounds"]], "things": sum(map(len, read["places"].values())),
                                              "places": len(read["places"]), "left": read["left"], "figures": [{"id": k, "name": f["name"]} for k, f in read["figures"].items()],
                                              "shots": [{"n": s["n"], "from": read["bounds"][s["n"] - 1], "to": read["bounds"][s["n"]], "words": s["words"], "sure": cams[s["n"]]["sure"], "people": bool(s["figures"]),
                                                         "said": clip_layout.said(cams[s["n"]])} for s in read["shots"]]}}

    # ---- a video as the start of a film (clip_shots.py)

    def film_shots(self, name: str, body: dict) -> dict:
        """A video of the library cut into its shots (`cuts`: the director's own times for them), a row for each as Gemini read it, or empty where it has not."""
        L, base = self.load(name)
        rid = need_id(body, "clip")
        try:
            it = clip_shots.found(base, rid, *clip_layout.clip_of(L, rid), body.get("cuts"))
        except clip_layout.No as exc:
            raise bad(str(exc))
        got, why = self.clip_read(name, rid, brief="shots")
        read, at = got and got["read"], clip_shots.folder_of(base, rid).relative_to(base).as_posix()
        named = lambda key: [{"id": k, **x} for k, x in read[key].items()] if read else []  # noqa: E731
        return {"clip": rid, "length": it["length"], "bounds": it["bounds"], "most": clip_shots.MOST, "over": max(0, len(clip_layout.shots_at(it["found"], it["length"])) - 1 - clip_shots.MOST),
                "why": why, "read": got and {"id": got["id"], "date": got["date"]}, "people": named("people"), "places": named("places"), "joined": clip_shots.joined(it, read),
                "shots": [{**row, "still": self.file_obj(name, base, f"{at}/{x}")} for row, x in zip(clip_shots.table(it, read), it["stills"])]}

    def film_from_clip(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """What the director left in that list becomes scenes and shots of the film, in one save."""
        tmp = base / f".desk-{uuid.uuid4().hex}.tmp"
        try:
            files_.new(tmp, files_.as_json(v["plan"]))
            return self.run_checked(name, "fp.py", ["from-clip", str(base), v["fid"], str(tmp)])
        except OSError:
            log.exception("could not write the list of shots")
            raise HttpError(500, GENERIC)
        finally:
            tmp.unlink(missing_ok=True)

    def blockout3d_layout(self, name: str, body: dict) -> dict:
        """What Gemini read of a clip put into the 3D scene. onto: {a shot of the clip, by its number: the scene's shot that gets it}; who: {a figure: the cast member it stands for, or ""}."""
        sid, rid, report, onto, who = need_id(body, "scene"), need_id(body, "clip"), body.get("report"), body.get("onto"), body.get("who") or {}
        if not isinstance(report, str) or not isinstance(onto, dict) or not isinstance(who, dict) or not all(re.fullmatch(r"\d{1,2}", k) and isinstance(v, str) for k, v in onto.items()) \
                or not all(isinstance(v, str) for v in who.values()):
            raise bad("report, onto and who say what goes where")
        got, why = self.clip_read(name, rid, report)
        if got is None:
            raise bad(why or "This reading of the clip is not there any more. Have it read again.")
        try:
            canvas = self.scene_canvas(name, sid)
            if canvas.making.locked():
                raise HttpError(409, "The video of this scene is being made. Lay the clip out when that is done.")
            base = self.proj_dir(name)
            it = clip_layout.kept(base, rid)
            if it is None:
                raise bad("The clip's stills are gone. Choose the clip again.")
            made = blockout3d.lay(canvas, base, sid, rid, got["read"], it["aspect"], {int(k): v for k, v in onto.items() if v}, who)
        except blockout3d.No as exc:
            raise bad(str(exc))
        return {"ok": True, "laid": blockout3d.laid(base, sid), "same": made["same"], "beside": made["beside"], "cameras": [{k: c[k] for k in ("n", "shot", "sure", "said")} for c in made["cameras"]]}

    def scene3d_clip(self, it: SimpleNamespace, body: dict) -> str:
        """The scene tool on a clip: what there is to read of it, or, with a reading, the scene as that lays it out."""
        rid, answer, into = str(body["clip"]), body.get("reading"), body.get("into")
        canvas = self.scene_canvas(it.name, it.scene)
        if canvas.making.locked():
            raise blockout3d.No(SCENE_IN_EXPORT)
        L, base = self.load(it.name)
        f, sha1 = clip_layout.clip_of(L, rid)
        ready = clip_layout.prepared(base, rid, f, sha1)
        if answer is None:
            it.asked[rid] = (ready["bounds"], ready["moments"], sha1)
            at = {x: f"{clip_layout.FOLDER}/{rid}/{x}" for pair in ready["stills"] for x in pair}  # a turn works in the world's folder
            return "\n".join([*clip_layout.asks(ready, at, [c["name"] for c in canvas.told["cast"]]), "", f"Open every one of those pictures first. Then call this tool with clip {json.dumps(rid)} and that object as reading. "
                              f"The shots of the scene are {', '.join(s['id'] for s in canvas.told['shots'])}; shot 1 of the clip goes to the first of them and so on, unless you give into, such as {{\"1\": \"{canvas.told['shots'][-1]['id']}\"}}."])
        bounds, moments, of = it.asked.get(rid) or (None, None, None)
        if of != sha1:
            raise blockout3d.No("Call this tool with clip alone first, and read the stills it names: they are cut anew when the director gives other times.")
        read = clip_layout.reading(answer, bounds, moments)
        given = {int(k): v for k, v in into.items() if re.fullmatch(r"\d{1,2}", str(k)) and isinstance(v, str)} if isinstance(into, dict) and into else clip_layout.by_order(read, canvas.told)
        made = blockout3d.lay(canvas, base, it.scene, rid, read, ready["aspect"], given, {}, it.reply)
        sure = [f"Shot {c['n']} of the clip, in {c['shot']}: {c['said']}" for c in made["cameras"]]
        return "\n".join([*sure, *(f"Left out: {x}." for x in read["left"][:12]), "Tell the director how closely each shot matches, in these words.", "", made["text"]])

    # ---- the 3D scene in a conversation

    def scene_given(self, name: str, item: Item, mode: str, focus: dict, turn: Turn) -> SimpleNamespace | None:
        """The 3D scene a message is asked from, or, where a proposed change is applied, the one it was proposed in: what the turn's scene tool is
        given (fp_mcp.py scene3d), and what the director looks at there."""
        if name == PLATFORM or mode not in SCENE_MODES:
            return None
        given = focus.get("blockout3d") if focus.get("view") == "blockout" and isinstance(focus.get("blockout3d"), dict) else {}
        sid = given.get("scene")
        if mode == "apply":
            last = (self.read_thread(name, item.key, keep=1) or thread_state([])).last_turn or {}
            was = last.get("scene3d") if TURN_EXTRAS["scene3d"](last.get("scene3d")) else {}
            if was.get("scene") != sid:
                sid, given = was.get("scene"), {}
        if not isinstance(sid, str) or not any(s["id"] == sid for s in self.load(name)[0].data["scenes"]):
            return None
        words = lambda k: given[k][:MAX_LABEL] if isinstance(given.get(k), str) else ""  # noqa: E731
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)  # noqa: E731
        cam = given.get("camera") if isinstance(given.get("camera"), dict) else {}
        seen = ({k: cam[k] for k in ("position", "target", "fov")} if number(cam.get("fov")) and 1 < cam["fov"] < 170 and all(
            isinstance(cam.get(k), list) and len(cam[k]) == 3 and all(map(number, cam[k])) for k in ("position", "target")) else None)
        looking = {"shot": words("shot"), "time": given["time"] if number(given.get("time")) else 0, "view": words("view"), "selected": words("selected"),
                   "dirty": given.get("dirty") is True, "camera": seen} if given else None
        key = secrets.token_hex(24)
        it = SimpleNamespace(name=name, scene=sid, reply=uuid.uuid4().hex, writes=mode in SCENE_WRITES, looking=looking, asked={},
                             tool={"url": f"http://127.0.0.1:{self.port}/api/turn/scene3d", "key": key},
                             line=safe_words(SCENE_LINE.format(scene=q(sid), shot=q(words("shot_name") or "the first"), time=round(looking["time"], 2) if looking else 0,
                                                               selected=f"{q(words('selected_name'))} selected" if words("selected_name") else "nothing selected",
                                                               may=SCENE_MAY.get(mode, SCENE_MAY[""])), 2400))
        self.scene_turns[key] = it
        return it

    def scene3d_call(self, key: str, body: dict, bare: bool = False) -> dict:
        """The scene tool of a turn: {text, failed}. bare: without the changes there are. Only a turn that runs has a key here, and it stands for one scene."""
        it = self.scene_turns.get(key)
        if it is None:
            raise HttpError(403, "no turn has that key")
        ops = body.get("ops")
        if (ops is not None or body.get("clip") is not None) and not it.writes:
            return {"text": SCENE_READ_ONLY, "failed": True}
        try:
            if body.get("clip") is not None:
                return {"text": self.scrub(self.scene3d_clip(it, body), it.name), "failed": False}
            canvas = self.scene_canvas(it.name, it.scene)
            if ops is not None and canvas.making.locked():
                return {"text": SCENE_IN_EXPORT, "failed": True}
            got = canvas.ask("/api/barsheet/reply", {"id": it.reply, "ops": ops, "looking": it.looking, "shots": body.get("shots")}, 60)
        except (blockout3d.No, clip_layout.No) as exc:
            return {"text": str(exc), "failed": True}
        if got.get("ok"):
            how = "" if bare or not got.get("how") else got["how"] + "\n\n"
            return {"text": how + self.scrub(got["text"], it.name), "failed": False}
        return {"text": f"Nothing was changed. {got.get('why') or 'The desk log has the reason.'}", "failed": True}

    def scene_canvas(self, name: str, sid: str) -> blockout3d.Canvas:
        """The scene's canvas, in step with the ledger. blockout3d.No: it cannot be had."""
        _, base, sc, now, _ = self.blockout3d_scene(name, {"scene": sid})
        if now is None:
            raise blockout3d.No("No shot of this scene has a time yet, so there is no 3D scene.")
        return self.canvases.open(base, sc["id"], now, self.origins)

    def scene3d_said(self, name: str, kept: dict) -> dict | None:
        """What a reply changed in a 3D scene, as the page shows it."""
        return blockout3d.replied(self.proj_dir(name), kept["scene"], kept["reply"])

    def blockout3d_undo(self, name: str, body: dict) -> dict:
        """Everything one reply changed in a 3D scene goes back, whatever was done since."""
        reply = body.get("reply")
        if not isinstance(reply, str) or not REPLY_ID.fullmatch(reply):
            raise bad("reply must name a reply")
        sid = need_id(body, "scene")
        try:
            canvas = self.scene_canvas(name, sid)
            if canvas.making.locked():
                raise HttpError(409, "The video of this scene is being made. Undo it when that is done.")
            got = canvas.ask("/api/barsheet/undo", {"id": reply}, 60)
        except blockout3d.No as exc:
            raise bad(str(exc))
        if not got.get("ok"):
            raise HttpError(409, got.get("why") or GENERIC)
        return {"ok": True, "also": got["also"], "scene3d": self.scene3d_said(name, {"scene": sid, "reply": reply})}

    @staticmethod
    def guide_in_use(L: fp.Ledger, sc: dict) -> tuple[str | None, list[str]]:
        """(the version of the scene's blockout in use, None without one; the shots of its cut list)."""
        cur = fp.current(fp.slot("scene", sc, "blockout"))
        guide = fp.abs_path(L, cur["path"]) if cur else None
        return cur and cur["v"], blockout3d.listed(guide) if guide and guide.is_file() else []

    def guide_takes(self, L: fp.Ledger, sc: dict) -> list[dict]:
        """The scene's takes, against the blockout in use: which of them has its clip from it, and why one cannot. anew: only because it is begun, so that
        a new take can be made from it."""
        v, listed = self.guide_in_use(L, sc)
        return [{"id": jb["id"], "has": (jb.get("clip") or {}).get("blockout"), "why": blockout3d.why_not_on(jb, listed),
                 "anew": blockout3d.begun(jb) and not blockout3d.why_not_in(jb, listed)} for jb in cut.stands_on(L.data, sc)] if v else []

    @staticmethod
    def take_anew(jb: dict, v: str | None, listed: list[str]) -> dict:
        """{v: the blockout in use, why: why no new take with its clip of that can be made from this one, "" when it can}."""
        return {"v": v, "why": "This scene has no blockout yet." if v is None else blockout3d.why_not_in(jb, listed) or (
            "" if blockout3d.begun(jb) else "It has no prompt and no versions yet: Attach to a Take, on 3D Blockout, gives it the clip.")}

    def blockout3d_export(self, name: str, body: dict) -> dict:
        """The scene as it stands in the 3D canvas becomes its next blockout version. boxes: the 3D models drawn as plain boxes, by name."""
        L, base, sc, now, _ = self.blockout3d_scene(name, body)
        if now is None:
            raise bad("No shot of this scene has a time yet.")
        guide = None
        try:
            it = self.canvases.open(base, sc["id"], now, self.origins)
            guide, boxes = blockout3d.export(it, base / "blockout" / sc["id"], fp.next_vnum(fp.slot("scene", sc, "blockout")))
            if {**(self.blockout3d_scene(name, body)[3] or {}), "models": now["models"]} != now:  # a model that joined the library meanwhile is not in it
                raise blockout3d.No("The scene's shots were changed while its video was being made. Press again.")
            with self.project_lock(name):
                out, err = self.run_checked(name, "fp.py", ["art", str(base), sc["id"], "blockout", "add", str(guide), "--note", "Made in 3D"])
                guide = None  # the ledger has it: its files stay, whatever comes
                L, base = self.load(name)
        except BaseException as exc:
            if guide:
                blockout3d.drop(guide)
            if isinstance(exc, blockout3d.No):
                raise bad(str(exc))
            raise
        sc = fp.find_scene(L.data, sc["id"])
        return {"ok": True, "lines": self.tool_lines(name, out, err), "rev": self.rev(name), "undo": fp.history(L.data)[0]["n"], "blockout": self.menu_view(name, base, fp.slot("scene", sc, "blockout")),
                "watch": self.guide_shown(L, name, base, sc), "takes": self.guide_takes(L, sc), "boxes": boxes}

    def guide_shown(self, L: fp.Ledger, name: str, base: Path, sc: dict) -> dict | None:
        """What is watched of the blockout in use: the copy with the song and the shots' names, else the guide itself."""
        cur = fp.current(fp.slot("scene", sc, "blockout"))
        guide = fp.abs_path(L, cur["path"]) if cur else None
        return self.file_obj(name, base, str(blockout3d.beside(guide, "labeled") or guide)) if guide else None

    def layouts_of(self, L: fp.Ledger, name: str, base: Path, sc: dict) -> list[dict]:
        """The scene's reference video, pre-vis and blockout in use as videos a take is watched beside: [{kind, v, file, fps, shots: [{id, from, to}] in seconds, by}]. by: "own", the times are the
        video's own; "storyboard": it has none beside it, so they are the storyboard's as they stand now. The reference is the clip itself, with `scene`: what is played is blockout3d_reference's copy of it."""
        ids = {cut.short_id(sc, s["id"]): s["id"] for s in sc["shots"]}  # a pre-vis names its shots without their scene
        planned = [(s["id"], *s["range_s"]) for s in sc["shots"] if s.get("range_s")]
        out = []
        if anim := self.animatic_of(name, base, sc):
            out.append(("previs", anim["v"], anim["file"], blockout3d.previs_cut(self.version_folder(base, fp.current(fp.slot("scene", sc, "previs"))))))
        if cur := fp.current(fp.slot("scene", sc, "blockout")):
            out.append(("blockout", cur["v"], self.guide_shown(L, name, base, sc), blockout3d.cut_of(fp.abs_path(L, cur["path"]))))
        rid, at = self.clip_of_scene(base, sc)
        entry = next((e for e in fp.library_of(L.data) if at and e.get("id") == rid), None)
        clip = self.file_obj(name, base, fp.shelf.path(entry)) if entry else None
        reference = [{"kind": "reference", "v": None, "clip": rid, "scene": sc["id"], "file": clip, "fps": self.shown_rate(L, sc), "by": "own",
                      "shots": [{"id": s, "from": a, "to": b} for s, (a, b) in at.items()]}] if clip and clip["exists"] and clip["kind"] == "video" else []
        return reference + [{"kind": kind, "v": v, "file": f, "fps": own[0] if own else film_format.of_scene(L.data, sc).get("fps") or 24, "by": "own" if own else "storyboard",
                 "shots": [{"id": ids[k], "from": a, "to": b} for s, a, b in (own[1] if own else planned) if (k := cut.short_id(sc, s)) in ids]}
                for kind, v, f, own in out if f and f["exists"] and f["kind"] == "video"]

    def followed(self, name: str, base: Path, follows: dict | None) -> dict | None:
        """The clip a take follows, as one of layouts_of: the stretch itself also where the take was given its depth, skeleton or motion. It plays from the take's start (`whole`)."""
        track = follows and follows["track"]
        path = follows and follows["path"]
        if track and track["kind"] != "raw":
            a, n = (round(float(track[k]) * 1000) for k in ("start", "seconds"))
            path = next((f"{track_runs.FOLDER}/{f.name}" for f in (base / track_runs.FOLDER).glob(f"{track['of']}_*_{a}_{n}_raw.mp4")), None)
        f = path and self.file_obj(name, base, path)
        return {"kind": "reference", "v": None, "clip": track["of"] if track else follows["ref"], "file": f, "fps": track_runs.FPS, "by": "own", "shots": [], "whole": True} \
            if f and f["exists"] and f["kind"] == "video" else None

    @staticmethod
    def take_and_guide(L: fp.Ledger, v: dict) -> tuple[dict, dict, dict]:
        """(the scene, the take, the scene's blockout in use) that a press names."""
        sc = fp.find_scene(L.data, v["scene"])
        job = next((jb for jb in sc["jobs"] if jb["id"] == v["id"]), None)
        cur = fp.current(fp.slot("scene", sc, "blockout"))
        if job is None or cur is None:
            raise bad("no such take in this scene" if job is None else "This scene has no blockout yet.")
        return sc, job, cur

    def new_take_from(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """A take once more, with the stretch its shots are of the blockout in use as its guide clip. One save: the clip is cut outside the world, and
        goes into the new take's folder with it."""
        sc, job, cur = self.take_and_guide(L, v)
        guide = fp.abs_path(L, cur["path"])
        with tempfile.TemporaryDirectory(prefix="barsheet-3d-") as tmp:
            try:
                clip = blockout3d.stretch(guide, job, Path(tmp) / guide.stem)
            except blockout3d.No as exc:
                raise bad(str(exc))
            return self.run_checked(name, "fp.py", ["job", str(base), sc["id"], "copy", job["id"], "--clip", str(clip), "--blockout", cur["v"]])

    def guide_to_take(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """A take's guide clip: the stretch its shots are of the blockout in use."""
        sc, job, cur = self.take_and_guide(L, v)
        try:
            clip = blockout3d.clip(fp.abs_path(L, cur["path"]), job, base / "jobs" / job["id"])
        except blockout3d.No as exc:
            raise bad(str(exc))
        return self.run_checked(name, "fp.py", ["job", str(base), sc["id"], "add", job["id"], "--clip", str(clip), "--blockout", cur["v"]])

    def stretch_of(self, L: fp.Ledger, v: dict) -> tuple[track_runs.Stretch, float]:
        """(the stretch of a clip that a press names, the clip's length)."""
        try:
            clip, sha1 = clip_layout.clip_of(L, v["clip"])
        except clip_layout.No as exc:
            raise bad(str(exc))
        length = track_runs.length_of(clip, sha1)
        a, n = float(v["start"]), float(v["seconds"])
        if length and a + n > length + 0.1:
            raise bad(f"The clip is {length:.1f} s long, so {n:g} s from {a:g} s on are not in it.")
        cap = str(v.get("caption") or "").strip()
        if cap and not ((m := CAPTION.fullmatch(cap)) and int(m[1]) < int(m[2])):
            raise bad("Where the caption stands is two numbers, the smaller one first, like 8-16.")
        return track_runs.Stretch(v["clip"], clip, sha1, a, n, v["kind"], tuple(int(x) / 100 for x in m.groups()) if cap else None), length

    def track(self, name: str, body: dict) -> dict:
        """A stretch of a clip as a take could follow it: how it stands, or {act: make | stop}. {can: {kind: why it cannot be made, or null}, length: the clip's, state, share, why,
        file, raw: the stretch itself, busy}."""
        L, base = self.load(name)
        v = {a.key: check_arg(a, body[a.key]) for a in TRACK_FIELDS if body.get(a.key) not in (None, "")}
        if lost := [a.key for a in TRACK_FIELDS if a.required and a.key not in v]:
            raise bad(f"{lost[0]} is required")
        s, length = self.stretch_of(L, v)
        try:
            if body.get("act") == "make":
                self.tracks.make(base, s)
            elif body.get("act") == "stop":
                self.tracks.stop()
        except track_runs.No as exc:
            raise bad(str(exc))
        out = self.tracks.view(base, s)
        return {**out, "can": {k: track_runs.why_not(k) for k in track_runs.KINDS}, "length": length, "file": out["path"] and self.file_obj(name, base, out["path"]),
                "raw": out["raw"] and self.file_obj(name, base, out["raw"])}

    def track_to_take(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """A take follows a stretch of a clip that was made ready and watched."""
        s, _ = self.stretch_of(L, v)
        ready = self.tracks.view(base, s)["path"]
        if not ready:
            raise bad("It is not made yet.")
        return self.run_checked(name, "fp.py", ["job", str(base), v["scene"], "track", v["id"], str(base / ready), "--track", s.kind, "--of", s.rid, f"--start={s.start}", f"--duration={s.seconds}",
                                                *([f"--who={v['who']}"] if v.get("who") else [])])
