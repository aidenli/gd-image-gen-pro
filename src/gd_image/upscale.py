"""Upscale by concrete algorithm name without exposing the platform."""
# 模块：SDK 放大门面
# 业务：按算法名 klein / seedvr2 调用高清放大，对业务方屏蔽底层平台。
# 核心：当前底层只有 chenyu；显式 provider 不切换，候选列表为后续接入第二家放大平台预留兜底。

import asyncio

from ._media import MediaDownloader
from .config import provider_enabled
from .errors import ConfigError, ProviderError, ValidationError
from .models import LocalMedia, Result
from .providers.chenyu import ChenyuClient


class UpscaleClient:
    """Klein / SeedVR2 upscale; the platform stays an implementation detail."""
    # 算法名校验留在各算法实现里，门面只负责校验平台开关并转发。

    def __init__(self, config, *, transports=None):
        self._config = config
        self._transports = transports or {}
        # 子客户端共享同一个下载器：media 限额只解析一次，aclose 也能统一清理连接。
        self._media = MediaDownloader.from_config(
            config, download_transport=self._transports.get("media")
        )
        self._clients = {}
        self._closed = False
        self._media_closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        self._closed = True
        try:
            await asyncio.gather(*(client.aclose() for client in self._clients.values()))
        finally:
            if not self._media_closed:
                self._media_closed = True
                await self._media.aclose()

    def _client(self, provider):
        if self._closed:
            raise ValidationError("Client is closed")
        if provider not in self._clients:
            # 懒加载：未选中的平台不构造，也不解析其凭证。
            self._clients[provider] = ChenyuClient(
                self._config,
                transport=self._transports.get(provider),
                media_downloader=self._media,
            )
        return self._clients[provider]

    async def upscale(self, image: str | LocalMedia, method: str, *, provider: str = "auto") -> Result:
        if self._closed:
            raise ValidationError("Client is closed")
        if provider not in ("auto", "chenyu"):
            raise ValidationError("provider must be auto or chenyu")
        if provider != "auto" and provider_enabled(self._config, provider) is False:
            raise ConfigError(f"{provider} provider is disabled by configuration")
        # shortcut: single upscale provider (chenyu) for now; add a second provider here when onboarded.
        providers = (
            [provider]
            if provider != "auto"
            else [item for item in ("chenyu",) if provider_enabled(self._config, item) is True]
        )
        if not providers:
            raise ValidationError("No upscale provider is enabled")
        # 只有 ProviderError 才允许换下一个平台；参数错误与媒体阶段失败直接向外传播。
        for index, selected in enumerate(providers):
            try:
                return await self._client(selected).upscale(image, method)
            except ProviderError as exc:
                if index == len(providers) - 1 or exc.stage == "media":
                    raise
