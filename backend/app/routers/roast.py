"""SSE streaming roast endpoint for agentic git-habit analysis."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from app.db import get_repo
from app.llm import stream_roast_response
from app.schemas import RoastRequest

router = APIRouter(prefix="/api/roast", tags=["roast"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.post("")
def roast_endpoint(payload: RoastRequest) -> StreamingResponse:
    """Stream tool-calling steps, team roast, and work-habit awards via SSE."""
    repo = get_repo(payload.repo_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {payload.repo_id} not found",
        )

    return StreamingResponse(
        stream_roast_response(
            repo,
            intensity=payload.intensity,
            anonymise=payload.anonymise,
            api_key=payload.api_key,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
