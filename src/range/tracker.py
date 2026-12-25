"""
tracker
靶场「跟枪」模式的状态机（纯 Python，不依赖 Panda3D）：
用当前灵敏度跟随一颗持续移动的目标，按准星与目标的角距离统计在靶时间、
平均偏差与脱靶次数，并折算成"跟枪表现适配百分比"。

口径：
- 在靶 = 准星与目标球心的角距离不超过 TRACK_RADIUS（度）；
- 在靶率 = 在靶累计时间 / 总时长；
- 平均偏差 = 全程角距离按时间加权平均（度）；
- 精度分 = 1 − 平均偏差 / TRACK_ERROR_ZERO（0..1）；
- 适配百分比 = 60% 在靶率 + 40% 精度分。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import random
from dataclasses import dataclass

from src.range.clicker import M_YAW, _angle_between, _clamp, fit_verdict

# 可选的三档跟枪时长（秒）
TRACK_TIERS = (20, 40, 60)
DEFAULT_TRACK_DURATION = 40

# 在靶判定半径与精度分归零的平均偏差（度）
TRACK_RADIUS = 2.4
TRACK_ERROR_ZERO = 6.0
TRACK_WEIGHTS = {"on_target": 0.60, "precision": 0.40}

# 目标运动：横向以 YAW_CENTER 为中心在 ±YAW_SWING 内摆动，左右不完全对称，
# 避开右下角第一人称手枪模型；纵向摆幅较小；两个频率叠加让折返点不固定。
YAW_CENTER = -2.0
YAW_SWING = 11.0
PITCH_SWING = 5.0
YAW_FREQ = (1.25, 2.80)
PITCH_FREQ = (1.60, 0.90)
YAW_MIX = (0.78, 0.22)
PITCH_MIX = (0.72, 0.28)


@dataclass
class TrackSummary:
    sens: float
    duration: float
    elapsed: float
    on_target_ratio: float
    avg_error: float
    breaks: int
    longest_streak: float
    fit_pct: float
    verdict: str
    game: str = ""

    def as_dict(self):
        return {
            "sens": round(self.sens, 4),
            "game": self.game,
            "duration": round(self.duration, 1),
            "elapsed": round(self.elapsed, 2),
            "on_target_ratio": round(self.on_target_ratio, 4),
            "avg_error": round(self.avg_error, 3),
            "breaks": self.breaks,
            "longest_streak": round(self.longest_streak, 2),
            "fit_pct": round(self.fit_pct, 1),
            "verdict": self.verdict,
        }


def summarize_track(sens, duration, elapsed, on_time, error_sum, breaks,
                    longest_streak, game=""):
    """按累计量结算跟枪表现；没有采样时给出空结果，不抛异常。"""
    elapsed = max(0.0, float(elapsed))
    if elapsed > 0.0:
        on_ratio = _clamp(float(on_time) / elapsed)
        avg_error = max(0.0, float(error_sum) / elapsed)
        precision = _clamp(1.0 - avg_error / TRACK_ERROR_ZERO)
    else:
        on_ratio = 0.0
        avg_error = 0.0
        precision = 0.0
    fit_pct = 100.0 * (TRACK_WEIGHTS["on_target"] * on_ratio
                       + TRACK_WEIGHTS["precision"] * precision)
    return TrackSummary(
        sens=float(sens),
        duration=float(duration),
        elapsed=elapsed,
        on_target_ratio=on_ratio,
        avg_error=avg_error,
        breaks=int(breaks),
        longest_streak=max(0.0, float(longest_streak)),
        fit_pct=fit_pct,
        verdict=fit_verdict(fit_pct),
        game=str(game or ""),
    )


class TrackSession:
    """一次跟枪训练：每帧喂当前视角，累计在靶时间、偏差与脱靶次数。"""

    def __init__(self, duration=DEFAULT_TRACK_DURATION, sens=2.0, rng=None,
                 yaw=M_YAW, game=""):
        if sens is None or not math.isfinite(sens) or sens <= 0:
            raise ValueError("sens must be a positive number")
        self.duration = float(duration if duration in TRACK_TIERS
                              else DEFAULT_TRACK_DURATION)
        self.sens = float(sens)
        self.yaw = float(yaw) if yaw and yaw > 0 else M_YAW
        self.game = str(game or "")
        self._rng = rng if rng is not None else random.Random()
        self._phases = (0.0, 0.0, 0.0, 0.0)
        self.state = "idle"
        self.start_time = 0.0
        self.end_time = None
        self.elapsed = 0.0
        self.on_time = 0.0
        self.error_sum = 0.0
        self.breaks = 0
        self.longest_streak = 0.0
        self.summary = None
        self._last_tick = 0.0
        self._on_target = None
        self._streak = 0.0

    @property
    def running(self):
        return self.state == "running"

    @property
    def on_target(self):
        """最近一次采样是否在靶；尚未采样时为 None。"""
        return self._on_target

    def start(self, now):
        """开始一轮：重置累计量并随机化目标运动相位，返回目标初始方向。"""
        self.state = "running"
        self.start_time = float(now)
        self.end_time = None
        self.elapsed = 0.0
        self.on_time = 0.0
        self.error_sum = 0.0
        self.breaks = 0
        self.longest_streak = 0.0
        self.summary = None
        self._last_tick = self.start_time
        self._on_target = None
        self._streak = 0.0
        self._phases = tuple(self._rng.uniform(0.0, math.tau)
                             for _ in range(4))
        return self.target_at(self.start_time)

    def target_at(self, t):
        """t 时刻目标方向：yaw 向右为正、pitch 向上为正（度）。"""
        elapsed = max(0.0, float(t) - self.start_time)
        py1, py2, pp1, pp2 = self._phases
        yaw = YAW_CENTER + YAW_SWING * (
            YAW_MIX[0] * math.sin(YAW_FREQ[0] * elapsed + py1)
            + YAW_MIX[1] * math.sin(YAW_FREQ[1] * elapsed + py2))
        pitch = PITCH_SWING * (
            PITCH_MIX[0] * math.sin(PITCH_FREQ[0] * elapsed + pp1)
            + PITCH_MIX[1] * math.sin(PITCH_FREQ[1] * elapsed + pp2))
        return yaw, pitch

    def aim_error(self, heading, pitch, now):
        """准星到目标球心的角距离（度）；不在进行中返回 None。"""
        if self.state != "running":
            return None
        yaw, tilt = self.target_at(now)
        return _angle_between(-float(heading), float(pitch), yaw, tilt)

    def tick(self, now, heading, pitch):
        """推进一帧：按本帧耗时累计在靶/偏差/脱靶；时间到返回 'done'。"""
        if self.state != "running":
            return None
        now = float(now)
        remaining = self.duration - self.elapsed
        dt = max(0.0, min(now - self._last_tick, remaining))
        self._last_tick = max(self._last_tick, now)
        if dt > 0.0:
            error = self.aim_error(heading, pitch, now)
            self.elapsed += dt
            self.error_sum += error * dt
            on_target = error <= TRACK_RADIUS
            if on_target:
                self.on_time += dt
                self._streak += dt
                if self._streak > self.longest_streak:
                    self.longest_streak = self._streak
            else:
                self._streak = 0.0
            if self._on_target is None:
                self._on_target = on_target
            elif on_target != self._on_target:
                if not on_target:
                    self.breaks += 1
                self._on_target = on_target
        if self.elapsed >= self.duration - 1e-9:
            self.elapsed = self.duration
            self.state = "done"
            self.end_time = self.start_time + self.duration
            self.summary = summarize_track(
                self.sens, self.duration, self.elapsed, self.on_time,
                self.error_sum, self.breaks, self.longest_streak,
                game=self.game)
            return "done"
        return None
