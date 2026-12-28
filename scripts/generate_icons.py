#!/usr/bin/env python3
"""Generate MoonOceans's crescent app icons (PNG, ICO, ICNS) with stdlib only."""
from __future__ import annotations

import math
import os
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "moonoceans" / "web"


def _clamp(value, low=0.0, high=1.0):
    return low if value < low else (high if value > high else value)


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _inside_rounded_rect(x, y, radius):
    if x < 0 or x > 1 or y < 0 or y > 1:
        return False
    inner = 0.5 - radius
    dx = abs(x - 0.5) - inner
    dy = abs(y - 0.5) - inner
    if dx <= 0 and dy <= 0:
        return True
    if dx > 0 and dy > 0:
        return dx * dx + dy * dy <= radius * radius
    return True


def _crescent(x, y, cx, cy, radius, thickness=0.085, tilt_deg=22.0):
    """A crescent: ``(signed distance, across-axis coordinate)``.

    The shape is the circle of ``radius`` at ``(cx, cy)`` minus a cut circle that
    passes through the circle's own top and bottom in a frame tilted by
    ``tilt_deg``; the distance is negative inside. ``thickness`` slides the cut
    circle: smaller leaves a thinner limb with sharper horns. No point of the
    circle survives beyond the horns, so the shape has no flared foot at any
    tilt. The second value runs along the crescent's axis and reaches +/-radius
    at the horn tips, which is what lets a halo die away *at* the horns instead
    of stretching past them.
    """
    if radius <= 0.0:
        return 1.0, 0.0
    offset = max(thickness, 1e-4)
    orad = math.hypot(offset, radius)
    tilt = math.radians(tilt_deg)
    ct, st = math.cos(tilt), math.sin(tilt)
    rx, ry = x - cx, y - cy
    qx, qy = rx * ct + ry * st, -rx * st + ry * ct
    return (max(math.hypot(qx, qy) - radius,
                orad - math.hypot(qx + offset, qy)), qy)


def _pixel(x, y):
    """MoonOceans: a red crescent over the night ocean, with a moon river below it."""
    if not _inside_rounded_rect(x, y, 0.22):
        return None
    horizon = 0.60
    if y < horizon:
        # night sky, deepening towards the top
        t = _clamp(y / horizon)
        color = _mix((0.031, 0.086, 0.145), (0.086, 0.208, 0.318), t)
        mx, my, mr = 0.5, 0.34, 0.175
        thickness, tilt = 0.085, 22.0
        # The crescent primitive gives a signed distance; its level sets are nested
        # crescents, so the moon and the halo are two of them and can never leave a
        # gap between each other (two separately-placed crescents do: the outer one
        # is eccentric and its limb sits further out than the inner one's).
        moon, along = _crescent(x, y, mx, my, mr, thickness, tilt)
        if moon <= 0.0:
            # the red crescent: warm at the top, deep red towards the base
            moon_t = _clamp((x * 0.45 + (y - (my - mr)) / (2 * mr) * 0.55))
            return _mix((1.0, 0.478, 0.333), (0.702, 0.216, 0.165), moon_t)
        # the halo is the next level set of the same field, but its reach shrinks
        # to nothing at the horn tips: a level set around a point stretches far
        # past the horn, which is what made the glow look like longer horns
        reach = _clamp((mr - abs(along)) / 0.11)
        band = 0.040 * reach
        if band > 1e-6 and moon < band:
            falloff = 1.0 - moon / band          # 1 at the limb, 0 at the rim
            return _mix(color, (0.95, 0.45, 0.30),
                        0.30 * falloff * falloff * reach)
        return color

    # night ocean: lighter at the horizon, near-black in the depths
    depth = (y - horizon) / (1.0 - horizon)
    ocean = _mix((0.043, 0.145, 0.220), (0.012, 0.059, 0.098), depth)
    wave = math.sin(x * 11.0 + depth * 7.0) * 0.5 + 0.5
    ocean = _mix(ocean, (0.063, 0.176, 0.259), 0.16 * wave * (0.35 + depth))

    # the moon river: the moon's reflection, widening and cooling with depth
    width = 0.055 + 0.17 * depth
    centre = 0.5 + 0.04 * math.sin(depth * 7.5)
    offset = abs(x - centre)
    if offset <= width:
        flicker = 0.5 + 0.5 * (math.sin(depth * 26.0) * 0.5 + 0.5)
        river = _mix((1.0, 0.62, 0.47), (0.55, 0.82, 0.95), _clamp(depth * 1.6))
        strength = _clamp(flicker * (1.0 - (offset / width) * 0.55))
        ocean = _mix(ocean, river, strength)
    return ocean


def render(size, supersample=None):
    if supersample is None:
        supersample = 4 if size <= 64 else (3 if size <= 128 else 2)
    high = size * supersample
    inv = 1.0 / high
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            rsum = gsum = bsum = asum = 0.0
            count = 0
            for sy in range(supersample):
                y = (py * supersample + sy + 0.5) * inv
                for sx in range(supersample):
                    x = (px * supersample + sx + 0.5) * inv
                    color = _pixel(x, y)
                    count += 1
                    if color is not None:
                        rsum += color[0]
                        gsum += color[1]
                        bsum += color[2]
                        asum += 1.0
            if asum > 0:
                r = int(round(_clamp(rsum / asum) * 255))
                g = int(round(_clamp(gsum / asum) * 255))
                b = int(round(_clamp(bsum / asum) * 255))
                a = int(round((asum / count) * 255))
            else:
                r = g = b = a = 0
            row.extend((r, g, b, a))
        rows.append(bytes(row))
    return png_bytes(size, rows)


def _chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def png_bytes(size, rows):
    raw = b"".join(b"\x00" + row for row in rows)
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(raw, 9))
            + _chunk(b"IEND", b""))


def ico_bytes(images):
    entries = []
    payload = b""
    offset = 6 + 16 * len(images)
    for size, data in images:
        w = 0 if size >= 256 else size
        entries.append(struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32,
                                   len(data), offset + len(payload)))
        payload += data
    return struct.pack("<HHH", 0, 1, len(images)) + b"".join(entries) + payload


def icns_bytes(chunks):
    body = b"".join(kind + struct.pack(">I", len(data) + 8) + data
                    for kind, data in chunks)
    return b"icns" + struct.pack(">I", len(body) + 8) + body


def main():
    cache = {}

    def sized(size):
        if size not in cache:
            cache[size] = render(size)
        return cache[size]

    png = sized(512)
    (WEB / "icon.png").write_bytes(png)
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    (WEB / "icon.ico").write_bytes(
        ico_bytes([(s, sized(s)) for s in ico_sizes]))
    (WEB / "icon.icns").write_bytes(icns_bytes([
        (b"ic07", sized(128)),
        (b"ic08", sized(256)),
        (b"ic09", sized(512)),
    ]))
    print("Wrote", WEB / "icon.png", WEB / "icon.ico", WEB / "icon.icns")


if __name__ == "__main__":
    main()
