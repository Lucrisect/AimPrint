"""
bf
战地风云（Battlefield）换算模块：0~100 滑杆，系数按「默认 28 ≈ 30~50cm/360
（800 DPI）」折算成 0.00136°/计数。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="bf",
    name="战地风云",
    yaw=0.00136,
    default=28.0,
    low=1.0,
    high=100.0,
    note="滑杆 1–100",
)
