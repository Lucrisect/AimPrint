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

from src.calib.session import BALL_ANGLE_RADIUS, M_YAW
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
S_SUM_KICKER = 0.030
S_SUM_TITLE = 0.060
S_SUM_VERDICT = 0.072
S_SUM_DESC = 0.028
S_SUM_LABEL = 0.028
S_SUM_VALUE = 0.064
S_SUM_SMALL = 0.026
S_SUM_FOOT = 0.027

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
        self._progress_nodes = []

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
        for index, (label, value) in enumerate(rows):
            top = ROW_TOPS[index]
            self._text(label, left, y(top), S_LABEL, DIM, label_font, TextNode.ALeft)
            node = self._text(value, self._value_x, y(top), S_VALUE, BONE,
                              mono_font, TextNode.ARight, may_change=True)
            if index == 3:
                self._round_node = node

        # 12 个进度刻度：已完成、当前、未开始三种亮度
        tick_w = 15.0 * PX
        tick_gap = 5.0 * PX
        tick_y = y(306)
        for index in range(self._total):
            node = self._image((left + tick_w + index * (tick_w + tick_gap),
                                0.0, tick_y), (tick_w * 0.5, 1.0, 2.0 * PX),
                               (1.0, 1.0, 1.0, 0.3))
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

    def start_round(self, plan, round_index, total_rounds):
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

    def show_feedback(self, result, feedback_kind):
        self._show_arrow(False)
        self._set_status("done" if feedback_kind == "done" else "feedback")
        if not result.valid:
            self._set_prompt(tr_text(self._lang, "feedback_retry"),
                             tr_text(self._lang, "feedback_retry_sub"), ACCENT)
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
        sub_key = "feedback_final" if feedback_kind == "done" else "feedback_next"
        self._set_prompt(main, tr_text(self._lang, sub_key), color)
        self._update_progress(result.index, done=(feedback_kind == "done"))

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

    def show_summary(self, summary):
        self._show_arrow(False)
        self._prompt_main.hide()
        self._prompt_sub.hide()
        self._set_status("done")
        self._update_progress(self._total, done=True)
        self._clear_summary()
        self._collect_summary = True
        try:
            self._build_summary(summary)
        finally:
            self._collect_summary = False

    def _build_summary(self, summary):
        pw = 680.0 * PX
        ph = 532.0 * PX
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
        self._text(tr_text(self._lang, "summary_kicker"), 0.0, ty(50),
                   S_SUM_KICKER, ACCENT, self._label_font, TextNode.ACenter,
                   draw_order=order)
        self._text(tr_text(self._lang, "summary_title"), 0.0, ty(104),
                   S_SUM_TITLE, BONE, self._ui_font, TextNode.ACenter,
                   draw_order=order)

        has_dpi = summary.dpi is not None
        verdict_key = f"summary_{summary.verdict}_{'dpi' if has_dpi else 'sens'}"
        if summary.verdict == "match":
            verdict_key = "summary_match"
        self._text(tr_text(self._lang, verdict_key), 0.0, ty(170),
                   S_SUM_VERDICT, ACCENT, self._ui_font, TextNode.ACenter,
                   draw_order=order)
        self._text(tr_text(self._lang, f"summary_desc_{summary.verdict}"),
                   0.0, ty(208), S_SUM_DESC, DIM, self._ui_font,
                   TextNode.ACenter, draw_order=order)

        self._image((0.0, 0.0, ty(238)), (pw * 0.5 - 42.0 * PX, 1.0, 0.5 * PX),
                    EDGE, sort=_SUMMARY_SORT + 2)

        if has_dpi:
            cols = (
                (0.0 - 196.0 * PX, tr_text(self._lang, "summary_counts"),
                 f"{summary.counts360:.0f}"),
                (0.0, tr_text(self._lang, "summary_sens"),
                 _fmt_sens(summary.suggested_sens)),
                (0.0 + 196.0 * PX, tr_text(self._lang, "summary_dpi"),
                 f"{summary.suggested_dpi:.0f}"),
            )
        else:
            cols = (
                (0.0 - 120.0 * PX, tr_text(self._lang, "summary_counts"),
                 f"{summary.counts360:.0f}"),
                (0.0 + 120.0 * PX, tr_text(self._lang, "summary_sens"),
                 _fmt_sens(summary.suggested_sens)),
            )
        for cx, label, value in cols:
            self._text(label, cx, ty(282), S_SUM_LABEL, DIM,
                       self._ui_font, TextNode.ACenter, draw_order=order)
            self._text(value, cx, ty(338), S_SUM_VALUE, BONE,
                       self._mono_font, TextNode.ACenter, draw_order=order)

        row_y = 372.0
        if has_dpi and summary.cm360 is not None:
            self._text(tr_text(self._lang, "summary_cm360", cm=summary.cm360),
                       0.0, ty(row_y), S_SUM_SMALL, DIM, self._ui_font,
                       TextNode.ACenter, draw_order=order)
            row_y += 28.0

        if summary.retest:
            self._text(tr_text(self._lang, "summary_retest", ci=summary.ci_pct),
                       0.0, ty(row_y), S_SUM_SMALL, ACCENT, self._ui_font,
                       TextNode.ACenter, draw_order=order)
        else:
            self._text(tr_text(self._lang, "summary_ci", ci=summary.ci_pct),
                       0.0, ty(row_y), S_SUM_SMALL, DIM, self._ui_font,
                       TextNode.ACenter, draw_order=order)
        row_y += 28.0
        self._text(tr_text(self._lang, "summary_meta",
                           rounds=summary.total_rounds, used=summary.used_count),
                   0.0, ty(row_y), S_SUM_SMALL, FAINT, self._ui_font,
                   TextNode.ACenter, draw_order=order)
        self._text(tr_text(self._lang, "summary_footer"), 0.0, ty(ph / PX - 30.0),
                   S_SUM_FOOT, HINT, self._ui_font, TextNode.ACenter,
                   draw_order=order)
