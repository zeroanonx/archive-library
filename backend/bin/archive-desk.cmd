@echo off
setlocal
set "PYTHONUTF8=1"
python "%~dp0archive-desk" %*
exit /b %errorlevel%
