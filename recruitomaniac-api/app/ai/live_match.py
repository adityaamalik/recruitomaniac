"""Ephemeral snapshots for the API's in-process worker. Never persist draft output."""

from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Lock
from uuid import UUID

_active: dict[UUID, dict] = {}
_lock = Lock()


def snapshot(call_id: UUID):
    with _lock:
        return _active.get(call_id)


@contextmanager
def track_match(call_id: UUID, total: int, preview):
    # Publish replacement snapshots so a concurrent poll sees a consistent list.
    state = {"stage": "starting", "total": total, "items": []}
    pieces = []

    def publish():
        with _lock:
            _active[call_id] = dict(state, updated=datetime.now(UTC))

    def receive(delta: str, thinking: bool):
        if delta:
            state["stage"] = "writing"
            pieces.append(delta)
            if "}" in delta:
                state["items"] = preview("".join(pieces))
        elif thinking and not pieces:
            state["stage"] = "thinking"
        publish()

    publish()
    try:
        yield receive
    finally:
        with _lock:
            _active.pop(call_id, None)
