"""Film production ledger CLI: one JSON file is the truth for a project.

    python scripts/film_production/fp.py <command> <project> ...

Contract (schema, versioning rules, commands, exit codes):
    pipelines/film/references/ledger.md
<project> is a bare name (projects/<name>/) or a path to the project folder; the ledger is <project>/production.json.
Exit codes: 0 ok, 1 user error, 2 ledger missing or corrupt. Stdlib only; no GPU, no network, no money.
"""
from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# The tool's parts, each on those above it. Everything they hold is a name here: the desk and the files beside this one read it as fp.<name>.
from film_production.ledger.words import *  # noqa: E402,F401,F403
from film_production.ledger.words import _retry  # noqa: E402,F401
from film_production.ledger.shotlist import *  # noqa: E402,F401,F403
from film_production.ledger.store import *  # noqa: E402,F401,F403
from film_production.ledger.store import _plans_in, _registered, _to_film  # noqa: E402,F401
from film_production.ledger.find import *  # noqa: E402,F401,F403
from film_production.ledger.scenes import *  # noqa: E402,F401,F403
from film_production.ledger.texts import *  # noqa: E402,F401,F403
from film_production.ledger.texts import _beats_come, _delete_file, _named_paths, _register, _stays, _utf8  # noqa: E402,F401
from film_production.ledger.shots import *  # noqa: E402,F401,F403
from film_production.ledger.state import *  # noqa: E402,F401,F403
from film_production.ledger.state import _sha_now  # noqa: E402,F401
from film_production.ledger.lines import *  # noqa: E402,F401,F403
from film_production.ledger.takes import *  # noqa: E402,F401,F403
from film_production.ledger.ready import *  # noqa: E402,F401,F403
from film_production.ledger.drift import *  # noqa: E402,F401,F403
from film_production.ledger.flags import *  # noqa: E402,F401,F403
from film_production.ledger.refs import *  # noqa: E402,F401,F403
from film_production.ledger.world import *  # noqa: E402,F401,F403
from film_production.ledger.looks import *  # noqa: E402,F401,F403
from film_production.ledger.looks import _current_jobs, _taken_ids  # noqa: E402,F401
from film_production.ledger.history import *  # noqa: E402,F401,F403
from film_production.ledger.films import *  # noqa: E402,F401,F403
from film_production.ledger.films import _copy_job_json, _copy_text, _fresh_scene_id  # noqa: E402,F401
from film_production.ledger.jobs import *  # noqa: E402,F401,F403
from film_production.ledger.archive import *  # noqa: E402,F401,F403
from film_production.ledger.cli import *  # noqa: E402,F401,F403
from film_production.ledger.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
