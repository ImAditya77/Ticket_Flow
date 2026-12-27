"""Public seat updates for a single API process."""
import asyncio
import re
from threading import Lock

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import engine
from .models import Event

router = APIRouter()
_lock = Lock()
_listeners = {}


def is_public(code):
    with Session(engine) as db:
        return db.scalar(select(Event.id).where(
            Event.public_code == code, Event.status == "PUBLISHED")) is not None


def publish(code, changes):
    # Transactions run in worker threads. Only touch queues on their own loop.
    with _lock:
        listeners = tuple(_listeners.get(code, ()))
    for loop, enqueue in listeners:
        try:
            loop.call_soon_threadsafe(enqueue, changes)
        except RuntimeError:
            continue  # loop closed during disconnect


@router.websocket("/ws/events/{code}")
async def subscribe(socket: WebSocket, code: str):
    if not re.fullmatch("[a-f0-9]{32}", code) or not await asyncio.to_thread(is_public, code):
        await socket.close(code=1008)
        return

    queue = asyncio.Queue(maxsize=64)

    def enqueue(changes):
        if queue.full():
            # Force a fresh snapshot instead of silently losing changes.
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait(None)
        else:
            queue.put_nowait(changes)

    async def send():
        while True:
            changes = await queue.get()
            if changes is None:
                await socket.close(code=1013)
                return
            await socket.send_json(dict(event="seat_status_updated", event_id=code, changes=changes))

    listener = (asyncio.get_running_loop(), enqueue)
    with _lock:
        _listeners.setdefault(code, set()).add(listener)
    async def watch(action, scope):
        try:
            await action()
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            scope.cancel()

    try:
        # The browser can start its snapshot as soon as the handshake succeeds.
        await socket.accept()
        async with anyio.create_task_group() as group:
            group.start_soon(watch, send, group.cancel_scope)
            group.start_soon(watch, socket.receive, group.cancel_scope)
    finally:
        with _lock:
            _listeners[code].remove(listener)
            if not _listeners[code]:
                del _listeners[code]
