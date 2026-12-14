@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
title 零股LINE助理-完整v6.8
"%USERPROFILE%\etf_venv\Scripts\python.exe" run_full_now.py
pause
