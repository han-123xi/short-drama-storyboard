"""阶段 A（v4-A）空间锁定专项测试：N-29 / N-30 / N-31 + mode 切换 + HARD CUT 开关。"""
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

        # 1) N-29：构造相邻两组，测试手持物/姿态/服装覆盖/同侧顺序断裂均被 soft 捕获
        d1 = copy.deepcopy(base)
        g1 = copy.deepcopy(d1["groups"][0])
        g2 = copy.deepcopy(d1["groups"][0])
        g2["n"] = 2
        g2["transition_note"] = "承接上组站位继续对峙"
        g1["end_present"] = copy.deepcopy(g1["present"])
        g1["end_present"][0]["holding"] = "手持浅驼色手提包"
        g1["end_present"][0]["posture"] = "端坐椅上"
        g1["appearance_overrides"] = {g1["end_present"][0]["name"]: "摘下领带"}
        g2["present"][0]["holding"] = ""
        g2["present"][0]["posture"] = "笔直站立"
        g2["appearance_overrides"] = {}
        d1["groups"] = [g1, g2]
        f1 = core_validator.validate(d1, ruleset, direct_tpl_text=tpl_direct)
        soft_codes = {w["code"] for w in f1.soft}
        for need in ("handoff_holding_drift", "handoff_posture_drift", "handoff_costume_override_drift"):
            if need not in soft_codes:
                failures.append(f"N-29 未捕获 {need}（soft={sorted(soft_codes)}）")

        # 2) N-29 升 hard 模式验证
        rs_hard = copy.deepcopy(ruleset)
        for r in rs_hard["rules"]:
            if r.get("id") == "N-29":
                r["params"]["mode"] = "hard"
        f1h = core_validator.validate(d1, rs_hard, direct_tpl_text=tpl_direct)
        hard_codes = {h["code"] for h in f1h.hard}
        if "handoff_holding_drift" not in hard_codes:
            failures.append(f"N-29 mode=hard 未升级拦截（hard={sorted(hard_codes)}）")

        # 3) N-30：单场景图反打中景 + 盲区词泄漏
        d2 = copy.deepcopy(base)
        d2["visual_design"]["scene_views"] = {
            d2["groups"][0]["scene"]: {"visible_facing": "正面大厅", "blind_side": "电梯厅背面消防门"}
        }
        d2["groups"][0]["camera_side"] = "B"
        d2["groups"][0]["shots"][0]["scale"] = "中景"
        d2["groups"][0]["shots"][0]["composition"] = "正面平拍背景可见电梯厅背面消防门"
        f2 = core_validator.validate(d2, ruleset, direct_tpl_text=tpl_direct)
        s2 = {w["code"] for w in f2.soft}
        for need in ("camera_feasibility_blind_side", "camera_blind_side_leak"):
            if need not in s2:
                failures.append(f"N-30 未捕获 {need}（soft={sorted(s2)}）")

        # 4) N-31：新场景首镜特写 + 软转场词 + hard_cut_explicit 渲染开关
        d3 = copy.deepcopy(base)
        d3["groups"][0]["shots"][0]["scale"] = "特写"
        d3["groups"][0]["shots"][1]["action"] = "缓慢切到对方反应，眼神微顿"
        f3 = core_validator.validate(d3, ruleset, direct_tpl_text=tpl_direct)
        s3 = {w["code"] for w in f3.soft}
        for need in ("scene_open_anchor_hint", "soft_transition_risk"):
            if need not in s3:
                failures.append(f"N-31 未捕获 {need}（soft={sorted(s3)}）")

        d3_off = core_renderer.render_direct_group(d3, d3["groups"][0], ruleset, tpl_direct)
        d3["meta"]["hard_cut_explicit"] = True
        d3_on = core_renderer.render_direct_group(d3, d3["groups"][0], ruleset, tpl_direct)
        if "[HARD CUT]" in d3_off or "[HARD CUT]" not in d3_on:
            failures.append("hard_cut_explicit 开关行为异常")

    print(json.dumps({"ok": not failures, "failures": failures}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
