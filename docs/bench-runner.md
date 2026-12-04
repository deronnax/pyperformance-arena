# What to take from faster-cpython/bench_runner

Reviewed at commit `f4b82f8` (2026-12-01) of <https://github.com/faster-cpython/bench_runner>.

## What it is, and is not

`bench_runner` generates GitHub workflows that build **CPython commits** and run pyperformance on
**self-hosted, bare-metal runners**, then compare each commit with reference CPython versions. It
is the Faster CPython team's tool, not a published list of measurement recommendations.

* It cannot be adopted as-is here: it builds CPython from a fork/ref and has no notion of PyPy or
  GraalPy. Its useful parts are practices, which this project adopts one by one.
* It does **not** tune the host (no `pyperf system tune`, isolated cores or turbo settings in
  code). Its stability comes from dedicated bare-metal machines provisioned by hand
  (`PROVISIONING.md` calls itself a rough guide). Host tuning in `operations.md` follows pyperf's
  documentation, not bench_runner.

## Practices and their status here

| bench_runner practice | Source | Status in this project |
|---|---|---|
| Timings only on bare-metal self-hosted runners, labelled `bare-metal` and `<os>-<arch>-<nickname>`, matched to a configured hostname | `README.md`, `runners.py` | **Prepared.** `runner_class` / `runner_label` / `machine_id` keep dedicated results apart; steps in `operations.md`. No runner registered. |
| Normal pyperf settings; `--fast` only in test mode | `scripts/run_benchmarks.py` | **Already done.** `smoke` (`--fast`) is labelled exploratory. |
| Fixed loop counts from a reference run (`--same-loops loops.json`), instead of recalibrating every run | `README.md` (Reference versions), `scripts/run_benchmarks.py` | **Implemented, inactive.** `python -m runner loops` exports one file per runtime from a stored non-exploratory run; `ARENA_LOOPS_DIR` makes runs use them. Runs with different loop references never share a history line. Not used on hosted runners. |
| CPU affinity (`CPU_AFFINITY` → `--affinity`) | `scripts/run_benchmarks.py` | **Implemented, inactive.** `ARENA_CPU_AFFINITY`; recorded in each result set. |
| Per-benchmark significance with pyperf's two-sample t-test; geometric mean reported "including insignificant results" | `result.py` | **Implemented, adapted.** pyperf's test requires equal sample sizes, and bench_runner skips the test otherwise; PyPy and GraalPy produce other value counts than CPython, so a Welch t-test with pyperf's 95 % critical values is used (same statistic when sizes are equal). Non-significant ratios are labelled and stay in the aggregate. |
| Outlier trimming (beyond 2 standard deviations) before computing ratios | `result.py` | **Not adopted.** The median estimator is already robust, and trimming would change the estimator for some benchmarks only. |
| HPT reliability score across benchmarks (Chen et al., HPCA 2012) | `hpt.py` | **Deferred.** About 350 lines and a numpy dependency. Worth porting once dedicated data exists; on shared VMs it would mostly measure the VM. |
| Memory change from each worker's peak RSS (`mem_max_rss`) | `result.py` | **Data kept, not shown.** Stored per worker process in `runs[].mem_max_rss` (bytes) from now on. A memory comparison view is not built yet. |
| Keep going when some benchmarks fail; fail only without any result | `scripts/run_benchmarks.py` | **Already done**, and stricter: each benchmark runs in its own invocation. |
| Purge non-release results and squash the history | `README.md` | **Not adopted.** History here is append-only by design; large raw data moves to Releases instead (`operations.md`). |
| `ccache`, `linux-perf`, passwordless `sudo` on runners | `PROVISIONING.md` | `ccache` is harmless for measured builds and can be added. `perf` profiling is optional. Passwordless sudo is only acceptable on a runner that never executes pull-request code (`operations.md`). |
| pystats on a cloud VM excluded from timings | `README.md` | Not applicable: CPython-only statistics. |

## Version note

bench_runner moved to pyperf 2.11.0 on 2026-12-01. This project pins pyperformance 1.14.0, which
pins pyperf 2.10.0 inside benchmark environments. Upgrading is a separate, deliberate pin change.

## Before turning the inactive parts on

1. Dedicated host provisioned and calibrated (`operations.md`).
2. A first `full` run on it, without fixed loops.
3. `python -m runner loops --data <benchmark-data checkout> --run <that run_id> --out loops/<machine_id>`,
   reviewed and committed with the machine's configuration.
4. Set `ARENA_LOOPS_DIR` and `ARENA_CPU_AFFINITY` on that runner. Regenerate the references
   whenever a runtime, the suite or the host changes; a new reference starts a new history line.
