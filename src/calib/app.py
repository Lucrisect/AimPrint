"""
app
标定引导独立程序（Panda3D，不依赖 Qt）：全屏第一人称方格场景，
锁定鼠标按当前灵敏度转视角，跟随引导在左右两球之间甩动并停住，
12 轮后给出偏差方向、建议灵敏度/DPI 与离散度。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import os
import time

from panda3d.core import Filename, Vec3, WindowProperties
from direct.showbase.ShowBase import ShowBase

from src.calib.games import by_key
from src.calib.hud import CalibHud
from src.calib.render import CalibRenderer
from src.calib.scene import CalibScene
from src.calib.session import (BALL_ANGLE_RADIUS, DEFAULT_PRESET, M_YAW,
                               PRESETS, CalibrationSession)
from src.calib.strings import text as tr_text
from src.core import calib_store, record_store
from src.range.scene import CAMERA_POS, ViewModel
from src.scene_menu import PauseMenu

DEFAULT_SENS = 2.0
DEFAULT_FOV = 90.0
MOUSE_DELTA_CLAMP = 600
PITCH_LIMIT = 25.0
SUCCESS_HOLD = 1.0


def _load_font(loader, filename):
    """加载 Windows 系统字体；Panda3D 的虚拟文件系统区分大小写。"""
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


class CalibApp(ShowBase):
    def __init__(self, sens=None, dpi=None, lang="zh_CN",
                 lock_mouse=True, fov=DEFAULT_FOV, preset=None, game=None):
        super().__init__()
        self.disableMouse()

        self.sens = float(sens) if (sens is not None and sens > 0) else DEFAULT_SENS
        self.dpi = float(dpi) if (dpi is not None and dpi > 0) else None
        # 分类口径：主界面选的是哪个游戏，视角换算就按它的 yaw 走
        self.game = by_key(game)
        self.yaw = self.game.yaw
        self._lang = lang
        self._lock_enabled = bool(lock_mouse)
        self._t0 = time.perf_counter()
        self._paused_at = None
        self._paused_total = 0.0
        self._menu_open = False
        self._heading = 0.0
        self._pitch = 0.0
        self._locked = False
        self._center = (0, 0)
        self._skip_mouse = 0
        self._resolved = False
        self._finish_at = None
        # 汇总页出现即记一条标定记录（applied=False）；点“设为标定值”后原位改成 True
        self._summary_recorded = False
        self._summary_record_id = None
        # 先停在准备首页选择判定档位，点“开始标定”后才锁定鼠标进入第一轮
        self._stage = "setup"
        self.preset = preset if preset in PRESETS else DEFAULT_PRESET

        self._setup_appearance(fov)
        self._setup_fonts()
        if self._lang == "zh_CN" and not self._cjk_ok:
            self._lang = "en_US"

        self.scene = CalibScene(self.render, self.loader)
        self.viewmodel = ViewModel(self.camera, self.loader)
        self.renderer = CalibRenderer(self, self.viewmodel)
        self.session = CalibrationSession(self.sens, self.dpi,
                                          preset=self.preset, yaw=self.yaw,
                                          game=self.game.key)
        self.hud = CalibHud(self, self._font_label, self._font_mono,
                            self._font_ui, self._lang,
                            self.sens, self.dpi, self.session.total_rounds,
                            yaw=self.yaw, game=self.game.name)
        self.pause_menu = PauseMenu(
            self, self._font_label, self._font_ui,
            lambda key: tr_text(self._lang, key))

        self.accept("escape", self._on_escape)
        self.accept("enter", self._on_enter)
        self.accept("mouse1", self._on_click)
        self.accept("mouse3", self._on_right_click)
        self.accept("window-event", self._on_window_event)
        self.taskMgr.add(self._tick, "calib-tick")
        self._enter_setup()

    # ---------- 初始化 ----------

    def _now(self):
        # 菜单打开时暂停时钟：会话里的超时 / 停留判定不会把菜单时间算进去
        if self._paused_at is not None:
            return self._paused_at - self._paused_total
        return time.perf_counter() - self._paused_total

    def _enter_setup(self):
        """准备首页：鼠标保持可见，先摆好第一轮的两个球作为背景。"""
        self._apply_camera()
        plan = self.session.plan_for(0)
        self.scene.place_round(plan.direction, plan.angle, plan.distance,
                          plan.height)
        self.hud.show_setup(self.preset)

    def _start_session(self):
        self._stage = "run"
        self.hud.hide_setup()
        now = self._now()
        self._heading = 0.0
        self._pitch = 0.0
        self._apply_camera()
        plan = self.session.start(now, 0.0, 0.0)
        self.scene.place_round(plan.direction, plan.angle, plan.distance,
                          plan.height)
        self.hud.start_round(plan, 0, self.session.total_rounds,
                             self.session.sens)
        if self._lock_enabled:
            self._lock_mouse()

    def _choose_preset(self, preset):
        """首页切换判定档位。"""
        if self._stage != "setup" or preset not in PRESETS:
            return
        if preset == self.preset:
            return
        self.preset = preset
        self.session.set_preset(preset)
        self.hud.select_setup(preset)

    def _begin_calibration(self):
        """首页点击“开始标定”：记住档位并进入第一轮。"""
        if self._stage != "setup":
            return
        try:
            from src.calib.launch import save_preset
            save_preset(self.preset)
        except Exception:
            pass
        self._start_session()

    def _setup_appearance(self, fov):
        self.setBackgroundColor(0.010, 0.012, 0.018, 1.0)
        self.camLens.setFov(fov)
        self.camLens.setNearFar(0.05, 90.0)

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
        if (active and self._lock_enabled and not self._locked
                and not self._menu_open and self._stage != "setup"
                and self.session.state != "done"):
            self._lock_mouse()
        elif not active and self._locked:
            self.release_mouse()

    def _poll_mouse(self):
        """把系统指针留在窗口中心，返回这一帧的相对鼠标增量（counts）。"""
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
        return float(dx), float(dy)

    def _apply_camera(self):
        self.camera.setPos(CAMERA_POS)
        self.camera.setHpr(self._heading, self._pitch, 0.0)

    # ---------- 输入事件 ----------

    def _mouse_pos(self):
        """系统光标位置转到 aspect2d 坐标（与汇总页按钮同一坐标系）。"""
        watcher = self.mouseWatcherNode
        if watcher is None or not watcher.hasMouse():
            return None, None
        aspect = self.getAspectRatio()
        return float(watcher.getMouseX()) * aspect, float(watcher.getMouseY())

    def _on_click(self):
        if self._menu_click():
            return
        if self._stage == "setup":
            x, z = self._mouse_pos()
            hit = self.hud.hit_setup(x, z)
            if hit == "start":
                self._begin_calibration()
            elif hit in PRESETS:
                self._choose_preset(hit)
            return
        if self.session.state != "done" or self._finish_at is not None:
            return
        x, z = self._mouse_pos()
        kind = self.hud.hit_button(x, z)
        if kind == "apply":
            self._apply_and_quit()
        elif kind == "exit":
            self._quit()

    def _on_enter(self):
        if self._menu_open:
            self._close_menu()
            return
        if self._stage == "setup":
            self._begin_calibration()
        elif self.session.state == "done" and self.hud.has_button("apply"):
            self._apply_and_quit()

    def _on_right_click(self):
        if self._menu_open:
            return
        if self.session.state == "done":
            self._quit()

    def _on_escape(self):
        self._toggle_menu()

    # ---------- Esc 菜单 ----------

    def _toggle_menu(self):
        if self._menu_open:
            self._close_menu()
        else:
            self._open_menu()

    def _open_menu(self):
        if self._menu_open:
            return
        self._menu_open = True
        self._paused_at = time.perf_counter()
        self.release_mouse()
        self.hud.set_crosshair_visible(False)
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
        self.hud.set_crosshair_visible(True)
        if (self._lock_enabled and self._stage != "setup"
                and self.session.state != "done"):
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
        return True

    def _update_menu_hover(self):
        x, z = self._mouse_pos()
        self.pause_menu.set_hover(self.pause_menu.hit(x, z))

    def _apply_and_quit(self):
        """汇总页确认：把建议值写为标定值，显示成功约 1 秒后退出。"""
        if (self.session.state != "done" or self._resolved
                or self._finish_at is not None):
            return
        if not self._save_result(self.session.summary):
            self.hud.show_save_failed()
            return
        self._resolved = True
        self._finish_at = self._now() + SUCCESS_HOLD
        self.hud.show_success()

    def _quit(self):
        self._lock_enabled = False
        self.release_mouse()
        self.userExit()

    # ---------- 投影 ----------

    def _project_x(self, world_pos):
        """世界坐标投影到 aspect2d 的 x 坐标；用于把引导箭头放在两球中间。"""
        local = self.cam.getRelativePoint(self.render, world_pos)
        if local[1] <= 0.05:
            return 0.0
        half = math.radians(self.camLens.getHfov() * 0.5)
        ndc = local[0] / (local[1] * math.tan(half))
        return max(-1.0, min(1.0, ndc)) * self.getAspectRatio()

    # ---------- 主循环 ----------

    def _tick(self, task):
        if self._menu_open:
            self._update_menu_hover()
            return task.cont
        if (self._lock_enabled and not self._locked
                and self._stage != "setup"
                and self.session.state != "done"
                and self.win.getProperties().getForeground()):
            self._lock_mouse()
        dx, dy = self._poll_mouse()
        accepting = self.session.accepts_input
        if accepting and (dx != 0.0 or dy != 0.0):
            # 用当前生效的灵敏度换算视角：每组结束后可能已被调整
            step = self.session.sens * self.session.yaw
            self._heading -= dx * step
            self._pitch -= dy * step
            self._pitch = max(-PITCH_LIMIT, min(PITCH_LIMIT, self._pitch))
            self._apply_camera()

        now = self._now()
        if self._finish_at is not None and now >= self._finish_at:
            self._finish_at = None
            self._quit()
            return task.done
        event = self.session.tick(now, self._heading, self._pitch,
                                  dx if accepting else 0.0,
                                  dy if accepting else 0.0)
        if event == "new_round":
            self._heading = 0.0
            self._pitch = 0.0
            self._apply_camera()
            plan = self.session.plan
            self.scene.place_round(plan.direction, plan.angle, plan.distance,
                          plan.height)
            self.hud.start_round(plan, self.session.round_index,
                                 self.session.total_rounds, self.session.sens)
        elif event == "round_end":
            self.scene.flash(now - self._t0)
            self.hud.show_feedback(self.session)
        elif event == "done":
            # 汇总页释放鼠标，交给用户用光标点击按钮；确认/退出后退出
            self.release_mouse()
            self.hud.show_summary(self.session.summary)
            self.scene.set_hot(False)
            self.hud.set_crosshair_hot(False)
            # 不设置也先记下来，点“设为标定值”后再把这条改成已应用
            if not self._summary_recorded:
                self._summary_recorded = True
                self._record_summary(False)

        if self.session.state == "tracking":
            self.hud.set_tracking()
        if self.session.state == "done" and self._finish_at is None:
            mx, mz = self._mouse_pos()
            self.hud.set_hover(self.hud.hit_button(mx, mz))

        live = self.session.live_error(self._heading, self._pitch)
        hot = bool(live is not None and live[2] <= self.session.ball_angle_radius)
        self.scene.set_hot(hot)
        self.hud.set_crosshair_hot(hot)

        t = now - self._t0
        if self._stage == "setup":
            mx, mz = self._mouse_pos()
            self.hud.set_setup_hover(self.hud.hit_setup(mx, mz))
            self.hud.update_setup(t)
        self.scene.update(t)
        self.viewmodel.update(t)
        self.renderer.update()
        visible = self.session.state == "waiting"
        plan = self.session.plan
        self.hud.update_arrow(t, self._project_x(self.scene.midpoint()),
                              plan.direction if plan else 1, visible)
        return task.cont

    def _save_result(self, summary):
        payload = summary.as_dict()
        payload["applied"] = True
        try:
            calib_store.save_result(payload)
        except OSError as error:
            print(f"[calib] 保存标定结果失败：{error}")
            return False
        # 标定值写入成功后，把汇总页那条记录原位标成已应用（失败则补记一条）
        self._record_summary(True)
        return True

    def _record_summary(self, applied):
        """写/更新本次标定的训练记录；完整汇总照存，applied 标明是否设为标定值。"""
        summary = self.session.summary
        if summary is None:
            return None
        payload = summary.as_dict()
        payload["applied"] = bool(applied)
        if (self._summary_record_id is not None
                and record_store.update_record(self._summary_record_id, payload)):
            return self._summary_record_id
        record = record_store.add_record("calibration", payload)
        if record is None:
            return None
        self._summary_record_id = record.get("id")
        return self._summary_record_id
