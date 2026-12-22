# barsheet

A local desk for making short films and music videos with AI video models.

You talk an idea into a script, a storyboard, the assets each shot needs, prompts, drafts and takes. A world (its cast, places and look) can hold several films, one per script. An agent fills in the data model as you talk; every field can also be edited by hand in a form; nothing renders, uploads or spends until you press the button.

The name is the animator's bar sheet: shots laid against the bars of a song. That is the home screen.

## Run it

    python scripts/film_production/desk/server.py --port 8770

or double-click `start.bat` on Windows. It serves `http://127.0.0.1:8770/` on this machine only. The desk needs only Python 3.11+; the conversation needs the Claude Code CLI signed in.

Local rendering goes through a ComfyUI workspace: copy `barsheet.example.json` to `barsheet.local.json` and set `comfy_home`. Paid takes need a key file beside the runners in `pipelines/film/tools/`. Neither file is ever committed.

## Layout

- `scripts/film_production/` the ledger tool (`fp.py`), the run tools and the desk (`desk/`)
- `scripts/blender/` pre-vis and blockout builders
- `pipelines/film/` the method, step by step, and its reference pages
- `pipelines/film-platform/` what the platform can do today, and its learnings inbox
- `.claude/skills/` the specialist skills an agent session loads
- `projects/` your films (not in the repository)
- `backups/` your worlds as archives, and the ledger as it was before each removal (not in the repository)
- `tests/` run with `python -m pytest tests -q`; `python tests/scratch_desk.py --port 8791` serves the desk over a throwaway world with stand-in tools

Agents start at `AGENTS.md`.
