---
name: happywan-prompt-writing
description: Write and check prompts for HappyWan and HappyWan Prime (Alibaba's video model, 2 to 45 s with sound, run over Replicate). Files named Image 1, Video 1, Audio 1, each with one job; one sentence of story; shots with time ranges that fill the take, one action and one camera move each; then Look, Sound and Rules lines. Use when a take is aimed at HappyWan, when the user asks for a HappyWan or Happy Wan prompt or wants one checked, or when a HappyWan version came out wrong and its prompt needs a fix. Not for Seedance (seedance-prompt-writing) or H3.
---

# HappyWan Prompt Writing

Contract: `pipelines/film/08-happywan/CONTEXT.md`. The grammar, the fixes and where the guides disagree: `pipelines/film/08-happywan/prompt.md`. The check: `python scripts/film_production/guide_lint.py <prompt file> --target happywan --duration S [--images N --videos N --audios N]`; for a take, `fp package <p> <jid>`. No paid take without the director's press.
