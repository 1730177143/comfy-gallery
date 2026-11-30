"""Read NovelAI's hidden metadata: text steganography in the alpha channel.

Recent NovelAI exports can be saved "without metadata"; the prompt is then hidden
in the least significant bit of every alpha value. ``sd-webui-stealth-pnginfo``
uses the same scheme, so this covers both.

Layout (as the tool that writes it defines it): the payload is one bit per pixel,
walked down the columns — bit ``k`` sits at ``x = k // rows``, ``y = k % rows``
with ``rows`` = the image height, recomputed as ``min(height, total_bits)`` once
the bit length is known. A minority of writers walk the pixels in raster order
instead, so both are tried.
"""

from __future__ import annotations

import gzip
import zlib
from pathlib import Path
from typing import Callable

MAGIC_COMPRESSED = b"stealth_pngcomp"      # 15 bytes, then a 4-byte big-endian bit length
MAGIC_RAW = b"stealth_pnginfo"             # 15 bytes, then a 4-byte big-endian bit length
MAGIC_LENGTH = len(MAGIC_COMPRESSED)
PREFIX_BITS = (MAGIC_LENGTH + 4) * 8
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024


def _column_reader(alpha: bytes, width: int, height: int, rows: int) -> Callable[[int], int]:
    def read(k: int) -> int:
        x, y = divmod(k, rows)
        if x >= width or y >= height:
            return -1
        return alpha[y * width + x] & 1

    return read


def _raster_reader(alpha: bytes) -> Callable[[int], int]:
    total = len(alpha)

    def read(k: int) -> int:
        return alpha[k] & 1 if k < total else -1

    return read


def _read_bytes(read: Callable[[int], int], start_bit: int, count: int) -> bytes | None:
    out = bytearray(count)
    for index in range(count):
        value = 0
        for offset in range(8):
            bit = read(start_bit + index * 8 + offset)
            if bit < 0:
                return None
            value = (value << 1) | bit
        out[index] = value
    return bytes(out)


def _decode_with(read: Callable[[int], int], alpha: bytes, width: int, height: int,
                 rows_for_payload: int | None = None) -> str | None:
    magic = _read_bytes(read, 0, MAGIC_LENGTH)
    if magic not in (MAGIC_COMPRESSED, MAGIC_RAW):
        return None

    length_bytes = _read_bytes(read, MAGIC_LENGTH * 8, 4)
    if not length_bytes:
        return None
    bit_length = int.from_bytes(length_bytes, "big")
    if not bit_length or bit_length % 8 or bit_length // 8 > MAX_PAYLOAD_BYTES:
        return None

    total_bits = PREFIX_BITS + bit_length
    rows = min(height, total_bits)
    payload_read = read
    if rows_for_payload is None and rows != height:
        # The writer recomputes the column height from the payload length.
        payload_read = _column_reader(alpha, width, height, rows)

    payload = _read_bytes(payload_read, PREFIX_BITS, bit_length // 8)
    if not payload:
        return None

    if magic == MAGIC_COMPRESSED:
        try:
            raw = gzip.decompress(payload) if payload[:2] == b"\x1f\x8b" else zlib.decompress(payload)
        except (OSError, zlib.error):
            return None
    else:
        raw = payload

    text = raw.decode("utf-8", errors="replace")
    return text if "{" in text else None


def decode_rgba(rgba: bytes, width: int, height: int) -> tuple[str, str] | None:
    """Read the hidden payload out of RGBA bytes.

    Returns ``(text, order)`` where order is "column" or "raster", or None.
    """
    if width <= 0 or height <= 0 or width * height < 64:
        return None
    alpha = rgba[3::4]

    text = _decode_with(_column_reader(alpha, width, height, height), alpha, width, height)
    if text:
        return text, "column"

    text = _decode_with(_raster_reader(alpha), alpha, width, height, rows_for_payload=height)
    if text:
        return text, "raster"
    return None


def decode_png(path: Path) -> tuple[str, str] | None:
    """Decode a PNG file, or None when it carries no hidden payload."""
    try:
        from PIL import Image  # noqa: PLC0415 - Pillow is the pack's only dependency

        with Image.open(path) as image:
            if not (_has_alpha(image) or image.mode in ("P", "PA")):
                return None
            rgba = image.convert("RGBA")
            return decode_rgba(rgba.tobytes(), rgba.width, rgba.height)
    except Exception:  # a malformed image must never break indexing
        return None


def _has_alpha(image) -> bool:
    return "A" in image.getbands() or image.mode in ("RGBA", "LA", "PA")
