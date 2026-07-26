# statreel

Deterministic probability-simulation reels: **one scene (or just a scene name) +
one seed → one self-contained HTML page → a social-ready MP4.**

Eight simulations, four visual themes, and one promise on screen at all times:
an estimate, the value it is converging to, and the gap between them.

```bash
python3 -m statreel generate --kind galton --seed 42     # no JSON needed
python3 -m statreel record out/galton-lab-42.html
```

---

## What it makes

| scene | what you watch | converges to |
|---|---|---|
| `galton` | balls bounce through pegs into bins; the binomial histogram grows into the normal curve | mean bin = rows × p |
| `monte_carlo_pi` | darts land in the unit square; the fraction inside the quarter circle estimates π | π |
| `clt` | means of samples from a deliberately non-normal parent pile into a bell | σ/√n |
| `monty_hall` | stay vs switch played on the *same* games, win rates separating | 1/3 and 2/3 |
| `random_walk` | hundreds of walkers fan out under the ±√n envelope | RMS = √n |
| `law_large_numbers` | the running proportion settling inside a ±2/√n funnel | the coin's p |
| `birthday` | groups sampled, collisions counted, against the exact analytic curve | 50.7% at k = 23 |
| `buffon` | needles dropped across ruled lines; crossings estimate π | π |

Every reel is: title card → simulation with a live readout → outro card with the
final estimate, the analytic truth, and the absolute error.

## The architecture (why the video is exact)

The simulation runs **in Python at generate time**. What ships to the browser is
a table: sampled paths, running estimates on a log-spaced grid, histograms, and
the analytic value the run converges to. The engine only indexes into it:

```
u = (t - intro) / run_dur
n = floor(u · trials)          linear scenes
n = floor(trials ^ u)          log scenes (Monte Carlo π, LLN, Buffon)
```

and draws the first `n` trials. Motion is therefore a pure function of `t` —
seeks are exact, `?fixedstep=1` recording is deterministic, and the same seed
gives the same video frame for frame. `tests/test_engine_parity.py` runs the JS
mapping under node against `spec.trials_at` to keep the two honest.

**Why a log clock.** A 60 000-dart Monte Carlo run does all of its visible
convergence in the first 1 % of trials. On a linear clock that is the first
quarter-second of a 25-second reel and the rest is a still frame. Those scenes
play on a log clock, and their *displayed* darts and needles are sampled on the
same log schedule — otherwise the square sits empty for half the video while the
counter climbs.

Everything visible — pegs, darts, histograms, needles, labels, film grain — is
drawn on **one `<canvas>`**, so a canvas-only recorder captures the whole frame.
The generated HTML honors the shared harness contract (`?autostart/?seed/?hud/
?fixedstep/?loop/?music/?t`, `__start/__READY__/__FATAL__/__tick/__seek/
__DURATION__`), so sibling recorders drive it too.

## Scenes without JSON

Every simulation ships stock copy, so the fastest path to a video is:

```bash
python3 -m statreel generate --kind buffon --params needles=8000,length=0.6
python3 -m statreel all --seed 7        # one reel per simulation
```

Or write a scene file for your own framing:

```json
{
  "title": "Averages go normal no matter the parent",
  "scene": "clt",
  "params": { "parent": "exponential", "n": 12, "trials": 2400 },
  "takeaway": "The parent is lopsided and nothing like a bell. Average twelve draws and the bell appears anyway.",
  "cta": "follow for more probability",
  "source": "live simulation — standard error = sigma / sqrt(n)"
}
```

`python3 -m statreel params clt` prints every knob with its range and default.
Validation reports **all** problems at once with the reason, e.g. a Buffon
needle longer than the line spacing is rejected because it can cross two lines
and break the π formula.

## Honesty rules

- The readout is the estimate the simulation actually produced, against a truth
  that is **analytic**, not another estimate: π, σ/√n, 2/3, the exact birthday
  curve. Estimate, truth and error are mutually consistent — a test pins that.
- Buffon is simulated geometrically (a centre height and an angle), never from
  the formula it is supposed to be measuring.
- Monty Hall plays both strategies on the *same* trial stream, so the two rates
  are exactly complementary. The car's position is shown to the viewer, and the
  frame says so: the player only sees closed doors.
- Random-walk RMS is measured over **all** walkers, not just the ~140 drawn.
- Where only a sample of the trials is drawn, the sample carries its trial index
  and appears when that trial happens; the counter never claims more than ran.

## CLI

```
statreel scenes                           list simulations + what they converge to
statreel params KIND                      one scene's knobs, ranges and defaults
statreel themes                           list visual engines
statreel generate --kind KIND [--params k=v,...] [--theme T] [--seed N]
statreel generate --scene scene.json [--params k=v,...]
statreel demo                             render every example scene
statreel all                              one reel per simulation
statreel record out/reel.html [--mode frames|av] [--shots "3,9,15"]
```

Themes: `lab` (warm paper, light), `observatory` (deep indigo), `phosphor`
(terminal green), `neon` (violet arcade). The theme fixes the family; the seed
picks the palette, type pairing, background field and the procedural WebAudio
soundtrack inside it. Palettes are pushed through contrast floors — ink ≥ 7:1,
every semantic role colour ≥ 3:1 — for **every** seed, tested over 200 of them.

## Recording

`record.py` is vendored and standalone (stdlib + playwright):

```bash
PY=/path/to/venv/with/playwright/bin/python
$PY statreel/record.py out/reel.html --shots "2,9,17"   # look before you ship
$PY statreel/record.py out/reel.html                    # 1080x1920 h264+aac
```

`--mode frames` (default) steps the reel offline and muxes audio from a separate
realtime pass; `--mode av` captures live and is fine for drafts.

## Verifying a change

```bash
python3 -m pytest tests/ -q          # 286 tests
node --check statreel/engine.js
python3 -m statreel all --seed 42 --out out/all
```

Then render stills and **look at them**. A green suite has coexisted with
colliding labels and empty frames in this family of repos more than once.

## Layout

```
statreel/
  sim.py        the eight simulations + the analytic helpers they are checked against
  scene.py      scene JSON validation, parameter parsing, built-in copy
  spec.py       scene + seed + theme → the full deterministic spec
  palette.py    seeded palettes with contrast floors and semantic role hues
  themes.py     the four visual engines
  engine.js     canvas renderer: eight scene renderers + the shared readout
  render.py     spec → one self-contained HTML
  record.py     reel → MP4 (vendored, standalone)
examples/       ten ready-to-render scenes
tests/          286 tests, including JS↔Python time-mapping parity under node
```

MIT licensed.
