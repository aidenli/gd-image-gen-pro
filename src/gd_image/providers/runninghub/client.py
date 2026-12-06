# 模块：SDK runninghub client
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._runtime import Runtime
from ...models import NodeInput, Result
from .workflow import run_workflow


class RunningHubClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None):
        self._runtime = Runtime(
            config,
            "runninghub",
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

    async def run_workflow(
        self,
        workflow_id: str,
        inputs: list[NodeInput],
        *,
        output_formats: list[str] | None = None,
    ) -> Result:
        return await run_workflow(self._runtime, workflow_id, inputs, output_formats)
