"""SQLite persistence layer with versioned migrations and parameterized queries."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "initial_schema",
        """
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            root_path TEXT NOT NULL,
            source_language TEXT,
            target_language TEXT,
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS project_files (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            relative_path TEXT NOT NULL,
            detected_language TEXT,
            content_sha256 TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
            UNIQUE (project_id, relative_path)
        );

        CREATE TABLE IF NOT EXISTS translation_jobs (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            source_language TEXT NOT NULL,
            target_language TEXT NOT NULL,
            file_path TEXT,
            status TEXT NOT NULL,
            ai_enabled INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS translation_reports (
            id TEXT PRIMARY KEY,
            job_id TEXT NOT NULL,
            summary TEXT NOT NULL,
            diagnostics_json TEXT NOT NULL DEFAULT '[]',
            syntax_valid INTEGER,
            functional_valid INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (job_id) REFERENCES translation_jobs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS language_configurations (
            language_id TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 1,
            config_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS application_settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteDatabase:
    """Manages local SQLite connection, migrations, and cascading deletes."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: sqlite3.Connection | None = None
        if str(self.db_path) == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
            self._memory_conn.execute("PRAGMA foreign_keys = ON;")
        self.migrate()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self._memory_conn is not None:
            try:
                yield self._memory_conn
                self._memory_conn.commit()
            except Exception:
                self._memory_conn.rollback()
                raise
            return

        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def migrate(self) -> list[int]:
        applied_now: list[int] = []
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
            existing = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for version, name, sql in MIGRATIONS:
                if version in existing:
                    continue
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, utc_now_iso()),
                )
                applied_now.append(version)
            # Ensure default local-first settings exist
            defaults = {
                "theme": "system",
                "ai_enabled": False,
                "ai_provider": "disabled",
                "ai_model": "",
                "ai_endpoint": "",
                "ai_history": True,
                "ai_timeout_seconds": 300,
                "allow_remote_ai": False,
                "locale": "fr",
            }
            for key, value in defaults.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO application_settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    """,
                    (key, json.dumps(value), utc_now_iso()),
                )
        return applied_now

    def create_project(
        self,
        *,
        name: str,
        root_path: str,
        source_language: str | None = None,
        target_language: str | None = None,
        description: str = "",
    ) -> dict[str, Any]:
        project_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    id, name, root_path, source_language, target_language,
                    description, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (project_id, name, root_path, source_language, target_language, description, now, now),
            )
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else {}

    def list_projects(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            files = conn.execute(
                "SELECT * FROM project_files WHERE project_id = ? ORDER BY relative_path ASC",
                (project_id,),
            ).fetchall()
        project = dict(row)
        project["files"] = [dict(f) for f in files]
        return project

    def delete_project(self, project_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        return cur.rowcount > 0

    def record_job(
        self,
        *,
        project_id: str | None,
        source_language: str,
        target_language: str,
        file_path: str | None,
        status: str,
        ai_enabled: bool = False,
        error_message: str | None = None,
    ) -> dict[str, Any]:
        job_id = str(uuid.uuid4())
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO translation_jobs (
                    id, project_id, source_language, target_language,
                    file_path, status, ai_enabled, error_message, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    project_id,
                    source_language,
                    target_language,
                    file_path,
                    status,
                    1 if ai_enabled else 0,
                    error_message,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM translation_jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else {}

    def list_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 200))
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM translation_jobs ORDER BY created_at DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_settings(self) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM application_settings").fetchall()
        return {r["key"]: json.loads(r["value_json"]) for r in rows}

    def update_setting(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO application_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), utc_now_iso()),
            )
