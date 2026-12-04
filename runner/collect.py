"""Normalise a run's state and raw pyperf files into a validated result set.

Statistics come from the upstream `pyperf` API. The reference timing estimator is
the median of all non-warmup values; mean, standard deviation and MAD are kept.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION
from .config import Config
from .util import read_json, utc_now, write_json
from .validate import validate_result_set

METADATA_KEYS = (
    "python_implementation",
    "python_version",
    "performance_version",
    "perf_version",
    "loops",
    "inner_loops",
    "cpu_affinity",
    "cpu_config",
    "load_avg_1min",
    "timer",
)


def benchmark_source_hashes(benchmarks: list[str]) -> dict[str, str]:
    """Content hash of each benchmark's directory in the installed suite."""
    from pyperformance._manifest import load_manifest

    directories = {b.name: Path(b.runscript).parent for b in load_manifest(None).benchmarks}
    hashes = {}
    for name in benchmarks:
        digest = hashlib.sha256()
        root = directories[name]
        for path in sorted(root.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(str(path.relative_to(root)).encode() + b"\0")
                digest.update(path.read_bytes() + b"\0")
        hashes[name] = digest.hexdigest()
    return hashes


def empty_result(runtime_id: str, benchmark: str, status: str, error: str | None) -> dict[str, Any]:
    """A status without a measurement. Never carries a number."""
    return {
        "runtime_id": runtime_id,
        "benchmark": benchmark,
        "name": benchmark,
        "status": status,
        "unit": None,
        "median": None,
        "mean": None,
        "stdev": None,
        "mad": None,
        "value_count": 0,
        "inner_loops": None,
        "runs": [],
        "metadata": {},
        "error": error,
        "duration_seconds": None,
        "log_path": None,
        "raw_result_path": None,
    }


def parse_pyperf(path: Path) -> list[dict[str, Any]]:
    import pyperf

    parsed = []
    for bench in pyperf.BenchmarkSuite.load(str(path)):
        values = list(bench.get_values())
        metadata = bench.get_metadata()
        runs = [
            {
                "loops": run.get_total_loops(),
                "warmups": [value for _, value in run.warmups],
                "values": list(run.values),
                # Peak RSS of the worker process in bytes, as bench_runner reads it.
                "mem_max_rss": run.get_metadata().get("mem_max_rss"),
            }
            for run in bench.get_runs()
        ]
        parsed.append(
            {
                "name": bench.get_name(),
                "unit": bench.get_unit(),
                "median": bench.median(),
                "mean": bench.mean(),
                "stdev": bench.stdev() if len(values) > 1 else None,
                "mad": bench.median_abs_dev() if len(values) > 1 else None,
                "value_count": len(values),
                "inner_loops": metadata.get("inner_loops", 1),
                "runs": runs,
                "metadata": {k: metadata[k] for k in METADATA_KEYS if k in metadata},
            }
        )
    return parsed


def collect(config: Config, work: Path, data: Path) -> Path:
    state = read_json(work / "state.json")
    arch = state["architecture"]
    env = state["environment"]
    run_number = os.environ.get("GITHUB_RUN_ID")
    if run_number:
        run_id = f"{run_number}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}-{arch}"
    else:
        stamp = state["created_at_utc"].replace(":", "").replace("-", "")
        run_id = f"local-{stamp}-{arch}"

    raw_root = data / "raw" / run_id

    def publish(source: Path, runtime_id: str, name: str) -> str | None:
        if not source.is_file():
            return None
        target = raw_root / runtime_id / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return target.relative_to(data).as_posix()

    suite = state["suite"]
    sources = benchmark_source_hashes(suite["benchmarks"])
    jobs = {(j["runtime_id"], j["benchmark"]): j for j in state["jobs"]}
    runtimes, results = [], []
    for record in state["runtimes"]:
        runtime = {k: v for k, v in record.items() if k != "executable"}
        if runtime["status"] == "pending":
            runtime.update(status="install_failed", error="run ended before installation finished")
        install_log = work / "logs" / runtime["id"] / "install.log"
        runtime["install_log_path"] = publish(install_log, runtime["id"], "install.log")
        runtimes.append(runtime)

        for benchmark in suite["benchmarks"]:
            job = jobs.get((runtime["id"], benchmark))
            if job is None:
                status = {"skipped": "skipped", "unsupported": "unsupported"}.get(
                    runtime["status"], "not_run"
                )
                reason = runtime["error"]
                if runtime["status"] == "ready":
                    reason = "the run ended before this benchmark was reached"
                results.append(empty_result(runtime["id"], benchmark, status, reason))
                continue

            log_path = publish(work / job["log"], runtime["id"], f"{benchmark}.log")
            parsed, status, error, raw_path = [], job["status"], job["error"], None
            if job["output"]:
                raw_path = publish(work / job["output"], runtime["id"], f"{benchmark}.pyperf.json")
            if status == "passed":
                try:
                    parsed = parse_pyperf(work / job["output"])
                    _check_provenance(parsed, runtime["interpreter"], suite["version"])
                except Exception as exc:
                    parsed, status, error = [], "failed", f"unusable pyperf output: {exc}"
            common = {
                "duration_seconds": job["duration_seconds"],
                "log_path": log_path,
                "raw_result_path": raw_path,
            }
            if not parsed:
                results.append({**empty_result(runtime["id"], benchmark, status, error), **common})
            for entry in parsed:
                results.append(
                    {
                        "runtime_id": runtime["id"],
                        "benchmark": benchmark,
                        "status": "passed",
                        "error": None,
                        **entry,
                        **common,
                    }
                )

    result_set = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "created_at_utc": state["created_at_utc"],
        "finished_at_utc": state["finished_at_utc"],
        "collected_at_utc": utc_now(),
        "complete": state["finished_at_utc"] is not None,
        **env,
        "architecture": arch,
        "mode": state["mode"],
        "reliability": state["reliability"],
        "machine": state["machine"],
        "suite": {**suite, "benchmark_sources": sources},
        "measurement": _public_measurement(state.get("measurement")),
        "runtimes": runtimes,
        "results": results,
    }
    validate_result_set(result_set, data)
    path = data / "results" / f"{run_id}.json"
    write_json(path, result_set)
    return path


def _public_measurement(measurement: dict[str, Any] | None) -> dict[str, Any]:
    """Drop host paths; keep what identifies the settings."""
    measurement = measurement or {"cpu_affinity": None, "loops": {}}
    return {
        "cpu_affinity": measurement["cpu_affinity"],
        "loops": {
            runtime_id: {"sha256": entry["sha256"], "benchmarks": entry["benchmarks"]}
            for runtime_id, entry in measurement["loops"].items()
        },
    }


def export_loops(data: Path, run_id: str, out: Path) -> list[Path]:
    """Write one --same-loops reference file per runtime from a stored run's raw pyperf files."""
    import pyperf

    result_set = read_json(data / "results" / f"{run_id}.json")
    if result_set["reliability"] == "exploratory" or result_set["mode"] == "custom":
        raise ValueError("loop references must come from a non-exploratory run")
    written = []
    for runtime in result_set["runtimes"]:
        paths = sorted(
            {
                r["raw_result_path"]
                for r in result_set["results"]
                if r["runtime_id"] == runtime["id"] and r["status"] == "passed"
            }
        )
        benchmarks = [b for p in paths for b in pyperf.BenchmarkSuite.load(str(data / p))]
        if not benchmarks:
            continue
        out.mkdir(parents=True, exist_ok=True)
        target = out / f"{runtime['id']}.json"
        pyperf.BenchmarkSuite(benchmarks).dump(str(target), replace=True)
        written.append(target)
    return written


def _check_provenance(parsed: list[dict[str, Any]], interpreter: str, suite_version: str) -> None:
    for entry in parsed:
        metadata = entry["metadata"]
        implementation = metadata.get("python_implementation")
        if implementation != interpreter:
            raise ValueError(f"measured implementation is {implementation}, not {interpreter}")
        if metadata.get("performance_version") != suite_version:
            raise ValueError(f"suite version is {metadata.get('performance_version')}")
        if not entry["median"] > 0:
            raise ValueError("non-positive timing")
