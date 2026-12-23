"""External dependency classification and equivalence evidence.

`demonstrated` lists only members the generators translate and the test corpus
covers. `CANDIDATES` are leads for a human reviewer: they are never applied.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from dataclasses import dataclass, field
from typing import Any

from engine.families import runtime

_NODE_BUILTINS = {
    "assert", "buffer", "child_process", "cluster", "console", "crypto", "dgram", "dns", "events", "fs", "http",
    "http2", "https", "module", "net", "os", "path", "perf_hooks", "process", "querystring", "readline", "stream",
    "string_decoder", "test", "timers", "tls", "tty", "url", "util", "v8", "vm", "worker_threads", "zlib",
}

DEMONSTRATED: dict[tuple[str, str], dict[str, dict[str, str]]] = {
    ("python", "typescript"): {
        "math": {"sqrt": "Math.sqrt", "floor": "Math.floor", "ceil": "Math.ceil"},
        "typing": {"List": "T[]", "Any": "any"},
        "__future__": {"annotations": "(sans effet à l'exécution)"},
    },
    ("typescript", "python"): {},
    ("javascript", "typescript"): {},  # the same packages exist, but their types are not checked here: refused for now
    ("python", "java"): {  # the helpers raise Python's exceptions where Math would return NaN
        "math": {"sqrt": "__pySqrt", "floor": "__pyFloor", "ceil": "__pyCeil"},
        "typing": {"List": "List<T>"},  # annotations only: nothing runs
        "__future__": {"annotations": "(sans effet à l'exécution)"},
    },
    ("python", "cpp"): {  # pyrt raises Python's exceptions where <cmath> would return NaN
        "math": {"sqrt": "pyrt::sqrt", "floor": "pyrt::floor", "ceil": "pyrt::ceil"},
        "typing": {"List": "pyrt::list<T>"},  # annotations only: nothing runs
        "__future__": {"annotations": "(sans effet à l'exécution)"},
    },
}
CANDIDATES: dict[tuple[str, str], dict[str, str]] = {
    ("python", "typescript"): {
        "json": "JSON (global)", "datetime": "Date (global)", "re": "RegExp (global)", "os": "node:os / node:process",
        "pathlib": "node:path", "random": "Math.random", "hashlib": "node:crypto", "requests": "fetch (global)",
        "numpy": "aucun équivalent direct", "pydantic": "zod", "flask": "express", "pytest": "node:test", "unittest": "node:test",
    },
    ("typescript", "python"): {
        "node:fs": "pathlib / os", "fs": "pathlib / os", "node:path": "pathlib", "path": "pathlib",
        "node:crypto": "hashlib / secrets", "crypto": "hashlib / secrets", "axios": "httpx / requests",
        "zod": "pydantic", "express": "flask / fastapi", "node:test": "unittest", "vitest": "pytest", "jest": "pytest",
        "lodash": "aucun équivalent direct",
    },
}


def package_name(language: str, specifier: str) -> str:
    if language == "python":
        return specifier.split(".")[0]
    parts = specifier.split("/")
    return "/".join(parts[:2]) if specifier.startswith("@") else parts[0]


def is_stdlib(language: str, specifier: str) -> bool:
    name = package_name(language, specifier)
    if language == "python":
        return name in sys.stdlib_module_names
    return specifier.startswith("node:") or name in _NODE_BUILTINS


@dataclass
class ExternalDependency:
    """One external package as really used by the project."""

    name: str
    specifier: str
    scope: str  # stdlib | external
    members: set[str] = field(default_factory=set)
    files: set[str] = field(default_factory=set)
    declared_version: str | None = None
    declared: bool = False

    def evaluate(self, source: str, target: str) -> dict[str, Any]:
        target = runtime(target)  # JavaScript has the replacements of TypeScript
        proven = DEMONSTRATED.get((source, target), {}).get(self.specifier)
        unproven = sorted(self.members - set(proven or {}))
        if proven is None:
            status = "unresolved"
        else:
            status = "partial" if unproven else "replaced"
        return {
            "name": self.name,
            "specifier": self.specifier,
            "scope": self.scope,
            "members_used": sorted(self.members),
            "files": sorted(self.files),
            "declared": self.declared or self.scope == "stdlib",
            "declared_version": self.declared_version,
            "status": status,
            "replacements": {m: proven[m] for m in sorted(self.members) if proven and m in proven},
            "unproven_members": unproven,
            "candidate": CANDIDATES.get((source, target), {}).get(self.specifier)
            or CANDIDATES.get((source, target), {}).get(self.name),
        }


_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*([^;#]*)")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_declared(language: str, configs: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Parse dependency manifests; returns versions by normalized name and parse problems."""
    declared: dict[str, str] = {}
    problems: list[str] = []

    def requirement(line: str) -> None:
        match = _REQUIREMENT.match(line)
        if match and not line.lstrip().startswith(("-", "#")):
            declared[normalize(match.group(1))] = match.group(2).strip()

    for path, text in sorted(configs.items()):
        name = path.rsplit("/", 1)[-1].lower()
        try:
            if language == "python" and name.startswith("requirements"):
                for line in text.splitlines():
                    requirement(line)
            elif language == "python" and name == "pyproject.toml":
                project = tomllib.loads(text).get("project", {})
                groups = [project.get("dependencies", []), *project.get("optional-dependencies", {}).values()]
                for line in (item for group in groups for item in group):
                    requirement(str(line))
            elif language in ("typescript", "javascript") and name == "package.json":
                data = json.loads(text)
                for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                    declared.update({str(k): str(v) for k, v in (data.get(key) or {}).items()})
        except (ValueError, AttributeError, TypeError) as exc:
            problems.append(f"{path} : {exc}")
    return declared, problems
