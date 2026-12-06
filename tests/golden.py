"""金样本回归：保护已通过实拍验证的分镜在升级后编译输出不变。

用法：
  python tests/golden.py snapshot   # 以当前代码生成基准（仅在升级前执行一次）
  python tests/golden.py check      # 升级后对比，任何差异 exit 1

金样本数据放在 tests/golden_local/<名称>/分镜.sb.json（含项目数据，已 gitignore，不推送）。
"""
from __future__ import annotations

import difflib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import sb  # noqa: E402

GOLDEN = ROOT / "tests" / "golden_local"


def build_one(sample_dir: Path) -> tuple[int, str, dict]:
    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        shutil.copy2(sample_dir / "分镜.sb.json", wd / "分镜.sb.json")
        code, payload = sb._run_build_pipeline(wd)
        md = ""
        if code == 0:
            md = (wd / ".build_staging" / "分镜.md").read_text(encoding="utf-8")
        return code, md, payload


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    if not GOLDEN.is_dir():
        print("[golden] 未找到 tests/golden_local，跳过")
        return 0
    failed = 0
    for d in sorted(p for p in GOLDEN.iterdir() if (p / "分镜.sb.json").is_file()):
        code, md, payload = build_one(d)
        exp_md = d / "expected.md"
        exp_meta = d / "expected.json"
        meta = {"exit": code, "hard": [h.get("code") for h in payload.get("hard", [])]}
        if mode == "snapshot":
            exp_md.write_text(md, encoding="utf-8")
            exp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"[snapshot] {d.name}: exit={code} hard={len(meta['hard'])} md={len(md)}")
            continue
        old_meta = json.loads(exp_meta.read_text(encoding="utf-8"))
        old_md = exp_md.read_text(encoding="utf-8")
        if old_meta != meta or old_md != md:
            failed += 1
            print(f"[DIFF] {d.name}: exit {old_meta['exit']}->{code}")
            if old_meta["hard"] != meta["hard"]:
                print("   hard before:", old_meta["hard"][:10])
                print("   hard after :", meta["hard"][:10])
            diff = list(difflib.unified_diff(old_md.splitlines(), md.splitlines(), lineterm="", n=0))
            for line in diff[:40]:
                print("   " + line)
        else:
            print(f"[OK] {d.name}")
    print(f"[golden] {'snapshot done' if mode == 'snapshot' else ('FAILED ' + str(failed) if failed else 'ALL OK')}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
