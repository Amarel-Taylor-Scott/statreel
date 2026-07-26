"""The simulations — run in PYTHON at generate time, shipped as tables.

Why: a simulation is *sequential* (trial i+1 depends on the RNG state after
trial i), which collides head-on with this family's house rule that all motion
is a pure function of `t`. Accumulating state in JS would make seeks wrong and
`?fixedstep=1` non-deterministic.

So every scene here runs to completion in Python against the spec's seeded
mulberry32 stream (bit-identical to the engine's, see `prng.py`) and emits a
small, rounded table — an ordered event list, a sampled state table, or a
downsampled running-estimate curve. The JS engine renders frame `t` by
*indexing and interpolating that table*: no RNG calls, no accumulation, exact
seeks, deterministic frame-stepping.

Table budget (this is why the caps in `scene.py` exist):
  * floats are rounded to 4 decimals before shipping;
  * only what the renderer needs is stored — never the raw trial stream;
  * scenes with huge trial counts (100k Monte Carlo darts) ship a
    LOG-SPACED running-estimate curve plus a bounded, evenly-strided sample of
    individually drawn points, so the HTML stays ~100 KB no matter the N.

Every function is stdlib-only and takes an `Rng`; none of them touch numpy.
The statistics are the point of this repo — `tests/test_sim.py` checks each
scene against its analytic truth, not just against itself.
"""

from __future__ import annotations

import math

from .prng import Rng

SCENES = ("galton", "monte_carlo_pi", "clt", "monty_hall", "random_walk",
          "law_large_numbers", "birthday", "buffon")

# One-line descriptions + what each scene converges to (CLI `scenes`).
SCENE_INFO = {
    "galton": ("balls bounce through pegs into bins; the binomial histogram grows "
               "into the normal curve", "mean bin = rows x p"),
    "monte_carlo_pi": ("darts land in the unit square; the fraction inside the quarter "
                       "circle estimates pi", "pi = 3.14159"),
    "clt": ("means of samples from a deliberately non-normal parent pile up into a "
            "normal curve", "standard error = sigma / sqrt(n)"),
    "monty_hall": ("stay vs switch played in parallel over many trials, win rates "
                   "converging", "stay 1/3, switch 2/3"),
    "random_walk": ("many 1D walkers step at once under the sqrt(n) spread envelope",
                    "RMS displacement = sqrt(n)"),
    "law_large_numbers": ("coin flips: the running proportion settles onto the true "
                          "probability", "the coin's p"),
    "birthday": ("groups of k sampled, collisions counted, against the exact analytic "
                 "curve", "50% at k = 23"),
    "buffon": ("needles dropped across ruled lines; crossings estimate pi",
               "pi = 3.14159"),
}

PARENTS = ("exponential", "uniform", "bimodal")

PI = math.pi


# ---------------------------------------------------------------- helpers

def r4(x: float) -> float:
    """Ship at 4 decimals — enough for a 1080-wide plot, small in JSON."""
    return round(float(x), 4)


def _r4list(xs) -> list[float]:
    return [round(float(x), 4) for x in xs]


def log_spaced(n_max: int, count: int) -> list[int]:
    """Ascending unique sample points 1..n_max, log-spaced so the noisy early
    trials get as much screen time as the boring converged tail."""
    if n_max <= count:
        return list(range(1, n_max + 1))
    ln = math.log(n_max)
    out, seen = [], set()
    for i in range(count):
        v = int(round(math.exp(ln * i / (count - 1))))
        v = max(1, min(n_max, v))
        if v not in seen:
            seen.add(v)
            out.append(v)
    if out[-1] != n_max:
        out.append(n_max)
    return out


def binom_pmf(n: int, k: int, p: float) -> float:
    return math.comb(n, k) * (p ** k) * ((1 - p) ** (n - k))


def normal_pdf(x: float, mu: float, sd: float) -> float:
    z = (x - mu) / sd
    return math.exp(-0.5 * z * z) / (sd * math.sqrt(2 * PI))


def moments(xs) -> tuple[float, float, float]:
    """(mean, population sd, skew). Plain stdlib, one pass each."""
    n = len(xs)
    mean = math.fsum(xs) / n
    var = math.fsum((x - mean) ** 2 for x in xs) / n
    sd = math.sqrt(var)
    if sd <= 0:
        return mean, 0.0, 0.0
    skew = math.fsum(((x - mean) / sd) ** 3 for x in xs) / n
    return mean, sd, skew


# ---------------------------------------------------------------- galton

def galton(rng: Rng, rows: int = 12, balls: int = 320, p: float = 0.5,
           draw_cap: int = 1200) -> dict:
    """Bean machine. Each ball takes `rows` independent right/left bounces;
    the bin it lands in is Binomial(rows, p) by construction.

    Ships one integer per drawn ball — a bitmask of its right-bounces — so the
    JS engine can replay the exact path (popcount = the bin) without any RNG.
    """
    bins = rows + 1
    counts = [0] * bins
    paths: list[int] = []
    for i in range(balls):
        mask = 0
        b = 0
        for r in range(rows):
            if rng.random() < p:
                mask |= 1 << r
                b += 1
        counts[b] += 1
        if i < draw_cap:
            paths.append(mask)

    theory = [balls * binom_pmf(rows, k, p) for k in range(bins)]
    mean_emp = sum(k * c for k, c in enumerate(counts)) / balls
    mean_true = rows * p
    sd_true = math.sqrt(rows * p * (1 - p))
    return {
        "kind": "galton",
        "params": {"rows": rows, "balls": balls, "p": r4(p)},
        "trials": balls,
        "trial_word": "balls",
        "rows": rows, "bins": bins, "p": r4(p),
        "paths": paths,
        "counts": counts,
        "theory": _r4list(theory),
        "peak": max(max(counts), max(theory)),
        "mean_true": r4(mean_true), "sd_true": r4(sd_true),
        "truth": {"label": "true mean bin", "value": r4(mean_true), "dec": 2},
        "final": {"estimate": r4(mean_emp), "error": r4(abs(mean_emp - mean_true))},
    }


# ---------------------------------------------------------------- monte carlo pi

def monte_carlo_pi(rng: Rng, trials: int = 20000, draw: int = 900,
                   curve_points: int = 220) -> dict:
    """Darts uniform in the unit square; 4 x (fraction inside the quarter
    circle) estimates pi because that quarter circle has area pi/4."""
    # Displayed darts are sampled on a LOG schedule, not a fixed stride: the
    # reel's clock is logarithmic (all the interesting convergence is in the
    # first percent), and a strided sample would leave the square empty for
    # half the video. Darts are iid, so either sample is an unbiased picture.
    show_at = set(log_spaced(trials, draw))
    marks = set(log_spaced(trials, curve_points))
    pts: list[float] = []          # flat [trial_index, x, y, inside, ...]
    curve_n: list[int] = []
    curve_est: list[float] = []
    inside = 0
    for i in range(trials):
        x = rng.random()
        y = rng.random()
        ins = 1 if x * x + y * y <= 1.0 else 0
        inside += ins
        if (i + 1) in show_at and len(pts) < draw * 4:
            pts.extend((i + 1, r4(x), r4(y), ins))
        n = i + 1
        if n in marks:
            curve_n.append(n)
            curve_est.append(r4(4.0 * inside / n))
    est = 4.0 * inside / trials
    return {
        "kind": "monte_carlo_pi",
        "params": {"trials": trials, "draw": draw},
        "trials": trials,
        "trial_word": "darts",
        "points": pts, "n_drawn": len(pts) // 4,
        "curve_n": curve_n, "curve_est": curve_est,
        "inside": inside,
        "curve_lo": min(curve_est), "curve_hi": max(curve_est),
        "truth": {"label": "true pi", "value": r4(PI), "dec": 4},
        "final": {"estimate": r4(est), "error": r4(abs(est - PI)),
                  "inside": inside, "trials": trials},
    }


# ---------------------------------------------------------------- CLT

def _parent_stats(kind: str) -> tuple[float, float, dict]:
    """(mu, sigma, display curve) for the parent distribution — analytic, so
    the 'true' standard error we print is not itself an estimate."""
    if kind == "exponential":                    # rate 1
        lo, hi = 0.0, 4.0
        pdf = lambda x: math.exp(-x) if x >= 0 else 0.0
        return 1.0, 1.0, {"lo": lo, "hi": hi, "pdf": pdf, "label": "exponential(1)"}
    if kind == "uniform":                        # U(0, 1)
        lo, hi = -0.25, 1.25
        pdf = lambda x: 1.0 if 0.0 <= x <= 1.0 else 0.0
        return 0.5, 1 / math.sqrt(12), {"lo": lo, "hi": hi, "pdf": pdf,
                                        "label": "uniform(0,1)"}
    # bimodal: even mixture of two tight normals
    a, b, s = 0.15, 0.85, 0.06
    mu = (a + b) / 2
    sigma = math.sqrt(s * s + ((b - a) / 2) ** 2)
    pdf = lambda x: 0.5 * normal_pdf(x, a, s) + 0.5 * normal_pdf(x, b, s)
    return mu, sigma, {"lo": -0.05, "hi": 1.05, "pdf": pdf, "label": "bimodal"}


def _parent_draw(kind: str, rng: Rng) -> float:
    if kind == "exponential":
        return -math.log(1.0 - rng.random())
    if kind == "uniform":
        return rng.random()
    a, b, s = 0.15, 0.85, 0.06
    centre = a if rng.random() < 0.5 else b
    u1 = max(1e-12, rng.random())
    u2 = rng.random()
    z = math.sqrt(-2.0 * math.log(u1)) * math.cos(2 * PI * u2)   # Box-Muller
    return centre + s * z


def clt(rng: Rng, parent: str = "exponential", n: int = 12, trials: int = 2000,
        bins: int = 26) -> dict:
    """Central limit theorem: sample means of size n from a NON-normal parent.

    Ships the ordered list of sample means (4 dp). The engine derives each
    trial's histogram bin from its mean, so the growing histogram is a pure
    function of how many trials are visible at time t.
    """
    mu, sigma, disp = _parent_stats(parent)
    se = sigma / math.sqrt(n)
    lo, hi = mu - 4.2 * se, mu + 4.2 * se
    binw = (hi - lo) / bins

    means: list[float] = []
    for _ in range(trials):
        total = 0.0
        for _ in range(n):
            total += _parent_draw(parent, rng)
        means.append(total / n)

    sent = _r4list(means)                       # exactly what the engine sees
    lo4, binw4 = r4(lo), r4(binw)               # ...and the edges it will use
    counts = [0] * bins
    for m in sent:
        b = int((m - lo4) / binw4)
        if 0 <= b < bins:
            counts[b] += 1
    mean_obs, sd_obs, skew_obs = moments(means)
    normal = [trials * normal_pdf(lo + (i + 0.5) * binw, mu, se) * binw
              for i in range(bins)]
    curve = [disp["pdf"](disp["lo"] + (disp["hi"] - disp["lo"]) * i / 63.0)
             for i in range(64)]
    cmax = max(curve) or 1.0
    return {
        "kind": "clt",
        "params": {"parent": parent, "n": n, "trials": trials, "bins": bins},
        "trials": trials,
        "trial_word": "samples",
        "n": n, "bins": bins, "lo": lo4, "hi": r4(hi), "binw": binw4,
        "means": sent,
        "counts": counts,
        "normal": _r4list(normal),
        "peak": r4(max(max(counts), max(normal))),
        "mu": r4(mu), "sigma": r4(sigma), "se": r4(se),
        "parent_label": disp["label"],
        "parent_lo": r4(disp["lo"]), "parent_hi": r4(disp["hi"]),
        "parent_pdf": _r4list([c / cmax for c in curve]),
        "truth": {"label": "sigma/sqrt(n)", "value": r4(se), "dec": 4},
        "final": {"estimate": r4(sd_obs), "error": r4(abs(sd_obs - se)),
                  "mean": r4(mean_obs), "skew": r4(skew_obs)},
    }


# ---------------------------------------------------------------- monty hall

def monty_trial(car: int, pick: int, coin: float) -> dict:
    """One Monty Hall trial, fully determined by (car, pick, coin).

    The host knows where the car is: he opens a door that is neither the
    player's pick nor the car. When pick == car he has two legal doors and
    `coin` (< 0.5 → the lower-numbered one) breaks the tie. Switching means
    taking the one remaining closed door.
    """
    if not (0 <= car <= 2 and 0 <= pick <= 2):
        raise ValueError("car and pick must be doors 0..2")
    if car == pick:
        others = [d for d in range(3) if d != pick]
        host = others[0] if coin < 0.5 else others[1]
    else:
        host = 3 - car - pick               # the only door that is neither
    switch = 3 - pick - host                # the other closed door
    return {"car": car, "pick": pick, "host": host, "switch": switch,
            "stay_wins": pick == car, "switch_wins": switch == car}


def monty_hall(rng: Rng, trials: int = 900, demos: int = 16) -> dict:
    """Both strategies played on the SAME trial stream, so the two win rates
    are exactly complementary — switching wins precisely when staying loses."""
    stay_cum: list[int] = []
    enc: list[int] = []
    wins = 0
    for _ in range(trials):
        car = int(rng.random() * 3)
        pick = int(rng.random() * 3)
        t = monty_trial(car, pick, rng.random())
        wins += 1 if t["stay_wins"] else 0
        stay_cum.append(wins)
        enc.append(car * 9 + pick * 3 + t["host"])
    step = max(1, trials // demos)
    demo = [enc[min(i * step, trials - 1)] for i in range(demos)]
    stay = wins / trials
    return {
        "kind": "monty_hall",
        "params": {"trials": trials},
        "trials": trials,
        "trial_word": "games",
        "stay_cum": stay_cum,               # switch_cum[i] = (i+1) - stay_cum[i]
        "demo": demo,                       # car*9 + pick*3 + host
        "truth": {"label": "switch = 2/3", "value": r4(2 / 3), "dec": 3},
        "truth_stay": r4(1 / 3), "truth_switch": r4(2 / 3),
        "final": {"estimate": r4(1 - stay), "error": r4(abs((1 - stay) - 2 / 3)),
                  "stay": r4(stay), "switch": r4(1 - stay)},
    }


# ---------------------------------------------------------------- random walk

def random_walk(rng: Rng, walkers: int = 240, steps: int = 120, p: float = 0.5,
                draw: int = 120, samples: int = 61, hist_bins: int = 25) -> dict:
    """Many +-1 walkers stepping simultaneously.

    Ships the drawn walkers' positions at ~60 sampled steps (the engine
    interpolates between them) plus the RMS spread measured over ALL walkers,
    so the readout is honest even though only a subset is on screen.
    """
    draw = min(draw, walkers)
    stride = max(1, math.ceil(steps / max(1, samples - 1)))
    marks = list(range(0, steps + 1, stride))
    if marks[-1] != steps:
        marks.append(steps)
    mark_set = set(marks)

    pos = [0] * walkers
    tracks = [[0] for _ in range(draw)]
    rms: list[float] = [0.0]
    drift = 2 * p - 1
    for s in range(1, steps + 1):
        for w in range(walkers):
            pos[w] += 1 if rng.random() < p else -1
        if s in mark_set:
            for w in range(draw):
                tracks[w].append(pos[w])
            mean_th = s * drift
            rms.append(math.sqrt(math.fsum((x - mean_th) ** 2 for x in pos) / walkers))

    sd_true = math.sqrt(4 * p * (1 - p) * steps)
    span = max(3.4 * sd_true, 2.0)
    lo, hi = -span + steps * drift, span + steps * drift
    binw = (hi - lo) / hist_bins
    hist = [0] * hist_bins
    for x in pos:
        b = int((x - lo) / binw)
        hist[max(0, min(hist_bins - 1, b))] += 1
    normal = [walkers * normal_pdf(lo + (i + 0.5) * binw, steps * drift, sd_true) * binw
              for i in range(hist_bins)]
    return {
        "kind": "random_walk",
        "params": {"walkers": walkers, "steps": steps, "p": r4(p), "draw": draw},
        "trials": steps,
        "trial_word": "steps",
        "walkers": walkers, "steps": steps, "p": r4(p),
        "marks": marks, "tracks": tracks,
        "rms": _r4list(rms),
        "drift": r4(drift), "sd_coef": r4(math.sqrt(4 * p * (1 - p))),
        "hist": hist, "hist_lo": r4(lo), "hist_hi": r4(hi), "hist_bins": hist_bins,
        "hist_normal": _r4list(normal),
        "hist_peak": r4(max(max(hist), max(normal))),
        "span": r4(max(abs(lo), abs(hi))),
        "truth": {"label": "sqrt(n) spread", "value": r4(sd_true), "dec": 2},
        "final": {"estimate": r4(rms[-1]), "error": r4(abs(rms[-1] - sd_true))},
    }


# ---------------------------------------------------------------- law of large numbers

def law_large_numbers(rng: Rng, p: float = 0.5, trials: int = 20000,
                      draw: int = 96, curve_points: int = 240) -> dict:
    """Running proportion of a biased coin. The early flips are wild; the
    +-1/sqrt(n) band shows exactly how fast that wildness has to shrink."""
    marks = set(log_spaced(trials, curve_points))
    flips: list[int] = []
    curve_n: list[int] = []
    curve_prop: list[float] = []
    heads = 0
    for i in range(trials):
        h = 1 if rng.random() < p else 0
        heads += h
        if i < draw:
            flips.append(h)
        n = i + 1
        if n in marks:
            curve_n.append(n)
            curve_prop.append(r4(heads / n))
    prop = heads / trials
    return {
        "kind": "law_large_numbers",
        "params": {"p": r4(p), "trials": trials, "draw": draw},
        "trials": trials,
        "trial_word": "flips",
        "p": r4(p), "flips": flips,
        "curve_n": curve_n, "curve_prop": curve_prop,
        "heads": heads,
        "truth": {"label": "true p", "value": r4(p), "dec": 4},
        "final": {"estimate": r4(prop), "error": r4(abs(prop - p)), "heads": heads},
    }


# ---------------------------------------------------------------- birthday

def birthday_exact(k: int, days: int = 365) -> float:
    """Exact P(at least one shared birthday in a group of k). Unit-tested
    against the classic values: k=1 -> 0, k=23 -> 0.5073, k=366 -> 1."""
    if k < 2:
        return 0.0
    if k > days:
        return 1.0
    q = 1.0
    for i in range(k):
        q *= (days - i) / days
    return 1.0 - q


def birthday(rng: Rng, k_max: int = 60, groups: int = 240, days: int = 365,
             show_max: int = 42) -> dict:
    """Sample `groups` groups of every size k = 1..k_max, count how many have a
    collision, and compare against the exact analytic curve."""
    exact = [birthday_exact(k, days) for k in range(1, k_max + 1)]
    emp: list[float] = []
    for k in range(1, k_max + 1):
        hits = 0
        for _ in range(groups):
            seen = set()
            for _ in range(k):
                d = int(rng.random() * days)
                if d in seen:
                    hits += 1
                    break
                seen.add(d)
        emp.append(hits / groups)

    # Illustrative group per k, drawn from a side stream so the statistics above
    # are unaffected by how many people we happen to draw on screen.
    gr = rng.sub("showgroup")
    show: list[list[int]] = []
    for k in range(1, k_max + 1):
        show.append([int(gr.random() * days) for _ in range(min(k, show_max))])

    err = [abs(a - b) for a, b in zip(emp, exact)]
    k23 = birthday_exact(23, days)
    return {
        "kind": "birthday",
        "params": {"k_max": k_max, "groups": groups},
        "trials": k_max,
        "trial_word": "group size",
        "k_max": k_max, "groups": groups, "days": days,
        "emp": _r4list(emp), "exact": _r4list(exact),
        "show": show,
        "mark_k": 23, "mark_p": r4(k23),
        "truth": {"label": f"exact P({k_max})", "value": r4(exact[-1]), "dec": 4},
        "final": {"estimate": r4(emp[-1]), "error": r4(err[-1]),
                  "max_error": r4(max(err))},
    }


# ---------------------------------------------------------------- buffon

def buffon(rng: Rng, needles: int = 4000, length: float = 0.8, spacing: float = 1.0,
           draw: int = 420, bands: int = 6, curve_points: int = 200) -> dict:
    """Buffon's needle. A needle of length L dropped on lines spaced t apart
    (L <= t) crosses one with probability 2L/(pi t), so
        pi ~= 2 L n / (t crossings).
    Simulated geometrically — a centre height and an angle — rather than from
    the formula, so the estimate is a real measurement.
    """
    place = rng.sub("place")               # x positions are display-only
    marks = set(log_spaced(needles, curve_points))
    span = bands * spacing
    half = 0.5 * length
    hits = 0
    show_at = set(log_spaced(needles, draw))   # log schedule — see monte_carlo_pi
    shown: list[float] = []                # flat [index, x, y, angle, crossed, ...]
    curve_n: list[int] = []
    curve_est: list[float] = []
    for i in range(needles):
        y = rng.random() * span
        ang = rng.random() * PI
        h = half * math.sin(ang)
        crossed = 1 if math.floor((y - h) / spacing) != math.floor((y + h) / spacing) else 0
        hits += crossed
        if (i + 1) in show_at and len(shown) < draw * 5:
            shown.extend((i + 1, r4(place.random()), r4(y), r4(ang), crossed))
        n = i + 1
        if n in marks:
            curve_n.append(n)
            curve_est.append(r4(2 * length * n / (spacing * hits)) if hits else 0.0)
    est = 2 * length * needles / (spacing * hits) if hits else float("nan")
    return {
        "kind": "buffon",
        "params": {"needles": needles, "length": r4(length), "spacing": r4(spacing),
                   "draw": draw},
        "trials": needles,
        "trial_word": "needles",
        "length": r4(length), "spacing": r4(spacing), "bands": bands, "span": r4(span),
        "needles_drawn": len(shown) // 5, "shown": shown,
        "curve_n": curve_n, "curve_est": curve_est,
        "crossings": hits,
        "p_cross": r4(2 * length / (PI * spacing)),
        "truth": {"label": "true pi", "value": r4(PI), "dec": 4},
        "final": {"estimate": r4(est), "error": r4(abs(est - PI)), "crossings": hits},
    }


# ---------------------------------------------------------------- dispatch

_RUNNERS = {
    "galton": galton,
    "monte_carlo_pi": monte_carlo_pi,
    "clt": clt,
    "monty_hall": monty_hall,
    "random_walk": random_walk,
    "law_large_numbers": law_large_numbers,
    "birthday": birthday,
    "buffon": buffon,
}


def run(kind: str, params: dict, rng: Rng) -> dict:
    """Run one scene's simulation. `params` must already be defaulted/validated
    by scene.py — this layer only maps names to runners."""
    if kind not in _RUNNERS:
        raise ValueError(f"unknown scene {kind!r} (have: {', '.join(SCENES)})")
    return _RUNNERS[kind](rng, **params)
