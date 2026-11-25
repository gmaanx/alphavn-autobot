import asyncio
from datetime import datetime, timezone
import json
from typing import Any

from fastapi import WebSocket


class WebSocketHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(websocket)

    async def send_personal(self, websocket: WebSocket, event_type: str, data: Any) -> None:
        envelope = {
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        text = json.dumps(envelope, ensure_ascii=False, default=str)
        await websocket.send_text(text)

    async def broadcast(self, event_type: str, data: Any) -> None:
        async with self._lock:
            targets = list(self._clients)
        if not targets:
            return
        envelope = {
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        text = json.dumps(envelope, ensure_ascii=False, default=str)
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_text(text)
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for bad in stale:
                    self._clients.discard(bad)
