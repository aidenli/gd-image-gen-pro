# 模块：SDK 运行时上下文
# 业务：管理日志、请求标识、纯内存媒体交付与资源生命周期。
import logging
from pathlib import Path

import httpx

from ._media import FORMATS, MediaDownloader, normalize_format
from .config import provider_config, provider_enabled
from .errors import ConfigError, MediaError, NoMatchingOutputError, ProviderProtocolError, ValidationError
from .models import Asset, Result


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
    """Composition helper: connection lifetime and in-memory media output, not a provider base class."""

    def __init__(
        self,
        config,
        provider,
        *,
        transport=None,
        download_transport=None,
        media_downloader=None,
    ):
        self._config = config
        self.provider = provider
        enabled = provider_enabled(config, provider)
        if not enabled:
            raise ConfigError(f"{provider} provider is disabled by configuration")
        self.settings = provider_config(config, provider)
        # 外部注入的下载器可能由多个 Client 共享，生命周期由调用方负责。
        self._media = media_downloader or MediaDownloader.from_config(
            config, download_transport=download_transport
        )
        self._owns_media = media_downloader is None
        # 平台鉴权只随显式请求发送；禁用环境代理和自动重定向，避免隐式改变请求去向。
        self.http = httpx.AsyncClient(transport=transport, trust_env=False, follow_redirects=False)

    async def close(self):
        try:
            await self.http.aclose()
        finally:
            if self._owns_media:
                await self._media.aclose()

    def endpoint(self, path):
        return self.settings["base_url"] + path

    @property
    def auth(self):
        return {"Authorization": f"Bearer {self.settings['api_key']}"}

    async def deliver(self, outputs, call, *, formats=None, expected=None, transparent=False):
        call.stage = "media"
        if not isinstance(outputs, list) or not outputs:
            raise ProviderProtocolError("Successful task has no output list", **call.details())
        # 先校验整批输出结构，避免前几项已交付后才发现后续项根本没有合法来源。
        for output in outputs:
            if not isinstance(output, dict) or not any(
                isinstance(output.get(k), str) and output[k] for k in ("url", "b64_json")
            ):
                raise ProviderProtocolError("Invalid output item", **call.details())
            if any(output.get(k) is not None and not isinstance(output[k], str) for k in ("url", "b64_json")):
                raise ProviderProtocolError("Output source fields must be strings", **call.details())
        wanted = normalize_format(expected) if expected else None
        assets, discovered, notices = [], [], []
        for index, output in enumerate(outputs):
            # 文件内容决定格式，不信任 URL 后缀或平台元数据；同时有 URL/Base64 时优先 URL。
            source = {"source_url": output["url"]} if output.get("url") else {"encoded": output["b64_json"]}
            try:
                raw, fmt, alpha = await self._media.prepare(**source, call=call)
                discovered.append(fmt)
                if wanted and fmt != wanted:
                    if {fmt, wanted} <= {"png", "jpg"}:
                        notice = f"Output format mismatch: requested {wanted}, received {fmt}; preserving actual format"
                        notices.append(notice)
                        logging.getLogger(__name__).warning(
                            "%s; provider=%s; task_id=%s", notice, call.provider, call.task_id
                        )
                    else:
                        raise MediaError("Output format differs from requested format")
                if formats is not None and fmt not in formats:
                    continue
                # 平台返回无透明像素时保留成品并附警告，不擅自改图或重新生成。
                if transparent and not alpha:
                    notices.append("Requested transparent background but output has no transparent pixels")
                assets.append(Asset(data=raw, mime_type=FORMATS[fmt], format=fmt, size=len(raw)))
            except MediaError as exc:
                # 部分成功不回滚：把已完成资产和原始输出下标带给调用方，便于处理剩余项。
                exc.completed_assets = list(assets)
                exc.failed_index = index
                exc.provider, exc.task_id, exc.stage = call.provider, call.task_id, call.stage
                raise
        if not assets:
            raise NoMatchingOutputError(
                task_id=call.task_id, requested_formats=formats or [], discovered_formats=discovered
            )
        return Result(self.provider, assets, call.task_id, {"warnings": notices} if notices else {})
