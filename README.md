# DFIT pressure diagnostics

This [PERD](https://perd.app) workflow interprets a diagnostic fracture injection test (DFIT) from its pressure falloff. It adapts the [dfit-pressure-diagnostics toolkit](https://github.com/tarunjoshi03/dfit-pressure-diagnostics) of Tarun Joshi, version 2.0.0, developed at the Harold Vance Department of Petroleum Engineering of Texas A&M University. The original README is in [docs/UPSTREAM_README.md](docs/UPSTREAM_README.md), and the `dfit` package, the notebooks and the data keep their folders.

## Method

A DFIT pumps a small volume of fluid into a formation, shuts the well in and records the pressure decline. The toolkit maps the shut-in time onto the G-function of Nolte and examines the semilog derivative $G\,dP/dG$. Its shape relative to a straight line through the origin indicates one of four leakoff regimes after Barree and co-authors, namely normal leakoff, pressure-dependent leakoff, fracture-height recession and fracture-tip extension. The closure picker fits that line to the early part of the curve and takes closure where the derivative falls persistently below it. The probabilistic classifier repeats the classification and the closure pick on 200 copies of the record with added gauge noise, and it reports regime probabilities and the P10 to P90 range of the closure pick.

## Operations

| Operation | Purpose | Answers |
| --- | --- | --- |
| `synthetic_dfit` | Makes a synthetic DFIT with the generator of the original | CSV text with a known answer |
| `interpret` | Classifies the leakoff regime and picks closure for one DFIT | A stream of the G-function curve, the regime probabilities, the closure picks, ISIP and net pressure |
| `evaluate` | Scores the method and simple benchmarks on synthetic DFITs | A stream of per-record results, then the accuracy and the closure error of each method |

The page runs `interpret` and `evaluate`, plots the G-function curves and places the derivative-peak benchmark beside the closure pick of the method.

## Input data

The page opens with a synthetic DFIT from the generator, with its ground truth beside the results. Five bundled synthetic records are also available. Other tests need a table with the columns below, in time order.

| Column | Content |
| --- | --- |
| `time_min` | Time from the start of injection, in minutes |
| `pressure_psi` | Bottomhole pressure, in psi |
| `rate_bpm` | Injection rate, in barrels per minute, above zero during injection and zero during the shut-in |

The pumping time is the time of the last row with a rate above zero. The gauge noise for the bootstrap is estimated from the data unless it is given.

## A file of your own

On the page, choose **My file** and press **DFIT record**. The button offers the JSON files of PERD's file manager, and the operations read the chosen one themselves. A file is a list of records with the names of the columns above, such as `[{"time_min": 0.5, "pressure_psi": 8210.0, "rate_bpm": 5.0}, ...]`. `python tools/to_json.py table.csv` turns a CSV file into one. In a call from Python, pass a connected file as `data`, or CSV text as `table`.

## Accuracy

All data are synthetic, because the original publishes no field data with a known answer. The tables count records with the correct leakoff regime and give the mean absolute error of the closure pressure.

| Setting | Method accuracy | Nearest centroid | Majority class | Method closure error | Derivative-peak closure error |
| --- | --- | --- | --- | --- | --- |
| Published DFITBench result | 96 % (100, 98 and 89 % by noise level) | | | | |
| DFITBench, original scoring, 1,008 records | 96.1 % (100.0, 98.5 and 89.9 %) | 95.4 % | 25 % | 783 psi | 210 psi |
| DFITBench, held-out scoring, 1,008 records | 25.0 % | 64.5 % | 25 % | 783 psi | 210 psi |
| Held-out data, original scoring, 200 records | 98.0 % | 97.0 % | 25 % | 587 psi | 193 psi |
| Held-out data, held-out scoring, 200 records, three seeds (default) | 48.5 to 49.0 % | 32.0 % | 25 % | 586 to 587 psi | 193 psi |

**Original scoring** follows the evaluation code of the original. It hands the classifier the true closure G of the record to bound its window, and the true gauge noise. Under this procedure the workflow repeats the published DFITBench predictions record by record. **Held-out scoring** gives the method neither value, as in a real test, so the classifier uses its own closure pick and an estimate of the noise.

**Held-out data** are new synthetic records with the closure G, the pressures, the pumping time, the record length and the noise drawn at random. DFITBench repeats three formation presets, and the shape metrics of the classifier were calibrated on the same generator.

The results lead to three conclusions.

- The classifier separates the four regimes well when the true closure G is known, also on the held-out data.
- The automatic closure pick is the weak link. On DFITBench it lands at 35 % of the largest G of the record in nearly all cases, and it misses the true closure pressure by 590 to 780 psi on average. The simple peak of $G\,dP/dG$ comes about three times closer to the truth.
- Without a known closure, the classifier is right for about half of the held-out records and for a quarter of the DFITBench records, the level of the majority class. On DFITBench it then calls nearly all records height recession.

A user with a closure pick from another analysis, such as a square-root-of-time plot, can enter it as the known closure G. The regime probabilities then follow the original scoring.

The nearest-centroid benchmark classifies the two shape metrics of the original, the normalized area and the intercept ratio, by their distance to the class means of 108 training records from the DFITBench presets with unused seeds. The majority class is the share of the most common regime. Ranges span bootstrap seeds 0, 1 and 2. The classifier has no trained weights, so the seeds change only the bootstrap noise.

## Differences from the original

- **Held-out scoring.** The evaluation hands the method neither the true closure G nor the true noise by default. The option `scoring="original"` restores the procedure of the original.
- **Held-out data.** A second synthetic dataset with random formation parameters stands beside DFITBench.
- **Benchmarks.** The nearest-centroid classifier, the majority class and the derivative-peak closure pick are new.
- **Benchmark file.** The 75 MB file `data/benchmark/records.jsonl` stays in the repository but unread. The workflow regenerates the records with the code of the original, and a test confirms that they match the published metadata.
- **Pumping time.** The pumping time is the time of the last row with a rate above zero, as in `dfit.analyze_dfit`.

The `dfit` package itself is unchanged.

## Limits

The workflow is a research and teaching tool, as the original states. The generator is phenomenological and reproduces the diagnostic signatures, not the mechanics of a fracture. The accuracy figures above hold for synthetic records from this generator, and no field test with a known answer has been scored. Closure picks from this workflow need a check against other diagnostic plots before use in a design.

## Local tests

```bash
python -m venv .venv && source .venv/bin/activate
pip install "perd-worker[page]" pytest -r requirements.txt
pytest
```

The suite takes a few seconds. It includes the tests of the original and a test that repeats the published predictions on 36 DFITBench records.

## Licence and credits

The code is under the MIT licence of the original repository, copyright 2026 Tarun Joshi, in [LICENSE](LICENSE). All data in the repository are synthetic, made by the code of the repository. Please cite the original toolkit as Joshi, T. (2026), dfit-pressure-diagnostics, an open-source Python toolkit for Diagnostic Fracture Injection Test interpretation, https://github.com/tarunjoshi03/dfit-pressure-diagnostics.

The method follows Barree, Miskimins and Gilbert (2015), SPE-169539-PA, Barree, Barree and Craig (2009), SPE-107877-PA, and Nolte (1979), SPE-8341-MS.
