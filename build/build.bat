@echo off
setlocal
cd /d "%~dp0.."

set "APPNAME=AimPrint"
set "APPVER="
set "APPAUTHOR=Lucrisect"
set "APPCOPYRIGHT=Copyright (c) 2026 Lucrisect"
for /f "delims=" %%a in ('python -c "import config;print(config.APP_NAME)"') do set "APPNAME=%%a"
for /f "delims=" %%a in ('python -c "import config;print(config.APP_VERSION)"') do set "APPVER=%%a"
for /f "delims=" %%a in ('python -c "import config;print(config.APP_AUTHOR)"') do set "APPAUTHOR=%%a"
for /f "delims=" %%a in ('python -c "import config;print(config.APP_COPYRIGHT)"') do set "APPCOPYRIGHT=%%a"
set "APPVER=%APPVER:R=%"
if "%APPVER%"=="" (
  echo [ERROR] APP_VERSION not found in config.py
  exit /b 1
)
if "%APPAUTHOR%"=="" set "APPAUTHOR=Lucrisect"
if "%APPCOPYRIGHT%"=="" set "APPCOPYRIGHT=Copyright (c) 2026 Lucrisect"

set "P3DIR="
for /f "delims=" %%p in ('python -c "import panda3d,os;print(os.path.dirname(panda3d.__file__))"') do set "P3DIR=%%p"
if "%P3DIR%"=="" (
  echo [ERROR] panda3d not found, run: pip install panda3d
  exit /b 1
)

set "P3DATA="
if exist "%P3DIR%\etc" set P3DATA=--include-data-dir="%P3DIR%\etc=panda3d/etc"
if exist "%P3DIR%\models" set P3DATA=%P3DATA% --include-data-dir="%P3DIR%\models=panda3d/models"
if exist "%P3DIR%\libp3fmod_audio.dll" set P3DATA=%P3DATA% --include-data-files="%P3DIR%\libp3fmod_audio.dll=libp3fmod_audio.dll"
if exist "%P3DIR%\fmodex64.dll" set P3DATA=%P3DATA% --include-data-files="%P3DIR%\fmodex64.dll=fmodex64.dll"

echo Version   : %APPVER%
echo Publisher : %APPAUTHOR% (%APPCOPYRIGHT%)
echo Panda3D   : %P3DIR%
echo Icon      : icon.ico

REM Use the MSVC toolchain (cl); zig is not compatible with Nuitka 4.4.1.
REM CI release pins cl 14.5; local builds use the newest installed MSVC.
set "MSVC_OPT=--msvc=latest"
if /i "%~1"=="ci" set "MSVC_OPT=--msvc=14.5"

python -u -m nuitka --standalone --assume-yes-for-downloads --windows-console-mode=disable --noinclude-pytest-mode=nofollow --noinclude-setuptools-mode=nofollow --noinclude-unittest-mode=nofollow --enable-plugin=pyside6 --include-package=direct --include-package=panda3d %P3DATA% --windows-icon-from-ico="icon.ico" --company-name="%APPAUTHOR%" --product-name="%APPNAME%" --file-description="%APPNAME%" --product-version="%APPVER%" --file-version="%APPVER%" --copyright="%APPCOPYRIGHT%" --include-data-file="icon.ico"="icon.ico" --include-data-dir="assets=assets" --output-dir="build\dist" --output-filename="%APPNAME%.exe" --remove-output --show-progress --jobs=4 %MSVC_OPT% main.py
if errorlevel 1 (
  echo [ERROR] build failed
  exit /b 1
)

echo [OK] build\dist\main.dist\%APPNAME%.exe
if "%~1"=="" pause
