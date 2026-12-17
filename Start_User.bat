@echo off
cd /d "%~dp0"
python launch.py user
if errorlevel 1 pause
