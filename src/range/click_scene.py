"""
click_scene
点小球模式的场景：沿用标定用的方格房间（CalibScene），房间里的两颗标定小球
默认隐藏，换成点小球的一颗随机小球、弹道光带与命中爆闪；标定流程里用
guide_balls=True 保留标定球，并把同一套小球槽位复用成三球训练场。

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

    def __init__(self, parent, loader, guide_balls=False):
        super().__init__(parent, loader)
        # 标定场景自带起始球与目标球；点小球模式隐藏不用，标定流程里保留
        self._guide_visible = bool(guide_balls)
        self.set_guide_visible(self._guide_visible)

        self._balls = []
        self._add_ball()
        self._tracer_root = self.root.attachNewNode("tracers")
        self.tracers = []
        self.bursts = []

    # ---------- 小球 ----------

    def _add_ball(self):
        """追加一个可独立摆放的小球槽位；三球训练场共用一个场景里的多颗球。"""
        index = len(self._balls)
        ball = self._make_ball(f"click-ball-{index}", BALL_TARGET_TINT)
        ball["root"].hide()
        ball["visible"] = False
        ball["hot"] = False
        ball["pulse_at"] = -1.0
        self._balls.append(ball)
        return ball

    def ensure_ball_count(self, count):
        """保证至少有 count 个槽位，多出的槽位留给下一次扩展。"""
        while len(self._balls) < int(count):
            self._add_ball()

    def set_guide_visible(self, visible):
        """标定用的起始球 / 目标球是否显示；三球训练场开始时隐藏。"""
        self._guide_visible = bool(visible)
        for ball in (self.start_ball, self.target_ball):
            if self._guide_visible:
                ball["root"].show()
            else:
                ball["root"].hide()

    def place_ball(self, index, yaw_deg, pitch_deg):
        """把第 index 颗小球摆到指定视线方向（yaw 向右、pitch 向上为正，度）。"""
        ball = self._balls[index]
        ball["root"].setPos(click_ball_position(yaw_deg, pitch_deg))
        ball["visible"] = True
        ball["hot"] = False
        ball["pulse_at"] = -1.0
        ball["root"].show()
        self._apply_ball_state(ball, 0.0)

    def place_balls(self, spots):
        """按顺序摆放多颗球；spots 为 (yaw, pitch) 序列，多出的槽位隐藏。"""
        self.ensure_ball_count(len(spots))
        for index, ball in enumerate(self._balls):
            if index < len(spots):
                yaw_deg, pitch_deg = spots[index]
                self.place_ball(index, yaw_deg, pitch_deg)
            else:
                ball["visible"] = False
                ball["hot"] = False
                ball["root"].hide()

    def hide_ball(self, index):
        ball = self._balls[index]
        ball["visible"] = False
        ball["hot"] = False
        ball["root"].hide()

    def hide_balls(self):
        for index in range(len(self._balls)):
            self.hide_ball(index)

    def set_ball_hot(self, index, hot):
        self._balls[index]["hot"] = bool(hot)

    def set_balls_hot(self, flags):
        """逐球高亮：flags 不足的槽位按未命中处理。"""
        for index, ball in enumerate(self._balls):
            ball["hot"] = bool(index < len(flags) and flags[index])

    def pulse_ball(self, index, t):
        """命中小球时轻轻一弹（球体放大后回收）。"""
        self._balls[index]["pulse_at"] = t + PULSE_DURATION

    # ---------- 单球玩法（点小球模式）的兼容接口 ----------

    def place_click_ball(self, yaw_deg, pitch_deg):
        self.place_ball(0, yaw_deg, pitch_deg)

    def hide_click_ball(self):
        self.hide_balls()

    def set_click_ball_hot(self, hot):
        self.set_ball_hot(0, hot)

    def pulse_click_ball(self, t):
        self.pulse_ball(0, t)

    def _apply_ball_state(self, ball, t):
        if not ball["visible"]:
            return
        diameter = ball["diameter"]
        pulse = 0.5 + 0.5 * math.sin(t * 3.6)
        boost = 1.0
        if ball["pulse_at"] >= 0.0 and t < ball["pulse_at"]:
            pop = (ball["pulse_at"] - t) / PULSE_DURATION
            boost = 1.0 + 0.14 * max(0.0, pop)
        ball["body"].setScale(diameter * (1.0 + 0.015 * pulse) * boost)
        halo_s = diameter * BALL_HALO_SCALE * (0.92 + 0.22 * pulse)
        if ball["hot"]:
            halo_s *= 1.18
        ball["halo"].setScale(halo_s)
        tint = CLICK_HOT_TINT if ball["hot"] else BALL_TARGET_TINT
        ball["body"].setColorScale(*tint, 1.0)
        halo_col = CLICK_HOT_HALO if ball["hot"] else HALO_TARGET
        ball["halo"].setColorScale(*halo_col, 1.0)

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
        # 所有小球同尺寸，直接取首颗球的直径当爆闪基准
        self.bursts.append(Burst(self.root, pos, t0, self._balls[0]["diameter"]))

    # ---------- 每帧更新 ----------

    def update(self, t):
        # 标定阶段的起始球 / 目标球（点小球与三球训练场里已隐藏）
        super().update(t)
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
        for ball in self._balls:
            self._apply_ball_state(ball, t)
