"""
crosshair_nodes
准星节点组：把 core.crosshair 的样式与颜色落成 Panda3D 2D 节点。
靶场自由训练、点小球、跟枪与标定引导的 HUD 共用这一份绘制逻辑。

节点分三组：深色描边垫底的四段线与上色四段线、中心点、圆环（描边环 + 上色环）。
按样式只启用其中一组，其余隐藏；命中或高亮时按 pulse / hot 转为强调色。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from panda3d.core import (PNMImage, SamplerState, Texture,
                          TransparencyAttrib)

from src.core import crosshair

PX = 2.0 / 900.0            # 1 参考像素对应的 aspect2d 单位（与各 HUD 同一参考屏高）
INK = (0.010, 0.012, 0.016, 0.72)
HOT = (0.922, 0.659, 0.439, 1.0)   # 与 HUD 的 ACCENT 同色：命中 / 在靶时的高亮
RING_SS = 4                 # 圆环贴图每参考像素的超采样数
DISC_SS = 8                 # 圆点贴图每参考像素的超采样数
DISC_MIN_SIDE = 24          # 圆点贴图最小边长（像素），小圆点放大时边缘仍平滑
DISC_SOFT = 1.0             # 圆点边缘羽化带宽（参考像素）：小点也能在屏幕上读成圆形

_RING_CACHE = {}
_DISC_CACHE = {}


def _ring_texture(inner, thick):
    """白色抗锯齿圆环贴图与它的外半径（参考像素）；整张方块贴图对应 [-outer, +outer]。"""
    key = (round(inner, 2), round(thick, 2))
    cached = _RING_CACHE.get(key)
    if cached is not None:
        return cached
    outer = inner + thick
    side = max(8, int(math.ceil(outer * 2.0 * RING_SS)))
    pnm = PNMImage(side, side, 4)
    half = side * 0.5
    for y in range(side):
        for x in range(side):
            dist = math.hypot(x + 0.5 - half, y + 0.5 - half) / RING_SS
            outer_a = min(1.0, max(0.0, (outer - dist) * RING_SS + 0.5))
            inner_a = min(1.0, max(0.0, (inner - dist) * RING_SS + 0.5))
            alpha = outer_a - inner_a
            if alpha > 0.0:
                pnm.setXelA(x, y, 1.0, 1.0, 1.0, alpha)
    tex = Texture(f"crosshair-ring-{key[0]}-{key[1]}")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setMinfilter(SamplerState.FT_linear)
    result = (tex, outer)
    _RING_CACHE[key] = result
    return result


def _disc_texture(radius):
    """白色抗锯齿圆点贴图；整张方块贴图对应 [-radius, +radius]。"""
    key = (round(radius, 2),)
    cached = _DISC_CACHE.get(key)
    if cached is not None:
        return cached
    side = max(DISC_MIN_SIDE, int(math.ceil(radius * 2.0 * DISC_SS)))
    pnm = PNMImage(side, side, 4)
    half = side * 0.5
    scale = half / max(radius, 1e-6)   # 贴图像素 / 参考像素
    soft = min(DISC_SOFT, radius)
    inner = radius - soft
    for y in range(side):
        for x in range(side):
            dist = math.hypot(x + 0.5 - half, y + 0.5 - half) / scale
            if dist <= inner:
                alpha = 1.0
            elif dist >= radius:
                alpha = 0.0
            else:
                t = (radius - dist) / soft
                alpha = t * t * (3.0 - 2.0 * t)
            if alpha > 0.0:
                pnm.setXelA(x, y, 1.0, 1.0, 1.0, alpha)
    tex = Texture(f"crosshair-disc-{key[0]}")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setMinfilter(SamplerState.FT_linear)
    result = (tex, radius)
    _DISC_CACHE[key] = result
    return result


class Crosshair:
    """准星节点组。

    make_image(pos, scale, color, texture=None) 由各 HUD 传入自己的建图工具，
    沿用各自 HUD 的贴图、排序与归属列表。
    """

    def __init__(self, make_image, config=None):
        cfg = config or crosshair.load()
        self.style = cfg.style
        self._rgb = crosshair.color_rgb(cfg.color)
        self._visible = True
        self._hot = False
        self._pulse = 0.0
        self._active = set()

        self._outlines = [make_image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), INK)
                          for _ in range(4)]
        self._bars = [make_image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), self._rgba(0.0))
                      for _ in range(4)]
        dot_tex, _ = _disc_texture(crosshair.DOT_HALF)
        self._dot = make_image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0), self._rgba(0.0),
                               texture=dot_tex)
        # 圆点与圆环靠贴图 alpha 成形，节点颜色 alpha 为 1 时 HUD 的 _image 不会自动开透明混合
        self._dot.setTransparency(TransparencyAttrib.MAlpha)
        self._nodes = [*self._outlines, *self._bars, self._dot]

        self._ring_ink = None
        self._ring = None
        self._ring_ink_base = 0.0
        self._ring_base = 0.0
        if self.style == "ring":
            ink_tex, self._ring_ink_base = _ring_texture(
                crosshair.RING_RADIUS - crosshair.OUTLINE,
                crosshair.RING_THICK + 2.0 * crosshair.OUTLINE)
            ring_tex, self._ring_base = _ring_texture(
                crosshair.RING_RADIUS, crosshair.RING_THICK)
            self._ring_ink = make_image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                        INK, texture=ink_tex)
            self._ring = make_image((0.0, 0.0, 0.0), (1.0, 1.0, 1.0),
                                    self._rgba(0.0), texture=ring_tex)
            for ring_node in (self._ring_ink, self._ring):
                ring_node.setTransparency(TransparencyAttrib.MAlpha)
            self._nodes.extend((self._ring_ink, self._ring))

        self.refresh(0.0)

    def _rgba(self, pulse, hot=False):
        """当前应显示的颜色：常态为自定义色，命中 / 在靶时向强调色过渡。"""
        mix = max(float(pulse), 1.0 if hot else 0.0)
        mix = min(1.0, max(0.0, mix))
        return tuple(self._rgb[i] + (HOT[i] - self._rgb[i]) * mix for i in range(3)) + (1.0,)

    def refresh(self, pulse=0.0, hot=False):
        """按命中脉冲（0..1）与高亮状态重排各节点，并切换当前样式的可见节点。"""
        self._pulse = max(0.0, float(pulse))
        self._hot = bool(hot)
        color = self._rgba(self._pulse, self._hot)
        active = set()

        rects = crosshair.bar_rects(self.style, self._pulse)
        outline_pad = crosshair.OUTLINE
        for index in range(4):
            quad = self._bars[index]
            outline = self._outlines[index]
            if index < len(rects):
                cx, cz, w, h = rects[index]
                quad.setPos(cx * PX, 0.0, cz * PX)
                quad.setScale(w * 0.5 * PX, 1.0, h * 0.5 * PX)
                quad.setColor(*color)
                outline.setPos(cx * PX, 0.0, cz * PX)
                outline.setScale((w + 2.0 * outline_pad) * 0.5 * PX, 1.0,
                                 (h + 2.0 * outline_pad) * 0.5 * PX)
                active.add(quad)
                active.add(outline)

        half = crosshair.dot_half(self.style, self._pulse)
        if half > 0.0:
            self._dot.setPos(0.0, 0.0, 0.0)
            self._dot.setScale(half * PX, 1.0, half * PX)
            self._dot.setColor(*color)
            active.add(self._dot)

        outer = crosshair.ring_outer(self.style, self._pulse)
        if outer > 0.0 and self._ring is not None:
            # 圆环贴图按基准半径生成，命中时整环等比放大（厚度随比例微增）
            grow = outer / (crosshair.RING_RADIUS + crosshair.RING_THICK)
            self._ring.setColor(*color)
            self._ring.setScale(self._ring_base * grow * PX, 1.0,
                                self._ring_base * grow * PX)
            self._ring_ink.setScale(self._ring_ink_base * grow * PX, 1.0,
                                    self._ring_ink_base * grow * PX)
            active.add(self._ring)
            active.add(self._ring_ink)

        self._active = active
        self._apply_visibility()

    def set_visible(self, visible):
        """打开菜单时隐藏准星，回到 3D 时恢复。"""
        self._visible = bool(visible)
        self._apply_visibility()

    def _apply_visibility(self):
        for node in self._nodes:
            if self._visible and node in self._active:
                node.show()
            else:
                node.hide()
