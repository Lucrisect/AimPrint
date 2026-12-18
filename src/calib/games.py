"""
games
按游戏分口径的标定档案：同一套回合流程，各游戏「灵敏度 → 角度」的换算不是一回事。

CS 系与 Apex 走 Source 口径（θ = counts × sens × 0.022），Valorant 的 sens 比 CS
小 3.18 倍（θ = counts × sens × 0.07）。三角洲行动、PUBG、暗区突围是 0~100 的滑杆，
每个刻度只有千分之零点几度：三者的系数按各自「滑杆中位（50）≈ 36~40cm/360
（800 DPI）」折算，落在一个量级上。分类就是按这些口径分的：选中哪个游戏，起点
灵敏度、取值区间与 counts/360 都按它的公式算。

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


# 列表按英文名的字母序排列（A→Z）：APEX、暗区突围 Arena Breakout、战地风云 Battlefield、
# 使命召唤 Call of Duty、CS2、三角洲行动 Delta Force、逃离塔科夫 Escape from Tarkov、
# PUBG、彩虹六号 Rainbow Six、VALORANT。新增分类请插到对应的字母位置。
#
# 三个数值都按各游戏自己的设定取：
#   default —— 游戏出厂默认灵敏度（装好游戏、不动设置时滑杆停在哪）
#   low/high —— 游戏内滑杆的实际边界，不是拍脑袋的「合理区间」
#   yaw —— 该游戏的换算口径：CS2/Apex 是 m_yaw 0.022；Valorant 是 0.070（比 CS 快 3.18 倍）；
#          其余 0~100 滑杆按各游戏「默认值对应的 cm/360」反解出每刻度多少度
GAMES = (
    GameProfile("apex", "APEX", 0.022, 3.00, 1.00, 8.00, "0.022°/计数（腰射）"),
    GameProfile("arena", "暗区突围", 0.00057, 50.0, 1.0, 100.0, "滑杆 1–100"),
    GameProfile("bf", "战地风云", 0.00136, 28.0, 1.0, 100.0, "滑杆 1–100"),
    GameProfile("cod", "使命召唤", 0.0059, 6.5, 1.0, 20.0, "滑杆 1–20"),
    GameProfile("cs2", "CS2", 0.022, 2.50, 0.30, 5.00, "m_yaw 0.022"),
    GameProfile("delta", "三角洲行动", 0.00063, 50.0, 1.0, 100.0, "滑杆 1–100"),
    GameProfile("tarkov", "逃离塔科夫", 0.045, 0.50, 0.10, 1.00, "滑杆 0.1–1.0"),
    GameProfile("pubg", "PUBG", 0.00057, 50.0, 1.0, 100.0, "滑杆 1–100"),
    GameProfile("r6", "彩虹六号", 0.00076, 50.0, 1.0, 100.0, "滑杆 1–100"),
    GameProfile("valorant", "VALORANT", 0.070, 0.50, 0.10, 1.50, "0.070°/计数"),
)

# 未知 / 已废弃的分类回落到 CS2：它是最老的存档口径，也是绝大多数人的默认
DEFAULT_GAME = "cs2"


def by_key(key):
    """按键取档案；未知键回落到默认分类，调用方不用再判空。"""
    for game in GAMES:
        if game.key == key:
            return game
    for game in GAMES:
        if game.key == DEFAULT_GAME:
            return game
    return GAMES[0]
