"""Looks and what made a picture: pure functions over the ledger's data. fp.py holds the commands and the refusals.

A look is a recipe in the format of ComfyUI's recipe loader (comfyui_recipe/v1): model build, LoRA stack, sampler, size,
negative prompt; without a positive prompt and without a seed, which belong to one picture. Which look a wanted picture
is made with is answered in one place, resolve(). What a picture was made with is its entry's `made_with`, written by the
run (still_run.py): the whole recipe as it was sent, so a look that is edited or removed later changes nothing about it.
Stdlib only."""
from __future__ import annotations

import copy

SCHEMA = "comfyui_recipe/v1"
ROUTE = "krea2"  # the library route these recipes render on: this PC's ComfyUI
# The Krea 2 guide's Turbo settings (_shared/models/krea under comfy_home): what applies where no look is chosen.
GUIDE = {"$schema": SCHEMA, "model_family": "krea",
         "model": {"unet": "krea\\krea2_turbo_fp8_scaled.safetensors", "clip": "qwen3vl_4b_bf16.safetensors",
                   "vae": "qwen_image_vae.safetensors"},
         "prompts": {"positive": "", "negative": ""},
         "sampler": {"steps": 8, "cfg": 1.0, "sampler_name": "euler", "scheduler": "beta"},
         "size": {"width": 1344, "height": 768}, "loras": []}
GUIDE_TITLE = "the Krea guide's settings"


def as_dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def look_of(recipe: dict) -> dict:
    """A recipe as a look: the same without its positive prompt and its seed."""
    out = {k: copy.deepcopy(recipe[k]) for k in ("$schema", "model_family", "model", "prompts", "sampler", "size", "loras")
           if k in recipe}
    out["prompts"] = {"positive": "", "negative": as_dict(out.get("prompts")).get("negative") or ""}
    out["sampler"] = {k: v for k, v in as_dict(out.get("sampler")).items() if k != "seed"}
    return out


def made_with(entry) -> dict:
    """What a run recorded about a picture; {} when nothing was."""
    made = as_dict(as_dict(entry).get("made_with"))
    return made if isinstance(made.get("recipe"), dict) else {}


def resolve(data: dict, entry: dict) -> dict:
    """The look a wanted picture is made with and where it comes from: {recipe, id, title, source, of}. source: like (the
    picture `of` it was asked to copy) or guide."""
    like = as_dict(entry.get("like"))
    if isinstance(like.get("recipe"), dict):
        return {"recipe": like["recipe"], **{k: as_dict(like.get("look")).get(k) for k in ("id", "title")},
                "source": "like", "of": like.get("of")}
    return {"recipe": GUIDE, "id": None, "title": GUIDE_TITLE, "source": "guide", "of": None}


def sent(recipe: dict, prompt: str, seed: int) -> dict:
    """The whole recipe of one picture: the look with the words and the seed."""
    out = look_of(recipe)
    out["prompts"]["positive"] = prompt
    out["sampler"]["seed"] = seed
    return out


def build_name(recipe: dict) -> str:
    """The model build by its file's name, without the folder and the ending."""
    name = str(as_dict(recipe.get("model")).get("unet") or "").replace("\\", "/").rsplit("/", 1)[-1]
    return name.removesuffix(".safetensors")


def loras_on(recipe: dict) -> list[dict]:
    return [x for x in recipe.get("loras") or [] if isinstance(x, dict) and x.get("on")]


def facts(recipe: dict) -> dict:
    """A recipe's settings for a page: build, size, sampler and the LoRAs that are on."""
    s, size = as_dict(recipe.get("sampler")), as_dict(recipe.get("size"))
    return {"build": build_name(recipe), "size": f"{size.get('width')}x{size.get('height')}",
            "steps": s.get("steps"), "cfg": s.get("cfg"), "sampler": s.get("sampler_name"),
            "scheduler": s.get("scheduler"),
            "loras": [{"name": str(x.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".safetensors"),
                       "strength": x.get("strength")} for x in loras_on(recipe)]}


def made_view(entry: dict) -> dict:
    """What made a picture, for its page; a fact that was never recorded is None ("not recorded"). references: a list,
    empty when it is on record that none were sent."""
    made = made_with(entry)
    if not made:
        return {"by_run": False, "prompt": entry.get("prompt") or None, "look": None, "seed": None,
                "route": entry.get("route") or None, "references": None, "settings": None}
    recipe, refs = made["recipe"], made.get("references")
    look = as_dict(made.get("look"))
    return {"by_run": True, "prompt": as_dict(recipe.get("prompts")).get("positive") or None,
            "look": {k: look.get(k) for k in ("id", "title", "source", "of")} if look else None,
            "seed": as_dict(recipe.get("sampler")).get("seed"), "route": made.get("route") or entry.get("route") or None,
            "references": refs if isinstance(refs, list) else None, "settings": facts(recipe),
            "graph": made.get("graph") is True}


def like_of(entry: dict) -> dict:
    """`like` of a picture asked for after this one: its id, and its look when that is on record."""
    made = made_with(entry)
    if not made:
        return {"of": entry["id"]}
    look = as_dict(made.get("look"))
    return {"of": entry["id"], "look": {k: look.get(k) for k in ("id", "title")}, "recipe": look_of(made["recipe"])}


def problems(recipe) -> list[str]:
    """Why a recipe cannot be rendered as it stands, one sentence each; what ComfyUI offers is asked by the run."""
    r = as_dict(recipe)
    m, s, size = as_dict(r.get("model")), as_dict(r.get("sampler")), as_dict(r.get("size"))
    out = [f"The look names no {word}." for word, v in (
        ("model build", m.get("unet")), ("text encoder", m.get("clip")), ("VAE", m.get("vae")),
        ("sampler", s.get("sampler_name")), ("scheduler", s.get("scheduler"))) if not isinstance(v, str) or not v.strip()]

    def number(v, lo, hi, whole=False):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi and (not whole or v == int(v))

    if not number(s.get("steps"), 1, 100, True):
        out.append("The steps are a whole number from 1 to 100.")
    if not number(s.get("cfg"), 0, 30):
        out.append("The CFG is a number from 0 to 30.")
    if not all(number(size.get(k), 256, 4096, True) and size[k] % 32 == 0 for k in ("width", "height")):
        out.append("The size is width by height, each a multiple of 32 from 256 to 4096.")
    if m.get("shift") is not None and not number(m["shift"], 0, 100):
        out.append("The shift is a number from 0 to 100.")
    rows = r.get("loras") or []
    if not isinstance(rows, list) or not all(isinstance(x, dict) and isinstance(x.get("path"), str) and x["path"].strip()
                                             and number(x.get("strength"), -10, 10) for x in rows):
        out.append("Each LoRA needs its file and a strength from -10 to 10.")
    return out
