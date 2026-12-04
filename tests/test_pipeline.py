import json
import shutil
from pathlib import Path

import pytest

from runner.collect import parse_pyperf
from runner.config import load_config
from runner.execute import classify, requested_runtimes
from runner.install import InstallError, PrebuiltAdapter, download, make_adapters, verify_build
from runner.publish import aggregate, merge
from runner.validate import InvalidResult, validate_result_set
from tests.factory import result_set

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("code", "timed_out", "log", "output", "expected"),
    [
        (0, False, "[1/1] nbody...", True, "passed"),
        (1, False, "ERROR: Benchmark nbody failed: could not install requirements", False,
         "dependency_error"),
        (1, False, "ERROR: Benchmark nbody timed out", False, "timeout"),
        (None, True, "", False, "timeout"),
        (1, False, "[1/1] nbody...\nERROR: Benchmark nbody failed: boom", False, "failed"),
        (1, False, "ERROR: No benchmark was run", False, "unsupported"),
        (0, False, "", False, "failed"),
    ],
)  # fmt: skip
def test_classify(code, timed_out, log, output, expected):
    assert classify("nbody", code, timed_out, log, output) == expected


def test_parse_real_pyperf_file():
    """The fixture is unmodified output of an exploratory local pyperformance run."""
    [entry] = parse_pyperf(FIXTURES / "nbody.pypy.pyperf.json")
    assert entry["name"] == "nbody"
    assert entry["unit"] == "second"
    assert entry["median"] > 0
    assert entry["value_count"] == sum(len(r["values"]) for r in entry["runs"])
    assert any(r["warmups"] for r in entry["runs"])
    assert all(r["mem_max_rss"] > 0 for r in entry["runs"])


def test_expensive_builds_are_opt_in():
    config = load_config()
    adapters = make_adapters(config, "x86_64")
    plan = requested_runtimes(adapters, {"cpython", "pypy"}, False, config)
    assert plan["cpython-default"] is None and plan["pypy-official-jit"] is None
    assert "expensive" in plan["cpython-pgo-lto"]
    assert plan["graalpy-native-community"]
    plan = requested_runtimes(adapters, {"cpython"}, True, config)
    assert plan["cpython-pgo-lto"] is None
    assert requested_runtimes(adapters, {"pypy"}, False, config)["cpython-default"] is None


def test_unpinned_platform_is_unsupported(tmp_path):
    from runner.install import Unsupported

    spec = load_config().runtimes["pypy"]
    for arch, system in [("riscv64", "Linux"), ("x86_64", "Darwin")]:
        with pytest.raises(Unsupported):
            PrebuiltAdapter("pypy", spec, arch, system).install(tmp_path, tmp_path / "log")


def test_checksum_mismatch_is_rejected(tmp_path):
    source = tmp_path / "artifact"
    source.write_bytes(b"tampered")
    with pytest.raises(InstallError, match="checksum"):
        download(source.as_uri(), "0" * 64, tmp_path / "out" / "artifact")


def test_build_flags_must_demonstrably_apply():
    rules = load_config().builds["cpython"]["pgo-lto"]["verify"]
    good = {"config_args": "'--enable-optimizations' '--with-lto'", "pydebug": False}
    assert verify_build(good, "gcc -flto -fprofile-use", rules) == []
    assert verify_build(good, "gcc -flto", rules)
    assert verify_build({**good, "config_args": "'--with-lto'"}, "-flto -fprofile-use", rules)
    assert verify_build({**good, "pydebug": True}, "-flto -fprofile-use", rules)


def test_schema_accepts_statuses_without_numbers():
    validate_result_set(result_set())


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda d: d["results"][-1].update(median=0),  # artificial zero on a failure
        lambda d: d["results"][0].update(median=0),
        lambda d: d["results"].pop(),  # a failure silently vanishing
        lambda d: d["results"].append(d["results"][0]),
        lambda d: d.update(run_id="../escape"),
        lambda d: d.update(actions_run_url="javascript:alert(1)"),
        lambda d: d["results"][0].update(status="great"),
    ],
)
def test_schema_rejects_dishonest_data(corrupt):
    data = result_set()
    corrupt(data)
    with pytest.raises(InvalidResult):
        validate_result_set(data)


def write_incoming(root: Path, data: dict) -> Path:
    for result in data["results"]:
        if result["status"] == "passed":
            relative = f"raw/{data['run_id']}/{result['runtime_id']}/{result['benchmark']}.json"
            result["raw_result_path"] = relative
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
            (root / relative).write_text("{}")
    path = root / "results" / f"{data['run_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return root


def test_merge_accumulates_and_never_overwrites(tmp_path):
    config, store = load_config(), tmp_path / "store"
    assert aggregate(config, store)["runs"] == []  # first deployment: no history yet
    first = write_incoming(tmp_path / "in1", result_set())
    assert merge(first, store) == (["test-run-x86_64"], [])
    assert merge(first, store) == ([], [])  # idempotent
    write_incoming(tmp_path / "in2", result_set(run_id="second"))
    assert merge(tmp_path / "in2", store) == (["second"], [])
    assert len(aggregate(config, store)["runs"]) == 2
    changed = write_incoming(tmp_path / "in3", result_set(mode="full"))
    added, [error] = merge(changed, store)
    assert added == [] and "already published" in error


def test_merge_rejects_missing_raw_output(tmp_path):
    source = write_incoming(tmp_path / "in", result_set())
    shutil.rmtree(source / "raw")
    added, [error] = merge(source, tmp_path / "store")
    assert added == [] and "does not exist" in error


def test_loop_references_round_trip(tmp_path, monkeypatch):
    """Exported references are readable by pyperformance's own --same-loops parser."""
    from pyperformance.run import get_loops_from_file

    from runner.collect import export_loops
    from runner.execute import measurement_settings

    data = result_set(reliability="indicative", mode="full")
    raw = "raw/test-run-x86_64/pypy-test/nbody.pyperf.json"
    (tmp_path / raw).parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "nbody.pypy.pyperf.json", tmp_path / raw)
    for result in data["results"]:
        result["raw_result_path"] = raw if result["runtime_id"] == "pypy-test" else None
        if result["runtime_id"] != "pypy-test":
            result["status"] = "failed"
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "test-run-x86_64.json").write_text(json.dumps(data))
    [written] = export_loops(tmp_path, "test-run-x86_64", tmp_path / "loops")
    assert written.name == "pypy-test.json"
    assert get_loops_from_file(str(written)) == {"nbody": 16}

    monkeypatch.setenv("ARENA_LOOPS_DIR", str(tmp_path / "loops"))
    monkeypatch.setenv("ARENA_CPU_AFFINITY", "2-3")
    settings = measurement_settings(["pypy-test", "cpython-default"])
    assert settings["cpu_affinity"] == "2-3"
    assert list(settings["loops"]) == ["pypy-test"]
    assert settings["loops"]["pypy-test"]["benchmarks"] == ["nbody"]


def test_loop_references_refuse_exploratory_runs(tmp_path):
    from runner.collect import export_loops

    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "test-run-x86_64.json").write_text(json.dumps(result_set()))
    with pytest.raises(ValueError, match="non-exploratory"):
        export_loops(tmp_path, "test-run-x86_64", tmp_path / "loops")
