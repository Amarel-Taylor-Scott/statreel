"""Scene + seed + theme → the full deterministic spec the JS engine draws.

The simulation has already happened by the time this returns: `sim.run` executed
it in Python and produced the table (sampled paths, running estimates,
histograms, the analytic truth). The spec bundles that with the palette, fonts,
timeline and music plan. Same spec → same video, frame for frame.

Time mapping. Every scene animates by revealing the first `n` trials, and the
engine gets `n` from one scalar plus one flag:

    linear   n = floor(u * trials)
    log      n = floor(trials ** u)          u = (t - intro) / run_dur

The log schedule exists because convergence scenes are unwatchable on a linear
clock: a Monte Carlo run of 200 000 darts does all of its visible convergence in
the first 1 %, and the remaining 99 % is a still frame. Those scenes ship their
running estimate on a log-spaced grid for exactly the same reason.
"""

from __future__ import annotations

import math
import os

from . import __version__
from .palette import build_palette
from .prng import Rng
from .scene import resolve_params, validate_scene
from .sim import SCENE_INFO, run as run_sim
from .themes import THEMES

DUR_MIN, DUR_MAX = 20.0, 50.0

# How long the simulation itself plays, per scene. Long enough to read the
# shape, short enough for a feed.
RUN_DUR = {
    "galton": 17.0,
    "monte_carlo_pi": 16.0,
    "clt": 16.0,
    "monty_hall": 15.0,
    "random_walk": 15.0,
    "law_large_numbers": 15.0,
    "birthday": 15.0,
    "buffon": 16.0,
}

# Scenes whose interesting behaviour is spread over orders of magnitude.
LOG_TIME = {"monte_carlo_pi", "law_large_numbers", "buffon"}

SCENE_KICKER = {
    "galton": "BINOMIAL → NORMAL",
    "monte_carlo_pi": "MONTE CARLO",
    "clt": "CENTRAL LIMIT",
    "monty_hall": "CONDITIONAL PROBABILITY",
    "random_walk": "DIFFUSION",
    "law_large_numbers": "LAW OF LARGE NUMBERS",
    "birthday": "THE BIRTHDAY PROBLEM",
    "buffon": "GEOMETRIC PROBABILITY",
}

MUSIC_MOODS = {
    #            tempo               mode intervals                          density
    "ambient":   {"tempo": (64, 76),  "modes": [[0, 3, 5, 7, 10], [0, 2, 3, 5, 7, 9, 10]], "density": (0.25, 0.45)},
    "warm":      {"tempo": (72, 84),  "modes": [[0, 2, 4, 7, 9]],                          "density": (0.35, 0.55)},
    "soft":      {"tempo": (64, 76),  "modes": [[0, 2, 4, 7, 9], [0, 2, 4, 7, 11]],        "density": (0.25, 0.40)},
    "darksynth": {"tempo": (84, 98),  "modes": [[0, 2, 3, 5, 7, 8, 10]],                   "density": (0.45, 0.65)},
    "playful":   {"tempo": (90, 104), "modes": [[0, 2, 4, 7, 9]],                          "density": (0.50, 0.70)},
    "spacey":    {"tempo": (58, 70),  "modes": [[0, 2, 5, 7, 10]],                         "density": (0.15, 0.35)},
    "techy":     {"tempo": (80, 94),  "modes": [[0, 3, 5, 7, 10]],                         "density": (0.40, 0.60)},
}


def new_seed() -> int:
    return int.from_bytes(os.urandom(4), "big")


def _fmt(v: float, dec: int) -> str:
    return f"{v:,.{dec}f}"


# ---------------------------------------------------------------- statistics

def build_stats(sim: dict) -> dict:
    """The outro rows. Every number here came out of the run that just played —
    the estimate, the value it was converging to, and the gap between them.
    """
    truth = sim["truth"]
    final = sim["final"]
    dec = int(truth.get("dec", 4))
    est, err = float(final["estimate"]), float(final["error"])
    rel = (err / abs(truth["value"])) if truth["value"] else 0.0
    rows = [
        {"label": "estimate", "value": _fmt(est, dec), "ci": 0},
        {"label": truth["label"], "value": _fmt(float(truth["value"]), dec), "ci": 1},
        {"label": "absolute error", "value": _fmt(err, max(dec, 4)), "ci": 2},
    ]
    note = (f"{_fmt(sim['trials'], 0)} {sim['trial_word']} landed "
            f"{_fmt(err, max(dec, 4))} from {truth['label']}"
            + (f" — {rel * 100:.2f}% off" if rel else ""))
    return {"rows": rows, "note": note, "dec": dec}


# ---------------------------------------------------------------- timing

def plan_timing(kind: str, rng: Rng) -> dict:
    return {
        "intro": round(rng.uniform(0.8, 1.1), 3),
        "run_dur": RUN_DUR[kind],
        "settle": round(rng.uniform(1.8, 2.4), 3),
    }


def _clamp_timing(plan: dict, title_dur: float, outro_dur: float) -> dict:
    total = title_dur + outro_dur + plan["intro"] + plan["run_dur"] + plan["settle"]
    if total < DUR_MIN:
        plan["run_dur"] = round(plan["run_dur"] + (DUR_MIN - total), 3)
    elif total > DUR_MAX:
        over = total - DUR_MAX
        shave = min(over, max(0.0, plan["settle"] - 1.2))
        plan["settle"] = round(plan["settle"] - shave, 3)
        over -= shave
        if over > 0:
            plan["run_dur"] = round(max(6.0, plan["run_dur"] - over), 3)
    plan["viz_dur"] = round(plan["intro"] + plan["run_dur"] + plan["settle"], 3)
    return plan


# ---------------------------------------------------------------- theme parts

def _music_params(theme: dict, rng: Rng) -> dict:
    mood = rng.choice(theme["music_moods"])
    m = MUSIC_MOODS[mood]
    return {
        "mood": mood,
        "root": rng.rand_int(43, 55),
        "mode": rng.choice(m["modes"]),
        "tempo": rng.rand_int(*m["tempo"]),
        "density": round(rng.uniform(*m["density"]), 3),
        "seed": rng.rand_int(1, 2**31 - 1),
        "enabled": True,
    }


def _bg_params(theme: dict, rng: Rng) -> dict:
    src = theme["bg"]
    out = {"style": src["style"], "vignette": src.get("vignette", 0.3)}
    for key, val in src.items():
        if key in ("style", "vignette"):
            continue
        if isinstance(val, tuple):
            if all(isinstance(v, int) for v in val):
                out[key] = rng.rand_int(val[0], val[1])
            else:
                out[key] = round(rng.uniform(*val), 4)
        else:
            out[key] = val
    return out


# ---------------------------------------------------------------- build

def build_spec(scene: dict, seed: int | None = None, theme: str | None = None,
               music: bool = True) -> dict:
    errors = validate_scene(scene)
    if errors:
        raise ValueError("invalid scene:\n  " + "\n  ".join(errors))

    seed = new_seed() if seed is None else int(seed) & 0xFFFFFFFF
    rng = Rng(seed)

    theme_name = theme or rng.sub("theme").choice(list(THEMES))
    if theme_name not in THEMES:
        raise ValueError(f"unknown theme {theme_name!r} (have: {', '.join(THEMES)})")
    th = THEMES[theme_name]

    kind = scene["scene"]
    params = resolve_params(kind, scene.get("params"))
    sim = run_sim(kind, params, rng.sub("sim"))

    r_time = rng.sub("timing")
    title_dur = round(2.8 + r_time.uniform(0.0, 0.4), 3)
    outro_dur = round(3.9 + r_time.uniform(0.0, 0.5), 3)
    plan = _clamp_timing(plan_timing(kind, r_time.sub("plan")), title_dur, outro_dur)
    duration = round(title_dur + plan["viz_dur"] + outro_dur, 3)

    return {
        "statreel": __version__,
        "seed": seed,
        "theme": theme_name,
        "scene": kind,
        "title": scene["title"],
        "takeaway": scene["takeaway"],
        "cta": scene.get("cta", "") or "",
        "kicker": (scene.get("kicker") or SCENE_KICKER[kind]),
        "source": scene.get("source", "") or "",
        "blurb": SCENE_INFO[kind][0],
        "converges_to": SCENE_INFO[kind][1],
        "palette": build_palette(th["palette"], rng.sub("palette")),
        "fonts": {**rng.sub("fonts").choice(th["fonts"]), "title_case": th["title_case"]},
        "bg": _bg_params(th, rng.sub("bg")),
        "music": _music_params(th, rng.sub("music")) if music else {"enabled": False},
        "timeline": {"title_dur": title_dur, "viz_dur": plan["viz_dur"],
                     "outro_dur": outro_dur},
        "timing": {"intro": plan["intro"], "run_dur": plan["run_dur"],
                   "settle": plan["settle"],
                   "mapping": "log" if kind in LOG_TIME else "linear"},
        "sim": sim,
        "stats": build_stats(sim),
        "duration": duration,
    }


# floor() of a product that lands on an exact integer is one ulp away from
# disagreeing between Python and JS, so both sides floor with the same nudge.
FLOOR_EPS = 1e-9


def trials_at(spec: dict, u: float) -> int:
    """Python mirror of the engine's time→trials mapping (tests pin the two)."""
    trials = int(spec["sim"]["trials"])
    u = max(0.0, min(1.0, float(u)))
    nf = (trials ** u if u > 0 else 0.0) if spec["timing"]["mapping"] == "log" \
        else u * trials
    return max(0, min(trials, int(math.floor(nf + FLOOR_EPS))))


def spec_summary(spec: dict) -> str:
    sim = spec["sim"]
    return (f"scene={spec['scene']} theme={spec['theme']} seed={spec['seed']} "
            f"{sim['trials']:,} {sim['trial_word']} "
            f"est={sim['final']['estimate']} vs {sim['truth']['label']}="
            f"{sim['truth']['value']} (err {sim['final']['error']}) "
            f"duration={spec['duration']:.1f}s")
