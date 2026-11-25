"""Public errors contain safe diagnostics, never raw upstream responses."""
# 模块：公开错误类型
# 业务：只暴露安全诊断字段，不回传平台原文、鉴权信息或带签名地址。


# 只暴露安全诊断字段，不拼接平台原文、鉴权信息或带签名的输出地址。
class SDKError(Exception):
    def __init__(self, message, *, provider=None, task_id=None, stage=None, code=None):
        super().__init__(message)
        self.provider = provider
        self.task_id = task_id
        self.stage = stage
        self.code = code


class ConfigError(SDKError):
    pass


class ValidationError(SDKError):
    pass


# 统一路由层以此异常族判断是否允许切换平台；存储和参数错误不属于该族。
class ProviderError(SDKError):
    pass


class ProviderProtocolError(ProviderError):
    pass


# 网络中断时不能确定平台是否已经接单；低层请求不会自动重新提交。
class SubmissionUnknownError(ProviderError):
    pass


class TaskTimeoutError(ProviderError):
    pass


class NoMatchingOutputError(SDKError):
    def __init__(self, *, task_id, requested_formats, discovered_formats):
        super().__init__(
            "No output matched the requested formats", provider="runninghub", task_id=task_id, stage="filter"
        )
        self.requested_formats = list(requested_formats)
        self.discovered_formats = list(discovered_formats)


# 多产物交付可能部分成功，记录已上传资产与失败下标，不删除已生成的对象。
class StorageError(SDKError):
    def __init__(self, message, *, completed_assets=None, failed_index=None, **kwargs):
        super().__init__(message, **kwargs)
        self.completed_assets = list(completed_assets or [])
        self.failed_index = failed_index
