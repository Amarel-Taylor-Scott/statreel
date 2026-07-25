"""Scene model: the input JSON for one statreel, validated thoroughly.

A *scene* is {"title", "scene", "takeaway", "params": {...}} plus optional
"cta", "kicker" and "source". `scene` names the simulation; `params` tunes it
and every key is optional (defaults below).

    galton              rows, balls, p
    monte_carlo_pi      trials, draw
    clt                 parent (exponential|uniform|bimodal), n, trials, bins
    monty_hall          trials
    random_walk         walkers, steps, p, draw
    law_large_numbers   p, trials, draw
    birthday            k_max, groups
    buffon              needles, length, spacing, draw

The ranges are not decoration. Simulations run in Python at generate time and
the resulting table is embedded in the HTML, so `draw`-style caps bound the
file size and trial caps bound generate time. `p`-style params are probabilities
and are range-checked; buffon additionally requires length <= spacing (a needle
longer than the line spacing can cross twice and breaks the pi formula).

Validation returns EVERY problem it finds, with the path to the offending
field, so a bad scene is a one-round-trip fix.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .sim import PARENTS, SCENE_INFO, SCENES

MAX_TITLE = 90


def _i(default, lo, hi, note=""):
    return {"kind": "int", "default": default, "lo": lo, "hi": hi, "note": note}


def _f(default, lo, hi, note=""):
    return {"kind": "float", "default": default, "lo": lo, "hi": hi, "note": note}


def _e(default, choices, note=""):
    return {"kind": "enum", "default": default, "choices": tuple(choices), "note": note}


# Caps chosen so the embedded table stays small (roughly <= 60 KB of JSON) and
# a generate stays under a couple of seconds on a cold CPU.
PARAM_SPECS: dict[str, dict[str, dict]] = {
    "galton": {
        "rows": _i(12, 4, 22, "peg rows; bins = rows + 1"),
        "balls": _i(320, 20, 1200, "one shipped path integer per ball"),
        "p": _f(0.5, 0.05, 0.95, "chance of bouncing right"),
    },
    "monte_carlo_pi": {
        "trials": _i(20000, 200, 200000, "darts thrown"),
        "draw": _i(900, 100, 1500, "darts actually drawn (evenly strided)"),
    },
    "clt": {
        "parent": _e("exponential", PARENTS, "the deliberately non-normal parent"),
        "n": _i(12, 2, 60, "sample size averaged per trial"),
        "trials": _i(2000, 100, 6000, "sample means; one shipped float each"),
        "bins": _i(26, 8, 48, "histogram bins"),
    },
    "monty_hall": {
        "trials": _i(900, 60, 6000, "games played by BOTH strategies"),
    },
    "random_walk": {
        "walkers": _i(240, 10, 600, "walkers stepping simultaneously"),
        "steps": _i(120, 20, 400, "steps each walker takes"),
        "p": _f(0.5, 0.05, 0.95, "chance of stepping +1"),
        "draw": _i(120, 4, 200, "walkers whose track is drawn"),
    },
    "law_large_numbers": {
        "p": _f(0.5, 0.01, 0.99, "the coin's true probability (1/6 = a die face)"),
        "trials": _i(20000, 100, 200000, "flips"),
        "draw": _i(96, 12, 160, "individual flips shown in the strip"),
    },
    "birthday": {
        "k_max": _i(60, 10, 80, "largest group size sampled"),
        "groups": _i(240, 40, 1500, "groups sampled per size k"),
    },
    "buffon": {
        "needles": _i(4000, 200, 200000, "needles dropped"),
        "length": _f(0.8, 0.1, 2.0, "needle length L (must be <= spacing)"),
        "spacing": _f(1.0, 0.2, 2.0, "line spacing t"),
        "draw": _i(420, 60, 800, "needles actually drawn (evenly strided)"),
    },
}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def defaults(kind: str) -> dict:
    return {k: s["default"] for k, s in PARAM_SPECS[kind].items()}


def _param_errors(kind: str, params: dict, errors: list[str]) -> None:
    specs = PARAM_SPECS[kind]
    for key, val in params.items():
        if key not in specs:
            errors.append(f"params.{key} is not a {kind} parameter "
                          f"(have: {', '.join(sorted(specs))})")
            continue
        s = specs[key]
        if s["kind"] == "enum":
            if val not in s["choices"]:
                errors.append(f"params.{key} must be one of {list(s['choices'])} "
                              f"(got {val!r})")
            continue
        if not _num(val):
            errors.append(f"params.{key} must be a finite number (got {val!r})")
            continue
        if s["kind"] == "int" and float(val) != int(val):
            errors.append(f"params.{key} must be a whole number (got {val!r})")
            continue
        if not (s["lo"] <= val <= s["hi"]):
            errors.append(f"params.{key} must be {s['lo']}..{s['hi']} (got {val!r}) "
                          f"— {s['note']}")


def _cross_errors(kind: str, p: dict, errors: list[str]) -> None:
    """Rules that involve more than one parameter."""
    if kind == "buffon":
        if _num(p.get("length")) and _num(p.get("spacing")) and p["length"] > p["spacing"]:
            errors.append(f"params.length ({p['length']}) exceeds params.spacing "
                          f"({p['spacing']}) — Buffon's pi formula needs a needle no "
                          f"longer than the line spacing (it could cross twice)")
    elif kind == "monte_carlo_pi":
        if _num(p.get("draw")) and _num(p.get("trials")) and p["draw"] > p["trials"]:
            errors.append(f"params.draw ({p['draw']}) exceeds params.trials "
                          f"({p['trials']}) — cannot draw more darts than are thrown")
    elif kind == "random_walk":
        if _num(p.get("draw")) and _num(p.get("walkers")) and p["draw"] > p["walkers"]:
            errors.append(f"params.draw ({p['draw']}) exceeds params.walkers "
                          f"({p['walkers']}) — cannot draw more walkers than exist")
    elif kind == "law_large_numbers":
        if _num(p.get("draw")) and _num(p.get("trials")) and p["draw"] > p["trials"]:
            errors.append(f"params.draw ({p['draw']}) exceeds params.trials "
                          f"({p['trials']}) — cannot show more flips than are flipped")
    elif kind == "buffon" or kind == "galton":
        pass


def validate_scene(scene: dict) -> list[str]:
    if not isinstance(scene, dict):
        return ["scene must be a JSON object"]
    errors: list[str] = []
    title = scene.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("scene.title must be a non-empty string")
    elif len(title) > MAX_TITLE:
        errors.append(f"scene.title is {len(title)} chars — {MAX_TITLE} max fits "
                      f"a portrait title card")
    kind = scene.get("scene")
    if kind not in SCENES:
        errors.append(f"scene.scene {kind!r} not one of {list(SCENES)}")
    if not isinstance(scene.get("takeaway"), str) or not scene.get("takeaway", "").strip():
        errors.append("scene.takeaway must be a non-empty string (the outro card line)")
    for f in ("cta", "kicker", "source"):
        if f in scene and not isinstance(scene[f], str):
            errors.append(f"scene.{f} must be a string")
    params = scene.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        errors.append("scene.params must be an object (or omitted for defaults)")
    elif kind in PARAM_SPECS:
        _param_errors(kind, params, errors)
        merged = {**defaults(kind), **{k: v for k, v in params.items()
                                       if k in PARAM_SPECS[kind]}}
        _cross_errors(kind, merged, errors)
    return errors


def resolve_params(kind: str, params: dict | None) -> dict:
    """Defaults + the caller's overrides, coerced to the declared types."""
    out = defaults(kind)
    for k, v in (params or {}).items():
        s = PARAM_SPECS[kind][k]
        out[k] = v if s["kind"] == "enum" else (int(v) if s["kind"] == "int" else float(v))
    return out


def parse_params(text: str | None, kind: str) -> dict:
    """CLI `--params trials=50000,draw=800` → a typed dict."""
    if not text:
        return {}
    specs = PARAM_SPECS[kind]
    out: dict = {}
    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "=" not in chunk:
            raise ValueError(f"--params entry {chunk!r} is not key=value")
        key, _, raw = chunk.partition("=")
        key, raw = key.strip(), raw.strip()
        if key not in specs:
            raise ValueError(f"{key!r} is not a {kind} parameter "
                             f"(have: {', '.join(sorted(specs))})")
        s = specs[key]
        if s["kind"] == "enum":
            out[key] = raw
        else:
            try:
                out[key] = int(raw) if s["kind"] == "int" else float(raw)
            except ValueError:
                raise ValueError(f"--params {key}={raw!r} is not a "
                                 f"{'whole number' if s['kind'] == 'int' else 'number'}")
    return out


def auto_scene(kind: str, params: dict | None = None) -> dict:
    """A ready-to-render scene for `--kind` with no JSON file: stock copy,
    honest takeaway (it states the value the simulation converges to)."""
    if kind not in SCENES:
        raise ValueError(f"unknown scene {kind!r} (have: {', '.join(SCENES)})")
    blurb, truth = SCENE_INFO[kind]
    return {
        "title": AUTO_TITLES[kind],
        "scene": kind,
        "kicker": "simulation",
        "takeaway": AUTO_TAKEAWAYS[kind],
        "cta": "follow for more probability",
        "source": f"live simulation — converges to {truth}",
        "params": dict(params or {}),
    }


AUTO_TITLES = {
    "galton": "Randomness builds the bell curve",
    "monte_carlo_pi": "Finding pi by throwing darts",
    "clt": "Averages go normal no matter the parent",
    "monty_hall": "Switching really does double your odds",
    "random_walk": "A random walk spreads like the square root of time",
    "law_large_numbers": "The law of large numbers, watched live",
    "birthday": "23 people, even odds of a shared birthday",
    "buffon": "Dropping needles to measure pi",
}

AUTO_TAKEAWAYS = {
    "galton": "Independent coin flips stack into a binomial histogram — and the "
              "binomial is the normal curve in disguise.",
    "monte_carlo_pi": "No geometry, just counting: 4 x the fraction of darts inside "
                      "the quarter circle converges on pi.",
    "clt": "Whatever the parent looks like, the distribution of its sample means "
           "goes normal with standard error sigma / sqrt(n).",
    "monty_hall": "Staying wins 1 game in 3. Switching wins 2 in 3. The host's "
                  "knowledge is what makes the difference.",
    "random_walk": "Random walkers do not go nowhere — they spread out like "
                   "sqrt(n), which is why diffusion is slow.",
    "law_large_numbers": "The average converges, but the error only shrinks like "
                         "1 / sqrt(n) — slowly enough to fool anyone in a hurry.",
    "birthday": "It takes only 23 people for a shared birthday to be more likely "
                "than not. Pairs grow quadratically; intuition does not.",
    "buffon": "Drop enough needles across ruled lines and the crossing rate hands "
              "you pi, from nothing but counting.",
}


def load_scene(path: str | Path) -> dict:
    path = Path(path)
    scene = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_scene(scene)
    if errors:
        raise ValueError(f"invalid scene {path.name}:\n  " + "\n  ".join(errors))
    return scene


def param_help(kind: str) -> str:
    specs = PARAM_SPECS[kind]
    bits = []
    for k, s in specs.items():
        rng = (f"{'|'.join(s['choices'])}" if s["kind"] == "enum"
               else f"{s['lo']}..{s['hi']}")
        bits.append(f"{k}={s['default']} [{rng}]")
    return "  ".join(bits)
