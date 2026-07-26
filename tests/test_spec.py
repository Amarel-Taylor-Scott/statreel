"""Spec building: determinism, the timing envelope, and honest statistics."""

from __future__ import annotations

import json

import pytest

from statreel.scene import auto_scene
from statreel.sim import SCENES
from statreel.spec import (DUR_MAX, DUR_MIN, LOG_TIME, build_spec, build_stats,
                           new_seed, trials_at)
from statreel.themes import THEMES

ALL = [auto_scene(k) for k in SCENES]


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
def test_same_seed_same_spec(scene):
    a = build_spec(scene, seed=1234, theme="lab")
    b = build_spec(scene, seed=1234, theme="lab")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
def test_different_seeds_give_a_different_run(scene):
    a = build_spec(scene, seed=1, theme="lab")
    b = build_spec(scene, seed=2, theme="lab")
    assert a["sim"]["final"] != b["sim"]["final"]


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
@pytest.mark.parametrize("theme", list(THEMES))
def test_duration_envelope(scene, theme):
    spec = build_spec(scene, seed=5, theme=theme)
    assert DUR_MIN - 0.01 <= spec["duration"] <= DUR_MAX + 0.01
    tl = spec["timeline"]
    assert abs(tl["title_dur"] + tl["viz_dur"] + tl["outro_dur"] - spec["duration"]) < 0.05
    tm = spec["timing"]
    assert abs(tm["intro"] + tm["run_dur"] + tm["settle"] - tl["viz_dur"]) < 0.05


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
def test_time_mapping_covers_the_whole_run(scene):
    spec = build_spec(scene, seed=3, theme="neon")
    trials = spec["sim"]["trials"]
    assert trials_at(spec, 0.0) == 0
    assert trials_at(spec, 1.0) == trials
    prev = -1
    for i in range(101):
        n = trials_at(spec, i / 100)
        assert 0 <= n <= trials
        assert n >= prev, "the trial count must never go backwards"
        prev = n


def test_log_scenes_front_load_their_detail():
    """A linear clock spends 99% of a 200k-dart reel on a still frame."""
    for kind in LOG_TIME:
        spec = build_spec(auto_scene(kind), seed=3, theme="lab")
        assert spec["timing"]["mapping"] == "log"
        half = trials_at(spec, 0.5)
        assert half < spec["sim"]["trials"] * 0.05
    lin = build_spec(auto_scene("monty_hall"), seed=3, theme="lab")
    assert lin["timing"]["mapping"] == "linear"
    assert abs(trials_at(lin, 0.5) - lin["sim"]["trials"] / 2) <= 1


@pytest.mark.parametrize("scene", ALL, ids=lambda s: s["scene"])
def test_stats_are_the_numbers_the_run_produced(scene):
    spec = build_spec(scene, seed=8, theme="phosphor")
    rows = spec["stats"]["rows"]
    assert [r["label"] for r in rows][:1] == ["estimate"]
    final, truth = spec["sim"]["final"], spec["sim"]["truth"]
    dec = truth["dec"]
    assert rows[0]["value"] == f"{final['estimate']:,.{dec}f}"
    assert rows[1]["value"] == f"{truth['value']:,.{dec}f}"
    assert rows[1]["label"] == truth["label"]
    # estimate, truth and error must be mutually consistent on screen
    assert abs(final["estimate"] - truth["value"]) == pytest.approx(final["error"], abs=1e-3)


def test_note_states_the_trial_count_and_the_gap():
    spec = build_spec(auto_scene("monte_carlo_pi"), seed=8, theme="lab")
    note = spec["stats"]["note"]
    assert spec["sim"]["trial_word"] in note
    assert "from" in note


def test_stats_survive_a_zero_truth():
    sim = {"trials": 10, "trial_word": "steps",
           "truth": {"label": "zero", "value": 0.0, "dec": 2},
           "final": {"estimate": 0.04, "error": 0.04}}
    stats = build_stats(sim)
    assert stats["rows"][1]["value"] == "0.00"
    assert "%" not in stats["note"]


def test_unknown_theme_is_rejected():
    with pytest.raises(ValueError):
        build_spec(ALL[0], seed=1, theme="beige")


def test_invalid_scene_is_rejected_with_every_error():
    with pytest.raises(ValueError) as e:
        build_spec({"scene": "galton"}, seed=1)
    assert "title" in str(e.value) and "takeaway" in str(e.value)


def test_music_can_be_switched_off():
    spec = build_spec(ALL[0], seed=1, theme="lab", music=False)
    assert spec["music"] == {"enabled": False}


def test_new_seed_is_a_uint32():
    for _ in range(20):
        assert 0 <= new_seed() <= 0xFFFFFFFF
