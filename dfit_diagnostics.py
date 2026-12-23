"""DFIT interpretation and its evaluation, importable without PERD.

This module wraps the ``dfit`` package of Tarun Joshi for the PERD workflow. It reads a DFIT record from CSV text, runs the probabilistic leakoff classifier and the closure picker of the original, and adds the pieces needed for an honest evaluation.

- A held-out test set from the synthetic generator, with formation parameters drawn at random instead of the three presets of DFITBench.
- Held-out scoring, in which the classifier bounds its window with its own closure pick instead of the true closure G of the benchmark record.
- Two simple benchmarks, the majority class and a nearest-centroid rule on the two shape metrics of the original.
- A simple closure benchmark, the peak of the semilog derivative :math:`G\\,dP/dG`.

The method itself is unchanged. All functions take and return plain Python values or NumPy arrays.
"""

from __future__ import annotations

import csv
import io
import math
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

ROOT = Path(__file__).resolve().parent
REGIMES = ("normal", "pressure_dependent", "height_recession", "tip_extension")
EXAMPLES = {
    "normal": "data/synthetic_normal.csv",
    "pressure_dependent": "data/synthetic_pressure_dependent.csv",
    "height_recession": "data/synthetic_height_recession.csv",
    "tip_extension": "data/synthetic_tip_extension.csv",
    "well1_field_analog": "data/well1_field_analog.csv",
}
MAX_ROWS = 200_000
SCORINGS = ("held_out", "original")
DATASETS = ("held_out", "dfitbench")


# ------------------------------------------------------------------- records
@dataclass
class Record:
    """One DFIT as arrays of time in minutes, pressure in psi and rate in bbl/min."""

    time_min: np.ndarray
    pressure_psi: np.ndarray
    rate_bpm: np.ndarray


@dataclass
class Falloff:
    """The shut-in part of a DFIT, sorted by the G-function."""

    G: np.ndarray
    pressure_psi: np.ndarray
    time_min: np.ndarray
    t_pump_min: float


def read_record(table: str) -> Record:
    """Read CSV text with the columns ``time_min``, ``pressure_psi`` and ``rate_bpm``.

    A ``G`` column is ignored, because the G-function is computed again from the time. Rows need increasing time and finite numbers.
    """
    if not isinstance(table, str) or not table.strip():
        raise ValueError("The table is empty. Give CSV text with the columns time_min, pressure_psi and rate_bpm.")
    reader = csv.DictReader(io.StringIO(table.strip()))
    names = [name.strip() for name in (reader.fieldnames or [])]
    reader.fieldnames = names
    needed = ("time_min", "pressure_psi", "rate_bpm")
    missing = [name for name in needed if name not in names]
    if missing:
        raise ValueError(f"The table has no column {', '.join(missing)}. Name the columns time_min, pressure_psi and rate_bpm.")
    columns: dict[str, list[float]] = {name: [] for name in needed}
    for number, row in enumerate(reader, start=2):
        if number > MAX_ROWS + 1:
            raise ValueError(f"The table has more than {MAX_ROWS:,} rows. Resample it to fewer rows.")
        for name in needed:
            try:
                value = float(row[name])
            except (TypeError, ValueError):
                raise ValueError(f"Row {number} has no number in the column {name}. Fix or remove that row.") from None
            if not math.isfinite(value):
                raise ValueError(f"Row {number} has a value that is not finite in the column {name}. Fix or remove that row.")
            columns[name].append(value)
    record = Record(*(np.asarray(columns[name]) for name in needed))
    if len(record.time_min) < 50:
        raise ValueError("The table has fewer than 50 rows. A DFIT needs a longer pressure record.")
    if np.any(np.diff(record.time_min) <= 0):
        raise ValueError("The time in time_min must increase from row to row. Sort the rows and remove repeated times.")
    if not np.any(record.rate_bpm > 0) or record.rate_bpm[-1] > 0:
        raise ValueError("The rate_bpm column needs an injection with a rate above zero, followed by a shut-in with a rate of zero.")
    return record


def record_csv(record: Record) -> str:
    """The record as CSV text with the columns of ``read_record``."""
    out = io.StringIO()
    out.write("time_min,pressure_psi,rate_bpm\n")
    for t, p, q in zip(record.time_min, record.pressure_psi, record.rate_bpm):
        out.write(f"{t:.5f},{p:.4f},{q:.4f}\n")
    return out.getvalue()


def example_csv(name: str) -> str:
    """The CSV text of one bundled example, by its name in ``EXAMPLES``."""
    if name not in EXAMPLES:
        raise ValueError(f"The example {name!r} does not exist. Choose one of {', '.join(EXAMPLES)}.")
    return (ROOT / EXAMPLES[name]).read_text()


def synthetic_record(
    regime: str = "pressure_dependent",
    noise_psi: float = 3.5,
    seed: int = 7,
    closure_G: float = 6.0,
) -> tuple[Record, dict]:
    """A synthetic DFIT from the generator of the original, with its ground truth."""
    from dfit.synthetic import generate_dfit

    if regime not in REGIMES:
        raise ValueError(f"The regime {regime!r} does not exist. Choose one of {', '.join(REGIMES)}.")
    d = generate_dfit(
        regime=regime, isip_psi=8000, closure_pressure_psi=6800, closure_G=closure_G, noise_psi=noise_psi, seed=seed
    )
    return Record(d.time_min, d.pressure_psi, d.rate_bpm), d.truth


def falloff_of(record: Record) -> Falloff:
    """The shut-in data with the G-function of Nolte for high leakoff, as in ``dfit.analyze_dfit``."""
    from dfit.gfunction import ALPHA_HIGH_LEAKOFF, G_from_time

    pumping = np.where(record.rate_bpm > 0)[0]
    t_pump = float(record.time_min[pumping[-1]])
    G = G_from_time(record.time_min, t_pump, ALPHA_HIGH_LEAKOFF)
    keep = np.isfinite(G) & (record.rate_bpm <= 0)
    order = np.argsort(G[keep])
    falloff = Falloff(G[keep][order], record.pressure_psi[keep][order], record.time_min[keep][order], t_pump)
    if len(falloff.G) < 30:
        raise ValueError("The shut-in has fewer than 30 rows. The falloff needs a longer record.")
    return falloff


def estimate_noise(pressure_psi: np.ndarray) -> float:
    """The gauge noise in psi, from the median absolute second difference of the pressure.

    For white noise of standard deviation :math:`\\sigma` on a smooth curve, the second difference has the standard deviation :math:`\\sigma\\sqrt{6}`, and the median absolute value of a normal variable is :math:`0.6745` times its standard deviation.
    """
    second = np.diff(np.asarray(pressure_psi, dtype=float), 2)
    if len(second) == 0:
        return 0.0
    return float(np.median(np.abs(second - np.median(second))) / 0.6745 / math.sqrt(6))


# ----------------------------------------------------------------- the method
def derivative_peak_closure(falloff: Falloff, smooth: int = 5) -> tuple[float, float]:
    """The benchmark closure pick, at the maximum of the semilog derivative, as closure G and pressure."""
    from dfit.derivatives import semilog_derivative

    sgd = semilog_derivative(falloff.G, falloff.pressure_psi, smooth=smooth)
    valid = (falloff.G > 0) & np.isfinite(sgd)
    index = int(np.argmax(np.where(valid, sgd, -np.inf)))
    return float(falloff.G[index]), float(falloff.pressure_psi[index])


def classify(
    falloff: Falloff,
    noise_psi: float,
    n_bootstrap: int,
    seed: int,
    closure_G_bound: float | None = None,
):
    """The probabilistic classifier of the original, ``dfit.probabilistic.probabilistic_classify``."""
    from dfit.probabilistic import probabilistic_classify

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return probabilistic_classify(
            falloff.G,
            falloff.pressure_psi,
            noise_psi=noise_psi,
            n_bootstrap=n_bootstrap,
            closure_G_bound=closure_G_bound,
            seed=seed,
        )


def shape_metrics(falloff: Falloff, closure_G_bound: float | None) -> tuple[float, float]:
    """The normalized area and the intercept ratio of ``dfit.classify_leakoff``, the two features of the classifier."""
    from dfit.closure import pick_closure
    from dfit.leakoff import classify_leakoff

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        if closure_G_bound is None:
            closure_G_bound = pick_closure(falloff.G, falloff.pressure_psi).closure_G
        result = classify_leakoff(falloff.G, falloff.pressure_psi, closure_G=closure_G_bound)
    return result.normalized_area, result.intercept_ratio


def interpret(
    record: Record,
    noise_psi: float = 0.0,
    n_bootstrap: int = 200,
    seed: int = 42,
    known_closure_G: float = 0.0,
) -> dict:
    """A full interpretation of one DFIT, as a dictionary of plain values.

    ``noise_psi`` of zero estimates the gauge noise from the data. ``known_closure_G`` of zero lets the method pick closure itself, and a positive value bounds the classification window with a closure G that the analyst knows.
    """
    from dfit.closure import pick_closure
    from dfit.derivatives import semilog_derivative
    from dfit.workflow import analyze_dfit

    falloff = falloff_of(record)
    noise = noise_psi if noise_psi > 0 else max(estimate_noise(falloff.pressure_psi), 0.1)
    bound = known_closure_G if known_closure_G > 0 else None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        full = analyze_dfit(record.time_min, record.pressure_psi, record.rate_bpm)
        single = pick_closure(falloff.G, falloff.pressure_psi, t=falloff.time_min)
    prob = classify(falloff, noise, n_bootstrap, seed, bound)
    peak_G, peak_p = derivative_peak_closure(falloff)
    sgd = semilog_derivative(falloff.G, falloff.pressure_psi)
    return {
        "noise_psi": noise,
        "noise_estimated": noise_psi <= 0,
        "t_pump_min": falloff.t_pump_min,
        "isip_psi": full.isip_psi,
        "regime": prob.most_likely_regime,
        "regime_probs": {name: prob.regime_probs[name] for name in REGIMES},
        "entropy": prob.regime_entropy,
        "closure_G": prob.closure_G_mean,
        "closure_G_p10": prob.closure_G_p10,
        "closure_G_p90": prob.closure_G_p90,
        "closure_pressure_psi": prob.closure_pressure_mean,
        "closure_pressure_p10": prob.closure_pressure_p10,
        "closure_pressure_p90": prob.closure_pressure_p90,
        "single_closure_G": single.closure_G,
        "single_closure_pressure_psi": single.closure_pressure,
        "closure_note": single.note,
        "peak_closure_G": peak_G,
        "peak_closure_pressure_psi": peak_p,
        "net_pressure_psi": full.isip_psi - prob.closure_pressure_mean,
        "after_closure_regime": full.after_closure_regime,
        "pore_pressure_psi": full.pore_pressure_psi,
        "n_bootstrap": prob.n_bootstrap,
        "curve": [(float(g), float(p), float(s)) for g, p, s in zip(falloff.G, falloff.pressure_psi, sgd)],
    }


# ---------------------------------------------------------------- evaluation
@dataclass
class Case:
    """One labelled synthetic DFIT for the evaluation."""

    falloff: Falloff
    regime: str
    closure_G: float
    closure_pressure_psi: float
    noise_psi: float
    seed: int


def _case(d, noise_psi: float, seed: int) -> Case:
    G = d.G[np.isfinite(d.G)]
    p = d.pressure_psi[np.isfinite(d.G)]
    t = d.time_min[np.isfinite(d.G)]
    order = np.argsort(G)
    falloff = Falloff(G[order], p[order], t[order], d.truth["t_pump_min"])
    return Case(falloff, d.truth["regime"], d.truth["closure_G"], d.truth["closure_pressure_psi"], noise_psi, seed)


def dfitbench_cases(n_records: int = 1008) -> list[Case]:
    """Cases of DFITBench, regenerated with ``dfit.benchmark.generate_benchmark`` and spread evenly over its 1,008 records.

    The records match the published file ``data/benchmark/records.jsonl``, which therefore stays unread.
    """
    from dfit.benchmark import FORMATION_PRESETS, FORMATIONS, NOISE_LABELS, NOISE_LEVELS
    from dfit.synthetic import generate_dfit

    if not 1 <= n_records <= 1008:
        raise ValueError("DFITBench has 1,008 records. Choose between 1 and 1008.")
    chosen = set(np.linspace(0, 1007, n_records).round().astype(int).tolist())
    cases, record_id = [], 0
    for regime in REGIMES:
        for formation in FORMATIONS:
            for noise_label in NOISE_LABELS:
                for _ in range(28):
                    if record_id in chosen:
                        noise = NOISE_LEVELS[noise_label]
                        d = generate_dfit(regime=regime, noise_psi=noise, seed=record_id, **FORMATION_PRESETS[formation])
                        cases.append(_case(d, noise, record_id))
                    record_id += 1
    return cases


def held_out_cases(n_records: int = 200, seed: int = 12345) -> list[Case]:
    """New synthetic DFITs with random formation parameters, cycling through the four regimes.

    The classifier of the original was calibrated on the generator at fixed presets. These cases draw the closure G, the pressures, the pump time, the length of the record and the gauge noise from wide ranges and fresh seeds.
    """
    from dfit.synthetic import generate_dfit

    if not 4 <= n_records <= 5000:
        raise ValueError("The held-out set needs between 4 and 5000 records.")
    rng = np.random.default_rng(seed)
    cases = []
    for i in range(n_records):
        closure_G = rng.uniform(3, 12)
        isip = rng.uniform(5000, 10000)
        closure_p = isip - rng.uniform(500, 1600)
        noise = rng.uniform(1, 8)
        record_seed = int(rng.integers(1_000_000_000))
        d = generate_dfit(
            regime=REGIMES[i % 4],
            t_pump_min=rng.uniform(2, 10),
            isip_psi=isip,
            closure_pressure_psi=closure_p,
            closure_G=closure_G,
            reservoir_pressure_psi=closure_p - rng.uniform(800, 1800),
            n_points=int(rng.integers(800, 1500)),
            G_max=closure_G * rng.uniform(2.5, 4.5),
            noise_psi=noise,
            seed=record_seed,
        )
        cases.append(_case(d, noise, record_seed))
    return cases


def training_cases() -> list[Case]:
    """Training data for the nearest-centroid benchmark, from the DFITBench presets with seeds that DFITBench does not use."""
    from dfit.benchmark import FORMATION_PRESETS, FORMATIONS, NOISE_LEVELS
    from dfit.synthetic import generate_dfit

    cases, seed = [], 900_000
    for regime in REGIMES:
        for formation in FORMATIONS:
            for noise in NOISE_LEVELS.values():
                for _ in range(3):
                    d = generate_dfit(regime=regime, noise_psi=noise, seed=seed, **FORMATION_PRESETS[formation])
                    cases.append(_case(d, noise, seed))
                    seed += 1
    return cases


class NearestCentroid:
    """A nearest-centroid rule on the two shape metrics, scaled by their standard deviations."""

    def __init__(self, features: np.ndarray, labels: list[str]):
        self.scale = features.std(axis=0) + 1e-9
        self.centroids = {name: features[np.array(labels) == name].mean(axis=0) / self.scale for name in REGIMES}

    def predict(self, feature: tuple[float, float]) -> str:
        x = np.asarray(feature) / self.scale
        return min(self.centroids, key=lambda name: float(np.sum((x - self.centroids[name]) ** 2)))


def fit_centroids(scoring: str) -> NearestCentroid:
    """The nearest-centroid benchmark, fitted with the same closure bound as the scoring."""
    cases = training_cases()
    features = np.array([shape_metrics(c.falloff, c.closure_G if scoring == "original" else None) for c in cases])
    return NearestCentroid(features, [c.regime for c in cases])


def evaluate(
    dataset: str = "held_out",
    scoring: str = "held_out",
    n_records: int = 200,
    n_bootstrap: int = 50,
    seed: int = 0,
) -> Iterator[tuple]:
    """Score the classifier, the closure picker and the benchmarks, one case at a time.

    ``scoring="original"`` follows ``dfit.probabilistic.evaluate_on_benchmark``, which bounds the window with the true closure G and passes the true gauge noise. ``scoring="held_out"`` gives the method neither and estimates the noise from the data. The bootstrap of a case starts from its record seed plus ``seed``, so ``seed=0`` repeats the bootstrap of the original.

    The answers are ``("case", number, model correct, centroid correct, 0, true regime, predicted regime)`` per case, then ``("score", rank, accuracy, closure MAE in psi, closure bias in psi, method, "")`` per method.
    """
    if dataset not in DATASETS:
        raise ValueError(f"The dataset {dataset!r} does not exist. Choose one of {', '.join(DATASETS)}.")
    if scoring not in SCORINGS:
        raise ValueError(f"The scoring {scoring!r} does not exist. Choose one of {', '.join(SCORINGS)}.")
    cases = dfitbench_cases(n_records) if dataset == "dfitbench" else held_out_cases(n_records)
    centroids = fit_centroids(scoring)
    model_ok, centroid_ok, model_err, peak_err = [], [], [], []
    for number, case in enumerate(cases, start=1):
        original = scoring == "original"
        noise = case.noise_psi if original else max(estimate_noise(case.falloff.pressure_psi), 0.1)
        bound = case.closure_G if original else None
        result = classify(case.falloff, noise, n_bootstrap, case.seed + seed, bound)
        predicted = result.most_likely_regime
        centroid = centroids.predict(shape_metrics(case.falloff, bound))
        model_ok.append(predicted == case.regime)
        centroid_ok.append(centroid == case.regime)
        model_err.append(result.closure_pressure_mean - case.closure_pressure_psi)
        peak_err.append(derivative_peak_closure(case.falloff)[1] - case.closure_pressure_psi)
        yield "case", number, float(model_ok[-1]), float(centroid_ok[-1]), 0.0, case.regime, predicted
    nan = float("nan")
    regimes = [case.regime for case in cases]
    model_err_a, peak_err_a = np.array(model_err), np.array(peak_err)
    scores = [
        ("Probabilistic classifier and closure picker", float(np.mean(model_ok)), float(np.mean(np.abs(model_err_a))), float(np.mean(model_err_a))),
        ("Nearest centroid on the shape metrics", float(np.mean(centroid_ok)), nan, nan),
        ("Majority class", max(regimes.count(name) for name in REGIMES) / len(regimes), nan, nan),
        ("Peak of the semilog derivative", nan, float(np.mean(np.abs(peak_err_a))), float(np.mean(peak_err_a))),
    ]
    for rank, (name, accuracy, mae, bias) in enumerate(scores, start=1):
        yield "score", rank, accuracy, mae, bias, name, ""
