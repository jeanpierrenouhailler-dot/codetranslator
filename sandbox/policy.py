"""Strict default-deny execution policies for untrusted imported code."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from engine.families import runtime
from engine.diagnostics.errors import SandboxPolicyError

MB = 1024 * 1024


class DependencyPolicy(str, Enum):
    DENY_ALL = "deny_all"
    ALLOWLIST_ONLY = "allowlist_only"


@dataclass(frozen=True)
class ExecutionPolicy:
    """Resource and isolation limits required before running any untrusted code.

    The temporary directory (/tmp) is always private and writable. The copy of the
    project (/work) is writable only with `allow_filesystem_write`.
    """

    timeout_seconds: float = 5.0
    max_memory_mb: int = 256
    max_cpu_seconds: float = 5.0  # total for all processes of the run
    allow_network: bool = False
    allow_filesystem_write: bool = False
    read_only_root: bool = True
    max_stdout_bytes: int = 65_536
    max_stderr_bytes: int = 65_536
    dependency_policy: DependencyPolicy = DependencyPolicy.DENY_ALL
    allowed_dependencies: tuple[str, ...] = ()
    max_processes: int = 32  # processes and threads, supervisor included
    cpu_quota_percent: int = 100  # 100 = one full core
    max_file_bytes: int = 8 * MB
    max_workspace_bytes: int = 64 * MB
    name: str = "default"

    def validate(self) -> None:
        if self.timeout_seconds <= 0 or self.timeout_seconds > 60:
            raise SandboxPolicyError("timeout_seconds must be within (0, 60].")
        if self.max_memory_mb < 16 or self.max_memory_mb > 4096:
            raise SandboxPolicyError("max_memory_mb must be within [16, 4096].")
        if self.max_cpu_seconds <= 0 or self.max_cpu_seconds > 60:
            raise SandboxPolicyError("max_cpu_seconds must be within (0, 60].")
        if self.allow_network:
            raise SandboxPolicyError("Network access is forbidden by the security policy.")
        if not self.read_only_root:
            raise SandboxPolicyError("The root filesystem must stay read-only.")
        if not 0 < self.max_stdout_bytes <= 4 * MB or not 0 < self.max_stderr_bytes <= 4 * MB:
            raise SandboxPolicyError("Output byte limits must be within (0, 4 MiB].")
        if not 8 <= self.max_processes <= 256:
            raise SandboxPolicyError("max_processes must be within [8, 256].")
        if not 10 <= self.cpu_quota_percent <= 400:
            raise SandboxPolicyError("cpu_quota_percent must be within [10, 400].")
        if not 0 < self.max_file_bytes <= self.max_workspace_bytes <= 256 * MB:
            raise SandboxPolicyError("File limits must satisfy 0 < file <= workspace <= 256 MiB.")
        if self.dependency_policy == DependencyPolicy.DENY_ALL and self.allowed_dependencies:
            raise SandboxPolicyError(
                "allowed_dependencies must be empty when dependency_policy is DENY_ALL."
            )
        if self.dependency_policy != DependencyPolicy.DENY_ALL:
            raise SandboxPolicyError("No backend can provide third-party dependencies: only DENY_ALL is supported.")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["dependency_policy"] = self.dependency_policy.value
        data["allowed_dependencies"] = list(self.allowed_dependencies)
        return data


# One policy per language and kind of work. Checks never need to write in the project;
# only runs do, so that their file changes can be compared.
_POLICIES: dict[tuple[str, str], ExecutionPolicy] = {
    ("python", "check"): ExecutionPolicy(
        name="python-check", timeout_seconds=20, max_cpu_seconds=20, max_memory_mb=256, max_processes=16,
    ),
    ("python", "run"): ExecutionPolicy(
        name="python-run", timeout_seconds=10, max_cpu_seconds=8, max_memory_mb=256, max_processes=16,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("typescript", "check"): ExecutionPolicy(
        name="typescript-check", timeout_seconds=40, max_cpu_seconds=40, max_memory_mb=1024, max_processes=64,
        cpu_quota_percent=200, max_stdout_bytes=MB,
    ),
    ("typescript", "run"): ExecutionPolicy(  # Node.js needs about ten threads and more memory to start
        name="typescript-run", timeout_seconds=10, max_cpu_seconds=8, max_memory_mb=384, max_processes=48,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("java", "check"): ExecutionPolicy(  # javac is a Java program: a JVM and its threads
        name="java-check", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=64,
        cpu_quota_percent=200, max_stdout_bytes=MB,
    ),
    ("java", "run"): ExecutionPolicy(  # the harness compiles the classes in memory, then runs them
        name="java-run", timeout_seconds=20, max_cpu_seconds=20, max_memory_mb=512, max_processes=64,
        cpu_quota_percent=200, allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("kotlin", "check"): ExecutionPolicy(  # kotlinc is a Java program: a JVM, its threads, and a large compiler
        name="kotlin-check", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=96,
        cpu_quota_percent=200, allow_filesystem_write=True, max_stdout_bytes=MB,
    ),
    ("kotlin", "run"): ExecutionPolicy(  # the harness compiles the Kotlin files in memory with kotlinc, then runs them
        name="kotlin-run", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=96,
        cpu_quota_percent=200, allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("cpp", "check"): ExecutionPolicy(  # g++ starts cc1plus for each file
        name="cpp-check", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=16,
        cpu_quota_percent=100, max_stdout_bytes=MB,
    ),
    ("cpp", "run"): ExecutionPolicy(  # cxx.py or native.py compile (g++, cc1plus, as, ld), then run the program or each case
        name="cpp-run", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=16,
        cpu_quota_percent=100, allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
        max_file_bytes=64 * MB, max_workspace_bytes=192 * MB,
    ),
    ("c", "check"): ExecutionPolicy(  # gcc -fsyntax-only starts cc1 for each file
        name="c-check", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=512, max_processes=16,
        cpu_quota_percent=100, max_stdout_bytes=MB,
    ),
    ("c", "run"): ExecutionPolicy(  # native.py compiles with the sanitizers (gcc, cc1, as, ld), then runs each case
        name="c-run", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=16,
        cpu_quota_percent=100, allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
        max_file_bytes=64 * MB, max_workspace_bytes=192 * MB,
    ),
    ("rust", "check"): ExecutionPolicy(  # rustc --emit=metadata: no code generated, nothing linked
        name="rust-check", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=64,
        cpu_quota_percent=200, max_stdout_bytes=MB, max_file_bytes=64 * MB, max_workspace_bytes=192 * MB,
    ),
    ("rust", "run"): ExecutionPolicy(  # native.py compiles the library and the program (rustc, cc, ld), then runs them
        name="rust-run", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1536, max_processes=64,
        cpu_quota_percent=200, allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
        max_file_bytes=64 * MB, max_workspace_bytes=192 * MB,
    ),
    ("ruby", "check"): ExecutionPolicy(  # ruby -c: the file is compiled, nothing is executed
        name="ruby-check", timeout_seconds=20, max_cpu_seconds=20, max_memory_mb=256, max_processes=16, max_stdout_bytes=MB,
    ),
    ("ruby", "run"): ExecutionPolicy(  # the interpreter and its timer thread
        name="ruby-run", timeout_seconds=10, max_cpu_seconds=8, max_memory_mb=256, max_processes=16,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("perl", "check"): ExecutionPolicy(  # perl -c: compiled, nothing executed except BEGIN blocks (refused by the subset)
        name="perl-check", timeout_seconds=20, max_cpu_seconds=20, max_memory_mb=256, max_processes=16, max_stdout_bytes=MB,
    ),
    ("perl", "run"): ExecutionPolicy(
        name="perl-run", timeout_seconds=10, max_cpu_seconds=8, max_memory_mb=256, max_processes=16,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("php", "check"): ExecutionPolicy(  # php -l for each file, started by the harness: parsed, nothing executed
        name="php-check", timeout_seconds=30, max_cpu_seconds=30, max_memory_mb=256, max_processes=16, max_stdout_bytes=MB,
    ),
    ("php", "run"): ExecutionPolicy(
        name="php-run", timeout_seconds=10, max_cpu_seconds=8, max_memory_mb=256, max_processes=16,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("r", "check"): ExecutionPolicy(  # parse() of each file, by the harness: nothing executed
        name="r-check", timeout_seconds=30, max_cpu_seconds=30, max_memory_mb=512, max_processes=16, max_stdout_bytes=MB,
    ),
    ("matlab", "check"): ExecutionPolicy(  # __parse_file__ of each file, by the harness: nothing executed
        name="matlab-check", timeout_seconds=30, max_cpu_seconds=30, max_memory_mb=768, max_processes=16, max_stdout_bytes=MB,
    ),
    ("matlab", "run"): ExecutionPolicy(
        name="matlab-run", timeout_seconds=30, max_cpu_seconds=20, max_memory_mb=768, max_processes=16,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
    ("csharp", "check"): ExecutionPolicy(  # csharp.py starts csc (Roslyn, on the .NET runtime, with its threads): nothing run
        name="csharp-check", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=128,
        cpu_quota_percent=200, max_stdout_bytes=MB, max_file_bytes=64 * MB, max_workspace_bytes=192 * MB,
    ),
    ("csharp", "run"): ExecutionPolicy(  # csharp.py compiles the project and the harness with csc, then runs them on .NET
        name="csharp-run", timeout_seconds=60, max_cpu_seconds=60, max_memory_mb=1024, max_processes=128,
        cpu_quota_percent=200, allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
        max_file_bytes=64 * MB, max_workspace_bytes=192 * MB,
    ),
    ("r", "run"): ExecutionPolicy(
        name="r-run", timeout_seconds=20, max_cpu_seconds=15, max_memory_mb=512, max_processes=16,
        allow_filesystem_write=True, max_stdout_bytes=MB, max_stderr_bytes=256 * 1024,
    ),
}


def policy_for(language: str, stage: str) -> ExecutionPolicy:
    """Return the policy of a language for `check` (nothing executed) or `run`."""
    try:
        return _POLICIES[runtime(language), stage]
    except KeyError:
        raise SandboxPolicyError(f"No sandbox policy for {language}/{stage}.") from None


def all_policies() -> list[ExecutionPolicy]:
    return list(_POLICIES.values())
