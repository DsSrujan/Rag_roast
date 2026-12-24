"""Repository validation, safe cloning, file filtering, overview extraction, and git log parsing."""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.chunking import chunk_repository_files
from app.config import settings
from app.db import delete_repo, get_repo_by_url, save_repo_ingestion
from app.vector_store import index_code_chunks, index_commits

GITHUB_URL_PATTERN = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/?$"
)

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    ".nuxt",
    ".svelte-kit",
    "target",
    "vendor",
    ".idea",
    ".vscode",
    ".gradle",
    ".kotlin",
    ".dart_tool",
    ".cache",
    "Pods",
    "coverage",
    ".tox",
    ".eggs",
}

IGNORED_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "pipfile.lock",
    "cargo.lock",
    "gemfile.lock",
    "composer.lock",
    "uv.lock",
    "bun.lockb",
    "flake.lock",
}

BINARY_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".bmp",
    ".tiff",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".dat",
    ".pyc",
    ".pyo",
    ".class",
    ".jar",
    ".war",
    ".wasm",
    ".ttf",
    ".otf",
    ".woff",
    ".woff2",
    ".eot",
    ".mp3",
    ".mp4",
    ".wav",
    ".avi",
    ".mov",
    ".sqlite",
    ".db",
    ".pkl",
    ".pt",
    ".pth",
    ".safetensors",
    ".onnx",
}

README_FILENAMES = {"readme.md", "readme.rst", "readme.txt", "readme"}

KEY_CONFIG_FILENAMES = {
    "package.json",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "cargo.toml",
    "go.mod",
    "makefile",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "tsconfig.json",
    "vite.config.ts",
    "vite.config.js",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    ".env.example",
}

MAX_TREE_LINES = 800
MAX_README_CHARS = 24_000
MAX_CONFIG_FILE_CHARS = 4_000
MAX_CONFIG_TOTAL_CHARS = 20_000

COMMIT_MARKER = "@@@COMMIT@@@"
HEADER_END_MARKER = "@@@END_HEADER@@@"


class IngestionError(Exception):
    """Raised when repository URL validation, cloning, or parsing fails."""


def validate_github_url(raw_url: str) -> tuple[str, str, str]:
    """Validate that a URL strictly matches https://github.com/OWNER/REPO."""
    cleaned = raw_url.strip()
    parsed = urlparse(cleaned)

    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        raise IngestionError("URL must be a public GitHub URL: https://github.com/OWNER/REPO")
    if parsed.query or parsed.fragment or "@" in cleaned:
        raise IngestionError("URL must match https://github.com/OWNER/REPO without query, fragment, or credentials")

    match = GITHUB_URL_PATTERN.match(cleaned)
    if not match:
        raise IngestionError("URL must match https://github.com/OWNER/REPO")

    owner, repo = match.group(1), match.group(2)
    if owner in {".", ".."} or repo in {".", ".."} or repo.endswith(".git"):
        raise IngestionError("URL must match https://github.com/OWNER/REPO (without .git suffix)")

    canonical_url = f"https://github.com/{owner}/{repo}"
    return owner, repo, canonical_url


def _handle_remove_readonly(func: Any, path: str, _exc_info: Any) -> None:
    """Clear read-only bit on Windows before retrying removal."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _safe_rmtree(path: Path) -> None:
    """Remove a directory tree cleanly on Windows, including read-only .git objects and long paths."""
    if not path.exists():
        return
    target: Path | str = path
    if os.name == "nt":
        resolved = str(path.resolve())
        if not resolved.startswith("\\\\?\\"):
            target = f"\\\\?\\{resolved}"
    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=_handle_remove_readonly)
    else:
        shutil.rmtree(target, onerror=_handle_remove_readonly)


def _run_git(args: list[str], cwd: Path | None = None, timeout: int = 180) -> str:
    """Run a git command with UTF-8 replacement decoding and non-interactive prompts."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise IngestionError(f"Git command timed out after {timeout}s") from exc
    except FileNotFoundError as exc:
        raise IngestionError("Git executable was not found on PATH") from exc

    if result.returncode != 0:
        stderr = (result.stderr or result.stdout or "Unknown git error").strip()
        raise IngestionError(f"Git command failed: {stderr}")
    return result.stdout


def clone_repository(owner: str, repo: str, canonical_url: str) -> tuple[Path, str]:
    """Shallow-clone a public GitHub repo with git hooks and symlinks disabled."""
    settings.ensure_directories()
    target_dir = settings.repos_dir / f"{owner}__{repo}"
    _safe_rmtree(target_dir)

    try:
        _run_git(
            [
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.symlinks=false",
                "-c",
                "core.longpaths=true",
                "clone",
                "--depth",
                str(settings.clone_depth),
                "--single-branch",
                canonical_url,
                str(target_dir),
            ]
        )
    except Exception:
        _safe_rmtree(target_dir)
        raise

    branch_out = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=target_dir).strip()
    default_branch = branch_out if branch_out and branch_out != "HEAD" else "main"
    return target_dir, default_branch


def _is_binary_file(path: Path) -> bool:
    """Return True if file extension is binary or initial bytes contain null bytes."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with path.open("rb") as fh:
            sample = fh.read(8192)
    except OSError:
        return True
    return b"\x00" in sample


def _is_eligible_file(path: Path) -> bool:
    """Filter out lockfiles, binaries, and files larger than the configured limit."""
    if path.name.lower() in IGNORED_FILES:
        return False
    try:
        size = path.stat().st_size
    except OSError:
        return False
    if size == 0 or size > settings.max_file_size_bytes:
        return False
    return not _is_binary_file(path)


def collect_files_and_overview(repo_dir: Path) -> tuple[list[Path], str, str, str]:
    """Walk cloned repo, filter files, and build tree + README + config overview."""
    eligible_files: list[Path] = []
    rel_paths: list[str] = []
    readme_content = ""
    config_sections: list[str] = []
    config_chars = 0

    for root, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = sorted(
            d for d in dirnames if d not in IGNORED_DIRS and not d.endswith(".egg-info")
        )
        root_path = Path(root)
        is_repo_root = root_path == repo_dir

        for filename in sorted(filenames):
            file_path = root_path / filename
            if file_path.is_symlink() or not _is_eligible_file(file_path):
                continue

            rel_posix = file_path.relative_to(repo_dir).as_posix()
            eligible_files.append(file_path)
            rel_paths.append(rel_posix)

            lower_name = filename.lower()
            if is_repo_root and lower_name in README_FILENAMES and not readme_content:
                text = file_path.read_text(encoding="utf-8", errors="replace")
                readme_content = text[:MAX_README_CHARS]
            elif (
                is_repo_root
                and lower_name in KEY_CONFIG_FILENAMES
                and config_chars < MAX_CONFIG_TOTAL_CHARS
            ):
                text = file_path.read_text(encoding="utf-8", errors="replace")
                snippet = text[:MAX_CONFIG_FILE_CHARS].strip()
                if snippet:
                    block = f"### {rel_posix}\n{snippet}"
                    config_sections.append(block)
                    config_chars += len(block)

    if len(rel_paths) > MAX_TREE_LINES:
        shown = rel_paths[:MAX_TREE_LINES]
        tree_str = "\n".join(shown) + f"\n... ({len(rel_paths) - MAX_TREE_LINES} more files)"
    else:
        tree_str = "\n".join(rel_paths)

    config_summary = "\n\n".join(config_sections)
    return eligible_files, tree_str, readme_content, config_summary


def _parse_numstat_count(token: str) -> int:
    """Convert a git --numstat count token ('-' for binary) into an integer."""
    if token == "-" or not token.isdigit():
        return 0
    return int(token)


def parse_git_log(repo_dir: Path, limit: int | None = None) -> list[dict[str, Any]]:
    """Parse git log with --numstat into structured commit and per-file dicts."""
    log_limit = limit or settings.clone_depth
    raw_log = _run_git(
        [
            "log",
            "-n",
            str(log_limit),
            "--numstat",
            "--date=iso-strict",
            f"--format={COMMIT_MARKER}%H%x1f%an%x1f%ae%x1f%aI%x1f%B{HEADER_END_MARKER}",
        ],
        cwd=repo_dir,
    )

    commits: list[dict[str, Any]] = []
    for block in raw_log.split(COMMIT_MARKER):
        block = block.strip()
        if not block or HEADER_END_MARKER not in block:
            continue

        header_part, stats_part = block.split(HEADER_END_MARKER, 1)
        fields = header_part.split("\x1f", 4)
        if len(fields) != 5:
            continue

        sha, author_name, author_email, authored_at, message = fields
        try:
            dt = datetime.fromisoformat(authored_at.strip())
            weekday = dt.weekday()
            hour = dt.hour
        except ValueError:
            weekday = 0
            hour = 0

        files: list[dict[str, Any]] = []
        total_insertions = 0
        total_deletions = 0

        for line in stats_part.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t", 2)
            if len(parts) != 3:
                continue
            ins = _parse_numstat_count(parts[0])
            dels = _parse_numstat_count(parts[1])
            file_path = parts[2].strip()
            total_insertions += ins
            total_deletions += dels
            files.append(
                {
                    "file_path": file_path,
                    "insertions": ins,
                    "deletions": dels,
                }
            )

        commits.append(
            {
                "sha": sha.strip(),
                "author_name": author_name.strip() or "Unknown",
                "author_email": author_email.strip(),
                "authored_at": authored_at.strip(),
                "weekday": weekday,
                "hour": hour,
                "message": message.strip(),
                "files_changed": len(files),
                "insertions": total_insertions,
                "deletions": total_deletions,
                "files": files,
            }
        )

    return commits


def ingest_repository(raw_url: str) -> dict[str, Any]:
    """Validate, clone, filter, chunk, and index a public GitHub repository."""
    owner, repo_name, canonical_url = validate_github_url(raw_url)

    existing = get_repo_by_url(canonical_url)
    if (
        existing is not None
        and existing.get("status") == "ready"
        and existing.get("total_chunks", 0) > 0
    ):
        return existing

    repo_dir, default_branch = clone_repository(owner, repo_name, canonical_url)
    try:
        print(f"[ingest] Cloned {owner}/{repo_name} ({default_branch}), parsing files & commits...", flush=True)
        eligible_files, file_tree, readme_content, config_summary = (
            collect_files_and_overview(repo_dir)
        )
        commits = parse_git_log(repo_dir)
        chunks = chunk_repository_files(repo_dir, eligible_files)
        print(
            f"[ingest] Parsed {len(eligible_files)} files, {len(chunks)} chunks, {len(commits)} commits; saving DB...",
            flush=True,
        )

        repo_record = save_repo_ingestion(
            owner=owner,
            name=repo_name,
            url=canonical_url,
            default_branch=default_branch,
            local_path="",
            file_tree=file_tree,
            readme_content=readme_content,
            config_summary=config_summary,
            total_files=len(eligible_files),
            total_chunks=len(chunks),
            commits=commits,
        )
        repo_id = int(repo_record["id"])
        try:
            print(f"[ingest] Embedding {len(chunks)} chunks and {len(commits)} commits...", flush=True)
            index_code_chunks(repo_id, chunks)
            index_commits(repo_id, commits)
            print(f"[ingest] Completed repo_id={repo_id} ({owner}/{repo_name})", flush=True)
        except Exception:
            delete_repo(repo_id)
            raise

        return repo_record
    finally:
        _safe_rmtree(repo_dir)


def cleanup_repo_files(local_path: str) -> None:
    """Remove cloned repository directory on disk if present."""
    if local_path:
        _safe_rmtree(Path(local_path))
