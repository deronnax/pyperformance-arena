"""Describe the host. Everything here is read from the machine, never assumed."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def architecture() -> str:
    machine = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(machine, machine)


def _output(*cmd: str) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() or None


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def _cpu_model() -> str | None:
    cpuinfo = _read("/proc/cpuinfo") or ""
    match = re.search(r"^model name\s*:\s*(.+)$", cpuinfo, re.MULTILINE)
    if match:
        return match.group(1).strip()
    lscpu = _output("lscpu") or ""
    fields = dict(
        (key.strip(), value.strip())
        for key, _, value in (line.partition(":") for line in lscpu.splitlines())
    )
    parts = [fields.get("Vendor ID"), fields.get("Model name")]
    if any(p and p != "-" for p in parts):
        return " ".join(p for p in parts if p and p != "-")
    return _output("sysctl", "-n", "machdep.cpu.brand_string")


def _os_name() -> str:
    release = _read("/etc/os-release") or ""
    match = re.search(r'^PRETTY_NAME="?([^"\n]+)', release, re.MULTILINE)
    return match.group(1) if match else platform.platform()


def _first_line(text: str | None) -> str | None:
    return text.splitlines()[0] if text else None


def describe_machine() -> dict[str, Any]:
    meminfo = re.search(r"MemTotal:\s*(\d+)", _read("/proc/meminfo") or "")
    return {
        "cpu_model": _cpu_model(),
        "logical_cpus": os.cpu_count(),
        "memory_kib": int(meminfo.group(1)) if meminfo else None,
        "kernel": platform.release(),
        "os": _os_name(),
        "frequency_governor": _read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
        "runner_image": os.environ.get("ImageOS"),
        "runner_image_version": os.environ.get("ImageVersion"),
        "toolchains": {
            "gcc": _first_line(_output("gcc", "--version")),
            "ld": _first_line(_output("ld", "--version")),
            "host_python": platform.python_version(),
        },
    }


def environment() -> dict[str, Any]:
    """Where this run happens. A dedicated host sets ARENA_RUNNER_CLASS/ID."""
    env = os.environ
    github = env.get("GITHUB_ACTIONS") == "true"
    hosted = github and env.get("RUNNER_ENVIRONMENT", "github-hosted") == "github-hosted"
    default_class = "github-hosted-shared" if hosted else "self-hosted" if github else "local"
    runner_class = env.get("ARENA_RUNNER_CLASS") or default_class
    label = env.get("ARENA_RUNNER_LABEL") or ("local" if not github else "unspecified")
    actions_url = None
    if github:
        actions_url = (
            f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}"
            f"/actions/runs/{env['GITHUB_RUN_ID']}/attempts/{env.get('GITHUB_RUN_ATTEMPT', '1')}"
        )
    return {
        "source": "github-hosted-actions"
        if hosted
        else "self-hosted-actions"
        if github
        else "local",
        "runner_class": runner_class,
        "runner_label": label,
        "machine_id": env.get("ARENA_MACHINE_ID") or f"{runner_class}:{label}",
        "actions_run_url": actions_url,
        "project_revision": env.get("GITHUB_SHA"),
    }
