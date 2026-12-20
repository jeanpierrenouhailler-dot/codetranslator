"""Phase 2: project import, graph, multi-file translation, export and source safety."""

from __future__ import annotations

import hashlib
import io
import stat
import subprocess
import sys
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

from engine.diagnostics.errors import ProjectError
from engine.project.importer import download_github, parse_github_url
from engine.project.service import DEMO_ROOT, ProjectService


def tree_hash(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts
    }


def run(command: list[str], cwd: Path) -> str:
    env = {"PATH": __import__("os").environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "NODE_NO_WARNINGS": "1"}
    proc = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=60, check=False)
    if proc.returncode:
        raise AssertionError(f"{command} : {proc.stdout}{proc.stderr}")
    return proc.stdout


class ProjectCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.service = ProjectService(self.tmp / "workspaces", [self.tmp])

    def write(self, files: dict[str, str | bytes], name: str = "src") -> Path:
        root = self.tmp / name
        for path, content in files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())
        return root

    def load(self, **payload: object) -> tuple[str, dict]:
        project_id = str(uuid.uuid4())
        return project_id, self.service.import_project(project_id, payload)

    def migrate(self, files: dict[str, str | bytes], target: str) -> tuple[str, dict[str, dict]]:
        project_id, _ = self.load(kind="local", path=str(self.write(files)), target_language=target)
        self.service.translate(project_id, {})
        overview = self.service.overview(project_id, {})
        return project_id, {f["path"]: f for f in overview["translation"]["files"]}

    def codes(self, item: dict) -> set[str]:
        return {d["code"] for d in item["diagnostics"]}

    def refuse(self, code: str, **payload: object) -> None:
        with self.assertRaises(ProjectError) as caught:
            self.load(**payload)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual([p for p in self.service.root.iterdir()] if self.service.root.exists() else [], [])

    def archive(self, entries: list[tuple[zipfile.ZipInfo | str, str]]) -> str:
        path = self.tmp / f"{uuid.uuid4()}.zip"
        with zipfile.ZipFile(path, "w") as output:
            for name, content in entries:
                output.writestr(name, content)
        return str(path)


class TestDemoBehaviour(ProjectCase):
    """Run trusted demo projects in both languages and compare their output."""

    def export_demo(self, demo: str) -> Path:
        before = tree_hash(DEMO_ROOT / demo)
        project_id, _ = self.load(kind="demo", demo=demo)
        result = self.service.translate(project_id, {})
        self.assertEqual(result["status"], "completed")
        export = self.service.export(project_id, {})
        self.assertEqual(export["source_integrity"]["origin"], "intact")
        self.assertEqual(tree_hash(DEMO_ROOT / demo), before)
        self.assertTrue((Path(export["path"]) / "_codetranslator/manifest.json").is_file())
        self.assertTrue(zipfile.is_zipfile(export["archive"]))
        return Path(export["path"])

    def test_python_demos_behave_the_same_in_typescript(self) -> None:
        for demo, source, target in (
            ("01-calcul", [sys.executable, "main.py"], ["node", "launch/calcul.ts"]),
            ("03-commerce", [sys.executable, "-m", "app"], ["node", "launch/app-main.ts"]),
        ):
            with self.subTest(demo=demo):
                folder = self.export_demo(demo)
                self.assertEqual(run(source, DEMO_ROOT / demo), run(target, folder))
                self.assertNotIn("not ok", run(["node", "run_tests.ts"], folder))

    def test_typescript_demo_with_cycle_behaves_the_same_in_python(self) -> None:
        folder = self.export_demo("02-utilisateurs")
        source = run(["node", "src/main.ts"], DEMO_ROOT / "02-utilisateurs")
        self.assertIn("Chloé", source)
        self.assertEqual(source, run([sys.executable, "run.py"], folder))
        self.assertNotIn("not ok", run([sys.executable, "run_tests.py"], folder))

    def test_blocked_demos_are_reported_not_approximated(self) -> None:
        for demo, blocked in (
            ("04-dependances", {"circle.py", "client.py", "clock.py"}),
            ("05-incompatibilites", {"src/account.ts", "src/counter.ts", "src/cycle-a.ts", "src/main.ts", "src/schema.ts", "src/text.ts"}),
        ):
            with self.subTest(demo=demo):
                project_id, _ = self.load(kind="demo", demo=demo)
                self.assertEqual(self.service.translate(project_id, {})["status"], "partial")
                files = self.service.overview(project_id, {})["translation"]["files"]
                self.assertEqual({f["path"] for f in files if f["status"] == "blocked"}, blocked)
                self.assertTrue(all(f["target_path"] is None for f in files if f["status"] == "blocked"))


class TestImportSafety(ProjectCase):
    def test_dangerous_archives_are_refused_entirely(self) -> None:
        link = zipfile.ZipInfo("lien.py")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in ("../evil.py", "a/../../evil.py", "/etc/evil.py", "C:/evil.py", "a\\..\\evil.py", link):
            with self.subTest(name=str(name)):
                path = self.archive([("ok.py", "x = 1\n"), (name, "x = 1\n")])
                self.refuse("PATH_SECURITY_ERROR", kind="zip", archive_path=path)

    def test_malformed_and_oversized_archives(self) -> None:
        bad = self.write({"bad.zip": b"PK\x03\x04 pas une archive"}) / "bad.zip"
        self.refuse("ARCHIVE_INVALID", kind="zip", archive_path=str(bad))
        bomb = self.tmp / "bomb.zip"
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as output:
            output.writestr("a.py", "0" * 5_000_000)
        self.refuse("PROJECT_TOO_LARGE", kind="zip", archive_path=str(bomb))

    def test_zip_is_analyzed_and_top_folder_removed(self) -> None:
        path = self.archive([("repo/main.py", "from util import f\n"), ("repo/util.py", "def f() -> int:\n    return 1\n")])
        _, result = self.load(kind="zip", archive_path=path)
        self.assertEqual([f["path"] for f in result["analysis"]["files"]], ["main.py", "util.py"])

    def test_local_paths_outside_roots_and_symlinks(self) -> None:
        self.refuse("PATH_SECURITY_ERROR", kind="local", path="/etc")
        self.refuse("PATH_SECURITY_ERROR", kind="local", path="relatif")
        root = self.write({"main.py": "x: int = 1\n", ".env": "SECRET=1\n", "node_modules/a.py": "x = 1\n", "img.dat": b"\0\1"})
        (root / "secret.py").symlink_to("/etc/passwd")
        project_id, result = self.load(kind="local", path=str(root))
        categories = {f["path"]: f["category"] for f in result["analysis"]["files"]}
        self.assertEqual(categories, {"main.py": "source", ".env": "sensitive", "img.dat": "binary"})
        self.assertEqual(sorted(tree_hash(self.service.root / project_id / "source")), ["main.py"])

    def test_git_imports_the_committed_state(self) -> None:
        root = self.write({"main.py": "x: int = 1\n"})
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(root)]
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run([*git, *args], check=True, capture_output=True)
        (root / "main.py").write_text("x: int = 2\n")
        project_id, result = self.load(kind="git", path=str(root))
        self.assertEqual(len(result["project"]["origin"]["commit"]), 40)
        self.assertIn("= 1", (self.service.root / project_id / "source/main.py").read_text())

    def test_github_requires_confirmation_and_a_github_url(self) -> None:
        for url in ("http://github.com/a/b", "https://github.com.evil.org/a/b", "https://user@github.com/a/b", "file:///etc"):
            with self.subTest(url=url), self.assertRaises(ProjectError):
                parse_github_url(url)
        self.assertEqual(parse_github_url("https://github.com/a/b.git"), ("a", "b", "HEAD"))
        with self.assertRaises(ProjectError) as caught:
            download_github("https://github.com/a/b", self.tmp / "x.zip", confirmed=False)
        self.assertEqual(caught.exception.code, "DOWNLOAD_NOT_CONFIRMED")

        class Opener:
            def open(self, request, timeout):  # type: ignore[no-untyped-def]
                assert request.full_url == "https://codeload.github.com/a/b/zip/main"
                return io.BytesIO(b"abc")

        origin = download_github("https://github.com/a/b", self.tmp / "y.zip", confirmed=True, ref="main", opener=Opener())
        self.assertEqual(origin["downloaded_bytes"], 3)


class TestTranslation(ProjectCase):
    def test_missing_files_symbols_and_encodings(self) -> None:
        _, files = self.migrate({
            "a.py": "from .absent import x\n", "b.py": "from c import nope\n", "c.py": "def f() -> int:\n    return 1\n",
            "latin.py": "# coding: latin-1\nNAME: str = \"é\"\n".encode("latin-1"), "bad.py": b'NAME: str = "\xe9"\n',
        }, "typescript")
        self.assertIn("IMPORT_UNRESOLVED", self.codes(files["a.py"]))
        self.assertIn("SYMBOL_NOT_FOUND", self.codes(files["b.py"]))
        self.assertEqual(files["latin.py"]["status"], "translated")
        self.assertIn("ENCODING_UNSUPPORTED", self.codes(files["bad.py"]))

    def test_module_names_are_adapted_and_collisions_blocked(self) -> None:
        code = "export function f(): number {\n  return 1;\n}\n"
        _, files = self.migrate({"types.ts": code, "my-mod.ts": code, "a-b.ts": code, "a_b.ts": code}, "python")
        self.assertEqual(files["types.ts"]["target_path"], "types_mod.py")
        self.assertEqual(files["my-mod.ts"]["target_path"], "my_mod.py")
        self.assertIn("TARGET_PATH_COLLISION", self.codes(files["a_b.ts"]))

    def test_silent_mistranslations_stay_fixed(self) -> None:
        _, files = self.migrate({
            "neg.py": "def f(a: list[int]) -> int:\n    return a[-1]\n",
            "empty.py": "def f(a: list[int]) -> bool:\n    if a:\n        return True\n    return False\n",
        }, "typescript")
        self.assertIn("NEGATIVE_INDEX", self.codes(files["neg.py"]))
        self.assertIn("TRUTHINESS_MISMATCH", self.codes(files["empty.py"]))

    def test_cancel_keeps_finished_files_and_resume_reuses_them(self) -> None:
        root = self.write({f"m{i}.py": f"def f{i}() -> int:\n    return {i}\n" for i in range(4)})
        project_id, _ = self.load(kind="local", path=str(root))

        def stop(progress: dict) -> None:
            if progress["stage"] == "translation" and progress["done"] == 2:
                self.service.cancel(project_id, {})

        self.assertEqual(self.service.translate(project_id, {}, stop)["state"], "cancelled")
        self.assertIsNone(self.service.overview(project_id, {})["translation"])
        self.assertEqual(self.service.translate(project_id, {"resume": True})["state"], "finished")
        self.assertEqual(self.service.overview(project_id, {})["translation"]["reused"], 2)

    def test_export_never_overwrites(self) -> None:
        project_id, _ = self.migrate({"a.py": "def f() -> int:\n    return 1\n"}, "typescript")
        for destination, code in ((self.tmp / "src", "DESTINATION_EXISTS"), (self.tmp / "src/out", "PATH_SECURITY_ERROR")):
            with self.assertRaises(ProjectError) as caught:
                self.service.export(project_id, {"destination": str(destination)})
            self.assertEqual(caught.exception.code, code)
        first, second = (self.service.export(project_id, {})["path"] for _ in range(2))
        self.assertNotEqual(first, second)
        self.assertIn("+export function f", self.service.diff(project_id, {"path": "a.py"})["diff"])


if __name__ == "__main__":
    unittest.main()
