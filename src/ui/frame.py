"""
frame
无边框窗口外壳：自绘阴影与圆角，负责拖动、关闭与页面切换。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget

from src.ui import theme


class CloseButton(QWidget):
    """右上角关闭键，自绘两条斜线，悬停时转为强调色。"""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._hover = False

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        else:
            event.ignore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(theme.ACCENT_HI if self._hover else theme.TEXT_DIM)
        pen = QPen(color, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        box = QRectF(self.rect()).adjusted(10, 10, -10, -10)
        painter.drawLine(box.topLeft(), box.bottomRight())
        painter.drawLine(box.topRight(), box.bottomLeft())


class ShellWindow(QWidget):
    """固定尺寸的无边框窗口，阴影画在四周留白里，内容区自带圆角。"""

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("AimPrint")
        self.setFixedSize(theme.WINDOW_W + theme.SHADOW * 2, theme.WINDOW_H + theme.SHADOW * 2)

        self.stack = QStackedWidget(self)
        self.stack.setStyleSheet("background: transparent;")
        self.close_button = CloseButton(self)
        self.close_button.clicked.connect(self.close)

        self._drag_offset = None
        self._layout_children()

    def body_rect(self):
        """去掉四周阴影留白后的内容区。"""
        return self.rect().adjusted(theme.SHADOW, theme.SHADOW, -theme.SHADOW, -theme.SHADOW)

    def _layout_children(self):
        body = self.body_rect()
        self.stack.setGeometry(body)
        self.close_button.move(body.right() - 58, body.top() + 18)
        self.close_button.raise_()

    def center_on_screen(self):
        screen = self.screen() or QApplication.primaryScreen()
        self.move(screen.availableGeometry().center() - self.rect().center())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        body = QRectF(self.body_rect())
        painter.setPen(Qt.PenStyle.NoPen)

        layers = 18
        for i in range(layers, 0, -1):
            alpha = int(30 * (1.0 - i / layers) ** 2.4)
            if alpha <= 0:
                continue
            painter.setBrush(QColor(0, 0, 0, alpha))
            spread = body.adjusted(i, i * 0.85, -i, -i * 0.55)
            radius = theme.RADIUS + i * 0.45
            painter.drawRoundedRect(spread, radius, radius)

        painter.setBrush(QColor(theme.SHELL))
        painter.drawRoundedRect(body, theme.RADIUS, theme.RADIUS)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawRoundedRect(body.adjusted(0.5, 0.5, -0.5, -0.5), theme.RADIUS, theme.RADIUS)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_offset = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)
