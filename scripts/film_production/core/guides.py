"""Which guide holds for which work: the one place that says so. The desk names them to a turn (desk/server.py), so that a
prompt is written by the guide of the model it is for, a person's acting by the acting guide, and a design by the design
guide, whatever button or sentence asked for it. Paths are the workspace's; those under H3 lie in the ComfyUI workspace."""
from __future__ import annotations

CRAFT = "pipelines/film/references/craft/"
PREMISE = "pipelines/film/01-premise/"
ACTING = CRAFT + "performance-direction.md"
SCOPING = CRAFT + "reference-scoping.md"
DESIGN = CRAFT + "design-method.md"
PICTURES = CRAFT + "reference-set.md"
BY_HAND = CRAFT + "stills-nano-banana.md"
PLATES = CRAFT + "look-plates.md"
VOICE = CRAFT + "voice-lock.md"
SYMPTOMS = CRAFT + "take-symptoms.md"
HOOK = CRAFT + "story-hook.md"
KREA = "_shared/models/krea/prompting.md"
H3_SKILL = ".claude/skills/h3-prompt-writing"
LONG_TAKE = (".claude/skills/h3-long-take", "pipelines/long-take")  # an H3 take longer than one job

PROMPT = {  # a job's model -> how its prompt is written, the model's own guide first
    "seedance": ("pipelines/film/06-seedance/prompt.md", SCOPING, ACTING),
    "happywan": ("pipelines/film/08-happywan/prompt.md", ACTING),
    "h3": (f"{H3_SKILL}/SKILL.md", "_shared/models/h3/prompting.md", "_shared/models/h3/ref2va-references.md", ACTING),
}
STILLS = {"krea2": (KREA,), "nano-banana-3": (BY_HAND, PICTURES)}  # a picture's route -> how its prompt is written

WORK = {  # an item of the desk -> what its words are written by
    "scene": (PREMISE + "director-rules.md", ACTING),
    "shot": (PREMISE + "references/shot-language.md", ACTING),
    "cast": (DESIGN, PICTURES),
    "location": (PLATES, PICTURES),
    "line": (VOICE, ACTING),
}


def for_prompt(target: str | None) -> tuple[str, ...]:
    return PROMPT.get(target or "", ())


def for_picture(entry: dict) -> tuple[str, ...]:
    """The guides of a library picture's prompt: its route's, and the design guide when somebody of the cast is in it."""
    return (*STILLS.get(entry.get("route") or "", ()), *((DESIGN,) if entry.get("cast") else ()))


def for_item(kind: str, ident: str = "", target: str | None = None, entry: dict | None = None) -> tuple[str, ...]:
    """What the words of an item are written by. target: the model of a job or take item; entry: a library item's."""
    if kind in ("job", "take"):
        return (*for_prompt(target), *((SYMPTOMS,) if kind == "take" else ()))
    if kind == "library":
        return for_picture(entry or {})
    if kind == "rung":
        return {"beats": (PREMISE + "references/beats.md",), "plan": WORK["scene"]}.get(ident.partition("/")[2], ())
    return WORK.get(kind, ())


def every() -> set[str]:
    """All of them: what a turn must be able to read."""
    return {HOOK, *(g for table in (PROMPT, STILLS, WORK) for row in table.values() for g in row), SYMPTOMS}
