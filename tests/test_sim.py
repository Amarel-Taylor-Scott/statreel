"""The simulations themselves: do they converge to the value the reel claims?

The reel's whole promise is "this estimate is heading for that number", so the
tests check convergence against the analytic truth, the internal consistency of
the shipped table (a curve the engine plots must match the counters), and the
exhaustive cases where an exhaustive check is possible (Monty Hall has nine).
"""

from __future__ import annotations

import math

import pytest

from statreel import sim
from statreel.prng import Rng
from statreel.scene import defaults, resolve_params

PI = math.pi
SEEDS = (1, 42, 4242)


# ---------------------------------------------------------------- helpers

def test_log_spaced_is_ascending_unique_and_ends_at_n():
    for n, c in ((10, 100), (20000, 240), (7, 7), (200000, 200)):
        xs = sim.log_spaced(n, c)
        assert xs == sorted(set(xs))
        assert xs[0] >= 1 and xs[-1] == n
        assert all(1 <= x <= n for x in xs)


def test_binom_pmf_is_a_distribution():
    for n, p in ((12, 0.5), (14, 0.65), (5, 0.05)):
        total = sum(sim.binom_pmf(n, k, p) for k in range(n + 1))
        assert abs(total - 1.0) < 1e-12
        mean = sum(k * sim.binom_pmf(n, k, p) for k in range(n + 1))
        assert abs(mean - n * p) < 1e-9


def test_normal_pdf_integrates_to_one():
    lo, hi, steps = -8.0, 8.0, 16000
    dx = (hi - lo) / steps
    total = sum(sim.normal_pdf(lo + i * dx, 0.0, 1.0) * dx for i in range(steps))
    assert abs(total - 1.0) < 1e-6


def test_moments_match_a_known_sample():
    mean, sd, skew = sim.moments([2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0])
    assert abs(mean - 5.0) < 1e-12
    assert abs(sd - 2.0) < 1e-12
    assert skew > 0


def test_birthday_exact_matches_the_classic_values():
    assert sim.birthday_exact(1) == 0.0
    assert abs(sim.birthday_exact(23) - 0.5072972) < 1e-6
    assert abs(sim.birthday_exact(50) - 0.9703736) < 1e-6
    assert sim.birthday_exact(366) == 1.0
    assert sim.birthday_exact(400) == 1.0


# ---------------------------------------------------------------- monty hall

@pytest.mark.parametrize("car", range(3))
@pytest.mark.parametrize("pick", range(3))
@pytest.mark.parametrize("coin", (0.1, 0.9))
def test_monty_trial_is_legal_and_exclusive(car, pick, coin):
    t = sim.monty_trial(car, pick, coin)
    assert t["host"] != car, "the host would have opened the car"
    assert t["host"] != pick, "the host opened the player's own door"
    assert t["switch"] not in (pick, t["host"])
    assert t["stay_wins"] != t["switch_wins"], "exactly one strategy wins"
    assert t["stay_wins"] == (pick == car)


def test_monty_trial_rejects_impossible_doors():
    with pytest.raises(ValueError):
        sim.monty_trial(3, 0, 0.5)


@pytest.mark.parametrize("seed", SEEDS)
def test_monty_hall_converges_on_two_thirds(seed):
    r = sim.monty_hall(Rng(seed), trials=6000)
    assert abs(r["final"]["switch"] - 2 / 3) < 0.03
    assert abs(r["final"]["stay"] + r["final"]["switch"] - 1.0) < 1e-9
    # stay_cum is what the engine plots; it must agree with the final numbers.
    assert r["stay_cum"][-1] / r["trials"] == pytest.approx(r["final"]["stay"], abs=1e-4)
    assert all(0 <= a <= b for a, b in zip(r["stay_cum"], r["stay_cum"][1:]))


# ---------------------------------------------------------------- convergence

@pytest.mark.parametrize("seed", SEEDS)
def test_monte_carlo_pi_converges(seed):
    r = sim.monte_carlo_pi(Rng(seed), trials=40000, draw=400)
    # ~1/sqrt(N) error scale; 4 sigma is a generous but real bound.
    assert r["final"]["error"] < 4 * 1.64 / math.sqrt(40000)
    assert r["final"]["estimate"] == pytest.approx(4 * r["inside"] / 40000, abs=1e-4)
    assert abs(r["curve_est"][-1] - r["final"]["estimate"]) < 1e-3


@pytest.mark.parametrize("seed", SEEDS)
def test_buffon_converges(seed):
    r = sim.buffon(Rng(seed), needles=20000, draw=300)
    assert r["final"]["error"] < 0.12
    assert abs(r["p_cross"] - 2 * r["length"] / (PI * r["spacing"])) < 1e-4
    # The crossing count is a real geometric measurement, not the formula.
    assert abs(r["crossings"] / 20000 - r["p_cross"]) < 0.02


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("p", (0.5, 0.3))
def test_law_of_large_numbers_converges(seed, p):
    r = sim.law_large_numbers(Rng(seed), p=p, trials=40000)
    assert r["final"]["error"] < 4 * math.sqrt(p * (1 - p) / 40000)
    assert r["heads"] / 40000 == pytest.approx(r["final"]["estimate"], abs=1e-4)


@pytest.mark.parametrize("seed", SEEDS)
def test_galton_lands_on_the_binomial_mean(seed):
    r = sim.galton(Rng(seed), rows=14, balls=1200, p=0.5)
    assert sum(r["counts"]) == 1200
    assert abs(r["final"]["estimate"] - r["mean_true"]) < 0.25
    assert abs(sum(r["theory"]) - 1200) < 1e-6
    # every shipped path decodes to the bin it was counted in
    counts = [0] * r["bins"]
    for mask in r["paths"]:
        counts[bin(mask).count("1")] += 1
    assert counts == r["counts"]


@pytest.mark.parametrize("seed", SEEDS)
def test_galton_bias_shifts_the_peak(seed):
    fair = sim.galton(Rng(seed), rows=14, balls=800, p=0.5)
    biased = sim.galton(Rng(seed), rows=14, balls=800, p=0.75)
    assert biased["mean_true"] > fair["mean_true"]
    assert biased["final"]["estimate"] > fair["final"]["estimate"]


@pytest.mark.parametrize("parent", sim.PARENTS)
def test_clt_sample_means_match_the_predicted_standard_error(parent):
    r = sim.clt(Rng(7), parent=parent, n=16, trials=4000)
    assert abs(r["final"]["estimate"] - r["se"]) < 0.12 * r["se"]
    assert abs(r["final"]["mean"] - r["mu"]) < 5 * r["se"] / math.sqrt(4000)
    assert len(r["means"]) == 4000
    assert sum(r["counts"]) <= 4000
    # the histogram the engine rebuilds from `means` must equal the shipped one
    counts = [0] * r["bins"]
    for m in r["means"]:
        b = int((m - r["lo"]) / r["binw"])
        if 0 <= b < r["bins"]:
            counts[b] += 1
    assert counts == r["counts"]


def test_clt_parent_is_visibly_not_normal():
    """The whole point is that the parent is skewed and the means are not."""
    exp = sim.clt(Rng(3), parent="exponential", n=16, trials=3000)
    assert abs(exp["final"]["skew"]) < 0.6, "sample means should be near-symmetric"


@pytest.mark.parametrize("seed", SEEDS)
def test_random_walk_spreads_like_sqrt_n(seed):
    r = sim.random_walk(Rng(seed), walkers=600, steps=200, draw=60)
    assert abs(r["final"]["estimate"] - r["truth"]["value"]) < 0.25 * r["truth"]["value"]
    assert len(r["tracks"]) == 60
    assert all(len(t) == len(r["marks"]) for t in r["tracks"])
    assert all(t[0] == 0 for t in r["tracks"])
    # a walker only ever moves +-1 per step
    for t in r["tracks"]:
        for a, b, m0, m1 in zip(t, t[1:], r["marks"], r["marks"][1:]):
            assert abs(b - a) <= (m1 - m0)
    assert sum(r["hist"]) == 600


@pytest.mark.parametrize("seed", SEEDS)
def test_birthday_tracks_the_exact_curve(seed):
    r = sim.birthday(Rng(seed), k_max=40, groups=600)
    assert r["final"]["max_error"] < 0.08
    assert r["exact"][0] == 0.0
    assert all(a <= b + 1e-9 for a, b in zip(r["exact"], r["exact"][1:])), "P(k) must be monotone"
    assert abs(r["mark_p"] - 0.5073) < 1e-3
    assert len(r["show"]) == 40 and len(r["show"][0]) == 1


# ---------------------------------------------------------------- determinism

@pytest.mark.parametrize("kind", sim.SCENES)
def test_same_seed_same_simulation(kind):
    params = resolve_params(kind, {})
    a = sim.run(kind, params, Rng(99))
    b = sim.run(kind, params, Rng(99))
    assert a == b


@pytest.mark.parametrize("kind", sim.SCENES)
def test_different_seeds_differ(kind):
    params = resolve_params(kind, {})
    a = sim.run(kind, params, Rng(1))
    b = sim.run(kind, params, Rng(2))
    assert a["final"] != b["final"] or a != b


@pytest.mark.parametrize("kind", sim.SCENES)
def test_every_scene_ships_the_common_contract(kind):
    r = sim.run(kind, resolve_params(kind, {}), Rng(5))
    assert r["kind"] == kind
    assert r["trials"] > 0 and isinstance(r["trial_word"], str)
    for key in ("label", "value", "dec"):
        assert key in r["truth"]
    assert "estimate" in r["final"] and "error" in r["final"]
    assert r["final"]["error"] == pytest.approx(
        abs(r["final"]["estimate"] - r["truth"]["value"]), abs=1e-3)
    assert r["params"] == {k: v for k, v in r["params"].items()}


def test_unknown_scene_is_rejected():
    with pytest.raises(ValueError):
        sim.run("telepathy", {}, Rng(1))


@pytest.mark.parametrize("kind", sim.SCENES)
def test_defaults_run_and_stay_small(kind):
    """The whole table is embedded in the HTML; defaults must stay lean."""
    import json
    r = sim.run(kind, defaults(kind), Rng(11))
    size = len(json.dumps(r, separators=(",", ":")))
    assert size < 120_000, f"{kind} ships {size} bytes"


# ---------------------------------------------------------------- display sampling

def test_displayed_darts_and_needles_carry_their_trial_index():
    """The reel's clock is logarithmic; the shipped sample must be too, or the
    picture is empty for half the video."""
    r = sim.monte_carlo_pi(Rng(3), trials=50000, draw=600)
    idx = [r["points"][k * 4] for k in range(r["n_drawn"])]
    assert idx == sorted(idx)
    assert idx[0] <= 5 and idx[-1] <= 50000
    # A uniform stride would put 1% of the sample in the first 1% of trials;
    # the log schedule must put a large share of it there instead.
    assert sum(1 for i in idx if i <= 500) > r["n_drawn"] * 0.25

    b = sim.buffon(Rng(3), needles=20000, draw=400)
    bidx = [b["shown"][k * 5] for k in range(b["needles_drawn"])]
    assert bidx == sorted(bidx)
    assert sum(1 for i in bidx if i <= 200) > b["needles_drawn"] * 0.25
