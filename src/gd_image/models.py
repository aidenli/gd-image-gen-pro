# 模块：SDK 数据模型
# 业务：定义请求、结果、纯内存图片资产与任务状态。
import io
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ValidationError

_CHUNK_SIZE = 65536


@dataclass(frozen=True)
class Asset:
    # 只承载内存中的临时二进制流：没有对象地址、没有对象键、不提供落盘方法。
    data: bytes
    mime_type: str
    format: str = ""
    size: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.data, bytes) or not self.data:
            raise ValidationError("Asset data must be nonempty bytes")
        if not isinstance(self.mime_type, str) or not self.mime_type.strip():
            raise ValidationError("Asset mime_type must be a nonempty string")
        if self.size == 0:
            object.__setattr__(self, "size", len(self.data))
        elif type(self.size) is not int or self.size != len(self.data):
            raise ValidationError("Asset size must match data length")

    def open_stream(self) -> io.BytesIO:
        # 每次返回独立缓冲，调用方关闭或读取不会影响再次打开。
        return io.BytesIO(self.data)

    def iter_bytes(self, chunk_size: int = _CHUNK_SIZE) -> Iterator[bytes]:
        # 在返回迭代器前完成校验，确保 iter_bytes(0) 立即抛错而不是等到首次 next。
        if type(chunk_size) is not int or chunk_size <= 0:
            raise ValidationError("chunk_size must be a positive integer")
        raw = self.data

        def _iter() -> Iterator[bytes]:
            for start in range(0, len(raw), chunk_size):
                yield raw[start : start + chunk_size]

        return _iter()

    def __repr__(self) -> str:
        # 二进制资产只显示长度，避免日志打印整段图片数据。
        return (
            f"Asset(mime_type={self.mime_type!r}, format={self.format!r}, "
            f"size={self.size!r}, data=<{len(self.data)} bytes>)"
        )


@dataclass(frozen=True)
class Result:
    # task_id 仅异步平台提供；metadata 承载透明背景等非致命警告。
    # frozen 只禁止字段重新赋值，内部 list/dict 仍可变，并非深度不可变。
    provider: str
    assets: list[Asset]
    task_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LocalMedia:
    # 显式声明需要上传的本地文件，防止把普通节点字符串误当作路径。
    path: str | Path


@dataclass(frozen=True)
class UploadedMedia:
    # 已上传到平台的文件引用，原样传给节点，不重复上传或下载。
    reference: str


@dataclass(frozen=True)
class NodeInput:
    # 同一节点可有多个字段，但一次工作流调用中 (node_id, field_name) 必须唯一。
    node_id: str
    field_name: str
    value: str | int | float | bool | LocalMedia | UploadedMedia
