"""
settings
用户配置读写：~/.aimprint/config.ini。保存界面语言与标定起点（灵敏度、DPI）。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import configparser
import math

from src.core import i18n, paths

SECTION = "general"
KEY_LANGUAGE = "language"
KEY_SKIP_INTRO = "skip_intro"

SECTION_CALIBRATION = "calibration"
KEY_START_SENS = "start_sens"
KEY_DPI = "dpi"
KEY_GAME = "game"        # 标定分类（游戏口径）：cs2 / valorant / apex / overwatch
DEFAULT_START_SENS = 2.0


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


def load_skip_intro():
    """读取“跳过载入动画”开关；默认关闭。"""
    parser = _read()
    value = parser.get(SECTION, KEY_SKIP_INTRO, fallback="").strip().lower()
    return value in ("1", "true", "yes", "on")


def save_skip_intro(enabled):
    """写入“跳过载入动画”开关，保留文件里的其它项。"""
    parser = _read()
    if not parser.has_section(SECTION):
        parser.add_section(SECTION)
    parser.set(SECTION, KEY_SKIP_INTRO, "true" if enabled else "false")
    paths.ensure_dirs()
    with open(paths.config_file(), "w", encoding="utf-8") as fh:
        parser.write(fh, space_around_delimiters=False)
    return True


def _positive_float(text):
    """解析正的有限浮点数；空串或非法值返回 None。"""
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _format_number(value):
    """配置里存最短的十进制文本，不写科学计数法。"""
    return ("%.6f" % value).rstrip("0").rstrip(".")


def load_calibration_start():
    """读取上次使用的起点：返回 (sens, dpi)。dpi 未填写时为 None。"""
    parser = _read()
    sens = _positive_float(parser.get(SECTION_CALIBRATION, KEY_START_SENS, fallback=""))
    dpi = _positive_float(parser.get(SECTION_CALIBRATION, KEY_DPI, fallback=""))
    return (sens if sens is not None else DEFAULT_START_SENS), dpi


def load_calibration_game():
    """上次选的标定分类（游戏口径）；没存过或值非法时返回空串，由调用方回落到默认。"""
    parser = _read()
    return parser.get(SECTION_CALIBRATION, KEY_GAME, fallback="").strip()


def save_calibration_start(sens, dpi=None, game=None):
    """保存标定起点（sens 必填，dpi 可为空），保留文件里的其它项。"""
    if _positive_float(sens) is None:
        return False
    if dpi is not None and _positive_float(dpi) is None:
        return False
    parser = _read()
    if not parser.has_section(SECTION_CALIBRATION):
        parser.add_section(SECTION_CALIBRATION)
    parser.set(SECTION_CALIBRATION, KEY_START_SENS, _format_number(float(sens)))
    if dpi is None:
        if parser.has_option(SECTION_CALIBRATION, KEY_DPI):
            parser.remove_option(SECTION_CALIBRATION, KEY_DPI)
    else:
        parser.set(SECTION_CALIBRATION, KEY_DPI, _format_number(float(dpi)))
    if game:
        parser.set(SECTION_CALIBRATION, KEY_GAME, str(game))
    paths.ensure_dirs()
    with open(paths.config_file(), "w", encoding="utf-8") as fh:
        parser.write(fh, space_around_delimiters=False)
    return True


def ensure_config():
    """首次启动时把默认语言与开关默认值落盘，保证 config.ini 存在。"""
    path = paths.config_file()
    if not path.exists():
        save_language(load_language())
    parser = _read()
    if not parser.has_option(SECTION, KEY_SKIP_INTRO):
        if not parser.has_section(SECTION):
            parser.add_section(SECTION)
        parser.set(SECTION, KEY_SKIP_INTRO, "false")
        paths.ensure_dirs()
        with open(path, "w", encoding="utf-8") as fh:
            parser.write(fh, space_around_delimiters=False)
    return path
