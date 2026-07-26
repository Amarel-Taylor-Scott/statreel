"""CLI surface: the no-JSON path, overrides, reproducibility, loud refusals."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from statreel.cli import main
from statreel.sim import SCENES

EXAMPLES = Path(__file__).parent.parent / "examples"


def test_generate_from_kind_needs_no_json(tmp_path, capsys):
    main(["generate", "--kind", "galton", "--seed", "42", "--theme", "lab",
          "--out", str(tmp_path / "out"), "--name", "myreel"])
    out = capsys.readouterr().out
    assert "myreel.html" in out and "seed=42" in out
    assert "window.SPEC" in (tmp_path / "out" / "myreel.html").read_text()


def test_generate_from_file(tmp_path, capsys):
    scene = tmp_path / "s.json"
    scene.write_text(json.dumps({"title": "t", "scene": "buffon", "takeaway": "x"}))
    main(["generate", "--scene", str(scene), "--seed", "3",
          "--out", str(tmp_path / "out"), "--name", "r"])
    assert "r.html" in capsys.readouterr().out


def test_params_override_on_both_paths(tmp_path):
    main(["generate", "--kind", "galton", "--params", "rows=9,balls=60",
          "--seed", "1", "--out", str(tmp_path / "a"), "--name", "r"])
    spec = json.loads((tmp_path / "a" / "r.spec.json").read_text())
    assert spec["sim"]["rows"] == 9 and spec["sim"]["trials"] == 60

    scene = tmp_path / "s.json"
    scene.write_text(json.dumps({"title": "t", "scene": "galton", "takeaway": "x",
                                 "params": {"rows": 12}}))
    main(["generate", "--scene", str(scene), "--params", "rows=7",
          "--seed", "1", "--out", str(tmp_path / "b"), "--name", "r"])
    spec = json.loads((tmp_path / "b" / "r.spec.json").read_text())
    assert spec["sim"]["rows"] == 7


@pytest.mark.parametrize("args", [
    ["--kind", "telepathy"],
    ["--kind", "galton", "--theme", "beige"],
    ["--kind", "galton", "--params", "rows=99"],
    ["--kind", "galton", "--params", "rowz=3"],
    [],                                   # neither --kind nor --scene
])
def test_bad_arguments_exit(tmp_path, args):
    with pytest.raises(SystemExit):
        main(["generate", *args, "--out", str(tmp_path / "out")])


def test_scene_and_kind_are_mutually_exclusive(tmp_path):
    scene = tmp_path / "s.json"
    scene.write_text(json.dumps({"title": "t", "scene": "galton", "takeaway": "x"}))
    with pytest.raises(SystemExit):
        main(["generate", "--scene", str(scene), "--kind", "galton",
              "--out", str(tmp_path / "out")])


def test_demo_renders_every_example(tmp_path, capsys):
    main(["demo", "--seed", "7", "--out", str(tmp_path / "demo")])
    out = capsys.readouterr().out
    n = len(list(EXAMPLES.glob("*.json")))
    assert len(list((tmp_path / "demo").glob("*.html"))) == n >= 10
    assert out.count("✓") == n


def test_all_renders_one_reel_per_simulation(tmp_path, capsys):
    main(["all", "--seed", "5", "--out", str(tmp_path / "all")])
    htmls = sorted(p.name for p in (tmp_path / "all").glob("*.html"))
    assert len(htmls) == len(SCENES)
    for kind in SCENES:
        assert any(h.startswith(kind + "-") for h in htmls), kind


def test_demo_is_seed_reproducible(tmp_path):
    main(["demo", "--seed", "7", "--out", str(tmp_path / "a")])
    main(["demo", "--seed", "7", "--out", str(tmp_path / "b")])
    a = sorted((tmp_path / "a").glob("*.html"))
    b = sorted((tmp_path / "b").glob("*.html"))
    assert [p.name for p in a] == [p.name for p in b]
    for pa, pb in zip(a, b):
        assert pa.read_text() == pb.read_text()


def test_listings_cover_everything(capsys):
    main(["scenes"])
    out = capsys.readouterr().out
    for kind in SCENES:
        assert kind in out
    assert "converges to" in out

    main(["themes"])
    out = capsys.readouterr().out
    for theme in ("lab", "observatory", "phosphor", "neon"):
        assert theme in out

    main(["params", "clt"])
    out = capsys.readouterr().out
    assert "parent" in out and "exponential" in out
