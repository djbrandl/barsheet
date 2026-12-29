---
name: magi-prompt-writing
description: Write and check prompts for MAGI-2 (Sand AI's video model, 4 to 30 s at 1080p with sound, run over fal). Files named Image 1, Video 1, Audio 1, each with one job and what not to take from it; one overview sentence; shots with time ranges that fill the take, one movement and one camera move each; then Look, Sound and Locks lines. Use when a take is aimed at MAGI-2, when the user asks for a MAGI, MAGI-2 or Magi 2 prompt or wants one checked, or when a MAGI-2 version came out wrong and its prompt needs a fix. Not for Seedance (seedance-prompt-writing), HappyWan (happywan-prompt-writing) or H3.
---

# MAGI-2 Prompt Writing

Contract: `pipelines/film/09-magi/CONTEXT.md`. The grammar, the fixes and where the guides disagree: `pipelines/film/09-magi/prompt.md`. The check: `python scripts/film_production/guide_lint.py <prompt file> --target magi --duration S [--images N --videos N --audios N]`; for a take, `fp package <p> <jid>`. No paid take without the director's press.
