@echo off
cd /d "%~dp0"
python launch.py all
if errorlevel 1 pause
