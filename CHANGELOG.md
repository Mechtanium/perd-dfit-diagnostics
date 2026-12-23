# Changelog

## 0.1.0

- First version as a PERD workflow, built on version 2.0.0 of the dfit-pressure-diagnostics toolkit of Tarun Joshi. The changelog of the original is in [docs/UPSTREAM_CHANGELOG.md](docs/UPSTREAM_CHANGELOG.md).
- Three operations make a synthetic DFIT, interpret one DFIT and evaluate the method on synthetic data with a known answer.
- The evaluation scores the method without the true closure G by default. An option restores the scoring of the original, which repeats the published DFITBench accuracy.
- A nearest-centroid classifier, the majority class and the peak of the semilog derivative stand beside the results of the method as benchmarks.
