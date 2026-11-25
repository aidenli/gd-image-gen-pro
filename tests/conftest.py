# 模块：回归测试 conftest
# 业务：验证对应模块的核心行为，防止后续改动回退。
from io import BytesIO

import pytest
from PIL import Image

from gd_image import BitifulStorage, Config


@pytest.fixture
def config():
    return Config(
        {
            "storage": {
                "endpoint": "https://s3.example.com",
                "region": "test",
                "bucket": "assets",
                "access_key_id": "test-key",
                "secret_access_key": "test-secret",
                "cdn_base_url": "https://cdn.example.com",
                "prefix": "ai assets",
            },
            **{
                p: {
                    "base_url": "https://api.example.com" + ("" if p in ("runninghub", "seedance") else "/v1"),
                    "api_key": "test-key",
                    "timeout_seconds": 2,
                    "poll_interval_seconds": 0.001,
                }
                for p in ("relay", "t8star", "runninghub", "seedance")
            },
        }
    )


@pytest.fixture
def png():
    output = BytesIO()
    Image.new("RGBA", (3, 2), (255, 0, 0, 0)).save(output, format="PNG")
    return output.getvalue()


class FakeS3:
    def __init__(self):
        self.calls = []

    def put_object(self, **kwargs):
        self.calls.append({**kwargs, "Body": kwargs["Body"].read()})


@pytest.fixture
def s3():
    return FakeS3()


@pytest.fixture
async def storage(config, s3):
    async with BitifulStorage(config, s3_client=s3) as store:
        yield store
