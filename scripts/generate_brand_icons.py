#!/usr/bin/env python3
"""Generate transparent Modern Milkman glass-bottle brand icons using only Python stdlib."""

from __future__ import annotations

import math
from pathlib import Path
import struct
import zlib

OUT_DIR = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "modern_milkman"
    / "brand"
)

BG_TOP = (0x6D, 0x4A, 0xFF)
BG_BOT = (0x44, 0x2B, 0x9C)
BOTTLE_WHITE = (0xF8, 0xFA, 0xFC)
BOTTLE_SHADOW = (0xE0, 0xE7, 0xFF)
CAP_COLOR = (0x34, 0xD3, 0x99)


def _clamp01(v: float) -> float:
    return 0.0 if v <= 0.0 else (1.0 if v >= 1.0 else v)


def _lerp(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[float, float, float]:
    return (
        c1[0] + (c2[0] - c1[0]) * t,
        c1[1] + (c2[1] - c1[1]) * t,
        c1[2] + (c2[2] - c1[2]) * t,
    )


def _blend(
    dst: tuple[float, float, float, float],
    src_rgb: tuple[float, float, float],
    src_a: float,
) -> tuple[float, float, float, float]:
    dr, dg, db, da = dst
    out_a = src_a + da * (1.0 - src_a)
    if out_a <= 1e-8:
        return (0.0, 0.0, 0.0, 0.0)
    return (
        (src_rgb[0] * src_a + dr * da * (1.0 - src_a)) / out_a,
        (src_rgb[1] * src_a + dg * da * (1.0 - src_a)) / out_a,
        (src_rgb[2] * src_a + db * da * (1.0 - src_a)) / out_a,
        out_a,
    )


def _rounded_box_sd(px: float, py: float, hx: float, hy: float, r: float) -> float:
    qx = abs(px) - (hx - r)
    qy = abs(py) - (hy - r)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_png_rgba(width: int, height: int, scanlines: bytes) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(scanlines, level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def render_icon(size: int) -> bytes:
    """Render an anti-aliased glass milk bottle badge."""
    aa = 2.0 / size
    raw = bytearray()
    for py in range(size):
        raw.append(0)
        y = ((py + 0.5) / size) * 2.0 - 1.0
        for px in range(size):
            x = ((px + 0.5) / size) * 2.0 - 1.0
            pix = (0.0, 0.0, 0.0, 0.0)

            # Rounded badge backdrop
            d_bg = _rounded_box_sd(x, y, 0.88, 0.88, 0.28)
            cov_bg = _clamp01(0.5 - d_bg / aa)
            if cov_bg > 0.0:
                pix = _blend(pix, _lerp(BG_TOP, BG_BOT, _clamp01((y + 0.88) / 1.76)), cov_bg)

            # Milk bottle body + neck + cap
            d_body = _rounded_box_sd(x, y - 0.14, 0.30, 0.44, 0.09)
            d_shoulder = _rounded_box_sd(x, y - 0.18, 0.20, 0.48, 0.16)
            d_neck = _rounded_box_sd(x, y + 0.34, 0.14, 0.16, 0.04)
            d_bottle = min(d_body, d_shoulder, d_neck)
            cov_bottle = _clamp01(0.5 - d_bottle / aa)
            if cov_bottle > 0.0:
                shade = _clamp01((x + 0.30) / 0.60)
                pix = _blend(pix, _lerp(BOTTLE_WHITE, BOTTLE_SHADOW, shade * 0.65), cov_bottle)

            # Foil bottle cap
            d_cap = _rounded_box_sd(x, y + 0.50, 0.165, 0.075, 0.03)
            cov_cap = _clamp01(0.5 - d_cap / aa)
            if cov_cap > 0.0:
                pix = _blend(pix, CAP_COLOR, cov_cap)

            r, g, b, a = pix
            if a <= 1e-6:
                raw.extend((0, 0, 0, 0))
            else:
                raw.extend(
                    (
                        int(round(_clamp01(r / 255.0) * 255)),
                        int(round(_clamp01(g / 255.0) * 255)),
                        int(round(_clamp01(b / 255.0) * 255)),
                        int(round(_clamp01(a) * 255)),
                    )
                )
    return _encode_png_rgba(size, size, bytes(raw))


def main(out_dir: Path | None = None) -> int:
    target = out_dir or OUT_DIR
    target.mkdir(parents=True, exist_ok=True)
    for filename, size in (("icon.png", 256), ("icon@2x.png", 512)):
        path = target / filename
        data = render_icon(size)
        path.write_bytes(data)
        print(f"Wrote {path} ({size}x{size}, {len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
