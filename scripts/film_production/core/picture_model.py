"""The contract of a picture model: what every way of making a picture says about itself, once, in its own file (core/krea2.py,
core/nano_banana.py, core/seedream.py). core/stills.py lists them; the ledger tool, the desk and its pages read a model through
this and name none of them. There are three ways to make one: here, on this PC's ComfyUI (LOCAL); by the director's hand, in the
model's own app (HAND); and sent to a provider for money (SENT), which is the only kind that a key and a price belong to. A
provider is sends.Provider, the same one a video model goes through. Stdlib only, no network."""
from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod

from .paid_model import Way

LOCAL, HAND, SENT = "local", "hand", "sent"


def dollars(usd: float) -> str:
    """A price of a few cents, with no more figures than it has."""
    whole, _, part = f"{usd:.4f}".partition(".")
    return f"${whole}.{part.rstrip('0').ljust(2, '0')}"


class PictureModel(ABC):
    route: str  # a library picture's `route`, and a world's `route.stills`
    name: str  # as the pages say it
    how: str  # LOCAL | HAND | SENT
    where: str  # "on this PC", as the pages offer it
    guides: tuple[str, ...]  # how its prompts are written, its own guide first
    takes_pictures: bool  # reference pictures go along; else words alone, which would make up a real design
    runner: str | None = None  # the program that makes it, beside fp.py; it prints still_run.py's lines. None: by hand

    def label(self) -> str:
        return f"{self.name} ({self.where})"

    def row(self) -> dict:
        """What the pages know of it."""
        return {"route": self.route, "name": self.name, "label": self.label(), "how": self.how, "pictures": self.takes_pictures}


class SentPicture(PictureModel):
    """One that a provider makes for money. picture_send.py runs all of them."""
    how, takes_pictures, runner = SENT, True, "picture_send.py"
    way: Way  # rates: size -> dollars a picture
    rates_date: str
    sizes: dict[str, int]  # size -> the pixels it asks for, the smallest first
    size: str  # a picture's until it says another
    aspects: tuple[str, ...] = ("16:9", "9:16", "1:1", "21:9", "4:3", "3:4")
    most_pictures: int  # reference pictures
    picture_exts: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp")
    picture_usd: float = 0.0  # what each reference picture adds to a picture's price
    prompt_max: int | None = None
    step: int = 16  # each side is a multiple of it
    ratios: tuple[float, float] = (1 / 16, 16)  # the narrowest and the widest shape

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

    def row(self):
        return {**super().row(), "sizes": [[k, f"{k}: {dollars(self.way.rates[k])} a picture"] for k in self.sizes], "size": self.size, "aspects": list(self.aspects)}

    def price(self, size: str, pictures: int) -> float:
        """Dollars of one picture made with so many reference pictures."""
        return round(self.way.rates[size] + pictures * self.picture_usd, 4)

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
