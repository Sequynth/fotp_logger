#!/usr/bin/env python3
"""Generate the FOTP_Logger application icon.

Design: dark-navy rounded background with a full-bleed plot of two
constant-heating curves  T(t) = T0 + dT * (1 - exp(-t / tau))  in probe
colours. Each curve carries a dashed, lighter-tinted linear fit over its
initial rise (the measurement-window fit the app performs), drawn up to the
curve's plateau temperature.

Outputs:
    fotp_icon.png  – 256 × 256 PNG  (used by the Qt window)
    fotp_icon.ico  – multi-size ICO  (used by PyInstaller / Windows taskbar)

Requires: Pillow >= 9.1  (for ImageDraw.rounded_rectangle and line joints)
"""

import os
import math
from PIL import Image, ImageDraw

_HERE = os.path.dirname(os.path.abspath(__file__))

# Match config.PROBE_COLORS
RED  = (231,  76,  60)                            # Probe 1
BLUE = ( 52, 152, 219)                            # Probe 3

BG_OUTER = ( 28,  30,  42)
BG_INNER = ( 34,  36,  52)
GRID     = ( 48,  51,  68)
AXIS     = (190, 196, 206)
SS       = 4                                      # supersampling factor

# (colour, plateau height as fraction of plot, tau as fraction of time axis,
#  fit-line length relative to where it meets the plateau)
CURVES = [
    (RED,  0.90, 0.17, 1.0),
    (BLUE, 0.56, 0.30, 1.2),
]
FIT_WINDOW = 0.38                                 # fit window, fraction of tau


# ── helpers ──────────────────────────────────────────────────────────────────

def _heat(t: float, tau: float) -> float:
    """Normalised constant-heating response: 0 at t = 0, → 1 as t → ∞."""
    return 1.0 - math.exp(-t / tau)


def _lerp(c0: tuple, c1: tuple, f: float) -> tuple:
    return tuple(round(a + (b - a) * f) for a, b in zip(c0, c1))


def _linfit_initial(tau: float) -> tuple[float, float]:
    """OLS fit of the normalised response over t ∈ [0, FIT_WINDOW·tau]."""
    n   = 50
    ts  = [FIT_WINDOW * tau * k / (n - 1) for k in range(n)]
    ys  = [_heat(t, tau) for t in ts]
    mt  = sum(ts) / n
    my  = sum(ys) / n
    sxy = sum((t - mt) * (y - my) for t, y in zip(ts, ys))
    sxx = sum((t - mt) ** 2 for t in ts)
    slope = sxy / sxx
    return slope, my - slope * mt


def _round_cap_line(draw: ImageDraw.ImageDraw, pts: list, fill: tuple, width: int) -> None:
    draw.line(pts, fill=fill, width=width, joint="curve")
    r = width / 2
    for x, y in (pts[0], pts[-1]):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def _dashed(draw: ImageDraw.ImageDraw, p0: tuple, p1: tuple,
            fill: tuple, width: int, dash: float, gap: float) -> None:
    """Dashed straight line from p0 to p1."""
    length = math.dist(p0, p1)
    ux     = (p1[0] - p0[0]) / length
    uy     = (p1[1] - p0[1]) / length
    s      = 0.0
    while s < length:
        e = min(s + dash, length)
        draw.line([(p0[0] + ux * s, p0[1] + uy * s),
                   (p0[0] + ux * e, p0[1] + uy * e)], fill=fill, width=width)
        s += dash + gap


def _axes(draw: ImageDraw.ImageDraw, x0: float, y0: float,
          x1: float, y1: float, w: int) -> None:
    """L-shaped axes with arrow heads; (x0, y1) is the origin."""
    draw.line([(x0, y0), (x0, y1), (x1, y1)], fill=AXIS, width=w, joint="curve")
    a = w * 2.2
    draw.polygon([(x0, y0 - a), (x0 - a, y0 + a * 0.6), (x0 + a, y0 + a * 0.6)], fill=AXIS)
    draw.polygon([(x1 + a, y1), (x1 - a * 0.6, y1 - a), (x1 - a * 0.6, y1 + a)], fill=AXIS)


# ── main render function ─────────────────────────────────────────────────────

def make_icon(size: int) -> Image.Image:
    """Render the icon at *size* × *size* pixels (RGBA)."""
    rs   = size * SS
    u    = rs / 256.0
    img  = Image.new("RGBA", (rs, rs), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # ── background ──
    bg_r = round(rs * 0.15)
    m    = round(rs * 0.01)
    draw.rounded_rectangle((0, 0, rs - 1, rs - 1), radius=bg_r, fill=BG_OUTER)
    draw.rounded_rectangle((m, m, rs - 1 - m, rs - 1 - m), radius=bg_r - m, fill=BG_INNER)

    # ── plot frame ──
    x0, y0, x1, y1 = 40 * u, 36 * u, 222 * u, 216 * u
    cx0  = x0 + 4 * u                             # curve start (just right of the y-axis)
    base = y1 - 6 * u                             # curve start (just above the x-axis)

    def to_px(t: float, yn: float) -> tuple[float, float]:
        return (cx0 + t * (x1 - cx0), base - yn * (base - y0))

    for k in range(1, 4):
        y = y1 - k * (y1 - y0) / 4
        draw.line([(x0, y), (x1, y)], fill=GRID, width=round(2 * u))

    # ── heating curves ──
    n = 100
    for rgb, h, tau, _ in CURVES:
        pts = [to_px(j / (n - 1), h * _heat(j / (n - 1), tau)) for j in range(n)]
        _round_cap_line(draw, pts, rgb, round(9 * u))

    # ── linear fit over the initial rise ──
    for rgb, h, tau, fit_len in CURVES:
        slope, icpt = _linfit_initial(tau)
        t_end       = fit_len * (1.0 - icpt) / slope  # 1.0 = ends at the plateau
        p0          = to_px(0, h * icpt)
        p1          = to_px(t_end, h * (icpt + slope * t_end))
        _dashed(draw, p0, p1, _lerp(rgb, (255, 255, 255), 0.45),
                round(5 * u), 12 * u, 7 * u)

    _axes(draw, x0, y0 - 6 * u, x1 + 6 * u, y1, round(5 * u))

    # ── clip everything to the rounded tile, then downsample ──
    mask = Image.new("L", (rs, rs), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, rs - 1, rs - 1), radius=bg_r, fill=255)
    out = Image.new("RGBA", (rs, rs), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out.resize((size, size), Image.LANCZOS)


# ── entry point ─────────────────────────────────────────────────────────────

def main() -> None:
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    images    = {s: make_icon(s) for s in ico_sizes}

    png_path = os.path.join(_HERE, "fotp_icon.png")
    images[256].save(png_path)
    print(f"Saved {png_path}")

    ico_path   = os.path.join(_HERE, "fotp_icon.ico")
    # Base image must be the LARGEST: Pillow's ICO encoder drops any requested
    # size bigger than the base, so a small base silently yields a 1-frame icon
    # that Windows then upscales (blurry). Largest-first keeps every frame and
    # uses each per-size LANCZOS render via append_images.
    ordered = [images[s] for s in sorted(ico_sizes, reverse=True)]
    ordered[0].save(
        ico_path,
        format="ICO",
        sizes=[(s, s) for s in ico_sizes],
        append_images=ordered[1:],
    )
    print(f"Saved {ico_path}  ({', '.join(str(s) for s in ico_sizes)} px)")


if __name__ == "__main__":
    main()
