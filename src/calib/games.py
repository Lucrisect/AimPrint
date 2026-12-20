"""
games
按游戏分口径的标定档案（保留原入口）：口径定义已迁到 src/convert/games/ 下
每款游戏一个模块（新增游戏只动那边）；这里把静态注册表原样导出，标定 / 靶场 /
主界面照旧用 GAMES、by_key 与 DEFAULT_GAME，GameProfile 是 GameSpec 的旧名。

CS 系与 Apex 走 Source 口径（θ = counts × sens × 0.022），Valorant 的 sens 比 CS
小 3.18 倍（θ = counts × sens × 0.07）。三角洲行动、PUBG、暗区突围是 0~100 的滑杆，
每个刻度只有千分之零点几度：三者的系数按各自「滑杆中位（50）≈ 36~40cm/360
（800 DPI）」折算，落在一个量级上。分类就是按这些口径分的：选中哪个游戏，起点
灵敏度、取值区间与 counts/360 都按它的公式算。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from src.convert.games import DEFAULT_GAME, GAMES, by_key
from src.convert.spec import GameSpec

# 旧类名保留，外部照旧 from src.calib.games import GameProfile
GameProfile = GameSpec

__all__ = ("GameProfile", "GAMES", "DEFAULT_GAME", "by_key")
