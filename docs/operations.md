# Operations

## First publication on GitHub

1. Create a **public** repository (hosted ARM64 runners and Pages are free there) and push `main`.
2. Settings → Pages → *Build and deployment* → Source: **GitHub Actions**.
3. Settings → Actions → General: allow workflows to be granted write access if the organisation
   restricts it (the publish job requests `contents: write`).
4. Actions → *Benchmark and deploy* → Run workflow, mode `smoke`.

The first publication creates the orphan branch `benchmark-data`.

## Workflows

| Workflow | Trigger | Permissions |
|---|---|---|
| `validate.yml` | pull requests, pushes to `main` | read only |
| `benchmark-and-deploy.yml` | manual, weekly | `bench` read; `publish` contents write; `deploy` pages |

Benchmarks and publication only run on `main`. Third-party packages are installed in `bench`,
which has no write token and does not persist checkout credentials.

Modes: `smoke`, `full`, `deploy-only` (rebuild the site from stored data, e.g. after a UI change;
pushing UI changes alone does not redeploy). `include_expensive_build_variants` adds PGO, LTO and
PGO+LTO CPython builds. Combining it with `full` may approach the 6 h job limit; this has not been
measured on hosted runners.

The concurrency group keeps one run active and at most one pending: GitHub cancels older pending
runs. The weekly schedule is disabled by GitHub after 60 days without repository activity.

## Data

`benchmark-data` holds, in plain files:

    manifest.json                    index and history series (rebuilt)
    results/<run_id>.json            normalized result sets (append-only)
    comparisons/<run_id>.json        derived ratios (rebuilt)
    raw/<run_id>/<runtime>/...       pyperf JSON and logs

Nothing is pruned. If it grows too large, move old `raw/` directories to a GitHub Release and
rewrite `raw_result_path`/`log_path` accordingly; do not delete them. A full Pages site is limited
to 1 GB. Removing a bad run: delete its files on the branch, then run `deploy-only`.

Failed jobs: `data-<arch>` holds whatever was collected (partial runs are marked incomplete);
`diagnostics-<arch>` holds logs and state for 30 days.

## Changing pins

Edit `config/*.toml` with a new URL **and** digest. For the suite, update
`requirements/runner.in`, regenerate both locks and update `revision`:

    uv pip compile --universal --generate-hashes --python-version 3.12 \
      requirements/runner.in -o requirements/runner.lock
    uv pip compile --universal --generate-hashes --python-version 3.12 \
      requirements/dev.in -o requirements/dev.lock

## Not pinned (known limits)

Runner image and apt packages, the system compiler and system Python hosting the harness, and the
transitive dependencies resolved inside benchmark environments. They are recorded where possible.

## Adding a dedicated HX99G runner (not implemented)

Data already separates machines through `runner_class`, `runner_label` and `machine_id`; they are
part of every history series key, so dedicated results cannot silently join hosted ones.

1. **Host.** Ubuntu LTS or Debian stable, nothing else running. Install the apt packages listed in
   the workflow. Update deliberately, and treat a kernel or compiler update as a new baseline
   (change `ARENA_MACHINE_ID`, e.g. `hx99g-2`).
2. **Stability.** Disable turbo/boost and SMT in firmware or via sysfs; set the `performance`
   governor; reserve cores with `isolcpus`, `nohz_full`, `rcu_nocbs`, and set
   `ARENA_CPU_AFFINITY` to them. `sudo python -m pyperf system tune` is acceptable on this host
   only; record `pyperf system show` in the machine metadata (not implemented).
3. **Temperature.** Log `sensors` output before and after every benchmark, reject runs that
   throttle, and add a cool-down. Not implemented.
4. **Calibration.** Run CPython default against itself repeatedly (A/A). Publish the observed
   noise floor; only then consider changing the reliability label. Add a label such as
   `dedicated` to `schemas/result.schema.json` and `runner/execute.py`.
5. **Registration.** Register an ephemeral self-hosted runner with a unique label, restricted to
   this repository. Set in its environment:
   `ARENA_RUNNER_CLASS=dedicated`, `ARENA_RUNNER_LABEL=hx99g`, `ARENA_MACHINE_ID=hx99g-1`.
6. **Fixed loop counts.** After a first full run on the host, export references with
   `python -m runner loops` and set `ARENA_LOOPS_DIR` (see `bench-runner.md`).
7. **Workflow.** Add a separate job (`runs-on: [self-hosted, hx99g]`) with
   `workflow_dispatch`/`schedule` triggers only.

**Security.** A self-hosted runner on a public repository can be made to execute arbitrary code
through pull requests. Never give it `pull_request` or `pull_request_target` jobs, require
approval for outside contributors, protect it with a GitHub environment, keep no secrets on the
host and isolate its network.
