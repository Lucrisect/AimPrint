"""
frame
无边框窗口外壳：自绘阴影与圆角，负责拖动、关闭与页面切换。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QPointF, QRectF,
                            Qt, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QGraphicsOpacityEffect,
                               QStackedWidget, QWidget)

from src.ui import theme

SHIFT = 30
DURATION = 200
PUSH_DURATION = 800
# 顶部标题条高度：只有这条带子可以按住拖动窗口（与各页标题 / 分隔线对齐）
DRAG_BAND_H = 96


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


class _PushTransition(QWidget):
    """镜头前推过渡：每帧调用启动页的实时渲染回调，画在其上。

    渲染方直接拿到 (painter, rect, progress)，不需要把页面截成静态图；
    底层新页面同步开始入场，推进结束后叠加层自删。
    """

    finished = Signal()

    def __init__(self, render, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._render = render
        self._progress = 0.0
        self.setGeometry(parent.rect())
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(PUSH_DURATION)
        self._anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._anim.valueChanged.connect(self._on_value)
        self._anim.finished.connect(self.finished.emit)

    def start(self):
        self._anim.start()

    def stop(self):
        self._anim.stop()

    def _on_value(self, value):
        self._progress = float(value)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)
        self._render(painter, rect, self._progress)


class _RegionTransition(QWidget):
    """局部过渡：只对页面中的一块区域做滑出滑入，其余部分露出新页面原样。

    用于设置内“常规 / 关于”切换，左侧栏不参与动画。
    """

    finished = Signal()

    def __init__(self, region, old_shot, new_shot, dx, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._region = QRectF(region)
        self._old = old_shot
        self._new = new_shot
        self._dx = dx
        self._value = 0.0
        self.setGeometry(parent.rect())
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(2.0)
        self._anim.setDuration(DURATION * 2)
        self._anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._anim.valueChanged.connect(self._on_value)
        self._anim.finished.connect(self.finished.emit)

    def start(self):
        self._anim.start()

    def stop(self):
        self._anim.stop()

    def _on_value(self, value):
        self._value = float(value)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        full = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(full, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        # 只覆盖内容区；左侧栏保持新页面的当前状态
        painter.save()
        painter.setClipRect(self._region, Qt.ClipOperation.IntersectClip)
        painter.fillRect(self._region, QColor(theme.SHELL))

        origin = self._region.topLeft()
        value = self._value
        if value <= 1.0:
            t = 1.0 - (1.0 - value) ** 3
            painter.setOpacity(1.0 - t)
            painter.drawPixmap(
                QPointF(origin.x() + self._dx * SHIFT * t, origin.y()), self._old)
        else:
            t = 1.0 - (1.0 - (value - 1.0)) ** 3
            painter.setOpacity(t)
            painter.drawPixmap(
                QPointF(origin.x() - self._dx * SHIFT * (1.0 - t), origin.y()), self._new)
        painter.restore()

        # 在内容区内补画外框细描线（只限本区域，不叠加到左侧栏的窗口边缘）
        painter.save()
        painter.setClipRect(self._region, Qt.ClipOperation.IntersectClip)
        painter.setOpacity(1.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.drawRoundedRect(full.adjusted(0.5, 0.5, -0.5, -0.5),
                                theme.RADIUS, theme.RADIUS)
        painter.restore()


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
        self._switch_anim = None
        self._switch_widgets = None
        self._region_overlay = None
        self._push_overlay = None
        self._layout_children()

    def push_page(self, widget, render):
        """切入新页面，并用实时渲染回调播放镜头前推过渡。"""
        self._stop_transition()
        self.stack.setCurrentWidget(widget)
        widget.resize(self.stack.size())
        overlay = _PushTransition(render, self.stack)
        overlay.finished.connect(lambda ov=overlay: self._drop_push_overlay(ov))
        self._push_overlay = overlay
        overlay.show()
        overlay.raise_()
        overlay.start()

    def _drop_push_overlay(self, overlay):
        if self._push_overlay is overlay:
            self._push_overlay = None
        overlay.hide()
        overlay.deleteLater()

    def set_page(self, widget, animate=True, back=False, region=None):
        """切换当前页面；默认整页播放横向滑动淡入淡出过渡。

        传入 region 时只对该区域做过渡，其余部分直接显示新页面——
        用于设置内“常规 / 关于”切换，左侧栏保持静止。窗口未显示时直接切换。
        """
        current = self.stack.currentWidget()
        if current is widget:
            return
        self._stop_transition()
        if not animate or current is None or not self.isVisible():
            self.stack.setCurrentWidget(widget)
            return

        dx = 1 if back else -1
        if region is not None:
            self._switch_region(current, widget, dx, region)
            return

        self._switch_widgets = [current, widget]

        # 阶段一：旧页滑出并淡出
        old_eff = QGraphicsOpacityEffect(current)
        current.setGraphicsEffect(old_eff)
        a1 = QVariantAnimation(current)
        a1.setDuration(DURATION)
        a1.setStartValue(0.0)
        a1.setEndValue(1.0)
        a1.setEasingCurve(QEasingCurve.Type.OutCubic)

        def slide_out(t):
            current.move(int(dx * SHIFT * t), 0)
            old_eff.setOpacity(1.0 - float(t))

        a1.valueChanged.connect(slide_out)

        # 阶段二：旧页退场完成后，新页从另一侧滑入并淡入
        def slide_in():
            new_eff = QGraphicsOpacityEffect(widget)
            widget.setGraphicsEffect(new_eff)
            widget.move(-dx * SHIFT, 0)
            new_eff.setOpacity(0.0)
            self.stack.setCurrentWidget(widget)

            a2 = QVariantAnimation(widget)
            a2.setDuration(DURATION)
            a2.setStartValue(0.0)
            a2.setEndValue(1.0)
            a2.setEasingCurve(QEasingCurve.Type.OutCubic)

            def move_in(t):
                widget.move(int(-dx * SHIFT * (1.0 - t)), 0)
                new_eff.setOpacity(float(t))

            def finish_in():
                widget.setGraphicsEffect(None)
                widget.move(0, 0)
                if self._switch_anim is a2:
                    self._switch_anim = None
                    self._switch_widgets = None

            a2.valueChanged.connect(move_in)
            a2.finished.connect(finish_in)
            a2.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
            self._switch_anim = a2

        def finish_out():
            current.setGraphicsEffect(None)
            current.move(0, 0)
            slide_in()

        a1.finished.connect(finish_out)
        a1.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        self._switch_anim = a1

    def _stop_transition(self):
        """中止正在进行的过渡：整页动画复位页面，叠加层移除。"""
        if self._push_overlay is not None:
            overlay = self._push_overlay
            self._push_overlay = None
            overlay.stop()
            overlay.hide()
            overlay.deleteLater()
        if self._region_overlay is not None:
            overlay = self._region_overlay
            self._region_overlay = None
            overlay.stop()
            overlay.hide()
            overlay.deleteLater()
        if self._switch_anim is not None:
            anim = self._switch_anim
            self._switch_anim = None
            anim.stop()
            self._reset_switch_widgets()

    def _switch_region(self, current, widget, dx, region):
        """只对 region 区域播放滑出滑入；新页面立即成为当前页，左侧栏不参与。"""
        # 隐藏页在首次切换前可能还是默认尺寸，先按当前栈尺寸布局再算区域
        widget.resize(self.stack.size())
        if callable(region):
            region = region()
        region = QRectF(region)
        rect = region.toRect()
        old_shot = current.grab(rect)
        self.stack.setCurrentWidget(widget)
        widget.resize(self.stack.size())
        new_shot = widget.grab(rect)

        overlay = _RegionTransition(region, old_shot, new_shot, dx, self.stack)
        overlay.finished.connect(lambda ov=overlay: self._drop_region_overlay(ov))
        self._region_overlay = overlay
        overlay.show()
        overlay.raise_()
        overlay.start()

    def _drop_region_overlay(self, overlay):
        if self._region_overlay is overlay:
            self._region_overlay = None
        overlay.hide()
        overlay.deleteLater()

    def _reset_switch_widgets(self):
        """动画被中止后复位受影响页面：清除透明效果与位移，避免残留。"""
        for page in self._switch_widgets or ():
            page.setGraphicsEffect(None)
            page.move(0, 0)
        self._switch_widgets = None

    def body_rect(self):
        """去掉四周阴影留白后的内容区。"""
        return self.rect().adjusted(theme.SHADOW, theme.SHADOW, -theme.SHADOW, -theme.SHADOW)

    def _layout_children(self):
        body = self.body_rect()
        self.stack.setGeometry(body)
        self.close_button.move(body.right() - 58, body.top() + 18)
        self.close_button.raise_()

    def _sync_page_sizes(self):
        """隐藏页在首次显示前尺寸可能滞后，统一对齐到栈尺寸。"""
        size = self.stack.size()
        for index in range(self.stack.count()):
            page = self.stack.widget(index)
            if page.size() != size:
                page.resize(size)

    def showEvent(self, event):
        self._sync_page_sizes()
        super().showEvent(event)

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

    def _drag_band_contains(self, pos):
        """按下位置是否在顶部标题条内：只有标题条空白处能拖窗口，内容区不拖。"""
        body = self.body_rect()
        return (body.left() <= pos.x() <= body.right()
                and body.top() <= pos.y() <= body.top() + DRAG_BAND_H)

    def mousePressEvent(self, event):
        # 子控件没接住的按下会冒泡到这里；只有落在标题条内才起拖，
        # 其余位置 ignore，避免整块界面都能把窗口拖走
        if (event.button() == Qt.MouseButton.LeftButton
                and self._drag_band_contains(event.position())):
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            self._drag_offset = None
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
