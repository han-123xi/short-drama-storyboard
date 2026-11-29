# -*- coding: utf-8 -*-
"""一键登录并推送「短剧分镜编译」到 GitHub (https://github.com/han-123xi/-.git)。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

REPO_DIR = Path.home() / ".agents" / "skills" / "短剧分镜编译"
REMOTE_URL = "https://github.com/han-123xi/short-drama-storyboard.git"


def run_git(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(REPO_DIR)] + args, check=check)


def main() -> int:
    print("========================================================")
    print("  正在推送【短剧分镜编译】到 GitHub:")
    print(f"  仓库地址: {REMOTE_URL}")
    print("  （首次运行会弹出 GitHub 浏览器登录框，点击授权后永久免密）")
    print("========================================================\n")

    if not (REPO_DIR / ".git").is_dir():
        print(f"[错误] 找不到技能 Git 仓库：{REPO_DIR}")
        return 1

    run_git(["config", "user.name", "han-123xi"], check=False)
    run_git(["config", "user.email", "han-123xi@users.noreply.github.com"], check=False)
    run_git(["remote", "set-url", "origin", REMOTE_URL], check=False)
    run_git(["branch", "-M", "main"], check=False)

    proc = run_git(["push", "-u", "origin", "main"], check=False)
    if proc.returncode != 0:
        print("\n[提示] 推送未完成。请在弹出的 GitHub 登录窗口完成浏览器授权后再试一次。")
        return proc.returncode

    print("\n[成功] 已成功推送到 https://github.com/han-123xi/short-drama-storyboard ！")
    print("您的 GitHub 凭据已存入 Windows 凭据管理器，后续 AI 更新将自动静默推送。")
    return 0


if __name__ == "__main__":
    code = main()
    if sys.stdin and sys.stdin.isatty():
        try:
            input("\n按回车键关闭窗口...")
        except EOFError:
            pass
    raise SystemExit(code)
