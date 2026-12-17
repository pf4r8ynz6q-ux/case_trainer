@echo off
rem Starts the desktop app. Double-click it, or run scripts\run_desktop.bat from anywhere.
cd /d "%~dp0.."
python app.py
if errorlevel 1 pause
