"""Schema validation plus the integrity rules a JSON schema cannot express."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import jsonschema

from .util import ROOT, read_json


class InvalidResult(ValueError):
    pass


def validate_result_set(result_set: dict[str, Any], data: Path | None = None) -> None:
    schema = read_json(ROOT / "schemas" / "result.schema.json")
    errors = sorted(
        jsonschema.Draft202012Validator(schema).iter_errors(result_set), key=lambda e: list(e.path)
    )
    if errors:
        first = errors[0]
        location = "/".join(map(str, first.path)) or "(root)"
        raise InvalidResult(f"schema: {location}: {first.message[:300]}")

    runtime_ids = [r["id"] for r in result_set["runtimes"]]
    if len(set(runtime_ids)) != len(runtime_ids):
        raise InvalidResult("duplicate runtime id")
    seen: set[tuple[str, str, str]] = set()
    for result in result_set["results"]:
        key = (result["runtime_id"], result["benchmark"], result["name"])
        if key in seen:
            raise InvalidResult(f"duplicate result {key}")
        seen.add(key)
        if result["runtime_id"] not in runtime_ids:
            raise InvalidResult(f"result for unknown runtime {result['runtime_id']}")
    covered = {(runtime, benchmark) for runtime, benchmark, _ in seen}
    for runtime in runtime_ids:
        for benchmark in result_set["suite"]["benchmarks"]:
            if (runtime, benchmark) not in covered:
                raise InvalidResult(f"silently missing result: {runtime} / {benchmark}")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", result_set["run_id"]):
        raise InvalidResult("unsafe run_id")

    if data is None:
        return
    root = data.resolve()
    for result in result_set["results"]:
        for field in ("log_path", "raw_result_path"):
            relative = result[field]
            if relative is None:
                continue
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise InvalidResult(f"{field} does not exist inside the data directory: {relative}")
        if result["status"] == "passed" and result["raw_result_path"] is None:
            raise InvalidResult(f"measurement without raw output: {result['name']}")
