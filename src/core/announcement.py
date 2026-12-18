"""
announcement
首页公告板：拉取远端公告、解析版本条件，并把中英双语文案缓存在本地。

远端格式（纯文本 UTF-8）：
    第一行：公告版本号，形如 26.12.18.1（年.月.日.序号）
    # ALL_zh_CN: ... / # ALL_en_US: ...              全部版本
    # R>1.0.0.0_zh_CN: ... / # R>1.0.0.0_en_US: ...  程序版本大于 1.0.0.0
    # R<1.0.0.0_zh_CN: ...                          程序版本小于 1.0.0.0
    # R=1.0.0.0_zh_CN: ...                          程序版本等于 1.0.0.0

值里的换行写成 \n 转义（如「第一行\n第二行」），解析后还原成真实换行，公告板按行排版。

采纳顺序：先按 R>、R<、R= 条件匹配当前程序版本，没有适用条目再回退到 ALL。
每个条件的 zh_CN / en_US 分开存，界面切换语言时直接取对应一份。

本地缓存：~/.aimprint/data/announcement.json
    {"version": 1, "current": {...}, "viewed_version": "...", "history": [...]}

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import json
import os
import re
import ssl
import time
import urllib.request

import config
from src.core import paths

ANNOUNCEMENT_URL = "https://Lucrisect.github.io/AimPrintSite/announcement/v1"
ANNOUNCEMENT_FILE = "announcement.json"
# 往期公告最多留这么多条，避免文件无限增长
MAX_HISTORY = 10

LANGS = ("zh_CN", "en_US")
OPS = (">", "<", "=")

_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")
_KEY_RE = re.compile(r"^(ALL|R([><=])(\d+(?:\.\d+){3}))_(zh_CN|en_US)$")
_APP_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)\.(\d+)")


def announcement_path():
    """本地公告缓存 JSON 的路径。"""
    return paths.data_dir() / ANNOUNCEMENT_FILE


def _version_tuple(text):
    match = _APP_VERSION_RE.search(text or "")
    return tuple(map(int, match.groups())) if match else None


def parse(text):
    """把远端公告文本解析为 {"version", "entries"}；版本行非法时抛 ValueError。

    entries 形如 {"all": {"zh_CN": "...", "en_US": "..."}, ">1.0.0.0": {...}}。
    """
    lines = (text or "").lstrip("\ufeff").splitlines()
    version = ""
    start = 0
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped:
            version = stripped
            start = index + 1
            break
    if not _VERSION_RE.fullmatch(version):
        raise ValueError("bad announcement version")

    entries = {}
    for line in lines[start:]:
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        body = stripped[1:].strip()
        key, sep, value = body.partition(":")
        if not sep:
            continue
        match = _KEY_RE.fullmatch(key.strip())
        if not match:
            continue
        scope = "all" if match.group(1) == "ALL" else match.group(2) + match.group(3)
        # 远端公告一行一条，换行用 \n 转义写在一行里
        value = value.strip().replace("\\n", "\n")
        if value:
            entries.setdefault(scope, {})[match.group(4)] = value
    return {"version": version, "entries": entries}


def _pick(langs, language):
    """取某一语言文案；缺该语言时退到另一档，避免界面上出现空白。"""
    if not isinstance(langs, dict):
        return ""
    text = (langs.get(language) or "").strip()
    if text:
        return text
    for other in LANGS:
        if other != language:
            text = (langs.get(other) or "").strip()
            if text:
                return text
    return ""


def _matches(op, bound, current):
    if current is None:
        return False
    parts = bound.split(".")
    if len(parts) != 4 or not all(part.isdigit() for part in parts):
        return False
    target = tuple(int(part) for part in parts)
    if op == ">":
        return current > target
    if op == "<":
        return current < target
    return current == target


def resolve(entries, language, app_version):
    """按当前界面语言与程序版本选一条公告文本；没有适用内容返回空串。"""
    if not isinstance(entries, dict):
        return ""
    current = _version_tuple(app_version)
    for op in OPS:
        for scope, langs in entries.items():
            if not isinstance(scope, str) or not scope.startswith(op):
                continue
            if _matches(op, scope[1:], current):
                text = _pick(langs, language)
                if text:
                    return text
    return _pick(entries.get("all"), language)


def _normalize_entry(entry):
    if not isinstance(entry, dict):
        return None
    version = str(entry.get("version") or "").strip()
    entries = entry.get("entries")
    if not _VERSION_RE.fullmatch(version) or not isinstance(entries, dict):
        return None
    cleaned = {}
    for scope, langs in entries.items():
        if not isinstance(langs, dict):
            continue
        picked = {}
        for lang in LANGS:
            value = langs.get(lang)
            if isinstance(value, str) and value.strip():
                picked[lang] = value.strip()
        if picked:
            cleaned[scope] = picked
    return {
        "version": version,
        "fetched_at": str(entry.get("fetched_at") or ""),
        "entries": cleaned,
    }


def _normalize(payload):
    if not isinstance(payload, dict):
        payload = {}
    current = _normalize_entry(payload.get("current"))
    history = []
    raw_history = payload.get("history")
    if isinstance(raw_history, list):
        for item in raw_history:
            entry = _normalize_entry(item)
            if entry is not None:
                history.append(entry)
    viewed = payload.get("viewed_version")
    return {
        "version": 1,
        "current": current,
        "viewed_version": viewed if isinstance(viewed, str) else "",
        "history": history[:MAX_HISTORY],
    }


def load():
    """读取本地公告缓存；文件缺失或损坏时返回空结构。"""
    try:
        with open(announcement_path(), encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError):
        return _normalize({})
    return _normalize(payload)


def _save(data):
    paths.ensure_dirs()
    target = announcement_path()
    tmp = target.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def fetch_text(url=ANNOUNCEMENT_URL, timeout=6.0):
    """拉取远端公告文本（UTF-8）；网络或 HTTP 错误直接抛出。"""
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    req = urllib.request.Request(url)
    req.add_header("User-Agent", config.APP_NAME)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read().decode("utf-8", errors="replace")


def refresh(url=ANNOUNCEMENT_URL, timeout=6.0):
    """启动时拉取一次：只有远端版本更新才替换当前公告并记入往期。

    拉取或解析失败时保留本地内容并原样返回，不向外抛异常。
    """
    data = load()
    try:
        remote = parse(fetch_text(url, timeout))
    except Exception as error:
        print(f"[announcement] 拉取公告失败：{error}")
        return data

    current = data.get("current")
    remote_version = _version_tuple(remote["version"])
    local_version = _version_tuple(current["version"]) if current else None
    if local_version is not None and remote_version <= local_version:
        return data

    history = []
    if current is not None:
        history.append(current)
    history.extend(data.get("history") or [])
    updated = {
        "version": 1,
        "current": {
            "version": remote["version"],
            "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "entries": remote["entries"],
        },
        "viewed_version": data.get("viewed_version", ""),
        "history": history[:MAX_HISTORY],
    }
    try:
        _save(updated)
    except OSError as error:
        print(f"[announcement] 保存公告失败：{error}")
    return updated


def has_unread(data=None):
    """当前公告版本是否还没被查看过（用于红点提示）。"""
    if data is None:
        data = load()
    current = (data or {}).get("current")
    if not isinstance(current, dict):
        return False
    return data.get("viewed_version") != current.get("version")


def mark_viewed():
    """把当前公告记为已读，返回更新后的本地数据。"""
    data = load()
    current = data.get("current")
    if not isinstance(current, dict) or data.get("viewed_version") == current.get("version"):
        return data
    data["viewed_version"] = current["version"]
    try:
        _save(data)
    except OSError as error:
        print(f"[announcement] 保存公告失败：{error}")
    return data


def current_text(data, language, app_version):
    """当前公告在指定语言与程序版本下的正文。"""
    current = (data or {}).get("current")
    if not isinstance(current, dict):
        return ""
    return resolve(current.get("entries"), language, app_version)


def history_texts(data, language, app_version):
    """往期公告（新的在前）：返回 [(version, text), ...]，跳过不适用当前版本的条目。"""
    rows = []
    for entry in (data or {}).get("history") or []:
        if not isinstance(entry, dict):
            continue
        text = resolve(entry.get("entries"), language, app_version)
        if text:
            rows.append((str(entry.get("version") or ""), text))
    return rows
