# 模块：SDK seedance __init__
# 业务：实现该平台的请求构造、轮询或结果解析，与其他平台保持隔离。
from .client import SeedanceClient

__all__ = ["SeedanceClient"]
