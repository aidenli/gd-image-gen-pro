# 模块：回归测试 test_seedance
# 业务：验证对应模块的核心行为，防止后续改动回退。
import json
from io import BytesIO

import httpx
import pytest
from PIL import Image

from gd_image import BitifulStorage, ProviderError, SeedanceClient, ValidationError


@pytest.fixture
def gif():
    output = BytesIO()
    Image.new("P", (3, 2), 1).save(output, format="GIF")
    return output.getvalue()


async def client_for(config, s3, handler, content):
    download = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    storage = BitifulStorage(config, s3_client=s3, download_transport=download)
    return SeedanceClient(config, storage=storage, transport=httpx.MockTransport(handler)), storage


async def pinned(raw):
    return httpx.URL(raw), httpx.URL(raw)


async def test_generate_payload_and_poll(config, s3, png, monkeypatch):
    requests = []
    monkeypatch.setattr("gd_image.storage.bitiful.public_target", pinned)

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"task_id": "task_1", "status": "queued"})
        status = "QUEUED" if len(requests) == 2 else "SUCCESS"
        data = {"task_id": "task_1", "status": status}
        if status == "SUCCESS":
            data["result_url"] = "https://media.example.com/out.png"
        return httpx.Response(200, json={"code": "success", "data": data})

    client, storage = await client_for(config, s3, handle, png)
    async with storage, client:
        result = await client.generate(prompt="test", aspect_ratio="16:9")

    sent = json.loads(requests[0].content)
    assert sent == {
        "model": "zhenzhen-image-g-v2.6-lowprice",
        "prompt": "test",
        "quality": "high",
        "output_format": "png",
        "resolution": "1k",
        "n": 1,
        "size": "16:9",
    }
    assert requests[0].headers["authorization"] == "Bearer test-key"
    assert request_paths(requests) == [
        "/v1/image/generations",
        "/v1/image/generations/task_1",
        "/v1/image/generations/task_1",
    ]
    assert result.provider == "seedance" and result.task_id == "task_1"
    assert result.assets[0].mime_type == "image/png"


async def test_gif_omits_size(config, s3, gif, monkeypatch):
    posts = []
    monkeypatch.setattr("gd_image.storage.bitiful.public_target", pinned)

    def handle(request):
        if request.method == "POST":
            posts.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "task_gif"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {"status": "SUCCESS", "result_url": "https://media.example.com/out.gif"},
            },
        )

    client, storage = await client_for(config, s3, handle, gif)
    async with storage, client:
        result = await client.generate(prompt="bouncing ball", output_format="gif")

    assert "size" not in posts[0] and posts[0]["output_format"] == "gif"
    assert result.assets[0].mime_type == "image/gif"


async def test_gif_rejects_explicit_ratio(config, storage):
    async with SeedanceClient(config, storage=storage) as client:
        with pytest.raises(ValidationError):
            await client.generate(prompt="test", output_format="gif", aspect_ratio="1:1")


async def test_nano_banana_payload_omits_format(config, s3, png, monkeypatch):
    monkeypatch.setattr("gd_image.storage.bitiful.public_target", pinned)
    posts = []

    def handle(request):
        if request.method == "POST":
            posts.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "task_nb"})
        return httpx.Response(
            200,
            json={"code": "success", "data": {"status": "SUCCESS", "result_url": "https://media.example.com/out.png"}},
        )

    client, storage = await client_for(config, s3, handle, png)
    async with storage, client:
        await client.generate(
            prompt="test",
            model="zhenzhen-image-nb-2.1-lowprice",
            resolution="2k",
            output_format="jpeg",
            images=["https://media.example.com/ref.png"],
        )

    assert posts[0] == {
        "model": "zhenzhen-image-nb-2.1-lowprice",
        "prompt": "test",
        "n": 1,
        "size": "auto",
        "metadata": {"resolution": "2k"},
        "images": ["https://media.example.com/ref.png"],
    }


async def test_edit_uploads_reference(config, s3, png, tmp_path, monkeypatch):
    monkeypatch.setattr("gd_image.storage.bitiful.public_target", pinned)
    uploads, posts = [], []
    reference = tmp_path / "input.png"
    reference.write_bytes(png)

    def handle(request):
        if request.url.path == "/v1/files/upload":
            uploads.append(request)
            return httpx.Response(200, json={"url": "https://media.example.com/ref.png"})
        if request.method == "POST":
            posts.append(json.loads(request.content))
            return httpx.Response(200, json={"task_id": "task_edit"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {"status": "SUCCESS", "result_url": "https://media.example.com/out.png"},
            },
        )

    client, storage = await client_for(config, s3, handle, png)
    async with storage, client:
        result = await client.edit(prompt="edit test", images=[reference])

    assert uploads[0].headers["authorization"] == "Bearer test-key"
    assert posts[0]["images"] == ["https://media.example.com/ref.png"]
    assert result.provider == "seedance"


async def test_quota_error_stops_before_poll(config, storage):
    def handle(request):
        return httpx.Response(200, json={"code": "insufficient_user_quota", "message": "no quota"})

    async with SeedanceClient(config, storage=storage, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ProviderError) as caught:
            await client.generate(prompt="test")
    assert caught.value.stage == "submit" and caught.value.code == "insufficient_user_quota"


def request_paths(requests):
    return [request.url.path for request in requests]
