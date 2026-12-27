"""Validate the source and its translation with the same checks, inputs and limits."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import shutil
import tempfile
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from engine.diagnostics.errors import ProjectError, SandboxPolicyError
from engine.project.graph import is_test_file
from engine.project.model import ProjectModel
from sandbox import ExecutionRequest, ExecutionResult, SandboxRunner, evaluate_backends, policy_for

from .cases import automatic_inputs, check_user_cases, declared_function
from .compare import RULES, compare_calls, compare_runs

FORMAT = "codetranslator-conformance/1"
REPEAT = 2  # each side runs twice: a result that varies on its own cannot be compared
_HARNESS = Path(__file__).with_name("harness")
_LOG_LIMIT = 20_000
_SIDE = {"source": "source", "target": "cible"}
_EXTENSION = {"python": ".py", "typescript": ".ts", "javascript": ".js", "java": ".java", "cpp": ".hpp", "c": ".c", "rust": ".rs", "ruby": ".rb", "perl": ".pl", "kotlin": ".kt", "php": ".php", "r": ".R", "matlab": ".m", "csharp": ".cs"}
# Tools of each language, whose versions go into the report.
_TOOLS = {
    "python": ("python",), "typescript": ("node", "tsc"), "javascript": ("node", "tsc"), "java": ("java",), "cpp": ("g++",),
    "c": ("gcc",), "rust": ("rustc",), "ruby": ("ruby",), "perl": ("perl",), "kotlin": ("kotlinc",),
    "php": ("php",), "r": ("rscript",), "matlab": ("octave",), "csharp": ("csharp",),
}
_GCC_LINE = re.compile(r"^(?:/work/|\./)?(?P<path>[^:\s][^:]*\.(?:[ch]|cpp|cc|cxx|hpp|hh)):(?P<line>\d+):(?:\d+:)? (?:fatal )?error: (?P<message>.*)$")
_JAVAC_LINE = re.compile(r"^(?:/work/|\./)?(?P<path>[^:]+\.java):(?P<line>\d+): error: (?P<message>.*)$")
# The JVM is started without the source launcher's own compilation of the files of /work: Harness.java compiles them itself.
_JAVA_HARNESS = "/opt/ct/Harness.java"
# csc: `path(line,column): error CS0000: message`; the codes of the parser (CS1xxx that are not about types).
_CSC_LINE = re.compile(r"^(?:/work/)?(?P<path>[^(:]+\.cs)\((?P<line>\d+),\d+\): error (?P<code>CS\d{4}): (?P<message>.*)$")
_CSC_SYNTAX = frozenset({
    "CS1001", "CS1002", "CS1003", "CS1009", "CS1010", "CS1011", "CS1012", "CS1013", "CS1014", "CS1015", "CS1017", "CS1018",
    "CS1019", "CS1020", "CS1021", "CS1022", "CS1024", "CS1025", "CS1026", "CS1027", "CS1028", "CS1029", "CS1031", "CS1032",
    "CS1033", "CS1034", "CS1035", "CS1036", "CS1037", "CS1038", "CS1039", "CS1040", "CS1041", "CS1043", "CS1044", "CS1055",
    "CS1056", "CS1073", "CS1512", "CS1513", "CS1514", "CS1515", "CS1517", "CS1519", "CS1520", "CS1521", "CS1524", "CS1525",
    "CS1526", "CS1527", "CS1528", "CS1529", "CS1551", "CS1553", "CS1597", "CS1609", "CS1646", "CS1733", "CS8124",
})
_TSC_LINE = re.compile(r"^(?P<path>[^()]+)\((?P<line>\d+),\d+\): error TS(?P<code>\d+): (?P<message>.*)$")
DISCLAIMER = (
    "Ce rapport décrit ce qui a été observé sur les cas exécutés. Il ne garantit pas l'équivalence des deux programmes : "
    "d'autres entrées peuvent se comporter différemment."
)


class ValidationCancelled(Exception):
    """Raised when the user stops the validation."""


class _Session:
    """Runs programs in the sandbox and keeps the log of each run."""

    def __init__(self, runner: SandboxRunner, should_cancel: Callable[[], bool], on_progress: Callable[[str], None]) -> None:
        self.runner, self.should_cancel, self.on_progress = runner, should_cancel, on_progress
        self.logs: list[dict[str, Any]] = []
        self.security: list[dict[str, Any]] = []
        self.policies: dict[str, dict[str, Any]] = {}

    def run(
        self, label: str, side: str, language: str, stage: str, folder: Path, tool: str, entry: str,
        args: tuple[str, ...] = (), support: dict[str, str] | None = None,
    ) -> ExecutionResult:
        if self.should_cancel():
            raise ValidationCancelled
        self.on_progress(label)
        policy = policy_for(language, stage)
        result = self.runner.execute(ExecutionRequest(tool, str(folder), entry, policy, args, "", support or {}), self.should_cancel)
        if result.status == "cancelled":
            raise ValidationCancelled
        if result.effective_limits:
            self.policies[policy.name] = {"declared": policy.to_dict(), "applied": result.effective_limits}
        self.logs.append({
            "label": label, "side": side, "command": " ".join([tool, entry, *args]), "policy": policy.name, "status": result.status,
            "exit_code": result.exit_code, "duration_ms": result.duration_ms, "cpu_ms": result.cpu_ms,
            "memory_peak_bytes": result.memory_peak_bytes, "limits_hit": list(result.limits_hit), "message": result.message,
            "stdout": result.stdout[:_LOG_LIMIT], "stderr": result.stderr[:_LOG_LIMIT],
            "truncated": len(result.stdout) > _LOG_LIMIT or len(result.stderr) > _LOG_LIMIT,
        })
        for limit in result.limits_hit:
            self.security.append({"side": side, "label": label, "limit": limit, "message": _LIMIT_TEXT[limit]})
        if result.status in ("policy_denied", "error"):
            self.security.append({"side": side, "label": label, "limit": "sandbox", "message": result.message or "Exécution impossible."})
        return result


_LIMIT_TEXT = {
    "time": "Durée maximale dépassée : le programme a été arrêté.",
    "cpu": "Temps processeur maximal dépassé : le programme a été arrêté.",
    "memory": "Mémoire maximale dépassée : le noyau a arrêté un processus.",
    "processes": "Nombre maximal de processus atteint : une création a été refusée.",
    "output": "Sortie trop volumineuse : le programme a été arrêté.",
}


def _events(result: ExecutionResult) -> list[dict[str, Any]]:
    events = []
    # One event per "\n": splitlines() would also cut at U+2028, which JSON.stringify leaves as it is in a string.
    for line in result.output_file.split("\n"):
        try:
            event = json.loads(line)
        except ValueError:
            continue  # line cut by a kill, or written by the guest
        if isinstance(event, dict):
            events.append(event)
    return events


def _harness_command(session: _Session, language: str, is_source: bool) -> tuple[str, str, tuple[str, ...], dict[str, str]]:
    """Return (tool, entry, leading args, support files)."""
    if language == "python":
        return "python", "/opt/ct/harness.py", (), {"harness.py": (_HARNESS / "harness.py").read_text(encoding="utf-8")}
    if language == "ruby":
        return "ruby", "/opt/ct/harness.rb", (), {"harness.rb": (_HARNESS / "harness.rb").read_text(encoding="utf-8")}
    if language == "perl":
        return "perl", "/opt/ct/harness.pl", (), {"harness.pl": (_HARNESS / "harness.pl").read_text(encoding="utf-8")}
    if language == "php":
        return "php", "/opt/ct/harness.php", (), {"harness.php": (_HARNESS / "harness.php").read_text(encoding="utf-8")}
    if language == "r":  # rscript: R's executable, started as Rscript --vanilla (sandbox/bubblewrap.py)
        return "rscript", "/opt/ct/harness.R", (), {"harness.R": (_HARNESS / "harness.R").read_text(encoding="utf-8")}
    if language == "matlab":  # octave: octave-cli --norc (sandbox/bubblewrap.py)
        return "octave", "/opt/ct/harness.m", (), {"harness.m": (_HARNESS / "harness.m").read_text(encoding="utf-8")}
    if language == "csharp":  # csharp.py compiles the project and harness.cs with csc, then runs them on .NET
        return "csharp", "", (), _csharp_support()
    if language in ("java", "kotlin"):  # Kotlin: the same harness, with the Kotlin compiler on its class path
        return language, _JAVA_HARNESS, (), {"Harness.java": (_HARNESS / "Harness.java").read_text(encoding="utf-8")}
    if language == "cpp":  # cxx.py compiles /opt/ct/driver.cpp, written for each plan by _observe
        return "c++", "", (), _cpp_support()
    support = {"harness.mjs": (_HARNESS / "harness.mjs").read_text(encoding="utf-8")}
    if is_source:
        support["resolve.mjs"] = (_HARNESS / "resolve.mjs").read_text(encoding="utf-8")
        return "node", "--import", ("/opt/ct/resolve.mjs", "/opt/ct/harness.mjs"), support
    return "node", "/opt/ct/harness.mjs", (), support


def _perl_inc(language: str, folder: Path) -> dict[str, list[str]]:
    """Perl: the folders of the project's `use lib`, for a module loaded alone (its program ran `use lib` before)."""
    if language != "perl":
        return {}
    from languages.perl.frontend import project_libraries

    sources = {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8", errors="replace")
               for p in sorted(folder.rglob("*")) if p.suffix in (".pl", ".pm") and p.is_file()}
    return {"inc": project_libraries(sources)}


def _cpp_support() -> dict[str, str]:
    return {name: (_HARNESS / name).read_text(encoding="utf-8") for name in ("cxx.py", "harness.hpp")}


def _csharp_support() -> dict[str, str]:
    return {name: (_HARNESS / name).read_text(encoding="utf-8") for name in ("csharp.py", "harness.cs")}


def _native_support() -> dict[str, str]:
    return {"native.py": (_HARNESS / "native.py").read_text(encoding="utf-8")}


def _crate(folder: Path) -> str:
    """Name of the library of a generated Cargo project."""
    from languages.rust.validator import crate_name

    try:
        return crate_name({"Cargo.toml": (folder / "Cargo.toml").read_text(encoding="utf-8")})
    except OSError:
        return crate_name({})


_CPP_SOURCES = (".cpp", ".cc", ".cxx")


def _c_files(folder: Path, without_main: bool = False, language: str = "c") -> list[str]:
    """The C (or C++) files of a folder that are compiled: headers aside; `without_main`: those that define no main()."""
    extensions = _CPP_SOURCES if language == "cpp" else (".c",)
    files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.suffix in extensions and p.is_file())
    if without_main:
        if language == "cpp":
            from languages.cpp.source.frontend import outline_cpp as outline
        else:
            from languages.c.frontend import outline_c as outline

        files = [f for f in files if not outline(f, (folder / f).read_text(encoding="utf-8", errors="replace")).has_main_guard]
    return files


# -- syntax and compilation ------------------------------------------------------------
def _check(session: _Session, side: str, language: str, folder: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    extensions: tuple[str, ...] = {"cpp": (".hpp", ".cpp"), "c": (".c", ".h"), "perl": (".pl", ".pm"), "r": (".R", ".r")}.get(language, (_EXTENSION[language],))
    if language == "cpp" and side == "source":  # C++ read towards Rust: its own files and headers
        extensions = (*_CPP_SOURCES, ".h", ".hpp", ".hh")
    files = sorted(
        p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.suffix in extensions and p.is_file() and "node_modules" not in p.parts
    )
    if not files:
        empty = {"status": "not_run", "files": 0, "errors": [], "message": "Aucun fichier à vérifier."}
        return empty, dict(empty)
    syntax: list[dict[str, str]] = []
    build: list[dict[str, str]] = []
    label = f"Vérification {'de la source' if side == 'source' else 'de la cible'}"
    if language in ("python", "ruby", "perl", "php", "r", "matlab"):
        tool, entry, _, support = _harness_command(session, language, side == "source")
        support["plan.json"] = json.dumps({"files": files, **_perl_inc(language, folder)})
        result = session.run(label, side, language, "check", folder, tool, entry, ("compile",), support)
        events = _events(result)
        complete = any(e.get("state") == "end" for e in events)
        for event in events:
            if event.get("syntax"):
                syntax.append({"path": event["path"], "message": event["syntax"]})
            elif event.get("compile"):
                build.append({"path": event["path"], "message": event["compile"]})
        messages = ("ast.parse", "Compilation en bytecode (compile). Python ne vérifie pas les types.")
        if language == "ruby":
            messages = ("Analyse par l'interpréteur (RubyVM::InstructionSequence, comme ruby -c)",
                        "Compilation en bytecode de la machine virtuelle Ruby. Ruby ne vérifie pas les types.")
        if language == "perl":
            messages = ("Analyse par l'interpréteur (perl -c)",
                        "Compilation par perl -c (use et blocs BEGIN exécutés, use strict appliqué). Perl ne vérifie pas les types.")
        if language == "php":
            messages = ("Analyse par l'interpréteur (php -l)",
                        "Compilation en opcodes par php -l. PHP vérifie les types déclarés à l'exécution seulement.")
        if language == "r":
            messages = ("Analyse par l'interpréteur (parse() de R)",
                        "R n'a pas d'étape de compilation : parse() seulement. R ne vérifie pas les types.")
        if language == "matlab":
            messages = ("Analyse par l'interpréteur (__parse_file__ de GNU Octave 9)",
                        "MATLAB n'a pas d'étape de compilation : analyse seulement. MATLAB ne vérifie pas les types.")
    elif language == "java":
        from languages.java.validator import _SYNTAX

        result = session.run(
            label, side, language, "check", folder, "javac", "-J-Duser.language=en",
            ("-proc:none", "-implicit:none", "-encoding", "UTF-8", "-Xmaxerrs", "500", "-d", "/tmp/classes", *files),
        )
        for line in (result.stdout + "\n" + result.stderr).splitlines():
            if match := _JAVAC_LINE.match(line):
                item = {"path": match["path"], "message": f"Ligne {match['line']} : {match['message']}"}
                (syntax if any(m in match["message"] for m in _SYNTAX) else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par javac", "Types vérifiés par javac (compilation complète)")
    elif language == "csharp":
        result = session.run(label, side, language, "check", folder, "csharp", "check", (), _csharp_support())
        for line in (result.stdout + "\n" + result.stderr).splitlines():
            if match := _CSC_LINE.match(line.strip()):
                item = {"path": match["path"], "message": f"Ligne {match['line']} : {match['code']} {match['message']}"}
                (syntax if match["code"] in _CSC_SYNTAX else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par csc (Roslyn)", "Types vérifiés par csc (compilation complète, .NET)")
    elif language == "kotlin":
        from languages.kotlin.validator import LINE
        from languages.kotlin.validator import OPTIONS as KOTLIN_OPTIONS

        result = session.run(label, side, language, "check", folder, "kotlinc", KOTLIN_OPTIONS[0], (*KOTLIN_OPTIONS[1:], "-d", "/tmp/classes", *files))
        for line in (result.stdout + "\n" + result.stderr).splitlines():
            if match := LINE.match(line):
                item = {"path": match["path"], "message": f"Ligne {match['line']} : {match['message']}"}
                (syntax if match["message"].startswith("syntax error") else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par kotlinc", "Types vérifiés par kotlinc (compilation complète, JVM 21)")
    elif language == "cpp" and side == "source":
        from languages.cpp.validator import SYNTAX

        sources = [f for f in files if f.endswith(_CPP_SOURCES)]
        result = session.run(
            label, side, language, "check", folder, "g++", "-std=c++17",
            ("-fsyntax-only", "-fdiagnostics-plain-output", "-fmax-errors=200", "-I", ".", *sources),
        )
        for line in (result.stdout + "\n" + result.stderr).splitlines():
            if match := _GCC_LINE.match(line):
                item = {"path": match["path"], "message": f"Ligne {match['line']} : {match['message']}"}
                (syntax if any(m in match["message"] for m in SYNTAX) else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par g++", "Types vérifiés par g++ -fsyntax-only (C++17)")
    elif language == "cpp":
        from languages.cpp.validator import OPTIONS, parse

        result = session.run(label, side, language, "check", folder, "g++", OPTIONS[0], (*OPTIONS[1:], *files))
        for path, problems in parse(result.stdout + "\n" + result.stderr).items():
            for problem in problems:
                item = {"path": path, "message": f"Ligne {problem.location.start.line if problem.location else '?'} : {problem.message.removeprefix('g++ : ')}"}
                (syntax if problem.metadata.get("syntax") else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par g++", "Types vérifiés par g++ -fsyntax-only (C++20)")
    elif language == "c":
        from languages.cpp.validator import SYNTAX

        sources = [f for f in files if f.endswith(".c")]
        result = session.run(
            label, side, language, "check", folder, "gcc", "-std=gnu17",
            ("-fsyntax-only", "-fdiagnostics-plain-output", "-fmax-errors=200", "-I", ".", *sources),
        )
        for line in (result.stdout + "\n" + result.stderr).splitlines():
            if match := _GCC_LINE.match(line):
                item = {"path": match["path"], "message": f"Ligne {match['line']} : {match['message']}"}
                (syntax if any(m in match["message"] for m in SYNTAX) else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par gcc", "Types vérifiés par gcc -fsyntax-only (C17)")
    elif language == "rust":
        from languages.rust.validator import parse as parse_rust

        bins = sorted(f for f in files if f.startswith("src/bin/"))
        support = {**_native_support(), "plan.json": json.dumps({"crate": _crate(folder), "bins": bins})}
        result = session.run(label, side, language, "check", folder, "native", "check", ("rust",), support)
        for path, problems in parse_rust(result.stdout + "\n" + result.stderr).items():
            for problem in problems:
                where = problem.location.start.line if problem.location else "?"
                item = {"path": path, "message": f"Ligne {where} : {problem.message.removeprefix('rustc')}".replace(" :  : ", " : ")}
                (syntax if problem.metadata.get("syntax") else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        messages = ("Erreurs de syntaxe signalées par rustc", "Types et emprunts vérifiés par rustc (édition 2021, sans génération de code)")
    else:
        strict = side == "target"
        # JavaScript produced from Python is checked through its JSDoc types; a JavaScript source only for its syntax.
        javascript = language == "javascript" and side == "target"
        config = {
            "compilerOptions": {
                "target": "ES2022", "lib": ["ES2022", "DOM"], "types": [], "strict": strict, "noEmit": True, "skipLibCheck": True,
                "moduleDetection": "force", "module": "preserve", "moduleResolution": "bundler", "allowImportingTsExtensions": True,
                **({"allowJs": True, "checkJs": True} if javascript else {"allowJs": True} if language == "javascript" else {}),
            },
            "include": [f"/work/**/*{_EXTENSION[language]}"], "exclude": ["/work/node_modules"],
        }
        result = session.run(
            label, side, language, "check", folder, "tsc", "-p", ("/opt/ct/tsconfig.json", "--pretty", "false"), {"tsconfig.json": json.dumps(config)}
        )
        for line in result.stdout.splitlines():
            if match := _TSC_LINE.match(line):
                item = {"path": match["path"], "message": f"Ligne {match['line']} : TS{match['code']} {match['message']}"}
                (syntax if len(match["code"]) == 4 and match["code"].startswith("1") else build).append(item)
        complete = result.status == "completed" and (result.exit_code == 0 or bool(syntax or build))
        checker = "tsc --checkJs" if javascript else "tsc"
        messages = ("Erreurs de syntaxe signalées par tsc", f"Types vérifiés par {checker}{' --strict' if strict else ' (mode non strict)'}")
        if language == "javascript" and side == "source":
            messages = ("Erreurs de syntaxe signalées par tsc (allowJs)", "JavaScript : pas de types à vérifier, syntaxe seulement (tsc --allowJs).")

    def section(errors: list[dict[str, str]], message: str) -> dict[str, Any]:
        status = "failed" if errors else "passed" if complete else "not_run"
        return {"status": status, "files": len(files), "errors": errors[:200], "message": message if complete else "Vérification interrompue."}

    if syntax and not build:  # tsc and Python stop before this stage for a file that does not parse
        build = [{"path": e["path"], "message": "Non compilable : erreur de syntaxe."} for e in syntax]
    return section(syntax, messages[0]), section(build, messages[1])


# -- calls -------------------------------------------------------------------------------
def _observe(session: _Session, side: str, language: str, folder: Path, mode: str, plan: dict[str, Any], label: str) -> tuple[list[dict[str, Any]], str]:
    tool, entry, lead, support = _harness_command(session, language, side == "source")
    support["plan.json"] = json.dumps({**plan, **_perl_inc(language, folder)})
    if language == "cpp" and side == "source":  # C++ read towards Rust: native.py, with the sanitizers
        from .native_driver import cpp_driver

        plan = {**plan, "cases": [dict(c) for c in plan.get("cases", [])]}
        support = _native_support()
        support.update(cpp_driver(plan, _c_files(folder, language="cpp")))
        support["plan.json"] = json.dumps(plan)
        result = session.run(label, side, language, "run", folder, "native", mode, (language,), support)
        return _events(result), result.status
    if language == "cpp":
        from .cpp_driver import driver

        support["driver.cpp"] = driver(mode, plan, folder)
        result = session.run(label, side, language, "run", folder, tool, mode, (), support)
        return _events(result), result.status
    if language == "rust" and plan.get("pyrt"):  # from Python: a driver written from the translated modules, pyrt's values
        from .pyrt_driver import driver as pyrt_driver

        support = _native_support()
        support["driver.rs"], plan = pyrt_driver(mode, {**plan, "crate": _crate(folder)}, folder)
        support["plan.json"] = json.dumps(plan)
        result = session.run(label, side, language, "run", folder, "native", "calls", (language,), support)
        return _events(result), result.status
    if language in ("c", "rust"):  # native.py compiles a driver written for this plan, then runs each case in its own process
        from .native_driver import c_driver, rust_driver

        plan = {**plan, "cases": [dict(c) for c in plan.get("cases", [])]}
        support = _native_support()
        if language == "c":
            plan["sources"] = _c_files(folder)
            support["driver.c"] = c_driver(plan)
        else:
            from languages.rust.generator import module_path

            plan["crate"] = _crate(folder)
            support["driver.rs"] = rust_driver(plan, {c["module"]: module_path(c["module"]) for c in plan["cases"]})
        support["plan.json"] = json.dumps(plan)
        result = session.run(label, side, language, "run", folder, "native", mode, (language,), support)
        return _events(result), result.status
    if language == "csharp":
        result = session.run(label, side, language, "run", folder, tool, mode, (), support)
        return _events(result), result.status
    result = session.run(label, side, language, "run", folder, tool, entry, (*lead, mode), support)
    return _events(result), result.status


def _call_results(events: list[dict[str, Any]], status: str, ids: list[str]) -> dict[str, dict[str, Any]]:
    """One record per case: done, unavailable, stopped (a limit was hit) or not_run."""
    found: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.get("state") == "start":
            found[event["id"]] = {"state": "stopped", "reason": status}
        elif event.get("state") in ("done", "unavailable"):
            found[event["id"]] = event
    return {i: found.get(i, {"state": "not_run"}) for i in ids}


def _compare_functions(
    session: _Session, model: ProjectModel, folders: dict[str, Path], targets: dict[str, str], user_cases: Any, unverified: list[dict[str, str]],
    only: str | None = None,
) -> list[dict[str, Any]]:
    functions = {}
    for path in [only] if only else targets:
        listed = list(model.linked[path].module.functions)
        symbols = [s for s in model.outlines[path].symbols if path in model.supplements and s.name in model.supplements[path].elements]
        listed += [declared_function(s.name, s.signature) for s in symbols if s.kind == "function" and s.exported]
        unverified.extend(
            {"path": path, "element": s.name, "reason": "Élément complété hors du moteur : vérifié seulement à travers ses appelants."}
            for s in symbols if s.kind != "function" or not s.exported
        )
        functions[path] = [f for f in listed if f.exported and not (is_test_file(path) and f.name.lower().startswith("test"))
                           and not (model.source_language == "java" and f.name == "main")  # main: compared as a program
                           and not (model.source_language == "csharp" and f.name == "Main")]
    cases = check_user_cases(user_cases, {p: {f.name for f in items} for p, items in functions.items()})
    for path, items in functions.items():
        for function in items:
            rows, reason = automatic_inputs(function)
            if reason and not any(c["path"] == path and c["function"] == function.name for c in cases):
                unverified.append({"path": path, "element": function.name, "reason": f"Fonction non appelée : {reason}."})
            cases += [{"path": path, "function": function.name, "args": row, "origin": "automatic"} for row in rows]
        for cls in model.linked[path].module.classes if model.source_language in ("java", "csharp") else ():  # objects: built by their callers
            for method in cls.methods:
                if not method.is_static or method.visibility == "private":
                    element = f"{cls.name}.{'constructeur' if method.name == '<init>' else method.name}"
                    unverified.append({"path": path, "element": element,
                                       "reason": "Méthode d'instance ou privée : vérifiée seulement à travers ses appelants."})
        for function in model.linked[path].module.functions:
            if not function.exported:
                unverified.append({"path": path, "element": function.name, "reason": "Fonction non exportée : vérifiée seulement à travers ses appelants."})
    for number, case in enumerate(cases):
        case["id"] = str(number)
    pyrt = model.source_language == "python" and model.target_language == "rust"
    if pyrt:  # Rust has no default values: the driver gives those Python would use
        from languages.rust.from_python import PythonRustGenerator

        for case in cases:
            function = next(f for f in functions[case["path"]] if f.name == case["function"])
            if len(case["args"]) < len(function.parameters):
                case["defaults"] = PythonRustGenerator(standalone=False).default_values(model.linked[case["path"]].module, function.name)
    if model.source_language in ("c", "cpp") and model.target_language == "rust":  # a compiled driver needs the types of each call
        from .native_driver import describe

        signatures = {(p, f.name): f for p, items in functions.items() for f in items}
        for case in cases:
            function = signatures[(case["path"], case["function"])]
            case["params"] = [describe(p.type_ref) for p in function.parameters]
            case["returns"] = describe(function.return_type)

    # Perl: a sub that returns a list is called in list context, the others in scalar context (languages/perl/lower.py).
    contexts = {(p, f.name): "list" if f.return_type is not None and f.return_type.name == "list" else "scalar"
                for p, items in functions.items() for f in items}
    results = []
    paths = list(dict.fromkeys(c["path"] for c in cases))
    # One run per module isolates a module that hangs. C++ compiles a program for each run: one run for all modules.
    groups = [paths] if model.target_language in ("cpp", "rust") and paths else [[p] for p in paths]
    for members in groups:
        group = [c for c in cases if c["path"] in members]
        ids = [c["id"] for c in group]
        named = members[0] if len(members) == 1 else f"{len(members)} modules"
        observed: dict[str, list[dict[str, dict[str, Any]]]] = {"source": [], "target": []}
        for side, language in (("source", model.source_language), ("target", model.target_language)):
            plan = {"cases": [
                {"id": c["id"], "module": c["path"] if side == "source" else targets[c["path"]], "function": _target_name(model, side, c["function"], c["path"]), "args": c["args"],
                 **(_matlab_call(model, c) if model.source_language == "matlab" else {}),
                 **({"params": c["params"], "returns": c["returns"]} if "params" in c else {}),
                 **({"defaults": c["defaults"]} if "defaults" in c and side == "target" else {}),
                 **({"context": contexts.get((c["path"], c["function"]), "scalar")} if model.source_language == "perl" else {}),
                 **({"class": model.linked[c["path"]].module.name} if model.source_language in ("java", "csharp") else {})}
                for c in group
            ], **({"raw_names": True} if model.source_language == "java" else {}), **({"csharp": True} if model.source_language == "csharp" else {}),
               **({"pyrt": True} if pyrt and side == "target" else {}), **({"php": True} if model.source_language == "php" else {}),
               **({"r": True} if model.source_language == "r" else {}), **({"matlab": True} if model.source_language == "matlab" else {})}
            for attempt in range(REPEAT):
                events, status = _observe(session, side, language, folders[side], "calls", plan, f"Appels de {named} ({_SIDE[side]}, passage {attempt + 1})")
                observed[side].append(_call_results(events, status, ids))
        for case in group:
            first = {side: runs[0][case["id"]] for side, runs in observed.items()}
            varies = [side for side, runs in observed.items() if any(r[case["id"]] != runs[0][case["id"]] for r in runs)]
            results.append({**{k: case[k] for k in ("path", "function", "args", "origin")}, "source_raises": "error" in first["source"], **first, **_judge(first, varies, _strict(model))})
    return results


def _matlab_call(model: ProjectModel, case: dict[str, Any]) -> dict[str, Any]:
    """MATLAB: the arguments as expressions harness.m evaluates, and the outputs asked for (0 for a function without any,
    which cannot be asked for one)."""
    from .cases import matlab_literal

    stem = posixpath.splitext(posixpath.basename(case["path"]))[0]
    symbol = next((s for s in model.outlines[case["path"]].symbols if s.name == stem), None)
    head = symbol.signature.split("(")[0] if symbol else ""
    return {"m_args": [matlab_literal(a) for a in case["args"]], "nargout": 1 if "=" in head else 0}


def _target_name(model: ProjectModel, side: str, name: str, path: str = "") -> str:
    """The name of a function on one side: a Ruby method `valid?` is `is_valid` in Python. MATLAB: the IR names the
    function as Python does; Octave calls the function of a file by the name of the file."""
    if model.source_language == "matlab":
        return posixpath.splitext(posixpath.basename(path))[0] if side == "source" else name
    if side == "target" and model.source_language == "csharp" and model.target_language == "python":  # names kept (escaped)
        from languages.python.from_java import python_member_name

        return python_member_name(name)
    if side == "target" and model.source_language == "csharp":  # Java's camelCase
        from languages.csharp.names import java_method

        return java_method(name)
    if side == "target" and model.source_language == "java" and model.target_language == "python":
        from languages.python.from_java import python_member_name

        return python_member_name(name)
    if side == "target" and model.source_language == "ruby":
        from languages.ruby.names import python_function_name

        return python_function_name(name)
    if side == "target" and model.source_language == "perl":
        from languages.perl.names import python_function_name as perl_python_name

        return perl_python_name(name)
    if side == "target" and model.source_language == "php":
        from languages.php.names import python_function_name as php_python_name

        return php_python_name(name)
    if side == "target" and model.source_language == "r":
        from languages.r.names import python_function_name as r_python_name

        return r_python_name(name)
    return name


def _strict(model: ProjectModel) -> bool | str:
    """Ruby and Python have the same values (5 and 5.0, true and nil are distinct on both sides): no normalization.
    Perl: the same, except that 5 and 5.0 are one Perl number, and the exit status of an uncaught die ($!)."""
    if model.source_language == "perl":
        return "perl"
    if model.source_language == "matlab":
        return "matlab"  # classes and sizes compared, Octave's help text after « Invalid call to » left out (named)
    return model.source_language in ("ruby", "java", "php", "r", "csharp")  # Java and Kotlin: the same JVM values; PHP: 5 and 5.0 differ too; R: typed vectors


def _judge(first: dict[str, dict[str, Any]], varies: list[str], strict: bool | str = False) -> dict[str, Any]:
    def unknown(reason: str) -> dict[str, Any]:
        return {"outcome": "not_comparable", "differences": [], "rules": [], "reason": reason}

    states = {side: record["state"] for side, record in first.items()}
    for side, name in (("source", "source"), ("target", "cible")):
        if states[side] == "unavailable":
            return unknown(f"Module ou fonction impossible à charger côté {name} : {first[side]['error']['message'][:200]}")
        if states[side] == "not_run":
            return unknown(f"Non exécuté côté {name} : l'exécution s'est arrêtée avant cet appel.")
    if varies:
        return unknown("Résultat variable d'une exécution à l'autre.")
    if "stopped" in states.values():
        if states["source"] == states["target"]:
            return unknown("Les deux versions ont été arrêtées par une limite.")
        return {"outcome": "different", "differences": ["limit"], "rules": [], "reason": "Une seule des deux versions a atteint une limite."}
    return compare_calls(first["source"], first["target"], strict)


# -- tests ---------------------------------------------------------------------------------
def _run_tests(session: _Session, model: ProjectModel, folders: dict[str, Path], targets: dict[str, str], unverified: list[dict[str, str]]) -> dict[str, Any]:
    paths = [p for p in model.modules if is_test_file(p)]
    sides: dict[str, dict[str, Any]] = {}
    outcomes: dict[str, dict[str, dict[str, Any]]] = {}
    for side, language in (("source", model.source_language), ("target", model.target_language)):
        modules = [{"key": p, "module": p if side == "source" else targets[p],
                    **({"class": model.linked[p].module.name} if model.source_language in ("java", "csharp") and p in model.linked else {})}
                   for p in paths if side == "source" or p in targets]
        found: dict[str, dict[str, Any]] = {}
        if modules:
            plan = {"modules": modules, **({"raw_names": True} if model.source_language == "java" else {}),
                    **({"pyrt": True} if side == "target" and (model.source_language, model.target_language) == ("python", "rust") else {}),
                    **({"csharp": True} if model.source_language == "csharp" else {}),
                    **({"php": True} if model.source_language == "php" else {}), **({"r": True} if model.source_language == "r" else {}),
                    **({"matlab": True} if model.source_language == "matlab" else {})}
            events, status = _observe(session, side, language, folders[side], "tests", plan, f"Tests ({_SIDE[side]})")
            for event in events:
                if event.get("id"):
                    stopped = {"state": "failed", "message": f"Arrêté par une limite ({status})."}
                    key = event["id"]
                    if side == "source" and model.source_language == "csharp" and "::" in key:  # the Java name of the test
                        module, _, test = key.rpartition("::")
                        key = f"{module}::{_target_name(model, 'target', test)}"
                    found[key] = stopped if event["state"] == "start" else event
        for key, event in list(found.items()):
            if event["state"] in ("unavailable", "unsupported", "skipped"):
                message = event.get("message") or event.get("error", {}).get("message", "ignoré par le projet")
                unverified.append({"path": key.split("::")[0], "element": key, "reason": f"Test non exécuté ({_SIDE[side]}) : {message}"})
                del found[key]
        counts = Counter(e["state"] for e in found.values())
        status_text = "failed" if counts["failed"] else "passed" if counts["passed"] else "not_run"
        sides[side] = {
            "status": status_text, "passed": counts["passed"], "failed": counts["failed"],
            "message": "" if found else "Aucun test exécutable trouvé.",
            "cases": [{"name": k, "state": e["state"], "message": e.get("message", "")} for k, e in found.items()],
        }
        outcomes[side] = found
    both = outcomes["source"].keys() & outcomes["target"].keys()
    sides["comparison"] = {
        "compared": len(both),
        "different": sorted(k for k in both if outcomes["source"][k]["state"] != outcomes["target"][k]["state"]),
        "only_source": sorted(outcomes["source"].keys() - both), "only_target": sorted(outcomes["target"].keys() - both),
    }
    return sides


# -- programs --------------------------------------------------------------------------------
def _entry_commands(
    model: ProjectModel, translation: dict[str, Any], path: str, source_folder: Path | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...] | None]:
    if model.source_language == "python":
        source: tuple[str, ...] = (path,)
        if path.endswith("/__main__.py"):
            source = ("-m", path.removesuffix("/__main__.py").replace("/", "."))
        command = next((s["target_command"] for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        if command and model.target_language == "java":  # java -cp out Class: the harness compiles, then runs Class.main
            return source, (_JAVA_HARNESS, "program", command.split()[-1])
        if command and model.target_language == "rust":  # cargo run --release --bin x: native.py compiles, then runs src/bin/x.rs
            return source, ("program", "rust", f"src/bin/{command.split()[-1]}.rs")
        if command and model.target_language == "cpp":  # g++ ... launch/x.cpp && ./build/x: cxx.py compiles, then runs
            launcher = next((part for part in command.split() if part.startswith("launch/") and part.endswith(".cpp")), None)
            return source, ("program", launcher) if launcher else None
        return source, (command.removeprefix("node "),) if command else None
    if model.source_language in ("c", "cpp"):  # gcc or g++ with the sanitizers, then the Cargo program src/bin/x.rs
        language = model.source_language
        command = next((s["target_command"] for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        others = [f for f in _c_files(source_folder, without_main=True, language=language) if f != path] if source_folder else []
        target = ("program", "rust", f"src/bin/{command.split()[-1]}.rs") if command else None
        return ("program", language, path, *others), target
    if model.source_language == "csharp" and model.target_language == "python":  # csharp.py runs Main; then python run.py key
        script = next((s for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        program = model.linked[path].module.name if path in model.linked else ""
        parts = (script["target_command"] or "").split(" ", 2) if script else []
        return ("program", program), (parts[1], parts[2]) if len(parts) == 3 else None
    if model.source_language == "csharp":  # csharp.py compiles the project and runs its Main; then java -cp out pkg.Main
        command = next((s["target_command"] for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        main = command.split()[-1] if command else (model.linked[path].module.name if path in model.linked else "")
        return ("program", main), (_JAVA_HARNESS, "program", main) if command else None
    if model.source_language == "java" and model.target_language == "python":  # java -cp out pkg.Main, then python run.py key
        script = next((s for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        main = script["source_command"].split()[-1] if script else (model.linked[path].module.name if path in model.linked else "")
        parts = (script["target_command"] or "").split(" ", 2) if script else []
        return (_JAVA_HARNESS, "program", main), (parts[1], parts[2]) if len(parts) == 3 else None
    if model.source_language == "java":  # java -cp out pkg.Main, then kotlin -cp out pkg.Main: the harness compiles, then runs main
        command = next((s["target_command"] for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        main = command.split()[-1] if command else None
        return (_JAVA_HARNESS, "program", main or ""), (_JAVA_HARNESS, "program", main) if main else None
    if model.source_language in ("ruby", "perl", "php", "r", "matlab"):  # ruby x.rb, perl x.pl or php x.php, then python run.py x (the launcher of the Python project)
        for script in translation["launch_scripts"]:
            parts = (script["target_command"] or "").split(" ", 2)
            if script["name"] == path and len(parts) == 3:
                return (path,), (parts[1], parts[2])
        return (path,), None
    if model.source_language == "javascript":  # node x.js, then node x.ts (Node removes the types)
        command = next((s["target_command"] for s in translation["launch_scripts"] if s["name"] == path and s["target_command"]), None)
        return (path,), (command.removeprefix("node "),) if command else None
    key = path.removesuffix(".ts")
    for script in translation["launch_scripts"]:
        parts = (script["target_command"] or "").split(" ", 2)
        if len(parts) == 3 and parts[2] == key:
            return ("--import", "/opt/ct/resolve.mjs", path), (parts[1], key)
    return ("--import", "/opt/ct/resolve.mjs", path), None


def _compare_programs(
    session: _Session, model: ProjectModel, folders: dict[str, Path], translation: dict[str, Any], targets: dict[str, str], unverified: list[dict[str, str]]
) -> list[dict[str, Any]]:
    results = []
    tool = {"python": "python", "typescript": "node", "javascript": "node", "java": "java", "cpp": "c++", "c": "native", "rust": "native", "ruby": "ruby", "perl": "perl",
            "kotlin": "kotlin", "php": "php", "r": "rscript", "matlab": "octave", "csharp": "csharp"}
    for entry in model.graph.entry_points:
        path = entry["path"]
        if path not in targets:
            unverified.append({"path": path, "element": "(programme)", "reason": "Point d'entrée non traduit ou dépendant d'un module bloqué."})
            continue
        source, target = _entry_commands(model, translation, path, folders["source"])
        if target is None:
            unverified.append({"path": path, "element": "(programme)", "reason": "Aucun lanceur cible équivalent."})
            continue
        runs: dict[str, list[dict[str, Any]]] = {"source": [], "target": []}
        for side, language, command in (("source", model.source_language, source), ("target", model.target_language, target)):
            native = language in ("c", "rust") or language == "cpp" and side == "source"
            support = {"resolve.mjs": (_HARNESS / "resolve.mjs").read_text(encoding="utf-8")} if "--import" in command else {}
            if command[0] == _JAVA_HARNESS:
                support = {"Harness.java": (_HARNESS / "Harness.java").read_text(encoding="utf-8"), "plan.json": "{}"}
            if language == "csharp":
                support = _csharp_support()
            if language == "cpp" and not native:
                support = _cpp_support()
            if native:
                support = {**_native_support(), "plan.json": json.dumps({"crate": _crate(folders[side])})}
            for attempt in range(REPEAT):
                result = session.run(
                    f"Exécution de {path} ({_SIDE[side]}, passage {attempt + 1})", side, language, "run", folders[side],
                    "native" if native else tool[language],
                    command[0], command[1:], support,
                )
                runs[side].append({
                    "status": result.status, "exit_code": result.exit_code, "stdout": result.stdout, "file_changes": result.file_changes,
                    "stderr": result.stderr, "duration_ms": result.duration_ms,
                })
        keys = ("status", "exit_code", "stdout", "file_changes")
        varies = any({k: r[k] for k in keys} != {k: side[0][k] for k in keys} for side in runs.values() for r in side)
        first = {side: items[0] for side, items in runs.items()}
        states = {r["status"] for r in first.values()}
        if states & {"error", "policy_denied"}:
            verdict = {"outcome": "not_comparable", "differences": [], "rules": [], "reason": "La sandbox n'a pas pu exécuter le programme."}
        elif varies:
            verdict = {"outcome": "not_comparable", "differences": [], "rules": [], "reason": "Résultat variable d'une exécution à l'autre."}
        elif states != {"completed"} and len(states) == 1:
            verdict = {"outcome": "not_comparable", "differences": [], "rules": [], "reason": "Les deux versions ont été arrêtées par une limite."}
        else:
            verdict = compare_runs(first["source"], first["target"], strict=_strict(model))
        shown = {side: {**r, "stdout": r["stdout"][:_LOG_LIMIT], "stderr": r["stderr"][:_LOG_LIMIT]} for side, r in first.items()}
        results.append({"path": path, **shown, **verdict})
    return results


# -- report -----------------------------------------------------------------------------------
def _tree_fingerprint(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest.update(f"{path.relative_to(folder).as_posix()}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    return digest.hexdigest()


def _not_run(message: str) -> dict[str, Any]:
    return {"status": "not_run", "message": message}


def validate_translation(
    model: ProjectModel, translation: dict[str, Any], source: Path, target: Path, *, name: str, runner: SandboxRunner,
    user_cases: Any = None, only: str | None = None, should_cancel: Callable[[], bool] = lambda: False, on_progress: Callable[[str], None] = lambda _: None,
) -> dict[str, Any]:
    """Run every check and return the conformance report. Never claims equivalence."""
    backend = runner.status()
    report: dict[str, Any] = {
        "format": FORMAT,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "subject": {
            "name": name, "source_language": model.source_language, "target_language": model.target_language,
            "source_sha256": _tree_fingerprint(source), "target_sha256": _tree_fingerprint(target), "engine_version": translation["engine_version"],
        },
        "environment": {
            "backend": backend.to_dict(), "backends": [b.to_dict() for b in evaluate_backends(runner)], "runtimes": {}, "policies": {},
        },
        "disclaimer": DISCLAIMER,
        "normalization_rules": RULES,
        "restrictions": [
            "Réseau interdit et aucune dépendance externe installée : un module qui en importe une ne se charge pas.",
            "Horloge, hasard et matériel ne sont pas contrôlés ; chaque exécution est répétée pour repérer les résultats variables.",
            "La sortie d'erreur est journalisée mais pas comparée : les traces diffèrent toujours d'un langage à l'autre.",
        ],
        "unverified": [], "security": [], "logs": [],
    }
    unverified: list[dict[str, str]] = report["unverified"]
    if not runner.is_isolation_available:
        reason = getattr(runner, "reason", backend.reason)
        nothing = _not_run("Non exécuté : aucune sandbox sécurisée.")
        report.update(
            verdict="refused", message=f"Exécution refusée : {reason}. Aucun test n'a été réalisé.",
            syntax={"source": nothing, "target": nothing}, compilation={"source": nothing, "target": nothing},
            tests={"source": nothing, "target": nothing, "comparison": None}, behaviour={"functions": [], "programs": [], "summary": {}},
        )
        report["security"].append({"side": "-", "label": "Sandbox", "limit": "refusal", "message": report["message"]})
        unverified.append({"path": "(projet)", "element": "tout", "reason": "Exécution refusée."})
        return report

    targets: dict[str, str] = {}
    for item in translation["files"]:
        if item["status"] == "translated":
            targets[item["path"]] = item["target_path"]
        elif item["status"] in ("blocked", "incomplete", "invalid", "unsupported"):
            reason = {"incomplete": "Dépend d'un module bloqué.", "unsupported": "Langage non pris en charge."}.get(item["status"], "Module non traduit.")
            unverified.append({"path": item["path"], "element": "(module)", "reason": reason})

    session = _Session(runner, should_cancel, on_progress)
    with tempfile.TemporaryDirectory(prefix="ct-validate-") as folder:
        ready = Path(folder) / "target"
        shutil.copytree(target, ready)
        for item in translation["files"]:  # unusable modules would only produce errors already reported
            if item["status"] == "incomplete" and item["target_path"]:
                (ready / item["target_path"]).unlink(missing_ok=True)
        folders = {"source": source, "target": ready}
        try:
            on_progress("Versions des outils")
            report["environment"]["runtimes"] = runner.tool_versions(_TOOLS[model.source_language] + _TOOLS[model.target_language])
            checks = {
                side: _check(session, side, language, folders[side])
                for side, language in (("source", model.source_language), ("target", model.target_language))
            }
            tests = _run_tests(session, model, folders, targets, unverified)
            programs = _compare_programs(session, model, folders, translation, targets, unverified)
            functions = _compare_functions(session, model, folders, targets, user_cases, unverified, only)
        except SandboxPolicyError as exc:
            raise ProjectError(str(exc), code="SANDBOX_REFUSED") from exc

    for side, sections in checks.items():
        if sections[1]["status"] == "not_run" and sections[1]["files"]:
            unverified.append({"path": "(projet)", "element": f"Compilation ({_SIDE[side]})", "reason": sections[1]["message"]})
    for item in functions + programs:
        if item["outcome"] == "not_comparable":
            unverified.append({"path": item["path"], "element": item.get("function", "(programme)"), "reason": item["reason"]})
    report["unverified"] = [dict(t) for t in dict.fromkeys(tuple(u.items()) for u in unverified)]
    summary = Counter(i["outcome"] for i in functions + programs)
    report.update(
        syntax={side: c[0] for side, c in checks.items()}, compilation={side: c[1] for side, c in checks.items()}, tests=tests,
        behaviour={
            "functions": functions, "programs": programs,
            "summary": {k: summary[k] for k in ("identical", "normalized", "different", "not_comparable")},
        },
        security=session.security, logs=session.logs,
    )
    report["environment"]["policies"] = session.policies
    report["verdict"], report["message"] = _verdict(report)
    return report


def _verdict(report: dict[str, Any]) -> tuple[str, str]:
    summary = report["behaviour"]["summary"]
    compared = summary["identical"] + summary["normalized"] + summary["different"]
    different = summary["different"] + len(report["tests"]["comparison"]["different"])
    if any(report[section]["target"]["status"] == "failed" for section in ("syntax", "compilation")):
        return "failed", "Le code cible ne passe pas les vérifications de syntaxe ou de compilation."
    if different:
        raised = sum(1 for f in report["behaviour"]["functions"] if f["outcome"] == "different" and f["source_raises"])
        detail = f" Pour {raised} d'entre elles, la source lève une exception sur cette entrée." if raised else ""
        return "differences", f"{different} différence(s) de comportement observée(s) sur {compared} cas comparé(s).{detail}"
    if report["tests"]["target"]["status"] == "failed":
        return "failed", "Des tests échouent côté cible."
    if not compared:
        return "inconclusive", "Aucun comportement n'a pu être comparé."
    rest = f" {len(report['unverified'])} élément(s) restent non vérifiés." if report["unverified"] else ""
    return "no_difference", f"Aucune différence observée sur {compared} cas comparé(s).{rest}"
