# 模块：Asset 纯内存二进制测试
# 业务：验证临时二进制流的构造校验、open_stream/iter_bytes 与 repr 脱敏。
import io

import pytest

from gd_image import Asset, ValidationError


def test_positional_construction_and_size_defaults():
    raw = b"abcdef"
    asset = Asset(raw, "image/png", "png")
    assert (asset.data, asset.mime_type, asset.format) == (raw, "image/png", "png")
    assert asset.size == len(raw)
    assert Asset(data=b"abc", mime_type="image/jpeg", size=3).size == 3


@pytest.mark.parametrize("data", [b"", bytearray(b"abc"), "abc", None])
def test_data_must_be_nonempty_bytes(data):
    with pytest.raises(ValidationError):
        Asset(data=data, mime_type="image/png")


@pytest.mark.parametrize("mime_type", ["", "   ", None, 1])
def test_mime_type_must_be_nonempty_string(mime_type):
    with pytest.raises(ValidationError):
        Asset(data=b"abc", mime_type=mime_type)


@pytest.mark.parametrize("size", [2, 4, 3.0, True])
def test_size_must_match_data_length(size):
    with pytest.raises(ValidationError):
        Asset(data=b"abc", mime_type="image/png", size=size)


def test_open_stream_returns_independent_buffers():
    asset = Asset(data=b"abcdef", mime_type="image/png")
    first = asset.open_stream()
    second = asset.open_stream()
    assert isinstance(first, io.BytesIO) and first is not second
    assert first.read() == b"abcdef"
    first.close()
    assert second.read() == b"abcdef"


def test_iter_bytes_chunks_and_validates_before_iteration():
    asset = Asset(data=b"abcdef", mime_type="image/png")
    assert list(asset.iter_bytes(2)) == [b"ab", b"cd", b"ef"]
    assert list(asset.iter_bytes()) == [b"abcdef"]
    for bad in (0, -1, True, 1.5, "2"):
        with pytest.raises(ValidationError):
            asset.iter_bytes(bad)


def test_asset_has_no_storage_surface():
    asset = Asset(data=b"abc", mime_type="image/png")
    for absent in ("url", "key", "delivery", "save"):
        assert not hasattr(asset, absent)


def test_repr_redacts_binary_payload():
    asset = Asset(data=b"\x89PNG\r\n" * 100, mime_type="image/png", format="png")
    rendered = repr(asset)
    assert "<600 bytes>" in rendered
    assert "PNG" not in rendered
    assert "image/png" in rendered and "png" in rendered
