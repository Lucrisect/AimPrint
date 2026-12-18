"""
hud
标定引导 HUD：左上读数与轮次进度、右上状态、底部操作提示、准星、
两球之间的引导箭头，以及标定完成后的汇总面板。
全部挂在 2D 屏幕空间，按 900 像素参考屏高等比缩放。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from direct.gui.OnscreenImage import OnscreenImage
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (NodePath, PNMImage, SamplerState, TextNode, Texture,
                          TransparencyAttrib)

from src.calib.session import (BALL_ANGLE_RADIUS, BLOCK_SIZE, DEFAULT_PRESET,
                               M_YAW, PRESET_ORDER, PRESETS, _round_sens)
from src.calib.strings import text as tr_text

REF_HEIGHT = 900.0
PX = 2.0 / REF_HEIGHT

ACCENT = (0.922, 0.659, 0.439, 1.0)
BONE = (0.941, 0.918, 0.878, 0.96)
DIM = (0.588, 0.616, 0.659, 0.92)
FAINT = (0.420, 0.450, 0.500, 0.80)
HINT = (0.690, 0.714, 0.753, 0.88)
INK = (0.010, 0.012, 0.016, 0.72)
EDGE = (0.235, 0.270, 0.320, 0.65)

S_KICKER = 0.032
S_TITLE = 0.052
S_LABEL = 0.026
S_VALUE = 0.034
S_STATUS = 0.040
S_SUB = 0.026
S_PROMPT = 0.042
S_HINT = 0.030
S_ARROW = 0.060
S_TRIPLET_TIME = 0.088
S_TRIPLET_STATS = 0.030
S_SUM_KICKER = 0.030
S_SUM_TITLE = 0.060
S_SUM_VERDICT = 0.072
S_SUM_DESC = 0.028
S_SUM_LABEL = 0.028
S_SUM_VALUE = 0.064
S_SUM_SMALL = 0.026
S_SUM_ASK = 0.038
S_SUM_FOOT = 0.027
S_SUM_BUTTON = 0.032
S_SETUP_TITLE = 0.050

# 控件样式取自主界面设置页的语言选择控件（src/ui/widgets.py SegmentedControl）
CTRL_RADIUS = 11.0
CTRL_SEG_RADIUS = 8.0
CTRL_PAD = 4.0
CTRL_H = 46.0
CTRL_SEG_H = CTRL_H - 2.0 * CTRL_PAD
CTRL_BORDER_W = 1.0
CTRL_EDGE = (0.2706, 0.2980, 0.3451, 0.92)        # theme.EDGE_HI
CTRL_ACCENT = (0.7529, 0.4392, 0.2275, 1.0)       # theme.ACCENT
CTRL_ACCENT_HI = (0.9020, 0.6431, 0.4118, 1.0)    # theme.ACCENT_HI
CTRL_TEXT = (0.9098, 0.8941, 0.8627, 1.0)         # theme.TEXT
CTRL_TEXT_DIM = (0.4353, 0.4627, 0.5059, 1.0)     # theme.TEXT_DIM
CTRL_FILL = (1.0, 1.0, 1.0, 4.0 / 255.0)
CTRL_FILL_HOVER = (1.0, 1.0, 1.0, 6.0 / 255.0)
CTRL_FILL_ACTIVE = (0.7529, 0.4392, 0.2275, 26.0 / 255.0)
CTRL_FILL_ACTIVE_HOVER = (0.7529, 0.4392, 0.2275, 48.0 / 255.0)

# 汇总页按钮配色（主按钮暖铜填充，次按钮深底描边）
BTN_PRIMARY = (0.84, 0.58, 0.36, 0.96)
BTN_PRIMARY_HOVER = (0.98, 0.72, 0.48, 1.0)
BTN_PRIMARY_TEXT = (0.045, 0.05, 0.06, 1.0)
BTN_SECONDARY_FILL = (0.12, 0.14, 0.18, 0.94)
BTN_SECONDARY_HOVER = (0.19, 0.22, 0.27, 0.98)
BTN_SECONDARY_BORDER = (0.30, 0.34, 0.40, 0.85)
BTN_SECONDARY_BORDER_HOVER = (0.58, 0.47, 0.39, 0.95)
BTN_DISABLED = (0.30, 0.32, 0.36, 0.55)
BTN_DISABLED_BORDER = (0.30, 0.32, 0.36, 0.45)
BTN_DISABLED_TEXT = (0.55, 0.57, 0.62, 0.60)

MARGIN = 52.0
ROW_TOPS = (188.0, 216.0, 244.0, 272.0)

# 准星（参考像素），与训练场保持同一套尺寸
GAP = 7.0
REACH = 18.0
THICK = 2.0
CROSS_COLOR = (0.96, 0.94, 0.89, 1.0)

_DRAW_ORDER = 100
_SUMMARY_SORT = 200


def _fmt_sens(value):
    """灵敏度显示：至少两位小数，最多四位。"""
    text = ("%.4f" % value).rstrip("0").rstrip(".")
    if "." not in text:
        return text + ".00"
    whole, frac = text.split(".", 1)
    return f"{whole}.{frac.ljust(2, '0')}"


def _fmt_pct(value):
    """百分比小字：2.5 / 1.5 / 0.8 / 5 这样的最短写法。"""
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


def _white_texture():
    pnm = PNMImage(4, 4, 3)
    pnm.fill(1.0, 1.0, 1.0)
    tex = Texture("calib-hud-white")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_nearest)
    tex.setMinfilter(SamplerState.FT_nearest)
    return tex


def _dot_texture():
    size = 32
    pnm = PNMImage(size, size, 4)
    center = (size - 1) / 2.0
    for y in range(size):
        for x in range(size):
            r = math.hypot(x - center, y - center) / center
            alpha = min(1.0, max(0.0, 1.0 - r) ** 0.55 * 1.5)
            pnm.setXelA(x, y, 1.0, 1.0, 1.0, alpha)
    tex = Texture("calib-hud-dot")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setMinfilter(SamplerState.FT_linear)
    return tex


_SHAPE_CACHE = {}


def _shape_texture(mode, width, height, radius, border_width=0.0,
                   supersample=2):
    """白色抗锯齿圆角矩形形状纹理（RGBA），用 OnscreenImage 的 color 上色。

    mode='fill' 是整块圆角矩形，mode='border' 只留 border_width 宽的描边带。
    贴图按参考像素放大 supersample 倍，宽高按参考像素计。
    """
    key = (mode, round(width, 2), round(height, 2), round(radius, 2),
           round(border_width, 2), supersample)
    cached = _SHAPE_CACHE.get(key)
    if cached is not None:
        return cached
    scale = float(supersample)
    tw = max(2, int(round(width * scale)))
    th = max(2, int(round(height * scale)))
    r = min(radius * scale, tw * 0.5, th * 0.5)
    bw = max(0.0, border_width * scale)
    pnm = PNMImage(tw, th, 4)  # 新图默认全 0（含 alpha），只需填形状内的像素
    half_w = tw * 0.5
    half_h = th * 0.5
    for y in range(th):
        qy = abs((y + 0.5) - half_h) - (half_h - r)
        for x in range(tw):
            qx = abs((x + 0.5) - half_w) - (half_w - r)
            d = (math.hypot(max(qx, 0.0), max(qy, 0.0))
                 + min(max(qx, qy), 0.0) - r)
            if mode == "border":
                outer = min(1.0, max(0.0, 0.5 - d))
                inner = min(1.0, max(0.0, 0.5 - (d + bw)))
                alpha = outer - inner
            else:
                alpha = min(1.0, max(0.0, 0.5 - d))
            if alpha > 0.0:
                pnm.setXelA(x, y, 1.0, 1.0, 1.0, alpha)
    tex = Texture(f"calib-hud-shape-{mode}-{tw}x{th}")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setMinfilter(SamplerState.FT_linear)
    _SHAPE_CACHE[key] = tex
    return tex


def _text_width(content, font, scale):
    node = TextNode("measure")
    node.setFont(font)
    node.setText(content)
    return node.getWidth() * scale


class CalibHud:
    def __init__(self, base, label_font, mono_font, ui_font, lang,
                 sens, dpi, total_rounds):
        self._base = base
        self._lang = lang
        self._label_font = label_font
        self._mono_font = mono_font
        self._ui_font = ui_font or label_font
        self._sens = float(sens)
        self._dpi = dpi
        self._total = int(total_rounds)
        self._white = _white_texture()
        self._dot_tex = _dot_texture()
        self._cross_hot = False
        self._summary_nodes = []
        self._collect_summary = False
        self._summary_ask = None
        self._summary_buttons = {}
        self._summary_enabled = False
        self._hover_button = None
        self._progress_nodes = []

        # 准备首页（判定档位选择）的节点与状态
        self._setup_nodes = []
        self._collect_setup = False
        self._setup_enabled = False
        self._setup_hover = None
        self._setup_preset = DEFAULT_PRESET
        self._setup_ctrl_w = 420.0
        self._setup_desc_node = None
        self._setup_labels = {}
        self._setup_hover_nodes = {}
        self._setup_indicator = []
        self._setup_start_nodes = {}
        self._setup_segments = {}
        self._setup_start_rect = None
        self._setup_ind_x = 0.0
        self._setup_ind_target = 0.0
        self._setup_anim_last = None
        self._setup_seg_cz = 0.0

        aspect = base.getAspectRatio()
        self._aspect = aspect
        left = -aspect + MARGIN * PX
        right = aspect - MARGIN * PX
        self._left = left
        self._right = right

        def y(px):
            return 1.0 - px * PX

        self._y = y

        # ---------- 左上：标题、读数、轮次进度 ----------
        self._kicker = self._text(tr_text(lang, "kicker"), left, y(56), S_KICKER,
                                  ACCENT, label_font, TextNode.ALeft)
        self._image((left + 130.0 * PX, 0.0, y(71)), (130.0 * PX, 1.0, 0.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.30))
        self._text(tr_text(lang, "title"), left, y(118), S_TITLE, BONE,
                   self._ui_font, TextNode.ALeft)
        self._text(tr_text(lang, "subtitle"), left, y(145), S_SUB, DIM,
                   self._ui_font, TextNode.ALeft)

        rows = (
            (tr_text(lang, "label_sens"), f"{self._sens:.2f}"),
            (tr_text(lang, "label_dpi"), f"{float(dpi):.0f}" if dpi else "—"),
            (tr_text(lang, "label_counts"),
             f"{360.0 / (self._sens * M_YAW):.0f}"),
            (tr_text(lang, "label_round"), f"01 / {self._total:02d}"),
        )
        self._value_x = left + 250.0 * PX
        self._sens_node = None
        self._counts_node = None
        self._round_node = None
        for index, (label, value) in enumerate(rows):
            top = ROW_TOPS[index]
            self._text(label, left, y(top), S_LABEL, DIM, label_font, TextNode.ALeft)
            node = self._text(value, self._value_x, y(top), S_VALUE, BONE,
                              mono_font, TextNode.ARight, may_change=True)
            if index == 0:
                self._sens_node = node
            elif index == 2:
                self._counts_node = node
            elif index == 3:
                self._round_node = node

        # 12 个进度刻度按组分隔：每组 BLOCK_SIZE 格，组间多留一点空隙
        tick_w = 15.0 * PX
        tick_gap = 5.0 * PX
        block_gap = 7.0 * PX
        tick_y = y(306)
        for index in range(self._total):
            offset = index * (tick_w + tick_gap) + (index // BLOCK_SIZE) * block_gap
            node = self._image((left + tick_w + offset, 0.0, tick_y),
                               (tick_w * 0.5, 1.0, 2.0 * PX), (1.0, 1.0, 1.0, 0.3))
            self._progress_nodes.append(node)

        # ---------- 右上：场景标签与状态 ----------
        self._text(tr_text(lang, "bay"), right, y(56), S_KICKER, DIM,
                   label_font, TextNode.ARight)
        self._status_text = self._text("", right, y(94), S_STATUS, BONE,
                                       self._ui_font, TextNode.ARight, may_change=True)
        self._status_dot = self._image((right - 40.0 * PX, 0.0, y(88)),
                                       (3.5 * PX, 1.0, 3.5 * PX), ACCENT,
                                       texture=self._dot_tex)
        self._target_text = self._text("", right, y(122), S_SUB, DIM,
                                       self._ui_font, TextNode.ARight, may_change=True)
        self._status = None
        self._set_status("ready")

        # ---------- 底部提示 ----------
        hint_font = self._ui_font if lang == "zh_CN" else label_font
        self._text(tr_text(lang, "hint_esc"), left, y(REF_HEIGHT - 42.0),
                   S_HINT, HINT, hint_font, TextNode.ALeft)
        self._prompt_main = self._text("", 0.0, y(768), S_PROMPT, BONE,
                                       self._ui_font, TextNode.ACenter, may_change=True)
        self._prompt_sub = self._text("", 0.0, y(804), S_SUB, DIM,
                                      self._ui_font, TextNode.ACenter, may_change=True)

        # ---------- 小球训练场：上方居中的倒计时与命中统计 ----------
        self._triplet_time = self._text("", 0.0, y(96), S_TRIPLET_TIME, BONE,
                                        mono_font, TextNode.ACenter,
                                        may_change=True)
        self._triplet_stats = self._text("", 0.0, y(146), S_TRIPLET_STATS, DIM,
                                         self._ui_font, TextNode.ACenter,
                                         may_change=True)
        self._triplet_time.hide()
        self._triplet_stats.hide()
        self._triplet_seconds = None
        self._triplet_hits = None
        self._triplet_shots = None

        # ---------- 引导箭头：由外部每帧更新屏幕位置 ----------
        self._arrow = self._text(">>>", 0.0, 0.0, S_ARROW, ACCENT, label_font,
                                 TextNode.ACenter, may_change=True)
        self._arrow_visible = False
        self._arrow.hide()

        # ---------- 准星 ----------
        self._outline = [self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), INK)
                         for _ in range(4)]
        self._bars = [self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                  CROSS_COLOR) for _ in range(4)]
        self._dot = self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), CROSS_COLOR)
        self._layout_crosshair()

    # ---------- 构建小工具 ----------

    def _text(self, content, x, z, scale, fg, font, align, may_change=False,
              parent=None, draw_order=_DRAW_ORDER):
        node = OnscreenText(
            text=content,
            parent=parent or self._base.aspect2d,
            pos=(x, z),
            scale=scale,
            fg=fg,
            align=align,
            mayChange=may_change,
            font=font,
            drawOrder=draw_order,
        )
        if self._collect_summary:
            self._summary_nodes.append(node)
        if self._collect_setup:
            self._setup_nodes.append(node)
        return node

    def _image(self, pos, scale, color, texture=None, parent=None,
               sort=_DRAW_ORDER):
        image = OnscreenImage(
            image=texture or self._white,
            parent=parent or self._base.aspect2d,
            pos=pos,
            scale=scale,
            color=color,
            sort=sort,
        )
        if len(color) > 3 and color[3] < 1.0:
            image.setTransparency(TransparencyAttrib.MAlpha)
        # 与 OnscreenText 统一放进 fixed 排序桶，避免文字被同层图片底盖住
        image.setBin("fixed", sort)
        if self._collect_summary:
            self._summary_nodes.append(image)
        if self._collect_setup:
            self._setup_nodes.append(image)
        return image

    def _shape(self, cx, cz, width, height, mode, radius, color,
               border_width=0.0, sort=_DRAW_ORDER):
        """画一块圆角矩形（参考像素尺寸）；控件样式与设置页分段控件一致。"""
        texture = _shape_texture(mode, width, height, radius, border_width)
        image = OnscreenImage(
            image=texture,
            parent=self._base.aspect2d,
            pos=(cx, 0.0, cz),
            scale=(width * 0.5 * PX, 1.0, height * 0.5 * PX),
            color=color,
            sort=sort,
        )
        image.setTransparency(TransparencyAttrib.MAlpha)
        image.setBin("fixed", sort)
        if self._collect_summary:
            self._summary_nodes.append(image)
        if self._collect_setup:
            self._setup_nodes.append(image)
        return image

    # ---------- 准星 ----------

    def _layout_crosshair(self):
        for index, quad in enumerate(self._bars):
            outline = self._outline[index]
            if index < 2:
                sign = -1.0 if index == 0 else 1.0
                cx, cz = sign * (GAP + REACH) * 0.5 * PX, 0.0
                w, h = (REACH - GAP) * PX, THICK * PX
                ow, oh = (REACH - GAP + 2.0) * PX, (THICK + 2.0) * PX
            else:
                sign = -1.0 if index == 2 else 1.0
                cx, cz = 0.0, sign * (GAP + REACH) * 0.5 * PX
                w, h = THICK * PX, (REACH - GAP) * PX
                ow, oh = (THICK + 2.0) * PX, (REACH - GAP + 2.0) * PX
            quad.setPos(cx, 0.0, cz)
            quad.setScale(w * 0.5, 1.0, h * 0.5)
            outline.setPos(cx, 0.0, cz)
            outline.setScale(ow * 0.5, 1.0, oh * 0.5)
        dot_half = 1.0 * PX
        self._dot.setPos(0.0, 0.0, 0.0)
        self._dot.setScale(dot_half, 1.0, dot_half)

    def set_crosshair_hot(self, hot):
        hot = bool(hot)
        if hot == self._cross_hot:
            return
        self._cross_hot = hot
        color = ACCENT if hot else CROSS_COLOR
        for node in (*self._bars, self._dot):
            node.setColor(*color)

    # ---------- 轮次与状态 ----------

    def _set_status(self, key):
        self._status = key
        content = tr_text(self._lang, "status_" + key)
        self._status_text.setText(content)
        width = _text_width(content, self._ui_font, S_STATUS)
        self._status_dot.setPos(self._right - width - 14.0 * PX, 0.0,
                                self._y(88))

    def _set_prompt(self, main, sub, color=BONE):
        self._prompt_main.setText(main)
        self._prompt_main.setColor(*color)
        self._prompt_sub.setText(sub)

    def _update_progress(self, round_index, done=False):
        for index, node in enumerate(self._progress_nodes):
            if done or index < round_index:
                color = (ACCENT[0], ACCENT[1], ACCENT[2], 0.62)
            elif index == round_index:
                color = (ACCENT[0], ACCENT[1], ACCENT[2], 1.0)
            else:
                color = (0.55, 0.60, 0.66, 0.26)
            node.setColor(*color)

    def _show_arrow(self, visible):
        self._arrow_visible = bool(visible)
        if visible:
            self._arrow.show()
        else:
            self._arrow.hide()

    def set_sens(self, sens):
        """左上读数里的当前灵敏度与对应 counts/360；换组调整后由外部调用。"""
        self._sens = float(sens)
        if self._sens_node is not None:
            self._sens_node.setText(f"{self._sens:.2f}")
        if self._counts_node is not None:
            self._counts_node.setText(f"{360.0 / (self._sens * M_YAW):.0f}")

    def start_round(self, plan, round_index, total_rounds, sens=None):
        if sens is not None:
            self.set_sens(sens)
        self._total = int(total_rounds)
        self._round_node.setText(f"{round_index + 1:02d} / {self._total:02d}")
        direction = tr_text(self._lang, "target_right" if plan.direction > 0
                            else "target_left")
        self._target_text.setText(
            f"{tr_text(self._lang, 'label_target')} · {direction}")
        prompt = tr_text(self._lang, "prompt_right" if plan.direction > 0
                         else "prompt_left")
        self._set_prompt(prompt, tr_text(self._lang, "prompt_sub"))
        self._arrow.setText(">>>" if plan.direction > 0 else "<<<")
        self._show_arrow(True)
        self._set_status("ready")
        self._update_progress(round_index, done=False)

    def set_tracking(self):
        if self._status != "recording":
            self._set_status("recording")
            self._set_prompt(tr_text(self._lang, "prompt_hold"),
                             tr_text(self._lang, "prompt_hold_sub"))

    def show_feedback(self, session):
        """本轮结算提示：组内轮显示单轮偏差，每组最后一轮改成本组结论。"""
        result = session.last_result
        kind = session.feedback_kind
        self._show_arrow(False)
        self._set_status("done" if kind == "done" else "feedback")
        if not result.valid:
            self._set_prompt(tr_text(self._lang, "feedback_retry"),
                             tr_text(self._lang, "feedback_retry_sub"), ACCENT)
            return
        final = kind == "done"
        block = session.last_block
        if (session.is_block_end(result.index) and block is not None
                and block.index == result.block):
            index = block.index + 1
            if block.verdict == "match":
                key = "feedback_block_ok_final" if final else "feedback_block_ok"
                main = tr_text(self._lang, key, index=index,
                               sens=_fmt_sens(block.sens))
                color = ACCENT
            else:
                side = "high" if block.verdict == "high" else "low"
                pct = block.deviation_pct
                key = f"feedback_block_{side}_final" if final else f"feedback_block_{side}"
                if final:
                    main = tr_text(self._lang, key, index=index, pct=pct)
                else:
                    main = tr_text(self._lang, key, index=index, pct=pct,
                                   sens=_fmt_sens(block.next_sens))
                color = BONE
            if final:
                sub = tr_text(self._lang, "feedback_final")
            elif block.verdict == "match":
                sub = tr_text(self._lang, "feedback_block_next")
            else:
                sub = tr_text(self._lang, "feedback_block_adjusted")
            self._set_prompt(main, sub, color)
            self._update_progress(result.index, done=final)
            return
        err = result.error
        if result.inside:
            main = tr_text(self._lang, "feedback_hit", err=err)
            color = ACCENT
        elif err > 0.0:
            main = tr_text(self._lang, "feedback_high", err=err)
            color = BONE
        else:
            main = tr_text(self._lang, "feedback_low", err=err)
            color = BONE
        sub_key = "feedback_final" if final else "feedback_next"
        self._set_prompt(main, tr_text(self._lang, sub_key), color)
        self._update_progress(result.index, done=final)

    def update_arrow(self, t, screen_x, direction, visible):
        if not visible:
            if self._arrow_visible:
                self._show_arrow(False)
            return
        if not self._arrow_visible:
            self._show_arrow(True)
        wave = 0.5 + 0.5 * math.sin(t * 5.2)
        alpha = 0.45 + 0.55 * wave
        self._arrow.setColor(ACCENT[0], ACCENT[1], ACCENT[2], alpha)
        drift = 4.0 * PX * (wave - 0.5) * direction
        self._arrow.setPos(screen_x + drift, 0.0)

    # ---------- 小球训练场 ----------

    def start_triplet(self, duration):
        """标定跟转结束：切到三球训练场的状态字、提示与倒计时。"""
        self._show_arrow(False)
        self._prompt_main.show()
        self._prompt_sub.show()
        self._set_status("triplet")
        self._target_text.setText(tr_text(self._lang, "triplet_target"))
        self._set_prompt(tr_text(self._lang, "triplet_prompt"),
                         tr_text(self._lang, "triplet_sub"))
        self._triplet_seconds = None
        self._triplet_hits = None
        self._triplet_shots = None
        self._triplet_time.show()
        self._triplet_stats.show()
        self.update_triplet(float(duration), 0, 0)

    def update_triplet(self, seconds_left, hits, shots):
        """刷新倒计时与命中统计；数值没变就不重复改文本。"""
        seconds = max(0, int(math.ceil(seconds_left)))
        if seconds != self._triplet_seconds:
            self._triplet_seconds = seconds
            self._triplet_time.setText(
                tr_text(self._lang, "triplet_time", sec=f"{seconds:02d}"))
            self._triplet_time.setColor(*(ACCENT if seconds <= 10 else BONE))
        if (hits, shots) != (self._triplet_hits, self._triplet_shots):
            self._triplet_hits = hits
            self._triplet_shots = shots
            self._triplet_stats.setText(
                tr_text(self._lang, "triplet_stats", hits=hits, shots=shots))

    def hide_triplet(self):
        self._triplet_time.hide()
        self._triplet_stats.hide()

    # ---------- 准备首页：判定档位 ----------

    def _clear_setup(self):
        for node in self._setup_nodes:
            try:
                node.destroy()
            except Exception:
                try:
                    node.removeNode()
                except Exception:
                    pass
        self._setup_nodes = []
        self._setup_desc_node = None
        self._setup_labels = {}
        self._setup_hover_nodes = {}
        self._setup_indicator = []
        self._setup_start_nodes = {}
        self._setup_segments = {}
        self._setup_start_rect = None
        self._setup_enabled = False
        self._setup_hover = None

    def show_setup(self, preset):
        """标定首页：选择判定档位（宽松 / 标准 / 严格）。"""
        self._clear_setup()
        if preset not in PRESETS:
            preset = DEFAULT_PRESET
        self._setup_preset = preset
        self._setup_enabled = True
        self._collect_setup = True
        try:
            self._build_setup()
        finally:
            self._collect_setup = False
        self._setup_ind_target = self._setup_seg_x(PRESET_ORDER.index(preset))
        self._setup_ind_x = self._setup_ind_target
        self._setup_anim_last = None
        self._move_setup_indicator(self._setup_ind_x)
        self._refresh_setup()

    def _setup_seg_x(self, index):
        inner = (self._setup_ctrl_w - 2.0 * CTRL_PAD) / 3.0
        left = -self._setup_ctrl_w * 0.5 + CTRL_PAD
        return (left + inner * (index + 0.5)) * PX

    def _build_setup(self):
        pw = 620.0
        ph = 420.0
        zc = 0.0
        top = zc + ph * 0.5 * PX
        base = _SUMMARY_SORT
        self._image((0.0, 0.0, 0.0), (self._aspect, 1.0, 1.0),
                    (0.012, 0.016, 0.022, 0.72), sort=base)
        self._image((0.0, 0.0, zc), (pw * 0.5 * PX, 1.0, ph * 0.5 * PX),
                    (0.060, 0.070, 0.090, 0.97), sort=base + 1)
        border = (0.22, 0.25, 0.30, 0.75)
        self._image((0.0, 0.0, top), (pw * 0.5 * PX, 1.0, 0.5 * PX),
                    border, sort=base + 2)
        self._image((0.0, 0.0, zc - ph * 0.5 * PX), (pw * 0.5 * PX, 1.0, 0.5 * PX),
                    border, sort=base + 2)
        self._image((-pw * 0.5 * PX, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5 * PX),
                    border, sort=base + 2)
        self._image((pw * 0.5 * PX, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5 * PX),
                    border, sort=base + 2)
        self._image((0.0, 0.0, top - 4.0 * PX),
                    (pw * 0.5 * PX - 46.0 * PX, 1.0, 1.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.85), sort=base + 2)

        def ty(px):
            return top - px * PX

        order = base + 10
        self._text(tr_text(self._lang, "setup_kicker"), 0.0, ty(42),
                   S_SUM_KICKER, ACCENT, self._label_font, TextNode.ACenter,
                   draw_order=order)
        self._text(tr_text(self._lang, "setup_title"), 0.0, ty(92),
                   S_SETUP_TITLE, BONE, self._ui_font, TextNode.ACenter,
                   draw_order=order)
        self._setup_desc_node = self._text(
            "", 0.0, ty(142), S_SUM_DESC, DIM, self._ui_font,
            TextNode.ACenter, may_change=True, draw_order=order)

        # 三段选择器：外观取自主界面设置页的语言选择控件（SegmentedControl）
        self._setup_ctrl_w = 420.0
        ctrl_cy = 214.0
        cz = ty(ctrl_cy)
        self._setup_seg_cz = cz
        self._shape(0.0, cz, self._setup_ctrl_w, CTRL_H, "fill", CTRL_RADIUS,
                    CTRL_FILL, sort=base + 3)
        self._shape(0.0, cz, self._setup_ctrl_w, CTRL_H, "border",
                    CTRL_RADIUS, CTRL_EDGE, CTRL_BORDER_W, sort=base + 4)
        seg_w = (self._setup_ctrl_w - 2.0 * CTRL_PAD) / 3.0
        for index, key in enumerate(PRESET_ORDER):
            cx = self._setup_seg_x(index)
            hover = self._shape(cx, cz, seg_w - 4.0, CTRL_SEG_H - 4.0, "fill",
                                CTRL_SEG_RADIUS, CTRL_FILL_HOVER,
                                sort=base + 7)
            hover.hide()
            self._setup_hover_nodes[key] = hover
            label = self._text(
                tr_text(self._lang, "setup_preset_" + key), cx, cz,
                S_SUM_BUTTON, CTRL_TEXT_DIM, self._ui_font, TextNode.ACenter,
                may_change=True, draw_order=order)
            self._center_text(label, cx, cz)
            self._setup_labels[key] = label
            self._setup_segments[key] = (cx, cz, seg_w * 0.5 * PX,
                                         CTRL_SEG_H * 0.5 * PX)
        ind_fill = self._shape(0.0, cz, seg_w, CTRL_SEG_H, "fill",
                               CTRL_SEG_RADIUS, CTRL_FILL_ACTIVE, sort=base + 5)
        ind_border = self._shape(0.0, cz, seg_w, CTRL_SEG_H, "border",
                                 CTRL_SEG_RADIUS, CTRL_ACCENT, CTRL_BORDER_W,
                                 sort=base + 6)
        self._setup_indicator = [ind_fill, ind_border]

        # 开始按钮：选中段同款（强调描边 + 淡橙底 + 橙字）
        start_cy = 316.0
        scz = ty(start_cy)
        start_w = 220.0
        start_fill = self._shape(0.0, scz, start_w, CTRL_H, "fill",
                                 CTRL_RADIUS, CTRL_FILL_ACTIVE, sort=base + 5)
        start_border = self._shape(0.0, scz, start_w, CTRL_H, "border",
                                   CTRL_RADIUS, CTRL_ACCENT, CTRL_BORDER_W,
                                   sort=base + 6)
        start_label = self._text(
            tr_text(self._lang, "setup_start"), 0.0, scz, S_SUM_BUTTON,
            CTRL_ACCENT_HI, self._ui_font, TextNode.ACenter,
            may_change=True, draw_order=order)
        self._center_text(start_label, 0.0, scz)
        self._setup_start_nodes = {"fill": start_fill, "border": start_border,
                                   "label": start_label}
        self._setup_start_rect = (0.0, scz, start_w * 0.5 * PX,
                                  CTRL_H * 0.5 * PX)
        self._text(tr_text(self._lang, "setup_hint"), 0.0, ty(378),
                   S_SUM_SMALL, FAINT, self._ui_font, TextNode.ACenter,
                   draw_order=order)

    def _refresh_setup(self):
        """按当前档位与悬停状态刷新文案、文字颜色和悬停底。"""
        if not self._setup_enabled:
            return
        preset = self._setup_preset
        spec = PRESETS[preset]
        if self._setup_desc_node is not None:
            self._setup_desc_node.setText(tr_text(
                self._lang, "setup_desc",
                tol=_fmt_pct(spec["match_tol"] * 100.0),
                ci=_fmt_pct(spec["ci_limit"])))
        hover = self._setup_hover
        for key, label in self._setup_labels.items():
            if key == preset:
                color = CTRL_ACCENT_HI
            elif key == hover:
                color = CTRL_TEXT
            else:
                color = CTRL_TEXT_DIM
            label.setColor(*color)
            node = self._setup_hover_nodes.get(key)
            if node is not None:
                if key == hover and key != preset:
                    node.show()
                else:
                    node.hide()
        on_start = hover == "start"
        fill = self._setup_start_nodes.get("fill")
        border = self._setup_start_nodes.get("border")
        if fill is not None and border is not None:
            fill.setColor(*(CTRL_FILL_ACTIVE_HOVER if on_start
                            else CTRL_FILL_ACTIVE))
            border.setColor(*(CTRL_ACCENT_HI if on_start else CTRL_ACCENT))

    def _move_setup_indicator(self, x):
        self._setup_ind_x = x
        for node in self._setup_indicator:
            node.setPos(x, 0.0, self._setup_seg_cz)

    def select_setup(self, preset):
        """切换档位：指示块滑到新段，文案与颜色随之更新。"""
        if not self._setup_enabled or preset not in PRESETS:
            return
        if preset == self._setup_preset:
            return
        self._setup_preset = preset
        self._setup_ind_target = self._setup_seg_x(PRESET_ORDER.index(preset))
        self._setup_anim_last = None
        self._refresh_setup()

    def set_setup_hover(self, hover):
        if not self._setup_enabled:
            hover = None
        if hover == self._setup_hover:
            return
        self._setup_hover = hover
        self._refresh_setup()

    def update_setup(self, t):
        """每帧驱动指示块缓动（OutCubic 风格近似）。"""
        if not self._setup_enabled:
            return
        target = self._setup_ind_target
        if self._setup_ind_x == target:
            self._setup_anim_last = None
            return
        if self._setup_anim_last is None:
            self._setup_anim_last = t
            return
        dt = max(0.0, min(0.1, t - self._setup_anim_last))
        self._setup_anim_last = t
        if dt <= 0.0:
            return
        k = 1.0 - math.exp(-16.0 * dt)
        x = self._setup_ind_x + (target - self._setup_ind_x) * k
        if abs(target - x) < 5e-4:
            x = target
        self._move_setup_indicator(x)

    def hit_setup(self, x, z):
        """首页命中测试：返回档位名、'start' 或 None。"""
        if not self._setup_enabled or x is None or z is None:
            return None
        for key in PRESET_ORDER:
            rect = self._setup_segments.get(key)
            if rect is None:
                continue
            cx, cz, half_w, half_h = rect
            if abs(x - cx) <= half_w and abs(z - cz) <= half_h:
                return key
        if self._setup_start_rect is not None:
            cx, cz, half_w, half_h = self._setup_start_rect
            if abs(x - cx) <= half_w and abs(z - cz) <= half_h:
                return "start"
        return None

    def hide_setup(self):
        self._clear_setup()

    # ---------- 汇总面板 ----------

    def _clear_summary(self):
        for node in self._summary_nodes:
            try:
                node.destroy()
            except Exception:
                try:
                    node.removeNode()
                except Exception:
                    pass
        self._summary_nodes = []
        self._summary_ask = None
        self._summary_buttons = {}
        self._summary_enabled = False
        self._hover_button = None

    def show_summary(self, summary):
        self._show_arrow(False)
        self.hide_triplet()
        self._prompt_main.hide()
        self._prompt_sub.hide()
        self._set_status("done")
        self._update_progress(self._total, done=True)
        self._clear_summary()
        self._collect_summary = True
        self._summary_enabled = True
        try:
            self._build_summary(summary)
        finally:
            self._collect_summary = False

    def _build_summary(self, summary):
        pw = 680.0 * PX
        ph = 652.0 * PX
        zc = -0.005
        top = zc + ph * 0.5
        self._image((0.0, 0.0, 0.0), (self._aspect, 1.0, 1.0),
                    (0.012, 0.016, 0.022, 0.80), sort=_SUMMARY_SORT)
        self._image((0.0, 0.0, zc), (pw * 0.5, 1.0, ph * 0.5),
                    (0.060, 0.070, 0.090, 0.97), sort=_SUMMARY_SORT + 1)
        # 细边框与顶部强调线
        border = (0.22, 0.25, 0.30, 0.75)
        self._image((0.0, 0.0, top), (pw * 0.5, 1.0, 0.5 * PX), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((0.0, 0.0, zc - ph * 0.5), (pw * 0.5, 1.0, 0.5 * PX), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((-pw * 0.5, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((pw * 0.5, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((0.0, 0.0, top - 4.0 * PX), (pw * 0.5 - 46.0 * PX, 1.0, 1.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.85),
                    sort=_SUMMARY_SORT + 2)

        def ty(px):
            return top - px * PX

        order = _SUMMARY_SORT + 10
        self._text(tr_text(self._lang, "summary_kicker"), 0.0, ty(42),
                   S_SUM_KICKER, ACCENT, self._label_font, TextNode.ACenter,
                   draw_order=order)
        self._text(tr_text(self._lang, "summary_title"), 0.0, ty(88),
                   S_SUM_TITLE, BONE, self._ui_font, TextNode.ACenter,
                   draw_order=order)

        # 建议数值：最后一组验证通过用强调色，仍是修正值时用常规色
        value_color = ACCENT if summary.verified else BONE
        self._text(tr_text(self._lang, "summary_value",
                           sens=_fmt_sens(summary.suggested_sens)),
                   0.0, ty(152), S_SUM_VERDICT, value_color, self._ui_font,
                   TextNode.ACenter, draw_order=order)
        self._text(tr_text(self._lang, f"summary_desc_{summary.verdict}"),
                   0.0, ty(188), S_SUM_DESC, DIM, self._ui_font,
                   TextNode.ACenter, draw_order=order)

        self._image((0.0, 0.0, ty(214)), (pw * 0.5 - 42.0 * PX, 1.0, 0.5 * PX),
                    EDGE, sort=_SUMMARY_SORT + 2)

        # 四组过程：组号 | 灵敏度变化 | 本组判定
        x_label = -pw * 0.5 + 48.0 * PX
        x_mid = -6.0 * PX
        x_verdict = pw * 0.5 - 48.0 * PX
        for row, block in enumerate(summary.blocks[:4]):
            ry = 240.0 + row * 25.0
            self._text(tr_text(self._lang, "block_label", index=block.index + 1),
                       x_label, ty(ry), S_SUM_SMALL, FAINT, self._ui_font,
                       TextNode.ALeft, draw_order=order)
            if block.adjusted:
                flow = tr_text(self._lang, "block_adjust",
                               prev=_fmt_sens(block.sens),
                               next=_fmt_sens(block.next_sens))
                flow_color = BONE
                flow_font = self._mono_font
            else:
                flow = tr_text(self._lang, "block_keep",
                               sens=_fmt_sens(block.sens))
                flow_color = DIM
                # 含有中文的字形，不能用等宽西文字体
                flow_font = self._ui_font
            self._text(flow, x_mid, ty(ry), S_SUM_SMALL, flow_color,
                       flow_font, TextNode.ACenter, draw_order=order)
            verdict_color = ACCENT if block.verdict == "match" else DIM
            self._text(tr_text(self._lang, f"block_{block.verdict}"),
                       x_verdict, ty(ry), S_SUM_SMALL, verdict_color,
                       self._ui_font, TextNode.ARight, draw_order=order)

        self._image((0.0, 0.0, ty(340)), (pw * 0.5 - 42.0 * PX, 1.0, 0.5 * PX),
                    EDGE, sort=_SUMMARY_SORT + 2)

        # 关键读数：counts/360、建议 DPI（填写了才有）、样本离散
        has_dpi = summary.dpi is not None
        spread = tr_text(self._lang, "summary_spread_value", ci=summary.ci_pct)
        if has_dpi:
            cols = (
                (-196.0 * PX, tr_text(self._lang, "summary_counts"),
                 f"{summary.counts360:.0f}"),
                (0.0, tr_text(self._lang, "summary_dpi"),
                 f"{summary.suggested_dpi:.0f}" if summary.suggested_dpi is not None
                 else "—"),
                (196.0 * PX, tr_text(self._lang, "summary_spread"), spread),
            )
        else:
            cols = (
                (-140.0 * PX, tr_text(self._lang, "summary_counts"),
                 f"{summary.counts360:.0f}"),
                (140.0 * PX, tr_text(self._lang, "summary_spread"), spread),
            )
        for cx, label, value in cols:
            self._text(label, cx, ty(372), S_SUM_LABEL, DIM,
                       self._ui_font, TextNode.ACenter, draw_order=order)
            self._text(value, cx, ty(420), S_SUM_VALUE, BONE,
                       self._mono_font, TextNode.ACenter, draw_order=order)

        row_y = 458.0
        if has_dpi and summary.cm360 is not None:
            self._text(tr_text(self._lang, "summary_cm360", cm=summary.cm360),
                       0.0, ty(row_y), S_SUM_SMALL, DIM, self._ui_font,
                       TextNode.ACenter, draw_order=order)
            row_y += 26.0
        if summary.retest:
            self._text(tr_text(self._lang, "summary_retest", ci=summary.ci_pct),
                       0.0, ty(row_y), S_SUM_SMALL, ACCENT, self._ui_font,
                       TextNode.ACenter, draw_order=order)
            row_y += 26.0
        self._text(tr_text(self._lang, "summary_meta",
                           rounds=summary.total_rounds, used=summary.used_count),
                   0.0, ty(row_y), S_SUM_SMALL, FAINT, self._ui_font,
                   TextNode.ACenter, draw_order=order)

        # 建议值与进入标定时的灵敏度相同：无需再设置，只保留退出按钮
        same_sens = summary.suggested_sens == _round_sens(summary.sens)
        ask_key = "summary_ask_same" if same_sens else "summary_ask"
        self._summary_ask = self._text(
            tr_text(self._lang, ask_key), 0.0, ty(ph / PX - 98.0),
            S_SUM_ASK, BONE, self._ui_font, TextNode.ACenter,
            may_change=True, draw_order=order)
        button_h = 40.0 * PX
        button_w = 210.0 * PX
        button_cy = 594.0  # 距面板顶部的像素位置
        if same_sens:
            buttons = (("exit", 0.0, False, "button_exit"),)
        else:
            buttons = (
                ("apply", -115.0, True, "button_apply"),
                ("exit", 115.0, False, "button_exit"),
            )
        for kind, cx_px, primary, key in buttons:
            cx = cx_px * PX
            cz = ty(button_cy)
            border_pad = 1.5 * PX
            if primary:
                fill_color = BTN_PRIMARY
                border_color = BTN_PRIMARY
                label_color = BTN_PRIMARY_TEXT
            else:
                fill_color = BTN_SECONDARY_FILL
                border_color = BTN_SECONDARY_BORDER
                label_color = DIM
            border = self._image((cx, 0.0, cz),
                                 (button_w * 0.5 + border_pad, 1.0,
                                  button_h * 0.5 + border_pad),
                                 border_color, sort=_SUMMARY_SORT + 3)
            fill = self._image((cx, 0.0, cz),
                               (button_w * 0.5, 1.0, button_h * 0.5),
                               fill_color, sort=_SUMMARY_SORT + 4)
            label = self._text(
                tr_text(self._lang, key), cx, cz,
                S_SUM_BUTTON, label_color, self._ui_font, TextNode.ACenter,
                may_change=True, draw_order=order)
            self._center_text(label, cx, cz)
            self._summary_buttons[kind] = {
                "border": border, "fill": fill, "label": label,
                "primary": primary,
                "rect": (cx, cz, button_w * 0.5, button_h * 0.5),
            }

    def _center_text(self, node, cx, cz):
        """把文字实际字形包围盒的中心对齐到 (cx, cz)。

        OnscreenText 的 pos 是基线锚点，直接用固定像素偏移补偿会因字体
        而异；这里读几何包围盒，做水平与垂直两个方向的校准。
        """
        bounds = node.getTightBounds()
        if not bounds:
            return
        low, high = bounds
        mid_x = (low[0] + high[0]) * 0.5
        mid_z = (low[2] + high[2]) * 0.5
        x, z = node.getPos()
        node.setPos(x + (cx - mid_x), z + (cz - mid_z))

    def has_button(self, kind):
        """汇总页当前是否显示该按钮；没有“设为标定值”时 Enter 不应触发保存。"""
        return self._summary_enabled and kind in self._summary_buttons

    def hit_button(self, x, z):
        """汇总页命中测试：输入为 aspect2d 坐标，返回按钮名或 None。"""
        if not self._summary_enabled or x is None or z is None:
            return None
        for kind, button in self._summary_buttons.items():
            cx, cz, half_w, half_h = button["rect"]
            if abs(x - cx) <= half_w and abs(z - cz) <= half_h:
                return kind
        return None

    def set_hover(self, kind):
        """更新按钮悬停样式；汇总页退出或成功后不再响应。"""
        if not self._summary_enabled:
            kind = None
        if kind == self._hover_button:
            return
        self._hover_button = kind
        if not self._summary_enabled:
            return
        for name, button in self._summary_buttons.items():
            hovered = name == kind
            if button["primary"]:
                color = BTN_PRIMARY_HOVER if hovered else BTN_PRIMARY
                button["fill"].setColor(*color)
                button["border"].setColor(*color)
            else:
                button["fill"].setColor(
                    *(BTN_SECONDARY_HOVER if hovered else BTN_SECONDARY_FILL))
                button["border"].setColor(
                    *(BTN_SECONDARY_BORDER_HOVER if hovered
                      else BTN_SECONDARY_BORDER))
                button["label"].setColor(*(BONE if hovered else DIM))

    def show_success(self):
        """设为标定值成功：换成成功提示并压暗按钮，等待外部延时退出。"""
        self._summary_enabled = False
        self._hover_button = None
        if self._summary_ask is not None:
            self._summary_ask.setText(tr_text(self._lang, "summary_applied"))
            self._summary_ask.setColor(*ACCENT)
        for button in self._summary_buttons.values():
            button["fill"].setColor(*BTN_DISABLED)
            button["border"].setColor(*BTN_DISABLED_BORDER)
            button["label"].setColor(*BTN_DISABLED_TEXT)

    def show_save_failed(self):
        """确认写入失败时提示重试；留在汇总页，不退出。"""
        if self._summary_ask is not None:
            self._summary_ask.setText(tr_text(self._lang, "summary_ask_failed"))
            self._summary_ask.setColor(*ACCENT)
