"""A world as the desk shows it: its files and tools, the board, one project, where things stand, its texts and references."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import fp  # read only: writes go through fp.py run as a subprocess
import takes
import learnings as platform_learnings  # constants and the inbox's path; written only by learnings.py
import runs as film_runs  # the only code that may start a paid run
import runs_base
from film_production import shot_pictures
import finder  # reads a loaded ledger
import genesis  # reads a loaded ledger
from film_production.core import cut, files as files_, guises, names as names_, standing, versions
from desk_base import (
    AUDIO_EXT, FP_DIR, GENERIC, HttpError, IMAGE_EXT, MAX_TEXT, MODEL_EXT, PROVIDER_REFUSED, ROOT, VIDEO_EXT, is_hidden_part, last_line, log, posix, refusal,
    resolve_inside, url_path)

TEXT_EXT = (".md", ".txt", ".json")
UPLOAD_TMP_MAX_AGE = 3600
ARCHIVE_TIMEOUT = 4 * 3600  # seconds: a world can hold many gigabytes, on a slow disk


def file_kind(path: Path | None, exists: bool) -> str:
    if exists and path is not None and path.is_dir():
        return "folder"
    ext = (path.suffix if path is not None else "").lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in MODEL_EXT:
        return "model"
    return "text" if ext in TEXT_EXT else "other"


class World:
    def file_obj(self, pname: str, base: Path, stored) -> dict | None:
        """The API's `{file}` for a path as the ledger stores it. `base` is the resolved project folder."""
        if not isinstance(stored, str) or not stored.strip():
            return None
        raw = stored.strip()
        at, res, exists = None, None, False
        try:
            if raw.startswith(("\\\\", "//")):  # a network path: never touched
                raise OSError("network path")
            at = files_.named(base, raw)
            exists, res = at.file.exists(), at.file
        except (OSError, ValueError, files_.NotAPath):
            pass
        rel = at.stored if res is not None and isinstance(at, files_.WorldPath) else None
        kind = file_kind(res, exists)
        out = {"name": posix(raw).rstrip("/").rsplit("/", 1)[-1], "path": rel if rel is not None else posix(raw),
               "url": None, "text_url": None, "kind": kind, "exists": exists,
               "bytes": res.stat().st_size if exists and res is not None and res.is_file() else None}
        if exists and res is not None and res.is_file():
            if kind in ("image", "video", "audio"):
                if rel is not None and not any(is_hidden_part(s) for s in rel.split("/")):
                    out["url"] = "/media/" + url_path(pname, *rel.split("/"))
                elif rel is None and isinstance(own := files_.named(self.media_root, res), files_.WorldPath):
                    mrel = own.stored
                    if not any(is_hidden_part(s) for s in mrel.split("/")):
                        out["url"] = "/media-root/" + url_path(*mrel.split("/"))
            elif kind == "text" and rel is not None and not any(is_hidden_part(s) for s in rel.split("/")):
                out["text_url"] = f"/api/projects/{quote(pname, safe='')}/text?path={quote(rel, safe='/')}"
        return out

    # ---- tools (the only writers)

    def run_tool(self, script: str, args: list[str]) -> tuple[int, str, str]:
        cmd = [sys.executable, str(FP_DIR / script), *args]
        limit = ARCHIVE_TIMEOUT if args[0] in ("archive", "open-archive") else 120
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=limit, cwd=str(ROOT), stdin=subprocess.DEVNULL,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8", fp.PRESS_MARK: "1",
                                    platform_learnings.ENV_FILE: str(self.platform_inbox)})
        except (OSError, subprocess.SubprocessError):
            log.exception("could not run %s", script)
            raise HttpError(500, GENERIC)
        return (r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"))

    def write(self, name: str, script: str, args: list[str]) -> str:
        """Run fp.py or takes.py for a change to project `name`; returns the tool's last output line. A refusal
        (exit 1) is the tool's own message; any other failure is logged and answered generically."""
        with self.project_lock(name):
            out, _ = self.run_checked(name, script, args)
        return last_line(out)

    def run_checked(self, name: str | None, script: str, args: list[str]) -> tuple[str, str]:
        """(stdout, stderr) of a tool that exited 0; a refusal (exit 1) is the tool's own message; anything else is
        logged and answered generically. The caller holds whatever lock the write needs."""
        code, out, err = self.run_tool(script, args)
        if code == 0:
            return out, err
        message = refusal(err, out) if code == 1 else None
        rows = [self.scrub(r.strip(), name) for r in (message or "").splitlines() if r.strip()]
        if rows:  # the tool's own refusal: its first line is the message, any further lines go in `lines`
            raise HttpError(400, rows[0], rows[1:])
        log.error("%s %s exited %s: %s", script, args[:3], code, (err or out).strip()[-800:])
        raise HttpError(500, GENERIC)

    def tool_lines(self, name: str | None, out: str, err: str) -> list[str]:
        """What a tool printed, for the page: its output lines and its note and warning lines, scrubbed."""
        rows = [r.rstrip() for r in out.splitlines() if r.strip()]
        rows += [r.rstrip() for r in err.splitlines() if r.startswith(("note:", "warning:"))]
        return [self.scrub(r, name) for r in rows]

    def hold_names(self) -> None:
        """At the desk's start: a world from before its names were held by id is converted, once (fp names --convert keeps a copy of
        all it rewrites). One that cannot be goes on as it is."""
        for name in self.world_names()[0]:
            try:
                head = (self.root / name / fp.LEDGER).read_text(encoding="utf-8")[:200]
                if f'"{fp.PLAIN}"' in head:
                    self.run_checked(name, "fp.py", ["names", str(self.root / name), "--convert"])
                    print(f"  {name}: its characters and places are held by id now")
            except (HttpError, OSError, UnicodeDecodeError):
                log.exception("%s keeps its names as plain words", name)

    # ---- the board

    def world_names(self) -> tuple[list[str], list[dict]]:
        """The folders that hold a film ledger, and the others with why they are none."""
        names, others = [], []
        for d in sorted(self.root.iterdir(), key=lambda x: x.name.lower()):
            if not d.is_dir() or not fp.ID_RE.fullmatch(d.name):
                continue
            led = d / fp.LEDGER
            if not led.is_file():
                others.append({"name": d.name, "ledger": "none"})
                continue
            try:
                head = json.loads(led.read_text(encoding="utf-8"))
                is_film = isinstance(head, dict) and str(head.get("schema", "")).startswith("film_production/")
            except (OSError, ValueError):
                is_film = True  # unreadable: shown with its error, never silently hidden
            if not is_film:
                others.append({"name": d.name, "ledger": "other"})
                continue
            names.append(d.name)
        return names, others

    @staticmethod
    def unread(name: str, exc: Exception) -> str:
        """Why a world is not shown, in a sentence: one broken ledger must not hide the others."""
        if isinstance(exc, HttpError):
            return exc.message
        log.error("could not read the world %s", name, exc_info=exc)
        return "this ledger could not be read"

    def projects(self) -> dict:
        out = []
        names, others = self.world_names()
        for name in names:
            try:
                out.append(self.summary(name))
            except Exception as exc:
                out.append({"name": name, "title": None, "updated": None, "format_line": None, "scenes": None,
                            "next": None, "waiting": None, "spend_usd": None, "takes": None, "thumb": None,
                            "error": self.unread(name, exc)})
        out.sort(key=lambda p: p.get("updated") or "", reverse=True)
        return {"projects": out, "others": others, "queued": sum(1 for x in self.queue.read()[0] if not x["run"] or x["ended"])}

    def waiting(self) -> dict:
        """What needs the director, world by world: each world's waiting_view, so the rows are the ones its own pages
        show and summary counts. By title, so an act in one world does not move the list."""
        out = []
        for name in self.world_names()[0]:
            row = {"name": name, "title": name, "films": [], "items": [], "error": None}
            try:
                L, base = self.load(name)
                scenes = {sc["id"]: sc.get("name") for sc in L.data["scenes"]}
                title = L.data.get("title")
                row.update(title=title if isinstance(title, str) and title else name,
                           films=[{"id": f["id"], "title": f.get("title")} for f in fp.films_in_order(L.data)])
                waits = self.waiting_view(L, name, base)
                with files_.for_show(L.dir):  # this is read every few seconds, and a take is large
                    called = self.things(name, L, base).book() if waits else {}
                    row["items"] = [{**w, "scene_name": scenes.get(w["scene"]), "gemini": self.take_report(L, w["take"]),
                                     "title": names_.call(called, f"take:{w['job']}/{w['take']['n']}" if w["kind"] == "take" else f"job:{w['job']}"),
                                     "place": names_.call(called, f"scene:{w['scene']}"),
                                     "said": "" if w["kind"] in ("take", "unfetched") else w["what"].partition(": ")[2]}
                                    for w in waits]
            except Exception as exc:
                row["error"] = self.unread(name, exc)
            if row["items"] or row["error"]:
                out.append(row)
        out.sort(key=lambda w: (w["title"].casefold(), w["name"]))
        return {"worlds": out}

    def find(self) -> dict:
        """Every world and what the jump box can go to in it, by title; one that cannot be read is named with why."""
        out = []
        for name in self.world_names()[0]:
            row = {"name": name, "title": name, "films": [], "items": [], "names": {}, "error": None}
            try:
                L, base = self.load(name)
                title = L.data.get("title")
                row.update(title=title if isinstance(title, str) and title else name,
                           films=[{"id": f["id"], "title": f.get("title")} for f in fp.films_in_order(L.data)],
                           items=finder.rows(L, lambda stored: self.file_obj(name, base, stored)), names=self.things(name, L, base).book())
            except Exception as exc:
                row["error"] = self.unread(name, exc)
            out.append(row)
        out.sort(key=lambda w: (w["title"].casefold(), w["name"]))
        return {"worlds": out}

    @staticmethod
    def newest_gemini(reports: list[dict]) -> dict | None:
        return max((r for r in reports if r.get("by") == "gemini"),
                   key=lambda r: (str(r.get("date") or ""), str(r.get("id") or "")), default=None)

    def take_report(self, L: fp.Ledger, take: dict | None) -> dict | None:
        """The newest Gemini report on a take, {id, date, stale: the file it read changed since}, or None."""
        r = take and self.newest_gemini([x for x in L.data.get("reports") or []
                                         if x.get("item") == f"take:{take['job']}/{take['n']}"])
        if not r:
            return None
        try:
            stale = not isinstance(r.get("of"), str) or fp.file_sha1(fp.abs_path(L, r["of"])) != r.get("of_sha1")
        except (OSError, ValueError, fp.UserError):
            stale = True
        return {"id": r["id"], "date": r.get("date"), "stale": stale}

    def summary(self, name: str) -> dict:
        L, base = self.load(name)
        data = L.data
        waiting = len(self.waiting_view(L, name, base))
        scenes = [sc for sc in data["scenes"] if not sc.get("parked")]
        counts = cut.tally(data, ((sc, jb) for sc in scenes for jb in sc["jobs"]))
        return {"name": name, "title": data.get("title"), "updated": data.get("updated"),
                "format_line": fp.format_line(data), "scenes": len(scenes),
                "next": self.next_of(self.things(name, L, base)), "waiting": waiting,
                "spend_usd": fp.world_spend(L)["total"], "takes": counts, "thumb": self.thumb(L, name, base),
                "films": len(data.get("films") or []),
                "face": next((x for x in (self.face(L, name, base, f) for f in fp.films_in_order(data)) if x), None)}

    def thumb(self, L: fp.Ledger, name: str, base: Path) -> str | None:
        """The first image (by name) in the stills in use of the first scene that has some."""
        for sc in fp.scenes_in_order(L.data):
            stills = fp.current(fp.slot("scene", sc, "stills"))
            if not stills:
                continue
            folder = resolve_inside(base, str(stills.get("path", "")))
            if folder is None or not folder.is_dir():
                continue
            images = sorted((f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXT),
                            key=lambda f: f.name.lower())
            if images:
                obj = self.file_obj(name, base, str(images[0]))
                return obj["url"] if obj else None
        return None

    def face(self, L: fp.Ledger, name: str, base: Path, film: dict) -> dict | None:
        """The picture a film is known by, {url, kind}: a take in its cut, else its newest take, a shot's own picture, a still,
        or whom and where it shows. None until it has one."""
        scenes = fp.film_scenes(L.data, film)
        take = cut.shown_take(L.data, scenes)
        shots = [sh for sc in scenes for sh in sc["shots"]]
        bible = L.data["bible"]
        shown = [guises.file(L.data, guises.member(L.data, kind, n), guises.worn(L.data, sc, kind, n)) for sc in scenes for sh in sc["shots"] for kind, names in (
            ("cast", sh.get("cast") or []), ("location", [guises.place_of(sc, sh)]), ("prop", guises.props_of(sh))) for n in names if n]
        boards = [v.get("path") for sh in shots if (v := fp.current(fp.slot("shot", sh, "board"))) and not v.get("rough")]  # a rough still is no cover
        for path in (take and take.get("path"), *boards, *shown):
            obj = self.file_obj(name, base, path) if path else None
            if obj and obj.get("exists") and obj.get("url") and obj.get("kind") in ("image", "video"):
                return {"url": obj["url"], "kind": obj["kind"]}
        return None

    # ---- one project

    def version_view(self, name: str, base: Path, entry: dict) -> dict:
        return {"v": entry.get("v"), "mark": fp.mark_of(entry), "date": entry.get("date"), **({"for": entry["for"]} if entry.get("for") else {}),
                "note": fp.version_note(entry), **({"looked_up": entry["looked_up"]} if entry.get("looked_up") else {}),
                **({"rough": True} if entry.get("rough") else {}),
                "notes": [str(n.get("text") or "") for n in entry.get("notes") or []],
                "file": self.file_obj(name, base, entry.get("path"))}

    def menu_view(self, name: str, base: Path, sl: dict) -> dict | None:
        """The version in use, and every version for its version menu, the newest first (None: there is none in use)."""
        cur, said = fp.chosen(sl)
        return {**self.version_view(name, base, cur), "mark": fp.mark_of(cur, True), "said": said,
                "versions": [self.version_view(name, base, x) for x in reversed(sl["versions"])]} if cur else None

    def rung_view(self, L: fp.Ledger, name: str, base: Path, sc: dict, rung: str) -> dict:
        met = fp.rung_met(L.data, sc, rung)
        base_row = {"rung": rung, "step": fp.step(rung), "met": met, "detail": None, "current": None}
        if rung in fp.KINDS["scene"]:
            sl = fp.slot("scene", sc, rung)
            cur = fp.current(sl)
            return {**base_row, "current": self.version_view(name, base, cur) if cur else None,
                    "versions": len(sl["versions"])}
        jobs = cut.stands_on(L.data, sc)
        if not jobs:
            return {**base_row, "detail": "no takes yet", "versions": 0}
        if rung == "prompt":
            n = sum(1 for jb in jobs if fp.in_use(fp.slot("job", jb, "prompt")))
            return {**base_row, "detail": f"{n} of {len(jobs)} takes have a prompt",
                    "versions": sum(len(fp.slot("job", jb, "prompt")["versions"]) for jb in jobs)}
        n = sum(1 for jb in jobs if (jb["takes"] if rung == "draft" else cut.picked_take(L.data, sc, jb)))
        what = "have a version" if rung == "draft" else "have a final version"
        return {**base_row, "detail": f"{n} of {len(jobs)} takes {what}",
                "versions": sum(len(jb["takes"]) for jb in jobs)}

    def waiting_view(self, L: fp.Ledger, name: str, base: Path, film: dict | None = None) -> list[dict]:
        """What needs the director and nothing else: takes to pick, runs that failed, and takes paid for that are not
        here or may have been charged. Scene after scene: {kind: take | failed | unfetched | unanswered, scene, film, step,
        what, job, take: {job, n} | None, file, queue: the queue row of a failed run | None, asked: the take number of a
        request that got no answer, state: running | held | damaged | None, of that request}. A failed run leaves when the director clears it or the job runs again."""
        out = []
        failed = {x["job"]: x for x in self.queue.failed(name)}
        try:
            unfetched = {u["job"]: u for u in self.paid._unfinished(base.resolve(), L)}
            asked = {u["job"]: u for u in self.paid._unanswered(base.resolve(), L)}
        except film_runs.RunError:  # logged there; the run panels say it
            unfetched = asked = {}
        for sc in self.scenes_of(L, film):
            at = {"scene": sc["id"], "film": sc.get("film")}
            for jb, t in ((jb, t) for jb in sc["jobs"] for t in cut.to_pick(L.data, sc, jb)):  # what fp.open_items puts in words
                out.append({"kind": "take", **at, "step": fp.step("take"), "what": f"version {t['n']} of {jb['id']}", "job": jb["id"],
                            "take": {"job": jb["id"], "n": t["n"]}, "queue": None,
                            "file": self.file_obj(name, base, t.get("path"))})
            for jb in standing.Things.filmed_by(sc):  # nothing of an archived one waits
                row = {**at, "step": fp.step("draft"), "job": jb["id"], "take": None, "file": None, "queue": None}
                gone, last = failed.get(jb["id"]), jb["takes"][-1] if jb["takes"] else {}
                record = last if last.get("verdict") == "pending" and cut.no_video(last) else None
                if jb["id"] in asked:
                    u = asked[jb["id"]]
                    out.append({**row, "kind": "unanswered", "asked": u["take"], "what": f"{jb['id']}: {u['said']}",
                                "state": "running" if u["running"] else u["unread"]})
                elif jb["id"] in unfetched:
                    out.append({**row, "kind": "unfetched", "what": f"{jb['id']}: a version is paid for and not here yet"})
                elif (gone or record) and not jb.get("rehearses"):
                    out.append({**row, "kind": "failed", "queue": gone["id"] if gone else None,
                                "take": {"job": jb["id"], "n": record["n"]} if record else None,
                                "what": f"{jb['id']}: "
                                        + (runs_base.without_commands(gone["ended"]["said"]) if gone else PROVIDER_REFUSED)})
        return out

    def job_brief(self, all_: standing.Things, sc: dict, jb: dict, on_ladder: bool) -> dict:
        """versions, changed_since: core/versions.py."""
        data = all_.data
        return {"id": jb["id"], "archived": bool(jb.get("archived")), "versions": versions.rows(all_, sc, jb), "changed_since": all_.changed_since(sc, jb), "shots": jb.get("shots", []), "route": jb.get("route"),
                "duration_s": jb.get("duration_s"), "on_ladder": on_ladder and not jb.get("rehearses"), "rehearses": jb.get("rehearses"), "target": jb.get("target"),
                "replaces": fp.replaces_words(shots) if (shots := cut.replacing(data, sc, jb)) else None,
                "history": None if on_ladder or jb.get("rehearses") or jb.get("archived") else "Another take carries its shots now."}

    # ---- where things stand (core/standing.py), with what this desk knows of the runs

    def live(self, name: str, L: fp.Ledger, base: Path) -> dict[str, tuple[str, str]]:
        """{job: (state, why)} of a world's runs that the ledger cannot tell of: standing.LIVE, the first that holds."""
        out = {}
        for g in self.paid.going():
            if g["world"] == name and g["kind"] in ("paid", "local", "fetch") and g["what"]:
                out[g["what"]] = ("going", "")
        try:
            for u in self.paid._unanswered(base.resolve(), L):
                out.setdefault(u["job"], ("no_answer", runs_base.without_commands(u["said"])))
            for u in self.paid._unfinished(base.resolve(), L):
                out.setdefault(u["job"], ("unfetched", ""))
        except film_runs.RunError:  # logged there; the run panels say it
            pass
        for x in self.queue.read()[0]:
            if x["world"] == name:
                if x["ended"] and x["ended"].get("held"):
                    continue  # nothing of it was started, and nothing will be: it stands as it did
                out.setdefault(x["job"], ("failed", runs_base.without_commands(x["ended"]["said"])) if x["ended"] else ("queued", ""))
        return out

    def live_mark(self, name: str) -> str:
        """What an open page watches beside the ledger: which runs are going, and the rows of the queue."""
        rows = [[g["kind"], g["what"], g["run"]] for g in self.paid.going() if g["world"] == name] \
            + [[x["job"], x["run"], bool(x["ended"])] for x in self.queue.read()[0] if x["world"] == name]
        return hashlib.sha1(json.dumps(rows).encode()).hexdigest()[:12]

    def things(self, name: str, L: fp.Ledger, base: Path) -> standing.Things:
        return standing.Things(fp, L, self.live(name, L, base))

    @staticmethod
    def next_of(all_: standing.Things, film: dict | None = None, picks: bool = True) -> dict | None:
        """The first need of a film, or of the world: what waits for the director in any film comes first."""
        return all_.said(all_.next(film, picks) if film else all_.next_of_world(picks))

    @staticmethod
    def steps_view(all_: standing.Things, waiting: list[dict]) -> list[dict]:
        """The six steps, each with every film's state there (Things.steps) and how much of `waiting` (waiting_view's rows)
        is at that step."""
        films = {f["id"]: all_.steps(f) for f in fp.films_in_order(all_.data)}
        waits = Counter((w["film"], fp.step_key(w["step"])) for w in waiting)
        return [{"key": key, "n": i, "films": {fid: {"state": states[key], "waiting": waits[fid, key]} for fid, states in films.items()}}
                for i, key in enumerate(fp.STEP_NAMES, 1)]

    def films_view(self, L: fp.Ledger, name: str, base: Path, waiting: list[dict], all_: standing.Things) -> list[dict]:
        """fp.film_facts per film, its count of what waits taken from waiting_view's rows, plus `finish_file`: the
        file an older finish named as its evidence (None: there is none; the finish's `evidence` is then a note)."""
        out = []
        for f in fp.films_in_order(L.data):
            facts = fp.film_facts(L, f["id"])
            need = all_.said(all_.next(f))
            facts.update(step=fp.step(need["rung"] if need else "finish"), step_key=need["step"] if need else "cut", next=need)
            facts["waiting"] = sum(1 for w in waiting if w["film"] == f["id"])
            said = (facts.get("finish") or {}).get("evidence")
            file = resolve_inside(base, said) if isinstance(said, str) and said else None
            facts["finish_file"] = self.file_obj(name, base, said) if file and file.is_file() else None
            facts["background"] = fp.background_of(f)  # the whole text, for the film's page and its form
            facts["notes"] = f.get("notes") or []
            if going := fp.film_going(L, f):  # it cannot be removed meanwhile
                facts["going"] = going
            facts["face"] = self.face(L, name, base, f)
            facts["bare"] = fp.rough_stills.count(fp, L, f["id"])  # the shots without a picture, for the press that makes them
            for kind in fp.FILM_KINDS:  # whether there is something to draft the next step from
                facts[f"has_{kind}"] = bool(fp.current(fp.slot("film", f, kind)))
            out.append(facts)
        return out

    def project(self, name: str, fid: str | None = None) -> dict:
        L, base = self.load(name)
        data = L.data
        film = self.film_of(L, name, fid)
        spent = fp.world_spend(L)
        every = self.waiting_view(L, name, base)
        waiting = [w for w in every if film is None or w["film"] == film["id"]]
        all_ = self.things(name, L, base)
        scenes = []
        for sc in self.scenes_of(L, film, parked=True):
            ladder_ids = {jb["id"] for jb in cut.standing(data, sc)}
            laid = [{"job": x["job"]["id"], **{k: x[k] for k in ("start_s", "end_s", "in_s")}}
                    for x in (cut.lay(data, sc, *self.scene_shots(base, sc)[:2], carrier=cut.carried) if sc["jobs"] else [])]
            jobs = []
            for jb in sc["jobs"]:
                cur = fp.current(fp.slot("job", jb, "prompt"))
                jobs.append({**self.job_brief(all_, sc, jb, jb["id"] in ladder_ids),
                             "prompt": {"v": cur["v"], "mark": fp.mark_of(cur, True)} if cur else None,
                             "takes": [{"n": t.get("n"), "verdict": cut.verdict(data, sc, jb, t), "usd": t.get("usd")}
                                       for t in jb["takes"]]})
            scenes.append({"id": sc["id"], "film": sc.get("film"), "parked": bool(sc.get("parked")), "name": sc.get("name"),
                           "purpose": sc.get("purpose"), "track": fp.track(sc),
                           "status": sc.get("status", "setup"), "step": fp.scene_step(L, sc, all_.live), "needs": [all_.said(n) for n in all_.needs_of(sc)],
                           "planned_s": fp.scene_planned_s(L, sc),
                           "ladder": [self.rung_view(L, name, base, sc, r) for r in fp.ladder(sc)],
                           "shots": len(sc["shots"]), "jobs": jobs, "laid": laid,
                           "notes": [{"text": n.get("text"), "by": n.get("by"), "date": n.get("date")}
                                     for n in sc.get("notes") or [] if isinstance(n, dict)]})
        bible = data["bible"]
        return {"name": name, "title": data.get("title"), "updated": data.get("updated"), "rev": self.rev(name), "live": self.live_mark(name),
                "names": all_.book(),
                "format": data.get("format"), "format_line": fp.format_line(data), "route": data.get("route"),
                "background": fp.background_of(data), "models": fp.step_models(data), "bin_days": fp.bin_days(data),
                "campaign_file": fp.campaign_file(data),
                "spend": {"takes_usd": spent["takes"], "costs_usd": spent["costs"], "outside_usd": spent["outside"],
                          "total_usd": spent["total"], "unpriced": spent["unpriced"]},
                "next": self.next_of(all_, film), "next_new": self.next_of(all_, film, picks=False),  # beside what waits for the director
                "needs": [all_.said(n) for n in all_.needs(film)] if film else [],
                "build": genesis.view(all_, film) if film else None,
                "board": genesis.view(all_, film, "storyboard") if film else None,  # the same, up to the storyboard
                "gates": [{"name": k, "state": g.get("state"), "date": g.get("date"), "evidence": g.get("evidence")}
                          for k, g in data["gates"].items() if isinstance(g, dict)],
                "film": film["id"] if film else None, "films": self.films_view(L, name, base, every, all_),
                "steps": self.steps_view(all_, every),
                "assets": {**fp.asset_counts(data), "pictures": Counter(fp.state_of(x) for x in fp.library_of(data) if x.get("kind") == "image")},
                "notices": fp.same_failure_notices(data, film),
                "waiting": waiting, "scenes": scenes,
                "cast": [self.cast_view(name, base, data, k, e) for k, e in (bible.get("cast") or {}).items()],
                "locations": [{"name": k, "plate": self.file_obj(name, base, guises.file(data, e))}
                              for k, e in (bible.get("locations") or {}).items()],
                "props": [{"name": k, "picture": self.file_obj(name, base, guises.file(data, e))} for k, e in (bible.get("props") or {}).items()],
                "log": [{"date": e.get("date"), "event": e.get("event")} for e in reversed(data["log"][-20:])]}

    def cast_view(self, name: str, base: Path, data: dict, who: str, entry: dict) -> dict:
        e = entry or {}
        return {"name": who, "sheet": self.file_obj(name, base, guises.file(data, e)),
                "voice": self.file_obj(name, base, e.get("voice")), "height": e.get("height"),
                "colour": e.get("colour"), "lora": e.get("lora")}

    # ---- text and files

    def text(self, name: str, rel: str, take: str = "") -> dict:
        """take: "<run>/<n>", whose prompt it is: told in the names it was made with."""
        base = self.proj_dir(name).resolve()
        res = resolve_inside(base, rel) if rel else None
        if res is None or res == base or not res.is_file() or res.suffix.lower() not in TEXT_EXT:
            raise HttpError(404, "no such file")
        rel_parts = res.relative_to(base).parts
        if any(is_hidden_part(s) for s in rel_parts):
            raise HttpError(404, "no such file")
        try:
            with open(res, "rb") as fh:
                data = fh.read(MAX_TEXT + 1)
        except OSError:
            log.exception("could not read %s", res)
            raise HttpError(500, GENERIC)
        if not take and (plan := fp.plan_at(self.load(name)[0], res)) is not None:
            return {"path": "/".join(rel_parts), "text": plan, "truncated": False}
        told = fp.idents.as_sent(cut.note_of(self.load(name)[0].data, take) if take else None, data[:MAX_TEXT], base)
        return {"path": "/".join(rel_parts), "text": told.decode("utf-8", "replace"),
                "truncated": len(data) > MAX_TEXT}

    stays_inside = staticmethod(files_.stays_inside)

    walk = staticmethod(shot_pictures.walk)

    def files(self, name: str, rel: str) -> dict:
        base = self.proj_dir(name).resolve()
        res = resolve_inside(base, rel) if rel else None
        if res is None or not res.is_dir() or any(is_hidden_part(s) for s in res.relative_to(base).parts):
            raise HttpError(404, "no such folder")
        items = [self.file_obj(name, base, str(f)) for f in self.walk(res, base)]
        return {"path": res.relative_to(base).as_posix() if res != base else "", "files": [i for i in items if i]}

    @staticmethod
    def sweep_uploads(inbox: Path) -> None:
        """Delete upload temp files that a broken upload left behind (older than an hour)."""
        cutoff = time.time() - UPLOAD_TMP_MAX_AGE
        for f in inbox.glob(".upload-*.tmp"):
            try:
                if f.is_file() and f.stat().st_mtime < cutoff:
                    f.unlink()
            except OSError:
                log.warning("could not remove stale upload file %s", f.name)

    # ---- references

    def test_state(self, merged: list[dict], who: str, route: dict) -> dict:
        hits = [e for e in merged if e.get("passed") and who in (e.get("assets") or [])]  # exact, as `check` matches
        if not hits:
            return {"state": "none", "date": None, "model": None, "route": None, "verdict": None}
        e = hits[-1]
        stale = (e.get("model"), e.get("route")) != (route.get("video"), route.get("platform"))
        return {"state": "stale" if stale else "passed", "date": e.get("date"), "model": e.get("model"),
                "route": e.get("route"), "verdict": e.get("verdict")}

    def slot_view(self, name: str, base: Path, sc: dict, kind: str) -> dict:
        sl = fp.slot("scene", sc, kind)
        ordered = sorted(sl["versions"], key=lambda v: fp.vnum(v.get("v", "")), reverse=True)
        ordered.sort(key=lambda v: v.get("v") != sl.get("current"))
        return {"current": sl.get("current"), "versions": [self.version_view(name, base, v) for v in ordered]}

    def refs(self, name: str, fid: str | None = None) -> dict:
        L, base = self.load(name)
        data = L.data
        film = self.film_of(L, name, fid)
        merged = takes.merged(self.read_log(base))
        route = data.get("route") or {}
        bible = data["bible"]
        named: set[Path] = set()

        def note(stored) -> None:
            if isinstance(stored, str) and stored.strip():
                p = Path(stored)
                try:
                    named.add((p if p.is_absolute() else base / p).resolve())
                except (OSError, ValueError):
                    pass

        cast = []
        for who, e in (bible.get("cast") or {}).items():
            row = self.cast_view(name, base, data, who, e)
            row["test"] = self.test_state(merged, who, route)
            cast.append(row)
            note(guises.file(data, e))
            note((e or {}).get("voice"))
        locations = []
        for where, e in (bible.get("locations") or {}).items():
            locations.append({"name": where, "plate": self.file_obj(name, base, guises.file(data, e)),
                              "test": self.test_state(merged, where, route)})
            note(guises.file(data, e))
        props = [{"name": n, "picture": self.file_obj(name, base, guises.file(data, e))} for n, e in (bible.get("props") or {}).items()]
        for e in (bible.get("props") or {}).values():
            note(guises.file(data, e))
        scenes = []
        for sc in fp.scenes_in_order(data):
            for kind in ("refs", "stills"):
                for v in fp.slot("scene", sc, kind)["versions"]:
                    note(v.get("path"))
            if film and sc.get("film") != film["id"]:
                continue  # its files are still not loose
            scenes.append({"id": sc["id"], "name": sc.get("name"), "refs": self.slot_view(name, base, sc, "refs"),
                           "stills": self.slot_view(name, base, sc, "stills")})
        for x in fp.library_of(data):  # a library entry's file is not loose
            note(fp.shelf.path(x))
        refs_dir = base / "refs"
        inbox, loose = [], []
        if refs_dir.is_dir():
            inbox_dir = refs_dir / "_inbox"
            if inbox_dir.is_dir() and self.stays_inside(inbox_dir, base):
                self.sweep_uploads(inbox_dir)
                inbox = [self.file_obj(name, base, str(f)) for f in self.walk(inbox_dir, base, recursive=False)]
            for f in sorted(refs_dir.iterdir(), key=lambda x: x.name.lower()):
                if (f.is_file() and not is_hidden_part(f.name) and f.name.lower() not in fp.IGNORED_FILES
                        and self.stays_inside(f, base)):
                    try:
                        if f.resolve() not in named:
                            loose.append(self.file_obj(name, base, str(f)))
                    except (OSError, ValueError):
                        pass
        return {"cast": cast, "locations": locations, "props": props, "scenes": scenes, "inbox": inbox, "loose": loose,
                "film": film["id"] if film else None}
