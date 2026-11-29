@echo off
chcp 65001 >nul
echo 正在为您安装 / 更新【短剧分镜编译】全局技能...
python "%~dp0install.py"
if %errorlevel% neq 0 (
    echo.
    echo [错误] 安装失败，请确认本机已安装 Python 3.9+ 并已加入 PATH。
    pause
    exit /b 1
)
echo.
echo [完成] 您可以按任意键关闭此窗口。
pause
