"""
session
标定引导的测量状态机（纯 Python，不依赖 Panda3D）：
12 轮分 4 组、每组 3 轮左右交替跟转。每组结束按组内中位数判断当前灵敏度
偏高 / 偏低 / 合适：偏高偏低就把灵敏度调到本组推算值，合适则保持，下一组
按新值继续验证；全部结束后以最后一组的结论为准给出最终建议值。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
from dataclasses import dataclass, field

# CS 系口径：θ(度) = counts × sens × m_yaw
M_YAW = 0.022

TOTAL_ROUNDS = 12
# 每组轮数：一组测出结论，下一组用调整后的值验证
BLOCK_SIZE = 3
DROP_ROUNDS = 2
# 目标只落在正面那面墙上：水平偏转角在 14°~58° 之间左右轮换（都在脸颊两侧的
# 正前方视野里），高度再上下错开，于是这一面上的左右、高低都被走到，但不用转身。
ROUND_ANGLES = (26.0, 38.0, 16.0,
                36.0, 30.0, 20.0,
                40.0, 24.0, 18.0,
                34.0, 28.0, 22.0)
# 每轮目标球的高度偏移（米，相对视线高度）：上上下下都摆，屏幕上大小也跟着距离差
ROUND_HEIGHTS = (-0.30, 0.55, -0.75,
                 0.20, 0.85, -0.45,
                 0.65, -0.15, 0.35,
                 -0.60, 0.95, 0.05)
# 每轮目标球的距离（米）：3.0~6.6 之间抖，屏幕上的大小差一半，远近都得瞄一次
ROUND_DISTANCES = (5.0, 3.4, 6.2,
                   4.2, 5.8, 3.0,
                   6.6, 4.6, 5.2,
                   3.8, 6.0, 4.8)

# 目标小球角半径（度）：5 米处准星落进这个圆内算命中
BALL_ANGLE_RADIUS = 1.15
# 球的标准摆位距离（米）。球按世界尺寸做，不放缩：摆远了屏幕上就小，
# 于是命中角半径要按距离换算（见 CalibrationSession.ball_angle_radius）
BALL_DIST = 5.0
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
# ±1.5% 以内保持原值：原值 2.00 时约一个刻度（0.01）的误差量级；
# 偏差更大就按本组 counts/360 推算值调整，避免"明明不准却判合适"
MATCH_TOL = 0.015
CI_LIMIT_PCT = 3.0

# 首页可选的三档判定预设：match_tol 是"合适"的容差带，ci_limit 是提示重测的离散上限
PRESETS = {
    "loose": {"match_tol": 0.025, "ci_limit": 5.0},
    "standard": {"match_tol": 0.015, "ci_limit": 3.0},
    "strict": {"match_tol": 0.008, "ci_limit": 2.0},
}
PRESET_ORDER = ("loose", "standard", "strict")
DEFAULT_PRESET = "standard"
# 推算出的灵敏度落在这个区间之外时截断，避免异常动作给出离谱的值
SENS_MIN = 0.05
SENS_MAX = 20.0


def _round_sens(value):
    """建议灵敏度的取值精度：不小于 1 保留两位小数，小于 1 保留三位。"""
    value = max(SENS_MIN, min(SENS_MAX, float(value)))
    return round(value, 2) if value >= 1.0 else round(value, 3)


def _verdict_for(ratio, tol=MATCH_TOL):
    """跟转比例的中位数落在容差带内算合适。"""
    if ratio > 1.0 + tol:
        return "high"
    if ratio < 1.0 - tol:
        return "low"
    return "match"


@dataclass(frozen=True)
class RoundPlan:
    """第 index 轮的目标：direction=+1 向右，-1 向左；angle 为水平偏转角（度），
    distance 为距离（米）、height 为相对视线的高度（米）——后两个只决定球摆在
    正面那面墙上的哪个位置，不参与比分计算。"""
    index: int
    direction: int
    angle: float
    distance: float = 5.0
    height: float = 0.0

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
    sens: float = 0.0
    block: int = 0
    samples: list = field(default_factory=list, repr=False)

    @property
    def suggestion(self):
        """按本轮结果推算的灵敏度：与本轮所用灵敏度无关，都是对目标值的估计。"""
        if not self.valid or self.turned <= 0.0 or self.sens <= 0.0:
            return None
        return self.sens * self.angle / self.turned

    def as_dict(self):
        return {
            "index": self.index,
            "block": self.block,
            "sens": round(self.sens, 4),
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
class BlockResult:
    """一组（默认 3 轮）的结论：本组使用的灵敏度、判定与下一组取值。"""
    index: int
    sens: float
    ratio_median: float
    counts360: float
    verdict: str
    suggested_sens: float
    next_sens: float
    adjusted: bool
    rounds: list = field(default_factory=list, repr=False)

    @property
    def deviation_pct(self):
        return abs(self.ratio_median - 1.0) * 100.0

    def as_dict(self):
        return {
            "index": self.index,
            "sens": round(self.sens, 4),
            "ratio_median": round(self.ratio_median, 4),
            "counts360": round(self.counts360, 2),
            "verdict": self.verdict,
            "suggested_sens": round(self.suggested_sens, 4),
            "next_sens": round(self.next_sens, 4),
            "adjusted": self.adjusted,
            "rounds": [r.index for r in self.rounds],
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
    verified: bool
    suggested_sens: float
    suggested_dpi: object
    cm360: object
    retest: bool
    rounds: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    preset: str = DEFAULT_PRESET
    game: str = ""

    def as_dict(self):
        return {
            "sens": self.sens,
            "dpi": self.dpi,
            "preset": self.preset,
            "game": self.game,
            "total_rounds": self.total_rounds,
            "valid_count": self.valid_count,
            "used_count": self.used_count,
            "counts360": round(self.counts360, 2),
            "ci_pct": round(self.ci_pct, 2),
            "ratio_median": round(self.ratio_median, 4),
            "verdict": self.verdict,
            "verified": self.verified,
            "suggested_sens": round(self.suggested_sens, 4),
            "suggested_dpi": self.suggested_dpi,
            "cm360": self.cm360,
            "retest": self.retest,
            "rounds": self.rounds,
            "blocks": [b.as_dict() if isinstance(b, BlockResult) else b
                       for b in self.blocks],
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


def summarize(results, sens, dpi, total_rounds=TOTAL_ROUNDS, blocks=None,
              match_tol=MATCH_TOL, ci_limit=CI_LIMIT_PCT,
              preset=DEFAULT_PRESET, yaw=M_YAW, game=""):
    """汇总全部轮次：最终建议值以最后一组的结论为准，离散度取后 10 次估算。"""
    blocks = list(blocks or [])
    valid = [r for r in results if r.valid and r.counts360 > 0.0]
    usable = valid[DROP_ROUNDS:] if len(valid) > DROP_ROUNDS else valid
    if not usable:
        usable = valid
    counts_values = [r.counts360 for r in usable]
    counts_median = _median(counts_values) if counts_values else 0.0
    if len(counts_values) > 1 and counts_median > 0.0:
        mad = _median([abs(v - counts_median) for v in counts_values])
        sigma = 1.4826 * mad
        ci_pct = 100.0 * 1.96 * sigma / (math.sqrt(len(counts_values)) * counts_median)
    else:
        ci_pct = 0.0

    last = blocks[-1] if blocks else None
    if last is not None:
        verdict = last.verdict
        ratio_median = last.ratio_median
        verified = verdict == "match"
        # 最后一组验证合适就采用该值；仍偏离就用最后一组的推算值修正
        suggested_sens = _round_sens(last.sens if verified else last.suggested_sens)
    elif usable and counts_median > 0.0:
        ratio_median = _median([r.ratio for r in usable])
        verdict = _verdict_for(ratio_median, match_tol)
        verified = False
        suggested_sens = _round_sens(360.0 / (counts_median * yaw))
    else:
        ratio_median = 0.0
        verdict = "match"
        verified = False
        suggested_sens = float(sens)

    # counts/360 与建议灵敏度保持同一口径，主界面上的等价换算才对得上
    if counts_median > 0.0 or last is not None:
        counts360 = 360.0 / (suggested_sens * yaw)
    else:
        counts360 = 0.0

    suggested_dpi = None
    if dpi:
        suggested_dpi = round(dpi * suggested_sens / sens) if sens > 0 else None
    cm360 = None
    if dpi and counts360 > 0.0:
        cm360 = round(counts360 / dpi * 2.54, 2)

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
        verified=verified,
        suggested_sens=suggested_sens,
        suggested_dpi=suggested_dpi,
        cm360=cm360,
        retest=ci_pct > ci_limit,
        rounds=[r.as_dict() for r in results],
        blocks=blocks,
        preset=preset,
        game=game,
    )


class CalibrationSession:
    """一次完整标定的回合推进器；每帧调用 tick 传入视角与鼠标增量。"""

    def __init__(self, sens, dpi=None, total_rounds=TOTAL_ROUNDS,
                 angles=ROUND_ANGLES, block_size=BLOCK_SIZE,
                 preset=DEFAULT_PRESET, yaw=M_YAW, game=""):
        if sens is None or not math.isfinite(sens) or sens <= 0:
            raise ValueError("sens must be a positive number")
        # 分类口径：每 1 点 sens、每 1 个计数转多少度。CS/Apex 0.022、Valorant 0.07…
        self.yaw = float(yaw) if yaw and yaw > 0 else M_YAW
        # 分类键（游戏口径）：随汇总与记录一起保存
        self.game = str(game or "")
        self.start_sens = float(sens)
        self.sens = self.start_sens
        self.dpi = float(dpi) if dpi else None
        self.total_rounds = max(1, int(total_rounds))
        self.block_size = max(1, int(block_size))
        self.angles = tuple(angles) if angles else ROUND_ANGLES
        self.preset = DEFAULT_PRESET
        self.match_tol = MATCH_TOL
        self.ci_limit = CI_LIMIT_PCT
        self.set_preset(preset)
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
        self.blocks = []
        self.last_block = None
        self.next_sens = self.start_sens
        self.block_sens = self.start_sens
        self._block_rounds = []

    @property
    def accepts_input(self):
        return self.state in ("waiting", "tracking")

    @property
    def block_count(self):
        return int(math.ceil(self.total_rounds / float(self.block_size)))

    def set_preset(self, preset):
        """切换判定档位（宽松 / 标准 / 严格）；未知档位回退到标准。"""
        if preset not in PRESETS:
            preset = DEFAULT_PRESET
        spec = PRESETS[preset]
        self.preset = preset
        self.match_tol = float(spec["match_tol"])
        self.ci_limit = float(spec["ci_limit"])
        return self.preset

    @property
    def block_index(self):
        return self.round_index // self.block_size

    def is_block_end(self, index=None):
        """该轮（默认当前轮）是否为一组的最后一轮。"""
        index = self.round_index if index is None else index
        return (index + 1) % self.block_size == 0 or index + 1 >= self.total_rounds

    def plan_for(self, index):
        slot = index % len(self.angles)
        angle = self.angles[slot]
        direction = 1 if index % 2 == 0 else -1
        distance = ROUND_DISTANCES[index % len(ROUND_DISTANCES)]
        height = ROUND_HEIGHTS[index % len(ROUND_HEIGHTS)]
        return RoundPlan(index=index, direction=direction, angle=float(angle),
                         distance=float(distance), height=float(height))

    def start(self, now, heading=0.0, pitch=0.0):
        """开始标定，返回第一轮计划；heading/pitch 为本轮初始视角。"""
        self.sens = self.start_sens
        self.blocks = []
        self.last_block = None
        self.next_sens = self.start_sens
        self._block_rounds = []
        self.results = []
        self.last_result = None
        self.summary = None
        self.feedback_kind = None
        self.round_index = 0
        self._begin_round(now, heading, pitch)
        return self.plan

    def _begin_round(self, now, heading=0.0, pitch=0.0):
        self.plan = self.plan_for(self.round_index)
        if self.round_index % self.block_size == 0:
            # 新一组开始：锁定本组使用的灵敏度（可能刚被上一组调整过）
            self.block_sens = self.sens
            self._block_rounds = []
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
                if self.round_index % self.block_size == 0:
                    # 进入下一组：启用上一组给出的灵敏度
                    self.sens = self.next_sens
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

    @property
    def ball_angle_radius(self):
        """本轮目标球的角半径（度）。

        球的半径是世界尺寸、不随摆位距离放大，所以放在 3 米处看着大、6.6 米处看着小；
        命中圈按同样的几何换算，才不会出现「准星压在球边上却不算命中」。
        """
        distance = self.plan.distance if self.plan is not None else BALL_DIST
        world_radius = BALL_DIST * math.tan(math.radians(BALL_ANGLE_RADIUS))
        return math.degrees(math.atan(world_radius / max(0.5, distance)))

    def _end_round(self, now, heading, pitch, reason):
        plan = self.plan
        sens = self.block_sens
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
            inside=radial <= self.ball_angle_radius,
            valid=valid,
            duration=duration,
            reason=reason,
            sens=sens,
            block=self.round_index // self.block_size,
            samples=self.samples,
        )
        self.results.append(result)
        self.last_result = result
        self.state = "feedback"
        if valid:
            self._block_rounds.append(result)
            if self.is_block_end():
                self._complete_block()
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

    def _complete_block(self):
        """结算当前组：按组内中位数判定，并决定下一组使用的灵敏度。"""
        rounds = list(self._block_rounds)
        ratio_median = _median([r.ratio for r in rounds])
        counts360 = _median([r.counts360 for r in rounds])
        verdict = _verdict_for(ratio_median, self.match_tol)
        if counts360 > 0.0:
            suggested = _round_sens(360.0 / (counts360 * self.yaw))
        else:
            suggested = _round_sens(self.block_sens)
        if verdict == "match":
            next_sens = self.block_sens
            adjusted = False
        else:
            next_sens = suggested
            adjusted = abs(next_sens - self.block_sens) > 1e-9
        block = BlockResult(
            index=self.round_index // self.block_size,
            sens=self.block_sens,
            ratio_median=ratio_median,
            counts360=counts360,
            verdict=verdict,
            suggested_sens=suggested,
            next_sens=next_sens,
            adjusted=adjusted,
            rounds=rounds,
        )
        self.blocks.append(block)
        self.last_block = block
        self.next_sens = next_sens
        return block

    def _finish(self):
        self.state = "done"
        self.summary = summarize(self.results, self.start_sens, self.dpi,
                                 self.total_rounds, self.blocks,
                                 match_tol=self.match_tol,
                                 ci_limit=self.ci_limit,
                                 preset=self.preset, yaw=self.yaw,
                                 game=self.game)
        return self.summary
