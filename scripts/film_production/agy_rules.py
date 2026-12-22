"""Which actions the installed Antigravity CLI (`agy`) takes in a permission rule, read from the program's bytes; it is never
started. What cannot be read raises Unreadable with what it was: never a shorter list.

The names stand in no list there: its rule parser is one compiled switch over the word before the bracket. So the parser is
found by its name in the program's own table of functions, and every way through it is followed: a jump by the word's length,
then the word compared piece by piece. Builds 1.6.1 and 1.6.2 were both read this way."""
from __future__ import annotations

import mmap
import re
import struct
from pathlib import Path

PARSER = b"google3/third_party/jetski/cortex/shared/shared.ParseCLIGrantString"
# cmp rdx, last / ja default / lea rdi, [table] / jmp [rdi + rdx*8], after lea rdx, [rcx - first]: the jump by length
BY_LENGTH = re.compile(rb"\x48\x8d\x51(?P<first>.).{0,12}?\x48\x83\xfa(?P<last>.)\x0f\x87(?P<other>.{4})\x48\x8d\x3d(?P<table>.{4})\xff\x24\xd7", re.S)
NOPS = (b"\x66\x90", b"\x90", b"\x0f\x1f\x00", b"\x0f\x1f\x40\x00", b"\x0f\x1f\x44\x00\x00", b"\x66\x0f\x1f\x44\x00\x00")
WORD = re.compile(rb"[a-z][a-z0-9_]*")


class Unreadable(Exception):
    """What of the program could not be read, in one sentence."""


class Program:
    """A 64-bit Windows program built with Go: its bytes, by file place or by address."""

    def __init__(self, data):
        self.data = data
        try:
            pe = struct.unpack_from("<I", data, 0x3C)[0]
            if data[:2] != b"MZ" or data[pe:pe + 4] != b"PE\0\0" or struct.unpack_from("<H", data, pe + 24)[0] != 0x20B:
                raise Unreadable("it is not a 64-bit Windows program")
            count, options = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
            base = struct.unpack_from("<Q", data, pe + 48)[0]
            rows = [struct.unpack_from("<IIII", data, pe + 24 + options + 40 * i + 8) for i in range(count)]
        except struct.error:
            raise Unreadable("its header is cut short") from None
        self.parts = [(base + at, place, size) for _, at, size, place in rows]
        self.code = self.parts[0][0]

    def place(self, address: int) -> int:
        for at, place, size in self.parts:
            if at <= address < at + size:
                return place + address - at
        raise Unreadable(f"address {address:#x} is in no part of the program")

    def function(self, name: bytes) -> tuple[int, bytes]:
        """(address, code) of a function, from Go's table of functions."""
        d, seen = self.data, False
        for m in re.finditer(rb"[\xf0\xf1]\xff\xff\xff\0\0\x01\x08", d):
            count, _, _, names, _, _, _, table = struct.unpack_from("<8Q", d, m.start() + 8)
            if not 100 < count < 5_000_000 or max(names, table) >= 1 << 31:
                continue
            seen = True
            at = d.find(b"\0" + name + b"\0", m.start() + names - 1) + 1
            if not at:
                continue
            want, rows = at - m.start() - names, m.start() + table
            for i in range(count):
                start, entry = struct.unpack_from("<II", d, rows + 8 * i)
                if struct.unpack_from("<i", d, rows + entry + 4)[0] == want:
                    end = struct.unpack_from("<I", d, rows + 8 * i + 8)[0]
                    place = self.place(self.code + start)
                    return self.code + start, d[place:place + end - start]
        raise Unreadable(f"its rule parser {name.decode().rpartition('/')[2]} is not in its table of functions" if seen
                         else "its table of functions was not found")


def words(code: bytes, start: int, length: int, other: int) -> set[str]:
    """Every word of this length that the switch lets through: from place start in code, along each branch, to place other."""
    found, seen = set(), set()

    def unknown(i):
        raise Unreadable(f"its rule parser holds an instruction this reader does not know at +{i:#x}, for a word of {length} "
                         f"letters: {code[i:i + 12].hex(' ')}")

    def follow(i, held, regs, same):
        """held: {place in the word: letter}; same: the last comparison, (places and letters) if equal."""
        while True:
            if len(held) == length:
                word = bytes(held[k] for k in range(length))
                if not WORD.fullmatch(word):
                    unknown(i)
                found.add(word.decode())
                return
            if i == other:
                return
            state = (i, tuple(sorted(held.items())), tuple(sorted((same or {}).items())))
            if state in seen or not 0 <= i < len(code):
                if state in seen:
                    return
                unknown(max(0, min(i, len(code) - 1)))
            seen.add(state)
            nop = next((n for n in sorted(NOPS, key=len, reverse=True) if code.startswith(n, i)), None)
            if nop:
                i += len(nop)
                continue
            m = re.compile(rb"\x48([\xb8-\xbf])(.{8})", re.S).match(code, i)  # mov reg, eight letters
            if m:
                regs = {**regs, m[1][0] - 0xB8: m[2]}
                i = m.end()
                continue
            # cmp [rsi + at], letters: eight held in a register, or one, two or four given
            m = re.compile(rb"\x48\x39(?:([\x06\x0e\x16\x1e\x3e])|([\x46\x4e\x56\x5e\x7e])(.))", re.S).match(code, i)
            if m:
                reg = (m[1] or m[2])[0] >> 3 & 7
                if reg not in regs:
                    unknown(i)
                at, letters = m[3][0] if m[3] else 0, regs[reg]
            else:
                m = re.compile(rb"(?:\x80(?:\x3e|\x7e(?P<a>.))(?P<b1>.)|\x66\x81(?:\x3e|\x7e(?P<b>.))(?P<b2>.{2})|"
                               rb"\x81(?:\x3e|\x7e(?P<c>.))(?P<b4>.{4}))", re.S).match(code, i)
                if m:
                    at, letters = (m["a"] or m["b"] or m["c"] or b"\0")[0], m["b1"] or m["b2"] or m["b4"]
            if m:
                same, i = {at + k: x for k, x in enumerate(letters)}, m.end()
                if at + len(letters) > length:
                    unknown(m.start())
                continue
            m = re.compile(rb"(?:(?P<s>[\x74\x75\xeb])(?P<d1>.)|(?P<n>\x0f\x84|\x0f\x85|\xe9)(?P<d4>.{4}))", re.S).match(code, i)
            if not m:
                unknown(i)
            to = m.end() + (struct.unpack("<b", m["d1"])[0] if m["s"] else struct.unpack("<i", m["d4"])[0])
            kind = {b"\x74": "same", b"\x0f\x84": "same", b"\x75": "not", b"\x0f\x85": "not"}.get(m["s"] or m["n"])
            if kind is None:
                i = to
                continue
            if same is None:
                unknown(i)
            both = {**held, **same} if all(held.get(k, x) == x for k, x in same.items()) else None
            if both is not None:
                follow(to if kind == "same" else m.end(), both, regs, None)
            i = m.end() if kind == "same" else to

    follow(start, {}, {}, None)
    if not found:
        raise Unreadable(f"its rule parser takes words of {length} letters, and none of them could be read")
    return found


def known_actions(program: Path) -> set[str]:
    """Every action the tool's rule parser takes before the bracket."""
    with open(program, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
        p = Program(data)
        address, code = p.function(PARSER)
        jumps = list(BY_LENGTH.finditer(code))
        if len(jumps) != 1:
            raise Unreadable(f"its rule parser has {len(jumps)} jumps by the length of the word where one was expected")
        m = jumps[0]
        first = -struct.unpack("<b", m["first"])[0]
        other = m.end("other") + struct.unpack("<i", m["other"])[0]
        table = p.place(address + m.end("table") + struct.unpack("<i", m["table"])[0])
        found = set()
        for i in range(m["last"][0] + 1):
            to = struct.unpack_from("<Q", data, table + 8 * i)[0] - address
            if not 0 <= to < len(code):
                raise Unreadable(f"its rule parser goes elsewhere for a word of {first + i} letters")
            if to != other:
                found |= words(code, to, first + i, other)
        return found
