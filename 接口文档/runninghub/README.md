# RunningHub 接口资料本地归档

抓取日期：2026-11-11（Asia/Shanghai）。仅抓取公开文档，未携带用户 API Key、未提交生成任务。

用户提供的入口保留于 [文档地址.md](文档地址.md)。网页正文通过 browser-act 渲染提取；正文未完整展示的参数表和响应样例，以官网 llms.txt 列出的 `.md` 导出补全。导出中的 YAML 为平台 OpenAPI 资料，未执行其中任何示例。

| 资料 | 原网页正文 | 官方导出 | 来源 |
|---|---|---|---|
| 发起 ComfyUI 任务2-高级 | [正文](发起ComfyUI任务2-高级.md) | [OpenAPI](发起ComfyUI任务2-高级.openapi.md) | [官网](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749013) |
| 查询任务生成结果 V2 | [正文](查询任务生成结果V2.md) | [OpenAPI](查询任务生成结果V2.openapi.md) | [官网](https://www.runninghub.cn/runninghub-api-doc-cn/api-425767306) |
| 文件上传 | [正文](文件上传.md) | [OpenAPI](文件上传.openapi.md) | [官网](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749007) |
| 关于 nodeInfoList | — | [官方 Markdown](关于nodeInfoList.md) | [官网导出](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287336.md) |
| 全站资料入口 | — | [llms.txt 提取快照](llms.txt) | [官网索引](https://www.runninghub.cn/runninghub-api-doc-cn/llms.txt) |

前三项官方导出地址为对应官网 URL 追加 `.md`。归档保留正文导航和来源示例；平台示例中的签名 URL 仅是原文，不作为可用凭证或下载验收证据。

网页标注更新时间：创建接口 2026-09-17 18:52:55；V2 查询 2026-11-10 02:38:43；上传 2026-03-10 11:44:01。以上是网页原样标注，未推断其时区。

## 已确认与待验证

- 上传：`POST /openapi/v2/media/upload/binary`，Bearer 鉴权，multipart `file`，使用 `data.fileName` 填入工作流。
- 创建：`POST /task/openapi/create`，JSON 内 apiKey，结果为 `code/msg/data`。
- V2 查询：`POST /openapi/v2/query`，Bearer 鉴权，根级 `status/results`；无创建接口的包裹结构。
- 节点指引补充了 seed 重置、API 格式字段名和连线数组限制；其中上传示例属于旧响应结构，不覆盖新版上传协议。
- schema 与示例存在类型/可空性差异，开发处理规则见根目录 [开发文档](../../开发文档.md) 第 10 节。
- 当前为文档快照，不代表服务实测。图片插图仍引用官网资源；本次离线归档范围是正文、参数和响应示例，不是整个网站及全部插图。
