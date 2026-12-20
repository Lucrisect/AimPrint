"""
spec
单款游戏的换算口径：yaw 决定 counts 与灵敏度怎么互转，
default / low / high / note 供标定起点与界面提示使用。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class GameSpec:
    """一款游戏的灵敏度口径。

    yaw：每 1 点 sens、每 1 个鼠标计数转过的角度（度）；
    default：游戏出厂默认灵敏度；low / high：游戏内滑杆的实际边界；
    note：口径备注（画在界面上的那一行）。
    """

    key: str
    name: str
    yaw: float
    default: float
    low: float
    high: float
    note: str = ""

    def counts_per_360(self, sens):
        """转满一圈需要多少个鼠标计数。"""
        return 360.0 / max(1e-6, float(sens) * self.yaw)

    def sens_for_counts(self, counts):
        """反解：给定 counts/360，这个游戏里对应的灵敏度。"""
        return 360.0 / max(1e-6, float(counts) * self.yaw)
