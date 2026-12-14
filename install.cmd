@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Потрібен Python 3.10 або новіший: https://www.python.org/downloads/windows/
  pause
  exit /b 1
)
py -3 install.py
if errorlevel 1 pause
