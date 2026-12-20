"""
r6
彩虹六号（Rainbow Six）换算模块：0~100 滑杆，系数按「中位 50 ≈ 36~40cm/360
（800 DPI）」折算成 0.00076°/计数。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="r6",
    name="彩虹六号",
    yaw=0.00076,
    default=50.0,
    low=1.0,
    high=100.0,
    note="滑杆 1–100",
)
