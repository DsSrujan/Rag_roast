"""REST and WebSocket endpoints for Team Collaboration Rooms."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from typing import Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect, status

from app.db import (
    add_room_message,
    create_room,
    get_repo,
    get_room,
    list_room_messages,
    list_rooms_for_repo,
)
from app.llm import stream_chat_events
from app.schemas import ChatMessage, CreateRoomRequest, RoomDetail, RoomMessage, RoomSummary
from app.ws_manager import manager

router = APIRouter(prefix="/api/rooms", tags=["rooms"])
ws_router = APIRouter(tags=["rooms-ws"])

AI_MENTION_RE = re.compile(r"(?:^|\s)@ai\b", re.IGNORECASE)
_STREAM_END = object()


@router.post("", response_model=RoomSummary, status_code=status.HTTP_201_CREATED)
def create_room_endpoint(payload: CreateRoomRequest) -> RoomSummary:
    """Create a shareable collaboration room for an indexed repository."""
    repo = get_repo(payload.repo_id)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {payload.repo_id} not found",
        )
    room = create_room(payload.repo_id)
    return RoomSummary(**room)


@router.get("", response_model=list[RoomSummary])
def list_rooms_endpoint(repo_id: int = Query(..., description="Repository ID")) -> list[RoomSummary]:
    """List existing collaboration rooms for a repository."""
    return [RoomSummary(**row) for row in list_rooms_for_repo(repo_id)]


@router.get("/{room_id}", response_model=RoomDetail)
def get_room_endpoint(room_id: str) -> RoomDetail:
    """Return room metadata, linked repository info, and persisted message history."""
    room = get_room(room_id)
    if room is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Room '{room_id}' not found",
        )
    messages = [RoomMessage(**msg) for msg in list_room_messages(room_id)]
    return RoomDetail(**room, messages=messages)


def _strip_ai_mention(text: str) -> str:
    cleaned = re.sub(r"@ai\b[:,\s]*", "", text, flags=re.IGNORECASE).strip()
    return cleaned or text.strip()


async def _run_room_ai_turn(
    room_id: str,
    repo: dict[str, Any],
    raw_content: str,
    triggered_by: str,
    exclude_message_id: int,
    api_key: str | None = None,
) -> None:
    """Stream an AI RAG response over the room WebSocket and persist the result."""
    stream_id = secrets.token_hex(4)
    prompt = _strip_ai_mention(raw_content)

    async with manager.get_ai_lock(room_id):
        recent_rows = list_room_messages(room_id, limit=12)
        history: list[ChatMessage] = []
        for row in recent_rows:
            if row["id"] == exclude_message_id:
                continue
            formatted = (
                f"[{row['author_name']}]: {row['content']}"
                if row["role"] == "user"
                else row["content"]
            )
            history.append(ChatMessage(role=row["role"], content=formatted))

        await manager.broadcast(
            room_id,
            {
                "type": "ai_start",
                "stream_id": stream_id,
                "triggered_by": triggered_by,
            },
        )

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Any] = asyncio.Queue()

        def _worker() -> None:
            try:
                for event, data in stream_chat_events(
                    repo, prompt, history[-10:], api_key=api_key
                ):
                    loop.call_soon_threadsafe(queue.put_nowait, (event, data))
            except Exception as exc:
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    ("error", {"message": f"AI worker failed: {exc}"}),
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, _STREAM_END)

        worker_task = asyncio.create_task(asyncio.to_thread(_worker))
        token_parts: list[str] = []
        citations: list[dict[str, Any]] = []
        error_message: str | None = None

        while True:
            item = await queue.get()
            if item is _STREAM_END:
                break
            event, data = item
            if event == "tool_call":
                await manager.broadcast(
                    room_id,
                    {"type": "ai_tool_call", "stream_id": stream_id, **data},
                )
            elif event == "token":
                token_text = str(data.get("content") or "")
                if token_text:
                    token_parts.append(token_text)
                    await manager.broadcast(
                        room_id,
                        {
                            "type": "ai_token",
                            "stream_id": stream_id,
                            "content": token_text,
                        },
                    )
            elif event == "citations":
                raw_cites = data.get("citations")
                if isinstance(raw_cites, list):
                    citations = raw_cites
            elif event == "error":
                error_message = str(data.get("message") or "AI streaming error")
                await manager.broadcast(
                    room_id,
                    {
                        "type": "ai_error",
                        "stream_id": stream_id,
                        "message": error_message,
                        "needs_api_key": bool(data.get("needs_api_key", False)),
                    },
                )

        await worker_task

        full_text = "".join(token_parts).strip()
        if error_message is None:
            if full_text:
                saved_ai = add_room_message(
                    room_id=room_id,
                    role="assistant",
                    author_name="RepoRoast AI",
                    content=full_text,
                    citations=citations,
                )
                await manager.broadcast(
                    room_id,
                    {
                        "type": "ai_done",
                        "stream_id": stream_id,
                        "message": saved_ai,
                    },
                )
            else:
                await manager.broadcast(
                    room_id,
                    {
                        "type": "ai_error",
                        "stream_id": stream_id,
                        "message": "AI returned an empty response.",
                    },
                )


@ws_router.websocket("/ws/rooms/{room_id}")
async def room_websocket_endpoint(websocket: WebSocket, room_id: str) -> None:
    """Realtime WebSocket channel for teammate chat, presence, and shared @ai streaming."""
    room = get_room(room_id)
    if room is None:
        await websocket.close(code=4004, reason="Room not found")
        return

    repo = get_repo(int(room["repo_id"]))
    if repo is None:
        await websocket.close(code=4004, reason="Repository not found")
        return

    raw_name = websocket.query_params.get("name") or "Guest"
    author_name = raw_name.strip()[:40] or "Guest"

    participants = await manager.connect(room_id, websocket, author_name)
    await manager.broadcast(
        room_id,
        {
            "type": "presence",
            "event": "joined",
            "author_name": author_name,
            "participants": participants,
        },
    )

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue

            msg_type = payload.get("type", "chat")
            if msg_type != "chat":
                continue

            content = str(payload.get("content") or "").strip()[:4000]
            if not content:
                continue

            ask_ai = bool(payload.get("ask_ai", False)) or bool(
                AI_MENTION_RE.search(content)
            )
            saved_msg = add_room_message(
                room_id=room_id,
                role="user",
                author_name=author_name,
                content=content,
            )
            await manager.broadcast(
                room_id,
                {
                    "type": "message",
                    "message": saved_msg,
                },
            )

            if ask_ai:
                user_api_key = str(payload.get("api_key") or "").strip()[:300] or None
                asyncio.create_task(
                    _run_room_ai_turn(
                        room_id=room_id,
                        repo=repo,
                        raw_content=content,
                        triggered_by=author_name,
                        exclude_message_id=int(saved_msg["id"]),
                        api_key=user_api_key,
                    )
                )
    except WebSocketDisconnect:
        pass
    finally:
        remaining = manager.disconnect(room_id, websocket)
        if remaining:
            await manager.broadcast(
                room_id,
                {
                    "type": "presence",
                    "event": "left",
                    "author_name": author_name,
                    "participants": remaining,
                },
            )
