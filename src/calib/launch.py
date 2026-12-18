"""
launch
标定引导命令行入口：解析参数并在创建 ShowBase 之前生效 PRC 配置。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import argparse
import configparser
import ctypes
import math
import sys

from src.calib.session import DEFAULT_PRESET, PRESETS
from src.core import paths, settings


PRESET_KEY = "preset"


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
        window_lines = ["window-type onscreen", "fullscreen 0", "undecorated 1",
                        f"win-size {width} {height}", "win-origin 0 0"]

    lines = [
        "window-title AimPrint Calibration",
        "audio-library-name null",
        "cursor-hidden 0",
        "sync-video 1",
        "framebuffer-multisample 1",
        "multisamples 4",
        "textures-power-2 none",
        "print-pipe-types 0",
    ] + window_lines
    loadPrcFileData("", "\n".join(lines))


def load_start_values():
    """从配置读取起点灵敏度与 DPI；读不到时给默认值。"""
    sens, dpi = 2.0, None
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
    except (OSError, configparser.Error):
        return sens, dpi
    for key, default in (("start_sens", None), ("dpi", None)):
        try:
            value = float(parser.get("calibration", key, fallback="").strip())
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            if key == "start_sens":
                sens = value
            else:
                dpi = value
    return sens, dpi


def load_preset():
    """读取上次选择的判定档位；缺失或非法时回退到标准档。"""
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
    except (OSError, configparser.Error):
        return DEFAULT_PRESET
    key = parser.get("calibration", PRESET_KEY, fallback="").strip().lower()
    return key if key in PRESETS else DEFAULT_PRESET


def save_preset(preset):
    """记住判定档位（loose / standard / strict），保留 config.ini 里的其它项。"""
    if preset not in PRESETS:
        return False
    parser = configparser.ConfigParser()
    try:
        parser.read(paths.config_file(), encoding="utf-8")
    except (OSError, configparser.Error):
        parser = configparser.ConfigParser()
    if not parser.has_section("calibration"):
        parser.add_section("calibration")
    parser.set("calibration", PRESET_KEY, preset)
    try:
        paths.ensure_dirs()
        with open(paths.config_file(), "w", encoding="utf-8") as fh:
            parser.write(fh, space_around_delimiters=False)
    except OSError:
        return False
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m src.calib",
        description="AimPrint 3D 标定引导（左右两球跟转，测量当前灵敏度偏高或偏低）")
    parser.add_argument("--windowed", action="store_true",
                        help="以 1280x720 窗口运行，默认全屏")
    parser.add_argument("--sens", type=float, default=None,
                        help="起点灵敏度（默认读取配置里保存的值）")
    parser.add_argument("--dpi", type=float, default=None,
                        help="DPI（可选，用于换算 cm/360 与建议 DPI）")
    parser.add_argument("--lang", choices=("zh_CN", "en_US"), default="zh_CN",
                        help="界面语言")
    parser.add_argument("--game", default=None,
                        help="标定分类（cs2 / valorant / apex / overwatch），"
                             "默认读取主界面选的那个")
    args = parser.parse_args(argv)

    sens, dpi = load_start_values()
    if args.sens is not None and args.sens > 0:
        sens = args.sens
    if args.dpi is not None and args.dpi > 0:
        dpi = args.dpi
    elif args.dpi is not None:
        dpi = None

    configure_prc(windowed=args.windowed)

    from src.calib.app import CalibApp
    game = args.game or settings.load_calibration_game()
    app = CalibApp(sens=sens, dpi=dpi, lang=args.lang,
                   lock_mouse=True, preset=load_preset(), game=game)
    try:
        app.run()
    except SystemExit:
        pass
    finally:
        try:
            app.release_mouse()
        except Exception:
            pass
