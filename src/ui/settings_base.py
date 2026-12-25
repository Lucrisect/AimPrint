"""
settings_base
设置区公共外壳：左侧“常规 / 准星 / 关于 / 致谢”同级导航，右侧内容区由子类绘制。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from src.core.i18n import tr
from src.ui import theme
from src.ui.widgets import LinkButton, ui_font

NAV_W = 220
CONTENT_PAD = 48
ITEM_H = 44
ITEM_GAP = 8
ITEM_TOP = 124

SECTIONS = ("general", "crosshair", "about", "thanks")


class SettingsPage(QWidget):
    """设置区基类：左侧栏导航 + 右侧内容，子类只需绘制内容区。"""

    back_requested = Signal()
    section_requested = Signal(str)

    def __init__(self, active_section, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._active = active_section
        self._hover = -1

        self.back_button = LinkButton("‹ " + tr("common.back"), self, muted=True)
        self.back_button.clicked.connect(self.back_requested.emit)

    # ---------- 几何 ----------

    def _item_rect(self, index):
        return QRectF(14, ITEM_TOP + index * (ITEM_H + ITEM_GAP),
                      NAV_W - 28, ITEM_H)

    def _item_at(self, pos):
        for index in range(len(SECTIONS)):
            if self._item_rect(index).contains(pos):
                return index
        return -1

    def content_rect(self):
        """右侧内容区（不含左侧栏）。"""
        return QRectF(NAV_W, 0, max(0, self.width() - NAV_W), self.height())

    def resizeEvent(self, event):
        self.back_button.move(22, 14)
        super().resizeEvent(event)

    # ---------- 翻译 ----------

    def retranslate(self):
        self.back_button.setText("‹ " + tr("common.back"))
        self.update()

    # ---------- 绘制 ----------

    @staticmethod
    def _section_label(key):
        return tr(f"settings.{key}")

    def _paint_nav(self, painter, rect):
        painter.fillRect(QRectF(rect.left(), rect.top(), NAV_W, rect.height()), QColor(theme.BG))
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(NAV_W - 0.5, rect.top()), QPointF(NAV_W - 0.5, rect.bottom()))

        painter.setFont(ui_font(22, QFont.Weight.DemiBold, 1.2))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(28, 96), tr("settings.title"))

        for index, key in enumerate(SECTIONS):
            box = self._item_rect(index)
            active = key == self._active
            hover = index == self._hover and not active

            painter.setPen(Qt.PenStyle.NoPen)
            if active:
                painter.setBrush(QColor(255, 255, 255, 10))
                painter.drawRoundedRect(box, 10, 10)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(
                    QRectF(box.left() + 1, box.center().y() - 9, 2.5, 18), 1.2, 1.2)
            elif hover:
                painter.setBrush(QColor(255, 255, 255, 6))
                painter.drawRoundedRect(box, 10, 10)

            color = QColor(theme.ACCENT_HI if active else
                           (theme.TEXT if hover else theme.TEXT_DIM))
            center = QPointF(box.left() + 24, box.center().y())
            self._paint_nav_icon(painter, key, center, color)

            painter.setFont(ui_font(13, QFont.Weight.Medium))
            painter.setPen(color)
            painter.drawText(QRectF(box.left() + 46, box.top(), box.width() - 56, box.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                             self._section_label(key))

    @staticmethod
    def _paint_nav_icon(painter, key, center, color):
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(color, 1.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        x, y = center.x(), center.y()
        if key == "general":
            # 三条带滑块的横线，表示可调项
            for offset, knob in ((-5, 2.5), (0, -3.0), (5, 1.0)):
                painter.drawLine(QPointF(x - 8, y + offset), QPointF(x + 8, y + offset))
                painter.setBrush(QColor(theme.BG))
                painter.drawEllipse(QPointF(x + knob, y + offset), 2.2, 2.2)
                painter.setBrush(Qt.BrushStyle.NoBrush)
        elif key == "crosshair":
            # 圆环 + 四向短线 + 中心点，表示准星
            painter.drawEllipse(center, 6.4, 6.4)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                painter.drawLine(QPointF(x + dx * 8.6, y + dy * 8.6),
                                 QPointF(x + dx * 11.2, y + dy * 11.2))
            painter.setBrush(color)
            painter.drawEllipse(center, 1.3, 1.3)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        elif key == "thanks":
            # 心形，表示致谢
            path = QPainterPath()
            path.moveTo(x, y + 6.5)
            path.cubicTo(x - 10.0, y - 0.5, x - 8.0, y - 8.5, x, y - 3.5)
            path.cubicTo(x + 8.0, y - 8.5, x + 10.0, y - 0.5, x, y + 6.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        else:
            painter.drawEllipse(center, 8, 8)
            painter.drawLine(QPointF(x, y - 3.5), QPointF(x, y + 0.5))
            painter.drawPoint(QPointF(x, y + 4))

    def _paint_content_header(self, painter, area, title):
        x0 = area.left() + CONTENT_PAD
        painter.setFont(ui_font(22, QFont.Weight.DemiBold, 1.2))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, 96), title)

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, 120), QPointF(area.right() - CONTENT_PAD, 120))

    def _paint_content(self, painter, area):
        """子类实现：在右侧内容区绘制本页内容。"""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor(theme.SHELL))
        self._paint_nav(painter, rect)
        self._paint_content(painter, self.content_rect())

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5),
                                theme.RADIUS, theme.RADIUS)

    # ---------- 交互 ----------

    def mouseMoveEvent(self, event):
        hover = self._item_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.update()
        if hover >= 0 and SECTIONS[hover] != self._active:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover != -1:
            self._hover = -1
            self.update()
        self.setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._item_at(event.position())
            if index >= 0:
                key = SECTIONS[index]
                if key != self._active:
                    self.section_requested.emit(key)
                event.accept()
                return
        super().mousePressEvent(event)
