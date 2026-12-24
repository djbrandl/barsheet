"""Krea 2 on this PC's ComfyUI: free, words alone, or the change of one picture. Its recipes are looks.py's, its prompt in nine
fields krea_prompt.py's, its graph render_recipes.py's and krea_edit.py's."""
from .picture_model import LOCAL, PictureModel


class Krea2(PictureModel):
    route, name, how, where = "krea2", "Krea 2", LOCAL, "on this PC"
    guides = ("_shared/models/krea/prompting.md",)  # in the ComfyUI workspace
    takes_pictures = False
    runner = "still_run.py"


MODEL = Krea2()
