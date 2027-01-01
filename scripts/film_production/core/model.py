"""The film's objects over the ledger's data: Scene, Shot, Job, Character, Place, Style. Each names its properties and, for
every property, who made it: the director by hand, or a model. Each gives its brief (to_brief): what is known of it and of
everything it points to, the same words every time, no model involved. A brief goes to Claude or Gemini to be interpreted
(to_prompt); what comes back is held against the brief (Job.unsaid), and keeps the brief's marks, so a later change of any
part is known by name (Brief.changed).

The ledger's dict stays the stored truth; an object is a view of one entry. A property's maker is kept beside it in the
entry's `made_by`: {"size": "hand" | "ai"}. `fp` is the ledger module, handed in by the caller."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace

from . import film_format, guises, idents, kinds, pace, rows, tracks
from .spoken import NARRATOR
from .paid import PAID
from .paid_model import FRAMING

HAND, AI = "hand", "ai"
OLD = {"plan": AI, "director": HAND}  # `who_by`, the shots' own mark before `made_by`
NOTE = re.compile(r"^\s*\[\s*(sh\d{3,})\s*\|\s*([^\]]*)\]\s*(.*)$")
STAGED = re.compile(r"^\s*(sh\d{3,})\s*:\s*(\S.*)$")
HEAD = re.compile(r"^\s*(Purpose|Value(?: line)?|Driver|Tone|Blocking)\s*:\s*(\S.*)$", re.I)
ADDED = re.compile(r"\s*\[(?:added(?::[^\]]*)?|keyframe candidate)\]", re.I)
QUOTED = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{2,400})[\"\u201d]")
SPEAKS = re.compile(r"(?::|\b(?:says?|said|asks?|asked|whispers?|answers?|tells?|repl(?:y|ies)|shouts?|calls?|murmurs?|sings?|"
                    r"line|words))\W*$", re.I)


# ----------------------------------------------------------------------------- who made a property
def maker(row: dict, key: str) -> str | None:
    """hand | ai; None when the entry does not say."""
    made = row.get("made_by")
    said = made.get(key) if isinstance(made, dict) else None
    return said if said in (HAND, AI) else OLD.get((row.get("who_by") or {}).get(key))


def mark(row: dict, keys, who: str | None) -> None:
    """Say who made these properties; None forgets it."""
    made = {**{k: OLD[v] for k, v in (row.pop("who_by", None) or {}).items() if v in OLD}, **(row.get("made_by") or {})}
    for k in keys:
        if who is None:
            made.pop(k, None)
        else:
            made[k] = who
    if made or "made_by" in row:
        row["made_by"] = made


def _row(data: dict, path: list) -> tuple[type | None, dict | None, list]:
    """(the object's class, its entry, the rest of the path) that a change's path names; (None, None, []) for another."""
    def of(rows, ident):
        return next((x for x in rows or [] if x.get("id") == ident), None)
    kinds = {"cast": Character, "locations": Place, "props": Prop}
    if path[:1] == ["bible"] and len(path) > 2 and path[1] in kinds:
        return kinds[path[1]], (data["bible"].get(path[1]) or {}).get(path[2]), path[3:]
    if path[:1] != ["scenes"] or len(path) < 2:
        return None, None, []
    sc = of(data.get("scenes"), path[1])
    if sc and len(path) > 3 and path[2] in ("shots", "jobs"):
        return (Shot if path[2] == "shots" else Job), of(sc[path[2]], path[3]), path[4:]
    return Scene, sc, path[2:]


def stamp(data: dict, changed: list[dict], who: str, said=frozenset()) -> bool:
    """After a change: each property it wrote is now made by `who` (hand | ai). The director's stays the director's when a
    model wrote it on their word. said: (id(entry), key) of what the change itself already gave a maker. Whether any did."""
    any_ = False
    for c in changed:
        kind, row, rest = _row(data, [str(x) for x in c["path"]])
        if not isinstance(row, dict) or "after" not in c and not rest:
            continue
        keys = [rest[0]] if rest else [k for k in row if row.get(k) not in (None, "", [])]
        for k in keys:
            if k not in kind.keys() or (id(row), k) in said or (who == AI and maker(row, k) == HAND):
                continue
            blank = row.get(k) in (None, "", [])
            if maker(row, k) != (new := None if blank and who == AI else who):
                mark(row, [k], new)
                any_ = True
    return any_


def same_maker(L, data: dict, path: list[str]) -> None:
    """A property that only says a name now, where the word of an earlier one stood, is still made by who made it."""
    kind, row, rest = _row(data, path)
    if isinstance(row, dict) and rest and rest[0] in kind.keys() and not maker(row, rest[0]):
        if who := told_by(L).get(tuple(path[:len(path) - len(rest) + 1])):
            mark(row, [rest[0]], who)


def told_by(L) -> dict:
    """(path of a property) -> hand | ai, as the ledger's history tells it: for entries from before properties said so. A change that was undone
    made nothing, and an Undo made nothing either."""
    if getattr(L, "makers", None) is None:
        L.makers, log, undone = {}, L.data.get("log") or [], set()
        out = L.makers
        for e in reversed(log):  # newest first: an Undo that was undone itself lets its change stand
            if e.get("reverts") and e.get("n") not in undone:
                undone.add(e["reverts"])
        for e in log:
            if not e.get("changes") or e.get("reverts") or e.get("n") in undone:
                continue
            by = AI if e.get("by") != "director" or str(e.get("event")).startswith("shots import") else HAND
            for c in e["changes"]:
                path = [str(x) for x in c["path"]]
                kind, _, rest = _row(L.data, path)
                if kind is None:
                    continue
                if rest:
                    out[tuple(path[:len(path) - len(rest) + 1])] = by
                elif isinstance(c.get("after"), dict):
                    out.update({(*path, k): by for k, v in c["after"].items() if v not in (None, "", [])})
    return L.makers


# ----------------------------------------------------------------------------- what a plan says of its scene and shots
PLAYED_AS = {"want": "want", "changes": "turn", "reaction": "reaction", "pause": "pause", "because": "why"}  # a shot note's own parts, after its action
PLAYED = re.compile(r"\b(Want|Changes|Reaction|Pause|Because):")


def of_plan(text: str) -> tuple[dict, dict]:
    """(the scene's own words, {sh010: {"action", "want", "turn", "reaction", "pause", "why", "staging", "names", "keyframe_candidate"}}) from a plan's header, shot
    notes and floor plan."""
    head, section, scene, shots, last = True, "", {}, {}, None
    for line in text.splitlines():
        if m := re.match(r"^##\s+(.+?)\s*$", line):
            head, section, last = False, m[1].lower(), None
        elif head:
            for part in line.split(" | "):
                if m := HEAD.match(part):
                    key = {"value line": "value"}.get(m[1].lower(), m[1].lower())
                    scene.setdefault(key, ADDED.sub("", m[2]).strip())
        elif section == "shot notes":
            if m := NOTE.match(line):
                last = shots.setdefault(m[1], {})
                last.update(names=m[2].strip(), said=m[3], keyframe_candidate="[keyframe candidate]" in line.lower())
            elif last is not None and line.strip():
                last["said"] += " " + line.strip()
                last["keyframe_candidate"] |= "[keyframe candidate]" in line.lower()
        elif section == "floor plan" and (m := STAGED.match(line)):
            shots.setdefault(m[1], {})["staging"] = ADDED.sub("", m[2]).strip()
    for x in shots.values():
        said = ADDED.sub("", x.pop("said", ""))
        marks = [m for m in PLAYED.finditer(said) if re.search(r'(?:^|[.!?]["\u201d)]*)\s*$', said[:m.start()])]
        ends = [m.start() for m in marks[1:]] + [len(said)]
        parts = [("action", said[:marks[0].start()] if marks else said), *((PLAYED_AS[m[1].lower()], said[m.end():end]) for m, end in zip(marks, ends))]
        x.update({k: v.strip() for k, v in parts if v.strip()})
    return scene, shots


def spoken(text: str) -> list[str]:
    """The words in a text that somebody says: in quotation marks, after a word of saying or a colon."""
    return [m[1].strip() for m in QUOTED.finditer(text or "") if SPEAKS.search((text or "")[:m.start()])]


def flat(text: str) -> str:
    return " ".join(re.sub(r"[\u2018\u2019]", "'", text).split()).casefold()


# ----------------------------------------------------------------------------- the brief
@dataclass(frozen=True)
class Fact:
    key: str
    label: str
    value: str
    by: str | None = None
    counts: bool = True  # whether a change of it leaves behind what was written from the brief


@dataclass(frozen=True)
class Part:
    """One object in a brief. blank: the labels of what nobody has said of it yet."""
    key: str
    title: str
    facts: tuple = ()
    blank: tuple = ()
    save: str = ""  # how a fact of it is saved
    counts: bool = True  # whether a change of it leaves behind what was written from the brief

    def sha(self, first) -> str:
        return hashlib.sha1(first("\n".join(f"{f.key}={f.value}" for f in self.facts if f.counts)).encode()).hexdigest()[:12]


@dataclass(frozen=True)
class Brief:
    title: str
    parts: tuple
    data: dict = field(default_factory=dict)
    lines: dict = field(default_factory=dict)  # {scene/line: its words} of those that the text written from it names by their marks

    def marks(self) -> dict:
        """Told in first names (idents): who is called otherwise now is not who has changed. A line that the text names by its mark is told by that: the
        text says its words as they are now."""
        called = idents.in_first(self.data)

        def first(text: str) -> str:
            for key, words in self.lines.items():
                text = text.replace(f'"{words}"', key)
            return called(text)
        return {first(p.key): p.sha(first) for p in self.parts if p.counts}

    def changed(self, was: dict) -> list[str]:
        """The titles of the parts that are not what they were; one that is gone, by its key."""
        now, title = self.marks(), {p.key: p.title for p in self.parts}
        called = lambda k: idents.key_now(self.data, k)
        return [title[called(k)] for k, sha in now.items() if was.get(k) != sha] + \
            [called(k).partition(":")[2] or k for k in was if k not in now]

    def text(self) -> str:
        out = [f"# {self.title}", "", "What is marked [director] was set by hand: keep it as it stands. Everything else came "
               "from a model and is yours to make better, but a fact you decide or change is saved on its object with the "
               "command beside it, never only in what you write."]
        for p in self.parts:
            out += ["", f"## {p.title}" + (f"  (save: {p.save})" if p.save else "")]
            out += [f"- {f.label}: {f.value}" + (" [director]" if f.by == HAND else "") for f in p.facts]
            if p.blank:
                out.append(f"- Not said yet, yours to decide and save: {', '.join(p.blank)}")
        return "\n".join(out) + "\n"

    def as_json(self) -> dict:
        return {"title": self.title, "marks": self.marks(), "parts": [
            {"key": p.key, "title": p.title, "blank": list(p.blank),
             "facts": [{"key": f.key, "label": f.label, "value": f.value, "by": f.by} for f in p.facts]} for p in self.parts]}


# ----------------------------------------------------------------------------- the objects
class World:
    """Finds the objects of one loaded ledger."""

    def __init__(self, fp, L):
        self.fp, self.L, self.data = fp, L, L.data

    def scene(self, sid: str) -> "Scene":
        return Scene(self, self.fp.find_scene(self.data, sid), ("scenes", sid))

    def job(self, jid: str) -> "Job | None":
        for sc in self.data["scenes"]:
            for jb in sc["jobs"]:
                if jb["id"] == jid:
                    return Job(self, jb, ("scenes", sc["id"], "jobs", jid), self.scene(sc["id"]))
        return None

    def shot(self, shot_id: str) -> "Shot | None":
        for sc in self.data["scenes"]:
            if any(x["id"] == shot_id for x in sc["shots"]):
                return next(s for s in self.scene(sc["id"]).shots if s.id == shot_id)
        return None

    def named(self, kind: type, name: str) -> "Thing | None":
        row = (self.data["bible"].get(kind.BOOK) or {}).get(name)
        return kind(self, row, ("bible", kind.BOOK, name)) if isinstance(row, dict) else None

    def item(self, key: str) -> "Thing | None":
        """The object a thread key names: scene:s01, shot:s01_sh010, job:j1, cast:Ann, location:the hall."""
        kind, _, ident = key.partition(":")
        if kind == "scene":
            return self.scene(ident) if any(x["id"] == ident for x in self.data["scenes"]) else None
        if kind in ("shot", "job"):
            return getattr(self, kind)(ident)
        return self.named({"cast": Character, "location": Place, "prop": Prop}[kind], ident) if kind in ("cast", "location", "prop") else None


def every(fp, L):
    """Every object of a ledger that has properties of its own."""
    w = World(fp, L)
    for sc in L.data["scenes"]:
        one = w.scene(sc["id"])
        yield one
        yield from one.shots
        yield from (Job(w, jb, ("scenes", sc["id"], "jobs", jb["id"]), one) for jb in sc["jobs"])
    for kind in (Character, Place, Prop):
        yield from (kind(w, x, ("bible", kind.BOOK, n)) for n, x in (L.data["bible"].get(kind.BOOK) or {}).items() if isinstance(x, dict))


class Thing:
    """One object: a view of its entry. PROPS: (key, label, whether a blank one is worth filling)."""
    PROPS: tuple = ()
    SAVE = ""
    CALLED: tuple = ()  # what only names it: nothing written from it is behind when that changes

    def __init__(self, world: World, row: dict, path: tuple):
        self.world, self.fp, self.L, self.row, self.path = world, world.fp, world.L, row, path
        self.id = path[-1]

    @classmethod
    def keys(cls) -> tuple:
        return tuple(k for k, *_ in cls.PROPS)

    def value(self, key: str):
        return self.row.get(key)

    def words(self, key: str) -> str:
        v = self.value(key)
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return "" if v is None else ADDED.sub("", " ".join(str(v).split()))

    def by(self, key: str) -> str | None:
        """Who made the property: hand | ai; None for one that is blank and nobody's."""
        said = maker(self.row, key) or told_by(self.L).get((*self.path, key))
        return said or (AI if self.words(key) else None)

    def makers(self) -> dict:
        return {k: self.by(k) for k in self.keys()}

    def facts(self) -> list[Fact]:
        return [Fact(k, label, self.words(k), self.by(k), k not in self.CALLED) for k, label, _ in self.PROPS if self.words(k)]

    def blank(self) -> list[str]:
        """What nobody has said yet; one the director cleared by hand is meant to be empty."""
        return [label.lower() for k, label, wanted in self.PROPS if wanted and not self.words(k) and self.by(k) != HAND]

    @property
    def title(self) -> str:
        return self.id

    def part(self, key: str, more=()) -> Part:
        return Part(key, self.title, (*self.facts(), *more), tuple(self.blank()), self.save())

    def save(self) -> str:
        return ""

    def parts(self) -> list[Part]:
        return [self.part(self.id)]

    def to_brief(self) -> Brief:
        return Brief(f"Brief of {self.title}", tuple(self.parts()), self.world.data)


class Character(Thing):
    BOOK, WHAT = "cast", "cast"
    PROPS = kinds.props("cast", ("about", True), ("height", False), ("colour", False))

    def save(self) -> str:
        return f'fp {self.WHAT} {self.L.cli} set "{self.id}" --about "..."'

    def pictures(self) -> dict:
        """Its pictures, each a library entry of its own: {pictures: their ids, the one in use first; in_use: that one's id; to_make: the
        one still to be made that becomes the one in use}."""
        return self.pictures_of(guises.FIRST)

    def pictures_of(self, gid: str) -> dict:
        its, used = self.fp.pictures.of(self.fp, self.L, self.WHAT, self.id, gid)
        there = self.fp.picture_there(self.L, guises.file(self.world.data, self.row, gid))
        return {"pictures": [x["id"] for x in its], "in_use": used and used["id"],
                "to_make": None if there else (self.fp.pictures.wanted_for(self.world.data, self.WHAT, self.id, gid) or {}).get("id")}

    def looks(self) -> list[dict]:
        """Its looks, the first one in front: {id, name, about, scenes: those that have it, and its pictures}."""
        data, kind = self.world.data, self.WHAT
        in_ = {}
        for sc in data["scenes"]:
            if (gid := guises.worn(data, sc, kind, self.id)) != guises.FIRST:
                in_.setdefault(gid, []).append(sc["id"])
        return [{"id": g["id"], "name": guises.called(g), "named": bool(g.get("name")), "about": str(g.get("about") or ""), "scenes": in_.get(g["id"], []),
                 **self.pictures_of(g["id"])} for g in guises.rows(self.row)]


class Place(Character):
    BOOK, WHAT = "locations", "location"
    PROPS = kinds.props("location", ("about", True))


class Prop(Character):
    """A thing, a vehicle too: named by the shots that show it."""
    BOOK, WHAT = "props", "prop"
    PROPS = kinds.props("prop", ("about", True))


ACTING = ("want", "turn", "reaction", "pause", "windup", "impact", "details")  # how a shot is played, beside its action
DIRECTED = ("windup", "impact", "details")  # of those, what every model's prompt of the shot has to say, whatever its words


class Shot(Thing):
    CALLED = ("name",)
    # in the order the briefs' marks were made with: another order would leave every prompt behind
    PROPS = kinds.props("shot", ("name", True), ("size", True), ("lens", False), ("height", False), ("angle", False), ("move", True), ("staging", False),
                        ("location", True), ("cast", True), ("action", True), ("intent", False), ("why", False), ("cut_out", False), ("range_s", False),
                        ("beats", False), *((k, False) for k in ACTING), ("props", False))

    def __init__(self, world: World, row: dict, path: tuple, scene: "Scene"):
        super().__init__(world, row, path)
        self.scene = scene
        self.short = self.id.removeprefix(f"{scene.id}_")

    @property
    def title(self) -> str:
        return f"Shot {self.short}"

    def value(self, key: str):
        if key in ("cast", "location"):  # one that was never given them has what the plan tells
            who = self.scene.who.get(self.id) or ([], None)
            return who[key == "location"]
        v = self.row.get(key)
        if key == "beats":
            return rows.shown(self.scene.row, v)
        return " to ".join(f"{x:g}" for x in v) if key == "range_s" and isinstance(v, list) else v

    def save(self) -> str:
        return f'fp shot {self.L.cli} {self.scene.id} set {self.id} --action "..."'

    def told(self) -> list[Fact]:
        """The words of its beats, and the lines spoken in its time."""
        out = [Fact(f"beat {n}", f"Beat {n}", text) for n, text in self.scene.beats_of(self.row)]
        span = self.row.get("range_s")
        for ln in self.scene.row.get("lines") or []:
            at = ln.get("at_s")
            if isinstance(span, list) and at is not None and span[0] <= at < span[1]:
                if ln.get("who") == NARRATOR:
                    out.append(Fact(f"over {ln['id']}", "Voice-over, laid on the cut and spoken by nobody in the picture", f"\"{ln['text']}\""))
                else:
                    out.append(Fact(f"line {ln['id']}", f"{ln.get('who')} says, word for word", f"\"{ln['text']}\""))
        return out

    def speaker(self, words: str) -> str | None:
        """Who says these words in its action or a beat of it: the name before them, else the one person in the shot."""
        who = self.value("cast") or []
        for t in (self.words("action"), *(f.value for f in self.told() if f.key.startswith("beat"))):
            if (at := (t or "").find(words)) >= 0:
                said = [(m.end(), n) for n in who for m in re.finditer(rf"\b{re.escape(n)}\b", t[:at], re.I)]
                if said:
                    return max(said)[1]
        return who[0] if len(who) == 1 else None

    def says(self) -> list[str]:
        """The words somebody says in it."""
        told = self.told()
        texts = [f.value for f in told if f.key.startswith("beat")] + [self.words("action")]
        return list(dict.fromkeys([x for t in texts for x in spoken(t)]
                                  + [f.value.strip('"') for f in told if f.key.startswith("line")]))

    def parts(self) -> list[Part]:
        return [self.part(f"shot:{self.id}", self.told()), *self.scene.around([self])]


class Scene(Thing):
    CALLED = ("location",)  # each of its shots says where it is
    PROPS = kinds.props("scene", ("name", False), ("purpose", True), ("value", False), ("driver", False), ("tone", True), ("blocking", False), ("location", False),
                        ("light", False), ("sound", False), ("details", False))

    def __init__(self, world: World, row: dict, path: tuple):
        super().__init__(world, row, path)
        self._who = self._beats = None

    @property
    def title(self) -> str:
        return f"Scene {self.words('name') or self.id}"

    def save(self) -> str:
        return f'fp scene {self.L.cli} set {self.id} --tone "..."'

    def text_of(self, kind: str) -> str:
        cur = self.fp.current(self.fp.slot("scene", self.row, kind))
        try:
            return self.fp.files_.text(self.fp.files_.named(self.L.dir, cur["path"]), "replace", self.L.data) if cur else ""
        except (OSError, self.fp.files_.Outside):
            return ""

    @property
    def who(self) -> dict:
        if self._who is None:
            self._who = self.fp.casting.who_in(self.fp, self.L, self.row)
        return self._who

    @property
    def shots(self) -> list[Shot]:
        return [Shot(self.world, x, (*self.path, "shots", x["id"]), self) for x in self.row["shots"]]

    @property
    def film(self) -> dict | None:
        return next((f for f in self.L.data.get("films") or [] if f["id"] == self.row.get("film")), None)

    def beats(self) -> dict[int, str]:
        """{number: words} of the scene's beats in use."""
        if self._beats is None:
            found = {n: r["text"] for n, r in enumerate(rows.of(self.row), 1)}
            if not found:  # no list of its own: those of its plan
                found = dict(self.fp.beats_check().load_plan(self.text_of("plan"), beats_only=True).beats)
            self._beats = {n: ADDED.sub("", text).strip() for n, text in found.items()}
        return self._beats

    def beats_of(self, shot: dict) -> list[tuple[int, str]]:
        beats = self.beats()
        return [(n, beats[n]) for n in rows.numbers(self.row, shot.get("beats")) if n in beats]

    def here(self) -> list[Fact]:
        """The scene's own time of day and what lies in it."""
        v = self.fp.continuity.view(self.row)
        return [Fact(k, label, v[k]) for k, label in (("time", "Time of day"), ("scene_props", "Props nobody carries")) if v[k]]

    def look(self, kind: str, name: str) -> list[Fact]:
        """The look one of them has in this scene, where it is not the first: its name, and what differs from their own words."""
        gid = guises.worn(self.world.data, self.row, kind, name)
        g = guises.row(guises.member(self.world.data, kind, name), gid) if gid != guises.FIRST else None
        return [f for f in (Fact("look", "Look in this scene", guises.called(g), counts=False),
                            Fact("look_about", "What differs in this look", " ".join(str(g.get("about") or "").split()))) if f.value] if g else []

    def around(self, shots: list[Shot]) -> list[Part]:
        """What the shots point to: the scene, each of its people as they are in this scene, the places, the style."""
        names = lambda key: list(dict.fromkeys(x for s in shots for x in ([s.value(key)] if key == "location" else s.value(key) or []) if x))
        now_ = self.fp.continuity.view(self.row)["cast"]
        scenes = self.fp.film_scenes(self.L.data, self.film) if self.film else []
        hurt, at = self.fp.continuity.hurt(scenes), next((i for i, s in enumerate(scenes) if s["id"] == self.id), 0)
        hurt, came = hurt.get(self.id, {}), hurt[scenes[at - 1]["id"]] if at else {}
        out = [self.part(f"scene:{self.id}", self.here())]
        for n in names("cast"):
            wears = self.look("cast", n) + [Fact(f, f"{f.capitalize()} in this scene", now_[n][f]) for f in self.fp.continuity.FIELDS if (now_.get(n) or {}).get(f)]
            said = now_.get(n) or {}
            if n in hurt and not said.get("injuries"):
                wears.append(Fact("injuries", f"Injuries still on them, from {hurt[n]['name']}", hurt[n]["value"]))
            elif said.get("injuries") and n in came and not self.fp.continuity.same(said["injuries"], came[n]["value"]):
                wears.append(Fact("injuries_before", f"Injuries they come in with, from {came[n]['name']}", came[n]["value"]))
            if said.get("injuries_why"):
                wears.append(Fact("injuries_why", "Why their injuries change in this scene", said["injuries_why"]))
            if one := self.world.named(Character, n):
                out.append(one.part(f"cast:{n}", wears))
            else:
                out.append(Part(f"cast:{n}", n, tuple(wears), ("who they are",), f'fp cast {self.L.cli} add "{n}" --about "..."'))
        for n in names("location"):
            one = self.world.named(Place, n)
            out.append(one.part(f"location:{n}", self.look("location", n)) if one else
                       Part(f"location:{n}", n, (), ("what it is",), f'fp location {self.L.cli} add "{n}" --about "..."'))
        for n in names("props"):
            one = self.world.named(Prop, n)
            out.append(one.part(f"prop:{n}", self.look("prop", n)) if one else
                       Part(f"prop:{n}", n, (), ("what it is",), f'fp prop {self.L.cli} add "{n}" --about "..."'))
        style = self.style
        if style:
            out.append(Part("style", f"the style {style.get('title') or style['id']}",
                            (Fact("words", "In these words, whole", " ".join(str(style.get("words") or "").split())),)))
        return out

    @property
    def style(self) -> dict | None:
        return self.fp.styles.chosen(self.L.data, self.film)[0]

    def parts(self) -> list[Part]:
        shots = self.shots
        return [*self.around(shots), *(s.part(f"shot:{s.id}", s.told()) for s in shots)]


def guide_of(job: dict) -> dict:
    """Which guide clip a job has, as its prompts say what they were written for."""
    clip = job.get("clip") or {}
    return {"blockout": clip.get("blockout"), "sha1": clip.get("sha1")}


def other_guide(job: dict) -> str | None:
    """That the prompt in use was written for another guide clip than the one its job has, as a sentence; None where it was not. Only a new take
    made from another one has such a prompt (things.copy_job), and only its versions say what they were written for."""
    slot, now = job.get("prompt") or {}, guide_of(job)
    was = next((v.get("written_for") for v in slot.get("versions") or [] if v.get("v") == slot.get("current")), None)
    key = "sha1" if was and was["sha1"] else "blockout"
    if was is None or not now["blockout"] or was[key] == now[key]:
        return None
    if was.get("follows"):
        return f"The prompt was written for a clip that the take followed, and the guide clip is of {now['blockout']}: what it says of the video is the clip's."
    of = f"for {'another clip of ' if was['blockout'] == now['blockout'] else ''}blockout {was['blockout']}" if was["blockout"] else "without a blockout"
    return f"The prompt was written {of}, and the guide clip is of {now['blockout']}: the times and moves it names may be the earlier ones."


class Job(Thing):
    """A run of a scene's shots that one model makes in one go."""
    CALLED = ("name",)
    PROPS = kinds.props("job", ("name", True), ("target", True), ("duration_s", True))
    SETTINGS = ("quality", "aspect", "sound", "h3_mode", "h3_size", "h3_final", "steps", "h3_seed", "h3_loras")  # who set them is kept, and no prompt is written from them

    def __init__(self, world: World, row: dict, path: tuple, scene: Scene):
        super().__init__(world, row, path)
        self.scene = scene

    @property
    def title(self) -> str:
        return f"Take {self.id}"

    def save(self) -> str:
        return f"fp job {self.L.cli} {self.scene.id} set {self.id} --duration S"

    @property
    def shots(self) -> list[Shot]:
        have = {s.id: s for s in self.scene.shots}
        return [have[x] for x in self.row.get("shots") or [] if x in have]

    def times(self) -> dict[str, float]:
        """{sh010: where it starts in the job's file}."""
        return self.fp._to_film(self.L, self.scene.row, self.row).starts(self.scene.row)

    def picture(self, n: int) -> str:
        """What the prompt of the job's model calls its nth picture."""
        t = self.row.get("target")
        return self.fp.casting.HEARS[t].file_name("image", n) if t in self.fp.casting.HEARS else f"picture {n}"

    def pictures(self) -> Part:
        lib = {e["id"]: e for e in self.fp.library_of(self.L.data)}
        guides = int(bool((self.row.get("clip") or {}).get("path") or (self.row.get("inputs") or {}).get("video")))  # the blockout goes first
        n, heard, out, held = 0, 0, [], self.fp.casting.pinned(self.fp, self.L, self.scene.row, self.row)
        numbered, frames = self.fp.casting.numbered(self.row.get("target")), self.fp.casting.frames
        still = frames.standing(self.L, [lib[r["ref"]] for r in self.row.get("refs") or [] if r.get("role") == FRAMING and r.get("ref") in lib])
        for r in self.row.get("refs") or []:
            e = lib.get(r.get("ref")) or {}
            if at := held.get(r.get("ref")):
                out.append(Fact(str(r.get("ref")), f"held at {' and '.join(f'{x:g} s' for x in at)}", self.sound_words(r, e, held=True)
                                + ". It is no <Audio N> and the prompt names no file for it: say at that time who speaks, and the line word for word"))
                continue
            if r.get("role") in self.fp.casting.SOUNDS and self.row.get("target") in self.fp.casting.HEARS:
                heard += 1
                out.append(Fact(str(r.get("ref")), self.fp.casting.HEARS[self.row["target"]].file_name("audio", heard), self.sound_words(r, e)))
                continue
            of = ", ".join([*self.fp.links(e, "cast"), *self.fp.links(e, "locations"), *self.fp.links(e, "props")])
            if r.get("role") == "guide" and e.get("track") and self.row.get("target") in PAID:
                words = self.follows(e)
                out.append(Fact(str(r.get("ref")), PAID[self.row["target"]].file_name("video", words["n"]), f"{r['role']} | the {tracks.said(e['track'])} | in the prompt, word for word: {words['said']}"))
                continue
            what = (of, str(r.get("role")))
            if r.get("role") == FRAMING:  # whoever is in it, it says nothing of them
                f = e.get("frame")
                what = (FRAMING, f"shot {frames.short(self.L.data, f['shot'])}, the clip at {f['t']} s" if e.get("id") in still else "")
            if r.get("role") in numbered:
                n += 1
            name = self.picture(n) if r.get("role") in numbered else str(r.get("role"))
            if r.get("role") == "guide" and self.row.get("target") == "h3":
                guides += 1
                name = self.fp.casting.HEARS["h3"].file_name("video", guides)
            out.append(Fact(str(r.get("ref")), name, " | ".join(x for x in (*what, str(e.get("about") or "")) if x)))
        return Part("pictures", "The pictures it sends, in this order", tuple(out), () if out else ("which pictures it sends",),
                    f"fp job {self.L.cli} {self.scene.id} ref {self.id} fill")

    def follows(self, entry: dict) -> dict:
        """{n: which of the videos it sends a clip or its track is, said: what its prompt says of it (core/tracks.py)}."""
        refs, lib, m = self.row.get("refs") or [], {e["id"]: e for e in self.fp.library_of(self.L.data)}, PAID[self.row["target"]]
        guides = [r for r in refs if r.get("role") == "guide"]
        i = next(i for i, r in enumerate(guides) if r.get("ref") == entry["id"])
        first = bool((self.row.get("clip") or {}).get("path") or (self.row.get("inputs") or {}).get("video"))
        who, pics = guides[i].get("who"), [r for r in refs if r.get("role") in self.fp.casting.numbered(self.row.get("target"))]
        shown = next((k for k, r in enumerate(pics, 1) if who and r.get("role") == "character" and who in self.fp.links(lib.get(r.get("ref")) or {}, "cast")), None)
        return {"n": i + 1 + first, "said": tracks.lines(entry["track"]["kind"], m, i + 1 + first, who, shown)}

    def sound_words(self, r: dict, e: dict, held: bool = False) -> str:
        """What a sound it sends is, for its brief: a line's own recording with whose it is and its words. held: without the
        silence a short piece has behind it."""
        ln = next((x for x in self.scene.row.get("lines") or [] if x.get("clip") and x["clip"] == r.get("ref")), None)
        long = f", {e['seconds'] if held else self.fp.recordings.sent_s(e):g} s" if e.get("seconds") else ""
        if ln is None:
            return " | ".join(x for x in (", ".join(self.fp.links(e, "cast")), f"{r.get('role')}{long}", str(e.get("about") or "")) if x)
        if ln["who"] == NARRATOR:
            return f"voice-over | the recording of \"{ln['text']}\"{long}: heard over the picture, spoken by nobody in it, and no lips move to it"
        if not held and self.row.get("target") == "h3":  # pipelines/film/07-h3-local/CONTEXT.md: a loose reference, expect little of it
            return (f"{ln['who']} | the recording of the line \"{ln['text']}\"{long}: a loose reference for this voice. H3 hardly follows its "
                    f"words or its timing; with the line's time set (fp line ... --at S) it is held at its moment")
        return f"{ln['who']} | the recording of the line \"{ln['text']}\"{long}: this very voice, these words, this timing, once"

    def to_brief(self, named: list | None = None) -> Brief:
        """named: the lines its prompt names by their marks (idents.said_in), when that is not written yet."""
        if named is None:
            cur = self.fp.current(self.fp.slot("job", self.row, "prompt"))
            try:
                named = idents.said_in(self.fp.files_.stored(self.fp.files_.named(self.L.dir, cur["path"]))) if cur else []
            except (OSError, self.fp.files_.Outside, self.fp.files_.NotAPath):
                named = []
        lines = idents.lines_in(self.world.data) if named else {}
        return replace(super().to_brief(), lines={k: lines[k]["text"] for k in named if k in lines})

    def parts(self) -> list[Part]:
        form, times, shots = film_format.of_scene(self.L.data, self.scene.row), self.times(), self.shots
        own = [Fact("format", "Picture", f"{form.get('aspect') or '16:9'}, {form.get('fps') or 24} fps"),
               Fact("shots", "Shots, in this order", ", ".join(s.short for s in shots))]
        out = [self.part(f"job:{self.id}", own), *self.scene.around(shots), self.pictures()]
        for s in shots:
            at = [Fact("at", "Starts in this take at (s)", f"{times[s.short]:g}")] if s.short in times else []
            out.append(s.part(f"shot:{s.id}", [*at, *s.told()]))
        if notes := [(s, n) for s in shots for n in self.fp.timed_notes(s.row, "prompt")]:
            out.append(Part("notes", "What the director noted for this prompt, each at its moment", tuple(
                Fact(f"{s.id}/{n['id']}", f"Shot {s.short}" + (f", {n['t']:g} s into it" if "t" in n else ""), n["text"], HAND) for s, n in notes), counts=False))
        if locks := self.fp.locks_for_job(self.L, self.row):
            held = {k["id"]: k for k in self.L.data.get("locks") or []}
            out.append(Part("locks", "Words that go in exactly as they are", tuple(
                Fact(k["id"], k["title"] or k["kind"], " ".join(str(held[k["id"]].get("text") or "").split()), HAND) for k in locks)))
        kept = [x for x in self.L.data.get("learnings") or [] if x.get("state") == "kept"][-10:]
        if kept:
            out.append(Part("learned", "What the director has said before", tuple(
                Fact(x["id"], x["id"], " ".join(str(x.get("text") or "").split())) for x in kept), counts=False))
        return out

    def to_prompt(self) -> str:
        """What Claude or Gemini is given to write this job's prompt from: the brief, and what the prompt must hold."""
        sent = {r.get("ref") for r in self.row.get("refs") or []} - {None}
        contract = self.fp.load_targets().TARGETS.get(self.row.get("target"), {}).get("stage")
        return self.to_brief().text() + "\n".join([
            "", "## What to write", "One prompt for this take, by its model's own contract"
            + (f" ({contract})" if contract else "") + ", from this brief alone. The performance, "
            "the light and the wording are yours; these must be in it:",
            "- every shot, in this order, each at its own time;", "- every picture by its label, and what it is for;",
            *(["- what the video it follows is, in the words given with it: the motion is the video's, so do not tell the moves again;"]
              if any(r.get("role") == "guide" and r.get("ref") in {e["id"] for e in self.fp.library_of(self.L.data) if e.get("track")} for r in self.row.get("refs") or []) else []),
            "- every spoken word, exactly;",
            *(["- what the director noted for this prompt, each at its moment;"] if any(self.fp.timed_notes(s.row, "prompt") for s in self.shots) else []),
            *(["- every recording of a line by its label: who says it and when, that the words are heard as they are recorded, once, and that the lips follow them;"]
              if any(x.get("clip") in sent and x.get("who") != NARRATOR for x in self.scene.row.get("lines") or []) else []),
            *(["- for a voice-over: that nobody in the picture speaks it. Its words stay out of the prompt unless its recording is sent, and whoever is seen "
               "then keeps their lips from forming words;"] if any(f.key.startswith("over ") for s in self.shots for f in s.told()) else []),
            *(["- what each shot says of its acting (want, what changes, reaction), as what the face, eyes, hands and body do and when, never as a feeling;"]
              if any(s.words(k) for s in self.shots for k in ACTING[:3]) else []),
            *(["- each wind-up and each impact, in its own shot, with its times, its shape and its colours;"]
              if any(s.words(k) for s in self.shots for k in DIRECTED[:2]) else []),
            *(["- what must be seen, of the scene and of each shot: what holds, which hand, what is there and what is gone;"]
              if self.scene.words("details") or any(s.words("details") for s in self.shots) else []),
            *(["- the scene's light and its sounds;"] if self.scene.words("light") or self.scene.words("sound") else []),
            *(["- every pause, at its place and with its length in seconds: what stops, and the one small thing that still moves;"]
              if any(s.words("pause") for s in self.shots) else []), "- the art style's words, whole, when there is one, and every locked text.",
            f"Register it: fp art {self.L.cli} {self.id} prompt add -. It is then held against this brief, and what it leaves out is said.", ""])

    def unsaid(self, text: str | None) -> list[str]:
        """What the brief holds and a prompt of the job leaves out, as words: a shot, a spoken line, the style."""
        if not text or self.chained():
            return []
        said, out, shots, times = flat(text), [], self.shots, self.times()
        timed = [x[3] for x in self.fp.sibling("prompt_lint").timed_shots(text)] if (m := PAID.get(self.row.get("target"))) and m.timed else []
        if len(shots) > 1 and len(timed) != len(shots):  # a time range for each shot tells them all, also when a length changed since
            for i, s in enumerate(shots, 1):
                at = times.get(s.short)
                clock = [] if at is None else [f"{int(at) // 60:02d}:{at % 60:06.3f}", f"{int(at) // 60}:{at % 60:04.1f}"]
                if not (re.search(rf"\bshot\s*{i}\b", said) or s.short in said or any(c in said for c in clock)
                        or any(abs(at - t) < 0.06 for t in timed if at is not None)):
                    out.append(f"shot {s.short}")
        still = [s for s in shots if s.words("pause")]
        if still and not pace.STILL.search(text):
            out += [f"the pause of shot {s.short}" for s in still]
        out += [f"the words \"{x}\"" for s in shots for x in s.says() if flat(x).strip(" .!?,") not in said]
        words = str((self.scene.style or {}).get("words") or "")
        if words.strip() and flat(words).strip(" .") not in said:
            out.append("the art style's words")
        return list(dict.fromkeys(out))

    def chained(self) -> bool:
        """Whether its prompt is a chain's, in blocks of its own."""
        return ((self.row.get("h3") or {}).get("continuity") or (self.scene.row.get("motion") or {}).get("mode")) == "chain"

    def gaps(self) -> dict:
        """casting.gaps with what the prompt leaves out of the brief: {"unsent", "unnamed", "unsaid", "lines"}."""
        out = {**self.fp.casting.gaps(self.fp, self.L, self.scene.row, self.row), "unsaid": []}
        reg = self.fp.load_targets()
        hand = reg.read_job_json(self.L, self.row)
        if hand is None or not reg.by_hand(hand):
            out["unsaid"] = self.unsaid(self.fp.prompt_text(self.L, self.row)[0])
        if out["unsaid"]:
            out["lines"] = [*out["lines"], f"The prompt leaves out {', '.join(out['unsaid'])}."]
        return out

    def behind(self) -> list[str]:
        """What changed since the prompt in use was written, by name; [] when nothing did or it does not say."""
        cur = self.fp.current(self.fp.slot("job", self.row, "prompt"))
        was = (cur or {}).get("brief")
        return [*(self.to_brief().changed(was) if isinstance(was, dict) else []), *(["the blockout"] if other_guide(self.row) else [])]
