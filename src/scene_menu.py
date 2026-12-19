"""
scene_menu
3D 场景（训练场 / 标定引导）共用的 Esc 菜单：半透明遮罩 + 居中面板，
提供「继续」与「退出到主界面」两个按钮；靶场额外带一行灵敏度调节，
方便调试时不开新进程直接改 sens。
全部挂在 aspect2d，按 900 像素参考屏高等比缩放，样式与汇总面板一致。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from direct.gui.OnscreenImage import OnscreenImage
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (PNMImage, SamplerState, TextNode, Texture,
                          TransparencyAttrib)

REF_HEIGHT = 900.0
PX = 2.0 / REF_HEIGHT

ACCENT = (0.922, 0.659, 0.439, 1.0)
BONE = (0.941, 0.918, 0.878, 0.96)
DIM = (0.588, 0.616, 0.659, 0.92)
FAINT = (0.420, 0.450, 0.500, 0.80)
EDGE = (0.235, 0.270, 0.320, 0.65)

S_KICKER = 0.030
S_TITLE = 0.060
S_BUTTON = 0.032
S_HINT = 0.026
S_SENS = 0.044

# 菜单调试可调的灵敏度范围；按钮粗调 0.5，滚轮细调 0.01
SENS_MIN = 0.05
SENS_MAX = 20.0
SENS_STEP_BUTTON = 0.5
SENS_STEP_WHEEL = 0.01

BTN_PRIMARY = (0.84, 0.58, 0.36, 0.96)
BTN_PRIMARY_HOVER = (0.98, 0.72, 0.48, 1.0)
BTN_PRIMARY_TEXT = (0.045, 0.05, 0.06, 1.0)
BTN_SECONDARY_FILL = (0.12, 0.14, 0.18, 0.94)
BTN_SECONDARY_HOVER = (0.19, 0.22, 0.27, 0.98)
BTN_SECONDARY_BORDER = (0.30, 0.34, 0.40, 0.85)
BTN_SECONDARY_BORDER_HOVER = (0.58, 0.47, 0.39, 0.95)

MENU_SORT = 400  # 高于 HUD（100）与汇总面板（200）


def _white_texture():
    pnm = PNMImage(4, 4, 3)
    pnm.fill(1.0, 1.0, 1.0)
    tex = Texture("scene-menu-white")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_nearest)
    tex.setMinfilter(SamplerState.FT_nearest)
    return tex


class PauseMenu:
    """Esc 菜单：show()/hide() 切换显隐，hit() 做点击命中测试。

    传入 sens 时（靶场）显示灵敏度调节行，按钮名 sens_down / sens_up；
    不传时（标定）保持两按钮的紧凑面板。
    """

    def __init__(self, base, label_font, ui_font, tr, sens=None, counts=None):
        self._base = base
        self._label_font = label_font
        self._ui_font = ui_font or label_font
        self._tr = tr
        self._white = _white_texture()
        self._nodes = []
        self._buttons = {}
        self._visible = False
        self._hover = None
        self._sens_label = None
        self._sens_counts = None
        self._sens_cz = 0.0
        has_sens = sens is not None

        aspect = base.getAspectRatio()
        pw = 480.0 * PX
        ph = (388.0 if has_sens else 300.0) * PX
        zc = -0.005
        top = zc + ph * 0.5

        def ty(px):
            return top - px * PX

        order = MENU_SORT + 10

        # 全屏压暗遮罩
        self._image((0.0, 0.0, 0.0), (aspect, 1.0, 1.0),
                    (0.012, 0.016, 0.022, 0.72), sort=MENU_SORT)
        # 面板底与四边细线、顶部强调线
        self._image((0.0, 0.0, zc), (pw * 0.5, 1.0, ph * 0.5),
                    (0.060, 0.070, 0.090, 0.97), sort=MENU_SORT + 1)
        self._image((0.0, 0.0, top), (pw * 0.5, 1.0, 0.5 * PX), EDGE,
                    sort=MENU_SORT + 2)
        self._image((0.0, 0.0, zc - ph * 0.5), (pw * 0.5, 1.0, 0.5 * PX), EDGE,
                    sort=MENU_SORT + 2)
        self._image((-pw * 0.5, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5), EDGE,
                    sort=MENU_SORT + 2)
        self._image((pw * 0.5, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5), EDGE,
                    sort=MENU_SORT + 2)
        self._image((0.0, 0.0, top - 4.0 * PX),
                    (pw * 0.5 - 42.0 * PX, 1.0, 1.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.85),
                    sort=MENU_SORT + 2)

        title_cy = 96.0 if has_sens else 98.0
        divider_cy = 128.0 if has_sens else 132.0
        button_cy = 268.0 if has_sens else 196.0
        hint_cy = 332.0 if has_sens else 262.0

        self._text("A I M P R I N T  /  P A U S E D", 0.0, ty(42),
                   S_KICKER, ACCENT, self._label_font, TextNode.ACenter,
                   order)
        self._text(tr("menu_title"), 0.0, ty(title_cy), S_TITLE, BONE,
                   self._ui_font, TextNode.ACenter, order)
        self._image((0.0, 0.0, ty(divider_cy)),
                    (pw * 0.5 - 42.0 * PX, 1.0, 0.5 * PX),
                    EDGE, sort=MENU_SORT + 2)

        if has_sens:
            self._sens_cz = ty(178.0)
            sens_text = tr("menu_sens", sens=f"{sens:.2f}")
            self._sens_label = self._text(
                sens_text, 0.0, self._sens_cz, S_SENS, BONE,
                self._ui_font, TextNode.ACenter, order, may_change=True)
            self._center_text(self._sens_label, 0.0, self._sens_cz)
            count_text = ("—" if counts is None else f"{counts:.0f}")
            self._sens_counts = self._text(
                tr("menu_counts", counts=count_text), 0.0, ty(214),
                S_HINT, FAINT, self._ui_font, TextNode.ACenter, order,
                may_change=True)
            for kind, cx_px, content in (("sens_down", -158.0, "-"),
                                         ("sens_up", 158.0, "+")):
                self._add_button(kind, cx_px * PX, self._sens_cz,
                                 44.0, 34.0, False, content, 0.048,
                                 self._label_font)

        buttons = (
            ("resume", -106.0, True, tr("menu_resume")),
            ("exit", 106.0, False, tr("menu_exit")),
        )
        for kind, cx_px, primary, content in buttons:
            self._add_button(kind, cx_px * PX, ty(button_cy),
                             190.0, 42.0, primary, content, S_BUTTON,
                             self._ui_font)

        self._text(tr("menu_hint"), 0.0, ty(hint_cy), S_HINT, FAINT,
                   self._ui_font, TextNode.ACenter, order)
        self.hide()

    def _add_button(self, kind, cx, cz, w_px, h_px, primary, content,
                    scale, font):
        w = w_px * PX
        h = h_px * PX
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
                             (w * 0.5 + border_pad, 1.0,
                              h * 0.5 + border_pad),
                             border_color, sort=MENU_SORT + 3)
        fill = self._image((cx, 0.0, cz),
                           (w * 0.5, 1.0, h * 0.5),
                           fill_color, sort=MENU_SORT + 4)
        label = self._text(content, cx, cz, scale, label_color,
                           font, TextNode.ACenter, MENU_SORT + 10,
                           may_change=True)
        self._center_text(label, cx, cz)
        self._buttons[kind] = {
            "border": border, "fill": fill, "label": label,
            "primary": primary,
            "rect": (cx, cz, w * 0.5, h * 0.5),
        }

    def _image(self, pos, scale, color, sort):
        image = OnscreenImage(
            image=self._white,
            parent=self._base.aspect2d,
            pos=pos,
            scale=scale,
            color=color,
            sort=sort,
        )
        if len(color) > 3 and color[3] < 1.0:
            image.setTransparency(TransparencyAttrib.MAlpha)
        image.setBin("fixed", sort)
        self._nodes.append(image)
        return image

    def _text(self, content, x, z, scale, fg, font, align, draw_order,
              may_change=False):
        node = OnscreenText(
            text=content,
            parent=self._base.aspect2d,
            pos=(x, z),
            scale=scale,
            fg=fg,
            align=align,
            mayChange=may_change,
            font=font,
            drawOrder=draw_order,
        )
        self._nodes.append(node)
        return node

    @staticmethod
    def _center_text(node, cx, cz):
        bounds = node.getTightBounds()
        if not bounds:
            return
        low, high = bounds
        mid_x = (low[0] + high[0]) * 0.5
        mid_z = (low[2] + high[2]) * 0.5
        x, z = node.getPos()
        node.setPos(x + (cx - mid_x), z + (cz - mid_z))

    def set_sens(self, sens, counts=None):
        """刷新菜单里的灵敏度读数（靶场调完 ± / 滚轮后调用）。"""
        if self._sens_label is None:
            return
        self._sens_label.setText(
            self._tr("menu_sens", sens=f"{sens:.2f}"))
        self._center_text(self._sens_label, 0.0, self._sens_cz)
        if self._sens_counts is not None and counts is not None:
            self._sens_counts.setText(
                self._tr("menu_counts", counts=f"{counts:.0f}"))

    @property
    def visible(self):
        return self._visible

    def show(self):
        for node in self._nodes:
            node.show()
        self._visible = True
        self._hover = None
        self._apply_hover(None)

    def hide(self):
        for node in self._nodes:
            node.hide()
        self._visible = False
        self._hover = None

    def hit(self, x, z):
        """输入为 aspect2d 坐标，返回被点中的按钮名或 None。"""
        if not self._visible or x is None or z is None:
            return None
        for kind, button in self._buttons.items():
            cx, cz, half_w, half_h = button["rect"]
            if abs(x - cx) <= half_w and abs(z - cz) <= half_h:
                return kind
        return None

    def set_hover(self, kind):
        if not self._visible:
            kind = None
        if kind == self._hover:
            return
        self._hover = kind
        self._apply_hover(kind)

    def _apply_hover(self, kind):
        for name, button in self._buttons.items():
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
