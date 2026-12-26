# AimPrint

<div align="center">
<img src="https://img.shields.io/badge/%E7%89%88%E6%9C%AC-R1.0.1.0-a4552e?style=flat-square&labelColor=3b3b3b" alt="版本"> <img src="https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-Windows%2010%2F11-a4552e?style=flat-square&labelColor=3b3b3b" alt="平台"> <a href="LICENSE"><img src="https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-GPL--3.0-a4552e?style=flat-square&labelColor=3b3b3b" alt="许可证"></a> <img src="https://img.shields.io/badge/%E6%8A%80%E6%9C%AF%E6%A0%88-Python%20%2F%20PySide6%20%2F%20Panda3D-a4552e?style=flat-square&labelColor=3b3b3b" alt="技术栈"> <img src="https://img.shields.io/badge/%E8%AF%AD%E8%A8%80-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87%20%2F%20English-a4552e?style=flat-square&labelColor=3b3b3b" alt="语言">
</div>

**AimPrint 是一个面向游戏玩家的灵敏度定制测试软件。**

基于 12 轮 3D 跟转标定测出鼠标的 `counts/360` 与建议灵敏度，并在内置 3D 靶场的自由训练、点小球与跟枪里检验这份手感，支持按同一口径换算 10 款游戏的灵敏度；全程离线运行，数据保存在本机。

[简体中文](README.md) · [English](README.en.md) · [更新日志](CHANGELOG.md) · [GitHub](https://github.com/Lucrisect/AimPrint)

![AimPrint 主界面](docs/readme/home-zh.webp)

## 功能特性

### 灵敏度标定

- 12 轮标定分 4 组、每组 3 轮，目标球在正面墙上左右交替出现，并按轮次改变高度与距离；每组用中位数判断当前灵敏度偏高、偏低或合适，再决定下一组是否调整。
- 内置 10 个游戏分类，主界面选定的分类全局生效：标定、靶场、记录与换算共用同一口径；切换分类会换成该游戏的默认灵敏度与滑杆区间，换算输入也会同步到同一物理灵敏度。
- 提供宽松 / 标准 / 严格三档判定。结束后给出建议灵敏度、`counts/360`、离散度（置信区间）与有效轮次；填写 DPI 时附带 `cm/360`。
- 可将结果设为当前基准，基准会回填到起点输入框与 `config.ini`，之后可在标定页和换算页直接使用。

### 靶场训练

靶场是独立的全屏 3D 进程，包含三种模式：

- **自由训练**：室内靶场大厅，包含静止靶与横向移动靶；按当前灵敏度转向，左键射击，HUD 实时显示灵敏度、`counts/360`、弹速、射击数、命中数与命中率。至少开过一枪再退出才会记一条记录。
- **点小球**：方格房间中依次击破随机出现的小球，可选 15 / 35 / 50 颗；按命中率（35%）、首发命中（20%）、节奏（25%）与轨迹效率（20%）折算「灵敏度表现适配」并给出结论，结算面板用六轴雷达图展示适配度、命中、首发、节奏、轨迹与反应（反应按平均反应时间折算）。回合结束后可重试或退出，并写入记录。
- **跟枪**：方格房间中跟随持续移动的目标，可选 20 / 40 / 60 秒；准星与目标角距离不超过 2.4° 记为在靶，结束后按在靶率（60%）与精度（40%，按平均偏差折算）给出「跟枪表现适配」与结论，可重试或退出，并写入记录。
- 三种模式都按当前分类的 `yaw` 换算视角与 `counts/360`，结果与标定和换算页保持同一口径。
- 自由训练与点小球的射击带枪声，多个音色变体随机微调音高与音量，连射时可重叠播放。
- 按 `Esc` 打开暂停菜单（不会直接退出）：锁定时钟与输入，隐藏准星，并可选择继续或退出。暂停菜单里能直接微调灵敏度：`←` / `→` 或 `+` / `-` 每次 ±0.5，鼠标滚轮每次 ±0.01，菜单内同步显示当前灵敏度与 `counts/360`。

### 准星自定义

- 设置页「准星」可选择四种样式：经典（四线留空 + 中心点）、纯十字（四臂连于中心、中间不断开）、点状（仅中心点）与圆环（空心圈）。
- 颜色提供 10 个预设色块与 `#RRGGBB` 十六进制输入，右侧预览卡按实际像素放大实时预览；设置保存在 `config.ini` 的 `[crosshair]` 节。
- 自由训练、点小球、跟枪与标定共用同一套准星，命中或在靶时高亮为主题强调色；修改后下次进入靶场或标定时生效。

### 灵敏度换算

- `counts/360` 与 10 个游戏的灵敏度双向换算；切换输入口径时保留同一物理灵敏度（例如 CS2 的 `2.00` 切成 VALORANT 会得到等价数值）。
- 填写 DPI 时额外给出 `cm/360`；不填则只显示 counts 基准。
- 每款游戏一个独立模块，换算核心与界面不用改就能新增游戏。
- 输入框点击空白处会自动取消焦点。

### 训练记录

- 记录分为标定、靶场、点小球、跟枪四类，分别展示对应指标；标定记录可区分「已设为标定值 / 未设为标定值」，记录摘要会标出所属游戏分类。
- 每条记录卡片右上角可删除该条记录，悬停时高亮并显示手型光标。
- 记录保存在本机，最多保留最近 200 条；列表支持平滑滚轮滚动。

### 设置、公告与更新

- **设置**：常规页提供界面语言（跟随系统 / 简体中文 / English，立即生效）与跳过载入动画（开启后走完启动进度直接进主界面，跳过开机自检过场）；「准星」页可自定义准星样式与颜色（见上）。
- **首页公告板**：读取本地缓存并展示当前公告与往期公告，支持平滑滚动与版本范围条件（`ALL`、`R>`、`R<`、`R=`）。
- **关于**：版本信息、项目仓库链接、功能简介与检查更新；检查更新可下载并校验 SHA-256 的安装包后启动安装程序。
- **致谢**：按开发者 / 合作者 / 赞助者分组展示名单与头像，点击可打开对应主页；进入致谢页时才拉取名单（GitHub 头像只下载一次并缓存）。
- 公告、致谢名单与检查更新均带 5 分钟冷却：拉取时间写入 `config.ini`，跨重启生效，冷却内不再发起请求；检查更新在冷却中点击会提示剩余分钟数。

## 口径说明

| 量 | 公式 / 来源 |
| --- | --- |
| 转过的角度 | `θ(度) = counts × sens × yaw`（`yaw` 取当前游戏分类） |
| `counts/360` | `360 / (sens × yaw)`，标定得到的通用基准 |
| `cm/360` | `counts/360 / DPI × 2.54`，仅在填写 DPI 时计算 |
| 点小球适配度 | 命中率 35% + 首发命中 20% + 节奏 25% + 轨迹效率 20%；雷达另含反应轴（0.18 秒内满分、0.55 秒起零分） |
| 跟枪适配度 | 在靶率 60% + 精度 40%（精度 = 1 − 平均偏差 / 6°；角距离 ≤ 2.4° 记为在靶） |

当前内置的 10 个游戏分类：CS2、VALORANT、APEX、彩虹六号、使命召唤、战地风云、三角洲行动、PUBG、暗区突围、逃离塔科夫。

## 界面一览

| 标定入口 | 训练记录 |
| --- | --- |
| ![标定入口](docs/readme/calibration-zh.webp) | ![训练记录](docs/readme/records-zh.webp) |

![灵敏度换算](docs/readme/convert-zh.webp)

![点小球](docs/readme/range-click-play-zh.webp)

## 快速开始

- 支持 Windows 10 / 11 x64。
- 前往 [GitHub Releases](https://github.com/Lucrisect/AimPrint/releases) 下载最新的 `AimPrint_Setup.exe`，运行安装程序后从开始菜单或桌面快捷方式启动。

AimPrint 以 exe 形式发行，无需安装 Python，也无需自行构建。

## 操作说明

| 场景 | 操作 |
| --- | --- |
| 主界面 | 左侧导航切换首页 / 标定 / 靶场 / 记录 / 换算；设置入口在左下角。记录页与公告板用鼠标滚轮平滑滚动；记录卡片右上角的叉号可删除该条记录。 |
| 标定 | 点击档位或按 `Enter` 开始；按屏幕引导跟转 12 轮。`Esc` 打开暂停菜单（继续标定 / 退出到主界面）。 |
| 靶场页 | 左侧灵敏度步进框用方向键 / 按钮 ±0.5、滚轮 ±0.01，右侧卡片进入自由训练 / 点小球 / 跟枪。 |
| 自由训练 | 移动鼠标转向，鼠标左键射击，`Esc` 打开暂停菜单。菜单内 `←` / `→` 或 `+` / `-` 每次调整灵敏度 ±0.5，滚轮每次 ±0.01。 |
| 点小球 | 点击 15 / 35 / 50 颗或按 `Enter` 开始；左键射击，`Esc` 打开暂停菜单（同样可微调灵敏度）；回合结束后点击「再来一次」或「退出」。 |
| 跟枪 | 点击 20 / 40 / 60 秒后点「开始」或按 `Enter`；移动鼠标跟随目标，`Esc` 打开暂停菜单（同样可微调灵敏度）；结束后点击「再来一次」或「退出」。 |

## 本地数据与联网

数据目录为 `~/.aimprint/`（Windows 下即 `%USERPROFILE%\.aimprint\`）：

| 路径 | 内容 |
| --- | --- |
| `config.ini` | 界面语言、跳过载入动画、标定起点（灵敏度 / DPI / 分类 / 档位）、准星样式与颜色以及三项网络拉取时间 |
| `data/last_calibration.json` | 最近一次标定结果（当前基准） |
| `data/records.json` | 标定 / 靶场 / 点小球 / 跟枪训练记录，最多 200 条 |
| `data/announcement.json` | 公告缓存 |
| `data/collaborators.json`、`data/avatars/` | 贡献者名单缓存与头像缓存 |
| `updates/` | 更新安装包下载目录，启动时整体清理 |

训练与标定全程在本机完成，不需要账号。程序不收集或上传个人信息与训练数据；联网只用于首页公告、致谢贡献者名单/头像与检查更新，这些请求失败或处于冷却期时会回退到本地缓存。

## 项目结构

```text
main.py               入口：主界面、标定（--calibrate）与靶场（--range）模式分流
config.py             应用名、版本号、署名与仓库地址
src/ui/               PySide6 主界面、启动/自检过场、设置、关于、致谢、更新与通用控件
src/calib/            标定状态机、场景、HUD、文案与独立进程入口
src/range/            靶场自由训练 / 点小球 / 跟枪状态机、场景、HUD、准星、记录写入与入口
src/convert/          换算核心、口径定义与每款游戏的独立模块（games/）
src/core/             路径、配置、记录、公告、贡献者、更新、i18n
src/scene_menu.py     3D 场景内共用的 Esc 暂停菜单
assets/               GLB 模型、转换后的 BAM、贴图与射击音效
build/                Nuitka 构建脚本与 Inno Setup 安装包脚本
docs/                 README 界面截图
```

### 新增一款游戏

1. 在 `src/convert/games/` 下新增一个模块文件，按现有格式导出 `SPEC = GameSpec(...)`（`key` / `name` / `yaw` / `default` / `low` / `high` / `note`）。
2. 在 `src/convert/games/__init__.py` 的 import 与 `MODULES` 中各补一行（保持英文名字母序）。

标定、靶场、换算与界面下拉都会自动读取同一份注册表。

## 致谢与许可

- 3D 模型素材来自 [3DAssets.dev](https://3dassets.dev)（CC0 1.0）：*FPS Guns and Shooting Range*、*Mega Weapon Pack*、*Machine Shop and Factory Hall*。
- 开机自检页的步枪模型 “M4” 由 Kristian M 制作（[Poly Pizza](https://poly.pizza/m/9c_2lPvKB8u)，CC BY 3.0）。
- 手枪模型 “TTI G34” 由 nebula075 制作（[Sketchfab](https://skfb.ly/p7SpB)，CC BY 4.0）。
- 使用 [Python](https://www.python.org/)、[Panda3D](https://www.panda3d.org/)、[PySide6 / Qt](https://www.qt.io/)、[Nuitka](https://nuitka.net/) 构建。
- 本项目基于 **GNU General Public License v3.0 or later** 发布，详见 [LICENSE](LICENSE)；完整致谢名单见程序内「设置 → 致谢」。
