"""
app
训练场独立程序（Panda3D，不依赖 Qt）：全屏第一人称射击场，鼠标控制视角。
三种模式：
- free（自由训练）：固定靶、移动靶与掩体，左键射击，左上角显示灵敏度、
  counts/360、弹速与命中统计；
- click（点小球）：先选 15 / 35 / 50 颗小球，再用当前灵敏度逐颗击破，
  统计命中率、子弹消耗与灵敏度表现适配度；
- track（跟枪）：先选 20 / 40 / 60 秒，用当前灵敏度跟随移动目标，
  统计在靶率、平均偏差与脱靶次数。两种检验模式共用标定的方格房间，
  射击特效沿用第一人称手枪的枪口焰、后坐力与弹道光带。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import configparser
import math
import os
import time
from dataclasses import dataclass

from panda3d.core import Filename, Vec3, WindowProperties
from direct.showbase.ShowBase import ShowBase

from src.calib.games import by_key
from src.calib.render import CalibRenderer
from src.core import paths, record_store
from src.range.click_hud import ClickHud
from src.range.click_scene import ClickScene, click_ball_position
from src.range.clicker import (BALL_ANGLE_RADIUS, CLICK_TIERS,
                               DEFAULT_CLICK_COUNT, ClickSession)
from src.range.hud import RangeHud
from src.range.render import RangeRenderer
from src.range.scene import CAMERA_POS, RangeScene, ViewModel
from src.range.strings import text as range_text
from src.range.track_hud import TrackHud
from src.range.tracker import (DEFAULT_TRACK_DURATION, TRACK_RADIUS,
                               TRACK_TIERS, TrackSession)
from src.scene_menu import (SENS_MAX, SENS_MIN, SENS_STEP_BUTTON,
                            SENS_STEP_WHEEL, PauseMenu)

# 视角换算：θ(度) = counts × sens × yaw（yaw 取所选游戏档案）
DEFAULT_SENS = 2.0
DEFAULT_BULLET_SPEED = 120.0  # m/s，慢于真实弹速，便于看清飞行时间与提前量
DEFAULT_FOV = 90.0
MOUSE_DELTA_CLAMP = 600
MODES = ("free", "click", "track")
# 点小球最后一颗命中后，等弹道飞到球位再弹出汇总，留一点命中反馈时间
CLICK_FINISH_HOLD = 0.16


def load_start_sens():
    """从用户配置读上次保存的起点灵敏度；纯 stdlib 读取，不引入 Qt。"""
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
        value = float(parser.get("calibration", "start_sens", fallback="").strip())
    except (OSError, configparser.Error, TypeError, ValueError):
        return DEFAULT_SENS
    return value if math.isfinite(value) and value > 0 else DEFAULT_SENS


def load_start_game():
    """从用户配置读上次选的标定分类；不引入 settings（它会拉起 Qt）。"""
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
        return parser.get("calibration", "game", fallback="").strip()
    except (OSError, configparser.Error):
        return ""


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
                 lock_mouse=True, fov=DEFAULT_FOV, mode="free",
                 lang="zh_CN", click_count=DEFAULT_CLICK_COUNT, game=None,
                 track_duration=DEFAULT_TRACK_DURATION):
        super().__init__()
        self.disableMouse()

        self.mode = mode if mode in MODES else "free"
        self._lang = lang
        # 分类口径与标定一致：自由训练与点小球都按所选游戏的 yaw 换算视角
        self.game = by_key(game or load_start_game())
        self.yaw = self.game.yaw
        self.sens = float(sens) if (sens is not None and sens > 0) else load_start_sens()
        self.bullet_speed = max(float(bullet_speed), 1.0)
        self._lock_enabled = bool(lock_mouse)
        self._t0 = time.perf_counter()
        self._paused_at = None
        self._paused_total = 0.0
        self._menu_open = False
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

        # 点小球：click_setup（选数量）→ click（击破中）
        # → click_finish（最后一发的弹道收尾）→ summary（结果汇总）
        # 跟枪：track_setup（选时长）→ track（跟随中）→ summary（结果汇总）
        if self.mode == "click":
            self._stage = "click_setup"
        elif self.mode == "track":
            self._stage = "track_setup"
        else:
            self._stage = ""
        self._click_total = (click_count if click_count in CLICK_TIERS
                             else DEFAULT_CLICK_COUNT)
        self._track_duration = (track_duration if track_duration in TRACK_TIERS
                                else DEFAULT_TRACK_DURATION)
        self.click_session = None
        self.click_summary = None
        self._click_finish_at = None
        self.track_session = None
        self.track_summary = None
        self._pending_bursts = []
        self._record_saved = False

        self._setup_appearance(fov)
        self._setup_fonts()
        if self._lang == "zh_CN" and not self._cjk_ok:
            self._lang = "en_US"
        self.viewmodel = ViewModel(self.camera, self.loader)
        self.hud = None
        self.mode_hud = None
        if self.mode == "free":
            self.scene = RangeScene(self.render, self._font_bold, self.loader)
            self.scene.update(0.0)
            self.renderer = RangeRenderer(self, self.scene, self.viewmodel)
            self.hud = RangeHud(self, self._font_label, self._font_mono,
                                self._font_ui, self._cjk_ok, self._lang,
                                game=self.game.name)
        else:
            # 点小球与跟枪共用标定的方格房间，不是自由训练的靶场大厅
            self.scene = ClickScene(self.render, self.loader)
            self.scene.update(0.0)
            self.renderer = CalibRenderer(self, self.viewmodel)
            if self.mode == "click":
                self.mode_hud = ClickHud(self, self._font_label,
                                         self._font_mono, self._font_ui,
                                         self._cjk_ok, self._lang, self.sens,
                                         yaw=self.yaw, game=self.game.name)
            else:
                self.mode_hud = TrackHud(self, self._font_label,
                                         self._font_mono, self._font_ui,
                                         self._cjk_ok, self._lang, self.sens,
                                         yaw=self.yaw, game=self.game.name)

        self.pause_menu = PauseMenu(
            self, self._font_label, self._font_ui,
            lambda key, **kw: range_text(self._lang, key, **kw),
            sens=self.sens,
            counts=360.0 / (self.sens * self.yaw))
        self._apply_camera()
        if self.mode == "free":
            self._update_hud()

        self.accept("escape", self._on_escape)
        if self.mode == "free":
            self.accept("mouse1", self._shoot)
        else:
            self.accept("mouse1", self._on_click)
            self.accept("enter", self._on_enter)
            self.accept("mouse3", self._on_right_click)
        self.accept("wheel_up", self._on_wheel, [1])
        self.accept("wheel_down", self._on_wheel, [-1])
        self.accept("arrow_right", self._on_sens_key, [1])
        self.accept("arrow_left", self._on_sens_key, [-1])
        self.accept("window-event", self._on_window_event)
        self.taskMgr.add(self._tick, "range-tick")

        if self.mode == "click":
            self._enter_click_setup()
        elif self.mode == "track":
            self._enter_track_setup()

    # ---------- 初始化 ----------

    def _now(self):
        # 菜单打开时暂停时钟：点小球时长 / 弹道结算不会把菜单时间算进去
        if self._paused_at is not None:
            return self._paused_at - self._t0 - self._paused_total
        return time.perf_counter() - self._t0 - self._paused_total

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

    def _should_lock_mouse(self):
        """当前阶段是否该把鼠标锁进第一人称视角。"""
        if not self._lock_enabled:
            return False
        if self.mode == "free":
            return True
        if self.mode == "click":
            return self._stage in ("click", "click_finish")
        return self._stage == "track"

    def _on_window_event(self, win):
        if win != self.win:
            return
        props = win.getProperties()
        active = (bool(props.getOpen()) and bool(props.getForeground())
                  and not bool(props.getMinimized()))
        wants_lock = (self._should_lock_mouse() and not self._menu_open)
        if active and not self._locked and wants_lock:
            self._lock_mouse()
        elif not active and self._locked:
            self.release_mouse()

    def _poll_mouse(self):
        """把指针锁在窗口中心并返回这一帧的鼠标增量（counts）。"""
        if not self._locked:
            return 0.0, 0.0
        center_x, center_y = self._center
        if self._skip_mouse > 0:
            self.win.movePointer(0, center_x, center_y)
            self._skip_mouse -= 1
            return 0.0, 0.0
        pointer = self.win.getPointer(0)
        dx = pointer.getX() - center_x
        dy = pointer.getY() - center_y
        if dx == 0 and dy == 0:
            return 0.0, 0.0
        self.win.movePointer(0, center_x, center_y)

        dx = max(-MOUSE_DELTA_CLAMP, min(MOUSE_DELTA_CLAMP, dx))
        dy = max(-MOUSE_DELTA_CLAMP, min(MOUSE_DELTA_CLAMP, dy))
        step = self.sens * self.yaw
        self._heading -= dx * step
        self._pitch -= dy * step
        while self._heading > 180.0:
            self._heading -= 360.0
        while self._heading < -180.0:
            self._heading += 360.0
        self._pitch = max(-85.0, min(85.0, self._pitch))
        self._apply_camera()
        return float(dx), float(dy)

    def _apply_camera(self):
        self.camera.setPos(CAMERA_POS)
        self.camera.setHpr(self._heading, self._pitch + self._recoil, 0.0)

    def _mouse_pos(self):
        """系统光标位置转到 aspect2d 坐标（与面板按钮同一坐标系）。"""
        watcher = self.mouseWatcherNode
        if watcher is None or not watcher.hasMouse():
            return None, None
        aspect = self.getAspectRatio()
        return float(watcher.getMouseX()) * aspect, float(watcher.getMouseY())

    # ---------- 自由训练：射击 ----------

    def _shoot(self):
        if self._menu_click():
            return
        if self._lock_enabled and not self._locked:
            return
        now = self._now()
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
        start = self._tracer_start(origin, forward, right, up)
        self.scene.spawn_tracer(start, end, now, duration)
        self._pending.append(_PendingShot(now + duration, target))
        self._shots += 1
        self.viewmodel.fire(now)
        self._recoil = min(self._recoil + 1.3, 3.4)
        self._apply_camera()

    @staticmethod
    def _tracer_start(origin, forward, right, up):
        """弹道起点：从视线右下方一点出发，收敛到准星指向的弹着点。

        起点放远一些，避免近处偏移在透视下被放大成横跨半屏的线。
        """
        return Vec3(
            origin[0] + forward[0] * 1.2 + right[0] * 0.07 - up[0] * 0.05,
            origin[1] + forward[1] * 1.2 + right[1] * 0.07 - up[1] * 0.05,
            origin[2] + forward[2] * 1.2 + right[2] * 0.07 - up[2] * 0.05,
        )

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

    # ---------- 点小球：阶段流转 ----------

    def _enter_click_setup(self):
        """选小球数量：释放鼠标与光标，重置视角并隐藏小球。"""
        self._stage = "click_setup"
        self._click_finish_at = None
        self.release_mouse()
        self._heading = 0.0
        self._pitch = 0.0
        self._recoil = 0.0
        self._apply_camera()
        self._pending_bursts = []
        self.click_session = None
        self.click_summary = None
        self._record_saved = False
        self.scene.hide_click_ball()
        self.scene.set_click_ball_hot(False)
        self.mode_hud.set_crosshair_hot(False)
        self.mode_hud.show_setup(self._click_total, self.sens)

    def _choose_click_count(self, count):
        if self._stage != "click_setup" or count not in CLICK_TIERS:
            return
        if count == self._click_total:
            return
        self._click_total = count
        self.mode_hud.select_setup(count)

    def _begin_click_run(self):
        """点击“开始”：锁定鼠标，用当前灵敏度进入点小球。"""
        if self._stage != "click_setup":
            return
        self._stage = "click"
        self.mode_hud.hide_setup()
        self._heading = 0.0
        self._pitch = 0.0
        self._recoil = 0.0
        self._apply_camera()
        self.click_session = ClickSession(self._click_total, self.sens,
                                          yaw=self.yaw, game=self.game.key)
        ball = self.click_session.start(self._now(), 0.0, 0.0)
        self.scene.place_click_ball(ball.yaw, ball.pitch)
        self.mode_hud.start_run(self._click_total, self.sens,
                                 self.bullet_speed,
                                 360.0 / (self.sens * self.yaw))
        if self._lock_enabled:
            self._lock_mouse()

    def _click_shoot(self):
        """点小球阶段左键开枪：结算命中，并复用自由训练的枪口焰 / 后坐 / 弹道光带。"""
        session = self.click_session
        if (self._stage != "click" or session is None
                or session.state != "running"):
            return
        if self._lock_enabled and not self._locked:
            return
        now = self._now()
        t = now
        prev_ball = session.ball
        event = session.shoot(now, self._heading, self._pitch)
        if event is None:
            return
        hit = event in ("hit", "done")

        # 与自由训练一致的相机射线，用于脱靶弹道方向与弹道起点
        matrix = self.camera.getMat(self.render)
        forward = Vec3(matrix.xformVec(Vec3(0.0, 1.0, 0.0)))
        right = Vec3(matrix.xformVec(Vec3(1.0, 0.0, 0.0)))
        up = Vec3(matrix.xformVec(Vec3(0.0, 0.0, 1.0)))
        forward.normalize()
        right.normalize()
        up.normalize()
        origin = CAMERA_POS
        if hit and prev_ball is not None:
            end = click_ball_position(prev_ball.yaw, prev_ball.pitch)
        else:
            end = self.scene.ray_end(origin, forward)
        distance = (end - origin).length()
        duration = max(distance / self.bullet_speed, 0.001)
        start = self._tracer_start(origin, forward, right, up)
        self.scene.spawn_tracer(start, end, now, duration)

        # 枪口焰 + 后坐
        self.viewmodel.fire(t)
        self._recoil = min(self._recoil + 1.3, 3.4)
        self._apply_camera()

        counts = 360.0 / (session.sens * self.yaw)
        self.mode_hud.shot(hit, session, counts)
        if hit:
            self._pending_bursts.append((now + duration, Vec3(end)))
            self.mode_hud.hit_feedback(t)
            if event == "done":
                self.scene.hide_click_ball()
                self.click_summary = session.summary
                self._stage = "click_finish"
                self._click_finish_at = now + duration + CLICK_FINISH_HOLD
            else:
                ball = session.ball
                if ball is not None:
                    self.scene.place_click_ball(ball.yaw, ball.pitch)
                    self.scene.pulse_click_ball(t)

    def _enter_click_summary(self):
        """全部击破：释放鼠标，展示点小球结果与重试 / 退出按钮。"""
        self._stage = "summary"
        self.release_mouse()
        self.scene.set_click_ball_hot(False)
        self.mode_hud.set_crosshair_hot(False)
        summary = self.click_summary or (self.click_session.summary
                                         if self.click_session else None)
        if summary is not None:
            self.mode_hud.show_summary(summary)
            self._save_click_record(summary)

    # ---------- 跟枪：阶段流转 ----------

    def _enter_track_setup(self):
        """选跟枪时长：释放鼠标与光标，重置视角并隐藏目标球。"""
        self._stage = "track_setup"
        self.release_mouse()
        self._heading = 0.0
        self._pitch = 0.0
        self._recoil = 0.0
        self._apply_camera()
        self._pending_bursts = []
        self.track_session = None
        self.track_summary = None
        self._record_saved = False
        self.scene.hide_click_ball()
        self.scene.set_click_ball_hot(False)
        self.mode_hud.set_crosshair_hot(False)
        self.mode_hud.show_setup(self._track_duration, self.sens)

    def _choose_track_duration(self, duration):
        if self._stage != "track_setup" or duration not in TRACK_TIERS:
            return
        if duration == self._track_duration:
            return
        self._track_duration = duration
        self.mode_hud.select_setup(duration)

    def _begin_track_run(self):
        """点击“开始”：锁定鼠标，用当前灵敏度进入跟枪。"""
        if self._stage != "track_setup":
            return
        self._stage = "track"
        self.mode_hud.hide_setup()
        self._heading = 0.0
        self._pitch = 0.0
        self._recoil = 0.0
        self._apply_camera()
        self.track_session = TrackSession(self._track_duration, self.sens,
                                          yaw=self.yaw, game=self.game.key)
        yaw, pitch = self.track_session.start(self._now())
        self.scene.place_click_ball(yaw, pitch)
        self.mode_hud.start_run(self._track_duration, self.sens,
                                360.0 / (self.sens * self.yaw))
        if self._lock_enabled:
            self._lock_mouse()

    def _enter_track_summary(self):
        """时长结束：释放鼠标，展示跟枪结果并记录。"""
        self._stage = "summary"
        self.release_mouse()
        self.scene.hide_click_ball()
        self.scene.set_click_ball_hot(False)
        self.mode_hud.set_crosshair_hot(False)
        summary = self.track_summary or (self.track_session.summary
                                         if self.track_session else None)
        if summary is not None:
            self.mode_hud.show_summary(summary)
            self._save_track_record(summary)

    # ---------- 训练记录 ----------

    def _save_click_record(self, summary):
        """一轮点小球打完，把完整汇总（灵敏度、命中、节奏等）记入 data。"""
        if summary is None or self._record_saved:
            return
        self._record_saved = True
        record_store.add_record("click", summary.as_dict())

    def _save_track_record(self, summary):
        """一轮跟枪结束，把完整汇总（灵敏度、在靶率、偏差等）记入 data。"""
        if summary is None or self._record_saved:
            return
        self._record_saved = True
        record_store.add_record("track", summary.as_dict())

    def _save_free_record(self):
        """自由训练退出时记一场；至少开过一枪才记，避免空场占位。"""
        if self._record_saved or self._shots <= 0:
            return
        self._record_saved = True
        shots = self._shots
        hits = self._hits
        record_store.add_record("range", {
            "sens": round(self.sens, 4),
            "game": self.game.key,
            "counts360": round(360.0 / (self.sens * self.yaw), 2),
            "bullet_speed": round(self.bullet_speed, 1),
            "shots": shots,
            "hits": hits,
            "accuracy": round(hits / shots, 4),
            "duration": round(self._now(), 1),
        })

    def on_exit(self):
        """退出前收尾：补记当前模式的记录（若有），恢复系统鼠标。可重复调用。"""
        if self.mode == "free":
            self._save_free_record()
        self._lock_enabled = False
        self.release_mouse()

    # ---------- 点小球：输入事件 ----------

    def _on_click(self):
        if self._menu_click():
            return
        if self._stage == "click_setup":
            x, z = self._mouse_pos()
            hit = self.mode_hud.hit_setup(x, z)
            if hit == "start":
                self._begin_click_run()
            elif hit in CLICK_TIERS:
                self._choose_click_count(hit)
        elif self._stage == "click":
            self._click_shoot()
        elif self._stage == "track_setup":
            x, z = self._mouse_pos()
            hit = self.mode_hud.hit_setup(x, z)
            if hit == "start":
                self._begin_track_run()
            elif hit in TRACK_TIERS:
                self._choose_track_duration(hit)
        elif self._stage == "summary":
            x, z = self._mouse_pos()
            kind = self.mode_hud.hit_button(x, z)
            if kind == "retry":
                if self.mode == "click":
                    self._enter_click_setup()
                else:
                    self._enter_track_setup()
            elif kind == "exit":
                self._quit()

    def _on_enter(self):
        if self._menu_open:
            self._close_menu()
            return
        if self._stage == "click_setup":
            self._begin_click_run()
        elif self._stage == "track_setup":
            self._begin_track_run()
        elif self._stage == "summary" and self.mode_hud.has_button("retry"):
            if self.mode == "click":
                self._enter_click_setup()
            else:
                self._enter_track_setup()

    def _on_right_click(self):
        if self._menu_open:
            return
        if self._stage == "summary":
            self._quit()

    def _on_escape(self):
        self._toggle_menu()

    # ---------- Esc 菜单 ----------

    def _toggle_menu(self):
        if self._menu_open:
            self._close_menu()
        else:
            self._open_menu()

    def _set_crosshair_visible(self, visible):
        if self.mode == "free":
            self.hud.set_crosshair_visible(visible)
        else:
            self.mode_hud.set_crosshair_visible(visible)

    def _open_menu(self):
        if self._menu_open:
            return
        self._menu_open = True
        self._paused_at = time.perf_counter()
        self.release_mouse()
        self._set_crosshair_visible(False)
        self.pause_menu.show()

    def _close_menu(self):
        if not self._menu_open:
            return
        now = time.perf_counter()
        if self._paused_at is not None:
            self._paused_total += now - self._paused_at
            self._paused_at = None
        self._menu_open = False
        self.pause_menu.hide()
        self._set_crosshair_visible(True)
        if self._should_lock_mouse():
            self._lock_mouse()

    def _menu_click(self):
        """菜单打开时吞掉点击并处理按钮；返回是否已消费这次点击。"""
        if not self._menu_open:
            return False
        x, z = self._mouse_pos()
        hit = self.pause_menu.hit(x, z)
        if hit == "resume":
            self._close_menu()
        elif hit == "exit":
            self._quit()
        elif hit == "sens_down":
            self._adjust_sens(-1, SENS_STEP_BUTTON)
        elif hit == "sens_up":
            self._adjust_sens(1, SENS_STEP_BUTTON)
        return True

    def _on_wheel(self, direction):
        if self._menu_open:
            self._adjust_sens(direction, SENS_STEP_WHEEL)

    def _on_sens_key(self, direction):
        if self._menu_open:
            self._adjust_sens(direction, SENS_STEP_BUTTON)

    def _adjust_sens(self, direction, step):
        """菜单暂停时调灵敏度：按钮 / 左右方向键粗调，滚轮细调。"""
        if not self._menu_open:
            return
        value = round(self.sens + direction * step, 2)
        value = max(SENS_MIN, min(SENS_MAX, value))
        if abs(value - self.sens) < 1e-9:
            return
        self.sens = value
        self.pause_menu.set_sens(value, 360.0 / (value * self.yaw))
        if self.mode == "free":
            self._update_hud()
            return
        if self.mode == "click":
            if (self.click_session is not None
                    and self._stage in ("click", "click_finish")):
                self.click_session.sens = value
        elif (self.track_session is not None and self._stage == "track"):
            self.track_session.sens = value
        if self.mode_hud is not None:
            self.mode_hud.update_sens(value)

    def _update_menu_hover(self):
        x, z = self._mouse_pos()
        self.pause_menu.set_hover(self.pause_menu.hit(x, z))

    # ---------- 主循环 ----------

    def _tick(self, task):
        if self.mode != "free":
            return self._tick_mode(task)
        if self._menu_open:
            self._update_menu_hover()
            return task.cont
        if (self._should_lock_mouse() and not self._locked and
                self.win.getProperties().getForeground()):
            self._lock_mouse()
        self._poll_mouse()

        now = self._now()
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

    def _tick_mode(self, task):
        if self._menu_open:
            self._update_menu_hover()
            return task.cont
        stage = self._stage
        if (self._should_lock_mouse() and not self._locked
                and self.win.getProperties().getForeground()):
            self._lock_mouse()
        dx, dy = self._poll_mouse()

        now = self._now()
        dt = max(0.0, min(0.25, now - self._last_tick))
        self._last_tick = now
        if self._recoil > 0.0:
            self._recoil = max(0.0, self._recoil - dt * 11.0)
            self._apply_camera()
        t = now

        hot = False
        if stage == "click":
            session = self.click_session
            if session is not None and session.state == "running":
                session.tick(now, self._heading, self._pitch, dx, dy)
                error = session.aim_error(self._heading, self._pitch)
                hot = bool(error is not None and error <= BALL_ANGLE_RADIUS)
        elif stage == "click_finish":
            if (self._click_finish_at is not None
                    and now >= self._click_finish_at):
                self._click_finish_at = None
                self._enter_click_summary()
                stage = self._stage
        elif stage == "track":
            session = self.track_session
            if session is not None and session.state == "running":
                was_on = session.on_target
                event = session.tick(now, self._heading, self._pitch)
                if event == "done":
                    self.track_summary = session.summary
                    self._enter_track_summary()
                    stage = self._stage
                else:
                    error = session.aim_error(self._heading, self._pitch, now)
                    hot = bool(error is not None and error <= TRACK_RADIUS)
                    if hot and was_on is False:
                        self.mode_hud.hit_feedback(t)
                    yaw, pitch = session.target_at(now)
                    self.scene.move_click_ball(yaw, pitch)
                    elapsed = session.elapsed
                    ratio = (session.on_time / elapsed if elapsed > 0.0
                             else 0.0)
                    avg = (session.error_sum / elapsed if elapsed > 0.0
                           else 0.0)
                    self.mode_hud.set_progress(
                        elapsed, session.duration, ratio, avg,
                        session.breaks, hot, session.duration - elapsed)

        # 命中爆闪按弹道飞行时间延后出现，和自由训练的命中结算节奏一致
        if self._pending_bursts:
            remaining = []
            for when, pos in self._pending_bursts:
                if now >= when:
                    self.scene.spawn_burst(pos, t)
                else:
                    remaining.append((when, pos))
            self._pending_bursts = remaining

        self.scene.set_click_ball_hot(hot)
        self.mode_hud.set_crosshair_hot(hot)

        if stage in ("click_setup", "track_setup"):
            mx, mz = self._mouse_pos()
            self.mode_hud.set_setup_hover(self.mode_hud.hit_setup(mx, mz))
            self.mode_hud.update_setup(t)
        elif stage == "summary":
            mx, mz = self._mouse_pos()
            self.mode_hud.set_hover(self.mode_hud.hit_button(mx, mz))

        self.scene.update(now)
        self.viewmodel.update(now)
        self.renderer.update()
        self.mode_hud.update(t)
        return task.cont

    def _update_hud(self):
        counts = 360.0 / (self.sens * self.yaw)
        self.hud.set_stats(self.sens, counts, self.bullet_speed,
                           self._shots, self._hits, self._resolved)

    def _quit(self):
        self.on_exit()
        self.userExit()
