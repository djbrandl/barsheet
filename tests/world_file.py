"""A world's ledger for a test, as every tool reads it: the names in it, whatever its file says by id (core/idents.py)."""
import sys
from pathlib import Path

for _d in ("scripts", "scripts/film_production"):
    if (_at := str(Path(__file__).resolve().parents[1] / _d)) not in sys.path:
        sys.path.insert(0, _at)

from film_production.core import guises, idents  # noqa: E402


def read_world(world: Path) -> dict:
    """world: its folder, or its ledger's file."""
    return idents.ledger((world if world.is_file() else world / "production.json").read_text(encoding="utf-8"))


def picture_of(data: dict, name: str, book: str = "cast") -> str | None:
    """The file of the picture in use of somebody or a place: its first look's, by the library."""
    return guises.file(data, data["bible"][book][name])
