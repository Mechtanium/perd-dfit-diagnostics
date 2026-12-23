"""Tests of the method wrapper in dfit_diagnostics.py, without PERD."""

import csv
import math
from pathlib import Path

import numpy as np
import pytest

import dfit_diagnostics as dd

ROOT = Path(__file__).resolve().parents[1]


def test_the_bundled_examples_read_and_interpret():
    for name in dd.EXAMPLES:
        record = dd.read_record(dd.example_csv(name))
        result = dd.interpret(record, n_bootstrap=20)
        assert result["regime"] in dd.REGIMES
        assert sum(result["regime_probs"].values()) == pytest.approx(1)
        assert result["closure_pressure_p10"] <= result["closure_pressure_psi"] <= result["closure_pressure_p90"]
        assert len(result["curve"]) > 100


def test_a_synthetic_record_round_trips_through_csv():
    record, truth = dd.synthetic_record("normal", 2.0, 3)
    again = dd.read_record(dd.record_csv(record))
    assert np.allclose(again.pressure_psi, record.pressure_psi, atol=1e-3)
    assert truth["closure_pressure_psi"] == 6800


@pytest.mark.parametrize("regime", dd.REGIMES)
def test_the_default_synthetic_records_are_classified_correctly(regime):
    record, truth = dd.synthetic_record(regime, 3.5, 7)
    result = dd.interpret(record, n_bootstrap=50)
    assert result["regime"] == regime
    assert abs(result["isip_psi"] - truth["isip_psi"]) < 50


def test_the_noise_estimate_recovers_the_gauge_noise():
    for noise in (1.0, 3.5, 8.0):
        record, _ = dd.synthetic_record("normal", noise, 11)
        falloff = dd.falloff_of(record)
        assert dd.estimate_noise(falloff.pressure_psi) == pytest.approx(noise, rel=0.15)


def test_the_regenerated_dfitbench_matches_the_published_metadata():
    cases = dd.dfitbench_cases(36)
    with open(ROOT / "data/benchmark/metadata.csv") as f:
        meta = {int(row["record_id"]): row for row in csv.DictReader(f)}
    for case in cases:
        row = meta[case.seed]
        assert row["regime"] == case.regime
        assert float(row["closure_G"]) == case.closure_G
        assert float(row["noise_psi"]) == case.noise_psi


def test_original_scoring_reproduces_the_published_predictions():
    """The published evaluation_results.csv, record by record, on 36 records spread over DFITBench."""
    with open(ROOT / "data/benchmark/evaluation_results.csv") as f:
        published = {int(row["record_id"]): row for row in csv.DictReader(f)}
    cases = dd.dfitbench_cases(36)
    for case in cases:
        result = dd.classify(case.falloff, case.noise_psi, 100, case.seed, case.closure_G)
        row = published[case.seed]
        assert result.most_likely_regime == row["predicted_regime"]
        assert result.closure_pressure_mean == pytest.approx(float(row["closure_pressure_mean"]), abs=1e-6)


def test_held_out_scoring_is_weaker_than_the_original_scoring():
    def scores(scoring):
        rows = list(dd.evaluate("held_out", scoring, 40, 20, 0))
        return {row[5]: row for row in rows if row[0] == "score"}

    original, held_out = scores("original"), scores("held_out")
    model = "Probabilistic classifier and closure picker"
    assert original[model][2] > 0.9
    assert held_out[model][2] < original[model][2]
    peak = "Peak of the semilog derivative"
    assert held_out[peak][3] < held_out[model][3]
    assert held_out["Majority class"][2] == 0.25
    assert math.isnan(held_out["Majority class"][3])


def test_the_held_out_cases_differ_from_the_presets():
    cases = dd.held_out_cases(8)
    assert [c.regime for c in cases[:4]] == list(dd.REGIMES)
    assert len({round(c.closure_G, 3) for c in cases}) == 8


@pytest.mark.parametrize(
    "table, message",
    [
        ("", "empty"),
        ("a,b\n1,2", "no column"),
        ("time_min,pressure_psi,rate_bpm\n1,2,0", "fewer than 50"),
        ("time_min,pressure_psi,rate_bpm\n" + "1,x,0\n" * 60, "no number"),
        ("time_min,pressure_psi,rate_bpm\n" + "".join(f"{i},5000,0\n" for i in range(60)), "injection"),
        ("time_min,pressure_psi,rate_bpm\n" + "".join(f"{60 - i},5000,{int(i < 5)}\n" for i in range(60)), "increase"),
    ],
)
def test_bad_tables_are_refused(table, message):
    with pytest.raises(ValueError, match=message):
        dd.read_record(table)
