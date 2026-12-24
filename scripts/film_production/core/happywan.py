"""What HappyWan takes and costs over Replicate: the one home of its numbers, for the runner (sends.py), the compile (targets.py),
the rates (takes.py) and the ledger tool (fp.py). Read from replicate.com/alibaba/happywan and /happywan-prime, 2026-12-23.
Stdlib only, no network."""
import re

MODELS = {"happywan": "alibaba/happywan", "happywan-prime": "alibaba/happywan-prime"}  # the runner's route -> Replicate's model
RATES = {"happywan": {"480p": 0.05, "720p": 0.10, "1080p": 0.20},  # dollars a second
         "happywan-prime": {"480p": 0.068, "720p": 0.14, "1080p": 0.28}}
GUIDE_FACTOR = {"happywan": 1.0, "happywan-prime": 0.6}  # a second of video that is sent, as a part of the rate
RATES_DATE = "2026-12-23"
DURATIONS = range(2, 46)
MAX = {"image": 50, "video": 10, "audio": 10}
CLIP_S = (2, 45)  # each video and each sound that is sent; 45 s in all of each kind
RESOLUTIONS = ("480p", "720p", "1080p")
ASPECTS = ("16:9", "9:16", "1:1", "21:9", "4:3", "3:4")
PROMPT_MAX = 25000

# what a job's `quality` can be -> (route, resolution). The first is a job's until it says another
QUALITIES = {**{r: ("happywan", r) for r in RESOLUTIONS}, **{f"prime-{r}": ("happywan-prime", r) for r in RESOLUTIONS}}
QUALITY = "480p"

# a file named in a prompt, however it is written (Image 1, @Image 1, @image1, @image_1, image_1, [Image1]): sent as "Image 1"
NAME = re.compile(r"\[(image|video|audio)[ _]?(\d+)\]|@?\b(image|video|audio)[ _]?(\d+)\b(?![:.]\d)", re.I)


def name(kind: str, n: int) -> str:
    return f"{kind.capitalize()} {n}"


def quality_of(job: dict) -> str:
    q = job.get("quality")
    return q if q in QUALITIES else QUALITY


def billed(route: str, seconds: float, guide: float = 0) -> float:
    """The seconds that are charged, at the route's rate."""
    s = round(seconds + guide * GUIDE_FACTOR[route], 1)
    return int(s) if float(s).is_integer() else s


def price(route: str, res: str, seconds: float, guide: float = 0) -> dict:
    """A take's price as job.json holds it."""
    secs, rate = billed(route, seconds, guide), RATES[route][res]
    return {"rate_per_s": rate, "billed_seconds": secs, "usd": round(secs * rate, 2),
            "basis": f"Replicate's price of {RATES_DATE}: seconds made" + (", and the guide clip's" if guide else "")}


def quality_words(q: str) -> str:
    """A quality as the desk offers it."""
    route, res = QUALITIES[q]
    rate = f"{RATES[route][res]:.3f}"
    return f"{'Prime (faster), ' if route != 'happywan' else ''}{res}: ${rate[:-1] if rate.endswith('0') else rate} a second"
