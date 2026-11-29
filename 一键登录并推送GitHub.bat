@echo off
python -c "import pathlib, runpy; runpy.run_path(str(pathlib.Path.home() / '.agents/skills/\u77ed\u5267\u5206\u955c\u7f16\u8bd1/scripts/push_github.py'), run_name='__main__')"
if %errorlevel% neq 0 (
    pause
    exit /b 1
)
pause
