"""Runtime adapters: materialise one pinned interpreter and describe it truthfully."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .config import Config
from .util import run_logged

SANITY_PROGRAM = """
import json, platform, sys, sysconfig
sys.stdout.write(json.dumps({
    "implementation": sys.implementation.name,
    "implementation_version": "%d.%d.%d" % tuple(sys.implementation.version[:3]),
    "python_language_version": platform.python_version(),
    "version_string": sys.version.replace("\\n", " "),
    "compiler": platform.python_compiler(),
    "config_args": sysconfig.get_config_var("CONFIG_ARGS"),
    "cflags": sysconfig.get_config_var("PY_CFLAGS") or sysconfig.get_config_var("CFLAGS"),
    "ldflags": sysconfig.get_config_var("PY_LDFLAGS"),
    "pydebug": bool(sysconfig.get_config_var("Py_DEBUG")),
    "sanity": sum(range(1000)),
}))
"""

IMPLEMENTATION_NAMES = {"cpython": {"cpython"}, "pypy": {"pypy"}, "graalpy": {"graalpy"}}
CPYTHON_REQUIRED_MODULES = ("ssl", "zlib", "ctypes", "sqlite3", "bz2", "lzma", "_json", "venv")


class InstallError(Exception):
    pass


class Unsupported(Exception):
    """No route to this runtime on this platform (not a benchmark incompatibility)."""


class RuntimeAdapter(Protocol):
    id: str
    interpreter: str
    build_variant: str

    def describe(self) -> dict[str, Any]: ...

    def install(self, work: Path, log: Path) -> dict[str, Any]:
        """Return metadata including an absolute `executable`."""
        ...

    def cleanup(self, work: Path) -> None: ...


def download(url: str, sha256: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        partial = destination.with_name(destination.name + ".part")
        request = urllib.request.Request(url, headers={"User-Agent": "benchmark-runner"})
        try:
            with (
                urllib.request.urlopen(request, timeout=120) as response,
                partial.open("wb") as out,
            ):
                shutil.copyfileobj(response, out)
        except OSError as exc:
            raise InstallError(f"download failed: {url}: {exc}") from exc
        partial.replace(destination)
    with destination.open("rb") as fp:
        actual = hashlib.file_digest(fp, "sha256").hexdigest()
    if actual != sha256:
        destination.unlink()
        raise InstallError(f"checksum mismatch for {url}: expected {sha256}, got {actual}")
    return destination


def extract(archive: Path, destination: Path) -> Path:
    """Extract a tarball that has a single top-level directory; return that directory."""
    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True)
    with tarfile.open(archive) as tar:
        tar.extractall(destination, filter="tar")
    entries = list(destination.iterdir())
    if len(entries) != 1 or not entries[0].is_dir():
        raise InstallError(f"unexpected archive layout in {archive.name}")
    return entries[0]


def sanity_check(executable: Path, interpreter: str) -> dict[str, Any]:
    try:
        done = subprocess.run(
            [str(executable), "-c", SANITY_PROGRAM],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InstallError(f"sanity check could not run: {exc}") from exc
    if done.returncode != 0:
        raise InstallError(f"sanity check failed ({done.returncode}): {done.stderr[-1500:]}")
    info = json.loads(done.stdout.splitlines()[-1])
    if info.pop("sanity") != 499500:
        raise InstallError("sanity check returned a wrong result")
    if info["implementation"] not in IMPLEMENTATION_NAMES[interpreter]:
        raise InstallError(f"expected {interpreter}, got {info['implementation']}")
    return info


@dataclass
class PrebuiltAdapter:
    name: str
    spec: dict[str, Any]
    arch: str
    system: str = field(default_factory=lambda: os.uname().sysname)

    @property
    def id(self) -> str:
        return f"{self.name}-{self.spec['build_variant']}"

    @property
    def interpreter(self) -> str:
        return self.spec["interpreter"]

    @property
    def build_variant(self) -> str:
        return self.spec["build_variant"]

    def describe(self) -> dict[str, Any]:
        platform = self.spec["platforms"].get(self.arch, {})
        return {
            "id": self.id,
            "interpreter": self.interpreter,
            "build_variant": self.build_variant,
            "build_label": self.build_variant,
            "pinned_version": self.spec["version"],
            "interpreter_revision": self.spec["revision"],
            "distribution": "official-prebuilt",
            "source_url": platform.get("url"),
            "source_sha256": platform.get("sha256"),
            "build_flags": [],
            "build_description": self.spec["build_description"],
            "warmup_note": self.spec.get("warmup_note"),
            "homepage": self.spec["homepage"],
        }

    def install(self, work: Path, log: Path) -> dict[str, Any]:
        if self.system != "Linux":
            raise Unsupported(f"only Linux distributions are pinned (host is {self.system})")
        platform = self.spec["platforms"].get(self.arch)
        if not platform:
            raise Unsupported(f"no pinned {self.name} distribution for {self.arch}")
        url = platform["url"]
        archive = download(url, platform["sha256"], work / "downloads" / url.rsplit("/", 1)[1])
        home = extract(archive, work / "runtimes" / self.id)
        archive.unlink()
        executable = home / self.spec["executable"]
        info = sanity_check(executable, self.interpreter)
        with log.open("a", encoding="utf-8") as out:
            out.write(f"installed {url}\n{json.dumps(info, indent=1)}\n")
        return {"executable": str(executable), **info}

    def cleanup(self, work: Path) -> None:
        shutil.rmtree(work / "runtimes" / self.id, ignore_errors=True)


def verify_build(info: dict[str, Any], build_log: str, rules: dict[str, list[str]]) -> list[str]:
    """Return the reasons why the requested build options did not demonstrably apply."""
    problems = []
    if info.get("pydebug"):
        problems.append("interpreter was built with Py_DEBUG")
    for flag in rules.get("config_args", []):
        if flag not in (info.get("config_args") or ""):
            problems.append(f"{flag} missing from CONFIG_ARGS")
    for marker in rules.get("build_log", []):
        if marker not in build_log:
            problems.append(f"{marker} never appeared in the build log")
    return problems


@dataclass
class CPythonAdapter:
    spec: dict[str, Any]
    variant: str
    recipe: dict[str, Any]

    interpreter = "cpython"

    @property
    def id(self) -> str:
        return f"cpython-{self.variant}"

    @property
    def build_variant(self) -> str:
        return self.variant

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "interpreter": "cpython",
            "build_variant": self.variant,
            "build_label": self.recipe["label"],
            "pinned_version": self.spec["version"],
            "interpreter_revision": self.spec["revision"],
            "distribution": "built-from-source",
            "source_url": self.spec["url"],
            "source_sha256": self.spec["sha256"],
            "build_flags": list(self.recipe["configure_args"]),
            "build_description": "Release build from the pinned source tarball.",
            "warmup_note": None,
            "homepage": self.spec["homepage"],
        }

    def install(self, work: Path, log: Path) -> dict[str, Any]:
        archive = download(
            self.spec["url"],
            self.spec["sha256"],
            work / "downloads" / self.spec["url"].rsplit("/", 1)[1],
        )
        build = work / "build" / self.id
        prefix = work / "runtimes" / self.id
        source = extract(archive, build)
        shutil.rmtree(prefix, ignore_errors=True)
        steps = [
            ["./configure", f"--prefix={prefix}", *self.recipe["configure_args"]],
            ["make", f"-j{os.cpu_count() or 2}"],
            ["make", "install"],
        ]
        try:
            for step in steps:
                code, timed_out = run_logged(step, log, cwd=source, timeout=3 * 3600)
                if timed_out or code != 0:
                    raise InstallError(f"`{' '.join(step)}` failed (exit {code})")
            executable = prefix / "bin" / "python3"
            info = sanity_check(executable, "cpython")
            build_log = log.read_text(encoding="utf-8", errors="replace")
            problems = verify_build(info, build_log, self.recipe.get("verify", {}))
            if info["python_language_version"] != self.spec["version"]:
                problems.append(f"built version is {info['python_language_version']}")
            missing = [m for m in CPYTHON_REQUIRED_MODULES if not _can_import(executable, m)]
            if missing:
                problems.append(f"missing modules (install -dev packages): {', '.join(missing)}")
            if problems:
                raise InstallError("build verification failed: " + "; ".join(problems))
        finally:
            shutil.rmtree(build, ignore_errors=True)
        return {"executable": str(executable), **info}

    def cleanup(self, work: Path) -> None:
        shutil.rmtree(work / "runtimes" / self.id, ignore_errors=True)


def _can_import(executable: Path, module: str) -> bool:
    done = subprocess.run(
        [str(executable), "-c", f"import {module}"], capture_output=True, check=False
    )
    return done.returncode == 0


def make_adapters(config: Config, arch: str) -> list[RuntimeAdapter]:
    """All configured runtimes, CPython variants first (the baseline leads)."""
    adapters: list[RuntimeAdapter] = []
    for name, spec in config.runtimes.items():
        if spec["kind"] == "cpython-source":
            adapters.extend(
                CPythonAdapter(spec, variant, recipe)
                for variant, recipe in config.builds["cpython"].items()
            )
        elif spec["kind"] == "prebuilt":
            adapters.append(PrebuiltAdapter(name, spec, arch))
        else:
            raise ValueError(f"unknown runtime kind: {spec['kind']}")
    return adapters
