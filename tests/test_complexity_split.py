"""Characterization tests for the helper extraction: behaviour of the split functions is unchanged."""

from __future__ import annotations

import asyncio

import pytest

from adapters.api.app import BodyLimitMiddleware
from adapters.models.ollama import repair_json


@pytest.mark.req("REQ-28")
def test_repair_json_variants() -> None:
    assert repair_json('x {"a": "hi', 200) == {"a": "hi"}
    assert repair_json('{"a": [1, 2') == {"a": [1, 2]}
    assert repair_json('{"a": "it\\\'s"} junk') == {"a": "it's"}
    assert repair_json("{") is None or isinstance(repair_json("{"), dict)
    assert repair_json("nothing") is None


def _run_middleware(app, *, headers, bodies, limit):
    sent: list[dict] = []
    queue = [{"type": "http.request", "body": b, "more_body": True} for b in bodies]

    async def receive():
        return queue.pop(0) if queue else {"type": "http.disconnect"}

    async def send(m):
        sent.append(m)

    mw = BodyLimitMiddleware(app, limit=limit, detail="too big")
    asyncio.run(mw({"type": "http", "method": "POST", "headers": headers}, receive, send))
    return sent


@pytest.mark.req("REQ-28")
def test_body_limit_paths() -> None:
    async def reader(scope, receive, send):
        while (await receive())["type"] == "http.request":
            pass
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    ok = _run_middleware(reader, headers=[(b"content-length", b"3")], bodies=[b"abc"], limit=10)
    assert ok[0]["status"] == 200
    declared = _run_middleware(reader, headers=[(b"content-length", b"99")], bodies=[], limit=10)
    assert [m["status"] for m in declared if m["type"] == "http.response.start"] == [413]
    streamed = _run_middleware(reader, headers=[], bodies=[b"x" * 8, b"y" * 8], limit=10)
    assert [m["status"] for m in streamed if m["type"] == "http.response.start"] == [413]

    async def boom(scope, receive, send):
        await receive()
        await receive()
        raise RuntimeError("x")

    cut = _run_middleware(boom, headers=[], bodies=[b"x" * 8, b"y" * 8], limit=10)
    assert [m["status"] for m in cut if m["type"] == "http.response.start"] == [413]
