"""Synthetic result sets for tests only. These are NOT measurements."""

from __future__ import annotations

import copy
from typing import Any

from runner.collect import empty_result

THRESHOLDS = {
    "min_common_benchmarks": 2,
    "min_common_fraction": 0.5,
    "unstable_relative_stdev": 0.1,
}
BENCHMARKS = ["alpha", "beta", "gamma", "delta"]


def runtime(runtime_id: str, interpreter: str, status: str = "ready") -> dict[str, Any]:
    record = {
        "id": runtime_id,
        "interpreter": interpreter,
        "build_variant": "default",
        "build_flags": [],
        "pinned_version": "0.0.0",
        "interpreter_revision": "test",
        "distribution": "test",
        "status": status,
        "error": None if status == "ready" else "synthetic",
    }
    if status == "ready":
        record.update(
            implementation_version="0.0.0",
            python_language_version="3.0.0",
            version_string="test",
            compiler="test",
        )
    return record


def passed(runtime_id: str, benchmark: str, seconds: float, **override: Any) -> dict[str, Any]:
    return {
        **empty_result(runtime_id, benchmark, "passed", None),
        "unit": "second",
        "median": seconds,
        "mean": seconds,
        "stdev": seconds / 100,
        "mad": seconds / 100,
        "value_count": 3,
        "inner_loops": 1,
        "runs": [{"loops": 1, "warmups": [seconds], "values": [seconds] * 3}],
        **override,
    }


def result_set(**override: Any) -> dict[str, Any]:
    base = {
        "schema_version": 1,
        "run_id": "test-run-x86_64",
        "created_at_utc": "2000-01-01T00:00:00Z",
        "complete": True,
        "source": "local",
        "runner_class": "local",
        "runner_label": "test",
        "machine_id": "local:test",
        "actions_run_url": None,
        "architecture": "x86_64",
        "mode": "smoke",
        "reliability": "exploratory",
        "machine": {
            "cpu_model": "synthetic",
            "logical_cpus": 1,
            "kernel": "test",
            "os": "test",
            "toolchains": {},
        },
        "suite": {
            "name": "pyperformance",
            "version": "1.14.0",
            "revision": "test",
            "pyperf_version": "2.10.0",
            "selection_id": "test-1",
            "benchmarks": list(BENCHMARKS),
            "benchmark_sources": {b: f"hash-{b}" for b in BENCHMARKS},
            "pyperf_args": [],
        },
        "runtimes": [runtime("cpython-default", "cpython"), runtime("pypy-test", "pypy")],
        "results": [passed("cpython-default", b, 2.0) for b in BENCHMARKS]
        + [
            passed("pypy-test", "alpha", 1.0),
            passed("pypy-test", "beta", 4.0),
            empty_result("pypy-test", "gamma", "dependency_error", "pip failed"),
            empty_result("pypy-test", "delta", "timeout", "too slow"),
        ],
    }
    return {**copy.deepcopy(base), **override}
