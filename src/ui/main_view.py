"""
main_view
主界面：左侧导航 + 内容区。首屏是首页（左侧预留，右侧公告板，读本地公告缓存），
第二页是标定入口（起点灵敏度、当前基准、最近结果），第三页是靶场入口
（进入独立运行的全屏 3D 射击场），第四页是训练记录
（标定 / 靶场 / 点小球三类，读 ~/.aimprint/data/records.json），第五页是换算
（counts/360 与各游戏灵敏度双向换算）；进场时从镜头推近处落位。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

import config
from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QElapsedTimer,
                            QEvent, QLocale, QPointF, QRectF, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QDoubleValidator, QFont,
                           QFontMetrics, QPainter, QPainterPath, QPen,
                           QRadialGradient, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextDocument)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLineEdit, QWidget

from src.calib import games
from src.convert import convert_counts, convert_sens
from src.core import announcement, calib_store, record_store, settings
from src.core.i18n import get_language, tr
from src.ui import theme
from src.ui.widgets import (DropdownSelect, LinkButton, ModeCard, RowButton,
                            SegmentedControl, StepperValue, ui_font)

RAIL_W = 76
STEP = 0.016
APPEAR_DUR = 0.68
# 入场不是原地淡入，而是接着启动页的镜头继续落位：整体从略放大处缩回，
# 左栏与内容区错开一点跟上，像穿出隧道后画面在眼前定住。
APPEAR_SCALE = 0.065
APPEAR_RAIL = 14.0
APPEAR_LIFT = 12.0
NAV_COUNT = 5
NAV_TOP = 92
NAV_GAP = 58
SWITCH_SHIFT = 30
SWITCH_MS = 200
NAV_KEYS = ("home.nav_home", "home.nav_calibration", "home.nav_range",
            "home.nav_records", "home.nav_convert")

# 首屏纵向节奏（px，窗口内容区坐标）
BODY_TOP = 120
PAGE_PAD = 34
LEFT_COL_W = 470
COL_GAP = 40
TITLE_Y = 168
DESC_Y = 182
# 标定入口左上：分类行（标签 + 下拉）→ 分隔线 → 起点输入与操作
CATEGORY_TOP = 218
CATEGORY_H = 32
RULE_Y = 268
ITEM_Y = 294
LABEL_Y = 322
SENS_TOP = 330
INPUT_H = 46
SENS_W = 220
DPI_TOGGLE_Y = 380
DPI_W = 160
BTN_W = 200
BTN_CLOSED_Y = 422
BTN_OPEN_Y = 442
# 靶场页：左侧分类与灵敏度，右侧两张模式卡片
RANGE_MODES_TOP = 202
RANGE_CARD_H = 92
RANGE_CARD_GAP = 16
RANGE_HINT_Y = 410
# 记录页：分类分段控件 + 可滚动记录卡片
RECORDS_SEG_Y = 228
RECORDS_SEG_W = 480
RECORDS_DEL_W = 46.0
RECORDS_TOP = 300
RECORDS_CARD_H = 92
RECORDS_CARD_GAP = 10
RECORDS_PITCH = RECORDS_CARD_H + RECORDS_CARD_GAP
RECORDS_BOTTOM_PAD = 34
PANEL_TOP = 138
RECENT_Y = 560
# 首页公告板：右侧整列，内部可滚动
BOARD_PAD = 24
BOARD_HEAD_H = 60
UNREAD_DOT = "#e0604a"
# 首页左侧：程序简介与三步训练流程
HOME_INTRO_TITLE_Y = 252
HOME_INTRO_TOP = 270
HOME_INTRO_H = 64
HOME_INTRO_LINE_Y = 362
HOME_STEPS_TITLE_Y = 396
HOME_STEP_TOP = 416
HOME_STEP_PITCH = 68
HOME_STAR_Y = 620
HOME_STEP_KEYS = (
    ("home.step1_title", "home.step1_desc"),
    ("home.step2_title", "home.step2_desc"),
    ("home.step3_title", "home.step3_desc"),
)
# 换算页：左列口径与数值输入，右列 counts/360 与 cm/360，底部四列排各游戏灵敏度
CONVERT_COUNTS = "counts"
CONVERT_RESULT_RULE_Y = PANEL_TOP + 146
CONVERT_RESULT_Y = PANEL_TOP + 186
CONVERT_HINT_Y = 444
CONVERT_HINT_OPEN_Y = 468
CONVERT_GAMES_RULE_Y = 488
CONVERT_GAMES_TITLE_Y = 516
CONVERT_GAMES_TOP = 528
CONVERT_ROW_PITCH = 40
CONVERT_ROW_BASELINE = 22
CONVERT_COLS = 4
CONVERT_COL_GAP = 24
CONVERT_BOTTOM_PAD = 24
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


def _game_of(key):
    """按分类键取游戏口径；旧记录没有 game 或键未知时返回 None。"""
    for game in games.GAMES:
        if game.key == key:
            return game
    return None


def _record_number(value):
    """记录里的数值字段转 float；缺失或非法时返回 None，显示为占位符。"""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _fmt_sens_opt(value):
    number = _record_number(value)
    return _format_sens(number) if number is not None and number > 0 else "—"


def _fmt_int(value, digits=0, suffix=""):
    number = _record_number(value)
    return "—" if number is None else f"{number:.{digits}f}{suffix}"


def _fmt_pct(value, scale=100.0):
    """比率（0..1）转百分比；fit_pct 这类已是 0..100 的传 scale=1.0。"""
    number = _record_number(value)
    return "—" if number is None else f"{number * scale:.0f}%"


def _fmt_ratio(part, total):
    a, b = _record_number(part), _record_number(total)
    return "—" if a is None or b is None else f"{a:.0f}/{b:.0f}"


def _fmt_spread(value):
    number = _record_number(value)
    return "—" if number is None else f"±{number:.1f}%"


def _fmt_speed(value):
    number = _record_number(value)
    return "—" if number is None else f"{number:.0f} m/s"


def _fmt_duration(value):
    number = _record_number(value)
    if number is None:
        return "—"
    total = max(0, int(round(number)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _fmt_avg_time(value):
    number = _record_number(value)
    return "—" if number is None else f"{number:.2f}s"


def _fmt_error(value):
    number = _record_number(value)
    return "—" if number is None else f"{number:.2f}°"


def _fmt_seconds(value):
    number = _record_number(value)
    return "—" if number is None else f"{number:.1f}s"


class MainView(QWidget):
    """主界面：左侧竖排导航 + 内容区，进场时从镜头推近处落位。"""

    settings_requested = Signal()
    calibration_requested = Signal(float, object, str)
    range_requested = Signal(str, str)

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
        self._announcement = announcement.load()
        self._announce_unread = announcement.has_unread(self._announcement)
        self._announcement_scroll = 0.0
        self._announcement_target = 0.0
        self._announcement_anim = None
        self._board_doc = None
        self._board_key = None
        self._board_doc_height = 0.0
        self._clock = QElapsedTimer()
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._build_home_page()
        self._build_home()
        self._build_range_page()
        self._build_records_page()
        self._build_convert_page()

    # ---------- 首屏控件 ----------

    def _build_home_page(self):
        """首页控件容器：点星按钮，与其余页面共用切换/入场显隐。"""
        self._home_page = QWidget(self)
        self._home_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._home_page.hide()
        self._star_btn = RowButton(tr("home.star_github"), self._home_page,
                                   arrow=True, star=True)
        self._star_btn.clicked.connect(self._open_repo)

    def _build_home(self):
        """标定入口的输入控件：装进独立容器，便于随页面切换一起位移淡出。"""
        self._home = QWidget(self)
        self._home.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._home.hide()

        sens, dpi = settings.load_calibration_start()
        self._dpi_open = dpi is not None
        # 分类：按游戏口径分（CS2 / VALORANT / APEX / OVERWATCH 2），默认沿用上次选的
        self._game = games.by_key(settings.load_calibration_game())
        # 上次存的起点可能是别的分类留下的（比如 PUBG 的 50 拿到 CS2 上），
        # 不在当前分类的滑杆区间里就退回该游戏的出厂默认值
        if sens is None or not (self._game.low <= sens <= self._game.high):
            sens = self._game.default
        self._game_select = DropdownSelect(
            self._home, self._game_items(),
            index=[game.key for game in games.GAMES].index(self._game.key),
            width=200, height=CATEGORY_H)
        self._game_select.changed.connect(self._set_game)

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
        """靶场页控件：右侧两张模式卡片 + 左侧灵敏度步进框，其余由自绘内容给出。"""
        self._range_page = QWidget(self)
        self._range_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._range_page.hide()

        self._free_card = ModeCard(tr("range.mode_free"),
                                   tr("range.mode_free_desc"), self._range_page)
        self._free_card.clicked.connect(
            lambda: self.range_requested.emit("free", self._game.key))
        self._click_card = ModeCard(tr("range.mode_click"),
                                    tr("range.mode_click_desc"), self._range_page)
        self._click_card.clicked.connect(
            lambda: self.range_requested.emit("click", self._game.key))
        self._track_card = ModeCard(tr("range.mode_track"),
                                    tr("range.mode_track_desc"), self._range_page)
        self._track_card.clicked.connect(
            lambda: self.range_requested.emit("track", self._game.key))

        self._range_sens = StepperValue(
            float(self._sens_edit.text().strip()), self._game.low, self._game.high,
            step_button=0.5, step_wheel=0.01, parent=self._range_page)
        self._range_sens.changed.connect(self._on_range_sens)

        self._layout_home()

    def _build_records_page(self):
        """记录页：标定 / 靶场 / 点小球三个分类用分段控件切换，列表自绘。"""
        self._records_page = QWidget(self)
        self._records_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # 列表自绘在主界面上，但光标下的实际控件是这个铺满内容区的容器，
        # 必须由它跟踪并转交鼠标位置，删除叉号的悬停态才会生效
        self._records_page.setMouseTracking(True)
        self._records_page.installEventFilter(self)
        self._records_page.hide()
        self._records = []
        self._records_cat = "calibration"
        self._records_del_index = None
        self._records_scroll = 0.0
        self._records_target = 0.0
        self._records_anim = None
        self._records_seg = SegmentedControl(self._records_options(), self._records_page)
        self._records_seg.changed.connect(self._on_records_category)
        self._layout_home()

    def _build_convert_page(self):
        """换算页：口径下拉、数值与 DPI 输入放进独立容器，结果和游戏表自绘。"""
        self._convert_page = QWidget(self)
        self._convert_page.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._convert_page.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._convert_page.hide()
        self._convert_scroll = 0.0
        self._convert_target = 0.0
        self._convert_anim = None

        start_sens = float(self._sens_edit.text().strip())
        start_dpi = settings.load_calibration_start()[1]
        game = self._game
        baseline = self._load_baseline()
        counts = baseline.get("counts") if baseline else None
        # 有标定基准就从 counts/360 起步；还没标定就先用当前分类的起点灵敏度
        if counts is not None and counts > 0:
            self._convert_source = CONVERT_COUNTS
            text = f"{counts:.0f}"
        else:
            self._convert_source = game.key
            text = _format_sens(start_sens)
        self._convert_dpi_open = start_dpi is not None

        items = self._convert_source_items()
        self._convert_source_select = DropdownSelect(
            self._convert_page, items,
            index=[key for key, _ in items].index(self._convert_source),
            width=200, height=CATEGORY_H)
        self._convert_source_select.changed.connect(self._set_convert_source)

        self._convert_edit = self._make_edit("0.00", self._convert_page)
        self._convert_edit.setText(text)
        self._convert_edit.textEdited.connect(self._on_convert_edit)

        self._convert_dpi_edit = self._make_edit("800", self._convert_page)
        if start_dpi is not None:
            self._convert_dpi_edit.setText(_format_dpi(start_dpi))
        self._convert_dpi_edit.setVisible(self._convert_dpi_open)
        self._convert_dpi_edit.textEdited.connect(self._on_convert_edit)

        self._convert_dpi_link = LinkButton(
            tr("home.dpi_hide" if self._convert_dpi_open else "home.dpi_show"),
            self._convert_page, muted=True, size=12)
        self._convert_dpi_link.clicked.connect(self._toggle_convert_dpi)
        self._layout_home()

    def _make_edit(self, placeholder, parent=None):
        edit = QLineEdit(self._home if parent is None else parent)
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
        self._star_btn.setText(tr("home.star_github"))
        self._free_card.setText(tr("range.mode_free"), tr("range.mode_free_desc"))
        self._click_card.setText(tr("range.mode_click"), tr("range.mode_click_desc"))
        self._track_card.setText(tr("range.mode_track"), tr("range.mode_track_desc"))
        self._records_seg.setOptions(self._records_options())
        self._convert_source_select.set_items(self._convert_source_items())
        self._convert_dpi_link.setText(
            tr("home.dpi_hide" if self._convert_dpi_open else "home.dpi_show"))
        self._layout_home()
        self._invalidate_board()
        self._reset_scroll("_announcement")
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
            "btn_y": btn_y,
            "hint_y": btn_y + INPUT_H + 32,
        }

    def _layout_home(self):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        ox, oy = RAIL_W, BODY_TOP
        self._home_page.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
        self._home.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
        m = self._home_metrics()

        def place(widget, x, y, width, height):
            widget.setGeometry(int(x - ox), int(y - oy), int(width), int(height))

        place(self._sens_edit, m["x0"], SENS_TOP, SENS_W, INPUT_H)
        # 分类标签与下拉同一行，下拉紧跟标签（中英文标签宽度不同）
        caption_w = QFontMetrics(
            ui_font(10, QFont.Weight.DemiBold, 1.6)).horizontalAdvance(tr("home.category"))
        place(self._game_select, m["x0"] + caption_w + 12, CATEGORY_TOP, 200, CATEGORY_H)
        # 收起时链接单独一行；展开时链接跟在 DPI 输入框右侧并垂直居中
        link_x, link_y = m["x0"], DPI_TOGGLE_Y
        if self._dpi_open:
            link_x = m["x0"] + DPI_W + 14
            link_y = DPI_TOGGLE_Y + (INPUT_H - self._dpi_link.height()) // 2
        self._dpi_link.move(int(link_x - ox), int(link_y - oy))
        place(self._dpi_edit, m["x0"], DPI_TOGGLE_Y, DPI_W, INPUT_H)
        place(self._start_btn, m["x0"], m["btn_y"], BTN_W, INPUT_H)
        star_w = QFontMetrics(ui_font(13, QFont.Weight.Medium)).horizontalAdvance(
            tr("home.star_github")) + 86
        place(self._star_btn, m["x0"], HOME_STAR_Y, star_w, INPUT_H)
        if hasattr(self, "_range_page"):
            self._range_page.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
            card_w = max(0, int(m["right"] - m["panel_x"]))
            self._free_card.setGeometry(int(m["panel_x"] - ox),
                                        int(RANGE_MODES_TOP - oy), card_w, RANGE_CARD_H)
            self._click_card.setGeometry(
                int(m["panel_x"] - ox),
                int(RANGE_MODES_TOP + RANGE_CARD_H + RANGE_CARD_GAP - oy),
                card_w, RANGE_CARD_H)
            self._track_card.setGeometry(
                int(m["panel_x"] - ox),
                int(RANGE_MODES_TOP + 2.0 * (RANGE_CARD_H + RANGE_CARD_GAP) - oy),
                card_w, RANGE_CARD_H)
            self._range_sens.setGeometry(int(m["x0"] - ox), int(SENS_TOP - oy),
                                         SENS_W, INPUT_H)
        if hasattr(self, "_records_page"):
            self._records_page.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
            self._records_seg.setGeometry(int(m["x0"] - ox),
                                          int(RECORDS_SEG_Y - oy),
                                          RECORDS_SEG_W, INPUT_H)
        if hasattr(self, "_convert_page"):
            self._convert_page.setGeometry(RAIL_W, BODY_TOP, max(0, w - ox), max(0, h - oy))
            caption_w = QFontMetrics(
                ui_font(10, QFont.Weight.DemiBold, 1.6)).horizontalAdvance(tr("convert.source"))
            place(self._convert_source_select, m["x0"] + caption_w + 12, CATEGORY_TOP,
                  200, CATEGORY_H)
            place(self._convert_edit, m["x0"], SENS_TOP, SENS_W, INPUT_H)
            link_x, link_y = m["x0"], DPI_TOGGLE_Y
            if self._convert_dpi_open:
                link_x = m["x0"] + DPI_W + 14
                link_y = DPI_TOGGLE_Y + (INPUT_H - self._convert_dpi_link.height()) // 2
            self._convert_dpi_link.move(int(link_x - ox), int(link_y - oy))
            place(self._convert_dpi_edit, m["x0"], DPI_TOGGLE_Y, DPI_W, INPUT_H)
        self._sync_home_state()

    @staticmethod
    def _open_repo():
        QDesktopServices.openUrl(QUrl(config.APP_REPO_URL))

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

    def _game_items(self):
        return [(game.key, game.name) for game in games.GAMES]

    def _set_game(self, key):
        """切分类：起点灵敏度换成该游戏的默认值，换算页口径跟着换，提示行清空。"""
        game = games.by_key(key)
        self._game_select.set_key(game.key)
        if game.key == self._game.key:
            return
        self._game = game
        self._sens_edit.setText(_format_sens(game.default))
        self._range_sens.set_range(game.low, game.high)
        self._range_sens.set_value(game.default)
        self._sync_convert_game(game)
        self._notice_key = None
        self._set_field_error(self._sens_edit, False)
        dpi = None
        text = self._dpi_edit.text().strip() if self._dpi_open else ""
        if text:
            try:
                dpi = float(text)
            except ValueError:
                dpi = None
        try:
            settings.save_calibration_start(game.default, dpi, game.key)
        except OSError as error:
            # 配置写不进去不影响本次切换，只是下次启动不记得这个分类
            print(f"[main] 保存标定分类失败：{error}")
        self.update()

    def _sync_convert_game(self, game):
        """全局分类切换后，换算页若停在游戏口径就跟着换，保持同一物理灵敏度。"""
        if self._convert_source == CONVERT_COUNTS:
            return
        result, valid, _dpi_ok = self._convert_state()
        counts = (result.counts360 if valid and result is not None
                  else game.counts_per_360(game.default))
        self._convert_source = game.key
        self._convert_source_select.set_key(game.key)
        self._convert_edit.setText(_format_sens(game.sens_for_counts(counts)))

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
        self._range_sens.set_value(sens)
        self._notice_key = "home.calib_starting"
        self.update()
        self.calibration_requested.emit(sens, dpi, self._game.key)

    def _on_range_sens(self, value):
        """靶场页局外调灵敏度：同步标定页输入并写回配置，三处始终同一个值。"""
        self._sens_edit.setText(_format_sens(value))
        self._set_field_error(self._sens_edit, False)
        self._notice_key = None
        dpi = None
        text = self._dpi_edit.text().strip() if self._dpi_open else ""
        if text:
            try:
                dpi = float(text)
            except ValueError:
                dpi = None
        try:
            settings.save_calibration_start(value, dpi, self._game.key)
        except OSError as error:
            print(f"[main] 保存灵敏度失败：{error}")
        self.update()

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
        if counts <= 0:
            return None
        last_game = _game_of(data.get("game"))
        return {
            "counts": counts,
            # 等价灵敏度按当前全局分类的口径换算；counts/360 与分类无关
            "sens": self._game.sens_for_counts(counts),
            "cm360": data.get("cm360"),
            "last": data.get("finished_label"),
            "last_game": last_game.name if last_game is not None else "",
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
        game = _game_of(data.get("game"))
        counts = _record_number(data.get("counts360"))
        if (game is not None and game.key != self._game.key
                and counts is not None and counts > 0):
            # 标定时的分类与当前全局分类不同：按 counts 换算成当前分类的值
            sens = self._game.sens_for_counts(counts)
        else:
            sens = _positive_number(data.get("suggested_sens"))
        if sens is None or sens <= 0:
            return
        dpi = _positive_number(data.get("suggested_dpi"))
        self._sens_edit.setText(_format_sens(sens))
        self._range_sens.set_value(sens)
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

    # ---------- 换算页 ----------

    def _convert_source_items(self):
        return [(CONVERT_COUNTS, "counts/360")] + [(game.key, game.name)
                                                   for game in games.GAMES]

    def _convert_dpi_state(self):
        """返回 (DPI 或 None, 是否合法)；未展开或留空视为合法且不填 DPI。"""
        if not self._convert_dpi_open:
            return None, True
        text = self._convert_dpi_edit.text().strip()
        if not text:
            return None, True
        try:
            value = float(text)
        except ValueError:
            return None, False
        if not math.isfinite(value) or value <= 0:
            return None, False
        return value, True

    def _convert_state(self):
        """按界面当前口径与输入算换算：返回 (结果或 None, 输入合法, DPI 合法)。"""
        try:
            value = float(self._convert_edit.text().strip())
        except ValueError:
            value = None
        valid = value is not None and math.isfinite(value) and value > 0
        dpi, dpi_ok = self._convert_dpi_state()
        if not valid:
            return None, False, dpi_ok
        if self._convert_source == CONVERT_COUNTS:
            return convert_counts(value, dpi), True, dpi_ok
        return convert_sens(games.by_key(self._convert_source), value, dpi), True, dpi_ok

    def _set_convert_source(self, key):
        """切口径：保留同一物理灵敏度（同一 counts/360），把数值换成新口径下的写法。"""
        if key == self._convert_source:
            return
        result, valid, _dpi_ok = self._convert_state()
        counts = result.counts360 if valid and result is not None else None
        self._convert_source = key if key == CONVERT_COUNTS else games.by_key(key).key
        if counts is None:
            counts = self._game.counts_per_360(self._game.default)
        if self._convert_source == CONVERT_COUNTS:
            text = f"{counts:.0f}"
        else:
            text = _format_sens(games.by_key(self._convert_source).sens_for_counts(counts))
        self._convert_edit.setText(text)
        self.update()

    def _on_convert_edit(self, _text):
        self.update()

    def _toggle_convert_dpi(self):
        self._convert_dpi_open = not self._convert_dpi_open
        self._convert_dpi_link.setText(
            tr("home.dpi_hide" if self._convert_dpi_open else "home.dpi_show"))
        self._convert_dpi_edit.setVisible(self._convert_dpi_open)
        self._layout_home()
        self.update()

    def _convert_max_scroll(self):
        rows = (len(games.GAMES) + CONVERT_COLS - 1) // CONVERT_COLS
        visible = max(0.0, self.height() - CONVERT_BOTTOM_PAD - CONVERT_GAMES_TOP)
        return max(0.0, rows * CONVERT_ROW_PITCH - visible)

    def _clamp_convert_scroll(self):
        limit = self._convert_max_scroll()
        self._stop_scroll_anim("_convert")
        self._convert_scroll = max(0.0, min(self._convert_scroll, limit))
        self._convert_target = self._convert_scroll

    # ---------- 首屏显隐与动画 ----------

    def _page_widgets(self):
        widgets = []
        home = getattr(self, "_home_page", None)
        if home is not None:
            widgets.append((0, home))
        widgets.append((1, self._home))
        page = getattr(self, "_range_page", None)
        if page is not None:
            widgets.append((2, page))
        records = getattr(self, "_records_page", None)
        if records is not None:
            widgets.append((3, records))
        convert = getattr(self, "_convert_page", None)
        if convert is not None:
            widgets.append((4, convert))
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

            if index == 0 and self._announce_unread:
                # 有新公告：首页图标右上角红点，查看后消失
                dot = QPointF(center_x + 11, cy - 16)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.BG))
                painter.drawEllipse(dot, 5.2, 5.2)
                painter.setBrush(QColor(UNREAD_DOT))
                painter.drawEllipse(dot, 3.2, 3.2)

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
            path = QPainterPath()
            path.moveTo(x - 8.5, y - 1.0)
            path.lineTo(x, y - 8.5)
            path.lineTo(x + 8.5, y - 1.0)
            path.moveTo(x - 5.8, y - 1.5)
            path.lineTo(x - 5.8, y + 7.5)
            path.lineTo(x + 5.8, y + 7.5)
            path.lineTo(x + 5.8, y - 1.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        elif index == 1:
            painter.drawEllipse(center, 8, 8)
            painter.drawEllipse(center, 2.4, 2.4)
        elif index == 2:
            painter.drawLine(QPointF(x - 9, y), QPointF(x - 3, y))
            painter.drawLine(QPointF(x + 3, y), QPointF(x + 9, y))
            painter.drawLine(QPointF(x, y - 9), QPointF(x, y - 3))
            painter.drawLine(QPointF(x, y + 3), QPointF(x, y + 9))
            painter.drawEllipse(center, 1.6, 1.6)
        elif index == 3:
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
            self._paint_home_page(painter, area)
        elif page == 1:
            self._paint_calibration_page(painter, area)
        elif page == 2:
            self._paint_range(painter, area)
        elif page == 3:
            self._paint_records(painter, area)
        else:
            self._paint_convert(painter, area)
        painter.restore()

    # ---------- 首页：公告板 ----------

    def apply_announcement(self, data):
        """启动拉取完成后由主线程调用：刷新公告板与未读红点。"""
        self._announcement = data if isinstance(data, dict) else announcement.load()
        self._announce_unread = announcement.has_unread(self._announcement)
        self._reset_scroll("_announcement")
        self._invalidate_board()
        self.update()

    def _invalidate_board(self):
        self._board_doc = None
        self._board_key = None
        self._board_doc_height = 0.0

    def _mark_announcement_viewed(self):
        """用户看到当前公告（点击公告板或首页导航 / 离开首页）后清掉红点。"""
        if not self._announce_unread:
            return
        self._announcement = announcement.mark_viewed()
        self._announce_unread = False
        self._invalidate_board()
        self.update()

    def _board_rects(self):
        """公告板外框与正文区（右侧整列，左侧留给后续首页内容）。"""
        x0 = RAIL_W + PAGE_PAD
        right = self.width() - PAGE_PAD
        bx = x0 + LEFT_COL_W + COL_GAP
        board = QRectF(bx, PANEL_TOP, max(260.0, right - bx),
                       max(180.0, self.height() - PAGE_PAD - PANEL_TOP))
        content = QRectF(board.left() + BOARD_PAD, board.top() + BOARD_HEAD_H + 18,
                         max(120.0, board.width() - BOARD_PAD * 2),
                         max(60.0, board.height() - BOARD_HEAD_H - 38))
        return board, content

    def _board_document(self, width):
        """按当前语言与程序版本生成公告板正文文档；无内容返回 None。"""
        lang = get_language()
        key = (id(self._announcement), lang, int(width))
        if self._board_doc is not None and self._board_key == key:
            return self._board_doc
        doc = self._build_board_doc(width, lang)
        self._board_doc = doc
        self._board_key = key
        self._board_doc_height = doc.size().height() if doc is not None else 0.0
        return doc

    def _build_board_doc(self, width, lang):
        data = self._announcement or {}
        current = announcement.current_text(data, lang, config.APP_VERSION)
        history = announcement.history_texts(data, lang, config.APP_VERSION)
        if not current and not history:
            return None

        doc = QTextDocument()
        doc.setDocumentMargin(0)
        cursor = QTextCursor(doc)
        started = [False]

        def add(text, font, color, top=0.0, bottom=0.0):
            lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for index, line in enumerate(lines):
                block = QTextBlockFormat()
                block.setTopMargin(top if index == 0 else 0.0)
                block.setBottomMargin(bottom if index == len(lines) - 1 else 0.0)
                block.setLineHeight(
                    155, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                char = QTextCharFormat()
                char.setFont(font)
                char.setForeground(QColor(color))
                if not started[0]:
                    cursor.setBlockFormat(block)
                    cursor.insertText(line, char)
                    started[0] = True
                else:
                    cursor.insertBlock(block, char)
                    cursor.insertText(line, char)

        if current:
            add(current, ui_font(13), theme.TEXT)
        if history:
            add(tr("home.announcement_history"),
                ui_font(11, QFont.Weight.DemiBold, 1.0), theme.ACCENT_HI,
                top=22 if current else 0, bottom=8)
            for version, text in history:
                add(version, _mono_font(11), theme.TEXT_FAINT, top=6, bottom=2)
                add(text, ui_font(12), theme.TEXT_DIM, bottom=6)
        doc.setTextWidth(width)
        return doc

    def _paint_home_page(self, painter, area):
        """首页：左侧程序简介与训练流程，右侧公告板显示当前公告与往期。"""
        x0 = RAIL_W + PAGE_PAD
        painter.setFont(ui_font(24, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, TITLE_Y), tr("home.nav_home"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, DESC_Y), tr("home.page_subtitle"))

        self._paint_home_intro(painter, x0)
        board, content = self._board_rects()
        self._paint_announcement_board(painter, board, content)

    def _paint_home_intro(self, painter, x0):
        """首页左侧：一句概述 + 三步训练流程，与右侧公告板左右分栏。"""
        width = LEFT_COL_W - 16

        painter.setFont(ui_font(19, QFont.Weight.DemiBold, 0.5))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, HOME_INTRO_TITLE_Y), tr("home.intro_title"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, HOME_INTRO_TOP, width, HOME_INTRO_H),
                         Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignTop, tr("home.intro_desc"))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, HOME_INTRO_LINE_Y),
                         QPointF(x0 + LEFT_COL_W, HOME_INTRO_LINE_Y))

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, HOME_STEPS_TITLE_Y), tr("home.steps_title"))

        for index, (title_key, desc_key) in enumerate(HOME_STEP_KEYS):
            top = HOME_STEP_TOP + index * HOME_STEP_PITCH
            painter.setFont(_mono_font(11, QFont.Weight.Medium))
            painter.setPen(QColor(theme.TEXT_FAINT))
            painter.drawText(QPointF(x0, top + 8), f"0{index + 1}")

            painter.setFont(ui_font(13, QFont.Weight.DemiBold))
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QPointF(x0 + 30, top + 9), tr(title_key))

            painter.setFont(ui_font(11))
            painter.setPen(QColor(theme.TEXT_DIM))
            painter.drawText(QRectF(x0 + 30, top + 17, width - 30, 42),
                             Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                             | Qt.AlignmentFlag.AlignTop, tr(desc_key))

    def _paint_announcement_board(self, painter, board, content):
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.setBrush(QColor(255, 255, 255, 4))
        painter.drawRoundedRect(board.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        left = board.left() + BOARD_PAD
        right = board.right() - BOARD_PAD
        top = board.top()

        title_font = ui_font(12, QFont.Weight.DemiBold, 1.0)
        painter.setFont(title_font)
        painter.setPen(QColor(theme.ACCENT_HI))
        title = tr("home.announcement_title")
        painter.drawText(QPointF(left, top + 42), title)
        if self._announce_unread:
            dot_x = left + QFontMetrics(title_font).horizontalAdvance(title) + 10
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(UNREAD_DOT))
            painter.drawEllipse(QPointF(dot_x, top + 37), 3.2, 3.2)

        current = (self._announcement or {}).get("current")
        if isinstance(current, dict):
            painter.setFont(_mono_font(11))
            painter.setPen(QColor(theme.TEXT_FAINT))
            painter.drawText(QRectF(left, top + 24, right - left, 20),
                             Qt.AlignmentFlag.AlignRight
                             | Qt.AlignmentFlag.AlignVCenter,
                             str(current.get("version") or ""))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(left, top + BOARD_HEAD_H), QPointF(right, top + BOARD_HEAD_H))

        doc = self._board_document(content.width())
        if doc is None:
            painter.setFont(ui_font(12))
            painter.setPen(QColor(theme.TEXT_FAINT))
            painter.drawText(content, Qt.AlignmentFlag.AlignCenter,
                             tr("home.announcement_empty"))
            return

        max_scroll = max(0.0, self._board_doc_height - content.height())
        self._announcement_scroll = max(0.0, min(self._announcement_scroll, max_scroll))
        self._announcement_target = max(0.0, min(self._announcement_target, max_scroll))
        painter.save()
        painter.setClipRect(content)
        painter.translate(content.left(), content.top() - self._announcement_scroll)
        doc.drawContents(painter)
        painter.restore()

        if max_scroll > 0.5:
            visible = content.height()
            thumb_h = max(28.0, visible * visible / max(1.0, self._board_doc_height))
            travel = visible - thumb_h
            thumb_top = content.top() + travel * self._announcement_scroll / max_scroll
            x = board.right() - 14
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.drawRoundedRect(QRectF(x, content.top(), 4, visible), 2, 2)
            painter.setBrush(QColor(theme.EDGE_HI))
            painter.drawRoundedRect(QRectF(x, thumb_top, 4, thumb_h), 2, 2)

    def _paint_calibration_page(self, painter, area):
        """标定入口页：左列起点输入（控件由容器承载），右列当前基准与底部最近结果。"""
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

        # 分类条：一行「分类」标签 + 一个下拉，全部类目竖着列在下拉里
        painter.setFont(ui_font(10, QFont.Weight.DemiBold, 1.6))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, CATEGORY_TOP + CATEGORY_H / 2 + 4), tr("home.category"))

        # 分类与起点输入之间一条细线收住上半区，不用卡片框
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, RULE_Y), QPointF(x0 + LEFT_COL_W, RULE_Y))

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 0.4))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, ITEM_Y),
                         f"{tr('home.category_1')} · {tr('home.item_sens')}")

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

        self._paint_baseline(painter, m)

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, RECENT_Y), QPointF(right, RECENT_Y))

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, RECENT_Y + 30), tr("home.recent"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, RECENT_Y + 58), tr("home.recent_empty"))

    def _paint_baseline(self, painter, m):
        """右侧当前基准：读数 + 等价换算 + 上次标定，用细线分隔、不套卡片。"""
        left = m["panel_x"]
        right = m["right"]
        top = PANEL_TOP
        data = self._load_baseline()
        counts = data.get("counts") if data else None
        has_data = counts is not None

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(left, top + 30), tr("home.baseline"))

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(left, top + 16, right - left, 18),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         tr("home.calibrated" if has_data else "home.uncalibrated"))

        number_text = f"{counts:.0f}" if has_data else "—"
        number_font = _mono_font(40, QFont.Weight.DemiBold)
        painter.setFont(number_font)
        painter.setPen(QColor(theme.TEXT if has_data else theme.TEXT_DIM))
        number_base = top + 108
        painter.drawText(QPointF(left, number_base), number_text)
        number_w = QFontMetrics(number_font).horizontalAdvance(number_text)
        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(left + number_w + 10, number_base), tr("home.counts_unit"))

        # 第一条分隔线与左列分类下的短线同高（RULE_Y）
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(left, top + 130), QPointF(right, top + 130))

        sens = data.get("sens") if data else None
        self._paint_baseline_row(painter, left, right, top + 168,
                                 tr("home.equiv_sens", game=self._game.name),
                                 _format_sens(sens) if sens is not None else "—",
                                 muted=sens is None)

        cm = data.get("cm360") if data else None
        if cm is not None:
            cm_text, cm_muted = f"{cm:.2f}", False
        elif data:
            cm_text, cm_muted = tr("home.cm360_need_dpi"), True
        else:
            cm_text, cm_muted = "—", True
        self._paint_baseline_row(painter, left, right, top + 206,
                                 tr("home.cm360"), cm_text, muted=cm_muted)

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(left, top + 232), QPointF(right, top + 232))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(left, top + 266), tr("home.last_calibration"))
        last = data.get("last") if data else None
        if last and data.get("last_game"):
            last = f"{data['last_game']} · {last}"
        painter.setFont(_mono_font(12, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT_DIM if not last else theme.TEXT))
        painter.drawText(QRectF(left, top + 250, right - left, 20),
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
        """靶场页：左侧分类与灵敏度，右侧训练模式卡片（卡片控件由 _range_page 承载）。"""
        x0 = RAIL_W + PAGE_PAD
        m = self._home_metrics()
        panel_x = m["panel_x"]

        painter.setFont(ui_font(24, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, TITLE_Y), tr("range.title"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, DESC_Y, 560, 40),
                         Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignTop, tr("range.subtitle"))

        # 分类行：全局分类只在这里显示当前档位，口径备注跟在名称后面
        caption_font = ui_font(10, QFont.Weight.DemiBold, 1.6)
        painter.setFont(caption_font)
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, CATEGORY_TOP + CATEGORY_H / 2 + 4), tr("home.category"))
        caption_w = QFontMetrics(caption_font).horizontalAdvance(tr("home.category"))
        name_x = x0 + caption_w + 12
        name_font = ui_font(15, QFont.Weight.DemiBold)
        painter.setFont(name_font)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(name_x, CATEGORY_TOP + 22), self._game.name)
        name_w = QFontMetrics(name_font).horizontalAdvance(self._game.name)
        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(name_x + name_w + 12, CATEGORY_TOP + 21),
                         self._game.note)

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, RULE_Y), QPointF(x0 + LEFT_COL_W, RULE_Y))

        painter.setFont(ui_font(12, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, LABEL_Y), tr("range.sens_label"))

        counts = self._game.counts_per_360(self._range_sens.value())
        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(x0 + SENS_W + 14, SENS_TOP + 28),
                         f"{counts:.0f} counts/360")

        if self._notice_key:
            key = self._notice_key
            color = QColor(ERROR_COLOR if key.startswith("home.error") else theme.ACCENT_HI)
            text = tr(key)
        else:
            color = QColor(theme.TEXT_FAINT)
            text = tr("range.sens_hint")
        painter.setFont(ui_font(11))
        painter.setPen(color)
        painter.drawText(QPointF(x0, RANGE_HINT_Y), text)

        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(panel_x, PANEL_TOP + 30), tr("range.mode_label"))

    # ---------- 记录页 ----------

    def _records_options(self):
        return (("calibration", tr("records.tab_calibration")),
                ("range", tr("records.tab_range")),
                ("click", tr("records.tab_click")),
                ("track", tr("records.tab_track")))

    def refresh_records(self):
        """重新读取本地记录（靶场/标定进程结束后调用）；停在记录页时立即重绘。"""
        self._records = record_store.load_records()
        self._records_del_index = None
        self._clamp_records_scroll()
        self.update()

    def _on_records_category(self, key):
        if key == self._records_cat:
            return
        self._records_cat = key
        self._reset_scroll("_records")
        self.update()

    def _reset_scroll(self, prefix):
        """回到顶部并停掉进行中的滚动动画。"""
        self._stop_scroll_anim(prefix)
        setattr(self, prefix + "_scroll", 0.0)
        setattr(self, prefix + "_target", 0.0)
        if prefix == "_records":
            self._records_del_index = None

    def _records_list_rect(self):
        x0 = RAIL_W + PAGE_PAD
        return QRectF(x0, RECORDS_TOP, self.width() - PAGE_PAD - x0,
                      self._records_visible_height())

    def _record_card_rect(self, index):
        list_rect = self._records_list_rect()
        top = list_rect.top() + index * RECORDS_PITCH - self._records_scroll
        return QRectF(list_rect.left(), top, list_rect.width(), RECORDS_CARD_H)

    @staticmethod
    def _record_delete_rect(card):
        """记录卡片右上角删除按钮的命中区域。"""
        cx = card.right() - 18.0 - 14.0
        cy = card.top() + 26.0
        return QRectF(cx - 15.0, cy - 15.0, 30.0, 30.0)

    def _record_delete_at(self, pos):
        """当前光标下的删除按钮对应的记录序号；不在记录页或未命中返回 None。"""
        if self._active != 3 or self._switch_value is not None or pos is None:
            return None
        list_rect = self._records_list_rect()
        if not list_rect.contains(pos):
            return None
        count = len(record_store.records_of(self._records_cat, self._records))
        offset = pos.y() - list_rect.top() + self._records_scroll
        index = int(offset // RECORDS_PITCH)
        if index < 0 or index >= count:
            return None
        card = self._record_card_rect(index)
        if not card.contains(pos):
            return None
        if not self._record_delete_rect(card).contains(pos):
            return None
        return index

    def _delete_record_at(self, pos):
        index = self._record_delete_at(pos)
        if index is None:
            return False
        records = record_store.records_of(self._records_cat, self._records)
        record_id = records[index].get("id")
        if not record_id or not record_store.delete_record(record_id):
            return False
        self._records = record_store.load_records()
        self._records_del_index = None
        self._clamp_records_scroll()
        self.update()
        return True

    def _records_visible_height(self):
        return max(0.0, self.height() - RECORDS_BOTTOM_PAD - RECORDS_TOP)

    def _records_max_scroll(self):
        count = len(record_store.records_of(self._records_cat, self._records))
        if count <= 0:
            return 0.0
        content = count * RECORDS_PITCH - RECORDS_CARD_GAP
        return max(0.0, content - self._records_visible_height())

    def _clamp_records_scroll(self):
        limit = self._records_max_scroll()
        self._stop_scroll_anim("_records")
        self._records_scroll = max(0.0, min(self._records_scroll, limit))
        self._records_target = self._records_scroll

    def _record_rows(self, kind):
        """把某一类记录转成 (时间, 摘要, [(标签, 数值, 是否主指标), ...], id) 列表。"""
        rows = []
        for record in record_store.records_of(kind, self._records):
            data = record.get("data") or {}
            saved = str(record.get("saved_at") or "")
            stamp = saved.replace("T", " ")[:16] if len(saved) >= 16 else (saved or "—")
            if kind == "calibration":
                meta, metrics = self._calibration_row(data)
            elif kind == "range":
                meta, metrics = self._range_row(data)
            elif kind == "track":
                meta, metrics = self._track_row(data)
            else:
                meta, metrics = self._click_row(data)
            game = _game_of(data.get("game"))
            if game is not None:
                meta = f"{game.name} · {meta}"
            rows.append((stamp, meta, metrics, record.get("id") or ""))
        return rows

    def _calibration_row(self, data):
        preset = data.get("preset")
        if preset not in ("loose", "standard", "strict"):
            preset = "standard"
        meta_key = ("records.calib_meta" if data.get("applied")
                    else "records.calib_meta_skipped")
        meta = tr(meta_key, preset=tr(f"records.calib_preset_{preset}"))
        dpi = _record_number(data.get("dpi"))
        metrics = [
            (tr("records.m_suggested"), _fmt_sens_opt(data.get("suggested_sens")), True),
            (tr("records.m_counts"), _fmt_int(data.get("counts360")), False),
            (tr("records.m_spread"), _fmt_spread(data.get("ci_pct")), False),
            (tr("records.m_valid"),
             _fmt_ratio(data.get("valid_count"), data.get("total_rounds")), False),
            (tr("records.m_start_sens"), _fmt_sens_opt(data.get("sens")), False),
            (tr("records.m_dpi"),
             _format_dpi(dpi) if dpi is not None and dpi > 0 else "—", False),
        ]
        return meta, metrics

    def _range_row(self, data):
        meta = tr("records.range_meta")
        metrics = [
            (tr("records.m_accuracy"), _fmt_pct(data.get("accuracy")), True),
            (tr("records.m_hits"), _fmt_ratio(data.get("hits"), data.get("shots")), False),
            (tr("records.m_sens"), _fmt_sens_opt(data.get("sens")), False),
            (tr("records.m_counts"), _fmt_int(data.get("counts360")), False),
            (tr("records.m_bullet"), _fmt_speed(data.get("bullet_speed")), False),
            (tr("records.m_duration"), _fmt_duration(data.get("duration")), False),
        ]
        return meta, metrics

    def _track_row(self, data):
        verdict = data.get("verdict")
        if verdict not in ("excellent", "good", "fair", "low"):
            verdict = "low"
        meta = tr("records.track_meta",
                  verdict=tr(f"records.click_verdict_{verdict}"),
                  duration=_fmt_int(data.get("duration"), suffix="s"))
        metrics = [
            (tr("records.m_fit"), _fmt_pct(data.get("fit_pct"), 1.0), True),
            (tr("records.m_on_target"), _fmt_pct(data.get("on_target_ratio")), False),
            (tr("records.m_error"), _fmt_error(data.get("avg_error")), False),
            (tr("records.m_breaks"), _fmt_int(data.get("breaks")), False),
            (tr("records.m_streak"), _fmt_seconds(data.get("longest_streak")), False),
            (tr("records.m_sens"), _fmt_sens_opt(data.get("sens")), False),
        ]
        return meta, metrics

    def _click_row(self, data):
        verdict = data.get("verdict")
        if verdict not in ("excellent", "good", "fair", "low"):
            verdict = "low"
        meta = tr("records.click_meta",
                  verdict=tr(f"records.click_verdict_{verdict}"),
                  one=_fmt_pct(data.get("one_tap_rate")),
                  pace=_fmt_pct(data.get("pace_ratio")),
                  path=_fmt_pct(data.get("directness")))
        metrics = [
            (tr("records.m_fit"), _fmt_pct(data.get("fit_pct"), 1.0), True),
            (tr("records.m_accuracy"), _fmt_pct(data.get("accuracy")), False),
            (tr("records.m_cleared"), _fmt_ratio(data.get("hits"), data.get("balls")), False),
            (tr("records.m_shots"), _fmt_int(data.get("shots")), False),
            (tr("records.m_sens"), _fmt_sens_opt(data.get("sens")), False),
            (tr("records.m_avg"), _fmt_avg_time(data.get("avg_time")), False),
        ]
        return meta, metrics

    def _paint_records(self, painter, area):
        """记录页：标题、分类切换（控件承载）与按分类滚动的记录卡片列表。"""
        x0 = RAIL_W + PAGE_PAD
        right = self.width() - PAGE_PAD

        painter.setFont(ui_font(24, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, TITLE_Y), tr("records.title"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, DESC_Y, right - x0, 40),
                         Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignTop, tr("records.subtitle"))

        rows = self._record_rows(self._records_cat)
        painter.setFont(_mono_font(12))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(x0 + RECORDS_SEG_W + 18, RECORDS_SEG_Y,
                                right - x0 - RECORDS_SEG_W - 18, INPUT_H),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         tr("records.count", n=len(rows)))

        list_rect = QRectF(x0, RECORDS_TOP, right - x0,
                           max(0.0, self._records_visible_height()))
        if not rows:
            self._paint_records_empty(painter, list_rect, self._records_cat)
            return

        painter.save()
        painter.setClipRect(list_rect)
        for index, (stamp, meta, metrics, record_id) in enumerate(rows):
            top = list_rect.top() + index * RECORDS_PITCH - self._records_scroll
            if top + RECORDS_CARD_H < list_rect.top() - 1:
                continue
            if top > list_rect.bottom() + 1:
                break
            card = QRectF(list_rect.left(), top, list_rect.width(), RECORDS_CARD_H)
            self._paint_record_card(
                painter, card, stamp, meta, metrics,
                can_delete=bool(record_id),
                delete_hover=index == self._records_del_index)
        painter.restore()

        limit = self._records_max_scroll()
        if limit > 0.5:
            self._paint_records_scrollbar(painter, list_rect, len(rows), limit)

    def _paint_record_card(self, painter, rect, stamp, meta, metrics,
                           can_delete=True, delete_hover=False):
        """单条记录：左上时间、右上摘要与删除按钮，下方一排等宽指标。"""
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.setBrush(QColor(255, 255, 255, 4))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        pad = 18.0
        del_w = RECORDS_DEL_W if can_delete else 0.0
        painter.setFont(_mono_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(rect.left() + pad, rect.top() + 27), stamp)

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(rect.left() + 150, rect.top() + 12,
                                rect.width() - 150 - pad - del_w, 22),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         meta)

        inner_left = rect.left() + pad
        col_w = (rect.width() - pad * 2 - del_w) / max(1, len(metrics))
        label_font = ui_font(10, QFont.Weight.Medium, 0.4)
        for index, (label, value, primary) in enumerate(metrics):
            cx = inner_left + index * col_w
            painter.setFont(label_font)
            painter.setPen(QColor(theme.TEXT_FAINT))
            painter.drawText(QPointF(cx, rect.top() + 58), label)
            painter.setFont(_mono_font(17, QFont.Weight.DemiBold if primary
                                       else QFont.Weight.Normal))
            painter.setPen(QColor(theme.ACCENT_HI if primary else theme.TEXT))
            painter.drawText(QPointF(cx, rect.top() + 82), value)

        if can_delete:
            box = self._record_delete_rect(rect)
            center = box.center()
            color = (QColor(ERROR_COLOR).lighter(126) if delete_hover
                     else QColor(theme.TEXT_FAINT))
            if delete_hover:
                painter.setPen(QPen(QColor(208, 101, 74, 130), 1.0))
                painter.setBrush(QColor(208, 101, 74, 42))
                painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
            pen = QPen(color, 2.2 if delete_hover else 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            arm = 5.0 if delete_hover else 4.5
            painter.drawLine(QPointF(center.x() - arm, center.y() - arm),
                             QPointF(center.x() + arm, center.y() + arm))
            painter.drawLine(QPointF(center.x() - arm, center.y() + arm),
                             QPointF(center.x() + arm, center.y() - arm))

    def _paint_records_scrollbar(self, painter, list_rect, count, limit):
        total = count * RECORDS_PITCH - RECORDS_CARD_GAP
        visible = list_rect.height()
        thumb_h = max(28.0, visible * visible / max(1.0, total))
        travel = visible - thumb_h
        thumb_top = list_rect.top() + (travel * self._records_scroll / limit
                                       if limit > 0 else 0.0)
        x = list_rect.right() + 10
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 10))
        painter.drawRoundedRect(QRectF(x, list_rect.top(), 4, visible), 2, 2)
        painter.setBrush(QColor(theme.EDGE_HI))
        painter.drawRoundedRect(QRectF(x, thumb_top, 4, thumb_h), 2, 2)

    def _paint_records_empty(self, painter, rect, kind):
        """该分类还没有记录时的空状态提示。"""
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.setBrush(QColor(255, 255, 255, 3))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        center = rect.center()
        painter.setPen(QPen(QColor(theme.ACCENT), 1.2))
        half = 22
        painter.drawLine(QPointF(center.x() - half, center.y() - 50),
                         QPointF(center.x() + half, center.y() - 50))

        painter.setFont(ui_font(14, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(rect.left(), center.y() - 28, rect.width(), 24),
                         Qt.AlignmentFlag.AlignCenter,
                         tr(f"records.empty_{kind}_title"))
        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(rect.left(), center.y() + 2, rect.width(), 22),
                         Qt.AlignmentFlag.AlignCenter,
                         tr(f"records.empty_{kind}_desc"))

    def _paint_convert(self, painter, area):
        """换算页：左侧口径与数值输入，右侧 counts/360 与 cm/360，底部四列排各游戏灵敏度。"""
        m = self._home_metrics()
        x0, right, panel_x = m["x0"], m["right"], m["panel_x"]

        painter.setFont(ui_font(24, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, TITLE_Y), tr("convert.title"))

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, DESC_Y, panel_x - x0 - 32, 44),
                         Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignTop, tr("convert.subtitle"))

        # 口径行：标签 + 下拉（下拉由容器承载）
        painter.setFont(ui_font(10, QFont.Weight.DemiBold, 1.6))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(x0, CATEGORY_TOP + CATEGORY_H / 2 + 4), tr("convert.source"))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, RULE_Y), QPointF(x0 + LEFT_COL_W, RULE_Y))

        result, valid, dpi_ok = self._convert_state()
        source = self._convert_source
        if source == CONVERT_COUNTS:
            label, note = "counts/360", tr("convert.note_counts")
        else:
            game = games.by_key(source)
            label = f"{game.name} {tr('convert.sens_label')}"
            note = game.note
            if result is not None:
                note = f"{note} · {result.counts360:.0f} counts/360"

        painter.setFont(ui_font(12, QFont.Weight.DemiBold))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x0, LABEL_Y), label)
        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(x0 + SENS_W + 14, SENS_TOP + 28), note)

        if not valid:
            color, hint = QColor(ERROR_COLOR), tr("convert.error_value")
        elif not dpi_ok:
            color, hint = QColor(ERROR_COLOR), tr("home.error_dpi")
        else:
            color, hint = QColor(theme.TEXT_FAINT), tr("convert.hint")
        painter.setFont(ui_font(11))
        painter.setPen(color)
        hint_y = CONVERT_HINT_OPEN_Y if self._convert_dpi_open else CONVERT_HINT_Y
        painter.drawText(QPointF(x0, hint_y), hint)

        # 右列：通用基准 counts/360 与 cm/360
        top = PANEL_TOP
        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(panel_x, top + 30), tr("convert.result"))

        number_text = f"{result.counts360:.0f}" if result is not None else "—"
        number_font = _mono_font(44, QFont.Weight.DemiBold)
        painter.setFont(number_font)
        painter.setPen(QColor(theme.TEXT if result is not None else theme.TEXT_DIM))
        number_base = top + 116
        painter.drawText(QPointF(panel_x, number_base), number_text)
        number_w = QFontMetrics(number_font).horizontalAdvance(number_text)
        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QPointF(panel_x + number_w + 10, number_base),
                         tr("home.counts_unit"))

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(panel_x, CONVERT_RESULT_RULE_Y),
                         QPointF(right, CONVERT_RESULT_RULE_Y))

        if result is None:
            cm_text, cm_muted = "—", True
        elif result.cm360 is not None:
            cm_text, cm_muted = f"{result.cm360:.2f}", False
        elif not dpi_ok:
            cm_text, cm_muted = "—", True
        else:
            cm_text, cm_muted = tr("home.cm360_need_dpi"), True
        self._paint_baseline_row(painter, panel_x, right, CONVERT_RESULT_Y,
                                 tr("home.cm360"), cm_text, muted=cm_muted)

        # 底部：各游戏灵敏度（四列一行，向下排；数量超出高度时可滚轮）
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, CONVERT_GAMES_RULE_Y),
                         QPointF(right, CONVERT_GAMES_RULE_Y))
        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 1.0))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0, CONVERT_GAMES_TITLE_Y), tr("convert.games"))

        visible_h = max(0.0, self.height() - CONVERT_BOTTOM_PAD - CONVERT_GAMES_TOP)
        limit = self._convert_max_scroll()
        self._convert_scroll = max(0.0, min(self._convert_scroll, limit))
        self._convert_target = max(0.0, min(self._convert_target, limit))
        col_w = (right - x0 - CONVERT_COL_GAP * (CONVERT_COLS - 1)) / CONVERT_COLS
        values = result.values if result is not None else {}
        source_key = None if source == CONVERT_COUNTS else source

        painter.save()
        painter.setClipRect(QRectF(x0, CONVERT_GAMES_TOP, right - x0, visible_h))
        for index, game in enumerate(games.GAMES):
            row, col = divmod(index, CONVERT_COLS)
            row_top = (CONVERT_GAMES_TOP + row * CONVERT_ROW_PITCH
                       - self._convert_scroll)
            if row_top + CONVERT_ROW_PITCH <= CONVERT_GAMES_TOP:
                continue
            if row_top >= CONVERT_GAMES_TOP + visible_h:
                break
            cx = x0 + col * (col_w + CONVERT_COL_GAP)
            baseline = row_top + CONVERT_ROW_BASELINE
            active = game.key == source_key
            value = values.get(game.key)

            painter.setFont(ui_font(13, QFont.Weight.Medium if active
                                    else QFont.Weight.Normal))
            painter.setPen(QColor(theme.ACCENT_HI if active else theme.TEXT_DIM))
            painter.drawText(QPointF(cx, baseline), game.name)

            value_text = _format_sens(value) if value is not None else "—"
            painter.setFont(_mono_font(15, QFont.Weight.DemiBold if active
                                      else QFont.Weight.Medium))
            value_w = QFontMetrics(painter.font()).horizontalAdvance(value_text)
            if active:
                color = QColor(theme.ACCENT_HI)
            elif value is not None:
                color = QColor(theme.TEXT)
            else:
                color = QColor(theme.TEXT_DIM)
            painter.setPen(color)
            painter.drawText(QPointF(cx + col_w - value_w, baseline), value_text)
        painter.restore()

        if limit > 0.0:
            thumb_h = max(28.0, visible_h * visible_h / max(1.0, visible_h + limit))
            travel = visible_h - thumb_h
            thumb_top = CONVERT_GAMES_TOP + travel * self._convert_scroll / limit
            x = right - 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.drawRoundedRect(QRectF(x, CONVERT_GAMES_TOP, 4, visible_h), 2, 2)
            painter.setBrush(QColor(theme.EDGE_HI))
            painter.drawRoundedRect(QRectF(x, thumb_top, 4, thumb_h), 2, 2)

    # ---------- 页面切换 ----------

    def _switch_to(self, index):
        """切换左栏导航对应的页面：内容区左滑过渡，首屏控件跟着一起走。"""
        if index == self._active or index < 0 or index >= NAV_COUNT:
            return
        self._switch_prev = self._active
        if self._switch_prev == 0:
            self._mark_announcement_viewed()
        self._active = index
        self._notice_key = None
        if index == 3:
            self._records = record_store.load_records()
            self._records_del_index = None
            self._clamp_records_scroll()
        if index == 4:
            self._clamp_convert_scroll()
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

    def _update_hover(self, pos):
        """按主界面坐标刷新导航 / 设置 / 删除叉号的悬停态；pos 为 None 表示离场。"""
        nav = self._nav_at(pos) if pos is not None else -1
        hover = pos is not None and self._settings_rect().contains(pos)
        del_hover = self._record_delete_at(pos) if pos is not None else None
        if (nav == self._hover_nav and hover == self._hover_settings
                and del_hover == self._records_del_index):
            return
        self._hover_nav = nav
        self._hover_settings = hover
        self._records_del_index = del_hover
        interactive = (hover or del_hover is not None
                       or (nav >= 0 and nav != self._active))
        cursor = (Qt.CursorShape.PointingHandCursor if interactive
                  else Qt.CursorShape.ArrowCursor)
        self.setCursor(cursor)
        records = getattr(self, "_records_page", None)
        if records is not None:
            records.setCursor(cursor)
        self.update()

    def mouseMoveEvent(self, event):
        self._update_hover(event.position())
        super().mouseMoveEvent(event)

    def eventFilter(self, obj, event):
        if obj is getattr(self, "_records_page", None):
            kind = event.type()
            if kind == QEvent.Type.MouseMove:
                local = event.position().toPoint()
                self._update_hover(QPointF(self._records_page.mapTo(self, local)))
            elif kind == QEvent.Type.Leave:
                self._update_hover(None)
        return super().eventFilter(obj, event)

    def _stop_scroll_anim(self, prefix):
        anim = getattr(self, prefix + "_anim", None)
        if anim is not None:
            anim.stop()
            setattr(self, prefix + "_anim", None)

    def _scroll_to(self, prefix, target):
        """平滑滚到目标位置：从当前显示值缓动过去，连续滚轮会接着更新目标。"""
        target = float(target)
        setattr(self, prefix + "_target", target)
        self._stop_scroll_anim(prefix)
        value_attr = prefix + "_scroll"
        start = float(getattr(self, value_attr))
        if abs(target - start) < 0.25:
            setattr(self, value_attr, target)
            self.update()
            return
        anim = QVariantAnimation(self)
        anim.setStartValue(start)
        anim.setEndValue(target)
        anim.setDuration(int(min(420, max(110, abs(target - start) * 1.2))))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(
            lambda value, attr=value_attr: self._on_scroll_value(attr, value))
        anim.finished.connect(
            lambda attr=prefix + "_anim": setattr(self, attr, None))
        setattr(self, prefix + "_anim", anim)
        anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def _on_scroll_value(self, attr, value):
        setattr(self, attr, float(value))
        if attr == "_records_scroll" and self._records_del_index is not None:
            self._records_del_index = None
        self.update()

    def wheelEvent(self, event):
        """首页公告板与记录页：滚轮上下翻看内容，其余页面交回默认处理。"""
        if self._active == 0 and self._switch_value is None:
            _board, content = self._board_rects()
            self._board_document(content.width())
            limit = max(0.0, self._board_doc_height - content.height())
            delta = event.angleDelta().y()
            if limit > 0.0 and delta:
                step = delta / 120.0 * 56.0
                target = max(0.0, min(self._announcement_target - step, limit))
                self._scroll_to("_announcement", target)
                event.accept()
                return
        if self._active == 3 and self._switch_value is None:
            limit = self._records_max_scroll()
            delta = event.angleDelta().y()
            if limit > 0.0 and delta:
                step = delta / 120.0 * RECORDS_PITCH
                target = max(0.0, min(self._records_target - step, limit))
                self._records_del_index = None
                self._scroll_to("_records", target)
                event.accept()
                return
        if self._active == 4 and self._switch_value is None:
            limit = self._convert_max_scroll()
            delta = event.angleDelta().y()
            if limit > 0.0 and delta:
                step = delta / 120.0 * CONVERT_ROW_PITCH
                target = max(0.0, min(self._convert_target - step, limit))
                self._scroll_to("_convert", target)
                event.accept()
                return
        super().wheelEvent(event)

    def leaveEvent(self, event):
        self._update_hover(None)
        super().leaveEvent(event)

    def _blur_convert_edits(self):
        focus = self.focusWidget()
        if focus is self._convert_edit or focus is self._convert_dpi_edit:
            self._convert_page.setFocus(Qt.FocusReason.MouseFocusReason)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._active == 4:
                self._blur_convert_edits()
            pos = event.position()
            if self._settings_rect().contains(pos):
                self.settings_requested.emit()
                event.accept()
                return
            if self._active == 3 and self._switch_value is None:
                if self._delete_record_at(pos):
                    event.accept()
                    return
            if self._active == 0 and self._switch_value is None:
                board, _content = self._board_rects()
                if board.contains(pos):
                    self._mark_announcement_viewed()
                    event.accept()
                    return
            nav = self._nav_at(pos)
            if nav >= 0:
                if nav == 0:
                    self._mark_announcement_viewed()
                self._switch_to(nav)
                event.accept()
                return
        super().mousePressEvent(event)
