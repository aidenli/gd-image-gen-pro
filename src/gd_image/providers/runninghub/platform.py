# 模块：SDK runninghub platform
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
import asyncio

from ..._http import object_data, request_json, task_id
from ...errors import ProviderError, ProviderProtocolError


def success(body, call):
    if type(body.get("code")) is not int or body["code"] != 0:
        code = body.get("code") if type(body.get("code")) is int else None
        raise ProviderError("RunningHub rejected request", code=code, **call.details())
    return object_data(body.get("data"), call)


async def submit(runtime, call, workflow_id, nodes):
    # 创建接口使用 JSON 内 apiKey；V2 查询使用 Bearer 鉴权，两者协议不可混用。
    call.stage = "submit"
    body = await request_json(
        runtime.http,
        "POST",
        runtime.endpoint("/task/openapi/create"),
        call,
        submission=True,
        json={"apiKey": runtime.settings["api_key"], "workflowId": workflow_id, "nodeInfoList": nodes},
    )
    data = success(body, call)
    call.task_id = task_id(data.get("taskId"), call)
    status = data.get("taskStatus")
    if status == "FAILED":
        raise ProviderError("RunningHub task failed at creation", **call.details())
    if status not in ("CREATE", "QUEUED", "RUNNING", "SUCCESS"):
        raise ProviderProtocolError("Unknown RunningHub creation status", **call.details())


async def poll(runtime, call):
    call.stage = "poll"
    # 查询虽为 POST，但只读取任务状态，可重试暂时性 HTTP 故障。
    while True:
        body = await request_json(
            runtime.http,
            "POST",
            runtime.endpoint("/openapi/v2/query"),
            call,
            retry=True,
            headers=runtime.auth,
            json={"taskId": call.task_id},
        )
        # V2 使用根级 taskId/status/results，不套用创建接口的 code/data 结构。
        # 返回的任务 ID 必须与本次提交一致，避免交付其他任务的结果。
        if task_id(body.get("taskId"), call) != call.task_id:
            raise ProviderProtocolError("Query task ID mismatch", **call.details())
        status = body.get("status")
        if status == "SUCCESS":
            results = body.get("results")
            if (
                not isinstance(results, list)
                or not results
                or any(
                    not isinstance(item, dict) or not isinstance(item.get("url"), str) or not item["url"]
                    for item in results
                )
            ):
                raise ProviderProtocolError("Invalid RunningHub results", **call.details())
            return results
        if status == "FAILED":
            code = body.get("errorCode")
            code = code if isinstance(code, str) and code.isdigit() and len(code) < 16 else None
            raise ProviderError(
                "RunningHub task failed; inspect task in platform console", code=code, **call.details()
            )
        if status not in ("CREATE", "QUEUED", "RUNNING"):
            raise ProviderProtocolError("Unknown RunningHub query status", **call.details())
        await asyncio.sleep(runtime.settings["poll_interval_seconds"])
