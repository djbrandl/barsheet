---
name: film-production
description: Run an AI film or music-video project in the director's seven steps - idea, script, storyboard, assets, shots, pick, cut - as a tracked production around one ledger per world (projects/<name>/production.json; a world holds one or more films, one per script) that records every beats list, plan, still, pre-vis, blockout, reference set, prompt, take, cost and director verdict as a version, notes when work runs ahead of an earlier step, and holds a final (never a draft) to the gates. One step per turn, one gate per step. Use when the user says "start a project", "where are we on <project>", "next step", "what's left", "track versions", "run the pipeline", "take me through this scene", or invokes /film-production. Wraps cinematic-director, blender-previs, blender-blockout, the Krea stills renderer, seedance-prompt-writing and the Seedance runners and the local H3 job runner; it never spends money or GPU time without the director's go.
---

# Film production: the runbook

Contract: `pipelines/film/CONTEXT.md`. Run `python scripts/film_production/fp.py status <project>` and `next <project>` first; the contract names the one stage folder to open.
