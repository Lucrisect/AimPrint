"""
settings_view
设置页·常规：提供语言偏好切换（跟随系统 / 简体中文 / English），与“关于”页同级并列。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QPointF, Signal
from PySide6.QtGui import QColor, QFont

from src.core import i18n, settings
from src.core.i18n import tr
from src.ui import theme
from src.ui.settings_base import CONTENT_PAD, SettingsPage
from src.ui.widgets import SegmentedControl, ui_font


class SettingsView(SettingsPage):
    """设置页：左侧栏“常规 / 关于”同级导航，常规页内为语言偏好分段选择。"""

    language_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__("general", parent)

        self.language_control = SegmentedControl(self._language_options(), self)
        self.language_control.changed.connect(self._choose)

        self._sync_language()

    @staticmethod
    def _language_options():
        return [
            (i18n.LANGUAGE_SYSTEM, tr("settings.language_system")),
            ("zh_CN", tr("settings.language_zh")),
            ("en_US", tr("settings.language_en")),
        ]

    def _choose(self, preference):
        if preference == i18n.get_preference():
            return
        if not i18n.set_preference(preference):
            self._sync_language()
            return
        settings.save_language(preference)
        self.retranslate()
        self.language_changed.emit(preference)

    def _sync_language(self):
        self.language_control.setOptions(self._language_options())
        self.language_control.setCurrent(i18n.get_preference())

    def retranslate(self):
        super().retranslate()
        self._sync_language()

    def resizeEvent(self, event):
        w = self.width()
        x0 = CONTENT_PAD + self.content_rect().left()
        row_w = min(420, max(240, w - int(x0) - CONTENT_PAD))
        self.language_control.setGeometry(int(x0), 216, row_w, 46)
        super().resizeEvent(event)

    def _paint_content(self, painter, area):
        self._paint_content_header(painter, area, tr("settings.general"))
        x0 = area.left() + CONTENT_PAD

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, 180), tr("settings.language"))

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, 202), tr("settings.language_hint"))
