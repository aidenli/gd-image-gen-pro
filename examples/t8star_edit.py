# 模块：SDK 示例 t8star_edit
# 业务：演示如何调用对应 provider，不作为生产入口。
import argparse
import asyncio

from gd_image import T8StarClient, load_config


async def main(image):
    async with T8StarClient(load_config()) as client:
        result = await client.edit(prompt="把背景换成清晨的城市街道", images=[image])
        for asset in result.assets:
            print(asset.url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    asyncio.run(main(parser.parse_args().image))
