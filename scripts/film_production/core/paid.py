"""The paid video models of the platform, in the order the pages offer them. A new one: its file by the contract (paid_model.py),
its row here, its stage folder with its prompt guide, and its skill. A new provider: its entry in sends.PROVIDERS."""
from __future__ import annotations

from . import happywan, magi, seedance
from .paid_model import PaidModel

PAID: dict[str, PaidModel] = {m.id: m for m in (seedance.MODEL, happywan.MODEL, magi.MODEL)}


def by_route(route) -> PaidModel | None:
    """The model a route of job.json makes a take with."""
    return next((m for m in PAID.values() if route in m.ways), None) if isinstance(route, str) else None


def by_log(route) -> tuple[PaidModel, str] | None:
    """The model of the take log's route, with the route of job.json."""
    return next(((m, r) for m in PAID.values() for r in m.ways if m.log_name(r) == route), None)


def names(word: str = "or", said=lambda m: m.title) -> str:
    """All of them in a sentence."""
    *some, last = [said(m) for m in PAID.values()]
    return f"{', '.join(some)} {word} {last}"
