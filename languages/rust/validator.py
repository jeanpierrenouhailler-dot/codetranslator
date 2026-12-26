"""Rust type checking with rustc --emit=metadata: the code is analysed, never compiled to machine code nor run.

rustc reads code derived from an untrusted project, so it runs in the sandbox (the guest native.py,
`check` mode, checks the library, then each program against it). Where no sandbox exists, rustc
runs on the host with an empty environment and limited resources, and the report says so.
CODETRANSLATOR_REQUIRE_SANDBOX=1 refuses that fallback.
"""

from __future__ import annotations

import json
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

from .generator import bin_wrapper, lib_root

HARNESS = Path(__file__).resolve().parents[2] / "engine" / "conformance" / "harness" / "native.py"
CRATE = "translated"
LINE = re.compile(r"^(?:/work/|\./)?(?P<path>[^:\s][^:]*\.rs):(?P<line>\d+):(?P<col>\d+): error(?:\[(?P<code>E\d+)\])?: (?P<message>.*)$")
SYNTAX = ("expected ", "unexpected closing delimiter", "unclosed delimiter", "unknown start of token", "unterminated")
FLAGS = ("--edition", "2021", "-C", "overflow-checks=on", "--cap-lints", "allow", "--error-format", "short")
_MISSING = "Compilateur Rust (rustc) introuvable : le code cible n'a pas été vérifié."
_HOST_TIMEOUT = 120
_HOST_OUTPUT = 1024 * 1024


def crate_name(files: dict[str, str]) -> str:
    """Name of the library, from the [lib] section of Cargo.toml."""
    match = re.search(r'^\[lib\]\s*\nname = "(\w+)"', files.get("Cargo.toml", ""), re.M)
    return match[1] if match else CRATE


def _host(root: Path, bins: list[str], crate: str) -> tuple[str | None, int | None, str]:
    rustc = shutil.which("rustc")
    if rustc is None:
        return None, None, _MISSING
    try:
        sysroot = subprocess.run([rustc, "--print", "sysroot"], capture_output=True, text=True, timeout=30, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return "none", None, f"Échec d'exécution de rustc : {exc}"
    compiler = str(Path(sysroot) / "bin" / "rustc") if sysroot else rustc
    environment = {"LANG": "C.UTF-8", "TMPDIR": str(root), "PATH": "/usr/bin:/bin"}
    output, status = [], 0
    library = root / "target" / f"lib{crate}.rmeta"
    library.parent.mkdir(exist_ok=True)
    commands = [[compiler, *FLAGS, "--crate-type", "lib", "--crate-name", crate, "--emit", "metadata", "-o", str(library), "src/lib.rs"]]
    commands += [[compiler, *FLAGS, "--crate-type", "bin", "--emit", "metadata", "--extern", f"{crate}={library}",
                  "-o", str(root / "target" / "bin.rmeta"), b] for b in bins]
    for number, command in enumerate(commands):
        with tempfile.TemporaryFile() as out:
            try:
                process = subprocess.run(
                    command, cwd=root, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, timeout=_HOST_TIMEOUT,
                    check=False, env=environment, preexec_fn=_limits(),
                )
            except (OSError, subprocess.SubprocessError) as exc:
                return "none", None, f"Échec d'exécution de rustc : {exc}"
            out.seek(0)
            output.append(out.read(_HOST_OUTPUT).decode(errors="replace"))
        status = status or process.returncode
        if number == 0 and process.returncode != 0:
            break
    return "none", 1 if status else 0, "\n".join(output)


def _run(root: Path, bins: list[str], crate: str = CRATE) -> tuple[str | None, int | None, str]:
    """Check the crate in `root`. Returns (isolation, exit code, output); no exit code: not finished."""
    runner = _runner()
    if runner.is_isolation_available:
        if "native" not in getattr(runner, "tools", {}) or "rustc" not in getattr(runner, "tools", {}):
            return None, None, _MISSING
        support = {"native.py": HARNESS.read_text(encoding="utf-8"), "plan.json": json.dumps({"crate": crate, "bins": bins})}
        try:
            result = runner.execute(ExecutionRequest(
                "native", str(root), "check", policy_for("rust", "check"), ("rust",), support_files=support,
            ))
        except SandboxPolicyError as exc:
            return None, None, str(exc)
        if result.status != "completed":
            return result.isolation_backend, None, f"Vérification interrompue par la sandbox ({result.status}). {result.message}".strip()
        return result.isolation_backend, result.exit_code, result.stdout + "\n" + result.stderr
    if os.environ.get("CODETRANSLATOR_REQUIRE_SANDBOX") == "1":
        return None, None, "Aucune sandbox disponible et CODETRANSLATOR_REQUIRE_SANDBOX=1 : le code cible n'a pas été vérifié."
    return _host(root, bins, crate)


def parse(output: str) -> dict[str, list[Diagnostic]]:
    found: dict[str, list[Diagnostic]] = {}
    for line in output.splitlines():
        match = LINE.match(line.strip())
        if match:
            path = match["path"]
            position = SourcePosition(int(match["line"]), int(match["col"]))
            syntax = any(marker in match["message"] for marker in SYNTAX) and not match["code"]
            code = f" [{match['code']}]" if match["code"] else ""
            found.setdefault(path, []).append(Diagnostic(
                code="TARGET_VALIDATION_ERROR",
                message=f"rustc{code} : {match['message']}",
                severity=DiagnosticSeverity.ERROR,
                source="rustc",
                location=SourceLocation(path, position, position, "rust"),
                metadata={"syntax": syntax},
            ))
    return found


def validate_rust_project(files: dict[str, str]) -> ProjectCheck:
    """Check the library src/lib.rs (with its modules), then each program of src/bin/."""
    if "src/lib.rs" not in files:
        return ProjectCheck("passed", "Aucun fichier Rust à vérifier.", {})
    if not _runner().is_isolation_available and shutil.which("rustc") is None:
        return ProjectCheck("skipped", _MISSING, {})
    bins = sorted(p for p in files if p.startswith("src/bin/") and p.endswith(".rs"))
    with tempfile.TemporaryDirectory(prefix="ct-rustc-") as folder:
        root = Path(folder).resolve()
        for path, text in files.items():
            target = root / path
            if not target.resolve().is_relative_to(root):
                return ProjectCheck("failed", f"Chemin refusé : {path}", {})
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        isolation, code, output = _run(root, bins, crate_name(files))
    if code is None:
        return ProjectCheck("skipped" if isolation is None else "failed", output, {}, isolation)
    found = parse(output)
    note = _UNISOLATED if isolation == "none" else ""
    if code == 0:
        return ProjectCheck("passed", f"Projet cible accepté par rustc (analyse des types, aucune exécution).{note}", {}, isolation)
    count = sum(len(v) for v in found.values())
    detail = "" if count else f"rustc s'est arrêté avec le code {code}. {output.strip()[:500]}"
    return ProjectCheck("failed", f"rustc signale {count} erreur(s). {detail}".strip() + note, found, isolation)


def validate_rust_code(file_path: str, content: str) -> ValidationReport:
    """Validate one generated file: it is the only module of a library, with a program when it has main() (from Python: run_main())."""
    stem = re.sub(r"\W", "_", Path(file_path or "module.rs").stem) or "module"
    stem = stem if stem not in ("lib", "main") and not stem[0].isdigit() else f"m_{stem}"
    files = {"src/lib.rs": lib_root([f"src/{stem}.rs"]), f"src/{stem}.rs": content}
    if re.search(r"^pub fn main\(\)", content, re.M):
        files["src/bin/main.rs"] = bin_wrapper(CRATE, f"src/{stem}.rs")
    elif re.search(r"^pub fn run_main\(\) -> pyrt::Result<\(\)>", content, re.M):  # from Python: the __main__ block, pyrt inside the file
        files["src/bin/main.rs"] = f"fn main() {{\n    {CRATE}::{stem}::pyrt::run_program({CRATE}::{stem}::run_main);\n}}\n"
    check = validate_rust_project(files)
    metadata: dict[str, Any] = {"validator": "none" if check.isolation is None else "rustc", "isolation": check.isolation}
    if check.status == "passed":
        message = "Syntaxe, types et emprunts validés par rustc (édition 2021)." + (_UNISOLATED if check.isolation == "none" else "")
        return ValidationReport("passed", "rust", message, syntax_valid=True, metadata=metadata)
    if check.status == "skipped":
        return ValidationReport("skipped", "rust", check.message, metadata=metadata)
    diagnostics = tuple(d for items in check.diagnostics.values() for d in items)[:10]
    if not diagnostics:
        diagnostics = (Diagnostic("TARGET_VALIDATION_ERROR", check.message, DiagnosticSeverity.ERROR, "rustc"),)
    syntax = any(d.metadata.get("syntax") for d in diagnostics)
    return ValidationReport("failed", "rust", check.message, syntax_valid=not syntax, diagnostics=diagnostics, metadata=metadata)
