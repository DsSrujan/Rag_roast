"""AST-based Python code chunker with line-window fallback for other languages."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

WINDOW_LINES = 60
OVERLAP_LINES = 15
MAX_AST_NODE_LINES = 120

LANGUAGE_BY_EXT = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".cs": "csharp",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".c": "c",
    ".h": "c",
    ".rb": "ruby",
    ".php": "php",
    ".sql": "sql",
    ".sh": "bash",
    ".ps1": "powershell",
    ".md": "markdown",
    ".rst": "rst",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".html": "html",
    ".css": "css",
}


def _detect_language(path: Path) -> str:
    return LANGUAGE_BY_EXT.get(path.suffix.lower(), "text")


def _format_chunk(
    rel_path: str,
    symbol: str,
    start_line: int,
    end_line: int,
    language: str,
    lines: list[str],
) -> dict[str, Any]:
    body = "\n".join(lines)
    header = f"# File: {rel_path} | Symbol: {symbol} | Lines: {start_line}-{end_line}"
    return {
        "document": f"{header}\n{body}",
        "file_path": rel_path,
        "symbol": symbol,
        "start_line": start_line,
        "end_line": end_line,
        "language": language,
    }


def _chunk_line_window(
    rel_path: str,
    all_lines: list[str],
    language: str,
    *,
    start_offset: int = 1,
    symbol_prefix: str | None = None,
) -> list[dict[str, Any]]:
    """Split lines into overlapping line-window chunks preserving exact 1-based line numbers."""
    chunks: list[dict[str, Any]] = []
    total = len(all_lines)
    if total == 0:
        return chunks

    step = max(1, WINDOW_LINES - OVERLAP_LINES)
    idx = 0
    while idx < total:
        end_idx = min(total, idx + WINDOW_LINES)
        slice_lines = all_lines[idx:end_idx]
        if any(line.strip() for line in slice_lines):
            start_line = start_offset + idx
            end_line = start_offset + end_idx - 1
            symbol = (
                f"{symbol_prefix} (L{start_line}-{end_line})"
                if symbol_prefix
                else f"lines_{start_line}_{end_line}"
            )
            chunks.append(
                _format_chunk(rel_path, symbol, start_line, end_line, language, slice_lines)
            )
        if end_idx >= total:
            break
        idx += step

    return chunks


def _node_line_span(node: ast.AST) -> tuple[int, int]:
    """Return 1-indexed (start_line, end_line) including any leading decorators."""
    start_line = getattr(node, "lineno", 1)
    decorators = getattr(node, "decorator_list", [])
    if decorators:
        start_line = min(start_line, *(getattr(d, "lineno", start_line) for d in decorators))
    end_line = getattr(node, "end_lineno", start_line) or start_line
    return start_line, end_line


def _slice_symbol_chunks(
    rel_path: str,
    all_lines: list[str],
    symbol: str,
    start_line: int,
    end_line: int,
) -> list[dict[str, Any]]:
    """Emit a single AST symbol chunk, or split oversized symbols into sub-windows."""
    slice_lines = all_lines[start_line - 1 : end_line]
    if not any(line.strip() for line in slice_lines):
        return []
    if len(slice_lines) <= MAX_AST_NODE_LINES:
        return [
            _format_chunk(rel_path, symbol, start_line, end_line, "python", slice_lines)
        ]
    return _chunk_line_window(
        rel_path,
        slice_lines,
        "python",
        start_offset=start_line,
        symbol_prefix=symbol,
    )


def _chunk_python_file(rel_path: str, source: str) -> list[dict[str, Any]]:
    """Chunk a Python file by AST classes, methods, and functions, with line fallback."""
    all_lines = source.splitlines()
    if not all_lines:
        return []

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return _chunk_line_window(rel_path, all_lines, "python")

    chunks: list[dict[str, Any]] = []
    covered = [False] * len(all_lines)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start_line, end_line = _node_line_span(node)
            chunks.extend(
                _slice_symbol_chunks(rel_path, all_lines, node.name, start_line, end_line)
            )
            for i in range(start_line - 1, min(end_line, len(all_lines))):
                covered[i] = True

        elif isinstance(node, ast.ClassDef):
            cls_start, cls_end = _node_line_span(node)
            methods = [
                m
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            if (cls_end - cls_start + 1) <= MAX_AST_NODE_LINES or not methods:
                chunks.extend(
                    _slice_symbol_chunks(rel_path, all_lines, node.name, cls_start, cls_end)
                )
            else:
                first_method_start, _ = _node_line_span(methods[0])
                if first_method_start > cls_start:
                    header_end = first_method_start - 1
                    chunks.extend(
                        _slice_symbol_chunks(
                            rel_path,
                            all_lines,
                            f"{node.name} (definition)",
                            cls_start,
                            header_end,
                        )
                    )
                for method in methods:
                    m_start, m_end = _node_line_span(method)
                    chunks.extend(
                        _slice_symbol_chunks(
                            rel_path,
                            all_lines,
                            f"{node.name}.{method.name}",
                            m_start,
                            m_end,
                        )
                    )
            for i in range(cls_start - 1, min(cls_end, len(all_lines))):
                covered[i] = True

    # Group contiguous uncovered module-level code (imports, constants, script entrypoints).
    idx = 0
    total = len(all_lines)
    while idx < total:
        if covered[idx]:
            idx += 1
            continue
        gap_start = idx
        while idx < total and not covered[idx]:
            idx += 1
        gap_lines = all_lines[gap_start:idx]
        if any(line.strip() and not line.lstrip().startswith("#") for line in gap_lines):
            chunks.extend(
                _chunk_line_window(
                    rel_path,
                    gap_lines,
                    "python",
                    start_offset=gap_start + 1,
                    symbol_prefix="module",
                )
            )

    if not chunks:
        return _chunk_line_window(rel_path, all_lines, "python")

    chunks.sort(key=lambda c: (c["start_line"], c["end_line"]))
    return chunks


def chunk_repository_files(repo_dir: Path, files: list[Path]) -> list[dict[str, Any]]:
    """Produce formatted chunks with exact file/symbol/line metadata for eligible files."""
    all_chunks: list[dict[str, Any]] = []
    for file_path in files:
        rel_path = file_path.relative_to(repo_dir).as_posix()
        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        language = _detect_language(file_path)
        if language == "python":
            file_chunks = _chunk_python_file(rel_path, source)
        else:
            file_chunks = _chunk_line_window(rel_path, source.splitlines(), language)

        for seq, chunk in enumerate(file_chunks):
            chunk["chunk_index"] = seq
            all_chunks.append(chunk)

    return all_chunks
