@echo off
cd /d "%~dp0"
python launch.py developer
if errorlevel 1 pause
