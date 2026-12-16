"""
about_view
关于页：版本、出品信息、简述与特性，以及检查更新与下载安装入口。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QPen

import config
from src.core import updater
from src.core.i18n import tr
from src.ui import theme
from src.ui.settings_base import CONTENT_PAD, SettingsPage
from src.ui.widgets import LinkButton, RowButton, ui_font

ORG_URL = "https://github.com/Lucrisect"


class _CheckBridge(QObject):
    done = Signal(object)


class AboutView(SettingsPage):
    """关于页：与“常规”同级，展示应用信息并提供更新检查入口。"""

    update_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__("about", parent)

        self._status_key = ""
        self._status_args = {}
        self._status_accent = False
        self._busy = False
        self._check_bridge = None

        self.org_link = LinkButton("Lucrisect ↗", self, size=14,
                                   weight=QFont.Weight.DemiBold)
        self.org_link.clicked.connect(self._open_org)

        self.check_button = RowButton(tr("about.check_update"), self,
                                      accent=True, center=True)
        self.check_button.clicked.connect(self._check_update)

    def _open_org(self):
        QDesktopServices.openUrl(QUrl(ORG_URL))

    def _set_status(self, key, accent=False, **kwargs):
        self._status_key = key
        self._status_args = kwargs
        self._status_accent = accent
        self.update()

    def retranslate(self):
        super().retranslate()
        self.check_button.setText(tr("about.check_update"))
        if not self.check_button.isEnabled():
            self.check_button.setText(tr("update.checking"))
        self._layout_org_link()

    def _layout_org_link(self):
        """出品链接跟标签同行：按当前语言标签宽度定位。"""
        x0 = CONTENT_PAD + self.content_rect().left()
        label_w = QFontMetrics(ui_font(11, QFont.Weight.DemiBold, 1.0)).horizontalAdvance(
            tr("about.publisher"))
        self.org_link.move(int(x0 + label_w + 18), 306)

    def resizeEvent(self, event):
        h = self.height()
        x0 = CONTENT_PAD + self.content_rect().left()
        self.check_button.setGeometry(int(x0), h - 160, 170, 46)
        self._layout_org_link()
        super().resizeEvent(event)

    def _check_update(self):
        if self._busy:
            return
        self._busy = True
        self.check_button.setEnabled(False)
        self.check_button.setText(tr("update.checking"))
        self._set_status("update.checking")

        bridge = _CheckBridge(self)
        bridge.done.connect(self._on_manifest)
        self._check_bridge = bridge
        url = updater.MANIFEST_URL

        def work():
            try:
                result = updater.fetch_manifest(url)
            except Exception as exc:
                result = exc
            bridge.done.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def _on_manifest(self, result):
        self._busy = False
        self.check_button.setEnabled(True)
        self.check_button.setText(tr("about.check_update"))
        if isinstance(result, Exception):
            self._set_status("update.failed")
            return
        if updater.is_newer(result.version, config.APP_VERSION):
            self._set_status("update.available", True, version=result.version)
            self.update_requested.emit(result)
        else:
            self._set_status("update.latest", True)

    def _paint_content(self, painter, area):
        self._paint_content_header(painter, area, tr("about.title"))
        x0 = area.left() + CONTENT_PAD
        right = area.right() - CONTENT_PAD
        h = self.height()

        # 品牌行：应用名 + 强调版版本徽标
        brand_font = ui_font(30, QFont.Weight.DemiBold, 1.2)
        painter.setFont(brand_font)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, 180), "AimPrint")
        brand_w = QFontMetrics(brand_font).horizontalAdvance("AimPrint")

        version = config.APP_VERSION_PREFIX + config.APP_VERSION
        badge_text = tr("about.version", version=version)
        badge_font = ui_font(11, QFont.Weight.Medium, 0.4)
        badge_metrics = QFontMetrics(badge_font)
        badge_w = badge_metrics.horizontalAdvance(badge_text) + 22
        badge = QRectF(x0 + brand_w + 16, 156, badge_w, 24)
        painter.setPen(QPen(QColor(theme.ACCENT), 1))
        painter.setBrush(QColor(198, 112, 58, 22))
        painter.drawRoundedRect(badge, 12, 12)
        painter.setFont(badge_font)
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, badge_text)

        painter.setFont(ui_font(13, QFont.Weight.Medium))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, 208), tr("about.tagline"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, 224, right - x0, 48),
                         int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                             Qt.AlignmentFlag.AlignTop),
                         tr("about.description"))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, 288), QPointF(right, 288))

        # 出品：标签后跟可点击的组织链接
        painter.setFont(ui_font(11, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, 324), tr("about.publisher"))

        # 特性列表
        painter.setFont(ui_font(11, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, 366), tr("about.features_label"))

        painter.setFont(ui_font(12))
        for index, key in enumerate(("about.feature_range",
                                     "about.feature_calibration",
                                     "about.feature_local")):
            baseline = 394 + index * 26
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(QPointF(x0 + 4, baseline - 4), 2.2, 2.2)
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QPointF(x0 + 18, baseline), tr(key))

        # 素材署名：场馆 CC0 模型与手枪 CC BY 4.0 模型
        painter.setFont(ui_font(11, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, 478), tr("about.credits_label"))
        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, 486, right - x0, 150),
                         int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                             Qt.AlignmentFlag.AlignTop),
                         tr("about.credits"))

        # 更新区
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, h - 200), QPointF(right, h - 200))

        painter.setFont(ui_font(11, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, h - 178), tr("about.update_label"))

        if self._status_key:
            painter.setFont(ui_font(13))
            painter.setPen(QColor(theme.ACCENT_HI if self._status_accent else theme.TEXT_DIM))
            painter.drawText(QPointF(x0, h - 84),
                             tr(self._status_key, **self._status_args))

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(area.left(), h - 44, area.width(), 20),
                         Qt.AlignmentFlag.AlignCenter, "© 2026 Lucrisect")
