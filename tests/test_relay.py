# 模块：回归测试 test_relay
# 业务：验证对应模块的核心行为，防止后续改动回退。
import asyncio
import base64
import json

import httpx
import pytest

from gd_image import (
    Config,
    MediaError,
    ProviderProtocolError,
    RelayClient,
    SubmissionUnknownError,
    TaskTimeoutError,
    ValidationError,
)


async def test_generate_and_in_memory_asset(config, png):
    def handle(request):
        assert request.url.path == "/v1/images/generations"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body == {
            "model": "gpt-image-2.6",
            "prompt": "test",
            "n": 1,
            "size": "auto",
            "quality": "medium",
            "output_format": "png",
            "background": "transparent",
        }
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png).decode()}]})

    async with RelayClient(config, transport=httpx.MockTransport(handle)) as client:
        result = await client.generate(prompt="test", background="transparent")
    assert result.provider == "relay" and result.task_id is None
    asset = result.assets[0]
    assert asset.data == png
    assert (asset.mime_type, asset.format, asset.size) == ("image/png", "png", len(png))
    assert asset.open_stream().read() == png
    assert b"".join(asset.iter_bytes(8)) == png
    assert result.metadata == {}


async def test_edit_multipart(config, tmp_path, png):
    image = tmp_path / "input.png"
    image.write_bytes(png)

    def handle(request):
        assert request.url.path == "/v1/images/edits"
        assert request.content.count(b'name="image[]"') == 2
        assert request.content.count(b'name="mask"') == 1
        assert b'name="input_fidelity"' in request.content
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png).decode()}]})

    async with RelayClient(config, transport=httpx.MockTransport(handle)) as client:
        result = await client.edit(
            prompt="test", images=[image, image], mask=image, input_fidelity="high"
        )
    assert result.assets[0].data == png


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n": True},
        {"n": 2},
        {"background": "transparent", "output_format": "jpeg"},
        {"output_compression": -1},
        {"size": "0x20"},
    ],
)
async def test_validation_before_request(config, kwargs):
    def forbidden(request):
        pytest.fail("invalid input reached provider")

    async with RelayClient(config, transport=httpx.MockTransport(forbidden)) as client:
        with pytest.raises(ValidationError):
            await client.generate(prompt="test", **kwargs)


async def test_submission_never_retried(config):
    calls = []

    def fail(request):
        calls.append(request)
        raise httpx.ReadError("secret-response")

    async with RelayClient(config, transport=httpx.MockTransport(fail)) as client:
        with pytest.raises(SubmissionUnknownError) as error:
            await client.generate(prompt="test")
    assert len(calls) == 1 and "secret-response" not in str(error.value)


async def test_partial_media_failure_keeps_completed_assets(config, png):
    body = {"data": [{"b64_json": base64.b64encode(png).decode()}, {"b64_json": "invalid"}]}
    async with RelayClient(
        config, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    ) as client:
        with pytest.raises(MediaError) as error:
            await client.generate(prompt="test")
    assert len(error.value.completed_assets) == 1
    assert error.value.completed_assets[0].data == png
    assert error.value.failed_index == 1
    assert (error.value.provider, error.value.stage) == ("relay", "media")


async def test_total_timeout_and_cancellation():
    config = Config(
        {"relay": {"base_url": "https://example.com/v1", "api_key": "test", "timeout_seconds": 0.02}}
    )

    async def slow(request):
        await asyncio.sleep(10)

    async with RelayClient(config, transport=httpx.MockTransport(slow)) as client:
        with pytest.raises(TaskTimeoutError) as error:
            await client.generate(prompt="test")
        assert error.value.stage == "submit"
        task = asyncio.create_task(client.generate(prompt="test"))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


async def test_format_mismatch(config, png, caplog):
    response = {"data": [{"b64_json": base64.b64encode(png).decode()}]}
    async with RelayClient(
        config, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=response))
    ) as client:
        result = await client.generate(prompt="test", output_format="jpeg")
        assert result.assets[0].mime_type == "image/png"
        assert "received png" in result.metadata["warnings"][0]
        assert "Output format mismatch" in caplog.text
        with pytest.raises(MediaError):
            await client.generate(prompt="test", output_format="webp")


async def test_empty_output_protocol_error(config):
    async with RelayClient(
        config, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []}))
    ) as client:
        with pytest.raises(ProviderProtocolError):
            await client.generate(prompt="test")


async def test_malformed_url_with_base64(config, png):
    body = {"data": [{"url": {"bad": True}, "b64_json": base64.b64encode(png).decode()}]}
    async with RelayClient(
        config, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    ) as client:
        with pytest.raises(ProviderProtocolError):
            await client.generate(prompt="test")


@pytest.mark.parametrize("operation", ["generate", "edit"])
@pytest.mark.parametrize("fmt", ["jpeg", "webp"])
async def test_official_encoding_fields_on_wire(config, png, tmp_path, operation, fmt):
    from io import BytesIO

    from PIL import Image

    output = BytesIO()
    Image.new("RGB", (3, 2)).save(output, format="JPEG" if fmt == "jpeg" else "WEBP")
    image = tmp_path / "reference.png"
    image.write_bytes(png)

    def handle(request):
        if operation == "generate":
            body = json.loads(request.content)
            assert body["output_format"] == fmt and body["output_compression"] == 80
            assert "response_format" not in body
        else:
            assert f'name="output_format"\r\n\r\n{fmt}'.encode() in request.content
            assert b'name="output_compression"\r\n\r\n80' in request.content
            assert b'name="response_format"' not in request.content
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(output.getvalue()).decode()}]}
        )

    async with RelayClient(config, transport=httpx.MockTransport(handle)) as client:
        options = {"prompt": "test", "output_format": fmt, "output_compression": 80}
        if operation == "edit":
            options["images"] = [image]
        result = await getattr(client, operation)(**options)
        assert result.assets[0].mime_type == ("image/jpeg" if fmt == "jpeg" else "image/webp")


@pytest.mark.parametrize("operation", ["generate", "edit"])
async def test_png_does_not_accept_output_compression(config, operation):
    def forbidden(request):
        pytest.fail("must reject before network")

    async with RelayClient(config, transport=httpx.MockTransport(forbidden)) as client:
        options = {"prompt": "test", "output_format": "png", "output_compression": 80}
        if operation == "edit":
            options["images"] = []
        with pytest.raises(ValidationError, match="requires jpeg or webp"):
            await getattr(client, operation)(**options)
