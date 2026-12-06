# gd-image-gen-pro API 参考（v0.2.0）

本文档以当前 `src/gd_image/` 的真实代码为唯一事实来源，逐项核对类名、函数名、参数顺序、是否仅关键字参数、类型标注、默认值、返回值与异常。若文档与代码出现差异，以代码为准。

> **v0.2.0 定位**：纯 AI 生成 SDK，零对象存储/存储桶耦合。所有成品只以**临时内存二进制流**返回（`Asset.data` / `open_stream()` / `iter_bytes()`）；SDK 不写磁盘、不使用 `tempfile`、不缓存成品、不维护历史，也不提供任何 `storage` / `bucket` / `delivery` / `save()` 接口。

## 目录

- [0. 通用约定](#0-通用约定)
- [1. 公开导出清单](#1-公开导出清单)
- [2. 配置模块 `gd_image.config`](#2-配置模块-gd_imageconfig)
- [3. 数据模型 `gd_image.models`](#3-数据模型-gd_imagemodels)
- [4. 客户端接口](#4-客户端接口)
- [5. 媒体层 `gd_image._media`](#5-媒体层-gd_image_media)
- [6. 异常体系 `gd_image.errors`](#6-异常体系-gd_imageerrors)
- [7. 运行时与安全契约](#7-运行时与安全契约)
- [附：最小可运行配置骨架](#附最小可运行配置骨架)

## 0. 通用约定

### 0.1 异步与关键字参数

- 所有生成、编辑、工作流、放大方法均为 `async` 方法，调用时必须 `await`。
- 签名中出现 `*` 表示其后的参数只能按关键字传递；本文所有签名都保留源码中的 `*` 位置。
- Client 均支持 `async with`，退出时自动 `aclose()`；也可以显式 `await client.aclose()`。
- 已经不存在 `delivery` 参数、`storage` 参数、`storage_registry` 参数或 `storage_profile()` 方法。

### 0.2 结果与交付

- 所有生成、编辑、工作流、放大方法返回 `Result`；`Result.assets` 是 `list[Asset]`。
- `Asset.data` 是成品原始字节；`Asset.mime_type`/`Asset.format` 由**内容**识别，不信任 URL 后缀或平台 `Content-Type`。
- 一次调用可能返回多张图（或视频），不要假设 `len(result.assets) == 1`。
- 成品只在本次调用内存中有效；调用方读取或复制后，SDK 不再持有任何引用之外的资源。

### 0.3 配置对象

所有 Client 构造函数的第一个参数都是 `config`，类型为 `gd_image.config.Config`。通常通过 `load_config("config.yaml")` 获取。低层平台 Client 在构造时校验平台是否启用、`base_url`/`api_key` 是否存在、超时与轮询参数是否合法；未配置或 `enabled: false` 的平台会抛 `ConfigError`。`GPTImageClient` 只在首次选中某条 relay/t8star 路由时才构造并校验对应低层 Client；`UpscaleClient` 同样只在首次选中某个放大平台时才构造。

---

## 1. 公开导出清单

`from gd_image import ...` 可导入的名字以 `src/gd_image/__init__.py` 的 `__all__` 为准，共 23 个：

| 分类 | 名称 | 说明 |
|---|---|---|
| 统一入口 | `GPTImageClient` | 按模型/分辨率/平台路由到 relay、t8star，并可选用 Seedance 兜底 |
| 统一入口 | `UpscaleClient` | 按算法名 `klein` / `seedvr2` 放大，对业务方屏蔽底层平台 |
| 平台客户端 | `RelayClient` | 自建/中转站同步生图与编辑 |
| 平台客户端 | `T8StarClient` | t8star 异步任务生图与编辑 |
| 平台客户端 | `SeedanceClient` | Seedance 生图、GIF 动图、参考图编辑、Nano Banana |
| 平台客户端 | `RunningHubClient` | RunningHub 工作流执行 |
| 平台客户端 | `ChenyuClient` | Chenyu 低层平台客户端，`klein` / `seedvr2` 放大 |
| 配置 | `Config` | 配置对象，按节惰性解析 |
| 配置 | `load_config` | 从 YAML 文件加载 `Config` |
| 模型 | `Asset` | 单个内存二进制资产 |
| 模型 | `Result` | 一次调用的结果集合 |
| 模型 | `LocalMedia` | 显式标记需要上传的本地文件 |
| 模型 | `UploadedMedia` | 已上传到平台的媒体引用 |
| 模型 | `NodeInput` | RunningHub 工作流节点输入 |
| 异常 | `SDKError` | 所有 SDK 异常的基类 |
| 异常 | `ConfigError` | 配置错误 |
| 异常 | `ValidationError` | 参数/调用方式错误 |
| 异常 | `ProviderError` | 平台请求或任务失败 |
| 异常 | `ProviderProtocolError` | 平台响应结构/协议错误 |
| 异常 | `SubmissionUnknownError` | 收费提交结果未知 |
| 异常 | `TaskTimeoutError` | 整体等待预算耗尽 |
| 异常 | `NoMatchingOutputError` | 没有任何输出匹配请求格式 |
| 异常 | `MediaError` | 下载、重定向、SSRF、限额、Base64 或格式识别失败 |

以下名字可以导入，但**不在**包根 `__all__` 中：

| 名称 | 导入路径 | 说明 |
|---|---|---|
| `MediaDownloader` | `gd_image._media` | 纯内存下载、限额与内容检查 |
| `inspect_bytes` | `gd_image._media` | 从字节识别格式与透明像素 |
| `public_target` | `gd_image._media` | SSRF / DNS Pinning 目标解析 |
| `normalize_format` | `gd_image._media` | 规范化格式名 |
| `FORMATS` | `gd_image._media` | 格式到 MIME 的映射 |
| `IMAGE_FORMATS` | `gd_image._media` | 图片格式集合 |

---

## 2. 配置模块 `gd_image.config`

### 2.1 `load_config`

```python
def load_config(path: str | Path = "config.yaml") -> Config
```

- 读取指定路径的 YAML 文件，使用 `utf-8-sig` 编码，兼容 Windows 编辑器写入的 BOM。
- 通过 `yaml.safe_load` 解析；不自动读取 `.env`，也不会从其他应用配置借用凭证。
- 读取失败、编码失败或 YAML 解析失败时抛 `ConfigError("Cannot read valid YAML configuration")`，并使用 `from None` 隐藏底层异常。
- 文件内容为空时，`Config(None)` 会抛 `ConfigError("Configuration root must be a mapping")`。
- 默认路径是当前进程工作目录下的 `config.yaml`。

### 2.2 `Config`

```python
class Config:
    def __init__(self, data: Mapping)
    def section(self, name: str, *, exclude=(), optional=False) -> dict
    def raw_section(self, name: str, *, optional: bool = False) -> dict
    def __repr__(self)
```

#### `Config(data: Mapping)`

- `data` 必须是 `collections.abc.Mapping`，否则抛 `ConfigError("Configuration root must be a mapping")`。
- 内部会 `deepcopy(dict(data))`，调用方后续修改原字典不会影响 `Config`。
- `Config` 本身不主动解析环境变量；只有调用 `section()` 时才解析。

#### `section(name, *, exclude=(), optional=False) -> dict`

- 读取顶层配置节 `name`。
- `optional=False` 且该节缺失或不是字典：抛 `ConfigError(f"Missing or invalid {name} section")`。
- `optional=True` 且该节缺失：返回 `{}`；若该节存在但不是字典，仍抛 `ConfigError`。
- 只对**顶层、完整值**的 `${NAME}` 字符串做环境变量替换；`prefix-${ENV}`、`${ENV}/suffix` 等部分插值不会替换；不做递归展开。
- 环境变量不存在或值为空字符串时，抛 `ConfigError(f"Missing environment value in {section_label} section")`。
- `exclude` 中的顶层键在解析环境变量之前被跳过；常用于 `t8star` 不要求顶层 `api_key`。
- 返回一个新的顶层字典；嵌套对象不保证深拷贝。需要完全隔离且不解析环境变量时使用 `raw_section`。

#### `raw_section(name, *, optional: bool = False) -> dict`

- 与 `section` 的缺失/类型校验相同。
- 返回未做环境变量替换的**深拷贝**。
- `MediaDownloader.from_config` 使用 `Config.raw_section("media", optional=True)`；没有 `media` 节时返回 `{}`。
- 宿主共享配置中与 SDK 无关的顶层节（例如历史遗留的 `storage:`）不会被读取或校验，因此会被静默忽略。

#### `__repr__()`

固定返回 `"Config(<redacted>)"`，不会输出任何配置值。

### 2.3 环境变量与辅助校验函数

以下函数可从 `gd_image.config` 导入，但不属于包根公开 API：

```python
def resolve_env_mapping(raw: Mapping, section_label: str, *, exclude=()) -> dict
def text(values, key, default=None)
def positive(values, key, default, *, integer=False)
def url(value)
def provider_config(config: Config, provider: str)
def provider_enabled(config: Config, provider: str) -> bool | None
```

| 函数 | 行为 |
|---|---|
| `resolve_env_mapping` | 对映射的一层做完整 `${ENV}` 替换；缺失/为空抛 `ConfigError`；`exclude` 跳过键。 |
| `text` | 要求非空字符串，去掉首尾空白；包含 ASCII 控制字符（`ord(c) < 32`）时抛 `ConfigError`。 |
| `positive` | 要求 `int`/`float`、有限、`> 0`；`integer=True` 时必须是真正的 `int`（`bool` 会被拒绝）。否则抛 `ConfigError`。 |
| `url` | 只接受 `http`/`https`，必须有主机名，且不允许 userinfo、query、fragment、空白或不可打印字符；校验端口；返回去掉末尾 `/` 的值。 |
| `provider_config` | 为平台补齐 `enabled`、`base_url`、`api_key`、`timeout_seconds`、`poll_interval_seconds` 与默认 `model`，并执行校验。 |
| `provider_enabled` | 优先读取 `GD_PROVIDER_<NAME>_ENABLED`，否则读取平台节的 `enabled`。 |

`provider_config` 的默认值：

| 字段 | 默认值 | 校验 |
|---|---|---|
| `enabled` | `True` | 必须是 `bool`；可由环境变量覆盖 |
| `base_url` | 无，必填 | 必须是通过 `url()` 校验的 HTTP(S) URL |
| `api_key` | 无，必填 | 非空字符串，不能含任何空白 |
| `timeout_seconds` | `600` | 正数，非 bool，有限 |
| `poll_interval_seconds` | `3` | 正数，非 bool，有限 |
| `model` | `gpt-image-2.6`（relay/t8star）；`zhenzhen-image-g-v2.6-lowprice`（seedance） | 非空字符串；runninghub/chenyu 不设置默认 model |

### 2.4 配置节

#### 2.4.1 `image`

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `output_format` | `str` | `"jpg"` | `GPTImageClient.generate/edit` 未显式传 `output_format` 时的默认值；合法值 `jpg`、`jpeg`、`png`、`webp`；`jpg` 会向上游映射为 `jpeg` |

#### 2.4.2 `media`（可选，纯内存限制）

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `connect_timeout_seconds` | 正数 | `10` | 下载连接超时 |
| `read_timeout_seconds` | 正数 | `120` | 下载读取超时 |
| `max_download_bytes` | 正整数 | `52428800`（50 MB） | 单个产物最大字节数；同时约束 URL 下载、Base64 解码与原始字节 |
| `max_image_pixels` | 正整数 | `40000000` | 解码后最大像素数（宽 × 高） |

- 所有字段可选；完整值 `${ENV}` 形式的环境变量会被解析。
- 不存在 `storage`、`bucket`、`max_memory_bytes`、`profiles` 等字段；如果宿主配置保留 `storage:`，SDK 不会读取它。
- 非法值（0、负数、`bool`、字符串、浮点数用于整数字段等）抛 `ConfigError("Configuration field must be positive: ...")`。

#### 2.4.3 `relay`

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `enabled` | `bool` | `True` | 平台开关 |
| `base_url` | `str` | 无，必填 | 中转站 API 根地址，例如 `https://relay.example.com/v1` |
| `api_key` | `str` | 无，必填 | 中转站 Bearer Key；`GPTImageClient` 直接使用该字段 |
| `model` | `str` | `"gpt-image-2.6"` | 低层 `RelayClient` 的默认模型；`GPTImageClient` 由路由覆盖 |
| `timeout_seconds` | 正数 | `600` | 单次调用总预算 |
| `poll_interval_seconds` | 正数 | `3` | 统一解析字段；Relay 本身不轮询 |
| `routes` | `Mapping` | 无 | 仅供 `GPTImageClient` 路由使用，结构见 4.2 |

relay 只有一组凭证；`routes` 的叶子只需 `model`，`credential` 字段对 relay 不生效。

#### 2.4.4 `t8star`

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `enabled` | `bool` | `True` | 平台开关 |
| `base_url` | `str` | 无，必填 | t8star API 根地址 |
| `api_key` | `str` | 低层 Client 必填 | 低层 `T8StarClient` 使用；`GPTImageClient` 会排除该字段并改用路由凭证 |
| `model` | `str` | `"gpt-image-2.6"` | 低层默认模型；`GPTImageClient` 由路由覆盖 |
| `timeout_seconds` | 正数 | `600` | 单次调用总预算 |
| `poll_interval_seconds` | 正数 | `3` | 轮询间隔 |
| `credentials` | `Mapping[str, str]` | 无 | 命名凭证表，供 `GPTImageClient` 路由选择 |
| `routes` | `Mapping` | 无 | `模型 -> 分辨率 -> {model, credential}` |

`GPTImageClient` 只解析实际选中路由的 `credentials[credential]`；未选中的凭证不需要设置环境变量。路由凭证值支持完整的 `${ENV}` 形式，并在选中时解析。

#### 2.4.5 `seedance`

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `enabled` | `bool` | `True` | 平台开关 |
| `base_url` | `str` | 无，必填 | Seedance API 根地址 |
| `api_key` | `str` | 无，必填 | Bearer Key |
| `model` | `str` | `"zhenzhen-image-g-v2.6-lowprice"` | 默认模型 |
| `timeout_seconds` | 正数 | `600` | 单次调用总预算 |
| `poll_interval_seconds` | 正数 | `3` | 轮询间隔 |

#### 2.4.6 `runninghub`

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `enabled` | `bool` | `True` | 平台开关 |
| `base_url` | `str` | 无，必填 | RunningHub API 根地址 |
| `api_key` | `str` | 无，必填 | 创建接口写入 JSON 的 `apiKey`；查询/上传使用 Bearer |
| `timeout_seconds` | 正数 | `600` | 单次调用总预算 |
| `poll_interval_seconds` | 正数 | `3` | 轮询间隔 |

RunningHub 没有默认 `model`。

#### 2.4.7 `chenyu`

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `enabled` | `bool` | `True` | 平台开关 |
| `base_url` | `str` | 无，必填 | Chenyu API 根地址 |
| `api_key` | `str` | 无，必填 | Bearer Key |
| `timeout_seconds` | 正数 | `600` | 单次调用总预算 |
| `poll_interval_seconds` | 正数 | `3` | 轮询间隔 |

Chenyu 没有默认 `model`。

### 2.5 平台启用开关

- 每个平台节可写 `enabled: true|false`，缺省为 `true`。
- 环境变量 `GD_PROVIDER_<NAME>_ENABLED` 优先级更高，其中 `<NAME>` 是平台名的全大写：`GD_PROVIDER_RELAY_ENABLED`、`GD_PROVIDER_T8STAR_ENABLED`、`GD_PROVIDER_SEEDANCE_ENABLED`、`GD_PROVIDER_RUNNINGHUB_ENABLED`、`GD_PROVIDER_CHENYU_ENABLED`。
- 环境变量只接受精确的 `"0"` 或 `"1"`；其他值抛 `ConfigError(f"Invalid boolean override for {provider}")`。
- 平台节缺失时，`provider_enabled()` 返回 `None`，表示该平台不参与自动路由；直接构造该平台 Client 会抛 `ConfigError`。
- `GPTImageClient` 自动路由只考虑 `enabled is True` 的平台；显式指定 `enabled is False` 的平台立即抛 `ConfigError`。

---

## 3. 数据模型 `gd_image.models`

### 3.1 `Asset`

```python
@dataclass(frozen=True)
class Asset:
    data: bytes
    mime_type: str
    format: str = ""
    size: int = 0

    def __post_init__(self) -> None
    def open_stream(self) -> io.BytesIO
    def iter_bytes(self, chunk_size: int = 65536) -> Iterator[bytes]
    def __repr__(self) -> str
```

字段顺序即位置参数顺序：

| 字段 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `data` | `bytes` | 必填 | 成品原始字节；必须是非空 `bytes` |
| `mime_type` | `str` | 必填 | 如 `image/png`、`image/jpeg`、`image/webp`、`image/gif`、`video/mp4` |
| `format` | `str` | `""` | 由内容识别出的短格式：`png`、`jpg`、`webp`、`gif`、`mp4` |
| `size` | `int` | `0` | 字节数；`0` 表示自动取 `len(data)` |

`__post_init__` 校验：

- `data` 不是 `bytes` 或为空：`ValidationError("Asset data must be nonempty bytes")`；
- `mime_type` 不是非空字符串：`ValidationError("Asset mime_type must be a nonempty string")`；
- `size == 0`：自动设置为 `len(data)`；
- `size` 不是真正的 `int`（`bool` 也被拒绝）或与 `len(data)` 不一致：`ValidationError("Asset size must match data length")`。

#### `open_stream(self) -> io.BytesIO`

- 每次调用返回**全新的独立** `io.BytesIO`；关闭其中一个不会影响另一个。

#### `iter_bytes(self, chunk_size: int = 65536) -> Iterator[bytes]`

- 返回同步迭代器，按 `chunk_size` 分块产出 `bytes`。
- 在返回迭代器之前完成参数校验：`type(chunk_size) is int` 且 `chunk_size > 0`，否则抛 `ValidationError("chunk_size must be a positive integer")`；`bool`、`float`、字符串等都会被拒绝。
- 默认块大小为 `65536` 字节。

#### `__repr__(self) -> str`

- 只显示二进制长度，不输出内容：

```python
Asset(mime_type='image/png', format='png', size=1024, data=<1024 bytes>)
```

`Asset` 没有 `url`、`key`、`delivery` 字段，也没有 `save()` 方法；SDK 绝不替调用方写磁盘。

### 3.2 `Result`

```python
@dataclass(frozen=True)
class Result:
    provider: str
    assets: list[Asset]
    task_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `provider` | `str` | 实际产出平台：`relay`、`t8star`、`seedance`、`runninghub`、`chenyu` |
| `assets` | `list[Asset]` | 交付成功的内存资产；至少一个（否则抛异常） |
| `task_id` | `str \| None` | 异步平台的任务 ID；relay 为 `None` |
| `metadata` | `dict[str, Any]` | 非致命警告，典型为 `{"warnings": [...]}`；无警告时为 `{}` |

`frozen=True` 不会阻止修改 `assets` 列表或 `metadata` 字典。

### 3.3 `LocalMedia`

```python
@dataclass(frozen=True)
class LocalMedia:
    path: str | Path
```

- 显式声明“这是需要上传的本地文件”，避免普通节点字符串被误当成路径。
- 路径按当前进程工作目录解析，并会 `expanduser()`、`resolve()`。
- 文件必须存在、可读且是普通文件。

### 3.4 `UploadedMedia`

```python
@dataclass(frozen=True)
class UploadedMedia:
    reference: str
```

- 表示已经上传到平台的媒体引用，原样作为节点值传递，不重复上传或下载。
- `reference` 必须是非空字符串。

### 3.5 `NodeInput`

```python
@dataclass(frozen=True)
class NodeInput:
    node_id: str
    field_name: str
    value: str | int | float | bool | LocalMedia | UploadedMedia
```

- 一次工作流调用中 `(node_id, field_name)` 必须唯一，否则 `ValidationError("Duplicate node and field input")`。
- `value` 可以是有限标量，或显式的 `LocalMedia` / `UploadedMedia`。
- 不接受 `None`、列表、字典、NaN、无穷大等值。

---

## 4. 客户端接口

### 4.1 生命周期与通用参数

所有 6 个 Client 都支持：

```python
async with SomeClient(config, ...) as client:
    ...

# 或
client = SomeClient(config, ...)
try:
    ...
finally:
    await client.aclose()
```

低层平台 Client 的构造签名统一为：

```python
SomeClient(config, *, transport=None, download_transport=None, media_downloader=None)
```

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `config` | `Config` | 必填 | 配置对象 |
| `transport` | `httpx.AsyncBaseTransport \| None` | `None` | 平台 HTTP transport；主要用于测试/自定义网络 |
| `download_transport` | `httpx.AsyncBaseTransport \| None` | `None` | 结果下载 transport；不传时由 SDK 创建 |
| `media_downloader` | `MediaDownloader \| None` | `None` | 外部注入的共享下载器；生命周期由调用方负责 |

通用行为：

- 低层平台 Client 在构造时会调用 `provider_enabled()`：平台未配置或被禁用时抛 `ConfigError`；随后调用 `provider_config()` 校验 `base_url`、`api_key` 等。
- 未注入 `media_downloader` 时，Client 会用 `MediaDownloader.from_config(config, download_transport=download_transport)` 自建下载器，并在 `aclose()` 时关闭它；注入的下载器不会被关闭。
- 平台 HTTP 客户端禁用环境代理（`trust_env=False`）和自动重定向（`follow_redirects=False`）。
- 所有结果交付都经过 `Runtime.deliver`：`call.stage` 设为 `"media"`，逐项下载/解码到内存并检查格式。

### 4.2 `GPTImageClient`（统一路由入口）

```python
class GPTImageClient:
    def __init__(self, config, *, transports=None)
    async def generate(
        self, *, prompt: str, model: str = "flare", resolution: str = "1k", provider: str = "auto",
        aspect_ratio: str = "auto", output_format: str | None = None,
    )
    async def edit(
        self, *, prompt: str, images: list, model: str = "flare", resolution: str = "1k",
        provider: str = "auto", aspect_ratio: str = "auto", output_format: str | None = None,
    )
    async def aclose(self)
```

#### `__init__(config, *, transports=None)`

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `config` | `Config` | 必填 | 配置对象；需为实际选中的 provider 提供 `routes`，`image` 与 `seedance` 可选 |
| `transports` | `dict \| None` | `None` | 可选键：`"relay"`、`"t8star"`、`"seedance"`、`"media"` |

- 构造时创建**一个** `MediaDownloader`（`download_transport=transports.get("media")`），并传给所有子 Client 共享。
- 已移除 `storage`、`delivery`、`storage_profile()`。

#### `generate(...)`

| 参数 | 类型 | 默认值 | 合法值/说明 |
|---|---|---|---|
| `prompt` | `str` | 必填 | 提示词；当 `aspect_ratio != "auto"` 时必须为非空字符串 |
| `model` | `str` | `"flare"` | `flare`、`sunburst` |
| `resolution` | `str` | `"1k"` | `1k`、`2k`，大小写不敏感 |
| `provider` | `str` | `"auto"` | `auto`、`relay`、`t8star` |
| `aspect_ratio` | `str` | `"auto"` | `auto`、`1:1`、`3:2`、`2:3`、`3:4`、`4:3`、`16:9`、`9:16`、`21:9` |
| `output_format` | `str \| None` | `None` | `jpg`、`jpeg`、`png`、`webp`；`None` 时读 `image.output_format`，再缺省为 `jpg` |

#### `edit(...)`

参数同上，另需 `images: list`（本地参考图路径列表；由底层 provider 校验）。

#### 参数校验顺序

`_run()` 在发出任何收费请求之前依次执行：

1. `output_format`：`None` 时读 `image.output_format`，再缺省 `jpg`；必须在 `jpg/jpeg/png/webp` 中，`jpg` 映射为 `jpeg`。
2. `model` 必须在 `flare/sunburst` 中。
3. `resolution` 必须是字符串且小写后为 `1k/2k`。
4. `aspect_ratio` 必须是 `auto` 或允许的比例；固定比例时 `prompt` 必须非空，并在开头添加 `生图尺寸比例：{ratio}。\n`。
5. `provider` 必须在 `auto/relay/t8star` 中。
6. `provider="relay"` 且 `resolution="2k"` 时抛 `ValidationError("relay supports only 1k")`。
7. 显式指定且被禁用的平台抛 `ConfigError`。
8. 构造候选平台列表；若为空抛 `ValidationError("No image provider is enabled")`。

#### 比例到请求尺寸映射

| `aspect_ratio` | `1k` size | `2k` size |
|---|---|---|
| `1:1` | `1024x1024` | `2048x2048` |
| `3:2` | `1536x1024` | `3072x2048` |
| `2:3` | `1024x1536` | `2048x3072` |
| `3:4` | `1024x1360` | `2048x2720` |
| `4:3` | `1360x1024` | `2720x2048` |
| `16:9` | `1536x864` | `3072x1728` |
| `9:16` | `864x1536` | `1728x3072` |
| `21:9` | `1792x768` | `3584x1536` |

`aspect_ratio="auto"` 时不下发 `size`，也不添加提示词前缀。SDK 不裁剪、不缩放返回图片，真实尺寸以平台返回为准。

#### 路由与备份规则

| 条件 | 候选平台顺序 |
|---|---|
| `provider="auto"` + `resolution="1k"` | `relay`（若启用）→ `t8star`（若启用）→ `seedance`（若启用且配置节非空） |
| `provider="auto"` + `resolution="2k"` | `t8star`（若启用）→ `seedance`（若启用且配置节非空） |
| `provider="relay"` / `provider="t8star"` | 只尝试该平台，不切换 |

补充规则：

- Seedance 兜底使用其配置的默认低价模型，不会转发 `model` 参数；只接收 `prompt`、`images`、`resolution`、`aspect_ratio`、`output_format`。
- 只有 `ProviderError` 才触发切换；`ConfigError`、`ValidationError`、`MediaError`、`asyncio.CancelledError` 直接向外传播。
- `ProviderError.stage == "media"` 时不再切换，避免“图已生成但下载/检查失败”后再次发起收费生成。
- 每个平台尝试独立建立 `timeout_seconds` 预算；自动路由总耗时可能达到多个平台预算之和。
- 提交结果未知（`SubmissionUnknownError`）也可能触发切换；原平台任务未被撤销，存在两边都生成并计费的可能。
- 每条 `(provider, model, resolution)` 路由缓存独立低层 Client，鉴权固定在该 Client 中，避免并发串 Key。

#### 输出格式与警告

- 交付时按真实内容识别格式，不信任扩展名或平台 `Content-Type`。
- 请求 `jpg/jpeg` 但实际收到 `png`，或请求 `png` 但实际收到 `jpg`：保留实际格式，并在 `Result.metadata["warnings"]` 记录 `Output format mismatch...`；同时写一条 SDK warning 日志。
- 请求其他格式但实际不符：抛 `MediaError("Output format differs from requested format")`。
- 请求透明背景（仅低层 Relay 有该参数）但输出没有透明像素：保留成品并记录 warning，不自动改图或重生成。
- `Result.metadata` 不包含路由信息。

#### `aclose()`

- 关闭所有已创建的子 Client，然后关闭共享 `MediaDownloader`（只关闭一次）。
- 重复调用是安全的；关闭后再调用 `generate`/`edit` 会抛 `ValidationError("Client is closed")`。

### 4.3 `RelayClient`

```python
class RelayClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None)
    async def generate(
        self, *, prompt: str, model: str | None = None, size: str | None = None, n: int = 1,
        quality: str = "medium", output_format: str = "png",
        output_compression: int | None = None, background: str | None = None,
    ) -> Result
    async def edit(
        self, *, prompt: str, images: list[str | Path], model: str | None = None,
        size: str | None = None, n: int = 1, quality: str = "medium",
        output_format: str = "png", output_compression: int | None = None,
        background: str | None = None, mask: str | Path | None = None,
        input_fidelity: str | None = None,
    ) -> Result
    async def aclose(self)
```

| 参数 | 类型 | 默认值 | 合法值/说明 |
|---|---|---|---|
| `prompt` | `str` | 必填 | 非空字符串 |
| `images` | `list[str \| Path]` | `edit` 必填 | 非空列表；每项必须是存在且可读的本地普通文件 |
| `model` | `str \| None` | `None` | 非空字符串；`None` 时使用配置 `model` 或默认 `gpt-image-2.6` |
| `size` | `str \| None` | `None` | `auto` 或 `WIDTHxHEIGHT`，宽高为正整数；`None` 视为 `auto` |
| `n` | `int` | `1` | 目前只允许 `1`（`True` 也会被拒绝） |
| `quality` | `str` | `"medium"` | `low`、`medium`、`high`、`auto` |
| `output_format` | `str` | `"png"` | `png`、`jpeg`、`webp` |
| `output_compression` | `int \| None` | `None` | `0..100` 的整数；仅 `jpeg`/`webp` 允许 |
| `background` | `str \| None` | `None` | `None`、`transparent`、`opaque`、`auto` |
| `mask` | `str \| Path \| None` | `None` | 仅 `edit`；可读本地文件 |
| `input_fidelity` | `str \| None` | `None` | 仅 `edit`；`None`、`low`、`high` |

行为：

- 生图：`POST {base_url}/images/generations`，非流式 JSON；编辑：`POST {base_url}/images/edits`，multipart；单图字段名 `image`，多图重复 `image[]`；可带 `mask` 和 `input_fidelity`。
- 请求体使用 `output_format`（不是 `response_format`）；`output_compression` 仅在显式提供时发送。
- `background="transparent"` 与 `output_format="jpeg"` 互斥，提交前抛 `ValidationError`。
- 提交只允许对明确的 HTTP 429 拒绝重试，最多 3 次；其他提交错误只尝试一次；提交阶段网络中断抛 `SubmissionUnknownError`。
- 响应读取 `data` 列表；每个输出至少要有非空字符串 `url` 或 `b64_json`，否则抛 `ProviderProtocolError`；同时有 URL 与 Base64 时优先 URL。
- Relay 为同步接口，`Result.task_id` 为 `None`。

### 4.4 `T8StarClient`

```python
class T8StarClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None)
    async def generate(
        self, *, prompt: str, model: str | None = None, size: str | None = None,
        n: int = 1, output_format: str | None = None,
    ) -> Result
    async def edit(
        self, *, prompt: str, images: list[str | Path], model: str | None = None,
        size: str | None = None, output_format: str | None = None,
    ) -> Result
    async def aclose(self)
```

| 参数 | 类型 | 默认值 | 合法值/说明 |
|---|---|---|---|
| `prompt` | `str` | 必填 | 非空字符串 |
| `images` | `list[str \| Path]` | `edit` 必填 | 非空列表；本地可读普通文件 |
| `model` | `str \| None` | `None` | 非空字符串；`None` 时使用配置 `model` 或 `gpt-image-2.6` |
| `size` | `str \| None` | `None` | 非空字符串；仅在显式提供时发送 |
| `n` | `int` | `1` | 仅 `generate`；必须为真整数且 `>= 1` |
| `output_format` | `str \| None` | `None` | `jpg`、`jpeg`、`png`、`webp`；`jpg` 映射为 `jpeg`；`None` 时不发送 |

行为：

- 生图：`POST {base_url}/images/generations?async=true`；编辑：`POST {base_url}/images/edits?async=true`，multipart，多图重复 `image` 字段；编辑不发送 `n`。
- 提交响应兼容根级 `task_id` 与旧式 `{"code": "success", "data": "<task_id>"}`。
- 轮询：`GET {base_url}/images/tasks/{task_id}`；查询返回必须 `code == "success"`，且 `data.task_id` 与提交任务 ID 一致。
- 等待状态：`NOT_START`、`IN_PROGRESS`；成功：`SUCCESS`，结果取 `data.data.data`；失败：`FAILURE` → `ProviderError`；未知状态 → `ProviderProtocolError`。
- 查询请求最多 3 次尝试，仅对 429/500/502/503/504 重试；提交不做自动重发。

### 4.5 `SeedanceClient`

```python
class SeedanceClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None)
    async def generate(
        self, *, prompt: str, model: str | None = None, resolution: str = "1k",
        aspect_ratio: str = "auto", output_format: str = "png", images: list | None = None,
    ) -> Result
    async def edit(
        self, *, prompt: str, images: list, model: str | None = None,
        resolution: str = "1k", aspect_ratio: str = "auto", output_format: str = "png",
    ) -> Result
    async def aclose(self)
```

| 参数 | 类型 | 默认值 | 合法值/说明 |
|---|---|---|---|
| `prompt` | `str` | 必填 | 非空字符串 |
| `model` | `str \| None` | `None` | `None` 时使用配置 `model` 或 `zhenzhen-image-g-v2.6-lowprice` |
| `resolution` | `str` | `"1k"` | `1k`、`2k` |
| `aspect_ratio` | `str` | `"auto"` | `auto`、`1:1`、`3:2`、`2:3`、`3:4`、`4:3`、`16:9`、`9:16`、`21:9` |
| `output_format` | `str` | `"png"` | `png`、`jpg`、`jpeg`、`webp`、`gif`；`jpg` 映射为 `jpeg` |
| `images` | `list \| None` | `None` | 本地路径或 `http(s)` URL；非空时为 1–16 项（Nano Banana 最多 14 项） |

普通模型约束：

- `output_format` 只能 `png`/`jpeg`/`webp`/`gif`；GIF 只能文生图、`aspect_ratio="auto"`，请求体不发送 `size`。
- 非 GIF 请求发送 `quality="high"`、`output_format`、`resolution`、`n=1`，非 `auto` 时发送 `size`。
- 静态图交付不强制格式一致：实际返回 PNG/JPG/WebP 都保留实际格式。

Nano Banana（`model == "zhenzhen-image-nb-2.1-lowprice"`）：

- 不支持 GIF；`aspect_ratio` 仍必须在允许集合中；最多 14 张参考图。
- 请求体不发送 `output_format`/`quality`；`size` 传比例字符串，`metadata` 传 `{"resolution": resolution}`。
- 交付时不设置期望格式，不做格式不符报错。

上传与轮询：

- 本地图片逐张上传到 `POST {base_url}/v1/files/upload`，返回 `url` 后作为参考图；`http(s)` URL 原样使用。
- 提交：`POST {base_url}/v1/image/generations`；任务 ID 取响应 `task_id` 或 `id`；轮询：`GET {base_url}/v1/image/generations/{run_id}`。
- 等待状态：`NOT_START`、`SUBMITTED`、`QUEUED`、`IN_PROGRESS`、`PROCESSING`、`RUNNING`；失败状态：`FAILURE`、`FAILED`、`CANCELLED`、`CANCELED`、`ERROR`。
- 成功时结果 URL 取 `result_url`，或 `data.content.image_url`；缺失抛 `ProviderProtocolError`。
- 配额不足（`code == "insufficient_user_quota"`）在提交阶段抛 `ProviderError`，`code` 保留该值。

### 4.6 `RunningHubClient`

```python
class RunningHubClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None)
    async def run_workflow(
        self, workflow_id: str, inputs: list[NodeInput], *,
        output_formats: list[str] | None = None,
    ) -> Result
    async def aclose(self)
```

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `workflow_id` | `str` | 必填 | 非空工作流 ID |
| `inputs` | `list[NodeInput]` | 必填 | 节点输入列表；每项必须是 `NodeInput` |
| `output_formats` | `list[str] \| None` | `None` | `None` 表示交付全部输出；否则必须是非空列表 |

输入处理：

- `output_formats` 会逐个 `normalize_format()`，支持 `png`、`jpg`、`jpeg`、`webp`、`gif`、`mp4`；带前导 `.`、大小写混用也可；结果去重并保持首次出现顺序。
- 先验证全部节点，再上传素材；`(node_id, field_name)` 必须唯一。
- `LocalMedia` 路径必须可读；扩展名必须在 `jpg`、`jpeg`、`png`、`webp`、`zip`、`mp3`、`wav`、`flac`、`mp4`、`avi`、`mov`、`mkv` 中；同一次调用引用同一路径时只上传一次。
- `UploadedMedia.reference` 必须非空；其他值只能是 `str`、`int`、`float`、`bool`，且 `float` 必须有限。

平台流程：

1. 上传本地素材：`POST {base_url}/openapi/v2/media/upload/binary`，multipart 字段 `file`，Bearer 鉴权；响应 `data.fileName` 作为节点引用。
2. 创建工作流：`POST {base_url}/task/openapi/create`，JSON 内 `apiKey`、`workflowId`、`nodeInfoList`；返回 `code` 必须是整数 `0`；`data.taskId` 转为任务 ID。
3. 轮询：`POST {base_url}/openapi/v2/query`，Bearer 鉴权；根级 `taskId` 必须与提交一致；`SUCCESS` 时 `results` 必须是非空列表且每项含非空字符串 `url`。
4. 交付：逐个在内存中下载并按真实内容识别格式；不在 `output_formats` 中的结果会被跳过（但仍会下载检查）；全部跳过时抛 `NoMatchingOutputError`。

### 4.7 `ChenyuClient`

```python
class ChenyuClient:
    def __init__(self, config, *, transport=None, download_transport=None, media_downloader=None)
    async def upscale(self, image: str | LocalMedia, method: str) -> Result
    async def aclose(self)
```

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `image` | `str \| LocalMedia` | 必填 | 本地文件用 `LocalMedia` 包装；字符串形式仅支持 `http://`/`https://` URL |
| `method` | `str` | 必填 | `klein` 或 `seedvr2` |

行为：

- `method` 不是 `klein`/`seedvr2` 时抛 `ValidationError("method must be klein or seedvr2")`。
- 本地图先上传：`POST {base_url}/api/open/v2/assets`，multipart 字段 `file`，表单 `media_type=image`、`purpose=temp_input`，返回 `asset_uri`。
- 提交工作流：`POST {base_url}/api/open/v2/workflow/run/submit`，携带固定 `workflow_id`/`revision_id`、随机 `idempotency_key`、`accept_external_cost_risk=False`、输入图节点与放大像素（百万）`8`；`klein` 另加 `node_12_text="UHD, 4K"`、`node_66_sampler_name="euler"`、`node_66_scheduler="simple"`。
- 任务 ID 取 `run_order_id`；轮询 `GET {base_url}/api/open/v2/workflow/run/execution?run_order_id=...`。
- 状态大小写不敏感：成功 `succeeded`/`success`/`completed`/`complete`；失败 `failed`/`failure`/`cancelled`/`canceled`/`error`；等待 `queued`/`pending`/`pending_review`/`running`/`submitted`/`submitting`/`processing`/`executing`；其他抛 `ProviderProtocolError`。
- 成功时从 `outputs`（节点名 → URL 列表）收集非空字符串 URL；没有 URL 抛 `ProviderProtocolError`。
- 交付格式集合为 `png`、`jpg`、`jpeg`、`webp`；实际格式由内容识别。
- 平台拒绝时 `ProviderError.code` 为平台 `code`，message 中可能包含截断至 200 字符的 `msg`。

> 注意：`upscale` 的字符串分支只走 URL；传普通本地路径字符串不会被视为文件路径。本地文件请使用 `LocalMedia("path")`。Chenyu 的上传与提交使用普通请求语义，网络传输失败会抛 `ProviderError("Platform transport failed")`，而不是 `SubmissionUnknownError`。

### 4.8 `UpscaleClient`（推荐的放大入口）

```python
class UpscaleClient:
    def __init__(self, config, *, transports=None)
    async def upscale(self, image: str | LocalMedia, method: str, *, provider: str = "auto") -> Result
    async def aclose(self)
```

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `image` | `str \| LocalMedia` | 必填 | 本地文件用 `LocalMedia` 包装；字符串形式仅支持 `http://`/`https://` URL |
| `method` | `str` | 必填 | 具体算法名：`klein` 或 `seedvr2` |
| `provider` | `str` | `"auto"` | `auto` 或 `chenyu`；显式平台禁用自动切换 |

行为：

- 门面只做平台选择与转发；`method` 的合法性由底层算法实现校验，非 `klein`/`seedvr2` 时抛 `ValidationError("method must be klein or seedvr2")`。
- `provider` 不是 `auto`/`chenyu` 时抛 `ValidationError("provider must be auto or chenyu")`。
- 显式 `provider="chenyu"` 且 `chenyu.enabled = false`（含环境变量覆盖）时抛 `ConfigError("chenyu provider is disabled by configuration")`。
- `provider="auto"` 只从 `provider_enabled(...) is True` 的平台中选；当前候选只有 `chenyu`，全部未启用时抛 `ValidationError("No upscale provider is enabled")`。
- 当前底层固定为 `ChenyuClient`，按平台懒加载并缓存；`ChenyuClient` 作为低层平台客户端保留，协议细节见 4.7。
- 只有 `ProviderError` 会进入兜底循环；`exc.stage == "media"` 或已无候选时直接抛出（与 `GPTImageClient` 一致）。
- `transports` 可传 `{"chenyu": ..., "media": ...}` 注入 `httpx` 传输；`aclose()` 先关全部子客户端，再在 `finally` 中幂等关闭共享媒体下载器。
- 关闭后再调用 `upscale` 抛 `ValidationError("Client is closed")`；`aclose()` 可重复调用。

---

## 5. 媒体层 `gd_image._media`

该模块是 SDK 内部的纯内存下载与检查实现，不在包根 `__all__` 中，但其中的异常语义直接影响 `MediaError` 的触发点。

### 5.1 常量与工具

```python
FORMATS = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "mp4": "video/mp4"}
IMAGE_FORMATS = {"png", "jpg", "webp", "gif"}

def normalize_format(value) -> str
def inspect_bytes(raw: bytes, max_pixels: int) -> tuple[str, bool]
async def public_target(raw) -> tuple[httpx.URL, httpx.URL]
```

| 名称 | 行为 |
|---|---|
| `normalize_format` | 要求字符串；去空白、转小写、去掉前导 `.`；`jpeg` 归一化为 `jpg`；必须在 `FORMATS` 中，否则 `ValidationError("Supported output formats: png, jpg, webp, gif, mp4")` |
| `inspect_bytes` | **只读内存字节**，ZERO 磁盘 I/O、ZERO `tempfile`；MP4 检查 `raw[:64]` 的 `ftyp` 品牌与首个 box 大小（`16 <= size <= len(raw)`）；图片用 `io.BytesIO` + Pillow `verify()`/`load()`，限制像素并检测真实 Alpha；成功返回 `(fmt, transparent)` |
| `public_target` | 只允许 http/https、无 userinfo/fragment；DNS 解析结果必须全部为公网 IP；返回 `(原始 URL, 固定 IP 的 URL)` |

失败语义：

- `inspect_bytes` 对无效/损坏/超限/不支持的图片、截断或未知 MP4 内容统一抛 `MediaError("Invalid, oversized or unsupported media content")`。
- `public_target` 失败统一抛 `MediaError("Unsafe or unresolvable output URL")`。

透明像素检测：调色板（`P` 模式）带 `transparency` 信息时先转 `RGBA`，再检查 Alpha 通道是否存在非 255 像素；仅“存在 Alpha 通道”不等于透明。

### 5.2 `MediaDownloader`

```python
class MediaDownloader:
    def __init__(
        self, *, connect_timeout=10, read_timeout=120, max_bytes=52_428_800,
        max_pixels=40_000_000, download_transport=None,
        target_resolver=None, retry_delay_fn=None,
    )
    @classmethod
    def from_config(
        cls, config=None, *, download_transport=None,
        target_resolver=None, retry_delay_fn=None,
    )
    async def __aenter__(self)
    async def __aexit__(self, *exc)
    async def aclose(self)
    async def run_worker(self, function, *args)
    async def download_bytes(self, source: str, call=None) -> bytes
    async def decode_base64(self, encoded: str) -> bytes
    async def prepare(self, *, source_url=None, encoded=None, data=None, call=None) -> tuple[bytes, str, bool]
```

| 成员 | 行为 |
|---|---|
| `__init__` | 保存超时/上限；创建独立 `httpx.AsyncClient`：`trust_env=False`、`follow_redirects=False`、`max_keepalive_connections=0`；不携带任何平台鉴权 |
| `from_config` | 只读取可选 `media:` 的 `connect_timeout_seconds`、`read_timeout_seconds`、`max_download_bytes`、`max_image_pixels`，做 `${ENV}` 替换与 `positive()` 校验；默认 `10/120/52428800/40000000`；**未知顶层节（含 `storage:`）静默忽略** |
| `download_bytes` | 3 次尝试；每次最多 6 跳重定向且每跳重新 `public_target`；固定 IP + 保留 `Host`/SNI；`Content-Length` 预检 + 逐块内存计数；空响应/超限/状态码错误抛 `MediaError`；对 `429/500/502/503/504` 与 `httpx.TransportError`/`httpx.DecodingError` 重试 |
| `decode_base64` | 要求字符串且长度不超过 `(max_bytes + 2) // 3 * 4`；严格 `base64.b64decode(validate=True)` 在 `run_worker` 中执行；解码后必须 `0 < len(raw) <= max_bytes`；失败抛 `MediaError` |
| `prepare` | 源优先级 `source_url` > `encoded` > `data`；统一做大小校验后调用 `inspect_bytes`；返回 `(raw, fmt, transparent)` |
| `run_worker` | 用 `asyncio.to_thread` 执行阻塞操作（严格解码/内容检查）；`asyncio.shield` 保护；取消时先等线程退出再传播 `CancelledError`；任务由 `aclose()` 等待 |
| `aclose` | 等待所有后台任务结束，然后关闭 HTTP 客户端；幂等 |

`download_bytes` 的错误消息包括：`Redirect has no location`、`Output download failed`（带 `code`）、`Invalid or excessive download size`、`Output exceeds download size limit`、`Empty output`、`Too many output redirects`、`Output download transport failed`。

`decode_base64` 的错误消息包括：`Invalid or excessive Base64 output`、`Invalid Base64 output`、`Invalid or excessive media bytes`。

### 5.3 运行时交付

`Runtime.deliver(outputs, call, *, formats=None, expected=None, transparent=False)`：

1. `call.stage = "media"`。
2. 先校验整批输出结构：必须是非空列表，每项是 dict，且至少一个非空字符串 `url` 或 `b64_json`；否则 `ProviderProtocolError`。
3. 逐项调用 `MediaDownloader.prepare`；`discovered` 记录识别出的真实格式。
4. 若 `expected` 与真实格式不符：
   - `png`/`jpg` 互变：保留实际格式，写 `Result.metadata["warnings"]` 与 SDK warning 日志；
   - 其他不符：抛 `MediaError("Output format differs from requested format")`。
5. 若 `formats` 不为 `None` 且真实格式不在其中：跳过该项（仍已下载检查）。
6. `transparent=True` 但实际无透明像素：保留成品并记录 warning。
7. 追加 `Asset(data=raw, mime_type=FORMATS[fmt], format=fmt, size=len(raw))`。
8. 全部被过滤时抛 `NoMatchingOutputError`；否则返回 `Result(provider, assets, task_id, metadata)`。
9. `MediaError` 会附加 `completed_assets`、`failed_index`、`provider`、`task_id`、`stage` 后重新抛出。

---

## 6. 异常体系 `gd_image.errors`

### 6.1 继承树

```text
SDKError
├── ConfigError
├── ValidationError
├── ProviderError
│   ├── ProviderProtocolError
│   ├── SubmissionUnknownError
│   └── TaskTimeoutError
├── NoMatchingOutputError
└── MediaError
```

注意：`NoMatchingOutputError` 和 `MediaError` 直接继承 `SDKError`，不是 `ProviderError`；捕获 `ProviderError` 不会捕获它们，自动路由也不会因它们切换平台。

### 6.2 公共属性

```python
class SDKError(Exception):
    def __init__(self, message, *, provider=None, task_id=None, stage=None, code=None)
```

| 属性 | 类型 | 说明 |
|---|---|---|
| `provider` | `str \| None` | 平台名 |
| `task_id` | `str \| None` | 平台任务 ID（若已知） |
| `stage` | `str \| None` | 失败阶段，常见 `prepare`、`upload_input`、`submit`、`poll`、`media`、`filter` |
| `code` | 任意安全值 | 平台状态码/错误码或 HTTP 状态码；SDK 只放安全值 |

其余异常类继承 `SDKError` 的构造方式，只有三个类覆写构造函数：

```python
class NoMatchingOutputError(SDKError):
    def __init__(self, *, task_id, requested_formats, discovered_formats)

class MediaError(SDKError):
    def __init__(self, message, *, completed_assets=None, failed_index=None, **kwargs)
```

- `NoMatchingOutputError` 内部固定 `provider="runninghub"`、`stage="filter"`，并保存 `requested_formats` / `discovered_formats` 的列表副本。
- `MediaError` 把 `completed_assets` 转为列表（默认 `[]`），保存 `failed_index`（默认 `None`），其余关键字参数透传给 `SDKError`。

### 6.3 异常明细

| 异常 | 额外属性 | 典型触发场景 | 处理建议 |
|---|---|---|---|
| `ConfigError` | 无 | 配置根不是映射；节缺失/类型错误；`${ENV}` 缺失；`base_url`/`api_key`/超时/`media` 限制非法；平台被禁用；路由/凭证缺失 | 修配置或环境变量；不要自动重试 |
| `ValidationError` | 无 | 参数非法（模型、分辨率、比例、格式、n、quality、背景、压缩、输入文件、节点、`chunk_size`）；`Asset` 数据/大小非法；Client 已关闭 | 修调用参数；不要重试 |
| `ProviderError` | 无 | 平台非 2xx；平台明确拒绝；任务 `FAILURE`/`FAILED`；配额不足；Chenyu 业务拒绝 | 记录 `provider/task_id/stage/code`；按平台控制台排查 |
| `ProviderProtocolError` | 无 | 响应不是 JSON 对象；任务 ID 非法/不一致；未知状态；成功但无输出 URL；输出结构非法 | 视为平台协议变更；不要盲目重试 |
| `SubmissionUnknownError` | 无 | Relay/T8Star/Seedance/RunningHub 的收费提交阶段网络中断，无法确定平台是否接单（Chenyu 当前表现为 `ProviderError`） | **不要自动重发**；先确认平台状态 |
| `TaskTimeoutError` | 无 | 整体 `timeout_seconds` 预算耗尽（含提交、轮询、结果下载与内存检查） | 上游任务可能仍在运行；先查询再决定 |
| `NoMatchingOutputError` | `requested_formats: list[str]`、`discovered_formats: list[str]`；固定 `provider="runninghub"`、`stage="filter"` | 成功输出经内容识别后全部被 `output_formats` 过滤；Seedance GIF 过滤也复用该异常 | 检查请求格式与实际输出；必要时放宽 `output_formats` |
| `MediaError` | `completed_assets: list[Asset]`、`failed_index: int \| None` | 下载/重定向/SSRF 失败；空响应；超过 `max_download_bytes`；Base64 非法；内容损坏或像素超限；格式与请求不符 | 读取 `completed_assets` 与 `failed_index` 做部分恢复；不要重复生成整批 |

### 6.4 部分交付语义

- `Runtime.deliver` 按输出顺序逐项在内存中下载、检查。
- 某一项失败时：
  - 不删除、不回滚此前已完成的 `Asset`；
  - 不重新生成图片；
  - 把已完成资产放入 `MediaError.completed_assets`；
  - 把失败项在原始输出列表中的下标放入 `MediaError.failed_index`；
  - 补充 `provider`、`task_id`、`stage="media"`。
- 格式被 `output_formats` 过滤掉的项不算失败，只是跳过；全部跳过才抛 `NoMatchingOutputError`。

### 6.5 异常捕获顺序示例

```python
from gd_image import (
    ConfigError,
    MediaError,
    NoMatchingOutputError,
    ProviderError,
    ProviderProtocolError,
    SDKError,
    SubmissionUnknownError,
    TaskTimeoutError,
    ValidationError,
)

try:
    result = await client.generate(prompt="...")
except MediaError as exc:
    ...
except NoMatchingOutputError as exc:
    ...
except TaskTimeoutError as exc:
    ...
except SubmissionUnknownError as exc:
    ...
except ProviderProtocolError as exc:
    ...
except ProviderError as exc:
    ...
except (ConfigError, ValidationError) as exc:
    ...
except SDKError as exc:
    ...
```

---

## 7. 运行时与安全契约

### 7.1 SSRF 防护与 DNS Pinning

平台返回的图片/视频 URL 在下载前会经过 `public_target()`：

1. 只允许 `http`/`https`；必须有主机名；不允许 userinfo；不允许 fragment；
2. 通过 `asyncio.get_running_loop().getaddrinfo()` 解析全部地址；
3. **所有**解析结果都必须是公网 IP（`ipaddress.ip_address(ip).is_global`）；只要有一个内网/回环/链路本地地址就拒绝；
4. 连接时把 host 固定为第一个已验证 IP，同时保留原域名的 `Host` 头和 TLS SNI；
5. 每次 HTTP 重定向都重新解析并重新固定，最多 6 跳；
6. 下载客户端禁用环境代理、自动重定向与 keep-alive 连接复用；
7. 下载请求不携带平台 `Authorization`。

失败统一抛 `MediaError("Unsafe or unresolvable output URL")` 或下载阶段的其他 `MediaError`。

### 7.2 内容校验与纯内存约束

- 不信任 URL 后缀、扩展名或平台 `Content-Type`。
- 图片：Pillow `verify()` 检查结构，再 `load()` 强制解码像素；限制 `max_image_pixels`；把 `DecompressionBombWarning` 当作错误。
- MP4：只验证 `ftyp` 容器签名和首个 box 大小，**不保证整段视频可解码**。
- 透明背景检测：调色板透明信息先转 RGBA，再检查 Alpha 通道是否存在非 255 像素。
- 空文件、超限文件、错误页、截断图片都会被拒绝。
- 所有数据都保存在 `bytearray` / `bytes` / `io.BytesIO` 中；SDK 不写磁盘、不使用 `tempfile`、不缓存成品、不维护历史。

### 7.3 凭证与二进制日志脱敏

- `Config.__repr__()` 固定为 `Config(<redacted>)`。
- `Asset.__repr__()` 对 `data` 只显示 `<N bytes>`。
- SDK 异常不拼接平台原始响应正文、`Authorization` 或任何带签名的 URL。
- RunningHub 失败只保留安全 `errorCode`，不拼接 `errorMessage`。
- Chenyu 拒绝消息会截断至 200 字符后放入异常 message；不要把它当作完整平台响应。
- 业务代码仍应避免在日志中打印 `Asset.data`、配置字典或完整请求头。

### 7.4 整体超时预算

- 每次平台尝试创建一个 `Call`，预算为当前平台的 `timeout_seconds`，使用单调时钟。
- 预算覆盖：输入上传、提交、轮询（含 `asyncio.sleep`）、结果下载与内存格式检查。
- 阶段切换、重试退避和轮询都不会重置预算。
- 查询与下载最多 3 次尝试；收费提交默认只尝试 1 次，Relay 对明确的 429 拒绝最多 3 次。
- `GPTImageClient` 自动路由下，每个平台尝试独立建立预算，因此总耗时可能达到多个平台预算之和。
- 预算耗尽抛 `TaskTimeoutError`，`stage` 为耗尽时所处阶段；上游任务可能仍在运行，SDK 不自动取消或重新提交。

### 7.5 `asyncio.CancelledError` 与线程操作

- 取消会作为 `asyncio.CancelledError` 向外传播，SDK 不吞掉。
- 取消本地等待**不等于**取消上游生成任务；平台任务可能继续运行并计费。
- Base64 严格解码与内容检查在 `asyncio.to_thread` 中执行，线程无法被强制终止：
  - `MediaDownloader.run_worker` 使用 `asyncio.shield`，取消时会先等待已启动的线程退出，再让 `CancelledError` 继续传播；
  - 退出 SDK 自有的 Client/服务对象时会等待未完成的后台任务并关闭资源；注入的下载器由调用方关闭。
- 不要在取消后立即用同一参数重新提交收费任务，先确认上游状态。

### 7.6 与宿主存储层的关系

SDK 不认识桶、对象键、CDN 或签名。需要持久化时，由宿主应用自行把 `Asset.data` 交给自己的存储客户端，例如：

```python
s3_client.put_object(
    Bucket="assets", Key=f"ai/{uuid4().hex}.{asset.format}",
    Body=asset.open_stream(), ContentType=asset.mime_type,
)
```

`open_stream()` 每次返回新的独立缓冲，可安全用于上传；`iter_bytes()` 适合分块流式上传或 HTTP 响应。

---

## 附：最小可运行配置骨架

```yaml
image:
  output_format: jpg

media:
  max_download_bytes: 52428800
  max_image_pixels: 40000000
  connect_timeout_seconds: 10
  read_timeout_seconds: 120

relay:
  enabled: true
  base_url: https://relay.example.com/v1
  api_key: ${RELAY_API_KEY}
  model: gpt-image-2.6
  routes:
    flare:
      1k:
        model: gpt-image-2.6-flare
    sunburst:
      1k:
        model: gpt-image-2.6-sunburst

t8star:
  enabled: true
  base_url: https://t8star.example.com/v1
  credentials:
    economy_1k: ${T8STAR_1K_API_KEY}
    standard_2k: ${T8STAR_2K_API_KEY}
  routes:
    flare:
      1k:
        model: gpt-image-2.6-flare
        credential: economy_1k
      2k:
        model: gpt-image-2.6-flare-2k
        credential: standard_2k
    sunburst:
      1k:
        model: gpt-image-2.6-sunburst
        credential: economy_1k
      2k:
        model: gpt-image-2.6-sunburst-2k
        credential: standard_2k

seedance:
  enabled: false
  base_url: https://seedance.example.com
  api_key: ${SEEDANCE_API_KEY}
  model: zhenzhen-image-g-v2.6-lowprice

runninghub:
  enabled: false
  base_url: https://runninghub.example.com
  api_key: ${RUNNINGHUB_API_KEY}

chenyu:
  enabled: false
  base_url: https://chenyu.example.com
  api_key: ${CHENYU_API_KEY}
```
