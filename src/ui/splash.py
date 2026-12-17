"""
splash
启动动画与授权入口：粒子从四面飞入、拼装成 3D 枪械，落定后循环拆散成一团
点云再重新聚拢，点击后镜头前推进入主界面。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import random

import config
from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QWidget

from src.core import settings
from src.core.i18n import tr
from src.ui import theme

FRAME_IN = (1.10, 1.86)
TITLE_IN = (1.72, 2.18)
AUTH_IN = (2.10, 2.50)
# 扫描线：既是画面上那道扫过枪背的光带，也是拆散与换枪的节拍器——一条线一段动作，
# 两条线一轮。起始时间比拼装完成晚一点，先让人看清拼好的枪。
SCAN_START = 3.0
SCAN_PERIOD = 2.9
# 点击授权后：文字收拢淡出，左右箭头朝各自指向的方向相对飞出。
# 开了“跳过载入动画”时，箭头尖端在身后拉出空心槽、到中心拼成整条，箭头散尽后
# 进度在槽里走满（停留一瞬）再进主界面；没开时箭头只飞出溶掉，不拉槽也不走进度。
MORPH_FLY_START = 0.05
MORPH_FLY_DUR = 0.30
# 箭头飞到中心前就开始收窄淡出；淡出到 60% 时进度起跑，两者短暂重叠。
MORPH_FADE_START = 0.70   # 以飞行进度 fly_k 计
ARROW_FADE_DONE = 0.60    # 箭头已消失 60% 的时刻进度开始
MORPH_FLY_END = MORPH_FLY_START + MORPH_FLY_DUR
MORPH_PROGRESS_START = MORPH_FLY_START + (
    MORPH_FADE_START + (1.0 - MORPH_FADE_START) * ARROW_FADE_DONE) * MORPH_FLY_DUR
PROGRESS_DUR = 1.05
PROGRESS_HOLD = 0.12
GRANT_DUR = MORPH_PROGRESS_START + PROGRESS_DUR + PROGRESS_HOLD
STEP = 0.016

FOCAL = 3.6
DIST = 2.7
BASE = 262.0
GUN_LIFT = 36.0

BUCKET_COLORS = (
    (166, 100, 58, 198),
    (188, 114, 66, 216),
    (204, 126, 74, 228),
    (222, 144, 88, 240),
    (238, 168, 114, 250),
    (250, 204, 166, 255),
)
BUCKET_WIDTHS = (1.3, 1.55, 1.85, 2.2, 2.6, 3.0)
# 最亮档取暖白而非纯白：重组完成那一下所有点都冲到最高亮度，纯白在暗底上会刺眼
HOT = (248, 232, 208)

# 授权行的箭头流动：每个字符相位错开，光块就从外侧往中间推。
ARROW_FLOW = 1.25
ARROW_LAG = 0.15
PULSE_PERIOD = 1.7

# 拼装落定后，拆散与换枪改由那条扫描线带节奏：第 1 条线从左扫到右，粒子跟着散开；
# 第 2 条线再扫一遍，粒子收拢成另一把枪。两条线一轮，周期就是 2 × SCAN_PERIOD。
BURST_TURNS = 1.0     # 一条线转半圈，两条线正好一圈
BURST_TAIL = 0.055
# 散开按枪身位置错峰：枪口先散、枪托后散，收拢时反过来。整团同时插值时，
# 一千多个点一起位移，中途会糊成一团；拉开先后，同一时刻动的只是枪身一段。
BURST_LAG = 0.16
# 收拢的错峰：比散开小得多，归位时才像整团一起缓缓收成枪形
BURST_GATHER_LAG = 0.06
# 线扫到八成多时动作已经走完，剩下的一小段留给下一段起步，接缝处才不会顿一下
BURST_FILL = 0.86

# 待机页两侧的标尺：撑住枪周围的空白，与标题一起淡入。
SCALE_INSET = 62.0

# 镜头前推：持续时长由 frame.PUSH_DURATION 驱动，这里放推进过程中的节奏参数。
PUSH_SPIN = 0.62
PUSH_PITCH = 0.10
PUSH_TWIST = 0.36
PUSH_DOLLY = 0.56


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _ease_out(value):
    return 1.0 - (1.0 - value) ** 3


def _smooth(value):
    """两端导数为零的缓动。用它代替线性斜坡，速度才不会在终点突变。"""
    return value * value * (3.0 - 2.0 * value)


def _smoother(value):
    """五次缓动：两端的一阶、二阶导数都是零。

    三次缓动在起止点上加速度会跳一下（速度虽连续，观感仍有一顿）；
    散开与转动绑在同一条曲线上时，这点顿挫会被放大，所以这里用五次。
    """
    return value * value * value * (value * (value * 6.0 - 15.0) + 10.0)


def _burst_mix(t):
    """返回（散开量, 收拢量, 转体量, 是否换成另一把枪）。节奏直接挂在扫描线上。

    第 1 条线从左扫到右，散开量跟着线的进度走；第 2 条线再扫一遍，收拢量走完，
    落点接的是另一把枪。所以「线扫过去」与「枪散开／重聚」是同一次动作的两面，
    线扫到哪、粒子就动到哪，不会有线在走而枪已经停住的割裂感。

    转体量按半轮累加：一条线转半圈，两条线正好一圈，角速度也跟线的进度一致。
    """
    if t < SCAN_START:
        return 0.0, 0.0, 0.0, False
    elapsed = t - SCAN_START
    line = int(elapsed // SCAN_PERIOD)
    phase = (elapsed - line * SCAN_PERIOD) / SCAN_PERIOD
    progress = _smoother(min(1.0, phase / BURST_FILL))
    spin = BURST_TURNS * 0.5 * (line + progress)
    # 每两条线一轮：第 1 条散开、第 2 条收拢成另一把；下一轮换成从新枪形散开
    alt = (line // 2) % 2 == 1
    if line % 2 == 0:
        return progress, 0.0, spin, alt
    return 1.0 - progress, progress, spin, alt


def _halton(index, base):
    """低差异序列。用它代替纯随机，表面就不会一块密一块空。"""
    value, factor = 0.0, 1.0
    while index > 0:
        factor /= base
        value += factor * (index % base)
        index //= base
    return value


def _face_points(x0, x1, y0, y1, z0, z1, count, rng, shear=0.0):
    """在盒体表面撒点。shear 让盒体沿 Y 方向倾斜，用于握把与弹匣。"""
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    area_x, area_y, area_z = dy * dz * 2.0, dx * dz * 2.0, dx * dy * 2.0
    total = area_x + area_y + area_z or 1.0
    points = []
    for index in range(1, count + 1):
        # 纯低差异序列会在薄板上排出可见的点阵，加一点抖动打散它。
        u = _halton(index, 2) + rng.uniform(-0.06, 0.06)
        v = _halton(index, 3) + rng.uniform(-0.06, 0.06)
        w = _halton(index, 5) + rng.uniform(-0.06, 0.06)
        u = _clamp(u)
        v = _clamp(v)
        w = _clamp(w)
        side = v * 2.0 % 1.0
        roll = u * total
        if roll < area_x:
            x = x0 if v < 0.5 else x1
            y = y0 + (y1 - y0) * w
            z = z0 + (z1 - z0) * side
        elif roll < area_x + area_y:
            y = y0 if v < 0.5 else y1
            x = x0 + (x1 - x0) * w
            z = z0 + (z1 - z0) * side
        else:
            z = z0 if v < 0.5 else z1
            x = x0 + (x1 - x0) * w
            y = y0 + (y1 - y0) * side
        points.append((x + shear * (y - y0), y, z))
    return points


def _box_edges(x0, x1, y0, y1, z0, z1):
    xs, ys, zs = (x0, x1), (y0, y1), (z0, z1)
    edges = []
    for y in ys:
        for z in zs:
            edges.append(((x0, y, z), (x1, y, z)))
    for x in xs:
        for z in zs:
            edges.append(((x, y0, z), (x, y1, z)))
    for x in xs:
        for y in ys:
            edges.append(((x, y, z0), (x, y, z1)))
    return edges


def _edge_split(edges, count):
    """十二条棱各分几个点：按棱长加权，长棱才连得成线。

    两把枪共用同一份分配结果——总点数必须一致，第 k 个点才对得上第 k 个点。
    """
    lengths = [math.dist(a, b) for a, b in edges]
    total = sum(lengths) or 1.0
    return [max(1, int(round(count * length / total))) for length in lengths]


def _edge_points(edges, steps, rng, shear, y0):
    """沿十二条棱等距布点。等距才能把轮廓连成线，随机撒只会散成一团。"""
    points = []
    for (a, b), count in zip(edges, steps):
        for i in range(count):
            t = _clamp((i + 0.5) / count + rng.uniform(-0.36, 0.36) / count)
            x = a[0] + (b[0] - a[0]) * t
            y = a[1] + (b[1] - a[1]) * t
            z = a[2] + (b[2] - a[2]) * t
            points.append((x + shear * (y - y0), y + rng.uniform(-0.0012, 0.0012), z))
    return points


# 两把枪共用同一套「部件槽位」：同一个槽位的第 k 个点，在两把枪里就是同一个点。
# 变形时逐点插值即可，不需要重采样，也不会出现点乱窜。
# 面点数只给到能填满即可，棱点数给得比面还多——粒子枪的辨识度全在棱线上。
PART_SLOTS = (
    (22, 172),   # 0 枪管
    (18, 46),    # 1 制退器
    (50, 110),   # 2 护木
    (62, 131),   # 3 机匣
    (30, 99),    # 4 顶部导轨 → 镜筒
    (30, 69),    # 5 瞄具 → 镜座
    (40, 62),    # 6 缓冲管
    (62, 87),    # 7 枪托
    (12, 37),    # 8 托底板
    (22, 56),    # 9 握把
    (34, 72),    # 10 弹匣
    (12, 34),    # 11 扳机护圈
    (8, 18),     # 12 准星 → 物镜罩
    (10, 30),    # 13 前握把 → 目镜
)

# 部件按「枪口朝 +X、上为 +Y」的模型坐标摆放，单位约为米。
# 每行：(x0, x1, y0, y1, z0, z1, shear)
RIFLE_BOXES = (
    (0.30, 0.90, -0.020, 0.020, -0.020, 0.020, 0.0),     # 枪管
    (0.90, 1.00, -0.036, 0.036, -0.036, 0.036, 0.0),     # 制退器
    (0.27, 0.62, -0.050, 0.054, -0.044, 0.044, 0.0),     # 护木
    (-0.16, 0.30, -0.058, 0.060, -0.040, 0.040, 0.0),    # 机匣
    (-0.01, 0.60, 0.060, 0.080, -0.018, 0.018, 0.0),     # 顶部导轨
    (0.06, 0.23, 0.082, 0.132, -0.030, 0.030, 0.0),      # 瞄具
    (-0.34, -0.16, -0.018, 0.040, -0.024, 0.024, 0.0),   # 缓冲管
    (-0.52, -0.34, -0.034, 0.058, -0.028, 0.028, 0.0),   # 枪托
    (-0.585, -0.52, -0.070, 0.070, -0.024, 0.024, 0.0),  # 托底板
    (-0.148, -0.088, -0.186, -0.048, -0.024, 0.024, 0.30),  # 握把
    (0.098, 0.178, -0.235, -0.048, -0.029, 0.029, 0.08),  # 弹匣
    (0.004, 0.100, -0.132, -0.062, -0.011, 0.011, 0.0),  # 扳机护圈
    (0.850, 0.882, 0.018, 0.076, -0.010, 0.010, 0.0),    # 准星
    (0.470, 0.520, -0.088, -0.050, -0.014, 0.014, 0.0),  # 前握把
)

# 第二把枪：总长压到与步枪相当（1.66m vs 1.59m），否则粒子重组时整枪会「突然放大」。
# 特征靠瞄准镜的锥度撑起来：目镜 + 镜筒 + 物镜罩三段直径依次变粗，
# 中间由一根短镜座架在机匣上，看上去才是一支镜子而不是一块砖。
SNIPER_BOXES = (
    (0.36, 0.88, -0.016, 0.016, -0.016, 0.016, 0.0),     # 枪管
    (0.88, 0.97, -0.031, 0.031, -0.031, 0.031, 0.0),     # 制退器
    (0.28, 0.70, -0.046, 0.050, -0.040, 0.040, 0.0),     # 护木
    (-0.18, 0.32, -0.058, 0.062, -0.042, 0.042, 0.0),    # 机匣
    (-0.14, 0.24, 0.104, 0.158, -0.026, 0.026, 0.0),     # 镜筒
    (-0.06, 0.16, 0.062, 0.104, -0.030, 0.030, 0.0),     # 镜座
    (-0.40, -0.18, -0.014, 0.038, -0.024, 0.024, 0.0),   # 缓冲管
    (-0.62, -0.40, -0.042, 0.070, -0.028, 0.028, 0.0),   # 枪托
    (-0.685, -0.62, -0.066, 0.086, -0.024, 0.024, 0.0),  # 托底板
    (-0.150, -0.090, -0.186, -0.046, -0.024, 0.024, 0.30),  # 握把
    (0.088, 0.168, -0.158, -0.046, -0.028, 0.028, 0.06),  # 弹匣
    (0.000, 0.100, -0.132, -0.062, -0.011, 0.011, 0.0),  # 扳机护圈
    (0.24, 0.36, 0.080, 0.182, -0.036, 0.036, 0.0),      # 物镜罩
    (-0.22, -0.14, 0.084, 0.178, -0.034, 0.034, 0.0),    # 目镜
)


def _union_box(a, b):
    return (min(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), max(a[3], b[3]),
            min(a[4], b[4]), max(a[5], b[5]))


def _build_shape(boxes, splits):
    """按槽位生成一团点。同一个随机种子，每次建出来的点落在同一位置上。"""
    rng = random.Random(20261214)
    points = []
    for index, (x0, x1, y0, y1, z0, z1, shear) in enumerate(boxes):
        face, edge = PART_SLOTS[index]
        # 面点压暗、棱点提亮：形状靠棱线咬出来，面只负责给一点体积。
        # 两者亮度拉不开时，满屏暗棕散点就会糊成一团雾。
        for x, y, z in _face_points(x0, x1, y0, y1, z0, z1, face, rng, shear):
            points.append((x, y, z, rng.uniform(0.62, 0.82)))
        edges = _box_edges(x0, x1, y0, y1, z0, z1)
        for x, y, z in _edge_points(edges, splits[index], rng, shear, y0):
            tone = rng.uniform(0.88, 1.0)
            if rng.random() < 0.06:
                tone = 1.35
            points.append((x, y, z, tone))

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    ox = (min(xs) + max(xs)) / 2.0
    oy = (min(ys) + max(ys)) / 2.0

    # 深度也抖一点，明暗档位才不会整片一致，点阵感就是这么散的。
    result = []
    for x, y, z, tone in points:
        result.append((x - ox, y - oy, z + rng.uniform(-0.005, 0.005), tone))
    return result


def _union_splits():
    """棱点分配按两把枪的并集算：长的那把不至于稀，短的那把也不至于挤。

    两套点必须共用这一份分配表，点数才对得上、第 k 个点才能一一对应。
    """
    return [_edge_split(_box_edges(*_union_box(rifle, sniper)), edge)
            for rifle, sniper, (_, edge) in zip(RIFLE_BOXES, SNIPER_BOXES, PART_SLOTS)]


def _build_guns():
    """生成步枪与狙击枪两套点。散开后要重组另一把枪，点数一致才接得上。"""
    splits = _union_splits()
    rifle = _build_shape(RIFLE_BOXES, splits)
    sniper = _build_shape(SNIPER_BOXES, splits)
    assert len(rifle) == len(sniper), "两把枪点数不一致，重组会错位"
    return rifle, sniper


def build_rifle_points():
    """只取步枪那一套点：启动页与软件版自检页共用，形状与明暗档位才一致。"""
    return _build_shape(RIFLE_BOXES, _union_splits())


def _burst_offset(x, y, z, rng):
    """一颗粒子炸散时的位移：径向与随机方向各占一半，再乘一个散开半径。

    纯径向会让整团散成一个扁盘（枪本身就是根长条），纯随机又看不出是从哪儿散开的。
    两者各掺一半，云是立体的，但还留着一丝枪形的余韵。深度方向（z）的权重压得
    比另外两轴低：那一轴上是透视缩放，抖太狠时近处的点会被放大成一片光斑。
    """
    length = math.sqrt(x * x + y * y + z * z)
    if length < 1e-4:
        nx, ny, nz = 1.0, 0.0, 0.0
    else:
        nx, ny, nz = x / length, y / length, z / length
    # 随机球面方向：均匀取 cos(phi) 才不会在两级堆点
    theta = rng.uniform(0.0, math.tau)
    cos_phi = rng.uniform(-1.0, 1.0)
    sin_phi = math.sqrt(max(0.0, 1.0 - cos_phi * cos_phi))
    nx = nx * 0.62 + sin_phi * math.cos(theta) * 0.78
    ny = ny * 0.62 + sin_phi * math.sin(theta) * 0.78
    nz = nz * 0.62 + cos_phi * 0.42
    norm = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    # 半径收在半个枪身长上下：再大就散成一屏星点，枪形在中途认不出来，
    # 背后那道扫描线也会被淹没，「线扫过去把枪拆开」的因果关系就看不清了
    spread = rng.uniform(0.24, 0.56)
    if rng.random() < 0.10:
        spread *= 1.5
    return (nx / norm * spread, ny / norm * spread, nz / norm * spread)


class SplashView(QWidget):
    """启动动画页，动画结束后等待点击；点击后走进度条，走满后由窗口负责镜头前推。"""

    granted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._t = 0.0
        self._grant_t = 0.0
        self._grant_bar = False
        self._push_t0 = 0.0
        self._hover = False
        self._built = False
        self._warmed = False
        self._points = []
        self._alt_points = []
        self._deltas = []
        self._shifts = []
        self._push_lags = []
        self._backdrop = None
        self._warp_streaks = None
        self._frame = QRectF()
        self._outline = QPainterPath()

        self._clock = QElapsedTimer()
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

        # 字体与几何无关，先建好，预热文字时就不用等 resize。
        self._title_font = self._make_font(30, 2.0, QFont.Weight.DemiBold)
        self._caption_font = self._make_font(10, 7.0, QFont.Weight.Medium)
        self._auth_font = self._make_font(14, 2.5, QFont.Weight.Medium)
        self._foot_font = self._make_font(11, 0.5, QFont.Weight.Normal)
        self._progress_font = self._make_font(10, 0.4, QFont.Weight.Medium)
        self._auth_metrics = QFontMetrics(self._auth_font)

        # 文案只在初始化取一次：授权行要按实际字宽排版，逐字入场要按字数排相位，
        # 每帧查一次表既没必要，也让布局代码读起来更绕。
        self._text_title = tr("splash.title")
        self._text_enter = tr("splash.enter")
        self._text_offline = tr("splash.footer_offline")

    def start(self):
        # 先付掉「首次渲染文字」的一次性开销，别让它压在标题入场那一帧上。
        self._warm_text()
        self._t = 0.0
        self._grant_t = 0.0
        self._grant_bar = False
        self._hover = False
        self._clock.restart()
        self._last = 0.0
        self._timer.start(int(STEP * 1000))

    def refresh_texts(self):
        """语言切换后重新取文案并重绘。"""
        self._text_title = tr("splash.title")
        self._text_enter = tr("splash.enter")
        self._text_offline = tr("splash.footer_offline")
        self.update()

    def _warm_text(self):
        """进程内第一次 drawText 要枚举字体库，实测 400ms 量级。

        它会落在标题第一次出现的那一帧上，表现为动画卡住一下。
        这里提前把所有会用到的字体各画一遍：窗口还没 show，这 400ms 不可见。
        """
        if self._warmed:
            return
        self._warmed = True

        canvas = QPixmap(360, 120)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setPen(QColor(255, 255, 255))
        for font, text in ((self._title_font, self._text_title),
                           (self._caption_font, "A I M P R I N T"),
                           (self._auth_font, f">>> {self._text_enter} <<<"),
                           (self._progress_font, "100%"),
                           (self._foot_font, self._text_offline + " © 2026 Lucrisect")):
            painter.setFont(font)
            painter.drawText(QPointF(4, 40), text)
        painter.end()

    def resizeEvent(self, event):
        self._built = False
        self._ensure_built()
        super().resizeEvent(event)

    def _ensure_built(self):
        if self._built or self.width() < 100 or self.height() < 100:
            return
        self._built = True

        rect = QRectF(self.rect())
        self._frame = rect.adjusted(1, 1, -1, -1)
        outline = QPainterPath()
        outline.addRoundedRect(self._frame, theme.RADIUS, theme.RADIUS)
        self._outline = outline

        rng = random.Random(20261214)
        rifle, sniper = _build_guns()

        # 每个点记下「从哪来、到哪去、什么时候到」，全部在模型空间里插值，
        # 这样拼装、散开、收拢的整团点云都跟着一起转，不会各转各的。
        # deltas 是炸散位移，shifts 是两把枪同名点之间的位移；收拢时点在
        # 「云位置」与「另一把枪的落点」之间插值，重组完就是新枪形。
        points = []
        alt_points = []
        deltas = []
        shifts = []
        for (x, y, z, tone), (mx, my, mz, _tone) in zip(rifle, sniper):
            radius = rng.uniform(1.4, 3.2)
            theta = rng.uniform(0.0, math.tau)
            phi = math.acos(rng.uniform(-1.0, 1.0))
            start = (math.sin(phi) * math.cos(theta) * radius * 1.25,
                     math.sin(phi) * math.sin(theta) * radius * 0.72,
                     math.cos(phi) * radius)
            delay = rng.uniform(0.04, 0.52) + math.dist(start, (x, y, z)) * 0.05
            dur = rng.uniform(0.48, 0.78)
            # 末三个是散开/收拢时的尾迹起点。成形后它等于落点，尾迹长度为零，不画。
            points.append((start[0], start[1], start[2], x, y, z, delay, dur, tone, x, y, z))
            alt_points.append((start[0], start[1], start[2], mx, my, mz,
                               delay, dur, tone, mx, my, mz))
            deltas.append(_burst_offset(x, y, z, rng))
            shifts.append((mx - x, my - y, mz - z))
        self._points = points
        self._alt_points = alt_points
        self._deltas = deltas
        self._shifts = shifts
        # 前推时每个粒子的外扩相位：按固定模式错开，枪身才会散成流而不是整体缩放。
        self._push_lags = [((index * 37) % 19) / 18.0 for index in range(len(points))]
        self._build_warp_streaks()

        self._backdrop = self._build_backdrop()

    def _build_warp_streaks(self):
        """虫洞速度线：固定角度与相位，推进时按进度沿径向飞出。"""
        rng = random.Random(20261215)
        streaks = []
        for index in range(58):
            angle = rng.uniform(0.0, math.tau)
            streaks.append((math.cos(angle), math.sin(angle),
                            rng.uniform(0.0, 1.0), rng.uniform(0.55, 1.25),
                            rng.uniform(0.0, 1.0), index % 5 == 0))
        self._warp_streaks = streaks

    def _build_backdrop(self):
        """底色、网格、辉光都是静止的，每帧重画纯属白烧。预先烤成一张图。"""
        dpr = self.devicePixelRatioF()
        canvas = QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(QColor(theme.BG))

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())
        self._paint_grid(painter, rect)
        self._paint_glow(painter, rect)
        painter.end()
        return canvas

    @staticmethod
    def _make_font(size, spacing, weight):
        font = QFont()
        font.setFamilies([theme.FONT_UI, "Microsoft YaHei", "Segoe UI"])
        font.setPixelSize(size)
        font.setWeight(weight)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        return font

    def _tick(self):
        # 按真实时间推进：掉帧时动画该跳就跳，不把整段开场拖长。
        now = self._clock.elapsed() / 1000.0
        delta = min(max(now - self._last, 0.0), 0.1)
        self._last = now

        self._t += delta
        if self._grant_t > 0.0:
            self._grant_t += delta
            end = GRANT_DUR if self._grant_bar else MORPH_FLY_END
            if self._grant_t >= end:
                self._timer.stop()
                self._grant_t = end
                self._push_t0 = self._t
                self.update()
                self.granted.emit()
                return
        self.update()

    def paintEvent(self, event):
        self._ensure_built()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        painter.fillRect(rect, QColor(theme.BG))
        if self._backdrop is not None:
            painter.drawPixmap(0, 0, self._backdrop)
        else:
            self._paint_grid(painter, rect)
            self._paint_glow(painter, rect)

        # 扫描线先画：它要沉在粒子后面，成为枪背影上那道推着枪拆解/重聚的背光
        self._paint_scanline(painter, rect)
        self._paint_particles(painter, rect)

        frame_k = _clamp((self._t - FRAME_IN[0]) / (FRAME_IN[1] - FRAME_IN[0]))
        if frame_k > 0:
            self._paint_frame(painter, frame_k)

        title_k = _clamp((self._t - TITLE_IN[0]) / (TITLE_IN[1] - TITLE_IN[0]))
        if title_k > 0:
            self._paint_scales(painter, rect, title_k)
            self._paint_titles(painter, rect, title_k)

        auth_k = _clamp((self._t - AUTH_IN[0]) / (AUTH_IN[1] - AUTH_IN[0]))
        if auth_k > 0:
            self._paint_auth(painter, rect, auth_k)
            self._paint_footer(painter, rect, auth_k)

    def _paint_grid(self, painter, rect):
        painter.setPen(QPen(QColor(255, 255, 255, 5), 1))
        step = 48
        x = rect.left() + step
        while x < rect.right():
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            x += step
        y = rect.top() + step
        while y < rect.bottom():
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            y += step

    def _paint_glow(self, painter, rect):
        center = QPointF(rect.center().x(), rect.center().y() - GUN_LIFT)
        gradient = QRadialGradient(center, 430)
        gradient.setColorAt(0.0, QColor(198, 112, 58, 26))
        gradient.setColorAt(0.55, QColor(198, 112, 58, 8))
        gradient.setColorAt(1.0, QColor(198, 112, 58, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRect(rect)

    def _paint_scales(self, painter, rect, progress):
        """两侧标尺、顶部引线与游标，跟标题一起淡入。

        去掉椭圆环后，这几条线是唯一的装饰；出现时机与文字对齐，
        开场拼装那两秒画面保持干净。
        """
        fade = _smooth(progress)
        if fade <= 0.0:
            return
        cx, cy = rect.center().x(), rect.center().y() - GUN_LIFT
        painter.setBrush(Qt.BrushStyle.NoBrush)

        top, bottom = cy - 196.0, cy + 196.0
        for x, direction in ((rect.left() + SCALE_INSET, 1.0),
                             (rect.right() - SCALE_INSET, -1.0)):
            painter.setPen(QPen(QColor(198, 112, 58, int(44 * fade)), 1.0))
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
            for i in range(13):
                y = top + i * (bottom - top) / 12.0
                major = i % 3 == 0
                painter.setPen(QPen(QColor(230, 164, 105, int((104 if major else 44) * fade)), 1.0))
                painter.drawLine(QPointF(x, y),
                                 QPointF(x + direction * (13.0 if major else 6.0), y))

        # 顶部引线从两侧标尺收到标题两侧，把上半屏也连起来。
        y = rect.center().y() - 214 + 22
        painter.setPen(QPen(QColor(198, 112, 58, int(42 * fade)), 1.0))
        painter.drawLine(QPointF(rect.left() + SCALE_INSET, y), QPointF(cx - 176, y))
        painter.drawLine(QPointF(cx + 176, y), QPointF(rect.right() - SCALE_INSET, y))

        # 两侧游标反向走，标尺就不是一根死线。
        phase = 0.5 + 0.5 * math.sin(self._t * 0.85)
        painter.setPen(QPen(QColor(246, 196, 148, int(158 * fade)), 2.0))
        for x, direction, p in ((rect.left() + SCALE_INSET, 1.0, phase),
                                (rect.right() - SCALE_INSET, -1.0, 1.0 - phase)):
            mark = top + p * (bottom - top)
            painter.drawLine(QPointF(x - 4, mark), QPointF(x + direction * 17, mark))

    def _shape_points(self, t):
        """返回（点位列表, 是否正在散开/收拢, 转体量, 散开量）。

        位置公式统一写成「当前枪形 + 炸散位移 × 散开量 × (1-收拢量) + 换枪位移 × 收拢量」：
        散到最大时只剩炸散位移（云），收拢到底时只剩换枪位移（另一把枪），中途是两者
        的插值，所以从云到新枪形是一路连过去的，不会跳。
        """
        spread, gather, spin, alt = _burst_mix(t)
        if spread <= 0.0 and gather <= 0.0:
            return (self._alt_points if alt else self._points), False, spin, 0.0

        # 散开/收拢中才需要重建点位；成形的那几秒照旧直接吃现成的那一套，不多付开销。
        # 末三个是尾迹起点：回看 BURST_TAIL 秒，取同一颗粒子当时的位置。
        # 只回退位置、不回退姿态——转体本身整枪都在动，再给每个点拖一条尾，
        # 一千多个点会把画面糊成一片，而且那段帧率会掉到 50 出头。
        prev_spread, prev_gather = _burst_mix(t - BURST_TAIL)[:2]
        moving = (abs(spread - prev_spread) > 0.012
                  or abs(gather - prev_gather) > 0.012)
        span = 1.0 - BURST_LAG
        inv = 1.0 / span
        # 收拢的错峰比散开小得多：散开要「一段段拆下来」的层次，归位则要整体一起
        # 缓缓收成枪形，分得太开反而像一堆零件各自乱飞
        inv_g = 1.0 / (1.0 - BURST_GATHER_LAG)
        # 悬停那几秒整团点云极轻微地胀缩一下，否则散开的云是一张死图。
        breathe = 1.0 + 0.035 * math.sin(t * 1.3)
        # 奇数轮从狙击枪散开、重组回步枪，位移取反即可
        base = self._alt_points if alt else self._points
        side = -1.0 if alt else 1.0
        points = []
        # 这段每帧要跑一千多次，_smooth/_clamp 的调用开销在这里是实打实的，内联掉
        for (sx, sy, sz, ax, ay, az, delay, dur, tone, _a, _b, _c), (dx, dy, dz), \
                (ox, oy, oz) in zip(base, self._deltas, self._shifts):
            # 枪口先散、枪托后散，同一时刻动的只是枪身一段。
            lag = BURST_LAG * (0.9 - ax) / 1.7
            if lag < 0.0:
                lag = 0.0
            elif lag > BURST_LAG:
                lag = BURST_LAG
            glag = BURST_GATHER_LAG * (0.9 - ax) / 1.7
            if glag < 0.0:
                glag = 0.0
            elif glag > BURST_GATHER_LAG:
                glag = BURST_GATHER_LAG

            v = (spread - lag) * inv
            if v <= 0.0:
                s = 0.0
            elif v >= 1.0:
                s = breathe
            else:
                s = v * v * (3.0 - 2.0 * v) * breathe

            v = (gather - glag) * inv_g
            if v <= 0.0:
                g = 0.0
            elif v >= 1.0:
                g = 1.0
            else:
                g = v * v * (3.0 - 2.0 * v)

            v = (prev_spread - lag) * inv
            if v <= 0.0:
                ps = 0.0
            elif v >= 1.0:
                ps = breathe
            else:
                ps = v * v * (3.0 - 2.0 * v) * breathe

            v = (prev_gather - glag) * inv_g
            if v <= 0.0:
                pg = 0.0
            elif v >= 1.0:
                pg = 1.0
            else:
                pg = v * v * (3.0 - 2.0 * v)

            # 散开项随收拢量退场，换枪项随收拢量进场，两者加起来位置才连得起来
            k = s * (1.0 - g)
            pk = ps * (1.0 - pg)
            points.append((sx, sy, sz,
                           ax + dx * k + ox * side * g,
                           ay + dy * k + oy * side * g,
                           az + dz * k + oz * side * g,
                           delay, dur, tone,
                           ax + dx * pk + ox * side * pg,
                           ay + dy * pk + oy * side * pg,
                           az + dz * pk + oz * side * pg))
        return points, moving, spin, spread

    def _pose_at(self, t, spin):
        """返回（yaw, pitch）。拆散循环里整枪转满一圈，收拢完成时姿态回到原位。"""
        settle = _smooth(_clamp((t - 0.55) / 2.0))
        yaw = (-1.02 + 0.70 * settle + 0.132 * math.sin(t * 0.54)
               + math.tau * BURST_TURNS * spin)
        pitch = 0.22 - 0.06 * settle + 0.034 * math.sin(t * 0.35 + 1.1)
        return yaw, pitch

    def _paint_particles(self, painter, rect):
        if not self._points:
            return

        cx = rect.center().x()
        cy = rect.center().y() - GUN_LIFT
        t = self._t

        points, moving, spin, burst = self._shape_points(t)
        yaw, pitch = self._pose_at(t, spin)
        ca, sa = math.cos(yaw), math.sin(yaw)
        cb, sb = math.cos(pitch), math.sin(pitch)

        fade = _clamp(t / 0.28)
        left, top = rect.left() - 24.0, rect.top() - 24.0
        right, bottom = rect.right() + 24.0, rect.bottom() + 24.0
        dots = {}
        trails = {}

        for index, (sx, sy, sz, tx, ty, tz, delay, dur, tone, gx, gy, gz) in enumerate(points):
            k = (t - delay) / dur
            if k <= 0.0:
                x, y, z = sx, sy, sz
                level_k = 0.40
                flying = 0.0
            else:
                if k > 1.0:
                    k = 1.0
                eased = _ease_out(k)
                x = sx + (tx - sx) * eased
                y = sy + (ty - sy) * eased
                z = sz + (tz - sz) * eased
                level_k = 0.40 + 0.60 * eased
                flying = k

            x1 = x * ca - z * sa
            z1 = x * sa + z * ca
            y2 = y * cb - z1 * sb
            z2 = y * sb + z1 * cb

            scale = FOCAL / (DIST + z2)
            px = cx + x1 * scale * BASE
            py = cy - y2 * scale * BASE

            depth = _clamp(0.5 + z2 * 0.9)
            bucket = int(depth * (len(BUCKET_COLORS) - 1) + 0.5)
            # 散开时整团压暗一档：云散得越开越淡，收拢回枪形时才重新点亮，
            # 这样「重组成形」的那一刻自己就是个高光。
            # 亮度分成十档而不是七档：重组时亮度是从暗到亮连续爬升的，
            # 档位少会在中途看出「一格一格跳」，多了才像一条渐变的坡
            level = int(_clamp(level_k * tone * fade * (1.0 - 0.42 * burst)) * 9.0 + 0.5)
            key = (bucket, level, 1 if tone > 1.0 else 0)

            # 还在飞的粒子拉一条极短的尾迹。拖得太长会连成一片乱线，
            # 看上去像信号干扰，反而不像粒子在收拢。
            streaking = 0.04 < flying < 0.94
            if streaking:
                back = _ease_out(flying - 0.008)
                bx = sx + (tx - sx) * back
                by = sy + (ty - sy) * back
                bz = sz + (tz - sz) * back
                bx1 = bx * ca - bz * sa
                bz1 = bx * sa + bz * ca
                by2 = by * cb - bz1 * sb
                bz2 = by * sb + bz1 * cb
                bscale = FOCAL / (DIST + bz2)
                seg = trails.get(key)
                if seg is None:
                    seg = QPolygonF()
                    trails[key] = seg
                qx = cx + bx1 * bscale * BASE
                qy = cy - by2 * bscale * BASE
                # 整段都在视口外的直接丢，早期大量粒子还在画面外，描边是白花的。
                if not (max(px, qx) < left or min(px, qx) > right
                        or max(py, qy) < top or min(py, qy) > bottom):
                    seg.append(QPointF(qx, qy))
                    seg.append(QPointF(px, py))
            else:
                # 飞行中的头部由尾迹的圆头代替，不再单独描点，省一半描点开销。
                if left < px < right and top < py < bottom:
                    poly = dots.get(key)
                    if poly is None:
                        poly = QPolygonF()
                        dots[key] = poly
                    poly.append(QPointF(px, py))

                # 散开/收拢的尾迹：从上一刻的位置连到当前位置，长度就是这一小段时间
                # 里的位移。隔一个点画一条——相邻点本来只差几个像素，尾迹会互相盖住，
                # 抽掉一半既省下近一半的投影开销，看着反而更清爽。
                if moving and not index & 1:
                    gx1 = gx * ca - gz * sa
                    gz1 = gx * sa + gz * ca
                    gy2 = gy * cb - gz1 * sb
                    gz2 = gy * sb + gz1 * cb
                    gscale = FOCAL / (DIST + gz2)
                    hx = cx + gx1 * gscale * BASE
                    hy = cy - gy2 * gscale * BASE
                    # 位移不足 5px 的不画：枪管、机匣几乎不动，叠起来像毛刷。
                    # 炸散比原来那套变形快得多，上限放宽到 60px，否则最猛的那几帧
                    # 整段尾迹都被判成「跳变」丢掉，云就散得没有速度感了。
                    dx2 = (hx - px) ** 2 + (hy - py) ** 2
                    if 25.0 < dx2 < 3600.0:
                        if not (max(px, hx) < left or min(px, hx) > right
                                or max(py, hy) < top or min(py, hy) > bottom):
                            seg = trails.get(key + (1,))
                            if seg is None:
                                seg = QPolygonF()
                                trails[key + (1,)] = seg
                            # 压到实际位移的 55%，只留一个方向提示。
                            seg.append(QPointF(px + (hx - px) * 0.55,
                                               py + (hy - py) * 0.55))
                            seg.append(QPointF(px, py))

        # 散开尾迹的 key 多一位，用来跟拼装尾迹分开：它得画得更细更淡。
        # 一千多个点同时在动，尾迹一旦给足分量，整把枪就糊成一片笔触了。
        for key, seg in sorted(trails.items(), key=lambda item: item[0]):
            bucket, level, hot = key[0], key[1], key[2]
            scattered = len(key) > 3
            if level <= 0 or len(seg) < 2:
                continue
            ratio = level / 9.0
            if hot:
                r, g, b = HOT
                alpha = int((140 if scattered else 200) * ratio)
            else:
                r, g, b, base_alpha = BUCKET_COLORS[bucket]
                alpha = int(base_alpha * ratio * (0.40 if scattered else 0.95))
            pen = QPen(QColor(r, g, b, alpha),
                       BUCKET_WIDTHS[bucket] * (0.38 if scattered else 0.95))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.drawLines(seg)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 按 (亮度档, 深度档) 归并后批量描点：一千多个点若逐个 drawEllipse 会拖慢帧率。
        for (bucket, level, hot), poly in sorted(dots.items(), key=lambda item: item[0]):
            if level <= 0:
                continue
            ratio = level / 9.0
            if hot:
                r, g, b = HOT
                alpha = int(255 * ratio)
            else:
                r, g, b, base_alpha = BUCKET_COLORS[bucket]
                alpha = int(base_alpha * ratio)
            if alpha <= 2:
                continue
            # 亮度只给一点点粗细：点一粗，重组时上千个点挤回枪形就成了斑块，
            # 细一点才看得出「一颗颗归位」的过程
            width = BUCKET_WIDTHS[bucket] * (0.58 + 0.18 * ratio)

            # 近处的点补一圈极淡的虚光，粒子才不是硬邦邦的圆点。
            # 拼装期间不画，那两秒里尾迹已经够密，虚光只是白烧帧。
            if bucket >= 4 and t > 2.15:
                pen = QPen(QColor(r, g, b, int(alpha * 0.10)), width * 2.2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawPoints(poly)

            pen = QPen(QColor(r, g, b, alpha), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(poly)

            # 硬芯只留给最亮的那一小撮点：重组时上千个点全挤回枪形，密集处一片
            # 接近纯白的硬点叠在一起就扎眼了。档位与透明度都收一档，边仍咬得住。
            if bucket >= 5 and t > 2.15 and ratio > 0.82:
                core = QPen(QColor(250, 228, 200, int(alpha * 0.52)), max(0.9, width * 0.36))
                core.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(core)
                painter.drawPoints(poly)

    def _paint_scanline(self, painter, rect):
        if self._t < SCAN_START:
            return
        # 扫光只属于「重组」那一条线：散开的时候枪自己炸开就够了，再打一道光
        # 会盖住粒子推散的过程，也看不出「从散到聚」的方向
        if int((self._t - SCAN_START) // SCAN_PERIOD) % 2 == 0:
            return
        cx = rect.center().x()
        cy = rect.center().y() - GUN_LIFT
        phase = ((self._t - SCAN_START) % SCAN_PERIOD) / SCAN_PERIOD
        x = cx - 268 + phase * 536
        half = 122.0
        strength = math.sin(phase * math.pi) ** 0.9

        # 它沉在粒子后面，是一道背光：粒子密的地方会把它盖住一部分，所以给足亮度
        halo = QLinearGradient(x, cy - half, x, cy + half)
        halo.setColorAt(0.0, QColor(233, 172, 116, 0))
        halo.setColorAt(0.5, QColor(233, 172, 116, int(36 * strength)))
        halo.setColorAt(1.0, QColor(233, 172, 116, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawRect(QRectF(x - 17, cy - half, 34, half * 2))

        # 束状主体用填充而非渐变画笔描线，后者在 Qt 里是笔开销大的路径。
        beam = QLinearGradient(x, cy - half, x, cy + half)
        beam.setColorAt(0.0, QColor(240, 200, 160, 0))
        beam.setColorAt(0.3, QColor(240, 200, 160, int(96 * strength)))
        beam.setColorAt(0.5, QColor(255, 238, 214, int(208 * strength)))
        beam.setColorAt(0.7, QColor(240, 200, 160, int(96 * strength)))
        beam.setColorAt(1.0, QColor(240, 200, 160, 0))
        painter.setBrush(beam)
        painter.drawRect(QRectF(x - 1.1, cy - half, 2.2, half * 2))

    def _paint_frame(self, painter, progress):
        eased = _ease_out(progress)
        alpha = int(46 * eased)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawRoundedRect(self._frame.adjusted(0.5, 0.5, -0.5, -0.5), theme.RADIUS, theme.RADIUS)
        if alpha > 0:
            painter.setPen(QPen(QColor(233, 172, 116, alpha), 1))
            painter.drawRoundedRect(self._frame.adjusted(0.5, 0.5, -0.5, -0.5), theme.RADIUS, theme.RADIUS)

        self._paint_corners(painter, eased)

        if self._t > AUTH_IN[1]:
            self._paint_scan(painter)

    def _paint_corners(self, painter, progress):
        box = self._frame.adjusted(20, 20, -20, -20)
        length = 24 * (0.6 + 0.4 * progress)
        alpha = int(150 * progress)
        pen = QPen(QColor(230, 164, 105, alpha), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        corners = ((box.left(), box.top(), 1, 1), (box.right(), box.top(), -1, 1),
                   (box.left(), box.bottom(), 1, -1), (box.right(), box.bottom(), -1, -1))
        for x, y, dx, dy in corners:
            painter.drawLine(QPointF(x, y), QPointF(x + dx * length, y))
            painter.drawLine(QPointF(x, y), QPointF(x, y + dy * length))

    def _paint_scan(self, painter):
        head = (self._t * 0.16) % 1.0
        points = [self._outline.pointAtPercent((head - i * 0.0045) % 1.0) for i in range(16)]
        for i in range(len(points) - 1):
            alpha = int(190 * (1.0 - i / 16.0) ** 1.4)
            pen = QPen(QColor(230, 164, 105, alpha), 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(points[i], points[i + 1])

    def _paint_titles(self, painter, rect, progress):
        center = rect.center()

        painter.setFont(self._caption_font)
        painter.setPen(QColor(111, 118, 129, int(255 * _clamp(progress * 1.4))))
        painter.drawText(QRectF(rect.left(), center.y() - 214, rect.width(), 20),
                         Qt.AlignmentFlag.AlignCenter, "A I M P R I N T")

        text = self._text_title
        font = self._title_font
        painter.setFont(font)
        metrics = QFontMetrics(font)
        spacing = font.letterSpacing()
        total = sum(metrics.horizontalAdvance(ch) for ch in text) + spacing * (len(text) - 1)
        x = center.x() - total / 2.0
        baseline = center.y() + 120 + (metrics.ascent() - metrics.descent()) / 2.0

        # 相位按字数摊开，不按固定步长：中英文串长差一倍多，固定 0.06 会让
        # 英文标题最后一个字在 progress 到 1 时还没浮上来。
        spread = 0.40
        step = spread / max(1, len(text) - 1)
        for index, ch in enumerate(text):
            local = _clamp((progress - index * step) / (1.0 - spread))
            if local > 0:
                alpha = int(255 * local)
                painter.setPen(QColor(232, 228, 220, alpha))
                painter.drawText(QPointF(x, baseline + (1.0 - local) * 8), ch)
            x += metrics.horizontalAdvance(ch) + spacing

        rule = _clamp((progress - 0.55) / 0.45)
        if rule > 0:
            width = 46 * rule
            y = baseline + 30
            painter.setPen(QPen(QColor(198, 112, 58, int(170 * rule)), 1.2))
            painter.drawLine(QPointF(center.x() - width / 2, y), QPointF(center.x() + width / 2, y))

    def _arrow_width(self, count):
        metrics = self._auth_metrics
        spacing = self._auth_font.letterSpacing()
        return metrics.horizontalAdvance(">") * count + spacing * (count - 1)

    def _auth_rect(self, rect):
        metrics = self._auth_metrics
        side = self._arrow_width(3)
        mid = metrics.horizontalAdvance(self._text_enter)
        total = side * 2 + mid + 56
        center = rect.center()
        return QRectF(center.x() - total / 2.0, center.y() + 178, total, 34)

    def _paint_arrow_run(self, painter, x, baseline, text, alpha, outer_at_start):
        """逐字符画箭头，每个字符的相位依次落后，光块就从外侧流向文字。"""
        metrics = self._auth_metrics
        spacing = self._auth_font.letterSpacing()
        count = len(text)
        # 下限不能太低，三个箭头相位错开时会在低谷叠成整行消失。
        floor = 0.62 if self._hover else 0.46
        span = 1.0 - floor
        for index, ch in enumerate(text):
            order = index if outer_at_start else count - 1 - index
            phase = (self._t / ARROW_FLOW - order * ARROW_LAG) % 1.0
            glow = (0.5 + 0.5 * math.cos(phase * math.tau)) ** 1.8
            lit = floor + span * glow
            base = (238, 176, 116) if self._hover else (212, 128, 70)
            painter.setPen(QColor(base[0], base[1], base[2], int(alpha * lit)))
            painter.drawText(QPointF(x, baseline), ch)
            x += metrics.horizontalAdvance(ch) + spacing

    def _paint_pulse(self, painter, left_x, right_x, side_w, baseline, alpha):
        """每隔一会儿，两侧各有一颗光点从箭头外沿滑向文字，收完静一拍再来。"""
        phase = (self._t / PULSE_PERIOD) % 1.0
        if phase > 0.44:
            return
        k = _ease_out(phase / 0.44)
        strength = math.sin(phase / 0.44 * math.pi) ** 2.4
        if strength <= 0.02:
            return

        metrics = self._auth_metrics
        y = baseline - metrics.ascent() * 0.36
        gain = strength * alpha / 255.0
        # 光点只飞到箭头与文字之间的空隙里，压在字上会像一块污渍。
        for origin, target in ((left_x - 7.0, left_x + side_w + 3.0),
                               (right_x + side_w + 7.0, right_x - 3.0)):
            x = origin + (target - origin) * k
            # 横向拖一条尾巴，看起来才是飞过去的，而不是原地亮一个点。
            way = 1.0 if target > origin else -1.0
            tail = 13.0
            bar = QLinearGradient(QPointF(x - way * tail, y), QPointF(x, y))
            bar.setColorAt(0.0, QColor(233, 172, 116, 0))
            bar.setColorAt(0.55, QColor(238, 180, 126, int(84 * gain)))
            bar.setColorAt(1.0, QColor(255, 246, 232, int(210 * gain)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bar)
            painter.drawRect(QRectF(min(x, x - way * tail), y - 1.1, tail, 2.2))

            head = QRadialGradient(QPointF(x, y), 4.2)
            head.setColorAt(0.0, QColor(255, 250, 240, int(225 * gain)))
            head.setColorAt(0.5, QColor(244, 196, 148, int(90 * gain)))
            head.setColorAt(1.0, QColor(233, 172, 116, 0))
            painter.setBrush(head)
            painter.drawEllipse(QPointF(x, y), 4.2, 4.2)

    def _paint_auth(self, painter, rect, progress):
        box = self._auth_rect(rect)
        if self._grant_t > 0.0:
            self._paint_grant(painter, box)
            return

        breathe = 0.78 + 0.22 * math.sin(self._t * 2.4)
        alpha = 255 if self._hover else int(255 * progress * breathe)

        painter.setFont(self._auth_font)
        metrics = self._auth_metrics
        baseline = box.center().y() + metrics.ascent() / 2.0 - 3

        shift = 5.0 if self._hover else 0.0
        mid = self._text_enter
        mid_w = metrics.horizontalAdvance(mid)
        side_w = self._arrow_width(3)
        gap = 13.0
        start = box.center().x() - (side_w * 2 + mid_w + gap * 2) / 2.0

        left_x = start - shift
        right_x = start + side_w + gap + mid_w + gap + shift

        self._paint_arrow_run(painter, left_x, baseline, ">>>", alpha, True)
        self._paint_arrow_run(painter, right_x, baseline, "<<<", alpha, False)

        label = QColor(230, 164, 105, alpha) if self._hover else QColor(216, 212, 205, alpha)
        painter.setPen(label)
        painter.drawText(QPointF(start + side_w + gap, baseline), mid)

        self._paint_pulse(painter, left_x, right_x, side_w, baseline, alpha)

        if self._hover:
            painter.setPen(QPen(QColor(198, 112, 58, 60), 1))
            painter.drawLine(QPointF(box.left() + 8, box.bottom() + 2),
                             QPointF(box.right() - 8, box.bottom() + 2))

    def _paint_grant(self, painter, box):
        """点击授权后的按钮形态变化：箭头拉出空心槽，淡出中进度起跑。
        未开启“跳过载入动画”时只走箭头退场，不画槽也不画进度。"""
        t = self._grant_t
        if not self._grant_bar:
            self._paint_auth_morph(painter, box, t, draw_track=False)
            return
        if t >= MORPH_FLY_END:
            self._paint_progress(painter, box, t - MORPH_PROGRESS_START)
        elif t >= MORPH_PROGRESS_START:
            # 重叠段：进度先画在底槽上，尚未散尽的箭头压在最上层。
            self._paint_progress(painter, box, t - MORPH_PROGRESS_START)
            self._paint_auth_morph(painter, box, t, draw_track=False)
        else:
            self._paint_auth_morph(painter, box, t)

    def _draw_arrow_run(self, painter, x, baseline, text, color):
        """按与闲置态相同的字距画一组箭头（与 _paint_arrow_run 的步进一致）。"""
        metrics = self._auth_metrics
        spacing = self._auth_font.letterSpacing()
        painter.setFont(self._auth_font)
        painter.setPen(color)
        for ch in text:
            painter.drawText(QPointF(x, baseline), ch)
            x += metrics.horizontalAdvance(ch) + spacing

    def _paint_auth_morph(self, painter, box, t, draw_track=True):
        """按钮 → 进度条的变形（t 为点击后经过的秒数）。

        文字闪一下后压扁淡出；左右箭头朝各自指向的方向相对飞出
        （左组向右、右组向左），箭头尖端像刻刀一样在身后拉出空心槽的
        两半，到中心时正好接上成完整底槽；箭头溶掉，随后进度在槽里填充。
        条内不出现任何高亮——亮色只留给进度本身。
        """
        center = box.center()
        metrics = self._auth_metrics
        baseline = center.y() + metrics.ascent() / 2.0 - 3.0
        mid = self._text_enter
        mid_w = metrics.horizontalAdvance(mid)
        side_w = self._arrow_width(3)
        gap = 13.0
        track, _pct = self._progress_layout(box)
        bar_y = track.center().y()

        # 1. 文字：白热闪一下，再横向压扁、淡出，像被抽走。
        melt = _smooth(_clamp(t / 0.15))
        if melt < 1.0:
            alpha = int(255 * (1.0 - melt) ** 1.2)
            flash = math.sin(_clamp(t / 0.20) * math.pi) ** 1.5
            col = QColor(int(230 + 25 * flash), int(164 + 80 * flash),
                         int(105 + 125 * flash), alpha)
            painter.save()
            painter.setFont(self._auth_font)
            painter.translate(center)
            painter.scale(1.0 - 0.88 * melt, 1.0 - 0.2 * melt)
            painter.setPen(col)
            painter.drawText(QPointF(-mid_w / 2.0, baseline - center.y()), mid)
            painter.restore()

        # 2. 箭头起止位置：闲置时两组箭头的外沿正好对齐进度条两端；
        #    飞到位时两组箭头在中心背靠背，各自的尖端正好落在中心线上。
        left_from = center.x() - mid_w / 2.0 - gap - side_w
        right_from = center.x() + mid_w / 2.0 + gap
        left_end = center.x() - side_w
        right_end = center.x()

        def arrow_xs(k):
            f = _smooth(k)
            return (left_from + (left_end - left_from) * f,
                    right_from + (right_end - right_from) * f)

        fly_k = _clamp((t - MORPH_FLY_START) / MORPH_FLY_DUR)
        left_x, right_x = arrow_xs(fly_k)

        # 3. 空心槽：箭头尖端扫过的范围才露出槽体，裁切边正好压在箭头下面。
        #    两半在中心线上对齐拼接，不需要额外补一块。
        if draw_track and fly_k > 0.0:
            left_tip = left_x + side_w
            right_tip = right_x
            if left_tip - track.left() > 0.5:
                painter.save()
                painter.setClipRect(QRectF(track.left(), track.top() - 1.0,
                                          left_tip - track.left(), track.height() + 2.0))
                self._paint_track(painter, track)
                painter.restore()
            if track.right() - right_tip > 0.5:
                painter.save()
                painter.setClipRect(QRectF(right_tip, track.top() - 1.0,
                                          track.right() - right_tip, track.height() + 2.0))
                self._paint_track(painter, track)
                painter.restore()

        # 4. 箭头本体：铜橙、带两层递减残影；临近中心时缩窄到 80% 并渐隐。
        arrive = _clamp((fly_k - MORPH_FADE_START) / (1.0 - MORPH_FADE_START))
        arrow_alpha = int(255 * (1.0 - arrive))
        if arrow_alpha > 0:
            squeeze = 1.0 - 0.20 * arrive
            l_off = left_x - center.x()
            r_off = right_x - center.x()

            for back, weight in ((0.10, 0.10), (0.05, 0.28)):
                if fly_k - back <= 0.0:
                    continue
                gl_x, gr_x = arrow_xs(fly_k - back)
                ghost = QColor(214, 156, 104, int(arrow_alpha * weight))
                self._draw_arrow_run(painter, gl_x, baseline, ">>>", ghost)
                self._draw_arrow_run(painter, gr_x, baseline, "<<<", ghost)

            # 尖端一点很淡的暖光，给运动一点速度感，但不至于被误认成进度。
            glow_fade = (1.0 - arrive) ** 2
            if glow_fade > 0.0:
                for tip_off in (l_off + side_w - 4.0, r_off + 4.0):
                    tip_x = center.x() + tip_off * squeeze
                    glow = QRadialGradient(QPointF(tip_x, bar_y), 9.0)
                    glow.setColorAt(0.0, QColor(244, 192, 144, int(78 * glow_fade)))
                    glow.setColorAt(0.5, QColor(226, 160, 104, int(26 * glow_fade)))
                    glow.setColorAt(1.0, QColor(226, 160, 104, 0))
                    painter.setBrush(glow)
                    painter.drawEllipse(QPointF(tip_x, bar_y), 9.0, 9.0)

            col = QColor(232, 176, 122, arrow_alpha)
            painter.save()
            painter.translate(center.x(), baseline)
            painter.scale(squeeze, 1.0)
            self._draw_arrow_run(painter, l_off, 0.0, ">>>", col)
            self._draw_arrow_run(painter, r_off, 0.0, "<<<", col)
            painter.restore()

    def _paint_track(self, painter, track):
        """空心进度槽：一格暗底 + 一圈极细的中性描边（不抢进度的亮色）。"""
        radius = track.height() / 2.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 10))
        painter.drawRoundedRect(track, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
        painter.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5),
                                radius - 0.5, radius - 0.5)

    def _progress_layout(self, box):
        """进度条宽度与闲置态整行按钮同宽（两侧箭头外沿对齐条的两端），
        百分比居中放在条的下方。"""
        side_w = self._arrow_width(3)
        mid_w = self._auth_metrics.horizontalAdvance(self._text_enter)
        track_w, track_h = mid_w + 2 * 13.0 + 2 * side_w, 5.0
        cx = box.center().x()
        cy = box.center().y()
        track = QRectF(cx - track_w / 2.0, cy - track_h / 2.0, track_w, track_h)
        pct = QRectF(cx - 40.0, track.bottom() + 7.0, 80.0, 16.0)
        return track, pct

    def _paint_progress(self, painter, box, local_t):
        appear = _clamp(local_t / 0.14)
        raw = _clamp(local_t / PROGRESS_DUR)
        value = _smooth(raw)
        track, pct_rect = self._progress_layout(box)

        # 空心底槽
        self._paint_track(painter, track)

        # 已填充部分：从左到右的铜橙渐变
        fill_w = track.width() * value
        if fill_w > 0.1:
            fill = QRectF(track.left(), track.top(), fill_w, track.height())
            gradient = QLinearGradient(track.left(), 0, track.right(), 0)
            gradient.setColorAt(0.0, QColor(176, 99, 52, int(255 * appear)))
            gradient.setColorAt(1.0, QColor(236, 178, 122, int(255 * appear)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(fill, track.height() / 2.0, track.height() / 2.0)

            # 头部柔光，让前进的端点有一点温度
            head = QPointF(track.left() + fill_w, track.center().y())
            glow = QRadialGradient(head, 13.0)
            glow.setColorAt(0.0, QColor(255, 226, 196, int(140 * appear)))
            glow.setColorAt(0.5, QColor(236, 172, 116, int(56 * appear)))
            glow.setColorAt(1.0, QColor(236, 172, 116, 0))
            painter.setBrush(glow)
            painter.drawEllipse(head, 13.0, 13.0)

        painter.setFont(self._progress_font)
        painter.setPen(QColor(156, 142, 126, int(220 * appear)))
        text = f"{int(round(value * 100))}%"
        painter.drawText(pct_rect, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_footer(self, painter, rect, progress):
        alpha = int(150 * progress)
        painter.setFont(self._foot_font)
        painter.setPen(QColor(111, 118, 129, alpha))
        painter.drawText(QPointF(self._frame.left() + 34, self._frame.bottom() - 26),
                         self._text_offline)
        # 版权居中，与左右两条脚注同一行。用 QRectF 居中而不是算宽度，
        # 换字号或换字体时不用重新对基线。
        painter.drawText(QRectF(self._frame.left(), self._frame.bottom() - 40,
                                self._frame.width(), 20),
                         Qt.AlignmentFlag.AlignCenter, "© 2026 Lucrisect")
        version = config.APP_VERSION_PREFIX + config.APP_VERSION
        painter.drawText(QRectF(self._frame.right() - 160, self._frame.bottom() - 40, 126, 20),
                         Qt.AlignmentFlag.AlignRight, version)

    def _begin_grant(self):
        """点击授权：按钮先坍缩成进度条并走满；未开启“跳过载入动画”时
        只走箭头退场，走完由 _tick 发出 granted。"""
        self._hover = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._grant_bar = settings.load_skip_intro()
        self._grant_t = 1e-4  # 置为非零，标记授权流程已开始
        self.update()

    def paint_push(self, painter, rect, progress):
        """镜头前推（画在窗口叠加层上，progress 0→1）。

        分层的先后顺序决定“穿过去”的感觉：背景网格先让开，主界面在它后面
        已经浮现；虫洞环、粒子和控件还在镜头前掠过，最后才散尽；外框几乎
        不动，留到末尾与主界面的描线交接；暖光挂在接缝上，由主界面的暖光
        接住。这样两页是在同一段运动里叠化的，而不是先结束再切换。
        """
        p = _clamp(progress)
        acc = p ** 1.55
        cx = rect.center().x()
        cy = rect.center().y() - GUN_LIFT
        focus = QPointF(cx, cy)
        # 背景墙先于前景让开：透过散开的粒子先看见主界面
        bg_out = 1.0 - _smooth(_clamp((p - 0.46) / 0.34))
        fg_out = 1.0 - _smooth(_clamp((p - 0.58) / 0.38))
        t = self._push_t0 + p * 0.78

        # 1. 背景层：网格与辉光随镜头加速放大
        painter.save()
        painter.setOpacity(bg_out)
        if self._backdrop is not None:
            scale_bg = 1.0 + 2.8 * acc
            painter.translate(focus)
            painter.scale(scale_bg, scale_bg)
            painter.translate(-focus)
            painter.drawPixmap(0, 0, self._backdrop)
        else:
            painter.fillRect(rect, QColor(theme.BG))
        painter.restore()

        # 2. 虫洞：环与径向速度线
        if p > 0.015:
            self._paint_warp_tunnel(painter, rect, focus, acc, p, fg_out)

        # 3. 粒子层：实时变形 + 外扩 + 尾迹
        self._paint_push_particles(painter, rect, t, focus, p, acc, fg_out)

        # 4. 界面控件（不含外框）：逐层放大并更快淡出
        ui_out = 1.0 - _smooth(_clamp((p - 0.12) / 0.62))
        if ui_out > 0.002:
            scale_ui = 1.0 + 1.85 * acc
            painter.save()
            painter.setOpacity(ui_out)
            painter.translate(focus)
            painter.scale(scale_ui, scale_ui)
            painter.translate(-focus)
            self._paint_scales(painter, rect, 1.0)
            self._paint_titles(painter, rect, 1.0)
            self._paint_auth(painter, rect, 1.0)
            self._paint_footer(painter, rect, 1.0)
            painter.restore()

        # 5. 外框：几乎固定在窗口边缘，留到末尾与主界面的描线交接
        frame_out = 1.0 - _smooth(_clamp((p - 0.68) / 0.27))
        if frame_out > 0.002:
            frame_scale = 1.0 + 0.06 * acc
            painter.save()
            painter.setOpacity(frame_out)
            painter.translate(focus)
            painter.scale(frame_scale, frame_scale)
            painter.translate(-focus)
            self._paint_frame(painter, 1.0)
            painter.restore()

        # 6. 穿出的暖光：挂在接缝上，叠加层退场后由主界面的暖光接住
        bloom = math.sin(_clamp((p - 0.16) / 0.74) * math.pi) ** 1.25
        bloom_out = 1.0 - _smooth(_clamp((p - 0.66) / 0.34))
        strength = bloom * bloom_out
        if strength > 0.001:
            radius = 160.0 + 360.0 * p
            gradient = QRadialGradient(focus, radius)
            gradient.setColorAt(0.0, QColor(246, 224, 202, int(110 * strength)))
            gradient.setColorAt(0.4, QColor(233, 172, 116, int(46 * strength)))
            gradient.setColorAt(1.0, QColor(233, 172, 116, 0))
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawRect(rect)
            painter.restore()

    def _paint_warp_tunnel(self, painter, rect, focus, acc, p, out):
        """虫洞环与径向速度线：从焦点向外飞散。"""
        fade_in = _clamp(p / 0.14)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index in range(4):
            travel = (acc * 1.45 + index / 4.0) % 1.0
            radius = 52.0 + (travel ** 1.55) * 760.0
            alpha = int(64 * out * fade_in * (1.0 - travel) ** 1.5
                        * min(1.0, travel * 10.0))
            if alpha <= 1:
                continue
            painter.setPen(QPen(QColor(233, 172, 116, alpha), 1.2))
            painter.drawEllipse(focus, radius, radius)

        for cos_a, sin_a, offset, length, bright, hot in self._warp_streaks or ():
            travel = (acc * 1.9 + offset) % 1.0
            r0 = 38.0 + travel * travel * 720.0
            seg_len = (18.0 + 150.0 * travel * travel) * length
            alpha = int((105 if hot else 66) * out * fade_in * bright
                        * math.sin(travel * math.pi) ** 0.8)
            if alpha <= 2:
                continue
            x0 = focus.x() + cos_a * r0
            y0 = focus.y() + sin_a * r0
            x1 = focus.x() + cos_a * (r0 + seg_len)
            y1 = focus.y() + sin_a * (r0 + seg_len)
            color = QColor(252, 238, 220, alpha) if hot else QColor(230, 164, 105, alpha)
            pen = QPen(color, 1.5 if hot else 1.05)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))

    def _paint_push_particles(self, painter, rect, t, focus, p, acc, out):
        """推进时的粒子：相机拉近、整枪扭转、粒子错峰螺旋外扩并拖尾。"""
        if not self._points:
            return

        points, _moving, spin, _burst = self._shape_points(t)
        base_yaw, base_pitch = self._pose_at(t, spin)

        prev_p = max(0.0, p - 0.065)
        prev_acc = prev_p ** 1.55

        def params(extra):
            yaw = base_yaw + PUSH_SPIN * extra
            pitch = base_pitch + PUSH_PITCH * extra
            twist = PUSH_TWIST * extra
            return (math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch),
                    math.cos(twist), math.sin(twist),
                    DIST * (1.0 - PUSH_DOLLY * extra))

        ca, sa, cb, sb, sc, ss, dist = params(acc)
        pca, psa, pcb, psb, psc, pss, pdist = params(prev_acc)

        left, top = rect.left() - 30.0, rect.top() - 30.0
        right, bottom = rect.right() + 30.0, rect.bottom() + 30.0
        cx, cy = focus.x(), focus.y()
        dots = {}
        trails = {}
        show_trails = acc > 0.035
        trail_alpha = (0.25 + 0.70 * acc) * out
        lags = self._push_lags

        for index, (sx, sy, sz, tx, ty, tz, delay, dur, tone, _gx, _gy, _gz) in enumerate(points):
            k = (t - delay) / dur
            if k <= 0.0:
                x, y, z = sx, sy, sz
                level_k = 0.40
            else:
                if k > 1.0:
                    k = 1.0
                eased = _ease_out(k)
                x = sx + (tx - sx) * eased
                y = sy + (ty - sy) * eased
                z = sz + (tz - sz) * eased
                level_k = 0.40 + 0.60 * eased

            lag = lags[index]
            factor = 1.0 + acc * (0.36 + 0.68 * lag) + acc * acc * 0.58

            x1 = x * ca - z * sa
            z1 = x * sa + z * ca
            y2 = y * cb - z1 * sb
            z2 = y * sb + z1 * cb
            scale = FOCAL / (dist + z2) * BASE * factor
            rx = x1 * scale
            ry = -y2 * scale
            px = cx + rx * sc - ry * ss
            py = cy + rx * ss + ry * sc
            depth = 0.5 + z2 * 0.9
            if depth < 0.0:
                depth = 0.0
            elif depth > 1.0:
                depth = 1.0

            bucket = int(depth * (len(BUCKET_COLORS) - 1) + 0.5)
            bright = level_k * tone * out
            if bright <= 0.0:
                continue
            if bright > 1.0:
                bright = 1.0
            level = int(bright * 9.0 + 0.5)
            if level <= 0:
                continue

            # 隔一个点画一条尾迹：相邻粒子本来挨得很近，抽掉一半既省开销，
            # 画面也不会糊成一片毛刷。
            if show_trails and not index & 1:
                pfactor = 1.0 + prev_acc * (0.36 + 0.68 * lag) + prev_acc * prev_acc * 0.58
                qx1 = x * pca - z * psa
                qz1 = x * psa + z * pca
                qy2 = y * pcb - qz1 * psb
                qz2 = y * psb + qz1 * pcb
                qscale = FOCAL / (pdist + qz2) * BASE * pfactor
                qrx = qx1 * qscale
                qry = -qy2 * qscale
                qx = cx + qrx * psc - qry * pss
                qy = cy + qrx * pss + qry * psc
                seg2 = (qx - px) ** 2 + (qy - py) ** 2
                if 16.0 < seg2 < 32400.0 and not (
                        max(px, qx) < left or min(px, qx) > right
                        or max(py, qy) < top or min(py, qy) > bottom):
                    key_t = 1 if tone > 1.0 else 0
                    seg = trails.get(key_t)
                    if seg is None:
                        seg = QPolygonF()
                        trails[key_t] = seg
                    seg.append(QPointF(qx, qy))
                    seg.append(QPointF(px, py))

            if left < px < right and top < py < bottom:
                key = (bucket, level, 1 if tone > 1.0 else 0)
                poly = dots.get(key)
                if poly is None:
                    poly = QPolygonF()
                    dots[key] = poly
                poly.append(QPointF(px, py))

        # 尾迹先画，粒子头压在上面；按冷暖分成两组，少切几次画笔。
        for hot, seg in trails.items():
            if len(seg) < 2:
                continue
            if hot:
                color = QColor(252, 238, 220, int(160 * trail_alpha))
                width = 1.65
            else:
                color = QColor(214, 146, 92, int(150 * trail_alpha))
                width = 1.15
            pen = QPen(color, width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.drawLines(seg)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for (bucket, level, hot), poly in sorted(dots.items(), key=lambda item: item[0]):
            ratio = level / 9.0
            if hot:
                r, g, b = HOT
                alpha = int(255 * ratio)
            else:
                r, g, b, base_alpha = BUCKET_COLORS[bucket]
                alpha = int(base_alpha * ratio)
            if alpha <= 2:
                continue
            # 亮度只给一点点粗细：点一粗，重组时上千个点挤回枪形就成了斑块，
            # 细一点才看得出「一颗颗归位」的过程
            width = BUCKET_WIDTHS[bucket] * (0.58 + 0.18 * ratio)
            if bucket >= 4:
                pen = QPen(QColor(r, g, b, int(alpha * 0.10)), width * 2.2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                painter.drawPoints(poly)
            pen = QPen(QColor(r, g, b, alpha), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPoints(poly)
            if bucket >= 4 and ratio > 0.55:
                core = QPen(QColor(252, 240, 228, int(alpha * 0.82)), max(0.9, width * 0.42))
                core.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(core)
                painter.drawPoints(poly)

    def mouseMoveEvent(self, event):
        if self._grant_t > 0.0:
            event.accept()
            return
        hover = self._auth_rect(QRectF(self.rect())).adjusted(-18, -10, 18, 10).contains(event.position())
        if hover != self._hover:
            self._hover = hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)
            self.update()
        if hover:
            event.accept()
        else:
            event.ignore()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._hover and self._grant_t <= 0.0:
            self._begin_grant()
            event.accept()
            return
        event.ignore()
