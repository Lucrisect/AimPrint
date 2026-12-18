"""
app
标定引导独立程序（Panda3D，不依赖 Qt）：全屏第一人称方格场景，
锁定鼠标按当前灵敏度转视角，跟随引导在左右两球之间甩动并停住；
12 轮跟转结束后进入 60 秒三球训练场，之后给出偏差方向、
建议灵敏度/DPI 与离散度。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import math
import os
import time

from panda3d.core import Filename, Vec3, WindowProperties
from direct.showbase.ShowBase import ShowBase

from src.calib.hud import CalibHud
from src.calib.render import CalibRenderer
from src.calib.session import (BALL_ANGLE_RADIUS, DEFAULT_PRESET, M_YAW,
                               PRESETS, CalibrationSession)
from src.calib.triplet import (TRIPLET_COUNT, TRIPLET_DURATION,
                               TripletSession)
from src.core import calib_store, record_store
from src.range.click_scene import ClickScene, click_ball_position
from src.range.scene import CAMERA_POS, ViewModel

DEFAULT_SENS = 2.0
DEFAULT_FOV = 90.0
MOUSE_DELTA_CLAMP = 600
PITCH_LIMIT = 25.0
SUCCESS_HOLD = 1.0
# 三球训练场的子弹速度：与训练场一致，弹道能看清飞行时间
BULLET_SPEED = 120.0


def _tracer_start(origin, forward, right, up):
    """弹道起点：从视线右下方一点出发，与训练场的口径一致。"""
    return Vec3(
        origin[0] + forward[0] * 1.2 + right[0] * 0.07 - up[0] * 0.05,
        origin[1] + forward[1] * 1.2 + right[1] * 0.07 - up[1] * 0.05,
        origin[2] + forward[2] * 1.2 + right[2] * 0.07 - up[2] * 0.05,
    )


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
                 lock_mouse=True, fov=DEFAULT_FOV, preset=None):
        super().__init__()
        self.disableMouse()

        self.sens = float(sens) if (sens is not None and sens > 0) else DEFAULT_SENS
        self.dpi = float(dpi) if (dpi is not None and dpi > 0) else None
        self._lang = lang
        self._lock_enabled = bool(lock_mouse)
        self._t0 = time.perf_counter()
        self._heading = 0.0
        self._pitch = 0.0
        self._locked = False
        self._center = (0, 0)
        self._skip_mouse = 0
        self._resolved = False
        self._finish_at = None
        # 三球训练场：会话、延后出现的命中爆闪
        self.triplet = None
        self._pending_bursts = []
        # 汇总页出现即记一条标定记录（applied=False）；点“设为标定值”后原位改成 True
        self._summary_recorded = False
        self._summary_record_id = None
        # setup（选档位）→ run（12 轮跟转）→ triplet（60 秒三球）→ summary
        self._stage = "setup"
        self.preset = preset if preset in PRESETS else DEFAULT_PRESET

        self._setup_appearance(fov)
        self._setup_fonts()
        if self._lang == "zh_CN" and not self._cjk_ok:
            self._lang = "en_US"

        # 标定阶段要保留起始球与目标球，三球训练场复用同一场景的额外小球
        self.scene = ClickScene(self.render, self.loader, guide_balls=True)
        self.viewmodel = ViewModel(self.camera, self.loader)
        self.renderer = CalibRenderer(self, self.viewmodel)
        self.session = CalibrationSession(self.sens, self.dpi,
                                          preset=self.preset)
        self.hud = CalibHud(self, self._font_label, self._font_mono,
                            self._font_ui, self._lang,
                            self.sens, self.dpi, self.session.total_rounds)

        self.accept("escape", self._on_escape)
        self.accept("enter", self._on_enter)
        self.accept("mouse1", self._on_click)
        self.accept("mouse3", self._on_right_click)
        self.accept("window-event", self._on_window_event)
        self.taskMgr.add(self._tick, "calib-tick")
        self._enter_setup()

    # ---------- 初始化 ----------

    def _now(self):
        return time.perf_counter()

    def _enter_setup(self):
        """准备首页：鼠标保持可见，先摆好第一轮的两个球作为背景。"""
        self._apply_camera()
        plan = self.session.plan_for(0)
        self.scene.place_round(plan.direction, plan.angle)
        self.hud.show_setup(self.preset)

    def _start_session(self):
        self._stage = "run"
        self.hud.hide_setup()
        now = self._now()
        self._heading = 0.0
        self._pitch = 0.0
        self._apply_camera()
        plan = self.session.start(now, 0.0, 0.0)
        self.scene.place_round(plan.direction, plan.angle)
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
                and self._stage in ("run", "triplet")):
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
        if self._stage == "setup":
            x, z = self._mouse_pos()
            hit = self.hud.hit_setup(x, z)
            if hit == "start":
                self._begin_calibration()
            elif hit in PRESETS:
                self._choose_preset(hit)
            return
        if self._stage == "triplet":
            self._triplet_shoot()
            return
        if self._stage != "summary" or self._finish_at is not None:
            return
        x, z = self._mouse_pos()
        kind = self.hud.hit_button(x, z)
        if kind == "apply":
            self._apply_and_quit()
        elif kind == "exit":
            self._quit()

    def _on_enter(self):
        if self._stage == "setup":
            self._begin_calibration()
        elif self._stage == "summary" and self.hud.has_button("apply"):
            self._apply_and_quit()

    def _on_right_click(self):
        if self._stage == "summary":
            self._quit()

    def _on_escape(self):
        # 未完成时退出标定；汇总页按 ESC 等同“暂不设置”，不写标定值
        self._quit()

    def _apply_and_quit(self):
        """汇总页确认：把建议值写为标定值，显示成功约 1 秒后退出。"""
        if (self._stage != "summary" or self._resolved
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

    # ---------- 小球训练场 ----------

    def _enter_triplet(self, now):
        """12 轮跟转结束：留在场景里打 60 秒三球训练，结束后再看汇总。"""
        self._stage = "triplet"
        self._heading = 0.0
        self._pitch = 0.0
        self._apply_camera()
        self.scene.set_guide_visible(False)
        self.scene.ensure_ball_count(TRIPLET_COUNT)
        self.triplet = TripletSession(self.session.sens, TRIPLET_DURATION)
        balls = self.triplet.start(now, self._heading, self._pitch)
        self.scene.place_balls([(ball.yaw, ball.pitch) for ball in balls])
        self.scene.set_balls_hot([])
        self.hud.start_triplet(self.triplet.duration)
        if self._lock_enabled:
            self._lock_mouse()

    def _triplet_shoot(self):
        """三球训练场左键开枪：结算命中，命中的槽位立刻补一颗新球。"""
        session = self.triplet
        if self._stage != "triplet" or session is None:
            return
        if self._lock_enabled and not self._locked:
            return
        now = self._now()
        event = session.shoot(now, self._heading, self._pitch)
        if event is None:
            return
        if event == "done":
            self._enter_summary(now)
            return
        hit = event == "hit"

        # 与训练场一致的相机射线：命中指向被击破的球，脱靶指向房间墙壁
        matrix = self.camera.getMat(self.render)
        forward = Vec3(matrix.xformVec(Vec3(0.0, 1.0, 0.0)))
        right = Vec3(matrix.xformVec(Vec3(1.0, 0.0, 0.0)))
        up = Vec3(matrix.xformVec(Vec3(0.0, 0.0, 1.0)))
        forward.normalize()
        right.normalize()
        up.normalize()
        origin = CAMERA_POS
        if hit and session.last_hit is not None:
            target = session.last_hit
            end = click_ball_position(target.yaw, target.pitch)
            fresh = session.balls[target.slot]
            self.scene.place_ball(target.slot, fresh.yaw, fresh.pitch)
        else:
            end = self.scene.ray_end(origin, forward)
        distance = (end - origin).length()
        duration = max(distance / BULLET_SPEED, 0.001)
        start = _tracer_start(origin, forward, right, up)
        # 场景与枪模的动画时间都相对 _t0，特效时间戳也换算过去
        t = now - self._t0
        self.scene.spawn_tracer(start, end, t, duration)
        self.viewmodel.fire(t)
        if hit:
            # 爆闪按弹道飞行时间延后出现，与训练场的命中节奏一致
            self._pending_bursts.append((now + duration, Vec3(end)))

    def _enter_summary(self, now):
        """60 秒到点：释放鼠标，展示标定汇总与原有的两个选项。"""
        self._stage = "summary"
        self.release_mouse()
        self.scene.hide_balls()
        self.scene.set_balls_hot([])
        self.scene.set_hot(False)
        self.hud.set_crosshair_hot(False)
        self.hud.hide_triplet()
        self.hud.show_summary(self.session.summary)
        # 不设置也先记下来，点“设为标定值”后再把这条改成已应用
        if not self._summary_recorded:
            self._summary_recorded = True
            self._record_summary(False)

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
        if (self._lock_enabled and not self._locked
                and self._stage in ("run", "triplet")
                and self.win.getProperties().getForeground()):
            self._lock_mouse()
        dx, dy = self._poll_mouse()
        accepting = self.session.accepts_input or self._stage == "triplet"
        if accepting and (dx != 0.0 or dy != 0.0):
            # 用当前生效的灵敏度换算视角：每组结束后可能已被调整
            step = self.session.sens * M_YAW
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
            self.scene.place_round(plan.direction, plan.angle)
            self.hud.start_round(plan, self.session.round_index,
                                 self.session.total_rounds, self.session.sens)
        elif event == "round_end":
            self.scene.flash(now - self._t0)
            self.hud.show_feedback(self.session)
        elif event == "done":
            # 跟转结束先进三球训练场，60 秒后再回到汇总页
            self._enter_triplet(now)

        # 三球训练场计时：到点收尾进汇总；进行中刷新倒计时与命中统计
        if self._stage == "triplet" and self.triplet is not None:
            if self.triplet.tick(now) == "done":
                self._enter_summary(now)
            else:
                self.hud.update_triplet(self.triplet.time_left(now),
                                        self.triplet.hits, self.triplet.shots)

        if self.session.state == "tracking":
            self.hud.set_tracking()
        if self._stage == "summary" and self._finish_at is None:
            mx, mz = self._mouse_pos()
            self.hud.set_hover(self.hud.hit_button(mx, mz))

        if self._stage == "triplet" and self.triplet is not None:
            flags = self.triplet.hot_flags(self._heading, self._pitch)
            self.scene.set_balls_hot(flags)
            hot = any(flags)
        else:
            live = self.session.live_error(self._heading, self._pitch)
            hot = bool(live is not None and live[2] <= BALL_ANGLE_RADIUS)
        self.scene.set_hot(hot)
        self.hud.set_crosshair_hot(hot)

        # 命中爆闪按弹道飞行时间延后出现
        if self._pending_bursts:
            remaining = []
            for when, pos in self._pending_bursts:
                if now >= when:
                    self.scene.spawn_burst(pos, now - self._t0)
                else:
                    remaining.append((when, pos))
            self._pending_bursts = remaining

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
