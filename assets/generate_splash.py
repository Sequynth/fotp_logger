#!/usr/bin/env python3
"""Generate the FOTP_Logger startup splash image.

The splash is shown by PyInstaller's bootloader while the one-file exe
unpacks (``Splash`` target in ``fotp_logger.spec``). Three designs share the
icon's palette and its constant-heating motif
T(t) = T0 + dT * (1 - exp(-t / tau)):

    A  "Heating curves"  four probe-coloured heating curves across the card,
                         dashed initial-rise fits, title top-left
    B  "Icon + wordmark" the app icon beside the name, a four-probe colour bar
    C  "Live plot"       a mock of the app's plot: heating over a measurement
                         window, then cooldown, with the initial-slope tangent

The bottom ``STATUS_H`` pixels are left as an empty strip: the bootloader
draws the startup status text there at runtime (``text_pos`` in the spec,
updated through ``pyi_splash`` from ``fotp_logger.py``). Nothing version- or
status-specific is baked into the image.

Outputs:
    python assets/generate_splash.py               -> fotp_splash.png (design CHOSEN)
    python assets/generate_splash.py --candidates  -> fotp_splash_A/B/C.png (git-ignored)

The output file is committed; rerun only after changing the design.
Requires: Pillow >= 10.1 (sized ``load_default`` fallback font); the Segoe UI
fonts of Windows are used when present.
"""

import os
import sys
import math
import random

from PIL import Image, ImageDraw, ImageFont

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))
from generate_icon import BG_INNER, BG_OUTER, GRID, AXIS, make_icon   # noqa: E402
from config import PROBE_COLORS, MEASUREMENT_COLORS                    # noqa: E402

CHOSEN   = "C"                                    # design written to fotp_splash.png
OUTPUT   = os.path.join(_HERE, "fotp_splash.png")

WIDTH    = 600
HEIGHT   = 340
STATUS_H = 34                                     # bottom strip for the bootloader's status text
SS       = 3                                      # supersampling factor

BORDER        = ( 52, 152, 219)                   # probe-3 blue, as the icon's fit accents
STATUS_BG     = ( 22,  23,  33)
TITLE_COLOR   = (232, 234, 240)
SUB_COLOR     = (160, 166, 186)
TITLE         = "FOTP Logger"
SUBTITLE      = "4-Probe Fiber-Optic Temperature Logger"
PLOT_BOTTOM   = HEIGHT - STATUS_H                 # lowest y the artwork may use

_FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


# ── helpers ──────────────────────────────────────────────────────────────────

def _rgb(hex_color: str) -> tuple:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _lerp(c0: tuple, c1: tuple, f: float) -> tuple:
    return tuple(round(a + (b - a) * f) for a, b in zip(c0, c1))


def _font(px: int, weight: str = "regular") -> ImageFont.FreeTypeFont:
    """Segoe UI at ``px`` pixels (already supersampled), else Pillow's default."""
    files = {"regular": "segoeui.ttf", "semibold": "seguisb.ttf", "bold": "segoeuib.ttf"}
    try:
        return ImageFont.truetype(os.path.join(_FONT_DIR, files[weight]), px)
    except OSError:
        return ImageFont.load_default(px)


def _heat(t: float, tau: float) -> float:
    """Normalised constant-heating response: 0 at t = 0, -> 1 as t -> inf."""
    return 1.0 - math.exp(-t / tau)


def _line(draw: ImageDraw.ImageDraw, pts: list, fill: tuple, width: float) -> None:
    """Polyline with round joints and caps."""
    w = max(1, round(width))
    draw.line(pts, fill=fill, width=w, joint="curve")
    r = w / 2
    for x, y in (pts[0], pts[-1]):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def _dashed(draw: ImageDraw.ImageDraw, p0: tuple, p1: tuple, fill: tuple,
            width: float, dash: float, gap: float) -> None:
    length = math.dist(p0, p1)
    ux     = (p1[0] - p0[0]) / length
    uy     = (p1[1] - p0[1]) / length
    s      = 0.0
    while s < length:
        e = min(s + dash, length)
        draw.line([(p0[0] + ux * s, p0[1] + uy * s),
                   (p0[0] + ux * e, p0[1] + uy * e)], fill=fill, width=max(1, round(width)))
        s += dash + gap


def _vgradient(img: Image.Image, top: tuple, bottom: tuple) -> None:
    draw = ImageDraw.Draw(img)
    for y in range(img.height):
        draw.line([(0, y), (img.width, y)], fill=_lerp(top, bottom, y / (img.height - 1)))


def _fade_band(img: Image.Image, height: float, color: tuple, alpha: int) -> None:
    """Fade the top ``height`` px towards ``color`` so a title reads cleanly."""
    band = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(band)
    h    = round(height)
    for y in range(h):
        draw.line([(0, y), (img.width, y)], fill=color + (round(alpha * (1 - y / h)),))
    img.alpha_composite(band)


def _frame(img: Image.Image) -> None:
    """Empty status strip with a separator, and the card border."""
    s    = SS
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, PLOT_BOTTOM * s, WIDTH * s, HEIGHT * s], fill=STATUS_BG)
    draw.line([(0, PLOT_BOTTOM * s), (WIDTH * s, PLOT_BOTTOM * s)],
              fill=_lerp(BORDER, STATUS_BG, 0.45), width=s)
    draw.rectangle([0, 0, WIDTH * s - 1, HEIGHT * s - 1], outline=BORDER, width=2 * s)


def _title(draw: ImageDraw.ImageDraw, x: float, y: float, size: int = 46,
           sub_size: int = 17, anchor: str = "la") -> None:
    s = SS
    draw.text((x * s, y * s), TITLE, font=_font(size * s, "bold"),
              fill=TITLE_COLOR, anchor=anchor)
    draw.text((x * s + (2 * s if anchor[0] == "l" else 0), (y + size + 8) * s), SUBTITLE,
              font=_font(sub_size * s), fill=SUB_COLOR, anchor=anchor)


def _new_card() -> Image.Image:
    img = Image.new("RGBA", (WIDTH * SS, HEIGHT * SS))
    _vgradient(img, BG_INNER, BG_OUTER)
    return img


def _finish(img: Image.Image) -> Image.Image:
    """Downsample to the final size. Opaque RGB: the bootloader's Tk window
    has no per-pixel transparency."""
    return img.resize((WIDTH, HEIGHT), Image.LANCZOS).convert("RGB")


# ── design A: heating curves ─────────────────────────────────────────────────

def design_a() -> Image.Image:
    s    = SS
    img  = _new_card()
    draw = ImageDraw.Draw(img)

    x0, x1 = 36, WIDTH - 36
    y0, y1 = 128, PLOT_BOTTOM - 26                # plot band below the title
    for k in range(5):
        y = y1 - k * (y1 - y0) / 4
        draw.line([(x0 * s, y * s), (x1 * s, y * s)], fill=GRID, width=s)

    def to_px(t: float, yn: float) -> tuple:
        return ((x0 + t * (x1 - x0)) * s, (y1 - yn * (y1 - y0)) * s)

    # (probe index, plateau fraction, tau, dashed fit?)
    curves = [(0, 0.98, 0.13, True), (3, 0.76, 0.20, False),
              (1, 0.55, 0.28, False), (2, 0.36, 0.40, True)]
    n = 240
    for i, h, tau, _ in curves:
        rgb = _rgb(PROBE_COLORS[i])
        pts = [to_px(j / (n - 1), h * _heat(j / (n - 1), tau)) for j in range(n)]
        _line(draw, pts, _lerp(rgb, BG_OUTER, 0.75), 14 * s)        # glow
        _line(draw, pts, rgb, 4.5 * s)
    for i, h, tau, fit in curves:
        if not fit:
            continue
        slope  = 1.0 / tau                       # initial slope of the normalised curve
        t_end  = tau * 1.05                      # dashed tangent up to just above the plateau
        _dashed(draw, to_px(0, 0), to_px(t_end, h * slope * t_end),
                _lerp(_rgb(PROBE_COLORS[i]), (255, 255, 255), 0.45), 2.5 * s, 9 * s, 6 * s)

    draw.line([(x0 * s, (y0 - 8) * s), (x0 * s, y1 * s), ((x1 + 6) * s, y1 * s)],
              fill=AXIS, width=2 * s, joint="curve")

    _fade_band(img, 125 * s, BG_INNER, 235)
    _title(ImageDraw.Draw(img), 34, 18)
    _frame(img)
    return _finish(img)


# ── design B: icon + wordmark ────────────────────────────────────────────────

def design_b() -> Image.Image:
    s    = SS
    img  = _new_card()
    draw = ImageDraw.Draw(img)

    icon = make_icon(176 * s)
    iy   = (PLOT_BOTTOM - 176) // 2
    img.alpha_composite(icon, (40 * s, iy * s))

    tx = 244
    draw.text((tx * s, (iy + 30) * s), TITLE, font=_font(48 * s, "bold"),
              fill=TITLE_COLOR, anchor="la")
    draw.text(((tx + 2) * s, (iy + 92) * s), "4-Probe Fiber-Optic", font=_font(18 * s),
              fill=SUB_COLOR, anchor="la")
    draw.text(((tx + 2) * s, (iy + 116) * s), "Temperature Logger", font=_font(18 * s),
              fill=SUB_COLOR, anchor="la")

    seg, gap, by = 64, 8, iy + 152               # four-probe colour bar
    for k, c in enumerate(PROBE_COLORS):
        bx = tx + 2 + k * (seg + gap)
        draw.rounded_rectangle([bx * s, by * s, (bx + seg) * s, (by + 5) * s],
                               radius=2.5 * s, fill=_rgb(c))
    _frame(img)
    return _finish(img)


# ── design C: live plot ──────────────────────────────────────────────────────

def design_c() -> Image.Image:
    s    = SS
    img  = _new_card()
    draw = ImageDraw.Draw(img)

    _title(draw, WIDTH / 2, 12, size=40, sub_size=16, anchor="ma")

    px0, px1 = 64, WIDTH - 28                    # plot panel, like the app's dark plot
    py0, py1 = 104, PLOT_BOTTOM - 30
    draw.rectangle([px0 * s, py0 * s, px1 * s, py1 * s], fill=(24, 25, 34))
    tick_font = _font(11 * s)
    for k in range(5):
        y = py1 - k * (py1 - py0) / 4
        draw.line([(px0 * s, y * s), (px1 * s, y * s)], fill=GRID, width=s)
        draw.text(((px0 - 8) * s, y * s), f"{20 + 5 * k}", font=tick_font,
                  fill=SUB_COLOR, anchor="rm")
    for k in range(7):
        x = px0 + k * (px1 - px0) / 6
        draw.text((x * s, (py1 + 6) * s), f"{k * 60}", font=tick_font,
                  fill=SUB_COLOR, anchor="ma")
    draw.text(((px0 - 8) * s, (py0 - 12) * s), "\u00b0C", font=tick_font,
              fill=SUB_COLOR, anchor="rm")

    # Measurement window (translucent band with handles), behind the traces.
    # Heating runs exactly over the window: on at its left edge, off at its
    # right edge, followed by a Newtonian cooldown. One cooling tau for all
    # probes keeps the cooldown curves in order (no crossings).
    t_on, t_off = 0.12, 0.52
    tau_cool    = 0.09
    mcol        = _rgb(MEASUREMENT_COLORS[0])
    band        = Image.new("RGBA", img.size, (0, 0, 0, 0))
    bdraw       = ImageDraw.Draw(band)
    wx0         = px0 + t_on  * (px1 - px0)
    wx1         = px0 + t_off * (px1 - px0)
    bdraw.rectangle([wx0 * s, py0 * s, wx1 * s, py1 * s], fill=mcol + (34,))
    img.alpha_composite(band)
    draw = ImageDraw.Draw(img)
    for x in (wx0, wx1):
        draw.line([(x * s, py0 * s), (x * s, py1 * s)], fill=mcol, width=2 * s)

    def to_px(t: float, yn: float) -> tuple:
        return ((px0 + t * (px1 - px0)) * s, (py1 - 6 - yn * (py1 - py0 - 12)) * s)

    def response(t: float, h: float, tau: float) -> float:
        """Normalised temperature above baseline: heat over [t_on, t_off], then cool."""
        if t <= t_on:
            return 0.0
        if t <= t_off:
            return h * _heat(t - t_on, tau)
        return h * _heat(t_off - t_on, tau) * math.exp(-(t - t_off) / tau_cool)

    base   = 0.05                                # baseline above the plot floor
    rng    = random.Random(3)                    # fixed seed: reproducible "noise"
    # (probe index, plateau fraction, tau as fraction of the time axis)
    curves = [(0, 0.92, 0.07), (3, 0.70, 0.10), (1, 0.50, 0.14), (2, 0.32, 0.20)]
    n      = 400
    for i, h, tau in curves:
        pts = [to_px(t, base + response(t, h, tau) + rng.gauss(0, 0.004))
               for t in (j / (n - 1) for j in range(n))]
        _line(draw, pts, _rgb(PROBE_COLORS[i]), 2.4 * s)

    # Initial slope of probe 1 from the model, dT/dt(t_on) = h / tau, drawn as a
    # tangent from heating onset up to the plateau
    _, h, tau = curves[0]
    t_end     = t_on + tau
    _dashed(draw, to_px(t_on, base), to_px(t_end, base + h / tau * (t_end - t_on)),
            (255, 255, 255), 2 * s, 8 * s, 5 * s)

    draw.line([(px0 * s, py0 * s), (px0 * s, py1 * s), (px1 * s, py1 * s)],
              fill=AXIS, width=s)
    _frame(img)
    return _finish(img)


DESIGNS = {"A": design_a, "B": design_b, "C": design_c}


# ── entry point ──────────────────────────────────────────────────────────────

def main() -> None:
    if "--candidates" in sys.argv[1:]:
        for key, render in DESIGNS.items():
            path = os.path.join(_HERE, f"fotp_splash_{key}.png")
            render().save(path)
            print(f"Saved {path}")
        return
    DESIGNS[CHOSEN]().save(OUTPUT)
    print(f"Saved {OUTPUT}  (design {CHOSEN})")


if __name__ == "__main__":
    main()
