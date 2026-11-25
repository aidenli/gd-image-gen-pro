# 模块：异步 HTTP 基础
# 业务：统一超时、重试、响应解析与错误归一化。
import asyncio
import math
import random
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from .errors import ProviderError, ProviderProtocolError, SubmissionUnknownError, TaskTimeoutError


# 单次平台调用的共享上下文：上传、提交、轮询、下载和转存都使用同一截止时间。
class Call:
    def __init__(self, provider, seconds):
        self.provider = provider
        # 单调时钟不受系统校时影响；阶段切换和重试不能重置预算。
        self.deadline = time.monotonic() + seconds
        self.task_id = None
        self.stage = "prepare"

    def remaining(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TaskTimeoutError("Task waiting budget exhausted", **self.details())
        return remaining

    def details(self):
        return {"provider": self.provider, "task_id": self.task_id, "stage": self.stage}


@asynccontextmanager
async def budget(call):
    # 外层限制整个异步流程，也覆盖退避和轮询睡眠；取消本地等待不等于取消上游任务。
    try:
        async with asyncio.timeout(call.remaining()):
            yield call
    except TimeoutError:
        raise TaskTimeoutError(
            "Task waiting budget exhausted; upstream may still run", **call.details()
        ) from None


def retry_delay(response, attempt):
    # 优先尊重 Retry-After 的秒数或 HTTP 日期；缺失/无效时使用指数退避和少量抖动。
    value = response.headers.get("Retry-After") if response is not None else None
    if value:
        try:
            seconds = float(value)
            if math.isfinite(seconds):
                return max(0, seconds)
        except ValueError:
            try:
                return max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return 2**attempt + random.uniform(0, 0.2)


async def request_json(
    http, method, url, call, *, retry=False, submission=False, retry_rejected_429=False, **kwargs
):
    # 查询可重试暂时性故障；收费提交默认只尝试一次，仅显式拒绝的 429 可单独放行。
    # 三次指总尝试次数（首次加两次重试），所有等待仍受外层 budget 约束。
    attempts = 3 if retry or retry_rejected_429 else 1
    file_positions = []
    # multipart 文件在首次发送后已被读到末尾，重试前必须恢复原始位置。
    if retry_rejected_429:
        for _, item in kwargs.get("files", []):
            stream = item[1]
            file_positions.append((stream, stream.tell()))
    for attempt in range(attempts):
        if attempt:
            for stream, position in file_positions:
                stream.seek(position)
        response = None
        try:
            response = await http.request(method, url, timeout=call.remaining(), **kwargs)
        except httpx.TransportError:
            # 断网不能证明平台没有接单，盲目重发可能重复计费，必须报告“提交结果未知”。
            if submission:
                raise SubmissionUnknownError(
                    "Submission outcome unknown; not retried", **call.details()
                ) from None
            if attempt + 1 == attempts:
                raise ProviderError("Platform transport failed", **call.details()) from None
        else:
            can_retry = (retry and response.status_code in (429, 500, 502, 503, 504)) or (
                retry_rejected_429 and response.status_code == 429
            )
            if not can_retry or attempt + 1 == attempts:
                if not 200 <= response.status_code < 300:
                    raise ProviderError(
                        "Platform HTTP request failed", code=response.status_code, **call.details()
                    )
                try:
                    body = response.json()
                except ValueError:
                    raise ProviderProtocolError("Platform returned invalid JSON", **call.details()) from None
                if not isinstance(body, dict):
                    raise ProviderProtocolError("Expected platform response object", **call.details())
                return body
        await asyncio.sleep(retry_delay(response, attempt))


def object_data(value, call):
    if not isinstance(value, dict):
        raise ProviderProtocolError("Expected response object", **call.details())
    return value


def task_id(value, call):
    # 只接受正整数或受限字符的字符串，不把任意响应对象、URL 或原始错误当作任务 ID。
    # 使用 type 而非 isinstance 排除 bool，因为 Python 的 bool 是 int 子类。
    if type(value) is int and value > 0:
        return str(value)
    if (
        isinstance(value, str)
        and value.strip()
        and len(value) <= 256
        and all(c.isalnum() or c in "-_" for c in value)
    ):
        return value
    raise ProviderProtocolError("Invalid task ID", **call.details())
