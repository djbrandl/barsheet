"""HappyWan and HappyWan Prime over Replicate: their numbers and their request. Read from replicate.com/alibaba/happywan and
/happywan-prime, 2026-12-23."""
from .paid_model import KINDS, Limits, PaidModel, Quality, Way

SIZES = ("480p", "720p", "1080p")
GUIDE = {"happywan": 1.0, "happywan-prime": 0.6}  # a second of video that is sent, as a part of the rate


class HappyWan(PaidModel):
    id, name, title = "happywan", "HappyWan", "HappyWan"
    stage, guide = "pipelines/film/08-happywan/CONTEXT.md", "pipelines/film/08-happywan/prompt.md"
    skill, grammar = "happywan-prompt-writing", "HappyWan's prompt guide"
    ways = {"happywan": Way("replicate", "alibaba/happywan", {"480p": 0.05, "720p": 0.10, "1080p": 0.20}),
            "happywan-prime": Way("replicate", "alibaba/happywan-prime", {"480p": 0.068, "720p": 0.14, "1080p": 0.28})}
    qualities = {**{r: Quality("happywan", r) for r in SIZES}, **{f"prime-{r}": Quality("happywan-prime", r) for r in SIZES}}
    quality, rates_date = "480p", "2026-12-23"
    durations = range(2, 46)
    follows_clip = True
    takes_framing = True
    most = {"image": 50, "video": 10, "audio": 10}
    aspects = ("16:9", "9:16", "1:1", "21:9", "4:3", "3:4")
    prompt_max = 25000
    limits = Limits(clip_s=(2, 45), clips_s=45.5, sound_s=(2, 45), sounds_s=45,
                    image_exts=(".png", ".jpg", ".jpeg", ".webp"), image_codecs=("png", "mjpeg", "webp"))

    def charge(self, route, res, seconds, guide=0):
        s = round(seconds + guide * GUIDE[route], 1)
        return int(s) if float(s).is_integer() else s, self.ways[route].rates.get(res)

    def basis(self, res, guide):
        return f"Replicate's price of {self.rates_date}: seconds made" + (", and the guide clip's" if guide else "")

    def quality_words(self, q):
        x = self.qualities[q]
        rate = f"{self.ways[x.route].rates[x.res]:.3f}"
        return f"{'Prime (faster), ' if x.route != 'happywan' else ''}{x.res}: ${rate[:-1] if rate.endswith('0') else rate} a second"

    def endpoint(self, route, files):
        return self.ways[route].model

    def body(self, route, text, inp, urls):
        files = {f"reference_{k}s": urls[k] for k in KINDS if urls[k]}
        return {"prompt": text, "duration": inp["duration"], "resolution": inp["resolution"], "aspect_ratio": inp["aspect_ratio"],
                "generate_audio": bool(inp.get("generate_audio", True)), "task_type": "reference" if files else "auto", **files}

    def can(self):
        both = self.limits.clip_s[1]
        return {"Length": f"{self.durations[0]} to {self.durations[-1]} s, in whole seconds",
                "A longer take": "no: one take is one video",
                "Pictures": f"none, or up to {self.most['image']}, as references; one can give a shot's framing and poses",
                "First and last picture": "the model can, but not with references: not built here",
                "Guide video": f"none, or up to {self.most['video']}, {both} s together",
                "Sound sent with it": f"none, or up to {self.most['audio']} files, {both} s together; it makes its own sound too",
                "Picture size": f"{', '.join(SIZES)}: the take's quality; {', '.join(self.aspects)}",
                "Cost": "; ".join(self.quality_words(q) for q in self.qualities) + "; a guide video's seconds cost too"}


MODEL = HappyWan()
