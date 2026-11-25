# 模块：SDK relay edit
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from ..._http import Call, budget
from ..._runtime import files
from ...errors import ValidationError
from .platform import payload, submit


async def edit(runtime, *, images, mask=None, input_fidelity=None, **options):
    call = Call("relay", runtime.settings["timeout_seconds"])
    async with budget(call):
        body = payload(runtime, **options)
        paths = files(images)
        mask_path = files([mask])[0] if mask is not None else None
        if input_fidelity not in (None, "low", "high"):
            raise ValidationError("input_fidelity must be low or high")
        if input_fidelity is not None:
            body["input_fidelity"] = input_fidelity
        response = await submit(runtime, call, body, images=paths, mask=mask_path)
        return await runtime.deliver(
            response.get("data"),
            call,
            expected=body["output_format"],
            transparent=body.get("background") == "transparent",
        )
