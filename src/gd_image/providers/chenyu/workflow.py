import asyncio
from uuid import uuid4

from ..._http import Call, budget, object_data, request_json
from ..._runtime import files, nonempty
from ...errors import ProviderError, ProviderProtocolError, ValidationError
from ...models import LocalMedia

WORKFLOWS = {
    "klein": ("wf_e1d0ca6a785f9f13b922", "wfr_af434ee0ea531e0eb117", "node_1_image"),
    "seedvr2": ("wf_75f2e9bf0f8339f06c54", "wfr_3bb023b22e6670065c8a", "node_224_image"),
}


def success(body, call):
    if body.get("code") != 0:
        message = body.get("msg")
        message = message.strip()[:200] if isinstance(message, str) and message.strip() else "unknown platform rejection"
        raise ProviderError(f"Chenyu rejected request: {message}", code=body.get("code"), **call.details())
    return object_data(body.get("data"), call)


async def upscale(runtime, image, method):
    if method not in WORKFLOWS:
        raise ValidationError("method must be klein or seedvr2")
    if isinstance(image, LocalMedia):
        image = files([image.path])[0]
    elif not isinstance(image, str) or not image.strip():
        raise ValidationError("image must be a local path or URL")
    workflow_id, revision_id, image_key = WORKFLOWS[method]
    call = Call("chenyu", runtime.settings["timeout_seconds"])
    async with budget(call):
        call.stage = "upload_input"
        if not isinstance(image, str) or not image.startswith(("http://", "https://")):
            with image.open("rb") as handle:
                upload = await request_json(
                    runtime.http, "POST", runtime.endpoint("/api/open/v2/assets"), call,
                    headers=runtime.auth,
                    files={"file": (image.name, handle, "application/octet-stream")},
                    data={"media_type": "image", "purpose": "temp_input"},
                )
            image = success(upload, call).get("asset_uri")
        if not isinstance(image, str) or not image.startswith(("asset://", "http://", "https://", "data:")):
            raise ProviderProtocolError("Chenyu upload has no usable asset URI", **call.details())
        call.stage = "submit"
        inputs = {image_key: image, ("node_3_megapixels" if method == "klein" else "node_222_megapixels"): 8}
        if method == "klein":
            inputs.update(node_12_text="UHD, 4K", node_66_sampler_name="euler", node_66_scheduler="simple")
        body = await request_json(
            runtime.http, "POST", runtime.endpoint("/api/open/v2/workflow/run/submit"), call,
            headers=runtime.auth,
            json={"workflow_id": workflow_id, "revision_id": revision_id, "idempotency_key": uuid4().hex, "accept_external_cost_risk": False, "inputs": inputs},
        )
        data = success(body, call)
        run_id = data.get("run_order_id")
        if not isinstance(run_id, str) or not run_id:
            raise ProviderProtocolError("Chenyu submission has no run order ID", **call.details())
        call.task_id = run_id
        while True:
            call.stage = "poll"
            info = await request_json(runtime.http, "GET", runtime.endpoint("/api/open/v2/workflow/run/execution"), call, retry=True, headers=runtime.auth, params={"run_order_id": run_id})
            execution = object_data(info.get("data"), call)
            status = execution.get("status")
            normalized_status = status.lower() if isinstance(status, str) else status
            if normalized_status in ("succeeded", "success", "completed", "complete"):
                outputs = execution.get("outputs")
                urls = [url for values in (outputs or {}).values() if isinstance(values, list) for url in values if isinstance(url, str) and url]
                if not urls:
                    raise ProviderProtocolError("Chenyu task succeeded without image output", **call.details())
                return await runtime.deliver([{"url": url} for url in urls], call, formats=["png", "jpg", "jpeg", "webp"])
            if normalized_status in ("failed", "failure", "cancelled", "canceled", "error"):
                raise ProviderError("Chenyu task failed", **call.details())
            if normalized_status not in ("queued", "pending", "pending_review", "running", "submitted", "submitting", "processing", "executing"):
                raise ProviderProtocolError(f"Unknown Chenyu task status: {status!r}", **call.details())
            await asyncio.sleep(runtime.settings["poll_interval_seconds"])
