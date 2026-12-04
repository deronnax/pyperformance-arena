# pyperformance-arena

A static dashboard comparing Python implementations on the official
[`pyperformance`](https://github.com/python/pyperformance) suite, measured by GitHub Actions on
native Linux x86-64 and ARM64 runners and published to GitHub Pages.

Live site: <https://deronnax.github.io/pyperformance-arena/>

**Shared-CI figures are indicative at best.** Read [docs/methodology.md](docs/methodology.md).

## Status

| Runtime | Version (pinned) | How | State |
|---|---|---|---|
| CPython (baseline) | 3.14.10 | built from source on the runner | default build; PGO/LTO opt-in |
| PyPy | 8.1.1 (Python 3.12) | official binary | x86-64 and ARM64 pinned |
| GraalPy | 25.6.5 community, native (Python 3.13) | official binary | x86-64 and ARM64 pinned |
| RustPython | — | — | **deferred: not investigated or attempted** |

What has actually been exercised is listed in [docs/discovery.md](docs/discovery.md).

## Layout

    config/     pinned runtimes, CPython build variants, benchmark selections
    runner/     install.py -> execute.py -> collect.py -> compare.py / publish.py
    schemas/    result set JSON schema
    web/        static dashboard (Vite + TypeScript, no framework)
    scripts/    local run, publication to the data branch
    docs/       methodology, operations, discovery notes, bench_runner review

## Tests

    uv venv -p 3.14 .venv            # any Python >= 3.12
    uv pip install -p .venv/bin/python --require-hashes -r requirements/dev.lock
    .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest
    cd web && npm ci && npm test && npm run build

## Run benchmarks locally

Only Linux runtime distributions are pinned. On macOS (or to get a clean Linux environment):

    scripts/run-local.sh --docker --selection smoke

On Linux, with a C toolchain, the CPython build dependencies and the harness installed
(`pip install --require-hashes -r requirements/runner.lock` in a venv):

    scripts/run-local.sh --selection smoke

Useful options: `--runtimes cpython,pypy`, `--expensive-builds`, `--benchmarks nbody,float`
(labelled `custom`), or a single variant with `--runtimes cpython-lto`.
Results go to `local-data/` (not committed), labelled local and exploratory. Docker runs
execute the host's native architecture; do not time anything under emulation.

## View the dashboard

    rm -rf web/public/data && cp -R local-data web/public/data   # omit for the empty state
    cd web && npm run dev

## Publish

See [docs/operations.md](docs/operations.md): create the GitHub repository, set Pages to
"GitHub Actions", run the *Benchmark and deploy* workflow. Results persist on the
`benchmark-data` branch. No backend, token or secret is used by the site.
