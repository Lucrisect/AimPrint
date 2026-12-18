"""
scene
训练场三维场景：钢结构厂房大厅（墙面、屋顶桁架、采光窗、吊灯）、四道射击位、
弹道拖尾、靶位与命中判定，以及第一人称手枪视图模型。

坐标约定：+X 向右、+Y 为靶道纵深、+Z 向上；玩家固定站位，镜头初始朝 +Y。
模型为 3DAssets.dev 的 CC0 资产（FPS Guns and Shooting Range / Machine Shop
and Factory Hall），离线转为带法线的 BAM 放在 assets/range；光照由
render.RangeRenderer 的着色器计算。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
from dataclasses import dataclass

from panda3d.core import (CardMaker, ColorBlendAttrib, Geom, GeomNode,
                          GeomTriangles, GeomVertexData, GeomVertexFormat,
                          GeomVertexWriter, Point3, TransparencyAttrib, Vec3)

from src.range import mesh, models
from src.range.clicker import BALL_ANGLE_RADIUS

CAMERA_POS = Vec3(0.0, 0.0, 1.65)

# 点小球模式：球放在视线前方固定距离，角半径与命中判定共用
CLICK_BALL_DIST = 11.0
CLICK_BALL_RADIUS = CLICK_BALL_DIST * math.tan(math.radians(BALL_ANGLE_RADIUS))
CLICK_BALL_HALO_SCALE = 3.4
CLICK_BALL_TINT = (1.0, 0.95, 0.88)
CLICK_BALL_HOT_TINT = (1.0, 0.98, 0.92)
CLICK_BALL_HALO = (0.34, 0.23, 0.14)
CLICK_BALL_HALO_HOT = (0.60, 0.43, 0.30)


def click_ball_position(yaw_deg, pitch_deg):
    """点小球世界坐标：yaw 向右为正、pitch 向上为正（度），距镜头固定距离。"""
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    cp = math.cos(pitch)
    return Vec3(
        CAMERA_POS[0] + CLICK_BALL_DIST * cp * math.sin(yaw),
        CAMERA_POS[1] + CLICK_BALL_DIST * cp * math.cos(yaw),
        CAMERA_POS[2] + CLICK_BALL_DIST * math.sin(pitch),
    )

# 厂房大厅：3 跨 × 11 跨的 6 米柱网，18m 宽 × 66m 长 × 6m 檐高
HALL_HALF_W = 9.0
HALL_FRONT_Y = -6.0
HALL_BACK_Y = 60.0
HALL_Z = 6.0
FOUNDATION_FRONT = 3.0
FOUNDATION_BACK = 57.0
FIRE_LINE_Y = 3.5

# 兼容旧名字（命中判定的边界计算）
ROOM_HALF_W = HALL_HALF_W
ROOM_Z = HALL_Z

COL_LANE = mesh.rgb("#343b46")
COL_DIST = mesh.rgb("#2a3038")
COL_FIRE = mesh.rgb("#c06a34")
COL_SIGN = mesh.rgb("#748091")

# 模型整体色调：压暗到低照度工业室内，避免无光照管线里发白
TINT_HALL = (0.50, 0.54, 0.60)
TINT_WINDOW = (0.48, 0.53, 0.60)
TINT_ROOF = (0.40, 0.43, 0.49)
TINT_SKY = (0.60, 0.66, 0.74)
TINT_TRUSS = (0.52, 0.55, 0.61)
TINT_COLUMN = (0.48, 0.51, 0.57)
TINT_FLOOR = (0.42, 0.45, 0.50)
TINT_FOUNDATION = (0.56, 0.58, 0.62)
TINT_WOOD = (0.70, 0.66, 0.61)
TINT_BOOTH = (0.62, 0.57, 0.52)
TINT_STEEL = (0.55, 0.58, 0.64)
TINT_DARK = (0.46, 0.47, 0.52)
TINT_BACKSTOP = (0.58, 0.60, 0.64)
TINT_LAMP = (1.00, 0.80, 0.52)
TINT_SIGN = (0.88, 0.88, 0.88)
TARGET_TINT = (0.92, 0.92, 0.90)
TARGET_FLASH = (1.42, 1.10, 0.72)

LANE_XS = (-5.25, -1.75, 1.75, 5.25)
HALL_COLUMNS_X = (-6.0, 0.0, 6.0)
WINDOW_BAYS = (2, 5, 8)
SKYLIGHT_ROWS = (1, 3, 5, 7, 9)
ROOF_ROWS = 11
TRUSS_ROWS = 10
LAMP_ROWS = (3.0, 15.0, 27.0, 39.0, 51.0)

# 第一人称 TTI G34 手枪在相机空间里的位置与大小
GUN_MODEL = "tti_g34"
GUN_SCALE = 1.10
GUN_REST = (0.205, 0.500, -0.195)
GUN_HPR = (181.0, 0.0, 5.0)
GUN_TINT = (1.0, 1.0, 1.0)
# 枪口在模型局部坐标里的位置（+Y 为握把后方，-Y 为枪口）
MUZZLE_LOCAL = (-0.0003, -0.1395, 0.1476)
KICK_DURATION = 0.18
FLASH_DURATION = 0.062


@dataclass(frozen=True)
class TargetSpec:
    """单个靶位：y 为距玩家的纵深，x_min..x_max 为横向活动范围（静止靶两者相等）。"""
    y: float
    z: float
    width: float
    height: float
    x_min: float
    x_max: float
    speed: float = 0.0
    phase: float = 0.0

    @property
    def center_x(self):
        return (self.x_min + self.x_max) * 0.5

    @property
    def moving(self):
        return self.speed > 1e-6 and self.x_max - self.x_min > 1e-6


def _static(x, y, height):
    return TargetSpec(y=y, z=height * 0.5, width=round(0.46 * height, 2),
                      height=height, x_min=x, x_max=x)


def _moving(y, height, x_min, x_max, speed, phase):
    return TargetSpec(y=y, z=height * 0.5, width=round(0.46 * height, 2),
                      height=height, x_min=x_min, x_max=x_max,
                      speed=speed, phase=phase)


# 4 个静止靶 + 3 个横向匀速移动靶，纵深从 9m 一直排到 45m；
# 近靶小、远靶大，保持视角尺寸接近
TARGET_SPECS = (
    _static(-4.8, 9.0, 1.30),
    _static(4.4, 11.5, 1.32),
    _moving(14.0, 1.36, -5.5, 5.5, 1.7, 0.15),
    _static(-4.4, 17.5, 1.42),
    _moving(22.0, 1.48, -6.0, 6.0, 2.3, 0.55),
    _static(0.6, 28.0, 1.56),
    _moving(35.0, 1.66, -6.2, 6.2, 1.4, 0.80),
    _static(4.6, 45.0, 1.82),
)


class Target:
    """靶位：模型靶架（静止用纸靶、移动用人形剪影），移动靶沿 X 轴匀速往返。"""

    def __init__(self, spec, parent, library, paper_proto, silhouette_proto):
        self.spec = spec
        self.root = parent.attachNewNode("target")
        proto = silhouette_proto if spec.moving else paper_proto
        self.body = proto.copyTo(self.root)
        # 模型纸靶原始比例 0.68 × 1.70；命中框按 spec 缩放，并略微加宽
        self.body.setScale(spec.width / 0.68, 1.0, spec.height / 1.70)
        self.body.setPos(0.0, spec.y + 0.20, 0.05)
        self.body.setColorScale(TARGET_TINT[0], TARGET_TINT[1], TARGET_TINT[2], 1.0)
        self._flash_until = -1.0

    def x_at(self, t):
        spec = self.spec
        span = spec.x_max - spec.x_min
        if not spec.moving:
            return spec.center_x
        cycle = span * 2.0
        travel = (t * spec.speed + spec.phase * cycle) % cycle
        offset = travel if travel <= span else cycle - travel
        return spec.x_min + offset

    def update(self, t):
        self.root.setX(self.x_at(t))
        if self._flash_until > 0.0 and t >= self._flash_until:
            self._flash_until = -1.0
            self.body.setColorScale(TARGET_TINT[0], TARGET_TINT[1], TARGET_TINT[2], 1.0)

    def flash(self, t):
        self._flash_until = t + 0.14
        self.body.setColorScale(TARGET_FLASH[0], TARGET_FLASH[1], TARGET_FLASH[2], 1.0)

    def contains(self, world_x, world_z, t):
        """在时刻 t 的靶面范围内命中。"""
        cx = self.x_at(t)
        return (abs(world_x - cx) <= self.spec.width * 0.5 and
                abs(world_z - self.spec.z) <= self.spec.height * 0.5)


class Tracer:
    """一条子弹拖尾：叠加混合的发光光带，从 start 伸向 end，前端带一颗亮斑。"""

    WIDTH = 0.085
    TIP_SIZE = 0.55

    def __init__(self, parent, start, end, t0, duration):
        self.t0 = t0
        self.duration = max(duration, 1e-4)
        self.start = Vec3(start)
        self.end = Vec3(end)
        delta = self.end - self.start
        self._length = delta.length()
        self._dir = delta / self._length if self._length > 1e-5 else Vec3(0.0, 1.0, 0.0)

        # 光带朝向：垂直于弹道与视线（相机位置固定，只在创建时算一次）
        mid = (self.start + self.end) * 0.5
        view = Vec3(*CAMERA_POS) - mid
        side = self._dir.cross(view)
        if side.length() < 1e-5:
            side = Vec3(1.0, 0.0, 0.0)
        self._side = side / side.length() * self.WIDTH

        self.pivot = parent.attachNewNode("tracer")
        self.pivot.setPos(self.start)
        self._gnode = GeomNode("tracer-beam")
        beam = self.pivot.attachNewNode(self._gnode)
        beam.setTexture(models.load_fx_texture("fx_tracer"))
        beam.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                             ColorBlendAttrib.OOne, ColorBlendAttrib.OOne))
        beam.setLightOff()
        beam.setDepthWrite(False)
        beam.setTwoSided(True)
        beam.setBin("transparent", 60)

        card = CardMaker("tracer-tip")
        card.setFrame(-0.5, 0.5, -0.5, 0.5)
        self._tip = self.pivot.attachNewNode(card.generate())
        self._tip.setBillboardPointEye()
        self._tip.setTexture(models.load_fx_texture("fx_core"))
        self._tip.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                                  ColorBlendAttrib.OOne, ColorBlendAttrib.OOne))
        self._tip.setLightOff()
        self._tip.setDepthTest(False)
        self._tip.setDepthWrite(False)
        self._tip.setBin("fixed", 61)
        self._tip.setColorScale(1.0, 0.85, 0.62, 1.0)
        self._tip.hide()
        self._progress = -1.0

    def _build_beam(self, head):
        """按当前弹头位置重建光带四边形（只有 4 个顶点，逐帧重建开销可忽略）。"""
        fmt = GeomVertexFormat.getV3t2()
        vdata = GeomVertexData("tracer-beam", fmt, Geom.UHStatic)
        vdata.setNumRows(4)
        vw = GeomVertexWriter(vdata, "vertex")
        tw = GeomVertexWriter(vdata, "texcoord")
        s = self._side
        quad = (
            (Vec3(0.0, 0.0, 0.0) - s, 0.0, 0.0),
            (Vec3(0.0, 0.0, 0.0) + s, 1.0, 0.0),
            (head + s, 1.0, 1.0),
            (head - s, 0.0, 1.0),
        )
        for point, u, v in quad:
            vw.addData3f(point[0], point[1], point[2])
            tw.addData2f(u, v)
        tris = GeomTriangles(Geom.UHStatic)
        tris.addVertices(0, 1, 2)
        tris.addVertices(0, 2, 3)
        geom = Geom(vdata)
        geom.addPrimitive(tris)
        self._gnode.removeAllGeoms()
        self._gnode.addGeom(geom)

    def update(self, t):
        progress = (t - self.t0) / self.duration
        if progress >= 1.0:
            return False
        progress = max(progress, 0.001)
        if abs(progress - self._progress) > 1e-4:
            self._progress = progress
            head = self._dir * (self._length * progress)
            self._build_beam(head)
            self._tip.setPos(head)
            self._tip.show()
        # 接近弹着点时光斑收小
        self._tip.setScale(self.TIP_SIZE * (1.0 - 0.45 * min(1.0, progress)))
        return True

    def destroy(self):
        self.pivot.removeNode()


class Burst:
    """命中爆闪：叠加混合的亮核与外层光晕，快速放大并衰减，像子弹打碎小球的一瞬。"""

    DURATION = 0.26

    def __init__(self, parent, pos, t0):
        self.t0 = t0
        self.node = parent.attachNewNode("burst")
        self.node.setBillboardPointEye()
        self.node.setPos(pos)
        # 亮核 + 外层暖色光晕，两层一起撑到球的大小附近，远看也清楚
        self._core = self._card("burst-core", "fx_core", 71)
        self._halo = self._card("burst-halo", "fx_halo", 70)
        self._apply(0.0)

    def _card(self, name, texture, sort):
        card = CardMaker(name)
        card.setFrame(-0.5, 0.5, -0.5, 0.5)
        node = self.node.attachNewNode(card.generate())
        node.setTwoSided(True)
        node.setTexture(models.load_fx_texture(texture))
        node.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                             ColorBlendAttrib.OOne,
                                             ColorBlendAttrib.OOne))
        node.setLightOff()
        node.setDepthTest(False)
        node.setDepthWrite(False)
        node.setBin("transparent", sort)
        return node

    def _apply(self, k):
        fade = (1.0 - k) ** 1.6
        self._core.setScale(0.62 + 1.35 * k)
        self._core.setColorScale(1.0 * fade, 0.88 * fade, 0.68 * fade, 1.0)
        self._halo.setScale(1.15 + 2.35 * k)
        self._halo.setColorScale(0.85 * fade, 0.56 * fade, 0.34 * fade, 1.0)

    def update(self, t):
        k = (t - self.t0) / self.DURATION
        if k >= 1.0:
            return False
        self._apply(max(0.0, k))
        return True

    def destroy(self):
        self.node.removeNode()


class ViewModel:
    """第一人称手枪：挂在相机上，开火时后坐位移、抬枪并喷出枪口焰。"""

    def __init__(self, camera, loader):
        self._lib = models.ModelLibrary(loader)
        self.root = camera.attachNewNode("viewmodel")
        self.gun = self._lib.add(GUN_MODEL, self.root,
                                 hpr=GUN_HPR, scale=GUN_SCALE,
                                 tint=GUN_TINT)
        self._flash_pos = self.gun.getMat(self.root).xformPoint(
            Point3(*MUZZLE_LOCAL))
        self._flash = self._make_flash()
        self._kick_at = -1.0
        self._flash_at = -1.0
        self.update(0.0)

    def _make_flash(self):
        card = CardMaker("muzzle-flash")
        card.setFrame(-0.5, 0.5, -0.5, 0.5)
        node = self.root.attachNewNode(card.generate())
        node.setPos(self._flash_pos)
        node.setBillboardPointEye()
        node.setTwoSided(True)
        node.setTexture(mesh.make_flash_texture())
        node.setTransparency(TransparencyAttrib.MAlpha)
        node.setLightOff()
        node.setDepthTest(False)
        node.setDepthWrite(False)
        node.setBin("fixed", 40)
        node.hide()
        return node

    def fire(self, now):
        self._kick_at = now
        self._flash_at = now

    def update(self, now):
        kick = 0.0
        if self._kick_at >= 0.0:
            k = (now - self._kick_at) / KICK_DURATION
            if k >= 1.0:
                self._kick_at = -1.0
            elif k < 0.18:
                # 出膛瞬间快速后坐
                kick = (k / 0.18) ** 0.7
            else:
                u = (k - 0.18) / 0.82
                kick = 1.0 - u * u * (3.0 - 2.0 * u)
        self.root.setPos(GUN_REST[0],
                         GUN_REST[1] - 0.034 * kick,
                         GUN_REST[2] + 0.012 * kick)
        self.root.setHpr(0.0, 5.0 * kick, 0.0)

        if self._flash_at >= 0.0:
            fk = (now - self._flash_at) / FLASH_DURATION
            if fk >= 1.0:
                self._flash_at = -1.0
                self._flash.hide()
            else:
                self._flash.show()
                # 用时间做伪随机闪烁，同一帧率下稳定可复现
                flicker = 0.5 + 0.5 * math.sin(now * 3571.0)
                size = 0.125 + 0.055 * flicker - 0.034 * fk
                self._flash.setScale(size)
                self._flash.setColorScale(1.0, 0.88, 0.66, 1.0 - 0.55 * fk)


class RangeScene:
    """场景根节点：静态场馆 + 靶位 + 拖尾，并提供按弹速的命中判定。"""

    def __init__(self, parent, title_font=None, loader=None):
        if loader is None:
            import builtins
            loader = builtins.base.loader
        self.root = parent.attachNewNode("RangeScene")
        self._title_font = title_font
        self._lib = models.ModelLibrary(loader)
        self._build_hall()
        self._build_range()
        self.targets = [Target(spec, self.root, self._lib,
                               self._lib.prototype("paper_target"),
                               self._lib.prototype("silhouette_target"))
                        for spec in TARGET_SPECS]
        self._build_rails()
        self._tracer_root = self.root.attachNewNode("tracers")
        self.tracers = []
        # 点小球层挂在 render 下、与 scene.root 平级，避免被光照管线接管
        self._fx_layer = self.root.getParent().attachNewNode("ClickFxLayer")
        self._build_click_ball()
        self.bursts = []
        self._ball_visible = False
        self._ball_hot = False
        self._ball_pulse_at = -1.0

    # ---------- 点小球：目标球与命中爆闪 ----------

    def _build_click_ball(self):
        self._ball_root = self._fx_layer.attachNewNode("click-ball")
        self._ball_root.setBillboardPointEye()

        card = CardMaker("click-ball-body")
        card.setFrame(-0.5, 0.5, -0.5, 0.5)
        self._ball_body = self._ball_root.attachNewNode(card.generate())
        self._ball_body.setTwoSided(True)
        self._ball_body.setTexture(mesh.make_ball_texture())
        self._ball_body.setTransparency(TransparencyAttrib.MAlpha)
        self._ball_body.setLightOff()
        self._ball_body.setDepthWrite(False)
        self._ball_body.setBin("transparent", 40)

        halo_card = CardMaker("click-ball-halo")
        halo_card.setFrame(-0.5, 0.5, -0.5, 0.5)
        self._ball_halo = self._ball_root.attachNewNode(halo_card.generate())
        self._ball_halo.setTwoSided(True)
        self._ball_halo.setTexture(models.load_fx_texture("fx_halo"))
        self._ball_halo.setAttrib(ColorBlendAttrib.make(
            ColorBlendAttrib.MAdd, ColorBlendAttrib.OOne,
            ColorBlendAttrib.OOne))
        self._ball_halo.setLightOff()
        self._ball_halo.setDepthWrite(False)
        self._ball_halo.setBin("transparent", 39)
        self._ball_root.hide()

    def set_targets_visible(self, visible):
        """点小球模式只留小球，靶架整体隐藏；自由训练保持可见。"""
        for target in self.targets:
            if visible:
                target.root.show()
            else:
                target.root.hide()

    def place_click_ball(self, yaw_deg, pitch_deg):
        """把小球摆到指定视线方向（yaw 向右、pitch 向上为正，度）。"""
        self._ball_root.setPos(click_ball_position(yaw_deg, pitch_deg))
        self._ball_visible = True
        self._ball_hot = False
        self._ball_pulse_at = -1.0
        self._ball_root.show()
        self._apply_ball_pose(0.0)

    def hide_click_ball(self):
        self._ball_visible = False
        self._ball_hot = False
        self._ball_root.hide()

    def set_click_ball_hot(self, hot):
        self._ball_hot = bool(hot)

    def pulse_click_ball(self, t):
        """命中小球时轻轻一弹（球体放大后回收）。"""
        self._ball_pulse_at = t + 0.16

    def spawn_burst(self, pos, t0):
        self.bursts.append(Burst(self._fx_layer, pos, t0))

    def ray_end(self, origin, forward):
        """视线射向场馆边界的落点，用于脱靶时的弹道终点。"""
        s = self._edge_distance(origin, forward)
        return Vec3(origin[0] + forward[0] * s,
                    origin[1] + forward[1] * s,
                    origin[2] + forward[2] * s)

    def _apply_ball_pose(self, t):
        if not self._ball_visible:
            return
        diameter = CLICK_BALL_RADIUS * 2.0
        pulse = 0.5 + 0.5 * math.sin(t * 3.6)
        boost = 1.0
        if self._ball_pulse_at >= 0.0 and t < self._ball_pulse_at:
            pop = (self._ball_pulse_at - t) / 0.16
            boost = 1.0 + 0.26 * max(0.0, pop)
        self._ball_body.setScale(diameter * (1.0 + 0.016 * pulse) * boost)
        halo_s = diameter * CLICK_BALL_HALO_SCALE * (0.94 + 0.20 * pulse)
        if self._ball_hot:
            halo_s *= 1.16
        self._ball_halo.setScale(halo_s)
        tint = CLICK_BALL_HOT_TINT if self._ball_hot else CLICK_BALL_TINT
        self._ball_body.setColorScale(*tint, 1.0)
        halo_col = CLICK_BALL_HALO_HOT if self._ball_hot else CLICK_BALL_HALO
        self._ball_halo.setColorScale(*halo_col, 1.0)

    # ---------- 静态场馆 ----------

    def _build_hall(self):
        add = self._lib.add
        root = self.root

        # 地面：6m × 6m 混凝土地砖铺满大厅
        for ix in (0, 1, 2):
            for iy in range(ROOF_ROWS):
                add("floor_plain", root, (HALL_COLUMNS_X[ix], -3.0 + iy * 6.0, -0.125),
                    tint=TINT_FLOOR)

        # 侧墙：11 跨，其中 3 跨带高窗；两端与转角用钢柱收口
        for side in (-1.0, 1.0):
            for iy in range(11):
                cy = -3.0 + iy * 6.0
                bay = "hall_window" if iy in WINDOW_BAYS else "hall_wall"
                tint = TINT_WINDOW if iy in WINDOW_BAYS else TINT_HALL
                add(bay, root, (side * 9.11, cy, 0.0), hpr=(90.0, 0.0, 0.0), tint=tint)
            for iy in range(12):
                cy = -6.0 + iy * 6.0
                add("hall_column", root, (side * 8.82, cy, 0.0), tint=TINT_COLUMN)

        # 玩家身后的端墙：中间人员门
        for cx in (-6.0, 0.0, 6.0):
            bay = "hall_door" if cx == 0.0 else "hall_wall"
            add(bay, root, (cx, -6.11, 0.0), tint=TINT_HALL)
        for cx in (-3.0, 3.0):
            add("hall_column", root, (cx, -5.82, 0.0), tint=TINT_COLUMN)
        for cx in (-8.82, 8.82):
            add("hall_corner", root, (cx, -5.82, 0.0), tint=TINT_COLUMN)

        # 靶道尽头的端墙：中间卷帘门
        for cx in (-6.0, 0.0, 6.0):
            bay = "hall_shutter" if cx == 0.0 else "hall_wall"
            add(bay, root, (cx, 60.11, 0.0), tint=TINT_HALL)
        for cx in (-3.0, 3.0):
            add("hall_column", root, (cx, 59.82, 0.0), tint=TINT_COLUMN)
        for cx in (-8.82, 8.82):
            add("hall_corner", root, (cx, 59.82, 0.0), tint=TINT_COLUMN)

        # 屋面钢板 + 钢桁架
        for ix in (0, 1, 2):
            for iy in range(ROOF_ROWS):
                skylight = (ix == 1 and iy in SKYLIGHT_ROWS)
                add("hall_skylight" if skylight else "hall_roof", root,
                    (HALL_COLUMNS_X[ix], -3.0 + iy * 6.0, HALL_Z),
                    tint=TINT_SKY if skylight else TINT_ROOF)
        for iy in range(TRUSS_ROWS):
            for cx in HALL_COLUMNS_X:
                add("hall_truss", root, (cx, iy * 6.0, 5.2), tint=TINT_TRUSS)

        # 高位吊灯：沿三列桁架下悬挂
        for ly in LAMP_ROWS:
            for cx in HALL_COLUMNS_X:
                add("high_bay_light", root, (cx, ly, 3.95), tint=TINT_LAMP)

        if self._title_font is not None:
            mesh.text(root, "back-sign", "AIMPRINT  /  RANGE",
                      self._title_font, (0.0, 59.86, 4.55), 1.75, COL_SIGN)

    def _build_range(self):
        add = self._lib.add
        root = self.root

        # 混凝土靶道地坪（14m × 54m），上缘与大厅地砖错开一线
        add("foundation", root, (0.0, 30.0, 0.012), tint=TINT_FOUNDATION)

        # 地面标线：射击线（橙）、三条分道线、每 10 米的距离线
        mesh.floor_rect(root, "fire-line", -6.8, 6.8,
                        FIRE_LINE_Y - 0.04, FIRE_LINE_Y + 0.04, 0.058, COL_FIRE)
        for x in (-7.45, 7.45):
            mesh.floor_rect(root, "fire-mark", x - 0.08, x + 0.08,
                            FIRE_LINE_Y - 0.24, FIRE_LINE_Y + 0.24, 0.058, COL_FIRE)
        for x in (-3.5, 0.0, 3.5):
            mesh.floor_rect(root, "lane-line", x - 0.025, x + 0.025,
                            3.7, 55.4, 0.056, COL_LANE)
        for y in (13.5, 23.5, 33.5, 43.5, 53.5):
            mesh.floor_rect(root, "dist-line", -6.8, 6.8, y - 0.03, y + 0.03,
                            0.056, COL_DIST)

        # 射击线前一排射击台（低矮，不挡视线）
        for x in LANE_XS:
            add("range_bench", root, (x, 3.95, 0.052), tint=TINT_WOOD)

        # 玩家身后：一排射击位隔间、储物架与安全标识
        for x in LANE_XS:
            add("lane_booth", root, (x, -2.0, 0.0), hpr=(180.0, 0.0, 0.0), tint=TINT_BOOTH)
        add("safety_sign", root, (-3.2, -5.72, 0.02), hpr=(180.0, 0.0, 0.0), tint=TINT_SIGN)
        add("safety_sign", root, (3.2, -5.72, 0.02), hpr=(180.0, 0.0, 0.0), tint=TINT_SIGN)
        add("ear_rack", root, (6.2, -5.70, 0.02), hpr=(180.0, 0.0, 0.0), tint=TINT_SIGN)
        add("officer_tower", root, (-7.9, -0.8, 0.0), hpr=(90.0, 0.0, 0.0), tint=TINT_WOOD)

        # 靶道两侧的掩体墙与多孔训练墙
        for y, name in ((19.0, "training_wall"), (33.0, "barricade_wall"),
                        (47.0, "training_wall")):
            for side in (-1.0, 1.0):
                add(name, root, (side * 7.45, y, 0.052), hpr=(90.0, 0.0, 0.0),
                    tint=TINT_WOOD)

        # 尽头挡弹坡：四块并排
        for x in (-5.18, -1.73, 1.73, 5.18):
            add("backstop", root, (x, 56.0, 0.052), scale=(1.15, 1.0, 1.15),
                tint=TINT_BACKSTOP)

    def _build_rails(self):
        for spec in TARGET_SPECS:
            if not spec.moving:
                continue
            length = (spec.x_max - spec.x_min) + 1.8
            self._lib.add("target_rail", self.root,
                          ((spec.x_min + spec.x_max) * 0.5, spec.y + 0.55, 0.052),
                          hpr=(90.0, 0.0, 0.0),
                          scale=(1.0, length / 5.1, 0.82), tint=TINT_STEEL)

    # ---------- 每帧更新 ----------

    def update(self, t):
        for target in self.targets:
            target.update(t)
        alive = []
        for tracer in self.tracers:
            if tracer.update(t):
                alive.append(tracer)
            else:
                tracer.destroy()
        self.tracers = alive
        alive_bursts = []
        for burst in self.bursts:
            if burst.update(t):
                alive_bursts.append(burst)
            else:
                burst.destroy()
        self.bursts = alive_bursts
        self._apply_ball_pose(t)

    # ---------- 射击判定 ----------

    def hit_test(self, origin, forward, t, bullet_speed):
        """沿视线找最先命中的靶；返回 (target 或 None, 弹着点 Vec3, 飞行秒数)。

        带飞行时间：命中与否用 bullet 到达时刻的靶位判断，移动靶需要提前量。
        """
        best = None
        if forward[1] > 1e-4:
            for target in self.targets:
                s = (target.spec.y - origin[1]) / forward[1]
                if s <= 0.5:
                    continue
                flight = s / bullet_speed
                px = origin[0] + forward[0] * s
                pz = origin[2] + forward[2] * s
                if target.contains(px, pz, t + flight):
                    if best is None or s < best[0]:
                        best = (s, target, Vec3(px, target.spec.y, pz), flight)

        if best is not None:
            return best[1], best[2], best[3]

        # 脱靶：拖尾一直飞到大厅边界
        s = self._edge_distance(origin, forward)
        end = Vec3(origin[0] + forward[0] * s,
                   origin[1] + forward[1] * s,
                   origin[2] + forward[2] * s)
        return None, end, s / bullet_speed

    @staticmethod
    def _edge_distance(origin, forward):
        candidates = []
        if forward[1] > 1e-4:
            candidates.append((HALL_BACK_Y - origin[1]) / forward[1])
        elif forward[1] < -1e-4:
            candidates.append((HALL_FRONT_Y - origin[1]) / forward[1])
        if forward[2] > 1e-4:
            candidates.append((HALL_Z - origin[2]) / forward[2])
        elif forward[2] < -1e-4:
            candidates.append((0.05 - origin[2]) / forward[2])
        if forward[0] > 1e-4:
            candidates.append((HALL_HALF_W - origin[0]) / forward[0])
        elif forward[0] < -1e-4:
            candidates.append((-HALL_HALF_W - origin[0]) / forward[0])
        positive = [value for value in candidates if value > 0.5]
        return min(positive) if positive else 20.0

    def spawn_tracer(self, start, end, t0, duration):
        self.tracers.append(Tracer(self._tracer_root, start, end, t0, duration))
