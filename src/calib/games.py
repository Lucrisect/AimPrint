"""
games
按游戏分口径的标定档案：同一套回合流程，各游戏「灵敏度 → 角度」的换算不是一回事。

CS 系与 Apex 走 Source 口径（θ = counts × sens × 0.022），Valorant 的 sens 比 CS
小 3.18 倍（θ = counts × sens × 0.07），守望先锋以 0.0066 度/计数计。分类就是按
这些口径分的：选中哪个游戏，起点灵敏度、取值区间与 counts/360 都按它的公式算。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class GameProfile:
    """一个游戏的口径：品牌名不翻译，换算系数与取值范围按各自游戏取。"""

    key: str
    name: str
    yaw: float        # 每 1 点 sens、每 1 个鼠标计数转过的角度（度）
    default: float    # 默认起点灵敏度
    low: float        # 该游戏灵敏度下限
    high: float       # 该游戏灵敏度上限
    note: str = ""    # 口径备注（画在卡片里的那一行）

    def counts_per_360(self, sens):
        """转满一圈需要多少个鼠标计数。"""
        return 360.0 / max(1e-6, float(sens) * self.yaw)

    def sens_for_counts(self, counts):
        """反解：给定 counts/360，这个游戏里对应的灵敏度。"""
        return 360.0 / max(1e-6, float(counts) * self.yaw)


GAMES = (
    GameProfile("cs2", "CS2", 0.022, 1.73, 0.30, 5.00, "m_yaw 0.022"),
    GameProfile("valorant", "VALORANT", 0.070, 0.54, 0.10, 1.50, "0.070°/计数"),
    GameProfile("apex", "APEX", 0.022, 3.00, 0.50, 8.00, "0.022°/计数（腰射）"),
    GameProfile("overwatch", "OVERWATCH 2", 0.0066, 5.00, 0.50, 30.00, "0.0066°/计数"),
)

DEFAULT_GAME = GAMES[0].key


def by_key(key):
    """按键取档案；未知键回落到第一个，调用方不用再判空。"""
    for game in GAMES:
        if game.key == key:
            return game
    return GAMES[0]
