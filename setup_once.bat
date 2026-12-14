@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist logs mkdir logs
set PY=%USERPROFILE%\etf_venv\Scripts\python.exe
set LOG=logs\setup.log
echo ===== setup %date% %time% ===== > %LOG%
echo [GPU] >> %LOG%
nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv >> %LOG% 2>&1
echo [cloudflared] >> %LOG%
where cloudflared >> %LOG% 2>&1 || winget install --id Cloudflare.cloudflared -e --silent --accept-source-agreements --accept-package-agreements >> %LOG% 2>&1
echo [python packages] >> %LOG%
"%PY%" -m pip install -q flask requests pandas >> %LOG% 2>&1
echo [ollama list] >> %LOG%
ollama list >> %LOG% 2>&1
echo [vision check] >> %LOG%
"%PY%" setup_vision.py >> %LOG% 2>&1
echo [offline tests] >> %LOG%
set PYTHONIOENCODING=utf-8
"%PY%" tests\test_offline.py >> %LOG% 2>&1
echo ===== done %time% ===== >> %LOG%
