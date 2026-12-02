"""In-memory WebSocket ConnectionManager for Team Collaboration Rooms."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    """Tracks active WebSockets and participant display names per room_id."""

    def __init__(self) -> None:
        self._rooms: dict[str, dict[WebSocket, str]] = defaultdict(dict)
        self._ai_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def connect(
        self,
        room_id: str,
        websocket: WebSocket,
        author_name: str,
    ) -> list[str]:
        """Accept a WebSocket connection and register the participant in the room."""
        await websocket.accept()
        self._rooms[room_id][websocket] = author_name
        return self.get_participants(room_id)

    def disconnect(self, room_id: str, websocket: WebSocket) -> list[str]:
        """Remove a disconnected WebSocket and prune empty rooms."""
        room_sockets = self._rooms.get(room_id)
        if not room_sockets:
            return []
        room_sockets.pop(websocket, None)
        if not room_sockets:
            self._rooms.pop(room_id, None)
            return []
        return self.get_participants(room_id)

    def get_participants(self, room_id: str) -> list[str]:
        """Return currently connected display names in join order."""
        room_sockets = self._rooms.get(room_id)
        if not room_sockets:
            return []
        return list(room_sockets.values())

    def get_ai_lock(self, room_id: str) -> asyncio.Lock:
        """Return an asyncio lock serializing AI turns within a room."""
        return self._ai_locks[room_id]

    async def broadcast(self, room_id: str, payload: dict[str, Any]) -> None:
        """Send a JSON event to every active WebSocket in the room."""
        room_sockets = self._rooms.get(room_id)
        if not room_sockets:
            return

        stale: list[WebSocket] = []
        for ws in list(room_sockets.keys()):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)

        for ws in stale:
            self.disconnect(room_id, ws)


manager = ConnectionManager()
