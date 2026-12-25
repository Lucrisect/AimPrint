"""
click_scene
点小球模式的场景：沿用标定用的方格房间（CalibScene），房间里的两颗标定小球
隐藏不用，换成点小球的一颗随机小球、弹道光带与命中爆闪。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from panda3d.core import CardMaker, ColorBlendAttrib, Vec3

from src.calib.scene import (BALL_DIST, BALL_HALO_SCALE, BALL_TARGET_TINT,
                             BALL_Z, HALO_TARGET, ROOM_BACK_Y, ROOM_FRONT_Y,
                             ROOM_X, ROOM_Z, CalibScene)
from src.range import models
from src.range.scene import Tracer

CLICK_HOT_TINT = (1.0, 0.96, 0.90)
CLICK_HOT_HALO = (0.62, 0.44, 0.30)
PULSE_DURATION = 0.22
# 标定房间小球在 5m 外，靶场那次调好的子弹/爆闪尺寸按距离同比缩小，
# 保持相同的视角大小
FX_SCALE = BALL_DIST / 11.0


def click_ball_position(yaw_deg, pitch_deg):
    """小球世界坐标：yaw 向右为正、pitch 向上为正（度），放在标定房间 5m 远处。"""
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    cp = math.cos(pitch)
    return Vec3(BALL_DIST * cp * math.sin(yaw),
                BALL_DIST * cp * math.cos(yaw),
                BALL_Z + BALL_DIST * math.sin(pitch))


class Burst:
    """命中爆闪：叠加混合的亮核与外层光晕，快速放大并衰减，像小球被打碎的一瞬。"""

    DURATION = 0.26

    def __init__(self, parent, pos, t0, size):
        self.t0 = t0
        self._size = size
        self.node = parent.attachNewNode("burst")
        self.node.setBillboardPointEye()
        self.node.setPos(pos)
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
        self._core.setScale(self._size * (1.41 + 3.06 * k))
        self._core.setColorScale(1.0 * fade, 0.88 * fade, 0.68 * fade, 1.0)
        self._halo.setScale(self._size * (2.61 + 5.33 * k))
        self._halo.setColorScale(0.85 * fade, 0.56 * fade, 0.34 * fade, 1.0)

    def update(self, t):
        k = (t - self.t0) / self.DURATION
        if k >= 1.0:
            return False
        self._apply(max(0.0, k))
        return True

    def destroy(self):
        self.node.removeNode()


class ClickScene(CalibScene):
    """标定方格房间 + 点小球目标 + 弹道光带 + 命中爆闪。"""

    def __init__(self, parent, loader):
        super().__init__(parent, loader)
        # 标定场景自带起始球与目标球；点小球模式只留自己的随机小球
        self.start_ball["root"].hide()
        self.target_ball["root"].hide()

        self._ball = self._make_ball("click-ball", BALL_TARGET_TINT)
        self._ball["root"].hide()
        self._ball_visible = False
        self._ball_hot = False
        self._click_pulse_at = -1.0
        self._tracer_root = self.root.attachNewNode("tracers")
        self.tracers = []
        self.bursts = []

    # ---------- 小球 ----------

    def place_click_ball(self, yaw_deg, pitch_deg):
        """把小球摆到指定视线方向（yaw 向右、pitch 向上为正，度）。"""
        self._ball["root"].setPos(click_ball_position(yaw_deg, pitch_deg))
        self._ball_visible = True
        self._ball_hot = False
        self._click_pulse_at = -1.0
        self._ball["root"].show()
        self._apply_click_pose(0.0)

    def move_click_ball(self, yaw_deg, pitch_deg):
        """移动已显示的小球（跟枪模式逐帧更新），不重置命中高亮与弹跳。"""
        if not self._ball_visible:
            self._ball_visible = True
            self._ball["root"].show()
        self._ball["root"].setPos(click_ball_position(yaw_deg, pitch_deg))

    def hide_click_ball(self):
        self._ball_visible = False
        self._ball_hot = False
        self._ball["root"].hide()

    def set_click_ball_hot(self, hot):
        self._ball_hot = bool(hot)

    def pulse_click_ball(self, t):
        """命中小球时轻轻一弹（球体放大后回收）。"""
        self._click_pulse_at = t + PULSE_DURATION

    def _apply_click_pose(self, t):
        if not self._ball_visible:
            return
        diameter = self._ball["diameter"]
        pulse = 0.5 + 0.5 * math.sin(t * 3.6)
        boost = 1.0
        if self._click_pulse_at >= 0.0 and t < self._click_pulse_at:
            pop = (self._click_pulse_at - t) / PULSE_DURATION
            boost = 1.0 + 0.14 * max(0.0, pop)
        self._ball["body"].setScale(diameter * (1.0 + 0.015 * pulse) * boost)
        halo_s = diameter * BALL_HALO_SCALE * (0.92 + 0.22 * pulse)
        if self._ball_hot:
            halo_s *= 1.18
        self._ball["halo"].setScale(halo_s)
        tint = CLICK_HOT_TINT if self._ball_hot else BALL_TARGET_TINT
        self._ball["body"].setColorScale(*tint, 1.0)
        halo_col = CLICK_HOT_HALO if self._ball_hot else HALO_TARGET
        self._ball["halo"].setColorScale(*halo_col, 1.0)

    # ---------- 子弹特效 ----------

    def ray_end(self, origin, forward):
        """视线射向房间墙壁的落点，用于脱靶时的弹道终点。"""
        candidates = []
        for o, d, low, high in ((origin[0], forward[0], -ROOM_X, ROOM_X),
                                (origin[1], forward[1], ROOM_FRONT_Y, ROOM_BACK_Y),
                                (origin[2], forward[2], 0.0, ROOM_Z)):
            if d > 1e-5:
                candidates.append((high - o) / d)
            elif d < -1e-5:
                candidates.append((low - o) / d)
        positive = [s for s in candidates if s > 0.5]
        s = min(positive) if positive else 20.0
        return Vec3(origin[0] + forward[0] * s,
                    origin[1] + forward[1] * s,
                    origin[2] + forward[2] * s)

    def spawn_tracer(self, start, end, t0, duration):
        self.tracers.append(
            Tracer(self._tracer_root, start, end, t0, duration, scale=FX_SCALE))

    def spawn_burst(self, pos, t0):
        self.bursts.append(Burst(self.root, pos, t0, self._ball["diameter"]))

    # ---------- 每帧更新 ----------

    def update(self, t):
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
        self._apply_click_pose(t)
