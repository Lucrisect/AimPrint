"""
core
换算核心：counts/360 是通用基准，各游戏按自己的 yaw 互转灵敏度；
填了 DPI 才派生 cm/360（counts / DPI × 2.54）。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
from dataclasses import dataclass

from src.convert.games import GAMES, by_key

CM_PER_INCH = 2.54


@dataclass(frozen=True)
class Conversion:
    """一次换算的结果：通用基准 counts/360、可选的 cm/360 与各游戏灵敏度。"""

    counts360: float
    cm360: object        # 没填 DPI 时为 None
    values: dict         # game.key -> 该游戏灵敏度，按 GAMES 顺序


def _positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError("conversion input must be a positive finite number")
    return number


def cm360_for_counts(counts, dpi=None):
    """cm/360：没填 DPI 返回 None；填了才按 counts / DPI × 2.54 派生。"""
    counts = _positive(counts)
    if dpi is None:
        return None
    return counts / _positive(dpi) * CM_PER_INCH


def _result(counts, dpi):
    values = {game.key: game.sens_for_counts(counts) for game in GAMES}
    return Conversion(counts360=counts, cm360=cm360_for_counts(counts, dpi),
                      values=values)


def convert_counts(counts, dpi=None):
    """counts/360 → 各游戏灵敏度（顺带带上 cm/360）。"""
    return _result(_positive(counts), dpi)


def convert_sens(game, sens, dpi=None):
    """某游戏的灵敏度 → counts/360 与各游戏灵敏度；game 可传口径或 key。"""
    spec = by_key(game) if isinstance(game, str) else game
    return _result(spec.counts_per_360(_positive(sens)), dpi)
