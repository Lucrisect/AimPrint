"""
main
AimPrint 入口：加载用户配置，创建无边框窗口，先播启动动画，再进入主界面。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import ctypes
import os
import sys
import threading

import config
from config import APP_USER_MODEL_ID, APP_VERSION

WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040


def resource_path(name):
    """随包资源：开发时在项目根，Nuitka 打包后与可执行文件同目录。"""
    base = os.path.dirname(os.path.abspath(sys.argv[0] or __file__))
    return os.path.join(base, name)


def set_app_user_model_id():
    """创建 QApplication 前固定任务栏身份，否则打包后任务栏图标会回退。"""
    if sys.platform != "win32":
        return
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
    shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
    shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


def set_taskbar_icon(window, icon_path):
    """窗口显示后补 WM_SETICON：用多尺寸 ICO，按当前 DPI 取最合适的一档。"""
    if sys.platform != "win32" or not os.path.exists(icon_path):
        return
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR,
                                  wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                  wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    hicon = user32.LoadImageW(None, icon_path, IMAGE_ICON, 0, 0,
                              LR_LOADFROMFILE | LR_DEFAULTSIZE)
    if not hicon:
        return

    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    hwnd = wintypes.HWND(int(window.winId()))
    user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
    user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)


def is_compiled():
    """是否由 Nuitka 打包运行：打包后没有 python 解释器，训练场只能复用自身 exe。"""
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def range_command(sens, mode="free", lang="zh_CN", game=None):
    """构造训练场进程：返回 (程序, 参数, 工作目录)。

    Nuitka 打包后 sys.executable 指向包内并不存在的 python.exe，直接启动会报
    “系统找不到指定的文件”；打包态要用当前 exe 本身（sys.argv[0]）。
    mode 为 free（自由训练）/ click（点小球）/ track（跟枪）；lang 决定检验界面文案；
    game 为标定分类（游戏口径），决定视角与 counts/360 的换算。
    """
    args = ["--sens", f"{sens:.6g}", "--mode", mode, "--lang", lang]
    if game:
        args += ["--game", game]
    if is_compiled():
        return os.path.abspath(sys.argv[0]), ["--range"] + args, None
    root = os.path.dirname(os.path.abspath(__file__))
    return sys.executable, ["-m", "src.range"] + args, root


def calib_command(sens, dpi, lang, game=None):
    """构造标定引导进程：返回 (程序, 参数, 工作目录)。"""
    args = ["--sens", f"{sens:.6g}", "--lang", lang]
    if dpi is not None:
        args += ["--dpi", f"{dpi:.6g}"]
    if game:
        args += ["--game", game]
    if is_compiled():
        return os.path.abspath(sys.argv[0]), ["--calibrate"] + args, None
    root = os.path.dirname(os.path.abspath(__file__))
    return sys.executable, ["-m", "src.calib"] + args, root


def make_boot():
    """开机自检页：默认走 GPU 渲染，环境变量关掉或 GL 起不来时回退软件版。"""
    from src.ui.boot_gl import BootGLView
    from src.ui.boot_view import BootView

    if os.environ.get("AIMPRINT_BOOT_GL", "1").strip() == "0":
        boot = BootView()
        print(f"[boot] 渲染路径：{boot.renderer_info()}（AIMPRINT_BOOT_GL=0）")
        return boot
    try:
        boot = BootGLView()
        print(f"[boot] 渲染路径：{boot.renderer_info()}")
        return boot
    except Exception as error:
        # GL 初始化已经在 BootGLView 里试过并失败了，这里只负责让程序继续跑
        boot = BootView()
        print(f"[boot] 渲染路径：{boot.renderer_info()}（GL 不可用：{error}）")
        return boot


def main():
    argv = sys.argv[1:]
    if "--range" in argv:
        # 训练场模式：不导入 Qt，直接把窗口交给 Panda3D
        from src.range.launch import main as range_main
        range_main([arg for arg in argv if arg != "--range"])
        return
    if "--calibrate" in argv:
        # 标定引导模式：同样是独立的 Panda3D 全屏进程
        from src.calib.launch import main as calib_main
        calib_main([arg for arg in argv if arg != "--calibrate"])
        return

    from PySide6.QtCore import QObject, QProcess, QTimer, Signal
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from src.core import announcement, collaborators, i18n, paths, settings, updater
    from src.ui.about_view import AboutView
    from src.ui.crosshair_view import CrosshairView
    from src.ui.frame import PUSH_DURATION, ShellWindow
    from src.ui.main_view import MainView
    from src.ui.settings_view import SettingsView
    from src.ui.splash import SplashView
    from src.ui.thanks_view import ThanksView
    from src.ui.update_view import UpdateView

    set_app_user_model_id()
    paths.ensure_dirs()
    settings.ensure_config()
    i18n.set_preference(settings.load_language())
    updater.clear_cache()

    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    icon_path = resource_path("icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = ShellWindow()
    splash = SplashView()
    boot = make_boot()
    main_view = MainView()
    settings_view = SettingsView()
    crosshair_view = CrosshairView()
    about_view = AboutView()
    thanks_view = ThanksView()
    update_view = UpdateView()
    window.stack.addWidget(splash)
    window.stack.addWidget(boot)
    window.stack.addWidget(main_view)
    window.stack.addWidget(settings_view)
    window.stack.addWidget(crosshair_view)
    window.stack.addWidget(about_view)
    window.stack.addWidget(thanks_view)
    window.stack.addWidget(update_view)

    def enter_boot():
        # 设置里开了“跳过载入动画”：授权进度条走完后直接进主界面，不过开机自检
        if settings.load_skip_intro():
            enter_main(splash.paint_push)
            return
        # 启动动画之后先过一段开机自检，同样用镜头前推过渡接上
        window.push_page(boot, splash.paint_push)
        QTimer.singleShot(int(PUSH_DURATION * 0.38), boot.start)

    def enter_main(push=None):
        # 主界面晚一拍入场：叠加层开始让开时它正在落位，而不是先摆好等揭幕
        window.push_page(main_view, push or boot.paint_push)
        QTimer.singleShot(int(PUSH_DURATION * 0.38), main_view.start)

    def open_main():
        window.set_page(main_view, back=True)

    def open_settings(back=False):
        settings_view.retranslate()
        if back:
            # 设置内项目切换方向统一向左，左侧栏保持静止
            window.set_page(settings_view, region=settings_view.content_rect)
        else:
            window.set_page(settings_view)

    def open_update(info):
        update_view.open(info)
        window.set_page(update_view)

    def close_update():
        about_view.retranslate()
        window.set_page(about_view, back=True)

    def apply_language(lang):
        splash.refresh_texts()
        boot.refresh_texts()
        main_view.retranslate()
        settings_view.retranslate()
        crosshair_view.retranslate()
        about_view.retranslate()
        thanks_view.retranslate()
        update_view.retranslate()
        window.update()

    range_proc = None
    calib_proc = None

    def restore_window():
        window.show()
        window.raise_()
        window.activateWindow()

    def on_range_failed(proc):
        nonlocal range_proc
        if proc is range_proc:
            range_proc = None
        restore_window()
        main_view.show_notice("home.notice_launch_failed")

    def on_range_finished(proc, code, status):
        nonlocal range_proc
        if proc is not range_proc:
            return
        range_proc = None
        restore_window()
        main_view.refresh_records()
        crashed = status == QProcess.ExitStatus.CrashExit or code != 0
        if crashed:
            main_view.show_notice("home.notice_launch_failed")

    def start_range(mode="free", game=None):
        # 另起进程进入全屏靶场，主窗口先让开；靶场退出后恢复
        nonlocal range_proc
        if range_proc is not None and range_proc.state() != QProcess.ProcessState.NotRunning:
            return
        sens, _dpi = settings.load_calibration_start()
        game = game or settings.load_calibration_game()
        program, args, workdir = range_command(sens, mode, i18n.get_language(), game)
        proc = QProcess(window)
        if workdir:
            proc.setWorkingDirectory(workdir)
        proc.finished.connect(lambda c, st: on_range_finished(proc, c, st))
        proc.errorOccurred.connect(
            lambda err: on_range_failed(proc)
            if err == QProcess.ProcessError.FailedToStart else None)
        range_proc = proc
        main_view.show_notice(None)
        window.hide()
        proc.start(program, args)

    def on_calib_failed(proc):
        nonlocal calib_proc
        if proc is calib_proc:
            calib_proc = None
        restore_window()
        main_view.show_notice("home.notice_calib_failed")

    def on_calib_finished(proc, code, status):
        nonlocal calib_proc
        if proc is not calib_proc:
            return
        calib_proc = None
        restore_window()
        main_view.refresh_baseline()
        main_view.refresh_records()
        crashed = status == QProcess.ExitStatus.CrashExit or code != 0
        if crashed:
            main_view.show_notice("home.notice_calib_failed")

    def start_calibration(sens, dpi, game=None):
        # 另起进程进入全屏标定引导；主窗口先让开，结束后恢复并刷新基准
        nonlocal calib_proc
        if calib_proc is not None and calib_proc.state() != QProcess.ProcessState.NotRunning:
            return
        program, args, workdir = calib_command(sens, dpi, i18n.get_language(), game)
        proc = QProcess(window)
        if workdir:
            proc.setWorkingDirectory(workdir)
        proc.finished.connect(lambda c, st: on_calib_finished(proc, c, st))
        proc.errorOccurred.connect(
            lambda err: on_calib_failed(proc)
            if err == QProcess.ProcessError.FailedToStart else None)
        calib_proc = proc
        main_view.show_notice(None)
        window.hide()
        proc.start(program, args)

    def on_section_requested(source, key):
        pages = {
            "general": settings_view,
            "crosshair": crosshair_view,
            "about": about_view,
            "thanks": thanks_view,
        }
        page = pages.get(key)
        if page is None or page is source:
            return
        page.retranslate()
        if key == "thanks":
            # 只在进入致谢页时才拉取贡献者名单与头像
            start_collaborators_fetch()
        # 设置内项目切换方向统一向左，左侧栏保持静止
        window.set_page(page, region=page.content_rect)

    splash.granted.connect(enter_boot)
    boot.finished.connect(enter_main)
    main_view.settings_requested.connect(open_settings)
    main_view.range_requested.connect(start_range)
    main_view.calibration_requested.connect(start_calibration)
    settings_view.back_requested.connect(open_main)
    crosshair_view.back_requested.connect(open_main)
    about_view.back_requested.connect(open_main)
    thanks_view.back_requested.connect(open_main)
    about_view.update_requested.connect(open_update)
    update_view.back_requested.connect(close_update)
    settings_view.section_requested.connect(
        lambda key: on_section_requested(settings_view, key))
    crosshair_view.section_requested.connect(
        lambda key: on_section_requested(crosshair_view, key))
    about_view.section_requested.connect(
        lambda key: on_section_requested(about_view, key))
    thanks_view.section_requested.connect(
        lambda key: on_section_requested(thanks_view, key))
    settings_view.language_changed.connect(apply_language)

    # 公告板：启动时在后台拉取一次（5 分钟内不重复拉取），界面先显示本地缓存
    class _AnnouncementBridge(QObject):
        loaded = Signal(object)

    announce_bridge = _AnnouncementBridge()
    announce_bridge.loaded.connect(main_view.apply_announcement)

    def fetch_announcement():
        settings.mark_fetch(settings.KEY_ANNOUNCEMENT_FETCH)
        announce_bridge.loaded.emit(announcement.refresh())

    if settings.can_fetch(settings.KEY_ANNOUNCEMENT_FETCH):
        threading.Thread(target=fetch_announcement, daemon=True,
                         name="aimprint-announcement").start()

    # 致谢页贡献者名单：进入致谢页时才在后台拉取名单并补齐缺失头像，
    # 界面先显示本地缓存；同一次拉取未结束时重复进入不会另起线程
    class _CollaboratorsBridge(QObject):
        loaded = Signal(object)
        avatars = Signal()

    collab_bridge = _CollaboratorsBridge()
    collab_bridge.loaded.connect(thanks_view.set_collaborators)
    collab_bridge.avatars.connect(thanks_view.refresh_avatars)
    collab_fetching = False

    def fetch_collaborators():
        nonlocal collab_fetching
        try:
            people = collaborators.refresh()
            collab_bridge.loaded.emit(people)
            updated = False
            for person in people:
                if collaborators.ensure_avatar(person["url"]):
                    updated = True
            if updated:
                collab_bridge.avatars.emit()
        finally:
            collab_fetching = False

    def start_collaborators_fetch():
        nonlocal collab_fetching
        if collab_fetching or not settings.can_fetch(settings.KEY_COLLABORATORS_FETCH):
            return
        settings.mark_fetch(settings.KEY_COLLABORATORS_FETCH)
        collab_fetching = True
        threading.Thread(target=fetch_collaborators, daemon=True,
                         name="aimprint-collaborators").start()

    splash.start()

    window.center_on_screen()
    window.show()
    set_taskbar_icon(window, icon_path)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
