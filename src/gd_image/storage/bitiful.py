# 模块：缤纷云对象存储
# 业务：上传结果资源并生成 CDN 访问 URL。
# 核心：PNG 结果不再在 SDK 内转 JPG；由调用方决定交付格式，避免后缀与实际内容不一致。
import asyncio
import base64
import binascii
import ipaddress
import socket
import tempfile
import warnings
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urljoin
from uuid import uuid4

import boto3
import httpx
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image

from .._http import retry_delay
from ..config import positive, text, url
from ..errors import StorageError, ValidationError
from ..models import Asset

FORMATS = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
    "mp4": "video/mp4",
}


def normalize_format(value):
    if not isinstance(value, str):
        raise ValidationError("Format must be a string")
    value = value.strip().lower().removeprefix(".")
    value = "jpg" if value == "jpeg" else value
    if value not in FORMATS:
        raise ValidationError("Supported output formats: png, jpg, webp, gif, mp4")
    return value


def inspect_file(path, max_pixels):
    # 根据内容识别格式，不信任扩展名或 Content-Type，防止把错误页作为成品上传。
    with open(path, "rb") as handle:
        head = handle.read(64)
    if (
        len(head) >= 16
        and head[4:8] == b"ftyp"
        and head[8:12]
        in (b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V ")
    ):
        # MP4 只验证容器签名和首个 box 大小，不保证整段视频可解码。
        if not 16 <= int.from_bytes(head[:4], "big") <= Path(path).stat().st_size:
            raise StorageError("Truncated MP4 header")
        return "mp4", False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                if image.width * image.height > max_pixels:
                    raise ValueError
                fmt = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}.get(image.format)
                if not fmt:
                    raise ValueError
                # verify 检查结构后需重新打开；load 再强制解码像素，检测截断和损坏内容。
                image.verify()
            with Image.open(path) as image:
                image.load()
                if image.mode == "P" and "transparency" in image.info:
                    image = image.convert("RGBA")
                # 有 Alpha 通道不等于存在透明像素；调色板透明信息先转 RGBA 再检查。
                transparent = "A" in image.getbands() and image.getchannel("A").getextrema()[0] < 255
        return fmt, transparent
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise StorageError("Invalid, oversized or unsupported media content") from None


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
        raise StorageError("Unsafe or unresolvable output URL") from None


class BitifulStorage:
    def __init__(self, config, *, s3_client=None, download_transport=None):
        values = config.section("storage")
        self.endpoint = url(text(values, "endpoint"))
        self.region = text(values, "region")
        self.bucket = text(values, "bucket")
        key = text(values, "access_key_id")
        secret = text(values, "secret_access_key")
        self.cdn = url(text(values, "cdn_base_url", "https://res.guardianhealth.cn"))
        self.prefix = text(values, "prefix", "ai-assets").strip("/")
        if (
            not self.prefix
            or any(p in ("", ".", "..") for p in self.prefix.split("/"))
            or "\\" in self.prefix
        ):
            raise ValidationError("Invalid storage prefix")
        self.connect_timeout = positive(values, "connect_timeout_seconds", 10)
        self.read_timeout = positive(values, "read_timeout_seconds", 120)
        self.max_bytes = positive(values, "max_download_bytes", 536870912, integer=True)
        self.max_pixels = positive(values, "max_image_pixels", 40000000, integer=True)
        self._credentials = (key, secret)
        self._s3 = s3_client
        self._owns_s3 = s3_client is None
        # 下载固定到已校验 IP；禁用连接复用，避免同 IP 不同域名复用错误的 TLS 连接。
        # 独立下载 Client 不带平台鉴权，不用环境代理，也不自动跟随重定向。
        self._http = httpx.AsyncClient(
            transport=download_transport,
            trust_env=False,
            follow_redirects=False,
            limits=httpx.Limits(max_keepalive_connections=0),
        )
        self._workers = set()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        # 等待后台文件/S3 操作结束再关闭资源，防止线程仍在使用连接或文件。
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
        await self._http.aclose()
        if self._owns_s3 and self._s3 is not None:
            await asyncio.to_thread(self._s3.close)

    async def _worker(self, function, *args):
        task = asyncio.create_task(asyncio.to_thread(function, *args))
        self._workers.add(task)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # asyncio 取消不能终止已运行的线程；先等线程退出，再让临时文件清理。
            # 因此取消或预算耗尽后可能仍等待上传收尾，S4 对象也可能已写入。
            try:
                await asyncio.shield(task)
            finally:
                raise
        finally:
            self._workers.discard(task)

    async def download(self, source, destination, call=None):
        for attempt in range(3):
            current = source
            response = None
            try:
                # 每次重定向重新校验并固定目标 IP，避免安全首跳转向内网。
                for _ in range(6):
                    target, pinned = await public_target(current)
                    timeout = min(self.read_timeout, call.remaining()) if call else self.read_timeout
                    # TCP 连接使用固定 IP，Host 和 TLS SNI 保留原域名以支持虚拟主机。
                    async with self._http.stream(
                        "GET",
                        pinned,
                        headers={"Host": target.netloc.decode()},
                        extensions={"sni_hostname": target.host},
                        timeout=timeout,
                    ) as response:
                        if response.status_code in (301, 302, 303, 307, 308):
                            location = response.headers.get("location")
                            if not location:
                                raise StorageError("Redirect has no location")
                            current = urljoin(str(target), location)
                            continue
                        if response.status_code in (429, 500, 502, 503, 504):
                            raise httpx.ReadError("Transient download failure")
                        if response.status_code != 200:
                            raise StorageError("Output download failed", code=response.status_code)
                        length = response.headers.get("content-length")
                        if length and (not length.isdigit() or int(length) > self.max_bytes):
                            raise StorageError("Invalid or excessive download size")
                        # 长度头只做预检，实际解码后的数据仍逐块计数，防止缺失或伪造长度。
                        # 重试用 wb 覆盖上次的残留内容，不能追加到半个文件后面。
                        total = 0
                        output = await self._worker(Path(destination).open, "wb")
                        try:
                            async for chunk in response.aiter_bytes():
                                total += len(chunk)
                                if total > self.max_bytes:
                                    raise StorageError("Output exceeds download size limit")
                                await self._worker(output.write, chunk)
                        finally:
                            await self._worker(output.close)
                        if total == 0:
                            raise StorageError("Empty output")
                        return
                raise StorageError("Too many output redirects")
            except (httpx.TransportError, httpx.DecodingError):
                if attempt == 2:
                    raise StorageError("Output download transport failed") from None
                await asyncio.sleep(retry_delay(response, attempt))

    @asynccontextmanager
    async def prepared(self, *, source_url=None, encoded=None, data=None, path=None, call=None):
        # 统一为本地文件供检查和上传；yield 期间保持有效，退出上下文清理临时目录。
        # path 分支直接使用调用方文件，清理临时目录不会删除原文件。
        with tempfile.TemporaryDirectory(prefix="gd-image-") as directory:
            temporary = Path(directory) / "asset"
            if source_url is not None:
                await self.download(source_url, temporary, call)
            elif encoded is not None:
                # 解码前限制 Base64 长度并严格解码，解码后还会统一检查文件大小。
                if not isinstance(encoded, str) or len(encoded) > (self.max_bytes + 2) // 3 * 4:
                    raise StorageError("Invalid or excessive Base64 output")
                try:

                    def decode_write():
                        temporary.write_bytes(base64.b64decode(encoded, validate=True))

                    await self._worker(decode_write)
                except (ValueError, binascii.Error):
                    raise StorageError("Invalid Base64 output") from None
            elif data is not None:
                if not isinstance(data, bytes) or len(data) > self.max_bytes:
                    raise StorageError("Invalid or excessive media bytes")
                await self._worker(temporary.write_bytes, data)
            elif path is not None:
                temporary = Path(path)
            else:
                raise StorageError("No media source")
            if not temporary.is_file() or not 0 < temporary.stat().st_size <= self.max_bytes:
                raise StorageError("Invalid or excessive media file")
            fmt, transparent = await self._worker(inspect_file, temporary, self.max_pixels)
            yield temporary, fmt, transparent

    async def upload_prepared(self, path, fmt, *, call_id=None, index=0, call=None):
        # 同批结果共享 call_id 并使用原输出下标；上传重试复用 key，避免产生重复对象。
        key = f"{self.prefix}/{datetime.now(UTC):%Y/%m/%d}/{call_id or uuid4().hex}/{index}.{fmt}"

        def upload(remaining):
            client = self._s3
            if client is None:
                client = boto3.client(
                    "s3",
                    endpoint_url=self.endpoint,
                    region_name=self.region,
                    aws_access_key_id=self._credentials[0],
                    aws_secret_access_key=self._credentials[1],
                    config=BotoConfig(
                        connect_timeout=min(self.connect_timeout, remaining),
                        read_timeout=min(self.read_timeout, remaining),
                        # 禁用 botocore 内部重试，外层统一控制尝试次数和预算。
                        retries={"total_max_attempts": 1},
                    ),
                )
            try:
                with open(path, "rb") as body:
                    client.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=FORMATS[fmt])
            finally:
                if self._s3 is None:
                    client.close()

        for attempt in range(3):
            if call:
                call.remaining()
            try:
                await self._worker(upload, call.remaining() if call else self.read_timeout)
                # PUT 成功后构造公开 CDN 地址；此处未验证 CDN 回源，也未提供私有签名。
                return Asset(f"{self.cdn}/{quote(key, safe='/')}", key, FORMATS[fmt])
            except ClientError as exc:
                code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
                if code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise StorageError("Object storage rejected upload", code=code) from None
            except BotoCoreError:
                if attempt == 2:
                    raise StorageError("Object storage transport failed") from None
            except OSError:
                raise StorageError("Cannot read upload file") from None
            await asyncio.sleep(retry_delay(None, attempt))

    async def upload_bytes(self, data: bytes) -> Asset:
        async with self.prepared(data=data) as (path, fmt, _):
            return await self.upload_prepared(path, fmt)
    async def upload_file(self, path: str | Path) -> Asset:
        async with self.prepared(path=path) as (prepared_path, fmt, _):
            return await self.upload_prepared(prepared_path, fmt)

    async def upload_url(self, url: str) -> Asset:
        async with self.prepared(source_url=url) as (path, fmt, _):
            return await self.upload_prepared(path, fmt)
