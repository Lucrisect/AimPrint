"""
strings
靶场「点小球」模式的中英文界面文案（不依赖 Qt，也不依赖主程序语言设置，
由启动参数 --lang 决定）。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

TEXTS = {
    "zh_CN": {
        "kicker": "A I M P R I N T  /  C L I C K",
        "title": "点小球",
        "subtitle": "试打 {total} 颗 · 左键射击",
        "bay": "INDOOR RANGE · CLICK",
        "hint": "左键 射击    ESC 退出",
        "row_sens": "SENS",
        "row_counts": "COUNTS/360",
        "row_balls": "BALLS",
        "row_shots": "SHOTS",
        "row_hits": "HITS",
        "row_accuracy": "ACCURACY",
        "status_ready": "准备",
        "status_hit": "命中",
        "status_miss": "未命中",
        "status_done": "完成",
        "prompt": "用准星对准小球并射击",
        "prompt_sub": "每发消耗一颗子弹 · 击破全部 {total} 颗结束",
        "live_ready": "已击破 0 / {total}",
        "live": "命中 {hits}/{shots} · 命中率 {acc}%",
        "setup_kicker": "A I M P R I N T  /  R A N G E  ·  C L I C K",
        "setup_title": "点小球",
        "setup_desc": "选择要击破的小球数量，用当前灵敏度 {sens} 试打一轮。",
        "setup_15": "15 颗",
        "setup_35": "35 颗",
        "setup_50": "50 颗",
        "setup_start": "开始",
        "setup_hint": "点击数量切换 · Enter 开始",
        "summary_kicker": "A I M P R I N T  /  R E S U L T",
        "summary_title": "点小球结果",
        "summary_label": "灵敏度表现适配",
        "summary_col_cleared": "点中 / 球数",
        "summary_col_shots": "子弹消耗",
        "summary_col_accuracy": "命中率",
        "summary_line": "首发 {one}% · 轨迹 {path}% · 节奏 {pace}% · 均时 {avg:.2f}s",
        "summary_sens": "当前灵敏度 {sens} · counts/360 {counts}",
        "summary_verdict_excellent": "适配优秀 · 该灵敏度很合手",
        "summary_verdict_good": "适配良好 · 该灵敏度比较合手",
        "summary_verdict_fair": "适配一般 · 可以再练或复测",
        "summary_verdict_low": "适配偏低 · 建议复测灵敏度",
        "summary_ask": "是否再来一轮？",
        "button_retry": "再来一次",
        "button_exit": "退出",
    },
    "en_US": {
        "kicker": "A I M P R I N T  /  C L I C K",
        "title": "Click Test",
        "subtitle": "{total} orbs · left click to shoot",
        "bay": "INDOOR RANGE · CLICK",
        "hint": "LMB  FIRE    ESC  EXIT",
        "row_sens": "SENS",
        "row_counts": "COUNTS/360",
        "row_balls": "BALLS",
        "row_shots": "SHOTS",
        "row_hits": "HITS",
        "row_accuracy": "ACCURACY",
        "status_ready": "READY",
        "status_hit": "HIT",
        "status_miss": "MISS",
        "status_done": "DONE",
        "prompt": "Aim at the orb and shoot",
        "prompt_sub": "Each shot uses a bullet · clear all {total} orbs",
        "live_ready": "Cleared 0 / {total}",
        "live": "Hits {hits}/{shots} · {acc}%",
        "setup_kicker": "A I M P R I N T  /  R A N G E  ·  C L I C K",
        "setup_title": "Click Test",
        "setup_desc": "Choose how many orbs to clear and test the current sensitivity {sens}.",
        "setup_15": "15 orbs",
        "setup_35": "35 orbs",
        "setup_50": "50 orbs",
        "setup_start": "Start",
        "setup_hint": "Click a count to switch · Enter to start",
        "summary_kicker": "A I M P R I N T  /  R E S U L T",
        "summary_title": "Click Test Result",
        "summary_label": "Sensitivity fit",
        "summary_col_cleared": "Cleared / Orbs",
        "summary_col_shots": "Shots",
        "summary_col_accuracy": "Accuracy",
        "summary_line": "One-tap {one}% · Path {path}% · Pace {pace}% · Avg {avg:.2f}s",
        "summary_sens": "Sensitivity {sens} · counts/360 {counts}",
        "summary_verdict_excellent": "Excellent fit — this sensitivity suits you",
        "summary_verdict_good": "Good fit — comfortable match",
        "summary_verdict_fair": "Fair fit — practice or retest",
        "summary_verdict_low": "Low fit — consider recalibrating",
        "summary_ask": "Run another round?",
        "button_retry": "Retry",
        "button_exit": "Exit",
    },
}


def text(lang, key, **kwargs):
    """取指定语言的文案；缺键时退回英文，带格式化参数则直接填好。"""
    table = TEXTS.get(lang) or TEXTS["en_US"]
    template = table.get(key)
    if template is None:
        template = TEXTS["en_US"].get(key, key)
    return template.format(**kwargs) if kwargs else template
