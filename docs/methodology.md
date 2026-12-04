# Methodology

## Status of the figures

| Runner class | Label | Meaning |
|---|---|---|
| `github-hosted-shared`, `smoke` | exploratory | CI plumbing and rough orders of magnitude (`pyperf --fast`) |
| `github-hosted-shared`, `full` | indicative | Normal pyperf settings, still on shared virtual machines |
| `local` | exploratory | Developer machine, uncontrolled load |

**Nothing produced by this project is an authoritative benchmark.** GitHub-hosted runners are
shared, heterogeneous VMs: the CPU model can change from one job to the next, frequencies are
dynamic, neighbours are invisible, and the project does not run `pyperf system tune` there.
Trustworthy figures need dedicated hardware (see `operations.md`), and even that is not in place.

## Workload

Unmodified benchmarks from `pyperformance`, pinned in `config/benchmarks.toml` and hash-locked in
`requirements/runner.lock`. The `smoke` selection has 10 pure-Python benchmarks; `full` is a
larger fixed subset (22), including some with third-party dependencies. It is **not** the whole
suite. A selection is identified by a hash of the suite version, benchmark list and pyperf flags.

## Execution

* One job per architecture. All runtimes of a job run on the same machine.
* Every runtime is installed or compiled **before** the first timing.
* Strictly serial. Benchmarks form the outer loop and runtimes the inner loop, so that the
  values being divided are measured close together. The runtime order is fixed, so an order
  effect cannot be excluded.
* Each (benchmark, runtime) pair is a separate `pyperformance run` invocation, so one failure
  cannot hide other results.

## Estimator and ratios

* Timing estimator: **median** of all pyperf values, warmups excluded. Mean, standard deviation,
  MAD, per-process values and warmups are kept, as is the raw pyperf JSON.
* `speed-up = baseline median / candidate median`. "2.00× faster" means half the elapsed time.
* A measurement is flagged unstable when stdev / mean exceeds 10 %.
* Each per-benchmark ratio is screened with a two-sided Welch t-test at 95 % (pyperf's critical
  values). faster-cpython/bench_runner uses pyperf's pooled test, which needs equal sample sizes;
  runtimes here produce different numbers of values. A difference that fails it is labelled "not significant" but stays
  in the aggregate. Values from different worker processes are not fully independent, so this is
  a screen, not a calibrated probability. No test is run with 3 values or fewer on either side.
* The aggregate is the **geometric mean** of per-benchmark speed-ups over the benchmarks that
  both runtimes passed with identical benchmark source, unit and `inner_loops`.
* It is withheld ("insufficient data") below 5 common benchmarks or below 50 % of the selection
  (`[comparison]` in `config/benchmarks.toml`).
* `M` (selected) counts pyperf result names: a pyperformance benchmark that emits several
  results counts several times once at least one runtime produced them.
* Two aggregates against the same baseline can cover **different** common sets. Check `N / M`.
* No confidence interval is computed for aggregates. The per-benchmark range and the unstable
  count are shown as crude uncertainty indicators.

## What is never done

* No ratio across jobs, machines or architectures. History plots, for each run, the ratio to the
  CPython default build of **that run**, and only joins runs with the same architecture, runner
  class and label, machine id, mode, suite revision and selection. Hosts can still differ.
* No value for a benchmark that did not pass.
* No tuning of benchmark inputs per runtime.

## Statuses

`passed`, `failed`, `unsupported` (no pinned distribution for the platform, or filtered out by
pyperformance), `dependency_error` (benchmark environment could not be created), `timeout`,
`skipped` (not requested), `not_run` (runtime failed to install, or the run ended early).

Runtime status is separate: `ready`, `unsupported`, `install_failed`, `skipped`.

## Fairness caveats

* **JIT warm-up.** pyperf detects PyPy and GraalPy and applies its JIT settings. This project
  does not verify that a steady state was reached. GraalPy in particular showed large dispersion
  in fast mode. Do not read short runs as peak performance.
* **Language versions differ**: CPython 3.14, PyPy implements 3.12, GraalPy 3.13. The UI flags it.
* **Different binaries.** CPython is compiled on the runner with its system compiler; PyPy and
  GraalPy are upstream binaries built elsewhere with other toolchains.
* **Build variants.** CPython's PGO/LTO flags do not map onto PyPy or GraalPy builds.
* **Dependencies** are installed from PyPI at run time. Versions pinned by pyperformance apply,
  but transitive resolution can differ by interpreter; each runtime's `pip freeze` is recorded.
* **Coverage is not compatibility.** It only says how much of the selection ran.
