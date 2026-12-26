# barsheet

A local desk for making short films and music videos with AI video models.

You talk an idea into a script, a storyboard, the assets each shot needs, prompts, drafts and takes. A world (its cast, places and look) can hold several films, one per script. The AI of your choice (Claude, GPT, Gemini, or a model on your own computer) fills in the data model as you talk; every field can also be edited by hand in a form; nothing renders, uploads or spends until you press the button.

The name is the animator's bar sheet: shots laid against the bars of a song. That is the home screen.

## Run it

You need Python 3.11 or newer, and nothing else to install for the desk itself. Double-click `start.bat` on Windows, or run `./start.sh` on a Mac or on Linux. It opens `http://127.0.0.1:8770/`, which only this computer can reach.

## Choose who answers

Open **Settings, Tools and keys**. "Who answers" lists what the desk can work with; set up one or several, and choose the one that answers.

| Assistant | What it needs | Where your words go | Cost |
|---|---|---|---|
| Claude, with your Claude plan | Claude Code on this computer, signed in | Anthropic | within your plan |
| Claude, with an Anthropic key | a key | Anthropic | per message |
| GPT | an OpenAI key | OpenAI | per message |
| Gemini, with your Google plan | Google's Antigravity CLI on this computer, signed in (`agy login`) | Google | within your plan |
| Gemini, with a key | a Google AI key | Google | per message, or Google's free allowance |
| OpenRouter | its key: many makers' models with one | OpenRouter and the model's maker | per message |
| Ollama, LM Studio | the program, running, with a model in it | nowhere: it stays on your computer | nothing |
| Another server | an address that speaks like OpenAI's (llama.cpp, vLLM and others) | that server | its own |

Every button that hands work to the AI has a small arrow: it picks another model for that one action.

A model on your own computer has to be able to use tools to write into a film; one that cannot still answers questions. It also needs room: the desk's own instructions take about 6,000 tokens before you say a word, so give it 32,000 or more. A world can name another assistant for a step, and you can choose one in any conversation.

A key is kept in a file of its own in `pipelines/film/tools/`, the other choices in `barsheet.local.json`. Both stay on your computer: git ignores them, and no world, archive or page holds a key.

## What else it can use

Everything below is optional, and **Tools and keys** says what is there and what is missing.

- Pictures and takes on your own graphics card: ComfyUI. Give its folder and address under **Tools and keys**. The renders themselves run through scripts in that folder (`scripts/h3_studio.py`, `scripts/workflows/run_longtake.py`, `scripts/digital_double/common.py`) that are not part of barsheet or of ComfyUI yet; the page says which are missing. The guides an H3 prompt is written by are read from there too.
- Paid video and pictures (fal, Replicate) and voices (ElevenLabs): a key each, added on the same page. fal and Replicate also need one Python package: `py -m pip install requests`. Without them, every run can be exported, made elsewhere and brought back as a file.
- Reviews of pictures and video: Google's `agy` program, signed in.
- ffmpeg, for joining and cutting; Blender, for pre-vis.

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
