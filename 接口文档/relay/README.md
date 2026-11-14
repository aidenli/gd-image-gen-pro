# 中转站代码参考

- 来源：[aidenli/gd-image-gen](https://github.com/aidenli/gd-image-gen)
- 核对日期：2026-11-11（Asia/Shanghai）
- GitHub HEAD：`932b333b28f237856ac9abf319ae47226b7bad2d`
- 固定版本：[scripts/stream_image.py](https://github.com/aidenli/gd-image-gen/blob/932b333b28f237856ac9abf319ae47226b7bad2d/scripts/stream_image.py)
- 本地原样快照：[stream_image.reference.py](stream_image.reference.py)

此文件仅作协议阅读参考，不是本项目运行模块。未复制 `.env`，未运行参考脚本、未发出付费请求。迁移规则见 [开发文档](../../开发文档.md) 第 8 节。

## 阅读定位

| 函数/常量 | 参考内容 |
|---|---|
| DEFAULT_MODEL 等常量 | gpt-image-2.6、auto、medium、png 默认值 |
| request_payload | 生图/编辑公共字段，可选参数仅非空时发送，n 固定为 1 |
| dry_run_result | base_url 后追加 images/generations 或 images/edits |
| execute | 非流式 OpenAI 调用、max_retries=0、编辑多文件与 mask、读取首项 Base64 |
| decode_and_validate_image | 严格 Base64、Pillow 完整解码、格式比对 |
| image_has_transparency | 检查实际透明像素 |
| validate_args | 透明与 JPEG 冲突、压缩率范围、CLI 超时策略 |
| safe_error | 脱敏分类错误，避免原始服务商消息泄露 |

参考使用 `openai>=2.38.0,<3`，没有锁定精确版本。源码不直接显示 SDK 产生的 multipart wire 格式；实施时需通过离线请求捕获确定多图字段编码，并记录实际依赖版本。此仓库支持的参数不等于所有中转站都支持，参考代码没有验证 URL 返回与一次请求多成品能力。
