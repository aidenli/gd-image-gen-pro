# 模块：回归测试 conftest
# 业务：提供共享配置与纯内存图片样例，杜绝任何磁盘/存储依赖。
from io import BytesIO

import pytest
from PIL import Image

from gd_image import Config


@pytest.fixture
def config():
    return Config(
        {
            p: {
                "base_url": "https://api.example.com"
                + ("" if p in ("runninghub", "chenyu", "seedance") else "/v1"),
                "api_key": "test-key",
                "timeout_seconds": 2,
                "poll_interval_seconds": 0.001,
            }
            for p in ("relay", "t8star", "runninghub", "chenyu", "seedance")
        }
    )


@pytest.fixture
def png():
    output = BytesIO()
    Image.new("RGBA", (3, 2), (255, 0, 0, 0)).save(output, format="PNG")
    return output.getvalue()
