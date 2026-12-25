"""A world's ledger for a test, as every tool reads it: the names in it, whatever its file says by id (core/idents.py)."""
import sys
from pathlib import Path

for _d in ("scripts", "scripts/film_production"):
    if (_at := str(Path(__file__).resolve().parents[1] / _d)) not in sys.path:
        sys.path.insert(0, _at)

from film_production.core import idents  # noqa: E402


def read_world(world: Path) -> dict:
    """world: its folder, or its ledger's file."""
    return idents.ledger((world if world.is_file() else world / "production.json").read_text(encoding="utf-8"))
