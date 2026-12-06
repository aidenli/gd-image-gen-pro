# 模块：SDK chenyu client
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._runtime import Runtime
from ...models import LocalMedia, Result
from .workflow import upscale


class ChenyuClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None):
        self._runtime = Runtime(
            config,
            "chenyu",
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

    async def upscale(self, image: str | LocalMedia, method: str) -> Result:
        return await upscale(self._runtime, image, method)
