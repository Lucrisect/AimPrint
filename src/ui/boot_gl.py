"""
boot_gl
开机自检页的 GPU 版：构图、时间轴与交互沿用软件版，只把渲染交给 OpenGL。

圆盘、浮板与枪械按同一台相机摆进世界空间：侧壁与厚度是真几何，盘面与浮板正面
是软件版烤出来的纹理。背景、警示带、页眉页脚与枪底座也都在场景里：背景是一块全屏
四边形，涡流、雾团、网格与暗角全由片元着色器的 value noise 生成；其余平面元素先在
软件版里烤成带透明通道的贴图，再贴到同一台相机下的四边形上，随视角一起倾斜。
整页只剩窗口四角的圆角遮罩还走 QPainter。

GL 上下文或着色器不可用时抛 BootGLError，由调用方回退到软件版 BootView。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
from array import array

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QMatrix4x4, QOffscreenSurface,
                           QOpenGLContext, QPainter, QPainterPath, QPen, QPolygonF,
                           QSurfaceFormat, QVector2D, QVector3D)
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram,
                              QOpenGLTexture, QOpenGLVertexArrayObject)
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from src.ui import theme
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
GL_LINES = 0x0001
GL_POINTS = 0x0000
GL_FLOAT = 0x1406

LIT_STRIDE = 3           # 位置 3
TEX_STRIDE = 5           # 位置 3 + 纹理坐标 2

# 枪在软版里走的是它自己的一套透视（FOCAL/DIST 把米压到屏幕上），
# 换到世界空间只要把这段放大比折算成一个常数即可。
GUN_WORLD = GUN_SCALE * FOCAL / DIST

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
# 不用 raymarching：三次 fbm 采样就够，整屏一帧的代价远低于几何本身。
_FS_SCREEN = """
#version 330 core
in vec2 v_uv;
uniform vec2 u_cam;        // (相机 yaw, pitch)，背景据此做视差
uniform vec2 u_res;        // 画面尺寸，扫描线的行距用
uniform vec2 u_cells;      // 网格格数：画面尺寸 / 56，与软件版同格
uniform float u_aspect;
uniform float u_time;
uniform float u_fade;      // 雾团的淡入，对应软件版 BG_IN
uniform float u_grid;      // 网格亮度系数，对应软件版那条 exp 衰减曲线
out vec4 frag_color;

float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
}

float value_noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm2(vec2 p) {
    float total = 0.0;
    float amp = 0.62;
    for (int i = 0; i < 2; i++) {
        total += amp * value_noise(p);
        p = p * 2.07 + vec2(11.3, 4.7);
        amp *= 0.55;
    }
    return total;
}

float fbm3(vec2 p) {
    float total = 0.0;
    float amp = 0.58;
    for (int i = 0; i < 3; i++) {
        total += amp * value_noise(p);
        p = p * 2.03 + vec2(13.7, 7.1);
        amp *= 0.55;
    }
    return total;
}

void main() {
    vec2 uv = v_uv - 0.5;
    // 按高度等比：旋涡不会被拉成椭圆
    vec2 p = uv * vec2(u_aspect, 1.0);
    // 视差：背景在无穷远，位移比盘面小，但能看出它在跟着相机走
    vec2 q = p + vec2(-u_cam.x * 0.16, u_cam.y * 0.10);

    float r = length(q) + 0.001;
    float angle = atan(q.y, q.x);
    // 旋涡：角度方向加扰动、半径方向拉长，慢慢转；中心那一点渐隐，别留针尖
    float swirl = fbm3(vec2(angle * 2.4 + r * 5.0 + u_time * 0.05,
                            r * 4.5 - u_time * 0.08));
    swirl *= smoothstep(0.02, 0.22, r);
    // 雾团：中频，团块尺度约百来像素；再叠一层低频做浓淡
    float cloud = fbm3(q * 5.0 + vec2(swirl * 0.9, -swirl * 0.7)
                       + vec2(u_time * 0.014, -u_time * 0.020));
    float haze = fbm2(q * 1.7 + vec2(21.7, 9.3) + u_time * 0.006);

    vec3 deep = vec3(16.0, 6.0, 7.0) / 255.0;
    vec3 red = vec3(192.0, 57.0, 43.0) / 255.0;
    vec3 warm = vec3(230.0, 122.0, 92.0) / 255.0;

    vec3 color = deep;
    // 中段红光：盘心始终是画面最亮的地方
    float glow = exp(-length(q * vec2(1.0, 1.45)) * 2.2);
    color += red * glow * 0.13;
    float fog = smoothstep(0.40, 0.95, cloud * 0.78 + swirl * 0.34);
    color += red * fog * 0.10;
    color += warm * pow(fog, 3.0) * 0.04;
    color += red * smoothstep(0.45, 0.92, haze) * 0.04;

    color = mix(deep, color, u_fade);

    // 网格：56px 一格，亮度交给 u_grid（软版 13/255 × 衰减曲线）
    vec2 cell = v_uv * u_cells;
    vec2 edge = abs(fract(cell + 0.5) - 0.5);
    vec2 aa = max(fwidth(cell), vec2(0.0001));
    float line = max(1.0 - smoothstep(0.0, aa.x, edge.x),
                     1.0 - smoothstep(0.0, aa.y, edge.y));
    color = mix(color, red, line * (13.0 / 255.0) * u_grid);

    float vignette = smoothstep(0.40, 1.02, length(uv * vec2(1.03, 1.0)));
    color *= 1.0 - 0.66 * vignette;
    // 扫描线：隔三行压一点，仪表屏的质感
    color *= 0.96 + 0.04 * sin(v_uv.y * u_res.y * 2.0944);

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

    steps 按矩阵乘法的先后给出 `[(轴, 弧度)]`，所以圆盘的一次侧转、枪把相机倾角
    反折进模型的多段串联都走这一条；顶点与法线共用同一份三角函数。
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
                    _compile(_VS_SCREEN, _FS_SCREEN))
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
        self._program_screen = None
        self._loc_lit = {}
        self._loc_tex = {}
        self._loc_screen = {}
        self._gl = None
        self._gl_ready = False
        self._gl_broken = False
        self._gl_info = ""
        self._vao_lit = self._vbo_lit = None
        self._vao_tex = self._vbo_tex = None
        self._vao_screen = self._vbo_screen = None
        self._texture_hazard = None
        self._texture_gun_base = None
        self._texture_chrome = {}
        self._texture_panels = []
        self._texture_face = None
        self._texture_white = None
        self._textures_dirty = True

        # 这些四边形在场景里的世界坐标：建尺寸时按稳定机位反解一次，之后跟着相机动
        self._hazard_quad = []
        self._hazard_span = 1.0
        self._chrome_quads = {}
        self._gun_base_quad = []

        self._view = QMatrix4x4()
        self._mvp = QMatrix4x4()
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
        self._clock.restart()
        self._last = 0.0
        self._timer.start(int(STEP * 1000))
        self.setFocus()

    def _tick(self):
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
                self.finished.emit()
                return
        self.update()

    # ---------- 交互 ----------

    def _skip(self):
        if self._t < SKIP_TO:
            self._t = SKIP_TO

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
            self._program_screen = _compile(_VS_SCREEN, _FS_SCREEN)
            self._loc_lit = self._locations(self._program_lit, (
                "u_mvp", "u_view", "u_fog_color", "u_fog_range", "u_fog_amount",
                "u_alpha", "u_light", "u_ambient", "u_diffuse", "u_color",
                "u_color_far", "u_anchor", "u_span", "u_normal"))
            self._loc_tex = self._locations(self._program_tex, (
                "u_mvp", "u_view", "u_fog_color", "u_fog_range", "u_fog_amount",
                "u_tint", "u_tex"))
            self._loc_screen = self._locations(self._program_screen, (
                "u_cam", "u_res", "u_cells", "u_aspect", "u_time", "u_fade", "u_grid"))
            self._vao_lit, self._vbo_lit = self._make_layout(
                self._program_lit, ((0, 3, 0),), LIT_STRIDE)
            self._vao_tex, self._vbo_tex = self._make_layout(
                self._program_tex, ((0, 3, 0), (1, 2, 12)), TEX_STRIDE)
            self._vao_screen, self._vbo_screen = self._make_layout(
                self._program_screen, ((0, 2, 0),), 2)

            self._program_lit.bind()
            self._program_lit.setUniformValue(self._loc_lit["u_light"],
                                              QVector3D(-0.35, 0.45, -0.82))
            self._set_float(self._loc_lit["u_ambient"], 0.58)
            self._set_float(self._loc_lit["u_diffuse"], 0.52)
            self._program_lit.release()
            self._program_tex.bind()
            self._program_tex.setUniformValue(self._loc_tex["u_tex"], 0)
            self._program_tex.release()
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
        for texture in self._texture_chrome.values():
            texture.destroy()
        for texture in self._texture_panels:
            texture.destroy()
        # 警示带靠 u 越界滚动，必须 Repeat，否则条纹到边上就截断
        self._texture_hazard = self._make_texture(
            self._hazard_image(), QOpenGLTexture.WrapMode.Repeat)
        self._texture_gun_base = self._gun_base_image()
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
        image.fill(QColor(12, 4, 5, 240))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(scale, scale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(122, 29, 20, 190))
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
        painter.setPen(QPen(QColor(74, 23, 18, 235), 1.0))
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
            painter.setPen(QColor(192, 57, 43, 90))
            painter.drawEllipse(QPointF(anchor_x, anchor_y), 172.0, 24.0)
            painter.setPen(QColor(228, 87, 63, 52))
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
                painter.setBrush(QColor(232, 138, 102, int(
                    255 * 0.5 * (0.18 + 0.42 * (0.5 + 0.5 * math.sin(
                        2.0 * speed + phase))))))
                painter.drawEllipse(QPointF(anchor_x + ox, anchor_y + oy + lift),
                                    size, size)

        return self._make_texture(self._bake_layer(rect, paint))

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
            for name in ("_texture_face", "_texture_white",
                         "_texture_hazard", "_texture_gun_base"):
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
            for program in (self._program_lit, self._program_tex, self._program_screen):
                if program is not None:
                    try:
                        program.removeAllShaders()
                    except RuntimeError:
                        pass
            self._program_lit = self._program_tex = self._program_screen = None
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

    def _paint_scene(self):
        gl = self._gl
        gl.glDisable(GL_CULL_FACE)
        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        gl.glEnable(GL_MULTISAMPLE)
        # QPainter 上一帧可能把深度写掩码留在关闭状态，清屏前必须先打开，
        # 否则深度缓冲根本不会被清，后面的几何会被上一帧的残值挡掉
        gl.glDepthMask(True)
        gl.glClearColor(16.0 / 255.0, 6.0 / 255.0, 7.0 / 255.0, 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        # 背景是程序化的全屏四边形，不写深度：否则后面所有几何都被它挡在深度测试外
        gl.glDisable(GL_DEPTH_TEST)
        gl.glDepthMask(False)
        self._paint_background()

        gl.glEnable(GL_DEPTH_TEST)
        gl.glDepthMask(True)
        self._paint_disc()
        self._paint_panels()
        self._paint_gun()

        # 贴图层都是薄片：深度测试照做（会被前面的几何挡住），但不写深度
        gl.glDepthMask(False)
        self._paint_hazard()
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
        """左侧悬浮枪械：启动页同款粒子点云，按自转与拖动在 3D 里重新投影。"""
        soft = self._soft
        points = soft._gun_points
        appear = _smooth(_clamp((self._t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if not points or appear <= 0.001:
            return

        bob = 4.0 * math.sin(self._t * 0.9)
        settle = _smooth(_clamp((self._t - 0.55) / 2.0))
        # 姿态与软件版同一组角度：落定后只小幅摆动，不再整圈自转
        yaw = -1.02 + 0.70 * settle + 0.132 * math.sin(self._t * 0.54) + self._yaw
        pitch = 0.22 - 0.06 * settle + 0.034 * math.sin(self._t * 0.35 + 1.1) + self._pitch
        # 相机倾角是叠进软版模型旋转里的：这里用 Ry(-yaw)·Rx(-pitch) 把它折掉
        place, _facing = _xform(
            (("y", -self._cam_yaw), ("x", -self._cam_pitch), ("x", pitch), ("y", yaw)),
            GUN_WORLD,
            (GUN_X - (1.0 - _ease_out(appear)) * 160.0, GUN_Y - bob, GUN_Z))

        # 拼装感：粒子从左往右亮出来。这台机器不导出 glPointSize，
        # 所以每个粒子画成一小片朝向相机的方片，尺寸按世界单位给。
        reveal_x = -0.95 + 2.0 * _ease_out(appear)
        near, far = [], []
        for x, y, z, _tone in points:
            if x > reveal_x:
                continue
            wx, wy, wz = place((x, y, z))
            target = near if wz <= GUN_Z else far
            target.append((wx, wy, wz))

        def specks(batch, size):
            verts = []
            for wx, wy, wz in batch:
                x0, x1 = wx - size, wx + size
                y0, y1 = wy - size, wy + size
                verts.extend((
                    x0, y0, wz, 0.5, 0.5, x1, y0, wz, 0.5, 0.5, x1, y1, wz, 0.5, 0.5,
                    x0, y0, wz, 0.5, 0.5, x1, y1, wz, 0.5, 0.5, x0, y1, wz, 0.5, 0.5))
            return verts

        halo = specks(near, 2.4) + specks(far, 2.2)
        program = self._program_tex
        loc = self._loc_tex
        self._begin_lit((0.0, 0.0, 0.0), alpha=appear)
        # 一层红晕 + 远近两档暖色粒子，叠出软件版那点全息发光
        program.setUniformValue(loc["u_tint"], QColor(192, 57, 43, int(255 * appear * 0.22)))
        if halo:
            self._draw(program, self._vao_tex, self._vbo_tex, halo, TEX_STRIDE, GL_TRIANGLES)
        warm = specks(near, 1.3)
        program.setUniformValue(loc["u_tint"], QColor(240, 168, 120, int(255 * appear * 0.95)))
        if warm:
            self._draw(program, self._vao_tex, self._vbo_tex, warm, TEX_STRIDE, GL_TRIANGLES)
        cool = specks(far, 1.1)
        program.setUniformValue(loc["u_tint"], QColor(181, 82, 58, int(255 * appear * 0.9)))
        if cool:
            self._draw(program, self._vao_tex, self._vbo_tex, cool, TEX_STRIDE, GL_TRIANGLES)
        self._end_lit()

    def _begin_lit(self, color, far=None, alpha=1.0, anchor=(0.0, 0.0, 0.0),
                   span=1.0, normal=(0.0, 0.0, -1.0)):
        """几何体的公共状态。

        实心几何走带纹理的那个程序（贴一张 1×1 白纹理，颜色用 tint 下发）：这台机器
        上 PySide6 只能把 location 0 的顶点属性真正接到着色器，逐顶点色与法线属性
        取不到值，硬走逐顶点着色会整块消失。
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
        """过渡交给软件版重绘：两边构图本来就一致，这 0.8 秒里看不出来。"""
        self._sync_soft()
        self._soft.paint_push(painter, rect, progress)
