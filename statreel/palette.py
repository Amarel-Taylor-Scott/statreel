"""Seeded palette recipes with a hard legibility guarantee.

Every recipe returns {bg, bg2, ink, dim, accent, accent2, roles, series, mode}
as hex strings. `ink` vs `bg` is pushed to >= 7:1 WCAG contrast, `dim` to >= 4:1,
and every *role* colour (the semantic fills — a hit, a miss, the live sample,
the histogram, the theory curve) to >= 3:1, so the simulation stays readable no
matter what the seed rolled. Same `_finish` / `ensure_contrast` pattern as the
sibling repos slidesmith / datareel / algoreel.

Role colours are hue-anchored on purpose: a hit (inside the circle, a crossing,
a collision, a win) is always green, a miss is always red, the live sample is
always amber. A viewer should be able to read the state without a legend.
"""

from __future__ import annotations

from .prng import Rng

SERIES_N = 6  # a scene can plot several series (stay/switch, parent/means, ...)

# Semantic hue bands (degrees). Seeds move within a band, never across one.
ROLE_HUES = {
    "good": (96, 152),    # a hit: inside the circle · a crossing · a win
    "hot": (346, 378),    # a miss: outside · no crossing · a loss
    "active": (30, 48),   # the live sample · the moving cursor
}


# ---------------------------------------------------------------- color math

def hsl_to_rgb(h: float, s: float, l: float) -> tuple[int, int, int]:
    h = (h % 360.0) / 360.0
    if s <= 0:
        v = round(l * 255)
        return (v, v, v)

    def hue(p, q, t):
        t = t % 1.0
        if t < 1 / 6:
            return p + (q - p) * 6 * t
        if t < 1 / 2:
            return q
        if t < 2 / 3:
            return p + (q - p) * (2 / 3 - t) * 6
        return p

    q = l * (1 + s) if l < 0.5 else l + s - l * s
    p = 2 * l - q
    return tuple(round(255 * hue(p, q, h + off)) for off in (1 / 3, 0, -1 / 3))


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, c)) for c in rgb))


def hex_to_rgb(hx: str) -> tuple[int, int, int]:
    hx = hx.lstrip("#")
    return tuple(int(hx[i: i + 2], 16) for i in (0, 2, 4))


def hsl_hex(h: float, s: float, l: float) -> str:
    return rgb_to_hex(hsl_to_rgb(h, s, l))


def luminance(hx: str) -> float:
    def chan(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (chan(c) for c in hex_to_rgb(hx))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(a: str, b: str, t: float) -> str:
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex(tuple(round(ra[i] + (rb[i] - ra[i]) * t) for i in range(3)))


def ensure_contrast(fg_hsl: tuple[float, float, float], bg_hex: str, target: float) -> str:
    """Walk the foreground's lightness away from the background until it reads."""
    h, s, l = fg_hsl
    bg_is_dark = luminance(bg_hex) < 0.5
    for _ in range(40):
        fg = hsl_hex(h, s, l)
        if contrast(fg, bg_hex) >= target:
            return fg
        l = min(0.99, l + 0.025) if bg_is_dark else max(0.01, l - 0.025)
        s = max(0.0, s - 0.01)
    return "#ffffff" if bg_is_dark else "#000000"


def _push(hex_col: str, bg: str, target: float) -> str:
    """Lift an existing hex colour until it clears `target` against bg."""
    if contrast(hex_col, bg) >= target:
        return hex_col
    toward = "#ffffff" if luminance(bg) < 0.5 else "#000000"
    for i in range(1, 41):
        c = mix(hex_col, toward, i / 40)
        if contrast(c, bg) >= target:
            return c
    return toward


# ---------------------------------------------------------------- roles

ROLE_FLOOR = 3.0


def _roles(rng: Rng, bg: str, accent: str, accent2: str, ink: str, mode: str) -> dict:
    dark = mode == "dark"
    sl = (lambda: (rng.uniform(0.62, 0.88), rng.uniform(0.52, 0.66))) if dark \
        else (lambda: (rng.uniform(0.58, 0.85), rng.uniform(0.30, 0.42)))

    out = {}
    for name, (h0, h1) in ROLE_HUES.items():
        s, l = sl()
        out[name] = ensure_contrast((rng.uniform(h0, h1), s, l), bg, ROLE_FLOOR)
    # Structural roles derive from the theme accents so they stay on-family.
    out["cool"] = _push(accent, bg, ROLE_FLOOR)          # histogram bars · bands
    out["deep"] = _push(mix(accent2, bg, 0.55 if dark else 0.45), bg, ROLE_FLOOR)  # secondary series
    out["idle"] = _push(mix(ink, bg, 0.62), bg, ROLE_FLOOR)   # not-yet-drawn sample
    out["wall"] = mix(bg, ink, 0.20 if dark else 0.26)        # panel fills — deliberately quiet
    out["grid"] = mix(bg, ink, 0.10)                          # axis hairlines
    return out


def _series_colors(rng: Rng, bg: str, mode: str) -> list[str]:
    """Per-track colours for compare mode: golden-angle hues, all >= 3:1."""
    h0 = rng.uniform(0, 360)
    out = []
    for i in range(SERIES_N):
        h = h0 + i * 137.508
        if mode == "dark":
            s, l = rng.uniform(0.58, 0.88), rng.uniform(0.55, 0.68)
        else:
            s, l = rng.uniform(0.52, 0.82), rng.uniform(0.30, 0.44)
        out.append(ensure_contrast((h, s, l), bg, ROLE_FLOOR))
    return out


def _finish(bg, bg2, ink_hsl, accent_hsl, accent2_hsl, mode, rng: Rng):
    ink = ensure_contrast(ink_hsl, bg, 7.0)
    # `dim` must actually be dimmer: starting it at ink's lightness let
    # ensure_contrast return the very same hex, collapsing label-vs-value.
    dim_l = ink_hsl[2] * 0.72 if mode == "dark" else min(0.62, ink_hsl[2] + 0.30)
    dim = ensure_contrast((ink_hsl[0], ink_hsl[1] * 0.8, dim_l), mix(bg, bg2, 0.5), 4.0)
    accent = ensure_contrast(accent_hsl, bg, 3.0)
    accent2 = ensure_contrast(accent2_hsl, bg, 3.0)
    return {"bg": bg, "bg2": bg2, "ink": ink, "dim": dim,
            "accent": accent, "accent2": accent2,
            "roles": _roles(rng.sub("roles"), bg, accent, accent2, ink, mode),
            "series": _series_colors(rng.sub("series"), bg, mode),
            "mode": mode}


# ---------------------------------------------------------------- recipes

def phosphor_dark(rng: Rng, opts: dict) -> dict:
    """Terminal black with a phosphor glow (terminal)."""
    h = rng.uniform(*opts.get("bg_hue", (150, 210)))
    bg = hsl_hex(h, rng.uniform(0.18, 0.40), rng.uniform(0.035, 0.065))
    bg2 = hsl_hex(h + rng.uniform(-20, 20), rng.uniform(0.30, 0.55), rng.uniform(0.07, 0.11))
    a_h = rng.choice([rng.uniform(130, 165), rng.uniform(170, 195), rng.uniform(40, 55)])
    return _finish(
        bg, bg2,
        (h, 0.14, 0.92),
        (a_h, rng.uniform(0.80, 1.0), rng.uniform(0.55, 0.66)),
        (a_h + rng.uniform(150, 200), rng.uniform(0.70, 0.95), rng.uniform(0.56, 0.68)),
        "dark", rng,
    )


def blueprint_dark(rng: Rng, opts: dict) -> dict:
    """Drafting-table indigo with cyan ink (blueprint)."""
    h = rng.uniform(*opts.get("bg_hue", (206, 240)))
    bg = hsl_hex(h, rng.uniform(0.42, 0.62), rng.uniform(0.07, 0.12))
    bg2 = hsl_hex(h + rng.uniform(-16, 16), rng.uniform(0.48, 0.68), rng.uniform(0.12, 0.18))
    a_h = h + rng.uniform(-40, -14)
    return _finish(
        bg, bg2,
        (h, 0.22, 0.93),
        (a_h, rng.uniform(0.70, 0.95), rng.uniform(0.58, 0.70)),
        (a_h + rng.uniform(120, 170), rng.uniform(0.62, 0.88), rng.uniform(0.58, 0.70)),
        "dark", rng,
    )


def chalk_light(rng: Rng, opts: dict) -> dict:
    """Warm lecture-hall paper, dark graphite ink (chalk)."""
    h = rng.uniform(*opts.get("bg_hue", (32, 54)))
    bg = hsl_hex(h, rng.uniform(0.18, 0.36), rng.uniform(0.91, 0.95))
    bg2 = hsl_hex(h + rng.uniform(-12, 12), rng.uniform(0.18, 0.34), rng.uniform(0.85, 0.90))
    a_h = rng.choice([rng.uniform(202, 236), rng.uniform(258, 288), rng.uniform(2, 18)])
    return _finish(
        bg, bg2,
        (h, 0.24, 0.13),
        (a_h, rng.uniform(0.52, 0.78), rng.uniform(0.32, 0.42)),
        (a_h + rng.uniform(140, 190), rng.uniform(0.45, 0.70), rng.uniform(0.30, 0.40)),
        "light", rng,
    )


def synth_dark(rng: Rng, opts: dict) -> dict:
    """Retro-arcade violet with a magenta/cyan pair (synth)."""
    h = rng.uniform(*opts.get("bg_hue", (262, 296)))
    bg = hsl_hex(h, rng.uniform(0.42, 0.66), rng.uniform(0.06, 0.10))
    bg2 = hsl_hex(h + rng.uniform(-28, 12), rng.uniform(0.52, 0.74), rng.uniform(0.11, 0.17))
    a_h = rng.choice([rng.uniform(300, 330), rng.uniform(176, 196)])
    return _finish(
        bg, bg2,
        (h, 0.20, 0.94),
        (a_h, rng.uniform(0.82, 1.0), rng.uniform(0.58, 0.68)),
        (a_h + rng.uniform(130, 180), rng.uniform(0.75, 0.95), rng.uniform(0.58, 0.70)),
        "dark", rng,
    )


RECIPES = {
    "phosphor_dark": phosphor_dark,
    "blueprint_dark": blueprint_dark,
    "chalk_light": chalk_light,
    "synth_dark": synth_dark,
}

ROLE_KEYS = ("good", "hot", "active", "cool", "deep", "idle", "wall", "grid")


def build_palette(palette_opts: dict, rng: Rng) -> dict:
    recipe = RECIPES[palette_opts["recipe"]]
    return recipe(rng, palette_opts)
