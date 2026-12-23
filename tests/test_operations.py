"""Tests of the operations in workflow.py."""

import asyncio

import pytest

import dfit_diagnostics as dd
import workflow


def collect(stream):
    async def run():
        return [item async for item in stream]

    return asyncio.run(run())


def test_the_operations_are_registered():
    assert sorted(workflow.workflow.ops) == ["evaluate", "interpret", "synthetic_dfit"]


def test_synthetic_dfit_gives_a_table_for_interpret():
    table = asyncio.run(workflow.synthetic_dfit(regime="height_recession", noise_psi=2.0, seed=5))
    assert table.startswith("time_min,pressure_psi,rate_bpm")
    rows = collect(workflow.interpret(table=table, n_bootstrap=30))
    assert next(row for row in rows if row[0] == "regime")[4] == "height_recession"


def test_interpret_streams_rows_of_the_declared_types():
    rows = collect(workflow.interpret(n_bootstrap=20))
    types = workflow.workflow.ops["interpret"].output_item_types
    assert all(tuple(type(v) for v in row) == types for row in rows)
    kinds = [row[0] for row in rows]
    assert kinds.count("probability") == 4 and kinds.count("regime") == 1 and kinds.count("closure") == 4
    assert kinds.count("curve") > 100 and kinds[-1] == "note"
    values = {row[4]: row[1] for row in rows if row[0] == "value"}
    assert values["n_bootstrap"] == 20 and values["isip_psi"] > values["net_pressure_psi"] > 0


def test_a_known_closure_changes_the_classification_window():
    table = dd.record_csv(dd.synthetic_record("pressure_dependent", 3.5, 7)[0])
    free = collect(workflow.interpret(table=table, n_bootstrap=20))
    fixed = collect(workflow.interpret(table=table, n_bootstrap=20, known_closure_G=6.0))
    probability = lambda rows: [row[2] for row in rows if row[0] == "probability"]
    assert probability(free) != probability(fixed)


def test_evaluate_streams_cases_then_scores():
    rows = collect(workflow.evaluate(n_records=8, n_bootstrap=10))
    types = workflow.workflow.ops["evaluate"].output_item_types
    assert all(tuple(type(v) for v in row) == types for row in rows)
    assert [row[1] for row in rows if row[0] == "case"] == list(range(1, 9))
    assert [row[1] for row in rows if row[0] == "score"] == [1, 2, 3, 4]


def test_interpret_repeats_itself_for_one_seed():
    first, second = (collect(workflow.interpret(n_bootstrap=20, seed=3)) for _ in range(2))
    assert repr(first) == repr(second)


@pytest.mark.parametrize(
    "call, message",
    [
        (lambda: workflow.interpret(example="well9"), "example"),
        (lambda: workflow.interpret(n_bootstrap=1), "n_bootstrap"),
        (lambda: workflow.interpret(noise_psi=float("nan")), "noise_psi"),
        (lambda: workflow.interpret(table="a,b\n1,2"), "no column"),
        (lambda: workflow.evaluate(dataset="field"), "dataset"),
        (lambda: workflow.evaluate(scoring="test"), "scoring"),
        (lambda: workflow.evaluate(n_records=2), "n_records"),
    ],
)
def test_bad_arguments_are_refused(call, message):
    with pytest.raises(ValueError, match=message):
        collect(call())


def test_synthetic_dfit_refuses_an_unknown_regime():
    with pytest.raises(ValueError, match="regime"):
        asyncio.run(workflow.synthetic_dfit(regime="fissure"))


def test_an_error_in_the_thread_reaches_the_caller():
    def failing():
        yield 1
        raise ValueError("broken")

    with pytest.raises(ValueError, match="broken"):
        collect(workflow._from_thread(failing()))


def test_importing_the_workflow_loads_neither_the_method_nor_data():
    import subprocess
    import sys
    from pathlib import Path

    code = "import sys, workflow; assert 'dfit' not in sys.modules and 'pandas' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], check=True)
