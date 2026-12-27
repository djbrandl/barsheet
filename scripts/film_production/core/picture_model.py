"""The contract of a picture model: what every way of making a picture says about itself, once, in its own file (core/krea2.py,
core/nano_banana.py, core/seedream.py). core/stills.py lists them; the ledger tool, the desk and its pages read a model through
this and name none of them. There are four ways to make one: here, on this PC's ComfyUI (LOCAL); by the director's hand, in the
model's own app (HAND); sent to a provider for money (SENT), which is the only kind that a key and a price belong to; and sent by a
program the director is signed in to, on the plan they have with its maker (PLAN). A provider is sends.Provider, the same one a
video model goes through. Stdlib only, no network."""
from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from .paid_model import Way

LOCAL, HAND, SENT, PLAN = "local", "hand", "sent", "plan"
MEANS = {LOCAL: "A press makes it here. No charge.", PLAN: "A press sends the words and the reference pictures there and brings the picture back. No charge.",
         HAND: "You make it yourself: the prompt is copied, and a folder opens with the pictures to attach.",
         SENT: "A press shows the price first. Nothing is sent before you agree."}  # what each way is for the director


def dollars(usd: float) -> str:
    """A price of a few cents, with no more figures than it has."""
    whole, _, part = f"{usd:.4f}".partition(".")
    return f"${whole}.{part.rstrip('0').ljust(2, '0')}"


class PictureModel(ABC):
    route: str  # a library picture's `route`, and a world's `route.stills`
    name: str  # as the pages say it
    how: str  # LOCAL | HAND | SENT | PLAN
    where: str  # "on this PC", as the pages offer it
    guides: tuple[str, ...]  # how its prompts are written, its own guide first
    takes_pictures: bool  # reference pictures go along; else words alone, which would make up a real design
    runner: str | None = None  # the program that makes it, beside fp.py; it prints still_run.py's lines. None: by hand

    def label(self) -> str:
        return f"{self.name} ({self.where})"

    def row(self) -> dict:
        """What the pages know of it."""
        return {"route": self.route, "name": self.name, "label": self.label(), "how": self.how, "pictures": self.takes_pictures,
                "where": self.where, "means": MEANS[self.how]}


class AwayPicture(PictureModel):
    """One that is made elsewhere from what a press here sends. picture_send.py runs all of them."""
    takes_pictures, runner = True, "picture_send.py"
    sizes: dict[str, int]  # size -> the pixels it asks for, the smallest first
    size: str  # a picture's until it says another
    aspects: tuple[str, ...] = ("16:9", "9:16", "1:1", "21:9", "4:3", "3:4")
    most_pictures: int  # reference pictures
    picture_exts: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp")
    prompt_max: int | None = None
    step: int = 16  # each side is a multiple of it
    ratios: tuple[float, float] = (1 / 16, 16)  # the narrowest and the widest shape

    def row(self):
        return {**super().row(), "sizes": [[k, self.size_said(k)] for k in self.sizes], "size": self.size, "aspects": list(self.aspects)}

    def size_said(self, size: str) -> str:
        return size

    def sized(self, size: str, pictures: int) -> str:
        """A picture in words, as the times of past runs are kept: those that sent as many compare."""
        return f"{self.name}, {size}, {pictures} pictures sent"

    def price(self, size: str, pictures: int) -> float:
        """Dollars of one picture made with so many reference pictures."""
        return 0.0

    def shape(self, asked: str, shape: float) -> tuple[str, float]:
        """(what the page says of the shape, width over height) of a picture that is asked for in a shape."""
        return asked, shape

    def frame(self, size: str, shape: float) -> tuple[int, int]:
        """Width and height for a size and a shape (width / height), never more pixels than the size has."""
        shape = min(max(shape, self.ratios[0]), self.ratios[1])
        w = math.sqrt(self.sizes[size] * shape)
        return tuple(int(x + 1e-6) // self.step * self.step for x in (w, w / shape))

    def words(self, prompt: str, pictures: list[str]) -> str:
        """The prompt as it is sent: with what each picture that goes along is, in their order, unless it names them itself."""
        if not prompt or not pictures or re.search(rf"\b{re.escape(self.picture_name(1))}\b", prompt, re.IGNORECASE):
            return prompt
        return f"{prompt}\n\n" + "; ".join(f"{self.picture_name(i)} is {x}" for i, x in enumerate(pictures, 1)) + "."

    def picture_name(self, n: int) -> str:
        return f"Image {n}"


class SentPicture(AwayPicture):
    """One that a provider makes for money."""
    how = SENT
    way: Way  # rates: size -> dollars a picture
    rates_date: str
    picture_usd: float = 0.0  # what each reference picture adds to a picture's price

    # ---- what each one has to answer
    @abstractmethod
    def body(self, prompt: str, urls: list[str], width: int, height: int) -> dict:
        """The request for one picture, in the provider's own field names. urls: the uploaded reference pictures, in order."""

    @abstractmethod
    def endpoint(self, pictures: bool) -> str:
        """The provider's path that makes it. pictures: some go along."""

    # ---- the same for all, unless one says otherwise
    @property
    def where(self) -> str:
        return f"paid, from {dollars(min(self.way.rates.values()))} a picture"

    def size_said(self, size):
        return f"{size}: {dollars(self.way.rates[size])} a picture"

    def price(self, size, pictures):
        return round(self.way.rates[size] + pictures * self.picture_usd, 4)


@dataclass(frozen=True)
class Made:
    """A picture that came back on a plan: its bytes, and how it was really asked for, by the program's own record."""
    data: bytes
    prompt: str
    model: str
    warns: tuple[str, ...] = ()  # what the director has to know of it, in sentences
    last: bool = False  # nothing more is to be asked for by this run
    waited: float = 0.0  # seconds that went by before the try it came from: no part of what a picture takes


class NotMade(Exception):
    """No picture came of it; its words are the director's. last: nothing more is to be asked for by this run."""
    def __init__(self, why: str, last: bool = False):
        super().__init__(why)
        self.last, self.warns = last, (why,)


class PlanPicture(AwayPicture):
    """One that a program makes on the plan the director is signed in to it with: no key, no price. It asks for a shape by name."""
    how = PLAN
    provider: str  # who gets what is sent, as the pages say it

    @abstractmethod
    def not_now(self, tool: str | None) -> list[str]:
        """Why the program cannot be started now, in sentences. tool: the one to use in place of the PC's own."""

    @abstractmethod
    def make(self, tool: str | None, prompt: str, files: list[tuple[Path, bytes]], aspect: str) -> Made:
        """One picture, asked for once. files: the reference pictures in the prompt's order. Raises NotMade."""

    def shape(self, asked, shape):
        ratio = lambda x: int(x.split(":")[0]) / int(x.split(":")[1])  # noqa: E731
        near = min(self.aspects, key=lambda x: abs(math.log(ratio(x) / shape)))
        same = abs(ratio(near) / shape - 1) < 0.01
        return near if asked == near or same and ":" in asked else f"{near}, the closest it makes to {asked}" if ":" in asked else f"{near}, {asked}", ratio(near)

    def aspect_of(self, said: str) -> str:
        """The name it asks with, from what shape() said."""
        return said.split(",")[0]
