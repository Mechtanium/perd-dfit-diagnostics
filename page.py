"""The page of the DFIT pressure diagnostics workflow, with the data and settings on the left.

The Interpretation tab runs ``interpret`` on one DFIT and shows the derivative-peak benchmark beside the closure pick of the method. The Evaluation tab runs ``evaluate`` and compares the classifier with simple benchmarks on synthetic records with a known answer.
"""

import perdlit as pl

import dfit_diagnostics as dd
from user_files import read_once
from workflow import evaluate, interpret

SOURCES = ["Synthetic DFIT", "Bundled example", "My file"]
EXAMPLE_NAMES = {
    "pressure_dependent": "Pressure-dependent leakoff (synthetic)",
    "normal": "Normal leakoff (synthetic)",
    "height_recession": "Height recession (synthetic)",
    "tip_extension": "Tip extension (synthetic)",
    "well1_field_analog": "Well 1 field analog (synthetic)",
}


def run_line(run: pl.Run, idle: str) -> None:
    """The state of a run in words."""
    if run.state == "running":
        pl.caption("Running. The results fill in as the answers arrive.")
    elif run.state == "error":
        pl.markdown(f"**The run failed.** `{run.error}`")
    elif run.state == "done" and run.started_at and run.finished_at:
        pl.caption(f"Finished in {run.finished_at - run.started_at:.0f} s.")
    elif run.state == "detached":
        pl.caption("The page restarted during this run. Run it again for its results.")
    else:
        pl.caption(idle)


# --------------------------------------------------------------------- sidebar
table, data, example, truth, problem = "", None, "pressure_dependent", None, None
with pl.sidebar:
    pl.header("DFIT record")
    source = pl.radio("Source", SOURCES, key="source")
    if source == "Bundled example":
        label = pl.selectbox("Example", list(EXAMPLE_NAMES.values()), key="example")
        example = next(name for name, text in EXAMPLE_NAMES.items() if text == label)
        pl.caption("The bundled files come from the generator of the original. Their names give the regime they were built with, and their other true values are not recorded.")
    elif source == "Synthetic DFIT":
        regime = pl.selectbox("True leakoff regime", list(dd.REGIMES), index=1, key="syn_regime")
        syn_noise = pl.number_input("Gauge noise (psi)", 0.0, 50.0, 3.5, 0.5, key="syn_noise")
        syn_closure = pl.number_input("True closure G", 2.0, 15.0, 6.0, 0.5, key="syn_closure")
        syn_seed = pl.number_input("Record seed", 0, 2**31 - 1, 7, 1, key="syn_seed")
        record, truth = dd.synthetic_record(regime, float(syn_noise), int(syn_seed), float(syn_closure))
        table = dd.record_csv(record)
    else:
        data = pl.get_data(
            "DFIT record",
            type="json",
            key="data",
            help="A list of records with the fields time_min, pressure_psi and rate_bpm, with a rate above zero during injection and zero during the shut-in. tools/to_json.py in the workflow's repository makes one from a CSV file.",
        )
        if data is not None:
            _, problem = read_once(pl.session_state, data, dd.read_record)

    pl.header("Interpretation")
    noise = pl.number_input(
        "Gauge noise (psi)", 0.0, 100.0, 0.0, 0.5, key="noise", help="Zero estimates the noise from the data."
    )
    n_bootstrap = pl.number_input("Bootstrap draws", 10, 2000, 200, 10, key="n_bootstrap")
    known_closure = pl.number_input(
        "Known closure G",
        0.0,
        1000.0,
        0.0,
        0.5,
        key="known_closure",
        help="Zero lets the method pick closure. A positive value bounds the classification window with a closure from another analysis.",
    )
    seed = pl.number_input("Bootstrap seed", 0, 2**31 - 1, 42, 1, key="seed")

# ------------------------------------------------------------------------ page
pl.title("DFIT pressure diagnostics")
pl.markdown(
    "Interpretation of a **diagnostic fracture injection test** from its pressure falloff. The method classifies the "
    "leakoff regime from the shape of the semilog derivative $G\\,dP/dG$, picks fracture closure and estimates the "
    "uncertainty of both by a noise bootstrap."
)
pl.markdown(
    "**Read the results with care.** On held-out synthetic data the automatic closure pick misses the true closure "
    "pressure by about 590 psi on average, and the simple derivative-peak benchmark misses it by about 190 psi. "
    "Without a known closure G the regime is right for about half of the records. The Evaluation tab shows the numbers."
)
if problem:
    pl.markdown(f"**The file cannot be used.** {problem}")

interpret_tab, evaluate_tab = pl.tabs(["Interpretation", "Evaluation"], key="tabs")

with interpret_tab:
    run = pl.button(
        "Interpret",
        callable=interpret,
        kwargs={
            **({"table": table} if data is None else {"data": data}),
            "example": example,
            "noise_psi": noise,
            "n_bootstrap": n_bootstrap,
            "known_closure_G": known_closure,
            "seed": seed,
        },
        key="interpret",
        disabled=bool(problem) or (source == "My file" and data is None),
    )
    run_line(run, "An interpretation with 200 bootstrap draws takes under a second.")

    columns = pl.columns(4)
    columns[0].metric("Leakoff regime", run, field=4, where=(0, "regime"))
    columns[1].metric("Closure pressure, method (psi)", run, field=2, fmt=",.0f", where=[(0, "closure"), (4, "bootstrap mean")])
    columns[2].metric(
        "Closure pressure, derivative peak (psi)", run, field=2, fmt=",.0f", where=[(0, "closure"), (4, "derivative peak benchmark")]
    )
    columns[3].metric("ISIP (psi)", run, field=1, fmt=",.0f", where=[(0, "value"), (4, "isip_psi")])
    if truth:
        pl.caption(
            f"Ground truth of the synthetic record: {truth['regime']} leakoff, closure G {truth['closure_G']:.1f}, "
            f"closure pressure {truth['closure_pressure_psi']:,.0f} psi, ISIP {truth['isip_psi']:,.0f} psi."
        )
    pl.caption(
        "The derivative-peak benchmark takes closure at the maximum of $G\\,dP/dG$. A useful closure pick has to come closer to the truth than this benchmark."
    )

    pl.subheader("G-function plot")
    left, right = pl.columns(2)
    with left:
        pl.line_chart(
            run, x=1, y=[3], where=(0, "curve"), labels=["G", "G dP/dG (psi)"], legend=["G dP/dG"], height=300, key="sgd"
        )
    with right:
        pl.line_chart(
            run, x=1, y=[2], where=(0, "curve"), labels=["G", "Pressure (psi)"], legend=["Pressure"], height=300, key="pressure"
        )

    pl.subheader("Regime probabilities and closure picks")
    left, right = pl.columns(2)
    with left:
        pl.feed(
            run,
            fields=[4, 2],
            labels=["Regime", "Probability"],
            where=(0, "probability"),
            height=180,
            key="probabilities",
            empty="The probabilities appear after the run.",
        )
    with right:
        pl.feed(
            run,
            fields=[4, 1, 2],
            labels=["Pick", "G", "Pressure (psi)"],
            where=(0, "closure"),
            height=180,
            key="closures",
            empty="The closure picks appear after the run.",
        )
    pl.feed(
        run,
        fields=[4, 1],
        labels=["Quantity", "Value"],
        where=(0, "value"),
        height=220,
        key="values",
        empty="ISIP, net pressure and the noise estimate appear after the run.",
    )
    pl.feed(run, fields=[4], labels=["Note"], where=(0, "note"), height=100, key="notes", empty="")

with evaluate_tab:
    pl.markdown(
        "The evaluation runs the method on synthetic records with a known answer. **Held-out scoring** lets the method "
        "pick closure and estimate the gauge noise. **Original scoring** hands it the true closure G and the true noise, "
        "as in the published DFITBench table. The held-out dataset draws the formation parameters at random, while "
        "DFITBench repeats three presets."
    )
    a, b, c, d, e = pl.columns(5)
    dataset = a.selectbox("Dataset", list(dd.DATASETS), key="dataset")
    scoring = b.selectbox("Scoring", list(dd.SCORINGS), key="scoring")
    n_records = c.number_input("Records", 4, 1008, 100, 4, key="n_records")
    eval_bootstrap = d.number_input("Bootstrap draws", 10, 1000, 50, 10, key="eval_bootstrap")
    eval_seed = e.number_input("Seed", 0, 2**31 - 1, 0, 1, key="eval_seed")
    scored = pl.button(
        "Evaluate",
        callable=evaluate,
        kwargs={
            "dataset": dataset,
            "scoring": scoring,
            "n_records": n_records,
            "n_bootstrap": eval_bootstrap,
            "seed": eval_seed,
        },
        key="evaluate",
    )
    run_line(scored, "100 records with 50 bootstrap draws take about 5 s. The full DFITBench with 100 draws takes about a minute.")
    pl.progress(scored, total=n_records, field=1, where=(0, "case"))
    columns = pl.columns(4)
    columns[0].metric("Accuracy, method", scored, field=2, fmt=".1%", where=[(0, "score"), (1, 1)])
    columns[1].metric("Accuracy, nearest centroid", scored, field=2, fmt=".1%", where=[(0, "score"), (1, 2)])
    columns[2].metric("Closure MAE, method (psi)", scored, field=3, fmt=",.0f", where=[(0, "score"), (1, 1)])
    columns[3].metric("Closure MAE, derivative peak (psi)", scored, field=3, fmt=",.0f", where=[(0, "score"), (1, 4)])
    pl.feed(
        scored,
        fields=[5, 2, 3, 4],
        labels=["Method", "Accuracy", "Closure MAE (psi)", "Closure bias (psi)"],
        where=(0, "score"),
        height=200,
        key="scores",
        empty="The scores appear after the last record.",
    )
    pl.subheader("Measured results")
    pl.markdown(
        "| Setting | Method accuracy | Nearest centroid | Majority class | Method closure MAE | Derivative peak MAE |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| DFITBench, original scoring, 1,008 records | 96.1 % | 95.4 % | 25 % | 783 psi | 210 psi |\n"
        "| DFITBench, held-out scoring, 1,008 records | 25.0 % | 64.5 % | 25 % | 783 psi | 210 psi |\n"
        "| Held-out data, original scoring, 200 records | 98.0 % | 97.0 % | 25 % | 587 psi | 193 psi |\n"
        "| Held-out data, held-out scoring, 200 records, three seeds | 48.5 to 49.0 % | 32.0 % | 25 % | 586 to 587 psi | 193 psi |\n"
    )
    pl.caption(
        "The published DFITBench accuracy is 100 %, 98 % and 89 % at 1.0, 3.5 and 8.0 psi of noise. The workflow repeats it as 100.0 %, 98.5 % and 89.9 %, a mean of 96.1 %."
    )
