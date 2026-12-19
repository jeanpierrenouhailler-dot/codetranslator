"""Strict default-deny execution policies for untrusted imported code."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from engine.diagnostics.errors import SandboxPolicyError


class DependencyPolicy(str, Enum):
    DENY_ALL = "deny_all"
    ALLOWLIST_ONLY = "allowlist_only"


@dataclass(frozen=True)
class ExecutionPolicy:
    """Resource and isolation limits required before running any untrusted code."""

    timeout_seconds: float = 5.0
    max_memory_mb: int = 256
    max_cpu_seconds: float = 5.0
    allow_network: bool = False
    allow_filesystem_write: bool = False
    read_only_root: bool = True
    max_stdout_bytes: int = 65_536
    max_stderr_bytes: int = 65_536
    dependency_policy: DependencyPolicy = DependencyPolicy.DENY_ALL
    allowed_dependencies: tuple[str, ...] = ()

    def validate(self) -> None:
        if self.timeout_seconds <= 0 or self.timeout_seconds > 60:
            raise SandboxPolicyError("timeout_seconds must be within (0, 60].")
        if self.max_memory_mb < 16 or self.max_memory_mb > 4096:
            raise SandboxPolicyError("max_memory_mb must be within [16, 4096].")
        if self.max_cpu_seconds <= 0 or self.max_cpu_seconds > 60:
            raise SandboxPolicyError("max_cpu_seconds must be within (0, 60].")
        if self.allow_network:
            raise SandboxPolicyError(
                "Network access is forbidden by default under Phase 0 security policy."
            )
        if self.max_stdout_bytes <= 0 or self.max_stderr_bytes <= 0:
            raise SandboxPolicyError("Output byte limits must be positive.")
        if self.dependency_policy == DependencyPolicy.DENY_ALL and self.allowed_dependencies:
            raise SandboxPolicyError(
                "allowed_dependencies must be empty when dependency_policy is DENY_ALL."
            )
