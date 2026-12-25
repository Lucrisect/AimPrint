"""
launch
训练场命令行入口：解析参数并在创建 ShowBase 之前生效 PRC 配置。
单独拆出来是因为 window-type / win-size / 全屏等参数必须在窗口创建前写入。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import argparse
import ctypes
import sys


def enable_dpi_awareness():
    """进程声明 DPI 感知，否则高缩放下拿到的桌面尺寸是逻辑像素，铺不满屏。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def desktop_size():
    """主屏物理分辨率，用于无边框全屏窗口铺满桌面。"""
    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
            if width > 0 and height > 0:
                return width, height
        except Exception:
            pass
    return 1920, 1080


def configure_prc(windowed=False, offscreen=False, size=None):
    """写入 Panda3D 运行配置；必须在导入/实例化 ShowBase 之前调用。"""
    from panda3d.core import loadPrcFileData

    if offscreen:
        width, height = size or (1280, 720)
        window_lines = ["window-type offscreen", f"win-size {width} {height}"]
    elif windowed:
        width, height = size or (1280, 720)
        window_lines = ["window-type onscreen", f"win-size {width} {height}",
                        "undecorated 0", "fullscreen 0"]
    else:
        enable_dpi_awareness()
        width, height = size or desktop_size()
        # 用无边框窗口铺满桌面，而不是切换显示模式：全屏模式要求显示器支持
        # 完全相等的分辨率，缩放或超采样环境下会直接开窗失败
        window_lines = ["window-type onscreen", "fullscreen 0", "undecorated 1",
                        f"win-size {width} {height}", "win-origin 0 0"]

    lines = [
        "window-title AimPrint Range",
        "audio-library-name p3fmod_audio",
        "cursor-hidden 0",
        "sync-video 1",
        "framebuffer-multisample 1",
        "multisamples 4",
        "textures-power-2 none",
        "print-pipe-types 0",
    ] + window_lines
    loadPrcFileData("", "\n".join(lines))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m src.range",
        description="AimPrint 3D 训练场（全屏第一人称射击场，独立于主界面运行）")
    parser.add_argument("--windowed", action="store_true",
                        help="以 1280x720 窗口运行，默认全屏")
    parser.add_argument("--sens", type=float, default=None,
                        help="覆盖起点灵敏度（默认读取配置里保存的值）")
    parser.add_argument("--bullet-speed", type=float, default=None,
                        help="弹速 m/s，默认 120")
    parser.add_argument("--fov", type=float, default=None,
                        help="水平视场角，默认 90")
    parser.add_argument("--mode", choices=("free", "click", "track"),
                        default="free",
                        help="模式：free 自由训练 / click 点小球 / track 跟枪，默认 free")
    parser.add_argument("--lang", choices=("zh_CN", "en_US"), default="zh_CN",
                        help="界面语言，默认 zh_CN")
    parser.add_argument("--game", default=None,
                        help="训练场分类（游戏口径），默认读取主界面选的那个")
    parser.add_argument("--balls", type=int, default=None,
                        help="点小球初始数量档位（15 / 35 / 50），默认 35")
    parser.add_argument("--seconds", type=int, default=None,
                        help="跟枪时长档位（20 / 40 / 60 秒），默认 40")
    args = parser.parse_args(argv)

    configure_prc(windowed=args.windowed)

    # PRC 生效后再导入 ShowBase 子类
    from src.range.app import (DEFAULT_BULLET_SPEED, DEFAULT_FOV,
                               RangeApp)
    from src.range.clicker import DEFAULT_CLICK_COUNT
    from src.range.tracker import DEFAULT_TRACK_DURATION

    app = RangeApp(
        sens=args.sens,
        bullet_speed=args.bullet_speed if args.bullet_speed is not None else DEFAULT_BULLET_SPEED,
        lock_mouse=True,
        fov=args.fov if args.fov is not None else DEFAULT_FOV,
        mode=args.mode,
        lang=args.lang,
        click_count=args.balls if args.balls is not None else DEFAULT_CLICK_COUNT,
        game=args.game,
        track_duration=(args.seconds if args.seconds is not None
                        else DEFAULT_TRACK_DURATION),
    )
    try:
        app.run()
    except SystemExit:
        pass
    finally:
        try:
            app.on_exit()
        except Exception:
            try:
                app.release_mouse()
            except Exception:
                pass
