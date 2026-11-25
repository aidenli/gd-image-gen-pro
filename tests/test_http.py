# 模块：回归测试 test_http
# 业务：验证对应模块的核心行为，防止后续改动回退。
from io import BytesIO

import httpx
import pytest

from gd_image import ProviderError, ProviderProtocolError, TaskTimeoutError
from gd_image._http import Call, budget, request_json


async def test_query_retry_after_and_limit(monkeypatch):
    calls, waits = [], []

    async def sleep(delay):
        waits.append(delay)

    monkeypatch.setattr("gd_image._http.asyncio.sleep", sleep)

    def handle(request):
        calls.append(request)
        return (
            httpx.Response(503, headers={"Retry-After": "2"})
            if len(calls) < 3
            else httpx.Response(200, json={"ok": True})
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        assert await request_json(http, "GET", "https://example.com", Call("test", 20), retry=True) == {
            "ok": True
        }
    assert len(calls) == 3 and waits == [2, 2]


async def test_retry_cannot_exceed_total_budget():
    def handle(request):
        return httpx.Response(429, headers={"Retry-After": "60"})

    call = Call("test", 0.02)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        with pytest.raises(TaskTimeoutError):
            async with budget(call):
                await request_json(http, "GET", "https://example.com", call, retry=True)


@pytest.mark.parametrize(
    "response,error",
    [
        (httpx.Response(200, content=b"not-json"), ProviderProtocolError),
        (httpx.Response(401, json={"secret": "key"}), ProviderError),
    ],
)
async def test_safe_response_errors(response, error):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: response)) as http:
        with pytest.raises(error) as caught:
            await request_json(http, "GET", "https://example.com", Call("test", 1), retry=True)
    assert "secret" not in str(caught.value)


async def test_relay_rejected_429_rewinds_files(monkeypatch):
    monkeypatch.setattr("gd_image._http.retry_delay", lambda *args: 0)
    bodies = []

    def handle(request):
        bodies.append(request.content)
        return httpx.Response(429) if len(bodies) == 1 else httpx.Response(200, json={"data": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        await request_json(
            http,
            "POST",
            "https://example.com",
            Call("relay", 5),
            submission=True,
            retry_rejected_429=True,
            files=[("image", ("test.png", BytesIO(b"image-bytes"), "image/png"))],
        )
    assert len(bodies) == 2 and all(b"image-bytes" in body for body in bodies)


async def test_relay_503_is_not_retried():
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        with pytest.raises(ProviderError):
            await request_json(
                http,
                "POST",
                "https://example.com",
                Call("relay", 5),
                submission=True,
                retry_rejected_429=True,
                json={},
            )
    assert len(calls) == 1
