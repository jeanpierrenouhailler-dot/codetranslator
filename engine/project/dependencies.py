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
    ("ruby", "python"): {},
    ("perl", "python"): {},
    ("php", "python"): {},
    ("matlab", "python"): {},  # function files of the project only; the MATLAB front end refuses toolboxes and unknown names
    ("r", "python"): {},  # source() of a file of the project only; library() of a base package; the R front end refuses the others  # require_once of a file of the project only; the PHP front end refuses the other functions and extensions  # use of a library outside the subset (pragmas, List::Util, POSIX) is refused by the Perl front end  # require (standard library, gems) is refused by the Ruby front end: only require_relative
    ("python", "java"): {  # the helpers raise Python's exceptions where Math would return NaN
        "math": {"sqrt": "__pySqrt", "floor": "__pyFloor", "ceil": "__pyCeil"},
        "typing": {"List": "List<T>"},  # annotations only: nothing runs
        "__future__": {"annotations": "(sans effet à l'exécution)"},
    },
    ("csharp", "java"): {  # the namespaces of .NET the C# subset knows; any other class is refused by the front end
        "System": {},
        "System.Collections.Generic": {},
        "System.Text": {},
    },
    ("csharp", "python"): {  # the namespaces of .NET the C# subset knows; any other class is refused by the front end
        "System": {"Console": "_n_print (sortie UTF-8 comme .NET)", "Math": "math et fonctions de la traduction (_n_round, _n_log…) qui suivent .NET"},
        "System.Collections.Generic": {"List": "list (contrôles et messages de .NET : _n_get, _n_remove_at…)"},
        "System.Text": {"StringBuilder": "StringBuilder (classe de la traduction, unités UTF-16)"},
    },
    ("java", "kotlin"): {  # the classes of java.util the Java subset knows; any other import is refused by the front end
        "java.util.List": {"List": "MutableList<T> (java.util.List sur la JVM)"},
        "java.util.ArrayList": {"ArrayList": "ArrayList<T> (java.util.ArrayList)"},
        "java.util.Arrays": {"Arrays": "fonctions des tableaux de Kotlin (contentToString, sort, fill, copyOf) ; copyOfRange et asList conservés"},
        "java.util.Collections": {"Collections": "fonctions des listes de Kotlin (sort, reverse) ; Collections.max et min conservés"},
        "java.util.NoSuchElementException": {"NoSuchElementException": "NoSuchElementException (classe Java)"},
        "java.util.ConcurrentModificationException": {"ConcurrentModificationException": "ConcurrentModificationException (classe Java)"},
        "java.util.*": {},
        "java.lang.*": {},
    },
    ("java", "python"): {  # the classes of java.util the Java subset knows; any other import is refused by the front end
        "java.util.List": {"List": "list (List.of : tuple, non modifiable comme en Java)"},
        "java.util.ArrayList": {"ArrayList": "list"},
        "java.util.Arrays": {"Arrays": "fonctions de la traduction (_j_sort, _j_fill, _j_copy_of…) qui suivent Java"},
        "java.util.Collections": {"Collections": "fonctions de la traduction (_j_list_sort, _j_list_max…) qui suivent Java"},
        "java.util.NoSuchElementException": {"NoSuchElementException": "NoSuchElementException (classe de la traduction)"},
        "java.util.ConcurrentModificationException": {"ConcurrentModificationException": "ConcurrentModificationException (classe de la traduction)"},
        "java.util.*": {},
        "java.lang.*": {},
    },
    ("c", "rust"): {  # what the C subset uses of each header; anything else is refused by the C front end
        "<stdio.h>": {"printf": "print!", "puts": "println!", "putchar": "print!"},
        "<stdlib.h>": {"abs": "i32::abs", "labs": "i64::abs", "exit": "std::process::exit", "EXIT_SUCCESS": "0", "EXIT_FAILURE": "1"},
        "<math.h>": {"sqrt": "f64::sqrt", "pow": "f64::powf", "fabs": "f64::abs", "floor": "f64::floor", "ceil": "f64::ceil",
                     "M_PI": "std::f64::consts::PI"},
        "<limits.h>": {"INT_MAX": "i32::MAX", "INT_MIN": "i32::MIN"},
        "<stdbool.h>": {"bool": "bool"},
        "<stdint.h>": {"int32_t": "i32", "int64_t": "i64", "uint8_t": "u8"},
        "<stddef.h>": {"size_t": "usize"},
    },
    ("cpp", "rust"): {  # what the C++ subset uses of each header; anything else is refused by the C++ front end
        "<iostream>": {"std::cout": "print!", "std::cerr": "eprint!", "std::endl": "\\n"},
        "<vector>": {"std::vector": "Vec<T>", "push_back": "Vec::push", "size": "Vec::len", "pop_back": "Vec::pop"},
        "<algorithm>": {"std::sort": "slice::sort", "std::reverse": "slice::reverse", "std::min": "std::cmp::min", "std::max": "std::cmp::max"},
        "<utility>": {"std::swap": "std::mem::swap"},
        "<cmath>": {"sqrt": "f64::sqrt", "pow": "f64::powf", "fabs": "f64::abs", "floor": "f64::floor", "ceil": "f64::ceil"},
        "<cstdio>": {"printf": "print!", "puts": "println!", "putchar": "print!"},
        "<cstdlib>": {"abs": "i32::abs", "exit": "std::process::exit"},
        "<climits>": {"INT_MAX": "i32::MAX", "INT_MIN": "i32::MIN"},
        "<cstdint>": {"int32_t": "i32", "int64_t": "i64", "uint8_t": "u8"},
        "<cstddef>": {"size_t": "usize"},
    },
    ("python", "cpp"): {  # pyrt raises Python's exceptions where <cmath> would return NaN
        "math": {"sqrt": "pyrt::sqrt", "floor": "pyrt::floor", "ceil": "pyrt::ceil"},
        "typing": {"List": "pyrt::list<T>"},  # annotations only: nothing runs
        "__future__": {"annotations": "(sans effet à l'exécution)"},
    },
    ("python", "rust"): {  # pyrt raises Python's exceptions where f64::sqrt would return NaN
        "math": {"sqrt": "pyrt::sqrt", "floor": "pyrt::floor", "ceil": "pyrt::ceil"},
        "typing": {"List": "pyrt::List<T>"},  # annotations only: nothing runs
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


# Headers of the C17 standard library.
C_STANDARD_HEADERS = frozenset({
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h", "inttypes.h", "iso646.h", "limits.h", "locale.h",
    "math.h", "setjmp.h", "signal.h", "stdalign.h", "stdarg.h", "stdatomic.h", "stdbool.h", "stddef.h", "stdint.h", "stdio.h",
    "stdlib.h", "stdnoreturn.h", "string.h", "tgmath.h", "threads.h", "time.h", "uchar.h", "wchar.h", "wctype.h",
})


# Headers of the C++17 standard library (with the C headers it keeps, <cmath> and <math.h> alike).
CPP_STANDARD_HEADERS = C_STANDARD_HEADERS | frozenset({
    "algorithm", "any", "array", "atomic", "bitset", "cassert", "cctype", "cerrno", "cfenv", "cfloat", "charconv", "chrono",
    "cinttypes", "climits", "clocale", "cmath", "codecvt", "complex", "condition_variable", "csetjmp", "csignal", "cstdarg",
    "cstddef", "cstdint", "cstdio", "cstdlib", "cstring", "ctime", "cuchar", "cwchar", "cwctype", "deque", "exception",
    "execution", "filesystem", "forward_list", "fstream", "functional", "future", "initializer_list", "iomanip", "ios",
    "iosfwd", "iostream", "istream", "iterator", "limits", "list", "locale", "map", "memory", "memory_resource", "mutex",
    "new", "numeric", "optional", "ostream", "queue", "random", "ratio", "regex", "scoped_allocator", "set",
    "shared_mutex", "sstream", "stack", "stdexcept", "streambuf", "string", "string_view", "system_error", "thread",
    "tuple", "type_traits", "typeindex", "typeinfo", "unordered_map", "unordered_set", "utility", "valarray", "variant",
    "vector", "bits/stdc++.h",
})


def package_name(language: str, specifier: str) -> str:
    if language == "python":
        return specifier.split(".")[0]
    if language == "csharp":  # a namespace (using), or a class of .NET used by its name: System
        return specifier if ";" not in specifier else "System"
    if language in ("c", "cpp", "java"):
        return specifier
    parts = specifier.split("/")
    return "/".join(parts[:2]) if specifier.startswith("@") else parts[0]


def is_stdlib(language: str, specifier: str) -> bool:
    name = package_name(language, specifier)
    if language == "python":
        return name in sys.stdlib_module_names
    if language == "c":
        return specifier.strip("<>") in C_STANDARD_HEADERS
    if language == "cpp":
        return specifier.strip("<>") in CPP_STANDARD_HEADERS
    if language == "java":
        return specifier.startswith(("java.", "javax."))
    if language == "csharp":
        return name == "System" or name.startswith(("System.", "Microsoft."))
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
