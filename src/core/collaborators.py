"""
collaborators
设置页·致谢：拉取远端贡献者名单，缓存在本地，并按 GitHub 账号缓存头像。

远端格式（纯文本 UTF-8）：
    # 显示名
    - classify:0
    - url:https://github.com/LisseldeE

    # 另一位
    - classify:1
    - url:https://github.com/...

classify：0 开发者 / 1 合作者 / 2 赞助者；条目之间以新的 # 名行分隔。

本地缓存：~/.aimprint/data/collaborators.json
头像缓存：~/.aimprint/data/avatars/<login>.img（GitHub 头像，需联网下载）

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import json
import os
import re
import ssl
import time
import urllib.parse
import urllib.request

import config
from src.core import paths

COLLABORATORS_URL = "https://Lucrisect.github.io/AimPrintSite/collaborator/v1"
COLLABORATORS_FILE = "collaborators.json"
AVATAR_DIR = "avatars"
AVATAR_SIZE = 96
MAX_AVATAR_BYTES = 2 * 1024 * 1024

# 展示顺序：开发者 → 合作者 → 赞助者
GROUPS = ("developer", "collaborator", "sponsor")
CLASSIFY_GROUP = {0: "developer", 1: "collaborator", 2: "sponsor"}

_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


def collaborators_path():
    """本地贡献者名单缓存的路径。"""
    return paths.data_dir() / COLLABORATORS_FILE


def _clean_person(name, classify, url):
    """校验一条贡献者记录；字段不全或分类未知时返回 None。"""
    name = str(name or "").strip()
    url = str(url or "").strip()
    try:
        classify = int(classify)
        parsed = urllib.parse.urlsplit(url)
    except (TypeError, ValueError):
        return None
    if (not name or classify not in CLASSIFY_GROUP
            or parsed.scheme not in ("http", "https") or not parsed.netloc):
        return None
    return {"name": name, "classify": classify, "url": url}


def parse(text):
    """把远端文本解析为 [{"name", "classify", "url"}, ...]；不完整的条目跳过。"""
    people = []
    seen = set()
    name = None
    fields = {}

    def flush():
        nonlocal fields
        if name is not None:
            person = _clean_person(name, fields.get("classify"), fields.get("url"))
            if person is not None and person["url"].lower() not in seen:
                seen.add(person["url"].lower())
                people.append(person)
        fields = {}

    for raw in (text or "").lstrip("\ufeff").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            flush()
            name = line.lstrip("#").strip()
            continue
        if name is None or not line.startswith("-"):
            continue
        key, sep, value = line[1:].strip().partition(":")
        if sep:
            fields[key.strip().lower()] = value.strip()
    flush()
    return people


def _normalize_people(raw):
    people = []
    seen = set()
    if not isinstance(raw, list):
        return people
    for item in raw:
        if not isinstance(item, dict):
            continue
        person = _clean_person(item.get("name"), item.get("classify"), item.get("url"))
        if person is None or person["url"].lower() in seen:
            continue
        seen.add(person["url"].lower())
        people.append(person)
    return people


def load():
    """读取本地缓存的名单；文件缺失或损坏时返回空列表。"""
    try:
        with open(collaborators_path(), encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(payload, dict):
        return []
    return _normalize_people(payload.get("people"))


def _save(people):
    paths.ensure_dirs()
    target = collaborators_path()
    tmp = target.with_suffix(".tmp")
    payload = {
        "version": 1,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "people": people,
    }
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def _ssl_context():
    """系统证书 + certifi 补充：Windows 系统库能信任公司代理证书，certifi 补齐常见根证书。"""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except (ImportError, ssl.SSLError):
        pass
    return ctx


def _request(url, accept=None):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", config.APP_NAME)
    if accept:
        req.add_header("Accept", accept)
    return req


def fetch_text(url=COLLABORATORS_URL, timeout=6.0):
    """拉取远端名单文本（UTF-8）；网络或 HTTP 错误直接抛出。"""
    with urllib.request.urlopen(_request(url), timeout=timeout,
                                context=_ssl_context()) as resp:
        return resp.read().decode("utf-8", errors="replace")


def refresh(url=COLLABORATORS_URL, timeout=6.0):
    """拉取名单并与本地缓存比对：有变化才写盘；失败或远端为空时保留本地。

    返回当前应展示的名单列表，不向外抛异常。
    """
    local = load()
    try:
        remote = parse(fetch_text(url, timeout))
    except Exception as error:
        print(f"[collaborators] 拉取贡献者名单失败：{error}")
        return local
    if not remote:
        return local
    if remote != local:
        try:
            _save(remote)
        except OSError as error:
            print(f"[collaborators] 保存贡献者名单失败：{error}")
    return remote


def github_login(url):
    """从 GitHub 个人主页链接里取用户名；不是 GitHub 链接返回空串。"""
    try:
        parsed = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return ""
    if parsed.netloc.lower() not in ("github.com", "www.github.com"):
        return ""
    parts = [part for part in parsed.path.split("/") if part]
    if not parts:
        return ""
    login = parts[0]
    return login if _LOGIN_RE.fullmatch(login) else ""


def avatar_url(url, size=AVATAR_SIZE):
    """头像图片地址（GitHub 会重定向到 avatars.githubusercontent.com）。"""
    login = github_login(url)
    if not login:
        return ""
    return f"https://github.com/{login}.png?size={int(size)}"


def avatar_path(url):
    """本地头像缓存路径；非 GitHub 链接返回 None。"""
    login = github_login(url)
    if not login:
        return None
    return paths.data_dir() / AVATAR_DIR / f"{login.lower()}.img"


def ensure_avatar(url, timeout=6.0):
    """下载并缓存该账号的头像：已有缓存返回 False，本次新写入返回 True。"""
    target = avatar_path(url)
    if target is None:
        return False
    if target.exists() and target.stat().st_size > 0:
        return False
    try:
        with urllib.request.urlopen(_request(avatar_url(url), accept="image/*"),
                                    timeout=timeout,
                                    context=_ssl_context()) as resp:
            if not resp.headers.get("Content-Type", "").lower().startswith("image/"):
                return False
            data = resp.read(MAX_AVATAR_BYTES + 1)
    except Exception as error:
        print(f"[collaborators] 下载头像失败：{error}")
        return False
    if not data or len(data) > MAX_AVATAR_BYTES:
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, target)
    except OSError as error:
        print(f"[collaborators] 保存头像失败：{error}")
        return False
    return True
