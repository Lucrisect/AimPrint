"""
crosshair_view
设置页·准星：经典 / 纯十字 / 点状 / 圆环四种样式、预设色板与十六进制输入，
右侧卡片按参考像素放大实时预览。改动即时写入 config.ini 的 [crosshair] 节，
靶场与标定下次进入时生效。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPainterPath,
                           QPen, QRadialGradient)
from PySide6.QtWidgets import QLineEdit

from src.core import crosshair
from src.core.i18n import tr
from src.ui import theme
from src.ui.settings_base import CONTENT_PAD, SettingsPage
from src.ui.widgets import SegmentedControl, ui_font

CONTROL_W = 400
CARD_GAP = 28
PREVIEW_SCALE = 2.6          # 预览按参考像素放大的倍数

STYLE_LABEL_Y = 174
STYLE_TOP = 208
COLOR_LABEL_Y = 300
SWATCH_CY = 356
SWATCH_PITCH = 38.0
SWATCH_R = 11.0
SWATCH_HIT = 17.0
HEX_TOP = 382
HEX_W = 140
HEX_H = 34
HEX_LABEL_GAP = 74
CARD_TOP = 150.0
CARD_BOTTOM = 430.0

STYLE_LABEL_KEYS = {
    "classic": "crosshair.style_classic",
    "cross": "crosshair.style_cross",
    "dot": "crosshair.style_dot",
    "ring": "crosshair.style_ring",
}

_HEX_QSS = f"""
QLineEdit {{
    background: rgba(255, 255, 255, 6);
    border: 1px solid {theme.EDGE_HI};
    border-radius: 9px;
    padding: 0 10px;
    color: {theme.TEXT};
    font-family: "{theme.FONT_MONO}", "{theme.FONT_UI}";
    font-size: 13px;
    selection-background-color: {theme.ACCENT};
    selection-color: #0b0c0e;
}}
QLineEdit:hover {{ border-color: {theme.TEXT_DIM}; }}
QLineEdit:focus {{ border-color: {theme.ACCENT}; background: rgba(255, 255, 255, 10); }}
QLineEdit[error="true"] {{ border-color: #d0654a; }}
"""


class CrosshairView(SettingsPage):
    """设置页·准星：左侧栏“准星”导航项，右侧样式分段、颜色色板与输入框、实时预览。"""

    def __init__(self, parent=None):
        super().__init__("crosshair", parent)
        config = crosshair.load()
        self._style = config.style
        self._color = config.color
        self._hover_swatch = -1

        self.style_control = SegmentedControl(self._style_options(), self)
        self.style_control.setCurrent(self._style)
        self.style_control.changed.connect(self._choose_style)

        self.hex_edit = QLineEdit(self)
        self.hex_edit.setStyleSheet(_HEX_QSS)
        self.hex_edit.setMaxLength(7)
        self.hex_edit.setFixedSize(HEX_W, HEX_H)
        self.hex_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hex_edit.setText(self._color)
        self.hex_edit.textChanged.connect(self._on_hex_typed)
        self.hex_edit.editingFinished.connect(self._on_hex_done)

    # ---------- 文案 ----------

    @staticmethod
    def _style_options():
        return [(style, tr(STYLE_LABEL_KEYS[style])) for style in crosshair.STYLES]

    def retranslate(self):
        super().retranslate()
        self.style_control.setOptions(self._style_options())
        self.style_control.setCurrent(self._style)
        self.update()

    # ---------- 状态 ----------

    def _choose_style(self, style):
        if style == self._style:
            return
        self._style = style
        crosshair.save(self._style, self._color)
        self.update()

    def _choose_color(self, color):
        if color == self._color:
            return
        self._color = color
        crosshair.save(self._style, self._color)
        self._set_hex_text(color)
        self.update()

    def _set_hex_text(self, color):
        blocked = self.hex_edit.blockSignals(True)
        self.hex_edit.setText(color)
        self.hex_edit.blockSignals(blocked)
        self._set_hex_error(False)

    def _set_hex_error(self, error):
        error = bool(error)
        if bool(self.hex_edit.property("error")) == error:
            return
        self.hex_edit.setProperty("error", error)
        self.hex_edit.style().unpolish(self.hex_edit)
        self.hex_edit.style().polish(self.hex_edit)

    def _on_hex_typed(self, text):
        raw = text.strip()
        digits = raw.lstrip("#")
        color = crosshair.parse_hex(raw) if len(digits) == 6 else None
        if color is None:
            self._set_hex_error(bool(raw))
            return
        self._set_hex_error(False)
        if color != self._color:
            self._color = color
            crosshair.save(self._style, self._color)
            self.update()

    def _on_hex_done(self):
        color = crosshair.parse_hex(self.hex_edit.text())
        if color is None:
            self._set_hex_text(self._color)
            return
        if color != self._color:
            self._color = color
            crosshair.save(self._style, self._color)
        self._set_hex_text(color)
        self.update()

    # ---------- 几何 ----------

    def _swatch_centers(self):
        x0 = CONTENT_PAD + self.content_rect().left()
        return [QPointF(x0 + SWATCH_PITCH * 0.5 + index * SWATCH_PITCH, SWATCH_CY)
                for index in range(len(crosshair.PALETTE))]

    def _swatch_at(self, pos):
        for index, center in enumerate(self._swatch_centers()):
            if (pos.x() - center.x()) ** 2 + (pos.y() - center.y()) ** 2 <= SWATCH_HIT ** 2:
                return index
        return -1

    def resizeEvent(self, event):
        area = self.content_rect()
        x0 = CONTENT_PAD + area.left()
        w = max(220, min(CONTROL_W, int(area.width() - CONTENT_PAD * 2)))
        self.style_control.setGeometry(int(x0), STYLE_TOP, w, 46)
        self.hex_edit.move(int(x0 + HEX_LABEL_GAP), HEX_TOP)
        super().resizeEvent(event)

    # ---------- 交互 ----------

    def mouseMoveEvent(self, event):
        hover = self._swatch_at(event.position())
        if hover != self._hover_swatch:
            self._hover_swatch = hover
            self.update()
        super().mouseMoveEvent(event)
        if hover >= 0:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def leaveEvent(self, event):
        if self._hover_swatch != -1:
            self._hover_swatch = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._swatch_at(event.position())
            if index >= 0:
                self._choose_color(crosshair.PALETTE[index])
                event.accept()
                return
        super().mousePressEvent(event)

    # ---------- 绘制 ----------

    @staticmethod
    def _paint_section_label(painter, x, y, title, hint):
        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x, y), title)
        hint_font = ui_font(11)
        painter.setFont(hint_font)
        painter.setPen(QColor(theme.TEXT_DIM))
        # 提示文字限制在左列宽度内，长文案（如英文）截断而不压到预览卡片
        elided = QFontMetrics(hint_font).elidedText(
            hint, Qt.TextElideMode.ElideRight, CONTROL_W)
        painter.drawText(QPointF(x, y + 22), elided)

    def _paint_content(self, painter, area):
        self._paint_content_header(painter, area, tr("crosshair.title"))
        x0 = area.left() + CONTENT_PAD

        self._paint_section_label(painter, x0, STYLE_LABEL_Y,
                                  tr("crosshair.style"), tr("crosshair.style_hint"))
        self._paint_section_label(painter, x0, COLOR_LABEL_Y,
                                  tr("crosshair.color"), tr("crosshair.color_hint"))

        # 色板：选中项套强调色圆环，悬停项套浅描边
        for index, (value, center) in enumerate(zip(crosshair.PALETTE,
                                                    self._swatch_centers())):
            selected = value == self._color
            hover = index == self._hover_swatch
            if selected or hover:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(theme.ACCENT_HI if selected else theme.EDGE_HI),
                                    1.5 if selected else 1.2))
                painter.drawEllipse(center, SWATCH_R + 5.0, SWATCH_R + 5.0)
            painter.setBrush(QColor(value))
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1))
            painter.drawEllipse(center, SWATCH_R, SWATCH_R)

        # 自定义色值标签（输入框本身是子控件）
        painter.setFont(ui_font(11, QFont.Weight.DemiBold, 0.6))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, HEX_TOP + HEX_H * 0.5 + 4.0),
                         tr("crosshair.custom"))

        self._paint_preview(painter, area)

    def _paint_preview(self, painter, area):
        x0 = area.left() + CONTENT_PAD
        left = x0 + CONTROL_W + CARD_GAP
        right = area.right() - CONTENT_PAD
        if right - left < 140.0:
            return
        box = QRectF(left, CARD_TOP, right - left, CARD_BOTTOM - CARD_TOP)
        card = QPainterPath()
        card.addRoundedRect(box, 14, 14)

        painter.save()
        painter.setClipPath(card, Qt.ClipOperation.IntersectClip)
        painter.fillRect(box, QColor(theme.PANEL))
        # 中心一点暖光，接近靶场画面中央的亮度，方便判断准星对比度
        grad = QRadialGradient(box.center(), max(box.width(), box.height()) * 0.62)
        grad.setColorAt(0.0, QColor(58, 46, 38, 86))
        grad.setColorAt(1.0, QColor(18, 20, 26, 0))
        painter.fillRect(box, grad)
        self._paint_preview_crosshair(painter, box.center())
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)

        painter.setFont(ui_font(10, QFont.Weight.DemiBold, 1.2))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(box.left() + 16, box.top() + 24), tr("crosshair.preview"))

    def _paint_preview_crosshair(self, painter, center):
        scale = PREVIEW_SCALE
        ink = QColor(10, 12, 16, 190)
        color = QColor.fromRgbF(*crosshair.color_rgb(self._color))
        style = self._style
        cx, cy = center.x(), center.y()

        def rect(bx, bz, w, h):
            # 参考像素坐标以中心为原点、z 向上；屏幕坐标 y 向下
            return QRectF(cx + (bx - w * 0.5) * scale,
                          cy - (bz + h * 0.5) * scale, w * scale, h * scale)

        bars = crosshair.bar_rects(style, 0.0)
        outline = crosshair.OUTLINE
        for bx, bz, w, h in bars:
            painter.fillRect(rect(bx, bz, w + 2.0 * outline, h + 2.0 * outline), ink)
        for bx, bz, w, h in bars:
            painter.fillRect(rect(bx, bz, w, h), color)

        half = crosshair.dot_half(style, 0.0)
        if half > 0.0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(center, half * scale, half * scale)

        if crosshair.ring_outer(style, 0.0) > 0.0:
            radius = (crosshair.RING_RADIUS + crosshair.RING_THICK * 0.5) * scale
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ink, (crosshair.RING_THICK + 2.0 * outline) * scale))
            painter.drawEllipse(center, radius, radius)
            painter.setPen(QPen(color, crosshair.RING_THICK * scale))
            painter.drawEllipse(center, radius, radius)
