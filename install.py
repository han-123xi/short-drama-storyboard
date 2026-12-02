# -*- coding: utf-8 -*-
"""短剧分镜编译（Seedance 2.5 一次成片引擎）跨电脑一键安装 / 更新脚本。

功能：
1. 自动检查并安装 Pillow 图像依赖（唯一外部依赖）；
2. 将技能包安装到当前电脑的 ~/.agents/skills/短剧分镜编译（若当前脚本已在该目录则原地校验）；
3. 自动同步挂载到 Antigravity (~/.gemini/config/skills)、Claude Code (~/.claude/skills)、Codex (~/.codex/skills)、DSH (~/.dsh/skills)；
   Windows 优先使用目录联接（mklink /J，四端实时共享同一真源），macOS/Linux 使用软链接，失败则回退为完整复制；
4. 自动执行 71 项全量回归测试验收，确保新电脑立即可用。
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

SKILL_NAME = "短剧分镜编译"
HERE = Path(__file__).resolve().parent
HOME = Path.home()
CANONICAL_DIR = HOME / ".agents" / "skills" / SKILL_NAME
MOUNT_TARGETS = [
    HOME / ".gemini" / "config" / "skills" / SKILL_NAME,
    HOME / ".claude" / "skills" / SKILL_NAME,
    HOME / ".codex" / "skills" / SKILL_NAME,
    HOME / ".dsh" / "skills" / SKILL_NAME,
]

IGNORE_NAMES = {".git", "__pycache__", ".pytest_cache", ".build_staging"}


def ensure_pillow() -> None:
    try:
        import PIL  # noqa: F401
        print("[1/4] Pillow 依赖已就绪。")
    except ImportError:
        print("[1/4] 正在自动安装 Pillow 图像库...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pillow"])


def copy_skill_tree(src: Path, dst: Path) -> None:
    if dst.exists() or dst.is_symlink():
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        else:
            shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, ignore=lambda _d, names: [n for n in names if n in IGNORE_NAMES])


def link_or_copy(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if platform.system() == "Windows" and dst.is_dir():
            # rmdir 删除 Windows 目录联接而不删源目录内容
            subprocess.run(["cmd", "/c", "rmdir", str(dst)], capture_output=True)
        if dst.exists() or dst.is_symlink():
            if dst.is_symlink() or dst.is_file():
                dst.unlink()
            else:
                shutil.rmtree(dst)

    if platform.system() == "Windows":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(dst), str(src)],
            capture_output=True, text=True,
        )
        if proc.returncode == 0 and dst.exists():
            return "目录联接 (Junction)"
    else:
        try:
            dst.symlink_to(src, target_is_directory=True)
            return "软链接 (Symlink)"
        except OSError:
            pass

    copy_skill_tree(src, dst)
    return "目录复制 (Copy)"


def main() -> int:
    print(f"=== 开始安装 / 更新「{SKILL_NAME}」 ===")
    ensure_pillow()

    if HERE.resolve() != CANONICAL_DIR.resolve():
        print(f"[2/4] 正在安装主技能目录 -> {CANONICAL_DIR}")
        copy_skill_tree(HERE, CANONICAL_DIR)
    else:
        print(f"[2/4] 当前已在主技能目录 -> {CANONICAL_DIR}")

    print("[3/4] 正在同步挂载到各智能体技能目录：")
    for target in MOUNT_TARGETS:
        mode = link_or_copy(CANONICAL_DIR, target)
        print(f"  - {target} [{mode}]")

    print("[4/4] 正在运行 71 项全量回归测试验收...")
    test_script = CANONICAL_DIR / "tests" / "run_tests.py"
    proc = subprocess.run([sys.executable, str(test_script)], text=True)
    if proc.returncode != 0:
        print("× 自检未通过，请检查上方报错信息。", file=sys.stderr)
        return 1

    print("\n√ 安装与 71 项门禁自检全部通过！")
    print(f"  主安装路径：{CANONICAL_DIR}")
    print("  已支持终端：Antigravity / Claude Code / Codex / DSH")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
