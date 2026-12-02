"""ChromaDB local vector store with sentence-transformers (BAAI/bge-small-en-v1.5)."""

from __future__ import annotations

import threading
from functools import lru_cache
from typing import TYPE_CHECKING, Any

import chromadb
from chromadb.api.client import SharedSystemClient

from app.config import settings

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

CODE_COLLECTION_NAME = "code_chunks"
COMMITS_COLLECTION_NAME = "commits"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
UPSERT_BATCH_SIZE = 64

_CHROMA_LOCK = threading.RLock()


@lru_cache(maxsize=1)
def get_embedding_model() -> "SentenceTransformer":
    """Lazy-load and cache the local sentence-transformers embedding model."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(settings.embedding_model)


@lru_cache(maxsize=1)
def get_chroma_client() -> chromadb.PersistentClient:
    """Return a persistent local ChromaDB client stored under backend/data/chroma."""
    settings.ensure_directories()
    return chromadb.PersistentClient(path=str(settings.chroma_dir))


def _get_collection(name: str) -> chromadb.Collection:
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )


def _encode_passages(texts: list[str]) -> list[list[float]]:
    model = get_embedding_model()
    vectors = model.encode(
        texts,
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vectors.tolist()


def _encode_query(query: str) -> list[float]:
    model = get_embedding_model()
    text = f"{BGE_QUERY_PREFIX}{query}" if "bge" in settings.embedding_model.lower() else query
    vector = model.encode(
        text,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return vector.tolist()


def _reset_chroma_cache() -> None:
    """Clear cached ChromaDB client/system instances so fresh segment readers open."""
    get_chroma_client.cache_clear()
    SharedSystemClient.clear_system_cache()


def _delete_repo_from_collection(collection: chromadb.Collection, repo_id: int) -> None:
    """Delete vectors for repo_id only if matching rows already exist."""
    if collection.count() == 0:
        return
    existing = collection.get(where={"repo_id": repo_id}, limit=1, include=[])
    if existing.get("ids"):
        collection.delete(where={"repo_id": repo_id})


def delete_repo_vectors(repo_id: int) -> None:
    """Remove all indexed code chunks and commit embeddings for a repository."""
    with _CHROMA_LOCK:
        for name in (CODE_COLLECTION_NAME, COMMITS_COLLECTION_NAME):
            _delete_repo_from_collection(_get_collection(name), repo_id)
        _reset_chroma_cache()


def index_code_chunks(repo_id: int, chunks: list[dict[str, Any]]) -> int:
    """Replace and embed all code chunks for a repository into ChromaDB."""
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
    """Replace and embed all commit messages for a repository into ChromaDB."""
    valid_commits = [c for c in commits if c.get("message")]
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


def _query_collection(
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


def search_code_chunks(repo_id: int, query: str, top_k: int = 6) -> list[dict[str, Any]]:
    """Semantic search over code_chunks for a given repository."""
    query_vec = _encode_query(query)
    result = _query_collection(CODE_COLLECTION_NAME, repo_id, query_vec, top_k)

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
    result = _query_collection(COMMITS_COLLECTION_NAME, repo_id, query_vec, top_k)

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
