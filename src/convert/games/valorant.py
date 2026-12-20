"""
valorant
VALORANT 换算模块：θ = counts × sens × 0.070，sens 比 CS 小约 3.18 倍，滑杆 0.1–1.5。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="valorant",
    name="VALORANT",
    yaw=0.070,
    default=0.50,
    low=0.10,
    high=1.50,
    note="0.070°/计数",
)
