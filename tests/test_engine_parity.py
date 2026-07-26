"""The engine's time→trials mapping must equal the Python one.

`spec.trials_at` and `engine.js :: progressAt` are one function written twice:
Python's version is what the tests and the docs reason about, the JS version is
what actually drives every frame. This extracts the JS and runs it under node
against the Python reference for every scene and both mappings.

`curveAt` gets the same treatment — it is how the running estimate on screen is
read out of a sparse, log-spaced grid, so an off-by-one there would print a
number the simulation never produced.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from statreel.scene import auto_scene
from statreel.sim import SCENES
from statreel.spec import build_spec, trials_at

ENGINE = Path(__file__).parent.parent / "statreel" / "engine.js"

DRIVER = r"""
const input = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const clamp = (v, a = 0, b = 1) => v < a ? a : v > b ? b : v;
const lerp = (a, b, t) => a + (b - a) * t;
const out = { trials: [], curve: [] };
for (const job of input.progress) {
  const TRIALS = job.trials, TM = job.timing;
  const u = clamp((job.tv - TM.intro) / TM.run_dur);
  const nf = TM.mapping === 'log' ? (u <= 0 ? 0 : Math.pow(TRIALS, u)) : u * TRIALS;
  out.trials.push(Math.max(0, Math.min(TRIALS, Math.floor(nf + 1e-9))));
}
for (const job of input.curve) out.curve.push(curveAt(job.xs, job.ys, job.n));
console.log(JSON.stringify(out));
"""


def _extract(name: str) -> str:
    src = ENGINE.read_text(encoding="utf-8")
    start = src.index(f"function {name}(")
    depth, i = 0, start
    while True:
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
        i += 1


def _py_curve_at(xs, ys, n):
    """Reference for the engine's sparse-grid read-out."""
    if not xs:
        return 0.0
    if n <= xs[0]:
        return ys[0]
    lo = 0
    for i, x in enumerate(xs):
        if x <= n:
            lo = i
    if lo >= len(xs) - 1:
        return ys[-1]
    t = (n - xs[lo]) / (xs[lo + 1] - xs[lo])
    return ys[lo] + (ys[lo + 1] - ys[lo]) * t


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_time_mapping_matches_python(tmp_path):
    progress, expect = [], []
    curve, curve_expect = [], []
    for kind in SCENES:
        spec = build_spec(auto_scene(kind), seed=31, theme="lab")
        tm, trials = spec["timing"], spec["sim"]["trials"]
        for i in range(41):
            u = i / 40
            tv = tm["intro"] + u * tm["run_dur"]
            progress.append({"trials": trials, "timing": tm, "tv": tv})
            expect.append(trials_at(spec, u))
        # before the intro and past the end, both must clamp the same way
        for tv in (-2.0, 0.0, tm["intro"] * 0.5, tm["intro"] + tm["run_dur"] + 9):
            u = (tv - tm["intro"]) / tm["run_dur"]
            progress.append({"trials": trials, "timing": tm, "tv": tv})
            expect.append(trials_at(spec, u))
        sim = spec["sim"]
        if "curve_n" in sim:
            ys = sim.get("curve_est") or sim.get("curve_prop")
            for n in (0, 1, 7, trials // 3, trials // 2, trials - 1, trials, trials * 3):
                curve.append({"xs": sim["curve_n"], "ys": ys, "n": n})
                curve_expect.append(_py_curve_at(sim["curve_n"], ys, n))

    payload = tmp_path / "jobs.json"
    payload.write_text(json.dumps({"progress": progress, "curve": curve}))
    script = tmp_path / "run.js"
    script.write_text(_extract("curveAt") + DRIVER)
    proc = subprocess.run(["node", str(script), str(payload)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert got["trials"] == expect
    assert len(got["curve"]) == len(curve_expect)
    for a, b in zip(got["curve"], curve_expect):
        assert abs(a - b) < 1e-9


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_engine_parses_under_node():
    proc = subprocess.run(["node", "--check", str(ENGINE)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_every_scene_has_a_renderer():
    src = ENGINE.read_text(encoding="utf-8")
    table = src[src.index("const SCENE_DRAW = {"):]
    table = table[:table.index("}")]
    for kind in SCENES:
        assert kind in table, f"engine.js has no renderer for {kind}"


def test_spec_ships_what_each_renderer_reads():
    """Guards against a sim field being renamed out from under the engine."""
    needs = {
        "galton": ("rows", "bins", "paths", "counts", "theory", "peak"),
        "monte_carlo_pi": ("points", "n_drawn", "curve_n", "curve_est"),
        "clt": ("means", "counts", "normal", "bins", "lo", "binw", "peak",
                "parent_pdf", "parent_label", "n"),
        "monty_hall": ("stay_cum", "demo"),
        "random_walk": ("marks", "tracks", "rms", "span", "drift", "sd_coef",
                        "hist", "hist_normal", "hist_peak", "steps"),
        "law_large_numbers": ("flips", "curve_n", "curve_prop", "p"),
        "birthday": ("emp", "exact", "show", "k_max", "mark_k", "mark_p"),
        "buffon": ("shown", "needles_drawn", "curve_n", "curve_est", "span",
                   "spacing", "length", "bands"),
    }
    for kind, keys in needs.items():
        sim = build_spec(auto_scene(kind), seed=4, theme="lab")["sim"]
        for key in keys:
            assert key in sim, f"{kind} spec is missing {key}"
