"""Kotlin syntax and type validation with kotlinc. The checked code is never executed.

kotlinc reads code derived from an untrusted project, so it runs in the sandbox. Where no sandbox
exists, it runs on the host with an empty environment and limited resources, and the report says
so. CODETRANSLATOR_REQUIRE_SANDBOX=1 refuses that fallback.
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
from sandbox.bubblewrap import KOTLIN_COMPILER, KOTLIN_JARS, kotlin_home

LINE = re.compile(r"^(?:/work/|\./)?(?P<path>[^:\s][^:]*\.kts?):(?P<line>\d+):(?P<column>\d+): error: (?P<message>.*)$")
# No reflection library, no script, a JVM 21 class file; the classes are written outside the project.
OPTIONS = ("-no-reflect", "-jvm-target", "21", "-nowarn")
_MISSING = "Compilateur Kotlin (kotlinc) introuvable : le code cible n'a pas été vérifié."
_HOST_TIMEOUT = 120
_HOST_OUTPUT = 1024 * 1024


def available() -> bool:
    runner = _runner()
    if runner.is_isolation_available:
        return "kotlinc" in getattr(runner, "tools", {})
    return kotlin_home() is not None and shutil.which("java") is not None


def _run(root: Path, files: list[str]) -> tuple[str | None, int | None, str]:
    """Compile `files` (relative to `root`). Returns (isolation, exit code, output); no exit code: not finished."""
    runner = _runner()
    if runner.is_isolation_available:
        if "kotlinc" not in getattr(runner, "tools", {}):
            return None, None, _MISSING
        try:
            result = runner.execute(ExecutionRequest(
                "kotlinc", str(root), OPTIONS[0], policy_for("kotlin", "check"), (*OPTIONS[1:], "-d", "/tmp/classes", *files)
            ))
        except SandboxPolicyError as exc:
            return None, None, str(exc)
        if result.status != "completed":
            return result.isolation_backend, None, f"Vérification interrompue par la sandbox ({result.status}). {result.message}".strip()
        return result.isolation_backend, result.exit_code, result.stdout + "\n" + result.stderr
    if os.environ.get("CODETRANSLATOR_REQUIRE_SANDBOX") == "1":
        return None, None, "Aucune sandbox disponible et CODETRANSLATOR_REQUIRE_SANDBOX=1 : le code cible n'a pas été vérifié."
    home, java = kotlin_home(), shutil.which("java")
    if home is None or java is None:
        return None, None, _MISSING
    classpath = os.pathsep.join(str(Path(home) / jar) for jar in KOTLIN_JARS)
    with tempfile.TemporaryDirectory(prefix="ct-classes-") as classes, tempfile.TemporaryFile() as out:
        command = [java, "-Xmx768m", f"-Dkotlin.home={home}", "-Djava.awt.headless=true", "-cp", classpath, KOTLIN_COMPILER,
                   *OPTIONS, "-d", classes, *files]
        environment = {"LANG": "C.UTF-8", "TMPDIR": str(root)}
        try:
            process = subprocess.run(
                command, cwd=root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, timeout=_HOST_TIMEOUT,
                check=False, env=environment, preexec_fn=_limits(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return "none", None, f"Échec d'exécution de kotlinc : {exc}"
        out.seek(0)
        return "none", process.returncode, out.read(_HOST_OUTPUT).decode(errors="replace")


def parse(output: str) -> tuple[dict[str, list[Diagnostic]], list[str]]:
    found: dict[str, list[Diagnostic]] = {}
    other: list[str] = []
    for line in output.splitlines():
        match = LINE.match(line)
        if match:
            path = match["path"]
            position = SourcePosition(int(match["line"]), int(match["column"]))
            message = match["message"]
            found.setdefault(path, []).append(Diagnostic(
                code="TARGET_VALIDATION_ERROR", message=f"kotlinc : {message}", severity=DiagnosticSeverity.ERROR,
                source="kotlinc", location=SourceLocation(path, position, position, "kotlin"),
                metadata={"syntax": message.startswith("syntax error")},
            ))
        elif line.startswith("error:"):
            other.append(line.strip())
    return found, other


def validate_kotlin_project(files: dict[str, str]) -> ProjectCheck:
    """Compile every .kt file of a generated project together."""
    sources = sorted(p for p in files if p.endswith(".kt"))
    if not sources:
        return ProjectCheck("passed", "Aucun fichier Kotlin à vérifier.", {})
    if not available():
        return ProjectCheck("skipped", _MISSING, {})
    with tempfile.TemporaryDirectory(prefix="ct-kotlinc-") as folder:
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
    found, other = parse(output)
    note = _UNISOLATED if isolation == "none" else ""
    if code == 0:
        return ProjectCheck("passed", f"Projet cible accepté par kotlinc (aucune exécution).{note}", {}, isolation)
    count = sum(len(v) for v in found.values()) + len(other)
    detail = " ".join(other) if count else f"kotlinc s'est arrêté avec le code {code}."
    return ProjectCheck("failed", f"kotlinc signale {count} erreur(s). {detail}".strip() + note, found, isolation)


def validate_kotlin_code(file_path: str, content: str) -> ValidationReport:
    """Validate one generated Kotlin file."""
    name = Path(file_path).with_suffix(".kt").name if file_path else "Generated.kt"
    check = validate_kotlin_project({name: content})
    metadata: dict[str, Any] = {"validator": "none" if check.isolation is None else "kotlinc", "isolation": check.isolation}
    if check.status == "passed":
        message = "Syntaxe et types validés par kotlinc." + (_UNISOLATED if check.isolation == "none" else "")
        return ValidationReport("passed", "kotlin", message, syntax_valid=True, metadata=metadata)
    if check.status == "skipped":
        return ValidationReport("skipped", "kotlin", check.message, metadata=metadata)
    diagnostics = tuple(d for items in check.diagnostics.values() for d in items)[:10]
    if not diagnostics:
        diagnostics = (Diagnostic("TARGET_VALIDATION_ERROR", check.message, DiagnosticSeverity.ERROR, "kotlinc"),)
    syntax = not any(d.metadata.get("syntax") for d in diagnostics)
    return ValidationReport("failed", "kotlin", check.message, syntax_valid=syntax, diagnostics=diagnostics, metadata=metadata)
