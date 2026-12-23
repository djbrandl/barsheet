"""A stand-in ComfyUI for stills: a server that answers what a render asks, and a folder laid out like the ComfyUI
workspace (models, LoRAs, recipes, the client package). It draws a flat picture carrying the graph it was sent, as
ComfyUI's SaveImage does. No GPU, no port 8000; the real workspace is only read by the one test that says so."""
from __future__ import annotations

import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

BUILD = "krea\\krea2_turbo_fp8_scaled.safetensors"
BUILDS = (BUILD, "krea\\krea2_raw_fp8.safetensors", "krea\\merges\\krea2_other.safetensors")
CLIP, VAE = "qwen3vl_4b_bf16.safetensors", "qwen_image_vae.safetensors"
INK, GRAIN, ZOOM = ("krea2\\style\\ink_wash.safetensors", "krea2\\realism\\film_grain.safetensors",
                    "krea2\\slider\\zoom.safetensors")
LORAS = (INK, GRAIN, ZOOM)
EDIT = "krea2\\edit\\krea2_identity_edit_v1_2__edit_identity_v1p2.safetensors"
PICTURE_NODES = ("VHS_LoadImagePath", "VAEEncode", "Krea2EditModelPatch", "Krea2EditGroundedEncode")

# the two modules render_recipes.py takes from the workspace, as small as it needs them
COMMON = '''import json, sys, time, urllib.parse, urllib.request
def utf8_stdout(): pass
class Comfy:
    def __init__(self, url): self.url = url.rstrip("/")
    def _get(self, path, timeout=30):
        with urllib.request.urlopen(self.url + path, timeout=timeout) as r: return json.loads(r.read())
    def queue(self, graph):
        req = urllib.request.Request(self.url + "/prompt", data=json.dumps({"prompt": graph}).encode())
        with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read())["prompt_id"]
    def _post(self, path, payload, timeout=60):
        req = urllib.request.Request(self.url + path, data=json.dumps(payload).encode())
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read() or b"{}")
    def wait(self, pid, timeout=3600, poll=3.0, label=""):
        """As the real one: a closed server is taken for a busy one, and at the time limit whatever runs is stopped."""
        t0 = time.time()
        while True:
            try: hist = self._get(f"/history/{pid}")
            except OSError: hist = {}
            if time.time() - t0 > timeout:
                self._post("/interrupt", {})
                raise TimeoutError(f"{label} interrupted")
            if pid in hist:
                if hist[pid]["status"]["status_str"] == "error":
                    raise RuntimeError(f"{label} failed: {json.dumps(hist[pid]['status'])}")
                return hist[pid]
            time.sleep(min(poll, 0.05))
    def output_files(self, entry, node_id=None): return entry["outputs"].get(node_id, {}).get("images", [])
    def fetch(self, f, dest):
        q = urllib.parse.urlencode({k: f[k] for k in ("filename", "subfolder", "type")})
        with urllib.request.urlopen(self.url + "/view?" + q, timeout=30) as r: dest.write_bytes(r.read())
        return dest
'''
GRAPHS = '''class G:
    def __init__(self): self.nodes = {}
    def add(self, class_type, title, **inputs):
        nid = str(len(self.nodes) + 1)
        self.nodes[nid] = {"class_type": class_type, "inputs": inputs, "_meta": {"title": title}}
        return nid
    def out(self, nid, slot=0): return [nid, slot]
'''


KREA_GUIDE = """# Prompting Krea 2

## Order of a new prompt (the stand-in's list)

1. Camera angle and framing, who the subject is (ages as "NNyo") and what they are doing.
2. Head, gaze and **expression**.
3. Hair, then skin and what is on it.
4. Body build.
5. Clothing: fabric, colour.
6. Each arm and hand placed, then legs.
7. Background: named objects with their side.
8. Lighting with its direction and shadows.
9. A closing sentence on the capture or medium.

## Another part

1. Not of the list.
"""


def recipe(**over) -> dict:
    """A whole recipe as the workspace's loader keeps them."""
    r = {"$schema": "comfyui_recipe/v1", "model_family": "krea", "notes": "", "source": "civitai",
         "model": {"unet": BUILD, "clip": CLIP, "vae": VAE, "shift": 3.0, "shift_node": "ModelSamplingAuraFlow"},
         "prompts": {"positive": "a lighthouse in fog", "negative": "text"},
         "sampler": {"seed": 77, "steps": 12, "cfg": 1.5, "sampler_name": "euler", "scheduler": "beta", "denoise": 1.0},
         "size": {"width": 1024, "height": 1024},
         "loras": [{"path": INK, "strength": 0.8, "strength_clip": 0.8, "on": True},
                   {"path": GRAIN, "strength": 0.4, "strength_clip": 0.4, "on": False}]}
    return {**r, **over}


def workspace(home: Path, client: bool = True) -> Path:
    """A folder laid out as the ComfyUI workspace; the model files are empty stand-ins."""
    def put(rel: str, text: str = "") -> None:
        f = home / rel.replace("\\", "/")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    for b in BUILDS:
        put(f"models/diffusion_models/{b}")
    put("models/diffusion_models/flux/flux_dev.safetensors")  # not a Krea build
    for lo in LORAS:
        put(f"models/loras/{lo}")
    put("_shared/models/krea/prompting.md", KREA_GUIDE)
    put("models/loras/h3/motion/other_family.safetensors")
    put("models/loras/" + INK.removesuffix(".safetensors") + ".txt", "inkwash style\n")
    put("models/loras/LORA_INDEX.md", "# LoRAs\n\n| path | family | trigger | weight | notes |\n|------|--------|---------|--------|-------|\n"
        "| `krea2/realism/film_grain.safetensors` | krea2 | `grainy film`, `35mm` | 0.8 | grain |\n"
        "| `krea2/slider/zoom.safetensors` | krea2 | (none) | (sweep) | dial |\n")
    put("models/loras/" + GRAIN.removesuffix(".safetensors") + ".txt", "# Film Grain / v1\n")
    put("user/default/lora_profiles.json", json.dumps({"profiles": {
        "aa": {"file": INK, "kind": "style", "default": 0.7, "min": 0.3, "max": 1.2, "summary": "ink lines"}}}))
    put("user/default/workflows/recipes/krea/lighthouse.json", json.dumps(recipe()))
    put("user/default/workflows/recipes/krea/bare.json", json.dumps({
        "$schema": "comfyui_recipe/v1", "model_family": "krea", "prompts": {"positive": "a mill"}, "loras": []}))
    put("user/default/workflows/recipes/flux/other.json", json.dumps(recipe(model_family="flux")))
    put("user/default/workflows/recipes/krea/broken.json", "{not json")
    if client:
        put("scripts/digital_double/__init__.py")
        put("scripts/digital_double/common.py", COMMON)
        put("scripts/digital_double/graphs.py", GRAPHS)
    return home


class StillComfy:
    """mode: ok, error (the job fails), no_graph (metadata switched off), garbage (not a picture). seconds: how long one
    takes. canvas_ran(): a job of the canvas ran and ended. `graphs` holds every graph that was queued, `posts` what else was asked of it. forget(): it was restarted, and
    knows no job. on_specs: called when it is asked what it offers."""

    def __init__(self, mode: str = "ok", seconds: float = 0.0):
        self.mode, self.seconds = mode, seconds
        self.posts, self.stopped, self.on_specs = [], set(), lambda: None
        self.running, self.pending, self.graphs, self.done_at = [], [], [], {}
        self.picture_nodes = PICTURE_NODES  # the parts a render that starts from a picture needs; () : not installed
        self.ids = []  # of each graph, as it was sent with it
        self.lose_answer = False  # /prompt takes the job and answers 500
        self.mute = 0  # how many asks for a job's record get a 500
        self.others = []  # (when, id, its record): jobs ComfyUI ran that no desk sent
        owner = self

        class H(BaseHTTPRequestHandler):
            def answer(self, body: bytes, kind="application/json", code=200):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                u = urlsplit(self.path)
                if u.path == "/view":
                    n = int(parse_qs(u.query)["filename"][0].split("_")[1])
                    return self.answer(owner.picture(n), "image/png")
                if u.path.startswith("/history/") and owner.mute:
                    owner.mute -= 1
                    return self.answer(b"{}", code=500)
                out = owner.newest() if self.path == "/history?max_items=1" else owner.get(u.path)
                return self.answer(json.dumps(out if out is not None else {}).encode(), code=200 if out is not None else 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if self.path in ("/interrupt", "/queue"):
                    owner.posts.append((self.path, body))
                    for pid in [body.get("prompt_id")] if self.path == "/interrupt" else body["delete"]:
                        owner.stopped.add(pid)
                    return self.answer(b"")
                if self.path != "/prompt":
                    return self.answer(b"{}", code=404)
                owner.ids.append(body.get("prompt_id") or f"p{len(owner.ids) + 1}")
                owner.graphs.append(body["prompt"])
                owner.done_at[len(owner.graphs)] = time.monotonic() + owner.seconds
                return self.answer(json.dumps({"prompt_id": owner.ids[-1]}).encode(), code=500 if owner.lose_answer else 200)

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def get(self, path: str):
        if path == "/queue":
            going = [[n, self.ids[n - 1], {}, {}, []] for n, t in self.done_at.items() if t > time.monotonic() and self.ids[n - 1] not in self.stopped]
            return {"queue_running": self.running + going, "queue_pending": self.pending}
        if path == "/system_stats":
            return {"system": {"comfyui_version": "stand-in"}}
        if path.startswith("/object_info/"):
            self.on_specs()
            cls = path.rsplit("/", 1)[1]
            lists = {"UNETLoader": {"unet_name": [list(BUILDS)]}, "VAELoader": {"vae_name": [[VAE]]},
                     "CLIPLoader": {"clip_name": ["COMBO", {"options": [CLIP]}], "type": [["krea2", "flux"]]},
                     "KSampler": {"sampler_name": [["euler", "res_2s"]], "scheduler": [["beta", "simple"]]},
                     "LoraLoaderModelOnly": {"lora_name": [[*LORAS, EDIT]]}, **{k: {} for k in self.picture_nodes},
                     "ModelSamplingAuraFlow": {"shift": ["FLOAT", {}]}}
            return {cls: {"input": {"required": lists[cls]}}} if cls in lists else {}
        if path.startswith("/history/"):
            pid = path.rsplit("/", 1)[1]
            if pid not in self.ids:
                return {}
            n = self.ids.index(pid) + 1
            if pid in self.stopped:
                return {pid: {"status": {"status_str": "error", "completed": False, "messages": [
                    ["execution_interrupted", {"prompt_id": pid}]]}, "outputs": {}}}
            if self.done_at.get(n, float("inf")) > time.monotonic():
                return {}
            if self.mode == "error":
                return {pid: {"status": {"status_str": "error", "completed": False, "messages": [
                    ["execution_error", {"exception_message": "out of memory in secret_node"}]]}, "outputs": {}}}
            save = next(k for k, v in self.graphs[n - 1].items() if v["class_type"] == "SaveImage")
            return {pid: {"status": {"status_str": "success", "completed": True}, "outputs": {
                save: {"images": [{"filename": f"still_{n}_.png", "subfolder": "render_recipes", "type": "output"}]}}}}
        return None

    def picture(self, n: int) -> bytes:
        if self.mode == "garbage":
            return b"<html>no</html>"
        from PIL import Image, PngImagePlugin
        graph = self.graphs[n - 1]
        size = next(v["inputs"] for v in graph.values() if v["class_type"] == "EmptyLatentImage")
        seed = next(v["inputs"]["seed"] for v in graph.values() if v["class_type"] == "KSampler")
        meta = PngImagePlugin.PngInfo()
        if self.mode != "no_graph":
            meta.add_text("prompt", json.dumps(graph))
        out = io.BytesIO()
        Image.new("RGB", (size["width"] // 8, size["height"] // 8), (seed % 200, seed // 7 % 200, 90)).save(out, "PNG", pnginfo=meta)
        return out.getvalue()

    def newest(self) -> dict:
        """The last job that ended, whoever sent it, as GET /history?max_items=1 gives it."""
        now = time.monotonic()
        mine = [(t, self.ids[n - 1], {"prompt": [n, self.ids[n - 1], self.graphs[n - 1], {"client_id": "a-desk"}, []]}) for n, t in self.done_at.items() if t <= now]
        return {pid: job for _, pid, job in sorted([*mine, *self.others], key=lambda x: x[0])[-1:]}

    def canvas_ran(self, pid: str = "canvas", job: object = None) -> None:
        self.others.append((time.monotonic(), pid, job or {
            "prompt": [1, pid, {}, {"client_id": "a-browser", "extra_pnginfo": {"workflow": {}}}, []],
            "status": {"messages": [["execution_start", {"timestamp": int(time.time() * 1000)}]]}}))

    def forget(self):
        self.done_at.clear()
        self.others.clear()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
