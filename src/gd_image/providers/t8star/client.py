from pathlib import Path

from ..._runtime import Runtime
from ...models import Result
from .edit import edit
from .generate import generate


class T8StarClient:
    def __init__(self, config, *, transport=None, storage=None):
        self._runtime = Runtime(config, "t8star", transport=transport, storage=storage)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        await self._runtime.close()

    async def generate(
        self, *, prompt: str, model: str | None = None, size: str | None = None, n: int = 1, output_format: str | None = None
    ) -> Result:
        return await generate(self._runtime, prompt=prompt, model=model, size=size, n=n, output_format=output_format)

    async def edit(self, *, prompt: str, images: list[str | Path], model: str | None = None,
                   size: str | None = None, output_format: str | None = None) -> Result:
        return await edit(self._runtime, prompt=prompt, images=images, model=model, size=size, output_format=output_format)
