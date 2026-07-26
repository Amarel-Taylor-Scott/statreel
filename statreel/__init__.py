"""statreel — deterministic probability-simulation reels: HTML in the browser, MP4 for social.

One scene JSON (or just a scene name) + one seed = one unique reel. The
simulation runs in **Python at generate time** and the resulting table — sampled
paths, running estimates, histograms, the analytic truth it converges to — is
embedded in the page. The JS engine only indexes into that table, so every frame
is a pure function of t: seeks are exact and `?fixedstep=1` recording is
deterministic.

Eight scenes: galton, monte_carlo_pi, clt, monty_hall, random_walk,
law_large_numbers, birthday and buffon. Each one shows an estimate converging
onto a value known in advance, and prints both.
"""

__version__ = "0.1.0"
