# 模块：回归测试 test_storage
# 业务：验证对应模块的核心行为，防止后续改动回退。
import asyncio
import socket

import httpx
import pytest
from botocore.exceptions import ClientError

from gd_image import BitifulStorage, StorageError
from gd_image.storage.bitiful import public_target


async def test_image_validation(storage, png):
    asset = await storage.upload_bytes(png)
    assert asset.mime_type == "image/png"
    for bad in (b"", b"<html>error</html>", png[:30]):
        with pytest.raises(StorageError):
            await storage.upload_bytes(bad)


@pytest.mark.parametrize(
    "source",
    ["file:///etc/passwd", "http://127.0.0.1/x", "http://[::1]/x", "https://user:secret@example.com/x"],
)
async def test_unsafe_urls(source):
    with pytest.raises(StorageError):
        await public_target(source)


async def test_download_pins_ip_and_checks_redirect(config, s3, monkeypatch, png, tmp_path):
    async def resolve(host, port, **kwargs):
        ip = "127.0.0.1" if host == "private.example.com" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)

    def handle(request):
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == "media.example.com"
        assert "authorization" not in request.headers
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "http://private.example.com/x"})
        return httpx.Response(200, content=png)

    async with BitifulStorage(config, s3_client=s3, download_transport=httpx.MockTransport(handle)) as store:
        assert (await store.upload_url("https://media.example.com/output")).mime_type == "image/png"
        with pytest.raises(StorageError):
            await store.download("https://media.example.com/redirect", tmp_path / "out")


async def test_download_actual_size_limit(config, s3, monkeypatch, png):
    async def target(raw):
        return httpx.URL(raw), httpx.URL(raw)

    monkeypatch.setattr("gd_image.storage.bitiful.public_target", target)
    async with BitifulStorage(
        config,
        s3_client=s3,
        download_transport=httpx.MockTransport(lambda r: httpx.Response(200, content=png)),
    ) as store:
        store.max_bytes = 10
        with pytest.raises(StorageError):
            await store.upload_url("https://media.example.com/x")
    assert not s3.calls


async def test_upload_retry_keeps_key(config, png, monkeypatch):
    keys = []

    class RetryS3:
        def put_object(self, **kwargs):
            keys.append(kwargs["Key"])
            if len(keys) == 1:
                raise ClientError({"ResponseMetadata": {"HTTPStatusCode": 503}}, "PutObject")

    monkeypatch.setattr("gd_image.storage.bitiful.retry_delay", lambda *a: 0)
    async with BitifulStorage(config, s3_client=RetryS3()) as store:
        await store.upload_bytes(png)
    assert len(keys) == 2 and keys[0] == keys[1]


async def test_stream_limit_without_content_length(config, s3, monkeypatch):
    async def target(raw):
        return httpx.URL(raw), httpx.URL(raw)

    monkeypatch.setattr("gd_image.storage.bitiful.public_target", target)

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"123456"
            yield b"789012"

    async with BitifulStorage(
        config,
        s3_client=s3,
        download_transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Stream())),
    ) as store:
        store.max_bytes = 10
        with pytest.raises(StorageError):
            await store.upload_url("https://media.example.com/x")


async def test_mp4_signature(storage):
    header = (24).to_bytes(4, "big") + b"ftypisom" + b"\x00" * 4 + b"isommp42"
    assert (await storage.upload_bytes(header)).mime_type == "video/mp4"
