"""
widgets
设置页与关于页共用的小控件：行按钮（选项/操作）与文字链接按钮。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QPointF, QRectF,
                            Qt, QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import QMenu, QWidget

from src.ui import theme


def ui_font(size, weight=QFont.Weight.Normal, spacing=0.0):
    """界面统一字体：字号、字重与字距。"""
    font = QFont()
    font.setFamilies([theme.FONT_UI, "Microsoft YaHei", "Segoe UI"])
    font.setPixelSize(size)
    font.setWeight(weight)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


_font = ui_font


class RowButton(QWidget):
    """圆角行按钮：可作语言选项（带选中点）、带箭头的入口或强调操作按钮。"""

    clicked = Signal()

    def __init__(self, text="", parent=None, *, arrow=False, check=False,
                 accent=False, center=False, star=False):
        super().__init__(parent)
        self._text = text
        self._arrow = arrow
        self._check = check
        self._accent = accent
        self._center = center
        self._star = star
        self._selected = False
        self._hover = False
        self._pressed = False
        self.setFixedHeight(46)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def setText(self, text):
        self._text = text
        self.update()

    def setSelected(self, selected):
        self._selected = bool(selected)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self._pressed = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self.update()
        if was_pressed and event.button() == Qt.MouseButton.LeftButton:
            if QRectF(self.rect()).contains(event.position()):
                self.clicked.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        enabled = self.isEnabled()

        if not enabled:
            border = QColor(theme.EDGE)
            fill = QColor(255, 255, 255, 4)
            text_color = QColor(theme.TEXT_DIM)
        elif self._accent:
            border = QColor(theme.ACCENT_HI if self._hover else theme.ACCENT)
            fill = QColor(198, 112, 58, 26 if self._hover or self._pressed else 12)
            text_color = QColor(theme.ACCENT_HI)
        elif self._selected or self._hover:
            border = QColor(theme.ACCENT_HI if self._hover else theme.ACCENT)
            fill = QColor(255, 255, 255, 10 if self._hover else 6)
            text_color = QColor(theme.ACCENT_HI if self._hover else theme.TEXT)
        else:
            border = QColor(theme.EDGE_HI)
            fill = QColor(255, 255, 255, 4)
            text_color = QColor(theme.TEXT)

        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 10, 10)

        left_pad = 18
        if self._star:
            star_color = (QColor(theme.TEXT_DIM) if not enabled else
                          QColor(theme.ACCENT_HI if (self._hover or self._accent)
                                 else theme.ACCENT))
            cx, cy = rect.left() + 23.0, rect.center().y()
            path = QPainterPath()
            for index in range(10):
                radius = 7.2 if index % 2 == 0 else 3.1
                angle = -math.pi / 2 + index * math.pi / 5
                point = QPointF(cx + math.cos(angle) * radius,
                                cy + math.sin(angle) * radius)
                if index == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
            path.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(star_color)
            painter.drawPath(path)
            left_pad = 42

        font = _font(13, QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(text_color)
        right_pad = 44 if (self._check or self._arrow) else 18
        if self._center and not self._star:
            flags = Qt.AlignmentFlag.AlignCenter
            text_rect = QRectF(rect)
        else:
            flags = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
            text_rect = QRectF(rect.adjusted(left_pad, 0, -right_pad, 0))
        painter.drawText(text_rect, flags, self._text)

        mid_y = rect.center().y()
        if self._check:
            cx = rect.right() - 24
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.ACCENT_HI if self._selected else theme.TEXT_DIM), 1.2))
            painter.drawEllipse(QPointF(cx, mid_y), 6.5, 6.5)
            if self._selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.ACCENT_HI))
                painter.drawEllipse(QPointF(cx, mid_y), 3.0, 3.0)
        elif self._arrow:
            cx = rect.right() - 24
            color = QColor(theme.ACCENT_HI if self._hover else theme.TEXT_DIM)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pen = QPen(color, 1.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(QPointF(cx - 3, mid_y - 5), QPointF(cx + 2, mid_y))
            painter.drawLine(QPointF(cx + 2, mid_y), QPointF(cx - 3, mid_y + 5))


class SegmentedControl(QWidget):
    """分段选择控件：等宽分段，选中段带强调色滑块，适合 2–4 个互斥选项。"""

    changed = Signal(str)
    SLIDE_MS = 180
    PAD = 4

    def __init__(self, options, parent=None):
        super().__init__(parent)
        self._options = list(options)  # [(key, text), ...]
        self._current = self._options[0][0] if self._options else ""
        self._hover = -1
        self._pos = 0.0
        self._anim = None
        self.setFixedHeight(46)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def current(self):
        return self._current

    def setOptions(self, options):
        """更新每段文案（如语言切换后），保留当前选中项与滑块位置。"""
        self._options = list(options)
        if self._index_of(self._current) < 0 and self._options:
            self._current = self._options[0][0]
            self._pos = 0.0
        self.update()

    def setCurrent(self, key, animate=False):
        index = self._index_of(key)
        if index < 0:
            return
        changed = key != self._current
        if not changed and not animate:
            return
        self._current = key
        target = float(index)
        self._stop_slide()
        if animate and changed and self.isVisible():
            anim = QVariantAnimation(self)
            anim.setStartValue(self._pos)
            anim.setEndValue(target)
            anim.setDuration(self.SLIDE_MS)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(self._on_slide)
            anim.finished.connect(self._finish_slide)
            self._anim = anim
            anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        else:
            self._pos = target
        self.update()

    def _index_of(self, key):
        for index, (option_key, _) in enumerate(self._options):
            if option_key == key:
                return index
        return -1

    def _on_slide(self, value):
        self._pos = float(value)
        self.update()

    def _finish_slide(self):
        self._anim = None

    def _stop_slide(self):
        if self._anim is not None:
            anim = self._anim
            self._anim = None
            anim.stop()

    def _segment_rect(self, index):
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        inner = rect.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        count = max(1, len(self._options))
        width = inner.width() / count
        return QRectF(inner.left() + index * width, inner.top(), width, inner.height())

    def mouseMoveEvent(self, event):
        hover = -1
        for index in range(len(self._options)):
            if self._segment_rect(index).contains(event.position()):
                hover = index
                break
        if hover != self._hover:
            self._hover = hover
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover != -1:
            self._hover = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        for index, (key, _) in enumerate(self._options):
            if self._segment_rect(index).contains(event.position()):
                if key != self._current:
                    self.setCurrent(key, animate=True)
                    self.changed.emit(key)
                break
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.setBrush(QColor(255, 255, 255, 4))
        painter.drawRoundedRect(rect, 11, 11)
        if not self._options:
            return

        first = self._segment_rect(0)
        indicator = QRectF(first.left() + self._pos * first.width(),
                           first.top(), first.width(), first.height())
        painter.setPen(QPen(QColor(theme.ACCENT), 1))
        painter.setBrush(QColor(198, 112, 58, 26))
        painter.drawRoundedRect(indicator.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)

        active_font = ui_font(13, QFont.Weight.DemiBold)
        normal_font = ui_font(13, QFont.Weight.Medium)
        for index, (key, text) in enumerate(self._options):
            box = self._segment_rect(index)
            active = key == self._current
            hover = index == self._hover and not active
            if hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 6))
                painter.drawRoundedRect(box.adjusted(2, 2, -2, -2), 8, 8)
            painter.setFont(active_font if active else normal_font)
            painter.setPen(QColor(theme.ACCENT_HI if active else
                                  (theme.TEXT if hover else theme.TEXT_DIM)))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class LinkButton(QWidget):
    """文字链接按钮：悬停变色并加下划线。"""

    clicked = Signal()

    def __init__(self, text="", parent=None, *, muted=False, size=13,
                 weight=QFont.Weight.Medium):
        super().__init__(parent)
        self._muted = muted
        self._hover = False
        self._pressed = False
        self._font = _font(size, weight)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(size + 14)
        self._text = ""
        self.setText(text)

    def setText(self, text):
        self._text = text
        metrics = QFontMetrics(self._font)
        self.setFixedWidth(metrics.horizontalAdvance(text) + 8)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self._pressed = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed
        self._pressed = False
        if was_pressed and event.button() == Qt.MouseButton.LeftButton:
            if QRectF(self.rect()).contains(event.position()):
                self.clicked.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = QFont(self._font)
        font.setUnderline(self._hover)
        painter.setFont(font)
        if self._hover:
            color = QColor(theme.ACCENT_HI)
        elif self._muted:
            color = QColor(theme.TEXT_DIM)
        else:
            color = QColor(theme.ACCENT)
        painter.setPen(color)
        painter.drawText(QRectF(self.rect()),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                         self._text)

class ToggleSwitch(QWidget):
    """开关：关闭时灰轨，开启时强调色轨道，滑块左右滑动。"""

    toggled = Signal(bool)
    SLIDE_MS = 150
    WIDTH = 46
    HEIGHT = 26

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self._checked = bool(checked)
        self._pos = 1.0 if self._checked else 0.0
        self._hover = False
        self._anim = None
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self):
        return self._checked

    def setChecked(self, checked):
        checked = bool(checked)
        if checked == self._checked:
            return
        self._checked = checked
        target = 1.0 if checked else 0.0
        if self._anim is not None:
            anim = self._anim
            self._anim = None
            anim.stop()
        if self.isVisible():
            anim = QVariantAnimation(self)
            anim.setStartValue(self._pos)
            anim.setEndValue(target)
            anim.setDuration(self.SLIDE_MS)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(self._on_slide)
            anim.finished.connect(self._finish_slide)
            self._anim = anim
            anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        else:
            self._pos = target
        self.update()

    def _on_slide(self, value):
        self._pos = float(value)
        self.update()

    def _finish_slide(self):
        self._anim = None

    def toggle(self):
        self.setChecked(not self._checked)
        self.toggled.emit(self._checked)

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and \
                QRectF(self.rect()).contains(event.position()):
            self.toggle()
            event.accept()
            return
        event.ignore()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2.0

        if self._checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT_HI if self._hover else theme.ACCENT))
        else:
            painter.setPen(QPen(QColor(theme.ACCENT_HI if self._hover else theme.EDGE_HI), 1))
            painter.setBrush(QColor(255, 255, 255, 8 if self._hover else 4))
        painter.drawRoundedRect(rect, radius, radius)

        margin = 3.0
        x0 = rect.left() + radius
        x1 = rect.right() - radius
        cx = x0 + (x1 - x0) * self._pos
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.TEXT if self._checked else theme.TEXT_DIM))
        painter.drawEllipse(QPointF(cx, rect.center().y()),
                            radius - margin, radius - margin)


class DropdownSelect(QWidget):
    """自绘下拉选择：正面只显示当前项，点开用 QMenu 把全部类目竖着列出来。

    滚轮悬停即可上下换项（不用先点开），点开之后也能用上下键与回车。
    条目是 (key, label) 二元组，key 回给调用方，label 只负责显示。
    """

    changed = Signal(str)

    def __init__(self, parent=None, items=(), index=0, width=200, height=32,
                 size=13):
        super().__init__(parent)
        self._items = list(items)
        self._index = 0 if not self._items else max(0, min(index, len(self._items) - 1))
        self._hover = False
        self._font = ui_font(size, QFont.Weight.Medium, 0.3)
        self.setFixedSize(width, height)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---------- 数据 ----------

    def items(self):
        return list(self._items)

    def current_key(self):
        return self._items[self._index][0] if self._items else ""

    def set_items(self, items):
        """换一批条目（语言切换时只换 label；当前 key 尽量保留）。"""
        key = self.current_key()
        self._items = list(items)
        self._index = 0
        for order, (item_key, _label) in enumerate(self._items):
            if item_key == key:
                self._index = order
                break
        self.update()

    def set_key(self, key, notify=False):
        for order, (item_key, _label) in enumerate(self._items):
            if item_key != key:
                continue
            if order == self._index:
                return
            self._index = order
            self.update()
            if notify:
                self.changed.emit(key)
            return

    def set_index(self, index, notify=False):
        if not self._items:
            return
        index = max(0, min(int(index), len(self._items) - 1))
        if index == self._index:
            return
        self._index = index
        self.update()
        if notify:
            self.changed.emit(self.current_key())

    # ---------- 绘制与交互 ----------

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(theme.EDGE_HI if not self._hover else theme.TEXT_DIM), 1))
        painter.setBrush(QColor(255, 255, 255, 10 if self._hover else 5))
        painter.drawRoundedRect(rect, 10, 10)

        painter.setFont(self._font)
        painter.setPen(QColor(theme.TEXT))
        text_rect = rect.adjusted(14, 0, -28, 0)
        label = self._items[self._index][1] if self._items else ""
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignVCenter, label)

        # 右侧的指示箭头：两条短线拼一个 v，和整体的线描风格一致
        cx = rect.right() - 16.0
        cy = rect.center().y()
        painter.setPen(QPen(QColor(theme.TEXT_DIM), 1.4, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(cx - 3.5, cy - 1.8), QPointF(cx, cy + 1.8))
        painter.drawLine(QPointF(cx + 3.5, cy - 1.8), QPointF(cx, cy + 1.8))
        painter.end()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        """悬停滚轮直接换项：往下滚选下一项，到头就停住。"""
        delta = event.angleDelta().y()
        if delta:
            self.set_index(self._index + (-1 if delta > 0 else 1), notify=True)
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._open_menu()
            event.accept()
            return
        super().mousePressEvent(event)

    def _open_menu(self):
        if not self._items:
            return
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE};"
            f" padding: 4px; }}"
            f"QMenu::item {{ padding: 6px 18px; color: {theme.TEXT};"
            f" font-size: 12px; }}"
            f"QMenu::item:selected {{ background: {theme.ACCENT}; color: #0b0c0e; }}")
        for order, (_key, label) in enumerate(self._items):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(order == self._index)
            action.triggered.connect(
                lambda _checked=False, index=order: self.set_index(index, notify=True))
        menu.exec(self.mapToGlobal(QPointF(0, self.height() + 4).toPoint()))


class StepperValue(QWidget):
    """数值步进框：左右两侧按钮粗调，滚轮与左右方向键细调，与局内菜单一致。"""

    changed = Signal(float)

    def __init__(self, value=0.0, minimum=0.0, maximum=1.0, *,
                 step_button=0.5, step_wheel=0.01, decimals=2, parent=None):
        super().__init__(parent)
        self._min = float(minimum)
        self._max = float(maximum)
        self._step_button = float(step_button)
        self._step_wheel = float(step_wheel)
        self._decimals = int(decimals)
        self._value = 0.0
        self._hover = 0
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.set_value(value)

    def value(self):
        return self._value

    def set_range(self, minimum, maximum):
        self._min = float(minimum)
        self._max = float(maximum)
        self.set_value(self._value)

    def set_value(self, value):
        """外部同步数值（不触发 changed）。"""
        self._value = round(max(self._min, min(self._max, float(value))),
                            self._decimals)
        self.update()

    def _nudge(self, direction, step):
        target = round(self._value + direction * step, self._decimals)
        target = round(max(self._min, min(self._max, target)), self._decimals)
        if abs(target - self._value) < 1e-9:
            return
        self._value = target
        self.update()
        self.changed.emit(self._value)

    def _zone_at(self, x):
        zone = 40.0
        if x < zone:
            return -1
        if x > self.width() - zone:
            return 1
        return 0

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        zone = 40.0
        left_rect = QRectF(rect.left(), rect.top(), zone, rect.height())
        right_rect = QRectF(rect.right() - zone, rect.top(), zone, rect.height())

        if self.hasFocus():
            border = QColor(theme.ACCENT)
            fill = QColor(255, 255, 255, 10)
        elif self._hover:
            border = QColor(theme.TEXT_DIM)
            fill = QColor(255, 255, 255, 6)
        else:
            border = QColor(theme.EDGE_HI)
            fill = QColor(255, 255, 255, 6)
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 10, 10)

        if self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 10))
            if self._hover < 0:
                painter.drawRoundedRect(left_rect.adjusted(3, 3, 0, -3), 8, 8)
            else:
                painter.drawRoundedRect(right_rect.adjusted(0, 3, -3, -3), 8, 8)

        painter.setFont(_font(16, QFont.Weight.Medium))
        for zone_rect, sign, zone_id in ((left_rect, "\u2212", -1),
                                         (right_rect, "+", 1)):
            painter.setPen(QColor(theme.ACCENT_HI if self._hover == zone_id
                                  else theme.TEXT_DIM))
            painter.drawText(zone_rect, Qt.AlignmentFlag.AlignCenter, sign)

        value_font = QFont()
        value_font.setFamilies([theme.FONT_MONO, theme.FONT_UI])
        value_font.setPixelSize(16)
        value_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(value_font)
        painter.setPen(QColor(theme.TEXT))
        value_rect = QRectF(left_rect.right(), rect.top(),
                            right_rect.left() - left_rect.right(), rect.height())
        painter.drawText(value_rect, Qt.AlignmentFlag.AlignCenter,
                         f"{self._value:.{self._decimals}f}")
        painter.end()

    def mouseMoveEvent(self, event):
        zone = self._zone_at(event.position().x())
        if zone != self._hover:
            self._hover = zone
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover:
            self._hover = 0
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        zone = self._zone_at(event.position().x())
        if zone:
            self._nudge(zone, self._step_button)
        event.accept()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self._nudge(1 if delta > 0 else -1, self._step_wheel)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._nudge(-1 if key == Qt.Key.Key_Left else 1, self._step_button)
            event.accept()
            return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()


class ModeCard(QWidget):
    """模式选择卡片：标题 + 一行说明，整块可点，右侧箭头提示进入。"""

    clicked = Signal()

    def __init__(self, title="", desc="", parent=None):
        super().__init__(parent)
        self._title = title
        self._desc = desc
        self._hover = False
        self._pressed = False
        self.setFixedHeight(92)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def setText(self, title, desc):
        self._title = title
        self._desc = desc
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()

    def leaveEvent(self, event):
        self._hover = False
        self._pressed = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self.update()
        if was_pressed and event.button() == Qt.MouseButton.LeftButton:
            if QRectF(self.rect()).contains(event.position()):
                self.clicked.emit()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        hover = self._hover and not self._pressed
        painter.setPen(QPen(QColor(theme.ACCENT if self._hover else theme.EDGE), 1))
        painter.setBrush(QColor(255, 255, 255, 8 if hover else 4))
        painter.drawRoundedRect(rect, 12, 12)

        left = rect.left() + 22.0
        painter.setFont(_font(16, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.ACCENT_HI if hover else theme.TEXT))
        painter.drawText(QPointF(left, rect.top() + 40.0), self._title)

        painter.setFont(_font(11))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(left, rect.top() + 63.0), self._desc)

        cx, cy = rect.right() - 24.0, rect.center().y()
        pen = QPen(QColor(theme.ACCENT_HI if hover else theme.TEXT_DIM), 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - 3.0, cy - 5.0), QPointF(cx + 2.0, cy))
        painter.drawLine(QPointF(cx + 2.0, cy), QPointF(cx - 3.0, cy + 5.0))
        painter.end()
