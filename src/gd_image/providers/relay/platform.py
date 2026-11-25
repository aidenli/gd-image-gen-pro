# 模块：SDK relay platform
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
import mimetypes
import re
from contextlib import ExitStack

from ..._http import request_json
from ..._runtime import nonempty
from ...errors import ValidationError


def payload(
    runtime,
    *,
    prompt,
    model=None,
    size=None,
    n=1,
    quality="medium",
    output_format="png",
    output_compression=None,
    background=None,
):
    # 在产生收费请求前验证中转站支持的参数组合，不能把通用接口能力当作本平台能力。
    if type(n) is not int or n != 1:
        raise ValidationError("Relay currently requires n=1")
    if quality not in ("low", "medium", "high", "auto") or output_format not in ("png", "jpeg", "webp"):
        raise ValidationError("Invalid quality or output format")
    size = "auto" if size is None else size
    if not isinstance(size, str) or not re.fullmatch(r"auto|[1-9][0-9]*x[1-9][0-9]*", size):
        raise ValidationError("size must be auto or WIDTHxHEIGHT")
    if background not in (None, "transparent", "opaque", "auto"):
        raise ValidationError("Invalid background")
    # JPEG 不支持透明通道，提前拒绝无法满足的请求，而不是等待交付时才失败。
    if background == "transparent" and output_format == "jpeg":
        raise ValidationError("JPEG cannot have a transparent background")
    if output_compression is not None and (
        type(output_compression) is not int or not 0 <= output_compression <= 100
    ):
        raise ValidationError("output_compression must be an integer between 0 and 100")
    if output_compression is not None and output_format not in ("jpeg", "webp"):
        raise ValidationError("output_compression requires jpeg or webp output_format")
    result = {
        "prompt": nonempty(prompt, "prompt"),
        "model": nonempty(model if model is not None else runtime.settings["model"], "model"),
        "size": size,
        "n": n,
        "quality": quality,
        "output_format": output_format,
    }
    if background is not None:
        result["background"] = background
    if output_compression is not None:
        result["output_compression"] = output_compression
    return result


async def submit(runtime, call, body, *, images=None, mask=None):
    call.stage = "submit"
    # 生图为非流式 JSON；编辑为 multipart。提交只允许重试明确的限流拒绝。
    if images is None:
        return await request_json(
            runtime.http,
            "POST",
            runtime.endpoint("/images/generations"),
            call,
            submission=True,
            retry_rejected_429=True,
            headers=runtime.auth,
            json=body,
        )
    # ExitStack 让所有输入文件在成功、异常或取消时统一关闭；句柄保留到请求重试结束。
    with ExitStack() as stack:
        # 单图 image、多图重复 image[]；显式 MIME 避免平台将图片当作普通二进制拒绝。
        field = "image[]" if len(images) > 1 else "image"
        multipart = [
            (
                field,
                (
                    p.name,
                    stack.enter_context(p.open("rb")),
                    mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                ),
            )
            for p in images
        ]
        if mask:
            multipart.append(
                (
                    "mask",
                    (
                        mask.name,
                        stack.enter_context(mask.open("rb")),
                        mimetypes.guess_type(mask.name)[0] or "application/octet-stream",
                    ),
                )
            )
        return await request_json(
            runtime.http,
            "POST",
            runtime.endpoint("/images/edits"),
            call,
            submission=True,
            retry_rejected_429=True,
            headers=runtime.auth,
            data={k: str(v) for k, v in body.items()},
            files=multipart,
        )
