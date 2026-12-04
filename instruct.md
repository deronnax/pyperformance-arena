# Instructions for Claude Code — Python Interpreter Performance Dashboard

## Mission

Build a **working, public, reproducible proof of concept** for a static dashboard comparing the performance of four Python implementations:

1. **CPython**
2. **PyPy**
3. **RustPython**
4. **GraalPy**

Use the **official `python/pyperformance` benchmark suite** as the primary, shared workload. Run the benchmarks using **GitHub-hosted Actions runners** on **Linux x86-64 and Linux ARM64**, publish the results on **GitHub Pages**, and provide filters for **architecture, interpreter, version, benchmark, and build variant** (including CPython PGO/LTO).

**Implement the POC; do not stop after drafting a plan.** Work in the existing repository if one is provided. If starting from an empty repository, initialize the complete project. Do not invent benchmark results. Document what truly works, including failures and limitations.

This is first and foremost a **benchmarking and visualization** project, **not an autonomous optimization agent**. Keep the system extensible for a future optimization agent and a future self-hosted runner (Minisforum HX99G), but do not implement those features now.

## Product decisions (non-negotiable)

- **Hosting:** Static GitHub Pages; no backend server, database, authentication, or paid SaaS.
- **CI:** GitHub Actions, initially on GitHub-hosted Linux runners:
  - x86-64: `ubuntu-24.04`
  - ARM64: `ubuntu-24.04-arm`
- **Implementations:** All four must appear in the data model, UI, and execution matrix. A runtime that cannot execute a benchmark must show a truthful failure/unsupported status, not fabricated measurements.
- **Benchmarks:** Pin an upstream `pyperformance` version or commit and its selected benchmark manifest. Do not silently substitute unrelated microbenchmarks.
- **Reproducibility:** Retain enough metadata to understand and reproduce every displayed result.
- **Benchmark quality:** GitHub-hosted runners are noisy, heterogeneous virtual machines. Label POC measurements **indicative / shared-hosted-runner**, not authoritative rankings.
- **Language:** English for code, identifiers, technical docs, and UI by default. Keep the implementation understandable and maintainable.
- **Scope discipline:** Prefer a small working end-to-end vertical slice over an elaborate architecture with no actual results.

## User experience

The landing page should let visitors answer:

- “On this architecture, how much faster/slower is PyPy, RustPython, or GraalPy than CPython?”
- “Which individual benchmarks drive that difference?”
- “Which benchmarks did not run, and why?”
- “How does CPython default compare to CPython built with PGO, LTO, or PGO+LTO?”
- “Which machine, compiler, runtime version, suite version, and build flags produced these figures?”
- “Has a runtime improved/regressed between measured versions?” (show history when enough data exists; otherwise a clear empty state)

### Essential views

**Overview**
- Architecture selector: `x86_64` / `aarch64`.
- Environment selector: machine / runner cohort and OS (if more than one exists).
- Optional time/run selector; default to the latest *comparable* result set.
- Baseline selector, default to the CPython baseline from the **same measurement cohort**.
- Comparison table: interpreter, reported version, Python language compatibility version, build variant, speed ratio, number of common benchmarks, benchmark coverage, run date, and reliability label.
- Ratios clearly labeled: **`2.0× faster` means half the elapsed time**; more is better.

**Per-benchmark view**
- Sortable benchmark comparison with times and units, relative ratios, and measurement dispersion where available.
- Clear status per benchmark, runtime, and build: `passed`, `failed`, `unsupported`, `dependency_error`, `timeout`, `skipped`, `not_run`.
- Drill-down showing full error message/log artifact when available.
- Graph of speedups and regressions, with accessible labels and tooltips.

**Build comparison**
- For CPython, model independent options: PGO off/on, LTO off/on.
- Support at least these four variants in the configuration: `default`, `pgo`, `lto`, `pgo-lto`.
- Allow expensive variants to be opt-in for the POC (manual workflow dispatch) if full CI exceeds time/storage limits.
- Show real compiler/configure flags; **do not claim a variant was built if the flags were not applied successfully**.
- Build options for other interpreters must be explicitly described as their own variants, not falsely equated to CPython’s configure flags. For example, GraalPy native/JVM and JIT behavior should be identified independently when applicable.

**Methodology / About**
- Explain lower elapsed time is better, speedup is `baseline_time / candidate_time`, and x86 vs ARM should not be directly ranked on an aggregate chart.
- Explain the limits of shared CI hosts, short benchmark runs, dynamic frequencies, JIT warm-up, and package compatibility.
- Prominent links to suite, project sources, upstream runtimes, and each Actions run.
- “Benchmark coverage” is **not** “Python language compatibility”; never conflate them.

## Scientific integrity / comparison rules

These are more important than cosmetic UI polish.

1. **Compare only genuinely matching workloads.** Require the same benchmark identifier, benchmark source/version, relevant parameters/input sizes, and unit. Do not mix RustPython Criterion benchmarks with upstream pyperformance measurements.
2. **Use paired measurements when possible.** On each architecture, run the CPython reference and comparison interpreters in the same GitHub Actions **job / VM** for the initial small suite. Record machine and runner metadata. Never assume separately provisioned GitHub runners have identical processors.
3. **Do not compare raw x86-64 and ARM64 elapsed times as an interpreter ranking.** Architecture is a filter, not an interchangeable sample pool.
4. **Aggregate only the intersection of successful, comparable benchmarks** for any pair. Report `N common / M selected` beside the geometric mean of per-benchmark speed ratios. Avoid a single universal overall leaderboard that compares each runtime on different benchmark sets as though they were identical.
5. **Explicit thresholds:** If there are too few common successful benchmarks, show “insufficient data” instead of a misleading overall score. Make the threshold configurable and document it.
6. **No invented data or zeros for unsupported tests.** Missing or unsupported results are statuses, not timings. Never silently omit failures from the coverage metric.
7. **Separate smoke checks from published evidence.** `--fast` may be used for CI plumbing, but label those measurements exploratory. For publishable results, use normal/rigorous pyperf settings and more repetitions when resources permit.
8. **Run benchmarks serially per VM.** Do not run competing benchmark subprocesses simultaneously. Avoid background compilation or other heavy activity during timing.
9. **JIT fairness:** Clearly record and document warm-up behavior, especially for PyPy and GraalPy. Check whether the standard suite reaches an appropriate steady state; do not assert identical steady-state conditions without evidence.
10. **Track drift:** Capture CPU model, logical CPUs, OS/kernel, compiler/toolchain, runner image, architecture, frequency-governor information if accessible, UTC timestamps, interpreter SHA/releases, and suite SHA/version. Record whether tests were run on shared CI or a dedicated host.
11. **Metrics:** Retain raw `pyperf`/`pyperformance` output and meaningful statistics. Prefer the upstream `pyperf` reader/API rather than reverse-engineering the JSON schema. The site should show both ratios and original absolute timings.
12. **No cross-version pretense:** Report each interpreter’s supported Python language version. If versions differ, show an explicit qualification; do not imply strict language-version parity.
13. **No benchmark gaming:** Do not change benchmark internals or tune input sizes for one runtime while treating the result as the same official benchmark. If a custom subset/adapter is necessary, name and version it as a different suite.

## Technical design

Favor a simple monorepo with a small Python ingestion layer and a static frontend. Suggested structure (adapt where justified):

```text
.
├── .github/workflows/
│   ├── validate.yml              # PR: tests, lint, frontend build, fixture checks
│   └── benchmark-and-deploy.yml  # trusted manual/scheduled runs + Pages
├── config/
│   ├── runtimes.toml              # pinned revisions/releases and installation recipes
│   ├── benchmarks.toml            # pinned suite commit + fixed smoke/full subsets
│   └── builds.toml                # CPython PGO/LTO and future build variants
├── runner/
│   ├── install.py                 # materialize runtime executable / toolchain
│   ├── execute.py                 # run each selected benchmark and capture errors
│   ├── collect.py                 # normalize metadata, timings, status
│   └── compare.py                 # paired comparisons + coverage + geomean
├── schemas/
│   └── result.schema.json
├── tests/
│   ├── fixtures/                 # real or minimal truthful sample pyperf JSONs
│   └── ...
├── web/                          # static dashboard (Vite + TypeScript; React OK)
│   ├── src/
│   └── ...
├── docs/
│   ├── methodology.md
│   └── operations.md
├── scripts/
│   ├── run-local.sh
│   └── publish-results.sh
├── README.md
└── instruct.md
```

You may simplify this structure, but retain clean boundaries between **runtime installation**, **benchmark execution**, **result normalization/comparison**, and **visualization**.

### Runtime adapters

Define a small interface (Python protocol or equivalent) to:

- resolve/pin/download/build the interpreter;
- return an absolute executable path and runtime/build metadata;
- run a sanity check with a tiny Python program;
- attempt the same upstream benchmark suite;
- capture installation failures, unsupported dependencies, subprocess errors, and timeouts;
- clean up temporary files and build artifacts.

**CPython**
- Build from a pinned tagged release or commit, with separate directories for variants.
- Standard build: optimized release configuration **without** accidental `--with-pydebug`.
- PGO: `./configure --enable-optimizations` followed by the appropriate PGO build target/installation workflow.
- LTO: `./configure --with-lto`.
- Combined: `./configure --enable-optimizations --with-lto`.
- Check compiler/linker support; do not silently relabel a failed build.
- Avoid allowing the compilation of multiple variants to exhaust the limited GitHub runner disk. Clean intermediates and cache responsibly.

**PyPy**
- Prefer a pinned, supported prebuilt distribution for the matching OS/architecture if available; otherwise document a reproducible installation/build route.
- Do not claim a native build on an unsupported platform.
- The pyperformance documentation already describes PyPy support with some benchmark exceptions; log each exact incompatibility.

**GraalPy**
- Prefer an official pinned distribution with explicit edition, runtime mode (native/JVM), version and architecture.
- Document which launcher is benchmarked and record JIT/warm-up assumptions.
- Be prepared for native-extension dependency differences.

**RustPython**
- Build or download a pinned RustPython executable (for example via Cargo release mode), recording Rust toolchain, features, revision, and build flags.
- **First investigate whether official pyperformance can execute as-is.** Its harness may require virtual environments, pip, extension modules or standard-library features not present in RustPython.
- If upstream pyperformance cannot run a benchmark unmodified, mark it accurately as blocked/unsupported; capture the reason.
- RustPython’s `cargo bench` / Criterion suite contains adapted pyperformance workloads but **is not equivalent to official upstream pyperformance measurements**. If useful, present these later as a separately labeled experimental suite, never merged into the official results.
- Do not make all other runtime results disappear because RustPython has insufficient support. A partial benchmark matrix is a valid honest POC.

### Execution and CI strategy

- Provide explicit GitHub Actions workflows; pin action versions to trustworthy major versions (or SHA where appropriate).
- **On pull requests:** only lint/tests/fixture validation/frontend build; no untrusted PR code executing on a privileged self-hosted runner or publishing results.
- **On `workflow_dispatch`:** execute the real benchmark pipeline. Include `smoke/full` and an opt-in `include_expensive_build_variants` input.
- **On `schedule`:** run a modest, documented fixed suite (weekly initially); avoid uncontrolled minutes/disk usage.
- Use two architecture jobs (native x86-64 and native ARM64). For a limited suite, keep baseline + competing runtimes **sequential within each architecture job** to maximize comparability.
- Avoid blindly expanding a full `[architecture × runtime × variants]` matrix: individual GitHub-hosted jobs are separate machines and therefore not automatically comparable. If a smaller job matrix becomes necessary for capacity, rerun a CPython baseline in each measurement job and mark cross-job aggregates as lower confidence.
- Prefer **native execution**, never emulated ARM64 under QEMU for performance numbers.
- Use a pinned official suite release/commit and a fixed benchmark selection shared by all runtimes. Choose a first subset of roughly 5–10 known lightweight upstream benchmarks, validate its existence against the pinned suite, then expand.
- Invoke upstream commands where possible, e.g. `pyperformance run --python=/absolute/path/to/python -b <selection> -o <output.json>`. Verify the installed CLI syntax before hardcoding it.
- Preserve the original `pyperformance` output, stdout/stderr, exit status, timeout and per-benchmark diagnostics. If the suite aborts globally, isolate benchmarks or retry individually **without changing their definitions**, so unsupported cases do not mask all successes.
- **Always upload diagnostic artifacts even on partial job failure**, and generate a results manifest that explains incomplete runs.
- Never use privileged `sudo pyperf system tune` on shared GitHub runners unless verified to be safe and compatible. Do not pretend to have isolated hardware.
- Enforce concurrency control so scheduled/manual publications cannot overwrite each other.

### Results storage + GitHub Pages

Use a **static data pipeline**, not a database:

1. Jobs upload per-architecture raw and normalized results as workflow artifacts.
2. A trusted aggregator validates schemas, combines the two architectures, and writes versioned result files plus a small `manifest.json` index.
3. Store durable result history in a **dedicated `benchmark-data` Git branch** (or another equally simple durable, documented GitHub-native mechanism). Do **not** rely solely on temporary Actions artifacts for historical data.
4. A trusted Pages deployment job builds the frontend with the recorded result index and deploys using the official GitHub Pages Actions flow (`upload-pages-artifact` + `deploy-pages`).
5. The frontend is a static site: fetch static JSON, no runtime GitHub API token, secrets or server.
6. Keep write credentials limited to trusted workflows on the default branch. Never grant untrusted PR workflows write permissions. Handle empty/nonexistent data history on first deployment.
7. Keep the data format human-readable and versioned. If raw JSON grows too large, archive it separately (e.g. GitHub Releases) while retaining stable provenance links; do not silently discard the data necessary to audit graphs.

### Suggested normalized result schema

Define and validate an explicit JSON schema. Each result set should contain at least:

```json
{
  "schema_version": 1,
  "run_id": "<workflow-run-id>-<arch>",
  "created_at_utc": "<ISO-8601 timestamp>",
  "source": "github-hosted-actions",
  "actions_run_url": "<real run URL>",
  "architecture": "x86_64",
  "runner_label": "ubuntu-24.04",
  "machine": {
    "cpu_model": "<from actual host>",
    "kernel": "<from actual host>",
    "os": "<from actual host>",
    "toolchains": {}
  },
  "suite": {
    "name": "pyperformance",
    "revision": "<pinned exact version/commit>",
    "selection_id": "<selection + input identity>"
  },
  "results": [
    {
      "interpreter": "cpython",
      "interpreter_revision": "<exact commit/release>",
      "implementation_version": "<actual version>",
      "python_language_version": "<actual version>",
      "build_variant": "default",
      "build_flags": [],
      "benchmark": "<official benchmark ID>",
      "status": "passed",
      "unit": "second",
      "samples": [],
      "median": null,
      "error": null,
      "raw_result_path": "<existing file or URL>"
    }
  ]
}
```

**This example contains placeholders, not actual benchmark data.** Generate values from executions only. Adapt the schema to pyperf semantics (for example processes/runs/values) without discarding essential statistical information.

### Calculations

For one shared benchmark:

```text
speedup(candidate vs baseline) = baseline_elapsed_time / candidate_elapsed_time
```

For a set of *matching, successful, comparable* benchmarks:

```text
aggregate_speedup = geometric_mean(per_benchmark_speedups)
```

The denominator/common set and its size must be visible. Avoid treating an aggregate calculated on 3 benchmarks as equivalent in certainty to one calculated on 50. Add coverage and uncertainty indicators and show absolute timings in the detail view. Use a sensible, consistent timing estimator based on pyperf and document it.

## Implementation order / milestones

**M0 — Discovery (brief, documented)**
- Verify upstream CLI and dependency behavior on current CPython, PyPy, GraalPy, RustPython.
- Verify x86-64 and ARM64 artifacts/install routes.
- Pick the pinned suite and smoke subset, with justification.
- Identify expected incompatibilities; do not stall the whole project waiting for complete RustPython support.

**M1 — Real vertical slice**
- Run a small official pyperformance subset against CPython and at least one other runtime on x86-64.
- Generate raw + normalized results, compare them, and render them on GitHub Pages.
- Add unit tests for parsing, missing benchmarks, speedup direction, geometric mean, and filtering.

**M2 — Four-runtime / two-architecture matrix**
- Add PyPy, GraalPy, RustPython and native ARM64 execution attempts.
- Show partial successes/failures explicitly; distinguish missing distribution vs benchmark incompatibility.
- Implement machine/provenance metadata and honest comparability guards.

**M3 — Build variants and polish**
- Implement/configure CPython default/PGO/LTO/PGO+LTO, with the expensive builds opt-in if necessary.
- Add comparison/filter UI, benchmark drilldown, meaningful error states, and history if multiple runs exist.
- Publish developer and methodology docs.

**M4 — Dedicated runner readiness (documentation only for now)**
- Add a runner `machine_id` / `runner_class` dimension so later HX99G results never silently mix with GitHub-hosted VM results.
- Document what must change to add an Ubuntu/Debian self-hosted runner with CPU isolation, stable frequencies, temperature observation and calibration.
- Do **not** register a self-hosted runner or execute community PR code on one.

## Tests and quality gates

- Backend: `pytest`, lint/format (Ruff acceptable), typed interfaces where useful.
- Frontend: TypeScript, unit tests (Vitest or equivalent), production build validation.
- Deterministic fixtures exercising all outcomes: successful measurement, partial failure, dependency error, timeout, missing benchmark, mismatched suite version, mismatched architecture/machine, and differing benchmark units.
- Verify ratio math (`2 s` baseline vs `1 s` candidate = `2× faster`) and geomean on a small known example.
- Verify that a benchmark failure does not become an artificial zero or vanish from coverage.
- Verify the dashboard can render before the first live run (empty-state design), then with real collected data.
- Validate result files against JSON schema before publishing.
- Make workflow errors actionable and preserve logs on failure.
- Keep dependencies and build commands pinned enough for reproduction; document any remaining supply-chain/platform limitations.

## Definition of done for the POC

The project is considered delivered when:

- [ ] A README explains local setup, how to launch benchmarks, and how to deploy GitHub Pages.
- [ ] A real GitHub Actions workflow supports **both native architectures**, even if some runtime/arch installations remain documented as unsupported.
- [ ] All **four runtime adapters** are present and attempted on supported platforms, with honest statuses for unsupported combinations.
- [ ] At least **one actual pyperformance comparison** is rendered end-to-end; preferably CPython vs PyPy on both architectures.
- [ ] Architecture, build variant, runtime and benchmark filters work.
- [ ] CPython PGO/LTO variants are configured and demonstrably buildable where supported, or prominently flagged as not yet validated instead of faked.
- [ ] JSON metadata contains actual runtime revisions, build flags, source runner and hardware descriptors.
- [ ] A result lacking valid comparable data is visibly excluded from aggregate speedups, not assigned a fictitious value.
- [ ] Results persist for later site deployments; GitHub Pages builds without a backend.
- [ ] Automated parsing/calculation/frontend tests pass and build steps are reproducible.
- [ ] `docs/methodology.md` clearly distinguishes preliminary shared-CI timings from trustworthy dedicated-hardware benchmarks.
- [ ] `docs/operations.md` explains exactly how to plug in a future dedicated HX99G runner.

## Operational guidance for Claude

1. Start by inspecting the repository and the current upstream tools. Do not assume CLI flags, distribution names, or cross-platform availability: verify them.
2. Implement incrementally and **run the tests/commands you can actually run**. If GitHub credentials or the remote repository are unavailable, generate valid workflow files and exercise the local parts; clearly state what could not be verified remotely.
3. Prefer modest dependencies and readable code over unnecessary frameworks, microservices, Docker layers or orchestration complexity.
4. Be conservative with benchmarks on CI: short smoke measurements first; higher-confidence runs only when explicitly requested or scheduled within reasonable limits.
5. Record what worked and did not work. Never claim a successful CI/Pages deployment without an actual successful run.
6. At completion, give a concise delivery report with files created, commands executed, tested paths, known limitations, and the next practical steps.

## Primary technical references

- pyperformance: https://github.com/python/pyperformance
- pyperformance CLI and output: https://pyperformance.readthedocs.io/usage.html
- pyperf: https://pyperf.readthedocs.io/
- GitHub Actions runners: https://docs.github.com/en/actions/reference/runners/github-hosted-runners
- GitHub Pages publishing: https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages
- CPython build options: https://docs.python.org/3/using/configure.html
- PyPy: https://www.pypy.org/
- GraalPy: https://www.graalvm.org/python/
- RustPython: https://github.com/RustPython/RustPython
- RustPython benchmark harness: https://github.com/RustPython/RustPython/blob/main/benches/README.md

---

**Success is not “all four interpreters produce a pretty green leaderboard.” Success is a working, repeatable, honestly labeled benchmark pipeline that produces useful comparisons and makes incompatibilities visible.**
