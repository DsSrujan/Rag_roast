"""Repository ingestion and lookup endpoints."""

from __future__ import annotations

import traceback

from fastapi import APIRouter, HTTPException, Query, status

from app.analytics import get_repo_stats
from app.db import delete_repo, get_repo, list_repos
from app.ingestion import IngestionError, cleanup_repo_files, ingest_repository
from app.schemas import IngestRepoRequest, RepoDetail, RepoStatsResponse, RepoSummary
from app.vector_store import delete_repo_vectors

router = APIRouter(prefix="/api/repos", tags=["repos"])


@router.post("", response_model=RepoSummary, status_code=status.HTTP_201_CREATED)
def ingest_repo_endpoint(payload: IngestRepoRequest) -> RepoSummary:
    """Validate, clone, and index a public GitHub repository."""
    print(f"[ingest] Request received for {payload.url}", flush=True)
    try:
        repo = ingest_repository(payload.url)
    except IngestionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Repository ingestion failed: {exc}",
        ) from exc
    return RepoSummary(**repo)


@router.get("", response_model=list[RepoSummary])
def list_repos_endpoint() -> list[RepoSummary]:
    """List all ingested repositories."""
    return [RepoSummary(**row) for row in list_repos()]


@router.get("/{repo_id}", response_model=RepoDetail)
def get_repo_endpoint(repo_id: int) -> RepoDetail:
    """Fetch overview details for a single ingested repository."""
    repo = get_repo(repo_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found",
        )
    return RepoDetail(**repo)


@router.get("/{repo_id}/stats", response_model=RepoStatsResponse)
def get_repo_stats_endpoint(
    repo_id: int,
    anonymise: bool = Query(default=False, description="Mask contributor names"),
) -> RepoStatsResponse:
    """Return instant SQLite commit heatmap, cursed commits, and contributor stats."""
    repo = get_repo(repo_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found",
        )
    return RepoStatsResponse(**get_repo_stats(repo, anonymise=anonymise))


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repo_endpoint(repo_id: int) -> None:
    """Delete an ingested repository from SQLite and remove its local clone."""
    deleted = delete_repo(repo_id)
    if deleted is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found",
        )
    delete_repo_vectors(repo_id)
    cleanup_repo_files(deleted.get("local_path", ""))
