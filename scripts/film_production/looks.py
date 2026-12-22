"""Looks and what made a picture: pure functions over the ledger's data. fp.py holds the commands and the refusals.

A look is a recipe in the format of ComfyUI's recipe loader (comfyui_recipe/v1): model build, LoRA stack, sampler, size,
negative prompt; without a positive prompt and without a seed, which belong to one picture. Which look a wanted picture
is made with is answered in one place, resolve(). What a picture was made with is its entry's `made_with`, written by the
run (still_run.py): the whole recipe as it was sent, so a look that is edited or removed later changes nothing about it.
Stdlib only."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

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
RECIPES = "user/default/workflows/recipes"  # under comfy_home; read only
FOUND_MAX = 60  # rows a search gives back
WORDS = {"unet": "model build", "clip": "text encoder", "vae": "VAE", "steps": "steps", "cfg": "CFG", "sampler_name": "sampler",
         "scheduler": "scheduler", "width": "width", "height": "height"}
# ComfyUI's own names, offered in a look's form; a look may hold another one, and the run asks ComfyUI before it starts
SAMPLERS = ("euler", "euler_ancestral", "er_sde", "res_multistep", "dpmpp_2m", "dpmpp_sde", "heun", "ddim", "uni_pc")
SCHEDULERS = ("beta", "simple", "normal", "sgm_uniform", "karras", "exponential", "ddim_uniform", "kl_optimal")
# what a LoRA row keeps of a recipe's; trigger is the desk's own, and the recipe loader passes over it
LORA_KEYS = ("path", "strength", "strength_clip", "on", "trigger", "sha256", "autov2")
TRIGGER_MAX = 200  # a longer first line beside a LoRA is a whole prompt, not its trigger words
LORAS_MAX = 30


def as_dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def look_of(recipe: dict) -> dict:
    """A recipe as a look: the same without its positive prompt and its seed."""
    out = {k: copy.deepcopy(recipe[k]) for k in ("$schema", "model_family", "model", "prompts", "sampler", "size", "loras")
           if k in recipe}
    out["prompts"] = {"positive": "", "negative": as_dict(out.get("prompts")).get("negative") or ""}
    out["sampler"] = {k: v for k, v in as_dict(out.get("sampler")).items() if k != "seed"}
    return out


# ----------------------------------------------------------------------------- the workspace's recipes
_read: dict[str, tuple] = {}  # {recipe file: (its time and size, the recipe)}, so a search reads a file once


def _recipe(f: Path):
    """A recipe file's content when it is a Krea recipe; None for anything else."""
    try:
        st = f.stat()
        mark = (st.st_mtime_ns, st.st_size)
        if _read.get(str(f), (None,))[0] != mark:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            krea = isinstance(data, dict) and data.get("model_family") == GUIDE["model_family"]
            _read[str(f)] = (mark, data if krea else None)
        return _read[str(f)][1]
    except (OSError, ValueError):
        return None


def find_recipes(home: Path, words: str, limit: int = FOUND_MAX) -> dict:
    """The workspace's Krea recipes whose folder and name hold every word: {recipes: [{name, settings}], more}. A file
    that is no Krea recipe, or does not read, is left out."""
    root, want, rows = Path(home) / RECIPES, words.lower().split(), []
    for f in sorted(root.rglob("*.json"), key=lambda f: str(f).lower()) if root.is_dir() else []:
        name = f.relative_to(root).as_posix().removesuffix(".json")
        if not all(w in name.lower() for w in want):
            continue
        r = _recipe(f)
        if r is None:
            continue
        if len(rows) == limit:
            return {"recipes": rows, "more": True, "there": True}
        rows.append({"name": name, "settings": facts(from_recipe(r)[0])})
    return {"recipes": rows, "more": False, "there": root.is_dir()}


def read_recipe(home: Path, name: str) -> dict:
    """One recipe by its name in the workspace's recipe folder. ValueError: a sentence for the director."""
    root = (Path(home) / RECIPES).resolve()
    f = (root / (name.strip().replace("\\", "/").removesuffix(".json") + ".json")).resolve()
    if not f.is_relative_to(root) or not f.is_file():
        raise ValueError(f"There is no recipe '{name}' in the ComfyUI workspace.")
    r = _recipe(f)
    if r is None:
        raise ValueError(f"The recipe '{name}' is not a Krea recipe.")
    return r


def from_recipe(recipe: dict) -> tuple[dict, list[str]]:
    """A recipe file as a look, and what was filled in or left out. Its values stay as they are; what it does not say is
    the guide's, a side that is no multiple of 32 goes to the nearest one."""
    out, notes = look_of(recipe), []
    for part, keys in (("model", ("unet", "clip", "vae")), ("sampler", ("steps", "cfg", "sampler_name", "scheduler")),
                       ("size", ("width", "height"))):
        has = out[part] = dict(as_dict(out.get(part)))
        numbers = ("steps", "cfg", "width", "height")
        filled = [k for k in keys if has.get(k) in (None, "") or (k in numbers and not isinstance(has[k], (int, float)))]
        if part == "size" and filled:
            filled = list(keys)  # one side alone is no size
        has.update({k: GUIDE[part][k] for k in filled})
        if filled:
            notes.append(f"Not in the recipe, taken from the guide: {', '.join(WORDS[k] for k in filled)}.")
    for k, v in out["size"].items():
        if isinstance(v, int) and v % 32:
            out["size"][k] = max(256, round(v / 32) * 32)
            notes.append(f"The {k} {v} became {out['size'][k]}, a multiple of 32.")
    rows = []
    for x in out.get("loras") or [] if isinstance(out.get("loras"), list) else []:
        if not isinstance(x, dict) or not isinstance(x.get("path"), str):
            continue
        if x.get("curve"):
            notes.append(f"The strength curve of the LoRA {file_name(x['path'])} is left out; its one strength is used.")
        rows.append({k: x[k] for k in LORA_KEYS if k in x})
    out["loras"] = rows
    out.setdefault("$schema", SCHEMA)
    out["model_family"] = GUIDE["model_family"]
    return out, notes


def file_name(path) -> str:
    """A model file by its name, without the folder and the ending."""
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".safetensors")


def missing_files(recipe: dict, home: Path) -> list[str]:
    """The model files a recipe names that are not on this PC, one sentence each."""
    models = Path(home) / "models"
    files = [("model build", "diffusion_models", as_dict(recipe.get("model")).get("unet"))]
    files += [("LoRA", "loras", x.get("path")) for x in loras_on(recipe)]
    return [f"The {word} {name} is not on this PC." for word, folder, name in files
            if isinstance(name, str) and name.strip() and not (models / folder / name.replace("\\", "/")).is_file()]


BUILDS = "diffusion_models/krea"  # the Krea family's folder under models


def _named(root: Path, f: Path) -> str:
    """A model file as recipes and ComfyUI on this PC name it: its path under the kind's folder, with backslashes."""
    return "\\".join(f.relative_to(root).parts)


def builds(home: Path, words: str = "") -> dict:
    """The Krea builds on this PC whose folder and name hold every word: {builds: [{path, name, gb}], there}."""
    root, want = Path(home) / "models" / BUILDS, words.lower().split()
    rows = []
    for f in sorted(root.rglob("*.safetensors"), key=lambda f: str(f).lower()) if root.is_dir() else []:
        name = f.relative_to(root).as_posix().removesuffix(".safetensors")
        if all(w in name.lower() for w in want):
            rows.append({"path": _named(root.parent, f), "name": name, "gb": round(f.stat().st_size / 1e9, 1)})
    return {"builds": rows, "there": root.is_dir()}


LORAS = "loras/krea2"  # the Krea LoRAs, one folder per function, under models
STYLE = "style"  # the function whose LoRAs start on
_tables: dict[str, tuple] = {}


def _table(f: Path, read) -> dict:
    """A table of the workspace, read again only when its file changed; {} when it does not read."""
    try:
        mark = f.stat().st_mtime_ns
        if _tables.get(str(f), (None,))[0] != mark:
            _tables[str(f)] = (mark, read(f.read_text(encoding="utf-8", errors="replace")))
        return _tables[str(f)][1]
    except (OSError, ValueError):
        return {}


def _index(text: str) -> dict:
    """{LoRA path with forward slashes: its trigger words} of LORA_INDEX.md; "(none)", "(infer)" and the like are none."""
    out = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(cells) > 2 and cells[0].strip("`").endswith(".safetensors") and not re.fullmatch(r"\([^)]*\)|-*", cells[2]):
            out[cells[0].strip("`")] = cells[2].replace("`", "")
    return out


def _profiles(text: str) -> dict:
    rows = as_dict(as_dict(json.loads(text)).get("profiles")).values()
    return {x["file"].replace("\\", "/"): x for x in rows if isinstance(x, dict) and isinstance(x.get("file"), str)}


def trigger_of(home: Path, path: str) -> str:
    """A LoRA's trigger words: the first line of the text file beside it, else its row in the workspace's index; a "#"
    line there is a title. "" when neither says."""
    rel, folder = path.replace("\\", "/"), Path(home) / "models/loras"
    try:
        lines = (folder / rel).with_suffix(".txt").read_text(encoding="utf-8-sig", errors="replace").split("\n", 1)
        first = " ".join(lines[0].split())
    except (OSError, ValueError):
        first = ""
    if not first or first.startswith("#") or len(first) > TRIGGER_MAX:
        first = _table(folder / "LORA_INDEX.md", _index).get(rel, "")
    return first.strip(" ,") if len(first) <= TRIGGER_MAX else ""


def find_loras(home: Path, words: str = "", limit: int = FOUND_MAX) -> dict:
    """The Krea LoRAs on this PC whose folder and name hold every word, each as the row a look would take: {loras: [{path,
    name, folder, strength, on, trigger, about}], more, there}. The strength is the workspace profile's, else 1; a style
    LoRA starts on, the others off."""
    root, want = Path(home) / "models" / LORAS, words.lower().split()
    known, rows = _table(Path(home) / "user/default/lora_profiles.json", _profiles), []
    for f in sorted(root.rglob("*.safetensors"), key=lambda f: str(f).lower()) if root.is_dir() else []:
        rel = f.relative_to(root).as_posix().removesuffix(".safetensors")
        if not all(w in rel.lower() for w in want):
            continue
        if len(rows) == limit:
            return {"loras": rows, "more": True, "there": True}
        path = _named(root.parent, f)
        p = known.get(path.replace("\\", "/")) or {}
        strength = p.get("default")
        plain = isinstance(strength, (int, float)) and not isinstance(strength, bool) and -100 <= strength <= 100
        rows.append({"path": path, "name": f.stem, "folder": rel.rpartition("/")[0], "strength": strength if plain else 1,
                     "on": rel.split("/")[0].lower() == STYLE, "trigger": trigger_of(home, path),
                     "about": p["summary"] if isinstance(p.get("summary"), str) else ""})
    return {"loras": rows, "more": False, "there": root.is_dir()}


def with_triggers(recipe: dict, home: Path) -> dict:
    """The recipe with the trigger words of each LoRA that has none on record: they were in the prompt it had."""
    for x in recipe.get("loras") or []:
        if "trigger" not in x and trigger_of(home, x["path"]):
            x["trigger"] = trigger_of(home, x["path"])
    return recipe


def made_with(entry) -> dict:
    """What a run recorded about a picture; {} when nothing was."""
    made = as_dict(as_dict(entry).get("made_with"))
    return made if isinstance(made.get("recipe"), dict) else {}


def film_of(data: dict, entry: dict) -> dict | None:
    """The film a picture is for: the one all its scenes are in, or the world's only film."""
    films = {f["id"]: f for f in data.get("films") or []}
    named = entry.get("scenes") or []
    ids = {sc.get("film") for sc in data["scenes"] if sc["id"] in named} if named else set(films)
    return films.get(next(iter(ids))) if len(ids) == 1 else None


def resolve(data: dict, entry: dict) -> dict:
    """The look a wanted picture is made with and where it comes from: {recipe, id, title, source, of}. The first of:
    the picture's own (picture), the picture `of` it was asked to copy (like), its film's (film, `of` the film's id), the
    world's (world), the Krea guide's settings (guide). A name that no look has is passed over."""
    held = {k["id"]: k for k in data.get("looks") or []}

    def chosen(holder, source, of=None):
        k = held.get(as_dict(holder).get("look")) if isinstance(as_dict(holder).get("look"), str) else None
        return k and {"recipe": as_dict(k.get("recipe")), "id": k["id"], "title": k.get("title"), "source": source, "of": of}

    own = chosen(entry, "picture")
    if own:
        return own
    like = as_dict(entry.get("like"))
    if isinstance(like.get("recipe"), dict):
        return {"recipe": like["recipe"], **{k: as_dict(like.get("look")).get(k) for k in ("id", "title")},
                "source": "like", "of": like.get("of")}
    film = film_of(data, entry)
    named = (film and chosen(film, "film", film["id"])) or chosen(data, "world")
    if named:
        return named
    return {"recipe": GUIDE, "id": None, "title": GUIDE_TITLE, "source": "guide", "of": None}


def sent(recipe: dict, prompt: str, seed: int) -> dict:
    """The whole recipe of one picture: the look with the words and the seed. The trigger words of the LoRAs that are on
    come first, in the stack's order; those the prompt already holds are not said twice."""
    out, first = look_of(recipe), []
    for x in loras_on(recipe):
        t = x.get("trigger").strip(" ,") if isinstance(x.get("trigger"), str) else ""
        if t and not re.search(rf"(?<!\w){re.escape(t)}(?!\w)", "\n".join([*first, prompt]), re.IGNORECASE):
            first.append(t)
    out["prompts"]["positive"] = ", ".join([*first, prompt])
    out["sampler"]["seed"] = seed
    return out


def loras_of(recipe: dict) -> list[dict]:
    """A recipe's LoRA rows that name a file, on or off."""
    rows = recipe.get("loras")
    return [x for x in rows if isinstance(x, dict) and isinstance(x.get("path"), str)] if isinstance(rows, list) else []


def loras_on(recipe: dict) -> list[dict]:
    return [x for x in loras_of(recipe) if x.get("on")]


def facts(recipe: dict) -> dict:
    """A recipe's settings for a page: build, size, sampler and the LoRAs that are on."""
    s, size = as_dict(recipe.get("sampler")), as_dict(recipe.get("size"))
    return {"build": file_name(as_dict(recipe.get("model")).get("unet")), "size": f"{size.get('width')}x{size.get('height')}",
            "steps": s.get("steps"), "cfg": s.get("cfg"), "sampler": s.get("sampler_name"),
            "scheduler": s.get("scheduler"),
            "loras": [{"name": file_name(x.get("path")), "strength": x.get("strength")} for x in loras_on(recipe)]}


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
                                             and number(x.get("strength"), -100, 100) for x in rows):
        out.append("Each LoRA needs its file and a strength from -100 to 100.")
    elif not all(isinstance(x.get("trigger", ""), str) for x in rows):
        out.append("A LoRA's trigger words are text.")
    return out
