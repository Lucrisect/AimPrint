"""
click_hud
靶场「点小球」模式的 HUD 与面板：左上读数与连续进度条、右上命中状态、
底部操作提示、准星，以及开始前的数量选择面板和结束后的结果汇总面板。
全部挂在 2D 屏幕空间，排版与训练场 HUD 同一套参考像素（900 像素屏高）。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from direct.gui.OnscreenImage import OnscreenImage
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import (Geom, GeomNode, GeomTriangles, GeomVertexData,
                          GeomVertexFormat, GeomVertexWriter, PNMImage,
                          SamplerState, TextNode, Texture, TransparencyAttrib)

from src.range.clicker import CLICK_TIERS, DEFAULT_CLICK_COUNT, M_YAW
from src.range.hud import (ACCENT, BONE, CROSS_COLOR, DIM, GAP, HINT, INK,
                           PX, REACH, REF_HEIGHT, THICK)
from src.range.strings import text as tr_text

FAINT = (0.420, 0.450, 0.500, 0.80)
EDGE = (0.235, 0.270, 0.320, 0.65)

S_KICKER = 0.037
S_TITLE = 0.056
S_SUB = 0.028
S_LABEL = 0.028
S_VALUE = 0.034
S_STATUS = 0.034
S_PROMPT = 0.040
S_HINT = 0.030
S_SUM_KICKER = 0.030
S_SUM_TITLE = 0.060
S_SUM_FIT = 0.092
S_SUM_DESC = 0.030
S_SUM_LABEL = 0.028
S_SUM_VALUE = 0.054
S_SUM_SMALL = 0.026
S_SUM_ASK = 0.038
S_SUM_BUTTON = 0.032
S_SETUP_TITLE = 0.050

ROW_YS = (188.0, 214.0, 240.0, 266.0, 292.0, 318.0)
ROW_KEYS = ("row_sens", "row_counts", "row_balls", "row_shots", "row_hits",
            "row_accuracy")
BAR_Y = 352.0
BAR_W = 260.0

MARGIN = 52.0
_DRAW_ORDER = 100
_SUMMARY_SORT = 200
# 汇总面板左列分隔线半宽（参考像素）与雷达图数据层配色
SUMMARY_LEFT_HALF = 190.0 * PX
RADAR_GRID = (1.0, 1.0, 1.0, 0.13)
RADAR_FILL = (ACCENT[0], ACCENT[1], ACCENT[2], 0.20)
RADAR_LINE = (0.98, 0.72, 0.48, 0.95)

HIT_DURATION = 0.24
HIT_GAP = 13.0
HIT_REACH = 26.0

# 控件样式取自主界面设置页的分段控件（src/ui/widgets.py SegmentedControl）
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
    tex = Texture("click-hud-white")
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
    tex = Texture("click-hud-dot")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setMinfilter(SamplerState.FT_linear)
    return tex


_SHAPE_CACHE = {}


def _shape_texture(mode, width, height, radius, border_width=0.0,
                   supersample=2):
    """白色抗锯齿圆角矩形形状纹理（RGBA），用 OnscreenImage 的 color 上色。"""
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
    pnm = PNMImage(tw, th, 4)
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
    tex = Texture(f"click-hud-shape-{mode}-{tw}x{th}")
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


class _Triangles:
    """收集 2D 三角形，生成一块单色半透明几何；用于汇总面板的雷达图。"""

    def __init__(self):
        self._verts = []
        self._tris = []

    def add_triangle(self, a, b, c):
        base = len(self._verts)
        self._verts.extend((a, b, c))
        self._tris.append((base, base + 1, base + 2))

    def add_quad(self, a, b, c, d):
        base = len(self._verts)
        self._verts.extend((a, b, c, d))
        self._tris.extend(((base, base + 1, base + 2),
                           (base, base + 2, base + 3)))

    def add_segment(self, a, b, width):
        """把线段 a-b 展开成半线宽矩形，线宽以 aspect2d 单位计。"""
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz)
        if length <= 1e-9:
            return
        nx, nz = -dz / length * width * 0.5, dx / length * width * 0.5
        self.add_quad((a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz),
                      (b[0] - nx, b[1] - nz), (a[0] - nx, a[1] - nz))

    def build(self, parent, color, sort):
        vdata = GeomVertexData("radar", GeomVertexFormat.getV3(),
                               Geom.UHStatic)
        vdata.setNumRows(len(self._verts))
        writer = GeomVertexWriter(vdata, "vertex")
        for x, z in self._verts:
            writer.addData3f(x, 0.0, z)
        triangles = GeomTriangles(Geom.UHStatic)
        for i, j, k in self._tris:
            triangles.addVertices(i, j, k)
        geom = Geom(vdata)
        geom.addPrimitive(triangles)
        node = GeomNode("radar-shape")
        node.addGeom(geom)
        path = parent.attachNewNode(node)
        path.setTwoSided(True)
        path.setDepthTest(False)
        path.setDepthWrite(False)
        path.setTransparency(TransparencyAttrib.MAlpha)
        path.setColor(*color)
        path.setBin("fixed", sort)
        path.setLightOff()
        return path


class ClickHud:
    """点小球模式的全部 2D 界面：读数、准星、数量选择面板与结果汇总。"""

    def __init__(self, base, label_font, mono_font, ui_font, ui_is_cjk, lang,
                 sens=2.0, yaw=M_YAW, game=""):
        self._base = base
        self._lang = lang
        self._label_font = label_font
        self._mono_font = mono_font
        self._ui_font = ui_font or label_font
        self._ui_is_cjk = bool(ui_is_cjk)
        self._sens = float(sens)
        self._yaw = float(yaw) if yaw and yaw > 0 else M_YAW
        self._game = str(game or "")
        self._white = _white_texture()
        self._dot_tex = _dot_texture()
        self._aspect = base.getAspectRatio()
        aspect = self._aspect
        left = -aspect + MARGIN * PX
        right = aspect - MARGIN * PX
        self._left = left
        self._right = right

        # 面板收集状态必须在创建节点之前初始化
        self._collect_setup = False
        self._collect_summary = False
        self._setup_nodes = []
        self._summary_nodes = []
        self._setup_enabled = False
        self._summary_enabled = False
        self._setup_hover = None
        self._setup_choice = None
        self._setup_sens = float(sens)
        self._setup_ctrl_w = 420.0
        self._setup_seg_cz = 0.0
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
        self._summary_ask = None
        self._summary_buttons = {}
        self._hover_button = None
        self._cross_hot = False
        self._hit_at = None
        self._total = 0
        self._last_values = None

        def y(px):
            return 1.0 - px * PX

        self._y = y

        # ---------- 左上：标题与读数 ----------
        self._text(tr_text(lang, "kicker"), left, y(58), S_KICKER, ACCENT,
                   label_font, TextNode.ALeft)
        self._image((left + 105.0 * PX, 0.0, y(72)), (105.0 * PX, 1.0, 0.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.30))
        self._title = self._text(tr_text(lang, "title"), left, y(120), S_TITLE,
                                 BONE, self._ui_font, TextNode.ALeft,
                                 may_change=True)
        self._subtitle = self._text("", left, y(148), S_SUB, DIM,
                                    self._ui_font, TextNode.ALeft,
                                    may_change=True)
        self._value_x = left + 232.0 * PX
        self._values = []
        for row_y, key in zip(ROW_YS, ROW_KEYS):
            self._text(tr_text(lang, key), left, y(row_y), S_LABEL, DIM,
                       label_font, TextNode.ALeft)
            self._values.append(self._text("", self._value_x, y(row_y),
                                           S_VALUE, BONE, mono_font,
                                           TextNode.ARight, may_change=True))

        # 连续进度条：已击破 / 总数
        self._bar_bg = self._image(
            (left + BAR_W * 0.5 * PX, 0.0, y(BAR_Y)),
            (BAR_W * 0.5 * PX, 1.0, 2.0 * PX), (1.0, 1.0, 1.0, 0.14))
        self._bar_fill = self._image(
            (left + 1.0 * PX, 0.0, y(BAR_Y)), (1.0 * PX, 1.0, 2.0 * PX), ACCENT)
        self._bar_fill.hide()

        # ---------- 右上：场地标签 + 命中状态 ----------
        bay_text = tr_text(lang, "bay")
        bay_font = label_font
        if self._game:
            bay_text = f"{self._game} · {bay_text}"
            bay_font = self._ui_font
        self._text(bay_text, right, y(58), S_KICKER, DIM,
                   bay_font, TextNode.ARight)
        self._status_text = self._text("", right, y(100), S_STATUS, BONE,
                                       self._ui_font, TextNode.ARight,
                                       may_change=True)
        self._status_dot = self._image((right - 40.0 * PX, 0.0, y(94)),
                                       (3.5 * PX, 1.0, 3.5 * PX), ACCENT,
                                       texture=self._dot_tex)
        self._live_text = self._text("", right, y(130), S_SUB, DIM,
                                     self._ui_font, TextNode.ARight,
                                     may_change=True)

        # ---------- 底部提示与射击提示 ----------
        hint_font = self._ui_font if self._ui_is_cjk else label_font
        self._text(tr_text(lang, "hint"), left, y(REF_HEIGHT - 42.0), S_HINT,
                   HINT, hint_font, TextNode.ALeft)
        self._prompt_main = self._text("", 0.0, y(736), S_PROMPT, BONE,
                                       self._ui_font, TextNode.ACenter,
                                       may_change=True)
        self._prompt_sub = self._text("", 0.0, y(772), S_SUB, DIM,
                                      self._ui_font, TextNode.ACenter,
                                      may_change=True)
        self._prompt_main.hide()
        self._prompt_sub.hide()

        # ---------- 准星：四条线段 + 中心点，深色描边垫底 ----------
        self._outline = [self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), INK)
                         for _ in range(4)]
        self._bars = [self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                  CROSS_COLOR + (1.0,)) for _ in range(4)]
        self._dot = self._image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                CROSS_COLOR + (1.0,))
        self._layout_crosshair(0.0, hot=False)

    # ---------- 构建小工具 ----------

    def _text(self, content, x, z, scale, fg, font, align, may_change=False,
              draw_order=_DRAW_ORDER):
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
        if self._collect_summary:
            self._summary_nodes.append(node)
        if self._collect_setup:
            self._setup_nodes.append(node)
        return node

    def _image(self, pos, scale, color, texture=None, sort=_DRAW_ORDER):
        image = OnscreenImage(
            image=texture or self._white,
            parent=self._base.aspect2d,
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

    def _layout_crosshair(self, pulse, hot=False):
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
        color = ACCENT if (hot or pulse > 0.0) else CROSS_COLOR + (1.0,)
        for node in (*self._bars, self._dot):
            node.setColor(*color)
        dot_half = 1.0 * PX
        self._dot.setPos(0.0, 0.0, 0.0)
        self._dot.setScale(dot_half, 1.0, dot_half)

    def set_crosshair_hot(self, hot):
        hot = bool(hot)
        if hot == self._cross_hot:
            return
        self._cross_hot = hot
        self._refresh_crosshair(0.0)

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

    def _refresh_crosshair(self, pulse):
        self._layout_crosshair(pulse, hot=self._cross_hot)

    def update(self, now):
        if self._hit_at is None:
            return
        k = (now - self._hit_at) / HIT_DURATION
        if k >= 1.0:
            self._hit_at = None
            self._layout_crosshair(0.0, hot=self._cross_hot)
            return
        if k < 0.30:
            u = k / 0.30
            pulse = 1.0 - (1.0 - u) ** 2
        else:
            u = (k - 0.30) / 0.70
            pulse = 1.0 - u * u * (3.0 - 2.0 * u)
        self._layout_crosshair(pulse, hot=self._cross_hot)

    # ---------- 读数与状态 ----------

    def _set_status(self, key):
        content = tr_text(self._lang, "status_" + key)
        self._status_text.setText(content)
        width = _text_width(content, self._ui_font, S_STATUS)
        self._status_dot.setPos(self._right - width - 14.0 * PX, 0.0,
                                self._y(94))

    def _set_prompt(self, visible):
        if visible:
            self._prompt_main.show()
            self._prompt_sub.show()
        else:
            self._prompt_main.hide()
            self._prompt_sub.hide()

    def _set_values(self, values):
        if self._last_values == values:
            return
        self._last_values = values
        for node, value in zip(self._values, values):
            node.setText(value)

    def _update_bar(self, cleared):
        if self._total <= 0:
            frac = 0.0
        else:
            frac = max(0.0, min(1.0, cleared / float(self._total)))
        if frac <= 0.0:
            self._bar_fill.hide()
            return
        width = max(2.0, BAR_W * frac)
        self._bar_fill.show()
        self._bar_fill.setPos(self._left + width * 0.5 * PX, 0.0,
                              self._y(BAR_Y))
        self._bar_fill.setScale(width * 0.5 * PX, 1.0, 2.0 * PX)

    def update_sens(self, sens):
        """菜单调试改灵敏度：同步开始面板的读数与灵敏度说明。"""
        sens = float(sens)
        self._sens = sens
        self._setup_sens = sens
        if not self._setup_enabled:
            return
        self._last_values = None
        self._set_values((
            _fmt_sens(sens),
            f"{360.0 / (sens * self._yaw):.0f}",
            f"00 / {self._total:02d}",
            "0",
            "0",
            "--",
        ))
        self._refresh_setup()

    def start_run(self, total, sens, bullet_speed, counts_per_360):
        """开始一轮点小球：重置读数、进度条与提示。"""
        self._total = int(total)
        self._sens = float(sens)
        self._hit_at = None
        self._cross_hot = False
        self._title.setText(tr_text(self._lang, "title"))
        subtitle = tr_text(self._lang, "subtitle", total=self._total)
        if self._game:
            subtitle = f"{self._game} · {subtitle}"
        self._subtitle.setText(subtitle)
        self._last_values = None
        self._set_values((
            _fmt_sens(sens),
            f"{counts_per_360:.0f}",
            f"00 / {self._total:02d}",
            "0",
            "0",
            "--",
        ))
        self._update_bar(0)
        self._prompt_main.setText(tr_text(self._lang, "prompt"))
        self._prompt_sub.setText(tr_text(self._lang, "prompt_sub",
                                         total=self._total))
        self._set_prompt(True)
        self._set_status("ready")
        self._live_text.setText(tr_text(self._lang, "live_ready",
                                        total=self._total))
        self._refresh_crosshair(0.0)

    def shot(self, hit, session, counts_per_360):
        """每枪之后刷新读数、进度条、状态字与实时命中率。"""
        cleared = session.hits
        shots = session.shots
        acc = 100.0 * cleared / shots if shots > 0 else 0.0
        self._last_values = None
        self._set_values((
            _fmt_sens(session.sens),
            f"{counts_per_360:.0f}",
            f"{cleared:02d} / {self._total:02d}",
            f"{shots}",
            f"{cleared}",
            f"{acc:.0f}%",
        ))
        if hit:
            self._update_bar(cleared)
            self._set_status("done" if session.state == "done" else "hit")
        else:
            self._set_status("miss")
        self._live_text.setText(tr_text(self._lang, "live", hits=cleared,
                                        shots=shots, acc=f"{acc:.0f}"))

    # ---------- 数量选择面板 ----------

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
        self._setup_choice = None

    def show_setup(self, count, sens):
        """开始前的数量选择面板：15 / 35 / 50 颗。"""
        self._clear_summary()
        self._clear_setup()
        if count not in CLICK_TIERS:
            count = DEFAULT_CLICK_COUNT
        self._setup_choice = count
        self._setup_sens = float(sens)
        self._setup_enabled = True
        self._total = int(count)
        self._set_prompt(False)
        self._set_status("ready")
        self._live_text.setText(tr_text(self._lang, "live_ready", total=count))
        self._last_values = None
        self._set_values((
            _fmt_sens(sens),
            f"{360.0 / (sens * self._yaw):.0f}",
            f"00 / {int(count):02d}",
            "0",
            "0",
            "--",
        ))
        self._update_bar(0)
        self._collect_setup = True
        try:
            self._build_setup()
        finally:
            self._collect_setup = False
        index = CLICK_TIERS.index(count)
        self._setup_ind_target = self._setup_seg_x(index)
        self._setup_ind_x = self._setup_ind_target
        self._setup_anim_last = None
        self._move_setup_indicator(self._setup_ind_x)
        self._refresh_setup()

    def _setup_seg_x(self, index):
        count = float(len(CLICK_TIERS))
        inner = (self._setup_ctrl_w - 2.0 * CTRL_PAD) / count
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
        self._image((0.0, 0.0, zc - ph * 0.5 * PX),
                    (pw * 0.5 * PX, 1.0, 0.5 * PX), border, sort=base + 2)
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

        self._setup_ctrl_w = 420.0
        ctrl_cy = 214.0
        cz = ty(ctrl_cy)
        self._setup_seg_cz = cz
        self._shape(0.0, cz, self._setup_ctrl_w, CTRL_H, "fill", CTRL_RADIUS,
                    CTRL_FILL, sort=base + 3)
        self._shape(0.0, cz, self._setup_ctrl_w, CTRL_H, "border",
                    CTRL_RADIUS, CTRL_EDGE, CTRL_BORDER_W, sort=base + 4)
        seg_w = (self._setup_ctrl_w - 2.0 * CTRL_PAD) / float(len(CLICK_TIERS))
        for index, key in enumerate(CLICK_TIERS):
            cx = self._setup_seg_x(index)
            hover = self._shape(cx, cz, seg_w - 4.0, CTRL_SEG_H - 4.0, "fill",
                                CTRL_SEG_RADIUS, CTRL_FILL_HOVER,
                                sort=base + 7)
            hover.hide()
            self._setup_hover_nodes[key] = hover
            label = self._text(
                tr_text(self._lang, f"setup_{key}"), cx, cz,
                S_SUM_BUTTON, CTRL_TEXT_DIM, self._ui_font, TextNode.ACenter,
                may_change=True, draw_order=order)
            self._center_text(label, cx, cz)
            self._setup_labels[key] = label
            self._setup_segments[key] = (cx, cz, seg_w * 0.5 * PX,
                                         CTRL_SEG_H * 0.5 * PX)
        ind_fill = self._shape(0.0, cz, seg_w, CTRL_SEG_H, "fill",
                               CTRL_SEG_RADIUS, CTRL_FILL_ACTIVE,
                               sort=base + 5)
        ind_border = self._shape(0.0, cz, seg_w, CTRL_SEG_H, "border",
                                 CTRL_SEG_RADIUS, CTRL_ACCENT, CTRL_BORDER_W,
                                 sort=base + 6)
        self._setup_indicator = [ind_fill, ind_border]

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
        if not self._setup_enabled:
            return
        choice = self._setup_choice
        if self._setup_desc_node is not None:
            desc = tr_text(self._lang, "setup_desc",
                           sens=_fmt_sens(self._setup_sens))
            if self._game:
                desc = f"{self._game} · {desc}"
            self._setup_desc_node.setText(desc)
        hover = self._setup_hover
        for key, label in self._setup_labels.items():
            if key == choice:
                color = CTRL_ACCENT_HI
            elif key == hover:
                color = CTRL_TEXT
            else:
                color = CTRL_TEXT_DIM
            label.setColor(*color)
            node = self._setup_hover_nodes.get(key)
            if node is not None:
                if key == hover and key != choice:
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

    def select_setup(self, count):
        if not self._setup_enabled or count not in CLICK_TIERS:
            return
        if count == self._setup_choice:
            return
        self._setup_choice = count
        index = CLICK_TIERS.index(count)
        self._setup_ind_target = self._setup_seg_x(index)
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
        """面板命中测试：返回球数档位、'start' 或 None。"""
        if not self._setup_enabled or x is None or z is None:
            return None
        for key in CLICK_TIERS:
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

    # ---------- 结果汇总面板 ----------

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

    def show_summary(self, click):
        """全部击破后的结果面板：适配百分比、关键读数与重试/退出按钮。"""
        self._set_prompt(False)
        self._set_status("done")
        self._update_bar(self._total)
        self._clear_summary()
        self._collect_summary = True
        self._summary_enabled = True
        try:
            self._build_summary(click)
        finally:
            self._collect_summary = False

    def _build_summary(self, click):
        pw_px = 900.0
        ph_px = 600.0
        pw = pw_px * PX
        ph = ph_px * PX
        zc = 0.0
        top = zc + ph * 0.5
        self._image((0.0, 0.0, 0.0), (self._aspect, 1.0, 1.0),
                    (0.012, 0.016, 0.022, 0.80), sort=_SUMMARY_SORT)
        self._image((0.0, 0.0, zc), (pw * 0.5, 1.0, ph * 0.5),
                    (0.060, 0.070, 0.090, 0.97), sort=_SUMMARY_SORT + 1)
        border = (0.22, 0.25, 0.30, 0.75)
        self._image((0.0, 0.0, top), (pw * 0.5, 1.0, 0.5 * PX), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((0.0, 0.0, zc - ph * 0.5), (pw * 0.5, 1.0, 0.5 * PX),
                    border, sort=_SUMMARY_SORT + 2)
        self._image((-pw * 0.5, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((pw * 0.5, 0.0, zc), (0.5 * PX, 1.0, ph * 0.5), border,
                    sort=_SUMMARY_SORT + 2)
        self._image((0.0, 0.0, top - 4.0 * PX),
                    (pw * 0.5 - 46.0 * PX, 1.0, 1.5 * PX),
                    (ACCENT[0], ACCENT[1], ACCENT[2], 0.85),
                    sort=_SUMMARY_SORT + 2)

        def ty(px):
            return top - px * PX

        order = _SUMMARY_SORT + 10
        left_cx = -215.0 * PX
        right_cx = 215.0 * PX

        self._text(tr_text(self._lang, "summary_kicker"), 0.0, ty(40),
                   S_SUM_KICKER, ACCENT, self._label_font, TextNode.ACenter,
                   draw_order=order)
        self._text(tr_text(self._lang, "summary_title"), 0.0, ty(86),
                   S_SUM_TITLE, BONE, self._ui_font, TextNode.ACenter,
                   draw_order=order)

        # ----- 左列：适配百分比、关键读数与灵敏度 -----
        self._text(tr_text(self._lang, "summary_label"), left_cx, ty(130),
                   S_SUM_LABEL, DIM, self._ui_font, TextNode.ACenter,
                   draw_order=order)
        fit_color = ACCENT if click.verdict in ("excellent", "good") else BONE
        self._text(f"{click.fit_pct:.0f}%", left_cx, ty(196), S_SUM_FIT,
                   fit_color, self._mono_font, TextNode.ACenter,
                   draw_order=order)
        self._text(tr_text(self._lang, f"summary_verdict_{click.verdict}"),
                   left_cx, ty(232), S_SUM_DESC, DIM, self._ui_font,
                   TextNode.ACenter, draw_order=order)
        self._image((left_cx, 0.0, ty(258)),
                    (SUMMARY_LEFT_HALF, 1.0, 0.5 * PX),
                    EDGE, sort=_SUMMARY_SORT + 2)

        acc = f"{click.accuracy * 100.0:.1f}"
        cols = (
            (left_cx - 128.0 * PX, tr_text(self._lang, "summary_col_cleared"),
             f"{click.hits} / {click.balls}"),
            (left_cx, tr_text(self._lang, "summary_col_shots"),
             f"{click.shots}"),
            (left_cx + 128.0 * PX, tr_text(self._lang, "summary_col_accuracy"),
             f"{acc}%"),
        )
        for cx, label, value in cols:
            self._text(label, cx, ty(290), S_SUM_LABEL, DIM, self._ui_font,
                       TextNode.ACenter, draw_order=order)
            self._text(value, cx, ty(338), S_SUM_VALUE, BONE,
                       self._mono_font, TextNode.ACenter, draw_order=order)

        one = f"{click.one_tap_rate * 100.0:.0f}"
        path = f"{click.directness * 100.0:.0f}"
        pace = f"{click.pace_score * 100.0:.0f}"
        self._text(tr_text(self._lang, "summary_line", one=one, path=path,
                           pace=pace, avg=click.avg_time),
                   left_cx, ty(382), S_SUM_SMALL, DIM, self._ui_font,
                   TextNode.ACenter, draw_order=order)

        self._image((left_cx, 0.0, ty(408)),
                    (SUMMARY_LEFT_HALF, 1.0, 0.5 * PX),
                    EDGE, sort=_SUMMARY_SORT + 2)

        counts = 360.0 / (click.sens * self._yaw)
        summary_sens = tr_text(self._lang, "summary_sens",
                               sens=_fmt_sens(click.sens),
                               counts=f"{counts:.0f}")
        if self._game:
            summary_sens = f"{self._game} · {summary_sens}"
        self._text(summary_sens, left_cx, ty(438), S_SUM_SMALL, FAINT,
                   self._ui_font, TextNode.ACenter, draw_order=order)

        # ----- 右列：六轴属性雷达图 -----
        self._text(tr_text(self._lang, "summary_radar_label"), right_cx,
                   ty(130), S_SUM_LABEL, ACCENT, self._ui_font,
                   TextNode.ACenter, draw_order=order)
        axes = (
            ("summary_axis_fit", click.fit_pct / 100.0),
            ("summary_axis_accuracy", click.accuracy_score),
            ("summary_axis_one_tap", click.one_tap_score),
            ("summary_axis_pace", click.pace_score),
            ("summary_axis_path", click.directness_score),
            ("summary_axis_reaction", click.reaction_score),
        )
        self._build_radar(right_cx, ty(300), 104.0 * PX, axes)
        reaction = ("—" if click.avg_reaction is None
                    else f"{click.avg_reaction:.2f}s")
        self._text(tr_text(self._lang, "summary_reaction", reaction=reaction),
                   right_cx, ty(462), S_SUM_SMALL, FAINT, self._ui_font,
                   TextNode.ACenter, draw_order=order)

        # ----- 底部：询问与按钮 -----
        self._summary_ask = self._text(
            tr_text(self._lang, "summary_ask"), 0.0, ty(ph_px - 104.0),
            S_SUM_ASK, BONE, self._ui_font, TextNode.ACenter,
            may_change=True, draw_order=order)

        button_h = 40.0 * PX
        button_w = 210.0 * PX
        button_cy = ph_px - 56.0
        buttons = (
            ("retry", -115.0, True, "button_retry"),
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

    def _build_radar(self, cx, cz, radius, axes):
        """六轴属性雷达：网格 / 填充 / 描边 / 顶点四层三角形加轴标签。"""
        count = len(axes)
        angles = [math.pi * 0.5 - i * 2.0 * math.pi / count
                  for i in range(count)]

        def point(index, frac):
            return (cx + math.cos(angles[index]) * radius * frac,
                    cz + math.sin(angles[index]) * radius * frac)

        grid = _Triangles()
        for frac in (1.0, 0.5):
            for index in range(count):
                grid.add_segment(point(index, frac),
                                 point((index + 1) % count, frac), 1.0 * PX)
        for index in range(count):
            grid.add_segment((cx, cz), point(index, 1.0), 1.0 * PX)
        self._summary_nodes.append(
            grid.build(self._base.aspect2d, RADAR_GRID, _SUMMARY_SORT + 5))

        fill = _Triangles()
        for index in range(count):
            fill.add_triangle((cx, cz), point(index, axes[index][1]),
                              point((index + 1) % count,
                                    axes[(index + 1) % count][1]))
        self._summary_nodes.append(
            fill.build(self._base.aspect2d, RADAR_FILL, _SUMMARY_SORT + 5))

        outline = _Triangles()
        for index in range(count):
            outline.add_segment(point(index, axes[index][1]),
                                point((index + 1) % count,
                                      axes[(index + 1) % count][1]),
                                1.8 * PX)
        self._summary_nodes.append(
            outline.build(self._base.aspect2d, RADAR_LINE, _SUMMARY_SORT + 6))

        dots = _Triangles()
        half = 2.4 * PX
        for index, (_key, frac) in enumerate(axes):
            x, z = point(index, frac)
            dots.add_quad((x - half, z + half), (x + half, z + half),
                          (x + half, z - half), (x - half, z - half))
        self._summary_nodes.append(
            dots.build(self._base.aspect2d, RADAR_LINE, _SUMMARY_SORT + 6))

        for index, (key, frac) in enumerate(axes):
            lx, lz = point(index, 1.0)
            cos_a, sin_a = math.cos(angles[index]), math.sin(angles[index])
            gap = 17.0 * PX
            x = lx + cos_a * gap
            z = lz + sin_a * gap - 4.0 * PX
            if cos_a > 0.25:
                align = TextNode.ALeft
            elif cos_a < -0.25:
                align = TextNode.ARight
            else:
                align = TextNode.ACenter
            label = f"{tr_text(self._lang, key)} {frac * 100.0:.0f}"
            self._text(label, x, z, S_SUM_SMALL, DIM, self._ui_font, align,
                       draw_order=_SUMMARY_SORT + 10)

    def _center_text(self, node, cx, cz):
        """把文字实际字形包围盒的中心对齐到 (cx, cz)。"""
        bounds = node.getTightBounds()
        if not bounds:
            return
        low, high = bounds
        mid_x = (low[0] + high[0]) * 0.5
        mid_z = (low[2] + high[2]) * 0.5
        x, z = node.getPos()
        node.setPos(x + (cx - mid_x), z + (cz - mid_z))

    def has_button(self, kind):
        return self._summary_enabled and kind in self._summary_buttons

    def hit_button(self, x, z):
        if not self._summary_enabled or x is None or z is None:
            return None
        for kind, button in self._summary_buttons.items():
            cx, cz, half_w, half_h = button["rect"]
            if abs(x - cx) <= half_w and abs(z - cz) <= half_h:
                return kind
        return None

    def set_hover(self, kind):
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
