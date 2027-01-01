"""What the director's presses write, each by one command of fp.py: worlds, backups, exports, notes, sounds, the fields of every form, texts."""
from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fp  # read only: writes go through fp.py run as a subprocess
import run_times
import runs_base
import edit_list  # pure
import film_file
import assumed  # pure
from film_production import cut_reel, spoken
import review_run  # its reading of a file's length and sound only
from film_production.core import rows as beat_rows
from film_production.core import cut, files as files_, film_format
from desk_base import (
    AUDIO_EXT, Arg, GENERIC, HttpError, IMAGE_EXT, MAX_FREE_TEXT, PROJECT_TEXT, TURN_RUNNING, VERSION_RE, as_number, asides, bad, beats_check, check_arg,
    clean_filename, clean_name, compare_rows, is_hidden_part, last_line, log, need_id, need_text, opt_t, positive_number, posix, resolve_inside, stamp)
from fields import FIELD_OPS, Op

KIND_RE = re.compile(r"[a-z_]{1,24}")
ASPECT_RE = re.compile(r"\d{1,3}:\d{1,3}")
MAX_WORDS_CHANGED = 8000  # characters of what a save changed in a text that a review is told
MAX_CHANGES = 50         # changes kept per project, in memory, for the review after a save


def text_path(kind: str, owner: str, n: int, film: bool = False) -> str:
    """Where version n of a text kind is written (fp.words_path); a story or script typed with its film scope goes in
    story/<film id>/."""
    return fp.words_path(kind, n, owner if film or kind not in PROJECT_TEXT else None)


def words_changed(before: str, after: str) -> str:
    """The lines a save changed in a text, as a diff without its headers, cut at MAX_WORDS_CHANGED; "" when none did."""
    if not before or before == after:
        return ""
    rows = [x for x in difflib.unified_diff(before.splitlines(), after.splitlines(), n=1, lineterm="") if x[:3] not in ("---", "+++")]
    text = "\n".join(rows)
    return text if len(text) <= MAX_WORDS_CHANGED else text[:MAX_WORDS_CHANGED] + "\n(cut here)"


class Writes:
    # ---- writes

    def create_project(self, body: dict) -> dict:
        name = body.get("name")
        if not isinstance(name, str) or len(name) > 80 or not fp.ID_RE.fullmatch(name):
            raise bad("name must be 1 to 80 letters, digits, _ . or - and start with a letter or digit")
        name = clean_filename(name)
        title = need_text(body, "title", 200).strip()
        aspect = body.get("aspect") or "16:9"
        if not isinstance(aspect, str) or not ASPECT_RE.fullmatch(aspect):
            raise bad("aspect must look like 16:9")
        args = ["init", str(self.root / name), f"--title={title}", f"--aspect={aspect}"]
        if body.get("fps") not in (None, ""):
            fps = as_number(body["fps"], "fps", 1, 240)
            if not float(fps).is_integer():
                raise bad("fps must be a whole number")
            args.append(f"--fps={int(fps)}")
        if body.get("length") not in (None, ""):
            args.append(f"--length={as_number(body['length'], 'length', 0, 36000, above=True):g}")
        with self.guard:
            if (self.root / name).exists():
                raise bad(f"a folder named {name} already exists")
        self.write(name, "fp.py", args)
        return {"ok": True, "name": name}

    # ---- backups: a world as one archive, and what was kept before each removal

    def all_backups(self) -> dict:
        place = fp.backups.place(self.root)
        return {"folder": place.name, "archives": self.with_time(fp.backups.archives(place))}

    def with_time(self, archives: list[dict]) -> list[dict]:
        """Each archive with `time`: what opening one took before."""
        return [{**a, "time": self.paid.time_said("open", runs_base.size_text(a["bytes"]), "desk")} for a in archives]

    def timed(self, kind: str, world: Path, bytes_: int, seconds: float) -> None:
        run_times.add(world, kind, "desk", uuid.uuid4().hex, runs_base.size_text(bytes_), seconds)

    def archive_leaves(self, name: str):
        try:
            return fp.archive_leaves(self.load(name)[0])
        except HttpError:  # a ledger that does not read names no file
            return fp.archive_leaves(None)

    def world_backups(self, name: str, measure: bool) -> dict:
        """`measure` walks the world's whole folder: the page asks for it once, when it is opened."""
        world = self.proj_dir(name)
        place = fp.backups.place(self.root)
        with self.guard:
            saving = name in self.archiving
        try:
            data = self.load(name)[0].data
        except HttpError:  # the copies are most wanted when the ledger cannot be read: nothing is emptied then
            data = None
        days = fp.bin_days(data) if data else None  # nothing is emptied by looking: the world's next save does, and says so
        archives, removed = fp.backups.archives(place, name), fp.backups.kept(world)
        saves = {(s["n"], s["date"]): s for s in (fp.history(data) if data else ())}
        for r in removed:
            save = saves.get((r["n"], r["at"]))
            when = (fp.backups.goes(r["id"], days, data.get("bin_since"))
                    if days and r["id"] != fp.sessions.needed(data) else None)
            r.update(said=[self.scrub(fp.desk_event(x), name) for x in r["said"]], goes=when.isoformat(timespec="seconds") if when else None,
                     change=save["n"] if save else None, undone=bool(save and save["reverted_by"]))
        edits = [r for r in removed if r["edit"]]
        now = fp.backups.measure(world, self.archive_leaves(name)) if measure else None
        if now:
            now["time"] = self.paid.time_said("archive", runs_base.size_text(now["bytes"]), "desk")
        return {"folder": f"{place.name}/{name}", "saving": saving, "archives": self.with_time(archives),
                "removed": [r for r in removed if not r["edit"]], "days": days,
                "edits": {"count": len(edits), "bytes": sum(r["bytes"] for r in edits)},
                "bytes": sum(x["bytes"] for x in (*archives, *removed)), "now": now}

    def archive(self, name: str, body: dict) -> dict:
        """Save the world as one archive. No project lock: a long copy must not hold up the world's other saves."""
        world = self.proj_dir(name)
        with self.guard:
            if name in self.archiving:
                raise HttpError(409, fp.ARCHIVING)
            if name in self.runs:  # no turn starts in the world from here on (start_claude)
                raise HttpError(409, TURN_RUNNING)
            self.archiving.add(name)
        try:
            self.paid.busy(name)  # a run that ended while no desk looked is finished first
            size, began = fp.backups.measure(world, self.archive_leaves(name))["bytes"], time.monotonic()
            out, err = self.run_checked(name, "fp.py", ["archive", str(world)])
            self.timed("archive", world, size, time.monotonic() - began)
        finally:
            with self.guard:
                self.archiving.discard(name)
        return {"ok": True, "lines": self.tool_lines(name, out, err)}

    def open_archive(self, body: dict) -> dict:
        """An archive of the list as a new world, never over a folder that is there (fp open-archive)."""
        name, file = body.get("name"), body.get("file")
        if not isinstance(name, str) or len(name) > 80 or not fp.ID_RE.fullmatch(name):
            raise bad("name must be 1 to 80 letters, digits, _ . or - and start with a letter or digit")
        name = clean_filename(name)
        place = fp.backups.place(self.root)
        size = next((a["bytes"] for a in fp.backups.archives(place) if a["file"] == file), None)
        if not isinstance(file, str) or size is None:
            raise HttpError(404, "There is no such archive.")
        began = time.monotonic()
        out, err = self.run_checked(name, "fp.py", ["open-archive", str(self.root / name), str(place / file)])
        self.timed("open", self.root / name, size, time.monotonic() - began)
        return {"ok": True, "name": name, "lines": self.tool_lines(name, out, err)}

    def takes_off_the_cut(self, name: str, base: Path, data: dict, sc: dict, pieces: list[dict]) -> list[str]:
        """The scene's approved takes that its cut (timeline's) does not hold, each with the reason."""
        on = {(x["job"], x["take"]["n"]) for x in pieces if self.plays(x)}
        laid = {x["job"] for x in pieces}
        out = []
        for jb in sc["jobs"]:
            for t in cut.all_picked(data, sc, jb):
                if (jb["id"], t.get("n")) in on:
                    continue
                f = self.file_obj(name, base, t.get("path"))
                if not f or not f["exists"]:
                    why = "its file is not there"
                elif f["kind"] != "video":
                    why = "its file is not a video"
                elif (why := cut.off_the_cut(data, sc, jb, t, laid)) is None:
                    continue
                out.append(f"{sc['id']}: version {t.get('n')} of {jb['id']}: {why}.")
        return out

    def edit_list(self, name: str, fid) -> dict:
        """The film's cut as an edit list: the approved takes and the sounds its Cut page shows, scene after scene."""
        L, base = self.load(name)
        film = self.film_of(L, name, fid)
        if film is None:
            raise bad("film is required")
        scenes, off = [], []
        for sc in fp.film_scenes(L.data, film):
            t = self.timeline(name, sc["id"], film["id"], (L, base))
            off += self.takes_off_the_cut(name, base, L.data, sc, t["cut"])
            full = lambda f: posix(fp.abs_path(L, f["path"]).resolve()) if f and f["exists"] else None
            apart = {i for x in t["heard"] for i in x["of"]}
            takes_ = [{"job": x["job"], "n": x["take"]["n"], "apart": i in apart, **{k: x[k] for k in ("start_s", "end_s", "in_s")},
                       "shots": [cut.short_id(sc, s) for s in x["shots"]], "file": full(x["take"]["file"])}
                      for i, x in enumerate(t["cut"]) if self.plays(x)]
            own = [{"id": f"{x['job']}/{x['n']}", "label": f"the own sound of version {x['n']} of {x['job']}", "at_s": x["start_s"], "in_s": x["in_s"], "end_s": x["end_s"],
                    **{k: x[k] for k in cut.mix.OWN}, "swells": x["swells"], "own": True, "file": full(x["file"])} for x in t["heard"]]
            scenes.append({"id": sc["id"], "length_s": t["length_s"] if t["shots"] or t["jobs"] else 0,
                           "takes": takes_,
                           "sounds": [*own, *({**{k: x[k] for k in ("id", "label", "at_s", "in_s", *cut.mix.KEYS)},
                                               "file": full(x["file"])} for x in t["audio"]),
                                      *({**cut.mix.of(x), **{k: x[k] for k in ("id", "at_s", "in_s")}, "end_s": x["at_s"] + x["len_s"], "label": f"{x['who'] or 'Somebody'}: {x['text']}", "file": full(x["sound"])}
                                        for x in t["lines"] if x["sound"] and not x["heard_in"])]})
        if not any(s["takes"] for s in scenes):
            if off:
                raise HttpError(400, "None of this film's final versions is on its cut, so there is no cut to export.", off)
            raise bad("No version of this film is in the cut yet, so there is nothing to export. Put versions in the cut on Shoot first.")
        rows = [x for s in scenes for x in (*s["takes"], *s["sounds"])]
        files = list(dict.fromkeys(x["file"] for x in rows if x["file"]))
        found = os.environ.get("FILM_FFPROBE") or shutil.which("ffprobe")
        tool = review_run.tool_cmd(found) if found else None
        with ThreadPoolExecutor(8) as pool:
            facts = dict(zip(files, pool.map(lambda f: review_run.probe(tool, Path(f)) or {}, files)))
        for x in rows:
            x["dur_s"], x["sound"] = facts.get(x["file"], {}).get("duration"), facts.get(x["file"], {}).get("sound") and not x.get("apart")
        for s in scenes:  # a silent take has no sound to lay apart
            s["sounds"] = [x for x in s["sounds"] if not x.get("own") or x["sound"]]
        titles = dict.fromkeys((str(L.data.get("title") or name), str(film.get("title") or film["id"])))  # often the same
        out = edit_list.build(": ".join(titles),
                              positive_number(film_format.of(L.data, film)["fps"]) or 24, scenes)
        out["left_out"] = off + out["left_out"]
        if not tool:
            out["left_out"].insert(0, "The lengths and the versions' own sound could not be read: ffprobe is not on this PC.")
        return {"name": f"{name}_{film['id']}.edl", **out}

    @staticmethod
    def pictures_of(p: dict) -> list[dict]:
        """The pictures of a shot (story_scene's `pictures`), the one that shows it first: its own, then what the scene has of it. A rough still
        only holds the place of a picture, so it comes after every other."""
        board = p["board"] or {}
        own, rest = [board.get("file")], [p["still"], p["plate"], *(p["previs"] or [])]
        return [f for f in (rest + own if board.get("rough") else own + rest) if f]

    def film_file(self, name: str, fid, act: str = "", preview: bool = False, captions: bool = False) -> dict:
        """The film as one video file, or its quick preview: how it stands; act: "make" begins to make it (captions: with the lines written in it), "stop" ends that. A file has its
        address in `file`."""
        L, base = self.load(name)
        film = self.film_of(L, name, fid)
        if film is None:
            raise bad("film is required")

        def shown(sc: dict, shots: list[dict], older: list[dict]) -> dict:
            story = self.story_scene(L, name, base, sc)
            return {s["id"]: [f["path"] for f in self.pictures_of(s["pictures"])] for s in (*story["history"], *story["shots"])}
        also = shown if preview else None
        if act == "make":
            try:
                self.film_files.make(L, film, also, captions)
            except film_file.NoFilm as exc:
                raise bad(str(exc))
        elif act == "stop":
            self.film_files.give_up(L, film, preview)
        out = self.film_files.view(L, film, also)
        title = re.sub(r"[^\w .-]+", "", str(film.get("title") or film["id"])).strip(" .") or film["id"]
        return {**out, "file": self.file_obj(name, base, out["path"]) if out["path"] else None, "name": f"{title}.mp4"}

    def cut_times(self, name: str, fid) -> dict:
        """Each shot's planned time against what Gemini's newest watch of the whole cut saw (the list kept beside its report)."""
        L, base = self.load(name)
        film = self.film_of(L, name, fid)
        if film is None:
            raise bad("film is required")
        reel = cut_reel.layout(L, film)
        report, kept = None, None
        for r in reversed(self.reviews(name, fp.FILM_SCOPE + film["id"])["reports"]):
            of = next(x.get("of") for x in L.data["reports"] if x.get("id") == r["id"])
            try:
                got = json.loads(self.read_project_text(base, of)[0] or "") if str(of).endswith(cut_reel.LIST_SUFFIX) else None
            except (ValueError, RecursionError):
                got = None
            if r["by"] == "gemini" and not r["stale"] and isinstance(got, dict) and isinstance(got.get("shots"), list):
                kept = got
                report = {"id": r["id"], "date": r["date"], "verified": r["verified"], "changed": got.get("mark") != cut_reel.mark(reel)}
                break
        scenes, at = [], 0.0
        for sc in fp.film_scenes(L.data, film):
            length = reel["scene_s"][sc["id"]]
            scenes.append({"id": sc["id"], "name": sc.get("name"), "at_s": round(at, 3), "length_s": length})
            at += length
        return {"film": film["id"], "length_s": reel["length_s"], "takes": len({(t["job"], t["n"]) for t in reel["laid"]}),
                "scenes": scenes, "shots": cut_reel.table(reel, kept), "left_out": reel["left_out"], "report": report}

    def review(self, name: str, body: dict) -> dict:
        d = self.proj_dir(name)
        scope, kind, v = self.need_scope(name, body), body.get("kind"), body.get("v")
        if not isinstance(kind, str) or not KIND_RE.fullmatch(kind):
            raise bad("kind is not a version kind")
        if isinstance(v, int) and not isinstance(v, bool):
            v = str(v)
        if not isinstance(v, str) or not VERSION_RE.fullmatch(v):
            raise bad("v must be a version like v2")
        if body.get("act") not in ("keep", "unkeep", "use"):
            raise bad("act must be keep, unkeep or use")
        args = ["review", str(d.resolve()), scope, kind, v, body["act"]]
        note = need_text(body, "note", MAX_FREE_TEXT, required=False)
        if note:
            args.append(f"--note={note}")
        if opt_t(body):
            args.append(opt_t(body))
        with self.project_lock(name):
            out, _ = self.run_checked(name, "fp.py", args)
        return {"ok": True, "line": last_line(out), "notices": [self.scrub(x, name) for x in asides(out, "notice:")]}

    def media_arg(self, base: Path, value, what: str, exts: dict) -> str:
        if not isinstance(value, str) or not value.strip():
            raise bad(f"{what} is required")
        res = resolve_inside(base, value.strip())
        if (res is None or not res.is_file() or res.suffix.lower() not in exts
                or any(is_hidden_part(s) for s in res.relative_to(base).parts)):
            raise bad(f"{what} must be a file of this project ({', '.join(exts)})")
        return str(res)

    @staticmethod
    def claim(base: Path, picked: str, moves: list, target: str = "refs") -> str:
        """A file put to use leaves the inbox: it moves into the project's refs/, boards/ or audio/ folder (made when
        it is missing, never over another file: a name that is taken gets the next number), so the inbox only ever holds what has no role yet. The move is
        recorded so a refusal by the tool can put it back."""
        src = Path(picked)
        if src.parent != base / "refs" / "_inbox":
            return picked
        folder = base / target
        dst = folder / src.name
        n = 1
        while dst.exists():
            n += 1
            dst = folder / f"{src.stem}_{n}{src.suffix}"
        try:
            folder.mkdir(exist_ok=True)
            if not files_.stays_inside(folder, base):
                raise OSError(f"{target} is not a plain folder of this project")
            files_.move_new(src, dst)
        except OSError:
            log.exception("could not move %s into %s", src.name, target)
            raise HttpError(500, GENERIC)
        moves.append((src, dst))
        return str(dst)

    def write_claiming(self, name: str, args: list, moves: list) -> dict:
        try:
            return {"ok": True, "line": self.write(name, "fp.py", args)}
        except Exception:
            self.put_back(moves)
            raise

    def cast_add(self, name: str, body: dict) -> dict:
        base = self.proj_dir(name).resolve()
        who = clean_name(body.get("name"), "name")
        args = ["cast", str(base), "add", who]
        picked = [(key, self.media_arg(base, body[key], key, exts))
                  for key, exts in (("sheet", IMAGE_EXT), ("voice", AUDIO_EXT)) if body.get(key)]
        for key in ("height", "colour"):
            if body.get(key):
                args.append(f"--{key}={need_text(body, key, 40)}")
        moves: list = []
        for key, path in picked:  # every field is checked before any file moves
            args.append(f"--{key}=" + self.claim(base, path, moves))
        return self.write_claiming(name, args, moves)

    def location_add(self, name: str, body: dict) -> dict:
        base = self.proj_dir(name).resolve()
        where = clean_name(body.get("name"), "name")
        args = ["location", str(base), "add", where]
        moves: list = []
        if body.get("plate"):
            args.append("--plate=" + self.claim(base, self.media_arg(base, body["plate"], "plate", IMAGE_EXT), moves))
        return self.write_claiming(name, args, moves)

    def note_add(self, name: str, body: dict) -> dict:
        d = self.proj_dir(name).resolve()
        on = []
        if body.get("kind") is not None:  # a note on one version, else on the scene, shot or job itself
            on = [body["kind"], body.get("v")]
            if not isinstance(on[0], str) or not KIND_RE.fullmatch(on[0]) or not isinstance(on[1], str) \
                    or not VERSION_RE.fullmatch(on[1]):
                raise bad("a note on a version names its kind and its version, like v2")
        args = ["note", str(d), self.need_scope(name, body), *on, f"--text={need_text(body, 'text', MAX_FREE_TEXT)}",
                "--by=director"]
        if opt_t(body):
            args.append(opt_t(body))
        return {"ok": True, "line": self.write(name, "fp.py", args)}

    def shot_picture(self, name: str, sid: str) -> dict:
        try:
            return fp.rough_stills.view(fp, self.load(name)[0], sid)
        except fp.UserError:
            raise HttpError(404, "that shot is not there")

    def board_add(self, name: str, body: dict) -> dict:
        base = self.proj_dir(name).resolve()
        shot = need_id(body, "shot")
        path = self.media_arg(base, body.get("file"), "file", IMAGE_EXT)
        moves: list = []
        path = self.claim(base, path, moves, "boards")
        return self.write_claiming(name, ["art", str(base), shot, "board", "add", path], moves)

    def film_song(self, name: str, body: dict) -> dict:
        """{film, file}: the film's finished song, from the inbox or the world's own files; file "" takes it off."""
        base = self.proj_dir(name).resolve()
        args = ["film", str(base), "set", need_id(body, "film")]
        song = lambda L: next((f for f in L.data.get("films") or [] if f["id"] == body["film"]), None)
        was = fp.film_format.song_file(song(self.load(name)[0]))
        if body.get("file") == "":
            out = {"ok": True, "line": self.write(name, "fp.py", [*args, "--song="])}
        else:
            path = self.media_arg(base, body.get("file"), "file", AUDIO_EXT)
            same = base / "audio" / Path(path).name  # taken off and added again: the very file is there already
            if Path(path).parent == base / "refs" / "_inbox" and same.is_file() and fp.file_sha1(same) == fp.file_sha1(Path(path)):
                Path(path).unlink()
                path = str(same)
            moves: list = []
            out = self.write_claiming(name, [*args, "--song=" + self.claim(base, path, moves, "audio")], moves)
        n = next((e.get("n") for e in reversed(self.load(name)[0].data["log"])
                  if str(e.get("event")).startswith(f"film {body['film']} set: song")), None)
        L = self.load(name)[0]
        scenes, takes = fp.song_stays(L, song(L), was) if body.get("file") else ([], [])
        # n: the change an Undo puts back; replaced: it took another's place, which left these scenes and takes as they were
        return {**out, "n": n, "replaced": bool(was and body.get("file")), "stays": {"scenes": scenes, "takes": takes}}

    def audio_add(self, name: str, body: dict) -> dict:
        base = self.proj_dir(name).resolve()
        sid = need_id(body, "scene")
        if body.get("kind") not in fp.AUDIO_KINDS:
            raise bad("kind must be " + ", ".join(fp.AUDIO_KINDS))
        path = self.media_arg(base, body.get("file"), "file", AUDIO_EXT)
        args = [f"--kind={body['kind']}"]
        label = need_text(body, "label", fp.AUDIO_LABEL_MAX, required=False)
        if label:
            args.append(f"--label={label}")
        if body.get("at") is not None:
            args.append(f"--at={as_number(body['at'], 'at', *fp.AUDIO_AT):.3f}")
        if body.get("in") is not None:
            args.append(f"--in={as_number(body['in'], 'in', *fp.AUDIO_IN):.3f}")
        if body.get("line") is not None:  # the spoken line it says
            args.append(f"--line={need_id(body, 'line')}")
        moves: list = []
        file = self.claim(base, path, moves, "audio")  # before the options: Python 3.11's argparse takes it nowhere else
        out = self.write_claiming(name, ["audio", str(base), sid, "add", file, *args], moves)
        return {**out, "n": self.sound_change(name, r"\S+ added to " + re.escape(sid))}

    def sound_change(self, name: str, said: str) -> int | None:
        """The number of the newest change to a sound, `said` as the log says it after "audio ": what an Undo puts back."""
        return next((e.get("n") for e in reversed(self.load(name)[0].data["log"])
                     if re.match(f"audio {said}", str(e.get("event")))), None)

    def audio_set(self, name: str, body: dict) -> dict:
        base = self.proj_dir(name).resolve()
        args = ["audio", str(base), need_id(body, "scene"), "set", need_id(body, "id")]
        label = need_text(body, "label", fp.AUDIO_LABEL_MAX, required=False)
        if label:
            args.append(f"--label={label}")
        for key, flag, (lo, hi) in (("at", "at", fp.AUDIO_AT), ("in", "in", fp.AUDIO_IN), ("end", "trim-end", fp.AUDIO_IN),
                                    ("fade_in", "fade-in", fp.AUDIO_FADE), ("fade_out", "fade-out", fp.AUDIO_FADE), ("gain", "gain", fp.AUDIO_GAIN)):
            if body.get(key) is not None:
                args.append(f"--{flag}={as_number(body[key], key, lo, hi):.3f}")
        if body.get("mute") is not None:
            if not isinstance(body["mute"], bool):
                raise bad("mute must be true or false")
            args.append("--mute=" + ("on" if body["mute"] else "off"))
        if len(args) == 5:
            raise bad("give at least one of label, at, in, end, fade_in, fade_out, gain or mute")
        line = self.write(name, "fp.py", args)
        return {"ok": True, "line": line, "n": self.sound_change(name, re.escape(f"{body['id']} set on {body['scene']}"))}

    def audio_remove(self, name: str, body: dict) -> dict:
        base = self.proj_dir(name).resolve()
        sid, ident = need_id(body, "scene"), need_id(body, "id")
        line = self.write(name, "fp.py", ["audio", str(base), sid, "remove", ident])
        return {"ok": True, "line": line, "n": self.sound_change(name, re.escape(f"{ident} removed from {sid}"))}

    # ---- field saves (POST set): one op, one fp command, the item read before and after

    @staticmethod
    def put_back(moves: list) -> None:
        for src, dst in reversed(moves):
            try:
                files_.place(dst, src)
            except OSError:
                log.exception("could not put %s back in the inbox", dst.name)

    def field_set(self, name: str, body: dict) -> dict:
        op_name = body.get("op")
        op = FIELD_OPS.get(op_name) if isinstance(op_name, str) else None
        if op is None:
            raise bad("op must be one of: " + ", ".join(FIELD_OPS))
        known = [a.key for a in op.args]
        extra = sorted(k for k in body if k not in known and k != "op")
        if extra:
            raise bad(f"{op_name} takes {', '.join(known) or 'nothing more'}; not {', '.join(extra)}")
        v = {}
        for a in op.args:  # every argument is checked before anything is read, moved or run
            if body.get(a.key) is None:
                if a.required:
                    raise bad(f"{a.key} is required")
                continue
            v[a.key] = check_arg(a, body[a.key])
        if op_name == "project.set" and not v:
            raise bad("Nothing to change: name at least one field of the project.")
        base = self.proj_dir(name).resolve()
        with self.project_lock(name):
            before_l, _ = self.load(name)
            was_affected = self.affected_before(name)
            # the files it copies; money, like a cap; the switch that starts uploads
            if op_name in ("film.fork", "scene.copy", "job.copy", "job.anew", "job.track") or v.get("budget") is not None or v.get("review_arrivals") == "on":
                self.refuse_during_turn(name)
            key_before = op.item(v, before_l, None)
            before = self.snapshot(before_l, base, key_before)
            words = self.words_in_use(name, base, before_l, op_name, v)
            if op.run:
                out, err = getattr(self, op.run)(name, base, before_l, v)
            else:
                moves: list = []
                argv = self.op_argv(op, v, base, before_l, moves)
                try:
                    out, err = self.run_checked(name, "fp.py", argv)
                except BaseException:
                    self.put_back(moves)
                    raise
            after_l, _ = self.load(name)
            key = op.item(v, before_l, after_l) or key_before or "project"
            after = self.snapshot(after_l, base, key)
            words = words_changed(words, self.words_in_use(name, base, after_l, op_name, v))
            try:
                affected = self.affected_list(name, fresh=True)
            except HttpError:  # the save stands; the list is read again on the next request
                affected = None
        first, first_now = fp.idents.in_first(before_l.data), fp.idents.in_first(after_l.data)
        seen = {self.affected_sig(x, first) for x in was_affected or ()}
        bare = {f"job:{jb['id']}" for sc in after_l.data["scenes"] for jb in sc["jobs"] if not fp.current(fp.slot("job", jb, "prompt"))}
        caused = None if affected is None or was_affected is None else [
            {**x, **({"no_prompt": True} if x.get("item") in bare else {})} for x in affected if self.affected_sig(x, first_now) not in seen]
        if caused and op_name == "scene.park":  # what was behind in it before it was parked is behind again: this save did not cause it
            its = fp.held_in(fp.find_scene(after_l.data, v["sid"]))
            caused = [x for x in caused if str(x.get("item")).partition(":")[2].split("/")[0] not in its]
        fields = [{"field": k, "before": before.get(k, ""), "after": after.get(k, "")}
                  for k in dict.fromkeys([*before, *after]) if before.get(k, "") != after.get(k, "")]
        change = {"id": "c" + uuid.uuid4().hex[:12], "item": key, "fields": fields}
        was, now = ([x["n"] for x in one.data["log"] if isinstance(x, dict) and type(x.get("n")) is int] for one in (before_l, after_l))
        made = sorted({n for n in now if n > max(was, default=0)})  # one save can log several lines under its number
        made = made[0] if len(made) == 1 else None  # its number in Activity; none when another program saved in between
        if made is not None and any(fp.on_record(after_l, s) for s in fp.history(after_l.data) if s["n"] == made):
            made = None  # it stays whatever is pressed: no Undo is offered
        with self.change_lock:
            self.changes.setdefault(name, deque(maxlen=MAX_CHANGES)).append({**change, "op": op_name, "at": stamp(), "words": words})
        kept = [{"v": m[1], "path": self.scrub(m[3], name), "reason": m[2]}
                for m in map(fp.KEPT_LINE.fullmatch, out.splitlines()) if m] if op_name == "text.remove" else []
        check = {"check": fp.krea_check(after_l.data, fp.find_ref(after_l.data, v["id"]))} if op_name == "ref.set" and v.get("fields") else {}
        return {"ok": True, "lines": self.tool_lines(name, out, err), "rev": self.rev(name), "change": {**change, "n": made},
                "affected": affected, "caused": caused, "names": self.things(name, after_l, base).book(), **check, **({"kept": kept} if kept else {})}

    def words_in_use(self, name: str, base: Path, L: fp.Ledger, op_name: str, v: dict) -> str:
        """The words of the text a save writes, as the version in use holds them; "" for a save of anything else."""
        if op_name not in ("text.new", "text.amend", "text.settle", "beat.set"):
            return ""
        entry = fp.current(self.text_slot(name, L, v["kind"], v["scope"])[2])
        return (self.version_words(base, L, v["kind"], v["scope"], entry)[0] if entry else None) or ""

    def find_change(self, name: str, change_id) -> dict | None:
        """A change of the project still kept in memory (the last MAX_CHANGES), or None."""
        with self.change_lock:
            return next((dict(c) for c in self.changes.get(name, ()) if c["id"] == change_id), None)

    def op_argv(self, op: Op, v: dict, base: Path, L: fp.Ledger, moves: list) -> list[str]:
        """The fp argv of an op. Every file is checked to be this project's before any moves; then a file in the
        inbox moves into its folder (recorded in `moves` so a refusal can put it back)."""
        files = {a.key: (a, self.media_arg(base, v[a.key], a.key, a.exts))
                 for a in op.args if a.kind == "file" and v.get(a.key)}
        files = {k: (self.claim(base, path, moves, a.to) if a.to else path) for k, (a, path) in files.items()}
        ctx = {"P": str(base), **(op.pick(v, L) if op.pick else {})}
        argv = []
        for part in op.cmd:
            if part.startswith("{") and part.endswith("}"):
                k = part[1:-1]
                argv.append(str(files[k] if k in files else ctx[k] if k in ctx else v[k]))
            else:
                argv.append(part)
        for a in op.args:
            if a.flag is None or a.key not in v:
                continue
            val = files.get(a.key, v[a.key])
            if a.kind == "switch":
                argv += [a.flag] if val else []
            elif a.kind == "range":
                argv += [a.flag, *val]
            else:
                argv.append(f"{a.flag}={val}")
        return argv

    def text_slot(self, name: str, L: fp.Ledger, kind: str, scope: str) -> tuple[str, str, dict]:
        """(kind type, owner, slot) of a text kind's versions at a scope as the page names it."""
        owner = scope
        try:
            if kind in fp.FILM_KINDS and scope.startswith(fp.FILM_SCOPE):  # a film's story or script
                kind_type, obj = "film", fp.find_film(L.data, scope[len(fp.FILM_SCOPE):])
                owner = obj["id"]
            elif kind in PROJECT_TEXT:
                if scope != fp.PROJECT:
                    raise bad(f"a {kind} version belongs to the scope project" + (
                        " or film:<film id>" if kind in fp.FILM_KINDS else ""))
                kind_type, obj = fp.PROJECT, L.data
            else:
                if not fp.ID_RE.fullmatch(scope):
                    raise bad("scope must be an id (letters, digits, _ . or -)")
                kind_type, obj, _ = fp.resolve_scope(L.data, scope)
                want = "scene" if kind in ("beats", "plan") else "job"
                if kind_type != want:
                    raise bad(f"a {kind} version belongs to a {want}; {scope} is a {kind_type}")
                clean_filename(scope)
            sl = fp.slot(kind_type, obj, kind)  # `project story|script`: the only film's, else refused with the list
        except fp.UserError as exc:
            raise bad(self.scrub(str(exc).splitlines()[0], name))
        return kind_type, owner, sl

    def text_amend(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """Edit the current idea, script or song brief in place: the text goes to a temp file beside the version's
        file and fp swaps it in (fp art ... amend). The file keeps its line ends."""
        kind, scope = v["kind"], v["scope"]
        _, _, sl = self.text_slot(name, L, kind, scope)
        entry = next((x for x in sl["versions"] if x.get("v") == v["v"]), None)
        if entry is None:
            raise bad(f"there is no {kind} version {v['v']}")
        res = resolve_inside(base, str(entry.get("path") or ""))
        if res is None or res == base or not res.parent.is_dir() or not self.stays_inside(res.parent, base):
            raise bad(f"the file of {kind} {v['v']} is not inside the project")
        tmp = res.parent / f".desk-{uuid.uuid4().hex}.tmp"
        try:
            text = v["text"].replace("\r\n", "\n")
            if res.is_file() and b"\r\n" in res.read_bytes():
                text = text.replace("\n", "\r\n")
            files_.pour(tmp, [text.encode("utf-8")])
        except OSError:
            log.exception("could not write beside %s", res)
            tmp.unlink(missing_ok=True)
            raise HttpError(500, GENERIC)
        try:
            args = ["art", str(base), scope, kind, "amend", v["v"], str(tmp), f"--base={v['base']}"]
            args += [f"--note={v['note']}"] if v.get("note") else []
            return self.run_checked(name, "fp.py", args)
        finally:
            tmp.unlink(missing_ok=True)

    def text_settle(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """Accept and strike what a first draft assumed, on the version in use: an idea or a script is edited in place, a
        beats list gets a new version."""
        kind, scope = v["kind"], v["scope"]
        _, _, sl = self.text_slot(name, L, kind, scope)
        sc = fp.find_scene(L.data, scope) if kind == "beats" else None
        entry = fp.current(sl)
        if entry is None or entry["v"] != v["v"] or fp.words_mark(base, entry) != v["base"]:
            raise bad(fp.CHANGED_SINCE)
        text, why = self.beats_text(base, sc) if sc else self.read_project_text(base, entry.get("path"))
        if text is None:
            raise bad(f"{entry['v']} cannot be changed: {why}.")
        accept, strike = set(v.get("accept") or ()), set(v.get("strike") or ())
        beats = assumed.beat_lines(text, beats_check()) if kind == "beats" else []
        try:
            text = assumed.settle(text, kind, accept, strike, beats_check() if kind == "beats" else None)
        except ValueError as exc:  # assumed.py's own sentences
            raise bad(str(exc))
        if kind != "beats":
            return self.text_amend(name, base, L, {**v, "text": text})
        said = ", ".join(f"{len(x)} {word}" for x, word in ((accept, "kept"), (strike, "taken out")) if x)
        whose = ",".join(r["id"] for r, (_, start, _, _) in zip(beat_rows.of(sc), beats) if start + 1 not in strike)
        return self.text_new(name, base, L, {**v, "text": text, "note": f"From {entry['v']}: {said}", "parent": entry["v"], "rows": whose})

    def beat_set(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """Change the words of one beat. The line's own tags stay, but not the mark of what Claude added: the words are the
        director's now."""
        return self.beats_with(name, base, L, v, lambda text: assumed.reword(text, int(v["n"]), v["text"], beats_check()), f"Beat {v['n']} changed")

    def beat_add(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        n = int(v["after"]) + 1
        return self.beats_with(name, base, L, v, lambda text: assumed.put_in(text, n - 1, v["text"], beats_check()), f"Beat {n} added",
                               lambda ids: ids.insert(n - 1, "-"))

    def beat_first(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """A scene's first beat begins its list."""
        sc = fp.find_scene(L.data, v["scope"])
        if fp.current(fp.slot("scene", sc, "beats")):
            raise bad(fp.CHANGED_SINCE)
        try:
            text = assumed.first_beat(sc.get("name") or sc["id"], v["text"])
        except ValueError as exc:  # assumed.py's own sentences
            raise bad(str(exc))
        return self.text_new(name, base, L, {**v, "text": text, "note": "Beat 1 added"})

    def beat_move(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """A beat changes places with the one before or after it; the shots go on showing the same beats."""
        n = int(v["n"]) - (v["step"] == "earlier")
        return self.beats_with(name, base, L, v, lambda text: assumed.swap(text, n, beats_check()), f"Beat {v['n']} moved {v['step']}",
                               lambda ids: ids.insert(n, ids.pop(n - 1)))

    def beat_remove(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        n = int(v["n"])
        return self.beats_with(name, base, L, v, lambda text: assumed.drop(text, n, beats_check()), f"Beat {n} removed", lambda ids: ids.pop(n - 1))

    def beats_with(self, name: str, base: Path, L: fp.Ledger, v: dict, change, note: str, moved=None) -> tuple[str, str]:
        """The scene's beats list with one change to it is its next version. moved(ids): the same change to the ids of its rows."""
        sc = fp.find_scene(L.data, v["scope"])
        entry = fp.current(fp.slot("scene", sc, "beats"))
        if entry is None or entry["v"] != v["v"] or fp.words_mark(base, entry) != v["base"]:
            raise bad(fp.CHANGED_SINCE)
        text, why = self.beats_text(base, sc)
        if text is None:
            raise bad(f"{entry['v']} cannot be changed: {why}.")
        try:
            text = change(text)
        except ValueError as exc:  # assumed.py's own sentences
            raise bad(str(exc))
        ids = [r["id"] for r in beat_rows.of(sc)]
        if moved:
            moved(ids)
        return self.text_new(name, base, L, {**v, "rows": ",".join(ids), "text": text, "note": note, "parent": entry["v"]})

    def session_add(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """Session notes as pasted: the text goes to fp in a temp file, which it copies to the notes' own place."""
        tmp = base / f".desk-{uuid.uuid4().hex}.tmp"
        try:
            files_.new(tmp, v["text"].encode("utf-8"))
            return self.run_checked(name, "fp.py", ["session", str(base), "add", f"--title={v['title']}", f"--file={tmp}"])
        except OSError:
            log.exception("could not write the notes")
            raise HttpError(500, GENERIC)
        finally:
            tmp.unlink(missing_ok=True)

    def sessions_view(self, name: str) -> dict:
        """The world's session notes, newest first, with what was drafted from them. Read only: the campaign file is
        read to say whether a drafted change may still be written."""
        L, base = self.load(name)
        cut = fp.sessions.cut(fp, L)
        if fp.sessions.OPEN in L.data and not cut:  # a write that ended before it could say so (fp.sessions.mend)
            try:
                self.write(name, "fp.py", ["session", str(base), "mend"])
                L, base = self.load(name)
            except HttpError:
                log.warning("the open write of the campaign file of %s could not be settled now", name)
        why = None
        if fp.campaign_file(L.data) and not cut:
            try:
                fp.sessions.read_campaign(fp, L)
            except fp.UserError as exc:
                why = str(exc).splitlines()[0]
        out = []
        for s in reversed(L.data.get("sessions") or []):
            f = fp.sessions.facts(fp, L, s)
            c = f["campaign"]
            if c:
                texts = c.pop("texts", None)
                c["rows"] = compare_rows(*texts) if texts else []
            out.append({**f, "notes": self.file_obj(name, base, f.pop("path"))})
        return {"campaign_file": fp.campaign_file(L.data), "file_problem": why, "cut_short": cut, "sessions": out}

    def text_remove(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """Remove one version of the idea, script or song brief, every one older than the current (`older`), or every
        one there is (`all`): exactly the versions the page showed (`expect`), else fp refuses."""
        kind, scope, which = v["kind"], v["scope"], v["v"]
        if which not in ("older", "all"):
            which = check_arg(Arg("v", "version"), which)
        self.text_slot(name, L, kind, scope)
        return self.run_checked(name, "fp.py", ["art", str(base), scope, kind, "remove", which,
                                                f"--expect={v['expect']}"])

    def text_new(self, name: str, base: Path, L: fp.Ledger, v: dict) -> tuple[str, str]:
        """Write the next version of a text kind where folder-layout.md puts it (never over a file: a temp file beside
        it, hard-linked into place), then register it, which puts it in use; a refusal by fp removes the file just written.
        A file left at the next number is passed by, as fp does with words given to it (fp._register)."""
        kind, scope = v["kind"], v["scope"]
        kind_type, owner, sl = self.text_slot(name, L, kind, scope)
        if kind == "plan" and v.get("parent"):
            raise bad("parent does not apply to a plan")
        n = fp.next_vnum(sl)
        try:
            while True:
                rel = text_path(kind, owner, n, kind_type == "film")
                dest = resolve_inside(base, rel)
                if dest is None:
                    raise bad("that version would be written outside the project")
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not self.stays_inside(dest.parent, base):
                    raise OSError(f"{dest.parent.name} is not a plain folder of this project")
                if not os.path.lexists(base / rel):
                    try:
                        files_.new(dest, v["text"].encode("utf-8"))
                        break
                    except FileExistsError:  # it came meanwhile
                        pass
                n += 1
        except OSError:
            log.exception("could not write a new %s", kind)
            raise HttpError(500, GENERIC)
        args = (["plan", str(base), scope, "add", str(dest)] if kind == "plan"
                else ["art", str(base), scope, kind, "add", str(dest)])
        args += [f"--note={v['note']}"] if v.get("note") else []
        args += [f"--parent={v['parent']}"] if v.get("parent") else []
        args += [f"--rows={v['rows']}"] if v.get("rows") else []
        try:
            return self.run_checked(name, "fp.py", args)
        except BaseException:
            try:
                dest.unlink()
            except OSError:
                log.exception("could not remove %s after the refusal", dest.name)
            raise

    def version_text(self, base: Path, entry: dict | None) -> str:
        """'vN (K characters)' for a text version, 'vN' when its file cannot be read, '' for none."""
        if not entry:
            return ""
        text, _ = self.read_project_text(base, entry.get("path"))
        said = f"{entry.get('v')} ({len(text)} characters)" if text is not None else str(entry.get("v"))
        return said + (f", edited {entry['edited']}" if entry.get("edited") else "")  # an edit of equal length shows
