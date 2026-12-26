"""The picture models of the platform, in the order the pages offer them. A new one: its file by the contract (picture_model.py), its
row here, and its prompt guide. A paid one that goes to a new provider: that provider's entry in sends.PROVIDERS too."""
from __future__ import annotations

from . import krea2, nano_banana, seedream
from .picture_model import HAND, LOCAL, PLAN, SENT, AwayPicture, PictureModel

STILLS: dict[str, PictureModel] = {m.route: m for m in (krea2.MODEL, nano_banana.ON_PLAN, nano_banana.MODEL, seedream.MODEL)}
BY_HAND = "by-hand"  # a picture made some other way, by hand: no model is named


def of(route) -> PictureModel | None:
    return STILLS.get(route) if isinstance(route, str) else None


def sent(route) -> PictureModel | None:
    """The model of a route that a provider makes for money, else None."""
    m = of(route)
    return m if m and m.how == SENT else None


def away(route) -> AwayPicture | None:
    """The model of a route that a press here sends the picture to, for money or on a plan, else None."""
    m = of(route)
    return m if isinstance(m, AwayPicture) else None


def on_plan() -> AwayPicture | None:
    """The first model that makes a picture on a plan the director has: what a press can offer for one that is made by hand."""
    return next((m for m in STILLS.values() if m.how == PLAN), None)


def by_hand(route) -> bool:
    """Whether the director makes it outside barsheet, which only lays out what it needs."""
    m = of(route)
    return route == BY_HAND or m is not None and m.how == HAND


def how(route) -> str | None:
    """LOCAL, HAND, SENT or PLAN; a picture that names no way yet is made here. None: another program's, as Blender."""
    m = of(route)
    return HAND if by_hand(route) else m.how if m else LOCAL if not route else None


def takes_pictures(route) -> bool:
    """Whether reference pictures go along with a picture made that way."""
    m = of(route)
    return route == BY_HAND or m is not None and m.takes_pictures


def with_pictures(route=None) -> str:
    """The route for a real design, whose source pictures have to go along: `route` when it takes them, else the first by hand."""
    return route if takes_pictures(route) else next(r for r in STILLS if by_hand(r))


def rows() -> list[dict]:
    return [m.row() for m in STILLS.values()]
