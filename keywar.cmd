@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
python "%SCRIPT_DIR%keyboard-warrior\scripts\keywar.py" %*
exit /b %ERRORLEVEL%
