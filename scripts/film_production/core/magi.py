"""MAGI-2 (Sand AI) over fal: its numbers and its request. Read from fal's own schema of sand-ai/magi-2, 2026-12-24, and Sand AI's
limits for a picture. It makes 1080p only: there is no cheaper preview, so a try is a short take."""
from .paid_model import KINDS, Limits, PaidModel, Quality, Way

ROUTE, APP = "fal-magi", "sand-ai/magi-2"


class Magi(PaidModel):
    id, name, title = "magi", "MAGI-2", "MAGI-2"
    stage, guide = "pipelines/film/09-magi/CONTEXT.md", "pipelines/film/09-magi/prompt.md"
    skill, grammar, keeps = "magi-prompt-writing", "MAGI-2's prompt guide", "Locks"
    ways = {ROUTE: Way("fal", APP, {"1080p": 0.10}, app=APP)}
    qualities = {"1080p": Quality(ROUTE, "1080p")}
    quality, rates_date = "1080p", "2026-12-24"
    durations = range(4, 31)
    most = {"image": 10, "video": 5, "audio": 5}
    aspects = ("16:9", "9:16", "1:1", "21:9", "4:3", "3:4")
    prompt_max = 15000
    limits = Limits(clip_s=(2, 30), clips_s=30, sound_s=(2, 30), sounds_s=30, image_px=(16, 10000), image_mp=16)
    guide_is_length = False  # a video that is sent has its own length, and only the seconds made are charged
    follows_clip = True

    def logged_as(self, route):
        return "magi-2"

    def basis(self, res, guide):
        return f"fal's price of {self.rates_date}: seconds made; what is sent costs nothing"

    def endpoint(self, route, files):
        return f"{APP}/{'reference' if files else 'text'}-to-video"

    def body(self, route, text, inp, urls):
        """The size is not asked for: there is one. The prompt goes as it was written: left alone, Sand AI rewrites it."""
        return {"prompt": text, "duration": inp["duration"], "aspect_ratio": inp["aspect_ratio"],
                "generate_audio": bool(inp.get("generate_audio", True)), "enable_prompt_expansion": False,
                **{f"reference_{k}_urls": urls[k] for k in KINDS if urls[k]}}

    def can(self):
        both = self.limits.clip_s[1]
        return {"Length": f"{self.durations[0]} to {self.durations[-1]} s, in whole seconds",
                "A longer take": "no: one take is one video",
                "Pictures": f"none, or up to {self.most['image']}, as references",
                "First and last picture": "the model can, but not with references: not built here",
                "Guide video": f"none, or up to {self.most['video']}, {both} s together, of any length beside the take's",
                "Sound sent with it": f"none, or up to {self.most['audio']} files, {both} s together; it makes its own sound too",
                "Picture size": f"1080p only; {', '.join(self.aspects)}",
                "Cost": f"${self.ways[ROUTE].rates['1080p']:.2f} a second made; pictures, videos and sounds cost nothing"}


MODEL = Magi()
