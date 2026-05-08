"""
db/database.py
==============
SQLite-база данных для хранения проектов и истории запусков.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_SCHEMA_VERSION = 1


class Database:
    def __init__(self, db_path: str):
        self._path = str(db_path)
        self._local = threading.local()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(self._path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return self._local.conn

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn:
            conn.close()
            self._local.conn = None

    def _init_schema(self) -> None:
        conn = self._conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS schema_version (version INTEGER);

            CREATE TABLE IF NOT EXISTS projects (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL,
                path        TEXT NOT NULL UNIQUE,
                description TEXT DEFAULT '',
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL,
                image_count INTEGER DEFAULT 0,
                stage_feature_extraction INTEGER DEFAULT 0,
                stage_matching           INTEGER DEFAULT 0,
                stage_sparse             INTEGER DEFAULT 0,
                stage_dense              INTEGER DEFAULT 0,
                stats       TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS pipeline_runs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                stage       TEXT NOT NULL,
                status      TEXT NOT NULL DEFAULT 'running',
                started_at  TEXT NOT NULL,
                finished_at TEXT,
                duration_sec REAL,
                message     TEXT DEFAULT ''
            );

            -- ИСПРАВЛЕНИЕ: таблица settings отсутствовала, set_setting() падал с ошибкой
            CREATE TABLE IF NOT EXISTS settings (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_pipeline_project ON pipeline_runs(project_id);
        """)
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        if not row:
            conn.execute("INSERT INTO schema_version VALUES (?)", (_SCHEMA_VERSION,))
        conn.commit()

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------

    def save_project(self, project) -> int:
        meta = project.meta
        conn = self._conn()
        now = datetime.now().isoformat()
        existing = conn.execute(
            "SELECT id FROM projects WHERE path = ?", (str(project.dir),)
        ).fetchone()

        if existing:
            conn.execute("""
                UPDATE projects SET
                    name=?, description=?, updated_at=?, image_count=?,
                    stage_feature_extraction=?, stage_matching=?,
                    stage_sparse=?, stage_dense=?, stats=?
                WHERE path=?
            """, (
                meta.name, meta.description, now, meta.image_count,
                int(meta.stage_feature_extraction), int(meta.stage_matching),
                int(meta.stage_sparse), int(meta.stage_dense),
                json.dumps(meta.stats), str(project.dir),
            ))
            conn.commit()
            return existing["id"]
        else:
            cur = conn.execute("""
                INSERT INTO projects
                    (name, path, description, created_at, updated_at, image_count,
                     stage_feature_extraction, stage_matching, stage_sparse, stage_dense, stats)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                meta.name, str(project.dir), meta.description,
                meta.created_at, now, meta.image_count,
                int(meta.stage_feature_extraction), int(meta.stage_matching),
                int(meta.stage_sparse), int(meta.stage_dense),
                json.dumps(meta.stats),
            ))
            conn.commit()
            return cur.lastrowid

    def get_recent_projects(self, limit: int = 10) -> list[dict]:
        rows = self._conn().execute("""
            SELECT id, name, path, description, updated_at, image_count,
                   stage_sparse, stage_dense
            FROM projects ORDER BY updated_at DESC LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def delete_project_by_path(self, path: str) -> None:
        conn = self._conn()
        conn.execute("DELETE FROM projects WHERE path=?", (str(path),))
        conn.commit()

    def get_project_id(self, path: str) -> int | None:
        row = self._conn().execute(
            "SELECT id FROM projects WHERE path=?", (str(path),)
        ).fetchone()
        return row["id"] if row else None

    # ------------------------------------------------------------------
    # Pipeline runs
    # ------------------------------------------------------------------

    def start_run(self, project_id: int, stage: str) -> int:
        conn = self._conn()
        cur = conn.execute("""
            INSERT INTO pipeline_runs (project_id, stage, status, started_at)
            VALUES (?, ?, 'running', ?)
        """, (project_id, stage, datetime.now().isoformat()))
        conn.commit()
        return cur.lastrowid

    def finish_run(self, run_id: int, status: str = "success", message: str = "") -> None:
        conn = self._conn()
        now = datetime.now().isoformat()
        row = conn.execute(
            "SELECT started_at FROM pipeline_runs WHERE id=?", (run_id,)
        ).fetchone()
        duration = None
        if row:
            try:
                duration = (
                    datetime.fromisoformat(now) -
                    datetime.fromisoformat(row["started_at"])
                ).total_seconds()
            except Exception:
                pass
        conn.execute("""
            UPDATE pipeline_runs SET status=?, finished_at=?, duration_sec=?, message=?
            WHERE id=?
        """, (status, now, duration, message, run_id))
        conn.commit()

    def get_runs_for_project(self, project_id: int) -> list[dict]:
        rows = self._conn().execute("""
            SELECT id, stage, status, started_at, finished_at, duration_sec, message
            FROM pipeline_runs WHERE project_id=? ORDER BY started_at DESC
        """, (project_id,)).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def set_setting(self, key: str, value: Any) -> None:
        conn = self._conn()
        conn.execute("""
            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
        """, (key, json.dumps(value), datetime.now().isoformat()))
        conn.commit()

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._conn().execute(
            "SELECT value FROM settings WHERE key=?", (key,)
        ).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except Exception:
            return row["value"]