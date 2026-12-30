"""Whether a 3D model (.glb) can be drawn on the 3D Blockout page. Read from its head and its list of parts alone: the shape itself can be hundreds of MB."""
from __future__ import annotations

import json
import struct
from pathlib import Path

LIST, SHAPE = 0x4E4F534A, 0x004E4942  # the two chunks a .glb is made of
LIST_MAX = 64 * 1024 * 1024
DRACO = "KHR_draco_mesh_compression"  # the canvas's loader has no reader for these: it stops at the first where it is only used, at the others where it cannot do without
PACKED = {DRACO, "EXT_meshopt_compression", "KHR_meshopt_compression"}  # its pictures may be: they are not read
PARTS_MAX, POINTS_MAX = 20_000, 30_000_000  # what the page can draw, each part and point counted in every place it stands (the points: scripts/blockout/server/index.mjs too)
SOLID = (4, 5, 6)  # ways a mesh is drawn as faces; the others are points and lines


class _Broken(ValueError):
    pass


def _rows(it: dict, key: str, kind: type = dict) -> list:
    rows = it.get(key, [])
    if not isinstance(rows, list) or not all(isinstance(x, kind) for x in rows):
        raise _Broken(key)
    return rows


def _number(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _no_constant(word: str):
    raise _Broken(word)


def _chunk(fh, size: int, kind: int) -> int | None:
    """How long the chunk is that starts here; None when it is another one or goes past the end."""
    head = fh.read(8)
    if len(head) < 8:
        return None
    length, found = struct.unpack("<II", head)
    return length if found == kind and fh.tell() + length <= size else None


def _count(rows: list, n) -> int:
    """How many elements an accessor has; 0 where there is no such one."""
    many = rows[n].get("count") if _number(n) and 0 <= n < len(rows) else 0
    return max(0, many) if _number(many) else 0


def _drawn(it: dict) -> tuple[int, int]:
    """(parts, points) with faces that what is shown first holds."""
    meshes, nodes, scenes, lists, at = _rows(it, "meshes"), _rows(it, "nodes"), _rows(it, "scenes"), _rows(it, "accessors"), it.get("scene", 0)
    solid = [[n for p in _rows(m, "primitives") if p.get("mode", 4) in SOLID and isinstance(p.get("attributes"), dict) and (n := _count(lists, p["attributes"].get("POSITION")))]
             for m in meshes]
    if not _number(at):
        raise _Broken("scene")
    todo, seen, parts, points = list(_rows(scenes[at], "nodes", int)) if 0 <= at < len(scenes) else [], set(), 0, 0
    while todo:
        n = todo.pop()
        if n in seen or not 0 <= n < len(nodes):
            continue
        seen.add(n)
        mesh, more = nodes[n].get("mesh"), nodes[n].get("extensions")
        if _number(mesh) and 0 <= mesh < len(solid):
            by = ((more if isinstance(more, dict) else {}).get("EXT_mesh_gpu_instancing") or {})
            by = by.get("attributes") if isinstance(by, dict) else None
            places = max([1, *(_count(lists, x) for x in by.values())]) if isinstance(by, dict) else 1
            parts, points = parts + len(solid[mesh]), points + sum(solid[mesh]) * places
        todo += _rows(nodes[n], "children", int)
    return parts, points


def why_not(f: Path, name: str | None = None) -> str | None:
    """Why the file cannot be used, and what to do; None when it can. name: what it is called where it is not named after itself."""
    name, size = name or f.name, f.stat().st_size
    broken = f"{name} is not a whole .glb file. Export the 3D model again, as one .glb."
    parted = f"{name} is made of too many parts to be drawn. Join them and export it again, as one .glb."
    packed = f"{name} is compressed in a way that the 3D Blockout cannot read. Export it again without compression, as one .glb."
    with f.open("rb") as fh:
        head = fh.read(12)
        if len(head) < 12 or head[:4] != b"glTF":
            return broken
        version, length = struct.unpack("<II", head[4:])
        if version != 2:
            return f"{name} is a .glb of another version than 2. Export it again as glTF 2.0, as one .glb."
        words = _chunk(fh, size, LIST) if length <= size else None
        if words is None:
            return broken
        if words > LIST_MAX:
            return parted
        text = fh.read(words)
        shape = _chunk(fh, size, SHAPE)
    try:
        it = json.loads(text.decode("utf-8", "replace").removeprefix("\ufeff"), parse_constant=_no_constant)
        if not isinstance(it, dict) or not isinstance(it.get("asset"), dict) or not str(it["asset"].get("version", "")).startswith("2"):
            return broken
        needs = set(_rows(it, "extensionsRequired", str))
        if needs & PACKED or DRACO in _rows(it, "extensionsUsed", str):
            return packed
        for n, buffer in enumerate(_rows(it, "buffers")):
            uri, length = buffer.get("uri"), buffer.get("byteLength")
            if uri is not None and not str(uri).startswith("data:"):
                return f"The shape of {name} lies in another file beside it. Export it again as one .glb that holds everything."
            if uri is None and n:  # only what a compressed file keeps for a reader without its extension
                return packed
            if uri is None and (shape is None or not _number(length) or not 0 <= length <= shape):
                return broken
        drawn, points = _drawn(it)
        if drawn > PARTS_MAX:
            return parted
        if points > POINTS_MAX:
            return f"{name} has too many faces to be drawn. Make it simpler and export it again, as one .glb."
        if not drawn:
            return f"{name} has no solid shape in it. Export it again with the object chosen, as one .glb."
    except (ValueError, RecursionError):
        return broken
    return None
