@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
"%USERPROFILE%\etf_venv\Scripts\python.exe" -m pip install -q flask requests pandas
"%USERPROFILE%\etf_venv\Scripts\python.exe" tests\test_offline.py > logs\offline_test.txt 2>&1
type logs\offline_test.txt
pause
