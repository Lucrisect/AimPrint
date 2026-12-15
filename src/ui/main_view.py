"""
main_view
主界面骨架：左侧导航与内容占位，暂不接任何业务逻辑。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QElapsedTimer,
                            QPointF, QRectF, Qt, QTimer, QVariantAnimation,
                            Signal)
from PySide6.QtGui import (QColor, QFont, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import QWidget

from src.core.i18n import tr
from src.ui import theme

RAIL_W = 76
STEP = 0.016
APPEAR_DUR = 0.68
# 入场不是原地淡入，而是接着启动页的镜头继续落位：整体从略放大处缩回，
# 左栏与内容区错开一点跟上，像穿出隧道后画面在眼前定住。
APPEAR_SCALE = 0.065
APPEAR_RAIL = 14.0
APPEAR_LIFT = 12.0
NAV_COUNT = 4
NAV_TOP = 92
NAV_GAP = 58
SWITCH_SHIFT = 30
SWITCH_MS = 200


class MainView(QWidget):
    """主界面：左侧竖排导航 + 中间内容区，进场时从镜头推近处落位。"""

    settings_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._t = 0.0
        self._hover_settings = False
        self._hover_nav = -1
        self._active = 0
        self._switch_anim = None
        self._switch_value = None
        self._clock = QElapsedTimer()
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self._t = 0.0
        self._clock.restart()
        self._last = 0.0
        self._timer.start(int(STEP * 1000))

    def _tick(self):
        # 跟启动页一样按真实时间走：叠加层在侧渲染时，入场时长不会被拖长
        now = self._clock.elapsed() / 1000.0
        delta = min(max(now - self._last, 0.0), 0.1)
        self._last = now
        self._t += delta
        if self._t >= APPEAR_DUR:
            self._t = APPEAR_DUR
            self._timer.stop()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        raw = min(1.0, self._t / APPEAR_DUR) if APPEAR_DUR else 1.0
        progress = raw * raw * (3.0 - 2.0 * raw)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor(theme.SHELL))

        # 镜头落位前有一段放大余量，用启动页的网格与暖光垫在下面：
        # 叠加层退场时，两页先在背景和光上接上，而不是整张画面被换掉。
        residual = 1.0 - progress
        if residual > 0.002:
            self._paint_residual(painter, rect, residual)

        focus = QPointF(rect.center().x(), rect.center().y() - 20.0)
        scale = 1.0 + APPEAR_SCALE * residual
        lift = residual
        painter.save()
        painter.setOpacity(progress)
        painter.translate(focus)
        painter.scale(scale, scale)
        painter.translate(-focus)

        # 左栏从左侧滑入，内容区稍后从下方浮上来，错开一点才有纵深。
        painter.save()
        painter.translate(-APPEAR_RAIL * lift, 0.0)
        self._paint_rail(painter, rect)
        self._paint_settings_button(painter, rect)
        painter.restore()

        painter.save()
        painter.translate(0.0, APPEAR_LIFT * lift)
        self._paint_header(painter, rect)
        self._paint_body(painter, rect)
        painter.restore()
        painter.restore()

        # 边缘细描线：不随缩放和位移走，始终贴合窗口圆角
        painter.setOpacity(progress)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5),
                                theme.RADIUS, theme.RADIUS)
        painter.setOpacity(1.0)

    @staticmethod
    def _paint_residual(painter, rect, strength):
        """启动页背景的残留：48px 网格与中心暖光，随落位一起淡出。"""
        painter.save()
        painter.setPen(QPen(QColor(255, 255, 255, int(5 * strength)), 1))
        step = 48
        x = rect.left() + step
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += step
        y = rect.top() + step
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += step

        center = QPointF(rect.center().x(), rect.center().y() - 36.0)
        gradient = QRadialGradient(center, 430.0)
        gradient.setColorAt(0.0, QColor(198, 112, 58, int(26 * strength)))
        gradient.setColorAt(0.55, QColor(198, 112, 58, int(8 * strength)))
        gradient.setColorAt(1.0, QColor(198, 112, 58, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRect(rect)
        painter.restore()

    def _nav_rect(self, index):
        """左栏顶部四个导航项的命中区。"""
        cy = NAV_TOP + index * NAV_GAP
        return QRectF(10, cy - 22, RAIL_W - 20, 44)

    def _nav_at(self, pos):
        for index in range(NAV_COUNT):
            if self._nav_rect(index).contains(pos):
                return index
        return -1

    def _paint_rail(self, painter, rect):
        painter.fillRect(QRectF(rect.left(), rect.top(), RAIL_W, rect.height()), QColor(theme.BG))
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(rect.left() + RAIL_W, rect.top()),
                         QPointF(rect.left() + RAIL_W, rect.bottom()))

        center_x = rect.left() + RAIL_W / 2.0
        for index in range(NAV_COUNT):
            cy = rect.top() + NAV_TOP + index * NAV_GAP
            active = index == self._active
            hover = index == self._hover_nav and not active
            box = self._nav_rect(index).translated(rect.left(), rect.top())
            if active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 10))
                painter.drawRoundedRect(box, 10, 10)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(QRectF(rect.left() + 14, cy - 11, 2.5, 22), 1.2, 1.2)
            elif hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 6))
                painter.drawRoundedRect(box, 10, 10)

            color = QColor(theme.ACCENT_HI if active else
                           (theme.TEXT if hover else theme.TEXT_DIM))
            painter.setPen(QPen(color, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            self._paint_icon(painter, index, QPointF(center_x, cy), color)

    def _settings_rect(self):
        """左栏底部的设置按钮命中区。"""
        return QRectF(10, self.height() - 74, RAIL_W - 20, 56)

    def _paint_settings_button(self, painter, rect):
        box = self._settings_rect()
        hover = self._hover_settings
        color = QColor(theme.ACCENT_HI if hover else theme.TEXT_DIM)

        if hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.drawRoundedRect(box, 10, 10)

        center = QPointF(box.center().x(), box.top() + 21)
        self._paint_gear(painter, center, color)

        label_font = QFont()
        label_font.setFamilies([theme.FONT_UI, "Microsoft YaHei", "Segoe UI"])
        label_font.setPixelSize(10)
        painter.setFont(label_font)
        painter.setPen(color)
        painter.drawText(QRectF(box.left(), box.top() + 35, box.width(), 16),
                         Qt.AlignmentFlag.AlignCenter, tr("nav.settings"))

    @staticmethod
    def _paint_gear(painter, center, color):
        """八齿齿轮轮廓，中心镂空。"""
        teeth = 8
        r_out, r_in, r_hole = 9.2, 6.6, 2.6
        path = QPainterPath()
        # 注意：PySide6 里在首次 moveTo 之前调用 setFillRule 会从原点拉出一条杂线，
        # 这里只描边不需要填充规则，放到建完路径之后再设置。
        for index in range(teeth):
            base = index * math.tau / teeth
            # 每个齿由两枚外缘点与两枚齿根点组成梯形，齿间由圆弧感折线衔接
            for offset, radius in ((-0.23, r_in), (-0.13, r_out),
                                   (0.13, r_out), (0.23, r_in)):
                angle = base + offset * math.tau / teeth
                point = QPointF(center.x() + math.cos(angle) * radius,
                                center.y() + math.sin(angle) * radius)
                if path.elementCount() == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
        path.closeSubpath()
        path.addEllipse(center, r_hole, r_hole)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(color, 1.25)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawPath(path)

    def _paint_icon(self, painter, index, center, color):
        x, y = center.x(), center.y()
        if index == 0:
            painter.drawEllipse(center, 8, 8)
            painter.drawEllipse(center, 2.4, 2.4)
        elif index == 1:
            painter.drawLine(QPointF(x - 9, y), QPointF(x - 3, y))
            painter.drawLine(QPointF(x + 3, y), QPointF(x + 9, y))
            painter.drawLine(QPointF(x, y - 9), QPointF(x, y - 3))
            painter.drawLine(QPointF(x, y + 3), QPointF(x, y + 9))
            painter.drawEllipse(center, 1.6, 1.6)
        elif index == 2:
            for offset, width in ((-6, 14), (0, 18), (6, 10)):
                painter.drawLine(QPointF(x - 9, y + offset), QPointF(x - 9 + width, y + offset))
        else:
            painter.drawRect(QRectF(x - 8, y - 8, 16, 16))
            painter.setBrush(color)
            painter.drawEllipse(center, 2.2, 2.2)

    def _paint_header(self, painter, rect):
        font = QFont()
        font.setFamilies([theme.FONT_UI, "Microsoft YaHei"])
        font.setPixelSize(17)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(rect.left() + RAIL_W + 34, rect.top() + 52), "AimPrint")

        small = QFont()
        small.setFamilies([theme.FONT_UI, "Microsoft YaHei"])
        small.setPixelSize(11)
        painter.setFont(small)
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(rect.left() + RAIL_W + 34, rect.top() + 74), tr("main_view.subtitle"))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(rect.left() + RAIL_W + 34, rect.top() + 96),
                         QPointF(rect.right() - 34, rect.top() + 96))

    def _paint_body(self, painter, rect):
        area = QRectF(rect.left() + RAIL_W, rect.top() + 120,
                      rect.width() - RAIL_W, rect.height() - 120)
        value = self._switch_value
        if value is None:
            self._paint_body_content(painter, area, 0.0, 1.0)
            return

        painter.save()
        painter.setClipRect(area)
        if value <= 1.0:
            t = 1.0 - (1.0 - value) ** 3
            self._paint_body_content(painter, area, -SWITCH_SHIFT * t, 1.0 - t)
        else:
            t = 1.0 - (1.0 - (value - 1.0)) ** 3
            self._paint_body_content(painter, area, SWITCH_SHIFT * (1.0 - t), t)
        painter.restore()

    def _paint_body_content(self, painter, area, dx, alpha):
        """绘制当前页面占位内容；dx 为切换位移，alpha 为切换透明度。"""
        if alpha <= 0.0:
            return
        painter.setOpacity(painter.opacity() * alpha)
        center = area.center() + QPointF(dx, 0)

        font = QFont()
        font.setFamilies([theme.FONT_UI, "Microsoft YaHei"])
        font.setPixelSize(15)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(area.left() + dx, center.y() - 26, area.width(), 24),
                         Qt.AlignmentFlag.AlignCenter, tr("main_view.placeholder_title"))

        small = QFont()
        small.setFamilies([theme.FONT_UI, "Microsoft YaHei"])
        small.setPixelSize(12)
        painter.setFont(small)
        painter.setPen(QColor(93, 99, 109))
        painter.drawText(QRectF(area.left() + dx, center.y() + 2, area.width(), 22),
                         Qt.AlignmentFlag.AlignCenter, tr("main_view.placeholder_desc"))

        painter.setPen(QPen(QColor(theme.ACCENT), 1.2))
        half = 22
        painter.drawLine(QPointF(center.x() - half, center.y() - 52),
                         QPointF(center.x() + half, center.y() - 52))

    def _switch_to(self, index):
        """切换左栏导航对应的页面：只做内容区左滑过渡，内容暂为占位。"""
        if index == self._active or index < 0 or index >= NAV_COUNT:
            return
        self._active = index
        if self._switch_anim is not None:
            self._switch_anim.stop()
            self._switch_anim = None

        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(2.0)
        anim.setDuration(SWITCH_MS * 2)
        anim.setEasingCurve(QEasingCurve.Type.Linear)
        anim.valueChanged.connect(self._on_switch_value)
        anim.finished.connect(self._finish_switch)
        self._switch_anim = anim
        self._switch_value = 0.0
        anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        self.update()

    def _on_switch_value(self, value):
        self._switch_value = float(value)
        self.update()

    def _finish_switch(self):
        self._switch_anim = None
        self._switch_value = None
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position()
        nav = self._nav_at(pos)
        hover = self._settings_rect().contains(pos)
        if nav != self._hover_nav or hover != self._hover_settings:
            self._hover_nav = nav
            self._hover_settings = hover
            interactive = hover or (nav >= 0 and nav != self._active)
            self.setCursor(Qt.CursorShape.PointingHandCursor if interactive
                           else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_settings or self._hover_nav != -1:
            self._hover_settings = False
            self._hover_nav = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._settings_rect().contains(pos):
                self.settings_requested.emit()
                event.accept()
                return
            nav = self._nav_at(pos)
            if nav >= 0:
                self._switch_to(nav)
                event.accept()
                return
        super().mousePressEvent(event)
