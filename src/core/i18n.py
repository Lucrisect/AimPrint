"""
i18n
界面文案查表：中英两套字典内联在本模块，跟随系统语言选一份，缺键回退到默认语言。

内联而非外挂 JSON：Nuitka 打包时字典跟着模块进 exe，不会因为漏带数据目录
而在成品里显示键名。代价是文案与代码同处一个文件，文案变多时要拆成分表模块。

语言偏好有三档：跟随系统（system）、简体中文（zh_CN）、English（en_US）。
运行时切换调 set_preference()，各视图重绘前再调 tr() 即可拿到新文案。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import QLocale

DEFAULT_LANG = "zh_CN"
SUPPORTED_LANGUAGES = ("zh_CN", "en_US")
LANGUAGE_SYSTEM = "system"
LANGUAGE_PREFERENCES = (LANGUAGE_SYSTEM,) + SUPPORTED_LANGUAGES

# 键名 <模块>.<用途>，英文小写加下划线。新增文案必须两档同时补，
# test/test_i18n.py 会拦下漏补的那一边。
_CATALOG = {
    "zh_CN": {
        "splash.title": "正在验证权限",
        "splash.enter": "授权进入",
        "splash.footer_offline": "本地环境 · 离线运行",
        "boot.sequence": "开机序列",
        "boot.checking": "系统自检",
        "boot.sync_label": "同步率",
        "boot.stage_input": "输入链路",
        "boot.stage_calibration": "标定引擎",
        "boot.stage_scene": "训练场景",
        "boot.ready": "就绪",
        "boot.skip_hint": "点击跳过",
        "boot.panel_1_tag": "INPUT LINK",
        "boot.panel_1_title": "输入链路",
        "boot.panel_1_value": "1000 Hz",
        "boot.panel_1_desc": "轮询稳定 · 丢帧 0.0%",
        "boot.panel_2_tag": "BASELINE",
        "boot.panel_2_title": "标定基准",
        "boot.panel_2_value": "eDPI 800",
        "boot.panel_2_desc": "灵敏度曲线已对齐",
        "boot.panel_3_tag": "RANGE",
        "boot.panel_3_title": "训练场景",
        "boot.panel_3_value": "12 m",
        "boot.panel_3_desc": "标准靶道 · 5 个靶位",
        "main_view.subtitle": "本地校准环境",
        "home.nav_home": "首页",
        "home.page_subtitle": "程序简介与版本动态",
        "home.announcement_title": "公告板",
        "home.announcement_empty": "暂无公告",
        "home.announcement_history": "往期公告",
        "home.intro_title": "从一次标定开始",
        "home.intro_desc": "AimPrint 通过 12 轮分组跟转，测出你的等效 counts 与建议灵敏度，再在靶场里用自由训练和点小球检验这份手感。",
        "home.steps_title": "训练流程",
        "home.star_github": "喜欢 AimPrint？去 GitHub 点颗星",
        "home.step1_title": "标定",
        "home.step1_desc": "输入起点灵敏度，跟随 12 轮分组目标，得到当前基准与建议灵敏度。",
        "home.step2_title": "训练",
        "home.step2_desc": "进入靶场，选择自由训练或点小球，两种模式各有侧重。",
        "home.step3_title": "记录",
        "home.step3_desc": "每次标定、自由训练与点小球的结果都会保存到记录页，随时回看对比。",
        "home.nav_calibration": "标定",
        "home.nav_range": "靶场",
        "home.nav_records": "记录",
        "home.nav_convert": "换算",
        "home.title": "标定",
        "home.subtitle": "从当前灵敏度出发，测出 counts/360，再按回合收敛。",
        "home.category": "分类",
        "home.category_1": "一次定位",
        "home.item_sens": "灵敏度标定",
        "home.current": "当前",
        "home.start_label": "起点灵敏度",
        "home.start_hint": "CS 灵敏度 · m_yaw 0.022",
        "home.dpi_show": "＋ 填写 DPI（用于换算 cm/360）",
        "home.dpi_hide": "－ 收起 DPI",
        "home.dpi_label": "DPI（可选）",
        "home.start": "开始标定",
        "home.flow": "跟转 12 次定基准 → 回合训练 → 结论 · 全程约 5 分钟",
        "home.error_sens": "起点灵敏度需为大于 0 的数字",
        "home.error_dpi": "DPI 需为大于 0 的数字，或留空",
        "home.calib_starting": "正在进入标定…",
        "home.calib_applied": "已设为标定值，起点已更新",
        "home.notice_launch_failed": "靶场启动失败，请重试",
        "home.notice_calib_failed": "标定启动失败，请重试",
        "home.baseline": "当前基准",
        "home.uncalibrated": "未标定",
        "home.calibrated": "已标定",
        "home.counts_unit": "counts/360",
        "home.equiv_sens": "等价 {game} 灵敏度",
        "home.cm360": "cm/360",
        "home.cm360_need_dpi": "需 DPI",
        "home.last_calibration": "上次标定",
        "home.no_record": "暂无记录",
        "home.recent": "最近结果",
        "home.recent_empty": "还没有标定记录，填好起点后开始。",
        "range.title": "靶场",
        "range.subtitle": "选择训练模式，进入 3D 实景靶场。",
        "range.mode_free": "自由训练",
        "range.mode_click": "点小球",
        "range.mode_free_desc": "固定靶、移动靶与掩体 · 左键射击，ESC 退出",
        "range.mode_click_desc": "随机小球逐颗击破 · 统计命中率、子弹消耗与灵敏度适配",
        "range.sens_label": "灵敏度",
        "range.sens_hint": "方向键 ±0.5 · 滚轮 ±0.01",
        "range.mode_label": "训练模式",
        "records.title": "记录",
        "records.subtitle": "标定、靶场与点小球的历史结果 · 保存在本机 data 目录",
        "records.tab_calibration": "标定",
        "records.tab_range": "靶场",
        "records.tab_click": "点小球",
        "records.count": "共 {n} 条",
        "records.empty_calibration_title": "还没有标定记录",
        "records.empty_calibration_desc": "完成标定并设为标定值后，结果会出现在这里",
        "records.empty_range_title": "还没有靶场记录",
        "records.empty_range_desc": "自由训练至少开一枪再退出，就会记下这一场",
        "records.empty_click_title": "还没有点小球记录",
        "records.empty_click_desc": "完成一轮点小球后，结果会出现在这里",
        "records.m_suggested": "建议灵敏度",
        "records.m_counts": "COUNTS/360",
        "records.m_spread": "离散度",
        "records.m_valid": "有效轮次",
        "records.m_start_sens": "起始灵敏度",
        "records.m_dpi": "DPI",
        "records.m_accuracy": "命中率",
        "records.m_hits": "命中/射击",
        "records.m_sens": "灵敏度",
        "records.m_bullet": "弹速",
        "records.m_duration": "时长",
        "records.m_fit": "适配",
        "records.m_cleared": "击破/球数",
        "records.m_shots": "消耗子弹",
        "records.m_avg": "均时",
        "records.calib_meta": "档位 {preset} · 已设为标定值",
        "records.calib_meta_skipped": "档位 {preset} · 未设为标定值",
        "records.calib_preset_loose": "宽松",
        "records.calib_preset_standard": "标准",
        "records.calib_preset_strict": "严格",
        "records.range_meta": "自由训练",
        "records.click_meta": "{verdict} · 首发 {one} · 节奏 {pace} · 轨迹 {path}",
        "records.click_verdict_excellent": "适配优秀",
        "records.click_verdict_good": "适配良好",
        "records.click_verdict_fair": "适配一般",
        "records.click_verdict_low": "适配偏低",
        "convert.title": "换算",
        "convert.subtitle": "counts/360 与各游戏灵敏度双向换算 · 填了 DPI 才附带 cm/360",
        "convert.source": "输入口径",
        "convert.result": "换算结果",
        "convert.sens_label": "灵敏度",
        "convert.note_counts": "通用基准 · 与游戏、DPI 无关",
        "convert.games": "各游戏灵敏度",
        "convert.hint": "输入即换算 · 切换口径保留同一灵敏度",
        "convert.error_value": "请输入大于 0 的数值",
        "common.back": "返回",
        "common.cancel": "取消",
        "nav.settings": "设置",
        "settings.title": "设置",
        "settings.general": "常规",
        "settings.about": "关于",
        "settings.thanks": "致谢",
        "settings.language": "语言",
        "settings.language_hint": "选择界面显示语言，立即生效",
        "settings.skip_intro": "跳过载入动画",
        "settings.skip_intro_hint": "开启后，点击授权进入并走完进度条，直接进入主界面，跳过开机自检动画",
        "settings.language_system": "跟随系统",
        "settings.language_zh": "简体中文",
        "settings.language_en": "English",
        "about.title": "关于",
        "about.tagline": "离线瞄准训练与灵敏度标定工具",
        "about.description": "内置 3D 射击训练场，不依赖外部游戏。标定数据只保存在本机，离线即可完成训练与校准。",
        "about.version": "版本 {version}",
        "about.publisher": "出品",
        "about.repository": "项目仓库",
        "about.features_label": "特性",
        "about.feature_range": "内置 3D 射击训练场",
        "about.feature_calibration": "灵敏度标定与逐步收敛",
        "about.feature_local": "离线运行，数据仅存本机",
        "about.update_label": "版本更新",
        "thanks.title": "致谢",
        "thanks.intro": "AimPrint 的完成离不开以下开发人员、合作者与赞助者，以及开放素材的作者和平台：",
        "thanks.group_developer": "开发者",
        "thanks.group_collaborator": "合作者",
        "thanks.group_sponsor": "赞助者",
        "thanks.assets_label": "模型素材",
        "thanks.models_label": "3D 模型",
        "thanks.models": "3DAssets.dev · CC0 1.0 — FPS Guns and Shooting Range、Mega Weapon Pack、Machine Shop and Factory Hall",
        "thanks.pistol_label": "手枪模型",
        "thanks.pistol": "\"TTI G34\" (https://skfb.ly/p7SpB) by nebula075 is licensed under Creative Commons Attribution (http://creativecommons.org/licenses/by/4.0/).",
        "thanks.footer": "感谢所有为 AimPrint 提供开放素材的作者与项目。",
        "about.check_update": "检查更新",
        "about.download": "下载并安装",
        "update.current_version": "当前版本 {version}",
        "update.changelog": "更新日志",
        "update.empty_log": "暂无更新说明",
        "update.checking": "正在检查更新…",
        "update.latest": "已是最新版本",
        "update.available": "发现新版本 {version}",
        "update.failed": "检查更新失败，请检查网络后重试",
        "update.cooldown": "请 {minutes} 分钟后再检查更新",
        "update.downloading": "正在下载更新…",
        "update.downloading_pct": "正在下载更新 {percent}%",
        "update.verifying": "正在校验安装包…",
        "update.download_failed": "下载失败，请重试",
        "update.cancelled": "已取消下载",
        "update.installing": "正在启动安装程序…",
        "update.launch_failed": "无法启动安装程序",
        "update.retry": "重试",
    },
    "en_US": {
        "splash.title": "Verifying Access",
        "splash.enter": "AUTHORIZE",
        "splash.footer_offline": "Local environment · Offline",
        "boot.sequence": "BOOT SEQUENCE",
        "boot.checking": "SYSTEM CHECK",
        "boot.sync_label": "SYNC RATIO",
        "boot.stage_input": "INPUT LINK",
        "boot.stage_calibration": "CALIBRATION CORE",
        "boot.stage_scene": "TRAINING RANGE",
        "boot.ready": "READY",
        "boot.skip_hint": "CLICK TO SKIP",
        "boot.panel_1_tag": "INPUT LINK",
        "boot.panel_1_title": "Input Link",
        "boot.panel_1_value": "1000 Hz",
        "boot.panel_1_desc": "Polling stable · 0.0% dropped",
        "boot.panel_2_tag": "BASELINE",
        "boot.panel_2_title": "Baseline",
        "boot.panel_2_value": "eDPI 800",
        "boot.panel_2_desc": "Sensitivity curve aligned",
        "boot.panel_3_tag": "RANGE",
        "boot.panel_3_title": "Range",
        "boot.panel_3_value": "12 m",
        "boot.panel_3_desc": "Standard lane · 5 targets",
        "main_view.subtitle": "Local Calibration Range",
        "home.nav_home": "Home",
        "home.page_subtitle": "Overview and release news",
        "home.announcement_title": "Bulletin Board",
        "home.announcement_empty": "No announcements yet",
        "home.announcement_history": "Earlier announcements",
        "home.intro_title": "Start with a calibration",
        "home.intro_desc": "AimPrint runs 12 grouped turns to measure your equivalent counts and suggested sensitivity, then puts that feel to the test in Free Training and Click Test.",
        "home.steps_title": "How it works",
        "home.star_github": "Enjoying AimPrint? Star it on GitHub",
        "home.step1_title": "Calibrate",
        "home.step1_desc": "Enter a starting sensitivity, follow the 12 grouped targets, and get your baseline and suggestion.",
        "home.step2_title": "Train",
        "home.step2_desc": "Open the Range and pick Free Training or Click Test, each with its own focus.",
        "home.step3_title": "Review",
        "home.step3_desc": "Every calibration, range and click session is saved to Records for later comparison.",
        "home.nav_calibration": "Calibrate",
        "home.nav_range": "Range",
        "home.nav_records": "Records",
        "home.nav_convert": "Convert",
        "home.title": "Calibration",
        "home.subtitle": "Start from your current sensitivity, measure counts/360, then converge round by round.",
        "home.category": "Category",
        "home.category_1": "First zeroing",
        "home.item_sens": "Sensitivity calibration",
        "home.current": "Current",
        "home.start_label": "Starting sensitivity",
        "home.start_hint": "CS sensitivity · m_yaw 0.022",
        "home.dpi_show": "+ Add DPI (for cm/360)",
        "home.dpi_hide": "- Hide DPI",
        "home.dpi_label": "DPI (optional)",
        "home.start": "Start Calibration",
        "home.flow": "12 turns to set baseline → training rounds → result · about 5 min",
        "home.error_sens": "Starting sensitivity must be a number greater than 0",
        "home.error_dpi": "DPI must be a number greater than 0, or left empty",
        "home.calib_starting": "Starting calibration…",
        "home.calib_applied": "Calibrated value applied — starting sensitivity updated",
        "home.notice_launch_failed": "Could not launch the range. Please try again.",
        "home.notice_calib_failed": "Could not launch calibration. Please try again.",
        "home.baseline": "Baseline",
        "home.uncalibrated": "Not calibrated",
        "home.calibrated": "Calibrated",
        "home.counts_unit": "counts/360",
        "home.equiv_sens": "Equivalent {game} sens",
        "home.cm360": "cm/360",
        "home.cm360_need_dpi": "Needs DPI",
        "home.last_calibration": "Last calibration",
        "home.no_record": "No record yet",
        "home.recent": "Recent result",
        "home.recent_empty": "No calibration runs yet. Set a starting point to begin.",
        "range.title": "Range",
        "range.subtitle": "Choose a training mode to enter the 3D range.",
        "range.mode_free": "Free Training",
        "range.mode_click": "Click Test",
        "range.mode_free_desc": "Fixed and moving targets, cover · LMB to fire, ESC to exit",
        "range.mode_click_desc": "Clear random orbs · accuracy, ammo and sensitivity fit",
        "range.sens_label": "Sensitivity",
        "range.sens_hint": "Arrow keys ±0.5 · wheel ±0.01",
        "range.mode_label": "Training Modes",
        "records.title": "Records",
        "records.subtitle": "Calibration, range and click test history · stored in the local data folder",
        "records.tab_calibration": "Calibration",
        "records.tab_range": "Range",
        "records.tab_click": "Click Test",
        "records.count": "{n} total",
        "records.empty_calibration_title": "No calibration records yet",
        "records.empty_calibration_desc": "Finish a calibration and apply the value to see it here",
        "records.empty_range_title": "No range records yet",
        "records.empty_range_desc": "Fire at least one shot in Free Training, then exit to save the session",
        "records.empty_click_title": "No click test records yet",
        "records.empty_click_desc": "Complete a click test round to see it here",
        "records.m_suggested": "Suggested sens",
        "records.m_counts": "COUNTS/360",
        "records.m_spread": "Spread",
        "records.m_valid": "Valid rounds",
        "records.m_start_sens": "Start sens",
        "records.m_dpi": "DPI",
        "records.m_accuracy": "Accuracy",
        "records.m_hits": "Hits/Shots",
        "records.m_sens": "Sens",
        "records.m_bullet": "Bullet speed",
        "records.m_duration": "Duration",
        "records.m_fit": "Fit",
        "records.m_cleared": "Cleared/Orbs",
        "records.m_shots": "Shots",
        "records.m_avg": "Avg time",
        "records.calib_meta": "Tier {preset} · applied",
        "records.calib_meta_skipped": "Tier {preset} · not applied",
        "records.calib_preset_loose": "Loose",
        "records.calib_preset_standard": "Standard",
        "records.calib_preset_strict": "Strict",
        "records.range_meta": "Free Training",
        "records.click_meta": "{verdict} · One-tap {one} · Pace {pace} · Path {path}",
        "records.click_verdict_excellent": "Excellent fit",
        "records.click_verdict_good": "Good fit",
        "records.click_verdict_fair": "Fair fit",
        "records.click_verdict_low": "Low fit",
        "convert.title": "Convert",
        "convert.subtitle": "Two-way counts/360 ↔ game sensitivity conversion · cm/360 needs DPI",
        "convert.source": "Input unit",
        "convert.result": "Result",
        "convert.sens_label": "Sensitivity",
        "convert.note_counts": "Universal baseline · independent of game/DPI",
        "convert.games": "Sensitivity by game",
        "convert.hint": "Converts as you type · switching units keeps the same sensitivity",
        "convert.error_value": "Enter a number greater than 0",
        "common.back": "Back",
        "common.cancel": "Cancel",
        "nav.settings": "Settings",
        "settings.title": "Settings",
        "settings.general": "General",
        "settings.about": "About",
        "settings.thanks": "Acknowledgements",
        "settings.language": "Language",
        "settings.language_hint": "Choose the interface language. Applies immediately.",
        "settings.skip_intro": "Skip loading animation",
        "settings.skip_intro_hint": "When on, the authorization bar leads straight to the main screen, skipping the boot check animation",
        "settings.language_system": "System",
        "settings.language_zh": "简体中文",
        "settings.language_en": "English",
        "about.title": "About",
        "about.tagline": "Offline aim training and sensitivity calibration",
        "about.description": "A built-in 3D shooting range with no external game required. Calibration data stays on this device, and everything works offline.",
        "about.version": "Version {version}",
        "about.publisher": "Published by",
        "about.repository": "Repository",
        "about.features_label": "Highlights",
        "about.feature_range": "Built-in 3D shooting range",
        "about.feature_calibration": "Sensitivity calibration with guided convergence",
        "about.feature_local": "Offline by design; data stays local",
        "about.update_label": "Updates",
        "thanks.title": "Acknowledgements",
        "thanks.intro": "AimPrint exists thanks to the developers, collaborators and sponsors below, and to the creators and platforms who shared open assets:",
        "thanks.group_developer": "Developers",
        "thanks.group_collaborator": "Collaborators",
        "thanks.group_sponsor": "Sponsors",
        "thanks.assets_label": "Models & assets",
        "thanks.models_label": "3D models",
        "thanks.models": "3DAssets.dev · CC0 1.0 — FPS Guns and Shooting Range, Mega Weapon Pack, Machine Shop and Factory Hall",
        "thanks.pistol_label": "Pistol model",
        "thanks.pistol": "\"TTI G34\" (https://skfb.ly/p7SpB) by nebula075 is licensed under Creative Commons Attribution (http://creativecommons.org/licenses/by/4.0/).",
        "thanks.footer": "Thanks to every creator and project that made open assets available to AimPrint.",
        "about.check_update": "Check for Updates",
        "about.download": "Download and Install",
        "update.current_version": "Current version {version}",
        "update.changelog": "Changelog",
        "update.empty_log": "No release notes provided",
        "update.checking": "Checking for updates…",
        "update.latest": "You are up to date",
        "update.available": "New version {version} available",
        "update.failed": "Could not check for updates. Check your connection and try again.",
        "update.cooldown": "Try again in {minutes} min",
        "update.downloading": "Downloading update…",
        "update.downloading_pct": "Downloading update {percent}%",
        "update.verifying": "Verifying package…",
        "update.download_failed": "Download failed. Please try again.",
        "update.cancelled": "Download cancelled",
        "update.installing": "Starting installer…",
        "update.launch_failed": "Could not start the installer",
        "update.retry": "Retry",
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


def system_language():
    """当前系统 UI 对应的受支持语言。"""
    return _pick_language()


_pref = LANGUAGE_SYSTEM
_lang = _pick_language()
_catalog = _CATALOG.get(_lang) or _CATALOG[DEFAULT_LANG]
_fallback = _CATALOG[DEFAULT_LANG]


def resolve_language(preference):
    """把语言偏好解析为实际生效的语言；非具体语言一律按跟随系统处理。"""
    if preference in SUPPORTED_LANGUAGES:
        return preference
    return _pick_language()


def get_language():
    """当前实际生效的界面语言。"""
    return _lang


def get_preference():
    """当前语言偏好：system / zh_CN / en_US。"""
    return _pref


def set_preference(preference):
    """设置语言偏好并立即解析生效语言；非法偏好直接忽略。"""
    global _pref, _lang, _catalog
    if preference not in LANGUAGE_PREFERENCES:
        return False
    _pref = preference
    _lang = resolve_language(preference)
    _catalog = _CATALOG[_lang]
    return True


def set_language(lang):
    """直接切到某一受支持的具体语言（不改变语言偏好）。调用方负责重绘界面。"""
    global _lang, _catalog
    if lang not in _CATALOG:
        return False
    _lang = lang
    _catalog = _CATALOG[lang]
    return True


def tr(key, **kwargs):
    text = _catalog.get(key) or _fallback.get(key) or key
    return text.format(**kwargs) if kwargs else text
