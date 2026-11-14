from ..._http import Call, budget
from .platform import payload, poll, submit


async def generate(runtime, *, prompt, model=None, size=None, n=1, output_format=None):
    call = Call("t8star", runtime.settings["timeout_seconds"])
    async with budget(call):
        body = payload(runtime, prompt, model, size, n, output_format)
        await submit(runtime, call, body)
        outputs = await poll(runtime, call)
        return await runtime.deliver(outputs, call, expected=output_format)
