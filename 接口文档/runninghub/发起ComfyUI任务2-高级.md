[**RunningHub-API**](https://www.runninghub.cn/runninghub-api-doc-cn)
Ctrl+K
* [开始](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287334 "开始")
* [更新日志](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287335 "更新日志")
* 指引
  + [模型 API 错误码说明](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8435517 "模型 API  错误码说明")
  + [关于nodeInfoList](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287336 "关于nodeInfoList")
  + [原生ComfyUI接口支持](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287337 "原生ComfyUI接口支持")
  + [接口错误码说明](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287338 "接口错误码说明")
* 接入示例
  + [AI应用完整接入示例](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287339 "AI应用完整接入示例")
  + [AI应用完整接入示例高阶版](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287340 "AI应用完整接入示例高阶版")
  + [任务进度显示示例](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287341 "任务进度显示示例")
  + [工作流完整接入示例](https://www.runninghub.cn/runninghub-api-doc-cn/doc-8287342 "工作流完整接入示例")
* AI 应用
  + [发起AI应用任务
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749010 "发起AI应用任务")
  + [获取AI应用API调用示例
    GET](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749011 "获取AI应用API调用示例")
  + [获取公共模型列表
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-437269263 "获取公共模型列表")
* ComfyUI 工作流
  + [发起ComfyUI任务1-简易
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749012 "发起ComfyUI任务1-简易")
  + [发起ComfyUI任务2-高级
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749013 "发起ComfyUI任务2-高级")
  + [获取工作流Json
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749014 "获取工作流Json")
  + [取消ComfyUI任务
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749015 "取消ComfyUI任务")
* 模型API
  + 视频生成与处理
  + 3D 生成与处理
  + 图像生成与处理
  + 音频生成与处理
* 任务和查询 & webhook
  + [查询任务状态
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749003 "查询任务状态")
  + [查询任务生成结果
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749004 "查询任务生成结果")
  + [获取webhook事件详情
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749005 "获取webhook事件详情")
  + [重新发送指定webhook事件
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749006 "重新发送指定webhook事件")
  + [查询任务生成结果 V2
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-425767306 "查询任务生成结果 V2")
  + [模型 API 价格预估
    POST](https://www.runninghub.cn/runninghub-api-doc-cn/api-454850620 "模型 API 价格预估")
* 资源上传
* 账户相关
* 标准模型API
* 数据模型
1. ComfyUI 工作流
复制页面
# 发起ComfyUI任务2-高级
POST
/task/openapi/create
调试Run in Apifox
已经为你更新了文档。我将 `retainSeconds` 参数添加到了**附加参数（可选）**表格中，并新增了一个专门的**使用说明**小节，同时在示例请求体中展示了其用法。
---
# 发起 ComfyUI 任务（高级）
该接口用于基于已有的工作流模板（workflow）自定义节点参数，发起 ComfyUI 图像生成任务。
适用于修改任意节点参数的场景，例如修改图生图中的采样器、步数、提示词、种子值等。
通过传入 `nodeInfoList` 实现动态参数替换，使得任务运行灵活可控。
---
## 请求地址
```
POST https://www.runninghub.cn/task/openapi/create
```
---
## 请求方式
`POST`，请求体格式为 `application/json`
---
## 请求头部
| Header | 是否必填 | 示例值 | 说明 |
| --- | --- | --- | --- |
| `Host` | 是 | `www.runninghub.cn` | API 域名，必须精确填写 |
| `Content-Type` | 是 | `application/json` | 请求体类型 |
---
## 请求参数
### 基础参数（必填）
| 参数名 | 类型 | 是否必填 | 说明 |
| --- | --- | --- | --- |
| `apiKey` | string | 是 | 用户的 API 密钥，用于身份认证 |
| `workflowId` | string | 是 | 工作流模板 ID，可通过平台导出获得 |
| `nodeInfoList` | array | 否 | 节点参数修改列表，用于在执行前替换默认参数 |
| `accessPassword` | string | 否 | 工作流开启加密访问时使用的访问密码 |
#### nodeInfoList 结构说明
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `nodeId` | string | 节点的唯一编号，来源于工作流 JSON 文件 |
| `fieldName` | string | 要修改的字段名，例如 `text`、`seed`、`steps` |
| `fieldValue` | any | 替换后的新值，需与原字段类型一致 |
#### 示例请求体
```
{
  "apiKey": "your-api-key",
  "workflowId": "1904136902449209346",
  "retainSeconds": 60,
  "nodeInfoList": [
    {
      "nodeId": "6",
      "fieldName": "text",
      "fieldValue": "1 girl in classroom"
    }
  ]
}
```
---
## 附加参数（可选）
| 参数名 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `addMetadata` | boolean | true | 是否在图片中写入元信息（如提示词） |
| `webhookUrl` | string | 无 | 任务完成后回调的 URL |
| `workflow` | string | 无 | 自定义完整工作流 JSON，如指定则忽略 `workflowId` |
| `instanceType` | string | 无 | 指定实例类型：`default`（24G）、`plus`（48G）、`ultra`（84G） |
| `usePersonalQueue` | boolean | false | 独占类型任务是否进入个人排队队列 |
| `retainSeconds` | Integer | 无 | 实例保留时长（10~180秒），详见下方说明 |
---
### retainSeconds 使用说明
**仅对企业共享 API Key 生效**。设置此参数后，任务成功结束后会在指定时长内优先复用同用户同工作流实例，从而**减少冷启动时间与排队等待**。
**费用**：该保留时段会产生额外费用，按实际保留时长计费。
**取值范围**：`10` ~ `180` 秒。
```
"retainSeconds": 60
```
---
### usePersonalQueue 使用说明
此参数只对独占类型的apiKey生效，若不想自己控制排队，可设置此参数为true，任务会自动进入排队状态，当用户持有的独占机器空闲时会自动执行；
注意：单用户排队的数量限制为1000，超过会返回错误码(814, "PERSONAL\_QUEUE\_COUNT\_LIMIT")
---
### instanceType 使用说明
通过 `instanceType` 指定任务运行的实例类型：
`default`：24G 显存机器（默认）
`plus`：48G 显存机器
`ultra`：84G 显存机器
例如：
```
"instanceType": "plus"
```
```
"instanceType": "ultra"
```
---
### webhookUrl 使用说明（高级）
若希望任务执行完成后平台自动通知结果，可设置 `webhookUrl` 参数。任务完成后，RunningHub 会向该地址发送如下 `POST` 请求：
```
{
  "event": "TASK_END",
  "taskId": "1904163390028185602",
  "eventData": "{\"code\":0,\"msg\":\"success\",\"data\":[{\"fileUrl\":\"...\",\"fileType\":\"png\",\"nodeId\":\"9\"}]}"
}
```
---
## 返回结果
### 成功响应示例
```
{
  "code": 0,
  "msg": "success",
  "data": {
    "taskId": "1910246754753896450",
    "taskStatus": "QUEUED",
    "clientId": "e825290b08ca2015b8f62f0bbdb5f5f6"
  }
}
```
### 返回字段说明
| 字段名 | 类型 | 说明 |
| --- | --- | --- |
| `code` | int | 状态码，0 表示成功 |
| `msg` | string | 提示信息 |
| `data` | object | 返回数据对象 |
#### data 子字段说明
| 字段名 | 类型 | 说明 |
| --- | --- | --- |
| `taskId` | string | 创建的任务 ID |
| `taskStatus` | string | 初始状态：`QUEUED`、`RUNNING`、`FAILED` |
| `promptTips` | string | ComfyUI 校验信息，可用于识别配置异常节点 |
---
## 使用建议
✅ 在调用前请确认 `nodeId` 和 `fieldName` 的准确性。
✅ 推荐通过 `webhookUrl` 接收结果通知，或轮询状态与结果接口。
✅ 针对高频调用场景，建议设置 `retainSeconds` 以获取更快的响应速度。
---
## 相关接口
[查询任务状态](https://www.runninghub.cn/runninghub-api-doc/api-276613252)
[查询任务生成结果](https://www.runninghub.cn/runninghub-api-doc/api-276613253)
[上传资源接口](https://www.runninghub.cn/runninghub-api-doc/api-276613256)
## 请求参数
Header 参数
生成代码
Host
string
必需
示例:
www.runninghub.cn
Authorization
string
必需
默认值:
Bearer [Your API KEY]
Body 参数application/json
生成代码
apiKey
string
必需
示例:
{{apiKey}}
workflowId
string
必需
示例:
1904136902449209346
nodeInfoList
array[object (节点输入信息)]
可选
nodeId
string
可选
示例:
6
fieldName
string
可选
示例:
text
fieldValue
string
可选
示例:
1 girl in classroom
addMetadata
boolean
可选
是否在图片中写入元信息（如提示词）
默认值:
true
webhookUrl
string
可选
任务完成回调的URL，平台会主动向该地址发送任务结果
workflow
string
可选
自定义完整工作流（JSON），在填写workflowId的时候要选择一个已经存在的workflowId
示例:
{"3":{"class\_type":"KSampler","inputs":{"scheduler":"karras","negative":["7",0],"denoise":1,"latent\_image":["5",0],"seed":669816362794144,"cfg":8,"sampler\_name":"dpmpp\_2m","model":["4",0],"positive":["6",0],"steps":20},"\_meta":{"title":"KSampler"}},"4":{"class\_type":"CheckpointLoaderSimple","inputs":{"ckpt\_name":"MR 3DQ \_SDXL V0.2.safetensors"},"\_meta":{"title":"Load Checkpoint"}},"37":{"class\_type":"VAEDecode","inputs":{"vae":["4",2],"samples":["3",0]},"\_meta":{"title":"VAE Decode"}},"5":{"class\_type":"EmptyLatentImage","inputs":{"batch\_size":1,"width":512,"height":512},"\_meta":{"title":"Empty Latent Image"}},"6":{"class\_type":"CLIPTextEncode","inputs":{"speak\_and\_recognation":{"\_\_value\_\_":[false,true]},"text":"DreamWork 3D Style, a cute panda holding a bamboo in hands at sunset, highly detailed, ultra-high resolutions, 32K UHD, best quality, masterpiece, ","clip":["4",1]},"\_meta":{"title":"CLIP Text Encode (Prompt)"}},"7":{"class\_type":"CLIPTextEncode","inputs":{"speak\_and\_recognation":{"\_\_value\_\_":[false,true]},"text":"","clip":["4",1]},"\_meta":{"title":"CLIP Text Encode (Prompt)"}},"9":{"class\_type":"SaveImage","inputs":{"filename\_prefix":"ComfyUI","images":["37",0]},"\_meta":{"title":"Save Image"}}}
instanceType
enum<string>
可选
指定实例类型：`default`（24G，默认）、`plus`（48G）、`ultra`（84G）
枚举值:
defaultplusultra
usePersonalQueue
boolean
可选
独占类型任务是否入队
默认值:
false
retainSeconds
integer
实例保留时长
可选
accessPassword
string
可选
工作流开启加密访问时使用的访问密码
示例
```
{
    "apiKey": "{{apiKey}}",
    "workflowId": "1904136902449209346",
    "nodeInfoList": [
        {
            "nodeId": "6",
            "fieldName": "text",
            "fieldValue": "1 girl in classroom"
        }
    ]
}
```
## 请求示例代码
Shell
JavaScript
Java
Swift
Go
PHP
Python
HTTP
C
C#
Objective-C
Ruby
OCaml
Dart
R
## 返回响应
🟢200成功
application/json
生成代码
code
integer
可选
返回标记：成功标记=0，非0失败，或者是功能码
示例:
0
msg
string
返回信息
可选
示例:
success
data
object (TaskCreateResponse)
TaskCreateResponse
可选
数据
netWssUrl
string
Wss服务地址
可选
taskId
integer <int64>
任务Id
可选
clientId
string
可选
客户端ID，当客户端首次接收clientId时，需要保存到本地，以便页面刷新重连或者二次运行任务传参使用
taskStatus
string
可选
任务状态: CREATE, SUCCESS, FAILED, RUNNING, QUEUED;
promptTips
string
可选
工作流验证结果提示,当不为空是UI需要展示节点错误信息
示例
排队成功
```
{
    "code": 0,
    "msg": "success",
    "data": {
        "netWssUrl": null,
        "taskId": "1910246754753896450",
        "clientId": "e825290b08ca2015b8f62f0bbdb5f5f6",
        "taskStatus": "QUEUED",
        "promptTips": "{\"result\": true, \"error\": null, \"outputs_to_execute\": [\"9\"], \"node_errors\": {}}"
    }
}
```
修改于 大约 2 个月前
[上一页
发起ComfyUI任务1-简易](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749012)[下一页
获取工作流Json](https://www.runninghub.cn/runninghub-api-doc-cn/api-425749014)
[LLMs.txt](https://www.runninghub.cn/runninghub-api-doc-cn/llms.txt)克隆导出
[Built with](https://apifox.com)

