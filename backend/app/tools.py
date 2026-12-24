"""Plain-Python tool definitions and executors for Chat and Roast modes."""

from __future__ import annotations

from decimal import Decimal
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from app.analytics import (
    WEEKDAY_LABELS,
    build_author_alias_map,
    get_contributor_stats,
    get_cursed_commits,
    get_file_hotspots as query_file_hotspots,
)
from app.db import get_connection
from app.vector_store import search_code_chunks, search_commit_messages


@dataclass
class ToolExecutionResult:
    """Result returned by a tool call, including optional Python-verified citations."""

    content: str
    citations: list[dict[str, Any]] = field(default_factory=list)


def _clamp_int(value: Any, default: int, minimum: int = 1, maximum: int = 20) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(parsed, maximum))


def _build_github_citation_url(
    repo: dict[str, Any],
    file_path: str,
    start_line: int,
    end_line: int,
) -> str:
    base = repo["url"].rstrip("/")
    branch = repo.get("default_branch") or "main"
    clean_path = file_path.lstrip("/")
    return f"{base}/blob/{branch}/{clean_path}#L{start_line}-L{end_line}"


def _json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj == int(obj) else float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _json_str(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=_json_default)


# ---------------------------------------------------------------------------
# Chat tool implementations
# ---------------------------------------------------------------------------


def _tool_get_repo_overview(repo: dict[str, Any], _args: dict[str, Any]) -> ToolExecutionResult:
    overview = {
        "repo": f"{repo['owner']}/{repo['name']}",
        "url": repo["url"],
        "default_branch": repo["default_branch"],
        "total_files": repo["total_files"],
        "total_chunks": repo["total_chunks"],
        "total_commits": repo["total_commits"],
        "file_tree": repo.get("file_tree", "")[:2_500],
        "readme": repo.get("readme_content", "")[:2_000],
        "config_summary": repo.get("config_summary", "")[:1_500],
    }
    return ToolExecutionResult(content=_json_str(overview))


def _extract_str(args: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = args.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return ""


def _tool_search_code(repo: dict[str, Any], args: dict[str, Any]) -> ToolExecutionResult:
    query = _extract_str(args, "query", "path", "file_path", "q", "keyword")
    if not query:
        return ToolExecutionResult(content=_json_str({"error": "query is required"}))

    top_k = _clamp_int(args.get("top_k"), default=4, minimum=1, maximum=5)
    hits = search_code_chunks(int(repo["id"]), query, top_k=top_k)

    citations: list[dict[str, Any]] = []
    formatted_hits: list[dict[str, Any]] = []
    for hit in hits:
        citation = {
            "file_path": hit["file_path"],
            "symbol": hit["symbol"],
            "start_line": hit["start_line"],
            "end_line": hit["end_line"],
            "url": _build_github_citation_url(
                repo, hit["file_path"], hit["start_line"], hit["end_line"]
            ),
        }
        citations.append(citation)
        formatted_hits.append(
            {
                **citation,
                "language": hit["language"],
                "score": hit["score"],
                "code": hit["document"][:900],
            }
        )

    return ToolExecutionResult(
        content=_json_str({"query": query, "results": formatted_hits}),
        citations=citations,
    )


def _tool_search_commits(repo: dict[str, Any], args: dict[str, Any]) -> ToolExecutionResult:
    query = _extract_str(args, "query", "q", "topic")
    if not query:
        return ToolExecutionResult(content=_json_str({"error": "query is required"}))

    top_k = _clamp_int(args.get("top_k"), default=6, minimum=1, maximum=8)
    hits = search_commit_messages(int(repo["id"]), query, top_k=top_k)
    compact = [
        {
            "sha": h["sha"][:7],
            "author_name": h["author_name"],
            "authored_at": h["authored_at"][:16],
            "files_changed": h["files_changed"],
            "insertions": h["insertions"],
            "deletions": h["deletions"],
            "score": h["score"],
            "summary": h["document"][:220],
        }
        for h in hits
    ]
    return ToolExecutionResult(content=_json_str({"query": query, "results": compact}))


def _tool_get_file_hotspots(repo: dict[str, Any], args: dict[str, Any]) -> ToolExecutionResult:
    limit = _clamp_int(args.get("limit"), default=8, minimum=1, maximum=12)
    hotspots = query_file_hotspots(int(repo["id"]), limit=limit)
    return ToolExecutionResult(content=_json_str({"hotspots": hotspots}))


def _tool_get_file_history(repo: dict[str, Any], args: dict[str, Any]) -> ToolExecutionResult:
    file_path = _extract_str(args, "file_path", "path", "file")
    if not file_path:
        return ToolExecutionResult(content=_json_str({"error": "file_path is required"}))

    limit = _clamp_int(args.get("limit"), default=10, minimum=1, maximum=15)
    repo_id = int(repo["id"])

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.sha, c.author_name, c.authored_at, c.message,
                   cf.file_path, cf.insertions, cf.deletions
            FROM commit_files cf
            JOIN commits c ON c.id = cf.commit_id
            WHERE cf.repo_id = ? AND cf.file_path = ?
            ORDER BY c.authored_at DESC
            LIMIT ?;
            """,
            (repo_id, file_path, limit),
        ).fetchall()

        if not rows:
            rows = conn.execute(
                """
                SELECT c.sha, c.author_name, c.authored_at, c.message,
                       cf.file_path, cf.insertions, cf.deletions
                FROM commit_files cf
                JOIN commits c ON c.id = cf.commit_id
                WHERE cf.repo_id = ? AND LOWER(cf.file_path) LIKE LOWER(?)
                ORDER BY c.authored_at DESC
                LIMIT ?;
                """,
                (repo_id, f"%{file_path}%", limit),
            ).fetchall()

    history = [
        {
            "sha": r["sha"][:7],
            "file_path": r["file_path"],
            "author_name": r["author_name"],
            "authored_at": r["authored_at"],
            "insertions": int(r["insertions"]),
            "deletions": int(r["deletions"]),
            "message": (r["message"] or "").splitlines()[0][:180],
        }
        for r in rows
    ]
    return ToolExecutionResult(content=_json_str({"file_path": file_path, "history": history}))


# ---------------------------------------------------------------------------
# Roast tool implementations (work habits only, optional anonymisation)
# ---------------------------------------------------------------------------


def _tool_get_commit_stats(
    repo: dict[str, Any],
    _args: dict[str, Any],
    *,
    anonymise: bool,
) -> ToolExecutionResult:
    repo_id = int(repo["id"])
    with get_connection() as conn:
        totals_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_commits,
                COUNT(DISTINCT author_name) AS unique_contributors,
                COALESCE(SUM(insertions), 0) AS total_insertions,
                COALESCE(SUM(deletions), 0) AS total_deletions,
                SUM(CASE WHEN hour >= 22 OR hour <= 4 THEN 1 ELSE 0 END) AS late_night_commits,
                SUM(CASE WHEN weekday IN (5, 6) THEN 1 ELSE 0 END) AS weekend_commits
            FROM commits
            WHERE repo_id = ?;
            """,
            (repo_id,),
        ).fetchone()
        totals = {k: int(v or 0) for k, v in dict(totals_row).items()}
        peak_hour = conn.execute(
            """
            SELECT hour, COUNT(*) AS cnt
            FROM commits WHERE repo_id = ?
            GROUP BY hour ORDER BY cnt DESC LIMIT 1;
            """,
            (repo_id,),
        ).fetchone()
        peak_day = conn.execute(
            """
            SELECT weekday, COUNT(*) AS cnt
            FROM commits WHERE repo_id = ?
            GROUP BY weekday ORDER BY cnt DESC LIMIT 1;
            """,
            (repo_id,),
        ).fetchone()

    contributors = get_contributor_stats(repo_id, anonymise=anonymise, limit=8)
    payload = {
        "repo": f"{repo['owner']}/{repo['name']}",
        "anonymised": anonymise,
        "summary": totals,
        "peak_hour": (
            {"hour": int(peak_hour["hour"]), "commits": int(peak_hour["cnt"])}
            if peak_hour
            else None
        ),
        "peak_weekday": (
            {
                "weekday": WEEKDAY_LABELS[int(peak_day["weekday"])],
                "commits": int(peak_day["cnt"]),
            }
            if peak_day
            else None
        ),
        "contributors": contributors,
    }
    return ToolExecutionResult(content=_json_str(payload))


def _tool_find_bad_messages(
    repo: dict[str, Any],
    args: dict[str, Any],
    *,
    anonymise: bool,
) -> ToolExecutionResult:
    limit = _clamp_int(args.get("limit"), default=8, minimum=1, maximum=12)
    repo_id = int(repo["id"])
    cursed = get_cursed_commits(repo_id, anonymise=anonymise, limit=30)

    message_focused = [
        c
        for c in cursed
        if any(
            reason in r
            for r in c["reasons"]
            for reason in ("vague", "Minimal", "Chaotic", "ALL-CAPS", "punctuation")
        )
    ]
    selected = [
        {
            "short_sha": c["short_sha"],
            "author_name": c["author_name"],
            "hour": c["hour"],
            "message": c["message"][:120],
            "curse_score": c["curse_score"],
            "reasons": c["reasons"],
        }
        for c in (message_focused or cursed)[:limit]
    ]
    return ToolExecutionResult(content=_json_str({"bad_message_commits": selected}))


def _tool_get_late_night_commits(
    repo: dict[str, Any],
    args: dict[str, Any],
    *,
    anonymise: bool,
) -> ToolExecutionResult:
    limit = _clamp_int(args.get("limit"), default=8, minimum=1, maximum=12)
    repo_id = int(repo["id"])
    alias_map = build_author_alias_map(repo_id) if anonymise else None

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT sha, author_name, authored_at, weekday, hour, message,
                   files_changed, insertions, deletions
            FROM commits
            WHERE repo_id = ? AND (hour >= 22 OR hour <= 4)
            ORDER BY
                CASE WHEN hour <= 4 THEN hour + 24 ELSE hour END DESC,
                (insertions + deletions) DESC
            LIMIT ?;
            """,
            (repo_id, limit),
        ).fetchall()

    commits = [
        {
            "short_sha": r["sha"][:7],
            "author_name": alias_map.get(r["author_name"], "Dev ?")
            if alias_map
            else r["author_name"],
            "authored_at": r["authored_at"][:16],
            "weekday": WEEKDAY_LABELS[int(r["weekday"])],
            "hour": int(r["hour"]),
            "files_changed": int(r["files_changed"]),
            "insertions": int(r["insertions"]),
            "deletions": int(r["deletions"]),
            "message": (r["message"] or "").splitlines()[0][:120],
        }
        for r in rows
    ]
    return ToolExecutionResult(content=_json_str({"late_night_commits": commits}))


def _tool_get_big_commits(
    repo: dict[str, Any],
    args: dict[str, Any],
    *,
    anonymise: bool,
) -> ToolExecutionResult:
    limit = _clamp_int(args.get("limit"), default=8, minimum=1, maximum=12)
    repo_id = int(repo["id"])
    alias_map = build_author_alias_map(repo_id) if anonymise else None

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT sha, author_name, authored_at, weekday, hour, message,
                   files_changed, insertions, deletions,
                   (insertions + deletions) AS total_diff
            FROM commits
            WHERE repo_id = ?
            ORDER BY total_diff DESC, files_changed DESC
            LIMIT ?;
            """,
            (repo_id, limit),
        ).fetchall()

    commits = [
        {
            "short_sha": r["sha"][:7],
            "author_name": alias_map.get(r["author_name"], "Dev ?")
            if alias_map
            else r["author_name"],
            "authored_at": r["authored_at"][:16],
            "files_changed": int(r["files_changed"]),
            "insertions": int(r["insertions"]),
            "deletions": int(r["deletions"]),
            "total_diff": int(r["total_diff"]),
            "message": (r["message"] or "").splitlines()[0][:120],
        }
        for r in rows
    ]
    return ToolExecutionResult(content=_json_str({"big_commits": commits}))


# ---------------------------------------------------------------------------
# Groq / OpenAI-compatible JSON schemas and dispatchers
# ---------------------------------------------------------------------------

CHAT_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_repo_overview",
            "description": "Get the repository's filtered directory tree, README.md, and key config files. Use for high-level architecture or 'explain this codebase' questions.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_code",
            "description": "Semantically search indexed code chunks in the repository. Returns code snippets with exact file paths and line numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Natural language or code search query"},
                    "top_k": {"type": "integer", "description": "Number of chunks to return (1-12)", "default": 6},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_commits",
            "description": "Semantically search commit messages in the repository to understand why changes were made.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Commit message search query"},
                    "top_k": {"type": "integer", "description": "Number of commits to return (1-15)", "default": 8},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_file_hotspots",
            "description": "Get the most frequently modified and highest-churn files in the repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max files to return (1-25)", "default": 10},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_file_history",
            "description": "Get commit history (authors, dates, messages, line changes) for a specific file path or partial filename.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Exact or partial relative path of the file"},
                    "limit": {"type": "integer", "description": "Max commits to return (1-30)", "default": 15},
                },
                "required": ["file_path"],
            },
        },
    },
]

ROAST_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_commit_stats",
            "description": "Get overall commit counts, peak weekday/hour, late-night/weekend counts, and per-contributor commit habits.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_bad_messages",
            "description": "Find vague, ultra-short, ALL-CAPS, or chaotic commit messages from the git log.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max commits to return (1-25)", "default": 15},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_late_night_commits",
            "description": "Find commits authored late at night or early morning (22:00 to 04:59 local time).",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max commits to return (1-25)", "default": 15},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_big_commits",
            "description": "Find the largest commits by total lines changed and files touched.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max commits to return (1-25)", "default": 10},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_file_hotspots",
            "description": "Get the most frequently modified and highest-churn files in the repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Max files to return (1-25)", "default": 10},
                },
                "required": [],
            },
        },
    },
]

_CHAT_HANDLERS: dict[str, Callable[[dict[str, Any], dict[str, Any]], ToolExecutionResult]] = {
    "get_repo_overview": _tool_get_repo_overview,
    "search_code": _tool_search_code,
    "search_commits": _tool_search_commits,
    "get_file_hotspots": _tool_get_file_hotspots,
    "get_file_history": _tool_get_file_history,
}


def execute_chat_tool(
    repo: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> ToolExecutionResult:
    """Execute a Chat mode tool by name and return formatted output + citations."""
    handler = _CHAT_HANDLERS.get(tool_name)
    if handler is None:
        return ToolExecutionResult(content=_json_str({"error": f"Unknown tool: {tool_name}"}))
    return handler(repo, arguments or {})


def execute_roast_tool(
    repo: dict[str, Any],
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    anonymise: bool = False,
) -> ToolExecutionResult:
    """Execute a Roast mode tool by name with optional contributor anonymisation."""
    args = arguments or {}
    if tool_name == "get_commit_stats":
        return _tool_get_commit_stats(repo, args, anonymise=anonymise)
    if tool_name == "find_bad_messages":
        return _tool_find_bad_messages(repo, args, anonymise=anonymise)
    if tool_name == "get_late_night_commits":
        return _tool_get_late_night_commits(repo, args, anonymise=anonymise)
    if tool_name == "get_big_commits":
        return _tool_get_big_commits(repo, args, anonymise=anonymise)
    if tool_name == "get_file_hotspots":
        return _tool_get_file_hotspots(repo, args)
    return ToolExecutionResult(content=_json_str({"error": f"Unknown tool: {tool_name}"}))
