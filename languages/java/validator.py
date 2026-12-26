"""Java syntax and type validation with javac. The checked code is never executed.

javac reads code derived from an untrusted project, so it runs in the sandbox, like tsc. Where no
sandbox exists, it runs on the host with an empty environment, annotation processing disabled and
limited resources, and the report says so. CODETRANSLATOR_REQUIRE_SANDBOX=1 refuses that fallback.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from engine.diagnostics.errors import SandboxPolicyError
from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.validation import ValidationReport
from languages.typescript.validator import _UNISOLATED, ProjectCheck, _limits, _runner
from sandbox import ExecutionRequest, policy_for

_LINE = re.compile(r"^(?P<path>[^:]+\.java):(?P<line>\d+): error: (?P<message>.*)$")
_SYMBOL = re.compile(r"^\s+symbol:\s+(?:class|variable) (?P<name>\w+)")
# Messages of the javac parser: with one of them, javac stops before checking any type.
_SYNTAX = (
    "expected", "illegal start of", "reached end of file while parsing", "not a statement", "unclosed",
    "illegal character", "class, interface, enum, or record expected", "'else' without 'if'", "orphaned",
)
# English messages, no annotation processor, no class file written in the project.
_OPTIONS = ("-J-Duser.language=en", "-J-Duser.country=US", "-proc:none", "-implicit:none", "-encoding", "UTF-8", "-Xmaxerrs", "500")
_MISSING = "Compilateur Java (javac) introuvable : le code cible n'a pas été vérifié."
_HOST_TIMEOUT = 60
_HOST_OUTPUT = 1024 * 1024


def _run(root: Path, files: list[str]) -> tuple[str | None, int | None, str]:
    """Compile `files` (relative to `root`). Returns (isolation, exit code, output); no exit code: not finished."""
    arguments = (*_OPTIONS[1:], "-d", "/tmp/classes", *files)
    runner = _runner()
    if runner.is_isolation_available:
        if "javac" not in getattr(runner, "tools", {}):
            return None, None, _MISSING
        try:
            result = runner.execute(ExecutionRequest("javac", str(root), _OPTIONS[0], policy_for("java", "check"), arguments))
        except SandboxPolicyError as exc:
            return None, None, str(exc)
        if result.status != "completed":
            return result.isolation_backend, None, f"Vérification interrompue par la sandbox ({result.status}). {result.message}".strip()
        return result.isolation_backend, result.exit_code, result.stdout + "\n" + result.stderr
    if os.environ.get("CODETRANSLATOR_REQUIRE_SANDBOX") == "1":
        return None, None, "Aucune sandbox disponible et CODETRANSLATOR_REQUIRE_SANDBOX=1 : le code cible n'a pas été vérifié."
    javac = shutil.which("javac")
    if javac is None:
        return None, None, _MISSING
    with tempfile.TemporaryDirectory(prefix="ct-classes-") as classes, tempfile.TemporaryFile() as out:
        command = [javac, *_OPTIONS, "-d", classes, *files]
        environment = {"LANG": "C.UTF-8", "TMPDIR": str(root)}
        try:
            process = subprocess.run(
                command, cwd=root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, timeout=_HOST_TIMEOUT,
                check=False, env=environment, preexec_fn=_limits(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return "none", None, f"Échec d'exécution de javac : {exc}"
        out.seek(0)
        return "none", process.returncode, out.read(_HOST_OUTPUT).decode(errors="replace")


def _parse(output: str) -> tuple[dict[str, list[Diagnostic]], list[str]]:
    found: dict[str, list[Diagnostic]] = {}
    other: list[str] = []
    last: Diagnostic | None = None
    for line in output.splitlines():
        match = _LINE.match(line)
        if match:
            path = match["path"].removeprefix("/work/").removeprefix("./")
            position = SourcePosition(int(match["line"]), 1)
            syntax = any(marker in match["message"] for marker in _SYNTAX)
            last = Diagnostic(
                code="TARGET_VALIDATION_ERROR",
                message=f"javac : {match['message']}",
                severity=DiagnosticSeverity.ERROR,
                source="javac",
                location=SourceLocation(path, position, position, "java"),
                metadata={"syntax": syntax},
            )
            found.setdefault(path, []).append(last)
        elif last is not None and (symbol := _SYMBOL.match(line)):
            found[last.location.file_path][-1] = Diagnostic(  # type: ignore[union-attr]
                last.code, f"{last.message} ({symbol['name']})", last.severity, last.source, last.location,
                metadata={**last.metadata, "symbol": symbol["name"]},
            )
        elif line.startswith("error:"):
            other.append(line.strip())
    return found, other


def validate_java_project(files: dict[str, str]) -> ProjectCheck:
    """Compile every .java file of a generated project together."""
    sources = sorted(p for p in files if p.endswith(".java"))
    if not sources:
        return ProjectCheck("passed", "Aucun fichier Java à vérifier.", {})
    if not _runner().is_isolation_available and shutil.which("javac") is None:
        return ProjectCheck("skipped", _MISSING, {})
    with tempfile.TemporaryDirectory(prefix="ct-javac-") as folder:
        root = Path(folder).resolve()
        for path, text in files.items():
            target = root / path
            if not target.resolve().is_relative_to(root):
                return ProjectCheck("failed", f"Chemin refusé : {path}", {})
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        isolation, code, output = _run(root, sources)
        if code is None:
            return ProjectCheck("skipped" if isolation is None else "failed", output, {}, isolation)
        found, other = _parse(output)
        broken = {p for p, items in found.items() if any(d.metadata.get("syntax") for d in items)}
        rest = [p for p in sources if p not in broken]
        if broken and rest:
            # After a syntax error javac checks no type at all: check the other files again without the broken ones.
            for path in broken:
                (root / path).unlink()
            _, again, output = _run(root, rest)
            if again is not None:
                second, more = _parse(output)
                other += more
                for path, problems in second.items():
                    found.setdefault(path, []).extend(problems)
    note = _UNISOLATED if isolation == "none" else ""
    if code == 0:
        return ProjectCheck("passed", f"Projet cible accepté par javac (aucune exécution).{note}", {}, isolation)
    count = sum(len(v) for v in found.values()) + len(other)
    detail = " ".join(other) if count else f"javac s'est arrêté avec le code {code}."
    return ProjectCheck("failed", f"javac signale {count} erreur(s). {detail}".strip() + note, found, isolation)


def validate_java_code(file_path: str, content: str) -> ValidationReport:
    """Validate one generated class; its file is named after the class, as javac requires."""
    match = re.search(r"^public (?:final )?class (\w+)", content, re.M)
    files = {f"{match[1] if match else 'Generated'}.java": content}
    if re.search(r"^import dotnet\.DotNet;", content, re.M):  # translated from C#: the runtime class goes with it
        from .dotnet import RUNTIME_PATH, runtime_source

        files[RUNTIME_PATH] = runtime_source()
    check = validate_java_project(files)
    metadata: dict[str, Any] = {"validator": "none" if check.isolation is None else "javac", "isolation": check.isolation}
    if check.status == "passed":
        message = "Syntaxe et types validés par javac." + (_UNISOLATED if check.isolation == "none" else "")
        return ValidationReport("passed", "java", message, syntax_valid=True, metadata=metadata)
    if check.status == "skipped":
        return ValidationReport("skipped", "java", check.message, metadata=metadata)
    diagnostics = tuple(d for items in check.diagnostics.values() for d in items)[:10]
    if not diagnostics:
        diagnostics = (Diagnostic("TARGET_VALIDATION_ERROR", check.message, DiagnosticSeverity.ERROR, "javac"),)
    return ValidationReport("failed", "java", check.message, syntax_valid=False, diagnostics=diagnostics, metadata=metadata)
