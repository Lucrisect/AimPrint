"""
paths
用户目录约定：配置、用户数据与更新下载目录统一收在 ~/.aimprint 下。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from pathlib import Path

APP_DIR_NAME = ".aimprint"


def app_dir() -> Path:
    """用户配置根目录。"""
    return Path.home() / APP_DIR_NAME


def config_file() -> Path:
    """配置文件：~/.aimprint/config.ini"""
    return app_dir() / "config.ini"


def data_dir() -> Path:
    """用户数据目录（灵敏度标定结果等），功能未开发前只预留。"""
    return app_dir() / "data"


def updates_dir() -> Path:
    """更新安装包下载目录，启动时整体清理。"""
    return app_dir() / "updates"


def ensure_dirs() -> None:
    """创建配置根目录、数据目录与更新目录。已存在时无操作。"""
    for directory in (app_dir(), data_dir(), updates_dir()):
        directory.mkdir(parents=True, exist_ok=True)
