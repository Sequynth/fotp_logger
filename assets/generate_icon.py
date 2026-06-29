#!/usr/bin/env python3
"""Generate the FOTP_Logger application icon.

Design: dark-navy rounded background, thermometer with red mercury on the
left, four probe waveform lines (matching PROBE_COLORS) on the right.

Outputs:
    fotp_icon.png  – 256 × 256 PNG  (used by the Qt window)
    fotp_icon.ico  – multi-size ICO  (used by PyInstaller / Windows taskbar)

Requires: Pillow >= 8.2  (for ImageDraw.rounded_rectangle)
"""

import os
import math
from PIL import Image, ImageDraw

_HERE = os.path.dirname(os.path.abspath(__file__))

# Match config.PROBE_COLORS
PROBE_COLORS: list[tuple[int, int, int]] = [
    (231,  76,  60),   # red   – Probe 1
    ( 46, 204, 113),   # green – Probe 2
    ( 52, 152, 219),   # blue  – Probe 3
    (243, 156,  18),   # amber – Probe 4
]


# ── low-level helpers ────────────────────────────────────────────────────────

def _rounded_rect(draw: ImageDraw.ImageDraw,
                  box: tuple[int, int, int, int],
                  radius: int,
                  fill: tuple) -> None:
    """Pillow ≥ 8.2 has rounded_rectangle; fall back for older versions."""
    try:
        draw.rounded_rectangle(box, radius=radius, fill=fill)
    except AttributeError:
        x0, y0, x1, y1 = box
        draw.rectangle([x0 + radius, y0, x1 - radius, y1], fill=fill)
        draw.rectangle([x0, y0 + radius, x1, y1 - radius], fill=fill)
        draw.ellipse([x0, y0, x0 + 2 * radius, y0 + 2 * radius], fill=fill)
        draw.ellipse([x1 - 2 * radius, y0, x1, y0 + 2 * radius], fill=fill)
        draw.ellipse([x0, y1 - 2 * radius, x0 + 2 * radius, y1], fill=fill)
        draw.ellipse([x1 - 2 * radius, y1 - 2 * radius, x1, y1], fill=fill)


def _draw_thermometer(draw: ImageDraw.ImageDraw,
                      cx: int,
                      tube_top: int, tube_bottom: int, tube_w: int,
                      bulb_cy: int, bulb_r: int,
                      scale: float) -> None:
    """Draw a thermometer with a red mercury column and bulb."""
    outline = (210, 215, 220, 255)
    bg_tube  = ( 38,  42,  56, 255)
    mercury  = (220,  55,  55, 255)
    highlight = (255, 155, 135, 200)

    half = tube_w // 2
    pad  = max(1, round(scale * 2.5))

    # ── tube outline ──
    _rounded_rect(draw,
                  (cx - half - pad, tube_top,
                   cx + half + pad, tube_bottom + pad),
                  half + pad, outline)

    # ── tube interior (empty / dark) ──
    _rounded_rect(draw,
                  (cx - half, tube_top + pad,
                   cx + half, tube_bottom + pad),
                  half, bg_tube)

    # ── mercury column (65 % of tube height filled) ──
    mercury_top = tube_top + round((tube_bottom - tube_top) * 0.27)

    draw.rectangle([cx - half, mercury_top,
                    cx + half, tube_bottom + pad], fill=mercury)

    # round the top of the mercury so it looks natural
    draw.ellipse([cx - half, mercury_top - half,
                  cx + half, mercury_top + half], fill=mercury)

    # ── bulb outline ──
    draw.ellipse([cx - bulb_r - pad, bulb_cy - bulb_r - pad,
                  cx + bulb_r + pad, bulb_cy + bulb_r + pad], fill=outline)

    # ── bulb fill ──
    draw.ellipse([cx - bulb_r, bulb_cy - bulb_r,
                  cx + bulb_r, bulb_cy + bulb_r], fill=mercury)

    # ── bulb specular highlight ──
    hl_r = max(1, round(bulb_r * 0.28))
    hx = cx - round(bulb_r * 0.32)
    hy = bulb_cy - round(bulb_r * 0.32)
    draw.ellipse([hx - hl_r, hy - hl_r, hx + hl_r, hy + hl_r],
                 fill=highlight)

    # ── graduation tick marks ──
    tick_color = (105, 110, 120, 100)
    tw = max(1, round(scale * 1.5))
    n_ticks = 6
    t_y0 = mercury_top + round(half * 1.5)
    t_y1 = tube_bottom - round(half * 0.5)
    for i in range(n_ticks):
        ty = t_y0 + round((t_y1 - t_y0) * i / max(1, n_ticks))
        tlen = round(half * (0.9 if i % 2 == 0 else 0.5))
        draw.line([(cx - half + 1, ty), (cx - half + 1 + tlen, ty)],
                  fill=tick_color, width=tw)


def _draw_probe_lines(draw: ImageDraw.ImageDraw,
                      x0: int, x1: int, y0: int, y1: int,
                      scale: float) -> None:
    """Draw four coloured probe waveform traces in the chart area."""
    chart_w = x1 - x0
    chart_h = y1 - y0
    n_pts   = 64
    lw      = max(2, round(scale * 3.2))

    # (baseline_y_norm, amplitude, frequency, phase_offset)
    wave_params = [
        (0.30, 0.13, 1.7, 0.0),
        (0.54, 0.10, 2.3, 1.1),
        (0.71, 0.09, 1.4, 2.4),
        (0.17, 0.11, 2.6, 0.7),
    ]

    for (base, amp, freq, phase), rgb in zip(wave_params, PROBE_COLORS):
        pts = []
        for j in range(n_pts):
            t   = j / (n_pts - 1)
            # primary wave + subtle harmonic for a "real signal" feel
            yn  = (base
                   + amp * math.sin(freq * 2 * math.pi * t + phase)
                   + 0.025 * math.sin(freq * 5.1 * math.pi * t + phase * 1.6))
            yn  = max(0.02, min(0.97, yn))
            px  = x0 + round(t * chart_w)
            py  = y1 - round(yn * chart_h)
            pts.append((px, py))

        color_rgba = rgb + (255,)
        for k in range(len(pts) - 1):
            draw.line([pts[k], pts[k + 1]], fill=color_rgba, width=lw)


# ── main render function ─────────────────────────────────────────────────────

def make_icon(size: int) -> Image.Image:
    """Render the icon at *size* × *size* pixels (RGBA)."""
    # Render at 2× for sub-pixel quality, then downsample with LANCZOS.
    rs  = size * 2
    sc  = rs / 256.0

    img  = Image.new("RGBA", (rs, rs), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # ── background ──
    bg_r = round(rs * 0.15)
    _rounded_rect(draw, (0, 0, rs - 1, rs - 1), bg_r, (28, 30, 42, 255))

    # ── subtle inner vignette  (optional polish — two semi-transparent layers) ──
    _rounded_rect(draw, (2, 2, rs - 3, rs - 3), bg_r - 2, (34, 36, 52, 200))

    # ── thermometer ──
    cx          = round(rs * 0.235)
    tube_w      = round(rs * 0.110)
    tube_top    = round(rs * 0.065)
    tube_bottom = round(rs * 0.615)
    bulb_r      = round(rs * 0.135)
    bulb_cy     = tube_bottom + bulb_r - round(rs * 0.038)

    _draw_thermometer(draw, cx, tube_top, tube_bottom, tube_w,
                      bulb_cy, bulb_r, sc)

    # ── probe chart ──
    chart_x0 = round(rs * 0.515)
    chart_x1 = round(rs * 0.930)
    chart_y0 = round(rs * 0.095)
    chart_y1 = round(rs * 0.840)

    # faint chart background
    _rounded_rect(draw, (chart_x0 - round(sc * 4), chart_y0 - round(sc * 4),
                         chart_x1 + round(sc * 4), chart_y1 + round(sc * 4)),
                  round(sc * 6), (20, 22, 34, 180))

    _draw_probe_lines(draw, chart_x0, chart_x1, chart_y0, chart_y1, sc)

    # ── downsample ──
    return img.resize((size, size), Image.LANCZOS)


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
