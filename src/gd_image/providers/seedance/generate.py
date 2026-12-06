# 模块：SDK seedance generate
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
import asyncio
from pathlib import Path

from ..._http import Call, budget, object_data, request_json, task_id
from ..._runtime import nonempty
from ...errors import ProviderError, ProviderProtocolError, ValidationError

SUCCESS = ("SUCCESS",)
FAILURE = ("FAILURE", "FAILED", "CANCELLED", "CANCELED", "ERROR")
PENDING = ("NOT_START", "SUBMITTED", "QUEUED", "IN_PROGRESS", "PROCESSING", "RUNNING")
FORMATS = ("png", "jpeg", "webp", "gif")
SIZES = ("auto", "1:1", "3:2", "2:3", "3:4", "4:3", "16:9", "9:16", "21:9")
MAX_IMAGES = 16
NANO_BANANA = "zhenzhen-image-nb-2.1-lowprice"


def success(body, call):
    # Seedance 的提交接口可能返回裸任务对象，查询接口则包一层 code/data。
    if "code" in body and body.get("code") not in (0, "success", True):
        code = body.get("code")
        if code == "insufficient_user_quota":
            raise ProviderError("Seedance account quota is insufficient", code=code, **call.details())
        raise ProviderError("Seedance rejected request", code=code, **call.details())
    return body


def payload(prompt, model, resolution, aspect_ratio, output_format, images=None):
    nonempty(prompt, "prompt")
    nonempty(model, "model")
    if model == NANO_BANANA:
        if resolution not in ("1k", "2k"):
            raise ValidationError("resolution must be 1k or 2k")
        if output_format == "gif":
            raise ValidationError("Nano Banana does not support GIF")
        if not isinstance(aspect_ratio, str) or aspect_ratio not in SIZES:
            raise ValidationError("Unsupported aspect_ratio")
        if images and len(images) > 14:
            raise ValidationError("Nano Banana supports at most 14 images")
        # Nano Banana 不接受 output_format/quality，格式由上游决定。
        body = {"model": model, "prompt": prompt, "n": 1, "size": aspect_ratio, "metadata": {"resolution": resolution}}
        if images:
            body["images"] = images
        return body
    output_format = "jpeg" if output_format == "jpg" else output_format
    if resolution not in ("1k", "2k"):
        raise ValidationError("resolution must be 1k or 2k")
    if output_format not in FORMATS:
        raise ValidationError("output_format must be png, jpeg, webp or gif")
    if not isinstance(aspect_ratio, str) or aspect_ratio not in SIZES:
        raise ValidationError("Unsupported aspect_ratio")
    if output_format == "gif" and aspect_ratio != "auto":
        raise ValidationError("GIF requires auto size")
    if images and output_format == "gif":
        raise ValidationError("GIF supports text-to-image only")
    body = {
        "model": model,
        "prompt": prompt,
        "quality": "high",
        "output_format": output_format,
        "resolution": resolution,
        "n": 1,
    }
    if aspect_ratio != "auto":
        body["size"] = aspect_ratio
    if images:
        body["images"] = images
    return body


async def upload_images(runtime, images, call):
    if not isinstance(images, list) or not 1 <= len(images) <= MAX_IMAGES:
        raise ValidationError("images must contain 1–16 local paths or URLs")
    urls = []
    for image in images:
        if isinstance(image, str) and image.startswith(("http://", "https://")):
            urls.append(image)
            continue
        path = Path(image)
        if not path.is_file():
            raise ValidationError("Input media must be readable regular files")
        call.stage = "upload_input"
        with path.open("rb") as handle:  # noqa: ASYNC230 - 上传句柄必须保持打开到请求结束
            body = await request_json(
                runtime.http,
                "POST",
                runtime.endpoint("/v1/files/upload"),
                call,
                retry_rejected_429=True,
                headers=runtime.auth,
                files=[("file", (path.name, handle, "application/octet-stream"))],
            )
        record = body.get("data") if isinstance(body.get("data"), dict) else body
        url = record.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ProviderProtocolError("Seedance upload has no usable URL", **call.details())
        urls.append(url)
    return urls


async def generate(runtime, *, prompt, model, resolution, aspect_ratio, output_format, images=None):
    call = Call("seedance", runtime.settings["timeout_seconds"])
    async with budget(call):
        image_urls = await upload_images(runtime, images, call) if images else None
        model = model or runtime.settings["model"]
        body = payload(prompt, model, resolution, aspect_ratio, output_format, image_urls)
        call.stage = "submit"
        submitted = success(
            await request_json(
                runtime.http,
                "POST",
                runtime.endpoint("/v1/image/generations"),
                call,
                submission=True,
                headers=runtime.auth,
                json=body,
            ),
            call,
        )
        data = submitted.get("data") if isinstance(submitted.get("data"), dict) else submitted
        run_id = task_id(data.get("task_id") or data.get("id"), call)
        call.task_id = run_id
        while True:
            call.stage = "poll"
            info = success(
                await request_json(
                    runtime.http,
                    "GET",
                    runtime.endpoint(f"/v1/image/generations/{run_id}"),
                    call,
                    retry=True,
                    headers=runtime.auth,
                ),
                call,
            )
            record = object_data(info.get("data"), call)
            status = record.get("status")
            status = status.upper() if isinstance(status, str) else status
            if status in SUCCESS:
                result_url = record.get("result_url")
                if not isinstance(result_url, str) or not result_url:
                    content = record.get("data")
                    content = content.get("content") if isinstance(content, dict) else None
                    result_url = content.get("image_url") if isinstance(content, dict) else None
                if not isinstance(result_url, str) or not result_url:
                    raise ProviderProtocolError("Seedance task succeeded without image output", **call.details())
                # lowprice 可能忽略静态格式参数并返回 PNG；静态图保留实际格式，GIF 仍严格校验。
                static = output_format in ("png", "jpg", "jpeg", "webp")
                return await runtime.deliver(
                    [{"url": result_url}],
                    call,
                    formats=None if static else [output_format],
                    expected=None if model == NANO_BANANA else output_format,
                )
            if status in FAILURE:
                raise ProviderError("Seedance task failed", **call.details())
            if status not in PENDING:
                raise ProviderProtocolError(f"Unknown Seedance task status: {status!r}", **call.details())
            await asyncio.sleep(runtime.settings["poll_interval_seconds"])
