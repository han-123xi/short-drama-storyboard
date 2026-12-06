"""阶段 B（v4-B）表演专项测试：N-32 原地动力学/冻结句/笑意渐建 + 性格基线审片包渲染。"""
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
import core_validator  # noqa: E402
import sb  # noqa: E402
import run_tests  # noqa: E402
from PIL import Image  # noqa: E402


def main() -> int:
    failures: list[str] = []
    ruleset = sb.load_ruleset()
    tpl_direct = (ROOT / "references" / "templates" / "直投单组.txt.tpl").read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        si, ca, cb = p / "s.png", p / "a.png", p / "b.png"
        Image.new("RGB", (640, 360), (220, 220, 220)).save(si)
        Image.new("RGB", (360, 640), (200, 210, 220)).save(ca)
        Image.new("RGB", (360, 640), (210, 200, 220)).save(cb)

        base = run_tests.make_baseline_doc(str(si), str(ca), str(cb))
        core_renderer.normalize_doc(base, ruleset)

        # 1) 触发 N-32 三项提醒
        d1 = copy.deepcopy(base)
        d1["groups"][0]["shots"][0]["action"] = "主角前迈半步，眼神一直锁着对方，随即露齿大笑"
        f1 = core_validator.validate(d1, ruleset, direct_tpl_text=tpl_direct)
        s1 = {w["code"] for w in f1.soft}
        for need in ("untracked_locomotion_risk", "frozen_phrase_risk", "abrupt_smile_risk"):
            if need not in s1:
                failures.append(f"N-32 未捕获 {need}（soft={sorted(s1)}）")

        # 2) 显式登记 move_to 后，不应误报 untracked_locomotion_risk
        d2 = copy.deepcopy(d1)
        cname = d2["groups"][0]["present"][0]["name"]
        d2["groups"][0]["shots"][0]["move_to"] = {cname: "P2"}
        f2 = core_validator.validate(d2, ruleset, direct_tpl_text=tpl_direct)
        s2 = {w["code"] for w in f2.soft}
        if "untracked_locomotion_risk" in s2:
            failures.append("已登记 move_to 仍误报 untracked_locomotion_risk")

        # 3) 性格基线/偏离指纹渲染进审片焦点包
        d2["character_acting"] = {
            cname: {"baseline": "常态冷峻克制", "tell": "耳前咬肌微鼓", "intent": "施压", "rhythm": "慢半拍", "avoid": "大吼", "listen": "下颌微收"}
        }
        pkt = core_renderer.render_auditor_packet(d2, "deadbeef", [])
        if "基线=常态冷峻克制" not in pkt or "偏离指纹=耳前咬肌微鼓" not in pkt:
            failures.append("审片焦点包未渲染性格基线与偏离指纹")

    print(json.dumps({"ok": not failures, "failures": failures}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
