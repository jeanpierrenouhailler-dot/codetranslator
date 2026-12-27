"""Generate target configuration, launchers and test runners."""

from __future__ import annotations

import json
import posixpath
import re
from typing import Any

from engine.validation.semantics import executable
from languages.typescript.generator import ENTRY_FUNCTION_NAME

from .graph import _ancestors, is_test_file
from .model import ProjectModel


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"


def _relative(importer: str, imported: str) -> str:
    path = posixpath.relpath(imported, posixpath.dirname(importer) or ".")
    return path if path.startswith(".") else f"./{path}"


def _test_functions(model: ProjectModel, path: str) -> list[str]:
    linked = model.linked[path].module
    return [f.name for f in linked.functions if f.name.lower().startswith("test") and not f.parameters]


def scaffold(model: ProjectModel, ready: set[str], taken: set[str], name: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Build generated files from the modules in `ready`; returns files and launch scripts."""
    if model.target_language == "java" and model.source_language == "csharp":
        return _java_from_csharp(model, ready, set(taken))
    if model.target_language == "java":
        return _java(model, ready, set(taken))
    if model.target_language == "cpp":
        return _cpp(model, ready, set(taken))
    if model.target_language == "rust":
        return _rust(model, ready, set(taken), name)
    if model.target_language == "kotlin":
        return _kotlin(model, ready, set(taken))
    if model.target_language in ("typescript", "javascript"):
        return _typescript(model, ready, set(taken), _slug(name), model.target_language == "javascript")
    return _python(model, ready, set(taken), _slug(name))


def _launch_record(script: dict[str, Any], target: str | None, note: str = "") -> dict[str, Any]:
    return {
        "name": script["name"], "origin": script["origin"], "source_command": script["command"],
        "target_command": target, "status": "adapted" if target else "manual",
        "note": note or ("" if target else "À adapter manuellement."),
    }


def _typescript(
    model: ProjectModel, ready: set[str], taken: set[str], name: str, javascript: bool = False
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """TypeScript, or JavaScript: the same files without type syntax, type-checked through JSDoc."""
    files: dict[str, str] = {}
    extension = ".js" if javascript else ".ts"
    scripts: dict[str, str] = {"typecheck": "tsc --noEmit"} if javascript else {"typecheck": "tsc --noEmit", "build": "tsc"}
    launches: list[dict[str, Any]] = []

    def launcher(label: str, module: str, function: str) -> str:
        path = model.layout.unique(f"launch/{_slug(label)}{extension}", taken | set(files))
        files[path] = (
            f"// Lanceur généré : équivalent de l'exécution directe de {module}.\n"
            f'import {{ {function} }} from "{_relative(path, model.layout.paths[module])}";\n\n{function}();\n'
        )
        return f"node {path}"

    started: list[tuple[str, str]] = []
    runner = "python" if model.source_language == "python" else "node"
    for entry in model.graph.entry_points:
        path = entry["path"]
        if path not in ready:
            launches.append(_launch_record({"name": path, "origin": path, "command": f"{runner} {path}"}, None, "Point d'entrée non traduit."))
            continue
        module = model.linked[path].module
        if module.entry_statements:
            command = launcher(path.removesuffix(".py"), path, ENTRY_FUNCTION_NAME)
        elif executable(module.statements):
            command = f"node {model.layout.paths[path]}"
        else:
            continue  # reached through a declared script, handled below
        started.append((path, command))
        launches.append(_launch_record({"name": path, "origin": path, "command": f"{runner} {path}"}, command))
    for script in model.launch_scripts:
        module_path, function = script["module"], script["function"]
        target = None
        if model.source_language == "javascript" and module_path in ready:
            target = _node_command(model, script, ready)
            if target:
                started.append((script["name"], target))
        elif module_path in ready and function:
            fn = next((f for f in model.linked[module_path].module.functions if f.name == function), None)
            if fn and fn.exported and all(p.default_value for p in fn.parameters):
                target = launcher(script["name"], module_path, function)
                started.append((script["name"], target))
        launches.append(_launch_record(script, target))
    for index, (label, command) in enumerate(started):
        scripts["start" if index == 0 else f"start:{_slug(re.sub(r'[.](py|m?js)$', '', label))}"] = command

    tests = [p for p in model.modules if p in ready and is_test_file(p) and _test_functions(model, p)]
    if tests:
        path = model.layout.unique(f"run_tests{extension}", taken | set(files))
        lines = ["// Exécute les fonctions de test traduites ; une exception signale un échec."]
        calls: list[str] = []
        for number, test in enumerate(tests):
            lines.append(f'import * as t{number} from "{_relative(path, model.layout.paths[test])}";')
            calls += [f'  ["{test}::{fn}", t{number}.{fn}],' for fn in _test_functions(model, test)]
        lines += [
            "", *(["/** @type {Array<[string, () => unknown]>} */", "const tests = ["] if javascript else
                  ["const tests: Array<[string, () => unknown]> = ["]), *calls, "];", "",
            "let failures = 0;", "for (const [name, run] of tests) {", "  try {", "    run();", "    console.log(`ok - ${name}`);",
            "  } catch (error) {", "    failures += 1;", "    console.log(`not ok - ${name}: ${String(error)}`);", "  }", "}",
            "if (failures > 0) {", "  throw new Error(`${failures} test(s) en échec`);", "}",
        ]
        files[path] = "\n".join(lines) + "\n"
        scripts["test"] = f"node {path}"

    files["package.json"] = json.dumps(
        {
            "name": name, "version": "0.0.0", "private": True, "type": "module",
            "engines": {"node": ">=22.18"}, "scripts": scripts, "devDependencies": {"typescript": ">=5.8"},
        },
        indent=2,
    ) + "\n"
    if javascript:
        files["tsconfig.json"] = json.dumps(
            {
                "compilerOptions": {
                    "allowJs": True, "checkJs": True, "noEmit": True, "strict": True, "target": "ES2022", "module": "NodeNext",
                    "lib": ["ES2022", "DOM"], "types": [], "moduleDetection": "force", "skipLibCheck": True,
                },
                "include": ["**/*.js"], "exclude": ["node_modules"],
            },
            indent=2,
        ) + "\n"
        return files, launches
    files["tsconfig.json"] = json.dumps(
        {
            "compilerOptions": {
                "target": "ES2022", "module": "NodeNext", "lib": ["ES2022", "DOM"], "types": [], "strict": True,
                "moduleDetection": "force", "rewriteRelativeImportExtensions": True, "skipLibCheck": True,
                "erasableSyntaxOnly": True,  # Node runs the files as they are: it only removes the types
                "rootDir": ".", "outDir": "dist",
            },
            "include": ["**/*.ts"], "exclude": ["node_modules", "dist"],
        },
        indent=2,
    ) + "\n"
    return files, launches


def _node_command(model: ProjectModel, script: dict[str, Any], ready: set[str]) -> str | None:
    """`node src/main.js` from a package.json becomes `node src/main.ts`; any other command stays manual."""
    command = str(script["command"]).strip()
    if not re.fullmatch(r"node\s+[\w./@-]+\.m?js", command):
        return None
    here = posixpath.dirname(script["origin"])
    path = posixpath.normpath(posixpath.join(here, command.split()[-1]))
    if path not in ready or path not in model.layout.paths:
        return None
    return f"node {posixpath.relpath(model.layout.paths[path], here or '.')}"


def _java_class(path: str) -> str:
    return posixpath.basename(path).removesuffix(".java")


def _java(model: ProjectModel, ready: set[str], taken: set[str]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Launchers are classes with a main method; the README says how to compile and run them."""
    files: dict[str, str] = {}
    launches: list[dict[str, Any]] = []
    classes = {_java_class(p).lower() for p in model.layout.paths.values()}

    def free_class(wanted: str) -> str:
        candidate, n = wanted, 2
        while candidate.lower() in classes or f"{candidate}.java".lower() in {t.lower() for t in taken | set(files)}:
            candidate, n = f"{wanted}{n}", n + 1
        classes.add(candidate.lower())
        return candidate

    started: list[tuple[str, str]] = []
    for entry in model.graph.entry_points:
        path = entry["path"]
        if path not in ready:
            launches.append(_launch_record({"name": path, "origin": path, "command": f"python {path}"}, None, "Point d'entrée non traduit."))
            continue
        module = model.linked[path].module
        if not module.entry_statements and not executable(module.statements):
            continue
        command = f"java -cp out {_java_class(model.layout.paths[path])}"
        started.append((path, command))
        launches.append(_launch_record({"name": path, "origin": path, "command": f"python {path}"}, command))
    for script in model.launch_scripts:
        module_path, function = script["module"], script["function"]
        target = None
        if module_path in ready and function:
            fn = next((f for f in model.linked[module_path].module.functions if f.name == function), None)
            if fn and fn.exported and all(p.default_value for p in fn.parameters):
                name = free_class(f"Launch{''.join(w.capitalize() for w in re.split(r'[^A-Za-z0-9]+', script['name']) if w)}")
                files[f"{name}.java"] = "\n".join([
                    f"// Lanceur généré : équivalent de la commande {script['name']}.",
                    f"public final class {name} {{", f"    private {name}() {{", "    }", "",
                    "    public static void main(String[] args) {",
                    f"        {_java_class(model.layout.paths[module_path])}.{function}();", "    }", "}",
                ]) + "\n"
                target = f"java -cp out {name}"
                started.append((script["name"], target))
        launches.append(_launch_record(script, target))

    tests = [p for p in model.modules if p in ready and is_test_file(p) and _test_functions(model, p)]
    runner = None
    if tests:
        runner = free_class("RunTests")
        calls = [
            f'        failures += run("{test}::{fn}", {_java_class(model.layout.paths[test])}::{fn});'
            for test in tests for fn in _test_functions(model, test)
        ]
        files[f"{runner}.java"] = "\n".join([
            "// Exécute les fonctions de test traduites ; une exception signale un échec.",
            f"public final class {runner} {{", f"    private {runner}() {{", "    }", "",
            "    private static int run(String name, Runnable test) {", "        try {", "            test.run();",
            '            System.out.println("ok - " + name);', "            return 0;",
            "        } catch (RuntimeException | AssertionError error) {",
            '            System.out.println("not ok - " + name + ": " + error);', "            return 1;", "        }", "    }", "",
            "    public static void main(String[] args) {", "        int failures = 0;", *calls,
            "        if (failures > 0) {", "            System.exit(1);", "        }", "    }", "}",
        ]) + "\n"
    lines = [
        "# Projet Java généré par CodeTranslator", "",
        "Java 21 ou plus récent. Toutes les classes sont dans le paquet par défaut : compilez-les ensemble.", "",
        "```bash", "javac -encoding UTF-8 -d out $(find . -name '*.java')", "```", "",
    ]
    if started:
        lines += ["Exécution :", "", "```bash", *(command for _, command in started), "```", ""]
    if runner:
        lines += ["Tests traduits :", "", "```bash", f"java -cp out {runner}", "```", ""]
    files[model.layout.unique("BUILD-java.md", taken | set(files))] = "\n".join(lines)
    return files, launches


def _java_main_class(model: ProjectModel, path: str) -> str | None:
    """Qualified name of the class of a Java file whose main(String[]) a program starts."""
    module = model.linked[path].module if path in model.linked else None
    if module is None:
        return None
    if any(f.name == "main" for f in module.functions):
        return module.name
    package = module.name.rpartition(".")[0]
    for cls in module.classes:
        if any(m.name == "main" and m.is_static for m in cls.methods):
            return f"{package}.{cls.name}" if package else cls.name
    return None


def _java_from_csharp(model: ProjectModel, ready: set[str], taken: set[str]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Java files in the folders of their packages, with the runtime class dotnet/DotNet.java (the behaviours of .NET
    the translation keeps); BUILD-java.md says how to compile and run each program."""
    from languages.java.dotnet import RUNTIME_PATH, runtime_source

    files: dict[str, str] = {RUNTIME_PATH: runtime_source()}
    launches: list[dict[str, Any]] = []
    programs: list[str] = []
    for entry in model.graph.entry_points:
        path = entry["path"]
        main = model.linked[path].module.name if path in ready and path in model.linked else None
        command = f"dotnet run ({path})"
        if main is None or path not in model.layout.paths:
            launches.append(_launch_record({"name": path, "origin": path, "command": command}, None, "Programme non traduit."))
            continue
        target = f"java -cp out {main}"
        programs.append(target)
        launches.append(_launch_record({"name": path, "origin": path, "command": command}, target))
    lines = [
        "# Projet Java généré par CodeTranslator depuis C#", "",
        "Java 21. Chaque fichier C# est devenu un fichier Java du paquet de son espace de noms ; `dotnet/DotNet.java` "
        "reproduit ce que .NET définit autrement que Java (texte des nombres, formats, analyse des nombres, messages "
        "d'exception). Compilez tous les fichiers ensemble :", "",
        "```bash", "javac -encoding UTF-8 -d out $(find . -name '*.java')", *programs, "```", "",
    ]
    files[model.layout.unique("BUILD-java.md", taken | set(files))] = "\n".join(lines)
    return files, launches


def _kotlin(model: ProjectModel, ready: set[str], taken: set[str]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Kotlin files in the folders of their packages; BUILD-kotlin.md says how to compile and run each program."""
    files: dict[str, str] = {}
    launches: list[dict[str, Any]] = []
    programs: list[str] = []
    sources = " ".join(sorted(model.modules))
    for entry in model.graph.entry_points:
        path = entry["path"]
        main = _java_main_class(model, path) if path in ready else None
        command = f"javac -d out {sources} && java -cp out {main or posixpath.basename(path).removesuffix('.java')}"
        if main is None or path not in model.layout.paths:
            launches.append(_launch_record({"name": path, "origin": path, "command": command}, None, "Programme non traduit."))
            continue
        target = f"kotlin -cp out {main}"
        programs.append(target)
        launches.append(_launch_record({"name": path, "origin": path, "command": command}, target))
    lines = [
        "# Projet Kotlin généré par CodeTranslator", "",
        "Kotlin 2 (kotlinc 2.0 ou plus récent) sur une JVM 21. Chaque fichier Java est devenu un fichier Kotlin du même "
        "paquet : compilez-les ensemble.", "",
        "```bash", "kotlinc -jvm-target 21 -d out $(find . -name '*.kt')", *programs, "```", "",
    ]
    files[model.layout.unique("BUILD-kotlin.md", taken | set(files))] = "\n".join(lines)
    return files, launches


def _cpp(model: ProjectModel, ready: set[str], taken: set[str]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """One launcher per program in launch/, each with its main(); BUILD-cpp.md says how to compile them."""
    from languages.cpp.generator import WRAP_FLAG
    from languages.cpp.naming import namespace

    files: dict[str, str] = {}
    launches: list[dict[str, Any]] = []
    used = {t.lower() for t in taken}

    def free(stem: str) -> str:
        candidate, n = f"launch/{stem}.cpp", 2
        while candidate.lower() in used | {f.lower() for f in files}:
            candidate, n = f"launch/{stem}_{n}.cpp", n + 1
        return candidate

    def launcher(path: str, comment: str, includes: list[str], body: str) -> str:
        files[path] = "\n".join([
            f"// {comment}", *(f'#include "{posixpath.relpath(i, "launch")}"' for i in includes), "",
            "int main() {", f"    {body}", "}",
        ]) + "\n"
        return command(path)

    def command(path: str) -> str:
        program = "build/" + posixpath.basename(path).removesuffix(".cpp")
        return f"g++ -std=c++20 -O2 {WRAP_FLAG} -I . -o {program} {path} && ./{program}"

    started: list[str] = []
    for entry in model.graph.entry_points:
        path = entry["path"]
        if path not in ready:
            launches.append(_launch_record({"name": path, "origin": path, "command": f"python {path}"}, None, "Point d'entrée non traduit."))
            continue
        module = model.linked[path].module
        if not module.entry_statements and not executable(module.statements):
            continue
        header = model.layout.paths[path]
        stem = re.sub(r"\W", "_", path.removesuffix(".py").removesuffix("/__main__")) or "main"
        body = (
            f"return pyrt::run_program({namespace(header)}::run_main);" if module.entry_statements
            else "return 0;  // le code de niveau module s'exécute avant main()"
        )
        program = launcher(free(stem), f"Lanceur généré : exécute {path} comme python {path}.", [header], body)
        started.append(program)
        launches.append(_launch_record({"name": path, "origin": path, "command": f"python {path}"}, program))
    for script in model.launch_scripts:
        module_path, function = script["module"], script["function"]
        target: str | None = None
        if module_path in ready and function:
            fn = next((f for f in model.linked[module_path].module.functions if f.name == function), None)
            if fn and fn.exported and all(p.default_value for p in fn.parameters):
                header = model.layout.paths[module_path]
                stem = "launch_" + re.sub(r"\W", "_", script["name"])
                target = launcher(
                    free(stem), f"Lanceur généré : équivalent de la commande {script['name']}.", [header],
                    f"return pyrt::run_program([] {{ {namespace(header)}::{function}(); }});",
                )
                started.append(target)
        launches.append(_launch_record(script, target))

    tests = [p for p in model.modules if p in ready and is_test_file(p) and _test_functions(model, p)]
    runner = None
    if tests:
        runner = free("run_tests")
        calls = [
            f'    failures += run("{test}::{fn}", [] {{ {namespace(model.layout.paths[test])}::{fn}(); }});'
            for test in tests for fn in _test_functions(model, test)
        ]
        files[runner] = "\n".join([
            "// Exécute les fonctions de test traduites ; une exception signale un échec.",
            *(f'#include "{posixpath.relpath(model.layout.paths[t], "launch")}"' for t in tests), "",
            "template <class F>", "int run(const char* name, F test) {", "    try {", "        test();",
            '        std::cout << "ok - " << name << "\\n";', "        return 0;",
            "    } catch (const pyrt::BaseException& error) {",
            '        std::cout << "not ok - " << name << ": " << error.name() << ": " << error.what() << "\\n";',
            "        return 1;", "    }", "}", "",
            "int main() {", "    int failures = 0;", *calls, "    return failures > 0 ? 1 : 0;", "}",
        ]) + "\n"
    lines = [
        "# Projet C++ généré par CodeTranslator", "",
        "C++20 (g++ 11 ou plus récent, ou clang 14). Chaque module Python est un en-tête (.hpp) ; chaque programme a son "
        f"lanceur dans launch/. L'option {WRAP_FLAG} est nécessaire : avec elle, un entier qui dépasse 2^63 reboucle "
        "au lieu d'avoir un comportement indéfini.", "",
        "```bash", "mkdir -p build", "```", "",
    ]
    if started:
        lines += ["Exécution :", "", "```bash", *started, "```", ""]
    if runner:
        lines += ["Tests traduits :", "", "```bash", command(runner), "```", ""]
    files[model.layout.unique("BUILD-cpp.md", taken | set(files))] = "\n".join(lines)
    return files, launches


def _python(model: ProjectModel, ready: set[str], taken: set[str], name: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    files: dict[str, str] = {}
    launches: list[dict[str, Any]] = []
    for path in ready:
        for directory in _ancestors(model.layout.paths[path]):
            if directory and f"{directory}/__init__.py" not in taken:
                files[f"{directory}/__init__.py"] = ""

    suffix, tool = {"ruby": (".rb", "ruby"), "perl": (".pl", "perl"), "php": (".php", "php"), "r": (".R", "Rscript"), "matlab": (".m", "octave-cli"),
                    "java": (".java", "java"), "csharp": (".cs", "dotnet")}.get(model.source_language, (".ts", "node"))
    entries: dict[str, str] = {}
    for entry in model.graph.entry_points:
        path = entry["path"]
        if path in ready:
            entries[path.removesuffix(suffix)] = model.layout.paths[path].removesuffix(".py").replace("/", ".")
    runner = model.layout.unique("run.py", taken | set(files))
    for script in model.launch_scripts:
        module = script["module"]
        key = module.removesuffix(suffix) if module else None
        launches.append(_launch_record(script, f"python {runner} {key}" if key in entries else None))
    declared = {s["module"] for s in model.launch_scripts}
    for entry in model.graph.entry_points:
        path = entry["path"]
        key = path.removesuffix(suffix)
        if path not in declared:
            command = f"{tool} {path}"
            if model.source_language == "java":  # the whole project compiled, then the class of main run
                main = _java_main_class(model, path) or posixpath.basename(path).removesuffix(".java")
                command = f"javac -d out {' '.join(sorted(model.modules))} && java -cp out {main}"
            if model.source_language == "csharp":  # the project compiled by the SDK, as C# -> Java says it
                command = f"dotnet run ({path})"
            record = {"name": path, "origin": path, "command": command}
            launches.append(_launch_record(record, f"python {runner} {key}" if key in entries else None))
    if entries:
        files[runner] = (
            '"""Lanceur généré : exécute un point d\'entrée du projet migré depuis sa racine."""\n\n'
            "import runpy\nimport sys\nfrom pathlib import Path\n\n"
            f"ENTRY_POINTS = {json.dumps(entries, indent=4, ensure_ascii=False)}\n\n"
            'if __name__ == "__main__":\n'
            "    sys.path.insert(0, str(Path(__file__).resolve().parent))\n"
            "    name = sys.argv[1] if len(sys.argv) > 1 else next(iter(ENTRY_POINTS))\n"
            "    if name not in ENTRY_POINTS:\n"
            '        raise SystemExit("Points d\'entrée : " + ", ".join(ENTRY_POINTS))\n'
            "    sys.argv[1:2] = []  # the program sees its own arguments, not the name of its entry point\n"
            '    runpy.run_module(ENTRY_POINTS[name], run_name="__main__")\n'
        )

    tests = [p for p in model.modules if p in ready and is_test_file(p) and _test_functions(model, p)]
    if tests:
        runner_path = model.layout.unique("run_tests.py", taken | set(files))
        cases = [
            f'    ("{model.layout.paths[t].removesuffix(".py").replace("/", ".")}", "{_python_test_name(model, t, fn)}"),'
            for t in tests for fn in _test_functions(model, t)
        ]
        java = model.source_language in ("java", "csharp")  # a test is a static method of the class: Class.testX
        files[runner_path] = "\n".join([
            '"""Exécute les fonctions de test traduites ; une exception signale un échec."""', "",
            "import importlib", "import sys", "from pathlib import Path", "",
            "TESTS = [", *cases, "]", "", 'if __name__ == "__main__":',
            "    sys.path.insert(0, str(Path(__file__).resolve().parent))", "    failures = 0", "    for module, name in TESTS:",
            "        try:", *(["            owner, _, method = name.partition(\".\")",
                                 "            getattr(getattr(importlib.import_module(module), owner), method)()"] if java else
                                ["            getattr(importlib.import_module(module), name)()"]),
            '            print(f"ok - {module}::{name}")', "        except Exception as error:", "            failures += 1",
            '            print(f"not ok - {module}::{name}: {error}")', "    sys.exit(1 if failures else 0)",
        ]) + "\n"
    files["pyproject.toml"] = (
        f'[project]\nname = "{name}"\nversion = "0.0.0"\nrequires-python = ">=3.11"\n'
        "# Aucune dépendance ajoutée : voir _codetranslator/dependencies.md\ndependencies = []\n"
    )
    return files, launches


def _python_test_name(model: ProjectModel, path: str, name: str) -> str:
    """The name run_tests.py calls: from Java or C#, the static method of the primary class (Class.testX)."""
    if model.source_language not in ("java", "csharp"):
        return name
    from languages.python.from_java import python_member_name, python_name

    return f"{python_name(model.linked[path].module.name.rsplit('.', 1)[-1])}.{python_member_name(name)}"


def _rust(model: ProjectModel, ready: set[str], taken: set[str], name: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """A Cargo project: one library (src/lib.rs and a module per C, C++ or Python file) and one program per main() in src/bin/
    (from Python: per module with a __main__ block). From Python, src/pyrt.rs reproduces Python's semantics for every module."""
    from languages.rust.generator import bin_wrapper, lib_root, module_path
    from languages.rust.naming import _segment
    from languages.rust.pyrt import runtime

    python = model.source_language == "python"
    origin = "Python" if python else "C++" if model.source_language == "cpp" else "C"

    crate = _segment(_slug(name).replace("-", "_"))
    files: dict[str, str] = {}
    launches: list[dict[str, Any]] = []
    modules = [model.layout.paths[p] for p in model.modules if p in ready and p in model.layout.paths]
    if python:
        files["src/pyrt.rs"] = runtime()
        modules.append("src/pyrt.rs")
    files["src/lib.rs"] = lib_root(modules, origin)
    programs: list[tuple[str, str]] = []
    used = {t.lower() for t in taken}
    for entry in model.graph.entry_points:
        path = entry["path"]
        if python:
            command = f"python3 {path}"
        elif model.source_language == "cpp":
            command = f"g++ -std=c++17 {' '.join(p for p in model.modules)} -o programme && ./programme"
        else:
            command = f"gcc -std=c17 {' '.join(p for p in model.modules)} -lm -o programme && ./programme"
        if path not in ready or path not in model.layout.paths:
            launches.append(_launch_record({"name": path, "origin": path, "command": command}, None, "Programme non traduit."))
            continue
        named = posixpath.dirname(path) if path.endswith("/__main__.py") else path  # python -m pkg: the program of the package
        stem = re.sub(r"\W", "_", posixpath.splitext(posixpath.basename(named))[0]) or "programme"  # a program keeps the name of its file
        program, n = stem, 2
        while f"src/bin/{program}.rs" in used | set(files) or program in {p for p, _ in programs}:
            program, n = f"{stem}_{n}", n + 1
        if python:  # the __main__ block of the module, with Python's report of an uncaught exception
            target = module_path(model.layout.paths[path])
            files[f"src/bin/{program}.rs"] = f"fn main() {{\n    {crate}::pyrt::run_program({crate}::{target}::run_main);\n}}\n"
        else:
            files[f"src/bin/{program}.rs"] = bin_wrapper(crate, model.layout.paths[path])
        programs.append((program, path))
        launches.append(_launch_record({"name": path, "origin": path, "command": command}, f"cargo run --release --bin {program}"))
    cargo = [
        "[package]", f'name = "{crate}"', 'version = "0.1.0"', 'edition = "2021"', "autobins = false", "",
        "[lib]", f'name = "{crate}"', 'path = "src/lib.rs"', "",
    ]
    for program, path in programs:
        cargo += ["[[bin]]", f'name = "{program}"', f'path = "src/bin/{program}.rs"', ""]
    cargo += [
        "# Un dépassement de capacité d'un entier signé arrête le programme, aussi en mode release :",
        "# Python agrandirait l'entier ; le programme s'arrête au lieu de donner un résultat faux." if python
        else f"# en {origin}, ce serait un comportement indéfini.",
        "[profile.release]", "overflow-checks = true", "",
    ]
    files[model.layout.unique("Cargo.toml", taken | set(files))] = "\n".join(cargo)
    lines = [
        "# Projet Rust généré par CodeTranslator", "",
        f"Rust 2021 (rustc {'1.77' if python else '1.73'} ou plus récent). Chaque fichier {origin} est un module de la bibliothèque (src/) ; "
        + ("src/pyrt.rs reproduit la sémantique de Python (exceptions, listes partagées, division, texte des valeurs) ; "
           "chaque module qui a un bloc if __name__ == \"__main__\" est un programme de src/bin/." if python
           else "chaque fichier qui définit main() est un programme de src/bin/."), "",
        "```bash", "cargo build --release", *(f"cargo run --release --bin {p}" for p, _ in programs), "```", "",
    ]
    files[model.layout.unique("BUILD-rust.md", taken | set(files))] = "\n".join(lines)
    return files, launches
