"""Measure the engine on generated projects: `python3 scripts/benchmark_engine.py [--json]`.

Each scenario runs in its own process, so its memory peak is its own. The projects are generated
here for measurement only: they are not part of the conformance catalogue.
Stages: import (copy and inventory), analysis (parsing, IR, graph, generation without writing),
translation (generation, files, project type check), and the type check alone.
"""

from __future__ import annotations

import json
import platform
import resource
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FUNCTION = '''
def {name}(a: int, b: int) -> int:
    total: int = 0
    for i in range(a):
        if i % 2 == 0:
            total += i * b
        else:
            total -= {k}
    return total + max(a, b)
'''
BLOCKED = '''
def {name}(values: list[int]) -> list[int]:
    return [v * 2 for v in values]
'''


def python_project(modules: int, functions: int, *, imports: str = "chain", blocked_every: int = 0) -> dict[str, str]:
    files = {}
    for m in range(modules):
        lines = []
        if imports == "chain" and m:
            lines.append(f"from mod{m - 1} import f{m - 1}_0")
        elif imports == "cycle":
            lines.append(f"import mod{(m + 1) % modules}")
        elif imports == "fan" and m == modules - 1:
            lines.extend(f"from mod{i} import f{i}_0" for i in range(modules - 1))
        for f in range(functions):
            template = BLOCKED if blocked_every and m % blocked_every == 0 and f == 0 else FUNCTION
            lines.append(template.format(name=f"f{m}_{f}", k=f))
        if imports == "chain" and m:
            lines.append(f"\ndef uses{m}(a: int) -> int:\n    return f{m - 1}_0(a, 2) + 1\n")
        files[f"mod{m}.py"] = "\n".join(lines) + "\n"
    return files


def typescript_project(modules: int, functions: int) -> dict[str, str]:
    files = {}
    for m in range(modules):
        lines = [f'import {{ f{m - 1}_0 }} from "./mod{m - 1}";'] if m else []
        for f in range(functions):
            lines.append(
                f"export function f{m}_{f}(a: number, b: number): number {{\n  let total = 0;\n"
                f"  for (let i = 0; i < a; i++) {{\n    if (i % 2 === 0) {{\n      total += i * b;\n    }} else {{\n      total -= {f};\n    }}\n  }}\n"
                "  return total + Math.max(a, b);\n}\n"
            )
        files[f"mod{m}.ts"] = "\n".join(lines)
    return files


SCENARIOS = {
    "petit_fichier": ("python", lambda: python_project(1, 3, imports="none")),
    "multi_fichiers": ("python", lambda: python_project(20, 5)),
    "imports_nombreux": ("python", lambda: python_project(51, 2, imports="fan")),
    "dependances_circulaires": ("python", lambda: python_project(10, 3, imports="cycle")),
    "constructions_partielles": ("python", lambda: python_project(30, 4, blocked_every=3)),
    "grand_projet_py_vers_ts": ("python", lambda: python_project(200, 10)),
    "grand_projet_ts_vers_py": ("typescript", lambda: typescript_project(200, 10)),
}


def run_scenario(name: str) -> dict:
    sys.path.insert(0, str(ROOT))
    from engine.project.service import ProjectService
    from languages.typescript import validator

    language, build = SCENARIOS[name]
    files = build()
    checked: dict[str, Any] = {"seconds": 0.0, "isolation": None}
    original = validator.validate_typescript_project

    def timed(files: dict[str, str], language: str = "typescript") -> validator.ProjectCheck:
        start = time.perf_counter()
        result = original(files, language)
        checked["seconds"] += time.perf_counter() - start
        checked["isolation"] = result.isolation
        return result

    validator.validate_typescript_project = timed
    import engine.project.translator as translator

    translator.validate_typescript_project = timed
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "src"
        for path, text in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
        service = ProjectService(Path(tmp) / "ws", [Path(tmp)])
        pid = str(uuid.uuid4())
        timings = {}
        start = time.perf_counter()
        service.import_project(pid, {"kind": "local", "path": str(folder)})
        timings["import_s"] = time.perf_counter() - start
        start = time.perf_counter()
        analysis = service.analyze(pid, {})["analysis"]
        timings["analysis_s"] = time.perf_counter() - start
        start = time.perf_counter()
        outcome = service.translate(pid, {})
        timings["translation_s"] = time.perf_counter() - start
    return {
        "scenario": name, "source": language, "files": len(files), "lines": sum(t.count("\n") for t in files.values()),
        "status": outcome.get("status"), "counts": outcome.get("counts"), "cycles": analysis["summary"]["cycles"],
        **{k: round(v, 3) for k, v in timings.items()},
        "type_check_s": round(checked["seconds"], 3), "type_check_isolation": checked["isolation"],
        "total_s": round(sum(timings.values()), 3),
        "peak_memory_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    }


def main() -> int:
    if len(sys.argv) > 2 and sys.argv[1] == "--scenario":
        print(json.dumps(run_scenario(sys.argv[2])))
        return 0
    results = []
    for name in SCENARIOS:
        done = subprocess.run([sys.executable, __file__, "--scenario", name], capture_output=True, text=True, check=True, cwd=ROOT)
        results.append(json.loads(done.stdout.strip().splitlines()[-1]))
    environment = {"platform": platform.platform(), "machine": platform.machine(), "python": platform.python_version()}
    if "--json" in sys.argv:
        print(json.dumps({"environment": environment, "results": results}, indent=1))
        return 0
    print(f"Environnement : {environment}")
    header = ("scénario", "fichiers", "lignes", "import", "analyse", "traduction", "dont tsc", "total", "mémoire")
    print(" | ".join(header))
    for r in results:
        print(" | ".join(str(x) for x in (
            r["scenario"], r["files"], r["lines"], f"{r['import_s']} s", f"{r['analysis_s']} s", f"{r['translation_s']} s",
            f"{r['type_check_s']} s ({r['type_check_isolation']})" if r["type_check_isolation"] else "sans objet (cible Python : ast)", f"{r['total_s']} s", f"{r['peak_memory_mb']} Mo",
        )) + f" | {r['status']} {r['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
