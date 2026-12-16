"""
render
训练场渲染层：自制 GLSL 光照管线（逐像素吊灯点光 + 天光 + 近景补光 + 距离雾 + 调色）、
体积光柱、灯晕与镜头光条、接触阴影，以及屏幕后期（暗角 + 颗粒）。

Panda3D 默认管线只做顶点色与固定功能光照；这里把场馆与手枪的几何统一挂上
自定义着色器：静态件的世界矩阵只写一次，靶位与视图模型每帧刷新。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math

from panda3d.core import (CardMaker, ColorBlendAttrib, Geom, GeomNode,
                          GeomTriangles, GeomVertexData, GeomVertexFormat,
                          GeomVertexWriter, PNMImage, SamplerState, Shader,
                          Texture, TransparencyAttrib, Vec3)

from src.range import models
from src.range.scene import CAMERA_POS, HALL_COLUMNS_X, LANE_XS, LAMP_ROWS

# ---------------------------------------------------------------- 着色器

LIT_VS = """
#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 u_model;
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec4 p3d_Color;
in vec2 p3d_MultiTexCoord0;
out vec3 v_wpos;
out vec3 v_wn;
out vec4 v_col;
out vec2 v_uv;
void main() {
    vec4 wp = u_model * p3d_Vertex;
    v_wpos = wp.xyz;
    v_wn = mat3(u_model[0].xyz, u_model[1].xyz, u_model[2].xyz) * p3d_Normal;
    v_col = p3d_Color;
    v_uv = p3d_MultiTexCoord0;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

LIT_FS = """
#version 130
uniform sampler2D u_tex;
uniform vec3 u_tint;
uniform vec3 u_cam;
uniform vec3 u_fog_col;
uniform float u_fog_density;
uniform vec3 u_fill_pos;
uniform vec3 u_fill_col;
uniform float u_vm;
in vec3 v_wpos;
in vec3 v_wn;
in vec4 v_col;
in vec2 v_uv;
out vec4 fragColor;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}
float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

void main() {
    vec3 albedo = texture(u_tex, v_uv).rgb * v_col.rgb * u_tint;
    vec3 N = normalize(v_wn);
    vec3 V = normalize(u_cam - v_wpos);
    if (dot(N, V) < 0.0) N = -N;

    // 表面斑驳：补上低清贴图缺的微细节，同时给粗糙度一点变化
    vec2 sp = mix(v_wpos.xy + v_wpos.zz * 0.73, v_wpos.xz, abs(N.z));
    float mott = vnoise(sp * 1.15) * 0.62 + vnoise(sp * 3.7 + 11.0) * 0.38;
    albedo *= 0.84 + 0.32 * mott;
    float gloss = mix(22.0, 62.0, vnoise(sp * 0.9 + 3.0));

    // 半球环境光（上冷下暗）
    vec3 amb = mix(vec3(0.012, 0.010, 0.010), vec3(0.036, 0.052, 0.082), N.z * 0.5 + 0.5);
    vec3 col = albedo * amb;

    // 冷调天光（屋顶天窗 / 高窗）
    vec3 Ls = normalize(vec3(0.18, -0.30, 0.93));
    float ndl_s = max(dot(N, Ls), 0.0);
    col += albedo * vec3(0.26, 0.38, 0.60) * (ndl_s * 0.50);

    // 15 盏暖色吊灯（3 x 5 网格，位置与 scene.LAMP_ROWS / HALL_COLUMNS_X 对应）
    vec3 lampCol = vec3(1.00, 0.80, 0.58) * 2.95;
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 5; j++) {
            vec3 lp = vec3(-6.0 + 6.0 * float(i), 3.0 + 12.0 * float(j), 3.80);
            vec3 Lv = lp - v_wpos;
            float d2 = dot(Lv, Lv);
            vec3 L = Lv * inversesqrt(max(d2, 1e-4));
            float nl = max(dot(N, L), 0.0);
            float att = 1.0 / (1.0 + d2 * 0.155);
            // 灯罩只向下出光：灯上方的表面（屋顶、桁架上弦）压暗
            float down = mix(0.14, 1.0, smoothstep(-0.30, 0.35, L.z));
            att *= down;
            col += albedo * lampCol * (nl * att);
            vec3 H = normalize(L + V);
            float sp1 = pow(max(dot(N, H), 0.0), gloss);
            col += lampCol * (sp1 * att * 0.85);
            float fr = pow(1.0 - max(dot(N, V), 0.0), 4.0);
            float sp2 = pow(max(dot(N, H), 0.0), 9.0);
            col += lampCol * (sp2 * fr * att * 0.55);
        }
    }

    // 近处柔和补光（让手中枪和近景从暗部里出来）
    {
        vec3 Lv = u_fill_pos - v_wpos;
        float d2 = dot(Lv, Lv);
        vec3 L = Lv * inversesqrt(max(d2, 1e-4));
        float nl = max(dot(N, L), 0.0);
        float att = 1.0 / (1.0 + d2 * 0.65);
        col += albedo * u_fill_col * (nl * att * 1.1);
        vec3 H = normalize(L + V);
        col += u_fill_col * (pow(max(dot(N, H), 0.0), 60.0) * att * 0.9);
    }

    // 第一人称武器专用近景灯：左上前主光 + 右后冷色轮廓光 + 菲涅尔
    if (u_vm > 0.5) {
        vec3 lv = u_cam + vec3(-0.50, 0.32, 0.62) - v_wpos;
        float d2 = dot(lv, lv);
        vec3 L = lv * inversesqrt(max(d2, 1e-4));
        float nl = max(dot(N, L), 0.0) * 0.74 + 0.26;
        float att = 1.0 / (1.0 + d2 * 0.75);
        col += albedo * vec3(1.00, 0.97, 0.92) * (nl * att * 2.15);
        vec3 H = normalize(L + V);
        col += vec3(1.00, 0.97, 0.92) * (pow(max(dot(N, H), 0.0), 52.0) * att * 1.05);

        vec3 rv = u_cam + vec3(0.85, 0.10, 0.42) - v_wpos;
        float rd2 = dot(rv, rv);
        vec3 R = rv * inversesqrt(max(rd2, 1e-4));
        float rnl = max(dot(N, R), 0.0);
        col += albedo * vec3(0.40, 0.50, 0.72) * (rnl * 1.25 / (1.0 + rd2 * 0.9));

        float fres = pow(1.0 - max(dot(N, V), 0.0), 3.5);
        col += vec3(0.28, 0.33, 0.42) * (fres * 0.14);
    }

    // 距离雾
    float dist = length(v_wpos - u_cam);
    float f = 1.0 - exp(-dist * u_fog_density);
    col = mix(col, u_fog_col, clamp(f, 0.0, 1.0));

    // 曝光 + 肩部压缩
    col *= 1.12;
    col = col / (1.0 + col * 0.58);
    // 对比 S 曲线
    col = mix(col, col * col * (3.0 - 2.0 * col), 0.38);
    // 暗部偏冷、亮部偏暖；第一人称武器少染冷色，保留金属本色
    float lum = dot(col, vec3(0.299, 0.587, 0.114));
    vec3 grade = mix(vec3(0.72, 0.92, 1.34), vec3(1.12, 1.01, 0.90), smoothstep(0.03, 0.50, lum));
    if (u_vm > 0.5) {
        grade = mix(vec3(0.90, 0.95, 1.06), vec3(1.08, 1.02, 0.94), smoothstep(0.03, 0.50, lum));
    }
    col *= grade;
    fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
"""

SHAFT_VS = """
#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec4 p3d_Color;
out vec3 v_wpos;
out vec3 v_wn;
out vec4 v_col;
void main() {
    v_wpos = p3d_Vertex.xyz;
    v_wn = p3d_Normal;
    v_col = p3d_Color;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

SHAFT_FS = """
#version 130
uniform vec3 u_cam;
in vec3 v_wpos;
in vec3 v_wn;
in vec4 v_col;
out vec4 fragColor;
void main() {
    vec3 N = normalize(v_wn);
    vec3 V = normalize(u_cam - v_wpos);
    float nv = abs(dot(N, V));
    float a = pow(nv, 2.6) * v_col.a;
    fragColor = vec4(v_col.rgb * a, 1.0);
}
"""

OVERLAY_VS = """
#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
in vec4 p3d_Vertex;
in vec2 p3d_MultiTexCoord0;
out vec2 v_uv;
void main() {
    v_uv = p3d_MultiTexCoord0;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

OVERLAY_FS = """
#version 130
in vec2 v_uv;
out vec4 fragColor;
float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void main() {
    vec2 p = v_uv * 2.0 - 1.0;
    float r = length(p * vec2(0.88, 1.22));
    float dark = smoothstep(0.42, 1.45, r) * 0.68;
    float foot = smoothstep(-0.55, -1.0, p.y) * 0.10;
    float a = clamp(dark + foot, 0.0, 0.88);
    float n = hash(floor(gl_FragCoord.xy)) - 0.5;
    a = clamp(a + n * 0.032, 0.0, 1.0);
    fragColor = vec4(0.004, 0.006, 0.010, a);
}
"""

# ---------------------------------------------------------------- 贴图与几何工具


def _make_white_texture():
    """4x4 白贴图：给没有贴图的几何（如纯色手枪件）占位，保证采样器有效。"""
    pnm = PNMImage(4, 4, 3)
    pnm.fill(1.0, 1.0, 1.0)
    tex = Texture("fx_white")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_nearest)
    tex.setMinfilter(SamplerState.FT_nearest)
    return tex


def _make_shaft(parent, x, y, z_top=3.86, z_bot=0.04, r_top=0.12, r_bot=2.45,
                alpha=0.24, segs=40, rings=6):
    """吊灯下方的体积光锥：上窄下宽，叠加混合，视角越正越亮（法线·视线衰减）。"""
    color = (1.0, 0.78, 0.56)
    fmt = GeomVertexFormat.getV3n3c4()
    vdata = GeomVertexData("shaft", fmt, Geom.UHStatic)
    n_ring = rings + 1
    n_per = segs + 1
    vdata.setNumRows(n_ring * n_per)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    for ri in range(n_ring):
        t = ri / rings
        z = z_top + (z_bot - z_top) * t
        rad = r_top + (r_bot - r_top) * t
        a = (0.12 + 0.88 * (1.0 - t) ** 1.5) * alpha
        for s in range(n_per):
            ang = 2.0 * math.pi * s / segs
            cx, sy = math.cos(ang), math.sin(ang)
            vw.addData3f(x + rad * cx, y + rad * sy, z)
            nw.addData3f(cx, sy, 0.10)
            cw.addData4f(color[0], color[1], color[2], a)
    tris = GeomTriangles(Geom.UHStatic)
    for ri in range(rings):
        for s in range(segs):
            i0 = ri * n_per + s
            i1 = i0 + 1
            i2 = i0 + n_per
            i3 = i2 + 1
            tris.addVertices(i0, i2, i1)
            tris.addVertices(i1, i2, i3)
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    gnode = GeomNode("shaft-node")
    gnode.addGeom(geom)
    node = parent.attachNewNode(gnode)
    node.setShader(_SHADERS["shaft"])
    node.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                         ColorBlendAttrib.OOne, ColorBlendAttrib.OOne))
    node.setDepthWrite(False)
    node.setTwoSided(True)
    node.setLightOff()
    node.setBin("transparent", 50)
    return node


def _make_glow(parent, tex, pos, size, color, sort=30, sx=None, sy=None):
    """面向相机的叠加光斑（灯晕 / 光条 / 子弹头亮斑）。"""
    cm = CardMaker("glow")
    cm.setFrame(-0.5, 0.5, -0.5, 0.5)
    node = parent.attachNewNode(cm.generate())
    node.setBillboardPointEye()
    node.setPos(*pos)
    if sx is not None:
        node.setScale(sx, sy, 1.0)
    else:
        node.setScale(size)
    node.setTexture(tex)
    node.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd,
                                         ColorBlendAttrib.OOne, ColorBlendAttrib.OOne))
    node.setLightOff()
    node.setDepthTest(False)
    node.setDepthWrite(False)
    node.setBin("fixed", sort)
    node.setColorScale(color[0], color[1], color[2], 1.0)
    return node


def _add_contact_shadow(parent, tex, pos, sx, sy, z=0.08):
    """贴地的椭圆接触阴影，放在家具/靶位脚下压住悬浮感。"""
    cm = CardMaker("contact-shadow")
    cm.setFrame(-0.5, 0.5, -0.5, 0.5)
    node = parent.attachNewNode(cm.generate())
    node.setPos(pos[0], pos[1], z)
    node.setScale(sx, sy, 1.0)
    node.setTexture(tex)
    node.setTransparency(TransparencyAttrib.MAlpha)
    node.setLightOff()
    node.setDepthWrite(False)
    node.setBin("transparent", -20)
    return node


# ---------------------------------------------------------------- 渲染层

_SHADERS = {}


class RangeRenderer:
    """整场渲染：给几何挂光照着色器，搭灯光特效与屏幕后期，每帧刷新动态节点。"""

    def __init__(self, base, scene, viewmodel):
        self.base = base
        self.render = base.render
        self.scene = scene
        self.viewmodel = viewmodel

        _SHADERS["lit"] = Shader.make(Shader.SL_GLSL, vertex=LIT_VS, fragment=LIT_FS)
        _SHADERS["shaft"] = Shader.make(Shader.SL_GLSL, vertex=SHAFT_VS, fragment=SHAFT_FS)
        _SHADERS["overlay"] = Shader.make(Shader.SL_GLSL, vertex=OVERLAY_VS, fragment=OVERLAY_FS)

        self._white = _make_white_texture()
        self._dynamic = []
        self._static = []

        self._set_globals()
        self._bind_lit()
        self._decorate()
        self._add_overlay()
        self.update(0.0)

    # ---------- 全局参数与光照节点 ----------

    def _set_globals(self):
        r = self.render
        r.setShaderInput("u_cam", Vec3(CAMERA_POS[0], CAMERA_POS[1], CAMERA_POS[2]))
        r.setShaderInput("u_fog_col", Vec3(0.026, 0.035, 0.055))
        r.setShaderInput("u_fog_density", 0.013)
        r.setShaderInput("u_fill_pos", Vec3(0.55, 0.75, 2.55))
        r.setShaderInput("u_fill_col", Vec3(0.52, 0.50, 0.48))

    def _bind_lit(self):
        lit = _SHADERS["lit"]
        white = self._white

        def bind(root, bucket, vm=False):
            for geom in root.findAllMatches("**/+GeomNode"):
                geom.setShader(lit)
                textures = geom.findAllTextures()
                geom.setShaderInput("u_tex", textures[0] if textures else white)
                geom.setShaderInput("u_vm", 1.0 if vm else 0.0)
                bucket.append(geom)

        # 动态件：靶位（每帧移动/命中变色）与手枪（后坐位移）
        for target in self.scene.targets:
            bind(target.root, self._dynamic)
        bind(self.viewmodel.gun, self._dynamic, vm=True)

        # 静态件：场馆其余几何
        dynamic_ids = {geom.node() for geom in self._dynamic}
        for geom in self.scene.root.findAllMatches("**/+GeomNode"):
            if geom.node() in dynamic_ids:
                continue
            geom.setShader(lit)
            textures = geom.findAllTextures()
            geom.setShaderInput("u_tex", textures[0] if textures else white)
            geom.setShaderInput("u_vm", 0.0)
            self._static.append(geom)

        for geom in self._static:
            self._refresh_node(geom)

    def _refresh_node(self, geom):
        """把节点当前世界矩阵与色调写进 shader input（模型的色调用 color scale 承载）。"""
        geom.setShaderInput("u_model", geom.getMat(self.render))
        scale = geom.getColorScale()
        if scale is None:
            geom.setShaderInput("u_tint", Vec3(1.0, 1.0, 1.0))
        else:
            geom.setShaderInput("u_tint", Vec3(scale[0], scale[1], scale[2]))

    def update(self, _now):
        for geom in self._dynamic:
            self._refresh_node(geom)

    # ---------- 灯光与阴影 ----------

    def _decorate(self):
        halo = models.load_fx_texture("fx_halo")
        core = models.load_fx_texture("fx_core")
        streak = models.load_fx_texture("fx_streak")
        lamp_z = 3.86
        for ly in LAMP_ROWS:
            for cx in HALL_COLUMNS_X:
                _make_shaft(self.render, cx, ly, alpha=0.24)
                _make_glow(self.render, halo, (cx, ly, lamp_z), 3.2, (0.26, 0.21, 0.17))
                _make_glow(self.render, core, (cx, ly, lamp_z), 0.62, (0.95, 0.78, 0.60))
                _make_glow(self.render, streak, (cx, ly, lamp_z), 1.0, (0.20, 0.16, 0.11),
                           sx=6.5, sy=0.55)

        shadow = models.load_fx_texture("fx_shadow")
        for sx in LANE_XS:
            _add_contact_shadow(self.render, shadow, (sx, 3.95), 3.6, 1.35, z=0.082)
            _add_contact_shadow(self.render, shadow, (sx, -2.0), 3.0, 2.8, z=0.022)
        _add_contact_shadow(self.render, shadow, (-7.9, -0.8), 3.2, 3.4, z=0.022)
        for target in self.scene.targets:
            _add_contact_shadow(target.root, shadow, (0.0, 0.1), 1.7, 1.05, z=0.03)

    # ---------- 屏幕后期 ----------

    def _add_overlay(self):
        cm = CardMaker("vignette")
        cm.setFrame(-1, 1, -1, 1)
        overlay = self.base.render2d.attachNewNode(cm.generate())
        overlay.setShader(_SHADERS["overlay"])
        overlay.setTransparency(TransparencyAttrib.MAlpha)
        overlay.setDepthTest(False)
        overlay.setDepthWrite(False)
        overlay.setLightOff()
        overlay.setBin("fixed", 80)
