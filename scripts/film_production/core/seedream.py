"""Seedream 5.5 (ByteDance) over fal: its numbers and its request. Read from fal's own schemas and pages of
bytedance/seedream/v5.5/text-to-image and /edit, 2026-12-24. fal states no longest prompt, and no limit of a reference picture's
file. It gives no seed back, so a picture cannot be made again."""
from .paid_model import Way
from .picture_model import SentPicture

APP = "bytedance/seedream"
CRAFT = "pipelines/film/references/craft/"


class Seedream(SentPicture):
    route, name = "seedream-5.5", "Seedream 5.5"
    guides = (CRAFT + "stills-seedream.md", CRAFT + "reference-set.md")
    way = Way("fal", f"{APP}/v5.5", {"1K": 0.03, "2K": 0.0525, "4K": 0.1185}, app=APP)
    rates_date = "2026-12-24"
    sizes = {"1K": 1024 * 1024, "2K": 2048 * 2048, "4K": 3840 * 2160}  # each inside the pixels its price holds for
    size = "2K"
    most_pictures, picture_usd = 10, 0.012

    def endpoint(self, pictures):
        return f"{self.way.model}/{'edit' if pictures else 'text-to-image'}"

    def body(self, prompt, urls, width, height):
        return {"prompt": prompt, "image_size": {"width": width, "height": height}, "num_images": 1, "output_format": "png",
                **({"image_urls": urls} if urls else {})}


MODEL = Seedream()
