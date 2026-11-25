# 模块：回归测试 test_runninghub
# 业务：验证对应模块的核心行为，防止后续改动回退。
import base64
import json

import httpx
import pytest

from gd_image import (
    LocalMedia,
    NodeInput,
    NoMatchingOutputError,
    ProviderProtocolError,
    RunningHubClient,
    UploadedMedia,
    ValidationError,
)


async def test_upload_create_query_and_dedup(config, storage, tmp_path, png):
    image = tmp_path / "input.png"
    image.write_bytes(png)
    calls = []
    nodes = [
        NodeInput("10", "image", LocalMedia(image)),
        NodeInput("11", "image", LocalMedia(image)),
        NodeInput("20", "text", "test"),
        NodeInput("30", "seed", 123),
        NodeInput("40", "image", UploadedMedia("openapi/existing.png")),
    ]

    def handle(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/binary"):
            assert request.headers["authorization"] == "Bearer test-key"
            assert b'name="file"' in request.content
            return httpx.Response(
                200, json={"code": 0, "data": {"fileName": "openapi/input.png", "download_url": "wrong"}}
            )
        if request.url.path.endswith("/create"):
            assert "authorization" not in request.headers
            body = json.loads(request.content)
            assert body["apiKey"] == "test-key"
            assert (
                body["nodeInfoList"][0]["fieldValue"]
                == body["nodeInfoList"][1]["fieldValue"]
                == "openapi/input.png"
            )
            assert body["nodeInfoList"][3]["fieldValue"] == 123
            return httpx.Response(
                200, json={"code": 0, "data": {"taskId": 1234567890123456789, "taskStatus": "QUEUED"}}
            )
        assert request.headers["authorization"] == "Bearer test-key"
        assert json.loads(request.content)["taskId"] == "1234567890123456789"
        if len(calls) == 3:
            return httpx.Response(
                200, json={"taskId": "1234567890123456789", "status": "RUNNING", "results": None}
            )
        return httpx.Response(
            200,
            json={
                "taskId": "1234567890123456789",
                "status": "SUCCESS",
                "results": [{"url": "https://media.example.com/image", "outputType": "png"}],
            },
        )

    async def download(url, destination, call=None):
        destination.write_bytes(png)

    storage.download = download
    async with RunningHubClient(config, storage=storage, transport=httpx.MockTransport(handle)) as client:
        result = await client.run_workflow("workflow", nodes, output_formats=[".PNG", "png"])
    assert len(result.assets) == 1 and len(calls) == 4
    assert isinstance(nodes[0].value, LocalMedia)


@pytest.mark.parametrize("formats", [[], ["image/png"], ["../png"], [""]])
async def test_invalid_formats(config, storage, formats):
    async with RunningHubClient(config, storage=storage) as client:
        with pytest.raises(ValidationError):
            await client.run_workflow("workflow", [], output_formats=formats)


async def test_no_matching_output(config, storage, png):
    from gd_image._http import Call
    from gd_image._runtime import Runtime

    runtime = Runtime(config, "runninghub", storage=storage)
    call = Call("runninghub", 2)
    call.task_id = "task"
    try:
        with pytest.raises(NoMatchingOutputError) as error:
            await runtime.deliver(
                [{"b64_json": base64.b64encode(png).decode(), "outputType": "mp4"}], call, formats=["mp4"]
            )
        assert error.value.discovered_formats == ["png"]
    finally:
        await runtime.close()


async def test_mismatched_query_id(config, storage):
    def handle(request):
        return httpx.Response(
            200,
            json={"code": 0, "data": {"taskId": "first", "taskStatus": "RUNNING"}}
            if request.url.path.endswith("create")
            else {"taskId": "other", "status": "RUNNING"},
        )

    async with RunningHubClient(config, storage=storage, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ProviderProtocolError):
            await client.run_workflow("workflow", [])


@pytest.mark.parametrize(
    "status,results", [("SUCCESS", []), ("SUCCESS", [{"outputType": "png"}]), ("unknown", None)]
)
async def test_invalid_terminal_responses(config, storage, status, results):
    def handle(request):
        return httpx.Response(
            200,
            json={"code": 0, "data": {"taskId": "task", "taskStatus": "RUNNING"}}
            if request.url.path.endswith("create")
            else {"taskId": "task", "status": status, "results": results},
        )

    async with RunningHubClient(config, storage=storage, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ProviderProtocolError):
            await client.run_workflow("workflow", [])


async def test_duplicate_nodes_fail_before_upload(config, storage):
    async with RunningHubClient(config, storage=storage) as client:
        with pytest.raises(ValidationError):
            await client.run_workflow("workflow", [NodeInput("1", "seed", 1), NodeInput("1", "seed", 2)])


async def test_failed_task_safe_error(config, storage):
    from gd_image import ProviderError

    def handle(request):
        return httpx.Response(
            200,
            json={"code": 0, "data": {"taskId": "task", "taskStatus": "RUNNING"}}
            if request.url.path.endswith("create")
            else {"taskId": "task", "status": "FAILED", "errorCode": "1000", "errorMessage": "secret-url"},
        )

    async with RunningHubClient(config, storage=storage, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ProviderError) as caught:
            await client.run_workflow("workflow", [])
    assert caught.value.code == "1000" and "secret-url" not in str(caught.value)
