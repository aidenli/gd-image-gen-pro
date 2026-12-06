# 模块：SDK relay client
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from pathlib import Path

from ..._runtime import Runtime
from ...models import Result
from .edit import edit
from .generate import generate


class RelayClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None):
        self._runtime = Runtime(
            config,
            "relay",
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
        size: str | None = None,
        n: int = 1,
        quality: str = "medium",
        output_format: str = "png",
        output_compression: int | None = None,
        background: str | None = None,
    ) -> Result:
        return await generate(
            self._runtime,
            prompt=prompt,
            model=model,
            size=size,
            n=n,
            quality=quality,
            output_format=output_format,
            output_compression=output_compression,
            background=background,
        )

    async def edit(
        self,
        *,
        prompt: str,
        images: list[str | Path],
        model: str | None = None,
        size: str | None = None,
        n: int = 1,
        quality: str = "medium",
        output_format: str = "png",
        output_compression: int | None = None,
        background: str | None = None,
        mask: str | Path | None = None,
        input_fidelity: str | None = None,
    ) -> Result:
        return await edit(
            self._runtime,
            prompt=prompt,
            images=images,
            model=model,
            size=size,
            n=n,
            quality=quality,
            output_format=output_format,
            output_compression=output_compression,
            background=background,
            mask=mask,
            input_fidelity=input_fidelity,
        )
