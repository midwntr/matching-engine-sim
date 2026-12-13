"""Optional FastAPI + WebSocket surface.

FastAPI is an optional dependency. Import this module only when it is
installed; the core engine has no third-party requirements.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from .engine import MatchingEngine
from .events import JsonlEventLog
from .generator import SyntheticOrderGenerator

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class OrderRequest(BaseModel):
    order_id: str
    symbol: str
    side: str
    order_type: str
    quantity: int
    price: int | None = None


class CancelRequest(BaseModel):
    symbol: str
    order_id: str


class Hub:
    """Fan-out of engine events to connected WebSocket clients."""

    def __init__(self) -> None:
        self.clients: set[asyncio.Queue] = set()

    def publish(self, event: dict[str, Any]) -> None:
        for queue in list(self.clients):
            queue.put_nowait(event)

    async def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.clients.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.clients.discard(queue)


def create_app(event_log_path: str | None = None) -> FastAPI:
    app = FastAPI(title="matching-engine-sim", version="0.1.0")
    hub = Hub()
    log = JsonlEventLog(event_log_path) if event_log_path else None

    def sink(event: dict[str, Any]) -> None:
        if log is not None:
            log.append(event)
        hub.publish(event)

    engine = MatchingEngine(event_sink=sink)
    generator = SyntheticOrderGenerator()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/book/{symbol}")
    def book(symbol: str, levels: int = 10) -> dict[str, Any]:
        return engine.snapshot(symbol, levels)

    @app.post("/orders")
    def submit(request: OrderRequest) -> JSONResponse:
        result = engine.submit(**request.model_dump())
        return JSONResponse(result.to_dict(), status_code=200 if result.accepted else 400)

    @app.post("/cancel")
    def cancel(request: CancelRequest) -> JSONResponse:
        cancelled = engine.cancel(request.symbol, request.order_id)
        return JSONResponse({"cancelled": cancelled}, status_code=200 if cancelled else 404)

    @app.post("/synthetic/{count}")
    def synthetic(count: int) -> dict[str, int]:
        accepted = 0
        for order in generator.take(count):
            engine.submit(**order.as_kwargs())
            accepted += 1
        return {"submitted": accepted}

    @app.websocket("/ws")
    async def stream(websocket: WebSocket) -> None:
        await websocket.accept()
        queue = await hub.subscribe()
        try:
            while True:
                event = await queue.get()
                await websocket.send_text(json.dumps(event))
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        finally:
            hub.unsubscribe(queue)

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
