"""Benchmark pipeline: install -> execute -> collect -> compare -> publish."""

SCHEMA_VERSION = 1
BASELINE_ID = "cpython-default"
STATUSES = (
    "passed",
    "failed",
    "unsupported",
    "dependency_error",
    "timeout",
    "skipped",
    "not_run",
)
