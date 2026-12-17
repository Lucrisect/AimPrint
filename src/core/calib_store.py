"""
calib_store
标定结果的本地存储：~/.aimprint/data/last_calibration.json。
只依赖标准库，主界面（Qt）与标定场景（Panda3D）都能直接读写。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import json
import os
import time

from src.core import paths

RESULT_FILE = "last_calibration.json"


def result_path():
    """最近一次标定结果的 JSON 路径。"""
    return paths.data_dir() / RESULT_FILE


def save_result(data):
    """写入最近一次标定结果；先写临时文件再替换，避免中途退出留下半个文件。"""
    payload = dict(data)
    payload.setdefault("saved_at", time.strftime("%Y-%m-%dT%H:%M:%S"))
    payload.setdefault("finished_label", time.strftime("%Y-%m-%d %H:%M"))
    paths.ensure_dirs()
    target = result_path()
    tmp = target.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, target)
    return payload


def load_result():
    """读取最近一次标定结果；文件缺失或损坏时返回 None。"""
    try:
        with open(result_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
