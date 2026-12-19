"""Persistence, restart durability, and path security tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.persistence import SQLiteDatabase
from backend.projects import ProjectService, validate_relative_project_path
from engine.diagnostics.errors import PathSecurityError


class TestPersistenceAndSecurity(unittest.TestCase):
    def test_sqlite_persists_across_reopen_and_cascades_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "ct.sqlite"
            ws_dir = Path(tmp) / "ws"
            ws_dir.mkdir()

            db1 = SQLiteDatabase(db_file)
            svc1 = ProjectService(db1, ws_dir)
            created = svc1.create(
                name="Sample Project",
                root_path="team/sample",
                source_language="python",
                target_language="typescript",
            )
            project_id = created["id"]
            db1.record_job(
                project_id=project_id,
                source_language="python",
                target_language="typescript",
                file_path="main.py",
                status="unavailable",
            )

            # Simulate restart with fresh SQLiteDatabase instance
            db2 = SQLiteDatabase(db_file)
            svc2 = ProjectService(db2, ws_dir)
            loaded = svc2.get(project_id)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded["name"], "Sample Project")
            self.assertEqual(len(db2.list_jobs()), 1)

            # Cascading delete removes associated jobs too
            self.assertTrue(svc2.delete(project_id))
            self.assertIsNone(svc2.get(project_id))
            self.assertEqual(len(db2.list_jobs()), 0)

    def test_rejects_path_traversal_and_absolute_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for malicious in ("../secret", "a/../../etc/passwd", "/etc/passwd", "C:\\Windows", "bad\x00path"):
                with self.assertRaises(PathSecurityError, msg=f"Should reject {malicious!r}"):
                    validate_relative_project_path(tmp, malicious)

            valid = validate_relative_project_path(tmp, "org/project-alpha")
            self.assertTrue(str(valid).startswith(str(Path(tmp).resolve())))


if __name__ == "__main__":
    unittest.main()
