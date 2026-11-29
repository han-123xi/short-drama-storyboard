@echo off
chcp 65001 >nul
echo ========================================================
echo   正在推送【短剧分镜编译】到 https://github.com/han-123xi/-
echo   （首次运行会弹出 GitHub 浏览器登录框，点击授权后永久免密）
echo ========================================================
cd /d "C:\Users\xi\.agents\skills\短剧分镜编译"
git branch -M main
git push -u origin main
if %errorlevel% neq 0 (
    echo.
    echo [提示] 推送未完成，请在弹出的 GitHub 登录窗口完成授权后重试。
    pause
    exit /b 1
)
echo.
echo [成功] 已成功推送到 https://github.com/han-123xi/- ！
echo 您的 GitHub 凭据已存入 Windows 凭据管理器，后续 AI 更新将自动静默推送。
pause
