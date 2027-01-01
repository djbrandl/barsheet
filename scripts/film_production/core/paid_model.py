"""The contract of a paid video model: what every one of them says about itself, once, in its own file (core/seedance.py,
core/happywan.py, core/magi.py). core/paid.py lists them; the ledger tool, the compile, the rates, the paid runner, the desk and
its pages read a model through this and name none of them. A provider is the other half: sends.Provider says how fal or Replicate
is spoken to, and a Way joins the two. Stdlib only, no network."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

KINDS = ("image", "video", "audio")
PICTURES = ("character", "location", "look", "prop")  # the pictures every model takes as references, and what an H3 prompt counts as <Picture N>
FRAMING = "framing"  # a picture that gives a shot's framing and poses; nothing of its look is taken


@dataclass(frozen=True)
class Way:
    """One provider's offer of a model. The route that job.json names is its key in PaidModel.ways."""
    provider: str  # a key of sends.PROVIDERS
    model: str  # the model as job.json names it, and as Replicate calls it
    rates: dict  # resolution -> dollars a second
    app: str = ""  # fal: the owner and alias its requests are kept under


@dataclass(frozen=True)
class Quality:
    """What a run's `quality` can be: the way it goes and the size it asks for."""
    route: str
    res: str
    draft: bool = False  # the provider's own preview


@dataclass(frozen=True)
class Limits:
    """What the paid runner holds the files to before anything is uploaded."""
    clip_s: tuple  # seconds of each video
    clips_s: float  # seconds of all videos together
    sound_s: tuple  # seconds of each sound
    sounds_s: float | None = None  # seconds of all sounds together
    files: int = 0  # files in all; 0: the sum of the most of each kind
    clip_px: tuple = (1, 10000)
    clip_fps: tuple = (1, 1e9)
    image_px: tuple | None = None  # each side of a picture
    image_mp: float | None = None  # megapixels of a picture
    image_exts: tuple = (".png", ".jpg", ".jpeg")
    image_codecs: tuple = ("png", "mjpeg")


class PaidModel(ABC):
    # ---- who it is
    id: str  # a job's target
    name: str  # as the pages say it
    title: str  # with its version
    stage: str  # the contract of a run on it
    guide: str  # how its prompts are written
    skill: str
    grammar: str  # what the prompt check calls that guide
    scoped: bool = False  # its guide leans on reference-scoping.md
    keeps: str = "Rules"  # what its guide calls the closing line of what stays the same
    timed: bool = True  # its prompt gives each shot a time range ("0-4s:"), and guide_lint.py checks it; else prompt_lint.lint
    # ---- where it is sent, and what it costs
    ways: dict[str, Way]
    qualities: dict[str, Quality]
    quality: str  # a job's until it says another
    rates_date: str
    # ---- what it takes
    durations: range
    most: dict[str, int]  # files of each kind
    fewest_pictures: int = 0
    aspects: tuple
    aspect: str | None = None  # a job's until it says another; None: the world's
    prompt_max: int | None = None
    prompt_warn: int | None = None
    prompt_note: str = ""
    limits: Limits
    guide_is_length: bool = True  # a video that is sent is as long as the take, and its seconds are charged too
    follows_clip: bool = False  # it was tried with a clip and its depth, skeleton and motion track, and followed them (core/tracks.py)
    takes_framing: bool = False  # it was tried with a picture for a shot's framing and poses, named at its shot, and followed it
    by_hand: bool = False  # a job.json written by hand is run as it is
    refuses_prompt: bool = False  # the runner refuses a take whose prompt breaks its grammar
    uploads_on_check: bool = False  # the free check uploads the files, so that a press can use them again
    extra: dict = {}  # more of job.json

    NAMES = re.compile(r"\[(image|video|audio)[ _]?(\d+)\]|@?\b(image|video|audio)[ _]?(\d+)\b(?![:.]\d)", re.I)  # a file, however a prompt writes it
    SENT = re.compile(r"\b(Image|Video|Audio) (\d+)\b(?![:.]\d)")  # ... and as the model is sent it
    bare_names: bool = False  # image_1 counts as naming a file

    # ---- what each one has to answer
    @abstractmethod
    def body(self, route: str, text: str, inp: dict, urls: dict[str, list[str]]) -> dict:
        """The request, in the provider's own field names. inp: job.json's inputs; urls: the uploaded files of each kind."""

    @abstractmethod
    def endpoint(self, route: str, files: bool) -> str:
        """The provider's path that makes the take. files: the job sends some."""

    @abstractmethod
    def can(self) -> dict:
        """Its column of the capability table (targets.CAPABILITIES)."""

    # ---- the same for all, unless one says otherwise
    @property
    def pictures(self) -> tuple[str, ...]:
        """The roles of the pictures it is sent: numbered in one row, and counted against its most."""
        return (*PICTURES, FRAMING) if self.takes_framing else PICTURES

    @property
    def roles(self) -> tuple[str, ...]:
        """What a file can be to it."""
        return (*self.pictures, "guide", "voice", "music", "sound")

    def file_name(self, kind: str, n: int) -> str:
        """What a prompt calls a file here."""
        return f"{kind.capitalize()} {n}"

    def sent_name(self, kind: str, n: int) -> str:
        """What the model is sent for it."""
        return self.file_name(kind, n)

    def label(self, providers: dict[str, str]) -> str:
        return f"{self.title} ({' or '.join(dict.fromkeys(providers[w.provider] for w in self.ways.values()))}, paid)"

    @property
    def route(self) -> str:
        """The route a new job of it gets."""
        return next(iter(self.ways))

    def log_name(self, route: str) -> str:
        """The route as the take log writes it."""
        return route

    def logged_as(self, route: str) -> str:
        """The model as the take log writes it."""
        return route

    def quality_of(self, job: dict) -> str:
        q = job.get("quality")
        return q if q in self.qualities else self.quality

    def aspect_of(self, job: dict, film: str | None) -> str:
        return job.get("aspect") or self.aspect or film or "16:9"

    def charge(self, route: str, res: str, seconds: float, guide: float = 0) -> tuple[float, float | None]:
        """(the seconds that are charged, dollars for each; None: no rate for that size)."""
        return seconds + (guide if self.guide_is_length else 0), self.ways[route].rates.get(res)

    def basis(self, res: str, guide: float) -> str:
        return f"the provider's price of {self.rates_date}: seconds made" + (", and the guide clip's" if guide and self.guide_is_length else "")

    def price(self, route: str, res: str, seconds: float, guide: float = 0) -> dict:
        """A take's price as job.json holds it."""
        secs, rate = self.charge(route, res, seconds, guide)
        return {"rate_per_s": rate, "billed_seconds": secs, "usd": round(secs * rate, 2), "basis": self.basis(res, guide)}

    def quality_words(self, q: str) -> str:
        """A quality as the desk offers it."""
        x = self.qualities[q]
        return f"{x.res}: ${self.ways[x.route].rates[x.res]:.2f} a second"

    def output_note(self, inp: dict) -> str:
        """What the runner adds to its line about the output."""
        return ""
