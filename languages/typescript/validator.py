"""Real TypeScript syntax & strict type validator invoking local `tsc` (zero code execution)."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from engine.diagnostics.models import Diagnostic, DiagnosticSeverity
from engine.validation import ValidationReport


def _find_tsc_binary() -> Path | None:
    candidate = Path("node_modules/.bin/tsc").resolve()
    if candidate.exists():
        return candidate
    return None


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
