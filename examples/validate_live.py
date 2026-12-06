"""Explicit paid integration check; never collected by pytest."""
# 模块：SDK 付费链路验收示例
# 业务：显式调用真实 provider，仅用于人工验收，pytest 不收集；成品只在内存中校验，不落盘。
import argparse
import asyncio
import hashlib
import json
import time
from io import BytesIO
from pathlib import Path

from PIL import Image

from gd_image import GPTImageClient, MediaError, SDKError, load_config

GENERATE_PROMPT = (
    "A single red ceramic mug on a plain white table, soft studio lighting, "
    "centered composition, no text or logos."
)
EDIT_PROMPT = (
    "Change only the red ceramic mug to cobalt blue. Preserve the same mug shape, handle, "
    "table, lighting, camera position and background. No text or logos."
)


def describe(asset) -> dict:
    """Hash, decode and measure one in-memory asset without touching the filesystem."""
    raw = asset.data
    with Image.open(BytesIO(raw)) as image:
        image.verify()
    with Image.open(BytesIO(raw)) as image:
        dimensions = list(image.size)
    return {
        "format": asset.format,
        "mime_type": asset.mime_type,
        "bytes": asset.size,
        "dimensions": dimensions,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


async def main(provider, edit_input=None):
    config = load_config()
    folder = Path("artifacts/live-validation") / f"{provider}-{time.time_ns()}"
    folder.mkdir(parents=True)
    records = []
    async with GPTImageClient(config) as client:
        for operation in ("generate", "edit"):
            if operation == "edit" and not edit_input:
                continue
            started = time.monotonic()
            print(json.dumps({"provider": provider, "operation": operation, "state": "started"}), flush=True)
            try:
                if operation == "generate":
                    result = await client.generate(provider=provider, prompt=GENERATE_PROMPT)
                else:
                    result = await client.edit(
                        provider=provider, prompt=EDIT_PROMPT, images=[Path(edit_input)]
                    )
                record = {
                    "provider": provider,
                    "operation": operation,
                    "ok": True,
                    "seconds": round(time.monotonic() - started, 2),
                    "task_id": result.task_id,
                    "files": [describe(asset) for asset in result.assets],
                }
            except MediaError as exc:
                record = {
                    "provider": provider,
                    "operation": operation,
                    "ok": False,
                    "seconds": round(time.monotonic() - started, 2),
                    "error": type(exc).__name__,
                    "stage": exc.stage,
                    "code": exc.code,
                    "task_id": exc.task_id,
                }
            except SDKError as exc:
                record = {
                    "provider": provider,
                    "operation": operation,
                    "ok": False,
                    "seconds": round(time.monotonic() - started, 2),
                    "error": type(exc).__name__,
                    "message": str(exc),
                    "stage": exc.stage,
                    "code": exc.code,
                    "task_id": exc.task_id,
                }
            except Exception as exc:  # noqa: BLE001 - live diagnostics must not expose raw errors or credentials
                record = {
                    "provider": provider,
                    "operation": operation,
                    "ok": False,
                    "seconds": round(time.monotonic() - started, 2),
                    "error": type(exc).__name__,
                }
            records.append(record)
            (folder / "report.json").write_text(
                json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(json.dumps(record, ensure_ascii=True), flush=True)
            if not record["ok"]:
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Paid live test: in-memory generate and optional reference-image edit"
    )
    parser.add_argument("provider", choices=["relay", "t8star"])
    parser.add_argument("--edit-input", help="Validate editing only using an explicit local image")
    args = parser.parse_args()
    asyncio.run(main(args.provider, args.edit_input))
