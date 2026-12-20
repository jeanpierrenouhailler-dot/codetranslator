"""Real TypeScript syntax & strict type validator invoking local `tsc` (zero code execution)."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity, SourceLocation, SourcePosition
from engine.validation import ValidationReport


def _find_tsc_binary() -> Path | None:
    for base in (Path.cwd(), Path(__file__).resolve().parents[2]):
        candidate = base / "node_modules" / ".bin" / "tsc"
        if candidate.exists():
            return candidate.resolve()
    return None


_TSC_LINE = re.compile(r"^(?P<path>[^()]+)\((?P<line>\d+),(?P<col>\d+)\): error (?P<code>TS\d+): (?P<message>.*)$")


def validate_typescript_project(files: dict[str, str]) -> tuple[str, str, dict[str, list[Diagnostic]]]:
    """Type-check a whole generated project with its own tsconfig (nothing is executed).

    Returns (status, message, diagnostics by file); status is passed, failed or skipped.
    """
    tsc = _find_tsc_binary()
    if tsc is None:
        return "skipped", "Compilateur TypeScript introuvable : le projet cible n'a pas été vérifié.", {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for path, text in files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        try:
            proc = subprocess.run(
                [str(tsc), "-p", "tsconfig.json", "--noEmit", "--pretty", "false"],
                cwd=root, capture_output=True, text=True, timeout=120, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return "failed", f"Échec d'exécution de tsc : {exc}", {}
    if proc.returncode == 0:
        return "passed", "Projet cible accepté par tsc --strict (aucune exécution).", {}
    found: dict[str, list[Diagnostic]] = {}
    other: list[str] = []
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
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
    count = sum(len(v) for v in found.values()) + len(other)
    return "failed", f"tsc --strict signale {count} erreur(s). {' '.join(other)}".strip(), found


def validate_typescript_code(file_path: str, content: str) -> ValidationReport:
    """Validate generated TypeScript using `tsc --noEmit --strict` without running user code."""
    tsc = _find_tsc_binary()
    if tsc is None:
        return ValidationReport(
            status="skipped",
            language_id="typescript",
            message="Compilateur TypeScript (tsc) introuvable — validation syntaxique ignorée.",
            syntax_valid=None,
            functional_valid=None,
            metadata={"validator": "none"},
        )

    with tempfile.TemporaryDirectory() as tmp:
        tmp_file = Path(tmp) / "generated.ts"
        tmp_file.write_text(content, encoding="utf-8")
        try:
            proc = subprocess.run(
                [
                    str(tsc),
                    "--ignoreConfig",
                    "--noEmit",
                    "--strict",
                    "--target",
                    "ES2022",
                    "--module",
                    "ESNext",
                    "--skipLibCheck",
                    str(tmp_file),
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ValidationReport(
                status="failed",
                language_id="typescript",
                message=f"Échec d'exécution du compilateur tsc : {exc}",
                syntax_valid=False,
                functional_valid=None,
                diagnostics=(
                    Diagnostic(
                        code="TARGET_VALIDATION_ERROR",
                        message=str(exc),
                        severity=DiagnosticSeverity.ERROR,
                        source="tsc",
                    ),
                ),
                metadata={"validator": "tsc"},
            )

        if proc.returncode == 0:
            return ValidationReport(
                status="passed",
                language_id="typescript",
                message="Syntaxe et types stricts validés par tsc --noEmit --strict.",
                syntax_valid=True,
                functional_valid=None,
                metadata={"validator": "tsc --noEmit --strict"},
            )

        raw_lines = [line.strip() for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.strip()]
        diagnostics = tuple(
            Diagnostic(
                code="TARGET_VALIDATION_ERROR",
                message=line,
                severity=DiagnosticSeverity.ERROR,
                source="tsc",
            )
            for line in raw_lines[:10]
        )
        return ValidationReport(
            status="failed",
            language_id="typescript",
            message=f"Validation TypeScript échouée ({len(raw_lines)} diagnostic(s) tsc).",
            syntax_valid=False,
            functional_valid=None,
            diagnostics=diagnostics,
            metadata={"validator": "tsc --noEmit --strict"},
        )
