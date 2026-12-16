"""
app
训练场独立程序（Panda3D，不依赖 Qt）：全屏第一人称射击场，鼠标控制视角，
左键射击，左上角显示当前灵敏度、counts/360、弹速与命中统计。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import configparser
import math
import os
import time
from dataclasses import dataclass

from panda3d.core import Filename, Vec3, WindowProperties
from direct.showbase.ShowBase import ShowBase

from src.core import paths
from src.range.hud import RangeHud
from src.range.render import RangeRenderer
from src.range.scene import CAMERA_POS, RangeScene, ViewModel

# CS 系口径：θ(度) = counts × sens × m_yaw
M_YAW = 0.022
DEFAULT_SENS = 2.0
DEFAULT_BULLET_SPEED = 120.0  # m/s，慢于真实弹速，便于看清飞行时间与提前量
DEFAULT_FOV = 90.0
MOUSE_DELTA_CLAMP = 600


def load_start_sens():
    """从用户配置读上次保存的起点灵敏度；纯 stdlib 读取，不引入 Qt。"""
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
        value = float(parser.get("calibration", "start_sens", fallback="").strip())
    except (OSError, configparser.Error, TypeError, ValueError):
        return DEFAULT_SENS
    return value if math.isfinite(value) and value > 0 else DEFAULT_SENS


def _load_font(loader, filename):
    """加载 Windows 系统字体；Panda3D 的 Filename 需要转成它自己的路径写法。"""
    # 注意大小写：Panda3D 的虚拟文件系统区分大小写，%WINDIR% 常是大写 C://WINDOWS
    for windir in ("C:/Windows", os.environ.get("WINDIR", "C:/Windows")):
        path = os.path.join(windir, "Fonts", filename)
        if not os.path.exists(path):
            continue
        try:
            font = loader.loadFont(str(Filename.fromOsSpecific(path)))
        except Exception:
            continue
        if font is not None and font.isValid():
            return font
    return None


@dataclass
class _PendingShot:
    """已出膛、还在飞行中的子弹；到 resolve_at 才结算命中。"""
    resolve_at: float
    target: object


class RangeApp(ShowBase):
    def __init__(self, sens=None, bullet_speed=DEFAULT_BULLET_SPEED,
                 lock_mouse=True, fov=DEFAULT_FOV):
        super().__init__()
        self.disableMouse()

        self.sens = float(sens) if (sens is not None and sens > 0) else load_start_sens()
        self.bullet_speed = max(float(bullet_speed), 1.0)
        self._lock_enabled = bool(lock_mouse)
        self._t0 = time.perf_counter()
        self._heading = 0.0
        self._pitch = 0.0
        self._recoil = 0.0
        self._last_tick = 0.0
        self._locked = False
        self._center = (0, 0)
        self._skip_mouse = 0

        self._shots = 0
        self._resolved = 0
        self._hits = 0
        self._pending = []

        self._setup_appearance(fov)
        self._setup_fonts()
        self.scene = RangeScene(self.render, self._font_bold, self.loader)
        self.viewmodel = ViewModel(self.camera, self.loader)
        self.scene.update(0.0)
        self.renderer = RangeRenderer(self, self.scene, self.viewmodel)
        self.hud = RangeHud(self, self._font_label, self._font_mono,
                            self._font_ui, self._cjk_ok)
        self._apply_camera()
        self._update_hud()

        self.accept("escape", self._quit)
        self.accept("mouse1", self._shoot)
        self.accept("window-event", self._on_window_event)
        self.taskMgr.add(self._tick, "range-tick")

    # ---------- 初始化 ----------

    def _setup_appearance(self, fov):
        # 距离雾由 render.LIT_FS 计算，这里只设底色与镜头
        self.setBackgroundColor(0.010, 0.012, 0.017, 1.0)
        self.camLens.setFov(fov)
        self.camLens.setNearFar(0.05, 220.0)

    def _setup_fonts(self):
        self._font_mono = _load_font(self.loader, "consola.ttf")
        self._font_bold = _load_font(self.loader, "consolab.ttf") or self._font_mono
        self._font_label = _load_font(self.loader, "bahnschrift.ttf") or self._font_bold
        self._font_ui = _load_font(self.loader, "msyh.ttc")
        self._cjk_ok = self._font_ui is not None

    # ---------- 鼠标与窗口 ----------

    def _lock_mouse(self, force=False):
        if (not force and not self._lock_enabled) or self._locked:
            return
        self._locked = True
        try:
            props = WindowProperties()
            props.setMouseMode(WindowProperties.M_confined)
            props.setCursorHidden(True)
            self.win.requestProperties(props)
            self._center = (self.win.getXSize() // 2, self.win.getYSize() // 2)
            self.win.movePointer(0, self._center[0], self._center[1])
            self._skip_mouse = 2
        except Exception:
            self._locked = False

    def release_mouse(self):
        """恢复系统光标与普通鼠标模式；退出或失焦时都必须走到这里。"""
        self._locked = False
        try:
            props = WindowProperties()
            props.setMouseMode(WindowProperties.M_absolute)
            props.setCursorHidden(False)
            self.win.requestProperties(props)
        except Exception:
            pass

    def _on_window_event(self, win):
        if win != self.win:
            return
        props = win.getProperties()
        active = (bool(props.getOpen()) and bool(props.getForeground())
                  and not bool(props.getMinimized()))
        if active and self._lock_enabled and not self._locked:
            self._lock_mouse()
        elif not active and self._locked:
            self.release_mouse()

    def _poll_mouse(self):
        if not self._locked:
            return
        center_x, center_y = self._center
        if self._skip_mouse > 0:
            self.win.movePointer(0, center_x, center_y)
            self._skip_mouse -= 1
            return
        pointer = self.win.getPointer(0)
        dx = pointer.getX() - center_x
        dy = pointer.getY() - center_y
        if dx == 0 and dy == 0:
            return
        self.win.movePointer(0, center_x, center_y)

        dx = max(-MOUSE_DELTA_CLAMP, min(MOUSE_DELTA_CLAMP, dx))
        dy = max(-MOUSE_DELTA_CLAMP, min(MOUSE_DELTA_CLAMP, dy))
        step = self.sens * M_YAW
        self._heading -= dx * step
        self._pitch -= dy * step
        while self._heading > 180.0:
            self._heading -= 360.0
        while self._heading < -180.0:
            self._heading += 360.0
        self._pitch = max(-85.0, min(85.0, self._pitch))
        self._apply_camera()

    def _apply_camera(self):
        self.camera.setPos(CAMERA_POS)
        self.camera.setHpr(self._heading, self._pitch + self._recoil, 0.0)

    # ---------- 射击 ----------

    def _shoot(self):
        if self._lock_enabled and not self._locked:
            return
        now = time.perf_counter() - self._t0
        matrix = self.camera.getMat(self.render)
        forward = Vec3(matrix.xformVec(Vec3(0.0, 1.0, 0.0)))
        right = Vec3(matrix.xformVec(Vec3(1.0, 0.0, 0.0)))
        up = Vec3(matrix.xformVec(Vec3(0.0, 0.0, 1.0)))
        forward.normalize()
        right.normalize()
        up.normalize()

        origin = CAMERA_POS
        target, end, flight = self.scene.hit_test(
            origin, forward, now, self.bullet_speed)
        duration = max(flight, 0.001)
        # 弹道从视线右下方一点出发，收敛到准星指向的弹着点；
        # 起点放远一些，避免近处偏移在透视下被放大成横跨半屏的线
        start = Vec3(
            origin[0] + forward[0] * 1.2 + right[0] * 0.07 - up[0] * 0.05,
            origin[1] + forward[1] * 1.2 + right[1] * 0.07 - up[1] * 0.05,
            origin[2] + forward[2] * 1.2 + right[2] * 0.07 - up[2] * 0.05,
        )
        self.scene.spawn_tracer(start, end, now, duration)
        self._pending.append(_PendingShot(now + duration, target))
        self._shots += 1
        self.viewmodel.fire(now)
        self._recoil = min(self._recoil + 1.3, 3.4)
        self._apply_camera()

    def _resolve_shots(self, now):
        if not self._pending:
            return
        remaining = []
        for shot in self._pending:
            if now >= shot.resolve_at:
                self._resolved += 1
                if shot.target is not None:
                    self._hits += 1
                    shot.target.flash(now)
                    self.hud.hit_feedback(now)
            else:
                remaining.append(shot)
        self._pending = remaining

    # ---------- 主循环 ----------

    def _tick(self, task):
        if (self._lock_enabled and not self._locked and
                self.win.getProperties().getForeground()):
            self._lock_mouse()
        self._poll_mouse()

        now = time.perf_counter() - self._t0
        dt = max(0.0, min(0.25, now - self._last_tick))
        self._last_tick = now
        if self._recoil > 0.0:
            self._recoil = max(0.0, self._recoil - dt * 11.0)
            self._apply_camera()
        self.scene.update(now)
        self._resolve_shots(now)
        self.viewmodel.update(now)
        self.renderer.update(now)
        self.hud.update(now)
        self._update_hud()
        return task.cont

    def _update_hud(self):
        counts = 360.0 / (self.sens * M_YAW)
        self.hud.set_stats(self.sens, counts, self.bullet_speed,
                           self._shots, self._hits, self._resolved)

    def _quit(self):
        self._lock_enabled = False
        self.release_mouse()
        self.userExit()
