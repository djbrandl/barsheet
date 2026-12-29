"""Looks and what made a picture: pure functions over the ledger's data. fp.py holds the commands and the refusals.

A look is a recipe in the format of ComfyUI's recipe loader (comfyui_recipe/v1): model build, LoRA stack, sampler, size,
negative prompt; without a positive prompt and without a seed, which belong to one picture. Which look a wanted picture
is made with is answered in one place, resolve(). What a picture was made with is its entry's `made_with`, written by the
run (still_run.py): the whole recipe as it was sent, so a look that is edited or removed later changes nothing about it.
Stdlib only."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

from film_production import local_comfy
from film_production.core import files as files_, shelf, stills

SCHEMA = "comfyui_recipe/v1"
ROUTE = "krea2"  # the library route these recipes render on: this PC's ComfyUI
# Krea 2 Turbo as its makers set it: what applies where no look is chosen. The files are from huggingface.co/Comfy-Org/Krea-2, each found
# by its name, whatever folder it is in and however its weights are kept (local_comfy.same_model).
GUIDE = {"$schema": SCHEMA, "model_family": "krea",
         "model": {"unet": "krea2_turbo_fp8_scaled.safetensors", "clip": "qwen3vl_4b_fp8_scaled.safetensors",
                   "vae": "qwen_image_vae.safetensors"},
         "prompts": {"positive": "", "negative": ""},
         "sampler": {"steps": 8, "cfg": 1.0, "sampler_name": "euler", "scheduler": "beta"},
         "size": {"width": 1344, "height": 768}, "loras": []}
GUIDE_TITLE = "the Krea guide's settings"
SOURCE = "huggingface.co/Comfy-Org/Krea-2"
RECIPES = "user/default/workflows/recipes"  # in ComfyUI's folder, for whoever keeps recipes there; read only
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
NEGATIVE_MAX = 8000  # characters, as a prompt's in fp.py
NAME_MAX = 400  # characters of a file or setting name
ROUGH = "rough"  # the tag of a rough still, a label of the library
SAID = ("id", "title", "source", "of")  # what is kept of a look with the picture it made; `rough` too when it is there
SHIFT_NODE = "ModelSamplingAuraFlow"  # the node that carries a look's shift


def as_dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def look_of(recipe: dict) -> dict:
    """A recipe as a look: the same without its positive prompt and its seed. Its denoise is 1, which is what a picture
    made from words alone takes."""
    out = {k: copy.deepcopy(recipe[k]) for k in ("$schema", "model_family", "model", "prompts", "sampler", "size", "loras")
           if k in recipe}
    out["prompts"] = {"positive": "", "negative": as_dict(out.get("prompts")).get("negative") or ""}
    out["sampler"] = {k: v for k, v in as_dict(out.get("sampler")).items() if k != "seed"}
    if "denoise" in out["sampler"]:
        out["sampler"]["denoise"] = 1.0
    return out


# ----------------------------------------------------------------------------- recipes kept in ComfyUI's folder
_read: dict[str, tuple] = {}  # {recipe file: (its time and size, the recipe)}, so a search reads a file once


def _recipe(f: Path):
    """A recipe file's content when it is a Krea recipe; None for anything else."""
    mark = None
    try:
        st = f.stat()
        mark = (st.st_mtime_ns, st.st_size)
        if _read.get(str(f), (None,))[0] != mark:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            krea = isinstance(data, dict) and data.get("model_family") == GUIDE["model_family"]
            _read[str(f)] = (mark, data if krea else None)
        return _read[str(f)][1]
    except RecursionError:  # nested too deep to read
        _read[str(f)] = (mark, None)
        return None
    except (OSError, ValueError):
        return None


def find_recipes(home: Path, words: str, limit: int = FOUND_MAX) -> dict:
    """The Krea recipes kept in ComfyUI's folder whose folder and name hold every word: {recipes: [{name, settings}], more}. A file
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
        try:
            rows.append({"name": name, "settings": facts(from_recipe(r)[0])})
        except ValueError as e:
            rows.append({"name": name, "settings": None, "why": str(e)})
    return {"recipes": rows, "more": False, "there": root.is_dir()}


def read_recipe(home: Path, name: str) -> dict:
    """One recipe by its name in ComfyUI's recipe folder. ValueError: a sentence for the director."""
    f = files_.resolve_inside(Path(home) / RECIPES, name.strip().replace("\\", "/").removesuffix(".json") + ".json")
    if f is None or not f.is_file():
        raise ValueError(f"There is no recipe '{name}' in ComfyUI's folder.")
    r = _recipe(f)
    if r is None:
        raise ValueError(f"The recipe '{name}' is not a Krea recipe.")
    return r


def _number(v, lo=-1e9, hi=1e9, whole=False) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi and (not whole or v == int(v))


def _writable(text: str) -> bool:
    """Whether a text can be written to a file: a JSON file may hold half of a character pair."""
    return not re.search("[\ud800-\udfff]", text)


def _name(v) -> bool:
    return isinstance(v, str) and bool(v.strip()) and len(v) <= NAME_MAX and v.isprintable()


def from_recipe(recipe: dict) -> tuple[dict, list[str]]:
    """A recipe as a look, and a sentence for each thing filled in or left out. A value a look can hold stays as it is; what
    is missing or no such value is the guide's, a side that is no multiple of 32 goes to the nearest one. ValueError: a
    recipe that cannot be a look, and why: a negative prompt or a shift the desk cannot send, more LoRAs than a look holds. Whether the result can be made with is problems()'s to say."""
    model, sampler, size = (as_dict(recipe.get(k)) for k in ("model", "sampler", "size"))
    out = {"$schema": SCHEMA, "model_family": GUIDE["model_family"], "model": {}, "prompts": {"positive": "", "negative": ""},
           "sampler": {}, "size": {}, "loras": []}
    notes, strange = [], [str(k) for k in recipe if k not in out and k not in ("notes", "created", "source", "source_url")]
    for part, has, keys, more in (("model", model, ("unet", "clip", "vae"), ("shift", "shift_node")),
                                  ("sampler", sampler, ("steps", "cfg", "sampler_name", "scheduler"), ("seed", "denoise")),
                                  ("size", size, ("width", "height"), ())):
        filled = [k for k in keys if not (_number(has.get(k)) if k in ("steps", "cfg", "width", "height") else _name(has.get(k)))]
        if part == "size" and filled:
            filled = list(keys)  # one side alone is no size
        out[part] = {k: GUIDE[part][k] if k in filled else has[k] for k in keys}
        if filled:
            notes.append(f"Not in the recipe, or no value a recipe can hold here, so taken from the guide: {', '.join(WORDS[k] for k in filled)}.")
        strange += [f"{part} {k}" for k in has if k not in keys and k not in more]
    for k, v in out["size"].items():
        if v % 32:
            out["size"][k] = max(256, round(v / 32) * 32)
            notes.append(f"The {k} {v} became {out['size'][k]}, a multiple of 32.")
    if model.get("shift") is not None:
        if _number(model["shift"], 0, 100):
            out["model"]["shift"] = model["shift"]
        else:
            notes.append("The shift is not a number from 0 to 100, so it is left out.")
    if model.get("shift_node") == SHIFT_NODE:
        out["model"]["shift_node"] = SHIFT_NODE
    elif model.get("shift_node") is not None:
        raise ValueError(f"The recipe sets its shift in a way the desk does not know, so it cannot be saved here. It knows {SHIFT_NODE}.")
    if sampler.get("denoise") is not None:
        out["sampler"]["denoise"] = 1.0
        if sampler["denoise"] != 1:
            notes.append((f"The denoise {sampler['denoise']}" if _number(sampler["denoise"]) else "The denoise")
                         + " is left out: a picture made from words alone always takes 1.")
    negative = as_dict(recipe.get("prompts")).get("negative")
    if not isinstance(negative, (str, type(None))):
        raise ValueError("The recipe's negative prompt is not text but comes from another node, so it cannot be saved here.")
    if not _writable(negative or ""):
        raise ValueError("The recipe's negative prompt holds a broken character, so it cannot be saved here.")
    out["prompts"]["negative"] = negative or ""
    strange += [f"prompts {k}" for k in as_dict(recipe.get("prompts")) if k not in out["prompts"]]
    given = recipe.get("loras")
    if given is not None and not isinstance(given, list):
        notes.append("The LoRAs are not a list, so they are left out.")
        given = None
    if len(given or []) > LORAS_MAX:
        raise ValueError(f"A recipe holds at most {LORAS_MAX} LoRAs, and this recipe has {len(given)}.")
    for n, x in enumerate(given or [], 1):
        if not isinstance(x, dict) or not _name(x.get("path")):
            notes.append(f"The LoRA in row {n} names no file, so it is left out.")
            continue
        name = file_name(x["path"])
        if any(y["path"] == x["path"] for y in out["loras"]):
            notes.append(f"The LoRA {name} is in the recipe twice. The later one"
                         + (f", at {x['strength']}," if _number(x.get("strength")) else "") + " is left out.")
            continue
        if _number(x.get("strength_clip")) and _number(x.get("strength")) and x["strength_clip"] != x["strength"]:
            notes.append(f"The LoRA {name} has its own strength for the text encoder, {x['strength_clip']}. It is kept with the recipe but "
                         "not sent: pictures made here use its one strength.")
        if x.get("curve"):
            notes.append(f"The strength curve of the LoRA {name} is left out; its one strength is used.")
        new = {"path": x["path"], "strength": x.get("strength"), "on": x.get("on") is True}
        if not isinstance(x.get("on", False), bool):
            notes.append(f"The LoRA {name} is neither on nor off in the recipe, so it is off.")
        if not _number(new["strength"], -100, 100):
            new["strength"] = 1
            notes.append(f"The strength of the LoRA {name} is not a number from -100 to 100, so it is 1.")
        if "strength_clip" in x and (x["strength_clip"] is None or _number(x["strength_clip"], -100, 100)):
            new["strength_clip"] = x["strength_clip"]
        if isinstance(x.get("trigger"), str) and len(x["trigger"]) <= TRIGGER_MAX and _writable(x["trigger"]):
            new["trigger"] = x["trigger"]
        elif x.get("trigger") is not None:
            notes.append(f"The trigger words of the LoRA {name} are no short text that can be read, so they are left out.")
        new.update({k: x[k] for k in ("sha256", "autov2") if _name(x.get(k))})
        strange += [f"LoRA {k}" for k in x if k not in LORA_KEYS and k != "curve"]
        out["loras"].append({k: new[k] for k in LORA_KEYS if k in new})
    strange = list(dict.fromkeys(" ".join(x.encode("utf-8", "replace").decode().split())[:60] for x in strange))
    if strange:
        notes.append("Left out, because a recipe here has no such setting: " + ", ".join(strange[:10])
                     + (f" and {len(strange) - 10} more" if len(strange) > 10 else "") + ".")
    return out, notes


def file_name(path) -> str:
    """A model file by its name, without the folder and the ending."""
    return str(path or "").replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".safetensors")


def missing_files(recipe: dict, home: Path) -> list[str]:
    """The model files a recipe names that are not on this PC, one sentence each."""
    files = [("model build", "diffusion_models", as_dict(recipe.get("model")).get("unet"), local_comfy.same_model)]
    files += [("LoRA", "loras", x.get("path"), local_comfy.offered) for x in loras_on(recipe)]
    return [f"The {word} {name} is not on this PC." for word, folder, name, find in files
            if isinstance(name, str) and name.strip() and not there(home, folder, name, find)]


BUILD_FOLDERS = ("diffusion_models", "unet")  # under models; the second is ComfyUI's older name for the first
KREA, H3 = re.compile("krea", re.I), re.compile(r"(?:^|[^a-z0-9])h3(?![0-9])|minimax", re.I)  # how a model's files or their folder are called


def there(home: Path, folder: str, name: str, find=local_comfy.offered) -> bool:
    """Whether a model file is on this PC, by its path, else by its name in any folder of its kind."""
    for root in (Path(home) / "models" / x for x in (BUILD_FOLDERS if folder in BUILD_FOLDERS else (folder,))):
        if (root / name.replace("\\", "/")).is_file() or root.is_dir() and find([_named(root, f) for f in root.rglob("*.safetensors")], name):
            return True
    return False


def lora_named(home: Path, starts: tuple[str, ...]) -> str | None:
    """The LoRA on this PC whose file name starts with the first of these that has one."""
    root = Path(home) / "models/loras"
    return first_named([_named(root, f) for f in sorted(root.rglob("*.safetensors"))] if root.is_dir() else [], starts)


def first_named(paths, starts: tuple[str, ...]) -> str | None:
    """The path whose file name starts with the first of these that has one."""
    return next((x for s in starts for x in paths if file_name(x).startswith(s)), None)


def _named(root: Path, f: Path) -> str:
    """A model file as recipes and ComfyUI on this PC name it: its path under the kind's folder, with backslashes."""
    return "\\".join(f.relative_to(root).parts)


def _family(root: Path, whose: re.Pattern) -> list[tuple[Path, str]]:
    """A model's files under a kind's folder and what each is called on the page: those with its name in their own or a folder's, else
    every one there is, since a file may be called anything. A folder that is the model's own is not said again."""
    files = [(f, f.relative_to(root).as_posix().removesuffix(".safetensors"))
             for f in (sorted(root.rglob("*.safetensors"), key=lambda f: str(f).lower()) if root.is_dir() else [])]
    own = [(f, x) for f, x in files if whose.search(x)]

    def short(x: str) -> str:
        top, sep, rest = x.partition("/")
        return rest if sep and whose.search(top) else x
    return [(f, short(x)) for f, x in own or files]


def builds(home: Path, words: str = "") -> dict:
    """The Krea builds on this PC whose folder and name hold every word: {builds: [{path, name, gb}], there}."""
    roots, want = [r for x in BUILD_FOLDERS if (r := Path(home) / "models" / x).is_dir()], words.lower().split()
    rows = [{"path": _named(root, f), "name": name, "gb": round(f.stat().st_size / 1e9, 1)}
            for root in roots for f, name in _family(root, KREA) if all(w in name.lower() for w in want)]
    return {"builds": rows, "there": bool(roots)}


STYLE = "style"  # a folder of LoRAs with this name holds looks: those start on
_tables: dict[str, tuple] = {}


def _table(f: Path, read) -> dict:
    """A table kept beside the LoRAs, read again only when its file changed; {} when it does not read."""
    try:
        mark = f.stat().st_mtime_ns
        if _tables.get(str(f), (None,))[0] != mark:
            _tables[str(f)] = (mark, read(f.read_text(encoding="utf-8", errors="replace")))
        return _tables[str(f)][1]
    except (OSError, ValueError):
        return {}


def _index(text: str) -> dict:
    """{LoRA path with forward slashes: what its trigger column says} of LORA_INDEX.md."""
    out = {}
    for line in text.splitlines():
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))] if line.startswith("|") else []
        if len(cells) > 2 and cells[0].strip("`").endswith(".safetensors"):
            out[cells[0].strip("`")] = cells[2]
    return out


def _profiles(text: str) -> dict:
    rows = as_dict(as_dict(json.loads(text)).get("profiles")).values()
    return {x["file"].replace("\\", "/"): x for x in rows if isinstance(x, dict) and isinstance(x.get("file"), str)}


# How the library's notes say there are no trigger words, and what marks a note that is about the LoRA instead of being its
# words: wildcards and weights, a title with its version, talk of prompts and settings.
_NO_WORDS = re.compile(r"\W*(?:none|no (?:official )?trigger|no token|n/?a|infer|unconditional|slider|dial|sweep)\b.*|\W*|"
                       r"\(?-?[\d.]+ to -?[\d.]+\)?", re.I | re.S)
_ABOUT = re.compile(r"[{}<>|\[\]…]|:\s|\s[(/]|^\(|\(.*:\s*[\d.]+\)|^[#-]|https?:|\bv ?\d+(?:\.\d+)*\b|\bkrea(?:[ -]?2)?\b|"
                    r"(?<![-\w])(?:lora|loras|slider|prompt|prompts|workflow|template|civitai|hugging ?face|sidecar|optional|trigger|"
                    r"replace|remove|convert|follow)\b", re.I)


def _words_in(note: str) -> tuple[str, bool]:
    """(the trigger words a note gives, whether the note is clear). In the index the words stand between backticks and a
    remark beside them in brackets; a note without backticks is its words, unless it reads like a remark."""
    note = " ".join(note.split())
    if _NO_WORDS.fullmatch(note):
        return "", not re.search("`[^`]+`", note)  # "(none; prompt `pov view of`)" names words after all
    marked = re.findall(r"`([^`]*)`", note)
    if "".join(marked).strip():
        outside = re.sub(r"\([^()]*\)", "", re.sub(r"`[^`]*`", "", re.sub(r"\([^()`]*(?:`[^`]*`[^()`]*)+\)", "", note)))
        marked = re.findall(r"`([^`]*)`", re.sub(r"\([^()`]*(?:`[^`]*`[^()`]*)+\)", "", note))
        clear = not outside.strip(" ,+")
        note = ", ".join(x.strip(" ,") for x in marked)
    else:
        clear = "`" not in note
        note = re.sub(r"\s*\(optional\)$", "", note)
    note = note.strip(" ,")
    return (note, True) if clear and note and len(note) <= TRIGGER_MAX and not _ABOUT.search(note) else ("", False)


def trigger_of(home: Path, path: str) -> tuple[str, str]:
    """(a LoRA's trigger words, the note that is unclear). A row of LORA_INDEX.md beside the LoRAs decides, for whoever keeps one; without, or where it sends the
    reader to the text file beside the LoRA, that file's first line does. Notes that are not clear give no words: a remark
    put in a prompt changes the picture, a missing word is seen on the row."""
    rel, folder = path.replace("\\", "/"), Path(home) / "models/loras"
    row = _table(folder / "LORA_INDEX.md", _index).get(rel, "")
    try:
        with (folder / rel).with_suffix(".txt").open(encoding="utf-8-sig", errors="replace") as f:
            first = f.readline(5000).strip()
    except (OSError, ValueError):
        first = ""
    note = first if not row or re.search(r"sidecar|\.txt\b|…|\+\d+ more", row) else row
    words, clear = _words_in(note)
    return words, "" if clear else note[:TRIGGER_MAX]


def find_loras(home: Path, words: str = "", limit: int = FOUND_MAX, whose: re.Pattern = KREA) -> dict:
    """The Krea LoRAs (or another model's, `whose` name) on this PC whose folder and name hold every word, each as the row a look would take: {loras: [{path,
    name, folder, strength, on, trigger, unclear, about}], more, there}. The strength is the one lora_profiles.json keeps, for whoever has that file, else 1; a style
    LoRA starts on, the others off."""
    root, want = Path(home) / "models/loras", words.lower().split()
    known, rows = _table(Path(home) / "user/default/lora_profiles.json", _profiles), []
    for f, rel in _family(root, whose):
        if not all(w in rel.lower() for w in want):
            continue
        if len(rows) == limit:
            return {"loras": rows, "more": True, "there": True}
        path = _named(root, f)
        p = known.get(path.replace("\\", "/")) or {}
        strength = p.get("default")
        trigger, unclear = trigger_of(home, path)
        plain = isinstance(strength, (int, float)) and not isinstance(strength, bool) and -100 <= strength <= 100
        rows.append({"path": path, "name": f.stem, "folder": rel.rpartition("/")[0], "strength": strength if plain else 1,
                     "on": STYLE in rel.lower().split("/")[:-1], "trigger": trigger, "unclear": unclear,
                     "about": p["summary"] if isinstance(p.get("summary"), str) else ""})
    return {"loras": rows, "more": False, "there": root.is_dir()}


def with_triggers(recipe: dict, home: Path) -> list[str]:
    """Give each LoRA of a recipe that has none on record its trigger words, which were in the prompt the recipe had. A
    sentence for each one whose notes are not clear about them."""
    said = []
    for x in recipe.get("loras") or []:
        if "trigger" in x:
            continue
        words, unclear = trigger_of(home, x["path"])
        if words:
            x["trigger"] = words
        elif unclear:
            said.append(f"The notes on the LoRA {file_name(x['path'])} do not say clearly what its trigger words are, so it has "
                        f"none: {unclear}")
    return said


def made_with(entry) -> dict:
    """What a run recorded about a picture; {} when nothing was."""
    made = as_dict(shelf.file(entry).get("made_with"))
    return made if isinstance(made.get("recipe"), dict) else {}


def film_of(data: dict, entry: dict) -> dict | None:
    """The film a picture is for: the one all its scenes are in, or the world's only film. A film and its variants count as
    one: the picture is the film's that the others were made from, so making a variant changes no picture's look."""
    films = {f["id"]: f for f in data.get("films") or []}
    named = entry.get("scenes") if isinstance(entry.get("scenes"), list) else []
    ids = {sc.get("film") for sc in data["scenes"] if sc["id"] in named} if named else set(films)

    def line(fid) -> list:
        """The film and those it was made from, the nearest first; one in between may be gone from the world."""
        out, next_ = [], [fid]
        while next_:
            fid = next_.pop(0)
            if fid in out:
                continue
            out.append(fid)
            was = as_dict(as_dict(films.get(fid)).get("forked_from"))
            next_ += [x for x in (was.get("film"), *(was.get("films") if isinstance(was.get("films"), list) else [])) if isinstance(x, str)]
        return out

    lines = [line(fid) for fid in ids]
    return next((films[fid] for fid in (lines or [[]])[0] if fid in films and all(fid in x for x in lines)), None)


def made_rough(x: dict) -> dict:
    """The full size of the look whose rough still an entry's picture (or a take) is; {} when it is a picture like any other."""
    return as_dict(as_dict(made_with(x).get("look")).get("rough"))


def halved(recipe: dict) -> dict:
    """A look at about half its width and height: of the sizes a recipe may have, and none larger than its own, the one nearest to the half
    that keeps the shape within 2 %; the nearest of all where none does."""
    size = as_dict(recipe.get("size"))
    w, h = size.get("width"), size.get("height")
    if not (_number(w, 1, 4096) and _number(h, 1, 4096)):
        return recipe  # problems() says what is wrong with it
    all_ = [(x, y) for x in range(256, max(256, int(w)) + 1, 32) for y in range(256, max(256, int(h)) + 1, 32)]
    same = [(x, y) for x, y in all_ if abs(x * h / (y * w) - 1) <= 0.02]
    x, y = min(same or all_, key=lambda p: (p[0] - w / 2) ** 2 + (p[1] - h / 2) ** 2)
    return {**recipe, "size": {**size, "width": x, "height": y}}


def said(look: dict) -> dict:
    """A look (resolve) as it is kept with the picture it made."""
    return {**{k: look.get(k) for k in SAID}, **({"rough": look["rough"]} if look.get("rough") else {})}


def resolve(data: dict, entry: dict) -> dict:
    """chosen_look; a shot's own picture that this PC makes is a rough still: half that size, with `rough`, the whole size. One made like
    another picture has that one's size, and is rough when that one is."""
    look = chosen_look(data, entry)
    if look["source"] == "like" or not str(entry.get("fills") or "").startswith("shot:") or stills.away(entry.get("route")):
        return look
    return {**look, "recipe": halved(look["recipe"]), "rough": as_dict(look["recipe"].get("size"))}


def chosen_look(data: dict, entry: dict) -> dict:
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
        was = as_dict(like.get("look"))
        return {"recipe": like["recipe"], **{k: was.get(k) for k in ("id", "title")}, "source": "like", "of": like.get("of"),
                **({"rough": was["rough"]} if was.get("rough") else {})}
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


def mark(look: dict, prompt: str) -> str:
    """What a card shows of a picture to be made, as one short mark: the words as sent, the look (resolve) and its settings;
    not the seed, which each making draws. A press sends it back, so words the page never showed are shown first."""
    said = [look.get("id"), look.get("title"), sent(look["recipe"], prompt.strip(), 0)]
    return hashlib.sha1(json.dumps(said, sort_keys=True).encode()).hexdigest()[:16]


def loras_of(recipe: dict) -> list[dict]:
    """A recipe's LoRA rows that name a file, on or off."""
    rows = recipe.get("loras")
    return [x for x in rows if isinstance(x, dict) and isinstance(x.get("path"), str)] if isinstance(rows, list) else []


def loras_on(recipe: dict) -> list[dict]:
    return [x for x in loras_of(recipe) if x.get("on")]


def facts(recipe: dict) -> dict:
    """A recipe's settings for a page: build, size, sampler and the LoRAs that are on. also: what else is sent and is not
    as the guide has it, the shift, the text encoder and the VAE, in words."""
    m = as_dict(recipe.get("model"))
    also = [f"shift {m['shift']}"] if m.get("shift") is not None else []
    also += [f"{WORDS[k]} {file_name(m[k])}" for k in ("clip", "vae") if m.get(k) and m[k] != GUIDE["model"][k]]
    s, size = as_dict(recipe.get("sampler")), as_dict(recipe.get("size"))
    return {"build": file_name(m.get("unet")), "size": f"{size.get('width')}x{size.get('height')}",
            "steps": s.get("steps"), "cfg": s.get("cfg"), "sampler": s.get("sampler_name"),
            "scheduler": s.get("scheduler"), "also": also,
            "loras": [{"name": file_name(x.get("path")), "strength": x.get("strength")} for x in loras_on(recipe)]}


def sized(settings: dict, edit: bool = False, start: bool = False) -> str:
    """What of a picture's settings (facts) decides how long it takes, in words: runs with the same words are compared."""
    n = len(settings["loras"])
    return (f"{settings['size']}, {settings['steps']} steps, {settings['build']}" + (f", {n} LoRA{'s' if n > 1 else ''}" if n else "")
            + (", an edit of a picture" if edit else "") + (", repainting a picture" if start else ""))


def negative_of(recipe: dict) -> str:
    text = as_dict(recipe.get("prompts")).get("negative")
    return text if isinstance(text, str) else ""


def made_view(entry: dict) -> dict:
    """What made a picture, for its page; a fact that was never recorded is None ("not recorded"). references: a list,
    empty when it is on record that none were sent."""
    made, hand = made_with(entry), as_dict(shelf.file(entry).get("made_with"))
    if not made and hand.get("by") == "hand":  # as the desk laid it out; what was sent is the director's
        refs = hand.get("references")
        return {"by_run": False, "by_hand": True, "prompt": hand.get("prompt") or None, "look": None, "seed": None,
                "route": hand.get("route") or None, "references": refs if isinstance(refs, list) else None, "settings": None,
                "style": as_dict(hand.get("style")).get("title"), "changed": hand.get("changed") is True}
    if not made and hand.get("by") == "sent":
        refs = hand.get("references")
        return {"by_run": False, "sent": True, "prompt": hand.get("prompt") or None, "look": None, "seed": None,
                "route": hand.get("route") or None, "references": refs if isinstance(refs, list) else None, "settings": None,
                "size": " x ".join(str(hand.get(k)) for k in ("width", "height")), "usd": hand.get("usd"), "plan": hand.get("plan") is True,
                "style": as_dict(hand.get("style")).get("title"), "changed": hand.get("changed") is True}
    if not made:
        return {"by_run": False, "prompt": entry.get("prompt") or None, "look": None, "seed": None,
                "route": entry.get("route") or None, "references": None, "settings": None}
    recipe, refs = made["recipe"], made.get("references")
    words = next((x for x in (made.get("prompt"), entry.get("prompt")) if isinstance(x, str) and x), "")
    look = as_dict(made.get("look"))
    return {"by_run": True, "prompt": as_dict(recipe.get("prompts")).get("positive") or None,
            "negative": negative_of(recipe) or None,
            "look": {k: look.get(k) for k in ("id", "title", "source", "of")} if look else None,
            "seed": as_dict(recipe.get("sampler")).get("seed"), "route": made.get("route") or entry.get("route") or None,
            "references": refs if isinstance(refs, list) else None, "settings": facts(recipe),
            "style": as_dict(made.get("style")).get("title"), "edit": bool(made.get("edit")),
            "start": as_dict(made.get("start")).get("of"), "graph": made.get("graph") is True, "changed": made.get("changed") is True,
            "mark": mark(resolve({}, {"like": like_of(entry)}), words)}  # of "another like this"


def like_of(entry: dict, whole: bool = False) -> dict:
    """`like` of a picture asked for after this one: its id, and its look when that is on record. whole: of a rough still, the look at
    its full size."""
    made = made_with(entry)
    if not made:
        return {"of": entry["id"]}
    look, recipe = as_dict(made.get("look")), look_of(made["recipe"])
    base = as_dict(made.get("start")).get("steps")  # one that started from a picture took more steps for its share
    if _number(base, 1, 100, True):
        recipe["sampler"]["steps"] = base
    rough = made_rough(entry)
    if rough and whole:
        recipe["size"] = dict(rough)
    return {"of": entry["id"], "look": {**{k: look.get(k) for k in ("id", "title")}, **({"rough": rough} if rough and not whole else {})}, "recipe": recipe}


def problems(recipe) -> list[str]:
    """Why a recipe cannot be rendered as it stands, one sentence each; what ComfyUI offers is asked by the run."""
    r = as_dict(recipe)
    m, s, size = as_dict(r.get("model")), as_dict(r.get("sampler")), as_dict(r.get("size"))
    out = [f"The recipe names no {word}." for word, v in (
        ("model build", m.get("unet")), ("text encoder", m.get("clip")), ("VAE", m.get("vae")),
        ("sampler", s.get("sampler_name")), ("scheduler", s.get("scheduler"))) if not isinstance(v, str) or not v.strip()]

    if not _number(s.get("steps"), 1, 100, True):
        out.append("The steps are a whole number from 1 to 100.")
    if not _number(s.get("cfg"), 0, 30):
        out.append("The CFG is a number from 0 to 30.")
    if not all(_number(size.get(k), 256, 4096, True) and size[k] % 32 == 0 for k in ("width", "height")):
        out.append("The size is width by height, each a multiple of 32 from 256 to 4096.")
    if m.get("shift") is not None and not _number(m["shift"], 0, 100):
        out.append("The shift is a number from 0 to 100.")
    if m.get("shift_node") not in (None, SHIFT_NODE):
        out.append(f"The shift is set with {SHIFT_NODE}, not with {str(m['shift_node'])[:60]}.")
    negative = as_dict(r.get("prompts")).get("negative")
    if not isinstance(negative, (str, type(None))) or len(negative or "") > NEGATIVE_MAX:
        out.append(f"The negative prompt is text of at most {NEGATIVE_MAX} characters.")
    rows = r.get("loras") or []
    if not isinstance(rows, list) or not all(isinstance(x, dict) and isinstance(x.get("path"), str) and x["path"].strip()
                                             and _number(x.get("strength"), -100, 100) for x in rows):
        out.append("Each LoRA needs its file and a strength from -100 to 100.")
    elif not all(isinstance(x.get("trigger", ""), str) for x in rows):
        out.append("A LoRA's trigger words are text.")
    elif not all(isinstance(x.get("on", False), bool) for x in rows):
        out.append("Each LoRA is on or off.")
    elif len(rows) > LORAS_MAX:
        out.append(f"A recipe holds at most {LORAS_MAX} LoRAs, not {len(rows)}.")
    elif len({x["path"] for x in rows}) < len(rows):
        out.append("A LoRA is in the recipe twice.")
    return out
