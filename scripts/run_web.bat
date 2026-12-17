@echo off
rem Starts the website for development: http://127.0.0.1:5000  (stop it with Ctrl+C).
rem E-mails (confirmation, password reset) are printed in this window instead of being sent.
rem Set CT_MAIL, CT_D1_* and so on before running this file to try other settings (docs\WEB.md).
cd /d "%~dp0.."
python -c "import flask" 2>nul || pip install -r web\requirements.txt
set CT_DEV=1
if not defined CT_MAIL set CT_MAIL=console
echo.
echo Open http://127.0.0.1:5000
echo.
python -m web.wsgi
pause
