@echo off
cd /d "%~dp0"
set "PY=py -3.12"
py -3.12 -V >nul 2>&1
if errorlevel 1 set "PY=python"
%PY% -c "import sys; assert (3,12)<=sys.version_info[:2]<=(3,13) and sys.maxsize>2**32" || goto failed
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
if not exist "Agent\.venv\Scripts\python.exe" %PY% -m venv Agent\.venv
"Agent\.venv\Scripts\python.exe" -m pip install -r Agent\requirements.txt || goto failed
if not exist "Agent\.env" copy "Agent\.env.example" "Agent\.env" >nul
echo Setup complete. Configure your own DEEPSEEK_API_KEY in Agent\.env before using AI.
pause
exit /b 0
:failed
echo Check 64-bit Python 3.12 and internet access, then retry.
pause
exit /b 1
