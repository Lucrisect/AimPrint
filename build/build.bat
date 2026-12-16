@echo off
setlocal
cd /d "%~dp0.."

set "APPVER="
for /f "tokens=2 delims==" %%a in ('findstr /r /c:"^APP_VERSION *=" config.py') do set "APPVER=%%a"
set APPVER=%APPVER: =%
set APPVER=%APPVER:"=%
if "%APPVER%"=="" (
  echo [ERROR] APP_VERSION not found in config.py
  exit /b 1
)

set "P3DIR="
for /f "delims=" %%p in ('python -c "import panda3d,os;print(os.path.dirname(panda3d.__file__))"') do set "P3DIR=%%p"
if "%P3DIR%"=="" (
  echo [ERROR] panda3d not found, run: pip install panda3d
  exit /b 1
)

set "P3DATA="
if exist "%P3DIR%\etc" set P3DATA=--include-data-dir="%P3DIR%\etc=panda3d/etc"
if exist "%P3DIR%\models" set P3DATA=%P3DATA% --include-data-dir="%P3DIR%\models=panda3d/models"

echo Version : %APPVER%
echo Panda3D : %P3DIR%
echo Icon    : icon.ico

python -u -m nuitka --standalone --assume-yes-for-downloads --windows-console-mode=force --noinclude-pytest-mode=nofollow --noinclude-setuptools-mode=nofollow --noinclude-unittest-mode=nofollow --enable-plugin=pyside6 --include-package=direct --include-package=panda3d %P3DATA% --windows-icon-from-ico="icon.ico" --include-data-file="icon.ico"="icon.ico" --include-data-dir="assets=assets" --output-dir="build\dist" --output-filename="AimPrint.exe" --product-name="AimPrint" --file-description="AimPrint" --product-version="%APPVER%" --file-version="%APPVER%" --remove-output --show-progress --jobs=4 main.py
if errorlevel 1 (
  echo [ERROR] build failed
  exit /b 1
)

echo [OK] build\dist\main.dist\AimPrint.exe
if "%~1"=="" pause
