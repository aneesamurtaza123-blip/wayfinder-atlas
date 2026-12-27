@echo off
title Wayfinder Atlas
cd /d "%~dp0"
echo ============================================
echo   Wayfinder Atlas
echo ============================================

where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11+ from https://www.python.org
  echo and tick "Add python.exe to PATH" during setup. Then start this file again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Creating a private Python environment ^(first start only^)...
  python -m venv .venv
)

echo [2/3] Checking packages...
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo Package installation failed. Check your internet connection and try again.
  pause
  exit /b 1
)

if not exist ".venv\.browser_ok" (
  echo Installing the Chromium browser for Playwright ^(first start only, about 150 MB^)...
  ".venv\Scripts\python.exe" -m playwright install chromium && echo ok> ".venv\.browser_ok"
  if errorlevel 1 echo Could not download Chromium - the tool will use your installed Chrome or Edge instead.
)

".venv\Scripts\python.exe" build_assets.py >nul 2>nul

echo [3/3] Starting the analyzer at http://localhost:8000
echo Keep this window open while you use the tool. Close it to stop the tool.
".venv\Scripts\python.exe" app.py
pause
