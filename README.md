# gd-image-gen-pro

**v0.2.0**：面向 Python 3.11+ 的纯 AI 生成 SDK。它只负责调用图片/工作流平台，并把成品以**临时内存二进制流**交回业务代码。

> 本版本移除了全部对象存储 / 存储桶能力（`boto3`、Bitiful S4、Cloudflare R2、S3 兼容后端、`storage:` 配置、`delivery=` 参数均已删除）。
>
> - **零存储耦合**：SDK 不配置桶、不签名 URL、不持有对象键。
> - **零磁盘写入**：结果下载、Base64 解码、格式检查全部在内存中完成，不使用 `tempfile`。
> - **零缓存、零历史**：SDK 不保存任何成品，调用结束即随 `Result` 交给调用方。
> - 成品只通过 `Asset.data`、`Asset.open_stream()`、`Asset.iter_bytes()` 读取；是否落库、落盘、上传到业务自己的 S3/Bitiful/R2，由宿主应用决定。

本 README 面向业务开发者，讲清楚“怎么配、怎么调、拿到的字节怎么用”。参数级细节见 [API.md](API.md)。

## 目录

- [1. 七个客户端](#1-七个客户端)
- [2. 安装与快速开始](#2-安装与快速开始)
- [3. 结果模型：纯内存二进制流](#3-结果模型纯内存二进制流)
- [4. 常用调用示例](#4-常用调用示例)
- [5. 配置说明](#5-配置说明)
- [6. 异常体系](#6-异常体系)
- [7. 安全与资源契约](#7-安全与资源契约)
- [8. 开发与验证](#8-开发与验证)

## 1. 七个客户端

| 客户端 | 定位 | 主要方法 |
|---|---|---|
| `GPTImageClient` | 统一路由入口：按 `model` + `resolution` + `provider` 选择 relay/t8star，并可在失败后用 Seedance 低价模型兜底 | `generate`、`edit`、`aclose` |
| `UpscaleClient` | **推荐放大入口**：按具体算法名 `klein` / `seedvr2` 选择高清放大工作流，对业务方屏蔽底层平台 | `upscale`、`aclose` |
| `RelayClient` | 自建/中转站，OpenAI 风格同步生图与编辑 | `generate`、`edit`、`aclose` |
| `T8StarClient` | t8star 异步任务，提交后轮询 | `generate`、`edit`、`aclose` |
| `SeedanceClient` | Seedance 生图、GIF 动图、参考图编辑、Nano Banana 模型 | `generate`、`edit`、`aclose` |
| `RunningHubClient` | 执行 RunningHub 工作流，上传输入素材并按格式筛选结果 | `run_workflow`、`aclose` |
| `ChenyuClient` | Chenyu 低层平台客户端（`klein` / `seedvr2` 放大）；业务方一般用 `UpscaleClient` | `upscale`、`aclose` |

所有客户端都支持 `async with`，退出时自动 `aclose()`；也可以显式 `await client.aclose()`。

> `GPTImageClient` 的 `provider` 只接受 `auto`、`relay`、`t8star`。Seedance 只在 `auto` 路由末尾作为兜底，不能通过 `provider="seedance"` 显式选择；需要 GIF、Nano Banana、参考图编辑时直接使用 `SeedanceClient`。

> `UpscaleClient` 的 `provider` 只接受 `auto`、`chenyu`；`auto` 会自动跳过 `enabled: false` 的平台。

## 2. 安装与快速开始

### 2.1 环境要求

- Python **>= 3.11**
- 运行时依赖：`httpx`、`PyYAML`、`Pillow`
- 开发依赖：`pytest`、`pytest-asyncio`、`build`、`ruff`

```powershell
python -m pip install -e ".[dev]"
```

### 2.2 准备配置

```powershell
Copy-Item config.example.yaml config.yaml
```

把 `config.yaml` 中的 `${ENV_VAR}` 换成真实环境变量。SDK **不会自动读取 `.env`**，也不会从其他应用配置借用凭证。

最小可用配置需要：一个生成平台（`relay` 或 `t8star`；`GPTImageClient` 还需要 `routes`），可选 `seedance` 作为兜底，以及可选的 `media:` 限制段。**不需要、也不支持 `storage:` 段**；如果宿主共享的 `config.yaml` 里残留 `storage:`，SDK 会静默忽略它。

### 2.3 最简文生图

```python
import asyncio

from gd_image import GPTImageClient, load_config


async def main():
    async with GPTImageClient(load_config("config.yaml")) as client:
        result = await client.generate(
            prompt="木桌上的一盏红色纸灯笼，柔和晨光，产品摄影",
            model="flare",
            resolution="1k",
            output_format="webp",
        )
        for asset in result.assets:
            print(asset.mime_type, asset.format, asset.size)
            with asset.open_stream() as stream:
                head = stream.read(16)
            print("first bytes:", head)


asyncio.run(main())
```

## 3. 结果模型：纯内存二进制流

### 3.1 `Asset`

```python
@dataclass(frozen=True)
class Asset:
    data: bytes
    mime_type: str
    format: str = ""
    size: int = 0

    def open_stream(self) -> io.BytesIO
    def iter_bytes(self, chunk_size: int = 65536) -> Iterator[bytes]
```

| 字段/方法 | 说明 |
|---|---|
| `data` | 成品原始字节，永远非空 `bytes`，只存在于本次调用的内存中 |
| `mime_type` | 由**内容**识别出的 MIME，如 `image/png`、`image/jpeg`、`image/webp`、`image/gif`、`video/mp4` |
| `format` | 由**内容**识别出的短格式：`png`、`jpg`、`webp`、`gif`、`mp4` |
| `size` | 字节数，构造时自动等于 `len(data)` |
| `open_stream()` | 每次返回**全新的独立** `io.BytesIO`，关闭一个不影响再次打开 |
| `iter_bytes(chunk_size=65536)` | 同步分块迭代器；`chunk_size` 必须是正整数，否则立即抛 `ValidationError` |

`Asset` **没有** `url`、`key`、`delivery` 字段，也没有 `save()` 方法——SDK 不替业务落盘。`repr(asset)` 只显示 `<N bytes>`，不会把二进制打进日志。

### 3.2 `Result`

```python
@dataclass(frozen=True)
class Result:
    provider: str
    assets: list[Asset]
    task_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
```

- `provider`：实际产出平台（`relay`、`t8star`、`seedance`、`runninghub`、`chenyu`）。
- `assets`：至少一个；一次调用可能返回多张，不要假设长度为 1。
- `task_id`：异步平台的任务 ID；同步的 relay 为 `None`。
- `metadata`：非致命警告，例如格式不符、请求透明背景但没有透明像素；无警告时为 `{}`。

### 3.3 三种消费方式

```python
raw = asset.data                        # 1) 直接读原始 bytes
stream = asset.open_stream()            # 2) 独立缓冲，适合 UploadFile / 框架 API
for chunk in asset.iter_bytes(65536):   # 3) 分块，适合流式响应
    ...
```

FastAPI 直接返回图片：

```python
from fastapi.responses import StreamingResponse

return StreamingResponse(asset.iter_bytes(65536), media_type=asset.mime_type)
```

### 3.4 交给宿主应用自己的存储层

SDK 只给字节。把字节写进业务自己的 S3 / Bitiful / R2，由宿主代码完成（下面以 S3 兼容客户端为例，凭证与客户端都由业务管理）：

```python
async def persist(asset, bucket: str, key: str, s3_client):
    # asset.data 是临时内存流；这里由业务决定对象键、桶与生命周期。
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=asset.open_stream(),
        ContentType=asset.mime_type,
    )
    return key
```

这样 SDK 与桶配置彻底解耦：同一份 SDK 结果可以写私有桶、写公开桶、写数据库，或者只作为 HTTP 响应返回。

## 4. 常用调用示例

### 4.1 `GPTImageClient.generate`（统一路由生图）

```python
async with GPTImageClient(load_config("config.yaml")) as client:
    result = await client.generate(
        prompt="晨光下的纸灯笼",
        model="flare",
        resolution="1k",
        provider="auto",
        aspect_ratio="3:4",
    )
    print(result.provider, result.task_id, [a.format for a in result.assets])
```

路由规则：`auto` + `1k` 依次尝试 `relay` → `t8star` →（配置并启用时）`seedance`；`auto` + `2k` 为 `t8star` → `seedance`；显式 `provider="relay"/"t8star"` 不切换。只有 `ProviderError` 才会触发切换；`stage == "media"` 的失败绝不切换，避免上游已生成后再重复计费。

### 4.2 编辑（本地参考图，relay / t8star / seedance）

```python
async with GPTImageClient(load_config("config.yaml")) as client:
    result = await client.edit(
        prompt="把灯笼改成哑光黑色，保留背景与光影",
        images=["references/lantern.png"],   # 本地路径；路径必须可读
        model="sunburst",
        resolution="2k",
        provider="t8star",
        output_format="png",
    )
```

### 4.3 `SeedanceClient`：GIF、参考图与 Nano Banana

```python
async with SeedanceClient(load_config("config.yaml")) as client:
    gif = await client.generate(prompt="弹跳的橙色小球，循环动画", output_format="gif")

    # 本地路径与 https:// URL 都可以作为参考图
    edited = await client.edit(
        prompt="保留主体，把背景换成纯白影棚",
        images=["references/product.png", "https://assets.example.com/ref.png"],
        resolution="2k",
        output_format="png",
    )

    nano = await client.generate(
        prompt="把参考图里的产品放到大理石台面上",
        model="zhenzhen-image-nb-2.1-lowprice",
        images=["https://assets.example.com/reference.png"],
        resolution="2k",
        aspect_ratio="1:1",
    )
```

约束速记：GIF 只能文生图且 `aspect_ratio="auto"`；Nano Banana 不支持 GIF、最多 14 张参考图；本地参考图会先上传到平台，`http(s)` URL 原样传递。

### 4.4 `ChenyuClient.upscale`（低层平台客户端）

```python
async with ChenyuClient(load_config("config.yaml")) as client:
    local = await client.upscale(LocalMedia("references/input.png"), "klein")
    remote = await client.upscale("https://assets.example.com/input.png", "seedvr2")

    for result in (local, remote):
        print(result.provider, result.assets[0].format, result.assets[0].size)
```

字符串分支只接受 `http(s)` URL；本地文件请用 `LocalMedia("...")` 包装。两套工作流都会把“放大至像素（百万）”固定为 `8`。业务方推荐改用 `UpscaleClient`（见 4.7），由它屏蔽底层平台。

### 4.5 `RunningHubClient.run_workflow`

```python
async with RunningHubClient(load_config("config.yaml")) as client:
    result = await client.run_workflow(
        "YOUR_WORKFLOW_ID",
        [
            NodeInput("10", "image", LocalMedia("references/input.png")),
            NodeInput("20", "prompt", "保留主体，改成产品摄影"),
            NodeInput("30", "seed", 123),
            NodeInput("40", "image", UploadedMedia("openapi/existing.png")),
        ],
        output_formats=["png", "webp"],
    )
```

- `LocalMedia` 会上传并替换成平台 `fileName` 引用；同一次调用中相同路径只上传一次。
- `UploadedMedia` 直接使用已有引用，不重复上传。
- `output_formats` 支持 `png/jpg/webp/gif/mp4`，按**文件内容**筛选；全部被过滤掉时抛 `NoMatchingOutputError`。
- `mp4` 结果同样是内存 `Asset`（`mime_type="video/mp4"`），受同一 `max_download_bytes` 限制。

### 4.6 分块流式消费

```python
import hashlib

async with RelayClient(load_config("config.yaml")) as client:
    asset = (await client.generate(prompt="产品摄影")).assets[0]

    digest = hashlib.sha256()
    for chunk in asset.iter_bytes(32 * 1024):
        digest.update(chunk)
    print("sha256:", digest.hexdigest())

    with asset.open_stream() as stream:
        first_chunk = stream.read(1024)
```

### 4.7 `UpscaleClient`：按算法名放大（推荐）

业务方只给具体算法名 `klein` / `seedvr2`，不用关心底层是哪家平台。

```python
from gd_image import LocalMedia, UpscaleClient, load_config

async with UpscaleClient(load_config("config.yaml")) as client:
    local = await client.upscale(LocalMedia("references/input.png"), "klein")
    remote = await client.upscale("https://assets.example.com/input.png", "seedvr2")

    for result in (local, remote):
        print(result.provider, result.assets[0].format, result.assets[0].size)
```

`provider` 只接受 `auto`（默认）和 `chenyu`；`auto` 会跳过 `enabled: false` 的平台。当前底层固定为 `chenyu`，`ChenyuClient` 作为低层平台客户端保留。

## 5. 配置说明

### 5.1 `media:`（可选，纯内存限制）

```yaml
media:
  max_download_bytes: 52428800   # 单个产物最大字节数，默认 50 MB
  max_image_pixels: 40000000     # 解码后最大像素数（宽 × 高），默认 4000 万
  connect_timeout_seconds: 10
  read_timeout_seconds: 120
```

- 所有字段可选，缺省即上表默认值；完整值 `${ENV}` 形式的环境变量会被解析。
- 该节同时约束 URL 下载、Base64 解码与内存中的格式检查；**不存在** `storage` / `bucket` / `max_memory_bytes` 等字段。
- 宿主共享配置里的未知顶层节（例如旧的 `storage:`）会被静默忽略，不影响 SDK 启动。

### 5.2 `image:`

| 字段 | 默认值 | 说明 |
|---|---|---|
| `output_format` | `"jpg"` | `GPTImageClient` 未显式传 `output_format` 时的默认值；`jpg` 会向上游映射为 `jpeg` |

### 5.3 平台节（`relay` / `t8star` / `seedance` / `runninghub` / `chenyu`）

每个平台节包含 `base_url`、`api_key`（`t8star` 的 `GPTImageClient` 路由用 `credentials`）、`timeout_seconds`（默认 `600`）、`poll_interval_seconds`（默认 `3`）等；`relay`/`t8star` 另有 `routes` 与 `credentials` 供 `GPTImageClient` 选择上游模型与凭证。`enabled` 缺省为 `true`。

平台开关可被环境变量覆盖，只接受 `0` / `1`：

```text
GD_PROVIDER_RELAY_ENABLED
GD_PROVIDER_T8STAR_ENABLED
GD_PROVIDER_SEEDANCE_ENABLED
GD_PROVIDER_RUNNINGHUB_ENABLED
GD_PROVIDER_CHENYU_ENABLED
```

字段级说明见 [config.example.yaml](config.example.yaml) 与 [API.md 第 2 节](API.md#2-配置模块-gd_imageconfig)。

## 6. 异常体系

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

| 异常 | 典型场景 | 处理建议 |
|---|---|---|
| `ConfigError` | 配置节缺失、`${ENV}` 缺失、`base_url`/`api_key`/`media` 限制非法、平台被禁用、路由或凭证缺失 | 修配置或环境变量，不要自动重试 |
| `ValidationError` | 参数非法、参考图不可读、`chunk_size` 非正整数、Client 已关闭 | 修调用参数，不要重试 |
| `ProviderError` | 平台非 2xx、明确拒绝、任务失败、配额不足 | 记录 `provider/task_id/stage/code`，按平台控制台排查 |
| `ProviderProtocolError` | 响应结构错误、任务 ID 不一致、未知状态、成功但无输出 | 视为平台协议变更；不要盲目重试 |
| `SubmissionUnknownError` | 收费提交阶段网络中断，无法确定是否接单 | **不要自动重发**，先确认平台状态 |
| `TaskTimeoutError` | 整体 `timeout_seconds` 预算耗尽（含下载与内存检查） | 上游可能仍在运行，先查询再决定 |
| `NoMatchingOutputError` | 成功输出全部被 `output_formats` 过滤 | 检查请求格式，必要时放宽筛选 |
| `MediaError` | 下载/重定向/SSRF/大小/Base64/格式识别失败，或请求格式与实际格式不符 | 读取 `completed_assets` 与 `failed_index` 做部分恢复 |

多产物交付是逐项进行的：某一项失败时不会回滚已完成的资产。`MediaError.completed_assets` 保存此前成功的 `Asset`，`MediaError.failed_index` 是失败项在原始输出列表中的下标，异常还带 `provider`、`task_id`、`stage="media"`。

## 7. 安全与资源契约

- **SSRF / DNS Pinning**：平台返回的 URL 只允许 HTTP(S)、不允许 userinfo/fragment；DNS 解析结果必须**全部**是公网 IP；连接固定到已校验 IP，同时保留原域名的 `Host` 头与 TLS SNI；每次重定向重新校验，最多 6 跳；下载请求不带平台 `Authorization`，也不使用环境代理。
- **内容即真相**：不信任 URL 后缀或 `Content-Type`；图片用 Pillow `verify()` + `load()` 强制解码并限制像素；MP4 只验证 `ftyp` 容器签名与首个 box 大小；空文件、超限、损坏内容一律拒绝。
- **纯内存**：下载分块写入 `bytearray`，Base64 严格解码到内存，格式检查使用 `io.BytesIO`；SDK 不使用 `tempfile`，不写任何成品文件。
- **日志脱敏**：`Config.__repr__()` 固定为 `Config(<redacted>)`；`Asset.__repr__()` 只显示字节数；异常不拼接平台原始响应、鉴权信息或带签名的 URL（Chenyu 的拒绝消息截断至 200 字符）。
- **提交不盲目重发**：Relay/T8Star/Seedance/RunningHub 的收费提交阶段网络中断抛 `SubmissionUnknownError`；查询与下载最多重试 3 次，只针对 `429/500/502/503/504` 与传输/解码错误。
- **资源生命周期**：`aclose()` 会等待未完成的内存检查任务再关闭 HTTP 连接；`GPTImageClient` 创建的共享下载器由它统一关闭，注入的下载器由调用方负责。

## 8. 开发与验证

```powershell
# 运行离线测试（不访问真实平台，不产生费用）
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m pytest -q

# 代码检查
.\.venv\Scripts\ruff.exe check src tests

# 构建 wheel
uv build --wheel
```

- [完整接口文档 (API.md)](API.md)：公开导出、配置字段、6 个客户端签名、媒体层、异常与安全契约。
- [config.example.yaml](config.example.yaml)：可直接复制的配置样例（全部使用 `${ENV}` 占位符）。
- `examples/`：可运行的调用示例。`validate_live.py` 会访问真实平台并产生费用，只在人工验收时使用。
