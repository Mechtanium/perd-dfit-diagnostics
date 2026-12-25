"""DFIT pressure diagnostics as a PERD workflow.

Three operations serve the toolkit of Tarun Joshi. ``synthetic_dfit`` makes a test record with a known answer. ``interpret`` classifies the leakoff regime of one DFIT, picks fracture closure with its uncertainty and reports ISIP and net pressure. ``evaluate`` scores the classifier and the closure picker against simple benchmarks on synthetic data with a known answer. The method lives in the ``dfit`` package and in ``dfit_diagnostics.py``.
"""

from __future__ import annotations

import asyncio
import math
import threading
from typing import Any, AsyncIterator, Iterator

from perd_worker import WorkflowData, WorkflowStreamOutput, workflow

import dfit_diagnostics as dd
from user_files import table_of


def _check(name: str, value: float, low: float, high: float) -> None:
    if not (isinstance(value, (int, float)) and math.isfinite(value) and low <= value <= high):
        raise ValueError(f"{name} must lie between {low} and {high}, not {value}.")


async def _from_thread(items: Iterator[Any]) -> AsyncIterator[Any]:
    """Run a blocking iterator in a thread, so the worker stays responsive.

    The thread stops at its next item after the caller cancels the job.
    """
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Any] = asyncio.Queue()
    cancelled = threading.Event()
    finished = object()

    def work() -> None:
        try:
            for item in items:
                if cancelled.is_set():
                    return
                loop.call_soon_threadsafe(queue.put_nowait, item)
        finally:
            if not cancelled.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, finished)

    task = asyncio.ensure_future(asyncio.to_thread(work))
    try:
        while (item := await queue.get()) is not finished:
            yield item
        await task  # raises the error of the thread, if any
    finally:
        cancelled.set()


@workflow.unary
async def synthetic_dfit(
    regime: str = "pressure_dependent",
    noise_psi: float = 3.5,
    closure_G: float = 6.0,
    seed: int = 7,
) -> str:
    """Make a synthetic DFIT with the generator of the original, as CSV text.

    ``regime`` is ``normal``, ``pressure_dependent``, ``height_recession`` or ``tip_extension``. The true ISIP is 8,000 psi, the true closure pressure 6,800 psi and the true closure G the value of ``closure_G``. The CSV text has the columns time_min, pressure_psi and rate_bpm, and it is a valid ``table`` for ``interpret``.
    """
    if regime not in dd.REGIMES:
        raise ValueError(f"regime must be one of {', '.join(dd.REGIMES)}, not {regime!r}.")
    _check("noise_psi", noise_psi, 0, 50)
    _check("closure_G", closure_G, 2, 15)
    _check("seed", seed, 0, 2**31 - 1)

    def make() -> str:
        record, _ = dd.synthetic_record(regime, noise_psi, seed, closure_G)
        return dd.record_csv(record)

    return await asyncio.to_thread(make)


def _interpret_rows(result: dict) -> Iterator[tuple]:
    for G, p, s in result["curve"]:
        yield "curve", G, p, s, ""
    for name in dd.REGIMES:
        yield "probability", float(dd.REGIMES.index(name)), result["regime_probs"][name], 0.0, name
    yield "regime", result["entropy"], 0.0, 0.0, result["regime"]
    yield "closure", result["closure_G"], result["closure_pressure_psi"], result["closure_pressure_p10"], "bootstrap mean"
    yield "closure", result["closure_G_p90"], result["closure_pressure_p90"], result["closure_G_p10"], "bootstrap P90"
    yield "closure", result["single_closure_G"], result["single_closure_pressure_psi"], 0.0, "single pick"
    yield "closure", result["peak_closure_G"], result["peak_closure_pressure_psi"], 0.0, "derivative peak benchmark"
    pore = result["pore_pressure_psi"]
    for name, value in (
        ("isip_psi", result["isip_psi"]),
        ("net_pressure_psi", result["net_pressure_psi"]),
        ("noise_psi", result["noise_psi"]),
        ("t_pump_min", result["t_pump_min"]),
        ("pore_pressure_psi", float("nan") if pore is None else float(pore)),
        ("n_bootstrap", float(result["n_bootstrap"])),
    ):
        yield "value", float(value), 0.0, 0.0, name
    yield "note", 0.0, 0.0, 0.0, f"After-closure regime: {result['after_closure_regime']}. {result['closure_note']}"


@workflow.output_stream
async def interpret(
    table: str = "",
    example: str = "pressure_dependent",
    noise_psi: float = 0.0,
    n_bootstrap: int = 200,
    known_closure_G: float = 0.0,
    seed: int = 42,
    data: WorkflowData = None,
) -> WorkflowStreamOutput[str, float, float, float, str]:
    """Interpret one DFIT with the probabilistic classifier and the closure picker of the original.

    ``table`` is CSV text with the columns time_min (minutes from the start of injection), pressure_psi and rate_bpm, with a rate above zero during the injection and zero during the shut-in. Empty, it stands for the bundled example named by ``example``, one of ``normal``, ``pressure_dependent``, ``height_recession``, ``tip_extension`` and ``well1_field_analog``. A ``noise_psi`` of zero estimates the gauge noise from the data. A ``known_closure_G`` of zero lets the method pick closure, and a positive value bounds the classification window with a closure that the analyst knows.

    The answers are rows of five fields, and field 0 names their kind.

    - ``("curve", G, pressure, G dP/dG, "")`` for the shut-in data
    - ``("probability", index, probability, 0, regime)`` for the four regimes
    - ``("regime", entropy, 0, 0, most likely regime)``
    - ``("closure", G, pressure, extra, method)``, where extra is the P10 pressure for the bootstrap mean and the P10 G for the bootstrap P90
    - ``("value", number, 0, 0, name)`` for ISIP, net pressure, noise, pump time, pore pressure and the bootstrap count
    - ``("note", 0, 0, 0, text)``

    ``data`` is a file with the same columns from PERD's file manager and takes the place of ``table``.
    """
    table = await asyncio.to_thread(table_of, table, data)
    if example not in dd.EXAMPLES:
        raise ValueError(f"example must be one of {', '.join(dd.EXAMPLES)}, not {example!r}.")
    _check("noise_psi", noise_psi, 0, 100)
    _check("n_bootstrap", n_bootstrap, 10, 2000)
    _check("known_closure_G", known_closure_G, 0, 1000)
    _check("seed", seed, 0, 2**31 - 1)

    def work() -> Iterator[tuple]:
        text = table if table.strip() else dd.example_csv(example)
        record = dd.read_record(text)
        result = dd.interpret(record, noise_psi, n_bootstrap, seed, known_closure_G)
        yield from _interpret_rows(result)

    async for row in _from_thread(work()):
        yield row


@workflow.output_stream
async def evaluate(
    dataset: str = "held_out",
    scoring: str = "held_out",
    n_records: int = 100,
    n_bootstrap: int = 50,
    seed: int = 0,
) -> WorkflowStreamOutput[str, int, float, float, float, str, str]:
    """Score the classifier and the closure picker on synthetic DFITs with a known answer.

    ``dataset`` is ``held_out``, new records with random formation parameters, or ``dfitbench``, the 1,008 records of the original benchmark, spread evenly when ``n_records`` is smaller. ``scoring`` is ``held_out``, in which the method picks closure itself and estimates the gauge noise, or ``original``, in which it receives the true closure G and the true noise, as in the published evaluation. With ``dfitbench``, ``original``, 1,008 records, 100 bootstrap draws and seed 0, the result repeats the published table.

    The answers are ``("case", number, model correct, centroid correct, 0, true regime, predicted regime)`` per record, then ``("score", rank, accuracy, closure MAE in psi, closure bias in psi, method, "")`` for the model and the benchmarks.
    """
    if dataset not in dd.DATASETS:
        raise ValueError(f"dataset must be one of {', '.join(dd.DATASETS)}, not {dataset!r}.")
    if scoring not in dd.SCORINGS:
        raise ValueError(f"scoring must be one of {', '.join(dd.SCORINGS)}, not {scoring!r}.")
    _check("n_records", n_records, 4, 1008)
    _check("n_bootstrap", n_bootstrap, 10, 1000)
    _check("seed", seed, 0, 2**31 - 1)
    async for row in _from_thread(dd.evaluate(dataset, scoring, n_records, n_bootstrap, seed)):
        yield row
