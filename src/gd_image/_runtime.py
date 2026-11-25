# 模块：SDK 运行时上下文
# 业务：管理日志、请求标识与资源生命周期。
import logging
from pathlib import Path
from uuid import uuid4

import httpx

from .config import provider_config, provider_enabled
from .errors import ConfigError, NoMatchingOutputError, ProviderProtocolError, StorageError, ValidationError
from .models import Result
from .storage import BitifulStorage
from .storage.bitiful import normalize_format


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} must be a nonempty string")
    return value


def files(images):
    # 按进程工作目录解析本地路径，先检查可读性，让输入错误尽量在发起平台请求前暴露。
    if not isinstance(images, list) or not images:
        raise ValidationError("images must be a nonempty list of local paths")
    try:
        paths = [Path(p).expanduser().resolve() for p in images]
        for path in paths:
            if not path.is_file():
                raise ValueError
            with path.open("rb"):
                pass
        return paths
    except (TypeError, ValueError, OSError):
        raise ValidationError("Input media must be readable regular files") from None


class Runtime:
    """Composition helper: connection lifetime and delivery, not a provider base class."""

    def __init__(self, config, provider, *, transport=None, storage=None):
        self.provider = provider
        enabled = provider_enabled(config, provider)
        if not enabled:
            raise ConfigError(f"{provider} provider is disabled by configuration")
        self.settings = provider_config(config, provider)
        self.storage = storage if storage is not None else BitifulStorage(config)
        # 外部注入的存储可能由多个 Client 共享，生命周期由调用方负责。
        self.owns_storage = storage is None
        # 平台鉴权只随显式请求发送；禁用环境代理和自动重定向，避免隐式改变请求去向。
        self.http = httpx.AsyncClient(transport=transport, trust_env=False, follow_redirects=False)

    async def close(self):
        try:
            await self.http.aclose()
        finally:
            if self.owns_storage:
                await self.storage.aclose()

    def endpoint(self, path):
        return self.settings["base_url"] + path

    @property
    def auth(self):
        return {"Authorization": f"Bearer {self.settings['api_key']}"}

    async def deliver(self, outputs, call, *, formats=None, expected=None, transparent=False):
        if not isinstance(outputs, list) or not outputs:
            raise ProviderProtocolError("Successful task has no output list", **call.details())
        # 先校验整批输出结构，避免前几项已上传后才发现后续项根本没有合法来源。
        for output in outputs:
            if not isinstance(output, dict) or not any(
                isinstance(output.get(k), str) and output[k] for k in ("url", "b64_json")
            ):
                raise ProviderProtocolError("Invalid output item", **call.details())
            if any(output.get(k) is not None and not isinstance(output[k], str) for k in ("url", "b64_json")):
                raise ProviderProtocolError("Output source fields must be strings", **call.details())
        assets, discovered, notices = [], [], []
        call_id = uuid4().hex
        for index, output in enumerate(outputs):
            call.stage = "storage"
            # 文件内容决定格式，不信任 URL 后缀或平台元数据；同时有 URL/Base64 时优先 URL。
            # 筛选发生在下载和检查之后：非目标格式也可能下载，但不会上传到 S4。
            source = {"source_url": output["url"]} if output.get("url") else {"encoded": output["b64_json"]}
            try:
                async with self.storage.prepared(**source, call=call) as (path, fmt, alpha):
                    discovered.append(fmt)
                    if expected and fmt != normalize_format(expected):
                        if {fmt, normalize_format(expected)} <= {"png", "jpg"}:
                            notice = f"Output format mismatch: requested {normalize_format(expected)}, received {fmt}; preserving actual format"
                            notices.append(notice)
                            logging.getLogger(__name__).warning("%s; provider=%s; task_id=%s", notice, call.provider, call.task_id)
                        else:
                            raise StorageError("Output format differs from requested format")
                    if formats is not None and fmt not in formats:
                        continue
                    # 平台返回无透明像素时保留成品并附警告，不擅自改图或重新生成。
                    if transparent and not alpha:
                        notices.append(
                            "Requested transparent background but output has no transparent pixels"
                        )
                    assets.append(
                        await self.storage.upload_prepared(path, fmt, call_id=call_id, index=index, call=call)
                    )
            except StorageError as exc:
                # 部分成功不回滚：将已交付资产和原始输出下标带给调用方，便于处理剩余项。
                exc.completed_assets = list(assets)
                exc.failed_index = index
                exc.provider, exc.task_id, exc.stage = call.provider, call.task_id, call.stage
                raise
            except OSError:
                raise StorageError(
                    "Local media I/O failed during delivery",
                    completed_assets=assets,
                    failed_index=index,
                    **call.details(),
                ) from None
        if not assets:
            raise NoMatchingOutputError(
                task_id=call.task_id, requested_formats=formats or [], discovered_formats=discovered
            )
        return Result(self.provider, assets, call.task_id, {"warnings": notices} if notices else {})
