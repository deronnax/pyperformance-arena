"""Paired comparisons inside one cohort (one job on one machine), and history.

speedup = baseline_time / candidate_time; above 1 the candidate is faster.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from typing import Any

from . import BASELINE_ID

Key = tuple[str, str]  # (selected benchmark, pyperf benchmark name)

COHORT_FIELDS = (
    "architecture",
    "runner_class",
    "runner_label",
    "machine_id",
    "mode",
)
SUITE_FIELDS = ("name", "revision", "selection_id")


def speedup(baseline_seconds: float, candidate_seconds: float) -> float:
    if not (baseline_seconds > 0 and candidate_seconds > 0):
        raise ValueError("timings must be positive")
    return baseline_seconds / candidate_seconds


def geometric_mean(ratios: list[float]) -> float:
    if not ratios:
        raise ValueError("geometric mean of nothing")
    return math.exp(math.fsum(map(math.log, ratios)) / len(ratios))


def measurement_id(result_set: dict[str, Any]) -> str:
    """Affinity and fixed-loop references; older result sets have neither."""
    measurement = result_set.get("measurement") or {}
    loops = measurement.get("loops") or {}
    fixed = ",".join(f"{k}:{v['sha256'][:12]}" for k, v in sorted(loops.items()))
    return f"affinity={measurement.get('cpu_affinity')};loops={fixed or 'calibrated'}"


def series_differences(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    """Why two result sets must not be put on the same history line."""
    differences = [f for f in COHORT_FIELDS if a[f] != b[f]]
    differences += [f"suite.{f}" for f in SUITE_FIELDS if a["suite"][f] != b["suite"][f]]
    if measurement_id(a) != measurement_id(b):
        differences.append("measurement")
    return differences


def values(result: dict[str, Any]) -> list[float]:
    return [v for run in result["runs"] for v in run["values"]]


def welch_significant(a: list[float], b: list[float]) -> bool:
    """Two-sided Welch t-test at 95 %, using pyperf's critical values.

    bench_runner uses pyperf's pooled test, which requires equal sample sizes; runtimes here
    produce different numbers of values (pyperf uses other settings for JIT runtimes). With equal
    sizes the statistic is the same, and the Welch degrees of freedom are never higher.
    """
    from pyperf._utils import tdist95conf_level

    mean_a, mean_b = statistics.fmean(a), statistics.fmean(b)
    var_a, var_b = statistics.variance(a) / len(a), statistics.variance(b) / len(b)
    if var_a + var_b == 0:
        return mean_a != mean_b
    t = (mean_a - mean_b) / math.sqrt(var_a + var_b)
    df = (var_a + var_b) ** 2 / (var_a**2 / (len(a) - 1) + var_b**2 / (len(b) - 1))
    return abs(t) >= tdist95conf_level(math.floor(df))


def significance(base: dict[str, Any], cand: dict[str, Any]) -> bool | None:
    """Per-benchmark significance screen; None when either side has 3 values or fewer.

    Values from separate worker processes are not fully independent, so this is a screen,
    not a calibrated probability.
    """
    a, b = values(base), values(cand)
    if len(a) <= 3 or len(b) <= 3:
        return None
    return welch_significant(a, b)


def workload_mismatch(
    base_set: dict[str, Any], base: dict[str, Any], cand_set: dict[str, Any], cand: dict[str, Any]
) -> str | None:
    """Why two measurements cannot be divided by one another (None if they can)."""
    for field in ("architecture", "machine_id", "run_id"):
        if base_set[field] != cand_set[field]:
            return f"different {field}"
    if base_set["suite"]["revision"] != cand_set["suite"]["revision"]:
        return "different suite revision"
    benchmark = base["benchmark"]
    sources = (base_set["suite"]["benchmark_sources"], cand_set["suite"]["benchmark_sources"])
    if benchmark != cand["benchmark"] or base["name"] != cand["name"]:
        return "different benchmark"
    if sources[0].get(benchmark) != sources[1].get(benchmark):
        return "different benchmark source"
    if base["unit"] != cand["unit"]:
        return f"different units ({base['unit']} vs {cand['unit']})"
    if base["inner_loops"] != cand["inner_loops"]:
        return "different workload parameters (inner_loops)"
    return None


def benchmark_universe(result_set: dict[str, Any]) -> list[Key]:
    """Every benchmark that counts towards coverage: the denominator M."""
    names: dict[str, set[str]] = {b: set() for b in result_set["suite"]["benchmarks"]}
    for result in result_set["results"]:
        if result["status"] == "passed":
            names[result["benchmark"]].add(result["name"])
    return [(b, n) for b, found in names.items() for n in sorted(found or {b})]


def _lookup(result_set: dict[str, Any], runtime_id: str) -> dict[Key, dict[str, Any]]:
    mine = [r for r in result_set["results"] if r["runtime_id"] == runtime_id]
    exact = {(r["benchmark"], r["name"]): r for r in mine}
    by_benchmark = {r["benchmark"]: r for r in mine if r["status"] != "passed"}
    found = {}
    for key in benchmark_universe(result_set):
        if key in exact:
            found[key] = exact[key]
        elif key[0] in by_benchmark:
            found[key] = by_benchmark[key[0]]
    return found


def is_unstable(result: dict[str, Any], threshold: float) -> bool:
    if not result["stdev"] or not result["mean"]:
        return False
    return result["stdev"] / result["mean"] > threshold


def coverage(result_set: dict[str, Any], runtime_id: str) -> dict[str, Any]:
    universe = benchmark_universe(result_set)
    found = _lookup(result_set, runtime_id)
    counts = Counter(found[k]["status"] if k in found else "not_run" for k in universe)
    return {"passed": counts["passed"], "selected": len(universe), "by_status": dict(counts)}


def compare_pair(
    result_set: dict[str, Any], baseline: str, candidate: str, thresholds: dict[str, Any]
) -> dict[str, Any]:
    universe = benchmark_universe(result_set)
    base_results, cand_results = _lookup(result_set, baseline), _lookup(result_set, candidate)
    limit = thresholds["unstable_relative_stdev"]
    rows, ratios, unstable = [], [], 0
    for key in universe:
        base, cand = base_results.get(key), cand_results.get(key)
        row: dict[str, Any] = {
            "benchmark": key[0],
            "name": key[1],
            "baseline_status": base["status"] if base else "not_run",
            "candidate_status": cand["status"] if cand else "not_run",
            "speedup": None,
            "excluded_reason": None,
            "unstable": False,
            "significant": None,
        }
        if row["baseline_status"] != "passed":
            row["excluded_reason"] = f"baseline {row['baseline_status']}"
        elif row["candidate_status"] != "passed":
            row["excluded_reason"] = f"candidate {row['candidate_status']}"
        else:
            row["excluded_reason"] = workload_mismatch(result_set, base, result_set, cand)
        if row["excluded_reason"] is None:
            row["speedup"] = speedup(base["median"], cand["median"])
            row["unstable"] = is_unstable(base, limit) or is_unstable(cand, limit)
            row["significant"] = significance(base, cand)
            unstable += row["unstable"]
            ratios.append(row["speedup"])
        rows.append(row)

    common, selected = len(ratios), len(universe)
    reason = None
    if common < thresholds["min_common_benchmarks"]:
        reason = (
            f"{common} common benchmarks, at least {thresholds['min_common_benchmarks']} needed"
        )
    elif common / selected < thresholds["min_common_fraction"]:
        reason = (
            f"only {common}/{selected} benchmarks in common, "
            f"at least {thresholds['min_common_fraction']:.0%} needed"
        )
    return {
        "baseline": baseline,
        "candidate": candidate,
        "common": common,
        "selected": selected,
        "aggregate_speedup": None if reason else geometric_mean(ratios),
        "insufficient_reason": reason,
        "min_speedup": min(ratios, default=None),
        "max_speedup": max(ratios, default=None),
        "unstable_count": unstable,
        "not_significant_count": sum(r["significant"] is False for r in rows),
        "rows": rows,
    }


def compare_result_set(result_set: dict[str, Any], thresholds: dict[str, Any]) -> dict[str, Any]:
    ids = [r["id"] for r in result_set["runtimes"]]
    ready = [r["id"] for r in result_set["runtimes"] if r["status"] == "ready"]
    return {
        "run_id": result_set["run_id"],
        "thresholds": thresholds,
        "coverage": {i: coverage(result_set, i) for i in ids},
        "pairs": [compare_pair(result_set, b, c, thresholds) for b in ready for c in ids if b != c],
    }


def history(result_sets: list[dict[str, Any]], thresholds: dict[str, Any]) -> list[dict[str, Any]]:
    """Each point is a ratio against the CPython baseline of that same run."""
    series: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for result_set in sorted(result_sets, key=lambda s: s["created_at_utc"]):
        for runtime in result_set["runtimes"]:
            if runtime["id"] == BASELINE_ID or runtime["status"] != "ready":
                continue
            pair = compare_pair(result_set, BASELINE_ID, runtime["id"], thresholds)
            baseline = next(r for r in result_set["runtimes"] if r["id"] == BASELINE_ID)
            point = {
                "run_id": result_set["run_id"],
                "created_at_utc": result_set["created_at_utc"],
                "speedup": pair["aggregate_speedup"],
                "common": pair["common"],
                "selected": pair["selected"],
                "version": runtime.get("implementation_version"),
                "baseline_version": baseline.get("implementation_version"),
                "cpu_model": result_set["machine"]["cpu_model"],
            }
            for first, entry in series:
                if entry["runtime_id"] == runtime["id"] and not series_differences(
                    first, result_set
                ):
                    entry["points"].append(point)
                    break
            else:
                entry = {
                    **{f: result_set[f] for f in COHORT_FIELDS},
                    "selection_id": result_set["suite"]["selection_id"],
                    "measurement_id": measurement_id(result_set),
                    "runtime_id": runtime["id"],
                    "baseline_id": BASELINE_ID,
                    "points": [point],
                }
                series.append((result_set, entry))
    return [entry for _, entry in series]
