"""Evaluate the isolation technologies present on this machine and pick a proven one."""

from __future__ import annotations

import json
import shutil
import subprocess

from .bubblewrap import BubblewrapRunner
from .runner import BackendStatus, SandboxRunner, UnimplementedSandboxRunner


def _output(command: list[str]) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _docker() -> BackendStatus:
    if shutil.which("docker") is None:
        return BackendStatus("docker", False, "Docker n'est pas installé.")
    try:
        options = json.loads(_output(["docker", "info", "--format", "{{json .SecurityOptions}}"]) or "null")
    except ValueError:
        options = None
    if options is None:
        return BackendStatus("docker", False, "Docker est installé mais son service ne répond pas.", True)
    if not any("rootless" in option for option in options):
        return BackendStatus(
            "docker", False, "Refusé : le service Docker tourne en root. Une évasion donnerait les droits administrateur.", True
        )
    return BackendStatus("docker", False, "Docker rootless détecté, mais ce backend n'est pas implémenté.", True)


def _podman() -> BackendStatus:
    if shutil.which("podman") is None:
        return BackendStatus("podman", False, "Podman n'est pas installé.")
    return BackendStatus("podman", False, "Podman détecté, mais ce backend n'est pas implémenté.", True)


def _wasm() -> BackendStatus:
    found = [tool for tool in ("wasmtime", "wasmer") if shutil.which(tool)]
    reason = "Non retenu : WASM ne peut pas exécuter tels quels Node.js, tsc et CPython."
    return BackendStatus("wasm", False, reason, bool(found))


def select_runner() -> SandboxRunner:
    """Return a runner that passed its self-test, or one that refuses everything."""
    runner = BubblewrapRunner()
    status = runner.status()
    return runner if status.available else UnimplementedSandboxRunner(status.reason.rstrip("."))


def evaluate_backends(runner: SandboxRunner) -> list[BackendStatus]:
    first = runner.status() if isinstance(runner, BubblewrapRunner) else BubblewrapRunner().status()
    return [first, _podman(), _docker(), _wasm()]
