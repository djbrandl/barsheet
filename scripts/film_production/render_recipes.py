"""Render Krea 2 recipes on the running ComfyUI. Any ComfyUI will do: every node is its own, and a model file is found by its name.

Contract
  in : recipes with model_family "krea" (one file, or every *.json in a folder; the form is looks.py's GUIDE); ComfyUI reachable.
  out: <out>/<recipe stem>_<tag>.png per rendered recipe (the PNG carries the API graph that made it);
       with --thumb also <recipe stem>.thumb.jpg beside the recipe, 320 px longest side; with --contact one labelled contact sheet of the run.
  A recipe the server cannot run, or that fails mid-render, is reported and the rest still render (exit 1 at the end).

The graph: Load UNET -> model-sampling shift, when the recipe has one -> one model-only LoRA per on:true entry, in order -> positive and
negative CLIPTextEncode -> KSampler -> VAEDecode -> SaveImage. Recipes render one after another, so a busy server just makes each wait
longer.

  python scripts/film_production/render_recipes.py <recipe.json|folder> --out DIR [--server http://localhost:8000]
         [--thumb] [--tag pass1] [--contact SHEET.jpg] [--timeout 3600]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production.core import settings  # noqa: E402
from film_production.local_comfy import Comfy, G, offered, same_model  # noqa: E402

CLIP_TYPE = "krea2"
THUMB_MAX, THUMB_QUALITY = 320, 82
TILE_W, TILE_H, LABEL_H, GAP, COLS = 640, 352, 34, 10, 4


# --------------------------------------------------------------------------- #
# recipe -> graph
# --------------------------------------------------------------------------- #
class NotOffered(ValueError):
    """What this ComfyUI does not have: rows of (node class, input or None, the value asked for)."""

    def __init__(self, rows: list[tuple], words: str = ""):
        self.rows = rows
        super().__init__(words or "; ".join(f"{cls}.{name}: {val!r} not offered" for cls, name, val in rows))


class Specs:
    """What this ComfyUI has, asked once: a recipe it cannot run is refused before it is queued."""

    def __init__(self, comfy: Comfy):
        self.c = comfy

    def node(self, class_type: str) -> dict:
        spec = self.c.kind(class_type)
        if spec is None:
            raise NotOffered([(class_type, None, None)], f"the server has no {class_type} node")
        return spec

    def options(self, class_type: str, name: str) -> list:
        self.node(class_type)
        return self.c.options(class_type, name)


def check(specs: Specs, recipe: dict, shift_node: str, loras: list[dict]) -> None:
    """Every file of the recipe under the name this ComfyUI has for it, written into the recipe; NotOffered lists all it does not have."""
    m, s, bad = recipe["model"], recipe["sampler"], []
    for cls, name, holder, key, find in (
            ("UNETLoader", "unet_name", m, "unet", same_model), ("CLIPLoader", "clip_name", m, "clip", same_model),
            ("VAELoader", "vae_name", m, "vae", same_model), *(("LoraLoaderModelOnly", "lora_name", x, "path", offered) for x in loras)):
        if (at := find(specs.options(cls, name), holder[key])) is None:
            bad.append((cls, name, holder[key]))
        else:
            holder[key] = at
    bad += [(cls, name, val) for cls, name, val in (("CLIPLoader", "type", CLIP_TYPE), ("KSampler", "sampler_name", s["sampler_name"]),
                                                    ("KSampler", "scheduler", s["scheduler"])) if val not in specs.options(cls, name)]
    if "shift" not in specs.node(shift_node)["input"]["required"]:
        bad.append((shift_node, "shift", recipe["model"].get("shift")))
    if bad:
        raise NotOffered(bad)


def build_graph(recipe: dict, stem: str, shift_node: str, loras: list[dict]) -> tuple[dict, str]:
    """Return (API graph, id of the SaveImage node)."""
    m, s, size, prompts = recipe["model"], recipe["sampler"], recipe["size"], recipe["prompts"]
    g = G()
    model = g.out(g.add("UNETLoader", "Load UNET", unet_name=m["unet"], weight_dtype="default"))
    if isinstance(m.get("shift"), (int, float)):
        model = g.out(g.add(shift_node, "Shift", model=model, shift=float(m["shift"])))
    for i, lo in enumerate(loras):
        model = g.out(g.add("LoraLoaderModelOnly", f"LoRA {i + 1}", model=model, lora_name=lo["path"],
                            strength_model=float(lo["strength"])))
    clip = g.add("CLIPLoader", "Load Encoder", clip_name=m["clip"], type=CLIP_TYPE, device="default")
    vae = g.add("VAELoader", "Load VAE", vae_name=m["vae"])
    pos = g.add("CLIPTextEncode", "Positive", clip=g.out(clip), text=prompts["positive"])
    neg = g.add("CLIPTextEncode", "Negative", clip=g.out(clip), text=prompts.get("negative") or "")
    lat = g.add("EmptyLatentImage", "Size", width=int(size["width"]), height=int(size["height"]), batch_size=1)
    ks = g.add("KSampler", "Sample", model=model, positive=g.out(pos), negative=g.out(neg), latent_image=g.out(lat),
               seed=int(s["seed"]), steps=int(s["steps"]), cfg=float(s["cfg"]), sampler_name=s["sampler_name"],
               scheduler=s["scheduler"], denoise=1.0)
    dec = g.add("VAEDecode", "Decode", samples=g.out(ks), vae=g.out(vae))
    save = g.add("SaveImage", "Save Still", images=g.out(dec), filename_prefix=f"render_recipes/{stem}")
    return g.nodes, save


# --------------------------------------------------------------------------- #
# outputs
# --------------------------------------------------------------------------- #
def write_thumb(png: Path, recipe_path: Path) -> Path:
    """<stem>.thumb.jpg next to the recipe JSON."""
    from PIL import Image
    out = recipe_path.parent / (recipe_path.stem + ".thumb.jpg")
    with Image.open(png) as im:
        im = im.convert("RGB")
        im.thumbnail((THUMB_MAX, THUMB_MAX))
        im.save(out, "JPEG", quality=THUMB_QUALITY)
    return out


def contact_sheet(rows: list[tuple[str, Path | None]], dest: Path) -> None:
    """One tile per recipe (stem label under it); a recipe with no render gets a FAILED tile."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("arial.ttf", 20)
    except OSError:
        font = ImageFont.load_default(size=20)
    n_rows = -(-len(rows) // COLS)
    cell_h = TILE_H + LABEL_H
    sheet = Image.new("RGB", (COLS * TILE_W + (COLS + 1) * GAP, n_rows * cell_h + (n_rows + 1) * GAP), (20, 20, 22))
    draw = ImageDraw.Draw(sheet)
    for i, (stem, png) in enumerate(rows):
        x, y = GAP + (i % COLS) * (TILE_W + GAP), GAP + (i // COLS) * (cell_h + GAP)
        draw.rectangle([x, y, x + TILE_W, y + TILE_H], fill=(40, 40, 44))
        if png is not None:
            with Image.open(png) as im:
                im = im.convert("RGB")
                im.thumbnail((TILE_W, TILE_H), Image.LANCZOS)
                sheet.paste(im, (x + (TILE_W - im.width) // 2, y + (TILE_H - im.height) // 2))
        else:
            draw.text((x + TILE_W // 2, y + TILE_H // 2), "FAILED", fill=(220, 90, 90), font=font, anchor="mm")
        draw.text((x + 6, y + TILE_H + 6), stem, fill=(235, 235, 235), font=font)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, "JPEG", quality=88)


# --------------------------------------------------------------------------- #
def render_one(c: Comfy, specs: Specs, recipe_path: Path, out_dir: Path, tag: str, thumb: bool,
               timeout: float) -> tuple[Path, Path | None]:
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    family = recipe.get("model_family")
    if family != "krea":
        raise ValueError(f"model_family is {family!r}, this script renders krea recipes only")
    stem = recipe_path.stem
    shift_node = recipe["model"].get("shift_node") or "ModelSamplingAuraFlow"
    loras = [lo for lo in recipe.get("loras", []) if lo.get("on")]
    check(specs, recipe, shift_node, loras)
    nodes, save = build_graph(recipe, stem, shift_node, loras)
    entry = c.wait(c.queue(nodes), timeout=timeout, label=stem)
    files = c.output_files(entry, save)
    if not files:
        raise RuntimeError("the prompt finished without an image")
    png = c.fetch(files[0], out_dir / f"{stem}_{tag}.png")
    return png, (write_thumb(png, recipe_path) if thumb else None)


def main() -> None:
    for x in (sys.stdout, sys.stderr):
        x.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("target", help="a recipe .json or a folder of them")
    ap.add_argument("--out", required=True, help="folder for <stem>_<tag>.png")
    ap.add_argument("--server", default=settings.comfy_url())
    ap.add_argument("--thumb", action="store_true", help="also write <stem>.thumb.jpg beside each recipe JSON")
    ap.add_argument("--tag", default="pass1", help="suffix of the output PNG name (default pass1)")
    ap.add_argument("--contact", default="", help="write a contact sheet of the run to this .jpg")
    ap.add_argument("--timeout", type=float, default=3600, help="seconds one recipe may take, queue wait included")
    a = ap.parse_args()

    target = Path(a.target).resolve()
    recipes = sorted(target.glob("*.json")) if target.is_dir() else [target]
    if not recipes:
        sys.exit(f"no recipe .json files in {target}")
    out_dir = Path(a.out).resolve()
    c = Comfy(a.server if a.server.startswith("http") else f"http://{a.server}")
    if not c.alive():
        sys.exit(f"ComfyUI is not reachable at {c.url}")
    specs = Specs(c)

    results: list[tuple[str, Path | None, str]] = []
    for rp in recipes:
        t0 = time.time()
        try:
            png, thumb = render_one(c, specs, rp, out_dir, a.tag, a.thumb, a.timeout)
            msg = f"OK   {rp.stem}  {time.time() - t0:.0f}s  {png}" + (f"  thumb {thumb.name}" if thumb else "")
            results.append((rp.stem, png, msg))
        except Exception as e:  # noqa: BLE001 - one recipe must not stop the rest
            msg = f"FAIL {rp.stem}  {time.time() - t0:.0f}s  {e}"
            results.append((rp.stem, None, msg))
        print(msg, flush=True)

    if a.contact:
        contact_sheet([(stem, png) for stem, png, _ in results], Path(a.contact).resolve())
        print(f"contact sheet: {Path(a.contact).resolve()}")
    failed = sum(1 for _, png, _ in results if png is None)
    print(f"{len(results) - failed} rendered, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
