# 模块：SDK 示例 runninghub_workflow
# 业务：演示工作流结果以内存分块流消费，不写磁盘、不依赖任何存储桶。
import argparse
import asyncio

from gd_image import LocalMedia, NodeInput, RunningHubClient, load_config


async def main(args):
    async with RunningHubClient(load_config()) as client:
        result = await client.run_workflow(
            args.workflow_id,
            [NodeInput(args.node_id, args.field, LocalMedia(args.image))],
            output_formats=["png", "mp4"],
        )
        for asset in result.assets:
            total = sum(len(chunk) for chunk in asset.iter_bytes(65536))
            print(asset.mime_type, asset.format, asset.size, total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("workflow_id")
    parser.add_argument("node_id")
    parser.add_argument("image")
    parser.add_argument("--field", default="image")
    asyncio.run(main(parser.parse_args()))
