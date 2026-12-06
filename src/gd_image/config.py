# 模块：SDK 配置解析
# 业务：读取 YAML、环境变量、平台开关与凭据校验。
# 核心：enabled 支持 config.yaml 与 GD_PROVIDER_<NAME>_ENABLED 覆盖，管理端开关通过后者传入 Worker。
import math
import os
import re
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .errors import ConfigError


class Config:
    """Resolve only the section requested by a client. repr never includes secrets."""

    def __init__(self, data: Mapping):
        if not isinstance(data, Mapping):
            raise ConfigError("Configuration root must be a mapping")
        # 隔离调用方后续修改；repr 只输出占位符，避免调试日志意外泄露配置凭证。
        self._data = deepcopy(dict(data))

    def __repr__(self):
        return "Config(<redacted>)"

    def section(self, name: str, *, exclude=(), optional=False) -> dict:
        # 按平台惰性读取，只替换当前节顶层完整的 ${NAME}，不插值普通文本或递归展开。
        # routes/credentials 的嵌套引用由统一入口在选定路由后处理。
        raw = self._data.get(name, {} if optional else None)
        if not isinstance(raw, dict):
            raise ConfigError(f"Missing or invalid {name} section")
        return resolve_env_mapping(raw, name, exclude=exclude)

    def raw_section(self, name: str, *, optional: bool = False) -> dict:
        # 返回未做环境替换的深拷贝；media 限制等可选节按需惰性解析。
        raw = self._data.get(name, {} if optional else None)
        if not isinstance(raw, dict):
            raise ConfigError(f"Missing or invalid {name} section")
        return deepcopy(raw)


def resolve_env_mapping(raw: Mapping, section_label: str, *, exclude=()) -> dict:
    """Resolve one level of full-value ``${ENV}`` placeholders in a mapping."""
    # 只替换完整的 ${NAME}，不插值普通文本或递归展开；供 Config.section 与媒体限制复用。
    if not isinstance(raw, Mapping):
        raise ConfigError(f"Missing or invalid {section_label} section")
    values = {}
    for key, value in raw.items():
        if key in exclude:
            continue
        if not isinstance(key, str):
            raise ConfigError("Configuration keys must be strings")
        if isinstance(value, str) and re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}", value):
            value = os.environ.get(value[2:-1])
            if not value:
                raise ConfigError(f"Missing environment value in {section_label} section")
        values[key] = value
    return values


def load_config(path: str | Path = "config.yaml") -> Config:
    try:
        # utf-8-sig 同时兼容普通 UTF-8 与 Windows 编辑器可能写入的 BOM。
        # 不自动加载 .env，也不从其他应用配置借用密钥。
        return Config(yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ConfigError("Cannot read valid YAML configuration") from None


def text(values, key, default=None):
    value = values.get(key, default)
    if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
        raise ConfigError(f"Invalid configuration field: {key}")
    return value.strip()


def positive(values, key, default, *, integer=False):
    # 显式排除布尔值、NaN 和无穷大，避免非法超时/容量值绕过普通数值比较。
    value = values.get(key, default)
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or value <= 0
        or (integer and type(value) is not int)
    ):
        raise ConfigError(f"Configuration field must be positive: {key}")
    return value


def url(value):
    # 此处验证受信配置地址的结构；平台输出下载地址另在媒体层执行公网 IP 检查。
    try:
        parsed = urlsplit(value)
        _ = parsed.port  # Access validates malformed/out-of-range ports.
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or any(c.isspace() or not c.isprintable() for c in value)
        ):
            raise ValueError
    except (ValueError, TypeError):
        raise ConfigError("Invalid configured HTTP(S) URL") from None
    return value.rstrip("/")


def provider_config(config: Config, provider: str) -> dict:
    # 所有平台统一补齐 enabled/URL/key/超时/轮询间隔/默认模型，具体协议由各 provider 客户端解释。
    values = config.section(provider)
    values["enabled"] = provider_enabled(config, provider)
    values["base_url"] = url(text(values, "base_url"))
    values["api_key"] = text(values, "api_key")
    if any(c.isspace() for c in values["api_key"]):
        raise ConfigError("API key cannot contain whitespace")
    values["timeout_seconds"] = positive(values, "timeout_seconds", 600)
    values["poll_interval_seconds"] = positive(values, "poll_interval_seconds", 3)
    if provider == "seedance":
        values["model"] = text(values, "model", "zhenzhen-image-g-v2.6-lowprice")
    elif provider not in ("runninghub", "chenyu"):
        values["model"] = text(values, "model", "gpt-image-2.6")
    return values


def provider_enabled(config: Config, provider: str) -> bool | None:
    """Return the runtime switch, allowing the admin service to override config.yaml."""
    # 管理端写入的 GD_PROVIDER_<NAME>_ENABLED 优先；否则读 config.yaml 的 enabled，默认开启。
    try:
        values = config.section(provider, exclude=("api_key",))
    except ConfigError:
        return None
    override = os.environ.get(f"GD_PROVIDER_{provider.upper()}_ENABLED")
    if override is not None:
        if override not in ("0", "1"):
            raise ConfigError(f"Invalid boolean override for {provider}")
        return override == "1"
    enabled = values.get("enabled", True)
    if type(enabled) is not bool:
        raise ConfigError("Configuration field must be a boolean: enabled")
    return enabled
