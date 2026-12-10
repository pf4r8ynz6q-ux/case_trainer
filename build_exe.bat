@echo off
rem Builds dist\CaseTrainer.exe (needs Python 3.9+ installed)
pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed --name CaseTrainer app.py
xcopy /E /I /Y content dist\content
xcopy /E /I /Y plugins dist\plugins
copy /Y cfg.ini dist\cfg.ini
echo.
echo Done. Run dist\CaseTrainer.exe  (keep cfg.ini, content\ and plugins\ next to it)
pause
