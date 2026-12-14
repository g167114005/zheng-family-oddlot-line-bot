@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 只重開主程式（改程式後用）；通道視窗不用關
set PYTHONIOENCODING=utf-8
start "零股LINE助理-主程式" cmd /k ""%USERPROFILE%\etf_venv\Scripts\python.exe" bot_app.py >> logs\bot_console.log 2>&1"
