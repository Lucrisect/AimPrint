"""
main_view
主界面：左侧导航 + 内容区。首屏是标定入口（起点灵敏度、当前基准、最近结果），
第二页是靶场入口（进入独立运行的全屏 3D 射击场），其余两项暂为占位；
进场时从镜头推近处落位。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QElapsedTimer,
                            QLocale, QPointF, QRectF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDoubleValidator, QFont, QFontMetrics,
                           QPainter, QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLineEdit, QWidget

from src.calib import games
from src.core import calib_store, settings
from src.core.i18n import tr
from src.ui import theme
from src.ui.widgets import LinkButton, RowButton, ui_font

RAIL_W = 76
STEP = 0.016
APPEAR_DUR = 0.68
# 入场不是原地淡入，而是接着启动页的镜头继续落位：整体从略放大处缩回，
# 左栏与内容区错开一点跟上，像穿出隧道后画面在眼前定住。
APPEAR_SCALE = 0.065
APPEAR_RAIL = 14.0
APPEAR_LIFT = 12.0
NAV_COUNT = 4
NAV_TOP = 92
NAV_GAP = 58
SWITCH_SHIFT = 30
SWITCH_MS = 200
NAV_KEYS = ("home.nav_calibration", "home.nav_range",
            "home.nav_records", "home.nav_convert")

# 首屏纵向节奏（px，窗口内容区坐标）
BODY_TOP = 120
PAGE_PAD = 34
LEFT_COL_W = 470
COL_GAP = 40
TITLE_Y = 176
DESC_Y = 190
# 分类 → 项目：分类条、项目卡。标定入口的第一层是「分类 01 · 一次定位」，
# 现有的灵敏度标定就是这一层里的第一个项目
CATEGORY_Y = 228
# 分类胶囊：一个游戏一格，宽度按品牌名的字数量好，命中区与绘制共用同一组数
CATEGORY_CHIP_H = 24
CATEGORY_CHIP_GAP = 8
CATEGORY_CHIP_W = {"cs2": 56.0, "valorant": 92.0, "apex": 62.0, "overwatch": 108.0}
CARD_TOP = 240
ITEM_Y = 266
LABEL_Y = 296
SENS_TOP = 306
INPUT_H = 46
SENS_W = 220
DPI_TOGGLE_Y = 356
DPI_LABEL_Y = 394
DPI_TOP = 404
DPI_W = 160
BTN_W = 200
BTN_CLOSED_Y = 402
BTN_OPEN_Y = 466
RANGE_BTN_Y = 258
PANEL_TOP = 146
PANEL_H = 316
RECENT_Y = 560
ERROR_COLOR = "#d0654a"

_INPUT_QSS = f"""
QLineEdit {{
    background: rgba(255, 255, 255, 6);
    border: 1px solid {theme.EDGE_HI};
    border-radius: 10px;
    padding: 0 14px;
    color: {theme.TEXT};
    font-family: "{theme.FONT_MONO}", "{theme.FONT_UI}";
    font-size: 16px;
    selection-background-color: {theme.ACCENT};
    selection-color: #0b0c0e;
}}
QLineEdit:hover {{ border-color: {theme.TEXT_DIM}; }}
QLineEdit:focus {{ border-color: {theme.ACCENT}; background: rgba(255, 255, 255, 10); }}
QLineEdit[error="true"] {{ border-color: {ERROR_COLOR}; }}
"""


def _mono_font(size, weight=QFont.Weight.Normal):
    font = QFont()
    font.setFamilies([theme.FONT_MONO, theme.FONT_UI])
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def _format_sens(value):
    """起点灵敏度：至少两位小数，最多四位。"""
    text = ("%.4f" % value).rstrip("0").rstrip(".")
    if "." not in text:
        return text + ".00"
    whole, frac = text.split(".", 1)
    return f"{whole}.{frac.ljust(2, '0')}"


def _format_dpi(value):
    if abs(value - round(value)) < 1e-6:
        return f"{value:.0f}"
    return ("%.4f" % value).rstrip("0").rstrip(".")


def _positive_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _result_token(data):
    """标定结果的身份标记：用来判断刷新时是否出现了新一次“设为标定值”。"""
    if not isinstance(data, dict):
        return None
    return (data.get("saved_at"), data.get("finished_label"),
            data.get("applied"), data.get("suggested_sens"),
            data.get("suggested_dpi"))


class MainView(QWidget):
    """主界面：左侧竖排导航 + 内容区，进场时从镜头推近处落位。"""

    settings_requested = Signal()
    calibration_requested = Signal(float, object)
    range_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._t = 0.0
        self._hover_settings = False
        self._hover_nav = -1
        self._active = 0
        self._switch_anim = None
        self._switch_value = None
        self._switch_prev = 0
        self._notice_key = None
        self._baseline = calib_store.load_result()
        self._baseline_token = _result_token(self._baseline)
        self._clock = QElapsedTimer()
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._build_home()
        self._build_range_page()

    # ---------- 首屏控件 ----------

    def _build_home(self):
        """标定入口的输入控件：装进独立容器，便于随页面切换一起位移淡出。"""
        self._home = QWidget(self)
        self._home.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._home.hide()

        sens, dpi = settings.load_calibration_start()
        self._dpi_open = dpi is not None
        # 分类：按游戏口径分（CS2 / VALORANT / APEX / OVERWATCH 2），默认沿用上次选的
        self._game = games.by_key(settings.load_calibration_game())

        self._sens_edit = self._make_edit("2.00")
        self._sens_edit.setText(_format_sens(sens))
        self._dpi_edit = self._make_edit("800")
        if dpi is not None:
            self._dpi_edit.setText(_format_dpi(dpi))
        self._dpi_edit.setVisible(self._dpi_open)

        self._dpi_link = LinkButton(
            tr("home.dpi_hide" if self._dpi_open else "home.dpi_show"),
            self._home, muted=True, size=12)
        self._dpi_link.clicked.connect(self._toggle_dpi)

        self._start_btn = RowButton(tr("home.start"), self._home,
                                    accent=True, center=True)
        self._start_btn.clicked.connect(self._submit)

        for edit in (self._sens_edit, self._dpi_edit):
            edit.returnPressed.connect(self._submit)
            edit.textEdited.connect(self._on_edit)

        self._layout_home()

    def _build_range_page(self):
        """靶场入口的控件容器：只承载进入按钮，标题与说明由自绘内容给出。"""
        self._range_page = QWidget(self)
        self._range_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._range_page.hide()

        self._enter_btn = RowButton(tr("range.enter"), self._range_page,
                                    accent=True, center=True)
        self._enter_btn.clicked.connect(self.range_requested.emit)

        self._layout_home()

    def _make_edit(self, placeholder):
        edit = QLineEdit(self._home)
        edit.setPlaceholderText(placeholder)
        edit.setStyleSheet(_INPUT_QSS)
        edit.setMaxLength(12)
        validator = QDoubleValidator(0.0, 100000.0, 4, edit)
        validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        validator.setLocale(QLocale.c())
        edit.setValidator(validator)
        return edit

    def retranslate(self):
        self._dpi_link.setText(tr("home.dpi_hide" if self._dpi_open else "home.dpi_show"))
        self._start_btn.setText(tr("home.start"))
        self._enter_btn.setText(tr("range.enter"))
        self._layout_home()
        self.update()

    def _home_metrics(self):
        w = self.width()
        x0 = RAIL_W + PAGE_PAD
        right = w - PAGE_PAD
        panel_x = x0 + LEFT_COL_W + COL_GAP
        btn_y = BTN_OPEN_Y if self._dpi_open else BTN_CLOSED_Y
        return {
            "x0": x0,
            "right": right,
            "panel_x": panel_x,
            "panel_w": max(260, right - panel_x),
            "btn_y": btn_y,
            "hint_y": btn_y + INPUT_H + 28,
            # 项目卡把整组控件框住：底边压在按钮下面 20px
            "card_h": btn_y + INPUT_H + 20 - CARD_TOP,
        }

    def _layout_home(self):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        ox, oy = RAIL_W, BODY_TOP
        self._home.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
        m = self._home_metrics()

        def place(widget, x, y, width, height):
            widget.setGeometry(int(x - ox), int(y - oy), int(width), int(height))

        place(self._sens_edit, m["x0"], SENS_TOP, SENS_W, INPUT_H)
        self._dpi_link.move(int(m["x0"] - ox), int(DPI_TOGGLE_Y - oy))
        place(self._dpi_edit, m["x0"], DPI_TOP, DPI_W, INPUT_H)
        place(self._start_btn, m["x0"], m["btn_y"], BTN_W, INPUT_H)
        if hasattr(self, "_range_page"):
            self._range_page.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
            self._enter_btn.setGeometry(int(m["x0"] - ox), int(RANGE_BTN_Y - oy),
                                        BTN_W, INPUT_H)
        self._sync_home_state()

    def _toggle_dpi(self):
        self._dpi_open = not self._dpi_open
        self._dpi_link.setText(tr("home.dpi_hide" if self._dpi_open else "home.dpi_show"))
        self._dpi_edit.setVisible(self._dpi_open)
        self._notice_key = None
        self._set_field_error(self._dpi_edit, False)
        self._layout_home()
        self.update()

    def _on_edit(self, _text):
        self._notice_key = None
        self._set_field_error(self._sens_edit, False)
        self._set_field_error(self._dpi_edit, False)
        self.update()

    # ---------- 分类（游戏口径） ----------

    def _category_rects(self):
        """分类胶囊的命中区，与 _paint_home 里画的是同一组矩形。"""
        x0 = self._home_metrics()["x0"]
        rects = []
        x = x0 + 44.0
        for game in games.GAMES:
            width = CATEGORY_CHIP_W.get(game.key, 72.0)
            rects.append((game, QRectF(x, CATEGORY_Y - 17.0, width, CATEGORY_CHIP_H)))
            x += width + CATEGORY_CHIP_GAP
        return rects

    def _set_game(self, key):
        """切分类：起点灵敏度换成该游戏的默认值，提示行清空。"""
        game = games.by_key(key)
        if game.key == self._game.key:
            return
        self._game = game
        self._sens_edit.setText(_format_sens(game.default))
        self._notice_key = None
        self._set_field_error(self._sens_edit, False)
        dpi = None
        text = self._dpi_edit.text().strip() if self._dpi_open else ""
        if text:
            try:
                dpi = float(text)
            except ValueError:
                dpi = None
        settings.save_calibration_start(game.default, dpi, game.key)
        self.update()

    @staticmethod
    def _set_field_error(edit, error):
        error = bool(error)
        if bool(edit.property("error")) == error:
            return
        edit.setProperty("error", error)
        edit.style().unpolish(edit)
        edit.style().polish(edit)
        edit.update()

    def show_notice(self, key):
        """在流程提示那一行显示一条文案（键名，随语言切换）。"""
        self._notice_key = key
        self.update()

    def _live_counts(self):
        """按当前分类的口径把输入框里的灵敏度换算成 counts/360；非法值返回 None。"""
        try:
            sens = float(self._sens_edit.text().strip())
        except ValueError:
            return None
        if not math.isfinite(sens) or sens <= 0:
            return None
        return self._game.counts_per_360(sens)

    def _submit(self):
        try:
            sens = float(self._sens_edit.text().strip())
        except ValueError:
            sens = None
        # 各游戏的灵敏度取值范围不同：越界按「灵敏度非法」处理，不做静默钳制
        sens_ok = (sens is not None and math.isfinite(sens) and sens > 0
                   and self._game.low <= sens <= self._game.high)

        dpi_text = self._dpi_edit.text().strip() if self._dpi_open else ""
        dpi = None
        dpi_ok = True
        if dpi_text:
            try:
                parsed = float(dpi_text)
            except ValueError:
                parsed = None
            dpi_ok = parsed is not None and math.isfinite(parsed) and parsed > 0
            dpi = parsed if dpi_ok else None

        self._set_field_error(self._sens_edit, not sens_ok)
        self._set_field_error(self._dpi_edit, not dpi_ok)
        if not sens_ok:
            self._notice_key = "home.error_sens"
            self.update()
            return
        if not dpi_ok:
            self._notice_key = "home.error_dpi"
            self.update()
            return

        settings.save_calibration_start(sens, dpi, self._game.key)
        self._notice_key = "home.calib_starting"
        self.update()
        self.calibration_requested.emit(sens, dpi)

    def _load_baseline(self):
        """最近一次标定结果：读本地保存的汇总，转成面板需要的字段。"""
        data = self._baseline
        if not isinstance(data, dict):
            return None
        counts = data.get("counts360")
        if counts is None:
            return None
        try:
            counts = float(counts)
        except (TypeError, ValueError):
            return None
        return {
            "counts": counts,
            "sens": data.get("suggested_sens"),
            "cm360": data.get("cm360"),
            "last": data.get("finished_label"),
        }

    def refresh_baseline(self):
        """标定进程结束后重新读取本地结果；本次设为标定值时同步回填起点。"""
        self._baseline = calib_store.load_result()
        token = _result_token(self._baseline)
        if token != self._baseline_token:
            self._baseline_token = token
            self._fill_start_from_baseline()
        self.update()

    def _fill_start_from_baseline(self):
        """左键设为标定值后，把建议值填进起点输入框并记作下次起点。

        只在结果带有 applied 标记时生效；右键或 ESC“暂不设置”不会写文件，
        刷新时标记不变，因此不会覆盖用户已经填好的起点。
        """
        data = self._baseline
        if not isinstance(data, dict) or not data.get("applied"):
            return
        sens = _positive_number(data.get("suggested_sens"))
        if sens is None:
            return
        dpi = _positive_number(data.get("suggested_dpi"))
        self._sens_edit.setText(_format_sens(sens))
        self._set_field_error(self._sens_edit, False)
        if dpi is not None:
            self._dpi_edit.setText(_format_dpi(dpi))
            self._set_field_error(self._dpi_edit, False)
            if not self._dpi_open:
                self._dpi_open = True
                self._dpi_link.setText(tr("home.dpi_hide"))
                self._layout_home()
        try:
            settings.save_calibration_start(sens, dpi, self._game.key)
        except OSError as error:
            # 输入框仍已回填；配置写入失败只记录，不影响本次界面刷新
            print(f"[main] 保存标定起点失败：{error}")
        self._notice_key = "home.calib_applied"

    # ---------- 首屏显隐与动画 ----------

    def _page_widgets(self):
        widgets = [(0, self._home)]
        page = getattr(self, "_range_page", None)
        if page is not None:
            widgets.append((1, page))
        return widgets

    def _set_page_motion(self, widget, dx, dy, alpha):
        """把某页的控件容器整体移到 (dx, dy) 并设置透明度；透明度为 0 时直接隐藏。"""
        if alpha <= 0.002:
            if widget.isVisible():
                widget.hide()
            return
        effect = widget.graphicsEffect()
        if alpha >= 0.998:
            if effect is not None:
                widget.setGraphicsEffect(None)
            widget.move(int(round(RAIL_W + dx)), int(round(BODY_TOP + dy)))
        else:
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(widget)
                widget.setGraphicsEffect(effect)
            effect.setOpacity(float(alpha))
            widget.move(int(round(RAIL_W + dx)), int(round(BODY_TOP + dy)))
        if not widget.isVisible():
            widget.show()
            widget.raise_()

    def _sync_home_state(self):
        """让各页控件容器跟上入场动画与页面切换：位移和透明度与自绘内容一致。"""
        if not hasattr(self, "_home"):
            return
        raw = min(1.0, self._t / APPEAR_DUR) if APPEAR_DUR else 1.0
        progress = raw * raw * (3.0 - 2.0 * raw)
        value = self._switch_value
        if value is None:
            for index, widget in self._page_widgets():
                if index == self._active:
                    self._set_page_motion(widget, 0.0,
                                          APPEAR_LIFT * (1.0 - progress), progress)
                else:
                    self._set_page_motion(widget, 0.0, 0.0, 0.0)
            return
        if value <= 1.0:
            t = 1.0 - (1.0 - value) ** 3
            for index, widget in self._page_widgets():
                if index == self._switch_prev:
                    self._set_page_motion(widget, -SWITCH_SHIFT * t, 0.0, 1.0 - t)
                else:
                    self._set_page_motion(widget, 0.0, 0.0, 0.0)
        else:
            t = 1.0 - (1.0 - (value - 1.0)) ** 3
            for index, widget in self._page_widgets():
                if index == self._active:
                    self._set_page_motion(widget, SWITCH_SHIFT * (1.0 - t), 0.0, t)
                else:
                    self._set_page_motion(widget, 0.0, 0.0, 0.0)

    def resizeEvent(self, event):
        self._layout_home()
        super().resizeEvent(event)

    # ---------- 入场动画 ----------

    def start(self):
        self._t = 0.0
        self._clock.restart()
        self._last = 0.0
        self._sync_home_state()
        self._timer.start(int(STEP * 1000))

    def _tick(self):
        # 跟启动页一样按真实时间走：叠加层在侧渲染时，入场时长不会被拖长
        now = self._clock.elapsed() / 1000.0
        delta = min(max(now - self._last, 0.0), 0.1)
        self._last = now
        self._t += delta
        if self._t >= APPEAR_DUR:
            self._t = APPEAR_DUR
            self._timer.stop()
        self._sync_home_state()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        raw = min(1.0, self._t / APPEAR_DUR) if APPEAR_DUR else 1.0
        progress = raw * raw * (3.0 - 2.0 * raw)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor(theme.SHELL))

        # 镜头落位前有一段放大余量，用启动页的网格与暖光垫在下面：
        # 叠加层退场时，两页先在背景和光上接上，而不是整张画面被换掉。
        residual = 1.0 - progress
        if residual > 0.002:
            self._paint_residual(painter, rect, residual)

        focus = QPointF(rect.center().x(), rect.center().y() - 20.0)
        scale = 1.0 + APPEAR_SCALE * residual
        lift = residual
        painter.save()
        painter.setOpacity(progress)
        painter.translate(focus)
        painter.scale(scale, scale)
        painter.translate(-focus)

        # 左栏从左侧滑入，内容区稍后从下方浮上来，错开一点才有纵深。
        painter.save()
        painter.translate(-APPEAR_RAIL * lift, 0.0)
        self._paint_rail(painter, rect)
        self._paint_settings_button(painter, rect)
        painter.restore()

        painter.save()
        painter.translate(0.0, APPEAR_LIFT * lift)
        self._paint_header(painter, rect)
        self._paint_body(painter, rect)
        painter.restore()
        painter.restore()

        # 边缘细描线：不随缩放和位移走，始终贴合窗口圆角
        painter.setOpacity(progress)
        painter.setPen(QPen(QColor(theme.EDGE_HI), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5),
                                theme.RADIUS, theme.RADIUS)
        painter.setOpacity(1.0)

    @staticmethod
    def _paint_residual(painter, rect, strength):
        """启动页背景的残留：48px 网格与中心暖光，随落位一起淡出。"""
        painter.save()
        painter.setPen(QPen(QColor(255, 255, 255, int(5 * strength)), 1))
        step = 48
        x = rect.left() + step
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += step
        y = rect.top() + step
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += step

        center = QPointF(rect.center().x(), rect.center().y() - 36.0)
        gradient = QRadialGradient(center, 430.0)
        gradient.setColorAt(0.0, QColor(198, 112, 58, int(26 * strength)))
        gradient.setColorAt(0.55, QColor(198, 112, 58, int(8 * strength)))
        gradient.setColorAt(1.0, QColor(198, 112, 58, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRect(rect)
        painter.restore()

    # ---------- 左侧栏 ----------

    def _nav_rect(self, index):
        """左栏顶部四个导航项的命中区。"""
        cy = NAV_TOP + index * NAV_GAP
        return QRectF(10, cy - 22, RAIL_W - 20, 44)

    def _nav_at(self, pos):
        for index in range(NAV_COUNT):
            if self._nav_rect(index).contains(pos):
                return index
        return -1

    def _paint_rail(self, painter, rect):
        painter.fillRect(QRectF(rect.left(), rect.top(), RAIL_W, rect.height()), QColor(theme.BG))
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(rect.left() + RAIL_W, rect.top()),
                         QPointF(rect.left() + RAIL_W, rect.bottom()))

        center_x = rect.left() + RAIL_W / 2.0
        for index in range(NAV_COUNT):
            cy = rect.top() + NAV_TOP + index * NAV_GAP
            active = index == self._active
            hover = index == self._hover_nav and not active
            box = self._nav_rect(index).translated(rect.left(), rect.top())
            if active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 10))
                painter.drawRoundedRect(box, 10, 10)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(QRectF(rect.left() + 14, cy - 15, 2.5, 30), 1.2, 1.2)
            elif hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 6))
                painter.drawRoundedRect(box, 10, 10)

            color = QColor(theme.ACCENT_HI if active else
                           (theme.TEXT if hover else theme.TEXT_DIM))
            painter.setPen(QPen(color, 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            self._paint_icon(painter, index, QPointF(center_x, cy - 6), color)

            painter.setFont(ui_font(10, QFont.Weight.Medium))
            painter.setPen(QColor(theme.ACCENT_HI if active else
                                  (theme.TEXT if hover else theme.TEXT_FAINT)))
            painter.drawText(QRectF(rect.left(), cy + 6, RAIL_W, 14),
                             Qt.AlignmentFlag.AlignCenter, tr(NAV_KEYS[index]))

    def _settings_rect(self):
        """左栏底部的设置按钮命中区。"""
        return QRectF(10, self.height() - 74, RAIL_W - 20, 56)

    def _paint_settings_button(self, painter, rect):
        box = self._settings_rect()
        hover = self._hover_settings
        color = QColor(theme.ACCENT_HI if hover else theme.TEXT_DIM)

        if hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.drawRoundedRect(box, 10, 10)

        center = QPointF(box.center().x(), box.top() + 21)
        self._paint_gear(painter, center, color)

        label_font = QFont()
        label_font.setFamilies([theme.FONT_UI, "Microsoft YaHei", "Segoe UI"])
        label_font.setPixelSize(10)
        painter.setFont(label_font)
        painter.setPen(color)
        painter.drawText(QRectF(box.left(), box.top() + 35, box.width(), 16),
                         Qt.AlignmentFlag.AlignCenter, tr("nav.settings"))

    @staticmethod
    def _paint_gear(painter, center, color):
        """八齿齿轮轮廓，中心镂空。"""
        teeth = 8
        r_out, r_in, r_hole = 9.2, 6.6, 2.6
        path = QPainterPath()
        # 注意：PySide6 里在首次 moveTo 之前调用 setFillRule 会从原点拉出一条杂线，
        # 这里只描边不需要填充规则，放到建完路径之后再设置。
        for index in range(teeth):
            base = index * math.tau / teeth
            # 每个齿由两枚外缘点与两枚齿根点组成梯形，齿间由圆弧感折线衔接
            for offset, radius in ((-0.23, r_in), (-0.13, r_out),
                                   (0.13, r_out), (0.23, r_in)):
                angle = base + offset * math.tau / teeth
                point = QPointF(center.x() + math.cos(angle) * radius,
                                center.y() + math.sin(angle) * radius)
                if path.elementCount() == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
        path.closeSubpath()
        path.addEllipse(center, r_hole, r_hole)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(color, 1.25)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawPath(path)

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

    # ---------- 顶部标题 ----------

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

    # ---------- 内容区 ----------

    def _paint_body(self, painter, rect):
        area = QRectF(rect.left() + RAIL_W, rect.top() + BODY_TOP,
                      rect.width() - RAIL_W, rect.height() - BODY_TOP)
        value = self._switch_value
        if value is None:
            self._paint_body_content(painter, area, 0.0, 1.0, self._active)
            return

        painter.save()
        painter.setClipRect(area)
        if value <= 1.0:
            t = 1.0 - (1.0 - value) ** 3
            self._paint_body_content(painter, area, -SWITCH_SHIFT * t, 1.0 - t,
                                     self._switch_prev)
        else:
            t = 1.0 - (1.0 - (value - 1.0)) ** 3
            self._paint_body_content(painter, area, SWITCH_SHIFT * (1.0 - t), t,
                                     self._active)
        painter.restore()

    def _paint_body_content(self, painter, area, dx, alpha, page):
        """绘制某页内容；dx 为切换位移，alpha 为切换透明度。"""
        if alpha <= 0.0:
            return
        painter.save()
        painter.setOpacity(painter.opacity() * alpha)
        painter.translate(dx, 0.0)
        if page == 0:
            self._paint_home(painter, area)
        elif page == 1:
            self._paint_range(painter, area)
        else:
            self._paint_pending(painter, area, page)
        painter.restore()

    def _paint_home(self, painter, area):
        """标定入口页：分类 01「一次定位」下挂第一个项目（灵敏度标定）。

        左列自上而下是分类条 → 项目卡（卡里是起点灵敏度 / DPI / 开始标定），
        右列仍是当前基准与底部最近结果。
        """
        m = self._home_metrics()
        x0, right = m["x0"], m["right"]

        painter.setFont(ui_font(24, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, TITLE_Y), tr("home.title"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        desc_rect = QRectF(x0, DESC_Y, m["panel_x"] - x0 - 32, 44)
        painter.drawText(desc_rect,
                         Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignTop, tr("home.subtitle"))

        # 分类条：一行游戏胶囊，选中的那个用强调色描边
        painter.setFont(ui_font(10, QFont.Weight.DemiBold, 1.6))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, CATEGORY_Y + 4), tr("home.category"))
        for game, chip in self._category_rects():
            active = game.key == self._game.key
            if active:
                painter.setPen(QPen(QColor(theme.ACCENT_HI), 1.2))
                painter.setBrush(QColor(theme.ACCENT_HI).lighter(120))
                fill = QColor(theme.ACCENT_HI)
                fill.setAlpha(26)
                painter.setBrush(fill)
            else:
                painter.setPen(QPen(QColor(theme.EDGE), 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(chip.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
            painter.setFont(ui_font(10, QFont.Weight.DemiBold, 0.8))
            painter.setPen(QColor(theme.ACCENT_HI if active else theme.TEXT_DIM))
            painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, game.name)

        # 项目卡：整张卡是一个项目，选中态用左侧一道强调条表示
        card = QRectF(x0 - 16, CARD_TOP, LEFT_COL_W + 16, m["card_h"])
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.setBrush(QColor(255, 255, 255, 6))
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT_HI))
        painter.drawRoundedRect(
            QRectF(card.left() + 1.0, ITEM_Y - 16.0, 2.0, 20.0), 1.0, 1.0)
        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 0.4))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, ITEM_Y),
                         f"{tr('home.category_1')} · {tr('home.item_sens')}")
        painter.setFont(ui_font(10))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0 + 150, ITEM_Y), tr("home.current"))

        painter.setFont(ui_font(12, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, LABEL_Y), tr("home.start_label"))

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        note = self._game.note
        counts = self._live_counts()
        if counts:
            note = f"{note} · {counts:.0f} counts/360"
        painter.drawText(QPointF(x0 + SENS_W + 14, SENS_TOP + 28), note)

        if self._dpi_open:
            painter.setFont(ui_font(12, QFont.Weight.DemiBold))
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QPointF(x0, DPI_LABEL_Y), tr("home.dpi_label"))

        if self._notice_key:
            key = self._notice_key
            color = QColor(ERROR_COLOR if key.startswith("home.error") else theme.ACCENT_HI)
            text = tr(key)
        else:
            color = QColor(theme.TEXT_FAINT)
            text = tr("home.flow")
        painter.setFont(ui_font(11))
        painter.setPen(color)
        painter.drawText(QPointF(x0, m["hint_y"]), text)

        self._paint_baseline(painter, QRectF(m["panel_x"], PANEL_TOP, m["panel_w"], PANEL_H))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, RECENT_Y), QPointF(right, RECENT_Y))

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, RECENT_Y + 30), tr("home.recent"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, RECENT_Y + 58), tr("home.recent_empty"))

    def _paint_baseline(self, painter, panel):
        """右侧当前基准面板：读数 + 等价换算 + 上次标定。"""
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.setBrush(QColor(255, 255, 255, 4))
        painter.drawRoundedRect(panel.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        left = panel.left() + 26
        right = panel.right() - 26
        top = panel.top()
        data = self._load_baseline()
        counts = data.get("counts") if data else None
        has_data = counts is not None

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(left, top + 42), tr("home.baseline"))

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(left, top + 28, right - left, 18),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         tr("home.calibrated" if has_data else "home.uncalibrated"))

        number_text = f"{counts:.0f}" if has_data else "—"
        number_font = _mono_font(40, QFont.Weight.DemiBold)
        painter.setFont(number_font)
        painter.setPen(QColor(theme.TEXT if has_data else theme.TEXT_DIM))
        number_base = top + 122
        painter.drawText(QPointF(left, number_base), number_text)
        number_w = QFontMetrics(number_font).horizontalAdvance(number_text)
        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(left + number_w + 10, number_base), tr("home.counts_unit"))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(left, top + 152), QPointF(right, top + 152))

        sens = data.get("sens") if data else None
        self._paint_baseline_row(painter, left, right, top + 186,
                                 tr("home.equiv_sens"),
                                 _format_sens(sens) if sens is not None else "—",
                                 muted=sens is None)

        cm = data.get("cm360") if data else None
        if cm is not None:
            cm_text, cm_muted = f"{cm:.2f}", False
        elif data:
            cm_text, cm_muted = tr("home.cm360_need_dpi"), True
        else:
            cm_text, cm_muted = "—", True
        self._paint_baseline_row(painter, left, right, top + 222,
                                 tr("home.cm360"), cm_text, muted=cm_muted)

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(left, top + 246), QPointF(right, top + 246))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(left, top + 280), tr("home.last_calibration"))
        last = data.get("last") if data else None
        painter.setFont(_mono_font(12, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT_DIM if not last else theme.TEXT))
        painter.drawText(QRectF(left, top + 264, right - left, 20),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         last or tr("home.no_record"))

    @staticmethod
    def _paint_baseline_row(painter, left, right, baseline_y, label, value, muted=True):
        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(left, baseline_y), label)
        painter.setFont(_mono_font(14, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT_DIM if muted else theme.TEXT))
        painter.drawText(QRectF(left, baseline_y - 16, right - left, 20),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         value)

    def _paint_range(self, painter, area):
        """靶场入口页：标题与说明自绘，进入按钮由 _range_page 容器承载。"""
        x0 = RAIL_W + PAGE_PAD

        painter.setFont(ui_font(24, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, TITLE_Y), tr("range.title"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, DESC_Y, 560, 48),
                         Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignTop, tr("range.subtitle"))

        if self._notice_key:
            key = self._notice_key
            color = QColor(ERROR_COLOR if key.startswith("home.error") else theme.ACCENT_HI)
            text = tr(key)
        else:
            color = QColor(theme.TEXT_FAINT)
            sens, _dpi = settings.load_calibration_start()
            text = tr("range.sens_hint", sens=_format_sens(sens))
        painter.setFont(ui_font(11))
        painter.setPen(color)
        painter.drawText(QPointF(x0, RANGE_BTN_Y + INPUT_H + 28), text)

    def _paint_pending(self, painter, area, page):
        """记录与换算两个导航页的占位内容，接入对应功能后逐个替换。"""
        keys = {
            2: ("home.records_pending_title", "home.records_pending_desc"),
            3: ("home.convert_pending_title", "home.convert_pending_desc"),
        }
        title_key, desc_key = keys.get(page, keys[2])
        center = area.center()

        painter.setFont(ui_font(15))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(area.left(), center.y() - 26, area.width(), 24),
                         Qt.AlignmentFlag.AlignCenter, tr(title_key))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(93, 99, 109))
        painter.drawText(QRectF(area.left(), center.y() + 2, area.width(), 22),
                         Qt.AlignmentFlag.AlignCenter, tr(desc_key))

        painter.setPen(QPen(QColor(theme.ACCENT), 1.2))
        half = 22
        painter.drawLine(QPointF(center.x() - half, center.y() - 52),
                         QPointF(center.x() + half, center.y() - 52))

    # ---------- 页面切换 ----------

    def _switch_to(self, index):
        """切换左栏导航对应的页面：内容区左滑过渡，首屏控件跟着一起走。"""
        if index == self._active or index < 0 or index >= NAV_COUNT:
            return
        self._switch_prev = self._active
        self._active = index
        self._notice_key = None
        if self._switch_anim is not None:
            self._switch_anim.stop()
            self._switch_anim = None

        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(2.0)
        anim.setDuration(SWITCH_MS * 2)
        anim.setEasingCurve(QEasingCurve.Type.Linear)
        anim.valueChanged.connect(self._on_switch_value)
        anim.finished.connect(self._finish_switch)
        self._switch_anim = anim
        self._switch_value = 0.0
        anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
        self._sync_home_state()
        self.update()

    def _on_switch_value(self, value):
        self._switch_value = float(value)
        self._sync_home_state()
        self.update()

    def _finish_switch(self):
        self._switch_anim = None
        self._switch_value = None
        self._sync_home_state()
        self.update()

    # ---------- 鼠标交互 ----------

    def mouseMoveEvent(self, event):
        pos = event.position()
        nav = self._nav_at(pos)
        hover = self._settings_rect().contains(pos)
        if nav != self._hover_nav or hover != self._hover_settings:
            self._hover_nav = nav
            self._hover_settings = hover
            interactive = hover or (nav >= 0 and nav != self._active)
            self.setCursor(Qt.CursorShape.PointingHandCursor if interactive
                           else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_settings or self._hover_nav != -1:
            self._hover_settings = False
            self._hover_nav = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._settings_rect().contains(pos):
                self.settings_requested.emit()
                event.accept()
                return
            nav = self._nav_at(pos)
            if nav >= 0:
                self._switch_to(nav)
                event.accept()
                return
            if self._active == 0:
                # 分类胶囊：点哪个游戏就切到哪个口径
                for game, chip in self._category_rects():
                    if chip.contains(pos):
                        self._set_game(game.key)
                        event.accept()
                        return
        super().mousePressEvent(event)
