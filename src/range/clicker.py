"""
clicker
靶场「点小球」模式的状态机（纯 Python，不依赖 Panda3D）：
用当前灵敏度试打一轮随机出现的小球，记录命中率、消耗子弹、节奏与
轨迹效率，并按公开权重折算成"灵敏度表现适配百分比"。

口径：
- 命中小球 = 射击瞬间准星与球心的角距离不超过 BALL_ANGLE_RADIUS；
- 命中率 = 击破球数 / 开枪次数；首发命中率 = 只用一发击破的球数 / 总球数；
- 节奏 = Fitts 定律给出的参考用时 / 实际用时（封顶 100%）；
- 轨迹效率 = 各球初始角距离之和 / 实际鼠标移动折算的角距离之和（封顶 100%）；
- 适配百分比 = 35% 命中率 + 20% 首发命中 + 25% 节奏 + 20% 轨迹效率。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import random
from dataclasses import dataclass, field

# CS 系口径：θ(度) = counts × sens × m_yaw
M_YAW = 0.022
# 命中判定：准星与球心的角距离（度）不超过此值；球的视觉大小也按它换算
BALL_ANGLE_RADIUS = 1.15

# 首页可选的三档小球数量
CLICK_TIERS = (15, 35, 50)
DEFAULT_CLICK_COUNT = 35

# 小球出现范围（度）：保证落在默认视野内；右侧收窄，避开右下方第一人称手枪模型
YAW_LEFT_SPAN = 20.0
YAW_RIGHT_SPAN = 7.0
PITCH_SPAN = 9.0
# 相邻两颗球的最小角距离，避免连续落在同一处
MIN_SEPARATION = 7.0
# 新球与当前准星的最小角距离，保证必须移动鼠标才能命中
MIN_START_OFFSET = 4.0

# Fitts 定律参考用时：MT = a + b * log2(D / W + 1)，W 取球直径
FITTS_A = 0.22
FITTS_B = 0.18
TARGET_WIDTH = 2.0 * BALL_ANGLE_RADIUS
# 适配百分比的四项权重（合计 1.0）
FIT_WEIGHTS = {
    "accuracy": 0.35,
    "one_tap": 0.20,
    "pace": 0.25,
    "directness": 0.20,
}
# 适配等级阈值
VERDICT_EXCELLENT = 85.0
VERDICT_GOOD = 70.0
VERDICT_FAIR = 55.0
# 反应分：平均反应（球出现到第一次移动鼠标）不慢于 REACTION_FAST 记满分，
# 慢于 REACTION_SLOW 记零分，中间线性过渡
REACTION_FAST = 0.18
REACTION_SLOW = 0.55


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _angle_between(yaw_a, pitch_a, yaw_b, pitch_b):
    """两个视线方向（偏航向右为正、俯仰向上为正，单位度）的夹角。"""
    dyaw = (yaw_a - yaw_b) * math.cos(math.radians((pitch_a + pitch_b) * 0.5))
    dpitch = pitch_a - pitch_b
    return math.hypot(dyaw, dpitch)


def fitts_time(angle_deg):
    """Fitts 定律估算的、从初始角距离移动到球心所需的时间（秒）。"""
    ratio = max(float(angle_deg), 0.01) / TARGET_WIDTH
    return FITTS_A + FITTS_B * math.log2(ratio + 1.0)


def fit_verdict(fit_pct):
    if fit_pct >= VERDICT_EXCELLENT:
        return "excellent"
    if fit_pct >= VERDICT_GOOD:
        return "good"
    if fit_pct >= VERDICT_FAIR:
        return "fair"
    return "low"


@dataclass(frozen=True)
class ClickBall:
    """当前要击破的小球：index 从 0 起，yaw 向右为正、pitch 向上为正（度）。"""
    index: int
    yaw: float
    pitch: float


@dataclass
class ClickBallRecord:
    """单颗球的击破记录。"""
    index: int
    yaw: float
    pitch: float
    start_angle: float
    shots: int
    duration: float
    reaction: object
    path_angle: float
    directness: float
    predicted: float

    def as_dict(self):
        return {
            "index": self.index,
            "yaw": round(self.yaw, 2),
            "pitch": round(self.pitch, 2),
            "start_angle": round(self.start_angle, 3),
            "shots": self.shots,
            "duration": round(self.duration, 3),
            "reaction": None if self.reaction is None else round(self.reaction, 3),
            "path_angle": round(self.path_angle, 3),
            "directness": round(self.directness, 4),
            "predicted": round(self.predicted, 3),
        }


def reaction_score(avg_reaction):
    """平均反应（秒）折算 0..1 的反应分；没有样本记 0。"""
    if avg_reaction is None:
        return 0.0
    span = REACTION_SLOW - REACTION_FAST
    return _clamp((REACTION_SLOW - float(avg_reaction)) / span)


@dataclass
class ClickSummary:
    sens: float
    balls: int
    shots: int
    hits: int
    misses: int
    accuracy: float
    one_tap_rate: float
    bullets_per_ball: float
    duration: float
    avg_time: float
    avg_reaction: object
    directness: float
    pace_ratio: float
    accuracy_score: float
    one_tap_score: float
    pace_score: float
    directness_score: float
    fit_pct: float
    verdict: str
    reaction_score: float = 0.0
    records: list = field(default_factory=list)
    game: str = ""

    def as_dict(self):
        return {
            "sens": round(self.sens, 4),
            "game": self.game,
            "balls": self.balls,
            "shots": self.shots,
            "hits": self.hits,
            "misses": self.misses,
            "accuracy": round(self.accuracy, 4),
            "one_tap_rate": round(self.one_tap_rate, 4),
            "bullets_per_ball": round(self.bullets_per_ball, 3),
            "duration": round(self.duration, 3),
            "avg_time": round(self.avg_time, 3),
            "avg_reaction": (None if self.avg_reaction is None
                             else round(self.avg_reaction, 3)),
            "directness": round(self.directness, 4),
            "pace_ratio": round(self.pace_ratio, 4),
            "scores": {
                "accuracy": round(self.accuracy_score, 4),
                "one_tap": round(self.one_tap_score, 4),
                "pace": round(self.pace_score, 4),
                "directness": round(self.directness_score, 4),
            },
            "fit_pct": round(self.fit_pct, 1),
            "verdict": self.verdict,
            "reaction_score": round(self.reaction_score, 4),
        }


def summarize_click(records, shots, total, start_time, end_time, sens, game=""):
    """按全部击破记录结算表现；缺样本时给出空结果，不抛异常。"""
    records = list(records or [])
    balls = len(records)
    shots = max(int(shots), balls)
    duration = max(0.0, float(end_time) - float(start_time))
    if balls <= 0:
        return ClickSummary(
            sens=float(sens), balls=0, shots=shots, hits=0, misses=shots,
            accuracy=0.0, one_tap_rate=0.0, bullets_per_ball=0.0,
            duration=duration, avg_time=0.0, avg_reaction=None,
            directness=0.0, pace_ratio=0.0, accuracy_score=0.0,
            one_tap_score=0.0, pace_score=0.0, directness_score=0.0,
            fit_pct=0.0, verdict="low", records=[], game=game)

    hits = balls
    misses = max(0, shots - hits)
    accuracy = hits / float(shots) if shots > 0 else 0.0
    one_taps = sum(1 for r in records if r.shots == 1)
    one_tap_rate = one_taps / float(balls)
    total_start = sum(r.start_angle for r in records)
    total_path = sum(r.path_angle for r in records)
    directness = _clamp(total_start / total_path if total_path > 0.0 else 0.0)
    predicted = sum(r.predicted for r in records)
    pace_ratio = predicted / duration if duration > 0.0 else 0.0

    accuracy_score = _clamp(accuracy)
    one_tap_score = _clamp(one_tap_rate)
    pace_score = _clamp(pace_ratio)
    directness_score = directness
    fit_pct = 100.0 * (
        FIT_WEIGHTS["accuracy"] * accuracy_score
        + FIT_WEIGHTS["one_tap"] * one_tap_score
        + FIT_WEIGHTS["pace"] * pace_score
        + FIT_WEIGHTS["directness"] * directness_score
    )
    reactions = [r.reaction for r in records if r.reaction is not None]
    avg_reaction = sum(reactions) / len(reactions) if reactions else None

    return ClickSummary(
        sens=float(sens),
        balls=balls,
        shots=shots,
        hits=hits,
        misses=misses,
        accuracy=accuracy,
        one_tap_rate=one_tap_rate,
        bullets_per_ball=shots / float(balls),
        duration=duration,
        avg_time=duration / float(balls),
        avg_reaction=avg_reaction,
        directness=directness,
        pace_ratio=pace_ratio,
        accuracy_score=accuracy_score,
        one_tap_score=one_tap_score,
        pace_score=pace_score,
        directness_score=directness_score,
        fit_pct=fit_pct,
        verdict=fit_verdict(fit_pct),
        reaction_score=reaction_score(avg_reaction),
        records=records,
        game=game,
    )


class ClickSession:
    """一次点小球检验：每帧喂鼠标增量，左键调用 shoot 结算命中或脱靶。"""

    def __init__(self, count=DEFAULT_CLICK_COUNT, sens=2.0, rng=None,
                 yaw=M_YAW, game=""):
        if sens is None or not math.isfinite(sens) or sens <= 0:
            raise ValueError("sens must be a positive number")
        self.total = max(1, int(count))
        self.sens = float(sens)
        self.yaw = float(yaw) if yaw and yaw > 0 else M_YAW
        self.game = str(game or "")
        self._rng = rng if rng is not None else random.Random()
        self.state = "idle"
        self.ball = None
        self.records = []
        self.shots = 0
        self.hits = 0
        self.misses = 0
        self.last_error = None
        self.start_time = 0.0
        self.end_time = None
        self.summary = None
        self._prev = None
        self._ball_spawn = 0.0
        self._ball_start_angle = 0.0
        self._ball_path = 0.0
        self._ball_shots = 0
        self._ball_first_move = None

    @property
    def running(self):
        return self.state == "running"

    def start(self, now, heading=0.0, pitch=0.0):
        self.state = "running"
        self.ball = None
        self.records = []
        self.shots = 0
        self.hits = 0
        self.misses = 0
        self.last_error = None
        self.start_time = float(now)
        self.end_time = None
        self.summary = None
        self._prev = None
        self.ball = self._spawn(now, heading, pitch)
        return self.ball

    def _spawn(self, now, heading, pitch):
        """在当前准星外随机挑一个位置放球；尽量避开上一颗球的位置。"""
        yaw = 0.0
        tilt = 0.0
        dist = 0.0
        for _ in range(64):
            yaw = self._rng.uniform(-YAW_LEFT_SPAN, YAW_RIGHT_SPAN)
            tilt = self._rng.uniform(-PITCH_SPAN, PITCH_SPAN)
            if self._prev is not None:
                gap = _angle_between(yaw, tilt, self._prev[0], self._prev[1])
                if gap < MIN_SEPARATION:
                    continue
            # 准星在球坐标系里的朝向：向右偏航 = -heading，俯仰 = pitch
            dist = _angle_between(-heading, pitch, yaw, tilt)
            if dist < MIN_START_OFFSET:
                continue
            break
        self._ball_spawn = float(now)
        self._ball_start_angle = dist
        self._ball_path = 0.0
        self._ball_shots = 0
        self._ball_first_move = None
        return ClickBall(index=len(self.records), yaw=yaw, pitch=tilt)

    def tick(self, now, heading, pitch, dx=0.0, dy=0.0):
        """推进一帧：累计当前这颗球的鼠标轨迹；视角计算由调用方完成。"""
        if self.state != "running":
            return
        motion = math.hypot(float(dx), float(dy))
        if motion > 0.0:
            self._ball_path += motion
            if self._ball_first_move is None:
                self._ball_first_move = float(now)

    def aim_error(self, heading, pitch):
        """准星到当前球心的角距离（度）；不在进行中返回 None。"""
        if self.state != "running" or self.ball is None:
            return None
        return _angle_between(-heading, pitch, self.ball.yaw, self.ball.pitch)

    def _finish_ball(self, now):
        duration = max(0.0, float(now) - self._ball_spawn)
        path_angle = self._ball_path * self.sens * self.yaw
        directness = _clamp(self._ball_start_angle / path_angle
                            if path_angle > 0.0 else 0.0)
        reaction = (None if self._ball_first_move is None
                    else max(0.0, self._ball_first_move - self._ball_spawn))
        return ClickBallRecord(
            index=self.ball.index,
            yaw=self.ball.yaw,
            pitch=self.ball.pitch,
            start_angle=self._ball_start_angle,
            shots=self._ball_shots,
            duration=duration,
            reaction=reaction,
            path_angle=path_angle,
            directness=directness,
            predicted=fitts_time(self._ball_start_angle),
        )

    def shoot(self, now, heading, pitch):
        """开一枪。返回 'miss' / 'hit' / 'done'；未在进行中返回 None。"""
        if self.state != "running" or self.ball is None:
            return None
        current = self.ball
        error = self.aim_error(heading, pitch)
        self.shots += 1
        self._ball_shots += 1
        self.last_error = error
        if error > BALL_ANGLE_RADIUS:
            self.misses += 1
            return "miss"

        record = self._finish_ball(now)
        self.records.append(record)
        self.hits += 1
        if len(self.records) >= self.total:
            self.state = "done"
            self.end_time = float(now)
            self.ball = None
            self.summary = summarize_click(
                self.records, self.shots, self.total,
                self.start_time, self.end_time, self.sens, game=self.game)
            return "done"

        self._prev = (current.yaw, current.pitch)
        self.ball = self._spawn(now, heading, pitch)
        return "hit"
