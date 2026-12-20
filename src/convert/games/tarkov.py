"""
tarkov
逃离塔科夫（Escape from Tarkov）换算模块：滑杆 0.1–1.0，系数按「默认 0.5 ≈
30~50cm/360（800 DPI）」折算成 0.045°/计数。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="tarkov",
    name="逃离塔科夫",
    yaw=0.045,
    default=0.50,
    low=0.10,
    high=1.00,
    note="滑杆 0.1–1.0",
)
