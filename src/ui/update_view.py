"""
update_view
独立更新页：展示新版本、当前版本与更新日志，负责下载、校验与启动安装器。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import threading
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QObject, QPointF, QRectF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

import config
from src.core import updater
from src.core.i18n import tr
from src.ui import theme
from src.ui.widgets import RowButton, ui_font

MARGIN_X = 64


class _ProgressBar(QWidget):
    """细进度条：确定态按百分比填充，未知总长时显示循环滑动的条块。"""

    CHUNK_RATIO = 0.25
    CYCLE_MS = 1600

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._value = 0
        self._busy = False
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(self.CYCLE_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)

    def _on_phase(self, value):
        self._phase = float(value)
        self.update()

    def setRange(self, minimum, maximum):
        busy = maximum == minimum
        if busy == self._busy:
            return
        self._busy = busy
        if busy:
            self._phase = 0.0
            self._anim.start()
        else:
            self._anim.stop()
        self.update()

    def setValue(self, value):
        self._value = max(0, min(100, int(value)))
        if not self._busy:
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        radius = rect.height() / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 24))
        painter.drawRoundedRect(rect, radius, radius)

        if self._busy:
            chunk = max(60.0, rect.width() * self.CHUNK_RATIO)
            x = -chunk + self._phase * (rect.width() + chunk)
            fill = QRectF(x, 0, chunk, rect.height())
        elif self._value > 0:
            fill = QRectF(0, 0, rect.width() * self._value / 100.0, rect.height())
        else:
            return

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip)
        painter.setBrush(QColor(theme.ACCENT_HI))
        painter.drawRect(fill)


class _ChangelogView(QWidget):
    """可滚动的更新日志列表：自动换行，超出时右侧显示细滚动条。"""

    LINE_GAP = 10
    TEXT_X = 18
    WHEEL_STEP = 46

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._items = []
        self._layout = []
        self._content_h = 0.0
        self._offset = 0.0

    def setItems(self, items):
        self._items = list(items)
        self._offset = 0.0
        self._relayout()
        self.update()

    def _relayout(self):
        metrics = QFontMetrics(ui_font(12))
        width = max(60, self.width() - self.TEXT_X - 12)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                    Qt.AlignmentFlag.AlignTop)
        self._layout = []
        y = 0.0
        for item in self._items:
            bounds = metrics.boundingRect(QRectF(0, 0, width, 10000).toRect(), flags, item)
            height = max(20, bounds.height()) + self.LINE_GAP
            self._layout.append((y, height, item))
            y += height
        self._content_h = y
        self._clamp_offset()

    def _clamp_offset(self):
        limit = max(0.0, self._content_h - self.height())
        self._offset = max(0.0, min(self._offset, limit))

    def resizeEvent(self, event):
        self._relayout()
        super().resizeEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self._offset -= delta / 120.0 * self.WHEEL_STEP
            self._clamp_offset()
            self.update()
            event.accept()
        else:
            super().wheelEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipRect(QRectF(self.rect()))
        if not self._items:
            painter.setFont(ui_font(12))
            painter.setPen(QColor(theme.TEXT_DIM))
            painter.drawText(QRectF(0, 0, self.width(), 24),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             tr("update.empty_log"))
            return

        text_font = ui_font(12)
        metrics = QFontMetrics(text_font)
        line_h = metrics.height()
        text_w = max(60, self.width() - self.TEXT_X - 12)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                    Qt.AlignmentFlag.AlignTop)

        painter.setFont(text_font)
        for y, height, item in self._layout:
            top = y - self._offset
            if top + height < 0:
                continue
            if top > self.height():
                break
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(QPointF(4, top + line_h / 2.0), 2.2, 2.2)
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QRectF(self.TEXT_X, top, text_w, height), flags, item)

        if self._content_h > self.height() + 0.5:
            track_h = self.height()
            thumb_h = max(24.0, track_h * track_h / self._content_h)
            max_offset = self._content_h - track_h
            thumb_y = (self._offset / max_offset) * (track_h - thumb_h) if max_offset > 0 else 0.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 28))
            painter.drawRoundedRect(QRectF(self.width() - 4, thumb_y, 3, thumb_h), 1.5, 1.5)


class _DownloadBridge(QObject):
    progress = Signal(int, int)
    verifying = Signal()
    done = Signal(object)


class UpdateView(QWidget):
    """独立更新页：新版本信息、更新日志、下载进度与安装启动。"""

    back_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._info = None
        self._status_key = ""
        self._status_args = {}
        self._status_accent = False
        self._busy = False
        self._retry_mode = False
        self._cancel = None
        self._closed = True
        self._bridge = None
        self._install_path = None

        self.log_view = _ChangelogView(self)
        self.progress = _ProgressBar(self)
        self.progress.hide()

        self.cancel_button = RowButton(tr("common.cancel"), self, center=True)
        self.cancel_button.clicked.connect(self._go_back)
        self.download_button = RowButton(tr("about.download"), self, accent=True, center=True)
        self.download_button.clicked.connect(self._start_download)

    # ---------- 页面生命周期 ----------

    def open(self, info):
        """载入一次更新任务并重置界面状态。"""
        self._drop_bridge()
        if self._cancel is not None:
            self._cancel.set()
        self._info = info
        self._cancel = None
        self._closed = False
        self._busy = False
        self._retry_mode = False
        self._install_path = None
        self._status_key = ""
        self._status_args = {}
        self._status_accent = False

        self.log_view.setItems(info.changelog if info is not None else ())
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.hide()
        self.cancel_button.setEnabled(True)
        self.download_button.setEnabled(True)
        self.retranslate()
        self.update()

    def retranslate(self):
        self.cancel_button.setText(tr("common.cancel"))
        self.download_button.setText(
            tr("update.retry") if self._retry_mode else tr("about.download"))
        self.log_view.update()
        self.update()

    def _go_back(self):
        if self._busy and self._cancel is not None:
            self._cancel.set()
        self._drop_bridge()
        self._closed = True
        self._busy = False
        self.back_requested.emit()

    def _drop_bridge(self):
        """断开上一轮下载任务的信号，避免旧任务回调污染新状态。"""
        bridge = self._bridge
        if bridge is None:
            return
        self._bridge = None
        for signal in (bridge.progress, bridge.verifying, bridge.done):
            try:
                signal.disconnect()
            except (RuntimeError, TypeError):
                pass

    def _set_status(self, key, accent=False, **kwargs):
        self._status_key = key
        self._status_args = kwargs
        self._status_accent = accent
        self.update()

    # ---------- 下载与安装 ----------

    def _start_download(self):
        if self._busy or self._info is None:
            return
        self._drop_bridge()
        if self._cancel is not None:
            self._cancel.set()
        self._busy = True
        self._retry_mode = False
        self._closed = False
        self._install_path = None
        self._cancel = threading.Event()

        self.cancel_button.setEnabled(True)
        self.download_button.setEnabled(False)
        self.download_button.setText(tr("about.download"))
        self.progress.show()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self._set_status("update.downloading")

        bridge = _DownloadBridge(self)
        self._bridge = bridge
        bridge.progress.connect(self._on_progress)
        bridge.verifying.connect(self._on_verify)
        bridge.done.connect(self._on_done)
        info, cancel = self._info, self._cancel

        def work():
            try:
                result = updater.download_package(
                    info, None,
                    progress=lambda done, total: bridge.progress.emit(done, total),
                    cancel=cancel,
                    on_verify=bridge.verifying.emit)
            except Exception as exc:
                result = exc
            bridge.done.emit(result)

        threading.Thread(target=work, daemon=True,
                         name="aimprint-update-download").start()

    def _on_progress(self, done, total):
        if self.sender() is not self._bridge or not self._busy:
            return
        if total > 0:
            percent = min(100, int(done * 100 / total))
            self.progress.setRange(0, 100)
            self.progress.setValue(percent)
            self._set_status("update.downloading_pct", percent=percent)
        else:
            self.progress.setRange(0, 0)
            self._set_status("update.downloading")

    def _on_verify(self):
        if self.sender() is not self._bridge or not self._busy:
            return
        self.progress.setRange(0, 100)
        self.progress.setValue(100)
        self._set_status("update.verifying")

    def _on_done(self, result):
        if self.sender() is not self._bridge or not self._busy:
            return
        self._busy = False
        if isinstance(result, Path):
            self.progress.setRange(0, 100)
            self.progress.setValue(100)
            self.cancel_button.setEnabled(False)
            self._set_status("update.installing", True)
            self._install_path = result
            QTimer.singleShot(400, lambda path=result: self._install_and_quit(path))
            return

        self.download_button.setEnabled(True)
        self.download_button.setText(tr("update.retry"))
        self._retry_mode = True
        self.progress.hide()
        if isinstance(result, updater.UpdateError) and result.code == "cancelled":
            self._set_status("update.cancelled")
        else:
            self._set_status("update.download_failed")

    def _install_and_quit(self, path):
        if self._closed or self._install_path != path:
            return
        try:
            updater.launch_installer(path)
        except OSError:
            self.download_button.setEnabled(True)
            self.download_button.setText(tr("update.retry"))
            self._retry_mode = True
            self.cancel_button.setEnabled(True)
            self._set_status("update.launch_failed")
            return
        QApplication.instance().quit()

    # ---------- 几何与绘制 ----------

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        self.log_view.setGeometry(MARGIN_X, 212, w - MARGIN_X * 2, h - 442)
        self.progress.setGeometry(MARGIN_X, h - 196, w - MARGIN_X * 2, 6)
        self.cancel_button.setGeometry(MARGIN_X, h - 118, 120, 46)
        self.download_button.setGeometry(MARGIN_X + 132, h - 118, 190, 46)
        super().resizeEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)
        painter.fillRect(rect, QColor(theme.SHELL))

        if self._info is not None:
            x0 = MARGIN_X
            right = self.width() - MARGIN_X
            painter.setFont(ui_font(24, QFont.Weight.DemiBold, 0.8))
            painter.setPen(QColor(theme.ACCENT_HI))
            painter.drawText(QPointF(x0, 108),
                             tr("update.available", version=self._info.version))

            painter.setFont(ui_font(11))
            painter.setPen(QColor(theme.TEXT_DIM))
            painter.drawText(
                QPointF(x0, 136),
                tr("update.current_version",
                   version=config.APP_VERSION_PREFIX + config.APP_VERSION))

            painter.setPen(QPen(QColor(theme.EDGE), 1))
            painter.drawLine(QPointF(x0, 160), QPointF(right, 160))

            painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
            painter.setPen(QColor(theme.ACCENT_HI))
            painter.drawText(QPointF(x0, 194), tr("update.changelog"))

        if self._status_key:
            painter.setFont(ui_font(12))
            painter.setPen(QColor(theme.ACCENT_HI if self._status_accent else theme.TEXT_DIM))
            painter.drawText(QPointF(MARGIN_X, self.height() - 158),
                             tr(self._status_key, **self._status_args))

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(0, self.height() - 40, self.width(), 20),
                         Qt.AlignmentFlag.AlignCenter, "© 2026 Lucrisect")

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5),
                                theme.RADIUS, theme.RADIUS)
