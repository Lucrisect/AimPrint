"""
main
AimPrint 入口：加载用户配置，创建无边框窗口，先播启动动画，再进入主界面。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import ctypes
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import config
from config import APP_USER_MODEL_ID, APP_VERSION
from src.core import i18n, paths, settings, updater
from src.ui.about_view import AboutView
from src.ui.frame import PUSH_DURATION, ShellWindow
from src.ui.main_view import MainView
from src.ui.settings_view import SettingsView
from src.ui.splash import SplashView
from src.ui.update_view import UpdateView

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


def main():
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
    main_view = MainView()
    settings_view = SettingsView()
    about_view = AboutView()
    update_view = UpdateView()
    window.stack.addWidget(splash)
    window.stack.addWidget(main_view)
    window.stack.addWidget(settings_view)
    window.stack.addWidget(about_view)
    window.stack.addWidget(update_view)

    def enter_main():
        # 主界面晚一拍入场：叠加层开始让开时它正在落位，而不是先摆好等揭幕
        window.push_page(main_view, splash.paint_push)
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

    def open_about():
        about_view.retranslate()
        window.set_page(about_view, region=about_view.content_rect)

    def open_update(info):
        update_view.open(info)
        window.set_page(update_view)

    def close_update():
        about_view.retranslate()
        window.set_page(about_view, back=True)

    def apply_language(lang):
        splash.refresh_texts()
        main_view.update()
        settings_view.retranslate()
        about_view.retranslate()
        update_view.retranslate()
        window.update()

    def on_section_requested(source, key):
        if source is settings_view and key == "about":
            open_about()
        elif source is about_view and key == "general":
            open_settings(back=True)

    splash.granted.connect(enter_main)
    main_view.settings_requested.connect(open_settings)
    settings_view.back_requested.connect(open_main)
    about_view.back_requested.connect(open_main)
    about_view.update_requested.connect(open_update)
    update_view.back_requested.connect(close_update)
    settings_view.section_requested.connect(
        lambda key: on_section_requested(settings_view, key))
    about_view.section_requested.connect(
        lambda key: on_section_requested(about_view, key))
    settings_view.language_changed.connect(apply_language)

    splash.start()

    window.center_on_screen()
    window.show()
    set_taskbar_icon(window, icon_path)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
