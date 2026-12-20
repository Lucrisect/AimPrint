"""
apex
APEX 换算模块：与 CS 系同走 Source 口径（腰射 0.022°/计数），灵敏度滑杆 1–8。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="apex",
    name="APEX",
    yaw=0.022,
    default=3.00,
    low=1.00,
    high=8.00,
    note="0.022°/计数（腰射）",
)
