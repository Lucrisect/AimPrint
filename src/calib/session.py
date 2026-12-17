"""
session
标定引导的测量状态机（纯 Python，不依赖 Panda3D）：
12 轮左右交替跟转，每轮从起始小球甩向目标小球，记录整段轨迹；
停稳（或超时）后结算本轮偏差，过冲说明灵敏度/DPI 偏高，欠冲说明偏低；
剔除前 2 轮，取剩余样本中位数并给出建议灵敏度、建议 DPI 与离散度。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
from dataclasses import dataclass, field

# CS 系口径：θ(度) = counts × sens × m_yaw
M_YAW = 0.022

TOTAL_ROUNDS = 12
DROP_ROUNDS = 2
# 每对左右共用一个角度，共 6 个角度：覆盖近、中、远三种距离，避免只适应单一幅度
ROUND_ANGLES = (24.0, 30.0, 20.0, 34.0, 26.0, 32.0)

# 目标小球角半径（度）：准星落进这个圆内算命中
BALL_ANGLE_RADIUS = 1.15
# 起始判定：累计鼠标位移超过这个 count 数认为动作已开始
MIN_START_MOVE = 8.0
MIN_TRACK_TIME = 0.06
# 停稳判定：最近窗口内的移动速度低于阈值并持续一小段时间
SETTLE_WINDOW = 0.08
SETTLE_SPEED = 50.0
SETTLE_TIME = 0.12
ROUND_TIMEOUT = 4.5
# 转过目标角度的最小比例，低于它视为无效动作（重来本轮）
MIN_TURN_FRAC = 0.12

FEEDBACK_TIME = 0.85
RETRY_TIME = 0.70
# 判定"合适"的相对偏差带；离散度超过该比例提示重测
MATCH_TOL = 0.035
CI_LIMIT_PCT = 3.0


@dataclass(frozen=True)
class RoundPlan:
    """第 index 轮的目标：direction=+1 向右，-1 向左；angle 为偏转角度（度）。"""
    index: int
    direction: int
    angle: float

    @property
    def direction_name(self):
        return "right" if self.direction > 0 else "left"


@dataclass
class RoundSample:
    """单帧采样：相对本轮开始的时间、视角、累计鼠标 counts。"""
    elapsed: float
    heading: float
    pitch: float
    counts_x: float
    counts_y: float


@dataclass
class RoundResult:
    index: int
    direction: int
    angle: float
    counts: float
    turned: float
    error: float
    vertical: float
    radial: float
    ratio: float
    counts360: float
    inside: bool
    valid: bool
    duration: float
    reason: str
    samples: list = field(default_factory=list, repr=False)

    @property
    def suggestion(self):
        """本轮推算的缩放系数：<1 说明当前偏高需要降低，>1 说明偏低。"""
        if not self.valid or self.turned <= 0.0:
            return None
        return self.angle / self.turned

    def as_dict(self):
        return {
            "index": self.index,
            "direction": "right" if self.direction > 0 else "left",
            "angle": round(self.angle, 3),
            "counts": round(self.counts, 1),
            "turned": round(self.turned, 3),
            "error": round(self.error, 3),
            "vertical": round(self.vertical, 3),
            "ratio": round(self.ratio, 4),
            "counts360": round(self.counts360, 2),
            "inside": self.inside,
            "valid": self.valid,
            "duration": round(self.duration, 3),
            "reason": self.reason,
        }


@dataclass
class CalibrationSummary:
    sens: float
    dpi: object
    total_rounds: int
    valid_count: int
    used_count: int
    counts360: float
    ci_pct: float
    ratio_median: float
    verdict: str
    suggested_sens: float
    suggested_dpi: object
    cm360: object
    retest: bool
    rounds: list = field(default_factory=list)

    def as_dict(self):
        return {
            "sens": self.sens,
            "dpi": self.dpi,
            "total_rounds": self.total_rounds,
            "valid_count": self.valid_count,
            "used_count": self.used_count,
            "counts360": round(self.counts360, 2),
            "ci_pct": round(self.ci_pct, 2),
            "ratio_median": round(self.ratio_median, 4),
            "verdict": self.verdict,
            "suggested_sens": round(self.suggested_sens, 4),
            "suggested_dpi": self.suggested_dpi,
            "cm360": self.cm360,
            "retest": self.retest,
            "rounds": self.rounds,
        }


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) * 0.5


def summarize(results, sens, dpi, total_rounds=TOTAL_ROUNDS):
    """汇总全部轮次：过滤无效动作、剔除前 2 轮、取中位数并给出建议值。"""
    valid = [r for r in results if r.valid and r.counts360 > 0.0]
    usable = valid[DROP_ROUNDS:] if len(valid) > DROP_ROUNDS else valid
    if not usable:
        usable = valid
    counts_values = [r.counts360 for r in usable]
    counts360 = _median(counts_values) if counts_values else 0.0
    ratio_median = _median([r.ratio for r in usable]) if usable else 0.0
    if len(counts_values) > 1 and counts360 > 0.0:
        mad = _median([abs(v - counts360) for v in counts_values])
        sigma = 1.4826 * mad
        ci_pct = 100.0 * 1.96 * sigma / (math.sqrt(len(counts_values)) * counts360)
    else:
        ci_pct = 0.0

    if counts360 > 0.0:
        suggested_sens = 360.0 / (counts360 * M_YAW)
    else:
        suggested_sens = sens
    suggested_dpi = None
    if dpi:
        suggested_dpi = round(dpi * suggested_sens / sens) if sens > 0 else None
    cm360 = None
    if dpi and counts360 > 0.0:
        cm360 = round(counts360 / dpi * 2.54, 2)

    if not usable or counts360 <= 0.0:
        # 没有可用样本时不臆断偏高或偏低，保持当前设置
        verdict = "match"
    elif ratio_median > 1.0 + MATCH_TOL:
        verdict = "high"
    elif ratio_median < 1.0 - MATCH_TOL:
        verdict = "low"
    else:
        verdict = "match"

    return CalibrationSummary(
        sens=float(sens),
        dpi=dpi,
        total_rounds=total_rounds,
        valid_count=len(valid),
        used_count=len(usable),
        counts360=counts360,
        ci_pct=ci_pct,
        ratio_median=ratio_median,
        verdict=verdict,
        suggested_sens=suggested_sens,
        suggested_dpi=suggested_dpi,
        cm360=cm360,
        retest=ci_pct > CI_LIMIT_PCT,
        rounds=[r.as_dict() for r in results],
    )


class CalibrationSession:
    """一次完整标定的回合推进器；每帧调用 tick 传入视角与鼠标增量。"""

    def __init__(self, sens, dpi=None, total_rounds=TOTAL_ROUNDS,
                 angles=ROUND_ANGLES):
        if sens is None or not math.isfinite(sens) or sens <= 0:
            raise ValueError("sens must be a positive number")
        self.sens = float(sens)
        self.dpi = float(dpi) if dpi else None
        self.total_rounds = max(1, int(total_rounds))
        self.angles = tuple(angles) if angles else ROUND_ANGLES
        self.state = "idle"
        self.round_index = 0
        self.plan = None
        self.results = []
        self.last_result = None
        self.summary = None
        self.feedback_kind = None
        self.feedback_until = 0.0
        self.round_start = 0.0
        self.round_start_heading = 0.0
        self.round_start_pitch = 0.0
        self.move_start = None
        self.last_motion = 0.0
        self.quiet_since = None
        self.brush = []
        self.samples = []
        self.total_dx = 0.0
        self.total_dy = 0.0
        self.abs_motion = 0.0

    @property
    def accepts_input(self):
        return self.state in ("waiting", "tracking")

    def plan_for(self, index):
        angle = self.angles[(index // 2) % len(self.angles)]
        direction = 1 if index % 2 == 0 else -1
        return RoundPlan(index=index, direction=direction, angle=float(angle))

    def start(self, now, heading=0.0, pitch=0.0):
        """开始第一轮，返回本轮计划；heading/pitch 为本轮初始视角。"""
        self.results = []
        self.last_result = None
        self.summary = None
        self.feedback_kind = None
        self.round_index = 0
        self._begin_round(now, heading, pitch)
        return self.plan

    def _begin_round(self, now, heading=0.0, pitch=0.0):
        self.plan = self.plan_for(self.round_index)
        self.state = "waiting"
        self.round_start = now
        self.round_start_heading = float(heading)
        self.round_start_pitch = float(pitch)
        self.move_start = None
        self.last_motion = now
        self.quiet_since = None
        self.brush = []
        self.samples = []
        self.total_dx = 0.0
        self.total_dy = 0.0
        self.abs_motion = 0.0

    def tick(self, now, heading, pitch, dx=0.0, dy=0.0):
        """推进一帧。返回 None / 'round_end' / 'new_round' / 'done'。"""
        if self.state == "idle" or self.state == "done":
            return None
        if self.state == "feedback":
            if now >= self.feedback_until:
                kind = self.feedback_kind
                self.feedback_kind = None
                if kind == "retry":
                    self._begin_round(now)
                    return "new_round"
                if kind == "done" or self.round_index + 1 >= self.total_rounds:
                    self._finish()
                    return "done"
                self.round_index += 1
                self._begin_round(now)
                return "new_round"
            return None

        dx = float(dx)
        dy = float(dy)
        self.total_dx += dx
        self.total_dy += dy
        motion = abs(dx) + abs(dy)
        self.abs_motion += motion
        if motion > 0.0:
            self.last_motion = now
            self.brush.append((now, motion))
        cutoff = now - SETTLE_WINDOW
        while self.brush and self.brush[0][0] < cutoff:
            self.brush.pop(0)
        self.samples.append(RoundSample(
            now - self.round_start, float(heading), float(pitch),
            self.total_dx, self.total_dy))

        if self.state == "waiting":
            if self.abs_motion >= MIN_START_MOVE:
                self.state = "tracking"
                self.move_start = now
                self.quiet_since = None
            return None

        # tracking：速度低于阈值并持续一小段时间，视为手停住了
        if now - self.move_start < MIN_TRACK_TIME:
            return None
        speed = sum(count for _, count in self.brush) / SETTLE_WINDOW
        if speed <= SETTLE_SPEED:
            if self.quiet_since is None:
                self.quiet_since = now
            elif now - self.quiet_since >= SETTLE_TIME:
                return self._end_round(now, heading, pitch, "settle")
        else:
            self.quiet_since = None
        if now - self.move_start >= ROUND_TIMEOUT:
            return self._end_round(now, heading, pitch, "timeout")
        return None

    def live_error(self, heading, pitch):
        """当前准星相对目标小球的（横向偏差, 纵向偏差, 径向偏差）度数。"""
        if not self.accepts_input:
            return None
        turned = self.plan.direction * (-(heading - self.round_start_heading))
        error = turned - self.plan.angle
        vertical = pitch - self.round_start_pitch
        return error, vertical, math.hypot(error, vertical)

    def _end_round(self, now, heading, pitch, reason):
        plan = self.plan
        turned = plan.direction * (-(heading - self.round_start_heading))
        error = turned - plan.angle
        vertical = pitch - self.round_start_pitch
        radial = math.hypot(error, vertical)
        net_counts = plan.direction * self.total_dx
        counts360 = net_counts * 360.0 / plan.angle if net_counts > 0.0 else 0.0
        ratio = turned / plan.angle
        valid = turned >= plan.angle * MIN_TURN_FRAC and net_counts > 0.0
        duration = now - (self.move_start if self.move_start is not None
                          else self.round_start)
        result = RoundResult(
            index=self.round_index,
            direction=plan.direction,
            angle=plan.angle,
            counts=net_counts,
            turned=turned,
            error=error,
            vertical=vertical,
            radial=radial,
            ratio=ratio,
            counts360=counts360,
            inside=radial <= BALL_ANGLE_RADIUS,
            valid=valid,
            duration=duration,
            reason=reason,
            samples=self.samples,
        )
        self.results.append(result)
        self.last_result = result
        self.state = "feedback"
        if not valid:
            self.feedback_kind = "retry"
            self.feedback_until = now + RETRY_TIME
        elif self.round_index + 1 >= self.total_rounds:
            self.feedback_kind = "done"
            self.feedback_until = now + FEEDBACK_TIME
        else:
            self.feedback_kind = "next"
            self.feedback_until = now + FEEDBACK_TIME
        return "round_end"

    def _finish(self):
        self.state = "done"
        self.summary = summarize(self.results, self.sens, self.dpi,
                                 self.total_rounds)
        return self.summary
