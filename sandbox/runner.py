"""SandboxRunner contract, independent from the isolation technology."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from engine.diagnostics.errors import SandboxPolicyError

from .policy import ExecutionPolicy


@dataclass(frozen=True)
class ExecutionRequest:
    """One isolated run.

    `language_id` selects a tool known to the backend (python, node, tsc); a request
    cannot name an arbitrary host binary. `workspace_dir` is copied, never mounted.
    `support_files` are trusted read-only files placed in /opt/ct.
    """

    language_id: str
    workspace_dir: str
    entrypoint: str
    policy: ExecutionPolicy
    args: tuple[str, ...] = ()
    stdin: str = ""
    support_files: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionResult:
    """Captured result from an isolated sandbox execution."""

    # completed | timeout | cpu_exceeded | memory_exceeded | output_exceeded | cancelled | policy_denied | error
    status: str
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    isolation_backend: str = "none"
    message: str = ""
    duration_ms: int = 0
    cpu_ms: int = 0
    memory_peak_bytes: int | None = None
    limits_hit: tuple[str, ...] = ()
    effective_limits: dict[str, Any] = field(default_factory=dict)  # read back from the kernel
    file_changes: dict[str, dict[str, Any]] = field(default_factory=dict)
    output_file: str = ""  # content the support program wrote in /out/result

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["limits_hit"] = list(self.limits_hit)
        return data


@dataclass(frozen=True)
class BackendStatus:
    """What was observed about one isolation technology on this machine."""

    name: str
    available: bool
    reason: str
    detected: bool = False
    implemented: bool = False
    checks: tuple[dict[str, Any], ...] = ()
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["checks"] = list(self.checks)
        return data


class SandboxRunner(ABC):
    """Interface implemented by every isolation backend."""

    @property
    @abstractmethod
    def is_isolation_available(self) -> bool:
        """Must return True ONLY when OS-level/VM/WASM isolation is genuinely active."""

    @abstractmethod
    def execute(self, request: ExecutionRequest, should_cancel: Callable[[], bool] | None = None) -> ExecutionResult:
        """Execute code strictly according to request.policy, or raise SandboxPolicyError."""

    def status(self) -> BackendStatus:
        return BackendStatus("none", False, "Aucun backend d'exécution isolée n'est disponible.")

    def tool_versions(self, only: Iterable[str] | None = None) -> dict[str, str]:
        """Version of each tool (of those named in `only`, when given)."""
        return {}


class UnimplementedSandboxRunner(SandboxRunner):
    """Runner used when no secure backend is available: it refuses every execution."""

    def __init__(self, reason: str = "aucun environnement isolé n'est opérationnel sur cette machine") -> None:
        self.reason = reason

    @property
    def is_isolation_available(self) -> bool:
        return False

    def execute(self, request: ExecutionRequest, should_cancel: Callable[[], bool] | None = None) -> ExecutionResult:
        request.policy.validate()
        raise SandboxPolicyError(
            f"Exécution refusée : {self.reason}. "
            "Le code importé n'est jamais exécuté directement dans le processus backend."
        )
