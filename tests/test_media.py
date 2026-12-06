# 模块：纯内存媒体下载与检查测试
# 业务：覆盖下载/重定向/SSRF/重试/大小限制、Base64 解码与内容识别，并证明全程不落盘。
import asyncio
import base64
import socket
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image

import gd_image._media as media_module
from gd_image import Config, ConfigError, MediaError, ValidationError
from gd_image._media import (
    FORMATS,
    IMAGE_FORMATS,
    MediaDownloader,
    inspect_bytes,
    normalize_format,
    public_target,
)

LIMIT = 52_428_800


def encode(fmt, *, mode="RGB", size=(4, 3), color=(10, 20, 30), **options):
    output = BytesIO()
    Image.new(mode, size, color).save(output, format=fmt, **options)
    return output.getvalue()


def mp4(box_size=24, brand=b"isom", media=b"isommp42"):
    return box_size.to_bytes(4, "big") + b"ftyp" + brand + b"\x00" * 4 + media


async def pinned(raw):
    return httpx.URL(raw), httpx.URL(raw)


def make_downloader(content=b"", *, handler=None, max_bytes=LIMIT, resolver=pinned, **kwargs):
    respond = handler or (lambda request: httpx.Response(200, content=content))
    return MediaDownloader(
        download_transport=httpx.MockTransport(respond),
        target_resolver=resolver,
        retry_delay_fn=lambda *args: 0,
        max_bytes=max_bytes,
        **kwargs,
    )


# --- 格式常量与规范化 -------------------------------------------------------


def test_format_constants():
    assert FORMATS["jpg"] == "image/jpeg" and FORMATS["mp4"] == "video/mp4"
    assert IMAGE_FORMATS == {"png", "jpg", "webp", "gif"}


@pytest.mark.parametrize("value,expected", [("PNG", "png"), (".JPEG", "jpg"), (" webp ", "webp"), ("gif", "gif")])
def test_normalize_format(value, expected):
    assert normalize_format(value) == expected


@pytest.mark.parametrize("value", ["", "bmp", None, 1])
def test_normalize_format_rejects_unsupported(value):
    with pytest.raises(ValidationError):
        normalize_format(value)


# --- inspect_bytes ----------------------------------------------------------


@pytest.mark.parametrize(
    "pillow_format,expected", [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp"), ("GIF", "gif")]
)
def test_inspect_image_formats(pillow_format, expected):
    assert inspect_bytes(encode(pillow_format), 40_000_000) == (expected, False)


def test_inspect_mp4_signature():
    assert inspect_bytes(mp4(), 40_000_000) == ("mp4", False)


def test_inspect_truncated_mp4_is_rejected():
    with pytest.raises(MediaError, match="Invalid, oversized or unsupported"):
        inspect_bytes(mp4(box_size=64), 40_000_000)


@pytest.mark.parametrize("brand", [b"isom", b"iso2", b"iso6", b"mp42", b"avc1", b"M4V "])
def test_inspect_mp4_accepts_known_brands(brand):
    assert inspect_bytes(mp4(brand=brand), 40_000_000)[0] == "mp4"


def test_inspect_detects_alpha_transparency():
    transparent = encode("PNG", mode="RGBA", color=(255, 0, 0, 0))
    opaque = encode("PNG", mode="RGBA", color=(255, 0, 0, 255))
    assert inspect_bytes(transparent, 40_000_000) == ("png", True)
    assert inspect_bytes(opaque, 40_000_000) == ("png", False)


def test_inspect_detects_palette_transparency():
    image = Image.new("P", (4, 3), 0)
    image.putpalette([0, 0, 0, 255, 0, 0] + [0] * 762)
    output = BytesIO()
    image.save(output, format="GIF", transparency=0)
    assert inspect_bytes(output.getvalue(), 40_000_000) == ("gif", True)

    opaque = BytesIO()
    image.save(opaque, format="GIF")
    assert inspect_bytes(opaque.getvalue(), 40_000_000) == ("gif", False)


@pytest.mark.parametrize(
    "raw", [b"", b"<html>error</html>", encode("PNG")[:30], b"\x00" * 128, b"not an image at all"]
)
def test_inspect_rejects_invalid_content(raw):
    with pytest.raises(MediaError, match="Invalid, oversized or unsupported"):
        inspect_bytes(raw, 40_000_000)


def test_inspect_enforces_pixel_limit():
    with pytest.raises(MediaError):
        inspect_bytes(encode("PNG", size=(10, 10)), 50)


def test_inspect_treats_decompression_bomb_as_error(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    with pytest.raises(MediaError):
        inspect_bytes(encode("PNG", size=(200, 200)), 40_000_000)


# --- public_target ----------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    ["file:///etc/passwd", "ftp://example.com/x", "https://user:secret@example.com/x", "https://example.com/x#frag"],
)
async def test_public_target_rejects_unsafe_sources(source):
    with pytest.raises(MediaError, match="Unsafe or unresolvable output URL"):
        await public_target(source)


async def test_public_target_rejects_private_dns(monkeypatch):
    async def resolve(host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    with pytest.raises(MediaError, match="Unsafe or unresolvable output URL"):
        await public_target("https://media.example.com/out.png")


async def test_public_target_pins_first_public_ip(monkeypatch):
    async def resolve(host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", resolve)
    target, pinned_url = await public_target("https://media.example.com/out.png")
    assert target.host == "media.example.com"
    assert pinned_url.host == "93.184.216.34"
    assert pinned_url.path == "/out.png"


# --- download_bytes ---------------------------------------------------------


async def test_download_bytes_returns_memory(png):
    async with make_downloader(png) as downloader:
        assert await downloader.download_bytes("https://media.example.com/out.png") == png


async def test_download_bytes_pins_ip_and_keeps_host_header(png):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=png)

    async with make_downloader(handler=handler) as downloader:
        await downloader.download_bytes("https://media.example.com/out.png")
    assert seen[0].headers["host"] == "media.example.com"
    assert "authorization" not in seen[0].headers


async def test_download_bytes_follows_redirects(png):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(302, headers={"location": "https://media.example.com/final"})
        return httpx.Response(200, content=png)

    async with make_downloader(handler=handler) as downloader:
        assert await downloader.download_bytes("https://media.example.com/start") == png
    assert len(calls) == 2


async def test_download_bytes_revalidates_redirect_target(png):
    async def resolver(raw):
        url = httpx.URL(raw)
        if url.host == "private.example.com":
            raise MediaError("Unsafe or unresolvable output URL")
        return url, url

    def handler(request):
        return httpx.Response(302, headers={"location": "https://private.example.com/x"})

    async with make_downloader(handler=handler, resolver=resolver) as downloader:
        with pytest.raises(MediaError, match="Unsafe or unresolvable output URL"):
            await downloader.download_bytes("https://media.example.com/start")


async def test_download_bytes_limits_redirects(png):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"location": "https://media.example.com/loop"})

    async with make_downloader(handler=handler) as downloader:
        with pytest.raises(MediaError, match="Too many output redirects"):
            await downloader.download_bytes("https://media.example.com/start")
    assert len(calls) == 6


async def test_download_bytes_missing_location(png):
    async with make_downloader(handler=lambda request: httpx.Response(302)) as downloader:
        with pytest.raises(MediaError, match="Redirect has no location"):
            await downloader.download_bytes("https://media.example.com/start")


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
async def test_download_bytes_retries_transient_statuses(status, png):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status) if len(calls) < 3 else httpx.Response(200, content=png)

    async with make_downloader(handler=handler) as downloader:
        assert await downloader.download_bytes("https://media.example.com/out.png") == png
    assert len(calls) == 3


async def test_download_bytes_gives_up_after_three_attempts():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    async with make_downloader(handler=handler) as downloader:
        with pytest.raises(MediaError, match="Output download transport failed"):
            await downloader.download_bytes("https://media.example.com/out.png")
    assert len(calls) == 3


async def test_download_bytes_retries_transport_errors(png):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            raise httpx.ReadError("boom")
        return httpx.Response(200, content=png)

    async with make_downloader(handler=handler) as downloader:
        assert await downloader.download_bytes("https://media.example.com/out.png") == png
    assert len(calls) == 3


async def test_download_bytes_retries_decoding_errors(png):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.DecodingError("bad encoding")
        return httpx.Response(200, content=png)

    async with make_downloader(handler=handler) as downloader:
        assert await downloader.download_bytes("https://media.example.com/out.png") == png


async def test_download_bytes_rejects_http_errors():
    async with make_downloader(handler=lambda request: httpx.Response(404)) as downloader:
        with pytest.raises(MediaError) as error:
            await downloader.download_bytes("https://media.example.com/out.png")
    assert error.value.code == 404


async def test_download_bytes_rejects_empty_body():
    async with make_downloader(handler=lambda request: httpx.Response(200, content=b"")) as downloader:
        with pytest.raises(MediaError, match="Empty output"):
            await downloader.download_bytes("https://media.example.com/out.png")


class Body(httpx.AsyncByteStream):
    def __init__(self, *chunks):
        self._chunks = chunks

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk


async def test_download_bytes_prechecks_content_length():
    def handler(request):
        return httpx.Response(200, headers={"content-length": "999999999"}, stream=Body(b"abc"))

    async with make_downloader(handler=handler) as downloader:
        with pytest.raises(MediaError, match="Invalid or excessive download size"):
            await downloader.download_bytes("https://media.example.com/out.png")


async def test_download_bytes_counts_streamed_bytes():
    def handler(request):
        return httpx.Response(200, stream=Body(b"123456", b"789012"))

    async with make_downloader(handler=handler, max_bytes=10) as downloader:
        with pytest.raises(MediaError, match="exceeds download size limit"):
            await downloader.download_bytes("https://media.example.com/out.png")


async def test_download_bytes_default_limit_is_50_mb():
    async with make_downloader(b"x") as downloader:
        assert downloader.max_bytes == 52_428_800
        assert downloader.connect_timeout == 10 and downloader.read_timeout == 120
        assert downloader.max_pixels == 40_000_000


# --- decode_base64 / prepare ------------------------------------------------


async def test_decode_base64_round_trip(png):
    async with make_downloader() as downloader:
        assert await downloader.decode_base64(base64.b64encode(png).decode()) == png


@pytest.mark.parametrize("value", ["not base64!", "aGVsbG8", "====", "", "AAA"])
async def test_decode_base64_rejects_invalid(value):
    async with make_downloader(max_bytes=4) as downloader:
        with pytest.raises(MediaError):
            await downloader.decode_base64(value)


@pytest.mark.parametrize("value", [None, 123, b"YWJj"])
async def test_decode_base64_rejects_non_string(value):
    async with make_downloader() as downloader:
        with pytest.raises(MediaError, match="Invalid or excessive Base64 output"):
            await downloader.decode_base64(value)


async def test_decode_base64_prechecks_length_before_decoding():
    encoded = base64.b64encode(b"x" * 10).decode()
    async with make_downloader(max_bytes=3) as downloader:
        with pytest.raises(MediaError, match="Invalid or excessive Base64 output"):
            await downloader.decode_base64(encoded)


async def test_decode_base64_rejects_decoded_oversize():
    encoded = base64.b64encode(b"12345").decode()
    async with make_downloader(max_bytes=4) as downloader:
        with pytest.raises(MediaError, match="Invalid or excessive media bytes"):
            await downloader.decode_base64(encoded)


async def test_prepare_supports_every_source(png):
    encoded = base64.b64encode(png).decode()
    async with make_downloader(png) as downloader:
        assert await downloader.prepare(source_url="https://media.example.com/x") == (png, "png", True)
        assert await downloader.prepare(encoded=encoded) == (png, "png", True)
        assert await downloader.prepare(data=png) == (png, "png", True)


async def test_prepare_rejects_missing_or_invalid_data():
    async with make_downloader(max_bytes=4) as downloader:
        with pytest.raises(MediaError, match="No media source"):
            await downloader.prepare()
        with pytest.raises(MediaError):
            await downloader.prepare(data=b"")
        with pytest.raises(MediaError):
            await downloader.prepare(data="text")
        with pytest.raises(MediaError):
            await downloader.prepare(data=b"12345")


async def test_prepare_inspects_corrupt_payload():
    async with make_downloader() as downloader:
        with pytest.raises(MediaError, match="Invalid, oversized or unsupported"):
            await downloader.prepare(data=b"<html>error</html>")


# --- from_config ------------------------------------------------------------


def test_from_config_defaults_without_config():
    downloader = MediaDownloader.from_config()
    assert (downloader.connect_timeout, downloader.read_timeout) == (10, 120)
    assert (downloader.max_bytes, downloader.max_pixels) == (LIMIT, 40_000_000)


def test_from_config_reads_media_section():
    config = Config(
        {
            "media": {
                "connect_timeout_seconds": 3,
                "read_timeout_seconds": 4,
                "max_download_bytes": 1024,
                "max_image_pixels": 2048,
            }
        }
    )
    downloader = MediaDownloader.from_config(config)
    assert (downloader.connect_timeout, downloader.read_timeout) == (3, 4)
    assert (downloader.max_bytes, downloader.max_pixels) == (1024, 2048)


def test_from_config_silently_ignores_unknown_sections():
    config = Config(
        {
            "storage": {"endpoint": "${MISSING_STORAGE_ENDPOINT}", "bucket": "assets"},
            "unrelated": {"anything": True},
            "media": {"max_download_bytes": 2048},
        }
    )
    downloader = MediaDownloader.from_config(config)
    assert downloader.max_bytes == 2048


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "100"])
def test_from_config_validates_limits(value):
    with pytest.raises(ConfigError):
        MediaDownloader.from_config(Config({"media": {"max_download_bytes": value}}))


async def test_aclose_is_idempotent():
    downloader = MediaDownloader.from_config()
    await downloader.aclose()
    await downloader.aclose()
    assert downloader._http.is_closed


# --- 零磁盘写入 -------------------------------------------------------------


async def test_download_and_prepare_never_touch_disk_or_tempfile(png, monkeypatch, tmp_path):
    import tempfile

    def forbidden(*args, **kwargs):
        raise AssertionError("SDK must not use tempfile or write media to disk")

    monkeypatch.setattr(tempfile, "TemporaryDirectory", forbidden)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", forbidden)
    monkeypatch.setattr(tempfile, "mkstemp", forbidden)
    monkeypatch.setattr(tempfile, "mkdtemp", forbidden)
    monkeypatch.setattr(Path, "write_bytes", forbidden)
    monkeypatch.setattr(Path, "write_text", forbidden)
    monkeypatch.chdir(tmp_path)

    async with make_downloader(png) as downloader:
        assert await downloader.prepare(source_url="https://media.example.com/out.png") == (
            png,
            "png",
            True,
        )
        assert await downloader.prepare(encoded=base64.b64encode(png).decode()) == (png, "png", True)

    assert list(tmp_path.iterdir()) == []
    assert not hasattr(media_module, "tempfile")
