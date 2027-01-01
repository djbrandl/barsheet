"""Where each thing of a world stands, what is still missing, and what comes next: worked out here and nowhere else. fp says
it on the command line, the desk's server sends it with every read and every save, and the pages draw it.

A state is one of its kind's own (kinds.STATES): the first there that holds. A need is one thing somebody has to do, in the order
of the work; the first that is not passed is what comes next. `live` is what the ledger cannot know and the desk does: {job id:
(state, why)} of the runs that are going, queued, failed, sent without an answer, or paid for and not here (LIVE). `fp` is the
ledger's module, handed in by the caller: this one imports nothing of it."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from . import cut, cuts, guises, kinds, names, rehearsals, rows, shelf, versions

LIVE = ("going", "no_answer", "unfetched", "failed", "queued")
GOING = ("going", "no_answer", "unfetched", "failed")  # one that is lined up is begun by nobody but the director
ASKS = {"failed": ("look", "failed"), "no_answer": ("look", "was sent, and no answer came yet"), "unfetched": ("fetch", "made a version that is paid for and not here yet")}
GUIDES = ("stills", "previs", "blockout")


@dataclass(frozen=True)
class Need:
    """key: the thing it is about. act: what is to be done with it: watch | look | fetch | write | add | make | picture | voice |
    start | finish. rung: the ledger's own word for that part of the work. passed: still missing, and no longer what comes next,
    since the film went on without it."""
    rung: str
    act: str
    key: str
    words: str
    why: str = ""
    scene: str | None = None
    film: str | None = None
    passed: bool = False


class Things:
    """One read of a loaded ledger. Each scene is worked out once."""

    def __init__(self, fp, L, live: dict | None = None):
        self.fp, self.L, self.data, self.live = fp, L, L.data, live or {}
        self.names = names.book(self.data)
        self._kept: dict = {}

    def _once(self, what: str, ident, make):
        if (what, ident) not in self._kept:
            self._kept[what, ident] = make()
        return self._kept[what, ident]

    def call(self, key: str) -> str:
        """A thing in a sentence: with its scene, in a film that has several."""
        x = self.names.get(key) or {}
        mine = next((sc for sc in self.data["scenes"] if sc["id"] == x.get("scene")), None)
        return names.in_words(self.names, key, mine is not None and sum(sc.get("film") == mine.get("film") for sc in self.data["scenes"]) > 1)

    def now(self, jid: str) -> str | None:
        return (self.live.get(jid) or (None,))[0]

    # ------------------------------------------------------------------------- what a scene is made of
    def beats(self, sc: dict) -> dict[int, str]:
        """{number: words} of the beats in use."""
        return self._once("beats", sc["id"], lambda: self.fp.model.World(self.fp, self.L).scene(sc["id"]).beats())

    def shown(self, sc: dict) -> set[int]:
        """The numbers of the beats some shot shows."""
        return self._once("shown", sc["id"], lambda: {n for sh in sc["shots"] for n in rows.numbers(sc, sh.get("beats"))})

    def loose(self, sc: dict) -> list[int]:
        """The beats no shot shows; none while no shot says which it shows."""
        shown = self.shown(sc)
        return [n for n in self.beats(sc) if n not in shown] if shown or not sc["shots"] else []

    def no_beats(self, sc: dict) -> bool:
        """Whether it has shots and no beats: begun from a video, a blockout or by hand."""
        return bool(sc["shots"]) and not self.beats(sc) and not self.fp.in_use(self.fp.slot("scene", sc, "beats"))

    def who(self, sc: dict) -> dict:
        return self._once("who", sc["id"], lambda: self.fp.casting.who_in(self.fp, self.L, sc))

    def pictured(self, key: str) -> bool:
        """Whether somebody or some place has a picture whose file is there."""
        kind, _, name = key.partition(":")
        return self._once("pictured", key, lambda: self.fp.picture_there(self.L, guises.file(self.data, (self.data["bible"].get(self.fp.OWNED[kind][0]) or {}).get(name))))

    def seen_in(self, sc: dict, shot_id: str) -> list[str]:
        """The keys of who and where a shot shows."""
        cast, place = self.who(sc).get(shot_id) or ([], None)
        return [*(f"cast:{n}" for n in cast), *([f"location:{place}"] if place else []),
                *(f"prop:{n}" for sh in sc["shots"] if sh["id"] == shot_id for n in guises.props_of(sh))]

    def off(self, sc: dict) -> set[str]:
        """The shots that were left out of the cut."""
        return self._once("off", sc["id"], lambda: cut.left_off(self.data, sc, sc["shots"]))

    def on(self, sc: dict, shot_id: str):
        """(run, take) of what the cut shows for a shot, or None."""
        return self._once("on", shot_id, lambda: cut.on_the_cut(self.data, sc, shot_id))

    def open_shots(self, sc: dict) -> list[str]:
        """The shots the cut still lacks: with no picked take that shows them, and not left out by hand. All the work is for these."""
        return self._once("open", sc["id"], lambda: [
            sh["id"] for sh in sc["shots"] if sh["id"] not in self.off(sc) and not self.on(sc, sh["id"])])

    def waits(self, sc: dict, jb: dict) -> list[dict]:
        """The take of a run that waits for the director's word: a list of one or none (cut.to_pick)."""
        return self._once("waits", jb["id"], lambda: cut.to_pick(self.data, sc, jb))

    def changed_since(self, sc: dict, jb: dict) -> list[str]:
        """What of a run is new since its newest video, in the director's words."""
        return self._once("changed", jb["id"], lambda: versions.changed_since(self.fp, self.L, sc, jb))

    # ------------------------------------------------------------------------- where each thing stands
    def take(self, sc: dict, jb: dict, t: dict) -> str:
        said = cut.verdict(self.data, sc, jb, t) or "pending"
        if said == "rejected":
            return "aside"
        if cut.no_video(t):
            return "failed"
        if said == cut.PICKED:
            on = any(p["take"] == cuts.ref(jb, t) and cut.shows(sc, t, p["shot"]) for p in cuts.pieces(cuts.of(self.data, sc), sc["id"]))
            return "in_cut" if on else "not_shown"
        if said == cut.WAS_PICKED:
            return "was_in_cut"
        return "rehearsal" if jb.get("rehearses") else "waits" if any(x is t for x in self.waits(sc, jb)) else "not_picked"

    def job(self, sc: dict, jb: dict) -> str:
        if jb.get("archived"):
            return "archived"
        if (now := self.now(jb["id"])) in LIVE:
            return now
        last = jb["takes"][-1] if jb["takes"] else {}
        if last and self.take(sc, jb, last) == "failed":
            return "failed"
        if self.waits(sc, jb):
            return "waits"
        if not any(x is jb for x in cut.standing(self.data, sc)):
            return "replaced"
        if t := cut.picked_take(self.data, sc, jb):
            if self.take(sc, jb, t) == "in_cut":
                return "part" if set(jb.get("shots") or []) & set(self.open_shots(sc)) else "in_cut"
            return "replaced" if jb.get("shots") else "none_picked"
        if cut.videos(jb):
            return "rehearsal" if jb.get("rehearses") else "none_picked"
        return "no_video" if jb.get("target") == self.fp.OWN else "ready" if self.fp.has_words(jb) else "no_prompt"

    def owns(self, rid: str) -> list[tuple[str, str]]:
        """Who and where a picture of the library is of."""
        e = next((x for x in self.data.get("library") or [] if x.get("id") == rid and x.get("kind") != "audio"), {})
        return [*(("cast", n) for n in self.fp.links(e, "cast")), *(("location", n) for n in self.fp.links(e, "locations")), *(("prop", n) for n in self.fp.links(e, "props"))]

    def dated(self, sc: dict, jb: dict) -> list[str]:
        """Whom a run sends an earlier picture of, by name: another one is in use now."""
        sent = [r.get("ref") for r in jb.get("refs") or [] if r.get("role") in ("character", "location", "prop")]
        now = {x: (e or {}).get("id") for rid in sent for x in self.owns(rid) for e in [self.fp.casting.pictured(self.fp, self.L, sc, *x)]}
        return [x[1] for x, rid in now.items() if rid and rid not in sent]

    def news(self, sc: dict, jb: dict) -> str:
        """What a run would send now and its newest video was not made with, and whose picture is an earlier one; "" when nothing."""
        if jb.get("archived"):
            return ""
        told = [f"It sends an earlier picture of {names.listed(old)}"] if (old := self.dated(sc, jb)) else []
        if new := self.changed_since(sc, jb):
            told.append(f"New since {kinds.KINDS['take'][0]} {cut.videos(jb)[-1].get('n')}: {names.listed(new)}")
        return ". ".join(told)

    def shot(self, sc: dict, sh: dict) -> str:
        if any(cut.holds(sc, jb, sh["id"]) and cut.shows(sc, t, sh["id"]) for jb in sc["jobs"] for t in self.waits(sc, jb)):
            return "waits"
        if sh["id"] in self.off(sc):
            return "left_out"
        if self.on(sc, sh["id"]):
            return "in_cut"
        return "has_run" if cut.shot_job(self.data, sc, sh["id"]) else "no_run"

    @staticmethod
    def filmed_by(sc: dict) -> list[dict]:
        """The runs of a scene that are not archived."""
        return [jb for jb in sc["jobs"] if not jb.get("archived")]

    def line(self, sc: dict, ln: dict) -> str:
        if self.fp.line_heard(self.data, sc, ln):
            return "recorded"
        if self.fp.line_sounds(self.data, sc, ln["id"]):
            return "changed"
        return "in_take" if self.said_in_take(sc, ln) else "not_recorded"

    def said_in_take(self, sc: dict, ln: dict) -> bool:
        """Whether a run with a sound of its own has the words of a line in its prompt: the model says them."""
        flat = self.fp.model.flat
        text = lambda jb: self._once("prompt", jb["id"], lambda: flat(self.fp.prompt_text(self.L, jb)[0] or ""))  # noqa: E731
        return bool(ln.get("text")) and any(jb.get("sound") is not False and flat(ln["text"]).strip(" .,!?") in text(jb) for jb in cut.standing(self.data, sc))

    def scene(self, sc: dict) -> str:
        """The state its first need gives it; being made, while a run of it is. A parked one is asked for nothing."""
        if sc.get("parked"):
            return "parked"
        need = next((n for n in self.needs_of(sc) if not n.passed), None)
        if need and need.act in ("watch", "look", "fetch"):
            return "failed" if need.act == "look" and any(f"job:{jb['id']}" == need.key and self.job(sc, jb) == "failed" for jb in sc["jobs"]) else "waits"
        if any(self.now(jb["id"]) == "going" for jb in rehearsals.runs(sc)):
            return "going"
        if need is None:
            return "in_cut" if self.filmed_by(sc) else "open"
        return {"beats": "no_beats", "plan": "open" if sc["shots"] else "no_shots"}.get(need.rung, "open")

    # ------------------------------------------------------------------------- what is missing
    def waiting(self, sc: dict) -> list[Need]:
        """What only the director can settle: takes, the newest of a run first, then runs that failed or did not come back."""
        def rows():
            out, at = [], {"scene": sc["id"], "film": sc.get("film")}
            for jb in sc["jobs"]:
                for t in reversed(self.waits(sc, jb)):
                    key = f"take:{jb['id']}/{t.get('n')}"
                    out.append(Need("take", "watch", key, f"{self.call(key)} is ready to review", **at))
            for jb in rehearsals.runs(sc):  # a rehearsal that failed is said on its own page: the film does not wait for it
                state, why = self.live.get(jb["id"]) or (None, "")
                if state is None and jb["takes"] and self.take(sc, jb, jb["takes"][-1]) == "failed":
                    state = "failed"
                if state in ASKS:
                    act, words = ASKS[state]
                    out.append(Need("draft", act, f"job:{jb['id']}", f"{self.call('job:' + jb['id'])} {words}", why or "", **at))
            return out
        return self._once("waiting", sc["id"], rows)

    def needs_of(self, sc: dict) -> list[Need]:
        return [] if sc.get("parked") else [*self.waiting(sc), *self.work(sc)]

    def work(self, sc: dict) -> list[Need]:
        """What the scene still needs beside what waits for the director, in the order of the work."""
        return self._once("work", sc["id"], lambda: self._work(sc))

    def _work(self, sc: dict) -> list[Need]:
        fp, out = self.fp, []
        key = f"scene:{sc['id']}"
        jobs, open_ = fp.ladder_jobs(self.data, sc), self.open_shots(sc)
        begun = any(cut.videos(jb) for jb in rehearsals.runs(sc))  # the scene is past its preparation
        has = lambda rung: fp.in_use(fp.slot("scene", sc, rung))  # noqa: E731

        def need(rung, act, about, words, why="", passed=False):
            out.append(Need(rung, act, about, words, why, sc["id"], sc.get("film"), passed))

        if not sc["shots"] and not jobs:
            if not self.beats(sc) and not has("beats"):
                need("beats", "write", key, f"{self.call(key)} has no beats")
            if not has("plan"):
                need("plan", "add", key, f"{self.call(key)} has no shots")
        if self.no_beats(sc):  # the film went on without them
            need("beats", "write", key, f"{self.call(key)} has no beats", passed=True)
        for n in self.loose(sc) if sc["shots"] else ():
            need("plan", "add", f"beat:{sc['id']}/{n}", f"Beat {n} of {self.call(key)} has no shot", passed=bool(self.filmed_by(sc)))
        if sc.get("track") in ("quick", "full"):  # said by the plan or the director: a scene made by hand asks for no guide
            for rung in GUIDES:
                if rung in fp.ladder(sc) and not has(rung) and (open_ or not sc["shots"]):
                    need(rung, "make", key, f"{self.call(key)} has no {fp.RUNG_WORDS[rung]}", passed=begun)
        if not has("refs"):
            made = {s for jb in jobs if cut.videos(jb) for s in jb.get("shots") or []}
            for k in dict.fromkeys(k for s in open_ for k in self.seen_in(sc, s)):
                if not self.pictured(k):
                    need("refs", "picture", k, f"{self.call(k)} has no picture",
                         passed=all(s in made for s in open_ if k in self.seen_in(sc, s)))
        bare = [s for s in open_ if cut.shot_job(self.data, sc, s) is None]
        if bare or not sc["shots"] and not jobs:
            one = f"shot:{bare[0]}" if len(bare) == 1 else key
            need("prompt", "add", one, f"{self.call(one)} has no take" if one != key or not jobs else f"{len(bare)} shots of {self.call(key)} have no take",
                 passed=not sc["shots"] and bool(out))
        for jb in jobs:
            k, mine = f"job:{jb['id']}", [s for s in open_ if cut.shot_job(self.data, sc, s) is jb]
            if jb.get("shots") and not mine or self.now(jb["id"]) in GOING or self.waits(sc, jb):
                continue  # nothing of it is missing, it is on its way, or it waits for a word
            if jb["takes"] and self.take(sc, jb, jb["takes"][-1]) == "failed":
                continue
            if self.now(jb["id"]) == "queued":
                need("draft", "start", k, f"{self.call(k)} is queued and not started")
            elif not fp.has_words(jb):
                need("prompt", "write", k, f"{self.call(k)} has no prompt")
            elif not cut.videos(jb):
                need("draft", "start", k, f"{self.call(k)} waits for your video" if jb.get("target") == fp.OWN else f"{self.call(k)} has no video yet")
            elif not (t := cut.picked_take(self.data, sc, jb)):
                need("final", "start", k, f"No version of {self.call(k)} is final")
            elif mine:
                shots = self.call(f"shot:{mine[0]}") if len(mine) == 1 else f"{len(mine)} of its shots"
                need("final", "start", k, f"{self.call(k)} needs a new version", f"{shots} {'is' if len(mine) == 1 else 'are'} not in Version {t.get('n')}.")
        return out

    def coming(self, scenes: list[dict]) -> list[str]:
        """The runs that are being made: they stand between the scenes and the end, and nobody has to do a thing."""
        return [jb["id"] for sc in scenes for jb in rehearsals.runs(sc) if self.now(jb["id"]) == "going"]

    def voices(self, scenes: list[dict]) -> list[Need]:
        """Who speaks and is heard nowhere yet: missing, and never what comes next."""
        out = {}
        for sc in scenes:
            for ln in sc.get("lines") or []:
                k = f"cast:{ln.get('who')}"
                if k not in out and ln.get("who") in (self.data["bible"].get("cast") or {}) and not self.fp.line_voice(self.data, ln) \
                        and self.line(sc, ln) == "not_recorded":
                    out[k] = Need("refs", "voice", k, f"{self.call(k)} speaks and has no voice", "", sc["id"], sc.get("film"), True)
        return list(out.values())

    def texts(self, film: dict) -> list[Need]:
        """The idea and the script; passed once what comes after them is there without them."""
        fp = self.fp
        begun = any(fp.in_use(fp.slot("scene", sc, "beats")) or sc["shots"] or sc["jobs"] for sc in fp.film_scenes(self.data, film))
        there = {kind: bool(fp.in_use(fp.slot("film", film, kind))) for kind in ("story", "script")}
        past = {"story": begun or there["script"], "script": begun}  # what is written from it is there
        return [Need(kind, "write", f"film:{film['id']}", f"The film has no {word} yet", film=film["id"], passed=past[kind])
                for kind, word in (("story", "idea"), ("script", "script")) if not there[kind]]

    def drafts(self, film: dict) -> int:
        """How many of the takes on the film's cut were made as drafts."""
        return len({(jb["id"], t.get("n")) for sc in self.fp.film_scenes(self.data, film) for sh in sc["shots"]
                    if (at := self.on(sc, sh["id"])) for jb, t in [at] if t.get("grade") == "draft"})

    def needs(self, film: dict) -> list[Need]:
        """Everything the film still needs: what waits for the director in any scene, its texts, then scene after scene, then its
        end. One said to be finished has nothing next but a take that came since."""
        def rows():
            fid, scenes = film["id"], self.fp.film_scenes(self.data, film)
            work = self.texts(film)
            if not scenes:
                work.append(Need("beats", "add", f"film:{fid}", "Every scene of the film is parked" if self.fp.film_scenes(self.data, film, parked=True)
                                 else "The film has no scenes", film=fid))
            seen = set()
            for sc in scenes:
                for n in self.work(sc):  # somebody without a picture is said once, not once a scene
                    if n.act != "picture" or n.passed or n.key not in seen:
                        work.append(n)
                        seen |= {n.key} if n.act == "picture" and not n.passed else set()
            work += self.voices(scenes)
            if (cuts.finished(film) or {}).get("state") == "passed":
                work = [Need(**{**vars(n), "passed": True}) for n in work]
            elif all(n.passed for n in work) and not self.coming(scenes):
                n = self.drafts(film)
                work.append(Need("finish", "finish", f"film:{fid}", "Every shot is in the cut",
                                 f"{n} {'version is a draft' if n == 1 else 'versions are drafts'}. Make {'it' if n == 1 else 'them'} again as "
                                 f"{'a final' if n == 1 else 'finals'}, or finish the film as it is." if n else "", film=fid))
            return [n for sc in scenes for n in self.waiting(sc)] + work
        return self._once("needs", film["id"], rows)

    def next(self, film: dict, picks: bool = True) -> Need | None:
        """picks False: what comes next beside what waits for the director."""
        return next((n for n in self.needs(film) if not n.passed and (picks or n.act not in ("watch", "look", "fetch"))), None)

    def next_of_world(self, picks: bool = True) -> Need | None:
        """The first need of any film, what waits for the director before the rest; a world with no film needs one."""
        films, strays = self.fp.films_in_order(self.data), self.fp.orphan_scenes(self.data)
        if not films and not strays:
            return Need("story", "add", "project", "It has no film yet")
        found = [n for f in films if (n := self.next(f, picks))] + [n for sc in strays for n in self.needs_of(sc) if not n.passed]
        return next((n for n in found if picks and n.act in ("watch", "look", "fetch")), found[0] if found else None)

    def said(self, n: Need | None) -> dict | None:
        """A need as the pages have it, with the step it belongs to."""
        return None if n is None else {**asdict(n), "step": self.fp.step_key(self.fp.step(n.rung))}

    # ------------------------------------------------------------------------- the six steps
    def steps(self, film: dict) -> dict[str, str]:
        """{step: done | current | open | skipped | ahead}. done: nothing of it is missing. open: begun, and something is. skipped: the
        film went on without it."""
        keys, need = list(self.fp.STEP_NAMES), self.next(film)
        at = len(keys) if need is None and not self.coming(self.fp.film_scenes(self.data, film)) \
            else keys.index(self.fp.step_key(self.fp.step(need.rung if need else "draft")))
        lacks = {self.fp.step_key(self.fp.step(n.rung)): n.passed for n in sorted(self.needs(film), key=lambda n: not n.passed)}
        out = {}
        for i, k in enumerate(keys):
            passed = lacks.get(k)
            text = k in ("idea", "script")
            out[k] = "current" if i == at else "skipped" if text and passed else "ahead" if text and passed is False else \
                "done" if (i < at or text) and passed is not False else "open" if i < at else "ahead"
        return out

    # ------------------------------------------------------------------------- all of it, for a page
    def book(self) -> dict:
        """names.book, with where each thing stands: {key: {n, name, own, scene, state, why, locked}}. A beat, somebody, a place, a style and a look
        are in it too."""
        out, bible = {k: dict(x) for k, x in self.names.items()}, self.data["bible"]

        def put(key, state, why=""):
            if key in out:
                out[key].update({"state": state, **({"why": why} if why else {})})

        for sc in self.data["scenes"]:
            sid = sc["id"]
            first = next((n for n in self.needs_of(sc) if not n.passed), None)
            put(f"scene:{sid}", self.scene(sc), first.words if first else "")
            for sh in sc["shots"]:
                put(f"shot:{sh['id']}", self.shot(sc, sh))
            loose = set(self.loose(sc)) if sc["shots"] else set(self.beats(sc))
            for n, words in self.beats(sc).items():
                out[f"beat:{sid}/{n}"] = {"n": n, "name": names.short(words), "own": False, "scene": sid, "state": "no_shot" if n in loose else "has_shot"}
            for jb in sc["jobs"]:
                put(f"job:{jb['id']}", self.job(sc, jb), (self.live.get(jb["id"]) or (None, ""))[1] or self.news(sc, jb))
                for t in jb["takes"]:
                    put(f"take:{jb['id']}/{t.get('n')}", self.take(sc, jb, t))
            for ln in sc.get("lines") or []:
                put(f"line:{sid}/{ln['id']}", self.line(sc, ln))
            for x in cuts.named(self.data, sc):
                put(f"audio:{sid}/{x['id']}", "muted" if x.get("mute") else "in_cut")
        for kind in self.fp.OWNED:
            for name in bible.get(self.fp.OWNED[kind][0]) or {}:
                key = f"{kind}:{name}"
                out[key] = {"n": None, "name": name, "own": True, "scene": None, "state": "has_picture" if self.pictured(key) else "no_picture"}
        sent = {r.get("ref") for sc in self.data["scenes"] for jb in sc["jobs"] for r in jb.get("refs") or []}
        faces = {g.get("picture") for *_, g in guises.every(self.data)}
        heard = {ln.get("clip") for sc in self.data["scenes"] for ln in sc.get("lines") or []}
        sent |= heard | {(e.get("cut_from") or {}).get("ref") for e in self.data.get("library") or [] if e["id"] in heard}  # what lines are cut from
        for e in self.data.get("library") or []:
            if e.get("kind") == "model" and self.fp.picture_there(self.L, shelf.path(e)):
                continue  # whether a 3D scene has it is not in the ledger
            put(f"library:{e['id']}", ("to_choose" if shelf.to_choose(e) else "not_made") if shelf.to_make(e) else "missing" if not self.fp.picture_there(self.L, shelf.path(e)) else
                "in_use" if e["id"] in sent or e["id"] in faces else "not_in_use")
        for k in self.data.get("locks") or []:
            put(f"lock:{k['id']}", "in_use" if any(self.fp.lock_goes(self.data, k, jb) for sc in self.data["scenes"] for jb in sc["jobs"]) else "not_in_use")
        for kind, uses in (("style", self.fp.style_uses), ("look", self.fp.look_uses)):
            for x in self.data.get(f"{kind}s") or []:
                out[f"{kind}:{x['id']}"] = {"n": None, "name": x.get("title") or kinds.KINDS[kind][0], "own": True, "scene": None,
                                            "state": "in_use" if uses(self.data, x["id"]) else "not_in_use"}
        for kind, rows in (*((k, (bible.get(self.fp.OWNED[k][0]) or {}).items()) for k in self.fp.OWNED),
                           *((k, [(x["id"], x) for x in self.data.get(at) or []]) for k, at in (("library", "library"), ("lock", "locks")))):
            for ident, x in rows:
                if (x or {}).get("state") == "locked" and f"{kind}:{ident}" in out:
                    out[f"{kind}:{ident}"]["locked"] = True
        for f in self.data.get("films") or []:
            need = self.next(f)
            for c in f.get("cuts") or []:
                put(f"cut:{f['id']}/{c['id']}", "finished" if (c.get("finished") or {}).get("state") == "passed" else "in_use" if c["id"] == f.get("cut") else "not_in_use")
            put(f"film:{f['id']}", "finished" if (cuts.finished(f) or {}).get("state") == "passed" else "open", need.words if need else "")
        return out
