"""The H3 studio with sounds beside its reference pictures, of which `h3_studio.py video` sends none. Two ways, both H3's own nodes:

    python scripts/film_production/h3_sounds.py <h3_studio.py> video [its own arguments] [--pin-audio FILE@FRAME+SECONDS ...] [--ref-audio FILE ...]

--pin-audio holds a recording at a frame of the take: it is heard there, in that voice, and the mouth is made to it. --ref-audio is a
loose reference, up to three (<Audio N> in the prompt, in the order given); tried on one line on 2026-12-25, H3 kept neither its
pitch nor its pace.

The studio's code builds the graph as it always does; the sounds are joined to it here before it is queued. Nothing in the
studio's folder changes. Only for a run with reference pictures (--ref).
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

FLAG = "--ref-audio"
PIN = "--pin-audio"
NODE = "MiniMaxH3ReferenceToVideo"


def load(studio: str | Path):
    """h3_studio.py as a module, with the folder it imports from."""
    studio = Path(studio)
    sys.path.insert(0, str(studio.parent))
    spec = importlib.util.spec_from_file_location("h3_studio", studio)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def command(studio: str, args: list[str]) -> list[str]:
    """What renders a run: the studio itself, or through this file when it sends sounds."""
    return [sys.executable, *([str(Path(__file__).resolve())] if FLAG in args or PIN in args else []), str(studio), "video", *args]


def split(args: list[str]) -> tuple[list[str], list[str], list[str]]:
    """(the studio's own arguments, the reference sounds, the pinned ones)."""
    out, it = {None: [], FLAG: [], PIN: []}, iter(args)
    for x in it:
        out[x if x in out else None].append(next(it, "") if x in out else x)
    return tuple(out.values())


def join(m, c, nodes: dict, sounds: list[str], pins: list[str]) -> None:
    """The sounds as LoadAudio nodes, wired into the graph: a reference into its reference node, a pinned one into the conditioning
    behind it, as the studio pins a soundtrack."""
    if not sounds and not pins:
        return
    at, ref = next(((k, n) for k, n in nodes.items() if n["class_type"] == NODE), (None, None))
    if ref is None:
        sys.exit("error: H3 takes these sounds only beside reference pictures (--ref)")

    def add(kind: str, title: str, **inputs) -> str:
        nid = str(max(int(k) for k in nodes) + 1)
        nodes[nid] = {"class_type": kind, "inputs": inputs, "_meta": {"title": title}}
        return nid

    def load_(f: str, n: int, title: str) -> list:
        return [add("LoadAudio", title, audio=c.upload(f, m._upload_name(f, f"h3s_v{n}"))), 0]

    for i, f in enumerate(sounds):
        ref["inputs"][f"ref_audios.ref_audio_{i}"] = load_(f, i + 1, f"Audio {i + 1}")
    users = [(n, k) for n in nodes.values() for k, v in n["inputs"].items() if v == [at, 0]]
    last = [at, 0]
    for i, spec in enumerate(pins):
        f, _, when = spec.rpartition("@")
        frame, _, long = when.partition("+")
        said = [add("TrimAudioDuration", f"Line {i + 1}: its own seconds", audio=load_(f, len(sounds) + i + 1, f"Line {i + 1}"), start_index=0.0,
                    duration=float(long)), 0]  # a short piece has silence behind it, which is not to be held
        last = [add("MiniMaxH3AddGuide", f"Pin Line {i + 1} @ f{frame}", positive=last, latent=[at, 1], audio_vae=ref["inputs"]["audio_vae"],
                    audio=said, frame_idx=int(frame)), 0]
    for n, k in users:
        n["inputs"][k] = last


def run(m, args: list[str], studio: str) -> None:
    """The studio's own command, with the sounds joined to its graph. args: from `video` on."""
    own, sounds, pins = split(args)
    queue = m.run_graph

    def with_sounds(c, nodes, *a, **k):
        join(m, c, nodes, sounds, pins)
        return queue(c, nodes, *a, **k)

    m.run_graph = with_sounds
    sys.argv = [str(studio), *own]
    m.main()


if __name__ == "__main__":
    run(load(sys.argv[1]), sys.argv[2:], sys.argv[1])
