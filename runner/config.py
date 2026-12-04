from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .util import ROOT


@dataclass(frozen=True)
class Config:
    runtimes: dict[str, Any]
    builds: dict[str, Any]
    suite: dict[str, Any]
    comparison: dict[str, Any]
    selections: dict[str, Any]


def load_config(directory: Path = ROOT / "config") -> Config:
    def read(name: str) -> dict[str, Any]:
        with (directory / name).open("rb") as fp:
            return tomllib.load(fp)

    benchmarks = read("benchmarks.toml")
    return Config(
        runtimes=read("runtimes.toml")["runtimes"],
        builds=read("builds.toml"),
        suite=benchmarks["suite"],
        comparison=benchmarks["comparison"],
        selections=benchmarks["selections"],
    )


def selection_id(suite: dict[str, Any], name: str, selection: dict[str, Any]) -> str:
    """Identity of a workload set: suite release, benchmark list and pyperf settings."""
    identity = json.dumps(
        [suite["version"], sorted(selection["benchmarks"]), selection["pyperf_args"]]
    )
    return f"{name}-{hashlib.sha256(identity.encode()).hexdigest()[:12]}"
