"""What MiniMax H3 takes besides words on this PC, said the way a paid model says it (paid_model.PaidModel): the files a run can
send it and what a prompt calls each. It costs nothing, so it is no paid model; targets.py compiles it."""
from __future__ import annotations

from film_production.core.paid_model import Limits

NAME = "H3"


class H3:
    id, name = "h3", NAME
    most = {"image": 9, "video": 3, "audio": 3}  # what ComfyUI's MiniMaxH3ReferenceToVideo takes of each
    limits = Limits(clip_s=(2, 15), clips_s=15, sound_s=(2, 15), sounds_s=15)

    @staticmethod
    def file_name(kind: str, n: int) -> str:
        return f"<{'Picture' if kind == 'image' else kind.capitalize()} {n}>"


MODEL = H3()
