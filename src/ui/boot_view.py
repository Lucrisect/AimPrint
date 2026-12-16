"""
boot_view
开机自检页：启动动画之后、主界面之前的一段仪式感过场。

版式照 EVA 仪表盘的启动画面重排：中间是环形同步率表（上方点阵、表内大数字与
日式小标注、右侧数值列、底部红黑警示条纹），左侧悬浮枪械线框（可拖动旋转），
右侧三块留空浮板。整页暖红橙基调，与启动页同一套色系。

枪、浮板、圆盘共处一台轻量相机：场景有深度、几何体有厚度、入场带运镜，
投影与倾角全部由 _project3 给出，不依赖 OpenGL。

进度走满后发出 finished，由 ShellWindow 用镜头前推过渡切进主界面。
点击任意处或空格可跳过，跳过只是把时间轴推到就绪段，不做硬切。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import random

import config
from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF, QRadialGradient, QTransform)
from PySide6.QtWidgets import QWidget

from src.core.i18n import tr
from src.ui import theme
from src.ui.splash import BUCKET_COLORS, BUCKET_WIDTHS, HOT, build_rifle_points
from src.ui.widgets import ui_font

STEP = 0.016
DURATION = 5.0
SKIP_TO = 4.40            # 跳过时把时间轴推到就绪段，仍然播完收尾
READY_AT = 4.40

BG_IN = (0.05, 0.62)
GUN_IN = (0.18, 1.00)
PANEL_DELAY = 0.42        # 每块板相对上一块的入场间隔
PANEL_DUR = 0.52
DISC_IN = (0.70, 1.32)
PROGRESS = (1.25, 4.40)

DISC_R = 118.0
DISC_T = 16.0             # 圆盘厚度：沿盘面法线偏移出来的侧壁
DISC_SRC = 250.0          # 表盘离屏画布的半边长，罩住点阵与右侧数值列
PANEL_W = 236
PANEL_H = 104
PANEL_GAP = 26
PANEL_T = 14.0            # 浮板厚度
MARGIN = 34

# 仪表盘的环形表是 270° 的开口表，不是整圈；开口留在正下方，放挡位与阶段名。
GAUGE_START = math.radians(225.0)
GAUGE_SPAN = math.radians(270.0)
SYNC_SEGMENTS = 30        # 粗环段数：一段 9°
FINE_SEGMENTS = 45        # 细环段数：补中间量
SYNC_DOTS = 14            # 表上方的点阵

# 轻量相机：场景先绕 Y 轴侧转、绕 X 轴俯仰，再做透视投影。
# 盘心是场景原点、y 向上、z 正向远离相机；CAM_FOCAL 与 CAM_DIST 相等时盘心处 1:1。
CAM_FOCAL = 1800.0
CAM_DIST = 1800.0
CAM_YAW_IN = math.radians(34.0)      # 入场：侧后上方
CAM_YAW_SET = math.radians(6.0)      # 稳定：接近正面
CAM_PITCH_IN = math.radians(44.0)
CAM_PITCH_SET = math.radians(38.0)
CAM_SETTLE = 1.40                    # 入场运镜时长
CAM_BREATH = math.radians(1.5)       # 稳定后的缓慢呼吸摆动

GUN_X = -250.0                       # 枪的锚点（世界坐标）
GUN_Y = -108.0                       # 略低于盘心，抵消俯仰带来的上移
GUN_Z = -180.0                       # 浮在盘面之前：z 更小，视差与近大远小更强

# 复用启动页那把枪的盒体几何，这里只取线框，不再生成粒子。
FOCAL = 3.6
DIST = 2.7
GUN_SCALE = 146.0

# EVA 仪表配色：深红黑底 + 红橙主色，绿色只留给点阵的前段
# 自检页与启动页同一套橙调：底色是暖黑，强调色取启动页的主橙，
# 高光比它亮两档，压在暗底上才有层次
C_DEEP = "#120a06"
C_RED = "#c6703a"
C_RED_HI = "#e09a5e"
C_ORANGE = "#e6a469"
C_WARM = "#f2d3ba"
C_GREEN = "#8fd479"
C_YELLOW = "#e8c25a"
C_LINE = "#2b1413"


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _ease_out(value):
    return 1.0 - (1.0 - value) ** 3


def _smooth(value):
    return value * value * (3.0 - 2.0 * value)


def _color(hex_string, alpha=255):
    color = QColor(hex_string)
    color.setAlpha(max(0, min(255, int(alpha))))
    return color


class BootView(QWidget):
    """开机自检页，进度走满后由 finished 交给主界面。"""

    finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self._t = 0.0
        self._built = False
        self._backdrop = None
        self._gun_points = []
        self._specks = []
        self._panel_faces = []
        self._done = False

        self._cam_yaw = CAM_YAW_SET
        self._cam_pitch = CAM_PITCH_SET
        self._model = None

        self._yaw = 0.0
        self._pitch = 0.0
        self._drag_from = None
        self._dragged = False
        self._paused = False

        self._clock = QElapsedTimer()
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

        self._fonts = {
            "brand": ui_font(11, QFont.Weight.DemiBold, 3.2),
            "micro": ui_font(9, QFont.Weight.Normal, 1.6),
            "tiny": ui_font(9, QFont.Weight.Medium, 1.2),
            "percent": ui_font(40, QFont.Weight.DemiBold, 0.5),
            "gear": ui_font(12, QFont.Weight.DemiBold, 0.4),
            "status": ui_font(10, QFont.Weight.Medium, 2.2),
            "foot": ui_font(11, QFont.Weight.Normal, 0.5),
            "panel_index": ui_font(9, QFont.Weight.DemiBold, 0.8),
            "panel_tag": ui_font(8, QFont.Weight.Medium, 1.5),
            "panel_title": ui_font(15, QFont.Weight.DemiBold, 0.6),
            "panel_desc": ui_font(10, QFont.Weight.Normal, 0.2),
        }
        self._mono = QFont(theme.FONT_MONO)
        self._mono.setPixelSize(9)
        self._panel_value_font = QFont(theme.FONT_MONO)
        self._panel_value_font.setPixelSize(12)
        self._panel_value_font.setWeight(QFont.Weight.DemiBold)
        self._panel_value_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        self._texts = {}
        self.refresh_texts()

    # ---------- 生命周期 ----------

    def refresh_texts(self):
        self._texts = {
            "checking": tr("boot.checking"),
            "sync": tr("boot.sync_label"),
            "stages": (tr("boot.stage_input"), tr("boot.stage_calibration"),
                       tr("boot.stage_scene")),
            "ready": tr("boot.ready"),
            "skip": tr("boot.skip_hint"),
            "offline": tr("splash.footer_offline"),
            "sequence": tr("boot.sequence"),
            "panels": (
                (tr("boot.panel_1_tag"), tr("boot.panel_1_title"),
                 tr("boot.panel_1_value"), tr("boot.panel_1_desc")),
                (tr("boot.panel_2_tag"), tr("boot.panel_2_title"),
                 tr("boot.panel_2_value"), tr("boot.panel_2_desc")),
                (tr("boot.panel_3_tag"), tr("boot.panel_3_title"),
                 tr("boot.panel_3_value"), tr("boot.panel_3_desc")),
            ),
        }
        # 浮板正面烤图里有文案，换语言后要重新烤
        if self._panel_faces:
            self._panel_faces = self._build_panel_faces()
        self.update()

    def renderer_info(self):
        """与 BootGLView 同名接口：这条路径是软件绘制。"""
        return "CPU · QPainter（软件 3D）"

    def start(self):
        self._t = 0.0
        self._done = False
        self._yaw = 0.0
        self._pitch = 0.0
        self._paused = False
        self._clock.restart()
        self._last = 0.0
        self._timer.start(int(STEP * 1000))
        self.setFocus()

    def _tick(self):
        if self._paused:
            return
        now = self._clock.elapsed() / 1000.0
        delta = min(max(now - self._last, 0.0), 0.1)
        self._last = now
        self._t += delta
        if self._t >= DURATION:
            self._t = DURATION
            self._timer.stop()
            if not self._done:
                self._done = True
                self.update()
                self.finished.emit()
                return
        self.update()

    # ---------- 交互 ----------

    def _skip(self):
        if self._t < SKIP_TO:
            self._t = SKIP_TO

    def _toggle_pause(self):
        """P 键 / 点圆盘中央的挡位牌：暂停或继续自检。走完之后不再响应。"""
        if self._done:
            return
        self._paused = not self._paused
        if not self._paused:
            # 恢复时把时间基准拉回来，否则下一帧会把暂停的那几秒一次补上
            self._last = self._clock.elapsed() / 1000.0
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.position()
            self._dragged = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_from is not None:
            delta = event.position() - self._drag_from
            if not self._dragged and (abs(delta.x()) + abs(delta.y())) > 4:
                self._dragged = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._dragged:
                self._drag_from = event.position()
                self._yaw += delta.x() * 0.012
                self._pitch = max(-0.55, min(0.55, self._pitch + delta.y() * 0.006))
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_from is not None:
            dragged = self._dragged
            self._drag_from = None
            self._dragged = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if not dragged:
                self._skip()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_P:
            self._toggle_pause()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._skip()
            event.accept()
            return
        super().keyPressEvent(event)

    # ---------- 构图 ----------

    def resizeEvent(self, event):
        self._built = False
        self._ensure_built()
        super().resizeEvent(event)

    def _disc_center(self):
        rect = QRectF(self.rect())
        return QPointF(rect.center().x(), rect.center().y() - 4)

    # ---------- 相机 ----------

    def _update_camera(self, t):
        """入场 0~1.4s 从侧后上方转到接近正面，之后叠加缓慢的呼吸摆动。

        纯三次缓出在前半段就走完九成行程，入场帧和稳定帧几乎分不出来；
        掺一点线性成分后仍是缓出，但整段运镜都看得见。
        """
        raw = _clamp(t / CAM_SETTLE)
        settle = 0.5 * raw + 0.5 * _ease_out(raw)
        self._cam_yaw = (CAM_YAW_IN + (CAM_YAW_SET - CAM_YAW_IN) * settle
                         + CAM_BREATH * math.sin(t * 0.52) * settle)
        self._cam_pitch = (CAM_PITCH_IN + (CAM_PITCH_SET - CAM_PITCH_IN) * settle
                           - CAM_BREATH * 0.7 * math.sin(t * 0.41 + 1.3) * settle)

    def _project3(self, point):
        """世界坐标 → (屏幕 x, 屏幕 y, 深度)。

        先把点绕 Y 轴 yaw、绕 X 轴 pitch 转到相机空间，再按 focal / depth 透视缩放，
        以盘心为锚落到屏幕上。枪、浮板、圆盘都走这一条，倾角与透视必然一致。
        """
        x, y, z = self._apply_model(point)
        ca, sa = math.cos(self._cam_yaw), math.sin(self._cam_yaw)
        cb, sb = math.cos(self._cam_pitch), math.sin(self._cam_pitch)
        x1 = x * ca + z * sa
        z1 = z * ca - x * sa
        y2 = y * cb - z1 * sb
        z2 = z1 * cb + y * sb
        depth = max(CAM_DIST * 0.4, CAM_DIST + z2)
        k = CAM_FOCAL / depth
        center = self._disc_center()
        return center.x() + x1 * k, center.y() - y2 * k, depth

    def _apply_model(self, point):
        """元素的自身旋转：绕自己的支点转 yaw（Y 轴）与 pitch（X 轴）。

        这一步发生在世界投影之前，所以圆盘、浮板、枪各自绕自己转，
        不会互相带动；`self._model` 为空时等于不旋转。
        """
        if self._model is None:
            return point
        pivot_x, pivot_y, yaw, pitch = self._model
        x, y, z = point[0] - pivot_x, point[1] - pivot_y, point[2]
        ca, sa = math.cos(yaw), math.sin(yaw)
        x, z = x * ca + z * sa, z * ca - x * sa
        cb, sb = math.cos(pitch), math.sin(pitch)
        y, z = y * cb - z * sb, z * cb + y * sb
        return (x + pivot_x, y + pivot_y, z)

    def _disc_spin(self, rect, t):
        """圆盘自身的摆动：往右转可以多给一点，往左只留很小幅度。

        正 yaw 把盘面转向左前方，幅度一大盘面就被压得很扁、侧壁全挡住；
        负 yaw 是转向右前方，盘缘和侧壁都露得出来。所以正向钳到 0.14 rad。
        """
        center = self._disc_center()
        # 五秒内走完一个来回：多数时间朝右，朝左只到 0.12 rad 就被钳住
        yaw = min(0.32 * math.sin(t * 1.05 - 0.6), 0.12)
        yaw += _clamp(self._yaw * 0.35, -0.45, 0.45)
        pitch = 0.07 * math.sin(t * 0.50) + _clamp(self._pitch * 0.35, -0.30, 0.30)
        return (rect.center().x() - center.x(),
                center.y() - rect.center().y(),
                yaw,
                pitch)

    @staticmethod
    def _depth_shade(depth):
        """远处压暗：深度每远一档，亮度线性掉一点，近处的元素自然更亮。"""
        return _clamp(1.0 - (depth - CAM_DIST) / (CAM_DIST * 0.9), 0.62, 1.0)

    def _plane_points(self, rect, z=0.0):
        """屏幕尺度的平面矩形 → (投影后的四角, 平均深度)，角序 tl/tr/br/bl。"""
        center = self._disc_center()
        quad, depth = QPolygonF(), 0.0
        for corner_x, corner_y in ((rect.left(), rect.top()), (rect.right(), rect.top()),
                                   (rect.right(), rect.bottom()), (rect.left(), rect.bottom())):
            px, py, pz = self._project3((corner_x - center.x(), center.y() - corner_y, z))
            quad.append(QPointF(px, py))
            depth += pz
        return quad, depth / 4.0

    def _plane_transform(self, center, half):
        """盘面的射影映射：源是屏幕尺度的平面矩形，目标是它投影后的四边形。"""
        src = QPolygonF([QPointF(center.x() - half, center.y() - half),
                         QPointF(center.x() + half, center.y() - half),
                         QPointF(center.x() + half, center.y() + half),
                         QPointF(center.x() - half, center.y() + half)])
        dst = self._plane_points(QRectF(center.x() - half, center.y() - half,
                                        half * 2, half * 2))[0]
        transform = QTransform.quadToQuad(src, dst)
        return None if transform.isIdentity() else transform

    def _circle_path(self, cx, cy, radius, z=0.0, segments=72):
        """平面上一个圆的屏幕轮廓：逐点投影后连起来，用来画盘缘高光。"""
        path = QPainterPath()
        for index in range(segments + 1):
            angle = index * math.tau / segments
            px, py, _depth = self._project3((cx + math.cos(angle) * radius,
                                             cy + math.sin(angle) * radius, z))
            if index == 0:
                path.moveTo(px, py)
            else:
                path.lineTo(px, py)
        path.closeSubpath()
        return path

    def _panel_rects(self):
        rect = QRectF(self.rect())
        center = self._disc_center()
        left = rect.right() - MARGIN - PANEL_W
        total = 3 * PANEL_H + 2 * PANEL_GAP
        top = center.y() - total / 2.0
        return [QRectF(left, top + index * (PANEL_H + PANEL_GAP), PANEL_W, PANEL_H)
                for index in range(3)]

    def _ensure_built(self):
        if self._built or self.width() < 120 or self.height() < 120:
            return
        self._built = True

        # 枪的粒子几何直接复用启动页那份：同一把步枪、同一套亮暗与配色
        self._gun_points = build_rifle_points()

        # 全息底座的漂浮微粒：位置固定，逐帧只做上下摆动，避免每帧重新随机。
        rng = random.Random(20261215)
        self._specks = [(rng.uniform(-150, 150), rng.uniform(-8, 26),
                         rng.uniform(0.0, math.tau), rng.uniform(0.6, 1.8), rng.uniform(1.0, 2.0))
                        for _ in range(40)]

        self._backdrop = self._build_backdrop()
        self._panel_faces = self._build_panel_faces()

    def _build_backdrop(self):
        """底图：深红黑底 + 红橙散景 + CRT 扫描线 + 暗角，一次烤好逐帧复用。"""
        dpr = self.devicePixelRatioF()
        canvas = QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(QColor(C_DEEP))

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())

        glow = QRadialGradient(rect.center() - QPointF(0, 16), rect.width() * 0.60)
        glow.setColorAt(0.0, QColor(158, 88, 44, 92))
        glow.setColorAt(0.48, QColor(104, 56, 28, 40))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawRect(rect)

        rng = random.Random(20261215)
        # 散景：大面积暗红斑撑景深，少数亮点当高光
        for _ in range(26):
            radius = rng.uniform(34, 96)
            center = QPointF(rng.uniform(0, rect.width()), rng.uniform(0, rect.height()))
            alpha = rng.randint(12, 30)
            bokeh = QRadialGradient(center, radius)
            bokeh.setColorAt(0.0, QColor(216, 140, 88, alpha))
            bokeh.setColorAt(0.62, QColor(166, 102, 58, max(1, alpha // 2)))
            bokeh.setColorAt(1.0, QColor(166, 102, 58, 0))
            painter.setBrush(bokeh)
            painter.drawEllipse(center, radius, radius)
        for _ in range(16):
            radius = rng.uniform(2.5, 7.0)
            center = QPointF(rng.uniform(0, rect.width()), rng.uniform(0, rect.height()))
            bokeh = QRadialGradient(center, radius * 3.0)
            bokeh.setColorAt(0.0, QColor(255, 206, 178, 52))
            bokeh.setColorAt(1.0, QColor(232, 146, 92, 0))
            painter.setBrush(bokeh)
            painter.drawEllipse(center, radius * 3.0, radius * 3.0)

        # CRT 扫描线：隔三行压一道，整页就有了仪表屏的质感
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 12))
        y = 0.0
        while y < rect.height():
            painter.drawRect(QRectF(0, y, rect.width(), 1.4))
            y += 3.0

        vignette = QRadialGradient(rect.center(), rect.width() * 0.72)
        vignette.setColorAt(0.0, QColor(0, 0, 0, 0))
        vignette.setColorAt(0.62, QColor(0, 0, 0, 56))
        vignette.setColorAt(1.0, QColor(0, 0, 0, 196))
        painter.setBrush(vignette)
        painter.drawRect(rect)
        painter.end()
        return canvas

    # ---------- 进度与阶段 ----------

    def _progress(self, t):
        """0→1 的自检进度：前段快、中段卡两拍、末段慢收，像真在逐项检查。"""
        if t < PROGRESS[0]:
            return 0.0
        k = _clamp((t - PROGRESS[0]) / (PROGRESS[1] - PROGRESS[0]))
        if k < 0.28:
            return 0.42 * _ease_out(k / 0.28)
        if k < 0.40:
            return 0.42 + 0.03 * (k - 0.28) / 0.12
        if k < 0.62:
            return 0.45 + 0.34 * _ease_out((k - 0.40) / 0.22)
        if k < 0.72:
            return 0.79 + 0.02 * (k - 0.62) / 0.10
        return _clamp(0.81 + 0.19 * _ease_out((k - 0.72) / 0.28))

    def _stage_text(self, progress):
        if progress >= 1.0:
            return self._texts["ready"]
        index = 0 if progress < 0.42 else (1 if progress < 0.81 else 2)
        return self._texts["stages"][index]

    # ---------- 绘制 ----------

    def paintEvent(self, event):
        self._ensure_built()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        t = self._t
        self._model = None
        self._paint_background(painter, rect, t)
        # 相机统一给三块内容定倾角与深度，背景、警示带与页眉仍贴着屏幕
        self._update_camera(t)
        self._paint_gun(painter, t, 1.0)
        self._paint_panels(painter, t)
        self._paint_dashboard(painter, rect, t)
        self._paint_hazard(painter, rect, t)
        self._paint_chrome(painter, rect, t)

    def _paint_background(self, painter, rect, t):
        fade = _smooth(_clamp((t - BG_IN[0]) / (BG_IN[1] - BG_IN[0])))
        painter.fillRect(rect, QColor(C_DEEP))
        if self._backdrop is not None:
            painter.setOpacity(fade)
            zoom = 1.0 + 0.05 * _smooth(_clamp(t / DURATION))
            center = rect.center()
            painter.translate(center)
            painter.scale(zoom, zoom)
            painter.translate(-center)
            painter.drawPixmap(0, 0, self._backdrop)
            painter.setOpacity(1.0)

        # 网格：红细线，开场较亮，之后压进背景
        grid_fade = fade * (0.45 + 0.55 * math.exp(-max(0.0, t - 0.6)))
        if grid_fade > 0.01:
            painter.setPen(QPen(_color(C_RED, 13 * grid_fade), 1))
            step = 56
            x = rect.left()
            while x < rect.right():
                painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
                x += step
            y = rect.top()
            while y < rect.bottom():
                painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
                y += step

        # 开场扫描线扫一遍
        sweep = _clamp((t - 0.10) / 0.75)
        if 0.0 < sweep < 1.0:
            y = rect.top() + rect.height() * _ease_out(sweep)
            band = QLinearGradient(0, y - 42, 0, y + 42)
            band.setColorAt(0.0, QColor(226, 138, 86, 0))
            band.setColorAt(0.5, QColor(236, 128, 96, 34))
            band.setColorAt(1.0, QColor(226, 138, 86, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(band)
            painter.drawRect(QRectF(rect.left(), y - 42, rect.width(), 84))
            painter.setPen(QPen(_color(C_WARM, 90 * (1.0 - sweep)), 1))
            painter.drawLine(QPointF(rect.left() + 24, y), QPointF(rect.right() - 24, y))

    def _project(self, point, yaw, pitch, center, gain):
        """枪的局部投影：模型空间 → 屏幕，center/gain 由相机在该深度的落点给出。"""
        x, y, z = point
        ca, sa = math.cos(yaw), math.sin(yaw)
        cb, sb = math.cos(pitch), math.sin(pitch)
        x1 = x * ca - z * sa
        z1 = x * sa + z * ca
        y2 = y * cb - z1 * sb
        z2 = y * sb + z1 * cb
        k = FOCAL / (DIST + z2)
        return (center.x() + x1 * k * gain,
                center.y() - y2 * k * gain,
                z2)

    def _paint_gun(self, painter, t, alpha, drift=0.0):
        """左侧悬浮枪械：和启动页同款的粒子枪，随相机摆动，拖动可旋转。"""
        appear = _smooth(_clamp((t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001 or alpha <= 0.001:
            return
        self._paint_gun_base(painter, t, alpha, drift, appear)
        self._paint_gun_particles(painter, t, alpha, drift, appear)

    def _paint_gun_base(self, painter, t, alpha=1.0, drift=0.0, appear=None):
        """全息底座与漂浮微粒：锚点跟着相机投影走。"""
        if appear is None:
            appear = _smooth(_clamp((t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001 or alpha <= 0.001 or not self._specks:
            return
        bob = 4.0 * math.sin(t * 0.9)
        anchor_x, anchor_y, depth = self._project3((GUN_X, GUN_Y, GUN_Z))
        base_x = anchor_x + drift
        base_y = anchor_y + bob + 118.0
        shade = alpha * appear * self._depth_shade(depth)

        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(C_RED, 90 * shade), 1.0))
        painter.drawEllipse(QPointF(base_x, base_y), 172.0, 24.0)
        painter.setPen(QPen(_color(C_RED_HI, 52 * shade), 1.0))
        for index in range(24):
            angle = index * math.tau / 24.0
            inner = 158.0 + (10.0 if index % 3 == 0 else 5.0)
            painter.drawLine(
                QPointF(base_x + math.cos(angle) * inner,
                        base_y + math.sin(angle) * inner * 0.14),
                QPointF(base_x + math.cos(angle) * 176.0,
                        base_y + math.sin(angle) * 176.0 * 0.14))

        painter.setBrush(_color("#e88a66", 130 * shade))
        painter.setPen(Qt.PenStyle.NoPen)
        for ox, oy, phase, speed, size in self._specks:
            lift = math.sin(t * speed + phase) * 4.0
            painter.setOpacity(alpha * appear * self._depth_shade(depth)
                               * (0.18 + 0.42 * (0.5 + 0.5 * math.sin(t * speed + phase))))
            painter.drawEllipse(QPointF(base_x + ox, base_y + oy + lift), size, size)
        painter.restore()

    def _paint_gun_particles(self, painter, t, alpha=1.0, drift=0.0, appear=None):
        """粒子枪：沿用启动页的深度分档、铜橙配色与高光核心。"""
        if not self._gun_points:
            return
        if appear is None:
            appear = _smooth(_clamp((t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001 or alpha <= 0.001:
            return

        bob = 4.0 * math.sin(t * 0.9)
        anchor_x, anchor_y, depth = self._project3((GUN_X, GUN_Y, GUN_Z))
        gain = GUN_SCALE * CAM_FOCAL / depth
        center = QPointF(anchor_x + drift, anchor_y + bob)
        # 姿态照启动页：拼装落定后只是小幅摆动，不再整圈自转，
        # 否则枪转到侧立时会缩成一根竖直的粒子柱，看不出是枪。
        settle = _smooth(_clamp((t - 0.55) / 2.0))
        yaw = -1.02 + 0.70 * settle + 0.132 * math.sin(t * 0.54) + self._yaw
        pitch = 0.22 - 0.06 * settle + 0.034 * math.sin(t * 0.35 + 1.1) + self._pitch

        # 拼装感：粒子从左往右亮出来，入场前半秒还不满整把枪
        reveal_x = -0.95 + 2.0 * _ease_out(appear)
        fade = _clamp(t / 0.28)
        shade = alpha * self._depth_shade(depth)
        left, top = -16.0, -16.0
        right, bottom = self.width() + 16.0, self.height() + 16.0

        dots = {}
        for x, y, z, tone in self._gun_points:
            if x > reveal_x:
                continue
            px, py, z2 = self._project((x, y, z), yaw, pitch, center, gain)
            if not (left < px < right and top < py < bottom):
                continue
            near = _clamp(0.5 + z2 * 0.9)
            bucket = int(near * (len(BUCKET_COLORS) - 1) + 0.5)
            level = int(_clamp(tone * fade) * 7.0 + 0.5)
            if level <= 0:
                continue
            key = (bucket, level, 1 if tone > 1.0 else 0)
            poly = dots.get(key)
            if poly is None:
                poly = QPolygonF()
                dots[key] = poly
            poly.append(QPointF(px, py))

        for (bucket, level, hot), poly in sorted(dots.items(), key=lambda item: item[0]):
            ratio = level / 7.0
            if hot:
                r, g, b = HOT
                alpha_byte = int(255 * ratio * shade)
            else:
                r, g, b, base_alpha = BUCKET_COLORS[bucket]
                alpha_byte = int(base_alpha * ratio * shade)
            if alpha_byte <= 2:
                continue
            width = BUCKET_WIDTHS[bucket] * (0.72 + 0.4 * ratio)

            # 近处粒子补一圈极淡的虚光，再压一颗硬芯，点才不是硬邦邦的圆点
            if bucket >= 4 and appear > 0.45:
                pen = QPen(QColor(r, g, b, int(alpha_byte * 0.10)), width * 2.2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawPoints(poly)

            pen = QPen(QColor(r, g, b, alpha_byte), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(poly)

            if bucket >= 4 and appear > 0.45 and ratio > 0.55:
                core = QPen(QColor(252, 240, 228, int(alpha_byte * 0.82)),
                            max(0.9, width * 0.42))
                core.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(core)
                painter.drawPoints(poly)

    def _paint_panels(self, painter, t, alpha=1.0, dx=0.0):
        """右侧三块悬浮空板：错峰滑入，之后轻微浮动；按深度远近排序，远的先画。"""
        if alpha <= 0.001:
            return
        queue = []
        for index, panel in enumerate(self._panel_rects()):
            start = PANEL_DELAY + index * 0.16
            k = _smooth(_clamp((t - start) / PANEL_DUR))
            if k <= 0.0:
                continue
            bob = 3.2 * math.sin(t * 1.05 + index * 1.7)
            rect = panel.translated((1.0 - k) * 42.0 + dx, bob)
            front, depth = self._plane_points(rect)
            queue.append((depth, index, rect, front, alpha * k))
        for depth, index, rect, front, opacity in sorted(queue, key=lambda item: -item[0]):
            self._paint_panel(painter, rect, front, depth, index, opacity)

    def _paint_panel(self, painter, rect, front, depth, index, alpha):
        """一块有厚度的浮板：四个侧面先画，正面再射影贴上去。"""
        painter.save()
        painter.setOpacity(alpha * self._depth_shade(depth))

        back = self._plane_points(rect, PANEL_T)[0]
        # 侧面：正反四角连成的四条带子，颜色比正面暗一档
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(11, 5, 6, 238))
        for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)):
            painter.drawPolygon(QPolygonF([front[a], front[b], back[b], back[a]]))
        painter.setPen(QPen(_color("#3a1713", 200), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(back)

        # 正面：静态内容烤成小图，按射影贴到投影后的四角上
        face = self._panel_faces[index] if index < len(self._panel_faces) else None
        plane = QTransform.quadToQuad(
            QPolygonF([QPointF(0, 0), QPointF(PANEL_W, 0),
                       QPointF(PANEL_W, PANEL_H), QPointF(0, PANEL_H)]), front)
        if face is not None and not plane.isIdentity():
            painter.save()
            painter.setTransform(plane, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(QPointF(0, 0), face)
            painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color("#4a201a", 235), 1.0))
        painter.drawPolygon(front)
        # 上沿与左沿来一条很淡的暖色高光，板子才“立”得起来
        painter.setPen(QPen(_color(C_ORANGE, 52), 1.0))
        painter.drawLine(front[0], front[1])
        painter.drawLine(front[0], front[3])
        painter.restore()

    def _build_panel_faces(self):
        """浮板正面烤成小图：内容静态，每帧只做一次射影贴图。"""
        dpr = self.devicePixelRatioF()
        faces = []
        for index in range(3):
            canvas = QPixmap(max(1, int(PANEL_W * dpr)), max(1, int(PANEL_H * dpr)))
            canvas.setDevicePixelRatio(dpr)
            canvas.fill(Qt.GlobalColor.transparent)
            painter = QPainter(canvas)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            rect = QRectF(0, 0, PANEL_W, PANEL_H)

            box = QPainterPath()
            box.addRoundedRect(rect, 8.0, 8.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(20, 10, 11, 208))
            painter.drawPath(box)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_color("#4a201a", 240), 1.0))
            painter.drawPath(box)

            painter.setPen(QPen(_color(C_RED, 210), 1.4))
            length = 12.0
            for corner_x, corner_y, sx, sy in ((rect.left() + 1, rect.top() + 1, 1, 1),
                                               (rect.right() - 1, rect.bottom() - 1, -1, -1)):
                painter.drawLine(QPointF(corner_x, corner_y),
                                 QPointF(corner_x + sx * length, corner_y))
                painter.drawLine(QPointF(corner_x, corner_y),
                                 QPointF(corner_x, corner_y + sy * length))

            tag, title, value, desc = self._texts["panels"][index]

            painter.setFont(self._fonts["panel_index"])
            painter.setPen(_color("#e8825a", 225))
            painter.drawText(QPointF(rect.left() + 14, rect.top() + 22), f"0{index + 1}")

            painter.setFont(self._fonts["panel_tag"])
            painter.setPen(_color("#a8573f", 215))
            painter.drawText(QRectF(rect.left() + 40, rect.top() + 11, PANEL_W - 54, 14),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, tag)

            painter.setPen(QPen(_color("#3a1715", 230), 1.0))
            painter.drawLine(QPointF(rect.left() + 14, rect.top() + 32),
                             QPointF(rect.right() - 14, rect.top() + 32))

            painter.setFont(self._fonts["panel_title"])
            painter.setPen(_color(C_WARM, 240))
            painter.drawText(QPointF(rect.left() + 14, rect.top() + 60), title)

            painter.setFont(self._panel_value_font)
            painter.setPen(_color(C_ORANGE, 230))
            painter.drawText(QRectF(rect.left() + 84, rect.top() + 38, PANEL_W - 98, 26),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, value)

            painter.setFont(self._fonts["panel_desc"])
            painter.setPen(_color("#a96652", 225))
            painter.drawText(QPointF(rect.left() + 14, rect.top() + 82), desc)

            # 底部短强调线：标题区与底部收口
            painter.setPen(QPen(_color(C_RED, 160), 1.2))
            painter.drawLine(QPointF(rect.left() + 14, rect.top() + 92),
                             QPointF(rect.left() + 44, rect.top() + 92))
            painter.end()
            faces.append(canvas)
        return faces


    @staticmethod
    def _arc(painter, center, radius, start, span):
        """按“12 点起始、顺时针”的口径画一段圆弧。

        Qt 的角度从 3 点起算、逆时针为正，这里取反号换算，调用处就不必记这套约定。
        """
        rect = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)
        painter.drawArc(rect, int(-math.degrees(start) * 16), int(-math.degrees(span) * 16))

    def _paint_dashboard(self, painter, rect, t, alpha=1.0, scale_k=1.0, progress=None):
        """中间仪表：圆盘有了厚度，正面整体射影贴到盘面上。"""
        appear = _smooth(_clamp((t - DISC_IN[0]) / (DISC_IN[1] - DISC_IN[0])))
        if appear <= 0.001 or alpha <= 0.001:
            return

        value = self._progress(t) if progress is None else progress
        center = self._disc_center()
        grow = (0.88 + 0.12 * appear) * scale_k
        self._model = self._disc_spin(
            QRectF(center.x() - DISC_R, center.y() - DISC_R, DISC_R * 2, DISC_R * 2), t)
        _px, _py, depth = self._project3((0.0, 0.0, 0.0))
        face = self._disc_face(t, value, grow)

        painter.save()
        painter.setOpacity(alpha * appear * self._depth_shade(depth))
        painter.translate(center)
        painter.scale(grow, grow)
        painter.translate(-center)
        grown = painter.transform()

        # 侧壁先画，正面盖上去，圆盘就成了有厚度的实体
        self._paint_disc_wall(painter)

        plane = self._plane_transform(center, DISC_SRC)
        if plane is not None:
            painter.setTransform(plane, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(QPointF(center.x() - DISC_SRC, center.y() - DISC_SRC), face)

        # 盘缘一条很淡的暖色高光，把圆盘从背景里勾出来
        painter.setTransform(grown)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(C_ORANGE, 70), 1.1))
        painter.drawPath(self._circle_path(0.0, 0.0, DISC_R + 2.0))
        painter.restore()
        self._model = None

    def _paint_disc_wall(self, painter):
        """沿盘面法线偏移画一圈侧壁：厚度感靠这圈暗色立面撑住。"""
        radius = DISC_R + 2.0
        segments = 48
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(segments):
            a0 = index * math.tau / segments
            a1 = (index + 1) * math.tau / segments
            front = [self._project3((math.cos(a) * radius, math.sin(a) * radius, 0.0))
                     for a in (a0, a1)]
            back = [self._project3((math.cos(a) * radius, math.sin(a) * radius, DISC_T))
                    for a in (a0, a1)]
            painter.setBrush(QColor(14, 6, 7, 236))
            painter.drawPolygon(QPolygonF([
                QPointF(front[0][0], front[0][1]), QPointF(front[1][0], front[1][1]),
                QPointF(back[1][0], back[1][1]), QPointF(back[0][0], back[0][1])]))

    def _disc_face(self, t, value, quality=1.0):
        """表盘正面画进离屏图。

        QPainter 的文字在射影矩阵下不可靠，索性整张平着画好，再连刻度、点阵一起
        用 quadToQuad 贴到盘面上，透视变形就统一了。
        """
        dpr = self.devicePixelRatioF() * max(1.0, min(2.0, quality))
        side = max(64, int(DISC_SRC * 2))
        canvas = QPixmap(max(1, int(side * dpr)), max(1, int(side * dpr)))
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(Qt.GlobalColor.transparent)

        center = self._disc_center()
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.translate(DISC_SRC - center.x(), DISC_SRC - center.y())

        self._paint_sync_dots(painter, center, value)
        self._paint_gauge(painter, center, t, value)
        self._paint_gauge_text(painter, center, value)
        self._paint_numeric_column(painter, center, t)

        # 走满时向外推一圈红光，作为“就绪”的重音
        if value >= 1.0 and t >= READY_AT:
            pulse = _clamp((t - READY_AT) / 0.7)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_color("#ffb08a", 130 * (1.0 - pulse)), 1.6))
            ring = DISC_R + 18 + 26 * pulse
            painter.drawEllipse(center, ring, ring)
        painter.end()
        return canvas


    def _paint_sync_dots(self, painter, center, value):
        """表上方的点阵：前 60% 绿、80% 前转黄、之后转红，点亮的个数就是进度。"""
        count = SYNC_DOTS
        lit = value * count
        step = 17.0
        left = center.x() - (count - 1) * step / 2.0
        y = center.y() - DISC_R - 40
        for index in range(count):
            ratio = index / (count - 1)
            if ratio < 0.6:
                color = C_GREEN
            elif ratio < 0.8:
                color = C_YELLOW
            else:
                color = C_RED_HI
            frac = _clamp(lit - index)
            if frac > 0.02:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(_color(color, 60 + 190 * frac))
                painter.drawEllipse(QPointF(left + index * step, y), 3.4, 3.4)
                glow = QRadialGradient(QPointF(left + index * step, y), 7.0)
                glow.setColorAt(0.0, _color(color, 70 * frac))
                glow.setColorAt(1.0, _color(color, 0))
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(left + index * step, y), 7.0, 7.0)
            else:
                painter.setPen(QPen(_color(C_LINE, 255), 1.0))
                painter.setBrush(QColor(0, 0, 0, 0))
                painter.drawEllipse(QPointF(left + index * step, y), 3.2, 3.2)

    def _paint_gauge(self, painter, center, t, value):
        """270° 开口分段环：粗环整段点亮，细环补中间量，未点亮轨道常驻。"""
        radius = DISC_R
        inner = radius - 16.0

        painter.setBrush(Qt.BrushStyle.NoBrush)

        # 环的内侧景深底图：圆内是“照片”，圆外是界面
        clip = QPainterPath()
        clip.addEllipse(center, inner, inner)
        painter.save()
        painter.setClipPath(clip)
        if self._backdrop is not None:
            painter.translate(center)
            painter.scale(1.55, 1.55)
            painter.translate(-center)
            painter.drawPixmap(0, 0, self._backdrop)
        painter.fillRect(QRectF(center.x() - inner, center.y() - inner,
                                inner * 2, inner * 2), QColor(12, 4, 5, 130))

        # 盘内再补几颗散景：整页背景放大后落在盘里的红斑不一定够
        for ox, oy, spread, alpha in ((-46, -34, 46, 40), (38, 28, 58, 32),
                                      (-8, 52, 34, 26), (54, -44, 26, 24)):
            bokeh = QRadialGradient(QPointF(center.x() + ox, center.y() + oy), spread)
            bokeh.setColorAt(0.0, QColor(230, 116, 84, alpha))
            bokeh.setColorAt(0.65, QColor(184, 110, 64, alpha // 2))
            bokeh.setColorAt(1.0, QColor(184, 110, 64, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bokeh)
            painter.drawEllipse(QPointF(center.x() + ox, center.y() + oy), spread, spread)

        # 盘内扫描光：一束细光缓慢上下走
        slew_y = center.y() - inner + 2 * inner * ((t * 0.42) % 1.0)
        beam = QLinearGradient(0, slew_y - 26, 0, slew_y + 26)
        beam.setColorAt(0.0, QColor(230, 110, 80, 0))
        beam.setColorAt(0.5, QColor(248, 170, 132, 28))
        beam.setColorAt(1.0, QColor(230, 110, 80, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(beam)
        painter.drawRect(QRectF(center.x() - inner, slew_y - 26, inner * 2, 52))
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color("#4a211b", 230), 1.0))
        painter.drawEllipse(center, inner, inner)
        painter.setPen(QPen(_color(C_RED, 26), 1.0))
        painter.drawEllipse(center, inner - 14, inner - 14)

        # 细环：45 段，补中间量
        fine_r = inner - 6.0
        fine_step = GAUGE_SPAN / FINE_SEGMENTS
        fine_gap = 0.022
        for index in range(FINE_SEGMENTS):
            start = GAUGE_START + index * fine_step + fine_gap / 2
            painter.setPen(QPen(_color("#45201a", 205), 2.6, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.FlatCap))
            self._arc(painter, center, fine_r, start, fine_step - fine_gap)
        lit_fine = value * FINE_SEGMENTS
        for index in range(FINE_SEGMENTS):
            frac = _clamp(lit_fine - index)
            if frac <= 0.001:
                continue
            start = GAUGE_START + index * fine_step + fine_gap / 2
            painter.setPen(QPen(_color("#e8865e", 70 + 150 * frac), 2.6,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            self._arc(painter, center, fine_r, start, (fine_step - fine_gap) * frac)

        # 粗环：30 段整段点亮，正在走的那段按比例亮
        coarse_step = GAUGE_SPAN / SYNC_SEGMENTS
        coarse_gap = 0.028
        for index in range(SYNC_SEGMENTS):
            start = GAUGE_START + index * coarse_step + coarse_gap / 2
            painter.setPen(QPen(_color("#4a201a", 220), 10.0, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.FlatCap))
            self._arc(painter, center, radius, start, coarse_step - coarse_gap)
        lit_coarse = value * SYNC_SEGMENTS
        for index in range(SYNC_SEGMENTS):
            frac = _clamp(lit_coarse - index)
            if frac <= 0.001:
                continue
            start = GAUGE_START + index * coarse_step + coarse_gap / 2
            span = (coarse_step - coarse_gap) * frac
            painter.setPen(QPen(_color(C_RED, 60 * frac), 16.0, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.FlatCap))
            self._arc(painter, center, radius, start, span)
            painter.setPen(QPen(_color("#f0a878", 100 + 120 * frac), 9.0,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            self._arc(painter, center, radius, start, span)

        # 扫描高光：与进度无关，沿粗环匀速兜圈
        sweep_angle = GAUGE_START + (t * 0.85) % GAUGE_SPAN
        painter.setPen(QPen(_color("#ffd9bd", 110), 9.0, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.FlatCap))
        self._arc(painter, center, radius, sweep_angle, 0.12)

        # 开口处的两个端点短线，表盘才像有起点和终点
        painter.setPen(QPen(_color(C_RED, 200), 1.4))
        for angle in (GAUGE_START, GAUGE_START + GAUGE_SPAN):
            painter.drawLine(
                QPointF(center.x() + math.cos(angle - math.pi / 2) * (radius - 12),
                        center.y() + math.sin(angle - math.pi / 2) * (radius - 12)),
                QPointF(center.x() + math.cos(angle - math.pi / 2) * (radius + 12),
                        center.y() + math.sin(angle - math.pi / 2) * (radius + 12)))

    def _paint_gauge_text(self, painter, center, value):
        painter.setFont(self._fonts["micro"])
        painter.setPen(_color("#b86a52", 210))
        painter.drawText(QRectF(center.x() - 90, center.y() - 74, 180, 14),
                         Qt.AlignmentFlag.AlignCenter, self._texts["sync"])

        painter.setFont(self._fonts["percent"])
        painter.setPen(_color(C_WARM, 240))
        painter.drawText(QRectF(center.x() - 90, center.y() - 48, 180, 48),
                         Qt.AlignmentFlag.AlignCenter, f"{int(round(value * 100)):d}%")

        # 挡位牌：EVA 仪表里数字下面那格 P
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(C_RED_HI, 200), 1.2))
        painter.drawRoundedRect(QRectF(center.x() - 11, center.y() + 8, 22, 20), 3.0, 3.0)
        painter.setFont(self._fonts["gear"])
        painter.setPen(_color(C_WARM, 210))
        painter.drawText(QRectF(center.x() - 11, center.y() + 8, 22, 20),
                         Qt.AlignmentFlag.AlignCenter, "P")

        painter.setFont(self._fonts["status"])
        painter.setPen(_color("#e8865e", 235))
        painter.drawText(QRectF(center.x() - 100, center.y() + 38, 200, 16),
                         Qt.AlignmentFlag.AlignCenter, self._texts["checking"])

        painter.setFont(self._fonts["tiny"])
        painter.setPen(_color("#8d5a4a", 235))
        painter.drawText(QRectF(center.x() - 100, center.y() + 58, 200, 14),
                         Qt.AlignmentFlag.AlignCenter, self._stage_text(value))

    def _paint_numeric_column(self, painter, center, t):
        """表右侧的两列小数字：像仪表上的四驱分配与水温水压。"""
        rows = ((238, 240), (256, 252), (92, 88))
        painter.setFont(self._mono)
        for index, (left_value, right_value) in enumerate(rows):
            y = center.y() - 26 + index * 22
            if index == 2:
                # 最后一行动一点：数字在跳，仪表才是活的
                left_value = int(88 + 6 * math.sin(t * 5.2))
                right_value = int(92 - 6 * math.sin(t * 4.4))
            painter.setPen(_color("#c2694c", 200))
            painter.drawText(QPointF(center.x() + 152, y), f"{left_value:3d}")
            painter.setPen(_color("#8d4433", 190))
            painter.drawText(QPointF(center.x() + 190, y), f"{right_value:3d}")

        painter.setPen(QPen(_color(C_RED, 130), 1.0))
        painter.drawLine(QPointF(center.x() + 148, center.y() - 44),
                         QPointF(center.x() + 232, center.y() - 44))

    def _paint_hazard(self, painter, rect, t):
        """底部红黑斜条纹警示带，缓慢横移；边框线压住上下两头。"""
        appear = _smooth(_clamp((t - 0.45) / 0.6))
        if appear <= 0.001:
            return
        top = rect.bottom() - 70
        height = 18
        band = QRectF(rect.left() + MARGIN, top, rect.width() - MARGIN * 2, height)

        painter.save()
        painter.setOpacity(appear)
        painter.setClipRect(band)
        painter.fillRect(band, QColor(12, 4, 5, 240))

        width = 14.0
        # 条纹周期是两倍条宽：按 2*width 取模，回绕才看不出来（按 width 会每半拍跳一次）
        shift = (t * 22.0) % (width * 2.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_color("#7a1d14", 190))
        x = band.left() - width * 2 + shift
        while x < band.right() + width * 2:
            stripe = QPolygonF([
                QPointF(x, band.top()),
                QPointF(x + width, band.top()),
                QPointF(x + width - height * 0.55, band.bottom()),
                QPointF(x - height * 0.55, band.bottom()),
            ])
            painter.drawPolygon(stripe)
            x += width * 2
        painter.setClipping(False)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color("#4a1712", 235), 1.0))
        painter.drawLine(band.topLeft(), band.topRight())
        painter.drawLine(band.bottomLeft(), band.bottomRight())
        painter.restore()

    def _paint_chrome(self, painter, rect, t, alpha=1.0):
        """页眉页脚与跳过提示：把这一页接进程序的整体版式。"""
        appear = _smooth(_clamp((t - 0.35) / 0.6))
        if appear <= 0.001 or alpha <= 0.001:
            return
        painter.setOpacity(appear * alpha)

        painter.setFont(self._fonts["brand"])
        painter.setPen(_color("#e2a184", 235))
        painter.drawText(QPointF(rect.left() + MARGIN, rect.top() + 40), "AIMPRINT")

        painter.setFont(self._fonts["micro"])
        painter.setPen(_color("#8a4436", 235))
        painter.drawText(QPointF(rect.left() + MARGIN, rect.top() + 58),
                         self._texts["sequence"])

        painter.setPen(QPen(_color(C_LINE, 255), 1.0))
        painter.drawLine(QPointF(rect.left() + MARGIN, rect.top() + 70),
                         QPointF(rect.right() - MARGIN, rect.top() + 70))

        painter.setFont(self._fonts["foot"])
        painter.setPen(_color("#7d4b40", 235))
        painter.drawText(QPointF(rect.left() + MARGIN, rect.bottom() - 26),
                         self._texts["offline"])
        version = config.APP_VERSION_PREFIX + config.APP_VERSION
        painter.drawText(QRectF(rect.right() - 200, rect.bottom() - 36, 166, 18),
                         Qt.AlignmentFlag.AlignRight, version)

        # 跳过提示：前段淡入、临近结尾淡出
        hint = _clamp((t - 0.9) / 0.4) * (1.0 - _clamp((t - 3.6) / 0.5))
        if hint > 0.01:
            painter.setFont(self._fonts["micro"])
            painter.setPen(_color("#8a4436", 210 * hint))
            painter.drawText(QRectF(rect.left(), rect.bottom() - 44, rect.width(), 16),
                             Qt.AlignmentFlag.AlignCenter, self._texts["skip"])
        painter.setOpacity(1.0)

    # ---------- 镜头前推 ----------

    def paint_push(self, painter, rect, progress):
        """从本页推进到主界面：环形表放大吞掉画面，左右两栏向两侧散开。"""
        self._ensure_built()
        p = _clamp(progress)
        acc = p ** 1.55
        center = self._disc_center()
        t = self._t
        self._update_camera(t)

        bg_out = 1.0 - _smooth(_clamp((p - 0.35) / 0.42))
        painter.save()
        painter.setOpacity(bg_out)
        if self._backdrop is not None:
            scale_bg = 1.0 + 2.4 * acc
            painter.translate(center)
            painter.scale(scale_bg, scale_bg)
            painter.translate(-center)
            painter.drawPixmap(0, 0, self._backdrop)
        painter.restore()

        gun_out = 1.0 - _smooth(_clamp((p - 0.08) / 0.42))
        if gun_out > 0.002:
            painter.save()
            self._paint_gun(painter, t, gun_out, drift=-150.0 * acc)
            painter.restore()

        panel_out = 1.0 - _smooth(_clamp((p - 0.10) / 0.46))
        if panel_out > 0.002:
            painter.save()
            self._paint_panels(painter, t, panel_out, dx=170.0 * acc)
            painter.restore()

        disc_out = 1.0 - _smooth(_clamp((p - 0.26) / 0.46))
        if disc_out > 0.002:
            painter.save()
            self._paint_dashboard(painter, rect, t, disc_out, 1.0 + 2.1 * acc)
            painter.restore()

        hazard_out = 1.0 - _smooth(_clamp((p - 0.02) / 0.30))
        if hazard_out > 0.002:
            painter.save()
            painter.setOpacity(hazard_out)
            self._paint_hazard(painter, rect, t)
            painter.restore()

        chrome_out = 1.0 - _smooth(_clamp((p - 0.02) / 0.30))
        if chrome_out > 0.002:
            self._paint_chrome(painter, rect, t, chrome_out)
            painter.setOpacity(1.0)

        bloom = math.sin(_clamp((p - 0.20) / 0.80) * math.pi) ** 1.2
        if bloom > 0.001:
            glow = QRadialGradient(center, 150.0 + 420.0 * p)
            glow.setColorAt(0.0, QColor(255, 214, 190, int(96 * bloom)))
            glow.setColorAt(0.42, QColor(232, 146, 92, int(44 * bloom)))
            glow.setColorAt(1.0, QColor(232, 146, 92, 0))
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawRect(rect)
            painter.restore()

        # 外框留到最后，与主界面的描线交接
        frame_out = 1.0 - _smooth(_clamp((p - 0.70) / 0.28))
        if frame_out > 0.002:
            painter.save()
            painter.setOpacity(frame_out)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.EDGE_HI), 1.0))
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5),
                                    theme.RADIUS, theme.RADIUS)
            painter.restore()
