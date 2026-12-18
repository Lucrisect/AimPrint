"""
scene
标定场景：横竖线交错的方格房间（地面、四壁、顶棚）、两枚目标小球与第一人称手枪。
场景不用灯光材质，几何与贴图直接给出颜色；手枪复用训练场的 ViewModel。

坐标约定与训练场一致：+X 向右、+Y 向前、+Z 向上；玩家站在原点，初始镜头朝 +Y。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from panda3d.core import (CardMaker, ColorBlendAttrib, PNMImage, SamplerState,
                          Texture, TransparencyAttrib, Vec3)

from src.calib.session import BALL_ANGLE_RADIUS, BALL_DIST
from src.range import mesh, models
from src.range.scene import CAMERA_POS

# 房间尺寸（米）与格子贴图的覆盖跨度（4 个 1 米方格一循环）
ROOM_X = 12.0
ROOM_FRONT_Y = -8.0
ROOM_BACK_Y = 13.0
ROOM_Z = 9.0
GRID_SPAN = 4.0

# 目标小球：默认放在 BALL_DIST 米外、与视线同高（距离由每轮计划给出）；
# 角半径由 session 的命中判定共用
BALL_Z = float(CAMERA_POS[2])
BALL_WORLD_RADIUS = BALL_DIST * math.tan(math.radians(BALL_ANGLE_RADIUS))
BALL_HALO_SCALE = 4.2

GRID_BASE_A = (20, 26, 35)
GRID_BASE_B = (13, 17, 24)
GRID_MINOR = (52, 65, 84)
GRID_MAJOR = (96, 116, 144)

BALL_START_TINT = (0.86, 0.86, 0.86)
BALL_TARGET_TINT = (1.0, 0.84, 0.68)
HALO_START = (0.16, 0.17, 0.19)
HALO_TARGET = (0.42, 0.26, 0.14)


def _smooth(edge0, edge1, value):
    if edge0 == edge1:
        return 1.0 if value >= edge1 else 0.0
    t = max(0.0, min(1.0, (value - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def make_grid_texture(name="calib-grid", size=512, cells=4):
    """生成可平铺的方格贴图：深浅交错的方格，细线分格、粗线收边。"""
    cell = size // cells
    image = PNMImage(size, size, 3)
    for y in range(size):
        cy = y // cell
        ly = y % cell
        for x in range(size):
            cx = x // cell
            lx = x % cell
            r, g, b = GRID_BASE_A if (cx + cy) % 2 == 0 else GRID_BASE_B
            if lx < 2 or ly < 2:
                r, g, b = GRID_MINOR
            if (cx == 0 and lx < 3) or (cy == 0 and ly < 3):
                r, g, b = GRID_MAJOR
            image.setXelVal(x, y, r, g, b)
    texture = Texture(name)
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    texture.setAnisotropicDegree(4)
    texture.setWrapU(SamplerState.WM_repeat)
    texture.setWrapV(SamplerState.WM_repeat)
    return texture


def make_ball_texture(name="calib-ball", size=192):
    """球体贴图：左上受光的暖白球面，带透明软边。"""
    image = PNMImage(size, size, 4)
    center = (size - 1) * 0.5
    lx, ly, lz = -0.45, 0.55, 0.70
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / ln, ly / ln, lz / ln
    for py in range(size):
        ny = (center - py) / center
        for px in range(size):
            nx = (px - center) / center
            r2 = nx * nx + ny * ny
            if r2 >= 1.0:
                image.setXelA(px, py, 0.0, 0.0, 0.0, 0.0)
                continue
            nz = math.sqrt(1.0 - r2)
            diff = max(0.0, nx * lx + ny * ly + nz * lz)
            rim = (1.0 - nz) ** 2.2
            shade = 0.26 + 0.82 * diff
            # 亮部偏暖白，暗部带一点冷灰，边缘收紧
            red = min(1.0, 0.98 * shade + 0.10 * rim)
            green = min(1.0, 0.94 * shade + 0.07 * rim)
            blue = min(1.0, 0.88 * shade + 0.04 * rim)
            alpha = 1.0 - _smooth(0.93, 1.0, math.sqrt(r2))
            image.setXelA(px, py, red, green, blue, alpha)
    texture = Texture(name)
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear)
    texture.setWrapU(SamplerState.WM_clamp)
    texture.setWrapV(SamplerState.WM_clamp)
    return texture


class CalibScene:
    """方格房间 + 两枚小球；房间静态，小球每轮重新摆放。"""

    def __init__(self, parent, loader):
        self.root = parent.attachNewNode("CalibScene")
        self._grid_tex = make_grid_texture()
        self._ball_tex = make_ball_texture()
        self._halo_tex = models.load_fx_texture("fx_halo")
        self._build_room()
        self._build_balls()
        self.start_pos = Vec3(0.0, BALL_DIST, BALL_Z)
        self.target_pos = Vec3(0.0, BALL_DIST, BALL_Z)
        self._hot = False
        self._pulse_at = -1.0
        self.place_round(1, 24.0)

    # ---------- 房间 ----------

    def _grid_quad(self, name, points, uvs):
        node = mesh._quad(self.root, name, points, (1.0, 1.0, 1.0), uvs=uvs)
        node.setTexture(self._grid_tex)
        node.setLightOff()
        return node

    def _build_room(self):
        x0, x1 = -ROOM_X, ROOM_X
        y0, y1 = ROOM_FRONT_Y, ROOM_BACK_Y
        z0, z1 = 0.0, ROOM_Z
        span = GRID_SPAN

        # 地面
        self._grid_quad("grid-floor", [(x0, y0, z0), (x1, y0, z0),
                                       (x1, y1, z0), (x0, y1, z0)],
                        [(x0 / span, y0 / span), (x1 / span, y0 / span),
                         (x1 / span, y1 / span), (x0 / span, y1 / span)])
        # 顶棚
        self._grid_quad("grid-ceiling", [(x0, y1, z1), (x1, y1, z1),
                                         (x1, y0, z1), (x0, y0, z1)],
                        [(x0 / span, y1 / span), (x1 / span, y1 / span),
                         (x1 / span, y0 / span), (x0 / span, y0 / span)])
        # 尽头墙
        self._grid_quad("grid-back", [(x0, y1, z0), (x1, y1, z0),
                                      (x1, y1, z1), (x0, y1, z1)],
                        [(x0 / span, z0 / span), (x1 / span, z0 / span),
                         (x1 / span, z1 / span), (x0 / span, z1 / span)])
        # 玩家身后的墙
        self._grid_quad("grid-front", [(x1, y0, z0), (x0, y0, z0),
                                       (x0, y0, z1), (x1, y0, z1)],
                        [(x1 / span, z0 / span), (x0 / span, z0 / span),
                         (x0 / span, z1 / span), (x1 / span, z1 / span)])
        # 左右侧墙
        self._grid_quad("grid-left", [(x0, y1, z0), (x0, y0, z0),
                                      (x0, y0, z1), (x0, y1, z1)],
                        [(y1 / span, z0 / span), (y0 / span, z0 / span),
                         (y0 / span, z1 / span), (y1 / span, z1 / span)])
        self._grid_quad("grid-right", [(x1, y0, z0), (x1, y1, z0),
                                       (x1, y1, z1), (x1, y0, z1)],
                        [(y0 / span, z0 / span), (y1 / span, z0 / span),
                         (y1 / span, z1 / span), (y0 / span, z1 / span)])
        # 尽头墙脚的一道暖色收边线，给纵深一个落点
        mesh.wall_y(self.root, "grid-accent-line", y1 - 0.02,
                    -ROOM_X, ROOM_X, 0.015, 0.035, (0.42, 0.25, 0.15))

    # ---------- 小球 ----------

    def _make_ball(self, name, tint):
        root = self.root.attachNewNode(name)
        diameter = BALL_WORLD_RADIUS * 2.0

        cm = CardMaker(name + "-halo")
        cm.setFrame(-0.5, 0.5, -0.5, 0.5)
        halo = root.attachNewNode(cm.generate())
        halo.setBillboardPointEye()
        halo.setTexture(self._halo_tex)
        halo.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                             ColorBlendAttrib.OOne, ColorBlendAttrib.OOne))
        halo.setLightOff()
        halo.setDepthTest(False)
        halo.setDepthWrite(False)
        halo.setBin("transparent", 20)

        cm = CardMaker(name + "-body")
        cm.setFrame(-0.5, 0.5, -0.5, 0.5)
        body = root.attachNewNode(cm.generate())
        body.setBillboardPointEye()
        body.setTexture(self._ball_tex)
        body.setTransparency(TransparencyAttrib.MAlpha)
        body.setLightOff()
        body.setDepthWrite(False)
        body.setBin("transparent", 30)

        return {"root": root, "halo": halo, "body": body,
                "tint": tint, "diameter": diameter}

    def _build_balls(self):
        self.start_ball = self._make_ball("start-ball", BALL_START_TINT)
        self.target_ball = self._make_ball("target-ball", BALL_TARGET_TINT)

    def place_round(self, direction, angle_deg, distance=BALL_DIST, height=0.0):
        """摆好本轮两个球：起始球在正前方，目标球落在正面那面墙上。

        水平方向按 angle_deg 偏转、竖直方向按 height（米）抬高或压低、纵深按
        distance 米——三个量一起决定球在正面上落在哪一格。球的半径按世界尺寸算
        （不随距离放大），所以远的球在屏幕上明显更小。
        """
        angle = math.radians(angle_deg)
        self.start_pos = Vec3(0.0, distance, BALL_Z)
        self.target_pos = Vec3(direction * distance * math.sin(angle),
                               distance * math.cos(angle), BALL_Z + height)
        self._hot = False
        self._pulse_at = -1.0
        self._apply_ball_pose(0.0)

    def _apply_ball_pose(self, t):
        diameter = BALL_WORLD_RADIUS * 2.0
        pulse = 0.5 + 0.5 * math.sin(t * 3.6)
        boost = 1.0
        if self._pulse_at >= 0.0 and t < self._pulse_at:
            pop = (self._pulse_at - t) / 0.22
            boost = 1.0 + 0.12 * max(0.0, pop)
        self.start_ball["root"].setPos(self.start_pos)
        self.target_ball["root"].setPos(self.target_pos)
        self.start_ball["body"].setScale(diameter)
        self.start_ball["halo"].setScale(diameter * BALL_HALO_SCALE * 0.85)
        self.start_ball["body"].setColorScale(*self.start_ball["tint"], 1.0)
        halo_s = diameter * BALL_HALO_SCALE * (0.92 + 0.22 * pulse)
        if self._hot:
            halo_s *= 1.18
        self.target_ball["body"].setScale(diameter * (1.0 + 0.015 * pulse) * boost)
        self.target_ball["halo"].setScale(halo_s)
        if self._hot:
            tint = (1.0, 0.96, 0.90)
        else:
            tint = BALL_TARGET_TINT
        self.target_ball["body"].setColorScale(*tint, 1.0)
        halo_col = HALO_TARGET if not self._hot else (0.62, 0.44, 0.30)
        self.target_ball["halo"].setColorScale(*halo_col, 1.0)
        self.start_ball["halo"].setColorScale(*HALO_START, 1.0)

    def set_hot(self, hot):
        self._hot = bool(hot)

    def flash(self, now):
        """本轮结算时目标球轻轻一弹。"""
        self._pulse_at = now + 0.22

    def update(self, t):
        self._apply_ball_pose(t)

    def midpoint(self):
        return (self.start_pos + self.target_pos) * 0.5
