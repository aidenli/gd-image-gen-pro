# 模块：回归测试 test_config
# 业务：验证对应模块的核心行为，防止后续改动回退。
import pytest

from gd_image import Config, ConfigError, RelayClient, load_config
from gd_image._media import MediaDownloader
from gd_image.config import provider_config, provider_enabled


def test_lazy_environment_and_redaction(tmp_path, monkeypatch):
    monkeypatch.setenv("RELAY_TEST_KEY", "secret-value")
    path = tmp_path / "config.yaml"
    path.write_text(
        "relay:\n  base_url: https://example.com/v1\n  api_key: ${RELAY_TEST_KEY}\nrunninghub:\n  api_key: ${MISSING_KEY}\n"
    )
    config = load_config(path)
    assert provider_config(config, "relay")["api_key"] == "secret-value"
    assert "secret-value" not in repr(config)
    with pytest.raises(ConfigError):
        config.section("runninghub")


def test_provider_enabled_flag_defaults_true_and_validates_boolean():
    base = {"base_url": "https://example.com", "api_key": "key"}
    assert provider_config(Config({"relay": base}), "relay")["enabled"] is True
    assert provider_config(Config({"relay": {**base, "enabled": False}}), "relay")["enabled"] is False
    with pytest.raises(ConfigError):
        provider_config(Config({"relay": {**base, "enabled": "false"}}), "relay")


def test_provider_enabled_environment_override(monkeypatch):
    base = {"base_url": "https://example.com", "api_key": "key"}
    config = Config({"relay": {**base, "enabled": True}})
    monkeypatch.setenv("GD_PROVIDER_RELAY_ENABLED", "0")
    assert provider_enabled(config, "relay") is False
    monkeypatch.setenv("GD_PROVIDER_RELAY_ENABLED", "1")
    assert provider_enabled(config, "relay") is True
    monkeypatch.setenv("GD_PROVIDER_RELAY_ENABLED", "yes")
    with pytest.raises(ConfigError):
        provider_enabled(config, "relay")


@pytest.mark.parametrize("value", [None, [], "text", 1])
def test_invalid_root(value):
    with pytest.raises(ConfigError):
        Config(value)


@pytest.mark.parametrize("value", [0, -1, True, "600", float("nan"), float("inf")])
def test_invalid_timeout(value):
    with pytest.raises(ConfigError):
        provider_config(
            Config(
                {"relay": {"base_url": "https://example.com", "api_key": "key", "timeout_seconds": value}}
            ),
            "relay",
        )


async def test_close_owned_connection_and_media_downloader(config):
    async with RelayClient(config) as client:
        media = client._runtime._media
        assert not client._runtime.http.is_closed
        assert not media._http.is_closed
    assert client._runtime.http.is_closed
    assert media._http.is_closed


async def test_injected_media_downloader_is_not_closed(config):
    media = MediaDownloader.from_config(config)
    async with RelayClient(config, media_downloader=media) as client:
        assert client._runtime._media is media
        assert not media._http.is_closed
    assert client._runtime.http.is_closed
    assert not media._http.is_closed
    await media.aclose()
