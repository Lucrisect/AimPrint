"""
settings
用户配置读写：~/.aimprint/config.ini。目前只保存界面语言，预留其它配置项。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import configparser

from src.core import i18n, paths

SECTION = "general"
KEY_LANGUAGE = "language"


def _read():
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
    except (OSError, configparser.Error):
        # 配置损坏时按空配置处理，启动不能因此中断
        return configparser.ConfigParser()
    return parser


def load_language():
    """读取语言偏好；未配置或值非法时回退到跟随系统。"""
    parser = _read()
    lang = parser.get(SECTION, KEY_LANGUAGE, fallback="").strip()
    return lang if lang in i18n.LANGUAGE_PREFERENCES else i18n.LANGUAGE_SYSTEM


def save_language(lang):
    """写入语言偏好（system / zh_CN / en_US），保留文件里的其它项。"""
    if lang not in i18n.LANGUAGE_PREFERENCES:
        return False
    parser = _read()
    if not parser.has_section(SECTION):
        parser.add_section(SECTION)
    parser.set(SECTION, KEY_LANGUAGE, lang)
    paths.ensure_dirs()
    with open(paths.config_file(), "w", encoding="utf-8") as fh:
        parser.write(fh, space_around_delimiters=False)
    return True


def ensure_config():
    """首次启动时把默认语言落盘，保证 config.ini 存在。"""
    path = paths.config_file()
    if not path.exists():
        save_language(load_language())
    return path
