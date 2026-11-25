# 模块：SDK relay generate
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._http import Call, budget
from .platform import payload, submit


async def generate(runtime, **options):
    call = Call("relay", runtime.settings["timeout_seconds"])
    async with budget(call):
        body = payload(runtime, **options)
        response = await submit(runtime, call, body)
        return await runtime.deliver(
            response.get("data"),
            call,
            expected=body["output_format"],
            transparent=body.get("background") == "transparent",
        )
