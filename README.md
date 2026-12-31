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
| Claude, on your Google plan | the same program: the Claude models Google's plan has | Google | within your plan |
| Gemini, with a key | a Google AI key | Google | per message, or Google's free allowance |
| OpenRouter | its key: many makers' models with one | OpenRouter and the model's maker | per message |
| Ollama, LM Studio | the program, running, with a model in it | nowhere: it stays on your computer | nothing |
| Another server | an address that speaks like OpenAI's (llama.cpp, vLLM and others) | that server | its own |

The desk asks each one you set up which models it has, so the list you choose from is always its current one: the newest of each family, older ones below, and how hard the model should think. Every button that hands work to the AI has a small arrow: it picks another model for that one action.

The AI does not go online by itself. "Look Things Up Online" under the message box lets it, for that one message: a separate search gets a few short questions and nothing of your film, and the pages it used are kept with what was written. It needs Claude Code or Google's Antigravity CLI.

A model on your own computer has to be able to use tools to write into a film; one that cannot still answers questions. It also needs room: the desk's own instructions take about 6,000 tokens before you say a word, so give it 32,000 or more. A world can name another assistant for a step, and you can choose one in any conversation.

A key is kept in a file of its own in `pipelines/film/tools/`, the other choices in `barsheet.local.json`. Both stay on your computer: git ignores them, and no world, archive or page holds a key.

## What else it can use

Everything below is optional, and **Tools and keys** says what is there and what is missing.

- Pictures and takes on your own graphics card: any ComfyUI that is up to date, with no add-ons. Start it and give its address under **Tools and keys**; its folder is optional and lets the desk list your models. The page names every model file that is missing. They come from Hugging Face:
  - H3 video, from [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3): `minimax_h3_fl2va_pruned_int8_convrot` (words, first and last picture) and `minimax_h3_ref2va_pruned_int8_convrot` (reference pictures, long takes) in `diffusion_models`; `qwen3vl_32b_minimax_h3_nvfp4_awq` in `text_encoders`; `minimax_h3_video_vae_int8_convrot` and `minimax_h3_audio_vae_fp32` in `vae`; for drafts `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16` and `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16` in `loras`.
  - Krea 2 pictures, from [Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2): `krea2_turbo_fp8_scaled` in `diffusion_models`, `qwen3vl_4b_fp8_scaled` in `text_encoders`, `qwen_image_vae` in `vae`.
  - Only to change a finished picture with Krea: the add-on [comfyui-krea2edit](https://github.com/lbouaraba/comfyui-krea2edit) and its LoRA.
- Paid video and pictures (fal, Replicate) and voices (ElevenLabs): a key each, added on the same page. fal and Replicate also need one Python package: `py -m pip install requests`. Without them, every run can be exported, made elsewhere and brought back as a file.
- Reviews of pictures and video: Google's `agy` program, signed in.
- ffmpeg, for joining and cutting; Blender, for pre-vis; Node 20 or newer, for the page 3D Blockout.

## Layout

- `scripts/film_production/` the ledger tool (`fp.py`, its parts in `ledger/`), the run tools and the desk (`desk/`)
- `scripts/blender/` pre-vis and blockout builders
- `scripts/blockout/` the canvas of the page 3D Blockout, from [shrimbly/blockout](https://github.com/shrimbly/blockout) (MIT)
- `pipelines/film/` the method, step by step, and its reference pages
- `pipelines/film-platform/` what the platform can do today, and its learnings inbox
- `.claude/skills/` the specialist skills an agent session loads
- `projects/` your films (not in the repository)
- `backups/` your worlds as archives, and the ledger as it was before each removal (not in the repository)
- `tests/` need `python -m pip install -r requirements-dev.txt`, then run with `python tests/run_tests.py fast`; `python tests/scratch_desk.py --port 8791` serves the desk over a throwaway world with stand-in tools

Agents start at `AGENTS.md`.

## Licence

MIT: use it, change it and share it, as long as the notice in `LICENSE` stays with it. The Blender toolkit in `scripts/blender/vendor/scenario-skills/` is by Scenario Inc., under its own MIT licence in that folder. The video and picture models, ComfyUI and the services barsheet connects to have their own terms.
