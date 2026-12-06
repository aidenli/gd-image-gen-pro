# 模块：纯内存媒体下载与内容检查
# 业务：把平台返回的 URL/Base64 在内存中下载、限额并识别真实格式，供运行时直接交付二进制流。
# 核心：绝不写磁盘、绝不使用 tempfile、绝不缓存成品；下载固定已校验的公网 IP，不信任扩展名或 Content-Type。
import asyncio
import base64
import binascii
import io
import ipaddress
import socket
import warnings
from urllib.parse import urljoin

import httpx
from PIL import Image

from ._http import retry_delay
from .config import positive, resolve_env_mapping
from .errors import MediaError, ValidationError

FORMATS = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
    "mp4": "video/mp4",
}
IMAGE_FORMATS = {"png", "jpg", "webp", "gif"}


def normalize_format(value):
    if not isinstance(value, str):
        raise ValidationError("Format must be a string")
    value = value.strip().lower().removeprefix(".")
    value = "jpg" if value == "jpeg" else value
    if value not in FORMATS:
        raise ValidationError("Supported output formats: png, jpg, webp, gif, mp4")
    return value


def inspect_bytes(raw: bytes, max_pixels: int) -> tuple[str, bool]:
    """Identify real media format and alpha transparency from bytes only."""
    # 根据内容识别格式，不信任 URL 后缀、扩展名或 Content-Type，防止把错误页当成成品返回。
    head = raw[:64]
    if (
        len(head) >= 16
        and head[4:8] == b"ftyp"
        and head[8:12]
        in (b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V ")
    ):
        # MP4 只验证容器签名和首个 box 大小，不保证整段视频可解码。
        if not 16 <= int.from_bytes(head[:4], "big") <= len(raw):
            raise MediaError("Invalid, oversized or unsupported media content")
        return "mp4", False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # 内存缓冲可从头读取两次：先 verify 检查结构，再重新 open 并 load 强制解码像素。
            with Image.open(io.BytesIO(raw)) as image:
                if image.width * image.height > max_pixels:
                    raise ValueError
                fmt = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}.get(image.format)
                if not fmt:
                    raise ValueError
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                if image.mode == "P" and "transparency" in image.info:
                    image = image.convert("RGBA")
                # 有 Alpha 通道不等于存在透明像素；调色板透明信息先转 RGBA 再检查。
                transparent = "A" in image.getbands() and image.getchannel("A").getextrema()[0] < 255
        return fmt, transparent
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise MediaError("Invalid, oversized or unsupported media content") from None


async def public_target(raw):
    """Resolve once and pin the connection IP to prevent DNS rebinding."""
    try:
        target = httpx.URL(raw)
        if target.scheme not in ("http", "https") or not target.host or target.userinfo or target.fragment:
            raise ValueError
        addresses = await asyncio.get_running_loop().getaddrinfo(
            target.host, target.port or (443 if target.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
        ips = [item[4][0] for item in addresses]
        # 所有 DNS 结果都必须为公网 IP；混合公网/内网结果也拒绝，阻断内网和本机访问。
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ValueError
        return target, target.copy_with(host=ips[0])
    except (ValueError, httpx.InvalidURL, OSError):
        raise MediaError("Unsafe or unresolvable output URL") from None


class MediaDownloader:
    """Download, size-limit and content-inspect platform output entirely in memory."""

    def __init__(
        self,
        *,
        connect_timeout=10,
        read_timeout=120,
        max_bytes=52_428_800,
        max_pixels=40_000_000,
        download_transport=None,
        target_resolver=None,
        retry_delay_fn=None,
    ):
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_bytes = max_bytes
        self.max_pixels = max_pixels
        # 保存回调对象引用，调用时再读取模块全局，确保 monkeypatch 仍能生效。
        self._target_resolver = target_resolver or public_target
        self._retry_delay_fn = retry_delay_fn or retry_delay
        # 下载固定到已校验 IP；禁用连接复用，避免同 IP 不同域名复用错误的 TLS 连接。
        # 独立下载 Client 不带平台鉴权，不用环境代理，也不自动跟随重定向。
        self._http = httpx.AsyncClient(
            transport=download_transport,
            trust_env=False,
            follow_redirects=False,
            limits=httpx.Limits(max_keepalive_connections=0),
        )
        self._workers = set()

    @classmethod
    def from_config(cls, config=None, *, download_transport=None, target_resolver=None, retry_delay_fn=None):
        # 只读取可选 media 节；宿主共享 config.yaml 中的 storage 等未知节一律忽略。
        values = {}
        if config is not None:
            raw = config.raw_section("media", optional=True)
            keys = (
                "connect_timeout_seconds",
                "read_timeout_seconds",
                "max_download_bytes",
                "max_image_pixels",
            )
            values = resolve_env_mapping({key: raw[key] for key in keys if key in raw}, "media")
        return cls(
            connect_timeout=positive(values, "connect_timeout_seconds", 10),
            read_timeout=positive(values, "read_timeout_seconds", 120),
            max_bytes=positive(values, "max_download_bytes", 52_428_800, integer=True),
            max_pixels=positive(values, "max_image_pixels", 40_000_000, integer=True),
            download_transport=download_transport,
            target_resolver=target_resolver,
            retry_delay_fn=retry_delay_fn,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        # 等待后台解码任务结束再关闭连接，防止线程仍在使用缓冲或网络资源。
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        await self._http.aclose()

    async def run_worker(self, function, *args):
        task = asyncio.create_task(asyncio.to_thread(function, *args))
        self._workers.add(task)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # asyncio 取消不能终止已运行的线程；先等线程退出再让取消继续传播。
            try:
                await asyncio.shield(task)
            finally:
                raise
        finally:
            self._workers.discard(task)

    def _timeout(self, call):
        if call is None:
            return httpx.Timeout(self.read_timeout, connect=self.connect_timeout)
        remaining = call.remaining()
        return httpx.Timeout(
            min(self.read_timeout, remaining), connect=min(self.connect_timeout, remaining)
        )

    async def download_bytes(self, source, call=None) -> bytes:
        # 最多 3 次尝试；每次重试都重新从原始地址开始并重新校验重定向。
        for attempt in range(3):
            current = source
            response = None
            try:
                # 每次重定向重新校验并固定目标 IP，避免安全首跳转向内网。
                for _ in range(6):
                    target, pinned = await self._target_resolver(current)
                    # TCP 连接使用固定 IP，Host 和 TLS SNI 保留原域名以支持虚拟主机。
                    async with self._http.stream(
                        "GET",
                        pinned,
                        headers={"Host": target.netloc.decode()},
                        extensions={"sni_hostname": target.host},
                        timeout=self._timeout(call),
                    ) as response:
                        if response.status_code in (301, 302, 303, 307, 308):
                            location = response.headers.get("location")
                            if not location:
                                raise MediaError("Redirect has no location")
                            current = urljoin(str(target), location)
                            continue
                        if response.status_code in (429, 500, 502, 503, 504):
                            raise httpx.ReadError("Transient download failure")
                        if response.status_code != 200:
                            raise MediaError("Output download failed", code=response.status_code)
                        length = response.headers.get("content-length")
                        if length and (not length.isdigit() or int(length) > self.max_bytes):
                            raise MediaError("Invalid or excessive download size")
                        # 长度头只做预检，实际数据仍逐块写入内存并计数，防止缺失或伪造长度。
                        buffer = bytearray()
                        async for chunk in response.aiter_bytes():
                            buffer.extend(chunk)
                            if len(buffer) > self.max_bytes:
                                raise MediaError("Output exceeds download size limit")
                        if not buffer:
                            raise MediaError("Empty output")
                        return bytes(buffer)
                raise MediaError("Too many output redirects")
            except (httpx.TransportError, httpx.DecodingError):
                if attempt == 2:
                    raise MediaError("Output download transport failed") from None
                await asyncio.sleep(self._retry_delay_fn(response, attempt))

    async def decode_base64(self, encoded: str) -> bytes:
        # 解码前限制 Base64 长度并严格解码，解码后再统一检查字节上限。
        if not isinstance(encoded, str) or len(encoded) > (self.max_bytes + 2) // 3 * 4:
            raise MediaError("Invalid or excessive Base64 output")

        def decode():
            return base64.b64decode(encoded, validate=True)

        try:
            raw = await self.run_worker(decode)
        except (ValueError, binascii.Error):
            raise MediaError("Invalid Base64 output") from None
        if not 0 < len(raw) <= self.max_bytes:
            raise MediaError("Invalid or excessive media bytes")
        return raw

    async def prepare(self, *, source_url=None, encoded=None, data=None, call=None) -> tuple[bytes, str, bool]:
        # 统一来源优先级：URL 下载 > Base64 解码 > 原始字节；全部留在内存中检查。
        if source_url is not None:
            raw = await self.download_bytes(source_url, call)
        elif encoded is not None:
            raw = await self.decode_base64(encoded)
        elif data is not None:
            if not isinstance(data, bytes):
                raise MediaError("Invalid or excessive media bytes")
            raw = data
        else:
            raise MediaError("No media source")
        if not 0 < len(raw) <= self.max_bytes:
            raise MediaError("Invalid or excessive media bytes")
        fmt, transparent = await self.run_worker(inspect_bytes, raw, self.max_pixels)
        return raw, fmt, transparent
