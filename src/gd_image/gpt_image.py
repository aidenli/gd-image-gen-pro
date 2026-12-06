"""Resolution-based routing without shared mutable authentication headers."""
# 模块：SDK 门面客户端
# 业务：按分辨率、平台和备份策略路由到具体 provider，并共享纯内存媒体下载器。
# 核心：auto 模式按优先级尝试 provider；显式 provider 禁用自动切换；低价模型作为 flare/sunburst 失败后的备份。

import asyncio
import os
import re

from ._media import MediaDownloader
from .config import Config, provider_enabled
from .errors import ConfigError, ProviderError, ValidationError
from .providers.relay import RelayClient
from .providers.seedance import SeedanceClient
from .providers.t8star import T8StarClient


class GPTImageClient:
    """1K: relay then t8star; 2K: t8star. Explicit provider disables fallback."""
    # 门面层只做路由与备份，不改平台请求协议；每个 provider 的参数校验留在各自客户端。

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

    def _client(self, provider, model, resolution):
        if self._closed:
            raise ValidationError("Client is closed")
        # 每条路由独享低层 Client 与固定鉴权；并发请求不会因共享可变 Header 而串用密钥。
        identity = (provider, model, resolution)
        if identity in self._clients:
            return self._clients[identity]
        # relay 只有一组凭证；t8star 按路由选凭证，未使用的环境变量不必配置。
        section = self._config.section(provider, exclude=("api_key",) if provider == "t8star" else ())
        try:
            route = section["routes"][model][resolution]
            upstream = route["model"]
            key = (
                section["api_key"]
                if provider == "relay"
                else section["credentials"][route["credential"]]
            )
        except (KeyError, TypeError):
            raise ConfigError("Missing model/resolution route or credential profile") from None
        if isinstance(key, str) and re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", key):
            key = os.environ.get(key[2:-1])
        if not isinstance(key, str) or not key.strip():
            raise ConfigError("Missing credential for selected route")
        if not isinstance(upstream, str) or not upstream.strip():
            raise ConfigError("Missing upstream model for selected route")
        # 把路由解析为低层 Client 原有的 model/api_key 配置，复用平台协议实现。
        settings = {k: v for k, v in section.items() if k not in ("routes", "credentials")}
        settings.update(api_key=key, model=upstream)
        data = {provider: settings}
        cls = RelayClient if provider == "relay" else T8StarClient
        client = cls(
            Config(data),
            transport=self._transports.get(provider),
            media_downloader=self._media,
        )
        self._clients[identity] = client
        return client

    def _seedance_configured(self):
        # 低价模型只在开关打开且配置节存在时进入备份候选，避免缺配置导致误路由。
        if self._enabled("seedance") is not True:
            return False
        try:
            return bool(self._config.section("seedance", optional=True))
        except ConfigError:
            return False

    def _enabled(self, provider):
        # enabled 的管理端覆盖值优先于 config.yaml；未配置的 provider 返回 None 表示不参与判断。
        return provider_enabled(self._config, provider)

    def _seedance_client(self, resolution):
        identity = ("seedance", resolution)
        if identity in self._clients:
            return self._clients[identity]
        data = {"seedance": self._config.section("seedance")}
        client = SeedanceClient(
            Config(data),
            transport=self._transports.get("seedance"),
            media_downloader=self._media,
        )
        self._clients[identity] = client
        return client

    async def _run(
        self, operation, *, model, resolution, provider, aspect_ratio, output_format, **kwargs
    ):
        # 统一入口：先校验格式/模型/比例/平台，再按 enabled 开关构造候选平台列表。
        output_format = output_format if output_format is not None else self._config.section("image", optional=True).get("output_format", "jpg")
        if output_format not in ("jpg", "jpeg", "png", "webp"):
            raise ValidationError("output_format must be jpg, jpeg, png or webp")
        kwargs["output_format"] = "jpeg" if output_format == "jpg" else output_format
        if model not in ("flare", "sunburst"):
            raise ValidationError("model must be flare or sunburst")
        if not isinstance(resolution, str) or resolution.lower() not in ("1k", "2k"):
            raise ValidationError("resolution must be 1k or 2k")
        resolution = resolution.lower()
        # shortcut: 产品预设尚非上游支持清单，平台协议明确后再校准尺寸映射。
        sizes = {
            "1:1": (1024, 1024), "3:2": (1536, 1024), "2:3": (1024, 1536),
            "3:4": (1024, 1360), "4:3": (1360, 1024), "16:9": (1536, 864),
            "9:16": (864, 1536), "21:9": (1792, 768),
        }
        if not isinstance(aspect_ratio, str) or (aspect_ratio != "auto" and aspect_ratio not in sizes):
            raise ValidationError("Unsupported aspect_ratio")
        if aspect_ratio != "auto":
            prompt = kwargs.get("prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValidationError("prompt must be a nonempty string")
            kwargs["prompt"] = f"生图尺寸比例：{aspect_ratio}。\n{prompt}"
            scale = 2 if resolution == "2k" else 1
            kwargs["size"] = "x".join(str(n * scale) for n in sizes[aspect_ratio])
        if provider not in ("auto", "relay", "t8star"):
            raise ValidationError("provider must be auto, relay or t8star")
        if provider == "relay" and resolution != "1k":
            raise ValidationError("relay supports only 1k")
        if provider != "auto" and self._enabled(provider) is False:
            raise ConfigError(f"{provider} provider is disabled by configuration")
        # 自动 1K 最多尝试 relay、t8star 各一次；2K 直接走 t8star，显式选平台则禁止切换。
        # resolution 同时选择路由和请求尺寸，不缩放或验收成品图片的真实尺寸。
        providers = (
            [provider]
            if provider != "auto"
            else [item for item in (["relay", "t8star"] if resolution == "1k" else ["t8star"]) if self._enabled(item) is True]
        )
        # lowprice 是跨平台兜底：仅自动路由时追加，显式指定平台仍禁止切换。
        if provider == "auto" and self._seedance_configured():
            providers.append("seedance")
        if not providers:
            raise ValidationError("No image provider is enabled")
        # 依次尝试候选平台；只有 ProviderError 才允许换下一个，避免用备份掩盖参数错误。
        for index, selected in enumerate(providers):
            if selected == "seedance":
                options = {
                    key: kwargs[key]
                    for key in ("prompt", "images", "resolution", "aspect_ratio", "output_format")
                    if key in kwargs
                }
                try:
                    return await self._seedance_client(resolution).generate(**options)
                except ProviderError as exc:
                    if index == len(providers) - 1 or exc.stage == "media":
                        raise
                continue
            # 配置解析放在 try 外：路由或凭证错误应直接暴露，不能靠切换平台掩盖。
            # 每个低层调用重新建立预算，因此自动切换的总耗时可能达到两平台预算之和。
            client = self._client(selected, model, resolution)
            try:
                return await getattr(client, operation)(**kwargs)
            except ProviderError as exc:
                # 仅平台类错误进入此分支；参数错误、媒体错误和主动取消直接向外传播。
                # 超时同属 ProviderError，但媒体阶段超时不能再次发起收费生成。
                # 提交结果未知也可能切换：原平台任务未被撤销，存在两边均生成并计费的可能。
                if index == len(providers) - 1 or exc.stage == "media":
                    raise

    async def generate(
        self, *, prompt: str, model: str = "flare", resolution: str = "1k", provider: str = "auto",
        aspect_ratio: str = "auto", output_format: str | None = None,
    ):
        return await self._run(
            "generate", prompt=prompt, model=model, resolution=resolution, provider=provider,
            aspect_ratio=aspect_ratio, output_format=output_format,
        )

    async def edit(
        self,
        *,
        prompt: str,
        images: list,
        model: str = "flare",
        resolution: str = "1k",
        provider: str = "auto",
        aspect_ratio: str = "auto", output_format: str | None = None,
    ):
        return await self._run(
            "edit", prompt=prompt, images=images, model=model, resolution=resolution, provider=provider,
            aspect_ratio=aspect_ratio, output_format=output_format,
        )
