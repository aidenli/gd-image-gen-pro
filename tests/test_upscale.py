# 模块：回归测试 test_upscale
# 业务：验证 UpscaleClient 的算法名转发、平台开关、错误语义与生命周期。
import json

import httpx
import pytest

from gd_image import Config, ConfigError, UpscaleClient, ValidationError
from gd_image.providers.chenyu.workflow import WORKFLOWS

IMAGE_URL = "https://assets.example.com/input.png"


def upscale_config(*, enabled=None):
    data = {
        "chenyu": {
            "base_url": "https://chenyu.example.com",
            "api_key": "test-key",
            "timeout_seconds": 2,
            "poll_interval_seconds": 0.001,
        }
    }
    if enabled is not None:
        data["chenyu"]["enabled"] = enabled
    return Config(data)


def platform_transport(workflows):
    def handle(request):
        if request.url.path.endswith("/submit"):
            workflows.append(json.loads(request.content)["workflow_id"])
            return httpx.Response(200, json={"code": 0, "data": {"run_order_id": "run"}})
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {"status": "SUCCESS", "outputs": {"node": ["https://media.example.com/out.png"]}},
            },
        )

    return httpx.MockTransport(handle)


async def pinned(raw):
    return httpx.URL(raw), httpx.URL(raw)


def transports(workflows, png):
    return {
        "chenyu": platform_transport(workflows),
        "media": httpx.MockTransport(lambda request: httpx.Response(200, content=png)),
    }


@pytest.mark.parametrize("method", ["klein", "seedvr2"])
async def test_auto_routes_algorithm_to_memory_asset(method, png, monkeypatch):
    monkeypatch.setattr("gd_image._media.public_target", pinned)
    workflows = []
    async with UpscaleClient(upscale_config(), transports=transports(workflows, png)) as client:
        result = await client.upscale(IMAGE_URL, method)
    asset = result.assets[0]
    assert result.provider == "chenyu"
    assert (asset.data, asset.mime_type, asset.format, asset.size) == (png, "image/png", "png", len(png))
    assert workflows == [WORKFLOWS[method][0]]


async def test_explicit_provider_and_invalid_provider(png, monkeypatch):
    monkeypatch.setattr("gd_image._media.public_target", pinned)
    async with UpscaleClient(upscale_config(), transports=transports([], png)) as client:
        result = await client.upscale(IMAGE_URL, "klein", provider="chenyu")
        assert result.assets[0].data == png
        with pytest.raises(ValidationError):
            await client.upscale(IMAGE_URL, "klein", provider="runninghub")


async def test_disabled_provider_auto_and_explicit():
    async with UpscaleClient(upscale_config(enabled=False)) as client:
        with pytest.raises(ValidationError):
            await client.upscale(IMAGE_URL, "klein")
        with pytest.raises(ConfigError):
            await client.upscale(IMAGE_URL, "klein", provider="chenyu")


async def test_aclose_is_idempotent_and_blocks_calls():
    client = UpscaleClient(upscale_config())
    await client.aclose()
    await client.aclose()
    with pytest.raises(ValidationError, match="Client is closed"):
        await client.upscale(IMAGE_URL, "klein")


async def test_invalid_method_rejected():
    async with UpscaleClient(upscale_config()) as client:
        with pytest.raises(ValidationError):
            await client.upscale(IMAGE_URL, "4x")
