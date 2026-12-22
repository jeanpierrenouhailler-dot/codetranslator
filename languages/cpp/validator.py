"""C++ syntax and type validation with g++ -fsyntax-only. The checked code is never executed.

g++ reads code derived from an untrusted project, so it runs in the sandbox. Where no sandbox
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

from .generator import WRAP_FLAG

LINE = re.compile(r"^(?:/work/|\./)?(?P<path>[^:\s][^:]*\.(?:hpp|cpp)):(?P<line>\d+):(?:\d+:)? (?:fatal )?error: (?P<message>.*)$")
# Messages of the parser: the text cannot be read as C++.
SYNTAX = (
    "expected ", "stray ", "missing terminating", "unterminated", "extra tokens", "without #if", "unbalanced",
    "#endif", "unexpected end of file",
)
OPTIONS = ("-std=c++20", WRAP_FLAG, "-fsyntax-only", "-fdiagnostics-plain-output", "-fmax-errors=200", "-I", ".", "-x", "c++")
_MISSING = "Compilateur C++ (g++) introuvable : le code cible n'a pas été vérifié."
_HOST_TIMEOUT = 60
_HOST_OUTPUT = 1024 * 1024


def _run(root: Path, files: list[str]) -> tuple[str | None, int | None, str]:
    """Check `files` (relative to `root`). Returns (isolation, exit code, output); no exit code: not finished."""
    runner = _runner()
    if runner.is_isolation_available:
        if "g++" not in getattr(runner, "tools", {}):
            return None, None, _MISSING
        try:
            result = runner.execute(ExecutionRequest("g++", str(root), OPTIONS[0], policy_for("cpp", "check"), (*OPTIONS[1:], *files)))
        except SandboxPolicyError as exc:
            return None, None, str(exc)
        if result.status != "completed":
            return result.isolation_backend, None, f"Vérification interrompue par la sandbox ({result.status}). {result.message}".strip()
        return result.isolation_backend, result.exit_code, result.stdout + "\n" + result.stderr
    if os.environ.get("CODETRANSLATOR_REQUIRE_SANDBOX") == "1":
        return None, None, "Aucune sandbox disponible et CODETRANSLATOR_REQUIRE_SANDBOX=1 : le code cible n'a pas été vérifié."
    compiler = shutil.which("g++")
    if compiler is None:
        return None, None, _MISSING
    with tempfile.TemporaryFile() as out:
        environment = {"LANG": "C.UTF-8", "TMPDIR": str(root), "PATH": "/usr/bin:/bin"}
        try:
            process = subprocess.run(
                [compiler, *OPTIONS, *files], cwd=root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                timeout=_HOST_TIMEOUT, check=False, env=environment, preexec_fn=_limits(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return "none", None, f"Échec d'exécution de g++ : {exc}"
        out.seek(0)
        return "none", process.returncode, out.read(_HOST_OUTPUT).decode(errors="replace")


def parse(output: str) -> dict[str, list[Diagnostic]]:
    found: dict[str, list[Diagnostic]] = {}
    for line in output.splitlines():
        match = LINE.match(line)
        if match:
            path = match["path"]
            position = SourcePosition(int(match["line"]), 1)
            syntax = any(marker in match["message"] for marker in SYNTAX)
            found.setdefault(path, []).append(Diagnostic(
                code="TARGET_VALIDATION_ERROR",
                message=f"g++ : {match['message']}",
                severity=DiagnosticSeverity.ERROR,
                source="g++",
                location=SourceLocation(path, position, position, "cpp"),
                metadata={"syntax": syntax},
            ))
    return found


def validate_cpp_project(files: dict[str, str]) -> ProjectCheck:
    """Check every header and launcher of a generated project; each is compiled on its own."""
    sources = sorted(p for p in files if p.endswith((".hpp", ".cpp")))
    if not sources:
        return ProjectCheck("passed", "Aucun fichier C++ à vérifier.", {})
    if not _runner().is_isolation_available and shutil.which("g++") is None:
        return ProjectCheck("skipped", _MISSING, {})
    with tempfile.TemporaryDirectory(prefix="ct-gxx-") as folder:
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
    found = parse(output)
    note = _UNISOLATED if isolation == "none" else ""
    if code == 0:
        return ProjectCheck("passed", f"Projet cible accepté par g++ -fsyntax-only (aucune exécution).{note}", {}, isolation)
    count = sum(len(v) for v in found.values())
    detail = "" if count else f"g++ s'est arrêté avec le code {code}. {output.strip()[:500]}"
    return ProjectCheck("failed", f"g++ signale {count} erreur(s). {detail}".strip() + note, found, isolation)


def validate_cpp_code(file_path: str, content: str) -> ValidationReport:
    """Validate one generated file (a header with its main())."""
    name = Path(file_path).with_suffix(".cpp").name if file_path else "module.cpp"
    check = validate_cpp_project({name: content})
    metadata: dict[str, Any] = {"validator": "none" if check.isolation is None else "g++", "isolation": check.isolation}
    if check.status == "passed":
        message = "Syntaxe et types validés par g++ (C++20)." + (_UNISOLATED if check.isolation == "none" else "")
        return ValidationReport("passed", "cpp", message, syntax_valid=True, metadata=metadata)
    if check.status == "skipped":
        return ValidationReport("skipped", "cpp", check.message, metadata=metadata)
    diagnostics = tuple(d for items in check.diagnostics.values() for d in items)[:10]
    if not diagnostics:
        diagnostics = (Diagnostic("TARGET_VALIDATION_ERROR", check.message, DiagnosticSeverity.ERROR, "g++"),)
    syntax = any(d.metadata.get("syntax") for d in diagnostics)
    return ValidationReport("failed", "cpp", check.message, syntax_valid=not syntax, diagnostics=diagnostics, metadata=metadata)
