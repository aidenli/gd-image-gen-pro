# 模块：SDK runninghub workflow
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
import math

from ..._http import Call, budget
from ..._runtime import files, nonempty
from ...errors import ValidationError
from ...models import LocalMedia, NodeInput, UploadedMedia
from ...storage.bitiful import normalize_format
from .platform import poll, submit
from .upload import upload

UPLOAD_FORMATS = {"jpg", "jpeg", "png", "webp", "zip", "mp3", "wav", "flac", "mp4", "avi", "mov", "mkv"}


async def run_workflow(runtime, workflow_id, inputs, output_formats):
    call = Call("runninghub", runtime.settings["timeout_seconds"])
    async with budget(call):
        nonempty(workflow_id, "workflow_id")
        if not isinstance(inputs, list):
            raise ValidationError("inputs must be a list")
        if output_formats is not None and (not isinstance(output_formats, list) or not output_formats):
            raise ValidationError("output_formats must be None or a nonempty list")
        formats = (
            list(dict.fromkeys(normalize_format(f) for f in output_formats))
            if output_formats is not None
            else None
        )
        # 分两轮处理：先验证所有节点，再上传素材，避免后续无效节点造成前面的无用上传。
        prepared, seen = [], set()
        for node in inputs:
            if not isinstance(node, NodeInput):
                raise ValidationError("Every input must be a NodeInput")
            pair = (nonempty(node.node_id, "node_id"), nonempty(node.field_name, "field_name"))
            if pair in seen:
                raise ValidationError("Duplicate node and field input")
            seen.add(pair)
            value = node.value
            if isinstance(value, LocalMedia):
                path = files([value.path])[0]
                if path.suffix.lower().removeprefix(".") not in UPLOAD_FORMATS:
                    raise ValidationError("Unsupported RunningHub upload format")
                value = LocalMedia(path)
            elif isinstance(value, UploadedMedia):
                nonempty(value.reference, "reference")
            elif type(value) not in (str, int, float, bool) or (
                type(value) is float and not math.isfinite(value)
            ):
                raise ValidationError("Node values must be finite scalars or explicit media references")
            prepared.append((node, value))
        # 规范化后的路径作为去重键，同一次调用引用同一文件时只上传一次。
        # 不跨调用缓存，避免复用过期或属于其他凭证的引用。
        cache, nodes = {}, []
        for node, value in prepared:
            if isinstance(value, LocalMedia):
                if value.path not in cache:
                    cache[value.path] = await upload(runtime, call, value.path)
                value = cache[value.path]
            elif isinstance(value, UploadedMedia):
                value = value.reference
            # 保留标量的 JSON 类型，只有显式媒体对象会被替换成平台文件引用。
            nodes.append({"nodeId": node.node_id, "fieldName": node.field_name, "fieldValue": value})
        await submit(runtime, call, workflow_id, nodes)
        return await runtime.deliver(await poll(runtime, call), call, formats=formats)
