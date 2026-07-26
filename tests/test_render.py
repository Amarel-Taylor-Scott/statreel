"""Rendering: self-contained output, no script breakout, nothing left unfilled."""

from __future__ import annotations

import json
import re

import pytest

from statreel.render import build_html, write_reel
from statreel.scene import auto_scene
from statreel.sim import SCENES
from statreel.spec import build_spec
from statreel.themes import THEMES

ALL = [auto_scene(k) for k in SCENES]


def _spec_json_slice(html: str) -> str:
    m = re.search(r"window\.SPEC = (.*?);\n", html, re.S)
    assert m, "spec embed not found"
    return m.group(1)


def test_html_is_selfcontained_except_google_fonts():
    html = build_html(build_spec(ALL[0], seed=42, theme="lab"))
    assert "@@" not in html
    assert "window.SPEC" in html and '"seed":42' in html
    assert "__READY__" in html and "__tick" in html and "__DURATION__" in html
    urls = re.findall(r'https?://[^\s"\'<>)]+', html)
    assert urls, "expected the Google Fonts link"
    for u in urls:
        assert u.startswith("https://fonts.googleapis.com"), f"unexpected external ref: {u}"


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
@pytest.mark.parametrize("theme", list(THEMES))
def test_every_theme_and_scene_renders(scene, theme):
    html = build_html(build_spec(scene, seed=9, theme=theme))
    assert "@@" not in html and "window.SPEC" in html


def test_no_raw_angle_bracket_in_embedded_spec_json():
    evil = {**ALL[0], "title": "</script><script>alert(1)</script>",
            "takeaway": "a < b && b > c", "cta": "<img src=x onerror=alert(2)>"}
    html = build_html(build_spec(evil, seed=1, theme="neon"))
    embedded = _spec_json_slice(html)
    assert "<" not in embedded and "\\u003c" in embedded
    spec = json.loads(embedded)
    assert spec["title"] == evil["title"] and spec["cta"] == evil["cta"]
    assert html.count("<script") == html.count("</script>")
    assert "</script><script>alert(1)" not in html


def test_title_is_escaped_in_the_dom_chrome():
    evil = {**ALL[0], "title": 'Dice & "chance" <b>fast</b>'}
    html = build_html(build_spec(evil, seed=1, theme="lab"))
    head = html[: html.index("window.SPEC")]
    assert "<b>fast</b>" not in head and "&lt;b&gt;fast&lt;/b&gt;" in head


def test_engine_and_template_are_inlined():
    html = build_html(build_spec(ALL[0], seed=1, theme="lab"))
    assert "progressAt" in html and "drawReadout" in html
    assert html.count('<canvas id="stage"') == 1


def test_spec_json_is_the_compact_form():
    """The simulation table is big; pretty-printing it would double every file."""
    embedded = _spec_json_slice(build_html(build_spec(ALL[0], seed=1, theme="lab")))
    assert '": "' not in embedded


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
def test_write_reel_outputs_html_and_spec(scene, tmp_path):
    spec = build_spec(scene, seed=7, theme="observatory")
    out = write_reel(spec, tmp_path, "myreel")
    html = (tmp_path / "myreel.html").read_text()
    saved = json.loads((tmp_path / "myreel.spec.json").read_text())
    assert out["html"].endswith("myreel.html")
    assert "window.SPEC" in html
    assert saved["theme"] == "observatory" and saved["scene"] == scene["scene"]


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
def test_page_stays_a_sane_size(scene):
    """Every reel embeds its whole simulation; a runaway table would kill it."""
    html = build_html(build_spec(scene, seed=2, theme="lab"))
    assert len(html) < 900_000, f"{scene['scene']} page is {len(html)} bytes"
