"""
cod
使命召唤（Call of Duty）换算模块：滑杆 1–20，系数按「默认 6.5 ≈ 30~50cm/360
（800 DPI）」折算成 0.0059°/计数。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="cod",
    name="使命召唤",
    yaw=0.0059,
    default=6.5,
    low=1.0,
    high=20.0,
    note="滑杆 1–20",
)
