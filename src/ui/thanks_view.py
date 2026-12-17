"""
thanks_view
设置页·致谢：展示训练场景与模型素材的作者、来源与许可信息。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from src.core.i18n import tr
from src.ui import theme
from src.ui.settings_base import CONTENT_PAD, SettingsPage
from src.ui.widgets import ui_font

ENTRIES = (
    ("thanks.models_label", "thanks.models", 236.0, 116.0),
    ("thanks.pistol_label", "thanks.pistol", 368.0, 126.0),
)


class ThanksView(SettingsPage):
    """致谢页：与“常规 / 关于”同级，列出模型素材署名与许可。"""

    def __init__(self, parent=None):
        super().__init__("thanks", parent)

    def _paint_content(self, painter, area):
        self._paint_content_header(painter, area, tr("thanks.title"))
        x0 = area.left() + CONTENT_PAD
        right = area.right() - CONTENT_PAD
        w = right - x0
        h = self.height()

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, 148, w, 52),
                         int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                             Qt.AlignmentFlag.AlignTop),
                         tr("thanks.intro"))

        for label_key, body_key, top, height in ENTRIES:
            card = QRectF(x0, top, w, height)
            painter.setPen(QPen(QColor(theme.EDGE), 1))
            painter.setBrush(QColor(theme.PANEL))
            painter.drawRoundedRect(card, 12, 12)

            # 左侧强调竖条与标题
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRoundedRect(
                QRectF(card.left() + 1, card.top() + 18, 2.5, 20), 1.2, 1.2)
            painter.setFont(ui_font(12, QFont.Weight.DemiBold, 0.6))
            painter.setPen(QColor(theme.ACCENT_HI))
            painter.drawText(QPointF(card.left() + 24, card.top() + 34),
                             tr(label_key))

            painter.setFont(ui_font(12))
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(
                QRectF(card.left() + 24, card.top() + 46,
                       card.width() - 46, card.height() - 54),
                int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                    Qt.AlignmentFlag.AlignTop),
                tr(body_key))

        # 页脚致谢语与版权
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, h - 110), QPointF(right, h - 110))
        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, h - 94, w, 40),
                         int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                             Qt.AlignmentFlag.AlignTop),
                         tr("thanks.footer"))
        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(area.left(), h - 44, area.width(), 20),
                         Qt.AlignmentFlag.AlignCenter, "© 2026 Lucrisect")
