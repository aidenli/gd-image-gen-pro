# OpenAI 图片格式参数核验（2026-11-13）

来源为当日实际读取的 openai/openai-python main 源码：
- https://github.com/openai/openai-python/blob/main/src/openai/types/image_generate_params.py
- https://github.com/openai/openai-python/blob/main/src/openai/types/image_edit_params.py
- https://github.com/openai/openai-python/blob/main/src/openai/resources/images.py

官方文档网页抓取被拦截，以下结论基于官方 SDK 类型与注释，而非网页搜索摘要。main 会变动。

| 参数 | 官方定义 | 本项目 |
|---|---|---|
| output_format | 图片编码；正式 JPEG 值为 jpeg；当前类型包含 png/webp/jpeg/gif/svg | 本项目仅支持静态位图 jpg/jpeg/png/webp；jpg 在统一入口转换为 jpeg；不因为 SDK 枚举包含 GIF/SVG 就承诺兼容平台支持 |
| 默认格式 | edit 类型注释明确为 png；generate 对应字段注释未明确默认值 | 产品默认 jpg 是显式配置，不是官方默认值 |
| output_compression | 0–100 整数，仅 jpeg/webp，默认 100 | relay 原有参数保留，新增拒绝 PNG 与压缩参数组合；Web 未增加未经要求的压缩选项 |
| response_format | url/b64_json；官方 GPT Image 不支持此旧参数，始终返回 Base64 | 不发送此参数；第三方返回 URL 时仍保留既有兼容解析 |
| background=transparent | 要求 png/webp | relay 已拒绝 transparent+jpeg，无需修改 |

生成请求 JSON 的 output_format 与编辑 multipart 的 output_format 字段均正确，无需改名。第三方收到 jpeg 却返回 PNG 不能据此认定我们传错参数；本项目按用户要求接受 JPG/PNG 互换，保留真实编码并记录 warning。真实文件识别和文件安全校验仍保留。

补充回归：生成/编辑分别验证 JPEG、WebP 与 output_compression=80 的请求体，无 response_format；PNG+compression 在网络调用前拒绝。统一入口格式别名和默认覆盖、t8star 参数传递继续回归。
