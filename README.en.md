# AimPrint

<div align="center">
<img src="https://img.shields.io/badge/Version-R1.0.1.0-a4552e?style=flat-square&labelColor=3b3b3b" alt="Version"> <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-a4552e?style=flat-square&labelColor=3b3b3b" alt="Platform"> <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-a4552e?style=flat-square&labelColor=3b3b3b" alt="License"></a> <img src="https://img.shields.io/badge/Stack-Python%20%2F%20PySide6%20%2F%20Panda3D-a4552e?style=flat-square&labelColor=3b3b3b" alt="Stack"> <img src="https://img.shields.io/badge/Languages-%E4%B8%AD%E6%96%87%20%2F%20English-a4552e?style=flat-square&labelColor=3b3b3b" alt="Languages">
</div>

**AimPrint is custom mouse sensitivity testing software for gamers.**

Built on a 12-round 3D tracking calibration, it measures your mouse's `counts/360` and suggests a sensitivity, lets you verify that feel in the built-in 3D range (Free Training, Click Test and Tracking), and converts sensitivity across 10 games at the same scale — fully offline, with all data stored on your machine.

[简体中文](README.md) · [English](README.en.md) · [Changelog](CHANGELOG.md) · [GitHub](https://github.com/Lucrisect/AimPrint)

![AimPrint home](docs/readme/home-en.webp)

## Features

### Sensitivity calibration

- 12 rounds in 4 groups of 3. The target alternates left/right on the front wall with changing height and distance; each group takes the median to decide whether your current sensitivity is high, low or fine, and whether the next group should adjust.
- 10 game categories. The category selected on the home screen applies globally: Calibration, Range, Records and Convert share the same scale; switching category loads that game's default sensitivity and slider range, and keeps the Convert input at the same physical sensitivity.
- Three strictness tiers: Loose / Standard / Strict. The result includes suggested sensitivity, `counts/360`, spread (confidence interval) and valid rounds; `cm/360` is added when a DPI is provided.
- Apply the result as your baseline and it is written back to the start input and `config.ini`, ready for the calibration page and Convert page.

### Range training

The range runs as a separate fullscreen 3D process with three modes:

- **Free Training**: an indoor shooting hall with static and horizontally moving targets. Mouse movement turns the camera at the current sensitivity, left click fires, and the HUD shows sensitivity, `counts/360`, bullet speed, shots, hits and accuracy. A session is saved only after at least one shot.
- **Click Test**: clear randomly placed orbs in a grid room; choose 15 / 35 / 50 orbs. A sensitivity fit score combines accuracy (35%), one-tap rate (20%), pace (25%) and path efficiency (20%) into a verdict; the summary adds a six-axis radar chart for fit, accuracy, one-tap, pace, path and reaction (reaction is scored from average reaction time). Retry or exit from the summary; the result is saved to Records.
- **Tracking**: follow a continuously moving target in the grid room; choose 20 / 40 / 60 seconds. Being within 2.4° of the target counts as on-target; the result is a Tracking fit score — on-target rate (60%) plus precision (40%, derived from average error) — with a verdict. Retry or exit from the summary; the result is saved to Records.
- All three modes use the current category's `yaw` for view rotation and `counts/360`, staying consistent with Calibration and Convert.
- Shots in Free Training and Click Test play a gunshot — several tonal variants with slight random pitch and volume, overlapping cleanly during rapid fire.
- Press `Esc` to open the pause menu instead of quitting directly: the clock and input pause, the crosshair hides, and you can resume or exit. In the pause menu you can tweak sensitivity directly: `←`/`→` or the `+`/`-` buttons change it by ±0.5, the mouse wheel by ±0.01, with live sensitivity and `counts/360` readouts.

### Custom crosshair

- Settings → Crosshair offers four styles: Classic (four lines with a gap plus a centre dot), Cross (four arms joined at the centre, unbroken), Dot (centre dot only) and Ring (hollow circle).
- Ten colour swatches plus a `#RRGGBB` hex input; a preview card on the right shows the result scaled up live. Settings are stored in the `[crosshair]` section of `config.ini`.
- Free Training, Click Test, Tracking and Calibration share the same crosshair; it still highlights with the accent colour on hit or on-target. Changes take effect the next time you enter the range or calibration.

### Sensitivity conversion

- Two-way conversion between `counts/360` and each of the 10 games; switching the input unit keeps the same physical sensitivity (for example, CS2 `2.00` becomes the equivalent VALORANT value).
- `cm/360` is derived only when a DPI is filled in; otherwise only the counts baseline is shown.
- Each game lives in its own module, so adding a game does not touch the conversion core or UI.
- Clicking a blank area removes focus from the input fields.

### Training records

- Four categories — Calibration, Range, Click Test, Tracking — each with its own metrics; calibration records distinguish whether the result was applied as baseline, and record summaries show the game category.
- A delete button at the top-right of each record card removes that record; it highlights and switches to a hand cursor on hover.
- Stored locally with the latest 200 entries; the list scrolls smoothly with the mouse wheel.

### Settings, announcements and updates

- **Settings**: the General page holds UI language (Follow system / 简体中文 / English, applied immediately) and Skip intro animation (go straight to the home screen after the startup progress instead of playing the boot self-check sequence); the Crosshair page customises crosshair style and colour (see above).
- **Home bulletin board**: reads the local cache and shows current and earlier announcements with smooth scrolling and version-range rules (`ALL`, `R>`, `R<`, `R=`).
- **About**: version info, repository link, feature summary and Check for Updates; an available update can be downloaded, verified with SHA-256 and launched through the installer.
- **Acknowledgements**: developers / collaborators / sponsors grouped with names and avatars; click a card to open its page. The list is fetched only when entering the Acknowledgements page, and GitHub avatars are downloaded once and cached.
- Announcements, contributor list and update checks each have a 5-minute cooldown: the fetch time is stored in `config.ini` and survives restarts. Clicking Check for Updates during cooldown reports the remaining minutes.

## Measurement convention

| Quantity | Formula / source |
| --- | --- |
| Turned angle | `θ(deg) = counts × sens × yaw` (`yaw` comes from the selected game category) |
| `counts/360` | `360 / (sens × yaw)`, the universal baseline measured by calibration |
| `cm/360` | `counts/360 / DPI × 2.54`, only when a DPI is provided |
| Click Test fit score | accuracy 35% + one-tap 20% + pace 25% + path efficiency 20%; the radar adds a reaction axis (full score within 0.18 s, zero from 0.55 s) |
| Tracking fit score | on-target 60% + precision 40% (precision = 1 − average error / 6°; within 2.4° counts as on-target) |

Built-in game categories: CS2, VALORANT, APEX, Rainbow Six, Call of Duty, Battlefield, Delta Force, PUBG, Arena Breakout, Escape from Tarkov.

## Screenshots

| Calibration | Records |
| --- | --- |
| ![Calibration](docs/readme/calibration-en.webp) | ![Records](docs/readme/records-en.webp) |

![Convert](docs/readme/convert-en.webp)

![Click Test in progress](docs/readme/range-click-play-en.webp)

## Getting started

- Requires Windows 10 / 11 x64.
- Download the latest `AimPrint_Setup.exe` from [GitHub Releases](https://github.com/Lucrisect/AimPrint/releases), run the installer, then launch AimPrint from the Start menu or the desktop shortcut.

AimPrint is distributed as a built exe — there is no need to install Python or build it yourself.

## Controls

| Context | Controls |
| --- | --- |
| Main window | Left rail switches Home / Calibrate / Range / Records / Convert; settings is at the bottom-left. Records and the bulletin board scroll smoothly with the mouse wheel; the × at the top-right of a record card deletes that record. |
| Calibration | Click a strictness tier or press `Enter` to start; follow the on-screen guide for 12 rounds. `Esc` opens the pause menu (Resume Calibration / Exit to Main). |
| Range page | Left sensitivity stepper: arrow keys / buttons ±0.5, wheel ±0.01. Mode cards on the right enter Free Training / Click Test / Tracking. |
| Free Training | Move the mouse to aim, left click to fire, `Esc` opens the pause menu. In the menu, `←`/`→` or `+`/`-` change sensitivity by ±0.5 and the wheel by ±0.01. |
| Click Test | Click 15 / 35 / 50 or press `Enter` to start; left click to shoot, `Esc` opens the pause menu (sensitivity tweak works here too); use Retry or Exit on the summary screen. |
| Tracking | Click 20 / 40 / 60 s, then Start or `Enter`; move the mouse to follow the target, `Esc` opens the pause menu (sensitivity tweak works here too); use Retry or Exit on the summary screen. |

## Local data and network

Everything is stored under `~/.aimprint/` (`%USERPROFILE%\.aimprint\` on Windows):

| Path | Contents |
| --- | --- |
| `config.ini` | UI language, skip intro, calibration start (sensitivity / DPI / category / tier), crosshair style and colour and the three fetch timestamps |
| `data/last_calibration.json` | Most recent calibration result (current baseline) |
| `data/records.json` | Calibration / Range / Click Test / Tracking records, up to 200 entries |
| `data/announcement.json` | Cached announcements |
| `data/collaborators.json`, `data/avatars/` | Cached contributor list and avatars |
| `updates/` | Downloaded update packages, cleared at startup |

Training and calibration run entirely on your machine with no account. AimPrint does not collect or upload personal information or training data. Network access is used only for the home announcements, the Acknowledgements contributor list/avatars and update checks; failures or cooldown periods fall back to the local cache.

## Project layout

```text
main.py               Entry point: dispatches main UI, calibration (--calibrate) and range (--range)
config.py             App name, version, publisher and repository URL
src/ui/               PySide6 main window, splash/boot sequence, settings, about, acknowledgements, updates and widgets
src/calib/            Calibration state machine, scene, HUD, strings and standalone entry
src/range/            Free Training / Click Test / Tracking state machines, scene, HUD, crosshair, record saving and standalone entry
src/convert/          Conversion core, GameSpec and one module per game under games/
src/core/             Paths, settings, records, announcements, collaborators, updater and i18n
src/scene_menu.py     Shared in-scene Esc pause menu
assets/               GLB models, converted BAM files, textures and shot sound effects
build/                Nuitka build script and Inno Setup installer script
docs/                 README screenshots
```

### Adding a game

1. Add a module under `src/convert/games/` exporting `SPEC = GameSpec(...)` (`key` / `name` / `yaw` / `default` / `low` / `high` / `note`), following the existing files.
2. Add one import line and one entry in `MODULES` in `src/convert/games/__init__.py` (keep alphabetical order by English name).

Calibration, the range, Convert and the UI dropdown all read the same registry.

## Credits and license

- 3D model assets from [3DAssets.dev](https://3dassets.dev) (CC0 1.0): *FPS Guns and Shooting Range*, *Mega Weapon Pack*, *Machine Shop and Factory Hall*.
- Boot-screen rifle model “M4” by Kristian M ([Poly Pizza](https://poly.pizza/m/9c_2lPvKB8u), CC BY 3.0).
- Pistol model “TTI G34” by nebula075 ([Sketchfab](https://skfb.ly/p7SpB), CC BY 4.0).
- Built with [Python](https://www.python.org/), [Panda3D](https://www.panda3d.org/), [PySide6 / Qt](https://www.qt.io/) and [Nuitka](https://nuitka.net/).
- Released under the **GNU General Public License v3.0 or later**; see [LICENSE](LICENSE). The in-app **Settings → Acknowledgements** page lists contributors and sponsors.
