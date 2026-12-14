"""
main_view
主界面骨架：左侧导航与内容占位，暂不接任何业务逻辑。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from src.core.i18n import tr
from src.ui import theme

RAIL_W = 76
STEP = 0.016
APPEAR_DUR = 0.6


def _ease_out(value):
    return 1.0 - (1.0 - value) ** 3


class MainView(QWidget):
    """主界面：左侧竖排导航 + 中间内容区，进场时整体淡入上浮。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self._t = 0.0
        self._timer.start(int(STEP * 1000))

    def _tick(self):
        self._t += STEP
        if self._t >= APPEAR_DUR:
            self._t = APPEAR_DUR
            self._timer.stop()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        progress = _ease_out(min(1.0, self._t / APPEAR_DUR)) if APPEAR_DUR else 1.0
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor(theme.SHELL))
        painter.setOpacity(progress)
        painter.translate(0, (1.0 - progress) * 10.0)

        self._paint_rail(painter, rect)
        self._paint_header(painter, rect)
        self._paint_body(painter, rect)

        # 边缘细描线：最后绘制以免被导航栏盖住，撤销上浮使其贴合窗口圆角
        painter.translate(0, -(1.0 - progress) * 10.0)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5),
                                theme.RADIUS, theme.RADIUS)

        painter.setOpacity(1.0)

    def _paint_rail(self, painter, rect):
        painter.fillRect(QRectF(rect.left(), rect.top(), RAIL_W, rect.height()), QColor(theme.BG))
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(rect.left() + RAIL_W, rect.top()),
                         QPointF(rect.left() + RAIL_W, rect.bottom()))

        center_x = rect.left() + RAIL_W / 2.0
        top = rect.top() + 92
        gap = 58

        for index in range(4):
            cy = top + index * gap
            active = index == 0
            color = QColor(theme.ACCENT_HI) if active else QColor(theme.TEXT_DIM)
            painter.setPen(QPen(color, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            self._paint_icon(painter, index, QPointF(center_x, cy), color)
            if active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(QRectF(rect.left() + 14, cy - 11, 2.5, 22), 1.2, 1.2)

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
        center = area.center()

        font = QFont()
        font.setFamilies([theme.FONT_UI, "Microsoft YaHei"])
        font.setPixelSize(15)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(area.left(), center.y() - 26, area.width(), 24),
                         Qt.AlignmentFlag.AlignCenter, tr("main_view.placeholder_title"))

        small = QFont()
        small.setFamilies([theme.FONT_UI, "Microsoft YaHei"])
        small.setPixelSize(12)
        painter.setFont(small)
        painter.setPen(QColor(93, 99, 109))
        painter.drawText(QRectF(area.left(), center.y() + 2, area.width(), 22),
                         Qt.AlignmentFlag.AlignCenter, tr("main_view.placeholder_desc"))

        painter.setPen(QPen(QColor(theme.ACCENT), 1.2))
        half = 22
        painter.drawLine(QPointF(center.x() - half, center.y() - 52), QPointF(center.x() + half, center.y() - 52))
