"""
updater
检查更新与自更新链路：拉取版本清单、比较版本、下载安装包并校验、延迟启动安装器。

清单协议（纯文本，UTF-8）：
    第一行：版本号，如 R1.2.6.0
    # win_sha256: <64 位十六进制>
    # win_url_zh_CN: <下载地址>
    # win_url_en_US: <下载地址>
    # size: <字节数，可选>
    # log
    - 更新日志条目

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import hashlib
import os
import re
import shutil
import ssl
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import config
from src.core import i18n, paths

MANIFEST_URL = "https://Lucrisect.github.io/AimPrintSite/version/v1"
CHUNK_SIZE = 1024 * 1024

_VERSION_RE = re.compile(r"[Rr]?\d+\.\d+\.\d+\.\d+")
_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}")


class UpdateError(Exception):
    """更新链路统一异常，code 用于界面文案映射。"""

    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


@dataclass
class UpdateInfo:
    version: str
    sha256: str
    url_zh_cn: str = ""
    url_en_us: str = ""
    changelog: list = field(default_factory=list)
    size: int | None = None

    def url_for(self, language):
        if str(language).lower().startswith("zh"):
            return self.url_zh_cn or self.url_en_us
        return self.url_en_us or self.url_zh_cn


def _clean(value):
    return value.strip().strip("`").strip()


def parse_manifest(text):
    """解析版本清单。

    只有清单为空或第一行版本号非法时抛错，其余字段问题降级为缺失，
    等真正下载时再报错，避免清单写坏就误报“检查更新失败”。
    """
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        raise UpdateError("empty_manifest")

    first = _clean(lines[0].lstrip("#"))
    if not _VERSION_RE.fullmatch(first):
        raise UpdateError("bad_version")

    meta, changelog, in_log = {}, [], False
    for line in lines[1:]:
        if line.startswith("#"):
            body = line[1:].strip()
            if body.lower() == "log":
                in_log = True
                continue
            if in_log:
                continue
            key, sep, value = body.partition(":")
            if sep:
                meta[key.strip().lower()] = _clean(value)
            continue
        if in_log and line.startswith("-"):
            item = line[1:].strip()
            if item:
                changelog.append(item)

    sha256 = meta.get("win_sha256", "")
    if not _SHA256_RE.fullmatch(sha256):
        sha256 = ""

    try:
        size = int(meta["size"]) if meta.get("size") else None
    except ValueError:
        size = None

    return UpdateInfo(first, sha256,
                      meta.get("win_url_zh_cn", ""),
                      meta.get("win_url_en_us", ""),
                      changelog, size)


def version_tuple(version):
    match = re.search(r"[Rr]?(\d+)\.(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(map(int, match.groups())) if match else None


def is_newer(latest, current):
    """四段数值逐段比较；解析失败一律返回 False，宁可不提示也不误报。"""
    a, b = version_tuple(latest), version_tuple(current)
    return bool(a and b and a > b)


def fetch_manifest(url=MANIFEST_URL, timeout=8.0):
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()

    req = urllib.request.Request(url)
    req.add_header("User-Agent", config.APP_NAME)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except Exception as exc:
        raise UpdateError("network", str(exc)) from exc
    return parse_manifest(body)


def _safe_name(version):
    return re.sub(r"[^0-9A-Za-z._-]", "_", version) or "latest"


def download_package(info, language=None, progress=None, cancel=None,
                     on_verify=None, updates_dir=None):
    """下载并校验安装包，成功返回正式文件 Path，否则抛 UpdateError。

    progress(done, total) 中 total 为 0 表示长度未知；cancel 为 threading.Event。
    """
    if not info.sha256:
        raise UpdateError("missing_sha256")
    url = info.url_for(language or i18n.get_language())
    if not url:
        raise UpdateError("missing_url")
    if urllib.parse.urlparse(url).scheme != "https":
        raise UpdateError("bad_url")

    directory = Path(updates_dir) if updates_dir else paths.updates_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{config.APP_NAME}_Setup_{_safe_name(info.version)}.exe"
    part = target.with_name(target.name + ".part")

    target.unlink(missing_ok=True)
    existing = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": config.APP_NAME}
    if existing:
        headers["Range"] = f"bytes={existing}-"

    req = urllib.request.Request(url, headers=headers)
    try:
        resp = urllib.request.urlopen(req, timeout=20)
    except urllib.error.HTTPError as exc:
        if existing and exc.code == 416:
            # .part 已是完整大小时服务端可能回 416，删掉从头再来一次
            part.unlink(missing_ok=True)
            return download_package(info, language, progress, cancel,
                                    on_verify, directory)
        raise UpdateError("network", str(exc)) from exc
    except Exception as exc:
        raise UpdateError("network", str(exc)) from exc

    with resp:
        status = getattr(resp, "status", 200)
        if existing and status != 206:
            existing = 0
        content_length = int(resp.headers.get("Content-Length") or 0)
        total = (existing + content_length) if existing else (content_length or (info.size or 0))
        mode = "ab" if existing else "wb"
        done = existing
        with open(part, mode) as fh:
            while True:
                if cancel is not None and cancel.is_set():
                    raise UpdateError("cancelled")
                chunk = resp.read(CHUNK_SIZE)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)

    if info.size and done != info.size:
        part.unlink(missing_ok=True)
        raise UpdateError("size_mismatch")

    if on_verify:
        on_verify()

    digest = hashlib.sha256()
    with open(part, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    if digest.hexdigest().lower() != info.sha256.lower():
        part.unlink(missing_ok=True)
        raise UpdateError("hash_mismatch")

    os.replace(part, target)
    return target


def launch_installer(path, silent_args="/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-"):
    """延迟约 2 秒启动安装器，给主程序退出释放文件句柄留时间。"""
    command = f'cmd /c ping -n 3 127.0.0.1 >nul & start "" "{path}" {silent_args}'
    subprocess.Popen(command, shell=True,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def clear_cache(directory=None):
    """启动时清空更新下载目录，逐项容错，绝不影响启动。"""
    target = Path(directory) if directory else paths.updates_dir()
    try:
        if not target.is_dir():
            return
        for entry in target.iterdir():
            try:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass
