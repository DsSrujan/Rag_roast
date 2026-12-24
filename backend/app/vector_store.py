"""Vector store (Supabase pgvector or local ChromaDB) and embeddings (HF API or local BGE)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import math
import os
import threading
import time
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import httpx

from app.config import settings
from app.db import get_connection, is_postgres

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

CODE_COLLECTION_NAME = "code_chunks"
COMMITS_COLLECTION_NAME = "commits"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
UPSERT_BATCH_SIZE = 64
HF_EMBED_BATCH_SIZE = 32

_CHROMA_LOCK = threading.RLock()


def _get_hf_token() -> str:
    return (os.getenv("HF_TOKEN") or settings.hf_token or "").strip()


def get_embedding_backend() -> str:
    """Return active embedding backend identifier for diagnostics."""
    if _get_hf_token():
        return "huggingface-api"
    return "local-sentence-transformers"


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm <= 0.0:
        return vector
    return [x / norm for x in vector]


def _pool_hf_embedding(item: Any) -> list[float]:
    """Normalize 1D vector or mean-pool 2D token matrix returned by HF feature-extraction."""
    if isinstance(item, list) and item and isinstance(item[0], list):
        dims = len(item[0])
        count = len(item)
        averaged = [
            sum(float(token[d]) for token in item) / count for d in range(dims)
        ]
        return _l2_normalize(averaged)
    return _l2_normalize([float(x) for x in item])


def _encode_hf_batch(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    batch: list[str],
) -> list[list[float]]:
    """Request one embedding batch from Hugging Face Router API with transient retry."""
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = client.post(
                url,
                headers=headers,
                json={"inputs": batch, "options": {"wait_for_model": True}},
            )
            if resp.status_code in (429, 502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Hugging Face Inference API error ({resp.status_code}): {resp.text[:300]}"
                )
            data = resp.json()
            if not isinstance(data, list) or len(data) != len(batch):
                raise RuntimeError(
                    f"Unexpected Hugging Face embedding response shape: {type(data)}"
                )
            return [_pool_hf_embedding(row) for row in data]
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_err = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f"Hugging Face Inference API request failed: {exc}") from exc
    raise RuntimeError(f"Hugging Face Inference API failed after retries: {last_err}")


def _encode_via_hf_api(texts: list[str]) -> list[list[float]]:
    """Embed texts remotely using Hugging Face Router Inference API (~0 MB local RAM)."""
    token = _get_hf_token()
    if not token:
        raise RuntimeError(
            "HF_TOKEN is not configured for remote Hugging Face embeddings."
        )

    url = (
        f"https://router.huggingface.co/hf-inference/models/"
        f"{settings.embedding_model}/pipeline/feature-extraction"
    )
    headers = {"Authorization": f"Bearer {token}"}
    batches = [
        texts[start : start + HF_EMBED_BATCH_SIZE]
        for start in range(0, len(texts), HF_EMBED_BATCH_SIZE)
    ]

    with httpx.Client(timeout=60.0) as client:
        if len(batches) <= 1:
            return _encode_hf_batch(client, url, headers, batches[0]) if batches else []

        with ThreadPoolExecutor(max_workers=min(3, len(batches))) as pool:
            batch_vectors = list(
                pool.map(lambda b: _encode_hf_batch(client, url, headers, b), batches)
            )

    vectors: list[list[float]] = []
    for part in batch_vectors:
        vectors.extend(part)
    return vectors


@lru_cache(maxsize=1)
def get_embedding_model() -> "SentenceTransformer":
    """Lazy-load and cache the local sentence-transformers embedding model."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(settings.embedding_model)


def _encode_passages(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if _get_hf_token():
        return _encode_via_hf_api(texts)

    model = get_embedding_model()
    vectors = model.encode(
        texts,
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vectors.tolist()


def _encode_query(query: str) -> list[float]:
    text = f"{BGE_QUERY_PREFIX}{query}" if "bge" in settings.embedding_model.lower() else query
    if _get_hf_token():
        return _encode_via_hf_api([text])[0]

    model = get_embedding_model()
    vector = model.encode(
        text,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vector.tolist()


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"


# ---------------------------------------------------------------------------
# Local ChromaDB helpers (only imported when DATABASE_URL is unset)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def get_chroma_client() -> Any:
    """Return a persistent local ChromaDB client stored under backend/data/chroma."""
    import chromadb

    settings.ensure_directories()
    return chromadb.PersistentClient(path=str(settings.chroma_dir))


def _get_collection(name: str) -> Any:
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )


def _reset_chroma_cache() -> None:
    """Clear cached ChromaDB client/system instances so fresh segment readers open."""
    from chromadb.api.client import SharedSystemClient

    get_chroma_client.cache_clear()
    SharedSystemClient.clear_system_cache()


def _delete_repo_from_collection(collection: Any, repo_id: int) -> None:
    """Delete vectors for repo_id only if matching rows already exist."""
    if collection.count() == 0:
        return
    existing = collection.get(where={"repo_id": repo_id}, limit=1, include=[])
    if existing.get("ids"):
        collection.delete(where={"repo_id": repo_id})


def _query_chroma_collection(
    collection_name: str,
    repo_id: int,
    query_vec: list[float],
    top_k: int,
) -> dict[str, Any]:
    """Query a ChromaDB collection with lock serialization and stale-reader recovery."""
    with _CHROMA_LOCK:
        for attempt in range(2):
            collection = _get_collection(collection_name)
            total = collection.count()
            if total == 0:
                return {"documents": [[]], "metadatas": [[]], "distances": [[]]}
            n_results = min(top_k, total)
            try:
                return collection.query(
                    query_embeddings=[query_vec],
                    n_results=n_results,
                    where={"repo_id": repo_id},
                    include=["documents", "metadatas", "distances"],
                )
            except Exception as exc:
                err_msg = str(exc).lower()
                if attempt == 0 and (
                    "hnsw segment reader" in err_msg or "nothing found on disk" in err_msg
                ):
                    _reset_chroma_cache()
                    continue
                raise
    return {"documents": [[]], "metadatas": [[]], "distances": [[]]}


# ---------------------------------------------------------------------------
# Public vector store API (Supabase pgvector or local ChromaDB)
# ---------------------------------------------------------------------------


def delete_repo_vectors(repo_id: int) -> None:
    """Remove all indexed code chunks and commit embeddings for a repository."""
    if is_postgres():
        with get_connection() as conn:
            conn.execute("DELETE FROM code_chunks WHERE repo_id = ?;", (repo_id,))
            conn.execute("DELETE FROM commit_vectors WHERE repo_id = ?;", (repo_id,))
        return

    with _CHROMA_LOCK:
        for name in (CODE_COLLECTION_NAME, COMMITS_COLLECTION_NAME):
            _delete_repo_from_collection(_get_collection(name), repo_id)
        _reset_chroma_cache()


def index_code_chunks(repo_id: int, chunks: list[dict[str, Any]]) -> int:
    """Replace and embed all code chunks for a repository."""
    if is_postgres():
        documents = [item["document"] for item in chunks]
        embeddings = _encode_passages(documents)
        rows = [
            (
                repo_id,
                item["file_path"],
                item["symbol"],
                int(item["start_line"]),
                int(item["end_line"]),
                item["language"],
                doc,
                _vector_literal(vec),
            )
            for item, doc, vec in zip(chunks, documents, embeddings)
        ]
        with get_connection() as conn:
            conn.execute("DELETE FROM code_chunks WHERE repo_id = ?;", (repo_id,))
            for start in range(0, len(rows), 250):
                conn.executemany(
                    """
                    INSERT INTO code_chunks (
                        repo_id, file_path, symbol, start_line, end_line,
                        language, document, embedding
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?::vector);
                    """,
                    rows[start : start + 250],
                )
        return len(chunks)

    encoded_batches: list[tuple[list[str], list[str], list[list[float]], list[dict[str, Any]]]] = []
    for start in range(0, len(chunks), UPSERT_BATCH_SIZE):
        batch = chunks[start : start + UPSERT_BATCH_SIZE]
        documents = [item["document"] for item in batch]
        embeddings = _encode_passages(documents)
        ids = [
            f"repo_{repo_id}_chunk_{start + offset}_{item['file_path']}:{item['start_line']}-{item['end_line']}"
            for offset, item in enumerate(batch)
        ]
        metadatas = [
            {
                "repo_id": repo_id,
                "file_path": item["file_path"],
                "symbol": item["symbol"],
                "start_line": int(item["start_line"]),
                "end_line": int(item["end_line"]),
                "language": item["language"],
            }
            for item in batch
        ]
        encoded_batches.append((ids, documents, embeddings, metadatas))

    with _CHROMA_LOCK:
        collection = _get_collection(CODE_COLLECTION_NAME)
        _delete_repo_from_collection(collection, repo_id)
        for ids, documents, embeddings, metadatas in encoded_batches:
            collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
            )
        _reset_chroma_cache()

    return len(chunks)


def index_commits(repo_id: int, commits: list[dict[str, Any]]) -> int:
    """Replace and embed all commit messages for a repository."""
    valid_commits = [c for c in commits if c.get("message")]
    if is_postgres():
        documents = [
            f"Commit {c['sha'][:7]} by {c['author_name']} on {c['authored_at']}: {c['message']}"
            for c in valid_commits
        ]
        embeddings = _encode_passages(documents)
        rows = [
            (
                repo_id,
                c["sha"],
                c["author_name"],
                c["authored_at"],
                int(c["weekday"]),
                int(c["hour"]),
                int(c["files_changed"]),
                int(c["insertions"]),
                int(c["deletions"]),
                doc,
                _vector_literal(vec),
            )
            for c, doc, vec in zip(valid_commits, documents, embeddings)
        ]
        with get_connection() as conn:
            conn.execute("DELETE FROM commit_vectors WHERE repo_id = ?;", (repo_id,))
            for start in range(0, len(rows), 250):
                conn.executemany(
                    """
                    INSERT INTO commit_vectors (
                        repo_id, sha, author_name, authored_at, weekday, hour,
                        files_changed, insertions, deletions, document, embedding
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?::vector);
                    """,
                    rows[start : start + 250],
                )
        return len(valid_commits)

    encoded_batches: list[tuple[list[str], list[str], list[list[float]], list[dict[str, Any]]]] = []
    for start in range(0, len(valid_commits), UPSERT_BATCH_SIZE):
        batch = valid_commits[start : start + UPSERT_BATCH_SIZE]
        documents = [
            f"Commit {c['sha'][:7]} by {c['author_name']} on {c['authored_at']}: {c['message']}"
            for c in batch
        ]
        embeddings = _encode_passages(documents)
        ids = [f"repo_{repo_id}_commit_{c['sha']}" for c in batch]
        metadatas = [
            {
                "repo_id": repo_id,
                "sha": c["sha"],
                "author_name": c["author_name"],
                "authored_at": c["authored_at"],
                "weekday": int(c["weekday"]),
                "hour": int(c["hour"]),
                "files_changed": int(c["files_changed"]),
                "insertions": int(c["insertions"]),
                "deletions": int(c["deletions"]),
            }
            for c in batch
        ]
        encoded_batches.append((ids, documents, embeddings, metadatas))

    with _CHROMA_LOCK:
        collection = _get_collection(COMMITS_COLLECTION_NAME)
        _delete_repo_from_collection(collection, repo_id)
        for ids, documents, embeddings, metadatas in encoded_batches:
            collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
            )
        _reset_chroma_cache()

    return len(valid_commits)


def search_code_chunks(repo_id: int, query: str, top_k: int = 6) -> list[dict[str, Any]]:
    """Semantic search over code chunks for a given repository."""
    query_vec = _encode_query(query)
    if is_postgres():
        vec_str = _vector_literal(query_vec)
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT file_path, symbol, start_line, end_line, language, document,
                       1 - (embedding <=> ?::vector) AS score
                FROM code_chunks
                WHERE repo_id = ?
                ORDER BY embedding <=> ?::vector ASC
                LIMIT ?;
                """,
                (vec_str, repo_id, vec_str, top_k),
            ).fetchall()
        return [
            {
                "document": row["document"],
                "file_path": row["file_path"],
                "symbol": row["symbol"],
                "start_line": int(row["start_line"]),
                "end_line": int(row["end_line"]),
                "language": row["language"],
                "score": round(float(row["score"]), 4),
            }
            for row in rows
        ]

    result = _query_chroma_collection(CODE_COLLECTION_NAME, repo_id, query_vec, top_k)
    docs = (result.get("documents") or [[]])[0]
    metas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]

    hits: list[dict[str, Any]] = []
    for doc, meta, dist in zip(docs, metas, distances):
        hits.append(
            {
                "document": doc,
                "file_path": meta["file_path"],
                "symbol": meta["symbol"],
                "start_line": int(meta["start_line"]),
                "end_line": int(meta["end_line"]),
                "language": meta["language"],
                "score": round(1.0 - float(dist), 4),
            }
        )
    return hits


def search_commit_messages(repo_id: int, query: str, top_k: int = 8) -> list[dict[str, Any]]:
    """Semantic search over commit messages for a given repository."""
    query_vec = _encode_query(query)
    if is_postgres():
        vec_str = _vector_literal(query_vec)
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT sha, author_name, authored_at, weekday, hour,
                       files_changed, insertions, deletions, document,
                       1 - (embedding <=> ?::vector) AS score
                FROM commit_vectors
                WHERE repo_id = ?
                ORDER BY embedding <=> ?::vector ASC
                LIMIT ?;
                """,
                (vec_str, repo_id, vec_str, top_k),
            ).fetchall()
        return [
            {
                "document": row["document"],
                "sha": row["sha"],
                "author_name": row["author_name"],
                "authored_at": row["authored_at"],
                "weekday": int(row["weekday"]),
                "hour": int(row["hour"]),
                "files_changed": int(row["files_changed"]),
                "insertions": int(row["insertions"]),
                "deletions": int(row["deletions"]),
                "score": round(float(row["score"]), 4),
            }
            for row in rows
        ]

    result = _query_chroma_collection(COMMITS_COLLECTION_NAME, repo_id, query_vec, top_k)
    docs = (result.get("documents") or [[]])[0]
    metas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]

    hits: list[dict[str, Any]] = []
    for doc, meta, dist in zip(docs, metas, distances):
        hits.append(
            {
                "document": doc,
                "sha": meta["sha"],
                "author_name": meta["author_name"],
                "authored_at": meta["authored_at"],
                "weekday": int(meta["weekday"]),
                "hour": int(meta["hour"]),
                "files_changed": int(meta["files_changed"]),
                "insertions": int(meta["insertions"]),
                "deletions": int(meta["deletions"]),
                "score": round(1.0 - float(dist), 4),
            }
        )
    return hits
