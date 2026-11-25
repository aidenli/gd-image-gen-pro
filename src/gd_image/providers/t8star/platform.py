# 模块：SDK t8star platform
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
import asyncio
import mimetypes
from contextlib import ExitStack
from urllib.parse import quote

from ..._http import object_data, request_json, task_id
from ..._runtime import nonempty
from ...errors import ProviderError, ProviderProtocolError, ValidationError


def payload(runtime, prompt, model, size=None, n=1, output_format=None):
    if type(n) is not int or n < 1:
        raise ValidationError("n must be a positive integer")
    body = {
        "prompt": nonempty(prompt, "prompt"),
        "model": nonempty(model if model is not None else runtime.settings["model"], "model"),
        "n": n,
    }
    if size is not None:
        body["size"] = nonempty(size, "size")
    if output_format is not None:
        if output_format not in ("jpg", "jpeg", "png", "webp"):
            raise ValidationError("Unsupported output_format")
        body["output_format"] = "jpeg" if output_format == "jpg" else output_format
    return body


def check_code(body, call):
    # 查询要求 code="success"；提交仅在兼容旧 code/data 响应结构时复用此校验。
    if body.get("code") != "success":
        raise ProviderError("t8star did not report success", **call.details())


async def submit(runtime, call, body, images=None):
    call.stage = "submit"
    # async=true 只提交任务，拿到 ID 后再轮询；提交失败不进行自动重发。
    common = {"submission": True, "headers": runtime.auth, "params": {"async": "true"}}
    if images is None:
        response = await request_json(
            runtime.http, "POST", runtime.endpoint("/images/generations"), call, json=body, **common
        )
    else:
        with ExitStack() as stack:
            # shortcut: 多图暂按重复 image 字段发送，仍需真实多图联调确认平台协议。
            multipart = [
                (
                    "image",
                    (
                        p.name,
                        stack.enter_context(p.open("rb")),
                        mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                    ),
                )
                for p in images
            ]
            response = await request_json(
                runtime.http,
                "POST",
                runtime.endpoint("/images/edits"),
                call,
                data=body,
                files=multipart,
                **common,
            )
    # 实测提交返回根级 task_id，同时兼容旧 code/data 结构；不从其他字段猜测 ID。
    if "task_id" in response:
        call.task_id = task_id(response["task_id"], call)
    else:
        check_code(response, call)
        call.task_id = task_id(response.get("data"), call)


async def poll(runtime, call):
    call.stage = "poll"
    while True:
        body = await request_json(
            runtime.http,
            "GET",
            runtime.endpoint("/images/tasks/" + quote(call.task_id, safe="")),
            call,
            retry=True,
            headers=runtime.auth,
        )
        check_code(body, call)
        data = object_data(body.get("data"), call)
        # 必须核对查询返回的任务身份，防止将其他任务的成品交给当前调用者。
        if task_id(data.get("task_id"), call) != call.task_id:
            raise ProviderProtocolError("Query task ID mismatch", **call.details())
        status = data.get("status")
        if status == "SUCCESS":
            return object_data(data.get("data"), call).get("data")
        if status == "FAILURE":
            raise ProviderError("t8star task failed; inspect task in platform console", **call.details())
        # NOT_START 是实测排队状态。未知状态立即报协议错误，避免无限等待或误判成功。
        if status not in ("NOT_START", "IN_PROGRESS"):
            # 仅允许短 ASCII 状态码进入异常，不回传可能含敏感信息的任意平台原文。
            safe_status = (
                status
                if isinstance(status, str)
                and status.isascii()
                and status.replace("_", "").isalnum()
                and len(status) <= 40
                else None
            )
            raise ProviderProtocolError("Unknown t8star task status", code=safe_status, **call.details())
        await asyncio.sleep(runtime.settings["poll_interval_seconds"])
