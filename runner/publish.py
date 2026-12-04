"""Merge new results into the durable data directory and rebuild its indexes."""

from __future__ import annotations

import filecmp
import shutil
from pathlib import Path
from typing import Any

from . import BASELINE_ID, SCHEMA_VERSION
from .compare import compare_result_set, history, measurement_id
from .config import Config
from .util import read_json, utc_now, write_json
from .validate import validate_result_set


def merge(incoming: Path, data: Path) -> tuple[list[str], list[str]]:
    """Copy every valid result set found below `incoming`. Returns (added, errors)."""
    added, errors = [], []
    for path in sorted(incoming.rglob("results/*.json")):
        source = path.parent.parent
        try:
            result_set = read_json(path)
            validate_result_set(result_set, source)
            run_id = result_set["run_id"]
            if path.stem != run_id:
                raise ValueError("file name does not match run_id")
            target = data / "results" / path.name
            if target.exists():
                if not filecmp.cmp(path, target, shallow=False):
                    raise ValueError("a different result set with this run_id is already published")
                continue
            if (source / "raw" / run_id).is_dir():
                shutil.copytree(source / "raw" / run_id, data / "raw" / run_id, dirs_exist_ok=True)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            added.append(run_id)
        except Exception as exc:
            errors.append(f"{path}: {exc}")
    return added, errors


def aggregate(config: Config, data: Path) -> dict[str, Any]:
    """Rebuild comparisons and manifest.json from the stored result sets."""
    result_sets = []
    for path in sorted((data / "results").glob("*.json")):
        result_set = read_json(path)
        validate_result_set(result_set, data)
        result_sets.append(result_set)

    runs = []
    for result_set in sorted(result_sets, key=lambda s: s["created_at_utc"], reverse=True):
        run_id = result_set["run_id"]
        comparisons = compare_result_set(result_set, config.comparison)
        write_json(data / "comparisons" / f"{run_id}.json", comparisons)
        runs.append(
            {
                **{
                    k: result_set[k]
                    for k in (
                        "run_id",
                        "created_at_utc",
                        "architecture",
                        "source",
                        "runner_class",
                        "runner_label",
                        "machine_id",
                        "mode",
                        "reliability",
                        "complete",
                        "actions_run_url",
                    )  # fmt: skip
                },
                "os": result_set["machine"]["os"],
                "cpu_model": result_set["machine"]["cpu_model"],
                "suite_version": result_set["suite"]["version"],
                "selection_id": result_set["suite"]["selection_id"],
                "measurement_id": measurement_id(result_set),
                "has_comparison": any(
                    p["baseline"] == BASELINE_ID and p["aggregate_speedup"] is not None
                    for p in comparisons["pairs"]
                ),
                "results_path": f"results/{run_id}.json",
                "comparisons_path": f"comparisons/{run_id}.json",
            }
        )
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utc_now(),
        "baseline_id": BASELINE_ID,
        "thresholds": config.comparison,
        "runs": runs,
        "history": history(result_sets, config.comparison),
    }
    write_json(data / "manifest.json", manifest)
    return manifest
