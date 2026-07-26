"""Legibility floors. A seed may never produce a reel you cannot read.

The role colours carry meaning here (green = a hit / the true value, red = a
miss, amber = the live sample), so they get a floor too — a washed-out "hit"
green is a broken reel even if the text is fine.
"""

from __future__ import annotations

import pytest

from statreel.palette import (ROLE_KEYS, build_palette, contrast, ensure_contrast,
                              hex_to_rgb, hsl_hex, luminance, mix)
from statreel.prng import Rng
from statreel.spec import build_spec
from statreel.scene import auto_scene
from statreel.themes import THEMES

SEEDS = range(200)

# Slightly under the generator's targets: rounding to 8-bit hex costs a hair.
INK_FLOOR, DIM_FLOOR, ACCENT_FLOOR, ROLE_FLOOR = 6.5, 3.4, 2.6, 2.6


@pytest.mark.parametrize("theme", list(THEMES))
def test_contrast_floors_hold_for_every_seed(theme):
    opts = THEMES[theme]["palette"]
    for seed in SEEDS:
        p = build_palette(opts, Rng(seed))
        bg = p["bg"]
        assert contrast(p["ink"], bg) >= INK_FLOOR, (theme, seed, "ink")
        assert contrast(p["dim"], mix(bg, p["bg2"], 0.5)) >= DIM_FLOOR, (theme, seed, "dim")
        for k in ("accent", "accent2"):
            assert contrast(p[k], bg) >= ACCENT_FLOOR, (theme, seed, k)
        for k in ("good", "hot", "active", "cool", "deep", "idle"):
            assert contrast(p["roles"][k], bg) >= ROLE_FLOOR, (theme, seed, k)
        for i, c in enumerate(p["series"]):
            assert contrast(c, bg) >= ROLE_FLOOR, (theme, seed, f"series{i}")


@pytest.mark.parametrize("theme", list(THEMES))
def test_every_role_key_is_present(theme):
    p = build_palette(THEMES[theme]["palette"], Rng(3))
    for k in ROLE_KEYS:
        assert k in p["roles"], k
        assert p["roles"][k].startswith("#") and len(p["roles"][k]) == 7


@pytest.mark.parametrize("theme", list(THEMES))
def test_semantic_hues_stay_in_their_bands(theme):
    """Sorted is green, a swap is red, the cursor is amber — at every seed."""
    for seed in (0, 17, 123, 999):
        roles = build_palette(THEMES[theme]["palette"], Rng(seed))["roles"]
        r, g, b = hex_to_rgb(roles["good"])
        assert g > r and g > b, (theme, seed, "good is not green")
        r, g, b = hex_to_rgb(roles["hot"])
        assert r > g and r > b, (theme, seed, "hot is not red")
        r, g, b = hex_to_rgb(roles["active"])
        assert r >= g > b, (theme, seed, "active is not amber")


def test_roles_are_distinguishable_from_each_other():
    """Two roles that render the same colour make the animation ambiguous."""
    for theme in THEMES:
        for seed in (1, 42, 777):
            roles = build_palette(THEMES[theme]["palette"], Rng(seed))["roles"]
            for a, b in (("good", "hot"), ("good", "active"), ("hot", "active"),
                         ("good", "idle"), ("cool", "good")):
                la, lb = luminance(roles[a]), luminance(roles[b])
                ra, rb = hex_to_rgb(roles[a]), hex_to_rgb(roles[b])
                dist = sum(abs(x - y) for x, y in zip(ra, rb))
                assert dist > 60 or abs(la - lb) > 0.12, (theme, seed, a, b)


@pytest.mark.parametrize("theme", list(THEMES))
def test_dim_is_dimmer_than_ink(theme):
    """Secondary text has to READ as secondary, or the counter strip turns into
    a wall of equally loud numbers."""
    for seed in SEEDS:
        p = build_palette(THEMES[theme]["palette"], Rng(seed))
        assert p["dim"] != p["ink"], (theme, seed)
        assert contrast(p["dim"], p["bg"]) < contrast(p["ink"], p["bg"]), (theme, seed)


def test_ensure_contrast_walks_away_from_the_background():
    dark = ensure_contrast((200, 0.9, 0.10), "#05060a", 7.0)
    light = ensure_contrast((200, 0.9, 0.90), "#f5f2ea", 7.0)
    assert contrast(dark, "#05060a") >= 7.0
    assert contrast(light, "#f5f2ea") >= 7.0


def test_contrast_is_symmetric_and_bounded():
    assert abs(contrast("#000000", "#ffffff") - 21.0) < 0.01
    assert abs(contrast("#ffffff", "#000000") - 21.0) < 0.01
    assert abs(contrast("#123456", "#123456") - 1.0) < 1e-9


def test_hsl_hex_roundtrips_into_range():
    for h in range(0, 360, 37):
        for l in (0.05, 0.5, 0.95):
            hx = hsl_hex(h, 0.7, l)
            assert len(hx) == 7
            assert all(0 <= c <= 255 for c in hex_to_rgb(hx))


def test_spec_palettes_go_through_the_same_floors():
    scene = auto_scene("galton")
    for theme in THEMES:
        p = build_spec(scene, seed=31, theme=theme)["palette"]
        assert contrast(p["ink"], p["bg"]) >= INK_FLOOR
        assert contrast(p["roles"]["good"], p["bg"]) >= ROLE_FLOOR
