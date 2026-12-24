"""Nano Banana 3 in Google's own app, under the director's subscription. Nothing here sends anything to Google: the desk lays out the
prompt and the reference pictures, and takes the finished file."""
from .picture_model import HAND, PictureModel

CRAFT = "pipelines/film/references/craft/"


class NanoBanana(PictureModel):
    route, name, how, where = "nano-banana-3", "Nano Banana 3", HAND, "by hand, in Google's app"
    guides = (CRAFT + "stills-nano-banana.md", CRAFT + "reference-set.md")
    takes_pictures = True


MODEL = NanoBanana()
