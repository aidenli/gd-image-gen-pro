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
