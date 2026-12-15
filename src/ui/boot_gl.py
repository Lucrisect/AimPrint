"""
boot_gl
开机自检页的 GPU 版：构图、时间轴与交互沿用软件版，只把渲染交给 OpenGL。

圆盘、浮板与枪械按同一台相机摆进世界空间：侧壁与厚度是真几何，盘面与浮板正面
是软件版烤出来的纹理，透视由投影矩阵给出。相机公式、进度曲线、文案与警示带全部
复用 boot_view，避免两份实现慢慢走样；底部警示带、页眉页脚与跳过提示仍是平面元素，
用 QPainter 压在 GL 帧上。

GL 上下文或着色器不可用时抛 BootGLError，由调用方回退到软件版 BootView。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
from array import array

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QMatrix4x4, QOffscreenSurface,
                           QOpenGLContext, QPainter, QPainterPath, QSurfaceFormat,
                           QVector2D, QVector3D, QVector4D)
from PySide6.QtOpenGL import (QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram,
                              QOpenGLTexture, QOpenGLVertexArrayObject)
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from src.ui import theme
from src.ui.boot_view import (BG_IN, CAM_DIST, CAM_FOCAL, DISC_IN, DISC_R, DISC_SRC,
                              DISC_T, DURATION, GUN_IN, GUN_X, GUN_Y, GUN_Z,
                              PANEL_DELAY, PANEL_DUR, PANEL_T, SKIP_TO,
                              STEP, BootView, _clamp, _ease_out, _smooth)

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
GL_FLOAT = 0x1406

LIT_STRIDE = 3           # 位置 3
TEX_STRIDE = 5           # 位置 3 + 纹理坐标 2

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
        programs = (_compile(_VS_LIT, _FS_LIT), _compile(_VS_TEX, _FS_TEX))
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
        self._loc_lit = {}
        self._loc_tex = {}
        self._gl = None
        self._gl_ready = False
        self._gl_broken = False
        self._gl_info = ""
        self._vao_lit = self._vbo_lit = None
        self._vao_tex = self._vbo_tex = None
        self._texture_backdrop = None
        self._texture_grid = None
        self._texture_panels = []
        self._texture_face = None
        self._texture_white = None
        self._textures_dirty = True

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
            self._loc_lit = self._locations(self._program_lit, (
                "u_mvp", "u_view", "u_fog_color", "u_fog_range", "u_fog_amount",
                "u_alpha", "u_light", "u_ambient", "u_diffuse", "u_color",
                "u_color_far", "u_anchor", "u_span", "u_normal"))
            self._loc_tex = self._locations(self._program_tex, (
                "u_mvp", "u_view", "u_fog_color", "u_fog_range", "u_fog_amount",
                "u_tint", "u_tex"))
            self._vao_lit, self._vbo_lit = self._make_layout(
                self._program_lit, ((0, 3, 0),), LIT_STRIDE)
            self._vao_tex, self._vbo_tex = self._make_layout(
                self._program_tex, ((0, 3, 0), (1, 2, 12)), TEX_STRIDE)

            self._program_lit.bind()
            self._program_lit.setUniformValue(self._loc_lit["u_light"],
                                              QVector3D(-0.35, 0.45, -0.82))
            self._program_lit.setUniformValue(self._loc_lit["u_ambient"], 0.58)
            self._program_lit.setUniformValue(self._loc_lit["u_diffuse"], 0.52)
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

    def _make_texture(self, image):
        texture = QOpenGLTexture(image, QOpenGLTexture.MipMapGeneration.DontGenerateMipMaps)
        texture.setMinificationFilter(QOpenGLTexture.Filter.Linear)
        texture.setMagnificationFilter(QOpenGLTexture.Filter.Linear)
        texture.setWrapMode(QOpenGLTexture.WrapMode.ClampToEdge)
        return texture

    def _ensure_textures(self):
        """底图与浮板正面是静态的，只在尺寸变化时重建；盘面逐帧刷新。"""
        if not self._textures_dirty or not self._gl_ready:
            return
        self._textures_dirty = False
        if self._texture_backdrop is not None:
            self._texture_backdrop.destroy()
        if self._texture_grid is not None:
            self._texture_grid.destroy()
        for texture in self._texture_panels:
            texture.destroy()
        self._texture_backdrop = self._make_texture(self._backdrop_image())
        self._texture_grid = self._make_texture(self._grid_image())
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

    def _backdrop_image(self):
        """底图直接沿用软件版烤好的那张，网格另外走一层，方便按时间调暗。"""
        pixmap = self._soft._backdrop
        image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        return image

    def _grid_image(self):
        """网格单独烤一张透明底图：颜色照抄软件版，亮度交给 tint 的 alpha 逐帧控制。"""
        pixmap = self._soft._backdrop
        image = QImage(pixmap.size(), QImage.Format.Format_RGBA8888)
        image.fill(Qt.GlobalColor.transparent)
        dpr = max(1.0, pixmap.devicePixelRatio())
        painter = QPainter(image)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.setPen(QColor(192, 57, 43, 255))
        step = int(56 * dpr)
        for x in range(step, image.width(), step):
            painter.drawLine(x, 0, x, image.height())
        for y in range(step, image.height(), step):
            painter.drawLine(0, y, image.width(), y)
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
            for name in ("_texture_backdrop", "_texture_grid",
                         "_texture_face", "_texture_white"):
                texture = getattr(self, name)
                if texture is not None:
                    texture.destroy()
                    setattr(self, name, None)
            for texture in self._texture_panels:
                texture.destroy()
            self._texture_panels = []
            for obj in (self._vao_lit, self._vbo_lit, self._vao_tex, self._vbo_tex):
                if obj is not None:
                    obj.destroy()
            self._vao_lit = self._vbo_lit = self._vao_tex = self._vbo_tex = None
            for program in (self._program_lit, self._program_tex):
                if program is not None:
                    program.removeAllShaders()
            self._program_lit = self._program_tex = None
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

        # 背景层是整屏贴图，绝不能写深度：否则后面所有几何都被它挡在深度测试外
        gl.glDisable(GL_DEPTH_TEST)
        gl.glDepthMask(False)
        self._paint_backdrop()

        gl.glEnable(GL_DEPTH_TEST)
        gl.glDepthMask(True)
        self._paint_disc()
        self._paint_panels()
        # 枪改为启动页同款粒子版，在 _paint_overlay 里用 QPainter 画在最上层

    def _paint_backdrop(self):
        """底图与网格各贴一层，随进度轻微推近，与软版的背景层等价。"""
        if self._texture_backdrop is None:
            return
        fade = _smooth(_clamp((self._t - BG_IN[0]) / (BG_IN[1] - BG_IN[0])))
        zoom = 1.0 + 0.05 * _smooth(_clamp(self._t / DURATION))
        self._draw_screen(self._texture_backdrop, zoom,
                          QColor(255, 255, 255, int(255 * fade)))
        # 网格的亮度与软版一致：开场 13/255，之后按 exp 衰减到约 6/255
        grid_fade = fade * (0.45 + 0.55 * math.exp(-max(0.0, self._t - 0.6)))
        alpha = int(round(13 * grid_fade))
        if alpha > 0:
            self._draw_screen(self._texture_grid, zoom, QColor(255, 255, 255, alpha))

    def _draw_screen(self, texture, zoom, tint):
        """整屏贴图：位置直接给 NDC，MV 取单位矩阵，深度雾与这一层无关。"""
        if texture is None:
            return
        program = self._program_tex
        loc = self._loc_tex
        program.bind()
        program.setUniformValue(loc["u_mvp"], QMatrix4x4())
        program.setUniformValue(loc["u_view"], QMatrix4x4())
        program.setUniformValue(loc["u_fog_amount"], 0.0)
        program.setUniformValue(loc["u_tint"], tint)
        texture.bind(0)
        corners = ((-zoom, zoom), (zoom, zoom), (zoom, -zoom), (-zoom, -zoom))
        floats = []
        for index, uv in ((0, (0.0, 0.0)), (1, (1.0, 0.0)), (2, (1.0, 1.0)),
                          (0, (0.0, 0.0)), (2, (1.0, 1.0)), (3, (0.0, 1.0))):
            point = corners[index]
            floats.extend((point[0], point[1], 0.0, uv[0], uv[1]))
        self._draw(program, self._vao_tex, self._vbo_tex, floats, TEX_STRIDE, GL_TRIANGLES)
        texture.release()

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
        program.setUniformValue(loc["u_fog_amount"], self._fog_amount)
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
        program.setUniformValue(loc["u_fog_amount"], self._fog_amount)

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
        floats = []
        uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
        for index in (0, 1, 2, 0, 2, 3):
            point = corners[index]
            uv = uvs[index]
            floats.extend((point[0], point[1], point[2], uv[0], uv[1]))
        program = self._program_tex
        loc = self._loc_tex
        program.bind()
        self._common_uniforms(program, loc)
        if fog_amount is not None:
            program.setUniformValue(loc["u_fog_amount"], fog_amount)
        program.setUniformValue(loc["u_tint"], tint)
        texture.bind(0)
        self._draw(program, self._vao_tex, self._vbo_tex, floats, TEX_STRIDE, GL_TRIANGLES)
        texture.release()

    # ---------- 平面叠加 ----------

    def _paint_overlay(self):
        """警示带、页眉页脚、跳过提示与枪的底座：这一层保持平面，交给 QPainter。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setClipPath(clip)

        self._paint_gun_base(painter)
        # 粒子枪：与启动页同款，叠层里直接调软件版的粒子绘制
        self._soft._paint_gun_particles(painter, self._t, 1.0)
        self._soft._paint_hazard(painter, rect, self._t)
        self._soft._paint_chrome(painter, rect, self._t)
        painter.setClipping(False)
        self._mask_corners(painter, rect)
        painter.end()

    def _paint_gun_base(self, painter):
        """枪的底座与漂浮微粒：纯平面装饰，跟着锚点的投影走。"""
        soft = self._soft
        appear = _smooth(_clamp((self._t - GUN_IN[0]) / (GUN_IN[1] - GUN_IN[0])))
        if appear <= 0.001 or not soft._specks:
            return
        bob = 4.0 * math.sin(self._t * 0.9)
        anchor_x, anchor_y, depth = self._project_world(GUN_X, GUN_Y, GUN_Z)
        base_y = anchor_y + bob + 118.0
        painter.setOpacity(appear * soft._depth_shade(depth))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(192, 57, 43, 90))
        painter.drawEllipse(QPointF(anchor_x, base_y), 172.0, 24.0)
        painter.setPen(QColor(228, 87, 63, 52))
        for index in range(24):
            angle = index * math.tau / 24.0
            inner = 158.0 + (10.0 if index % 3 == 0 else 5.0)
            painter.drawLine(
                QPointF(anchor_x + math.cos(angle) * inner,
                        base_y + math.sin(angle) * inner * 0.14),
                QPointF(anchor_x + math.cos(angle) * 176.0,
                        base_y + math.sin(angle) * 176.0 * 0.14))
        painter.setPen(Qt.PenStyle.NoPen)
        for ox, oy, phase, speed, size in soft._specks:
            lift = math.sin(self._t * speed + phase) * 4.0
            painter.setBrush(QColor(232, 138, 102, int(
                255 * appear * 0.5 * (0.18 + 0.42 * (0.5 + 0.5 * math.sin(
                    self._t * speed + phase))))))
            painter.drawEllipse(QPointF(anchor_x + ox, base_y + oy + lift), size, size)
        painter.setOpacity(1.0)

    def _mask_corners(self, painter, rect):
        """GL 的帧缓冲是方的：圆角外那四小块补成外壳色，别露出直角。"""
        outer = QPainterPath()
        outer.addRect(rect)
        inner = QPainterPath()
        inner.addRoundedRect(rect, theme.RADIUS, theme.RADIUS)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillPath(outer.subtracted(inner), QColor(theme.SHELL))
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _project_world(self, x, y, z):
        """世界坐标 → 屏幕，与 _build_matrices 的相机同一套公式，给平面叠加层用。"""
        center = self._soft._disc_center()
        ca, sa = math.cos(self._cam_yaw), math.sin(self._cam_yaw)
        cb, sb = math.cos(self._cam_pitch), math.sin(self._cam_pitch)
        x1 = x * ca + z * sa
        z1 = z * ca - x * sa
        y2 = y * cb - z1 * sb
        z2 = z1 * cb + y * sb
        depth = CAM_DIST + z2
        k = CAM_FOCAL / depth
        return center.x() + x1 * k, center.y() - y2 * k, depth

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
