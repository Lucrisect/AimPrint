"""
boot_gl
开机自检页的 GPU 版：构图、时间轴与交互沿用软件版，只把渲染交给 OpenGL。

圆盘、浮板与枪械按同一台相机摆进世界空间：侧壁与厚度是真几何，盘面与浮板正面
是软件版烤出来的纹理。背景、警示带、页眉页脚与枪底座也都在场景里：背景是一块全屏
四边形，涡流、雾团、网格与暗角全由片元着色器的 value noise 生成；其余平面元素先在
软件版里烤成带透明通道的贴图，再贴到同一台相机下的四边形上，随视角一起倾斜。
整页只剩窗口四角的圆角遮罩还走 QPainter。

左侧那把枪是 assets/models 下的真实 GLB，由 rifle_model 解成顶点流后按 PBR 画出来：
Cook-Torrance 高光、两盏灯加半球环境、玻璃材质走透明混合，模型自带的一点点自发光
当仪表灯。接触阴影是一张烤好的柔和椭圆贴图，压在枪底座那片台面上。

GL 上下文或着色器不可用时抛 BootGLError，由调用方回退到软件版 BootView。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import os
import sys
from array import array

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QMatrix4x4,
                           QOffscreenSurface, QOpenGLContext, QPainter, QPainterPath, QPen,
                           QPolygonF, QRadialGradient, QSurfaceFormat, QVector2D, QVector3D)
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram,
                              QOpenGLTexture, QOpenGLVertexArrayObject)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from shiboken6 import VoidPtr

from src.ui import theme
from src.ui.rifle_model import VERTEX_FLOATS, load_rifle
from src.ui.boot_view import (BG_IN, CAM_DIST, CAM_FOCAL, CAM_PITCH_SET, CAM_YAW_SET,
                              DISC_IN, DISC_R, DISC_SRC, DISC_T, DURATION, DIST, FOCAL,
                              GUN_IN, GUN_SCALE, GUN_X, GUN_Y, GUN_Z, MARGIN, PANEL_DELAY,
                              PANEL_DUR, PANEL_T, SKIP_TO, STEP, BootView, _clamp, _ease_out,
                              _smooth)

# 这台机器上 QOpenGLFunctions 不导出 GL 枚举，直接写数值，省掉一层依赖。
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100
GL_DEPTH_TEST = 0x0B71
GL_CULL_FACE = 0x0B44
GL_BLEND = 0x0BE2
GL_MULTISAMPLE = 0x809D
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_TRIANGLES = 0x0004
GL_FLOAT = 0x1406
GL_UNSIGNED_INT = 0x1405

LIT_STRIDE = 3           # 位置 3
TEX_STRIDE = 5           # 位置 3 + 纹理坐标 2
RIFLE_STRIDE = VERTEX_FLOATS              # 位置 3 + 法线 3
RIFLE_NORMAL_OFFSET = 3 * 4               # 法线在顶点里的字节偏移
# glDrawElements 的最后一个参数是 void*：这台机器的 PySide6 只认 Py_buffer 或 VoidPtr，
# 直接传 int 会被参数校验挡下来，而传 bytes 会把「指针值」当成索引缓冲的字节偏移，
# 于是越界读索引、偶发崩溃。索引缓冲已经挂在 VAO 上，偏移就是一个空指针。
RIFLE_INDEX_PTR = VoidPtr(0)

# 枪在软版里走的是它自己的一套透视（FOCAL/DIST 把米压到屏幕上），
# 换到世界空间只要把这段放大比折算成一个常数即可。
GUN_WORLD = GUN_SCALE * FOCAL / DIST

# ---------- 步枪 ----------

RIFLE_FILE = "m7_rifle.glb"
# 枪的世界长度。竖放后占的是画面的高度，尺寸按竖直方向取：太高会顶到页眉、
# 枪托也会穿过底座环，所以比横放时收一档。
RIFLE_WORLD = 232.0
# 粒子枪的点云长度约 1.66（模型单位），乘这个系数后屏幕上正好与原来那把模型枪等高
POINT_GUN_SCALE = 150.0

# ---------- 驾驶舱背景 ----------
# 插入栓内壁是一段真圆柱面：相机在筒里，看到它朝远处收拢。半径与层距按本机机位
# 算过——近处几层落在画面外，最远那层刚好收进画面边缘，才有「身处筒中」的纵深。
COCKPIT_Z_NEAR = -400.0
COCKPIT_Z_FAR = 1200.0
COCKPIT_RADIUS = 520.0
COCKPIT_SCREEN_Z = 180.0
COCKPIT_FOG = 0.72
# 主光与补光挂在镜头坐标系上（右 / 上 / 朝向相机 三轴上的权重）：左上一盏暖白做主光，
# 右前一盏弱冷光把朝镜头的那侧垫起来，避免整枪读成剪影。灯光跟着镜头走，运镜不跳。
KEY_LIGHT = (-0.55, 0.78, 0.42)
FILL_LIGHT = (0.80, 0.12, 0.56)
# 主光取暖白 #ffd9b8 那一档（1 : 0.851 : 0.722）再乘强度：整枪偏暖，不再发灰发冷
KEY_COLOR = (4.60, 3.90, 3.30)
# 冷色补光压得很低、几乎只剩轮廓：只让背光面有一点冷调，不参与照亮主体
FILL_COLOR = (0.72, 0.85, 1.10)
# 半球环境只负责把暗部垫出「颜色」而不是「亮度」：枪身 base color 只有 0.1 上下，
# 环境项给大了整枪就被均匀抬成中灰塑料。现在是「暖白天顶 + 暗灰地面」，
# 暗面保持深枪灰，亮面留给主光与那两条环境反射带。
SKY_COLOR = (1.55, 1.05, 0.74)      # 天顶：暖白天光（带一点红，但别把枪整个染成红褐）
GROUND_COLOR = (0.20, 0.15, 0.13)   # 地面：暗灰的地面反光（不压到全黑，中间调才不会断）
# 暖色轮廓光：只吃最外侧那一圈掠射面，从红雾里把枪的轮廓勾出来
RIM_COLOR = (1.05, 0.42, 0.20)
EXPOSURE = 1.32          # ACES 之前的总曝光：亮面留出余量，暗部靠环境项垫住
SPEC_SHARPEN = 0.72      # 材质粗糙度的折减：高光更紧一点，才有「产品打光」的锐度
RIFLE_YAW_BIAS = 0.17     # 默认姿态多转约 10°，机匣右侧面与顶部导轨同时可见
EMISSIVE_GAIN = 1.7      # 模型自带自发光材质的亮度倍数：0.9 太闷，太小看不出仪表灯
GLASS_ALPHA = 0.30       # 玻璃材质的基础透明度，边缘高光处会在着色器里抬回实心

# 页眉页脚挂的平面比盘面略远：z 越大，入场运镜时跟着相机摆的幅度越大。
# 调到 0 附近就几乎与盘面同深，观感最稳；调大能看出层次，但文字会更斜。
CHROME_Z = 34.0
HAZARD_PERIOD = 28.0     # 警示带纹理一格 28px：两条 14px 斜条
HAZARD_SPEED = 22.0      # 与软件版一致的横移速度（px/s）

_VS_LIT = """
#version 330 core
layout(location = 0) in vec3 a_pos;
uniform mat4 u_mvp;
uniform mat4 u_view;
uniform vec4 u_color;
uniform vec4 u_color_far;
uniform vec3 u_anchor;
uniform float u_span;
uniform vec3 u_normal;
uniform vec3 u_light;
uniform float u_ambient;
uniform float u_diffuse;
out vec4 v_color;
out float v_depth;
void main() {
    v_depth = (u_view * vec4(a_pos, 1.0)).z;
    // 顶点色按顶点位置在近暖色与远冷色之间插值：枪的线框远端偏红、近端发亮
    float level = clamp(0.5 - (a_pos.z - u_anchor.z) / max(1.0, u_span) * 0.9, 0.0, 1.0);
    vec4 base = mix(u_color_far, u_color, level);
    float shade = u_ambient + u_diffuse * max(dot(normalize(u_normal), u_light), 0.0);
    v_color = vec4(base.rgb * shade, base.a);
    gl_Position = u_mvp * vec4(a_pos, 1.0);
}
"""

_FS_LIT = """
#version 330 core
in vec4 v_color;
in float v_depth;
uniform vec3 u_fog_color;
uniform vec2 u_fog_range;
uniform float u_fog_amount;
uniform float u_alpha;
out vec4 frag_color;
void main() {
    float f = clamp((v_depth - u_fog_range.x) / max(1.0, u_fog_range.y - u_fog_range.x), 0.0, 1.0);
    frag_color = vec4(mix(v_color.rgb, u_fog_color, f * u_fog_amount), v_color.a * u_alpha);
}
"""

_VS_TEX = """
#version 330 core
layout(location = 0) in vec3 a_pos;
layout(location = 1) in vec2 a_uv;
uniform mat4 u_mvp;
uniform mat4 u_view;
out vec2 v_uv;
out float v_depth;
void main() {
    v_uv = a_uv;
    v_depth = (u_view * vec4(a_pos, 1.0)).z;
    gl_Position = u_mvp * vec4(a_pos, 1.0);
}
"""

_FS_TEX = """
#version 330 core
in vec2 v_uv;
in float v_depth;
uniform sampler2D u_tex;
uniform vec4 u_tint;
uniform vec3 u_fog_color;
uniform vec2 u_fog_range;
uniform float u_fog_amount;
out vec4 frag_color;
void main() {
    vec4 c = texture(u_tex, v_uv) * u_tint;
    float f = clamp((v_depth - u_fog_range.x) / max(1.0, u_fog_range.y - u_fog_range.x), 0.0, 1.0);
    c.rgb = mix(c.rgb, u_fog_color, f * u_fog_amount);
    frag_color = c;
}
"""


_VS_RIFLE = """
#version 330 core
layout(location = 0) in vec3 a_pos;
layout(location = 1) in vec3 a_normal;
uniform mat4 u_mvp;
uniform mat4 u_model;
uniform mat4 u_view;
out vec3 v_world;
out vec3 v_normal;
out float v_depth;
void main() {
    vec4 world = u_model * vec4(a_pos, 1.0);
    v_world = world.xyz;
    // 模型矩阵只有旋转、等比缩放与平移：法线拿左上 3×3 转一下，长度交给片元归一
    v_normal = mat3(u_model) * a_normal;
    v_depth = (u_view * vec4(world.xyz, 1.0)).z;
    gl_Position = u_mvp * vec4(a_pos, 1.0);
}
"""

# 电影级 PBR：Cook-Torrance GGX 的高光、Smith 几何项、Schlick 菲涅尔；主光暖白、
# 补光冷色，再叠一层暗红天光 / 近黑地面的半球环境。金属没有漫反射，全靠高光与
# 环境反射撑体积，所以环境项里也带菲涅尔。最后 ACES 压一遍再转 gamma 2.2。
_FS_RIFLE = """
#version 330 core
in vec3 v_world;
in vec3 v_normal;
in float v_depth;

uniform vec3 u_base_color;
uniform float u_metallic;
uniform float u_roughness;
uniform vec3 u_emissive;
uniform float u_alpha;
uniform vec3 u_eye;
uniform vec3 u_key_dir;
uniform vec3 u_key_color;
uniform vec3 u_fill_dir;
uniform vec3 u_fill_color;
uniform vec3 u_sky;
uniform vec3 u_ground;
uniform vec3 u_rim_color;
uniform float u_exposure;
uniform float u_sharpen;
uniform vec3 u_fog_color;
uniform vec2 u_fog_range;
uniform float u_fog_amount;
out vec4 frag_color;

const float PI = 3.14159265359;

// GGX 法线分布：粗糙度的四次方进分母，高光从一粒点扩成一团
float distribution_ggx(vec3 n, vec3 h, float roughness) {
    float a = roughness * roughness;
    float a2 = a * a;
    float nh = max(dot(n, h), 0.0);
    float d = nh * nh * (a2 - 1.0) + 1.0;
    return a2 / max(PI * d * d, 0.0001);
}

// Smith 几何项：k 取 (r+1)^2/8，光源方向与视线方向各遮蔽一半
float geometry_smith(float nv, float nl, float roughness) {
    float r = roughness + 1.0;
    float k = (r * r) / 8.0;
    return (nv / (nv * (1.0 - k) + k)) * (nl / (nl * (1.0 - k) + k));
}

// Schlick 菲涅尔：掠射角一律趋于全反射
vec3 fresnel_schlick(float cos_theta, vec3 f0) {
    return f0 + (1.0 - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);
}

void main() {
    // 法线直接用模型自带的那一份：导入时已经转过轴、逐顶点归一，朝向是资产本身
    // 定好的。这里不能拿 gl_FrontFacing 再翻一次——这份模型的三角形环绕方向与
    // GL 默认的正面判定相反，翻过来会让整枪的法线全部背离镜头。
    vec3 n = normalize(v_normal);
    vec3 v = normalize(u_eye - v_world);
    float nv = max(dot(n, v), 0.001);
    vec3 f0 = mix(vec3(0.04), u_base_color, u_metallic);
    // 粗糙度整体收一档：高光更紧、更亮，画面才有「产品打光」的锐度
    float roughness = clamp(u_roughness * u_sharpen, 0.045, 1.0);

    vec3 color = vec3(0.0);
    for (int i = 0; i < 2; i++) {
        vec3 l = i == 0 ? normalize(u_key_dir) : normalize(u_fill_dir);
        vec3 radiance = i == 0 ? u_key_color : u_fill_color;
        float nl = max(dot(n, l), 0.0);
        if (nl <= 0.0) {
            continue;
        }
        vec3 h = normalize(v + l);
        vec3 f = fresnel_schlick(max(dot(h, v), 0.0), f0);
        float d = distribution_ggx(n, h, roughness);
        float g = geometry_smith(nv, nl, roughness);
        vec3 specular = (d * g * f) / max(4.0 * nv * nl, 0.0001);
        vec3 diffuse = (1.0 - f) * (1.0 - u_metallic) * u_base_color / PI;
        color += (diffuse + specular) * radiance * nl;
    }

    // 半球环境：镜面部分按「反射方向」采样、漫反射按法线采样。这一步是金属有没有
    // 体积的关键——只按法线取，一块平面整片都是同一个值，读起来像贴了层纸；
    // 按反射方向取，明暗会顺着视线在平面上滑动，平面才显出「反光的面」。
    vec3 refl = reflect(-v, n);
    vec3 sky_spec = mix(u_ground, u_sky, clamp(refl.y * 0.5 + 0.5, 0.0, 1.0));
    vec3 sky_diff = mix(u_ground, u_sky, clamp(n.y * 0.5 + 0.5, 0.0, 1.0));
    vec3 rim = f0 + (max(vec3(1.0 - roughness), f0) - f0)
               * pow(clamp(1.0 - nv, 0.0, 1.0), 5.0);
    color += sky_spec * rim;
    color += sky_diff * (u_base_color * 0.55 * (1.0 - u_metallic));
    // 环境反射带：头顶那盏大灯在金属面上留下的倒影。暗色金属几乎全靠这条亮带
    // 说明「它是一块反光的面」；没有它，任何深枪灰都会读成哑光的塑料。
    float band = pow(clamp(dot(refl, vec3(0.0, 0.94, 0.34)), 0.0, 1.0), 8.0);
    color += u_sky * band * 2.4 * (0.35 + 0.65 * u_metallic);
    // 侧后方那盏灯箱：在竖直的侧面上扫出一道竖亮条。产品摄影里那圈「反光的边」
    // 就是它，少了这条，再准的 PBR 也读不出「金属」两个字。
    float lamp = pow(clamp(dot(refl, vec3(-0.72, 0.30, 0.62)), 0.0, 1.0), 16.0);
    color += vec3(1.10, 0.86, 0.68) * lamp * 2.2 * (0.30 + 0.70 * u_metallic);
    // 暖色轮廓光：只吃最外侧那一圈掠射面（七次方比六次方更靠边），
    // 从红雾里把枪的轮廓勾出一道细边，又不会把机身上的暗部一起抬平
    color += u_rim_color * pow(clamp(1.0 - nv, 0.0, 1.0), 7.0) * 1.65;
    color += u_emissive;

    // 曝光在 ACES 之前：抬一档整体亮度，压暗部仍然由上面那两盏灯决定
    color *= u_exposure;
    // ACES 近似：亮部收成暖白而不糊成一片，再转 gamma 2.2 落回显示空间
    color = clamp((color * (2.51 * color + 0.03)) / (color * (2.43 * color + 0.59) + 0.14),
                  0.0, 1.0);
    color = pow(color, vec3(1.0 / 2.2));

    float fog = clamp((v_depth - u_fog_range.x) / max(1.0, u_fog_range.y - u_fog_range.x),
                      0.0, 1.0);
    color = mix(color, u_fog_color, fog * u_fog_amount);
    // 玻璃：整体压低 alpha，但菲涅尔亮的边缘抬回实心，镜片才有一道咬得住的亮边
    float alpha = u_alpha;
    if (u_alpha < 0.99) {
        alpha = mix(u_alpha, 1.0, clamp(max(max(rim.r, rim.g), rim.b) * 1.6, 0.0, 0.85));
    }
    frag_color = vec4(color, alpha);
}
"""

_VS_SCREEN = """
#version 330 core
layout(location = 0) in vec2 a_pos;
out vec2 v_uv;
void main() {
    v_uv = a_pos * 0.5 + 0.5;
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

# 程序化背景：2~3 个八度的 value noise 做旋涡与雾团，加一层极淡网格与暗角。
# 背景只剩最深处那层底色：舱壁与环形屏改由真几何（四块梯形面 + 一块屏面）去画，
# 这里补暗角、暖光与扫描线，免得大面积纯色发死。
_FS_SCREEN = """
#version 330 core
in vec2 v_uv;
uniform vec2 u_cam;        // (相机 yaw, pitch)，最深处那层底色据此做轻微视差
uniform vec2 u_res;        // 画面尺寸，扫描线的行距用
uniform vec2 u_cells;      // 舱壁接管了分块，这层只留一丝极淡的纵向纹理
uniform float u_aspect;
uniform float u_time;
uniform float u_fade;      // 淡入，对应软件版 BG_IN
uniform float u_grid;
out vec4 frag_color;

void main() {
    vec2 uv = v_uv - 0.5;
    // 视差：舱壁转起来时，最深处那层底色也跟着轻轻挪一点，画面才不是贴纸
    vec2 q = (uv + vec2(-u_cam.x * 0.06, u_cam.y * 0.04)) * vec2(u_aspect, 1.0);

    vec3 deep = vec3(16.0, 9.0, 5.0) / 255.0;
    vec3 ember = vec3(198.0, 112.0, 58.0) / 255.0;
    // 舱内只有一盏从上方压下来的暖光：中心偏亮，四周沉进黑里
    float glow = exp(-length(q * vec2(1.0, 1.5)) * 2.6);
    vec3 color = deep + ember * glow * 0.12;
    color *= 0.96 + 0.04 * sin(u_time * 0.6);

    color = mix(deep, color, u_fade);

    float vignette = smoothstep(0.32, 1.04, length(uv * vec2(1.04, 1.0)));
    color *= 1.0 - 0.74 * vignette;
    // 扫描线：隔三行压一点，仪表屏的质感
    color *= 0.97 + 0.03 * sin(v_uv.y * u_res.y * 1.0472);
    // u_cells 与 u_grid 在这里只起一点几乎看不见的明暗抖动，保住 uniform 位置
    color *= 1.0 + 0.015 * (fract(v_uv.x * u_cells.x) - 0.5) * u_grid;
    frag_color = vec4(color, 1.0);
}
"""


class BootGLError(RuntimeError):
    """GL 初始化失败：调用方据此回退到软件版。"""


def _rgba(hex_string, alpha=1.0):
    color = QColor(hex_string)
    return (color.redF(), color.greenF(), color.blueF(), alpha)


def _xform(steps, scale=1.0, offset=(0.0, 0.0, 0.0)):
    """返回 (点变换, 方向变换)。

    steps 按矩阵乘法的先后给出 `[(轴, 弧度)]`，圆盘那一次侧转与俯仰就走这一条；
    顶点与法线共用同一份三角函数。
    """
    matrix = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    for axis, angle in steps:
        c, s = math.cos(angle), math.sin(angle)
        if axis == "y":
            rotation = [[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]]
        else:
            rotation = [[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]]
        matrix = [[matrix[i][0] * rotation[0][j] + matrix[i][1] * rotation[1][j]
                   + matrix[i][2] * rotation[2][j] for j in range(3)] for i in range(3)]
    ox, oy, oz = offset

    def apply(vector):
        x, y, z = vector
        return (matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z,
                matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z,
                matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z)

    def point(vector):
        x, y, z = apply(vector)
        return (x * scale + ox, y * scale + oy, z * scale + oz)

    return point, apply


def _quad(out, p0, p1, p2, p3):
    """两个三角形拼一块四边形；颜色走 uniform，纹理坐标固定取白纹理的中心点。"""
    for point in (p0, p1, p2, p0, p2, p3):
        out.extend((point[0], point[1], point[2], 0.5, 0.5))


def _rifle_path():
    """GLB 的位置：开发时在项目根下，打包后与可执行文件同目录。找不到就返回空串。"""
    roots = (os.path.dirname(os.path.abspath(sys.argv[0] or __file__)),
             os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    for root in roots:
        path = os.path.join(root, "assets", "models", RIFLE_FILE)
        if os.path.exists(path):
            return path
    return ""


def _surface_format():
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    fmt.setSwapInterval(0)
    return fmt


def _compile(vertex_source, fragment_source):
    """编译并链接一个着色器程序，失败时抛 BootGLError 并带上 Qt 的日志。"""
    program = QOpenGLShaderProgram()
    if not program.addShaderFromSourceCode(QOpenGLShader.Vertex, vertex_source):
        raise BootGLError("顶点着色器编译失败：" + program.log())
    if not program.addShaderFromSourceCode(QOpenGLShader.Fragment, fragment_source):
        raise BootGLError("片元着色器编译失败：" + program.log())
    if not program.link():
        raise BootGLError("着色器链接失败：" + program.log())
    return program


def _probe():
    """先用离屏上下文把上下文与着色器都试一遍，别把失败拖到第一帧。"""
    if QGuiApplication.platformName() == "offscreen":
        # offscreen 平台建 GL 上下文会直接崩进程（0xC0000005），提前让路
        raise BootGLError("offscreen 平台不支持 GL 渲染")

    fmt = _surface_format()
    context = QOpenGLContext()
    context.setFormat(fmt)
    if not context.create():
        raise BootGLError("GL 上下文创建失败")
    surface = QOffscreenSurface()
    surface.setFormat(fmt)
    surface.create()
    if not surface.isValid() or not context.makeCurrent(surface):
        raise BootGLError("离屏 GL 表面不可用")
    try:
        programs = (_compile(_VS_LIT, _FS_LIT), _compile(_VS_TEX, _FS_TEX),
                    _compile(_VS_RIFLE, _FS_RIFLE), _compile(_VS_SCREEN, _FS_SCREEN))
        for program in programs:
            program.removeAllShaders()
        del programs
    finally:
        context.doneCurrent()


class BootGLView(QOpenGLWidget):
    """开机自检页的 GPU 版本，对外接口与 BootView 保持一致。"""

    finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFormat(_surface_format())
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.NoPartialUpdate)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        _probe()

        self._t = 0.0
        self._built = False
        self._done = False
        self._cam_yaw = 0.0
        self._cam_pitch = 0.0
        self._yaw = 0.0
        self._pitch = 0.0
        self._drag_from = None
        self._dragged = False

        # 不可见的软件版：只借它烤纹理、算几何、画平面叠加层，不参与显示
        self._soft = BootView()
        self._soft.resize(theme.WINDOW_W, theme.WINDOW_H)
        self._soft._ensure_built()

        self._program_lit = None
        self._program_tex = None
        self._program_rifle = None
        self._program_screen = None
        self._loc_lit = {}
        self._loc_tex = {}
        self._loc_rifle = {}
        self._loc_screen = {}
        self._gl = None
        self._push_shot = None
        self._paused = False
        self._gl_ready = False
        self._gl_broken = False
        self._gl_info = ""
        self._vao_lit = self._vbo_lit = None
        self._vao_tex = self._vbo_tex = None
        self._vao_screen = self._vbo_screen = None
        self._texture_hazard = None
        self._texture_gun_base = None
        self._texture_cockpit = None
        self._texture_screen = None
        self._texture_gun_shadow = None
        self._texture_chrome = {}
        self._texture_panels = []
        self._texture_face = None
        self._texture_white = None
        self._textures_dirty = True

        # 步枪：CPU 侧的数据只解一次，VAO/VBO/EBO 在 _init_gl 里建、在 _release_gl 里毁
        self._rifle_parts = []
        self._rifle_opaque = []
        self._rifle_glass = []
        self._rifle_scale = 1.0
        self._rifle_specks = []
        self._rifle = self._load_rifle()

        # 这些四边形在场景里的世界坐标：建尺寸时按稳定机位反解一次，之后跟着相机动
        self._hazard_quad = []
        self._hazard_span = 1.0
        self._chrome_quads = {}
        self._gun_base_quad = []
        self._gun_shadow_quad = []
        # 舱壁是一段圆柱面的顶点流（位置 + uv 交错），构建时算一次
        self._cockpit_verts = []
        self._screen_quad = []

        self._view = QMatrix4x4()
        self._mvp = QMatrix4x4()
        self._eye = QVector3D()
        self._key_dir = QVector3D(-0.5, 0.7, 0.5)
        self._fill_dir = QVector3D(0.8, 0.2, -0.5)
        self._fog_color = QVector3D(0.039, 0.019, 0.024)
        self._fog_range = QVector2D(CAM_DIST, CAM_DIST * 1.9)
        self._fog_amount = 0.38

        self._clock = QElapsedTimer()
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    # ---------- 生命周期 ----------

    def refresh_texts(self):
        self._soft.refresh_texts()
        # 页眉页脚的文字在纹理里，换语言要重烤
        self._textures_dirty = True
        self.update()

    def start(self):
        self._t = 0.0
        self._done = False
        self._yaw = 0.0
        self._pitch = 0.0
        self._push_shot = None
        self._paused = False
        self._clock.restart()
        self._last = 0.0
        self._timer.start(int(STEP * 1000))
        self.setFocus()

    def _tick(self):
        if self._paused:
            return
        now = self._clock.elapsed() / 1000.0
        delta = min(max(now - self._last, 0.0), 0.1)
        self._last = now
        self._t += delta
        if self._t >= DURATION:
            self._t = DURATION
            self._timer.stop()
            if not self._done:
                self._done = True
                self.update()
                # 推进过渡要用本页最后一帧：趁 widget 还看得见先抓下来，
                # 等 push_page 把主界面切上来，GL 画面就已经抓不到了
                try:
                    self._push_shot = self.grabFramebuffer()
                except RuntimeError:
                    self._push_shot = None
                self.finished.emit()
                return
        self.update()

    # ---------- 交互 ----------

    def _skip(self):
        if self._t < SKIP_TO:
            self._t = SKIP_TO

    def _toggle_pause(self):
        """P 键 / 点圆盘中央的挡位牌：暂停或继续自检。走完之后不再响应。"""
        if self._done:
            return
        self._paused = not self._paused
        if not self._paused:
            # 恢复时把时间基准拉回来，否则下一帧会把暂停的那几秒一次补上
            self._last = self._clock.elapsed() / 1000.0
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = event.position()
            self._dragged = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_from is not None:
            delta = event.position() - self._drag_from
            if not self._dragged and (abs(delta.x()) + abs(delta.y())) > 4:
                self._dragged = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._dragged:
                self._drag_from = event.position()
                self._yaw += delta.x() * 0.012
                self._pitch = max(-0.55, min(0.55, self._pitch + delta.y() * 0.006))
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_from is not None:
            dragged = self._dragged
            self._drag_from = None
            self._dragged = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if not dragged:
                self._skip()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_P:
            self._toggle_pause()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._skip()
            event.accept()
            return
        super().keyPressEvent(event)

    # ---------- 构建 ----------

    def hideEvent(self, event):
        # 离开自检页（进入主界面/关闭窗口）时上下文还活着，把纹理与 VAO 真正销毁；
        # 等上下文随控件析构再释放，Python 回收会逐张刷 “destroy without current context”
        self._release_gl()
        super().hideEvent(event)

    def closeEvent(self, event):
        self._release_gl()
        super().closeEvent(event)

    def resizeEvent(self, event):
        self._built = False
        self._textures_dirty = True
        if self._soft.size() != self.size():
            self._soft.resize(self.size())
        self._ensure_built()
        super().resizeEvent(event)

    def _ensure_built(self):
        if self._built or self.width() < 120 or self.height() < 120:
            return
        self._built = True
        if self._soft.size() != self.size():
            self._soft.resize(self.size())
        # 枪的棱线、浮板正面、底图都在软件版里生成，这里只负责取用
        self._soft._ensure_built()
        self._build_layers()
        self._textures_dirty = True

    # ---------- 步枪模型 ----------

    def _load_rifle(self):
        """读 GLB。文件缺失或解析异常都只打印一行，枪不画，页面照常走完。"""
        path = _rifle_path()
        if not path:
            print(f"[boot] 模型加载失败：找不到 assets/models/{RIFLE_FILE}")
            return None
        try:
            rifle = load_rifle(path)
        except Exception as error:
            print(f"[boot] 模型加载失败：{error}")
            return None
        if rifle.length > 0.0:
            self._rifle_scale = RIFLE_WORLD / rifle.length
        self._rifle_specks = rifle.point_cloud()
        vertices = sum(len(part.vertices) // VERTEX_FLOATS for part in rifle.parts)
        print(f"[boot] 步枪模型：{len(rifle.parts)} 个零件 / {vertices} 顶点 / "
              f"{rifle.length:.2f} m")
        return rifle

    # ---------- GL 资源 ----------

    def initializeGL(self):
        self._init_gl()

    def _init_gl(self):
        """创建 GL 程序、VAO 与静态纹理；上下文销毁后若再次显示也能重新来一遍。

        这里抛异常会让 Qt 在绘制回调中带着半初始化的状态继续跑，直接崩进程；
        探针已经在 __init__ 里验过着色器，真出了意外就退回软件绘制。
        """
        self._gl_broken = False
        try:
            self._gl = self.context().functions()
            self._gl.initializeOpenGLFunctions()
            self._gl_info = self._read_gl_info()
            self._program_lit = _compile(_VS_LIT, _FS_LIT)
            self._program_tex = _compile(_VS_TEX, _FS_TEX)
            self._program_rifle = _compile(_VS_RIFLE, _FS_RIFLE)
            self._program_screen = _compile(_VS_SCREEN, _FS_SCREEN)
            self._loc_lit = self._locations(self._program_lit, (
                "u_mvp", "u_view", "u_fog_color", "u_fog_range", "u_fog_amount",
                "u_alpha", "u_light", "u_ambient", "u_diffuse", "u_color",
                "u_color_far", "u_anchor", "u_span", "u_normal"))
            self._loc_tex = self._locations(self._program_tex, (
                "u_mvp", "u_view", "u_fog_color", "u_fog_range", "u_fog_amount",
                "u_tint", "u_tex"))
            self._loc_rifle = self._locations(self._program_rifle, (
                "u_mvp", "u_model", "u_view", "u_base_color", "u_metallic", "u_roughness",
                "u_emissive", "u_alpha", "u_eye", "u_key_dir", "u_key_color", "u_fill_dir",
                "u_fill_color", "u_sky", "u_ground", "u_rim_color", "u_exposure",
                "u_sharpen", "u_fog_color", "u_fog_range", "u_fog_amount"))
            self._loc_screen = self._locations(self._program_screen, (
                "u_cam", "u_res", "u_cells", "u_aspect", "u_time", "u_fade", "u_grid"))
            self._vao_lit, self._vbo_lit = self._make_layout(
                self._program_lit, ((0, 3, 0),), LIT_STRIDE)
            self._vao_tex, self._vbo_tex = self._make_layout(
                self._program_tex, ((0, 3, 0), (1, 2, 12)), TEX_STRIDE)
            self._vao_screen, self._vbo_screen = self._make_layout(
                self._program_screen, ((0, 2, 0),), 2)
            self._make_rifle_buffers()

            self._program_lit.bind()
            self._program_lit.setUniformValue(self._loc_lit["u_light"],
                                              QVector3D(-0.35, 0.45, -0.82))
            self._set_float(self._loc_lit["u_ambient"], 0.58)
            self._set_float(self._loc_lit["u_diffuse"], 0.52)
            self._program_lit.release()
            self._program_tex.bind()
            self._program_tex.setUniformValue(self._loc_tex["u_tex"], 0)
            self._program_tex.release()
            self._program_rifle.bind()
            # 灯光与环境：主光暖白、补光偏冷，天顶暗红、地面近黑。都是静态值，
            # 每帧只重算方向（方向挂在镜头上，运镜时要跟着转）
            self._program_rifle.setUniformValue(self._loc_rifle["u_key_color"],
                                                QVector3D(*KEY_COLOR))
            self._program_rifle.setUniformValue(self._loc_rifle["u_fill_color"],
                                                QVector3D(*FILL_COLOR))
            self._program_rifle.setUniformValue(self._loc_rifle["u_sky"],
                                                QVector3D(*SKY_COLOR))
            self._program_rifle.setUniformValue(self._loc_rifle["u_ground"],
                                                QVector3D(*GROUND_COLOR))
            self._program_rifle.setUniformValue(self._loc_rifle["u_rim_color"],
                                                QVector3D(*RIM_COLOR))
            self._set_float(self._loc_rifle["u_exposure"], EXPOSURE)
            self._set_float(self._loc_rifle["u_sharpen"], SPEC_SHARPEN)
            self._program_rifle.setUniformValue(self._loc_rifle["u_fog_color"],
                                                self._fog_color)
            self._program_rifle.setUniformValue(self._loc_rifle["u_fog_range"],
                                                self._fog_range)
            self._set_float(self._loc_rifle["u_fog_amount"], self._fog_amount)
            self._program_rifle.release()
        except Exception:
            self._gl_ready = False
            self._gl_broken = True
            self._gl = None
            return

        self._textures_dirty = True
        self._gl_ready = True
        print(f"[boot] {self._gl_info}")

    def _read_gl_info(self):
        """读显卡 / 驱动 / GL 版本：确认这一页确实跑在 GPU 上。"""
        def text(enum_value):
            try:
                raw = self._gl.glGetString(enum_value)
            except Exception:
                return ""
            if isinstance(raw, (bytes, bytearray)):
                return raw.decode("utf-8", "ignore").strip()
            return str(raw).strip()

        version = text(0x1F02)
        renderer = text(0x1F01)
        if not version:
            fmt = self.context().format()
            version = f"OpenGL {fmt.majorVersion()}.{fmt.minorVersion()}"
        return f"GPU · {renderer or 'unknown'} · {version}"

    def renderer_info(self):
        """给启动日志用：当前实际走的渲染路径。"""
        return self._gl_info or "GPU · QOpenGLWidget（首帧后输出显卡信息）"

    @staticmethod
    def _locations(program, names):
        """标量 uniform 只能按 location 设：按名字的重载会把 float 当颜色或矩阵。"""
        return {name: program.uniformLocation(name) for name in names}

    def _make_layout(self, program, layout, stride):
        """按 (location, 分量, 字节偏移) 建 VAO；顶点格式固定，逐帧只换 VBO 内容。"""
        vao = QOpenGLVertexArrayObject()
        vao.create()
        vao.bind()
        vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        vbo.create()
        vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw)
        vbo.bind()
        vbo.allocate(4096)
        program.bind()
        for location, size, offset in layout:
            program.enableAttributeArray(location)
            program.setAttributeBuffer(location, GL_FLOAT, offset, size, stride * 4)
        program.release()
        vbo.release()
        vao.release()
        return vao, vbo

    def _make_rifle_buffers(self):
        """把步枪的每个零件上传成一组 VAO/VBO/EBO：静态数据，只建一次。

        顶点是交错的「位置 3 + 法线 3」，索引是 uint32。索引缓冲在 VAO 仍绑定时
        挂上去就会记进 VAO，所以要先把 VAO 解绑再解绑 EBO，否则这条记录会被抹掉。
        """
        self._rifle_parts = []
        self._rifle_opaque = []
        self._rifle_glass = []
        if self._rifle is None:
            return

        materials = self._rifle.materials
        for part in self._rifle.parts:
            material = materials[part.material] if part.material < len(materials) else None
            if material is None:
                continue
            vao = QOpenGLVertexArrayObject()
            vao.create()
            vao.bind()
            vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            vbo.create()
            vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.StaticDraw)
            data = part.vertices.tobytes()
            vbo.bind()
            vbo.allocate(data, len(data))
            ebo = QOpenGLBuffer(QOpenGLBuffer.Type.IndexBuffer)
            ebo.create()
            index_data = part.indices.tobytes()
            ebo.bind()
            ebo.allocate(index_data, len(index_data))
            self._program_rifle.bind()
            self._program_rifle.enableAttributeArray(0)
            self._program_rifle.setAttributeBuffer(0, GL_FLOAT, 0, 3, RIFLE_STRIDE * 4)
            self._program_rifle.enableAttributeArray(1)
            self._program_rifle.setAttributeBuffer(1, GL_FLOAT, RIFLE_NORMAL_OFFSET, 3,
                                                   RIFLE_STRIDE * 4)
            self._program_rifle.release()
            vao.release()
            vbo.release()
            ebo.release()
            entry = (vao, vbo, ebo, len(part.indices), material)
            self._rifle_parts.append(entry)
            # 玻璃单独留一组：它要在所有不透明零件之后、关掉深度写入再画
            if material.transmission > 0.0:
                self._rifle_glass.append(entry)
            else:
                self._rifle_opaque.append(entry)

    def _make_texture(self, image, wrap=QOpenGLTexture.WrapMode.ClampToEdge):
        texture = QOpenGLTexture(image, QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
        texture.setMinificationFilter(QOpenGLTexture.Filter.Linear)
        texture.setMagnificationFilter(QOpenGLTexture.Filter.Linear)
        texture.setWrapMode(wrap)
        return texture

    def _ensure_textures(self):
        """贴图只在尺寸或语言变化时重建：警示带、页眉页脚与枪底座一次烤好复用。"""
        if not self._textures_dirty or not self._gl_ready:
            return
        self._textures_dirty = False
        if self._texture_hazard is not None:
            self._texture_hazard.destroy()
        if self._texture_gun_base is not None:
            self._texture_gun_base.destroy()
        if self._texture_gun_shadow is not None:
            self._texture_gun_shadow.destroy()
        if self._texture_cockpit is not None:
            self._texture_cockpit.destroy()
        if self._texture_screen is not None:
            self._texture_screen.destroy()
        for texture in self._texture_chrome.values():
            texture.destroy()
        for texture in self._texture_panels:
            texture.destroy()
        # 警示带靠 u 越界滚动，必须 Repeat，否则条纹到边上就截断
        self._texture_hazard = self._make_texture(
            self._hazard_image(), QOpenGLTexture.WrapMode.Repeat)
        self._texture_gun_base = self._gun_base_image()
        self._texture_gun_shadow = self._make_texture(self._gun_shadow_image())
        # 舱壁靠 Repeat 平铺分块，环形屏是一张整图、中心全透明
        self._texture_cockpit = self._make_texture(
            self._cockpit_image(), QOpenGLTexture.WrapMode.Repeat)
        self._texture_screen = self._make_texture(self._screen_image())
        self._texture_chrome = self._chrome_images()
        self._texture_panels = [self._make_texture(self._panel_face_image(face))
                                for face in self._soft._panel_faces]
        if self._texture_white is None:
            white = QImage(2, 2, QImage.Format.Format_RGBA8888)
            white.fill(QColor(255, 255, 255, 255))
            self._texture_white = self._make_texture(white)

    @staticmethod
    def _transparent_black(image):
        """把透明像素的 RGB 抹成黑。

        烤出来的图里，全透明区域的 RGB 往往是白的；线性缩小时这些白会被混进
        细线里，点阵与描边就会发灰发亮。压到全透明黑底上一次即可。
        """
        canvas = QImage(image.size(), QImage.Format.Format_RGBA8888)
        canvas.fill(QColor(0, 0, 0, 0))
        source = image.copy()
        source.setDevicePixelRatio(1.0)
        painter = QPainter(canvas)
        painter.drawImage(0, 0, source)
        painter.end()
        return canvas

    @staticmethod
    def _opaque_canvas(pixmap, fill):
        """把带透明边的烤图压到不透明底上，省掉纹理 alpha 与混合的来回换算。"""
        source = pixmap.toImage()
        source.setDevicePixelRatio(1.0)
        image = QImage(source.size(), QImage.Format.Format_RGBA8888)
        image.fill(fill)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(0, 0, source)
        painter.end()
        return image

    def _panel_face_image(self, pixmap):
        """浮板正面：板身本身就是近黑色（20,10,11），不再依赖半透明叠加。"""
        return self._opaque_canvas(pixmap, QColor(20, 10, 11, 255))

    def _hazard_image(self):
        """警示带纹理：红黑斜条，横向一格 28px 可平铺，上下各压一条暗边线。

        软件版是在屏幕上逐帧画多边形；这里烤一张能滚动的周期图，横向循环交给
        Repeat 采样，条纹随 UV 偏移自己走。
        """
        scale = 2.0
        width = HAZARD_PERIOD
        height = 18.0
        image = QImage(int(width * scale), int(height * scale),
                       QImage.Format.Format_RGBA8888)
        image.fill(QColor(14, 9, 5, 240))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(scale, scale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(122, 66, 32, 190))
        stripe = 14.0
        shear = height * 0.55
        # 周期的前后各多画一条，接缝处才是连续的斜条
        x = -width
        while x < width * 2:
            painter.drawPolygon(QPolygonF([
                QPointF(x, 0.0),
                QPointF(x + stripe, 0.0),
                QPointF(x + stripe - shear, height),
                QPointF(x - shear, height)]))
            x += width
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(76, 42, 24, 235), 1.0))
        painter.drawLine(QPointF(0.0, 0.5), QPointF(width, 0.5))
        painter.drawLine(QPointF(0.0, height - 0.5), QPointF(width, height - 0.5))
        painter.end()
        return image

    @staticmethod
    def _bake_layer(rect, paint, scale=2.0):
        """把一块平面元素烤成带透明通道的贴图：内容照软版那套窗口坐标画。

        画布先填全透明黑，透明像素的 RGB 天然是 0，缩小时不会把白混进文字边缘。
        """
        image = QImage(max(1, int(round(rect.width() * scale))),
                       max(1, int(round(rect.height() * scale))),
                       QImage.Format.Format_RGBA8888)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.scale(scale, scale)
        painter.translate(-rect.left(), -rect.top())
        paint(painter)
        painter.end()
        return image

    def _chrome_rects(self):
        """页眉、页脚、版本与跳过提示各自占的窗口矩形。

        四块的 x/y 范围必须互不重叠：烤图时会把落进这块矩形里的内容一起烤进去，
        重叠就会让同一行字出现在两张纹理里，贴上去就成重影。
        """
        width = float(self.width())
        height = float(self.height())
        return {
            "header": QRectF(0.0, 0.0, width, 78.0),
            "footer": QRectF(0.0, height - 40.0, 360.0, 26.0),
            "version": QRectF(width - 220.0, height - 40.0, 220.0, 26.0),
            "hint": QRectF(360.0, height - 50.0, width - 620.0, 26.0),
        }

    def _chrome_images(self):
        """页眉、页脚、版本号与跳过提示：都借软件版的 _paint_chrome 烤一次。

        取 t=2.0 烤图：此时页眉页脚已完全淡入、跳过提示正在最亮的时段，
        逐帧的淡入淡出改成乘在 tint 的 alpha 上。
        """
        window = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
        textures = {}
        for key, rect in self._chrome_rects().items():
            image = self._bake_layer(
                rect, lambda painter: self._soft._paint_chrome(painter, window, 2.0, 1.0))
            textures[key] = self._make_texture(image)
        return textures

    def _gun_base_image(self):
        """枪的底座：椭圆环、刻度与漂浮微粒烤成一张贴图，挂到枪所在的平面上。"""
        anchor_x, anchor_y = self._gun_base_anchor()
        rect = QRectF(anchor_x - 184.0, anchor_y - 34.0, 368.0, 68.0)

        def paint(painter):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(198, 112, 58, 90))
            painter.drawEllipse(QPointF(anchor_x, anchor_y), 172.0, 24.0)
            painter.setPen(QColor(224, 154, 94, 52))
            for index in range(24):
                angle = index * math.tau / 24.0
                inner = 158.0 + (10.0 if index % 3 == 0 else 5.0)
                painter.drawLine(
                    QPointF(anchor_x + math.cos(angle) * inner,
                            anchor_y + math.sin(angle) * inner * 0.14),
                    QPointF(anchor_x + math.cos(angle) * 176.0,
                            anchor_y + math.sin(angle) * 176.0 * 0.14))
            painter.setPen(Qt.PenStyle.NoPen)
            # 微粒的位置固定、明暗来自正弦相位：这里取一个固定时刻烤死，
            # 贴图本身在场景里，随相机走位
            for ox, oy, phase, speed, size in self._soft._specks:
                lift = math.sin(2.0 * speed + phase) * 4.0
                painter.setBrush(QColor(240, 178, 128, int(
                    255 * 0.5 * (0.18 + 0.42 * (0.5 + 0.5 * math.sin(
                        2.0 * speed + phase))))))
                painter.drawEllipse(QPointF(anchor_x + ox, anchor_y + oy + lift),
                                    size, size)

        return self._make_texture(self._bake_layer(rect, paint))

    @staticmethod
    def _gun_shadow_image():
        """接触阴影：一团方形画布上的柔和椭圆，贴到台面上把枪「压」住。

        画布做成方的，铺到那块扁四边形上时被拉成椭圆；圆的边缘一路淡到全透明，
        底下没有硬边，看上去才是落在台面上的影子而不是一块黑贴纸。
        """
        side = 128
        image = QImage(side, side, QImage.Format.Format_RGBA8888)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        shadow = QRadialGradient(QPointF(side * 0.5, side * 0.5), side * 0.5)
        shadow.setColorAt(0.0, QColor(0, 0, 0, 236))
        shadow.setColorAt(0.42, QColor(3, 1, 1, 186))
        shadow.setColorAt(0.74, QColor(5, 2, 2, 78))
        shadow.setColorAt(1.0, QColor(5, 2, 2, 0))
        painter.setBrush(shadow)
        painter.drawEllipse(QPointF(side * 0.5, side * 0.5), side * 0.5, side * 0.5)
        painter.end()
        return image

    def _face_texture(self, pixmap):
        """盘面纹理逐帧换内容：只覆写像素，不重建纹理对象。"""
        image = self._transparent_black(
            pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888))
        texture = self._texture_face
        if (texture is None or texture.width() != image.width()
                or texture.height() != image.height()):
            if texture is not None:
                texture.destroy()
            texture = self._make_texture(image)
            self._texture_face = texture
        else:
            # 按层覆写像素：QImage 便捷重载每次都会重新设格式/尺寸/层数，
            # 已分配存储的纹理会逐帧刷三条“storage already allocated”告警。
            texture.setData(0, QOpenGLTexture.PixelFormat.RGBA,
                            QOpenGLTexture.PixelType.UInt8, image.constBits())
        return texture

    # ---------- 绘制 ----------

    def _release_gl(self):
        """在上下文仍可用时释放全部 GL 资源（隐藏、关闭或重新布置页面时调用）。"""
        if self._gl is None:
            return
        if self.context() is None:
            return
        try:
            self.makeCurrent()
        except RuntimeError:
            return
        try:
            for name in ("_texture_face", "_texture_white", "_texture_hazard",
                         "_texture_gun_base", "_texture_gun_shadow",
                         "_texture_cockpit", "_texture_screen"):
                texture = getattr(self, name, None)
                if texture is not None:
                    # 上下文可能已经销毁过一次，二次 destroy 会抛 libshiboken 异常
                    try:
                        texture.destroy()
                    except RuntimeError:
                        pass
                    setattr(self, name, None)
            for texture in self._texture_chrome.values():
                try:
                    texture.destroy()
                except RuntimeError:
                    pass
            self._texture_chrome = {}
            for texture in self._texture_panels:
                try:
                    texture.destroy()
                except RuntimeError:
                    pass
            self._texture_panels = []
            for obj in (self._vao_lit, self._vbo_lit, self._vao_tex, self._vbo_tex,
                        self._vao_screen, self._vbo_screen):
                if obj is not None:
                    try:
                        obj.destroy()
                    except RuntimeError:
                        pass
            self._vao_lit = self._vbo_lit = self._vao_tex = self._vbo_tex = None
            self._vao_screen = self._vbo_screen = None
            for entry in self._rifle_parts:
                for obj in entry[:3]:
                    try:
                        obj.destroy()
                    except RuntimeError:
                        pass
            self._rifle_parts = []
            self._rifle_opaque = []
            self._rifle_glass = []
            for program in (self._program_lit, self._program_tex, self._program_rifle,
                            self._program_screen):
                if program is not None:
                    try:
                        program.removeAllShaders()
                    except RuntimeError:
                        pass
            self._program_lit = self._program_tex = self._program_screen = None
            self._program_rifle = None
        finally:
            self._gl_ready = False
            self._gl = None
            self._textures_dirty = True
            self.doneCurrent()

    def _sync_soft(self):
        """把当前时间与手动拖动角度同步给软件替身（粒子枪、烤图与推进过渡共用）。"""
        soft = self._soft
        soft._t = self._t
        soft._yaw = self._yaw
        soft._pitch = self._pitch
        soft._update_camera(self._t)

    def paintGL(self):
        if not self._gl_ready and not self._gl_broken and self.context() is not None:
            self._init_gl()
        if not self._gl_ready:
            self._paint_software()
            return
        self._ensure_built()
        self._ensure_textures()
        self._sync_soft()
        self._update_camera(self._t)
        self._build_matrices()
        self._paint_scene()
        self._paint_overlay()

    def _update_camera(self, t):
        self._soft._update_camera(t)
        self._cam_yaw = self._soft._cam_yaw
        self._cam_pitch = self._soft._cam_pitch

    def _build_matrices(self):
        """投影与软版同一个口径：focal / (CAM_DIST + z) 的透视。

        盘心比控件中心高 4px（软版的 _disc_center），矩阵里把这点偏移补进 m24，
        否则两个版本的构图会差一条线的距离。
        """
        width = max(1.0, float(self.width()))
        height = max(1.0, float(self.height()))
        view = QMatrix4x4()
        view.translate(0.0, 0.0, CAM_DIST)
        view.rotate(math.degrees(self._cam_pitch), 1.0, 0.0, 0.0)
        view.rotate(math.degrees(self._cam_yaw), 0.0, 1.0, 0.0)
        near, far = CAM_DIST * 0.4, CAM_DIST * 4.0
        a = (far + near) / (far - near)
        b = -2.0 * far * near / (far - near)
        projection = QMatrix4x4(
            2.0 * CAM_FOCAL / width, 0.0, 0.0, 0.0,
            0.0, 2.0 * CAM_FOCAL / height, 0.0, 0.0,
            0.0, 0.0, a, b,
            0.0, 0.0, 1.0, 0.0)
        # 偏移要写在 clip 空间：直接改投影矩阵的第 4 列，量会被透视除法吃掉
        shift = QMatrix4x4()
        shift.translate(0.0, 8.0 / height, 0.0)
        self._view = view
        self._mvp = shift * projection * view
        # 相机落在世界里哪个点：PBR 的镜面项要用视线方向反推
        inverse, _ok = view.inverted()
        self._eye = inverse.map(QVector3D(0.0, 0.0, 0.0))
        self._key_dir, self._fill_dir = self._light_dirs()

    def _light_dirs(self):
        """把镜头坐标系里的「左上」「右后」折成世界方向。

        相机右轴 / 上轴 / 朝向相机都可以从当前的 yaw、pitch 直接写出来，
        灯光挂在镜头上，运镜时光影关系才不会跟着场景一起歪。
        """
        ca, sa = math.cos(self._cam_yaw), math.sin(self._cam_yaw)
        cb, sb = math.cos(self._cam_pitch), math.sin(self._cam_pitch)
        right = QVector3D(ca, 0.0, -sa)
        up = QVector3D(sa * sb, cb, ca * sb)
        toward = QVector3D(-sa * cb, sb, -ca * cb)

        def fold(weights):
            return (right * weights[0] + up * weights[1] + toward * weights[2]).normalized()

        return fold(KEY_LIGHT), fold(FILL_LIGHT)

    def _paint_scene(self):
        gl = self._gl
        gl.glDisable(GL_CULL_FACE)
        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        gl.glEnable(GL_MULTISAMPLE)
        # QPainter 上一帧可能把深度写掩码留在关闭状态，清屏前必须先打开，
        # 否则深度缓冲根本不会被清，后面的几何会被上一帧的残值挡掉
        gl.glDepthMask(True)
        gl.glClearColor(18.0 / 255.0, 10.0 / 255.0, 6.0 / 255.0, 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        # 背景是程序化的全屏四边形，不写深度：否则后面所有几何都被它挡在深度测试外
        gl.glDisable(GL_DEPTH_TEST)
        gl.glDepthMask(False)
        self._paint_background()
        self._paint_cockpit()

        gl.glEnable(GL_DEPTH_TEST)
        gl.glDepthMask(True)
        self._paint_disc()
        self._paint_panels()
        self._paint_gun()

        # 贴图层都是薄片：深度测试照做（会被前面的几何挡住），但不写深度
        gl.glDepthMask(False)
        self._paint_hazard()
        self._paint_gun_shadow()
        self._paint_gun_base()
        self._paint_chrome()
        gl.glDepthMask(True)

        # 每次 alpha 混合都会削掉一点帧缓冲的 alpha：最后只开 alpha 通道清一次，
        # 把整屏 alpha 写满。不然 grabFramebuffer 截出来的图是半透明的（叠白底就发灰）。
        gl.glColorMask(False, False, False, True)
        gl.glClearColor(0.0, 0.0, 0.0, 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT)
        gl.glColorMask(True, True, True, True)

    def _paint_background(self):
        """程序化背景：涡流、雾团、网格与暗角都在片元里生成，随相机偏转做视差。"""
        program = self._program_screen
        if program is None:
            return
        width = max(1.0, float(self.width()))
        height = max(1.0, float(self.height()))
        fade = _smooth(_clamp((self._t - BG_IN[0]) / (BG_IN[1] - BG_IN[0])))
        # 与软件版同一条衰减曲线：开场 13/255，一秒后压到很低
        grid_fade = fade * (0.45 + 0.55 * math.exp(-max(0.0, self._t - 0.6)))
        program.bind()
        loc = self._loc_screen
        program.setUniformValue(loc["u_cam"], QVector2D(self._cam_yaw, self._cam_pitch))
        program.setUniformValue(loc["u_res"], QVector2D(width, height))
        program.setUniformValue(loc["u_cells"], QVector2D(width / 56.0, height / 56.0))
        self._set_float(loc["u_aspect"], width / height)
        self._set_float(loc["u_time"], self._t)
        self._set_float(loc["u_fade"], fade)
        self._set_float(loc["u_grid"], grid_fade)
        floats = (-1.0, -1.0, 1.0, -1.0, 1.0, 1.0, -1.0, -1.0, 1.0, 1.0, -1.0, 1.0)
        self._draw(program, self._vao_screen, self._vbo_screen, floats, 2, GL_TRIANGLES)
        program.release()

    def _paint_cockpit(self):
        """EVA 插入栓内壁与前方环形屏：一段真圆柱面 + 一块带刻度环的屏面。

        筒壁 32×4 个四边形合成一个顶点流，一次 draw 画完；相机一转它就跟着转，
        侧壁的透视与纵深都是真的。屏面是一整张透明贴图，中心留给主体。
        """
        appear = _smooth(_clamp((self._t - 0.12) / 0.7))
        if appear <= 0.004:
            return
        texture = self._texture_cockpit
        if texture is not None and self._cockpit_verts:
            program = self._program_tex
            loc = self._loc_tex
            program.bind()
            self._common_uniforms(program, loc)
            self._set_float(loc["u_fog_amount"], COCKPIT_FOG)
            program.setUniformValue(loc["u_tint"],
                                    QColor(255, 238, 218, int(158 * appear)))
            texture.bind(0)
            self._draw(program, self._vao_tex, self._vbo_tex, self._cockpit_verts,
                       TEX_STRIDE, GL_TRIANGLES)
            texture.release()
        screen = self._texture_screen
        if screen is not None and len(self._screen_quad) == 4:
            self._draw_texture(screen, self._screen_quad,
                               QColor(255, 255, 255, int(255 * appear)), 0.30)

    @staticmethod
    def _cockpit_image():
        """舱壁面板贴图：深金属分块、缝里压暗、一道暖色灯带与几颗铆钉。

        图是可平铺的：筒壁上 uv 沿角度铺 8 遍、沿纵深铺 3 遍，分块就成了舱壁
        一圈圈板缝与舱段；灯带横向贯穿，绕筒一圈正好是一道连续的暖光。
        """
        size = 256
        image = QImage(size, size, QImage.Format.Format_RGBA8888)
        image.fill(QColor(20, 13, 8))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 分块：每块亮度略有差别，看上去是一块块拼起来的舱板
        blocks = 4
        step = size // blocks
        for row in range(blocks):
            for col in range(blocks):
                wave = 0.5 + 0.5 * math.sin((col * 3 + row * 5) * 1.7)
                base = 22 + int(14 * wave)
                painter.fillRect(col * step, row * step, step, step,
                                 QColor(base + 10, base, base - 6))

        # 缝：先压一道暗线，再在一侧点一条高光，金属才有厚度
        for index in range(1, blocks):
            offset = index * step
            painter.setPen(QPen(QColor(7, 5, 3), 3.0))
            painter.drawLine(QPointF(offset, 0), QPointF(offset, size))
            painter.drawLine(QPointF(0, offset), QPointF(size, offset))
            painter.setPen(QPen(QColor(74, 48, 28, 130), 1.0))
            painter.drawLine(QPointF(offset + 2.0, 0), QPointF(offset + 2.0, size))
            painter.drawLine(QPointF(0, offset + 2.0), QPointF(size, offset + 2.0))

        # 灯带：横着一条，平铺后绕筒一圈是连续的一道光
        painter.setPen(Qt.PenStyle.NoPen)
        for offset, alpha, thick in ((0.56, 38, 12.0), (0.585, 84, 5.0), (0.60, 138, 2.0)):
            painter.setBrush(QColor(238, 164, 102, alpha))
            painter.drawRect(QRectF(0.0, size * offset, size, thick))

        # 铆钉
        painter.setBrush(QColor(70, 46, 26, 210))
        for row in range(blocks):
            for col in range(blocks):
                painter.drawEllipse(
                    QPointF(col * step + 10.0, row * step + 10.0), 1.6, 1.6)
        painter.end()
        return image

    @staticmethod
    def _screen_image():
        """前方环形屏：一圈琥珀刻度 + 内圈细线 + 四角斜切，中心完全透明。"""
        width, height = 1024, 680
        image = QImage(width, height, QImage.Format.Format_RGBA8888)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = width / 2.0, height / 2.0
        rx, ry = 330.0, 268.0

        # 外圈刻度：长刻度更深、更长，短刻度只留一道淡线
        for index in range(96):
            angle = index * math.tau / 96.0
            long_tick = index % 8 == 0
            inner = 0.90 if long_tick else 0.945
            painter.setPen(QPen(QColor(236, 164, 104, 235 if long_tick else 150),
                                2.0 if long_tick else 1.2))
            painter.drawLine(
                QPointF(cx + math.cos(angle) * rx * inner,
                        cy + math.sin(angle) * ry * inner),
                QPointF(cx + math.cos(angle) * rx,
                        cy + math.sin(angle) * ry))

        painter.setPen(QPen(QColor(198, 112, 58, 70), 1.4))
        painter.drawEllipse(QPointF(cx, cy), rx * 0.86, ry * 0.86)

        painter.setPen(QPen(QColor(226, 150, 92, 130), 2.0))
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x = cx + sx * (rx + 46.0)
            y = cy + sy * (ry + 32.0)
            painter.drawLine(QPointF(x, y), QPointF(x - sx * 40.0, y))
            painter.drawLine(QPointF(x, y), QPointF(x, y - sy * 28.0))
        painter.end()
        return image

    def _set_float(self, location, value):
        """标量 uniform 只能直接走 glUniform1f：这台机器的 PySide6 把
        setUniformValue(int, float) 派发成了整数版本，会抛 GL_INVALID_OPERATION，
        值根本写不进去（背景的淡入与网格亮度都会停在下发的默认值上）。
        """
        if location is None or location < 0:
            return
        self._gl.glUniform1f(int(location), float(value))

    def _paint_hazard(self):
        """底部警示带：斜条纹贴在与盘面同一平面的窄条上，UV 随时间横移。"""
        texture = self._texture_hazard
        quad = self._hazard_quad
        if texture is None or len(quad) < 4:
            return
        appear = _smooth(_clamp((self._t - 0.45) / 0.6))
        if appear <= 0.001:
            return
        shift = (self._t * HAZARD_SPEED % HAZARD_PERIOD) / HAZARD_PERIOD
        span = self._hazard_span
        # u 取负偏移：采样往左退，条纹看起来就在往右走，与软件版同向
        uvs = ((-shift, 0.0), (span - shift, 0.0), (span - shift, 1.0), (-shift, 1.0))
        self._draw_quad(texture, quad, uvs,
                        QColor(255, 255, 255, int(255 * appear)), 0.6)

    def _paint_chrome(self):
        """页眉、页脚、版本与跳过提示：四张文字贴图挂在盘面之后的平面上。"""
        appear = _smooth(_clamp((self._t - 0.35) / 0.6))
        if appear <= 0.001:
            return
        # 跳过提示前段淡入、临近结尾淡出；烤图时已是满亮度，这里只乘系数
        hint = _clamp((self._t - 0.9) / 0.4) * (1.0 - _clamp((self._t - 3.6) / 0.5))
        for key, texture in self._texture_chrome.items():
            quad = self._chrome_quads.get(key)
            if texture is None or not quad:
                continue
            alpha = appear * (hint if key == "hint" else 1.0)
            if alpha <= 0.004:
                continue
            self._draw_texture(texture, quad,
                               QColor(255, 255, 255, int(255 * alpha)), 1.0)

    def _paint_gun_shadow(self):
        """接触阴影：枪底座那片台面上压一团柔和的椭圆，枪才像浮在台面上。

        阴影比底座环先画：环与刻度压在阴影上，两者叠在一起才是「有落影的全息台」。
        """
        texture = self._texture_gun_shadow
        quad = self._gun_shadow_quad
        if texture is None or len(quad) < 4:
            return
        appear = _smooth(_clamp((self._t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001:
            return
        # 跟着枪一起起伏：枪抬高时影子略微散开淡下去，落地时收拢变实
        bob = math.sin(self._t * 0.9) * 0.5 + 0.5
        self._draw_texture(texture, quad,
                           QColor(255, 255, 255, int(255 * appear * (0.82 + 0.12 * bob))), 0.86)

    def _paint_gun_base(self):
        """枪的底座：椭圆环与微粒是一张贴图，贴在枪所在的那层平面上。"""
        texture = self._texture_gun_base
        quad = self._gun_base_quad
        if texture is None or len(quad) < 4:
            return
        appear = _smooth(_clamp((self._t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001:
            return
        _px, _py, depth = self._soft._project3((GUN_X, GUN_Y, GUN_Z))
        alpha = appear * self._soft._depth_shade(depth)
        self._draw_texture(texture, quad, QColor(255, 255, 255, int(255 * alpha)), 0.8)

    def _paint_disc(self):
        """圆盘：一圈有厚度的侧壁，正面贴软件版烤的仪表；进度条与文字全在纹理里。"""
        soft = self._soft
        appear = _smooth(_clamp((self._t - DISC_IN[0]) / (DISC_IN[1] - DISC_IN[0])))
        if appear <= 0.001:
            return
        grow = 0.88 + 0.12 * appear
        value = soft._progress(self._t)
        rect = QRectF(-DISC_R, -DISC_R, DISC_R * 2, DISC_R * 2)
        spin = soft._disc_spin(rect, self._t)
        place, _facing = _xform((("x", spin[3]), ("y", spin[2])), grow)
        _px, _py, depth = soft._project3((0.0, 0.0, 0.0))
        alpha = appear * soft._depth_shade(depth)

        wall = []
        radius = DISC_R + 2.0
        segments = 40
        for index in range(segments):
            a0 = index * math.tau / segments
            a1 = (index + 1) * math.tau / segments
            cos0, sin0 = math.cos(a0), math.sin(a0)
            cos1, sin1 = math.cos(a1), math.sin(a1)
            front0 = place((cos0 * radius, sin0 * radius, 0.0))
            front1 = place((cos1 * radius, sin1 * radius, 0.0))
            back1 = place((cos1 * radius, sin1 * radius, DISC_T))
            back0 = place((cos0 * radius, sin0 * radius, DISC_T))
            _quad(wall, front0, front1, back1, back0)

        self._begin_lit(_rgba("#0e0607", 236 / 255.0), alpha=alpha)
        self._draw(self._program_tex, self._vao_tex, self._vbo_tex, wall,
                   TEX_STRIDE, GL_TRIANGLES)
        self._end_lit()

        texture = self._face_texture(soft._disc_face(self._t, value, grow))
        # 角序 tl/tr/br/bl 必须按世界的 +y 在上排，否则盘面会上下颠倒
        corners = [place((-DISC_SRC, DISC_SRC, 0.0)), place((DISC_SRC, DISC_SRC, 0.0)),
                   place((DISC_SRC, -DISC_SRC, 0.0)), place((-DISC_SRC, -DISC_SRC, 0.0))]
        self._draw_texture(texture, corners, QColor(255, 255, 255, int(255 * alpha)), 1.0)

    def _paint_panels(self):
        """右侧三块浮板：错峰入场、上下浮动，按深度从远到近排；正面贴软版纹理。"""
        soft = self._soft
        queue = []
        for index, panel in enumerate(soft._panel_rects()):
            start = PANEL_DELAY + index * 0.16
            k = _smooth(_clamp((self._t - start) / PANEL_DUR))
            if k <= 0.0:
                continue
            bob = 3.2 * math.sin(self._t * 1.05 + index * 1.7)
            rect = panel.translated((1.0 - k) * 42.0, bob)
            front, depth = soft._plane_points(rect)
            queue.append((depth, index, rect, k))

        fronts = []
        for depth, index, rect, opacity in sorted(queue, key=lambda item: -item[0]):
            alpha = opacity * soft._depth_shade(depth)
            corners = self._panel_corners(rect)
            sides = []
            self._panel_sides(sides, corners)
            self._begin_lit(_rgba("#0b0506", 238 / 255.0), alpha=alpha)
            self._draw(self._program_tex, self._vao_tex, self._vbo_tex, sides,
                       TEX_STRIDE, GL_TRIANGLES)
            self._end_lit()
            fronts.append((index, corners, alpha))

        for index, corners, alpha in fronts:
            if index >= len(self._texture_panels):
                continue
            world = [(x, y, 0.0) for x, y in corners]
            self._draw_texture(self._texture_panels[index], world,
                               QColor(255, 255, 255, int(255 * alpha)), 1.0)

    def _panel_corners(self, rect):
        """屏幕矩形 → 盘面世界坐标（不平移、不反向投影）。

        软件版是把盘面上的矩形按当前相机射影投出去的，四角在屏幕上本来就是斜的；
        这里只做坐标轴换算，透视交给 GPU，浮板才会跟着相机一起倾。
        """
        center = self._soft._disc_center()
        return [(point.x() - center.x(), center.y() - point.y())
                for point in (rect.topLeft(), rect.topRight(),
                              rect.bottomRight(), rect.bottomLeft())]

    def _panel_sides(self, out, corners):
        """浮板的四个侧面与背板：厚度靠这几条面撑住，正面留给纹理。"""
        front = [(x, y, 0.0) for x, y in corners]
        back = [(x, y, PANEL_T) for x, y in corners]
        for index in range(4):
            other = (index + 1) % 4
            _quad(out, front[index], front[other], back[other], back[index])
        _quad(out, back[0], back[1], back[2], back[3])

    def _paint_gun(self):
        """左侧悬浮步枪：与启动页同款的粒子点云，竖放、随相机摆动。

        真实 GLB 那把虽然质感好，但这一页其余元素都是粒子与贴图，混在一起很突兀；
        换回点云后整页的笔触才统一。
        """
        appear = _smooth(_clamp((self._t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001:
            return
        model = self._rifle_matrix(appear, scale=POINT_GUN_SCALE)
        self._paint_gun_particles(model, appear)

    def _paint_gun_particles(self, model, appear):
        """把点云按模型矩阵摆进场景：按亮度分三档，每档一次 draw。

        方片在世界上是轴对齐的（不随枪倾），投到屏幕上仍是正的颗粒，跟启动页一致。
        """
        points = getattr(self._soft, "_gun_points", ())
        if not points:
            return
        # 方片半径按世界单位算（本机 1 世界单位≈1px）：给大了密集处会糊成实心块，
        # 只留一颗颗的颗粒感
        size = 1.3
        buckets = ([], [], [])
        for x, y, z, tone in points:
            point = model.map(QVector3D(x, y, z))
            px, py, pz = point.x(), point.y(), point.z()
            target = buckets[2] if tone > 0.62 else (buckets[1] if tone > 0.34 else buckets[0])
            target.extend((
                px - size, py - size, pz, 0.5, 0.5,
                px + size, py - size, pz, 0.5, 0.5,
                px + size, py + size, pz, 0.5, 0.5,
                px - size, py - size, pz, 0.5, 0.5,
                px + size, py + size, pz, 0.5, 0.5,
                px - size, py + size, pz, 0.5, 0.5))
        colors = ((0.52, 0.30, 0.16), (0.74, 0.45, 0.27), (0.90, 0.68, 0.52))
        for verts, color in zip(buckets, colors):
            if not verts:
                continue
            self._begin_lit(color, alpha=0.85 * appear)
            self._draw(self._program_tex, self._vao_tex, self._vbo_tex, verts,
                       TEX_STRIDE, GL_TRIANGLES)
            self._end_lit()

    def _rifle_matrix(self, appear, scale=None):
        """枪的姿态：入场从左侧滑进来、机头略偏，落定后回正，之后只做呼吸摆动。

        矩阵按软版 place 的顺序搭：先抵消镜头倾角，再叠枪自己的俯仰与偏航，最后
        平移到 GUN_X/GUN_Y/GUN_Z。QMatrix4x4 是右乘，写下来的先后就是作用顺序。
        """
        settle = _smooth(_clamp((self._t - 0.55) / 2.0))
        # RIFLE_YAW_BIAS 让默认姿态离开正侧视角：机匣右侧面与顶部导轨同时可见
        yaw = (-1.02 + 0.70 * settle + 0.132 * math.sin(self._t * 0.54) + self._yaw
               + RIFLE_YAW_BIAS)
        pitch = 0.22 - 0.06 * settle + 0.034 * math.sin(self._t * 0.35 + 1.1) + self._pitch
        entry = 1.0 - _ease_out(appear)
        bob = 4.0 * math.sin(self._t * 0.9)

        matrix = QMatrix4x4()
        matrix.translate(GUN_X - entry * 170.0, GUN_Y - bob, GUN_Z)
        matrix.rotate(-math.degrees(self._cam_yaw), 0.0, 1.0, 0.0)
        matrix.rotate(-math.degrees(self._cam_pitch), 1.0, 0.0, 0.0)
        matrix.rotate(math.degrees(pitch), 1.0, 0.0, 0.0)
        # 入场那一下枪口朝里偏一点，落定时回正，比纯平移更有「摆到位」的感觉
        matrix.rotate(math.degrees(yaw + 0.42 * entry), 0.0, 1.0, 0.0)
        # 竖放：导入时已经把枪口转到 +X、上方留给 +Y，所以竖起来是绕 Z 轴（视线
        # 方向）转 +90°，枪口朝上。这一步比 yaw 更靠近顶点，等于「先把枪立正，
        # 再绕竖轴转」——拖动时整枪是立着打转，而不是躺下来翻个身。
        matrix.rotate(90.0, 0.0, 0.0, 1.0)
        matrix.scale(self._rifle_scale if scale is None else scale)
        return matrix

    def _set_material(self, material, alpha):
        """把一份材质摊成 uniform：颜色、金属度、粗糙度、自发光与透明度。"""
        program = self._program_rifle
        loc = self._loc_rifle
        program.setUniformValue(loc["u_base_color"], QVector3D(*material.base_color))
        program.setUniformValue(loc["u_emissive"],
                                QVector3D(*material.emissive) * EMISSIVE_GAIN)
        self._set_float(loc["u_metallic"], material.metallic)
        self._set_float(loc["u_roughness"], material.roughness)
        self._set_float(loc["u_alpha"], alpha)

    def _paint_rifle_model(self, model, appear):
        """逐零件一次 draw call：不透明的先画，玻璃的放到最后混合。"""
        gl = self._gl
        program = self._program_rifle
        loc = self._loc_rifle
        program.bind()
        program.setUniformValue(loc["u_mvp"], self._mvp * model)
        program.setUniformValue(loc["u_model"], model)
        program.setUniformValue(loc["u_view"], self._view)
        program.setUniformValue(loc["u_eye"], self._eye)
        program.setUniformValue(loc["u_key_dir"], self._key_dir)
        program.setUniformValue(loc["u_fill_dir"], self._fill_dir)

        for vao, _vbo, _ebo, count, material in self._rifle_opaque:
            self._set_material(material, appear)
            vao.bind()
            gl.glDrawElements(GL_TRIANGLES, count, GL_UNSIGNED_INT, RIFLE_INDEX_PTR)
            vao.release()

        if self._rifle_glass:
            # 玻璃：不写深度，按 alpha 混到已经画好的枪身上
            gl.glDepthMask(False)
            for vao, _vbo, _ebo, count, material in self._rifle_glass:
                self._set_material(material, appear * GLASS_ALPHA)
                vao.bind()
                gl.glDrawElements(GL_TRIANGLES, count, GL_UNSIGNED_INT, RIFLE_INDEX_PTR)
                vao.release()
            gl.glDepthMask(True)
        program.release()

    def _paint_gun_sparks(self, model, appear):
        """点缀：一小把粒子贴着枪身飘，等枪落定后才显出来，压得很淡。"""
        spark = _smooth(_clamp((self._t - 0.9) / 0.7)) * appear
        if spark <= 0.01 or not self._rifle_specks:
            return
        program = self._program_tex
        loc = self._loc_tex
        self._begin_lit((0.0, 0.0, 0.0), alpha=spark)
        specks = []
        for index, (x, y, z) in enumerate(self._rifle_specks):
            drift = 0.010 * math.sin(self._t * 1.3 + index * 0.7)
            point = model.map(QVector3D(x, y + drift, z))
            size = 0.9 + 0.5 * (0.5 + 0.5 * math.sin(self._t * 2.1 + index))
            px, py, pz = point.x(), point.y(), point.z()
            specks.extend((
                px - size, py - size, pz, 0.5, 0.5, px + size, py - size, pz, 0.5, 0.5,
                px + size, py + size, pz, 0.5, 0.5, px - size, py - size, pz, 0.5, 0.5,
                px + size, py + size, pz, 0.5, 0.5, px - size, py + size, pz, 0.5, 0.5))
        program.setUniformValue(loc["u_tint"],
                                QColor(240, 170, 122, int(255 * spark * 0.22)))
        self._draw(program, self._vao_tex, self._vbo_tex, specks, TEX_STRIDE, GL_TRIANGLES)
        self._end_lit()

    def _begin_lit(self, color, far=None, alpha=1.0, anchor=(0.0, 0.0, 0.0),
                   span=1.0, normal=(0.0, 0.0, -1.0)):
        """几何体的公共状态。

        实心几何走带纹理的那个程序（贴一张 1×1 白纹理，颜色用 tint 下发）：这些面
        本来就只需要纯色，走纹理程序比再开一套逐顶点着色省事，也能直接吃雾。
        """
        program = self._program_tex
        loc = self._loc_tex
        program.bind()
        program.setUniformValue(loc["u_mvp"], self._mvp)
        program.setUniformValue(loc["u_view"], self._view)
        program.setUniformValue(loc["u_fog_color"], self._fog_color)
        program.setUniformValue(loc["u_fog_range"], self._fog_range)
        self._set_float(loc["u_fog_amount"], self._fog_amount)
        program.setUniformValue(loc["u_tint"],
                                QColor(int(color[0] * 255), int(color[1] * 255),
                                       int(color[2] * 255), int(255 * alpha)))
        self._texture_white.bind(0)

    def _end_lit(self):
        self._texture_white.release()

    def _common_uniforms(self, program, loc):
        program.setUniformValue(loc["u_mvp"], self._mvp)
        program.setUniformValue(loc["u_view"], self._view)
        program.setUniformValue(loc["u_fog_color"], self._fog_color)
        program.setUniformValue(loc["u_fog_range"], self._fog_range)
        self._set_float(loc["u_fog_amount"], self._fog_amount)

    def _draw(self, program, vao, vbo, floats, stride, mode):
        if len(floats) < stride * 2:
            return
        data = array("f", floats).tobytes()
        vao.bind()
        vbo.bind()
        vbo.allocate(data, len(data))
        self._gl.glDrawArrays(mode, 0, len(data) // (4 * stride))
        vbo.release()
        vao.release()

    def _draw_texture(self, texture, corners, tint, fog_amount=None):
        uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
        self._draw_quad(texture, corners, uvs, tint, fog_amount)

    def _draw_quad(self, texture, corners, uvs, tint, fog_amount=None):
        """带自定义 uv 的四边形：警示带靠 u 越界 + Repeat 让条纹自己滚。"""
        floats = []
        for index in (0, 1, 2, 0, 2, 3):
            point = corners[index]
            uv = uvs[index]
            floats.extend((point[0], point[1], point[2], uv[0], uv[1]))
        program = self._program_tex
        loc = self._loc_tex
        program.bind()
        self._common_uniforms(program, loc)
        if fog_amount is not None:
            self._set_float(loc["u_fog_amount"], fog_amount)
        program.setUniformValue(loc["u_tint"], tint)
        texture.bind(0)
        self._draw(program, self._vao_tex, self._vbo_tex, floats, TEX_STRIDE, GL_TRIANGLES)
        texture.release()

    # ---------- 圆角遮罩 ----------

    def _paint_overlay(self):
        """只剩四角遮罩：内容全在场景里，这里不再往屏幕上平贴任何东西。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._mask_corners(painter, QRectF(self.rect()))
        painter.end()

    def _mask_corners(self, painter, rect):
        """GL 的帧缓冲是方的：圆角外那四小块补成外壳色，别露出直角。"""
        outer = QPainterPath()
        outer.addRect(rect)
        inner = QPainterPath()
        inner.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillPath(outer.subtracted(inner), QColor(theme.SHELL))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # ---------- 平面元素在场景里的位置 ----------

    @staticmethod
    def _project_point(x, y, z, yaw, pitch):
        """世界坐标 → 相对盘心的 (向右, 向下) 屏幕偏移，与投影矩阵同一套相机。"""
        ca, sa = math.cos(yaw), math.sin(yaw)
        cb, sb = math.cos(pitch), math.sin(pitch)
        x1 = x * ca + z * sa
        z1 = z * ca - x * sa
        y2 = y * cb - z1 * sb
        z2 = z1 * cb + y * sb
        depth = max(CAM_DIST * 0.4, CAM_DIST + z2)
        k = CAM_FOCAL / depth
        return x1 * k, -y2 * k

    def _gun_base_anchor(self):
        """枪底座在软件版里的落点：按稳定机位算，之后跟着场景一起摆。"""
        center = self._soft._disc_center()
        dx, dy = self._project_point(GUN_X, GUN_Y, GUN_Z, CAM_YAW_SET, CAM_PITCH_SET)
        return center.x() + dx, center.y() + dy + 118.0

    def _screen_to_world(self, point, z):
        """屏幕上的一点 → 场景里 z 平面上的世界坐标。

        反解只按稳定机位做一次：位置一旦落在场景里，相机一转这些平面元素就跟着
        盘面一起摆；逐帧反解会把位移抵消掉，等于又贴回屏幕。
        """
        center = self._soft._disc_center()
        ca, sa = math.cos(CAM_YAW_SET), math.sin(CAM_YAW_SET)
        cb, sb = math.cos(CAM_PITCH_SET), math.sin(CAM_PITCH_SET)
        target_x = point.x() - center.x()
        target_y = center.y() - point.y()
        x, y = target_x, target_y
        for _ in range(6):
            x1 = x * ca + z * sa
            z1 = z * ca - x * sa
            y2 = y * cb - z1 * sb
            z2 = z1 * cb + y * sb
            depth = max(CAM_DIST * 0.4, CAM_DIST + z2)
            k = CAM_FOCAL / depth
            x += (target_x - x1 * k) / k
            y += (target_y - y2 * k) / k
        return x, y, z

    def _plane_quad(self, rect, z):
        """屏幕矩形 → z 平面上的四个角（左上、右上、右下、左下）。"""
        corners = (rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft())
        return [self._screen_to_world(point, z) for point in corners]

    def _build_layers(self):
        """平面元素在场景里的位置：尺寸一变就重算，逐帧只做投影。"""
        height = float(self.height())
        band = QRectF(MARGIN, height - 70.0, float(self.width()) - MARGIN * 2.0, 18.0)
        self._hazard_quad = self._plane_quad(band, 0.0)
        self._hazard_span = band.width() / HAZARD_PERIOD
        self._chrome_quads = {key: self._plane_quad(rect, CHROME_Z)
                              for key, rect in self._chrome_rects().items()}
        anchor_x, anchor_y = self._gun_base_anchor()
        self._gun_base_quad = self._plane_quad(
            QRectF(anchor_x - 184.0, anchor_y - 34.0, 368.0, 68.0), GUN_Z + 6.0)
        # 接触阴影要贴在枪身正下方，不是底座环那儿：底座环的落点比枪心低 118px，
        # 以它为基准影子会飘到台面外，看上去像一块独立的黑斑
        gun_y = anchor_y - 118.0
        self._gun_shadow_quad = self._plane_quad(
            QRectF(anchor_x - 212.0, gun_y + 4.0, 424.0, 80.0), GUN_Z + 10.0)

        # 舱壁：一段真圆柱面，相机在筒里看它朝远处收拢。近处几层落在画面外，
        # 最远那层刚好收进画面边缘，所以看到的是隧道尽头的一圈内壁
        self._cockpit_verts = self._tube_vertices()
        # 环形屏比舱壁近、比主体远：整圈刻度落在主体外侧，正好把画面圈起来
        self._screen_quad = self._plane_quad(
            QRectF(-540.0, -360.0, 1080.0, 720.0), COCKPIT_SCREEN_Z)

    @staticmethod
    def _tube_vertices():
        """插入栓内壁的顶点流：32 段 × 4 层圆柱面，位置与 uv 交错排。

        段数取 32：再少看得出来是折面，再多顶点上传的开销不划算。uv 沿角度铺
        8 遍、沿纵深铺 3 遍，贴图上的分块就成了舱壁一圈圈的板缝。
        """
        segments = 32
        layers = (COCKPIT_Z_NEAR, 0.0, 500.0, COCKPIT_Z_FAR)
        radius = COCKPIT_RADIUS
        verts = []
        for li in range(len(layers) - 1):
            z0, z1 = layers[li], layers[li + 1]
            v0 = li / (len(layers) - 1) * 3.0
            v1 = (li + 1) / (len(layers) - 1) * 3.0
            for si in range(segments):
                a0 = si * math.tau / segments
                a1 = (si + 1) * math.tau / segments
                u0 = si / segments * 8.0
                u1 = (si + 1) / segments * 8.0
                x0, y0 = math.cos(a0) * radius, math.sin(a0) * radius
                x1, y1 = math.cos(a1) * radius, math.sin(a1) * radius
                quad = ((x0, y0, z0, u0, v0), (x1, y1, z0, u1, v0),
                        (x1, y1, z1, u1, v1), (x0, y0, z1, u0, v1))
                for index in (0, 1, 2, 0, 2, 3):
                    verts.extend(quad[index])
        return verts

    def _paint_software(self):
        """GL 资源没起来时的兜底：把软件版的绘制顺序原样搬到这个控件里。"""
        self._ensure_built()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        soft = self._soft
        soft._t = self._t
        soft._yaw = self._yaw
        soft._pitch = self._pitch
        soft._model = None
        soft._paint_background(painter, rect, self._t)
        self._update_camera(self._t)
        soft._paint_gun(painter, self._t, 1.0)
        soft._paint_panels(painter, self._t)
        soft._paint_dashboard(painter, rect, self._t)
        soft._paint_hazard(painter, rect, self._t)
        soft._paint_chrome(painter, rect, self._t)
        painter.end()

    # ---------- 镜头前推 ----------

    def paint_push(self, painter, rect, progress):
        """从本页推进到主界面：把本页最后一帧截图推近、淡出，中心炸一团暖光。

        不能像以前那样交给软件版重画：软件版的背景是 2D 烤好的图，跟这里的真
        3D 舱壁与竖放粒子枪差得太远，交接那一瞬间画面会明显跳一下。
        """
        p = _clamp(progress)
        shot = self._push_shot
        if shot is None or shot.isNull():
            try:
                shot = self.grabFramebuffer()
            except RuntimeError:
                shot = None
            self._push_shot = shot
        if shot is None or shot.isNull():
            return

        acc = p ** 1.55
        center = QPointF(rect.center())
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        # 整页一起朝画面中心推近，与启动页那边的运镜同向，两段过渡才连得上
        scale = 1.0 + 2.2 * acc
        painter.setOpacity(1.0 - _smooth(_clamp((p - 0.30) / 0.50)))
        painter.translate(center)
        painter.scale(scale, scale)
        painter.translate(-center)
        painter.drawImage(rect, shot)
        painter.restore()

        # 中心炸开的一团暖光：推近到一半时最亮，把画面交给主界面。压得很淡——
        # 它是盖在已经淡出的新页面上的，太亮会白成一片屏
        bloom = math.sin(_clamp((p - 0.18) / 0.82) * math.pi) ** 1.2
        if bloom > 0.001:
            glow = QRadialGradient(center, 110.0 + 300.0 * p)
            glow.setColorAt(0.0, QColor(255, 214, 190, int(44 * bloom)))
            glow.setColorAt(0.42, QColor(232, 146, 92, int(20 * bloom)))
            glow.setColorAt(1.0, QColor(232, 146, 92, 0))
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawRect(rect)
            painter.restore()
