# CLAUDE.md — agent notes for statreel

Purpose: seeded probability-simulation reels (galton / monte_carlo_pi / clt /
monty_hall / random_walk / law_large_numbers / birthday / buffon) → one
self-contained HTML each → social MP4 via the bundled recorder. Sibling of
`../algoreel`, `../datareel`, `../slidesmith`, `../physicsreel` and
`../web_animation` (same harness contract and recording technique).

## Hard conventions

- **No simulation runs in JS.** Python runs it at generate time and ships a
  table; the engine only indexes into it. Moving sampling into JS breaks exact
  seeking and deterministic recording.
- Time → trials is ONE function written twice: `spec.trials_at` and
  `engine.js :: progressAt`. Both floor with the same `1e-9` nudge (an exact
  integer boundary otherwise disagrees by one trial between the two floats).
  `tests/test_engine_parity.py` runs the JS under node against the Python.
- Log scenes (`spec.LOG_TIME`) exist because a 60k-dart run converges in its
  first 1%. Anything *displayed* as a sample in a log scene must be sampled on
  the same log schedule and carry its trial index — a uniformly strided sample
  leaves the frame empty for half the reel while the counter climbs.
- **Everything visible is drawn on the single `<canvas>`.** DOM is only
  boot/HUD chrome, which `?hud=0` hides and canvas capture never sees.
- Every scene ships the same contract: `trials`, `trial_word`,
  `truth {label, value, dec}`, `final {estimate, error}` — the readout and the
  outro are built from those, and a test asserts
  `error == |estimate - truth|` for all eight.
- Palettes keep their floors (`tests/test_palette.py`, 200 seeds/theme): ink
  ≥ 6.5:1, dim ≥ 3.4:1 and dimmer than ink, accents and every semantic role
  ≥ 2.6:1. Role hues are anchored — a hit is green, a miss is red, the live
  sample is amber.
- `render.py` escapes every `<` in the spec JSON as backslash-u003c. The only
  allowed external URL in output HTML is fonts.googleapis.com.
- Duration is clamped to 20–50 s; a short scene fills the minimum by playing
  slower, never by holding a frozen frame.
- Python is stdlib-only. Only `record.py` needs playwright, imported lazily; it
  must keep working as a standalone script. Vendored from slidesmith — prefer
  porting fixes over diverging.

## Honesty rules (this repo shows real runs)

- Truth values are analytic (π, σ/√n, 2/3, the exact birthday curve), never a
  second estimate. If a scene's `truth` and `final.estimate` measure different
  quantities the outro prints three numbers that do not add up — that bug
  already happened once with birthday's k=23 marker.
- Buffon is simulated geometrically, never from the formula it measures.
- Monty Hall plays both strategies on one trial stream; the frame states that
  the car is shown to the viewer and not to the player.
- Random-walk RMS is over ALL walkers, not the drawn subset.
- CLT bins with the SHIPPED (rounded) edges so the engine's rebuilt histogram
  is identical to the counts shipped beside it.

## Environment facts (this host)

- Playwright lives in `/home/username/code_projects/repos/image_gen_v1/.venv` and
  drives system `google-chrome`. Playwright's bundled ffmpeg is WEBM-ONLY; the
  full build is `~/.local/share/aidr-tools/ffmpeg` — `record.py`
  capability-probes and picks it automatically.
- One Chrome at a time — host RAM is tight. QA stills and recording are serial.
- Masters go through `--mode frames`; realtime `--mode av` judders under load.
- This repo only WRITES files. Never wire posting in here.

## Verifying work (always, before declaring a change done)

```bash
python3 -m pytest tests/ -q
node --check statreel/engine.js
python3 -m statreel all --seed 42 --out out/all
PY=/home/username/code_projects/repos/image_gen_v1/.venv/bin/python
$PY statreel/record.py out/all/galton-lab-42.html --shots "9,19"
```

Then LOOK at the shots — console clean ≠ looks right. Per scene: galton (balls
land in bins, theory curve over the bars), pi (the square is populated, not four
dots), clt (parent caption clear of the curve), monty (curves inside the 0.1–0.9
window, door caption present), walk (envelope drawn ON TOP of the walkers), lln
(funnel visible), birthday (legend clear of the rising curve), buffon (needles
inset so they never spill onto the legend).

## Performance conventions (added after profiling at 1080x1920)

Frames-mode recording is CFR by construction, so these are about the browser
experience AND about how long a batch takes to render. Measured mid-scene, per
frame, at 1080x1920:

- **Never put `shadowBlur` on a long path.** Canvas rasterises and blurs the
  whole path: a 900-point curve cost ~70 ms a frame. Glow by stroking the same
  path twice, wide and faint (3.2x width at 0.10 alpha, 1.9x at 0.16), then the
  crisp line. Dots glow with two concentric low-alpha circles. Text may still
  use it — small area, cards only.
- **Post-processing is baked, not rebuilt.** Grain was ~60 tiled `drawImage`
  calls in `overlay` mode every frame and the vignette a fresh full-frame
  gradient: 30-55 ms a frame together. Both are static, so `initPost` bakes
  them into device-resolution layers (grain gets a 256px margin so the
  per-frame offset still animates it) and `drawPost` blits at most twice.
- **`renderSection` draws straight to the stage when alpha >= 0.999.** The
  offscreen layer only earns its full-frame clear + composite during the two
  crossfades.
- **Batch draws by colour.** One path per state/colour instead of one per
  element: maze cells (850 rounded rects -> ~5 fills), random-walk tracks (140
  strokes -> 4), Galton pegs (105 arcs -> 1). Same picture.
- **Cache what is finished.** Curves that will not change again (earlier Taylor
  partial sums) go into an offscreen canvas keyed by step index.
- Anything driven by `Math.floor` of a slow quantity must interpolate the
  remainder, or it steps: streamline particle heads held ~5 frames each at 60
  fps before the fix.

`tests/test_engine_parity.py` guards the first two statically. Re-measure with
`tools/bench_tick.py REEL N WxH` — and note this host often sits at load
80+, so take the minimum of several runs, not one sample.
