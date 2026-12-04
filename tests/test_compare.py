import pytest

from runner.compare import (
    compare_pair,
    compare_result_set,
    coverage,
    geometric_mean,
    history,
    series_differences,
    speedup,
)
from tests.factory import THRESHOLDS, passed, result_set, runtime


def pair(data, thresholds=THRESHOLDS):
    return compare_pair(data, "cpython-default", "pypy-test", thresholds)


def row(data, name):
    return next(r for r in pair(data)["rows"] if r["name"] == name)


def replace(data, runtime_id, benchmark, **changes):
    for result in data["results"]:
        if result["runtime_id"] == runtime_id and result["benchmark"] == benchmark:
            result.update(changes)


def test_speedup_direction():
    assert speedup(2.0, 1.0) == 2.0  # half the time is 2x faster
    assert speedup(1.0, 2.0) == 0.5
    with pytest.raises(ValueError):
        speedup(1.0, 0.0)


def test_geometric_mean_known_example():
    assert geometric_mean([2.0, 0.5]) == pytest.approx(1.0)
    assert geometric_mean([1.0, 2.0, 4.0]) == pytest.approx(2.0)
    with pytest.raises(ValueError):
        geometric_mean([])


def test_aggregate_uses_only_the_successful_intersection():
    outcome = pair(result_set())
    assert (outcome["common"], outcome["selected"]) == (2, 4)
    assert outcome["aggregate_speedup"] == pytest.approx(1.0)  # 2.0 and 0.5


def test_failures_never_become_numbers_and_stay_in_coverage():
    data = result_set()
    assert row(data, "gamma")["speedup"] is None
    assert row(data, "gamma")["excluded_reason"] == "candidate dependency_error"
    assert row(data, "delta")["candidate_status"] == "timeout"
    assert coverage(data, "pypy-test") == {
        "passed": 2,
        "selected": 4,
        "by_status": {"passed": 2, "dependency_error": 1, "timeout": 1},
    }


def test_missing_benchmark_is_not_run():
    data = result_set()
    data["results"] = [
        r for r in data["results"] if (r["runtime_id"], r["benchmark"]) != ("pypy-test", "alpha")
    ]
    assert row(data, "alpha")["candidate_status"] == "not_run"
    assert pair(data)["selected"] == 4


@pytest.mark.parametrize(
    "thresholds",
    [{**THRESHOLDS, "min_common_benchmarks": 3}, {**THRESHOLDS, "min_common_fraction": 0.75}],
)
def test_insufficient_data(thresholds):
    outcome = pair(result_set(), thresholds)
    assert outcome["aggregate_speedup"] is None
    assert outcome["insufficient_reason"]


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"unit": "byte"}, "different units (second vs byte)"),
        ({"inner_loops": 10}, "different workload parameters (inner_loops)"),
    ],
)
def test_mismatched_workloads_are_excluded(changes, reason):
    data = result_set()
    replace(data, "pypy-test", "alpha", **changes)
    assert row(data, "alpha")["excluded_reason"] == reason
    assert pair(data)["common"] == 1


def test_multi_result_benchmark_expands_the_denominator():
    data = result_set()
    data["results"] = [r for r in data["results"] if r["benchmark"] != "gamma"]
    data["results"] += [passed("cpython-default", "gamma", 1.0, name=n) for n in ("g1", "g2")]
    data["results"] += [{**data["results"][-1], "runtime_id": "pypy-test", "status": "failed",
                         "benchmark": "gamma", "name": "gamma", "median": None}]  # fmt: skip
    assert pair(data)["selected"] == 5
    assert row(data, "g1")["candidate_status"] == "failed"


def test_runtime_that_did_not_install_has_no_ratio():
    data = result_set()
    data["runtimes"].append(runtime("graalpy-test", "graalpy", "install_failed"))
    outcome = compare_result_set(data, THRESHOLDS)
    broken = [p for p in outcome["pairs"] if p["candidate"] == "graalpy-test"]
    assert all(p["aggregate_speedup"] is None and p["common"] == 0 for p in broken)
    assert all(p["baseline"] != "graalpy-test" for p in outcome["pairs"])


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"architecture": "aarch64"}, "architecture"),
        ({"machine_id": "dedicated:hx99g"}, "machine_id"),
    ],
)
def test_different_cohorts_never_share_a_history_line(override, field):
    first, second = result_set(), result_set(run_id="second", **override)
    assert series_differences(first, second) == [field]
    assert len(history([first, second], THRESHOLDS)) == 2


def test_different_suite_versions_never_share_a_history_line():
    first, second = result_set(), result_set(run_id="second")
    second["suite"].update(revision="other", selection_id="test-2")
    assert series_differences(first, second) == ["suite.revision", "suite.selection_id"]
    assert len(history([first, second], THRESHOLDS)) == 2


def test_history_accumulates_matching_runs():
    second = result_set(run_id="second", created_at_utc="2000-01-08T00:00:00Z")
    [series] = history([second, result_set()], THRESHOLDS)
    assert [p["run_id"] for p in series["points"]] == ["test-run-x86_64", "second"]


def with_values(data, runtime_id, benchmark, values):
    replace(data, runtime_id, benchmark, runs=[{"loops": 1, "warmups": [], "values": values}])


def test_significance_screen():
    data = result_set()
    with_values(data, "cpython-default", "alpha", [2.0, 2.1, 1.9, 2.0, 2.05])
    with_values(data, "pypy-test", "alpha", [1.0, 1.1, 0.9, 1.0, 1.05])
    with_values(data, "cpython-default", "beta", [2.0, 2.5, 1.5, 2.2, 1.8])
    with_values(data, "pypy-test", "beta", [2.1, 2.4, 1.6, 2.3, 1.7])
    assert row(data, "alpha")["significant"] is True
    assert row(data, "beta")["significant"] is False
    assert pair(data)["not_significant_count"] == 1
    # Too few values: no verdict rather than a guess; never on excluded rows.
    with_values(data, "pypy-test", "beta", [2.0, 2.1])
    assert row(data, "beta")["significant"] is None
    assert row(data, "gamma")["significant"] is None


def test_welch_matches_pyperf_on_equal_sizes_and_accepts_unequal_ones():
    from pyperf._utils import is_significant

    from runner.compare import welch_significant

    cases = [
        ([2.0, 2.1, 1.9, 2.0, 2.05], [1.0, 1.1, 0.9, 1.0, 1.05]),
        ([2.0, 2.5, 1.5, 2.2, 1.8], [2.1, 2.4, 1.6, 2.3, 1.7]),
        ([1.0, 1.02, 0.98, 1.01], [1.05, 1.07, 1.03, 1.06]),
    ]
    for a, b in cases:
        assert welch_significant(a, b) == is_significant(a, b)[0]
    assert welch_significant([2.0, 2.1, 1.9, 2.0], [1.0, 1.1, 0.9, 1.0, 1.05, 0.95, 1.0])
    assert not welch_significant([1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0, 1.0])


def test_fixed_loops_never_share_a_history_line_with_calibrated_runs():
    first, second = result_set(), result_set(run_id="second")
    second["measurement"] = {"cpu_affinity": None, "loops": {"pypy-test": {"sha256": "a" * 64,
                             "benchmarks": ["alpha"]}}}  # fmt: skip
    assert series_differences(first, second) == ["measurement"]
    second["measurement"] = {"cpu_affinity": None, "loops": {}}
    assert series_differences(first, second) == []
