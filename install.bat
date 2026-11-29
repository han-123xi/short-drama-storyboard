@echo off
python "%~dp0install.py"
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Install failed. Please make sure Python 3.9+ is installed and in PATH.
    pause
    exit /b 1
)
echo.
pause
