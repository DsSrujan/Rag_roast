"""Direct SQLite commit analytics, heatmap generation, curse scoring, and anonymisation."""

from __future__ import annotations

import re
from typing import Any

from app.db import get_connection

WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

VAGUE_MESSAGE_TOKENS = {
    "wip",
    "fix",
    "fixed",
    "fixes",
    "update",
    "updated",
    "changes",
    "change",
    "stuff",
    "misc",
    "temp",
    "tmp",
    "test",
    "testing",
    "oops",
    "typo",
    "cleanup",
    "refactor",
    "minor",
    "lint",
    "format",
    "formatting",
    "asdf",
    "idk",
    "done",
    "final",
    "please",
    "work",
    "working",
    "debug",
    "commit",
    "save",
    "push",
    ".",
    "-",
}

CURSE_KEYWORDS_RE = re.compile(
    r"\b(wip|oops|wtf|hack|hacks|hacky|ugly|broken|break|please|pls|hope|pray|idk|dunno|asdf|yolo|fuck|shit|crap|dumb|stupid|curse|cursed|hotfix|panic|revert|temporary|temp|sorry)\b",
    re.IGNORECASE,
)


def _index_to_label(idx: int) -> str:
    """Convert 0-based index to spreadsheet-style label: A, B, ..., Z, AA, AB."""
    label = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        label = chr(ord("A") + rem) + label
    return f"Dev {label}"


def build_author_alias_map(repo_id: int) -> dict[str, str]:
    """Build a deterministic author_name -> 'Dev A' mapping ordered by commit count."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT author_name, COUNT(*) AS cnt
            FROM commits
            WHERE repo_id = ?
            GROUP BY author_name
            ORDER BY cnt DESC, author_name ASC;
            """,
            (repo_id,),
        ).fetchall()
    return {row["author_name"]: _index_to_label(i) for i, row in enumerate(rows)}


def _maybe_mask_author(
    author_name: str,
    alias_map: dict[str, str] | None,
) -> str:
    if alias_map is None:
        return author_name
    return alias_map.get(author_name, "Dev ?")


def is_late_night_hour(hour: int) -> bool:
    """Return True for commits authored between 22:00 and 04:59 local time."""
    return hour >= 22 or hour <= 4


def score_cursed_commit(row: dict[str, Any]) -> tuple[int, list[str]]:
    """Compute a deterministic 'cursed commit' score and human-readable reasons."""
    score = 0
    reasons: list[str] = []

    hour = int(row["hour"])
    weekday = int(row["weekday"])
    insertions = int(row["insertions"])
    deletions = int(row["deletions"])
    files_changed = int(row["files_changed"])
    total_diff = insertions + deletions
    first_line = (row["message"] or "").splitlines()[0].strip() if row["message"] else ""
    lowered = first_line.lower()

    if 0 <= hour <= 4:
        score += 30
        reasons.append(f"3am-energy commit at {hour:02d}:00")
    elif hour >= 22:
        score += 18
        reasons.append(f"Late-night commit at {hour:02d}:00")

    if weekday in (5, 6):
        score += 12
        reasons.append(f"Weekend commit ({WEEKDAY_LABELS[weekday]})")

    if total_diff >= 1500:
        score += 35
        reasons.append(f"Mega-diff ({total_diff:,} lines changed)")
    elif total_diff >= 500:
        score += 20
        reasons.append(f"Large diff ({total_diff:,} lines changed)")

    if files_changed >= 25:
        score += 20
        reasons.append(f"Touched {files_changed} files at once")
    elif files_changed >= 12:
        score += 10
        reasons.append(f"Touched {files_changed} files")

    normalized = re.sub(r"[^a-z0-9.\- ]+", "", lowered).strip()
    if len(first_line) <= 8 or normalized in VAGUE_MESSAGE_TOKENS:
        score += 28
        reasons.append("Ultra-vague commit message")
    elif len(first_line) <= 15 and len(first_line.split()) <= 2:
        score += 14
        reasons.append("Minimal commit message")

    if CURSE_KEYWORDS_RE.search(first_line):
        score += 22
        reasons.append("Chaotic/confessional commit wording")

    if first_line.isupper() and len(first_line) >= 6:
        score += 15
        reasons.append("ALL-CAPS commit message")

    if "!!!" in first_line or "???" in first_line:
        score += 12
        reasons.append("Excessive punctuation")

    return score, reasons


def get_file_hotspots(repo_id: int, limit: int = 10) -> list[dict[str, Any]]:
    """Return top churned files ordered by commit touch count and total line churn."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                file_path,
                COUNT(*) AS touch_count,
                COALESCE(SUM(insertions), 0) AS insertions,
                COALESCE(SUM(deletions), 0) AS deletions,
                COALESCE(SUM(insertions + deletions), 0) AS total_churn
            FROM commit_files
            WHERE repo_id = ?
            GROUP BY file_path
            ORDER BY touch_count DESC, total_churn DESC, file_path ASC
            LIMIT ?;
            """,
            (repo_id, limit),
        ).fetchall()
    return [
        {
            "file_path": row["file_path"],
            "touch_count": int(row["touch_count"] or 0),
            "insertions": int(row["insertions"] or 0),
            "deletions": int(row["deletions"] or 0),
            "total_churn": int(row["total_churn"] or 0),
        }
        for row in rows
    ]


def get_commit_heatmap(repo_id: int) -> list[dict[str, Any]]:
    """Return full 7x24 weekday-vs-hour commit count grid."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT weekday, hour, COUNT(*) AS count
            FROM commits
            WHERE repo_id = ?
            GROUP BY weekday, hour;
            """,
            (repo_id,),
        ).fetchall()

    counts = {(int(r["weekday"]), int(r["hour"])): int(r["count"]) for r in rows}
    heatmap: list[dict[str, Any]] = []
    for weekday in range(7):
        for hour in range(24):
            heatmap.append(
                {
                    "weekday": weekday,
                    "weekday_label": WEEKDAY_LABELS[weekday],
                    "hour": hour,
                    "count": counts.get((weekday, hour), 0),
                }
            )
    return heatmap


def get_contributor_stats(
    repo_id: int,
    *,
    anonymise: bool = False,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Return per-contributor commit volume, diff sizes, late-night and weekend ratios."""
    alias_map = build_author_alias_map(repo_id) if anonymise else None
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                author_name,
                COUNT(*) AS commits,
                COALESCE(SUM(insertions), 0) AS insertions,
                COALESCE(SUM(deletions), 0) AS deletions,
                COALESCE(SUM(insertions + deletions), 0) AS total_churn,
                SUM(CASE WHEN hour >= 22 OR hour <= 4 THEN 1 ELSE 0 END) AS late_night_commits,
                SUM(CASE WHEN weekday IN (5, 6) THEN 1 ELSE 0 END) AS weekend_commits
            FROM commits
            WHERE repo_id = ?
            GROUP BY author_name
            ORDER BY commits DESC, total_churn DESC, author_name ASC
            LIMIT ?;
            """,
            (repo_id, limit),
        ).fetchall()

    result: list[dict[str, Any]] = []
    for row in rows:
        commits = int(row["commits"])
        insertions = int(row["insertions"])
        deletions = int(row["deletions"])
        late_night = int(row["late_night_commits"] or 0)
        weekend = int(row["weekend_commits"] or 0)
        result.append(
            {
                "author_name": _maybe_mask_author(row["author_name"], alias_map),
                "commits": commits,
                "insertions": insertions,
                "deletions": deletions,
                "late_night_commits": late_night,
                "weekend_commits": weekend,
                "avg_diff_size": round((insertions + deletions) / max(1, commits), 1),
                "late_night_pct": round((late_night / max(1, commits)) * 100.0, 1),
            }
        )
    return result


def get_cursed_commits(
    repo_id: int,
    *,
    anonymise: bool = False,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Return top commits ranked by deterministic curse score."""
    alias_map = build_author_alias_map(repo_id) if anonymise else None
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT sha, author_name, authored_at, weekday, hour, message,
                   files_changed, insertions, deletions
            FROM commits
            WHERE repo_id = ?;
            """,
            (repo_id,),
        ).fetchall()

    scored: list[dict[str, Any]] = []
    for row in rows:
        row_dict = dict(row)
        curse_score, reasons = score_cursed_commit(row_dict)
        if curse_score <= 0:
            continue
        first_line = (row_dict["message"] or "").splitlines()[0].strip() if row_dict["message"] else ""
        scored.append(
            {
                "sha": row_dict["sha"],
                "short_sha": row_dict["sha"][:7],
                "author_name": _maybe_mask_author(row_dict["author_name"], alias_map),
                "authored_at": row_dict["authored_at"],
                "weekday": int(row_dict["weekday"]),
                "hour": int(row_dict["hour"]),
                "message": first_line[:180],
                "files_changed": int(row_dict["files_changed"]),
                "insertions": int(row_dict["insertions"]),
                "deletions": int(row_dict["deletions"]),
                "curse_score": curse_score,
                "reasons": reasons,
            }
        )

    scored.sort(
        key=lambda item: (
            item["curse_score"],
            item["insertions"] + item["deletions"],
        ),
        reverse=True,
    )
    return scored[:limit]


def get_repo_stats(repo: dict[str, Any], *, anonymise: bool = False) -> dict[str, Any]:
    """Assemble full instant-layer analytics payload for /api/repos/{id}/stats."""
    repo_id = int(repo["id"])
    with get_connection() as conn:
        agg = conn.execute(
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

    total_commits = int(agg["total_commits"] or 0)
    total_insertions = int(agg["total_insertions"] or 0)
    total_deletions = int(agg["total_deletions"] or 0)
    late_night_commits = int(agg["late_night_commits"] or 0)
    weekend_commits = int(agg["weekend_commits"] or 0)

    return {
        "repo_id": repo_id,
        "owner": repo["owner"],
        "name": repo["name"],
        "url": repo["url"],
        "default_branch": repo["default_branch"],
        "anonymised": anonymise,
        "summary": {
            "total_commits": total_commits,
            "unique_contributors": int(agg["unique_contributors"] or 0),
            "total_insertions": total_insertions,
            "total_deletions": total_deletions,
            "late_night_commits": late_night_commits,
            "weekend_commits": weekend_commits,
            "avg_diff_size": round(
                (total_insertions + total_deletions) / max(1, total_commits), 1
            ),
        },
        "heatmap": get_commit_heatmap(repo_id),
        "contributors": get_contributor_stats(repo_id, anonymise=anonymise),
        "cursed_commits": get_cursed_commits(repo_id, anonymise=anonymise, limit=10),
        "file_hotspots": get_file_hotspots(repo_id, limit=10),
    }
