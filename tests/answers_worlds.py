"""The worlds answers.py asks about, built new in a temp folder by every run. Nothing here is a real film."""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import struct
import zlib
from pathlib import Path


def touch(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def png(w: int, h: int) -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\0" * (h * (w * 3 + 1)))) + chunk(b"IEND", b""))


def clip(name: str, seconds: int) -> bytes:
    """A stand-in video or sound: the stand-in ffprobe reads its length and whether it has sound from its first line."""
    return f"clip {seconds} {name}\n".encode() + bytes(range(200))


def led(world: Path) -> dict:
    return json.loads((world / "production.json").read_text(encoding="utf-8"))


def put(world: Path, data: dict) -> None:
    (world / "production.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def job_of(data: dict, jid: str) -> dict:
    return next(j for sc in data["scenes"] for j in sc["jobs"] if j["id"] == jid)


class Hand:
    """fp and takes typed for one world, each a minute after the last; a refusal ends the build with its words."""

    def __init__(self, P, world: Path):
        self.P, self.world = P, world

    def _do(self, main, argv) -> str:
        self.P.tick()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = main([str(x) for x in argv])
        if code not in (0, None):
            raise RuntimeError(f"the world {self.world.name} could not be built: {' '.join(map(str, argv))}\n{out.getvalue()}")
        return out.getvalue()

    def __call__(self, cmd, *argv) -> str:
        return self._do(self.P.fp.main, [cmd, self.world, *argv])

    def log(self, *argv) -> str:
        return self._do(self.P.takes.main, ["log", self.world, *argv])


PLAN = """SCENE 2 — Two passengers | clip 9 s | Intro @ 180 BPM (bar = 1.0 s) | intensity: low
Location: subway car
Track: quick
Purpose: This scene exists so that the audience meets the old woman.
Value: calm (+) -> dread (-) | Driver: the commuter wants quiet | Tone: menace | Type: drama
Blocking: commuter frame left, old woman frame right; never swap sides

## Structure
D1. sits — setup — intro — frame power: commuter — beats 1-2
D2. turns — turn — intro — frame power: old woman — beats 3-4
TURN = D2

## Beats
1. The commuter sits alone in the car.
2. The lights die. [added]
3. The old woman is beside him.
4. She has no eyes.

Count: 4 beats

## Shots
| id | beats | size | lens | height | move | dur | intent | cut |
|---|---|---|---|---|---|---|---|---|
| sh010 | 1-2 | medium | 35 | eye | HOLD | 3 | neutral | as the lights die: hard cut |
| sh020 | 3 | cu | 50 | eye 1.2m | HOLD | 3 | the turn | hard cut |
| sh030 | 4 | cu | 50 | eye 1.2m | HOLD | 3 | her empty eyes are the scene | held to the end of the clip |

## Floor plan
Action line: commuter to old woman; every camera stays on the window side.
Journeys: nobody travels.
Cameras: sh010 2 m from the bench at eye height; sh020 1 m from her face; sh030 the same.

## Runtime
Total: 9 s | Beats: 4 | Per beat: 2.25 s | Budget: 1.6-1.9 s per beat

## Shot notes
[sh010 | ALONE] He sits frame left. Because: the setup.
[sh020 | EYES] She fills the frame. Because: the turn.
[sh030 | NONE] She looks. Because: the button.

## Ledger and checks
Signature moves used: none
Mode: sheet
Rhythm check: pass
"""


CHAIN = """[header]
A hall at night, one take.
[segment 1]
At 00:01.000 she waits.
[segment 2]
She turns.
[footer]
Audio: a clock. No music.
"""


def job_json(world: Path, jid: str, usd: float | None = 1.32, **inputs) -> None:
    """A job.json written by hand, as an older job has it."""
    spec = {"route": "fal-seedance", "model": "seedance-2.5", "inputs": {
        "prompt_file": "prompt.txt", "duration": 5, "resolution": "480p", "aspect_ratio": "16:9", "reference_images": [],
        "reference_videos": [], **inputs}, **({"price": {"usd": usd}} if usd is not None else {})}
    touch(world / f"jobs/{jid}/job.json", json.dumps(spec, indent=2))


def asked(world: Path, jid: str, n: int, usd=1.1, **over) -> None:
    """A paid run's take_<n>.json: asked for, and without an answer unless `over` holds its prediction_id."""
    touch(world / f"jobs/{jid}/take_{n}.json", json.dumps({
        "route": "fal-seedance", "asked": {"id": f"ask-{jid}-{n}", "at": "2026-11-20T10:00:00Z", "what": "5 s at 480p", "usd": usd},
        "price_estimate_usd": usd, "sent": None, **over}))


# --------------------------------------------------------------------------- one world with some of everything
def rich(P, projects: Path, name: str = "rich") -> Path:
    w = projects / name
    do = Hand(P, w)
    do("init", "--title", "Rich World", "--bpm", "120", "--length", "40")
    do("project", "set", "--background", "A line under the old town, closed since the flood.")
    # three films: f01 with most of it, f02 short, f03 a variant of f01 (made last)
    do("film", "set", "f01", "--title", "The Door", "--about", "a door and who waits behind it", "--length", "30", "--budget", "9.5")
    do("film", "add", "--title", "The Stair", "--background", "The same night, below.", "--budget", "2")
    for kind in ("story", "script"):
        do("art", "film:f01", kind, "add", touch(w / f"story/f01/{kind}_v001.md", f"# {kind}\n\nA door opens on a hall.\n"))
    do("art", "film:f01", "story", "add", touch(w / "story/f01/story_v002.md", "# story\n\nThe door stays shut.\n"), "--note", "colder")
    do("review", "film:f01", "story", "v1", "keep", "--note", "the hall")
    do("art", "project", "song", "add", touch(w / "story/song_v001.md", "# Song\n\nslow, brushed drums\n"))

    # who and where, the library
    for rel, size in (("refs/ann.png", (640, 640)), ("refs/ben.png", (512, 768)), ("refs/hall.png", (1344, 768)),
                      ("refs/hall_dusk.png", (1344, 768)), ("refs/p1.png", (512, 1024)), ("refs/p2.png", (512, 1024)),
                      ("refs/_inbox/new one.png", (64, 36)), ("refs/stray.png", (32, 32))):
        touch(w / rel, png(*size))
    touch(w / "refs/guide.mp4", clip("guide", 5))
    touch(w / "refs/ben_voice.wav", clip("ben", 6))
    do("cast", "add", "Ann", "--height", "tall", "--about", "she waits")
    do("cast", "add", "Ben", "--voice", "refs/ben_voice.wav", "--voice-id", "vBen0001", "--voice-name", "Low")
    do("cast", "add", "Mara", "--about", "the housekeeper, no picture yet")
    do("location", "add", "Hall", "--about", "long, panelled")
    do("location", "add", "Yard", "--about", "wet cobbles")
    own = touch(projects.parent / "elsewhere/own picture.png", png(800, 600))  # the director's file, kept where it is
    for file, *more in (("refs/ann.png", "--cast", "Ann", "--tags", "character,ann"), ("refs/hall.png", "--location", "Hall"),
                        ("refs/hall_dusk.png", "--location", "Hall", "--about", "at dusk"), ("refs/p1.png", "--tags", "panel"),
                        ("refs/p2.png", "--tags", "panel"), ("refs/guide.mp4",), ("refs/ben_voice.wav", "--cast", "Ben"),
                        (own, "--about", "from outside the world")):
        do("ref", "add", file, *more)
    do("ref", "want", "--kind", "image", "--about", "the yard in rain", "--route", "nano-banana-3", "--prompt", "a yard in rain")
    # after the library, so that its ids are the same whether or not a save gives a sheet its entry
    do("cast", "set", "Ann", "--sheet", "refs/ann.png")
    do("cast", "set", "Ben", "--sheet", "refs/ben.png")
    do("location", "set", "Hall", "--plate", "refs/hall.png")
    do("ref", "set", "r001", "--real", "", "--uses", "3")
    do("ref", "state", "r002", "tested", "--evidence", "words")
    do("lock", "add", "--kind", "lens", "--title", "house lens", "--text", "a 35mm lens at eye height")
    do("lock", "add", "--kind", "voice", "--owner", "Ben", "--title", "his voice", "--text", "low gravel, slow")
    do("lock", "add", "--kind", "light", "--owner", "Hall", "--title", "hall light", "--text", "one warm lamp, left")
    for state in ("tested", "locked"):
        do("lock", "state", "K003", state, "--evidence", "by eye")

    # s01: shots with times; s02: shots whose times are only in the plan; s03 of the other film; s04 empty
    do("scene", "add", "s01", "--name", "The hall", "--purpose", "they meet", "--film", "f01")
    do("scene", "add", "s02", "--name", "The car", "--purpose", "the turn", "--film", "f01")
    do("scene", "add", "s03", "--name", "The stair", "--purpose", "down", "--film", "f02")
    do("scene", "add", "s04", "--name", "Later", "--film", "f02")
    for sid, a, b, who, place in (("sh010", 0, 2, "Ann", "Hall"), ("sh020", 2, 5, "Ann,Ben", "Hall"), ("sh030", 5, 9, "Ben", "Yard"),
                                  ("sh040", 9, 12, "Ann", "Hall")):
        do("shot", "s01", "add", sid, "--range", a, b, "--cast", who, "--location", place, "--size", "medium", "--action", "waits")
    do("art", "s01", "beats", "add", touch(w / "scenes/s01/beats_v001.md", "1. A door opens.\n2. She waits.\n"))
    do("art", "s02", "beats", "add", touch(w / "scenes/s02/beats_v001.md", "1. He sits.\n2. The lights die.\n3. She is there.\n4. No eyes.\n"))
    do("plan", "s02", "add", touch(w / "scenes/s02/plan_v001.md", PLAN))
    do("shots", "s02", "import", "scenes/s02/plan_v001.md")
    touch(w / "stills/s02/v001/sh010_car.png", png(64, 36))
    do("art", "s02", "stills", "add", "stills/s02/v001")
    do("art", "s01", "blockout", "add", touch(w / "blockout/s01/guide_v001.mp4", clip("blockout", 12)))
    do("art", "sh010", "board", "add", touch(w / "boards/sh010_v001.png", png(64, 36)))
    for sid, a, b in (("sh010", 0, 4), ("sh020", 4, 8)):
        do("shot", "s03", "add", f"s03_{sid}", "--range", a, b, "--cast", "Ben")
    do("continuity", "set", "s01", "--time", "night", "--cast", "Ann", "--wardrobe", "grey coat")
    do("continuity", "set", "s02", "--time", "noon", "--cast", "Ann", "--wardrobe", "red coat")

    def job(sid, jid, *argv, prompt="The woman of image_1 opens a door.\n"):
        do("job", sid, "add", jid, *argv)
        do("job", sid, "ref", jid, "clear")  # it sends what is named below, whatever a new job starts with
        do("art", jid, "prompt", "add", touch(w / f"jobs/{jid}/prompt.txt", prompt))

    def take(jid, n, *argv, seconds=5):
        do("take", jid, "add", touch(w / f"jobs/{jid}/take_{n}.mp4", clip(f"{jid}_{n}", seconds)), *argv)

    # j1: written by the platform (package), two shots; a rejected take, one approved, one to pick; its shot then changes
    job("s01", "j1", "--shots", "sh010,sh020", "--duration", "5", "--target", "seedance", "--route", "fal-seedance")
    do("job", "s01", "ref", "j1", "add", "r001", "--role", "character")
    do("job", "s01", "ref", "j1", "add", "r002", "--role", "location")
    do("package", "j1", "--write")
    take("j1", 1, "--usd", "1.5", "--request-id", "req-j1-1")
    do("take", "j1", "1", "reject", "--note", "the door is late", "--t", "2", "--symptom", "camera", "--symptom", "identity")
    take("j1", 2, "--usd", "1.25", "--request-id", "req-j1-2")
    do("take", "j1", "2", "approve", "--note", "this one")
    # j2: a newer job that carries sh020 too, its take approved; j3: a take that waits, one with no price
    job("s01", "j2", "--shots", "sh020", "--duration", "3", "--target", "seedance", "--route", "fal-seedance")
    job_json(w, "j2", duration=3)
    take("j2", 1, "--usd", "0.9", "--request-id", "req-j2-1", seconds=3)
    do("take", "j2", "1", "approve")
    job("s01", "j3", "--shots", "sh030", "--duration", "4", "--target", "seedance", "--route", "fal-seedance")
    job_json(w, "j3", duration=4)
    take("j3", 1, seconds=4)
    do("shot", "s01", "set", "sh020", "--range", "2.5", "5")  # the takes of j1 and j2 keep what they hold
    # j4: a local chain
    do("job", "s01", "add", "j4", "--shots", "sh040", "--duration", "10", "--target", "h3")
    do("job", "s01", "ref", "j4", "clear")
    do("job", "s01", "set", "j4", "--continuity", "chain", "--h3-size", "512x1024")
    do("art", "j4", "prompt", "add", touch(w / "jobs/j4/prompt.txt", CHAIN))
    for ref, seed in (("r004", 7), ("r005", 8)):
        do("job", "s01", "segment", "j4", "add", "--panel", ref, "--seed", seed)
    # j5: a take from before its shots were kept; its shots moved since, by a hand that keeps nothing
    job("s01", "j5", "--shots", "sh040", "--duration", "3", "--target", "seedance", "--route", "fal-seedance")
    job_json(w, "j5", duration=3)
    take("j5", 1, "--usd", "0.7", seconds=3)
    do("take", "j5", "1", "approve")
    # j6: its shots have their times from the plan only; j7: two shots of s02, the newer take made with only one of them
    job("s02", "j6", "--shots", "s02_sh010,s02_sh020", "--duration", "6", "--target", "seedance", "--route", "fal-seedance")
    job_json(w, "j6", duration=6)
    take("j6", 1, "--usd", "1.1", seconds=6)
    do("take", "j6", "1", "approve")
    # the other film: a job for each state a paid request can be in
    for jid in ("open", "sent", "bad", "here", "loose", "out"):
        job("s03", jid, "--shots", "s03_sh010", "--duration", "5", "--target", "seedance", "--route", "fal-seedance", prompt="A stair.\n")
        job_json(w, jid)
    do("job", "s03", "set", "loose", "--shots", "s03_sh020")
    take("loose", 1, "--usd", "0.5", "--request-id", "req-loose-1")
    do("take", "loose", "1", "approve")

    # sound
    touch(w / "audio/song.wav", clip("song", 60))
    touch(w / "audio/s01/l01.wav", clip("l01", 2))
    do("audio", "s01", "add", "audio/song.wav", "--kind", "song", "--label", "the song", "--at", "-1", "--gain", "-6")
    do("line", "s01", "add", "--who", "Ben", "--text", "Shut the door.", "--at", "4")
    do("line", "s01", "add", "--who", "narrator", "--text", "The hall was older than the house.")
    do("line", "s01", "add", "--who", "Mara", "--text", "Supper.")
    do("audio", "s01", "add", "audio/s01/l01.wav", "--kind", "voice", "--line", "l01", "--at", "4")
    do("line", "s01", "set", "l01", "--text", "Shut that door.")
    touch(w / "audio/s01/creak.wav", clip("creak", 1))
    do("audio", "s01", "add", "audio/s01/creak.wav", "--kind", "sfx", "--at", "1", "--in", "0.5")
    do("audio", "s01", "set", "a03", "--mute", "on")

    # what was said about it
    do("note", "s01", "--text", "slower", "--t", "3")
    do("note", "j1", "--text", "her hand first", "--by", "claude")
    do("flag", "add", "--item", "scene:s01", "--text", "too long", "--by", "claude")
    do("flag", "add", "--item", "take:j1/2", "--text", "her sleeve", "--by", "director")
    do("flag", "set", "F002", "--state", "task")
    do("report", "add", "--item", "take:j1/2", "--by", "gemini", "--model", "a model", "--of", "jobs/j1/take_2.mp4", "--file",
       touch(w / "takes/reviews/j1_2.md", "# Report\n\n- read check: matches the file\n\nA woman opens a door at 00:01.\n"))
    do("learn", "add", "--text", "doors open inward", "--by", "director")
    do("learn", "add", "--text", "lamps stay left", "--source", "take:j1/2")
    do("learn", "set", "L001", "--state", "kept")
    do("cost", "add", "--usd", "0.4", "--what", "an upscale", "--job", "j1")
    do("cost", "add", "--usd", "6", "--what", "a sound library", "--route", "by hand")
    do("gate", "method_proof", "pass", "--evidence", "square one")
    do.log("cap", "--job", "j1", "--usd", "5")
    do.log("cap", "--job", "open", "--usd", "2")
    do.log("add", "--job", "j1", "--take", "2", "--label", "performance", "--seconds", "5", "--usd", "1.25")
    do.log("add", "--job", "t_look", "--take", "1", "--label", "test", "--seconds", "5", "--usd", "0.42")
    do.log("add", "--job", "t_look", "--take", "2", "--label", "test", "--seconds", "4", "--changed", "the lens")
    do("film", "fork", "f01", "--title", "The Door, colder")

    # what no command writes: older takes, and what a paid run leaves
    data = led(w)
    for jid, keys in (("j5", ("filmed", "made_with")), ("j2", ("made_with",))):
        for t in job_of(data, jid)["takes"]:
            for k in keys:
                t.pop(k, None)
    s01 = next(sc for sc in data["scenes"] if sc["id"] == "s01")
    next(x for x in s01["shots"] if x["id"] == "sh040")["range_s"] = [10, 12]
    s02 = next(sc for sc in data["scenes"] if sc["id"] == "s02")
    for x in s02["shots"][:2]:
        x["range_s"] = None  # their times are in the plan only
    put(w, data)
    asked(w, "open", 1)
    asked(w, "open", 2, usd=None, asked={"id": "ask-open-2", "at": "2026-11-21T10:00:00Z", "what": "5 s at 480p", "usd": None,
                                         "request_id": "seen-0001"})
    asked(w, "sent", 1, prediction_id="req-sent-1")
    asked(w, "sent", 2, usd=None, prediction_id="req-sent-2")
    touch(w / "jobs/bad/take_1.json", '{"route": "fal-seed')
    touch(w / "jobs/bad/take_2.json", "[]")
    asked(w, "here", 1, prediction_id="req-here-1")
    touch(w / "jobs/here/take_1.mp4", clip("here", 5))
    asked(w, "loose", 2, asked={"id": "ask-loose-2", "at": "2026-11-20T10:00:00Z", "what": "5 s at 480p", "usd": 1.1,
                                "cleared": "2026-11-21T10:00:00Z"})
    touch(projects.parent / "elsewhere/private.txt", "Nobody else reads this.\n")
    job_json(w, "out", prompt_file="../../../../elsewhere/private.txt",
             reference_images=["../../refs/ann.png", str(own), "../../../../elsewhere/gone.png"])
    touch(w / "takes/runs/times.jsonl", "".join(json.dumps(
        {"run": f"{i:016x}", "kind": kind, "runner": "test", "item": "j1", "size": size, "seconds": s, "at": f"2026-11-2{i}T10:00:00Z"}) + "\n"
        for i, (kind, size, s) in enumerate((("paid", "5 s at 480p, fal-seedance", 250.0), ("paid", "4 s at 480p, fal-seedance", 95.4),
                                             ("fetch", "one result", 12.0), ("check", "nothing uploaded", 2.2)))))
    touch(w / "discussions/scene_s01.jsonl", "")
    touch(w / "notes.md", "# notes\n\nAn older page.\n")
    return w


def opened(P, projects: Path, of: Path) -> Path:
    """`of` as an archive, opened as a new world."""
    said = Hand(P, of)("archive")
    zipped = said.splitlines()[0].removeprefix("archive saved: ")
    w = projects / "opened"
    Hand(P, w)("open-archive", zipped)
    return w


def broken(projects: Path) -> None:
    touch(projects / "broken/production.json", '{"schema": "film_production/v5", "scenes": [')
    touch(projects / "shape/production.json", '{"schema": "film_production/v3", "scenes": 5}')
    touch(projects / "no_ledger/notes.md", "nothing\n")


# --------------------------------------------------------------------------- older ledgers, as they were written then
def _slot(world: Path, path: str, text: str, *more: tuple[str, str], verdict="approved") -> dict:
    out = []
    for i, (p, t) in enumerate([(path, text), *more], 1):
        f = touch(world / p, t)
        out.append({"v": f"v{i}", "path": p, "note": "", "date": f"2026-10-0{i}T10:00:00Z", "verdict": verdict,
                    "sha1": hashlib.sha1(f.read_bytes()).hexdigest(), "bytes": f.stat().st_size})
    return {"current": out[-1]["v"], "versions": out}


def old(projects: Path, version: int) -> Path:
    """A world whose ledger has the schema of `version` (1 to 4), written here and by no command: takes with no shots kept
    and no record of what they were made with, a request sent before `asked` was written, notes, costs, a finish gate."""
    w = projects / f"old{version}"
    empty = {"current": None, "versions": []}
    takes = []
    for n, (usd, verdict) in enumerate(((5.11, "rejected"), (2.5, "approved"), (None, "pending")), 1):
        f = touch(w / f"jobs/poc/take_{n}.mp4", clip(f"poc_{n}", 9))
        takes.append({"n": n, "path": f"jobs/poc/take_{n}.mp4", "usd": usd, "date": f"2026-10-1{n}T10:00:00Z", "request_id": f"01a{n}",
                      "verdict": verdict, "notes": [{"t": 5, "text": "a glitch", "by": "director", "date": "2026-10-12T10:00:00Z"}] if n == 1 else [],
                      "sha1": hashlib.sha1(f.read_bytes()).hexdigest(), "bytes": f.stat().st_size})
    scene = {
        "id": "s01", "name": "One dance", "purpose": "meet", "order": 1, "status": "final", "track": "quick",
        "plan": _slot(w, "plan_A.md", "concept A", ("plan_B.md", "concept B")),
        "artifacts": {"beats": _slot(w, "beats.md", "1. A door opens.\n"), "stills": copy.deepcopy(empty),
                      "previs": _slot(w, "previs/clay.mp4", "clay"), "blockout": copy.deepcopy(empty), "refs": _slot(w, "refs/hall.png", "hall")},
        "shots": [{"id": f"s01_{n}", "range_s": r, "board": copy.deepcopy(empty), "paint": copy.deepcopy(empty)}
                  for n, r in (("c04", [0, 3]), ("c05", [3, 9]), ("c06", None))],
        "jobs": [{"id": "poc", "shots": ["s01_c04", "s01_c05"], "route": "fal-seedance", "duration_s": 9,
                  "prompt": _slot(w, "jobs/poc/prompt.txt", "A door opens.\n"), "inputs": {"video": None, "images": 0, "audio": 0},
                  "takes": takes},
                 {"id": "loc", "shots": ["s01_c06"], "route": "h3-local", "duration_s": 4, "prompt": copy.deepcopy(empty), "takes": []}],
        "notes": [{"t": None, "text": "pick A or B", "by": "claude", "date": "2026-10-20T10:00:00Z"}]}
    data = {"schema": f"film_production/v{version}", "project": w.name, "title": f"Old {version}", "created": "2026-10-01T10:00:00Z",
            "updated": "2026-10-20T10:00:00Z",
            "format": {"aspect": "16:9", "fps": 24, "target_length_s": 36, "bpm": 180, "meter": "3/4", "bar_s": 1.0},
            "route": {"video": "seedance-2.5", "platform": "fal", "stills": "krea2", "previs": "blender-clay"},
            "bible": {"story": None, "canon": None, "style_recipe": None, "lessons": None, "cast": {"Ann": {"height": "tall"}},
                      "locations": {"Hall": {"plate": "refs/hall.png"}}},
            "scenes": [scene], "costs": [{"date": "2026-10-13T10:00:00Z", "usd": 0.5, "what": "voice"}],
            "gates": {"method_proof": {"state": "passed", "date": "2026-10-13T10:00:00Z", "evidence": "square-1"},
                      "finish": {"state": "passed", "date": "2026-10-21T10:00:00Z"}},
            "log": [{"date": f"2026-10-0{i}T10:00:00Z", "event": e} for i, e in enumerate(("init", "scene s01 added", "take poc/1 added"), 1)]}
    if version == 1:
        scene["artifacts"]["boards"] = _slot(w, "previs/BOARD_A.jpg", "board A", verdict="pending")
        for k in ("beats", "blockout", "stills"):
            scene["artifacts"].pop(k)
        scene.pop("track")
    if version == 2:
        scene["artifacts"].pop("stills")
    if version == 4:
        data.update(artifacts={"story": _slot(w, "story_v001.md", "# Story\n"), "script": _slot(w, "script_v001.md", "# Script\n"),
                               "song": copy.deepcopy(empty)}, learnings=[], flags=[], reports=[],
                    library=[{"id": "r001", "path": "refs/hall.png", "kind": "image", "tags": ["hall"], "about": "", "cast": [],
                              "locations": ["Hall"], "scenes": ["s01"], "date": "2026-10-05"}])
        scene["motion"] = {"mode": "none", "note": ""}
        for jb, target in zip(scene["jobs"], ("seedance", "h3")):
            jb.update(target=target, grade="final", waiver=None, refs=[], h3=None)
            for t in jb["takes"]:
                t.update(grade="final", target=target)
    touch(w / "jobs/poc/take_4.json", json.dumps({"route": "fal-seedance", "prediction_id": "01a4", "price_estimate_usd": 2.5}))
    put(w, data)
    return w


# --------------------------------------------------------------------------- the scratch desk's worlds
def scratch(P, projects: Path) -> list[str]:
    """alpha, h3demo and doors as tests/scratch_desk.py builds them, from the tests' own builders."""
    import scratch_desk
    tfd, tfr, tt = scratch_desk.load_tests()
    import test_redraft as tr
    with contextlib.redirect_stdout(io.StringIO()):
        scratch_desk.seed_alpha(tfd, tfr, projects)
        h3 = tt.build(projects, "h3demo")
        tt.add_job(h3, "j1", refs=[("r001", "first")])
        tt.wp(h3, "j1")
        P.tick()
        doors = tr.film(projects / "doors")
        P.tick()
        tr.new(doors, "film:f01", "story", "story/story_v002.md")
        tfd.touch(doors / "scenes/s02/plan_v001.md", "edited by hand\n")
    return ["alpha", "h3demo", "doors"]
