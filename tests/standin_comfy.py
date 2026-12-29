"""A stand-in ComfyUI for stills: a server that answers what a render asks, and a ComfyUI folder with
its models, LoRAs and recipes. It draws a flat picture carrying the graph it was sent, as ComfyUI's SaveImage does. No GPU, no
port 8000."""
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
PICTURE_NODES = ("LoadImage", "VAEEncode", "Krea2EditModelPatch", "Krea2EditGroundedEncode")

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


def workspace(home: Path) -> Path:
    """A ComfyUI folder, with the lists some directors keep in one; the model files are empty stand-ins."""
    def put(rel: str, text: str = "") -> None:
        f = home / rel.replace("\\", "/")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    for b in BUILDS:
        put(f"models/diffusion_models/{b}")
    put("models/diffusion_models/flux/flux_dev.safetensors")  # not a Krea build
    for lo in LORAS:
        put(f"models/loras/{lo}")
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
        self.uploads = {}  # name: the picture it was given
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
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/upload/image":
                    name, data = raw.split(b'filename="', 1)[1].split(b'"', 1)
                    owner.uploads[name.decode()] = data.split(b"\r\n\r\n", 1)[1].split(b"\r\n--", 1)[0]
                    return self.answer(json.dumps({"name": name.decode(), "subfolder": "", "type": "input"}).encode())
                body = json.loads(raw or b"{}")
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
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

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
