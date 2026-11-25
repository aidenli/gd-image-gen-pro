# 模块：SDK runninghub upload
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._http import request_json
from ...errors import ProviderProtocolError
from .platform import success


async def upload(runtime, call, path):
    call.stage = "upload_input"
    with path.open("rb") as handle:
        body = await request_json(
            runtime.http,
            "POST",
            runtime.endpoint("/openapi/v2/media/upload/binary"),
            call,
            headers=runtime.auth,
            files={"file": (path.name, handle, "application/octet-stream")},
        )
    # 节点需要 fileName 引用而非下载 URL；缺少该字段时禁止继续创建工作流。
    reference = success(body, call).get("fileName")
    if not isinstance(reference, str) or not reference.strip():
        raise ProviderProtocolError("Upload response has no fileName", **call.details())
    return reference
