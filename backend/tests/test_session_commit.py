"""The request's transaction commits before the response leaves (BACKEND_RULES/architecture.md).

With FastAPI's default "request" scope a yield dependency exits after the response is
sent, so a client could see 201 and then 404 on its next call, or 201 for a failed commit.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session as OrmSession

from app.core.db import get_session, get_sessionmaker
from app.main import app
from app.modules.exhibitions.models import Exhibition
from tests.factories import PASSWORD, RoleGrant, make_user

ASGIApp = Any


async def _exhibition_count(code: str) -> int:
    # A fresh session, so a separate connection: sees only committed rows.
    async with get_sessionmaker()() as session:
        count = await session.scalar(
            select(func.count()).select_from(Exhibition).where(Exhibition.code == code)
        )
        return count or 0


async def _client(asgi: ASGIApp) -> AsyncClient:
    user = await make_user(RoleGrant("SUPER_ADMIN"))
    client = AsyncClient(
        transport=ASGITransport(app=asgi, raise_app_exceptions=False), base_url="http://test"
    )
    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return client


async def test_row_is_committed_before_the_response_starts() -> None:
    seen_at_response_start: list[int] = []

    async def probe(scope: Any, receive: Any, send: Any) -> None:
        async def watched_send(message: dict[str, Any]) -> None:
            if (
                message["type"] == "http.response.start"
                and scope["method"] == "POST"
                and scope["path"] == "/api/v1/exhibitions"
            ):
                seen_at_response_start.append(await _exhibition_count("CMT"))
            await send(message)

        await app(scope, receive, watched_send)

    client = await _client(probe)
    r = await client.post("/api/v1/exhibitions", json={"code": "CMT", "name": "Commit Expo"})
    assert r.status_code == 201, r.text
    assert seen_at_response_start == [1]


@pytest.fixture
def failing_commit() -> Iterator[None]:
    """Make the commit fail for any session that inserted an Exhibition."""

    def mark(session: OrmSession, _context: Any, _instances: Any) -> None:
        if any(isinstance(obj, Exhibition) for obj in session.new):
            session.info["fail_commit"] = True

    def fail(session: OrmSession) -> None:
        if session.info.pop("fail_commit", False):
            raise RuntimeError("commit failed")

    event.listen(OrmSession, "before_flush", mark)
    event.listen(OrmSession, "before_commit", fail)
    yield
    event.remove(OrmSession, "before_commit", fail)
    event.remove(OrmSession, "before_flush", mark)


@pytest.mark.usefixtures("failing_commit")
async def test_failed_commit_is_not_reported_as_success() -> None:
    client = await _client(app)
    r = await client.post("/api/v1/exhibitions", json={"code": "BAD", "name": "Bad Expo"})
    assert r.status_code == 500
    assert await _exhibition_count("BAD") == 0


def _api_routes(routes: list[Any]) -> Iterator[APIRoute]:
    # FastAPI keeps included routers nested instead of copying their routes up.
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif (inner := getattr(route, "original_router", None)) is not None:
            yield from _api_routes(inner.routes)


def _dependencies(dependant: Any) -> Iterator[Any]:
    for dep in dependant.dependencies:
        yield dep
        yield from _dependencies(dep)


def test_every_route_uses_the_function_scoped_session() -> None:
    """A bare Depends(get_session) would commit late and open a second session."""
    uses = [
        (route.path, dep.scope)
        for route in _api_routes(app.routes)
        for dep in _dependencies(route.dependant)
        if dep.call is get_session
    ]
    assert len(uses) > 50  # the walk reaches the module routers
    assert [path for path, scope in uses if scope != "function"] == []
