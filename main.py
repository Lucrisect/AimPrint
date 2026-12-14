"""
main
AimPrint 入口：创建无边框窗口，先播启动动画，再进入主界面。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import sys

from PySide6.QtWidgets import QApplication

from src.ui.frame import ShellWindow
from src.ui.main_view import MainView
from src.ui.splash import SplashView


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("AimPrint")

    window = ShellWindow()
    splash = SplashView()
    main_view = MainView()
    window.stack.addWidget(splash)
    window.stack.addWidget(main_view)

    def enter_main():
        window.stack.setCurrentWidget(main_view)
        main_view.start()

    splash.granted.connect(enter_main)
    splash.start()

    window.center_on_screen()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
