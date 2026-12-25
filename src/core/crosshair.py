"""
crosshair
准星配置：样式与颜色，读写 ~/.aimprint/config.ini 的 [crosshair] 节。
不依赖 Qt 与 Panda3D：设置页、靶场与标定的 HUD 共用同一套读写与几何定义。

样式：classic（经典：四线留空 + 中心点）、cross（纯十字：四线连于中心，中间不断开）、
dot（点状：仅中心点）、ring（圆环：空心圈）。
颜色存 #rrggbb；读取时缺失或非法值回退默认值。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import configparser
import re
import threading
from typing import NamedTuple

from src.core import paths

SECTION = "crosshair"
KEY_STYLE = "style"
KEY_COLOR = "color"

STYLES = ("classic", "cross", "dot", "ring")
DEFAULT_STYLE = "classic"
DEFAULT_COLOR = "#f5f0e3"     # 原暖白 CROSS_COLOR (0.96, 0.94, 0.89)

# 预设色板：暖白 / 白 / 红 / 橙 / 黄 / 绿 / 青 / 蓝 / 紫 / 粉
PALETTE = (
    "#f5f0e3", "#ffffff", "#ff4d4d", "#ff9f43", "#ffd93d",
    "#5bd66f", "#3ddbd9", "#4da3ff", "#b18cff", "#ff7ab8",
)

# 参考像素几何（900 像素屏高），各 HUD 与设置页预览按同一套尺寸换算
GAP = 7.0
REACH = 18.0
THICK = 2.0
HIT_GAP = 13.0
HIT_REACH = 26.0
OUTLINE = 1.0
DOT_HALF = 2.0           # 中心圆点半径（参考像素）：约与线宽的两倍相当，屏幕上能看出是圆点
HIT_DOT_GROW = 1.6       # 点状命中时半径增量
RING_RADIUS = 8.0        # 圆环内半径
RING_THICK = 2.0
HIT_RING_GROW = 4.0      # 圆环命中时外扩增量

_LOCK = threading.RLock()
_HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class CrosshairConfig(NamedTuple):
    style: str
    color: str


def normalize_style(value):
    """把样式名规范到 STYLES 之一；空值或未知样式回退经典。"""
    text = str(value or "").strip().lower()
    return text if text in STYLES else DEFAULT_STYLE


def parse_hex(value):
    """把 '#rrggbb' / 'rrggbb' / '#rgb' 规范成小写 '#rrggbb'；非法返回 None。"""
    match = _HEX.match(str(value or "").strip())
    if match is None:
        return None
    digits = match.group(1).lower()
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return "#" + digits


def color_rgb(value):
    """颜色转 (r, g, b)，各分量 0..1；非法值回退默认色。"""
    color = parse_hex(value) or DEFAULT_COLOR
    return tuple(int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


# ---------- 几何 ----------

def bar_rects(style, pulse=0.0):
    """四段线的 (中心 x, 中心 z, 宽, 高)，参考像素，z 向上；非十字样式返回空列表。

    classic 在中心留空（GAP），命中时整体向外张开；cross 是中间不断开的纯十字，
    四段线从中心一直连到端点，命中时只向外伸长。
    """
    if style not in ("classic", "cross"):
        return []
    pulse = max(0.0, float(pulse))
    reach = REACH + (HIT_REACH - REACH) * pulse
    gap = 0.0 if style == "cross" else GAP + (HIT_GAP - GAP) * pulse
    length = reach - gap
    offset = (gap + reach) * 0.5
    return [(-offset, 0.0, length, THICK), (offset, 0.0, length, THICK),
            (0.0, -offset, THICK, length), (0.0, offset, THICK, length)]


def dot_half(style, pulse=0.0):
    """中心点半边长，参考像素；该样式没有中心点返回 0。"""
    pulse = max(0.0, float(pulse))
    if style == "dot":
        return DOT_HALF + HIT_DOT_GROW * pulse
    if style == "classic":
        return DOT_HALF
    return 0.0


def ring_outer(style, pulse=0.0):
    """圆环外半径（内半径 + 环宽），参考像素；非圆环样式返回 0。"""
    if style != "ring":
        return 0.0
    return RING_RADIUS + RING_THICK + HIT_RING_GROW * max(0.0, float(pulse))


# ---------- 配置读写 ----------

def _read():
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
    except (OSError, configparser.Error):
        # 配置损坏时按空配置处理，启动与进入靶场不能因此中断
        return configparser.ConfigParser()
    return parser


def _write(parser):
    paths.ensure_dirs()
    with open(paths.config_file(), "w", encoding="utf-8") as fh:
        parser.write(fh, space_around_delimiters=False)


def load():
    """读取准星配置；缺失或非法项各自回退默认值。"""
    parser = _read()
    style = normalize_style(parser.get(SECTION, KEY_STYLE, fallback=""))
    color = parse_hex(parser.get(SECTION, KEY_COLOR, fallback="")) or DEFAULT_COLOR
    return CrosshairConfig(style, color)


def save(style, color):
    """写入准星样式与颜色，保留文件里的其它项；任一值非法则不写并返回 False。"""
    style = str(style or "").strip().lower()
    if style not in STYLES:
        return False
    color = parse_hex(color)
    if color is None:
        return False
    with _LOCK:
        parser = _read()
        if not parser.has_section(SECTION):
            parser.add_section(SECTION)
        parser.set(SECTION, KEY_STYLE, style)
        parser.set(SECTION, KEY_COLOR, color)
        _write(parser)
    return True
