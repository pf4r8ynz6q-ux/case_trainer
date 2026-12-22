@echo off
rem Saves a copy of the live D1 database to backups\ as an SQL file.
rem Needs Node and a Cloudflare login on this computer (once: npx wrangler login).
rem The file holds password hashes and e-mail addresses: keep it private (backups\ is git-ignored).
cd /d "%~dp0.."
if not exist backups mkdir backups
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmm"') do set STAMP=%%i
call npx wrangler d1 export sinknuckle_db --remote --output "backups\case-trainer-%STAMP%.sql"
if errorlevel 1 (echo Backup failed & exit /b 1)
echo Saved backups\case-trainer-%STAMP%.sql
