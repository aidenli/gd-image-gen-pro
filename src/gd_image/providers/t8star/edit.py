# 模块：SDK t8star edit
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._http import Call, budget
from ..._runtime import files
from .platform import payload, poll, submit


async def edit(runtime, *, prompt, images, model=None, size=None, output_format=None):
    call = Call("t8star", runtime.settings["timeout_seconds"])
    async with budget(call):
        body = payload(runtime, prompt, model, size, output_format=output_format)
        del body["n"]
        await submit(runtime, call, body, files(images))
        return await runtime.deliver(await poll(runtime, call), call, expected=output_format)
