"""Phase 5: C -> Rust. Every implicit rule of C becomes explicit; rustc checks the result, the sandbox compares both."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.conformance.native_driver import c_driver, describe, rust_driver
from engine.core import TranslationEngine
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.c.frontend import parse_c_project, parse_c_to_ir
from languages.registry import create_default_registry
from languages.rust.generator import RustGenerator
from sandbox import select_runner

SAMPLE = '''\
#include <stdio.h>
#include <math.h>

#define N 5

int counter = 0;

/* Somme des éléments. */
long sum(const int values[], int n) {
    long total = 0;
    for (int i = 0; i < n; i++) {
        total += values[i];
    }
    return total;
}

void fill(int values[], int n, int step) {
    for (int i = 0; i < n; i++) {
        values[i] = i * step;
    }
    counter++;
}

unsigned int hash(unsigned int x) {
    return x * 2654435761u + 1u;
}

int classify(int x) {
    switch (x) {
    case 0:
        return 0;
    case 1:
    case 2:
        x *= 10;
        break;
    default:
        x = -1;
    }
    return x > 5 ? x : -x;
}

int main(void) {
    int data[N];
    fill(data, N, 3);
    char c = 'a';
    c++;
    unsigned int u = 0;
    u--;
    int i = 10;
    do {
        i -= 3;
        if (i == 4) continue;
        printf("i=%d\\n", i);
    } while (i > 0);
    printf("somme=%ld moyenne=%.2f c=%c u=%u\\n", sum(data, N), (double) sum(data, N) / N, c, u);
    printf("[%5d|%-4d|%05.1f|%x] %u %d\\n", classify(2), classify(7), sqrt(2.0), 255, hash(3), counter);
    return 0;
}
'''
GCC, RUSTC = shutil.which("gcc"), shutil.which("rustc")


def translate(code: str, path: str = "sample.c"):
    engine = TranslationEngine(create_default_registry())
    return engine.preview_translation(TranslationRequest("c", "rust", path, code))


def rust(code: str) -> str:
    result = parse_c_to_ir("m.c", code)
    assert result.ir_module is not None, [d.message for d in result.diagnostics]
    return RustGenerator().generate(result.ir_module)[0]


def codes(code: str) -> set[str]:
    return {d.code for d in parse_c_to_ir("m.c", code).diagnostics}


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_and_rustc_accepts_it(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        self.assertIn("pub fn sum(values: &[i32], n: i32) -> i64 {", code)
        self.assertIn("pub fn fill(values: &mut [i32], n: i32, step: i32) {", code)
        self.assertIn("x.wrapping_mul(2654435761).wrapping_add(1)", code)
        self.assertIn("static counter: std::cell::Cell<i32>", code)
        self.assertIn("fill(&mut data, N, 3);", code)
        if result.validation and result.validation["status"] != "skipped":
            self.assertEqual(result.validation["status"], "passed", result.validation["message"])

    @unittest.skipUnless(GCC and RUSTC, "gcc ou rustc absent")
    def test_gcc_and_rustc_programs_print_the_same_thing(self) -> None:
        code = translate(SAMPLE).translated_code or ""
        assert GCC is not None and RUSTC is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "s.c").write_text(SAMPLE, encoding="utf-8")
            (root / "s.rs").write_text(code, encoding="utf-8")
            subprocess.run([GCC, "-std=gnu17", "-o", str(root / "c"), str(root / "s.c"), "-lm"], check=True, capture_output=True)
            subprocess.run([RUSTC, "--edition", "2021", "-o", str(root / "r"), str(root / "s.rs")], check=True, capture_output=True)
            expected = subprocess.run([str(root / "c")], capture_output=True, text=True, check=True).stdout
            observed = subprocess.run([str(root / "r")], capture_output=True, text=True, check=True).stdout
        self.assertEqual(observed, expected)
        self.assertIn("somme=30 moyenne=6.00 c=b u=4294967295", observed)

    def test_implicit_conversions_become_explicit(self) -> None:
        code = rust("double f(int a, char c, float x) { return a / 2 + c * x; }")
        # int / int stays an integer division; char * float is computed in float, then the sum is converted to double
        self.assertIn("((a / 2) as f32 + (c as f32) * x) as f64", code)
        code = rust("int f(double x) { int t = x; return t; }")
        self.assertIn("let t: i32 = x as i32;", code)
        code = rust("int f(int a) { if (a) return 1; return !a; }")
        self.assertIn("if a != 0 {", code)
        self.assertIn("!(a != 0) as i32", code)

    def test_loops_keep_their_meaning(self) -> None:
        code = rust("int f(int n) { int t = 0; for (int i = n; i >= 0; i--) t += i; return t; }")
        self.assertIn("for i in (0..=n).rev() {", code)
        code = rust("int f(int n) { int t = 0; for (int i = 0; i < n; i += 2) { if (i == 4) continue; t += i; } return t; }")
        self.assertIn("i += 2;\n                continue;", code)
        code = rust("int f(int n) { int i = 0; do { i++; if (i == 2) continue; } while (i < n); return i; }")
        self.assertIn("'l1: {", code)
        self.assertIn("break 'l1;", code)

    def test_what_rust_cannot_express_is_refused(self) -> None:
        self.assertIn("POINTER_UNSUPPORTED", codes("int f(int *p) { return *p; }"))
        self.assertIn("STRUCT_UNSUPPORTED", codes("struct p { int x; };\nint f(int a) { return a; }"))
        self.assertIn("STRING_UNSUPPORTED", codes('int f(int a) { char t[] = "ab"; return t[0] + a; }'))
        self.assertIn("MISSING_RETURN", codes("int f(int a) { if (a) return 1; }"))
        self.assertIn("SWITCH_FALLTHROUGH", codes("int f(int a) { int r = 0; switch (a) { case 1: r = 1; case 2: r = 2; break; } return r; }"))
        self.assertIn("VLA_UNSUPPORTED", codes("int f(int n) { int t[n]; t[0] = 1; return t[0]; }"))
        self.assertIn("EVALUATION_ORDER", codes('#include <stdio.h>\nint g(int x) { printf("%d", x); return x; }\nint f(int a) { return g(a) - g(1); }'))

    def test_rust_keywords_are_escaped_and_reserved_names_refused(self) -> None:
        self.assertIn("pub fn r#match(r#loop: i32) -> i32 {", rust("int match(int loop) { return loop + 1; }"))
        result = parse_c_to_ir("m.c", "int self(int a) { return a; }")
        assert result.ir_module is not None
        _, diagnostics = RustGenerator().generate(result.ir_module)
        self.assertIn("RESERVED_NAME", {d.code for d in diagnostics})

    def test_only_c_to_rust_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("c", "rust")], "unavailable")
        self.assertEqual(matrix[("c", "python")], "unavailable")
        self.assertEqual(matrix[("rust", "c")], "unavailable")
        self.assertEqual(matrix[("typescript", "rust")], "unavailable")  # Python -> Rust exists since 0.19.0


class ProjectTests(unittest.TestCase):
    FILES = {
        "util.h": "#ifndef UTIL_H\n#define UTIL_H\n#define LIMIT 4\nint clamp(int x);\n#endif\n",
        "util.c": '#include "util.h"\n\nint clamp(int x) {\n    return x > LIMIT ? LIMIT : x;\n}\n',
        "main.c": '#include <stdio.h>\n#include "util.h"\n\nint main(void) {\n    printf("%d %d\\n", clamp(9), LIMIT);\n    return 0;\n}\n',
    }

    def test_functions_of_another_file_are_imported(self) -> None:
        results = parse_c_project({p: t for p, t in self.FILES.items() if p.endswith(".c")}, {"util.h": self.FILES["util.h"]})
        module = results["main.c"].ir_module
        assert module is not None
        self.assertEqual([(i.source, [b.name for b in i.bindings]) for i in module.imports], [("util.c", ["clamp"])])
        self.assertEqual([c.name for c in module.constants], ["LIMIT"])

    def test_includes_resolve_to_the_paired_file(self) -> None:
        resolver = ModuleResolver("c", {"util.c", "main.c"}, headers=frozenset({"util.h", "other.h"}))
        self.assertEqual(resolver.resolve("main.c", "util.h").path, "util.c")
        self.assertEqual(resolver.resolve("util.c", "util.h").status, "header")
        self.assertEqual(resolver.resolve("main.c", "other.h").status, "header")
        self.assertEqual(resolver.resolve("main.c", "<stdio.h>").status, "stdlib")
        self.assertEqual(resolver.resolve("main.c", "<gmp.h>").status, "external")

    def test_the_layout_is_a_cargo_library(self) -> None:
        layout = plan_layout(["main.c", "lib.c", "geo/shape.c", "geo.c", "bin/tool.c", "2d.c"], "c", set(), "rust")
        self.assertEqual(layout.paths, {
            "main.c": "src/main_c.rs", "lib.c": "src/lib_c.rs", "geo/shape.c": "src/geo/shape.rs", "geo.c": "src/geo_c.rs",
            "bin/tool.c": "src/bin_c/tool.rs", "2d.c": "src/m_2d.rs",
        })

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
        self.assertEqual(statuses["util.h"], ("merged", None))
        self.assertEqual(statuses["util.c"], ("translated", "src/util.rs"))
        self.assertEqual(statuses["main.c"], ("translated", "src/main_c.rs"))
        self.assertEqual(sorted(translation["generated"]), ["BUILD-rust.md", "Cargo.toml", "src/bin/main.rs", "src/lib.rs"])
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["cargo run --release --bin main"])
        if translation["validation"]["status"] != "skipped":
            self.assertEqual(translation["validation"]["status"], "passed", translation["validation"]["message"])
        self.assertEqual(translation["status"], "completed")

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": [{"path": "util.c", "function": "clamp", "args": [2147483647]}]})
            report = service.validation(project_id, {})["report"]
        self.assertEqual(report["verdict"], "no_difference", report["message"])
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])
        self.assertEqual(report["behaviour"]["programs"][0]["source"]["stdout"], "4 4\n")
        self.assertEqual(set(report["environment"]["runtimes"]), {"gcc", "rustc"})


class DriverTests(unittest.TestCase):
    def test_arguments_outside_the_type_make_the_case_unavailable(self) -> None:
        result = parse_c_to_ir("m.c", "unsigned char f(unsigned char c, int values[]) { return c + values[0]; }")
        assert result.ir_module is not None
        function = result.ir_module.functions[0]
        case = {"id": "0", "module": "m.c", "function": "f", "params": [describe(p.type_ref) for p in function.parameters],
                "returns": describe(function.return_type)}
        plan: dict[str, Any] = {"cases": [{**case, "args": [300, [1]]}, {**case, "args": [7, [1, 2]]}], "crate": "demo"}
        driver = c_driver(plan)
        self.assertEqual(plan["cases"][0]["unavailable"]["name"], "TypeError")
        self.assertNotIn("unavailable", plan["cases"][1])
        self.assertIn("unsigned char a0 = 7U;", driver)
        rust_code = rust_driver(plan, {"m.c": "m"})
        self.assertIn("let mut a1: [i32; 2] = [1_i32, 2_i32];", rust_code)
        self.assertIn("demo::m::f(a0, &mut a1)", rust_code)


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_c_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("c->rust")
        self.assertTrue(all(p.endswith((".c", ".h")) for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))
        self.assertEqual(suite._units("c->rust"), [[c.id] for c in cases])


if __name__ == "__main__":
    unittest.main()
