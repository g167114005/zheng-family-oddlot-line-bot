@echo off
chcp 65001 >nul
cd /d "%~dp0"
set OUT=logs\diag_appcontrol.txt
echo ===== 診斷：誰擋了 torch（只讀取，不改任何設定） ===== > %OUT%
echo %date% %time% >> %OUT%
echo. >> %OUT%
echo [1] 智慧型應用程式控制狀態 0=關 1=開 2=評估 >> %OUT%
reg query "HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy" /v VerifiedAndReputablePolicyState >> %OUT% 2>&1
echo. >> %OUT%
echo [2] Device Guard / 程式碼完整性原則 >> %OUT%
powershell -NoProfile -Command "Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard | Format-List CodeIntegrityPolicyEnforcementStatus,UsermodeCodeIntegrityPolicyEnforcementStatus,SecurityServicesRunning" >> %OUT% 2>&1
powershell -NoProfile -Command "Get-ChildItem C:\Windows\System32\CodeIntegrity\CiPolicies\Active -ErrorAction SilentlyContinue | Format-Table Name,LastWriteTime" >> %OUT% 2>&1
echo. >> %OUT%
echo [3] 最近的封鎖事件（CodeIntegrity） >> %OUT%
powershell -NoProfile -Command "Get-WinEvent -LogName 'Microsoft-Windows-CodeIntegrity/Operational' -MaxEvents 15 | Format-List TimeCreated,Id,Message" >> %OUT% 2>&1
echo. >> %OUT%
echo [4] torch 檔案與簽章 >> %OUT%
set T=%USERPROFILE%\etf_venv\Lib\site-packages\torch\lib
powershell -NoProfile -Command "Get-ChildItem '%T%\torch_python.dll','%T%\c10.dll','%T%\torch_cpu.dll' | Format-Table Name,Length,LastWriteTime; Get-AuthenticodeSignature '%T%\torch_python.dll' | Format-List Status,StatusMessage" >> %OUT% 2>&1
"%USERPROFILE%\etf_venv\Scripts\python.exe" -m pip show torch >> %OUT% 2>&1
echo. >> %OUT%
echo [5] 直接試載入 torch >> %OUT%
"%USERPROFILE%\etf_venv\Scripts\python.exe" -c "import torch; print('torch OK', torch.__version__, torch.cuda.is_available())" >> %OUT% 2>&1
echo. >> %OUT%
echo [6] 最近安裝的 Windows 更新 >> %OUT%
powershell -NoProfile -Command "Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 5 | Format-Table HotFixID,InstalledOn,Description" >> %OUT% 2>&1
echo 完成 >> %OUT%
