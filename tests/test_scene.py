"""Scene validation, parameter parsing and the built-in copy."""

from __future__ import annotations

import json

import pytest

from statreel.scene import (PARAM_SPECS, auto_scene, defaults, load_scene,
                           param_help, parse_params, resolve_params,
                           validate_scene)
from statreel.sim import PARENTS, SCENES

GOOD = {"title": "t", "scene": "galton", "takeaway": "x", "params": {"rows": 10}}


@pytest.mark.parametrize("kind", SCENES)
def test_auto_scene_is_renderable_copy(kind):
    scene = auto_scene(kind)
    assert validate_scene(scene) == []
    assert scene["scene"] == kind
    assert scene["title"] and scene["takeaway"]
    # The stock copy states what the run converges to, not a claim about it.
    assert "converges to" in scene["source"] or "exact" in scene["source"]


def test_auto_scene_rejects_unknown_kind():
    with pytest.raises(ValueError):
        auto_scene("astrology")


def test_missing_fields_are_all_reported_together():
    errs = validate_scene({})
    joined = " ".join(errs)
    assert "title" in joined and "takeaway" in joined and "scene" in joined


@pytest.mark.parametrize("kind", SCENES)
def test_defaults_are_inside_their_own_bounds(kind):
    d = defaults(kind)
    for key, spec in PARAM_SPECS[kind].items():
        v = d[key]
        if spec["kind"] == "enum":
            assert v in spec["choices"]
        else:
            assert spec["lo"] <= v <= spec["hi"]
    assert validate_scene({"title": "t", "scene": kind, "takeaway": "x",
                           "params": d}) == []


def test_out_of_range_params_name_the_range():
    errs = validate_scene({**GOOD, "params": {"rows": 99}})
    assert any("99" in e and "22" in e for e in errs)


def test_probability_params_are_range_checked():
    errs = validate_scene({**GOOD, "params": {"p": 1.4}})
    assert errs and any("p" in e for e in errs)


def test_buffon_needle_cannot_exceed_the_line_spacing():
    """A needle longer than the spacing can cross twice — the pi formula breaks."""
    errs = validate_scene({"title": "t", "scene": "buffon", "takeaway": "x",
                           "params": {"length": 1.4, "spacing": 1.0}})
    assert errs, "a needle longer than the spacing must be rejected"


def test_enum_param_is_checked():
    errs = validate_scene({"title": "t", "scene": "clt", "takeaway": "x",
                           "params": {"parent": "cauchy"}})
    assert any("cauchy" in e for e in errs)
    for parent in PARENTS:
        assert validate_scene({"title": "t", "scene": "clt", "takeaway": "x",
                               "params": {"parent": parent}}) == []


def test_unknown_param_is_reported():
    errs = validate_scene({**GOOD, "params": {"rowz": 10}})
    assert any("rowz" in e for e in errs)


def test_parse_params_types_and_errors():
    assert parse_params("rows=8,balls=40", "galton") == {"rows": 8, "balls": 40}
    assert parse_params("p=0.25", "galton") == {"p": 0.25}
    assert parse_params(None, "galton") == {}
    for bad in ("rows", "rowz=2", "rows=many"):
        with pytest.raises(ValueError):
            parse_params(bad, "galton")


def test_resolve_params_merges_over_defaults():
    out = resolve_params("galton", {"rows": 9})
    assert out["rows"] == 9 and out["balls"] == defaults("galton")["balls"]


def test_param_help_mentions_every_knob():
    for kind in SCENES:
        h = param_help(kind)
        for key in PARAM_SPECS[kind]:
            assert key in h


def test_load_scene_reports_the_file_name(tmp_path):
    p = tmp_path / "broken.json"
    p.write_text(json.dumps({"scene": "galton"}))
    with pytest.raises(ValueError) as e:
        load_scene(p)
    assert "broken.json" in str(e.value)


def test_every_shipped_example_validates():
    from pathlib import Path
    examples = sorted((Path(__file__).parent.parent / "examples").glob("*.json"))
    assert len(examples) >= 10
    kinds = set()
    for path in examples:
        scene = json.loads(path.read_text())
        assert validate_scene(scene) == [], f"{path.name}: {validate_scene(scene)}"
        kinds.add(scene["scene"])
    assert kinds == set(SCENES), f"examples miss: {set(SCENES) - kinds}"
