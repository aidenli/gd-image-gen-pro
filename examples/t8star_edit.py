# 模块：SDK 示例 t8star_edit
# 业务：演示参考图编辑结果以内存二进制流消费，不写磁盘、不依赖任何存储桶。
import argparse
import asyncio

from gd_image import T8StarClient, load_config


async def main(image):
    async with T8StarClient(load_config()) as client:
        result = await client.edit(prompt="把背景换成清晨的城市街道", images=[image])
        for asset in result.assets:
            with asset.open_stream() as stream:
                print(asset.mime_type, asset.format, asset.size, len(stream.read()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    asyncio.run(main(parser.parse_args().image))
