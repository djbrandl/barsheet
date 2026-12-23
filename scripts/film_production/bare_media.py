"""The words inside a picture or a video, taken out of a copy that leaves this PC. ComfyUI writes the whole graph into every
picture and video it makes: the prompt as sent, the paths of the pictures it started from, the names of the models. The
picture itself stays byte for byte. Pure functions on bytes; the file on this PC keeps its words."""
from __future__ import annotations

PNG = b"\x89PNG\r\n\x1a\n"
PNG_WORDS = (b"tEXt", b"zTXt", b"iTXt", b"eXIf")
MP4_WORDS = (b"udta", b"meta", b"uuid")
MP4_HOLDS = (b"moov", b"trak")


def without_words(raw: bytes) -> bytes:
    """The file without the text it carries. A PNG, or an MP4 or MOV; any other, and one that does not read as what it says it
    is, is given back as it is."""
    if raw.startswith(PNG):
        return _png(raw)
    return _mp4(raw) if raw[4:8] == b"ftyp" else raw


def _png(raw: bytes) -> bytes:
    out, at = [PNG], len(PNG)
    while at + 12 <= len(raw):
        end = at + 12 + int.from_bytes(raw[at:at + 4], "big")
        if raw[at + 4:at + 8] not in PNG_WORDS:
            out.append(raw[at:end])
        at = end
    return b"".join([*out, raw[at:]])


def _mp4(raw: bytes) -> bytes:
    """Each box of words becomes free space of the same length, so that every place the file names stays right."""
    out = bytearray(raw)

    def walk(at: int, stop: int) -> None:
        while at + 8 <= stop:
            size, kind, head = int.from_bytes(raw[at:at + 4], "big"), raw[at + 4:at + 8], 8
            if size == 1:
                size, head = int.from_bytes(raw[at + 8:at + 16], "big"), 16
            end = stop if size == 0 else at + size
            if size and size < head or end > stop:
                return
            if kind in MP4_WORDS:
                out[at + 4:at + 8] = b"free"
                out[at + head:end] = bytes(end - at - head)
            elif kind in MP4_HOLDS:
                walk(at + head, end)
            at = end
    walk(0, len(raw))
    return bytes(out)
