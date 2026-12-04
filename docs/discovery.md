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

## Exercised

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

* CPython builds on x86-64.
* The `full` selection with normal pyperf settings.
* RustPython: deferred, not investigated.
