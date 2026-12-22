"""The C++ program that runs a plan: C++ calls a function only through code compiled for it.

The validator writes it for each plan (calls or tests) from the translated headers; cxx.py
compiles it in the sandbox, then runs it. The arguments stay in plan.json, read at run time.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from languages.cpp.naming import namespace
from languages.cpp.runtime import BLOCKS, block

_DEFINITION = re.compile(r"^    inline \S.*? (?P<name>\w+)\((?P<params>.*)\) \{$", re.MULTILINE)


def _functions(folder: Path, module: str) -> dict[str, str] | None:
    """Functions defined by a translated header -> their parameters; None when the header is missing."""
    path = (folder / module).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        return None
    return {m["name"]: m["params"] for m in _DEFINITION.finditer(path.read_text(encoding="utf-8", errors="replace"))}


def _string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def driver(mode: str, plan: dict[str, Any], folder: Path) -> str:
    runtime = "\n\n".join(block(name) for name in BLOCKS)
    modules = [c["module"] for c in plan.get("cases", [])] if mode == "calls" else [m["module"] for m in plan.get("modules", [])]
    found = {m: _functions(folder, m) for m in dict.fromkeys(modules)}
    includes = [f'#include "{m}"' for m, functions in found.items() if functions is not None]
    body: list[str] = []
    if mode == "calls":
        body.append('    const auto& cases = plan.get("cases")->items;')
        for number, case in enumerate(plan.get("cases", [])):
            functions = found[case["module"]]
            item = f"cases[{number}]"
            if functions is None or case["function"] not in functions:
                what = "Module introuvable" if functions is None else f"Fonction {case['function']} absente de {case['module']}"
                body += [
                    f'    out.emit("{{\\"id\\":" + harness::quote({item}.get("id")->text) + ",\\"state\\":\\"start\\"}}");',
                    f'    harness::unavailable(out, {item}.get("id")->text, {_string(what)});',
                ]
                continue
            function = f"::{namespace(case['module'])}::{case['function']}"
            body.append(
                f"    harness::call<{len(case['args'])}>(out, {item}, [](auto&... a) -> decltype({function}(a...)) {{ return {function}(a...); }});"
            )
    else:
        for entry in plan.get("modules", []):
            functions = found[entry["module"]]
            if functions is None:
                body.append(f'    harness::unavailable(out, {_string(entry["key"])}, "Module introuvable");')
                continue
            for name in sorted(functions):
                if not name.lower().startswith("test"):
                    continue
                key = _string(f"{entry['key']}::{name}")
                if functions[name].strip():
                    body.append(f'    harness::unsupported(out, {key}, "Test avec paramètres non pris en charge.");')
                else:
                    body.append(f"    harness::test(out, {key}, [] {{ ::{namespace(entry['module'])}::{name}(); }});")
    return "\n".join([
        "// Généré par le validateur pour ce plan. Ne pas modifier.",
        runtime, "", '#include "/opt/ct/harness.hpp"', "", *includes, "",
        "int main() {", "    harness::Output out;", "    harness::Value plan = harness::plan();", *body, "    out.end();", "    return 0;", "}",
    ]) + "\n"
