"""Two changes to the Krea graph that starts from words alone (render_recipes.build_graph): start from a picture and
repaint part of it, or edit a picture by an instruction.

  start  {path, denoise}: the picture becomes the first latent, and the sampler repaints that share of it
  edit   {path}: the picture goes to the model and to the text encoder, both, as the Krea 2 Identity Edit LoRA was trained; the graph's
         text encode nodes give way to those of the add-on that LoRA comes with (ADDON), the one thing here that is not ComfyUI's own

path is the name ComfyUI has the picture under, once it was uploaded. Stdlib only."""
from __future__ import annotations

ADDON = "github.com/lbouaraba/comfyui-krea2edit"
ADDON_NODES = ("Krea2EditModelPatch", "Krea2EditGroundedEncode")
START_NODES = ("LoadImage", "VAEEncode")
EDIT_NODES = (*START_NODES, *ADDON_NODES)
REF_BOOST, GROUNDING = 4.0, 768  # the add-on's own example


def needs(edit, start) -> list[str]:
    return list(dict.fromkeys([*(EDIT_NODES if edit else ()), *(START_NODES if start else ())]))


def _one(nodes: dict, kind: str) -> str:
    return next(k for k, n in nodes.items() if n["class_type"] == kind)


def reshape(nodes: dict, edit: dict | None, start: dict | None) -> dict:
    """The graph with the changes, in place."""
    ks = nodes[_one(nodes, "KSampler")]["inputs"]
    vae = nodes[_one(nodes, "VAEDecode")]["inputs"]["vae"]

    def add(kind: str, title: str, **inputs) -> list:
        nid = str(max(int(k) for k in nodes) + 1)
        nodes[nid] = {"class_type": kind, "inputs": inputs, "_meta": {"title": title}}
        return [nid, 0]

    def picture(title: str, path: str) -> list:
        return add("LoadImage", title, image=path)

    if start:
        ks["latent_image"] = add("VAEEncode", "Start From", pixels=picture("Start Picture", start["path"]), vae=vae)
        ks["denoise"] = float(start["denoise"])
    if edit:
        source = picture("Parent Picture", edit["path"])
        ks["model"] = add("Krea2EditModelPatch", "Edit", model=ks["model"], vae=vae, source_image=source,
                          source_latent=add("VAEEncode", "Parent", pixels=source, vae=vae), target_latent=ks["latent_image"],
                          ref_boost=REF_BOOST, ref_boost_a=1.0, fit_mode="fit")
        for side in ("positive", "negative"):
            node = nodes[ks[side][0]]
            node["class_type"] = "Krea2EditGroundedEncode"
            node["inputs"] = {"clip": node["inputs"]["clip"], "prompt": node["inputs"]["text"], "image": source,
                              "grounding_px": GROUNDING}
    return nodes
