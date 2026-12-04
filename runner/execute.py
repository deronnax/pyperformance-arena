"""Install the requested runtimes, then time benchmarks strictly one at a time.

Benchmarks are the outer loop and runtimes the inner one, so that the compared
measurements of one benchmark are taken close together on the same machine.
State is rewritten after every step: a killed job still yields an honest result.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import BASELINE_ID
from .config import Config, selection_id
from .install import RuntimeAdapter, Unsupported, make_adapters
from .machine import architecture, describe_machine, environment
from .util import run_logged, tail, utc_now, write_json

# Extra wall-clock time allowed on top of the benchmark timeout for venv creation.
SETUP_ALLOWANCE_SECONDS = 900

DEPENDENCY_MARKERS = (
    "could not install requirements",
    "venv creation failed",
    "VenvCreationFailedError",
    "VenvPipInstallFailedError",
    "RequirementsInstallationFailedError",
)


def classify(
    benchmark: str, exit_code: int | None, timed_out: bool, log: str, has_output: bool
) -> str:
    if timed_out or f"ERROR: Benchmark {benchmark} timed out" in log:
        return "timeout"
    if exit_code == 0 and has_output:
        return "passed"
    if any(marker in log for marker in DEPENDENCY_MARKERS):
        return "dependency_error"
    if "ERROR: No benchmark was run" in log and f"] {benchmark}..." not in log:
        return "unsupported"  # pyperformance filtered it out for this interpreter
    return "failed"


def error_excerpt(log: str, max_chars: int = 3000) -> str:
    lines = log.splitlines()
    important = [
        line
        for line in lines
        if re.search(r"^(ERROR|error|\S*Error\b|\S*Exception\b)|could not|killed:", line)
    ]
    excerpt = "\n".join(important[-12:] + ["--- last lines ---"] + lines[-15:])
    return excerpt[-max_chars:]


def requested_runtimes(
    adapters: list[RuntimeAdapter], names: set[str], expensive: bool, config: Config
) -> dict[str, str | None]:
    """Map runtime id -> reason it is skipped (None when requested)."""
    plan: dict[str, str | None] = {}
    for adapter in adapters:
        reason = None
        if adapter.interpreter not in names and adapter.id not in names:
            reason = "not requested for this run"
        elif adapter.interpreter == "cpython" and adapter.id not in names:
            if config.builds["cpython"][adapter.build_variant]["expensive"] and not expensive:
                reason = "expensive build variant not requested for this run"
        if adapter.id == BASELINE_ID:
            reason = None  # every cohort needs its own baseline
        plan[adapter.id] = reason
    return plan


def measurement_settings(runtime_ids: list[str]) -> dict[str, Any]:
    """Host-level settings borrowed from faster-cpython/bench_runner, for dedicated runners.

    ARENA_CPU_AFFINITY: CPU list passed to pyperformance --affinity (e.g. isolated cores).
    ARENA_LOOPS_DIR: directory of <runtime_id>.json files passed to --same-loops, so that
    loop counts are fixed instead of recalibrated on every run. Absent files mean calibration.
    Both are unset on shared hosted runners.
    """
    loops: dict[str, Any] = {}
    directory = os.environ.get("ARENA_LOOPS_DIR")
    if directory:
        from pyperformance.run import get_loops_from_file

        for runtime_id in runtime_ids:
            path = Path(directory).resolve() / f"{runtime_id}.json"
            if path.is_file():
                loops[runtime_id] = {
                    "path": str(path),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "benchmarks": sorted(get_loops_from_file(str(path))),
                }
    return {"cpu_affinity": os.environ.get("ARENA_CPU_AFFINITY") or None, "loops": loops}


def validate_selection(benchmarks: list[str]) -> None:
    """pyperformance silently ignores unknown names, so reject them ourselves."""
    from pyperformance._manifest import load_manifest

    known = {bench.name for bench in load_manifest(None).benchmarks}
    unknown = sorted(set(benchmarks) - known)
    if unknown:
        raise SystemExit(f"benchmarks not in the pinned suite: {', '.join(unknown)}")


def run(
    config: Config,
    selection_name: str,
    work: Path,
    runtimes: set[str],
    expensive: bool = False,
    benchmarks: list[str] | None = None,
) -> Path:
    import pyperf
    import pyperformance

    if pyperformance.__version__ != config.suite["version"]:
        raise SystemExit(
            f"pyperformance {pyperformance.__version__} installed, {config.suite['version']} pinned"
        )
    selection = dict(config.selections[selection_name])
    if benchmarks:
        selection["benchmarks"] = benchmarks
        selection_name = "custom"
        selection["reliability"] = "exploratory"
    validate_selection(selection["benchmarks"])

    work = work.resolve()
    state_path = work / "state.json"
    if state_path.exists():
        raise SystemExit(f"{work} already contains a run; use an empty directory")
    (work / "exec").mkdir(parents=True, exist_ok=True)

    arch = architecture()
    env = environment()
    adapters = make_adapters(config, arch)
    plan = requested_runtimes(adapters, runtimes, expensive, config)

    state: dict[str, Any] = {
        "created_at_utc": utc_now(),
        "finished_at_utc": None,
        "architecture": arch,
        "environment": env,
        "machine": describe_machine(),
        "mode": selection_name,
        "reliability": selection["reliability"] if env["source"] != "local" else "exploratory",
        "suite": {
            "name": config.suite["name"],
            "version": config.suite["version"],
            "revision": config.suite["revision"],
            "pyperf_version": pyperf.__version__,
            "selection_id": selection_id(config.suite, selection_name, selection),
            "benchmarks": selection["benchmarks"],
            "pyperf_args": selection["pyperf_args"],
            "timeout_seconds": selection["timeout_seconds"],
        },
        "runtimes": [
            {
                **adapter.describe(),
                "status": "skipped" if plan[adapter.id] else "pending",
                "error": plan[adapter.id],
            }
            for adapter in adapters
        ],
        "measurement": measurement_settings([a.id for a in adapters]),
        "jobs": [],
    }
    records = {record["id"]: record for record in state["runtimes"]}
    write_json(state_path, state)

    # 1. Install everything before timing anything: no compilation during measurements.
    ready: list[RuntimeAdapter] = []
    for adapter in adapters:
        if plan[adapter.id]:
            continue
        record = records[adapter.id]
        log = work / "logs" / adapter.id / "install.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.touch()
        print(f"installing {adapter.id}", flush=True)
        try:
            record.update(adapter.install(work, log))
            record["status"] = "ready"
            ready.append(adapter)
        except Unsupported as exc:
            record.update(status="unsupported", error=str(exc))
        except Exception as exc:  # one broken runtime must not hide the others
            record.update(status="install_failed", error=f"{exc}\n{tail(log)}"[:6000])
        print(
            f"  {record['status']}: {record['error'] or record.get('version_string')}", flush=True
        )
        write_json(state_path, state)

    # 2. Time serially.
    for benchmark in selection["benchmarks"]:
        for adapter in ready:
            record = records[adapter.id]
            log = work / "logs" / adapter.id / f"{benchmark}.log"
            output = work / "pyperf" / adapter.id / f"{benchmark}.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                sys.executable, "-m", "pyperformance", "run",
                "--python", record["executable"],
                "--benchmarks", benchmark,
                "--timeout", str(selection["timeout_seconds"]),
                *selection["pyperf_args"],
                "--output", str(output),
            ]  # fmt: skip
            measurement = state["measurement"]
            if measurement["cpu_affinity"]:
                cmd += ["--affinity", measurement["cpu_affinity"]]
            if adapter.id in measurement["loops"]:
                cmd += ["--same-loops", measurement["loops"][adapter.id]["path"]]
            print(f"running {benchmark} on {adapter.id}", flush=True)
            started = time.monotonic()
            code, timed_out = run_logged(
                cmd,
                log,
                cwd=work / "exec",
                timeout=selection["timeout_seconds"] + SETUP_ALLOWANCE_SECONDS,
            )
            text = log.read_text(encoding="utf-8", errors="replace")
            status = classify(benchmark, code, timed_out, text, output.exists())
            venv = re.findall(r"^# (\S+/venv/[^/\s]+)/bin/python", text, re.MULTILINE)
            state["jobs"].append(
                {
                    "runtime_id": adapter.id,
                    "benchmark": benchmark,
                    "status": status,
                    "exit_code": code,
                    "duration_seconds": round(time.monotonic() - started, 1),
                    "error": None if status == "passed" else error_excerpt(text),
                    "log": str(log.relative_to(work)),
                    "output": str(output.relative_to(work)) if output.exists() else None,
                    "venv": venv[-1] if venv else None,
                }
            )
            print(f"  {status}", flush=True)
            write_json(state_path, state)

    # 3. Record what was actually installed in each benchmark venv, then clean up.
    for adapter in ready:
        venvs = sorted(
            {j["venv"] for j in state["jobs"] if j["runtime_id"] == adapter.id and j["venv"]}
        )
        packages: set[str] = set()
        for venv in venvs:
            done = subprocess.run(
                [f"{venv}/bin/python", "-m", "pip", "freeze", "--all"],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            packages.update(done.stdout.split("\n"))
        records[adapter.id]["benchmark_packages"] = sorted(packages - {""})
    state["finished_at_utc"] = utc_now()
    write_json(state_path, state)
    for adapter in adapters:
        adapter.cleanup(work)
    shutil.rmtree(work / "exec", ignore_errors=True)
    return state_path
