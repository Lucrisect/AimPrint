"""
cs2
CS2 换算模块：Source 引擎口径 θ = counts × sens × 0.022（m_yaw 0.022），
也是未知 / 已废弃分类的回落口径。
"""

from src.convert.spec import GameSpec

SPEC = GameSpec(
    key="cs2",
    name="CS2",
    yaw=0.022,
    default=2.50,
    low=0.30,
    high=5.00,
    note="m_yaw 0.022",
)
