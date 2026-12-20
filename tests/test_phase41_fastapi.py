"""Phase 4.1: the FastAPI reference reads request bodies and only answers to local names."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from fastapi.testclient import TestClient

    from backend.api.app import create_app
except ImportError:  # FastAPI is an optional extra (pip install .[api])
    TestClient = None  # type: ignore[assignment,misc]


@unittest.skipIf(TestClient is None, "FastAPI ou httpx non installé : référence FastAPI non testée")
class FastApiReferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        app = create_app(db_path=root / "db.sqlite", workspace_root=root / "ws")
        self.client = TestClient(app, base_url="http://127.0.0.1")

    def test_post_routes_read_their_json_body(self) -> None:
        # Before Phase 4.1 every POST answered 422: the payload was taken for a query parameter.
        created = self.client.post("/api/v1/projects", json={"name": "a", "root_path": "a"})
        self.assertEqual(created.status_code, 201)
        preview = self.client.post(
            "/api/v1/translation/preview",
            json={"source_language": "python", "target_language": "typescript", "content": "def f(a: int) -> int:\n    return a\n"},
        )
        self.assertEqual((preview.status_code, preview.json()["status"]), (200, "completed"))

    def test_hostile_host_names_are_refused(self) -> None:
        self.assertEqual(self.client.get("/api/v1/health").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code, 400)

    def test_matrix_carries_the_suite_results(self) -> None:
        matrix = self.client.get("/api/v1/languages/compatibility").json()["matrix"]
        pair = next(e for e in matrix if (e["source"], e["target"]) == ("python", "typescript"))
        self.assertEqual(pair["status"], "experimental")
        self.assertIn("constructs", pair["verification"])


if __name__ == "__main__":
    unittest.main()
