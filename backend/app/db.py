"""Database initialization, connection management, and dual-mode SQLite/Supabase queries."""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import settings

SQLITE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS repos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    default_branch TEXT NOT NULL DEFAULT 'main',
    local_path TEXT NOT NULL,
    file_tree TEXT NOT NULL DEFAULT '',
    readme_content TEXT NOT NULL DEFAULT '',
    config_summary TEXT NOT NULL DEFAULT '',
    total_files INTEGER NOT NULL DEFAULT 0,
    total_chunks INTEGER NOT NULL DEFAULT 0,
    total_commits INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ready',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS commits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    sha TEXT NOT NULL,
    author_name TEXT NOT NULL,
    author_email TEXT NOT NULL,
    authored_at TEXT NOT NULL,
    weekday INTEGER NOT NULL,
    hour INTEGER NOT NULL,
    message TEXT NOT NULL,
    files_changed INTEGER NOT NULL DEFAULT 0,
    insertions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    UNIQUE(repo_id, sha)
);

CREATE TABLE IF NOT EXISTS commit_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    commit_id INTEGER NOT NULL REFERENCES commits(id) ON DELETE CASCADE,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    insertions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    author_name TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_commits_repo_id ON commits(repo_id);
CREATE INDEX IF NOT EXISTS idx_commits_repo_time ON commits(repo_id, weekday, hour);
CREATE INDEX IF NOT EXISTS idx_commit_files_repo_path ON commit_files(repo_id, file_path);
CREATE INDEX IF NOT EXISTS idx_commit_files_commit_id ON commit_files(commit_id);
CREATE INDEX IF NOT EXISTS idx_rooms_repo_id ON rooms(repo_id);
CREATE INDEX IF NOT EXISTS idx_messages_room_id ON messages(room_id, id);
"""


def is_postgres(db_path: Path | None = None) -> bool:
    """Return True when Supabase Postgres is active (no explicit SQLite override)."""
    return db_path is None and settings.use_postgres


def _adapt_sql(sql: str) -> str:
    """Convert SQLite '?' positional placeholders to psycopg '%s' placeholders."""
    return sql.replace("?", "%s")


class _PgConnectionAdapter:
    """Lightweight adapter giving psycopg connections a sqlite3-compatible execute API."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
        return self._conn.execute(_adapt_sql(sql), params)

    def executemany(self, sql: str, seq: list[tuple[Any, ...]]) -> None:
        adapted = _adapt_sql(sql)
        with self._conn.cursor() as cur:
            cur.executemany(adapted, seq)


@lru_cache(maxsize=1)
def _get_pg_pool() -> Any:
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    return ConnectionPool(
        conninfo=settings.database_url,
        min_size=1,
        max_size=5,
        kwargs={"row_factory": dict_row, "prepare_threshold": None},
    )


def _connect_sqlite(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or settings.db_path
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[Any]:
    """Yield a transactional SQLite or Postgres connection and commit/rollback cleanly."""
    if is_postgres(db_path):
        pool = _get_pg_pool()
        with pool.connection() as pg_conn:
            try:
                yield _PgConnectionAdapter(pg_conn)
                pg_conn.commit()
            except Exception:
                pg_conn.rollback()
                raise
        return

    conn = _connect_sqlite(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Create directories and initialize tables/extensions in Postgres or SQLite."""
    settings.ensure_directories()
    if is_postgres(db_path):
        schema_path = settings.backend_dir / "supabase_schema.sql"
        schema_sql = schema_path.read_text(encoding="utf-8")
        statements = [stmt.strip() for stmt in schema_sql.split(";") if stmt.strip()]
        with get_connection(db_path) as conn:
            for stmt in statements:
                conn._conn.execute(stmt)
        return

    with get_connection(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(SQLITE_SCHEMA_SQL)


def _normalize_row(row: Any) -> dict[str, Any]:
    """Convert sqlite3.Row or psycopg dict row into a JSON-safe dict with UTC string dates."""
    data = dict(row)
    for key, val in data.items():
        if isinstance(val, datetime):
            utc_dt = val.astimezone(timezone.utc) if val.tzinfo else val
            data[key] = utc_dt.strftime("%Y-%m-%d %H:%M:%S")
    return data


def check_db_health(db_path: Path | None = None) -> dict[str, Any]:
    """Verify database connectivity and return table inventory."""
    with get_connection(db_path) as conn:
        conn.execute("SELECT 1;").fetchone()
        if is_postgres(db_path):
            rows = conn.execute(
                """
                SELECT table_name AS name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name;
                """
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
            ).fetchall()
    return {
        "ok": True,
        "engine": "supabase-postgres" if is_postgres(db_path) else "sqlite",
        "tables": [row["name"] for row in rows],
    }


def list_repos(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return all ingested repositories ordered by most recently updated."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, owner, name, url, default_branch, total_files, total_chunks,
                   total_commits, status, created_at, updated_at
            FROM repos
            ORDER BY updated_at DESC, id DESC;
            """
        ).fetchall()
    return [_normalize_row(row) for row in rows]


def get_repo(repo_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Return a single repository record by ID, or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM repos WHERE id = ?;", (repo_id,)).fetchone()
    return _normalize_row(row) if row is not None else None


def get_repo_by_url(url: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Return a single repository record by canonical GitHub URL, or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM repos WHERE url = ?;", (url,)).fetchone()
    return _normalize_row(row) if row is not None else None


def save_repo_ingestion(
    *,
    owner: str,
    name: str,
    url: str,
    default_branch: str,
    local_path: str,
    file_tree: str,
    readme_content: str,
    config_summary: str,
    total_files: int,
    total_chunks: int,
    commits: list[dict[str, Any]],
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist repository overview, commits, and commit files atomically."""
    unique_commits: list[dict[str, Any]] = []
    seen_shas: set[str] = set()
    for commit in commits:
        sha = commit["sha"]
        if sha not in seen_shas:
            seen_shas.add(sha)
            unique_commits.append(commit)

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO repos (
                owner, name, url, default_branch, local_path,
                file_tree, readme_content, config_summary,
                total_files, total_chunks, total_commits, status, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', CURRENT_TIMESTAMP)
            ON CONFLICT(url) DO UPDATE SET
                owner = excluded.owner,
                name = excluded.name,
                default_branch = excluded.default_branch,
                local_path = excluded.local_path,
                file_tree = excluded.file_tree,
                readme_content = excluded.readme_content,
                config_summary = excluded.config_summary,
                total_files = excluded.total_files,
                total_chunks = excluded.total_chunks,
                total_commits = excluded.total_commits,
                status = 'ready',
                updated_at = CURRENT_TIMESTAMP;
            """,
            (
                owner,
                name,
                url,
                default_branch,
                local_path,
                file_tree,
                readme_content,
                config_summary,
                total_files,
                total_chunks,
                len(unique_commits),
            ),
        )
        repo_row = conn.execute("SELECT * FROM repos WHERE url = ?;", (url,)).fetchone()
        repo_id = int(repo_row["id"])

        conn.execute("DELETE FROM commits WHERE repo_id = ?;", (repo_id,))

        if unique_commits:
            commit_rows = [
                (
                    repo_id,
                    c["sha"],
                    c["author_name"],
                    c["author_email"],
                    c["authored_at"],
                    c["weekday"],
                    c["hour"],
                    c["message"],
                    c["files_changed"],
                    c["insertions"],
                    c["deletions"],
                )
                for c in unique_commits
            ]
            conn.executemany(
                """
                INSERT INTO commits (
                    repo_id, sha, author_name, author_email, authored_at,
                    weekday, hour, message, files_changed, insertions, deletions
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                commit_rows,
            )
            sha_rows = conn.execute(
                "SELECT id, sha FROM commits WHERE repo_id = ?;",
                (repo_id,),
            ).fetchall()
            sha_to_id = {row["sha"]: int(row["id"]) for row in sha_rows}

            file_rows = [
                (sha_to_id[c["sha"]], repo_id, f["file_path"], f["insertions"], f["deletions"])
                for c in unique_commits
                if c["sha"] in sha_to_id
                for f in c["files"]
            ]
            if file_rows:
                conn.executemany(
                    """
                    INSERT INTO commit_files (commit_id, repo_id, file_path, insertions, deletions)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    file_rows,
                )

        final_row = conn.execute("SELECT * FROM repos WHERE id = ?;", (repo_id,)).fetchone()
    return _normalize_row(final_row)


def delete_repo(repo_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Delete a repository record (cascading commits and files) and return the deleted row."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM repos WHERE id = ?;", (repo_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM repos WHERE id = ?;", (repo_id,))
    return _normalize_row(row)


def create_room(repo_id: int, db_path: Path | None = None) -> dict[str, Any]:
    """Create a shareable collaboration room linked to an ingested repository."""
    room_id = secrets.token_hex(4)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO rooms (id, repo_id) VALUES (?, ?);",
            (room_id, repo_id),
        )
        row = conn.execute("SELECT * FROM rooms WHERE id = ?;", (room_id,)).fetchone()
    return _normalize_row(row)


def get_room(room_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Fetch a collaboration room with its repository summary, or None if missing."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                r.id,
                r.repo_id,
                r.created_at,
                repo.owner AS repo_owner,
                repo.name AS repo_name,
                repo.url AS repo_url,
                repo.default_branch AS default_branch
            FROM rooms r
            JOIN repos repo ON repo.id = r.repo_id
            WHERE r.id = ?;
            """,
            (room_id,),
        ).fetchone()
    return _normalize_row(row) if row is not None else None


def list_rooms_for_repo(repo_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    """List collaboration rooms for a repository ordered by most recent."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, repo_id, created_at
            FROM rooms
            WHERE repo_id = ?
            ORDER BY created_at DESC, id DESC;
            """,
            (repo_id,),
        ).fetchall()
    return [_normalize_row(row) for row in rows]


def _deserialize_message(row: Any) -> dict[str, Any]:
    data = _normalize_row(row)
    raw_citations = data.pop("citations_json", "[]")
    try:
        parsed = json.loads(raw_citations) if raw_citations else []
    except json.JSONDecodeError:
        parsed = []
    data["citations"] = parsed if isinstance(parsed, list) else []
    return data


def add_room_message(
    *,
    room_id: str,
    role: str,
    author_name: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist a user or assistant message in a collaboration room."""
    citations_json = json.dumps(citations or [], ensure_ascii=False)
    pg_mode = is_postgres(db_path)
    with get_connection(db_path) as conn:
        insert_sql = """
            INSERT INTO messages (room_id, role, author_name, content, citations_json)
            VALUES (?, ?, ?, ?, ?)
        """
        params = (room_id, role, author_name, content, citations_json)
        if pg_mode:
            inserted = conn.execute(f"{insert_sql} RETURNING id;", params).fetchone()
            msg_id = int(inserted["id"])
        else:
            cur = conn.execute(f"{insert_sql};", params)
            msg_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM messages WHERE id = ?;", (msg_id,)).fetchone()
    return _deserialize_message(row)


def list_room_messages(
    room_id: str,
    limit: int = 100,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return chronological persisted messages for a collaboration room."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages
                WHERE room_id = ?
                ORDER BY id DESC
                LIMIT ?
            ) sub
            ORDER BY id ASC;
            """,
            (room_id, limit),
        ).fetchall()
    return [_deserialize_message(row) for row in rows]
