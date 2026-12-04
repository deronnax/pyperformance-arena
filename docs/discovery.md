# Discovery notes and verification status (2026-12-04)

## Upstream facts that shaped the design

* `pyperformance` 1.14.0 (commit `2ab96f98`) is the pinned suite; the harness pins `pyperf` 2.10.0.
* `pyperformance run -b` **silently ignores unknown benchmark names**, so `runner` validates the
  selection against the suite manifest first.
* Each benchmark environment needs `psutil`, compiled from source on PyPy and GraalPy. Without a
  C compiler and headers, every benchmark on both ends in `dependency_error`.
* pyperformance exits non-zero and writes no output file when its only benchmark fails.
* pyperf recognises PyPy and GraalPy as JIT runtimes and changes processes, values and warmups.

## Pins and why

* CPython 3.14.10, built from the python.org tarball.
* PyPy 8.1.1 (`pypy3.12`), official Linux x86-64 and ARM64 binaries.
* GraalPy 25.6.5, Community Edition native standalone, x86-64 and ARM64. No JVM standalone exists
  for this release.
* `smoke`: ten lightweight pure-Python benchmarks, to keep the first slice free of dependency noise.

## Verified on GitHub

[Run 47361922306](https://github.com/deronnax/pyperformance-arena/actions/runs/47361922306)
(`smoke`, exploratory, 2026-12-04): both architectures, CPython default built from source, PyPy and
GraalPy: 10/10 benchmarks passed for each runtime on each architecture. `bench`, `publish`
(creating `benchmark-data`) and `deploy` succeeded; the site is at
<https://deronnax.github.io/pyperformance-arena/>. Duration: about 12 min (ARM64), 18 min (x86-64).

[Run 47368264862](https://github.com/deronnax/pyperformance-arena/actions/runs/47368264862)
(`smoke` with `include_expensive_build_variants`, exploratory): CPython `default`, `pgo`, `lto`
and `pgo-lto` built and passed flag verification on both architectures; all six runtimes passed
10/10 benchmarks on both. About 46 min (x86-64) and 49 min (ARM64). The host CPUs differed from the
first run (x86-64: Xeon 6975P-C, then EPYC 9V45; ARM64: Neoverse-V3, then Neoverse-N2), which
illustrates why only same-job ratios are compared.

[Run 47382380471](https://github.com/deronnax/pyperformance-arena/actions/runs/47382380471)
(`full`, indicative, about 1 h per architecture): all 22 selected benchmarks, i.e. 28 pyperf results,
passed on CPython, PyPy and GraalPy on both architectures; no dependency errors. Notes:

* `sqlite_synth` is the only benchmark where both JIT runtimes are slower than CPython
  (PyPy 0.61-0.76×, GraalPy 0.06-0.08×). It mostly exercises the `sqlite3` C extension.
* The extremes (up to ~500×, GraalPy `logging_silent`; ~170×, PyPy `scimark_sor`) are likely
  JIT runtimes removing work that the benchmark does not use. They are real measurements of the
  official benchmark, not evidence of general speed-ups.
* `scimark` contributes 5 results and `logging` 3, so they weigh 8 of 28 in the geometric mean.

## Exercised locally

The local runs were made while the laptop carried other heavy work: **all their timings are void**
and none are published. Only the functional outcomes below are retained.

| What | Where | Outcome |
|---|---|---|
| `smoke`: CPython default, PyPy, GraalPy | Linux ARM64 container on an Apple laptop | 30/30 passed |
| CPython `pgo`, `lto`, `pgo-lto` build and flag verification | same | all built and verified; benchmark run cancelled before completion |
| PyPy and GraalPy x86-64 download, checksum, sanity check | x86-64 container under emulation | passed; **nothing timed** |
| `publish-results.sh` | throwaway local bare repository | publish, re-publish, reject corrupt data, append |
| Dashboard, empty and with data | headless Chromium | no page errors |

## Observed incompatibility

* GraalPy `richards` passed in one local run and **failed in another**:
  pyperf reported `failed to calibrate the number of warmups`, then `Benchmark died`.
  It was seen on a loaded machine, so the cause is not established.

## Not verified

* The weekly schedule, and history across several comparable runs.
* RustPython: deferred, not investigated.
