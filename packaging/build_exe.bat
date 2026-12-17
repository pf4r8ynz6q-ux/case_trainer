@echo off
rem Builds dist\CaseTrainer.exe (needs Python 3.9+ installed). Run it from anywhere.
cd /d "%~dp0.."
pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed --name CaseTrainer --paths . --specpath packaging app.py
xcopy /E /I /Y content dist\content
xcopy /E /I /Y plugins dist\plugins
copy /Y cfg.ini dist\cfg.ini
echo.
echo Done. Run dist\CaseTrainer.exe  (keep cfg.ini, content\ and plugins\ next to it)
pause
