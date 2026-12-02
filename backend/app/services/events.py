"""In-process real-time event bus for Server-Sent Events.

SALMA runs one API process per server (see docs/DEPLOY), so an in-process bus is
enough. Events are queued in the DB session and released only after commit.
"""
import asyncio
import json
import threading
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..db import queue_after_commit


@dataclass
class Subscriber:
    queue: asyncio.Queue
    loop: asyncio.AbstractEventLoop
    store_ids: set[int]
    see_global: bool


class EventBus:
    def __init__(self) -> None:
        self._subs: list[Subscriber] = []
        self._lock = threading.Lock()

    def subscribe(self, store_ids: set[int], see_global: bool) -> Subscriber:
        sub = Subscriber(asyncio.Queue(maxsize=500), asyncio.get_running_loop(), store_ids, see_global)
        with self._lock:
            self._subs.append(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            if sub in self._subs:
                self._subs.remove(sub)

    def publish(self, event_type: str, store_id: int | None, data: dict) -> None:
        msg = json.dumps({"type": event_type, "store_id": store_id, "data": data}, ensure_ascii=False, default=str)
        with self._lock:
            subs = list(self._subs)
        for sub in subs:
            if store_id is None and not sub.see_global:
                continue
            if store_id is not None and store_id not in sub.store_ids:
                continue
            try:
                sub.loop.call_soon_threadsafe(_put_nowait, sub.queue, msg)
            except RuntimeError:  # loop closed
                self.unsubscribe(sub)

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)


def _put_nowait(queue: asyncio.Queue, msg: str) -> None:
    if queue.full():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            pass
    queue.put_nowait(msg)


bus = EventBus()


def emit(db: Session, event_type: str, store_id: int | None, data: dict) -> None:
    """Publish after the current transaction commits."""
    queue_after_commit(db, lambda: bus.publish(event_type, store_id, data))
