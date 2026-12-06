# 模块：回归测试 test_gpt_image
# 业务：验证对应模块的核心行为，防止后续改动回退。
import base64
import json

import httpx
import pytest

from gd_image import (
    Config,
    ConfigError,
    GPTImageClient,
    MediaError,
    ProviderError,
    TaskTimeoutError,
    ValidationError,
)


def routing_config(*, seedance=False, enabled=None):
    data = {"image": {"output_format": "png"}}
    for provider in ("relay", "t8star"):
        data[provider] = {
            "base_url": "https://example.com/v1",
            "timeout_seconds": 2,
            "credentials": {"cheap": "cheap-key", "large": "large-key"},
            "routes": {
                m: {
                    r: {
                        "model": f"gpt-image-2.6-{m}" + ("-2k" if r == "2k" else ""),
                        "credential": "cheap" if r == "1k" else "large",
                    }
                    for r in ("1k", "2k")
                }
                for m in ("flare", "sunburst")
            },
        }
    data["relay"]["api_key"] = "relay-key"
    del data["relay"]["credentials"]
    for routes in data["relay"]["routes"].values():
        for route in routes.values():
            del route["credential"]
    if seedance:
        data["seedance"] = {
            "base_url": "https://seedance.example.com",
            "api_key": "seedance-key",
            "model": "zhenzhen-image-g-v2.6-lowprice",
            "poll_interval_seconds": 0.001,
            "timeout_seconds": 2,
        }
    for provider, value in (enabled or {}).items():
        data[provider]["enabled"] = value
    return Config(data)


async def pinned(raw):
    return httpx.URL(raw), httpx.URL(raw)


async def test_seedance_fallback_after_relay_and_t8star_fail(png, monkeypatch):
    monkeypatch.setattr("gd_image._media.public_target", pinned)

    def seedance(request):
        assert request.headers["authorization"] == "Bearer seedance-key"
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["model"] == "zhenzhen-image-g-v2.6-lowprice" and body["resolution"] == "1k"
            return httpx.Response(200, json={"task_id": "fallback"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {"status": "SUCCESS", "result_url": "https://media.example.com/out.png"},
            },
        )

    async with GPTImageClient(
        routing_config(seedance=True),
        transports={
            "relay": httpx.MockTransport(lambda request: httpx.Response(503)),
            "t8star": httpx.MockTransport(lambda request: httpx.Response(503)),
            "seedance": httpx.MockTransport(seedance),
            "media": httpx.MockTransport(lambda request: httpx.Response(200, content=png)),
        },
    ) as client:
        result = await client.generate(prompt="test")
    assert result.provider == "seedance" and result.task_id == "fallback"
    assert result.assets[0].data == png and result.assets[0].format == "png"


async def test_fallback_and_credentials(png):
    calls = []

    def relay(request):
        calls.append("relay")
        assert request.headers["authorization"] == "Bearer relay-key"
        return httpx.Response(503)

    def t8(request):
        calls.append("t8star")
        assert request.headers["authorization"] == "Bearer cheap-key"
        if request.method == "POST":
            assert json.loads(request.content)["model"] == "gpt-image-2.6-flare"
            return httpx.Response(200, json={"task_id": "task"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {
                    "task_id": "task",
                    "status": "SUCCESS",
                    "data": {"data": [{"b64_json": base64.b64encode(png).decode()}]},
                },
            },
        )

    async with GPTImageClient(
        routing_config(),
        transports={"relay": httpx.MockTransport(relay), "t8star": httpx.MockTransport(t8)},
    ) as client:
        result = await client.generate(prompt="test")
    assert calls == ["relay", "t8star", "t8star"]
    assert result.provider == "t8star" and result.metadata == {}
    assert result.assets[0].data == png


async def test_2k_direct_and_forced_relay_rejected():
    calls = []

    def t8(request):
        calls.append(request)
        assert request.headers["authorization"] == "Bearer large-key"
        assert json.loads(request.content)["model"] == "gpt-image-2.6-sunburst-2k"
        return httpx.Response(503)

    async with GPTImageClient(
        routing_config(), transports={"t8star": httpx.MockTransport(t8)}
    ) as client:
        with pytest.raises(ProviderError):
            await client.generate(prompt="test", model="sunburst", resolution="2K")
        with pytest.raises(ValidationError):
            await client.generate(prompt="test", resolution="2k", provider="relay")
    assert len(calls) == 1


async def test_forced_provider_no_fallback():
    async with GPTImageClient(
        routing_config(),
        transports={"relay": httpx.MockTransport(lambda r: httpx.Response(503))},
    ) as client:
        with pytest.raises(ProviderError):
            await client.generate(prompt="test", provider="relay")


async def test_disabled_relay_is_skipped_in_auto_routing():
    calls = []

    def t8(request):
        calls.append("t8star")
        return httpx.Response(503)

    async with GPTImageClient(
        routing_config(enabled={"relay": False}),
        transports={
            "relay": httpx.MockTransport(lambda request: httpx.Response(200, json={"task_id": "should-not-run"})),
            "t8star": httpx.MockTransport(t8),
        },
    ) as client:
        with pytest.raises(ProviderError):
            await client.generate(prompt="test")
    assert calls == ["t8star"]


async def test_environment_override_disables_relay(monkeypatch):
    calls = []

    def t8(request):
        calls.append("t8star")
        return httpx.Response(503)

    monkeypatch.setenv("GD_PROVIDER_RELAY_ENABLED", "0")
    async with GPTImageClient(
        routing_config(),
        transports={
            "relay": httpx.MockTransport(lambda request: httpx.Response(200, json={"task_id": "should-not-run"})),
            "t8star": httpx.MockTransport(t8),
        },
    ) as client:
        with pytest.raises(ProviderError):
            await client.generate(prompt="test")
    assert calls == ["t8star"]


async def test_disabled_provider_rejected_when_explicit():
    async with GPTImageClient(
        routing_config(enabled={"relay": False}),
        transports={"relay": httpx.MockTransport(lambda request: httpx.Response(200))},
    ) as client:
        with pytest.raises(ConfigError):
            await client.generate(prompt="test", provider="relay")


async def test_all_disabled_reports_no_provider():
    async with GPTImageClient(routing_config(enabled={"relay": False, "t8star": False})) as client:
        with pytest.raises(ValidationError):
            await client.generate(prompt="test")


class FailingMedia:
    """Downloader stub whose delivery stage raises a provider-family timeout."""

    async def prepare(self, **_kwargs):
        raise TaskTimeoutError("Task waiting budget exhausted", provider="relay", stage="media")

    async def aclose(self):
        return None


async def test_media_stage_timeout_never_falls_back():
    calls = []

    def relay(request):
        calls.append("relay")
        return httpx.Response(200, json={"data": [{"url": "https://media.example.com/out.png"}]})

    def t8(request):
        calls.append("t8star")
        pytest.fail("must not fall back after a media-stage failure")

    client = GPTImageClient(
        routing_config(),
        transports={"relay": httpx.MockTransport(relay), "t8star": httpx.MockTransport(t8)},
    )
    async with client:
        await client._media.aclose()
        client._media = FailingMedia()
        client._media_closed = True
        with pytest.raises(TaskTimeoutError):
            await client.generate(prompt="test")
    assert calls == ["relay"]


async def test_media_download_failure_is_not_wrapped():
    def relay(request):
        return httpx.Response(200, json={"data": [{"b64_json": "not-valid-base64"}]})

    async with GPTImageClient(
        routing_config(), transports={"relay": httpx.MockTransport(relay)}
    ) as client:
        with pytest.raises(MediaError):
            await client.generate(prompt="test")


async def test_shared_media_downloader_is_closed():
    client = GPTImageClient(routing_config())
    provider = client._client("relay", "flare", "1k")
    assert provider._runtime._media is client._media
    assert not client._media._http.is_closed
    await client.aclose()
    assert client._media._http.is_closed


@pytest.mark.parametrize(
    "operation", ["generate", "edit"]
)
@pytest.mark.parametrize(
    "ratio,size",
    [
        ("1:1", "1024x1024"),
        ("3:4", "1024x1360"),
        ("16:9", "1536x864"),
        ("4:3", "1360x1024"),
        ("9:16", "864x1536"),
        ("2:3", "1024x1536"),
        ("3:2", "1536x1024"),
        ("21:9", "1792x768"),
    ],
)
async def test_ratio_mapping(operation, ratio, size, tmp_path, png):
    image = tmp_path / "input.png"
    image.write_bytes(png)

    def handle(request):
        if operation == "generate":
            assert json.loads(request.content)["size"] == size
            assert json.loads(request.content)["prompt"] == f"生图尺寸比例：{ratio}。\ntest"
        else:
            assert b'name="size"' in request.content
            assert size.encode() in request.content
            assert f"生图尺寸比例：{ratio}。\ntest".encode() in request.content
        return httpx.Response(503)

    async with GPTImageClient(
        routing_config(), transports={"t8star": httpx.MockTransport(handle)}
    ) as client:
        options = {"images": [image]} if operation == "edit" else {}
        with pytest.raises(ProviderError):
            await getattr(client, operation)(prompt="test", provider="t8star", aspect_ratio=ratio, **options)
        with pytest.raises(ValidationError):
            await getattr(client, operation)(prompt="test", aspect_ratio="100:1", **options)


@pytest.mark.parametrize("resolution,expected", [("1k", "1536x864"), ("2k", "3072x1728")])
async def test_ratio_resolution_mapping(resolution, expected):
    def handle(request):
        assert json.loads(request.content)["size"] == expected
        return httpx.Response(503)

    async with GPTImageClient(
        routing_config(), transports={"t8star": httpx.MockTransport(handle)}
    ) as client:
        with pytest.raises(ProviderError):
            await client.generate(prompt="test", resolution=resolution, aspect_ratio="16:9", provider="t8star")


@pytest.mark.parametrize("ratio", [None, [], {}, 16])
async def test_invalid_ratio_type_rejected_before_request(ratio):
    async with GPTImageClient(routing_config()) as client:
        with pytest.raises(ValidationError):
            await client.generate(prompt="test", aspect_ratio=ratio)


@pytest.mark.parametrize("operation", ["generate", "edit"])
@pytest.mark.parametrize(
    "configured,explicit,expected", [(None, None, "jpeg"), ("webp", None, "webp"), ("png", "jpg", "jpeg"), ("jpg", "png", "png")]
)
async def test_output_format_default_and_override(operation, configured, explicit, expected):
    from unittest.mock import AsyncMock

    data = {} if configured is None else {"image": {"output_format": configured}}
    client = GPTImageClient(Config(data))
    provider = AsyncMock()
    client._client = lambda *args: provider
    options = {"prompt": "test", "provider": "t8star"}
    if operation == "edit":
        options["images"] = ["test.png"]
    if explicit is not None:
        options["output_format"] = explicit
    await getattr(client, operation)(**options)
    await client.aclose()
    assert getattr(provider, operation).call_args.kwargs["output_format"] == expected


async def test_output_format_rejects_unsupported_before_submission():
    client = GPTImageClient(Config({}))
    try:
        with pytest.raises(ValidationError):
            await client.generate(prompt="test", output_format="gif")
    finally:
        await client.aclose()
