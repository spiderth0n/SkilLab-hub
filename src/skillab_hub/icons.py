"""PWA icons: PNG via zlib (no imaging dependency) and an SVG."""

from __future__ import annotations

import struct
import zlib

BG = (15, 118, 110)  # teal-700
FG = (255, 255, 255)

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    '<rect width="512" height="512" rx="96" fill="#0f766e"/>'
    '<rect x="150" y="150" width="212" height="44" rx="10" fill="#fff"/>'
    '<rect x="150" y="234" width="212" height="44" rx="10" fill="#fff"/>'
    '<rect x="150" y="318" width="140" height="44" rx="10" fill="#fff"/></svg>'
)


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def make_png(size: int) -> bytes:
    """Square icon with three 'shelf' bars inside the maskable safe zone."""
    bars = [(0.29, 0.38, 0.71), (0.455, 0.545, 0.71), (0.62, 0.71, 0.57)]
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        fy = y / size
        for x in range(size):
            fx = x / size
            on = any(top <= fy <= bottom and 0.29 <= fx <= right for top, bottom, right in bars)
            rows.extend(FG if on else BG)
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
            + _chunk(b"IEND", b""))
