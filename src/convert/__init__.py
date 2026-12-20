"""
convert
游戏换算模块：counts/360 与各游戏灵敏度双向换算，填了 DPI 才附带 cm/360。
各游戏口径在 src/convert/games/ 下每款一个模块；换算入口与注册表在这里导出。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from src.convert.core import (CM_PER_INCH, Conversion, cm360_for_counts,
                              convert_counts, convert_sens)
from src.convert.games import DEFAULT_GAME, GAMES, by_key
from src.convert.spec import GameSpec

__all__ = ("CM_PER_INCH", "Conversion", "DEFAULT_GAME", "GAMES", "GameSpec",
           "by_key", "cm360_for_counts", "convert_counts", "convert_sens")
