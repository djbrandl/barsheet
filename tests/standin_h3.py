"""A stand-in ComfyUI with H3's own nodes, as an ordinary one has them: it says what it offers, keeps what is uploaded, and ends every job
with one small video. No GPU, no port 8000."""
from __future__ import annotations

import json
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FILES = {"UNETLoader": ("unet_name", ["minimax_h3_fl2va_pruned_int8_convrot.safetensors", "h3\\minimax_h3_ref2va_pruned_int8_convrot.safetensors"]),
         "CLIPLoader": ("clip_name", ["qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"]),
         "VAELoader": ("vae_name", ["minimax_h3_video_vae_fp16.safetensors", "minimax_h3_audio_vae_fp32.safetensors"]),
         "LoraLoaderModelOnly": ("lora_name", ["minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
                                               "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors", "style/ink.safetensors"])}


def _grows(name: str, kind: str) -> list:
    return ["COMFY_AUTOGROW_V3", {"template": {"input": {"required": {name: [kind, {}]}}, "prefix": name + "_", "min": 0, "max": 9}}]


def _choice(*options) -> list:
    return ["COMFY_DYNAMICCOMBO_V3", {"options": [{"key": k, "inputs": {"required": {}, "optional": of}} for k, of in options]}]


_ENCODING = _choice(("auto", {}), ("re-encode", {"crf": ["FLOAT", {"default": 18.0}]}))
_SIZE = {"prompt": ["STRING", {"multiline": True}], "width": ["INT", {}], "height": ["INT", {}], "length": ["INT", {}]}
_NODES = {  # name: (required, optional, what it gives)
    "MiniMaxH3SigmaShift": ({"model": ["MODEL", {}], "shift_video": ["FLOAT", {}], "shift_audio": ["FLOAT", {}]}, {}, ["MODEL"]),
    "LoadImage": ({"image": [[], {"image_upload": True}]}, {}, ["IMAGE", "MASK"]),
    "LoadAudio": ({"audio": ["COMBO", {"options": [], "audio_upload": True}]}, {}, ["AUDIO"]),
    "LoadVideo": ({"file": ["COMBO", {"options": [], "video_upload": True}]}, {}, ["VIDEO"]),
    "MiniMaxH3ImageToVideo": ({"clip": ["CLIP", {}], "vae": ["VAE", {}], **_SIZE},
                              {"first_frame": ["IMAGE", {}], "last_frame": ["IMAGE", {}]}, ["CONDITIONING", "LATENT"]),
    "MiniMaxH3ReferenceToVideo": ({"clip": ["CLIP", {}], **_SIZE, "ref_image_size": ["COMBO", {"default": "match", "options": ["match", "max"]}]},
                                  {"vae": ["VAE", {}], "audio_vae": ["VAE", {}], "ref_images": _grows("ref_image", "IMAGE"), "ref_videos": _grows("ref_video", "IMAGE"),
                                   "ref_audios": _grows("ref_audio", "AUDIO")}, ["CONDITIONING", "LATENT"]),
    "MiniMaxH3AddGuide": ({"positive": ["CONDITIONING", {}], "latent": ["LATENT", {}], "frame_idx": ["INT", {"default": 0}]},
                          {"vae": ["VAE", {}], "audio_vae": ["VAE", {}], "image": ["IMAGE", {}], "audio": ["AUDIO", {}]}, ["CONDITIONING"]),
    "RandomNoise": ({"noise_seed": ["INT", {"control_after_generate": True}]}, {}, ["NOISE"]),
    "BasicGuider": ({"model": ["MODEL", {}], "conditioning": ["CONDITIONING", {}]}, {}, ["GUIDER"]),
    "KSamplerSelect": ({"sampler_name": ["COMBO", {"options": ["euler", "res_multistep"]}]}, {}, ["SAMPLER"]),
    "BasicScheduler": ({"model": ["MODEL", {}], "scheduler": ["COMBO", {"options": ["simple"]}], "steps": ["INT", {}], "denoise": ["FLOAT", {}]}, {},
                       ["SIGMAS"]),
    "SamplerCustomAdvanced": ({"noise": ["NOISE", {}], "guider": ["GUIDER", {}], "sampler": ["SAMPLER", {}], "sigmas": ["SIGMAS", {}],
                               "latent_image": ["LATENT", {}]}, {}, ["LATENT", "LATENT"]),
    "VAEDecode": ({"samples": ["LATENT", {}], "vae": ["VAE", {}]}, {}, ["IMAGE"]),
    "VAEDecodeAudio": ({"samples": ["LATENT", {}], "vae": ["VAE", {}]}, {}, ["AUDIO"]),
    "CreateVideo": ({"images": ["IMAGE", {}], "fps": ["FLOAT", {"default": 30.0}]},
                    {"audio": ["AUDIO", {}], "bit_depth": ["COMBO", {"default": "auto", "options": ["auto", 8, 10]}]}, ["VIDEO"]),
    "SaveVideo": ({"video": ["VIDEO", {}], "filename_prefix": ["STRING", {}],
                   "format": _choice(("auto", {}), ("mp4", {"codec": _choice(("auto", {}), ("h264", {"encoding": _ENCODING}))}))}, {}, []),
    "GetVideoComponents": ({"video": ["VIDEO", {}]}, {}, ["IMAGE", "AUDIO", "FLOAT"]),
    "ImageFromBatch": ({"image": ["IMAGE"], "batch_index": ["INT", {}], "length": ["INT", {}]}, {}, ["IMAGE"]),
    "ImageScale": ({"image": ["IMAGE", {}], "upscale_method": [["bilinear", "lanczos"]], "width": ["INT", {}], "height": ["INT", {}],
                    "crop": [["disabled", "center"]]}, {}, ["IMAGE"]),
    "TrimAudioDuration": ({"audio": ["AUDIO", {}], "start_index": ["FLOAT", {}], "duration": ["FLOAT", {}]}, {}, ["AUDIO"]),
}


def offers(files: dict = FILES) -> dict:
    """/object_info: every node H3 needs, with these model files."""
    def of(name: str) -> list:
        return [files[name][1]]
    rows = {**_NODES,
            "UNETLoader": ({"unet_name": of("UNETLoader"), "weight_dtype": [["default"]]}, {}, ["MODEL"]),
            "LoraLoaderModelOnly": ({"model": ["MODEL"], "lora_name": of("LoraLoaderModelOnly"), "strength_model": ["FLOAT", {}]}, {}, ["MODEL"]),
            "CLIPLoader": ({"clip_name": of("CLIPLoader"), "type": [["krea2", "minimax"]]}, {"device": [["default", "cpu"], {}]}, ["CLIP"]),
            "VAELoader": ({"vae_name": of("VAELoader")}, {}, ["VAE"])}
    return {k: {"input": {"required": need, "optional": may}, "output": gives} for k, (need, may, gives) in rows.items()}


class H3Comfy:
    """`saved`: the workflows put there; `uploads`: {name: bytes}; `graphs`: every job, in order; `asked`: each POST. `ends`: how a job ends,
    "success" or the message it fails with; `films`: what the jobs give back, the last one again and again."""

    def __init__(self):
        self.saved, self.uploads, self.graphs, self.asked, self.running = {}, {}, [], [], []
        self.offers, self.ends, self.films = offers(), "success", [b"a video"]
        self.made, self.lost = {}, False  # /history as a whole; lost: it was restarted, and knows no job
        owner = self

        class H(BaseHTTPRequestHandler):
            def answer(self, code, x):
                body = x if isinstance(x, bytes) else json.dumps(x).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                at = urllib.parse.urlsplit(self.path)
                if at.path == "/object_info":
                    return self.answer(200, owner.offers)
                if at.path.startswith("/object_info/"):
                    k = at.path.rsplit("/", 1)[1]
                    return self.answer(200, {k: owner.offers[k]} if k in owner.offers else {})
                if at.path == "/history":
                    return self.answer(200, owner.made)
                if at.path.startswith("/history/"):
                    if owner.lost:
                        return self.answer(200, {})
                    return self.answer(200, owner.record(at.path.rsplit("/", 1)[1]))
                if at.path == "/view":
                    n = int(re.search(r"\d+", urllib.parse.parse_qs(at.query)["filename"][0])[0])
                    return self.answer(200, owner.films[min(n, len(owner.films)) - 1])
                self.answer(200, {"queue_running": owner.running, "queue_pending": []} if at.path == "/queue" else {})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                owner.asked.append(self.path)
                at, _, how = self.path.partition("?")
                if at == "/upload/image":
                    name = re.search(rb'filename="([^"]+)"', body)[1].decode()
                    owner.uploads[name] = body.split(b'filename="', 1)[1].split(b"\r\n\r\n", 1)[1].split(b"\r\n--", 1)[0]
                    return self.answer(200, {"name": name, "subfolder": "", "type": "input"})
                if at == "/prompt":
                    owner.graphs.append(json.loads(body)["prompt"])
                    return self.answer(200, {"prompt_id": f"job{len(owner.graphs)}"})
                if at == "/free":
                    return self.answer(200, b"")
                if not at.startswith("/userdata/") or how != "overwrite=false":
                    return self.answer(405, {})
                name = urllib.parse.unquote(at[len("/userdata/"):])
                if name in owner.saved:
                    return self.answer(409, {})
                owner.saved[name] = json.loads(body)
                self.answer(200, name)

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def record(self, pid: str) -> dict:
        n = int(pid.removeprefix("job"))
        if self.ends != "success":
            return {pid: {"status": {"status_str": "error", "messages": [["execution_error", {
                "node_type": "SamplerCustomAdvanced", "exception_type": "OutOfMemoryError", "exception_message": self.ends}]]}}}
        save = next(k for k, x in self.graphs[n - 1].items() if x["class_type"] == "SaveVideo")
        return {pid: {"status": {"status_str": "success"}, "outputs": {save: {"images": [
            {"filename": f"clip_{n:05}_.mp4", "subfolder": "barsheet_h3", "type": "output"}]}}}}

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
