# 模块：SDK seedance client
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._runtime import Runtime
from ...models import Result
from .generate import generate


class SeedanceClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None):
        self._runtime = Runtime(
            config,
            "seedance",
            transport=transport,
            download_transport=download_transport,
            media_downloader=media_downloader,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        await self._runtime.close()

    async def generate(
        self,
        *,
        prompt: str,
        model: str | None = None,
        resolution: str = "1k",
        aspect_ratio: str = "auto",
        output_format: str = "png",
        images: list | None = None,
    ) -> Result:
        return await generate(
            self._runtime,
            prompt=prompt,
            model=model,
            resolution=resolution,
            aspect_ratio=aspect_ratio,
            output_format=output_format,
            images=images,
        )

    async def edit(
        self,
        *,
        prompt: str,
        images: list,
        model: str | None = None,
        resolution: str = "1k",
        aspect_ratio: str = "auto",
        output_format: str = "png",
    ) -> Result:
        return await self.generate(
            prompt=prompt,
            images=images,
            model=model,
            resolution=resolution,
            aspect_ratio=aspect_ratio,
            output_format=output_format,
        )
