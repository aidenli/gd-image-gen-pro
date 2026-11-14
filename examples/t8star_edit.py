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
