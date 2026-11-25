# 模块：SDK 数据模型
# 业务：定义请求、结果、图片资产与任务状态。
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Asset:
    # url 是交付用 CDN 地址，key 是 S4 对象键；mime_type 来自实际文件内容检查。
    url: str
    key: str
    mime_type: str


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
