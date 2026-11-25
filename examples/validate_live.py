"""Explicit paid integration check; never collected by pytest."""
# 模块：SDK 付费链路验收示例
# 业务：显式调用真实 provider，仅用于人工验收，pytest 不收集。

import argparse
import asyncio
import hashlib
import json
import shutil
import time
from pathlib import Path

from PIL import Image

from gd_image import BitifulStorage, GPTImageClient, SDKError, StorageError, load_config


class CapturingStorage(BitifulStorage):
    """Preserve paid output before attempting S4, without masking upload failures."""

    async def upload_prepared(self, path, fmt, **kwargs):
        self.captured = self.folder / f"{self.operation}-upstream.{fmt}"
        shutil.copyfile(path, self.captured)
        return await super().upload_prepared(path, fmt, **kwargs)


async def main(provider, edit_input=None):
    config = load_config()
    folder = Path("artifacts/live-validation") / f"{provider}-{time.time_ns()}"
    folder.mkdir(parents=True)
    records = []
    async with CapturingStorage(config) as storage:
        storage.folder = folder
        async with GPTImageClient(config, storage=storage) as client:
            input_path = Path(edit_input) if edit_input else None
            for operation in ("edit",) if edit_input else ("generate", "edit"):
                started = time.monotonic()
                storage.operation = operation
                storage.captured = None
                print(
                    json.dumps({"provider": provider, "operation": operation, "state": "started"}), flush=True
                )
                try:
                    if operation == "generate":
                        result = await client.generate(
                            provider=provider,
                            prompt="A single red ceramic mug on a plain white table, soft studio lighting, centered composition, no text or logos."
                        )
                    else:
                        result = await client.edit(
                            provider=provider,
                            prompt="Change only the red ceramic mug to cobalt blue. Preserve the same mug shape, handle, table, lighting, camera position and background. No text or logos.",
                            images=[input_path],
                        )
                    files = []
                    for index, asset in enumerate(result.assets):
                        path = folder / f"{operation}-{index}.{asset.key.rsplit('.', 1)[-1]}"
                        await storage.download(asset.url, path)
                        with Image.open(path) as image:
                            image.verify()
                        with Image.open(path) as image:
                            dimensions = list(image.size)
                        files.append(
                            {
                                "path": str(path.resolve()),
                                "cdn_url": asset.url,
                                "dimensions": dimensions,
                                "bytes": path.stat().st_size,
                                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                            }
                        )
                    record = {
                        "provider": provider,
                        "operation": operation,
                        "ok": True,
                        "seconds": round(time.monotonic() - started, 2),
                        "task_id": result.task_id,
                        "files": files,
                    }
                    input_path = Path(files[0]["path"])
                except StorageError as exc:
                    record = {
                        "provider": provider,
                        "operation": operation,
                        "ok": False,
                        "upstream_ok": storage.captured is not None,
                        "seconds": round(time.monotonic() - started, 2),
                        "error": type(exc).__name__,
                        "stage": exc.stage,
                        "code": exc.code,
                        "task_id": exc.task_id,
                        "local_path": str(storage.captured.resolve()) if storage.captured else None,
                    }
                    if storage.captured:
                        input_path = storage.captured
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
                if not record["ok"] and not record.get("upstream_ok"):
                    break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Paid live test: generate then edit, including CDN verification"
    )
    parser.add_argument("provider", choices=["relay", "t8star"])
    parser.add_argument("--edit-input", help="Validate editing only using an explicit local image")
    args = parser.parse_args()
    asyncio.run(main(args.provider, args.edit_input))
