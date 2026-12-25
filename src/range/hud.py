"""
hud
训练场 HUD：左上角读数、顶栏状态、底部操作提示与几何准星。
全部挂在 2D 屏幕空间，不随视角旋转，也不被场景雾影响。

排版以 900 像素屏高为参考（PX 为 1 参考像素对应的 aspect2d 单位），
在不同分辨率下按屏高等比缩放。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from direct.gui.OnscreenImage import OnscreenImage
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import PNMImage, SamplerState, TextNode, Texture, TransparencyAttrib

from src.range.strings import text as tr_text

REF_HEIGHT = 900.0
PX = 2.0 / REF_HEIGHT

ACCENT = (0.922, 0.659, 0.439, 1.0)
BONE = (0.941, 0.918, 0.878, 0.96)
DIM = (0.588, 0.616, 0.659, 0.92)
HINT = (0.690, 0.714, 0.753, 0.88)
INK = (0.010, 0.012, 0.016, 0.72)

# 字号（在 900 像素参考屏高下的 cap height 约为 scale * 300 像素）
S_KICKER = 0.037
S_LABEL = 0.029
S_VALUE = 0.040
S_STATUS = 0.030
S_HINT = 0.032

MARGIN = 52.0
ROW_YS = (106.0, 133.0, 160.0, 187.0, 214.0, 241.0)
ROW_KEYS = ("row_sens", "row_counts", "row_bullet", "row_shots", "row_hits",
            "row_accuracy")

# 准星（参考像素）
GAP = 7.0
REACH = 18.0
THICK = 2.0
HIT_GAP = 13.0
HIT_REACH = 26.0
HIT_DURATION = 0.24
CROSS_COLOR = (0.96, 0.94, 0.89)

_DRAW_ORDER = 100  # 高于暗角后期（fixed, 80）


def _text_width(content, font, scale):
    """量一段文字在屏幕上的宽度（aspect2d 单位），用来摆放右上角状态。"""
    node = TextNode("measure")
    node.setFont(font)
    node.setText(content)
    return node.getWidth() * scale


def _white_texture():
    pnm = PNMImage(4, 4, 3)
    pnm.fill(1.0, 1.0, 1.0)
    tex = Texture("hud-white")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_nearest)
    tex.setMinfilter(SamplerState.FT_nearest)
    return tex


def _dot_texture():
    """状态指示圆点：比白色方块更细腻的柔边圆形。"""
    size = 32
    pnm = PNMImage(size, size, 4)
    center = (size - 1) / 2.0
    for y in range(size):
        for x in range(size):
            r = math.hypot(x - center, y - center) / center
            alpha = min(1.0, max(0.0, 1.0 - r) ** 0.55 * 1.5)
            pnm.setXelA(x, y, 1.0, 1.0, 1.0, alpha)
    tex = Texture("hud-dot")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setMinfilter(SamplerState.FT_linear)
    return tex


class RangeHud:
    def __init__(self, base, label_font, mono_font, ui_font=None,
                 ui_is_cjk=False, lang="zh_CN", game=""):
        self._base = base
        self._lang = lang
        self._game = str(game or "")
        self._ui_font = ui_font or label_font
        self._ui_is_cjk = bool(ui_is_cjk)
        self._white = _white_texture()
        self._dot_tex = _dot_texture()
        aspect = base.getAspectRatio()
        left = -aspect + MARGIN * PX
        right = aspect - MARGIN * PX
        self._left = left

        def y(px):
            return 1.0 - px * PX

        # ---------- 左上：标题、下划线、数据表 ----------
        self._kicker = self._text(tr_text(lang, "free_kicker"), left, y(58),
                                  S_KICKER, ACCENT, label_font, TextNode.ALeft)
        self._image((left + 105.0 * PX, 0.0, y(72)), (105.0 * PX, 1.0, 0.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.30))
        for key, row_y in zip(ROW_KEYS, ROW_YS):
            self._text(tr_text(lang, key), left, y(row_y), S_LABEL, DIM,
                       label_font, TextNode.ALeft)
        self._value_x = left + 232.0 * PX
        self._values = [
            self._text("", self._value_x, y(row_y), S_VALUE, BONE, mono_font,
                       TextNode.ARight, may_change=True)
            for row_y in ROW_YS
        ]

        # ---------- 右上：LIVE + 场馆信息 ----------
        bay_text = tr_text(lang, "free_bay")
        bay_font = label_font
        if self._game:
            bay_text = f"{self._game} · {bay_text}"
            # 中文分类名 label_font 渲染不了，换用能显示中文的字体
            bay_font = self._ui_font
        live_text = tr_text(lang, "free_live")
        self._text(bay_text, right, y(58), S_STATUS, DIM,
                   bay_font, TextNode.ARight)
        status_w = _text_width(bay_text, bay_font, S_STATUS)
        live_w = _text_width(live_text, label_font, S_STATUS)
        live_x = right - status_w - 26.0 * PX - live_w
        self._text(live_text, live_x, y(58), S_STATUS, BONE, label_font,
                   TextNode.ALeft)
        dot_r = 3.5 * PX
        self._image((live_x - 14.0 * PX, 0.0, y(50)), (dot_r, 1.0, dot_r), ACCENT,
                    texture=self._dot_tex)

        # ---------- 底部提示 ----------
        hint_font = self._ui_font if self._ui_is_cjk else label_font
        self._hint = self._text(tr_text(lang, "hint"), left,
                                y(REF_HEIGHT - 42.0), S_HINT, HINT,
                                hint_font, TextNode.ALeft)

        # ---------- 准星：四条线段 + 中心点，深色描边垫底 ----------
        self._outline = [self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), INK)
                         for _ in range(4)]
        self._bars = [self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                  CROSS_COLOR + (1.0,)) for _ in range(4)]
        self._dot = self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                CROSS_COLOR + (1.0,))
        self._hit_at = None
        self._layout_crosshair(0.0)

    # ---------- 构建小工具 ----------

    def _text(self, content, x, z, scale, fg, font, align, may_change=False):
        return OnscreenText(
            text=content,
            parent=self._base.aspect2d,
            pos=(x, z),
            scale=scale,
            fg=fg,
            align=align,
            mayChange=may_change,
            font=font,
            drawOrder=_DRAW_ORDER,
        )

    def _image(self, pos, scale, color, texture=None):
        image = OnscreenImage(
            image=texture or self._white,
            parent=self._base.aspect2d,
            pos=pos,
            scale=scale,
            color=color,
            sort=_DRAW_ORDER,
        )
        if color[3] < 1.0:
            image.setTransparency(TransparencyAttrib.MAlpha)
        return image

    # ---------- 准星 ----------

    def _layout_crosshair(self, pulse):
        gap = GAP + (HIT_GAP - GAP) * pulse
        reach = REACH + (HIT_REACH - REACH) * pulse
        length = reach - gap
        offset = (gap + reach) * 0.5
        for index, quad in enumerate(self._bars):
            outline = self._outline[index]
            if index < 2:
                sign = -1.0 if index == 0 else 1.0
                cx, cz = sign * offset * PX, 0.0
                w, h = length * PX, THICK * PX
                ow, oh = (length + 2.0) * PX, (THICK + 2.0) * PX
            else:
                sign = -1.0 if index == 2 else 1.0
                cx, cz = 0.0, sign * offset * PX
                w, h = THICK * PX, length * PX
                ow, oh = (THICK + 2.0) * PX, (length + 2.0) * PX
            quad.setPos(cx, 0.0, cz)
            quad.setScale(w * 0.5, 1.0, h * 0.5)
            outline.setPos(cx, 0.0, cz)
            outline.setScale(ow * 0.5, 1.0, oh * 0.5)

        r = CROSS_COLOR[0] + (ACCENT[0] - CROSS_COLOR[0]) * pulse
        g = CROSS_COLOR[1] + (ACCENT[1] - CROSS_COLOR[1]) * pulse
        b = CROSS_COLOR[2] + (ACCENT[2] - CROSS_COLOR[2]) * pulse
        for node in (*self._bars, self._dot):
            node.setColor(r, g, b, 1.0)
        dot_half = 1.0 * PX
        self._dot.setPos(0.0, 0.0, 0.0)
        self._dot.setScale(dot_half, 1.0, dot_half)

    def set_crosshair_visible(self, visible):
        """打开菜单时隐藏准星，回到 3D 时恢复。"""
        for node in (*self._outline, *self._bars, self._dot):
            if visible:
                node.show()
            else:
                node.hide()

    def hit_feedback(self, now):
        """命中时准星张开一下并转为强调色，随后收回。"""
        self._hit_at = now

    def update(self, now):
        if self._hit_at is None:
            return
        k = (now - self._hit_at) / HIT_DURATION
        if k >= 1.0:
            self._hit_at = None
            self._layout_crosshair(0.0)
            return
        # 前 30% 快速张开，之后平滑收回
        if k < 0.30:
            u = k / 0.30
            pulse = 1.0 - (1.0 - u) ** 2
        else:
            u = (k - 0.30) / 0.70
            pulse = 1.0 - u * u * (3.0 - 2.0 * u)
        self._layout_crosshair(pulse)

    # ---------- 读数 ----------

    def set_stats(self, sens, counts_per_360, bullet_speed, shots, hits, resolved):
        accuracy = "--" if resolved <= 0 else f"{hits * 100.0 / resolved:.1f}%"
        values = (
            f"{sens:.2f}",
            f"{counts_per_360:.0f}",
            f"{bullet_speed:.0f} m/s",
            f"{shots}",
            f"{hits}",
            accuracy,
        )
        if values == getattr(self, "_last_values", None):
            return
        self._last_values = values
        for node, value in zip(self._values, values):
            node.setText(value)
