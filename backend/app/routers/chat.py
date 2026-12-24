"""SSE streaming chat endpoint for grounded codebase Q&A."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from app.db import get_repo
from app.llm import stream_chat_response
from app.schemas import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.post("")
def chat_endpoint(payload: ChatRequest) -> StreamingResponse:
    """Stream tool-calling steps, answer tokens, and verified GitHub citations via SSE."""
    repo = get_repo(payload.repo_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {payload.repo_id} not found",
        )

    return StreamingResponse(
        stream_chat_response(
            repo,
            payload.message,
            payload.history,
            api_key=payload.api_key,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
