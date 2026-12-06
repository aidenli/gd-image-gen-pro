# 模块：SDK 示例 relay_generate
# 业务：演示纯内存生图结果，不写磁盘、不依赖任何对象存储或存储桶。
import asyncio

from gd_image import RelayClient, load_config


async def main():
    async with RelayClient(load_config()) as client:
        result = await client.generate(prompt="木桌上的红色纸灯笼", size="auto")
        for asset in result.assets:
            # asset.data 是临时二进制流；open_stream() 每次返回独立 BytesIO。
            with asset.open_stream() as stream:
                print(asset.mime_type, asset.format, asset.size, len(stream.read()))


if __name__ == "__main__":
    asyncio.run(main())
