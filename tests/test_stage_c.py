"""阶段 C（v4-C）减负专项测试：SKILL.md 瘦身、lessons.md 经验库、精简排除词开关。"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import core_renderer  # noqa: E402
import sb  # noqa: E402
import run_tests  # noqa: E402
from PIL import Image  # noqa: E402


def main() -> int:
    failures: list[str] = []

    # 1) SKILL.md <= 6KB
    skill_size = (ROOT / "SKILL.md").stat().st_size
    if skill_size > 6144:
        failures.append(f"SKILL.md 超过 6KB 瘦身目标（当前 {skill_size} bytes）")

    # 2) lessons.md 存在且含 P / O 层
    lessons = ROOT / "references" / "lessons.md"
    if not lessons.is_file():
        failures.append("缺少 references/lessons.md")
    else:
        lt = lessons.read_text(encoding="utf-8")
        if "P 层" not in lt or "O 层" not in lt:
            failures.append("lessons.md 缺少 P / O 分层结构")

    # 3) 精简排除词模式默认关闭，开启后基础排除项 <= 8 条
    ruleset = sb.load_ruleset()
    if ruleset["params"].get("精简排除词模式") is not False:
        failures.append("精简排除词模式未默认关闭")

    tpl_direct = (ROOT / "references" / "templates" / "直投单组.txt.tpl").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        si, ca, cb = p / "s.png", p / "a.png", p / "b.png"
        Image.new("RGB", (640, 360), (220, 220, 220)).save(si)
        Image.new("RGB", (360, 640), (200, 210, 220)).save(ca)
        Image.new("RGB", (360, 640), (210, 200, 220)).save(cb)

        doc = run_tests.make_baseline_doc(str(si), str(ca), str(cb))
        core_renderer.normalize_doc(doc, ruleset)
        out_full = core_renderer.render_direct_group(doc, doc["groups"][0], ruleset, tpl_direct)

        doc_compact = copy.deepcopy(doc)
        doc_compact.setdefault("params", {})["精简排除词模式"] = True
        out_compact = core_renderer.render_direct_group(doc_compact, doc_compact["groups"][0], ruleset, tpl_direct)

        excl_line = [ln for ln in out_compact.splitlines() if "换脸" in ln][-1]
        items = [x for x in excl_line.split("：")[-1].rstrip("。").split("、") if x.strip()]
        if len(items) > 8:
            failures.append(f"精简排除词模式开启后排除项仍超过 8 条（实际 {len(items)} 条）")
        if len(out_compact) >= len(out_full):
            failures.append("精简排除词模式未显著缩短排除段")

    print(json.dumps({"ok": not failures, "skill_bytes": skill_size, "failures": failures}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
