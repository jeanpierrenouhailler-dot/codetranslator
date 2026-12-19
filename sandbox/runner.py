"""SandboxRunner abstract contract and safe Phase 0 placeholder."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from engine.diagnostics.errors import SandboxPolicyError

from .policy import ExecutionPolicy


@dataclass(frozen=True)
class ExecutionRequest:
    """Isolated command invocation request."""

    language_id: str
    workspace_dir: str
    entrypoint: str
    policy: ExecutionPolicy
    args: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExecutionResult:
    """Captured result from an isolated sandbox execution."""

    status: str  # unavailable | completed | timeout | policy_denied | error
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    isolation_backend: str = "none"
    message: str = ""


class SandboxRunner(ABC):
    """Interface for future container/microVM/WASM execution backends."""

    @property
    @abstractmethod
    def is_isolation_available(self) -> bool:
        """Must return True ONLY when OS-level/VM/WASM isolation is genuinely active."""

    @abstractmethod
    def execute(self, request: ExecutionRequest) -> ExecutionResult:
        """Execute code strictly according to request.policy."""


class UnimplementedSandboxRunner(SandboxRunner):
    """Phase 0 safe runner that refuses to execute untrusted code in-process."""

    @property
    def is_isolation_available(self) -> bool:
        return False

    def execute(self, request: ExecutionRequest) -> ExecutionResult:
        request.policy.validate()
        raise SandboxPolicyError(
            "Exécution refusée : aucun environnement sandbox isolé n'est opérationnel en Phase 0. "
            "Le code importé n'est jamais exécuté directement dans le processus backend."
        )
