"""TypeScript syntax & strict type validation with the local `tsc`. The checked code is never executed.

`tsc` reads code derived from an untrusted project, so it runs in the sandbox. Where no sandbox
exists, it runs on the host with an empty environment and limited resources, and the report says so.
CODETRANSLATOR_REQUIRE_SANDBOX=1 refuses that fallback: nothing is checked, and nothing is said valid.
"""

from __future__ import annotations

import json
import os
import platform
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from engine.diagnostics.errors import SandboxPolicyError
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.validation import ValidationReport
from sandbox import ExecutionRequest, SandboxRunner, policy_for, select_runner

_MODULES = Path(__file__).resolve().parents[2] / "node_modules"
_TSC_LINE = re.compile(r"^(?P<path>[^()]+)\((?P<line>\d+),(?P<col>\d+)\): error (?P<code>TS\d+): (?P<message>.*)$")
_IMPORT_NOT_FOUND = re.compile(r"Cannot find module '([^']+)'")
_HOST_TIMEOUT = 60
_HOST_OUTPUT = 1024 * 1024
_SINGLE_FILE_CONFIG = {
    "compilerOptions": {"strict": True, "noEmit": True, "target": "ES2022", "module": "ESNext", "skipLibCheck": True},
    "files": ["generated.ts"],
}
# JavaScript: tsc reads the types from the JSDoc comments and checks them as strictly.
_JAVASCRIPT_CONFIG = {
    "compilerOptions": {
        "allowJs": True, "checkJs": True, "strict": True, "noEmit": True, "target": "ES2022", "module": "ESNext", "skipLibCheck": True,
    },
    "files": ["generated.js"],
}
_CHECKER = {"typescript": "tsc --strict", "javascript": "tsc --checkJs --strict"}
_MISSING = "Compilateur TypeScript introuvable : le code cible n'a pas été vérifié."
_UNISOLATED = " Vérification faite hors sandbox : aucune n'est disponible sur cette machine."


@dataclass(frozen=True)
class ProjectCheck:
    """Result of one type check. `isolation` names the sandbox used; "none" is the host."""

    status: str  # passed | failed | skipped
    message: str
    diagnostics: dict[str, list[Diagnostic]]
    isolation: str | None = None  # None: nothing ran


@lru_cache(maxsize=1)
def _runner() -> SandboxRunner:
    """The self-test of the sandbox runs once per process."""
    return select_runner()


def _host_compiler() -> Path | None:
    """The compiler installed with CodeTranslator, never one found in the current folder."""
    system = {"linux": "linux", "darwin": "darwin", "win32": "win32"}.get(sys.platform, sys.platform)
    machine = {"x86_64": "x64", "AMD64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine(), platform.machine())
    name = "tsc.exe" if sys.platform == "win32" else "tsc"
    for candidate in (_MODULES / "@typescript" / f"typescript-{system}-{machine}" / "lib" / name, _MODULES / "typescript" / "bin" / "tsc"):
        if candidate.is_file():
            return candidate
    return None


def _limits() -> Callable[[], None] | None:
    if os.name != "posix":
        return None

    def apply() -> None:
        import resource

        for limit, value in ((resource.RLIMIT_CPU, _HOST_TIMEOUT), (resource.RLIMIT_FSIZE, _HOST_OUTPUT), (resource.RLIMIT_CORE, 0)):
            resource.setrlimit(limit, (value, value))

    return apply


def _run(root: Path) -> tuple[str | None, int | None, str]:
    """Check the project in `root`. Returns (isolation, exit code, output); no exit code means it did not finish."""
    arguments = ("tsconfig.json", "--noEmit", "--pretty", "false")
    runner = _runner()
    if runner.is_isolation_available:
        try:
            result = runner.execute(ExecutionRequest("tsc", str(root), "-p", policy_for("typescript", "check"), arguments))
        except SandboxPolicyError as exc:
            return None, None, str(exc)
        if result.status != "completed":
            return result.isolation_backend, None, f"Vérification interrompue par la sandbox ({result.status}). {result.message}".strip()
        return result.isolation_backend, result.exit_code, result.stdout + "\n" + result.stderr
    if os.environ.get("CODETRANSLATOR_REQUIRE_SANDBOX") == "1":
        return None, None, "Aucune sandbox disponible et CODETRANSLATOR_REQUIRE_SANDBOX=1 : le code cible n'a pas été vérifié."
    compiler = _host_compiler()
    if compiler is None:
        return None, None, _MISSING
    command = [str(compiler)]
    if compiler.parent.name == "bin":  # a Node.js script: start Node explicitly, without a shell
        node = shutil.which("node")
        if node is None:
            return None, None, _MISSING
        command.insert(0, node)
    environment = {"TMPDIR": str(root), "TEMP": str(root), "TMP": str(root), "GOMEMLIMIT": "1024MiB", "LANG": "C.UTF-8"}
    if "SystemRoot" in os.environ:  # Windows programs do not start without it
        environment["SystemRoot"] = os.environ["SystemRoot"]
    # Output goes to files, which RLIMIT_FSIZE bounds, and not to this process's memory.
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            process = subprocess.run(
                [*command, "-p", *arguments], cwd=root, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                timeout=_HOST_TIMEOUT, check=False, env=environment, preexec_fn=_limits(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return "none", None, f"Échec d'exécution de tsc : {exc}"
        stdout.seek(0)
        stderr.seek(0)
        output = (stdout.read(_HOST_OUTPUT) + b"\n" + stderr.read(_HOST_OUTPUT)).decode(errors="replace")
    return "none", process.returncode, output


def _parse(output: str) -> tuple[dict[str, list[Diagnostic]], list[str]]:
    found: dict[str, list[Diagnostic]] = {}
    other: list[str] = []
    for line in output.splitlines():
        match = _TSC_LINE.match(line)
        if not match:
            other.extend([line.strip()] if line.startswith("error") else [])
            continue
        path = match["path"].replace("\\", "/")
        position = SourcePosition(int(match["line"]), int(match["col"]))
        found.setdefault(path, []).append(
            Diagnostic(
                code="TARGET_VALIDATION_ERROR",
                message=f"{match['code']} : {match['message']}",
                severity=DiagnosticSeverity.ERROR,
                source="tsc",
                location=SourceLocation(path, position, position, "typescript"),
                metadata={"tsc_code": match["code"]},
            )
        )
    return found, other


def _broken(found: dict[str, list[Diagnostic]]) -> set[str]:
    """Files with a syntax error (TS1000 to TS1999)."""
    return {path for path, items in found.items() if any(re.fullmatch(r"TS1\d{3}", str(d.metadata.get("tsc_code"))) for d in items)}


def _imports_one_of(path: str, problem: Diagnostic, removed: set[str]) -> bool:
    match = _IMPORT_NOT_FOUND.search(problem.message)
    if problem.metadata.get("tsc_code") != "TS2307" or not match:
        return False
    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), match[1]))
    return bool({target, f"{target}.ts", re.sub(r"\.js$", ".ts", target), f"{target}/index.ts"} & removed)


def validate_typescript_project(files: dict[str, str], language: str = "typescript") -> ProjectCheck:
    """Type-check a whole generated project with its own tsconfig (JavaScript through checkJs)."""
    checker = _CHECKER[language]
    if not _runner().is_isolation_available and _host_compiler() is None:
        return ProjectCheck("skipped", _MISSING, {})
    with tempfile.TemporaryDirectory(prefix="ct-tsc-") as folder:
        root = Path(folder).resolve()
        for path, text in files.items():
            target = root / path
            if not target.resolve().is_relative_to(root):
                return ProjectCheck("failed", f"Chemin refusé : {path}", {})
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        isolation, code, output = _run(root)
        if code is None:
            return ProjectCheck("skipped" if isolation is None else "failed", output, {}, isolation)
        found, other = _parse(output)
        removed = _broken(found)
        if removed:
            # With a syntax error anywhere, tsc stops before checking types: every other file would
            # look valid. Check again without the files already known to be broken.
            for path in removed:
                (root / path).unlink(missing_ok=True)
            if any(path.endswith((".ts", ".js")) for path in files if path not in removed):
                _, again, output = _run(root)
                if again is None:
                    return ProjectCheck("failed", output, found, isolation)
                second, other = _parse(output)
                for path, problems in second.items():
                    kept = [p for p in problems if not _imports_one_of(path, p, removed)]
                    if kept:
                        found.setdefault(path, []).extend(kept)
    note = _UNISOLATED if isolation == "none" else ""
    if code == 0:
        return ProjectCheck("passed", f"Projet cible accepté par {checker} (aucune exécution).{note}", {}, isolation)
    count = sum(len(v) for v in found.values()) + len(other)
    detail = " ".join(other) if count else f"tsc s'est arrêté avec le code {code}."
    return ProjectCheck("failed", f"{checker} signale {count} erreur(s). {detail}".strip() + note, found, isolation)


def validate_typescript_code(file_path: str, content: str, language: str = "typescript") -> ValidationReport:
    """Validate one generated file; JavaScript is checked through its JSDoc types."""
    if language == "javascript":
        files = {"tsconfig.json": json.dumps(_JAVASCRIPT_CONFIG), "generated.js": content}
    else:
        files = {"tsconfig.json": json.dumps(_SINGLE_FILE_CONFIG), "generated.ts": content}
    check = validate_typescript_project(files, language)
    command = f"{_CHECKER[language].replace('tsc', 'tsc --noEmit', 1)}"
    metadata: dict[str, Any] = {"validator": "none" if check.isolation is None else command, "isolation": check.isolation}
    if check.status == "passed":
        message = f"Syntaxe et types stricts validés par {command}."
        return ValidationReport(
            "passed", language, message + (_UNISOLATED if check.isolation == "none" else ""), syntax_valid=True, metadata=metadata
        )
    if check.status == "skipped":
        return ValidationReport("skipped", language, check.message, metadata=metadata)
    diagnostics = tuple(d for items in check.diagnostics.values() for d in items)[:10]
    if not diagnostics:
        diagnostics = (Diagnostic("TARGET_VALIDATION_ERROR", check.message, DiagnosticSeverity.ERROR, "tsc"),)
    return ValidationReport("failed", language, check.message, syntax_valid=False, diagnostics=diagnostics, metadata=metadata)
