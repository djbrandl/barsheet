"""Render an H3 take on this PC's ComfyUI: one clip, or one long take made of parts that run into each other.

    python scripts/film_production/h3_render.py video --prompt-file p.txt --out take.mp4 [--first a.png] [--last b.png]
        [--ref who.png ...] [--ref-video blockout.mp4 ...] [--ref-audio voice.wav ...] [--anchor still.png@FRAME ...] [--audio track.wav]
        [--pin-audio line.wav@FRAME+SECONDS ...] [--carry-on earlier.mp4] [--duration 5] [--width 1344 --height 768] [--final] [--steps N] [--seed N] [--lora NAME[:STRENGTH] ...]
    python scripts/film_production/h3_render.py chain spec.json --out take.mp4 [--parts take.parts] [--again K --kept earlier.parts]
    python scripts/film_production/h3_render.py check [--ref] [--final]     # what this ComfyUI lacks for one, and nothing else

--comfy URL (env COMFY_URL): the address of ComfyUI. Any ComfyUI with H3's own nodes will do: every node used is ComfyUI's, and a model
file is found by its name in whatever folder it is in. The files, from huggingface.co/Comfy-Org/MiniMax-H3, are in FILES.

What a clip is made from follows from what it is given: nothing is words alone; --first, --first with --last; --ref is reference
pictures (<Picture N> in the prompt is the Nth), which go with neither. --anchor holds a still at a frame and --audio a soundtrack from
the start, both without --ref. --ref-audio is a loose reference (<Audio N>), only beside --ref. --pin-audio holds a recording at a frame:
it is heard there, in that voice, and the mouth is made to it. --ref-video is a blockout or another video whose cuts, camera and moves the
prompt speaks of (<Video N>), only beside --ref and without --carry-on; laid_guide says how it is sent.

--carry-on: the clip goes on from an earlier video, from words alone or beside --ref. It opens on that video's last CARRY frames, picture and
sound, held; they are cut off again, so the file begins with the frame after them. Its words' times and the recordings held in it are moved
later by as much (carried_words), and --duration is what is delivered.

A draft uses a speed LoRA and 10 steps, --final none and 20. After it is made the colours are held steady (colour_hold.py), but for a clip
with stills held inside it, which is several shots by design.

chain: every part is a clip from reference pictures, its own panel. A later part opens on the last CARRY frames of the one before, picture and
sound, held; in the finished take those frames are faded one into the other, so nothing is seen twice. The spec is what targets.py writes:
{width, height, frames_per_scene, steps, header, footer, scenes: [{panel, seed, beat}]}; @panelN in a part's words is its panel.

--parts: the parts are kept there as they were joined, with PARTS_FILE. --again K makes part K again and no other: the rest come from the folder
--kept, unchanged. It opens as it does in a whole run and is held, picture only, on the first END_HOLD frames of the part after it; END_CUT
frames into those the picture cuts to that part, and the sound is faded across the cut."""
from __future__ import annotations

import argparse
import functools
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from film_production import colour_hold  # noqa: E402
from film_production.core import base, comfy as comfy_, files, idents, settings  # noqa: E402
from film_production.local_comfy import Comfy, G, file_name, offered  # noqa: E402

FPS = 24
MAX_S = 15  # longer is past what H3 was trained on
SNAP = 32
CARRY = 39  # frames a later part of a chain, and a clip that goes on from another, opens on
CARRY_S = CARRY / FPS
END_HOLD = 22  # frames of the part after it that a part made again is held on, where they come in it
END_CUT = 17  # frames into those, the picture cuts to the part after it
CUT_FADE_S = 0.125  # the sound is faded across that cut
PARTS_FILE = "parts.json"  # beside the parts of a long take: what they are and how they are joined
NOT_KEPT = "its parts were not kept"
FADE, CUT = "fade", "cut"  # the two joins
CARRY_MAX_S = MAX_S - CARRY_S  # the longest clip that goes on from another: the frames it opens on are made with it
SHAPE_TOL = 0.01  # a picture whose shape is further off than this would be stretched or cropped
PREFIX = "barsheet_h3"  # the folder of its clips in ComfyUI's output
JOB = "ComfyUI job: "  # the line that names each job it sends (h3_run.py stops the last one)
SOURCE = "huggingface.co/Comfy-Org/MiniMax-H3"
KITCHEN = "comfy kitchen attention"  # faster, on the cards that have it

# each file: (the node that loads it, its input, ComfyUI's folder for it, the names known to work with the best first, any other that will do)
FILES = {
    "fl2va": ("UNETLoader", "unet_name", "diffusion_models", ("minimax_h3_fl2va_pruned_int8_convrot.safetensors",), r"minimax_h3_fl2va"),
    "ref2va": ("UNETLoader", "unet_name", "diffusion_models", ("minimax_h3_ref2va_pruned_int8_convrot.safetensors",), r"minimax_h3_ref2va"),
    "clip": ("CLIPLoader", "clip_name", "text_encoders", ("qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
                                                         "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"), r"qwen3vl_32b_minimax_h3"),
    "vae": ("VAELoader", "vae_name", "vae", ("minimax_h3_video_vae_int8_convrot.safetensors",), r"minimax_h3_video_vae"),
    "audio_vae": ("VAELoader", "vae_name", "vae", ("minimax_h3_audio_vae_fp32.safetensors",), r"minimax_h3_audio_vae"),
    "speed_fl2va": ("LoraLoaderModelOnly", "lora_name", "loras", (
        "minimax_h3_turbo_v4_step600_ema_pruned_comfyui.safetensors", "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
        "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors"), r"minimax_h3_fl2v_turbo"),
    "speed_ref2va": ("LoraLoaderModelOnly", "lora_name", "loras", (
        "MiniMax-H3-Ref2VA-Acc-8Step_pruned_comfy.safetensors", "minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors",
        "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"), r"minimax_h3_ref2v_turbo"),
}
OFFICIAL = {"speed_fl2va": "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
            "speed_ref2va": "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"}  # the one to name to somebody who has none
NODES = ("MiniMaxH3ImageToVideo", "MiniMaxH3ReferenceToVideo", "MiniMaxH3AddGuide", "MiniMaxH3SigmaShift", "CreateVideo", "SaveVideo",
         "SamplerCustomAdvanced")


class Refused(Exception):
    """The render does not start, or did not make it: the reason, for the log and the director."""


class OtherShape(Refused):
    """The earlier video is of another shape. its: its size; fits: the size nearest the one asked for that has its shape, or None."""

    def __init__(self, name: str, its: tuple[int, int], w: int, h: int):
        super().__init__(f"the earlier video {name} is {its[0]}x{its[1]} and this one {w}x{h}, which is another shape")
        shape = its[0] / its[1]
        near = [(x, y) for y in range(SNAP, w * h // SNAP + 1, SNAP) for x in [round(y * shape / SNAP) * SNAP]
                if x and x * y <= w * h and abs(x / y - shape) <= SHAPE_TOL * shape]
        self.its, self.fits = "{}x{}".format(*its), "{}x{}".format(*near[-1]) if near else None


def length_of(frames: int) -> int:
    """The nearest count H3 makes, not under this one: 5 and then steps of 17."""
    n = max(5, frames)
    return n if (n - 5) % 17 == 0 else n + (17 - (n - 5) % 17)


def file_of(c: Comfy, what: str) -> str | None:
    """A file as this ComfyUI lists it."""
    node, name, _, known, other = FILES[what]
    have = [x for x in c.options(node, name) if isinstance(x, str)]
    for k in known:
        if at := offered(have, k) or next((x for x in have if file_name(x) == k), None):
            return at
    return next((x for x in have if re.match(other, file_name(x), re.I)), None)


def lacks(c: Comfy, ref: bool, final: bool) -> list[str]:
    """What this ComfyUI does not have for a take, a sentence each."""
    gone = [n for n in NODES if c.kind(n) is None]
    if gone:
        return [f"This ComfyUI is too old for H3: it has no {gone[0]}. Update ComfyUI."]
    model = "ref2va" if ref else "fl2va"
    want = [model, "clip", "vae", "audio_vae", *([] if final else [f"speed_{model}"])]
    return [f"ComfyUI has no {OFFICIAL.get(w) or FILES[w][3][0]}. It goes into ComfyUI's models/{FILES[w][2]} and comes from {SOURCE}." for w in want
            if file_of(c, w) is None]


def missing(at: str | Comfy, ref: bool, final: bool, loras: list[str] = ()) -> list[str]:
    """lacks, and the LoRAs of a run that are not there; [] when ComfyUI does not say what it has. at: its address, or a client."""
    try:
        c = Comfy(at) if isinstance(at, str) else at
        if gone := lacks(c, ref, final):
            return gone
        loras_of(c, list(loras))
    except Refused as e:
        return [f"{e}."]
    except (OSError, ValueError, base.UserError, comfy_.http.client.HTTPException):
        pass
    return []


def loras_of(c: Comfy, specs: list[str]) -> list[tuple[str, float]]:
    """name[:strength], each as this ComfyUI lists it."""
    out, have = [], c.options("LoraLoaderModelOnly", "lora_name")
    for spec in specs:
        name, sep, strength = spec.rpartition(":")
        if not (sep and re.fullmatch(r"-?\d+(\.\d+)?", strength)):
            name, strength = spec, "1"
        at = offered(have, name)
        if at is None:
            raise Refused(f"ComfyUI does not list the LoRA {file_name(name)}")
        out.append((at, float(strength)))
    return out


class Take:
    """One clip's graph. After __init__ it holds the models; the rest is added in the order it is wired."""

    def __init__(self, c: Comfy, ref: bool, final: bool, loras: list[str]):
        if gone := lacks(c, ref, final):
            raise Refused(" ".join(gone))
        self.c, g = c, G()
        self.g, self.ref = g, ref
        kind = "ref2va" if ref else "fl2va"
        model = g.out(g.add("UNETLoader", "Load H3", unet_name=file_of(c, kind), weight_dtype="default"))
        rows = [] if final else [("Speed LoRA", file_of(c, f"speed_{kind}"), 1.0)]
        rows += [(f"LoRA {i}", *x) for i, x in enumerate(loras_of(c, loras), 1)]
        for title, name, strength in rows:
            model = g.out(g.add("LoraLoaderModelOnly", title, model=model, lora_name=name, strength_model=strength))
        if KITCHEN in c.options("ModelAttentionBackend", "attention"):
            model = g.out(g.add("ModelAttentionBackend", "Attention", model=model, attention=KITCHEN))
        self.model = g.out(g.add("MiniMaxH3SigmaShift", "Sigma Shift", model=model, shift_video=12.0, shift_audio=3.0))
        self.clip = g.out(g.add("CLIPLoader", "Load Text Encoder", clip_name=file_of(c, "clip"), type="minimax", device="default"))
        self.vae = g.out(g.add("VAELoader", "Load Video VAE", vae_name=file_of(c, "vae")))
        self.audio_vae = g.out(g.add("VAELoader", "Load Audio VAE", vae_name=file_of(c, "audio_vae")))

    def picture(self, path, title: str) -> list:
        return self.g.out(self.g.add("LoadImage", title, image=self.c.upload(path)))

    def sound(self, path, title: str) -> list:
        return self.g.out(self.g.add("LoadAudio", title, audio=self.c.upload(path)))

    def guide(self, path, title: str, w: int, h: int, frames: int) -> list:
        with tempfile.TemporaryDirectory(prefix="barsheet_h3_") as tmp:
            sent = self.c.upload(laid_guide(path, w, h, frames, Path(tmp) / "guide.mp4"))
        video = self.g.out(self.g.add("LoadVideo", f"Load {title}", file=sent))
        return self.g.out(self.g.add("GetVideoComponents", title, video=video))

    def words(self, prompt: str, w: int, h: int, frames: int, refs=(), sounds=(), first=None, last=None, guides=()) -> None:
        self.frames = frames
        size = {"prompt": prompt, "width": w, "height": h, "length": frames}
        if self.ref:
            given = {f"ref_images.ref_image_{i}": self.picture(p, f"Picture {i + 1}") for i, p in enumerate(refs)}
            given |= {f"ref_audios.ref_audio_{i}": self.sound(p, f"Audio {i + 1}") for i, p in enumerate(sounds)}
            given |= {f"ref_videos.ref_video_{i}": self.guide(p, f"Video {i + 1}", w, h, frames) for i, p in enumerate(guides)}
            at = self.g.add("MiniMaxH3ReferenceToVideo", "Prompt and References", clip=self.clip, vae=self.vae, audio_vae=self.audio_vae, **size,
                            ref_image_size="match", **given)
        else:
            given = {k: self.picture(p, title) for k, p, title in (("first_frame", first, "First Picture"), ("last_frame", last, "Last Picture")) if p}
            at = self.g.add("MiniMaxH3ImageToVideo", "Prompt and Pictures", clip=self.clip, vae=self.vae, **size, **given)
        self.positive, self.latent = self.g.out(at, 0), self.g.out(at, 1)

    def pin(self, title: str, frame: int, image=None, audio=None, long: int = 1) -> None:
        """A still, frames or a sound held at a frame of the clip. long: how many frames the picture is. Frames of a video that reach the clip's
        last frame ended ComfyUI itself when it was tried (2026-12-28), so they are never sent; a still there is H3's own last picture."""
        if image and long > 1 and frame + long >= self.frames:
            raise Refused(f"frames of a video are held up to frame {frame + long - 1}, the last of the clip's {self.frames}: ComfyUI crashed on that. "
                          "They are held earlier")
        given = {**({"vae": self.vae, "image": image} if image else {}), **({"audio_vae": self.audio_vae, "audio": audio} if audio else {})}
        self.positive = self.g.out(self.g.add("MiniMaxH3AddGuide", title, positive=self.positive, latent=self.latent, frame_idx=frame, **given))

    def finish(self, seed: int, steps: int, name: str, cut: int = 0) -> tuple[dict, str]:
        """(the graph, the id of the node that saves the clip). cut: frames taken off its start, with their sound."""
        g = self.g
        noise = g.add("RandomNoise", "Seed", noise_seed=seed)
        guider = g.add("BasicGuider", "Guider", model=self.model, conditioning=self.positive)
        sampler = g.add("KSamplerSelect", "Sampler", sampler_name="res_multistep")
        sigmas = g.add("BasicScheduler", "Steps", model=self.model, scheduler="simple", steps=steps, denoise=1.0)
        made = g.out(g.add("SamplerCustomAdvanced", "Sample", noise=g.out(noise), guider=g.out(guider), sampler=g.out(sampler), sigmas=g.out(sigmas),
                           latent_image=self.latent))
        images = g.out(g.add("VAEDecode", "Decode Picture", samples=made, vae=self.vae))
        audio = g.out(g.add("VAEDecodeAudio", "Decode Sound", samples=made, vae=self.audio_vae))
        if cut:
            images = g.out(g.add("ImageFromBatch", "Cut Off What It Opens On", image=images, batch_index=cut, length=MAX_S * FPS + SNAP))
            audio = g.out(g.add("TrimAudioDuration", "Cut Off Its Sound", audio=audio, start_index=cut / FPS, duration=float(MAX_S + 1)))
        video = g.add("CreateVideo", "Picture and Sound", images=images, audio=audio, fps=float(FPS))
        return g.nodes, g.add("SaveVideo", "Save Clip", video=g.out(video), filename_prefix=f"{PREFIX}/{name}", **saving(self.c))


def saving(c: Comfy) -> dict:
    """How SaveVideo is told to write a good H.264 file: it is encoded once more when its colours are held."""
    form = ((c.kind("SaveVideo") or {}).get("input") or {}).get("required", {}).get("format") or [None]
    if form[0] != "COMFY_DYNAMICCOMBO_V3":
        return {"format": "mp4", "codec": "h264"}
    return {"format": "mp4", "format.codec": "h264", "format.codec.encoding": "re-encode", "format.codec.encoding.crf": 10.0}


# --------------------------------------------------------------------------- one clip
def at_frame(spec: str, flag: str) -> tuple[str, int]:
    path, _, frame = spec.rpartition("@")
    if not path or not frame.isdigit():
        raise Refused(f"{flag} takes FILE@FRAME, not {spec!r}")
    return path, int(frame)


CARRIED = ("The video opens on 1.625 seconds that are already filmed: they give the pose, the camera, the motion and the sound, and the same take "
           "goes on from them without a cut.")
CLOCK = re.compile(r"(?<![\d:.])(\d{2}):(\d{2})\.(\d{3})(?!\d)")  # MM:SS.mmm


def carried_words(words: str) -> str:
    """A prompt as a clip that goes on from another sends it: every time later by what it opens on, and what that is said first."""
    def later(m: re.Match) -> str:
        ms = (int(m[1]) * 60 + int(m[2])) * 1000 + int(m[3]) + round(CARRY_S * 1000)
        return f"{ms // 60000:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"
    return f"{CARRIED}\n\n{CLOCK.sub(later, words)}"


def carried_frames(seconds: float) -> tuple[int, int]:
    """(the frames made, the frames delivered) of a clip of so many seconds that goes on from another."""
    made = length_of(round(seconds * FPS) + CARRY)
    return made, made - CARRY


@functools.lru_cache(maxsize=256)
def _facts(path: str, stamp: tuple) -> dict:
    return colour_hold.facts(Path(path))


def tail_of(path: Path) -> dict:
    """The end of a video that a clip can open on: {width, height, frames, start (its first frame that is held), sound: whether it has any
    there}. Refused: none can, and why."""
    path = Path(path)
    try:
        st = path.stat()
        f = _facts(str(path), (st.st_mtime_ns, st.st_size))
    except OSError:
        raise Refused(f"the earlier video {path.name} is not there any more") from None
    except colour_hold.NotHeld as e:
        raise Refused(f"the earlier video {path.name} cannot be read: {e}") from None
    if abs(f["fps"] - FPS) > 0.01:
        raise Refused(f"the earlier video {path.name} runs at {f['fps']:.5g} frames a second, and H3 goes on from {FPS} only")
    if f["frames"] is None:
        raise Refused(f"the earlier video {path.name} does not say how many frames it has")
    if f["frames"] < 2 * CARRY:
        raise Refused(f"the earlier video {path.name} has {f['frames']} frames, and going on from it takes at least {2 * CARRY}")
    start = f["frames"] - CARRY
    return {"width": f["width"], "height": f["height"], "frames": f["frames"], "start": start,
            "sound": f["audio"] and (f["audio_s"] is None or f["audio_s"] > start / FPS)}


def carried_clip(path: Path, w: int, h: int) -> dict:
    """The same, for a clip of w x h: OtherShape where that is not the video's shape."""
    f = tail_of(path)
    if abs(f["width"] / f["height"] - w / h) > SHAPE_TOL * w / h:
        raise OtherShape(Path(path).name, (f["width"], f["height"]), w, h)
    return f


def video_of(t: Take, path, name: str) -> str:
    return t.g.add("GetVideoComponents", f"The {name}", video=t.g.out(t.g.add("LoadVideo", f"Load the {name}", file=t.c.upload(path))))


def open_on(t: Take, path, frames: int, start: int, sound: bool, name: str, size: tuple[int, int] | None = None) -> None:
    """The clip opens on this video's frames from `start`, held, with their sound. size: what they are scaled to."""
    got = video_of(t, path, name)
    image = t.g.out(t.g.add("ImageFromBatch", "Its Last Frames", image=t.g.out(got, 0), batch_index=start, length=frames))
    if size:
        image = t.g.out(t.g.add("ImageScale", "At This Size", image=image, upscale_method="lanczos", width=size[0], height=size[1], crop="disabled"))
    heard = t.g.out(t.g.add("TrimAudioDuration", "Their Sound", audio=t.g.out(got, 1), start_index=start / FPS, duration=frames / FPS)) if sound else None
    t.pin("Open on Them", 0, image=image, audio=heard, long=frames)


def laid_guide(path, w: int, h: int, frames: int, to: Path) -> Path:
    """A reference video as it is sent: 24 frames a second, filling w x h (what is over is cropped), silent, and no longer than the clip. H3 reads 17k+5
    frames and drops those after them, so its last frame is held for the few that are short of it: nothing of it goes missing."""
    try:
        f = colour_hold.facts(Path(path))
        seconds = f["frames"] / f["fps"] if f["frames"] and f["fps"] else None
        ffmpeg = colour_hold.tool("ffmpeg")
    except colour_hold.NotHeld as e:
        raise Refused(f"the reference video {Path(path).name} cannot be read: {e}") from None
    if seconds is None:
        raise Refused(f"the reference video {Path(path).name} does not say how many frames it has")
    n = min(frames, length_of(round(seconds * FPS)))
    r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(path), "-an", "-vf",
                        f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,tpad=stop_mode=clone:stop_duration=1",
                        "-frames:v", str(n), "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(to)],
                       capture_output=True, creationflags=colour_hold.NO_WINDOW)
    if r.returncode:
        print(r.stderr.decode("utf-8", "replace")[-2000:])
        raise Refused(f"ffmpeg did not read the reference video {Path(path).name}")
    return to


def video_graph(c: Comfy, a, whole: bool = True) -> tuple[dict, str, dict]:
    """(the graph, the node that saves, {what the log says of it, still: the picture its colours are held to, held: whether they are, opens: what
    it goes on from, carried_clip}). whole False: the graph itself cuts off what the clip opens on."""
    refs, sounds, guides = a.ref or [], a.ref_audio or [], a.ref_video or []
    anchors = [at_frame(x, "--anchor") for x in a.anchor or []]
    if refs and (a.first or a.last or anchors or a.audio):
        raise Refused("reference pictures go with no first or last picture, no still held at a time and no soundtrack")
    if a.last and not a.first:
        raise Refused("a last picture needs a first one")
    if sounds and not refs:
        raise Refused("H3 takes a reference sound only beside reference pictures")
    if guides and not refs:
        raise Refused("H3 takes a reference video only beside reference pictures")
    if guides and a.carry_on:
        raise Refused("a clip that goes on from an earlier video takes no reference video: its times would be those of another beginning")
    if a.carry_on and (a.first or a.last or anchors):
        raise Refused("a clip that goes on from an earlier video opens on its frames: it takes no first or last picture and no still held at a time")
    if not 0 < a.duration <= MAX_S:
        raise Refused(f"an H3 clip lasts more than 0 and at most {MAX_S} s")
    if a.carry_on and a.duration > CARRY_MAX_S:
        raise Refused(f"a clip that goes on from an earlier video lasts at most {CARRY_MAX_S:g} s: the {CARRY_S:g} s it opens on are made with it")
    w, h, frames = a.width // SNAP * SNAP, a.height // SNAP * SNAP, length_of(round(a.duration * FPS))
    if w < SNAP or h < SNAP:
        raise Refused(f"{a.width}x{a.height} is too small")
    if late := next((f for _, f in anchors if f >= frames), None):
        raise Refused(f"a still is held at frame {late}, and the clip has {frames}")
    opens, later = None, 0
    if a.carry_on:
        opens, later, frames = carried_clip(a.carry_on, w, h), CARRY, carried_frames(a.duration)[0]
    seed = random.randint(0, 2**48) if a.seed is None else a.seed
    steps = a.steps or (20 if a.final else 10)
    words = Path(a.prompt_file).read_text(encoding="utf-8").strip()
    if left := idents.left_open(words):  # a name or a spoken line that nothing filled in: H3 would be sent the mark
        raise Refused(f"the prompt still holds {left} where a name or a line's words belong: nothing is sent")
    t = Take(c, bool(refs), a.final, a.lora or [])
    t.words(carried_words(words) if opens else words, w, h, frames, refs, sounds, a.first, a.last, guides)
    if opens:
        open_on(t, a.carry_on, CARRY, opens["start"], opens["sound"], "Earlier Take", None if (opens["width"], opens["height"]) == (w, h) else (w, h))
    for i, (path, frame) in enumerate(anchors, 1):
        t.pin(f"Hold Still {i} at {frame}", frame, image=t.picture(path, f"Still {i}"))
    if a.audio:
        t.pin("Hold Soundtrack", later, audio=t.sound(a.audio, "Soundtrack"))
    for i, spec in enumerate(a.pin_audio or [], 1):
        at, _, long = spec.rpartition("+")
        path, frame = at_frame(at, "--pin-audio")
        frame += later
        # a short piece has silence behind it, which is not to be held
        t.pin(f"Hold Line {i} at {frame}", frame, audio=t.g.out(t.g.add("TrimAudioDuration", f"Line {i}: its own seconds",
                                                                     audio=t.sound(path, f"Line {i}"), start_index=0.0, duration=float(long))))
    nodes, save = t.finish(seed, steps, "clip", 0 if whole else later)
    made = "reference pictures" if refs else "a first and a last picture" if a.last else "a first picture" if a.first else "words alone"
    made += f" and {len(guides)} reference video{'s' if len(guides) > 1 else ''}" if guides else ""
    return nodes, save, {"says": f"from {made}, {w}x{h}, {frames} frames, {'final' if a.final else 'draft'}, {steps} steps, seed {seed}",
                         "still": a.first, "held": not any(f for _, f in anchors), "opens": opens, "frames": frames}


def make(c: Comfy, nodes: dict, save: str, to: Path, label: str, timeout: float) -> Path:
    """The graph run, and its clip as `to`."""
    pid = str(uuid.uuid4())
    print(f"{JOB}{pid}\n{label}: started", flush=True)  # said before it is sent, so that a stop always knows which job is this one
    began = time.monotonic()
    if (its := c.queue(nodes, pid)) != pid:
        print(f"{JOB}{its}", flush=True)
    try:
        entry = c.wait(its, timeout, label=label)
    except TimeoutError as e:
        raise Refused(str(e)) from None
    made = c.output_files(entry, save)
    if not made:
        raise Refused(f"{label}: ComfyUI ended the job and names no video")
    c.fetch(made[0], to)
    print(f"{label}: made in {time.monotonic() - began:.0f} s", flush=True)
    return to


def steady(clip: Path, to: Path, still=None) -> Path:
    """The clip with its colours held, or as it is, and a line that says which."""
    try:
        print(f"colours: held {colour_hold.hold(clip, to, Path(still) if still else None)}", flush=True)
        return to
    except colour_hold.NotHeld as e:
        print(f"colours: left as H3 made them, because {e}", flush=True)
        return clip


def cut_start(clip: Path, to: Path) -> Path:
    """The clip without the frames it opened on, and without their sound."""
    sound = ["-af", f"atrim=start={CARRY_S},asetpts=PTS-STARTPTS", "-c:a", "aac", "-b:a", "192k"] if colour_hold.facts(clip)["audio"] else []
    r = subprocess.run([colour_hold.tool("ffmpeg"), "-v", "error", "-y", "-i", str(clip), "-vf", f"trim=start_frame={CARRY},setpts=PTS-STARTPTS", *sound,
                        "-c:v", "libx264", "-crf", colour_hold.CRF, "-pix_fmt", "yuv420p", "-movflags", "+faststart+use_metadata_tags", str(to)],
                       capture_output=True, creationflags=colour_hold.NO_WINDOW)
    if r.returncode:
        print(r.stderr.decode("utf-8", "replace")[-2000:])
        raise Refused("ffmpeg did not cut off the frames the clip opened on")
    return to


def say_apart(earlier: Path, start: int, clip: Path) -> None:
    """How far what the clip opens on is from the earlier video's end: a fact for the log, and never a judgement."""
    try:
        print(f"opening: its first {CARRY} frames are {colour_hold.apart(earlier, start, clip, CARRY):.1f} grey levels of 255 from the earlier video's last "
              f"{CARRY}, on average", flush=True)
    except colour_hold.NotHeld as e:
        print(f"opening: not held against the earlier video, because {e}", flush=True)


def ready(url: str, out: str) -> Comfy:
    if Path(out).exists():
        raise Refused(f"{Path(out).name} is there already, and nothing is written over")
    c = Comfy(url)
    if not c.alive():
        raise Refused(f"ComfyUI does not answer at {url}. Start it")
    if c.at.waiting():
        raise Refused("ComfyUI is busy, so nothing was queued")
    return c


def cmd_video(a) -> None:
    if a.carry_on:
        try:
            colour_hold.tool("ffmpeg")
        except colour_hold.NotHeld as e:
            raise Refused(f"what a clip opens on is cut off with ffmpeg, and {e}") from None
    c = ready(a.comfy, a.out)
    nodes, save, about = video_graph(c, a)
    opens = about["opens"]
    print("H3 " + about["says"], flush=True)
    if opens:
        print(f"goes on from {Path(a.carry_on).name}, {opens['width']}x{opens['height']}, {opens['frames']} frames: its last {CARRY}, "
              f"{'picture and sound' if opens['sound'] else 'picture alone: it has no sound there'}; {about['frames']} frames made, "
              f"{about['frames'] - CARRY} delivered", flush=True)
    c.free()
    with tempfile.TemporaryDirectory(prefix="barsheet_h3_") as tmp:
        clip = make(c, nodes, save, Path(tmp) / "clip.mp4", "clip", a.timeout)
        if opens:
            say_apart(Path(a.carry_on), opens["start"], clip)
        if about["held"]:
            clip = steady(clip, Path(tmp) / "held.mp4", about["still"])
        else:
            print("colours: left as H3 made them: the clip has stills held inside it")
        if opens:
            clip = cut_start(clip, Path(tmp) / "cut.mp4")
        files.copy_new(clip, Path(a.out))
    print(f"version: {a.out}")


# --------------------------------------------------------------------------- a long take
OPENS = "{panel} is the opening frame: it gives the person, the clothes, the place and the framing. The video opens exactly on it and moves on without a cut."
GOES_ON = ("{panel} gives the person, the clothes and the place alone. The frames the video opens on give the pose, the camera and the motion: "
           "the same take goes on from them without a cut.")


def part_words(spec: dict, k: int) -> str:
    """Part k's prompt (from 1): what all share, how its panel is meant, its own beats."""
    beat = re.sub(rf"@panel{k}\b", "<Picture 1>", str(spec["scenes"][k - 1]["beat"]).strip())
    words = (spec.get("header"), (OPENS if k == 1 else GOES_ON).format(panel="<Picture 1>"), beat, spec.get("footer"))
    return "\n\n".join(str(x).strip() for x in words if str(x or "").strip())


def part_graph(c: Comfy, spec: dict, k: int, before: Path | None, after: Path | None = None) -> tuple[dict, str]:
    """Part k's graph. before: the part that went before it, whose last frames it opens on. after: the part that is there already behind it,
    whose first frames it is held on; the sound held there would not come back, so none is."""
    scene, frames = spec["scenes"][k - 1], spec["frames_per_scene"]
    t = Take(c, True, True, [])
    t.words(part_words(spec, k), spec["width"], spec["height"], frames, [scene["panel"]])
    if before is None:
        t.pin("Open on the Panel", 0, image=t.picture(scene["panel"], "Opening Picture"))
    else:
        open_on(t, before, CARRY, frames - CARRY, True, "Part Before")
    if after is not None:
        assert (frames - CARRY) % 17 == 0, frames  # H3 holds frames only from where one of its own steps begins
        image = t.g.out(t.g.add("ImageFromBatch", "Its First Frames", image=t.g.out(video_of(t, after, "Part After"), 0), batch_index=0, length=END_HOLD))
        t.pin("End on Them", frames - CARRY, image=image, long=END_HOLD)
    return t.finish(scene["seed"], spec["steps"], f"part_{k}")


def join(parts: list[Path], frames: int, to: Path, joins: list[str] | None = None) -> None:
    """The parts as one take. joins: how each goes over into the next (none: all by FADE). FADE: the frames the two share are faded from the one into
    the other, and so is their sound. CUT: the one plays END_CUT of the frames they share, the other goes on from there."""
    s, graph, v, a, step = CARRY / FPS, [], "0:v", "0:a", frames - CARRY
    joins = joins or [FADE] * (len(parts) - 1)
    even = f",fps={FPS},settb=1/{FPS}" if CUT in joins else ""  # what is cut and what is faded must run on one clock
    if even:
        graph += [f"[{i}:v]setpts=PTS-STARTPTS{even}[p{i}]" for i in range(len(parts))]
        v = "p0"
    for i, how in enumerate(joins, 1):
        if how == CUT:
            at, half = i * step + END_CUT, CUT_FADE_S / 2
            graph += [f"[{v}]trim=end_frame={at},setpts=PTS-STARTPTS{even}[l{i}]", f"[p{i}]trim=start_frame={END_CUT},setpts=PTS-STARTPTS{even}[r{i}]",
                      f"[l{i}][r{i}]concat=n=2:v=1:a=0{even}[v{i}]",
                      f"[{a}]apad,atrim=end={at / FPS + half},asetpts=PTS-STARTPTS[la{i}]",
                      f"[{i}:a]atrim=start={END_CUT / FPS - half},asetpts=PTS-STARTPTS[ra{i}]",
                      f"[la{i}][ra{i}]acrossfade=d={CUT_FADE_S}:c1=tri:c2=tri[a{i}]"]
        else:
            graph += [f"[{v}][{f'p{i}' if even else f'{i}:v'}]xfade=transition=fade:duration={s}:offset={i * step / FPS}{even}[v{i}]",
                      f"[{a}][{i}:a]acrossfade=d={s}:c1=tri:c2=tri[a{i}]"]
        v, a = f"v{i}", f"a{i}"
    r = subprocess.run([colour_hold.tool("ffmpeg"), "-v", "error", "-y", *(x for p in parts for x in ("-i", str(p))), "-filter_complex", ";".join(graph),
                        "-map", f"[{v}]", "-map", f"[{a}]", "-c:v", "libx264", "-crf", colour_hold.CRF, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", str(to)], capture_output=True, creationflags=colour_hold.NO_WINDOW)
    if r.returncode:
        print(r.stderr.decode("utf-8", "replace")[-2000:])
        raise Refused("ffmpeg did not join the parts")


def parts_folder(take: Path) -> Path:
    """Where the parts of a long take are kept: beside its file."""
    return Path(take).with_suffix(".parts")


def read_parts(folder: Path, whole: bool = True) -> dict:
    """What PARTS_FILE says of a long take's kept parts, with `files`, their paths. Refused: they cannot be used, and why. whole: each file is
    read too, so that one that was changed is found."""
    folder = Path(folder)
    try:
        got = json.loads((folder / PARTS_FILE).read_text(encoding="utf-8"))
        rows, joins = got["parts"], got["joins"]
        ok = len(rows) >= 2 and len(joins) == len(rows) - 1 and set(joins) <= {FADE, CUT} \
            and all(isinstance(got[k], int) for k in ("width", "height", "frames")) and isinstance(got["take_sha1"], str) \
            and all(isinstance(x["sha1"], str) and Path(x["file"]).name == x["file"] for x in rows)
    except FileNotFoundError:
        raise Refused(NOT_KEPT) from None
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise Refused("the list of its parts does not read")
    got["files"] = [folder / x["file"] for x in rows]
    for k, (f, x) in enumerate(zip(got["files"], rows), 1):
        try:
            if whole and files.sha1(f) != x["sha1"]:
                raise Refused(f"its part {k} is not the one it was made of: the file changed")
            f.stat()
        except OSError:
            raise Refused(f"its part {k} is not there any more") from None
    return got


def keep_parts(folder: Path, parts: list[Path], joins: list[str], spec: dict, take: Path, again: int | None, kept: Path | None) -> None:
    """The parts beside where their take goes, whole or not at all. take: the joined video, which stands without them."""
    folder = Path(folder)
    tmp = folder.with_name(f".{folder.name}.{uuid.uuid4().hex[:8]}")
    try:
        tmp.mkdir()
        rows = []
        for k, p in enumerate(parts, 1):
            files.copy_new(p, tmp / f"part_{k}.mp4")
            rows.append({"file": f"part_{k}.mp4", "sha1": files.sha1(tmp / f"part_{k}.mp4")})
        files.new(tmp / PARTS_FILE, files.as_json({
            "width": spec["width"], "height": spec["height"], "frames": spec["frames_per_scene"], "take_sha1": files.sha1(take), "parts": rows, "joins": joins,
            "again": again, "kept": Path(kept).name if kept else None}))
        files.move_new(tmp, folder)
        print(f"parts: kept in {folder.name}", flush=True)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"parts: not kept, so none of them can be made again: {type(e).__name__}", flush=True)


def read_spec(path: str) -> dict:
    try:
        spec = json.loads(Path(path).read_text(encoding="utf-8"))
        ok = len(spec["scenes"]) >= 2 and all(isinstance(spec[k], int) for k in ("width", "height", "frames_per_scene", "steps")) \
            and all(isinstance(x["seed"], int) and x["panel"] and x["beat"] for x in spec["scenes"])
    except (OSError, ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        raise Refused("the long take's plan does not read: write the run's package again")
    if gone := next((x["panel"] for x in spec["scenes"] if not Path(x["panel"]).is_file()), None):
        raise Refused(f"the panel {Path(gone).name} is not there any more")
    return spec


def cmd_chain(a) -> None:
    spec = read_spec(a.spec)
    n, frames, had = len(spec["scenes"]), spec["frames_per_scene"], None
    if (a.again is None) != (a.kept is None):
        raise Refused("--again and --kept go together: which part is made again, and the folder the others come from")
    if a.again is not None:
        if not 1 <= a.again <= n:
            raise Refused(f"there is no part {a.again}: the take has {n}")
        try:
            had = read_parts(a.kept)
        except Refused as e:
            raise Refused(f"the version in {Path(a.kept).name} cannot be made again in part: {e}") from None
        if (len(had["files"]), had["width"], had["height"], had["frames"]) != (n, spec["width"], spec["height"], frames):
            raise Refused(f"the parts in {Path(a.kept).name} are {len(had['files'])} of {had['frames']} frames, {had['width']}x{had['height']}, and this take is another")
    try:
        colour_hold.tool("ffmpeg")
    except colour_hold.NotHeld as e:
        raise Refused(f"a long take is joined with ffmpeg, and {e}") from None
    c = ready(a.comfy, a.out)
    print(f"H3 long take: {n} parts of {frames} frames, {spec['width']}x{spec['height']}, {spec['steps']} steps"
          + (f"; part {a.again} is made again, the others come from {Path(a.kept).name}" if had else ""), flush=True)
    parts, joins = (list(had["files"]), list(had["joins"])) if had else ([], [FADE] * (n - 1))
    c.free()
    with tempfile.TemporaryDirectory(prefix="barsheet_h3_") as tmp:
        for k in [a.again] if had else range(1, n + 1):
            before, after = parts[k - 2] if k > 1 else None, parts[k] if had and k < n else None
            clip = make(c, *part_graph(c, spec, k, before, after), Path(tmp) / f"part_{k}.mp4", f"part {k} of {n}", a.timeout)
            clip = steady(clip, Path(tmp) / f"part_{k}_held.mp4")  # before the next one opens on it, so that no drift adds up
            if not had:
                parts.append(clip)
                continue
            parts[k - 1] = clip
            if before:
                joins[k - 2] = FADE
            if after:
                joins[k - 1] = CUT
                say_end(after, clip, frames - CARRY)
        whole = Path(tmp) / "whole.mp4"
        join(parts, frames, whole, joins)
        if a.parts:  # before the take is placed: a run that is stopped while they are copied leaves no take that nothing knows of
            keep_parts(a.parts, parts, joins, spec, whole, a.again, a.kept)
        files.copy_new(whole, Path(a.out))
    print(f"version: {a.out}")


def say_end(after: Path, clip: Path, start: int) -> None:
    """How far the held end of a part made again is from the part after it: a fact for the log, and never a judgement."""
    try:
        print(f"end: its {END_HOLD} held frames are {colour_hold.apart(clip, start, after, END_HOLD):.1f} grey levels of 255 from the first of the part after "
              "it, on average", flush=True)
    except colour_hold.NotHeld as e:
        print(f"end: not held against the part after it, because {e}", flush=True)


def cmd_check(a) -> None:
    c = Comfy(a.comfy)
    if not c.alive():
        raise Refused(f"ComfyUI does not answer at {a.comfy}. Start it")
    for line in lacks(c, a.ref, a.final) or ["nothing is missing"]:
        print(line)


def arguments() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="h3_render.py", description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sp = ap.add_subparsers(dest="what", required=True)
    v = sp.add_parser("video", help="one clip", allow_abbrev=False)
    v.add_argument("--prompt-file", required=True)
    v.add_argument("--out", required=True)
    v.add_argument("--first")
    v.add_argument("--last")
    v.add_argument("--carry-on", metavar="VIDEO", help="the earlier video it goes on from")
    v.add_argument("--audio", help="a soundtrack held from the start")
    for flag, words in (("--ref", "a reference picture"), ("--anchor", "PNG@FRAME, a still held there"), ("--ref-audio", "a reference sound"),
                        ("--ref-video", "a reference video"),
                        ("--pin-audio", "FILE@FRAME+SECONDS, a recording held there"), ("--lora", "NAME[:STRENGTH]")):
        v.add_argument(flag, action="append", help=words + "; may be given again")
    v.add_argument("--duration", type=float, default=5)
    v.add_argument("--width", type=int, default=1344)
    v.add_argument("--height", type=int, default=768)
    v.add_argument("--seed", type=int)
    v.add_argument("--steps", type=int)
    v.add_argument("--final", action="store_true", help="no speed LoRA, 20 steps")
    v.set_defaults(fn=cmd_video)
    k = sp.add_parser("chain", help="one long take of several parts", allow_abbrev=False)
    k.add_argument("spec")
    k.add_argument("--out", required=True)
    k.add_argument("--parts", metavar="FOLDER", help="keep the parts there")
    k.add_argument("--again", type=int, metavar="K", help="make this part again, and no other")
    k.add_argument("--kept", metavar="FOLDER", help="with --again: the parts of the version it starts from")
    k.set_defaults(fn=cmd_chain)
    q = sp.add_parser("check", help="what this ComfyUI lacks", allow_abbrev=False)
    q.add_argument("--ref", action="store_true")
    q.add_argument("--final", action="store_true")
    q.set_defaults(fn=cmd_check)
    for x in (v, k, q):
        x.add_argument("--comfy", default=settings.comfy_url())
        x.add_argument("--timeout", type=float, default=6 * 3600, help="seconds one job may take in ComfyUI")
    return ap


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    a = arguments().parse_args(argv)
    try:
        a.fn(a)
    except (Refused, base.UserError) as e:
        print(f"no version: {e}")
        return 2
    except (RuntimeError, OSError, ValueError, comfy_.http.client.HTTPException) as e:
        print(f"ComfyUI's own words: {type(e).__name__} {e}")
        print("no version: ComfyUI did not finish it; its own words are in the run's log")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
