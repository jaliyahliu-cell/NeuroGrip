@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" launch.py all
if errorlevel 1 pause
