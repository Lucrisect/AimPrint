"""
record_store
训练记录的本地存储：~/.aimprint/data/records.json。
标定（calibration）、靶场自由训练（range）、点小球（click）、跟枪（track）
四类记录共用一份列表，新的在前；每条记录保留完整数据（灵敏度、射击数据等）。
只依赖标准库，主界面与各独立进程都能直接读写。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import json
import os
import time
import uuid

from src.core import paths

RECORD_FILE = "records.json"
KINDS = ("calibration", "range", "click", "track")
# 只留最近若干条，避免文件无限增长；满额后丢弃最旧的记录
MAX_RECORDS = 200


def records_path():
    """训练记录 JSON 的路径。"""
    return paths.data_dir() / RECORD_FILE


def _normalize(items):
    """只保留带合法 kind 的字典记录，损坏的条目直接忽略。"""
    if not isinstance(items, list):
        return []
    records = []
    for item in items:
        if isinstance(item, dict) and item.get("kind") in KINDS:
            if not isinstance(item.get("data"), dict):
                item = dict(item, data={})
            records.append(item)
    return records


def load_records():
    """读取全部记录（新的在前）；文件缺失或损坏时返回空列表。"""
    try:
        with open(records_path(), encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError):
        return []
    if isinstance(payload, dict):
        payload = payload.get("records")
    return _normalize(payload)


def _write(records):
    paths.ensure_dirs()
    target = records_path()
    tmp = target.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "records": records}, fh,
                  ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def add_record(kind, data, saved_at=None):
    """追加一条记录并落盘，返回写入的记录；失败时返回 None，不抛异常。"""
    if kind not in KINDS or not isinstance(data, dict):
        return None
    record = {
        "id": uuid.uuid4().hex,
        "kind": kind,
        "saved_at": saved_at or time.strftime("%Y-%m-%dT%H:%M:%S"),
        "data": dict(data),
    }
    records = [record] + load_records()
    del records[MAX_RECORDS:]
    try:
        _write(records)
    except OSError as error:
        print(f"[records] 保存记录失败：{error}")
        return None
    return record


def update_record(record_id, data):
    """按 id 原位替换一条记录的数据（保留 saved_at 与排序）；失败返回 False。"""
    if not record_id or not isinstance(data, dict):
        return False
    records = load_records()
    for record in records:
        if record.get("id") == record_id:
            record["data"] = dict(data)
            try:
                _write(records)
            except OSError as error:
                print(f"[records] 保存记录失败：{error}")
                return False
            return True
    return False


def records_of(kind, records=None):
    """筛选某一类记录，保持新的在前。"""
    if records is None:
        records = load_records()
    return [record for record in records if record.get("kind") == kind]


def delete_record(record_id):
    """按 id 删除一条记录；找不到或写盘失败返回 False。"""
    if not record_id:
        return False
    records = load_records()
    kept = [record for record in records if record.get("id") != record_id]
    if len(kept) == len(records):
        return False
    try:
        _write(kept)
    except OSError as error:
        print(f"[records] 保存记录失败：{error}")
        return False
    return True
