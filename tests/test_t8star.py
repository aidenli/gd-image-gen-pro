# 模块：回归测试 test_t8star
# 业务：验证对应模块的核心行为，防止后续改动回退。
import base64

import httpx
import pytest

from gd_image import ProviderError, ProviderProtocolError, T8StarClient


async def test_live_root_task_id_contract(config, png):
    def handle(request):
        if request.method == "POST":
            return httpx.Response(200, json={"task_id": "live-shape"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {
                    "task_id": "live-shape",
                    "status": "SUCCESS",
                    "data": {"data": [{"b64_json": base64.b64encode(png).decode()}]},
                },
            },
        )

    async with T8StarClient(config, transport=httpx.MockTransport(handle)) as client:
        result = await client.generate(prompt="test")
    assert result.task_id == "live-shape"
    assert result.assets[0].data == png and result.assets[0].mime_type == "image/png"


@pytest.mark.parametrize("pending_status", ["NOT_START", "IN_PROGRESS"])
async def test_generate_poll_nested_result(config, png, pending_status):
    calls = []

    def handle(request):
        calls.append(request)
        if request.method == "POST":
            assert request.url.params["async"] == "true"
            return httpx.Response(200, json={"code": "success", "data": "task-1"})
        data = {"task_id": "task-1", "status": pending_status}
        if len(calls) > 2:
            data.update(status="SUCCESS", data={"data": [{"b64_json": base64.b64encode(png).decode()}]})
        return httpx.Response(200, json={"code": "success", "data": data})

    async with T8StarClient(config, transport=httpx.MockTransport(handle)) as client:
        result = await client.generate(prompt="test")
    assert result.task_id == "task-1" and len(calls) == 3
    assert result.assets[0].format == "png"


@pytest.mark.parametrize("status,error", [("FAILURE", ProviderError), ("UNKNOWN", ProviderProtocolError)])
async def test_status_errors(config, status, error):
    def handle(request):
        data = "task-1" if request.method == "POST" else {"task_id": "task-1", "status": status}
        return httpx.Response(200, json={"code": "success", "data": data})

    async with T8StarClient(config, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(error) as caught:
            await client.generate(prompt="test")
    assert caught.value.task_id == "task-1"


async def test_edit_assumed_contract(config, tmp_path, png):
    """An explicit adapter assumption, NOT a live platform fixture."""
    image = tmp_path / "image.png"
    image.write_bytes(png)

    def handle(request):
        if request.method == "POST":
            assert request.content.count(b'name="image"') == 2
            assert b'name="n"' not in request.content
            return httpx.Response(200, json={"code": "success", "data": "edit-task"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {
                    "task_id": "edit-task",
                    "status": "SUCCESS",
                    "data": {"data": [{"url": "", "b64_json": base64.b64encode(png).decode()}]},
                },
            },
        )

    async with T8StarClient(config, transport=httpx.MockTransport(handle)) as client:
        result = await client.edit(prompt="test", images=[image, image])
    assert result.task_id == "edit-task" and result.assets[0].data == png


@pytest.mark.parametrize("operation", ["generate", "edit"])
async def test_explicit_format_reaches_submission(config, png, tmp_path, operation):
    import json

    image = tmp_path / "input.png"
    image.write_bytes(png)

    def handle(request):
        if request.method == "POST":
            if operation == "generate":
                assert json.loads(request.content)["output_format"] == "png"
            else:
                assert b'name="output_format"\r\n\r\npng' in request.content
            return httpx.Response(200, json={"task_id": "format-test"})
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {
                    "task_id": "format-test",
                    "status": "SUCCESS",
                    "data": {"data": [{"b64_json": base64.b64encode(png).decode()}]},
                },
            },
        )

    async with T8StarClient(config, transport=httpx.MockTransport(handle)) as client:
        args = {"prompt": "test", "output_format": "png"}
        if operation == "edit":
            args["images"] = [image]
        result = await getattr(client, operation)(**args)
        assert result.assets[0].mime_type == "image/png"
