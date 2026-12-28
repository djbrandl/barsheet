"""Seedance 2.5 over fal: its numbers and its request. Read from the model's page on fal, 2026-10-31
(pipelines/film/references/research/2026-10-31-fal-seedance25-api.md)."""
import re

from .paid_model import KINDS, Limits, PaidModel, Quality, Way

ROUTE = "fal-seedance"
WITH_VIDEO = 0.6  # the rate with a video sent: guide and take together are charged at this part of it


class Seedance(PaidModel):
    id, name, title = "seedance", "Seedance", "Seedance 2.5"
    stage, guide = "pipelines/film/06-seedance/CONTEXT.md", "pipelines/film/06-seedance/prompt.md"
    skill, grammar = "seedance-prompt-writing", "the Seedance grammar"
    scoped, timed = True, False
    ways = {ROUTE: Way("fal", "seedance-2.5", {"480p": 0.2205, "720p": 0.4730, "1080p": 1.164}, app="bytedance/seedance-2.5")}
    qualities = {"720p": Quality(ROUTE, "720p"), "480p-preview": Quality(ROUTE, "480p", draft=True)}
    quality, rates_date = "720p", "2026-10-31"
    durations = range(4, 31)
    most, fewest_pictures = {"image": 30, "video": 10, "audio": 10}, 1
    aspects, aspect = ("16:9", "9:16", "1:1", "21:9"), "16:9"
    prompt_warn, prompt_note = 15000, "no published cap; 15,000 is an unverified third-party figure"
    limits = Limits(clip_s=(1.8, 30.2), clips_s=30.2, sound_s=(1.8, 30.2), files=50, clip_px=(300, 6000), clip_fps=(24, 60))
    by_hand = refuses_prompt = uploads_on_check = bare_names = True
    extra = {"fal_model": "bytedance/seedance-2.5/us/reference-to-video"}  # public; the global id is unlisted
    SENT = re.compile(r"@(Image|Video|Audio)(\d+)")
    NAMES = None  # the runner's own forms: @image_1 and [Image1]

    def file_name(self, kind, n):
        return f"{kind}_{n}"

    def sent_name(self, kind, n):
        return f"@{kind.capitalize()}{n}"

    def log_name(self, route):
        return "fal"

    def logged_as(self, route):
        return "seedance-2.5"

    def charge(self, route, res, seconds, guide=0):
        rate = self.ways[route].rates.get(res)
        return (seconds + guide, rate and round(rate * WITH_VIDEO, 4)) if guide else (seconds, rate)

    def basis(self, res, guide):
        return (f"fal's price of {self.rates_date}: {res} with video inputs, input + output seconds; the reference video is as long as "
                "the output (the runner checks both)" if guide else f"fal's price of {self.rates_date}: {res} with no video input, output seconds only")

    def quality_words(self, q):
        return ("A preview, " if self.qualities[q].draft else "") + super().quality_words(q)

    def endpoint(self, route, files):
        return self.extra["fal_model"]

    def body(self, route, text, inp, urls):
        """A job with no guide video sends none, as one with no sound sends no audio_urls."""
        return {"prompt": text, "task": "reference", "image_urls": urls["image"],
                **{f"{k}_urls": urls[k] for k in KINDS[1:] if urls[k]},
                "resolution": inp["resolution"], "duration": str(inp["duration"]),  # an enum STRING on fal
                "aspect_ratio": inp["aspect_ratio"], "generate_audio": bool(inp.get("generate_audio", True)),
                **({"draft": True} if inp.get("draft") else {})}  # fal overrides the resolution to 480p and returns a draft_id

    def output_note(self, inp):
        gen = str(bool(inp.get("generate_audio", True))).lower()
        return (f', duration sent as "{inp["duration"]}", task reference, generate_audio {gen}'
                + (", DRAFT (480p preview, draft_id kept; the draft's own rate is unverified, 480p assumed)" if inp.get("draft") else ""))

    def can(self):
        rate = self.ways[ROUTE].rates["720p"]
        return {"Length": f"{self.durations[0]} to {self.durations[-1]} s, in whole seconds",
                "A longer take": "no: one take is one video",
                "Pictures": f"1 to {self.most['image']}, as references; {self.limits.files} files in all",
                "First and last picture": "no",
                "Guide video": f"none, or up to {self.most['video']}",
                "Sound sent with it": f"none, or up to {self.most['audio']} files: voice, music or sound",
                "Picture size": f"720p, or a 480p preview; {', '.join(self.aspects)}",
                "Cost": f"${rate:.4f} a second; with a guide video ${rate * WITH_VIDEO:.4f} a second of guide and result together"}


MODEL = Seedance()
