"""
games
各游戏换算口径的静态注册表：每款游戏一个模块文件，模块里放一份 SPEC。

新增一款游戏：在 games/ 下加一个文件（照现有格式给出 SPEC），再在本文件的
import 与 MODULES 里各补一行。不遍历目录、不 importlib 动态导入——
Nuitka 靠静态导入才分析得到全部模块，动态加载打包后会缺文件。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from src.convert.games import (apex, arena, bf, cod, cs2, delta, pubg, r6,
                               tarkov, valorant)

# 顺序即界面下拉与列表的顺序：按英文名字母序（A→Z）——
# APEX、暗区突围 Arena Breakout、战地风云 Battlefield、使命召唤 Call of Duty、
# CS2、三角洲行动 Delta Force、逃离塔科夫 Escape from Tarkov、PUBG、
# 彩虹六号 Rainbow Six、VALORANT。新增分类请插到对应的字母位置。
MODULES = (apex, arena, bf, cod, cs2, delta, tarkov, pubg, r6, valorant)
GAMES = tuple(module.SPEC for module in MODULES)

# 未知 / 已废弃的分类回落到 CS2：它是最老的存档口径，也是绝大多数人的默认
DEFAULT_GAME = "cs2"


def by_key(key):
    """按键取口径；未知键回落到默认分类，调用方不用再判空。"""
    for game in GAMES:
        if game.key == key:
            return game
    for game in GAMES:
        if game.key == DEFAULT_GAME:
            return game
    return GAMES[0]
