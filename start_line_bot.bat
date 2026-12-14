@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem ===== 零股 LINE 助理：一鍵啟動（MSI）=====
rem 1) 安裝套件  2) 檢查 Ollama  3) 開主程式（另一個視窗）  4) 開通道並自動設定 LINE webhook
if not exist logs mkdir logs
set PY=%USERPROFILE%\etf_venv\Scripts\python.exe
set PYTHONIOENCODING=utf-8
set SL=logs\start.log
echo ===== start %date% %time% ===== >> %SL%
if not exist ".env" if not exist ".env.txt" (
  echo 找不到 .env >> %SL%
  echo 找不到 .env，請先複製 .env.example 成 .env 並填入 LINE 金鑰。
  pause & exit /b 1
)
echo [pip] >> %SL%
"%PY%" -m pip install -q flask requests pandas >> %SL% 2>&1
echo [ollama] >> %SL%
"%PY%" -c "import requests;requests.get('http://localhost:11434/api/tags',timeout=5);print('ollama ok')" >> %SL% 2>&1 || (
  echo Ollama 沒有開，正在啟動… >> %SL%
  start "" ollama serve
  timeout /t 8 >nul
)
echo [bot] >> %SL%
"%PY%" -c "import requests;requests.get('http://127.0.0.1:8765/health',timeout=3)" >nul 2>&1 && (
  echo 主程式已在執行，不重開 >> %SL%
) || (
  start "零股LINE助理-主程式" cmd /k ""%PY%" bot_app.py >> logs\bot_console.log 2>&1"
)
echo [tunnel] >> %SL%
"%PY%" tunnel.py
echo tunnel 結束 %time% >> %SL%
pause
