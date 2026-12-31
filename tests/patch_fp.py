"""One name of the ledger tool set to something else for one test: in every file of the tool that has it (scripts/film_production/ledger/)."""
import sys

from film_production import fp


def put(monkeypatch, name: str, value) -> None:
    was = getattr(fp, name)
    for m in list(sys.modules.values()):
        if (getattr(m, "__name__", None) or "").split(".")[-1] == "fp" or (getattr(m, "__name__", None) or "").startswith("film_production.ledger."):
            if vars(m).get(name) is was:
                monkeypatch.setattr(m, name, value)
