"""
mesh
训练场用的几何与贴图工具：全部走顶点色（不启用灯光），色彩和明暗在场景里直接指定。
颜色用 0..1 的 RGB 三元组，十六进制颜色先经 rgb() 转换。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from panda3d.core import (Geom, GeomNode, GeomTriangles, GeomVertexData,
                          GeomVertexFormat, GeomVertexWriter, PNMImage,
                          SamplerState, Texture)

_VERTEX_FORMAT = GeomVertexFormat.getV3c4t2()


def rgb(hex_color):
    """'#rrggbb' -> (r, g, b)，各分量 0..1。"""
    value = hex_color.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def scaled(color, k):
    """整体缩放亮度，结果夹在 0..1。"""
    return tuple(min(1.0, max(0.0, c * k)) for c in color)


def _quad(parent, name, points, color, uvs=None):
    """points 依次为左下、右下、右上、左上；color 为 (r,g,b) 或 (r,g,b,a)。"""
    rgba = tuple(color) + (1.0,) if len(color) == 3 else tuple(color)
    vdata = GeomVertexData(name, _VERTEX_FORMAT, Geom.UHStatic)
    vdata.setNumRows(4)
    vertex = GeomVertexWriter(vdata, "vertex")
    color_writer = GeomVertexWriter(vdata, "color")
    uv_writer = GeomVertexWriter(vdata, "texcoord")
    for index, point in enumerate(points):
        vertex.addData3f(point[0], point[1], point[2])
        color_writer.addData4f(*rgba)
        uv = uvs[index] if uvs else (0.0, 0.0)
        uv_writer.addData2f(uv[0], uv[1])
    triangles = GeomTriangles(Geom.UHStatic)
    triangles.addVertices(0, 1, 2)
    triangles.addVertices(0, 2, 3)
    geom = Geom(vdata)
    geom.addPrimitive(triangles)
    node = GeomNode(name)
    node.addGeom(geom)
    result = parent.attachNewNode(node)
    result.setTwoSided(True)
    return result


def floor_rect(parent, name, x0, x1, y0, y1, z, color):
    """水平面（地面、顶棚、地面标线）。"""
    return _quad(parent, name, [(x0, y0, z), (x1, y0, z),
                                (x1, y1, z), (x0, y1, z)], color)


def wall_x(parent, name, x, y0, y1, z0, z1, color):
    """沿 Y/Z 展开的竖直面（侧墙、墙上的线）。"""
    return _quad(parent, name, [(x, y0, z0), (x, y1, z0),
                                (x, y1, z1), (x, y0, z1)], color)


def wall_y(parent, name, y, x0, x1, z0, z1, color):
    """沿 X/Z 展开的竖直面（正对镜头的背墙、靶面框等）。"""
    return _quad(parent, name, [(x0, y, z0), (x1, y, z0),
                                (x1, y, z1), (x0, y, z1)], color)


def board(parent, name, x0, x1, y, z0, z1, texture, tint=(1.0, 1.0, 1.0)):
    """带贴图的竖直靶面，正对 -Y（玩家方向）。"""
    result = _quad(parent, name, [(x0, y, z0), (x1, y, z0),
                                  (x1, y, z1), (x0, y, z1)],
                   tint, uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
    result.setTexture(texture)
    return result


def box(parent, name, x0, x1, y0, y1, z0, z1, color, shade=True):
    """实心长方体：六个面按朝向给不同亮度，平面白模也能看出体积。"""
    pivot = parent.attachNewNode(name)
    if not shade:
        faces = [
            ("top", [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
            ("front", [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]),
            ("back", [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)]),
            ("left", [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]),
            ("right", [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
            ("bottom", [(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)]),
        ]
        for face, points in faces:
            _quad(pivot, f"{name}-{face}", points, color)
        return pivot

    faces = [
        ("top", [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], 1.06),
        ("front", [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], 0.94),
        ("back", [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], 0.62),
        ("left", [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], 0.78),
        ("right", [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], 0.86),
        ("bottom", [(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], 0.45),
    ]
    for face, points, k in faces:
        _quad(pivot, f"{name}-{face}", points, scaled(color, k))
    return pivot


def text(parent, name, content, font, pos, scale, color, align="center"):
    """三维空间里的文字：竖立正对 -Y，像墙上的标牌。"""
    from panda3d.core import TextNode

    node = TextNode(name)
    node.setText(content)
    node.setFont(font)
    node.setAlign(TextNode.ACenter if align == "center" else TextNode.ALeft)
    node.setTextColor(color[0], color[1], color[2], 1.0)
    result = parent.attachNewNode(node)
    result.setPos(pos[0], pos[1], pos[2])
    # 文字默认躺在 XY 平面朝 +Z，绕 X 轴转 90° 后立起来朝 -Y
    result.setP(90)
    result.setScale(scale)
    return result


def _smooth(edge0, edge1, value):
    if edge0 == edge1:
        return 1.0 if value >= edge1 else 0.0
    t = max(0.0, min(1.0, (value - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def make_target_texture(hit=False):
    """靶纸贴图：浅色纸面 + 深色环线 + 中心橙点；hit=True 为命中瞬间的高亮版。"""
    width, height = 256, 320
    if hit:
        paper = (252, 232, 198)
        ring = (92, 44, 24)
        disc = (255, 178, 100)
        core = (150, 64, 30)
    else:
        paper = (204, 200, 188)
        ring = (24, 26, 30)
        disc = (20, 22, 26)
        core = (214, 122, 60)

    image = PNMImage(width, height)
    for py in range(height):
        ny = (py + 0.5) / height * 2.0 - 1.0
        for px in range(width):
            nx = (px + 0.5) / width * 2.0 - 1.0
            r = math.sqrt(nx * nx + ny * ny)
            cr, cg, cb = paper
            # 同心环线
            for radius in (0.82, 0.58, 0.34):
                w = _smooth(radius - 0.028, radius - 0.014, r) * \
                    (1.0 - _smooth(radius + 0.014, radius + 0.028, r))
                if w > 0.0:
                    cr += (ring[0] - cr) * w
                    cg += (ring[1] - cg) * w
                    cb += (ring[2] - cb) * w
            # 深色靶心
            w = 1.0 - _smooth(0.21, 0.225, r)
            if w > 0.0:
                cr += (disc[0] - cr) * w
                cg += (disc[1] - cg) * w
                cb += (disc[2] - cb) * w
            # 橙色内芯
            w = 1.0 - _smooth(0.105, 0.12, r)
            if w > 0.0:
                cr += (core[0] - cr) * w
                cg += (core[1] - cg) * w
                cb += (core[2] - cb) * w
            image.setXelVal(px, py, int(cr), int(cg), int(cb))

    texture = Texture("target-hit" if hit else "target")
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    texture.setAnisotropicDegree(4)
    texture.setWrapU(SamplerState.WM_clamp)
    texture.setWrapV(SamplerState.WM_clamp)
    return texture


def make_flash_texture():
    """枪口焰贴图：中心偏白、外圈暖橙的圆形光晕，带 alpha。"""
    size = 64
    image = PNMImage(size, size, 4)
    for y in range(size):
        ny = (y + 0.5) / size * 2.0 - 1.0
        for x in range(size):
            nx = (x + 0.5) / size * 2.0 - 1.0
            r = math.sqrt(nx * nx + ny * ny)
            t = max(0.0, 1.0 - r)
            glow = t ** 2.4
            # 十字星芒，让中心更亮一些
            streak = max(0.0, 1.0 - abs(nx) * 5.0) * max(0.0, 1.0 - abs(ny) * 1.2) + \
                max(0.0, 1.0 - abs(ny) * 5.0) * max(0.0, 1.0 - abs(nx) * 1.2)
            a = min(1.0, glow + 0.35 * streak * t)
            image.setXelA(x, y, 1.0, 0.66 + 0.32 * glow, 0.30 + 0.55 * glow, a)

    texture = Texture("muzzle-flash")
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear)
    texture.setWrapU(SamplerState.WM_clamp)
    texture.setWrapV(SamplerState.WM_clamp)
    return texture


def make_ball_texture(name="click-ball", size=192):
    """点小球的目标球贴图：左上受光的暖白球面，带透明软边。"""
    image = PNMImage(size, size, 4)
    center = (size - 1) * 0.5
    lx, ly, lz = -0.45, 0.55, 0.70
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / ln, ly / ln, lz / ln
    for py in range(size):
        ny = (center - py) / center
        for px in range(size):
            nx = (px - center) / center
            r2 = nx * nx + ny * ny
            if r2 >= 1.0:
                image.setXelA(px, py, 0.0, 0.0, 0.0, 0.0)
                continue
            nz = math.sqrt(1.0 - r2)
            diff = max(0.0, nx * lx + ny * ly + nz * lz)
            rim = (1.0 - nz) ** 2.2
            shade = 0.26 + 0.82 * diff
            # 亮部偏暖白，暗部带一点冷灰，边缘收紧
            red = min(1.0, 0.98 * shade + 0.10 * rim)
            green = min(1.0, 0.94 * shade + 0.07 * rim)
            blue = min(1.0, 0.88 * shade + 0.04 * rim)
            alpha = 1.0 - _smooth(0.93, 1.0, math.sqrt(r2))
            image.setXelA(px, py, red, green, blue, alpha)
    texture = Texture(name)
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear)
    texture.setWrapU(SamplerState.WM_clamp)
    texture.setWrapV(SamplerState.WM_clamp)
    return texture


def make_crosshair_texture():
    """准星贴图：四段短线留出中心空隙，带一圈深色描边保证亮底也看得见。"""
    size = 64
    image = PNMImage(size, size, 4)
    for y in range(size):
        for x in range(size):
            image.setXelA(x, y, 0.0, 0.0, 0.0, 0.0)

    bars = ((5, 26, 31, 33), (38, 59, 31, 33),
            (31, 33, 5, 26), (31, 33, 38, 59))

    def fill(x0, x1, y0, y1, r, g, b, a):
        for y in range(max(0, y0), min(size, y1)):
            for x in range(max(0, x0), min(size, x1)):
                image.setXelA(x, y, r, g, b, a)

    for x0, x1, y0, y1 in bars:
        fill(x0 - 1, x1 + 1, y0 - 1, y1 + 1, 0.015, 0.017, 0.02, 0.72)
    for x0, x1, y0, y1 in bars:
        fill(x0, x1, y0, y1, 0.96, 0.94, 0.89, 0.96)

    texture = Texture("crosshair")
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear)
    texture.setWrapU(SamplerState.WM_clamp)
    texture.setWrapV(SamplerState.WM_clamp)
    return texture
