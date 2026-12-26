"""Nano Banana 3, two ways. On the director's Google plan: a press on the desk has Google's own command-line tool make it
(plan_picture.py), with up to three reference pictures, at about a megapixel. And by hand, in Google's app, under the same
subscription: the desk lays out the prompt and the reference pictures, up to fourteen, and takes the finished file."""
from .picture_model import HAND, PictureModel, PlanPicture

CRAFT = "pipelines/film/references/craft/"
GUIDES = (CRAFT + "stills-nano-banana.md", CRAFT + "reference-set.md")


class NanoBanana(PictureModel):
    route, name, how, where, guides = "nano-banana-3", "Nano Banana 3", HAND, "by hand, in Google's app", GUIDES
    takes_pictures = True


class NanoBananaPlan(PlanPicture):
    route, name, where, guides = "nano-banana-3-plan", "Nano Banana 3", "on your Google plan", GUIDES
    provider = "Google"
    sizes, size = {"1K": 1024 * 1024}, "1K"  # the tool has no choice of it
    aspects = ("1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9")
    most_pictures = 3

    def not_now(self, tool):
        from film_production import plan_picture
        return plan_picture.not_now(tool)

    def make(self, tool, prompt, files, aspect):
        from film_production import plan_picture
        return plan_picture.make(tool, prompt, files, aspect)


MODEL, ON_PLAN = NanoBanana(), NanoBananaPlan()
