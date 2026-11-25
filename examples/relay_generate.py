# 模块：SDK 示例 relay_generate
# 业务：演示如何调用对应 provider，不作为生产入口。
import asyncio

from gd_image import RelayClient, load_config


async def main():
    async with RelayClient(load_config()) as client:
        result = await client.generate(prompt="木桌上的红色纸灯笼", size="auto")
        for asset in result.assets:
            print(asset.url)


if __name__ == "__main__":
    asyncio.run(main())
