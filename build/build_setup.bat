@echo off
title Build AimPrint Setup
setlocal
cd /d "%~dp0.."

set "APPVER="
set "APPAUTHOR=Lucrisect"
set "APPCOPYRIGHT=Copyright (c) 2026 Lucrisect"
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

if not exist "build\dist\main.dist\AimPrint.exe" (
  echo [ERROR] build\dist\main.dist\AimPrint.exe not found, run build.bat first
  exit /b 1
)

set "ISCC="
for %%P in (
  "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
  "%LOCALAPPDATA%\Programs\Inno Setup 5\ISCC.exe"
  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
  "C:\Program Files\Inno Setup 6\ISCC.exe"
  "C:\Program Files (x86)\Inno Setup 5\ISCC.exe"
  "C:\Program Files\Inno Setup 5\ISCC.exe"
) do (
  if exist %%P set "ISCC=%%~fP"
)

if "%ISCC%"=="" (
  echo [ERROR] Inno Setup ISCC.exe not found.
  echo         If you installed it elsewhere, compile manually:
  echo         "path\to\ISCC.exe" /DMyAppVersion=%APPVER% build\aimprint_setup.iss
  exit /b 1
)

echo Version   : %APPVER%
echo Publisher : %APPAUTHOR% (%APPCOPYRIGHT%)
echo Compiler  : %ISCC%
echo Compiling aimprint_setup.iss ...
"%ISCC%" /Qp "/DMyAppVersion=%APPVER%" "/DMyAppPublisher=%APPAUTHOR%" "/DMyAppCopyright=%APPCOPYRIGHT%" build\aimprint_setup.iss
if errorlevel 1 (
  echo [ERROR] Inno Setup compilation failed
  exit /b 1
)

echo.
echo [OK] build\dist\AimPrint_Setup.exe
if "%~1"=="" pause
