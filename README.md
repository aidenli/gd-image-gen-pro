# gd-image-gen-pro

项目介绍、部署与调用步骤请参阅 [项目使用与部署](项目使用与部署.md)。本 README 后续历史记录按时间追加，协议假设以较新记录和当前代码为准。

Python 3.11+ 异步素材 SDK：自建中转站生图/编辑、t8star 异步生图/编辑、RunningHub 工作流，成品统一上传缤纷云 S4 后返回 CDN 地址。

当前版本 0.1.0 为待真实平台联调版本。默认测试只使用模拟 HTTP/S3，不产生生成费用。

2026-11-11 验证：55 项离线测试通过，Ruff 检查通过，wheel/sdist 构建成功；独立虚拟环境安装 wheel 后再次通过全部 55 项测试，确认从 site-packages 导入。

## 安装与配置

```powershell
python -m pip install -e ".[dev]"
Copy-Item config.example.yaml config.yaml
```

在 `config.yaml` 填写账号配置，或设置其中 `${ENV_VAR}` 对应环境变量。实际配置和 `.env` 已忽略；SDK 不自动读取 `.env`，不从其他应用借用凭证。初始化 Client 时只解析所用平台与 storage。相对素材路径按当前进程工作目录解析。

```python
import asyncio
from gd_image import RelayClient, load_config

async def main():
    async with RelayClient(load_config()) as client:
        result = await client.generate(prompt="木桌上的红色纸灯笼", background="transparent")
        for asset in result.assets:
            print(asset.url)

asyncio.run(main())
```

## 平台接口

- `RelayClient.generate(prompt=..., ...)`：非流式 JSON，n 仅允许 1，支持 quality、size、output_format、background、output_compression。
- `RelayClient.edit(prompt=..., images=[...], mask=..., input_fidelity=..., ...)`：单图 `image`、多图重复 `image[]`，与离线捕获的 OpenAI 2.45.0 编码一致。
- `T8StarClient.generate(prompt=..., model=..., size=..., n=...)`：异步提交并轮询。
- `T8StarClient.edit(prompt=..., images=[...], model=...)`：仅暴露资料明确的编辑字段，不接收 size/n。
- `RunningHubClient.run_workflow(workflow_id, inputs, output_formats=None)`：自动上传 `LocalMedia`，保留 `UploadedMedia` 引用，V2 查询后筛选并转存。没有生图/高清快捷方法。

```python
from gd_image import RunningHubClient, NodeInput, LocalMedia

async def run(config):
    async with RunningHubClient(config) as client:
        return await client.run_workflow(
            "YOUR_WORKFLOW_ID",
            [NodeInput("10", "image", LocalMedia("input.png")),
             NodeInput("20", "text", "保留主体，修改背景")],
            output_formats=["png", "mp4"],
        )
```

节点编号必须按真实工作流替换。支持结果格式为 PNG/JPEG/WebP/MP4；格式筛选依实际文件内容判断，因此非匹配结果也可能被下载检查，但不会上传 S4。图片完整解码验证，MP4 仅验证容器头，不承诺完整视频可解码。输入上传另支持 RunningHub 文档列出的音频、ZIP、其他视频格式。

## 生命周期与失败

Client 复用异步 HTTP 连接；用 `async with` 或显式 `aclose()`。整体 `timeout_seconds` 包含上传输入、等待生成、下载与转存。超时/取消不代表取消上游生成，SDK 不自动重新提交任务。查询与下载最多三次尝试。

错误类型从包根导入：`ValidationError`、`ConfigError`、`ProviderError`、`ProviderProtocolError`、`SubmissionUnknownError`、`TaskTimeoutError`、`NoMatchingOutputError`、`StorageError`。异常包含适用的 provider/task_id/stage；不记录原始平台消息、密钥或签名 URL。

部分转存失败时，`StorageError.completed_assets` 和 `failed_index` 标明已完成资产；不会删除成品或重新生成。线程 S3 上传无法强行取消，取消后可能等待正在进行的上传退出，期间仍可能产生对象；退出 Client 会清理资源。

`BitifulStorage` 可独立作为异步上下文使用，提供 `upload_bytes`、`upload_file`、`upload_url`。下载检查公网 IP、逐次重定向并固定连接 IP；下载请求不携带平台 Authorization，不使用环境代理。显式平台与 S4 endpoint 属于受信配置。CDN URL 按公开交付设计，未实现私有素材鉴权。

## 尚需联调的协议假设

- t8star 提交成功暂要求 `code="success"`、`data` 为任务 ID；编辑复用这一严格结构。多图暂用重复 `image`。未知响应会明确失败，不猜测 ID。
- RunningHub 节点标量保持 JSON 类型；文档 string/any 有冲突，需使用实际工作流验证数值/布尔输入及新上传→创建→V2 查询链路。
- 不支持密码工作流、特殊实例/个人队列、额外保留计费、webhook 或完整工作流 JSON 替换。平台默认图片元数据可能含提示词。
- S4 配置与 CDN 回源，以及三个平台的实际模型能力均需账号环境验证。

## 开发验证

```powershell
python -m pytest -q
python -m ruff check src tests examples
python -m build
```

示例在 `examples/`；运行示例会访问真实平台并可能计费，测试不会。详细协议依据与设计见 [开发文档](开发文档.md)。

## 实测状态（2026-11-11）

中转站 gpt-image-2.6 生图与单图编辑成功；multipart 图片改为正确 MIME 后编辑通过。中转站明确并发拒绝 429 最多退避尝试三次，遵循 Retry-After，受整体预算约束；其他提交错误不自动重试。S4 返回 403 AccessDenied，完整上传/CDN 链路未通过。t8star 当前模型生图和编辑均返回 HTTP 503，无任务 ID。详见 [实测记录](实测记录.md)。

## 2026-11-12：t8star flare 复测

实际配置改为 gpt-image-2.6-flare。生图与编辑任务均查询到 SUCCESS，PNG 已保存到 artifacts/live-validation/t8star-flare-recovered。实际提交响应为根级 task_id，已修复 SDK 解析并保留旧 code/data 兼容。编辑初期遇到未记录的未知状态，原任务随后成功；状态集合仍需补充真实样例，当前未知状态仍明确报错，并附安全状态码。S4 仍返回 403，完整链路未通过。

2026-11-12 补充：2K/4K 模型任务均因 `10k pool upstream unavailable` 失败，无图片；实测发现 `NOT_START` 为排队状态，SDK 已支持继续轮询，详见实测记录。

## 统一 GPT Image 接口

```python
from gd_image import GPTImageClient, load_config

async with GPTImageClient(load_config()) as client:
    result = await client.generate(prompt="产品摄影", model="flare", resolution="1k")
    result = await client.edit(prompt="杯子变蓝", images=["input.png"], model="sunburst", resolution="2k")
    result = await client.generate(prompt="产品摄影", provider="t8star", resolution="1k")
```

- model 为 flare/sunburst；resolution 为 1k/2k（大小写不敏感）；provider 为 auto/relay/t8star。
- auto + 1k：先 relay，平台错误（包括限流重试耗尽、超时、网络结果未知、协议错误）后切到 t8star，一次调用至多切换一次。
- auto + 2k：直接 t8star 的 -2k 模型与 standard_2k 凭证；relay + 2k 在请求前拒绝。
- 每个平台支持 `enabled: false` 停用；自动路由会跳过停用平台，显式指定停用平台会直接报错。示例配置默认停用 relay（gdapi）。
- 运行时可用 `GD_PROVIDER_<NAME>_ENABLED=0|1` 覆盖配置，服务端管理端即通过该变量下发开关。
- 指定平台时禁止跨平台切换。配置、参数、取消、存储失败不触发切换；网络结果未知后切换可能让原任务继续生成并产生两边费用。
- 每个平台尝试分别受其 timeout_seconds 约束；auto 总耗时可能为两平台预算之和。relay 429 在本平台最多尝试三次后切换。
- 每条 model/resolution 路由缓存独立 Client，鉴权固定在该 Client 中，提交与轮询使用同一凭证，避免并发串 Key。
- 配置见 config.example.yaml 的 credentials/routes；只有选中路由才解析凭证。t8star 1k 使用 economy_1k，2k 使用 standard_2k，不因廉价凭证缺失而暗中使用较贵凭证。
- 原 RelayClient/T8StarClient 仍保留低层接口以兼容现有调用；业务应使用 GPTImageClient 来执行分辨率与成本路由。
- 统一层只暴露两个平台共有的 prompt/images/model/resolution/provider，不静默丢弃 mask 等平台专用参数；这些需求继续使用低层客户端。
- Result 结构与 metadata 不增加路由信息。resolution 当前控制选路与模型名；真实尺寸以图片为准，尚未建立非方图尺寸验收表，不承诺自动硬校验分辨率。

本地配置的第一把 Key 已无可恢复副本，economy_1k 当前引用 T8STAR_1K_API_KEY；需在本机环境变量或 config.yaml 的该凭证位置补入原 Key。第二把 Key 已保留为 standard_2k。


## 凭证配置去重（2026-11-12）

统一入口 `GPTImageClient`：relay 只读取 `relay.api_key`，不再要求 `credentials.primary` 或 relay 路由中的 `credential`；t8star 只读取路由指定的 `credentials.economy_1k` / `credentials.standard_2k`，不再要求顶层 `t8star.api_key`。完整配置以 `config.example.yaml` 为准。

底层 `RelayClient` / `T8StarClient` 仍接受单一 `api_key`。直接使用 `T8StarClient` 时，调用方需显式选取所需凭证并构造 `Config` 传入；新的统一入口配置不能直接作为底层 t8star 配置使用。不要在持久配置中为了底层接口再复制一份密钥。早期单平台配置示例仅适用于底层接口。

## 画面比例（2026-11-12）

统一接口 `generate` 和 `edit` 新增 `aspect_ratio="auto"`。可选：auto、1:1、3:4、16:9、4:3、9:16、2:3、3:2、21:9。沿用现有 resolution=1k/2k 路由，不支持统一接口自定义宽高。

这些是产品预设，不是经过平台认证的支持列表。1K 请求尺寸依次为 auto、1024x1024、1024x1360、1536x864、1360x1024、864x1536、1024x1536、1536x1024、1792x768；2K 固定尺寸乘二。部分尺寸是目标比例的近似值。SDK 不裁剪返回图片，实际比例由上游决定。

首次比例实测：relay 请求 1024x1024，实际返回 1536x1024，且存储阶段失败。不能保证 size 参数被上游遵循。证据保存在 artifacts/live-validation/ratios-1794486181053842000/report.json。

固定 aspect_ratio 时，GPTImageClient 的 generate/edit 会统一在上游提示词开头添加 `生图尺寸比例：3:4。`（按选择的比例替换）；auto 不添加。此步骤不修改网站保存的用户原始提示词。

### 图片输出格式
`GPTImageClient.generate()` 和 `.edit()` 支持 `output_format="jpg"|"jpeg"|"png"|"webp"`。未指定时读取配置 `image.output_format`，配置省略则默认 `jpg`。单次参数优先，JPG 向上游映射为 jpeg。转存会验证实际文件编码，格式不符报错；不会修改后缀冒充目标格式。低层 T8StarClient 也支持显式 output_format，省略时保持原有行为。

JPG 与 PNG 输出不一致时保留实际编码，仅记录 warning（SDK metadata.warnings / Web tasks.result.warnings 和 worker 终端）；其他格式不符仍报错。不会改后缀伪装编码。
