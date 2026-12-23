"""Phase 5: C++ -> Rust. References become borrows, std::vector a Vec, structures with methods a struct and its impl;
what Rust would refuse (aliasing, conflicting borrows) is blocked. rustc checks the result, the sandbox compares both."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.conformance.native_driver import cpp_driver, describe, rust_driver
from engine.core import TranslationEngine
from engine.project.graph import ModuleResolver
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.cpp.source.frontend import parse_cpp_project, parse_cpp_to_ir
from languages.registry import create_default_registry
from languages.rust.generator import RustGenerator
from sandbox import select_runner

SAMPLE = '''\
#include <algorithm>
#include <cmath>
#include <iostream>
#include <vector>
using namespace std;

struct Account {
    int balance;
    int operations = 0;

    Account(int initial) : balance(initial) {}

    bool withdraw(int amount) {
        if (amount > balance) {
            return false;
        }
        balance -= amount;
        operations++;
        return true;
    }

    int total() const { return balance * 100 + operations; }
};

void add_to(int& total, int x) {
    total += x;
}

double mean(const vector<int>& values) {
    if (values.empty()) {
        return 0;
    }
    long sum = 0;
    for (int v : values) {
        sum += v;
    }
    return static_cast<double>(sum) / values.size();
}

void normalize(vector<int>& values, int floor = 0) {
    for (auto& v : values) {
        v = max(v, floor);
    }
    sort(values.begin(), values.end());
}

int main() {
    vector<int> data = {3, -1, 4, 1, 5};
    vector<int> copy = data;
    normalize(data);
    Account account(10);
    for (int v : data) {
        account.withdraw(v);
    }
    int sum = 0;
    add_to(sum, account.total());
    vector<vector<int>> grid(2, vector<int>(3, 1));
    grid[1].push_back(7);
    cout << "data " << data[0] << " " << data.back() << " copie " << copy[1] << endl;
    cout << "compte " << sum << " moyenne " << mean(data) << " racine " << sqrt(2.0) << endl;
    cout << "grille " << grid[1].size() << " " << grid[1][3] << '\\n';
    cerr << "fin" << endl;
    return 0;
}
'''
GXX, RUSTC = shutil.which("g++"), shutil.which("rustc")


def translate(code: str, path: str = "sample.cpp"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest("cpp", "rust", path, code))


def rust(code: str) -> str:
    result = parse_cpp_to_ir("m.cpp", code)
    assert result.ir_module is not None, [d.message for d in result.diagnostics]
    return RustGenerator().generate(result.ir_module)[0]


def codes(code: str) -> set[str]:
    return {d.code for d in parse_cpp_to_ir("m.cpp", code).diagnostics}


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_and_rustc_accepts_it(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        self.assertIn("pub struct Account {", code)
        self.assertIn("pub fn new(initial: i32) -> Account {", code)
        self.assertIn("pub fn withdraw(&mut self, amount: i32) -> bool {", code)
        self.assertIn("pub fn total(&self) -> i32 {", code)
        self.assertIn("pub fn add_to(total: &mut i32, x: i32) {", code)
        self.assertIn("pub fn mean(values: &Vec<i32>) -> f64 {", code)
        self.assertIn("normalize(&mut data, 0);", code)
        self.assertIn("let copy: Vec<i32> = data.clone();", code)
        if result.validation and result.validation["status"] != "skipped":
            self.assertEqual(result.validation["status"], "passed", result.validation["message"])

    @unittest.skipUnless(GXX and RUSTC, "g++ ou rustc absent")
    def test_gxx_and_rustc_programs_print_the_same_thing(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        assert GXX is not None and RUSTC is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "s.cpp").write_text(SAMPLE, encoding="utf-8")
            (root / "s.rs").write_text(code, encoding="utf-8")
            subprocess.run([GXX, "-std=c++17", "-o", str(root / "c"), str(root / "s.cpp")], check=True, capture_output=True)
            subprocess.run([RUSTC, "--edition", "2021", "-o", str(root / "r"), str(root / "s.rs")], check=True, capture_output=True)
            expected = subprocess.run([str(root / "c")], capture_output=True, text=True, check=True)
            observed = subprocess.run([str(root / "r")], capture_output=True, text=True, check=True)
        self.assertEqual((observed.stdout, observed.stderr), (expected.stdout, expected.stderr))
        self.assertIn("moyenne 2.6 racine 1.41421", observed.stdout)

    def test_references_become_borrows(self) -> None:
        code = rust("void order(int& lo, int& hi) { if (lo > hi) { int t = lo; lo = hi; hi = t; } }\n"
                    "int f(int a, int b) { order(a, b); return a; }")
        self.assertIn("pub fn order(lo: &mut i32, hi: &mut i32) {", code)
        self.assertIn("*lo = *hi;", code)
        self.assertIn("order(&mut a, &mut b);", code)

    def test_vectors_and_structures_keep_value_semantics(self) -> None:
        code = rust("#include <vector>\nstruct Bag { std::vector<int> items; };\n"
                    "int f(int a) { Bag b; b.items.push_back(a); Bag c = b; c.items.pop_back(); return b.items.size(); }")
        self.assertIn("#[derive(Clone)]", code)
        self.assertIn("let mut c: Bag = b.clone();", code)
        self.assertIn('c.items.pop().expect("vecteur vide");', code)
        code = rust("#include <vector>\nint f(std::vector<int> v) { int t = 0; for (int x : v) t += x; return t; }")
        self.assertIn("for x in v.iter().copied() {", code)

    def test_what_rust_would_refuse_is_blocked(self) -> None:
        self.assertIn("REFERENCE_ALIASING", codes("void t(int& a, int& b) { a += b; }\nint f(int x) { t(x, x); return x; }"))
        self.assertIn("BORROW_CONFLICT", codes(
            "#include <vector>\nint f(int a) { std::vector<std::vector<int>> g = {{a}, {2}}; g[0].push_back(g[1][0]); return g[0][1]; }"))
        self.assertIn("RANGE_FOR_MODIFIES_CONTAINER", codes(
            "#include <vector>\nint f(int a) { std::vector<int> v = {a}; for (int x : v) v.push_back(x); return 0; }"))
        self.assertIn("NARROWING_CONVERSION", codes("int f(double x) { int a{x}; return a; }"))

    def test_what_the_subset_does_not_cover_is_refused(self) -> None:
        self.assertIn("TEMPLATE_UNSUPPORTED", codes("template <typename T> T id(T x) { return x; }\nint f(int a) { return id(a); }"))
        self.assertIn("INHERITANCE_UNSUPPORTED", codes("struct A { int x; };\nstruct B : A { int y; };\nint f(int a) { return a; }"))
        self.assertIn("OVERLOAD_UNSUPPORTED", codes("int g(int x) { return x; }\ndouble g(double x) { return x; }\nint f(int a) { return g(a); }"))
        self.assertIn("POINTER_UNSUPPORTED", codes("int f(int a) { int* p = &a; return *p; }"))
        self.assertIn("UNDEFINED_SYMBOL", codes("#include <iostream>\nint f(int a) { cout << a; return a; }"))

    def test_cpp_to_rust_is_offered_and_python_to_cpp_still_works(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("cpp", "rust")], "unavailable")
        self.assertNotEqual(matrix[("python", "cpp")], "unavailable")
        self.assertEqual(matrix[("cpp", "python")], "unavailable")
        self.assertEqual(matrix[("rust", "cpp")], "unavailable")


class ProjectTests(unittest.TestCase):
    FILES = {
        "geometry.hpp": "#pragma once\n#include <vector>\n\nstruct Point {\n    int x;\n    int y;\n\n"
                        "    int manhattan() const { return (x < 0 ? -x : x) + (y < 0 ? -y : y); }\n};\n\n"
                        "int perimeter(const std::vector<Point>& points);\n",
        "geometry.cpp": '#include "geometry.hpp"\n\nint perimeter(const std::vector<Point>& points) {\n    int total = 0;\n'
                        "    for (std::size_t i = 0; i + 1 < points.size(); i++) {\n"
                        "        Point step{points[i + 1].x - points[i].x, points[i + 1].y - points[i].y};\n"
                        "        total += step.manhattan();\n    }\n    return total;\n}\n",
        "main.cpp": '#include <iostream>\n#include "geometry.hpp"\n\nint main() {\n'
                    "    std::vector<Point> path = {{0, 0}, {2, 0}, {2, -3}};\n"
                    '    std::cout << "périmètre " << perimeter(path) << std::endl;\n    return 0;\n}\n',
    }

    def test_a_structure_of_a_header_belongs_to_the_paired_file(self) -> None:
        results = parse_cpp_project({p: t for p, t in self.FILES.items() if p.endswith(".cpp")}, {"geometry.hpp": self.FILES["geometry.hpp"]})
        geometry, main = results["geometry.cpp"].ir_module, results["main.cpp"].ir_module
        assert geometry is not None and main is not None
        self.assertEqual([c.name for c in geometry.classes], ["Point"])
        self.assertEqual(main.classes, ())
        self.assertEqual([(i.source, sorted(b.name for b in i.bindings)) for i in main.imports], [("geometry.cpp", ["Point", "perimeter"])])

    def test_includes_resolve_to_the_paired_file(self) -> None:
        resolver = ModuleResolver("cpp", {"geometry.cpp", "main.cpp"}, headers=frozenset({"geometry.hpp"}))
        self.assertEqual(resolver.resolve("main.cpp", "geometry.hpp").path, "geometry.cpp")
        self.assertEqual(resolver.resolve("main.cpp", "<vector>").status, "stdlib")

    def _service(self, root: Path) -> tuple[ProjectService, str]:
        source = root / "input"
        for path, text in self.FILES.items():
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_text(text, encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(source), "name": "demo", "target_language": "rust"})
        return service, project_id

    def test_a_project_becomes_a_cargo_project(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            translation = service.overview(project_id, {})["translation"]
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["geometry.hpp"], ("merged", None))
        self.assertEqual(statuses["geometry.cpp"], ("translated", "src/geometry.rs"))
        self.assertEqual(statuses["main.cpp"], ("translated", "src/main_c.rs"))
        self.assertEqual(sorted(translation["generated"]), ["BUILD-rust.md", "Cargo.toml", "src/bin/main.rs", "src/lib.rs"])
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])
        self.assertEqual(translation["status"], "completed")

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertEqual(report["verdict"], "no_difference", report["message"])
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])
        self.assertEqual(report["behaviour"]["programs"][0]["source"]["stdout"], "périmètre 5\n")
        self.assertEqual(set(report["environment"]["runtimes"]), {"g++", "rustc"})


class DriverTests(unittest.TestCase):
    def test_references_and_vectors_are_passed_and_reported(self) -> None:
        result = parse_cpp_to_ir("m.cpp", "#include <vector>\nvoid bump(int& x, std::vector<int>& v) { x += 1; v.push_back(x); }\n"
                                          "int main() { return 0; }\n")
        assert result.ir_module is not None
        function = result.ir_module.functions[0]
        case = {"id": "0", "module": "m.cpp", "function": "bump", "params": [describe(p.type_ref) for p in function.parameters],
                "returns": describe(function.return_type)}
        plan: dict[str, Any] = {"cases": [{**case, "args": [4, [1, 2]]}, {**case, "args": [2 ** 40, []]}], "crate": "demo"}
        files = cpp_driver(plan, ["m.cpp"])
        self.assertEqual(plan["cases"][1]["unavailable"]["name"], "TypeError")
        self.assertNotIn("unavailable", plan["cases"][0])
        unit = next(text for name, text in files.items() if name.startswith("unit_"))
        self.assertIn('#include "/work/m.cpp"', unit)
        self.assertIn("#undef main", unit)
        rust_code = rust_driver(plan, {"m.cpp": "m"})
        self.assertIn("demo::m::bump(&mut a0, &mut a1)", rust_code)


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_cpp_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("cpp->rust")
        self.assertTrue(all(p.endswith((".cpp", ".h", ".hpp")) for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))
        self.assertEqual(suite._units("cpp->rust"), [[c.id] for c in cases])


if __name__ == "__main__":
    unittest.main()
