"""Optional local SQLite persistence for sessions, reports, evaluations, and preferences."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from universal_innovation_tool.errors import ErrorCode, ToolError

SCHEMA_VERSION = 1


class LocalStorage:
    """Thread-safe local SQLite store with schema versioning and retention controls."""

    def __init__(self, db_path: Path, *, enabled: bool = True) -> None:
        self.db_path = db_path
        self.enabled = enabled
        if self.enabled:
            self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as exc:
            raise ToolError(
                ErrorCode.STORAGE_ERROR,
                f"SQLite storage error: {exc}",
                details={"db_path": str(self.db_path)},
            ) from exc

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
                """
            )
            row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
            current_v = int(row["v"]) if row and row["v"] is not None else 0
            if current_v < SCHEMA_VERSION:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS research_sessions (
                        session_id TEXT PRIMARY KEY,
                        subject TEXT NOT NULL,
                        domain TEXT NOT NULL,
                        source_count INTEGER NOT NULL,
                        confidence TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS saved_reports (
                        report_id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        format TEXT NOT NULL,
                        file_path TEXT,
                        summary TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS idea_evaluations (
                        eval_id TEXT PRIMARY KEY,
                        idea_name TEXT NOT NULL,
                        weighted_score REAL NOT NULL,
                        provisional INTEGER NOT NULL,
                        payload_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS user_preferences (
                        key TEXT PRIMARY KEY,
                        value_json TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    "INSERT OR REPLACE INTO schema_version (version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, datetime.now(UTC).isoformat()),
                )

    def record_session(
        self,
        session_id: str,
        subject: str,
        domain: str,
        source_count: int,
        confidence: str,
    ) -> None:
        if not self.enabled:
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO research_sessions
                (session_id, subject, domain, source_count, confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    subject,
                    domain,
                    source_count,
                    confidence,
                    datetime.now(UTC).isoformat(),
                ),
            )

    def record_report(
        self,
        report_id: str,
        title: str,
        output_format: str,
        file_path: str | None,
        summary: str,
    ) -> None:
        if not self.enabled:
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO saved_reports
                (report_id, title, format, file_path, summary, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    report_id,
                    title,
                    output_format,
                    file_path,
                    summary[:500],
                    datetime.now(UTC).isoformat(),
                ),
            )

    def record_evaluation(
        self,
        eval_id: str,
        idea_name: str,
        weighted_score: float,
        provisional: bool,
        payload: dict[str, Any],
    ) -> None:
        if not self.enabled:
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO idea_evaluations
                (eval_id, idea_name, weighted_score, provisional, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    idea_name,
                    weighted_score,
                    1 if provisional else 0,
                    json.dumps(payload),
                    datetime.now(UTC).isoformat(),
                ),
            )

    def set_preference(self, key: str, value: Any) -> None:
        if not self.enabled:
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO user_preferences (key, value_json, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, json.dumps(value), datetime.now(UTC).isoformat()),
            )

    def get_preference(self, key: str, default: Any = None) -> Any:
        if not self.enabled:
            return default
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM user_preferences WHERE key = ?", (key,)
            ).fetchone()
            if row is None:
                return default
            return json.loads(str(row["value_json"]))

    def list_recent_sessions(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM research_sessions ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def list_saved_reports(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM saved_reports ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def list_recent_evaluations(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT eval_id, idea_name, weighted_score, provisional, created_at
                FROM idea_evaluations ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def prune_old_records(self, retention_days: int = 30) -> int:
        """Delete sessions, reports, and evaluations older than retention_days."""
        if not self.enabled:
            return 0
        cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
        deleted = 0
        with self._connect() as conn:
            for table in ("research_sessions", "saved_reports", "idea_evaluations"):
                cur = conn.execute(f"DELETE FROM {table} WHERE created_at < ?", (cutoff,))
                deleted += cur.rowcount
        return deleted
