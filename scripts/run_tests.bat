@echo off
rem Runs the test suite. "run_tests.bat d1" runs the same tests through the Cloudflare D1 code.
cd /d "%~dp0.."
python -c "import pytest, flask" 2>nul || pip install pytest -r web\requirements.txt
if /i "%~1"=="d1" set CT_TEST_BACKEND=d1
python -m pytest tests -q
pause
