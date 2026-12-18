"""
triplet
标定结束后的小球训练场状态机（纯 Python，不依赖 Panda3D）：
场上始终同时存在三颗小球，固定 5 米距离所以视觉大小完全一致；任意一颗
被击破后立刻在同一槽位补一颗新球；限时 60 秒，到点结束再进入标定汇总。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import random
from dataclasses import dataclass

from src.calib.session import BALL_ANGLE_RADIUS

# 同屏小球数量与限时（秒）
TRIPLET_COUNT = 3
TRIPLET_DURATION = 60.0
# 小球出现在正面视场里：偏航 ±24°、俯仰 ±13°，都在默认 90° 视野内
TRIPLET_YAW_SPAN = 24.0
TRIPLET_PITCH_SPAN = 13.0
# 同屏两球的最小角距离，避免叠在一起
TRIPLET_MIN_SEPARATION = 9.0
# 新球与当前准星的最小角距离，保证必须动鼠标才能命中
TRIPLET_MIN_OFFSET = 4.0
# 右下方是第一人称手枪模型，落进这一块的小球会被枪身挡住
TRIPLET_GUN_YAW = 10.0
TRIPLET_GUN_PITCH = -4.0


def _angle_between(yaw_a, pitch_a, yaw_b, pitch_b):
    """两个视线方向（偏航向右为正、俯仰向上为正，单位度）的夹角。"""
    dyaw = (yaw_a - yaw_b) * math.cos(math.radians((pitch_a + pitch_b) * 0.5))
    dpitch = pitch_a - pitch_b
    return math.hypot(dyaw, dpitch)


@dataclass(frozen=True)
class TripletBall:
    """场上的一颗小球：slot 是固定的显示槽位，serial 是生成序号。"""
    slot: int
    serial: int
    yaw: float
    pitch: float


class TripletSession:
    """一次小球训练：每帧喂 tick 计时，左键调用 shoot 结算命中并立刻补位。"""

    def __init__(self, sens=2.0, duration=TRIPLET_DURATION,
                 count=TRIPLET_COUNT, rng=None):
        if sens is None or not math.isfinite(sens) or sens <= 0:
            raise ValueError("sens must be a positive number")
        self.sens = float(sens)
        self.duration = max(1.0, float(duration))
        self.count = max(1, int(count))
        self._rng = rng if rng is not None else random.Random()
        self.state = "idle"
        self.start_time = 0.0
        self.end_time = None
        self.balls = []
        self.shots = 0
        self.hits = 0
        self.last_error = None
        self.last_hit = None
        self._serial = 0

    @property
    def running(self):
        return self.state == "running"

    def start(self, now, heading=0.0, pitch=0.0):
        """开训：一次性摆好三颗球，返回小球列表（下标即槽位）。"""
        self.state = "running"
        self.start_time = float(now)
        self.end_time = None
        self.balls = []
        self.shots = 0
        self.hits = 0
        self.last_error = None
        self.last_hit = None
        self._serial = 0
        for slot in range(self.count):
            self.balls.append(self._spawn(slot, self.balls, heading, pitch))
        return list(self.balls)

    def _spawn(self, slot, others, heading, pitch):
        """在正面视场里随机挑一个位置：避开其余存活的小球，也避开当前准星。"""
        self._serial += 1
        yaw = 0.0
        tilt = 0.0
        for _ in range(96):
            yaw = self._rng.uniform(-TRIPLET_YAW_SPAN, TRIPLET_YAW_SPAN)
            tilt = self._rng.uniform(-TRIPLET_PITCH_SPAN, TRIPLET_PITCH_SPAN)
            if yaw > TRIPLET_GUN_YAW and tilt < TRIPLET_GUN_PITCH:
                continue
            if any(_angle_between(yaw, tilt, b.yaw, b.pitch)
                   < TRIPLET_MIN_SEPARATION for b in others):
                continue
            if _angle_between(-float(heading), float(pitch), yaw, tilt) \
                    < TRIPLET_MIN_OFFSET:
                continue
            break
        return TripletBall(slot=slot, serial=self._serial, yaw=yaw, pitch=tilt)

    def time_left(self, now):
        """剩余秒数；已结束返回 0。"""
        if self.state != "running":
            return 0.0
        return max(0.0, self.duration - (float(now) - self.start_time))

    def tick(self, now):
        """推进计时。返回 None / 'done'（60 秒到点）。"""
        if self.state != "running":
            return None
        if float(now) - self.start_time >= self.duration:
            self.state = "done"
            self.end_time = float(now)
            return "done"
        return None

    def aim_error(self, heading, pitch):
        """准星到最近一颗小球的角距离（度）；未在训练中返回 None。"""
        if self.state != "running" or not self.balls:
            return None
        yaw = -float(heading)
        tilt = float(pitch)
        return min(_angle_between(yaw, tilt, b.yaw, b.pitch) for b in self.balls)

    def hot_flags(self, heading, pitch):
        """每颗球是否落在准星判定圈内，用于逐球高亮。"""
        yaw = -float(heading)
        tilt = float(pitch)
        return [_angle_between(yaw, tilt, b.yaw, b.pitch) <= BALL_ANGLE_RADIUS
                for b in self.balls]

    def shoot(self, now, heading, pitch):
        """开一枪：命中最近的小球就立刻补位。返回 'hit' / 'miss' / 'done'。"""
        if self.state != "running" or not self.balls:
            return None
        if float(now) - self.start_time >= self.duration:
            self.state = "done"
            self.end_time = float(now)
            return "done"
        self.shots += 1
        yaw = -float(heading)
        tilt = float(pitch)
        target = min(self.balls, key=lambda b: _angle_between(
            yaw, tilt, b.yaw, b.pitch))
        error = _angle_between(yaw, tilt, target.yaw, target.pitch)
        self.last_error = error
        if error > BALL_ANGLE_RADIUS:
            return "miss"
        self.hits += 1
        self.last_hit = target
        # 被击破的槽位立刻补一颗新球，场上始终保持三颗
        others = [b for b in self.balls if b.slot != target.slot]
        self.balls[target.slot] = self._spawn(target.slot, others,
                                              heading, pitch)
        return "hit"
