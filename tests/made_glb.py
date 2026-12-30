"""Small .glb files for the tests, made here: a box of any size and place, whole or broken in a given way."""
from __future__ import annotations

import json
import struct

CORNERS = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
FACES = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]


def glb(size=(1.0, 1.0, 1.0), least=None, *, scale=1.0, moves=False, light=False, needs=(), outside=None, version=2) -> bytes:
    """least: its lowest corner (none: it stands on 0, in the middle). scale: of its node. moves: with an animation that carries it 5 m up.
    needs: extensions it says it cannot be read without. outside: a file beside it that holds its shape."""
    least = least or (-size[0] / 2, 0.0, -size[2] / 2)
    points = [tuple(a + c * s for a, c, s in zip(least, corner, size)) for corner in CORNERS]
    index = [i for a, b, c, d in FACES for i in (a, b, c, a, c, d)]
    shape = b"".join(struct.pack("<3f", *p) for p in points)
    data = shape + struct.pack(f"<{len(index)}H", *index)
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(shape)}, {"buffer": 0, "byteOffset": len(shape), "byteLength": len(index) * 2}]
    spread = lambda pick: [pick(p[i] for p in points) for i in range(3)]  # noqa: E731
    accessors = [{"bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3", "min": spread(min), "max": spread(max)},
                 {"bufferView": 1, "componentType": 5123, "count": len(index), "type": "SCALAR"}]
    it = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "scale": [scale] * 3}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}], "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1]}}]}
    if moves:
        at = len(data)
        data += struct.pack("<2f", 0, 1) + struct.pack("<6f", 0, 0, 0, 0, 5, 0)
        views += [{"buffer": 0, "byteOffset": at, "byteLength": 8}, {"buffer": 0, "byteOffset": at + 8, "byteLength": 24}]
        accessors += [{"bufferView": 2, "componentType": 5126, "count": 2, "type": "SCALAR", "min": [0], "max": [1]}, {"bufferView": 3, "componentType": 5126, "count": 2, "type": "VEC3"}]
        it["animations"] = [{"samplers": [{"input": 2, "output": 3}], "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}]
    if light:
        it |= {"extensionsUsed": ["KHR_lights_punctual"], "extensions": {"KHR_lights_punctual": {"lights": [{"type": "point", "intensity": 5000}]}}}
        it["nodes"].append({"extensions": {"KHR_lights_punctual": {"light": 0}}, "translation": [0, 3, 0]})
        it["scenes"][0]["nodes"].append(1)
    if needs:
        it["extensionsRequired"] = it["extensionsUsed"] = [*it.get("extensionsUsed", []), *needs]
    data += b"\0" * (-len(data) % 4)
    it |= {"bufferViews": views, "accessors": accessors, "buffers": [{"byteLength": len(data), **({"uri": outside} if outside else {})}]}
    words = json.dumps(it).encode()
    words += b" " * (-len(words) % 4)
    body = struct.pack("<II", len(words), 0x4E4F534A) + words + (b"" if outside else struct.pack("<II", len(data), 0x004E4942) + data)
    return struct.pack("<4sII", b"glTF", version, 12 + len(body)) + body
