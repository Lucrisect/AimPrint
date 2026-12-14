"""
i18n
界面文案查表：中英两套字典内联在本模块，跟随系统语言选一份，缺键回退到默认语言。

内联而非外挂 JSON：Nuitka 打包时字典跟着模块进 exe，不会因为漏带数据目录
而在成品里显示键名。代价是文案与代码同处一个文件，文案变多时要拆成分表模块。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QLocale

DEFAULT_LANG = "zh_CN"

# 键名 <模块>.<用途>，英文小写加下划线。新增文案必须两档同时补，
# test/test_i18n.py 会拦下漏补的那一边。
_CATALOG = {
    "zh_CN": {
        "splash.title": "正在验证权限",
        "splash.enter": "授权进入",
        "splash.footer_offline": "本地环境 · 离线运行",
        "main_view.subtitle": "本地校准环境",
        "main_view.placeholder_title": "训练场尚未接入",
        "main_view.placeholder_desc": "3D 场景与标定流程将在下一阶段接入",
    },
    "en_US": {
        "splash.title": "Verifying Access",
        "splash.enter": "AUTHORIZE",
        "splash.footer_offline": "Local environment · Offline",
        "main_view.subtitle": "Local Calibration Range",
        "main_view.placeholder_title": "Range not connected",
        "main_view.placeholder_desc": "3D scene and calibration flow arrive in the next stage",
    },
}


def _pick_language():
    """取系统 UI 语言的首选，不认中英以外的语言。

    不能用 QLocale.system().name()：它会被 LANG / LC_ALL 环境变量带偏，
    中文 Windows 上设了 LANG=en_US.UTF-8 就会返回 en_US。
    uiLanguages() 走的是系统 UI 语言，不受这两个变量影响。
    """
    names = QLocale.system().uiLanguages()
    first = names[0] if names else ""
    return "en_US" if first.startswith("en") else DEFAULT_LANG


_lang = _pick_language()
_catalog = _CATALOG.get(_lang) or _CATALOG[DEFAULT_LANG]
_fallback = _CATALOG[DEFAULT_LANG]


def tr(key, **kwargs):
    text = _catalog.get(key) or _fallback.get(key) or key
    return text.format(**kwargs) if kwargs else text
