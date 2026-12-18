"""Q-7: an API write is committed before its answer is sent.

The next call of a flow (publish right after accepting the terms, edit right after
creating a listing) must read the row the previous call wrote, and a failed commit
must not reach the person as "Saved".
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, FastAPI

from app.api.deps import commit_before_answering, get_db


class FakeSession:
    def __init__(self, events: list[str], wrote: bool) -> None:
        self.events = events
        self.info: dict[str, Any] = {"request_wrote": wrote}
        self.new: set[Any] = set()
        self.dirty: set[Any] = set()
        self.deleted: set[Any] = set()

    async def commit(self) -> None:
        self.events.append("commit")


async def _call(method: str, wrote: bool) -> list[str]:
    events: list[str] = []
    router = APIRouter(dependencies=[Depends(commit_before_answering, scope="function")])

    @router.api_route("/thing", methods=[method])
    async def thing() -> dict[str, bool]:
        events.append("handler")
        return {"ok": True}

    app = FastAPI()
    app.include_router(router)
    session = FakeSession(events, wrote)

    async def fake_db() -> Any:
        yield session
        events.append("request end")

    app.dependency_overrides[get_db] = fake_db

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            events.append(f"answer {message['status']}")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": "/thing",
        "raw_path": b"/thing",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    return events


async def test_a_write_is_committed_before_the_answer() -> None:
    assert await _call("POST", wrote=True) == ["handler", "commit", "answer 200", "request end"]


async def test_a_request_that_wrote_nothing_does_not_commit_early() -> None:
    assert await _call("PATCH", wrote=False) == ["handler", "answer 200", "request end"]


async def test_a_read_keeps_committing_after_the_answer() -> None:
    assert await _call("GET", wrote=True) == ["handler", "answer 200", "request end"]
