"""v5.0 专项测试：core_truth 真值库 + 数学几何推导 + composite_scene 职责强隔离 + 双轨阵型图提示词 + N-33 / N-34。"""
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
import core_truth  # noqa: E402
import core_validator  # noqa: E402
import sb  # noqa: E402
import run_tests  # noqa: E402
from PIL import Image  # noqa: E402


def main() -> int:
    failures: list[str] = []
    ruleset = sb.load_ruleset()
    tpl_direct = (ROOT / "references" / "templates" / "直投单组.txt.tpl").read_text(encoding="utf-8")
    tpl_main = (ROOT / "references" / "templates" / "分镜.md.tpl").read_text(encoding="utf-8")

    # 1) SKILL.md 仍严守 <= 6KB 红线
    skill_bytes = (ROOT / "SKILL.md").stat().st_size
    if skill_bytes > 6144:
        failures.append(f"SKILL.md 超过 6KB（当前 {skill_bytes} bytes）")

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        si, comp_i, ca, cb = p / "s.png", p / "comp.jpg", p / "a.png", p / "b.png"
        Image.new("RGB", (640, 360), (220, 220, 220)).save(si)
        Image.new("RGB", (1376, 768), (210, 210, 210)).save(comp_i)
        Image.new("RGB", (360, 640), (200, 210, 220)).save(ca)
        Image.new("RGB", (360, 640), (210, 200, 220)).save(cb)

        base = run_tests.make_baseline_doc(str(si), str(ca), str(cb))
        scene_name = base["groups"][0]["scene"]
        c1 = base["groups"][0]["present"][0]["name"]
        c2 = base["groups"][0]["present"][1]["name"]

        # 2) project_truth 真值库注入 + 数学几何自动推导 + composite_scene 职责强隔离 + 折叠块提示词
        d1 = copy.deepcopy(base)
        d1["project_truth"] = {
            "scenes": {
                scene_name: {
                    "visible_facing": "画左大床、画右房门",
                    "blind_side": "镜头后方墙面",
                    "slots": {
                        "S_LEFT": {"label": "左侧床尾地板", "anchor": "主卧左侧床尾木地板", "bg": "灰绒大床", "x": 0.30, "y": 0.70},
                        "S_RIGHT": {"label": "右侧房门空地", "anchor": "主卧中右开阔地板", "bg": "浅米灰实墙", "x": 0.72, "y": 0.65},
                        "S_FAR_RIGHT": {"label": "最右衣柜前", "anchor": "主卧最右深胡桃木衣柜前", "bg": "深胡桃木衣柜", "x": 0.90, "y": 0.60},
                    },
                }
            },
            "look_cards": {
                c1: "淡灰蓝色绸缎蕾丝不对称长吊带睡裙",
            },
        }
        d1["groups"][0]["present"][0]["pos"] = "S_LEFT"
        d1["groups"][0]["present"][1]["pos"] = "S_RIGHT"
        d1["groups"][0]["shots"][0]["onscreen"] = [c1]
        d1["groups"][0]["shots"][0]["look_at"] = c2  # c1(0.30) 看 c2(0.72) -> 必居画左三分线、目视画右
        d1["groups"][0]["shots"][1]["onscreen"] = [c2]
        d1["groups"][0]["shots"][1]["look_at"] = c1  # c2(0.72) 看 c1(0.30) -> 必居画右三分线、目视画左
        d1["groups"][0]["need_blocking_keyframe"] = True
        d1["groups"][0]["compact_spatial_with_keyframe"] = True

        core_renderer.normalize_doc(d1, ruleset)
        # 模拟挂载 composite_scene 实景定妆站位图
        for r in d1["groups"][0]["image_refs"]:
            if r.get("kind") == "scene":
                r["kind"] = "composite_scene"
                r["path"] = str(comp_i)

        txt = core_renderer.render_direct_group(d1, d1["groups"][0], ruleset, tpl_direct)
        if "不采用" not in txt or "远景小脸五官与静态质感" not in txt:
            failures.append("composite_scene 未渲染职责强隔离声明")
        if "高清电影级面部五官" not in txt:
            failures.append("含 composite_scene 时单人图未升级为高清五官权重职责")
        if f"画框内仅有{c1}一人，居画左三分线，画右留出干净" not in txt or "目视画右" not in txt:
            failures.append("数学几何未正确推导 c1(左)->c2(右) 单人负空间与视线")
        if f"画框内仅有{c2}一人，居画右三分线，画左留出干净" not in txt or "目视画左" not in txt:
            failures.append("数学几何未正确推导 c2(右)->c1(左) 单人负空间与视线")
        if "淡灰蓝色绸缎蕾丝不对称长吊带睡裙" not in core_truth.resolve_look_card(d1, d1["groups"][0], c1):
            failures.append("project_truth.look_cards 解析失败")

        ep_md = core_renderer.render_episode_markdown(d1, ruleset, tpl_main, tpl_direct, {})
        if "关键阵型图（16:9 实景定妆站位图）一键生图提示词" not in ep_md:
            failures.append("《分镜.md》未渲染双轨阵型图一键生图提示词折叠块")

        # 3) N-33 与 N-34 专项触发测试
        d2 = copy.deepcopy(base)
        core_renderer.normalize_doc(d2, ruleset)
        g = d2["groups"][0]
        g["present"][0]["pos"] = "P1"
        g["present"][1]["pos"] = "P2"
        d2["positions"]["P1"] = {"scene": scene_name, "anchor": "左", "x": 0.25, "y": 0.6}
        d2["positions"]["P2"] = {"scene": scene_name, "anchor": "中", "x": 0.55, "y": 0.6}
        d2["positions"]["P3"] = {"scene": scene_name, "anchor": "右", "x": 0.88, "y": 0.6}
        g["present"].append({"name": "配角丙", "pos": "P3", "screen_side": "画面右侧", "enter_shot": 2})
        g["present"][1]["enter_shot"] = 2

        g["shots"][0]["onscreen"] = [c1]
        g["shots"][0]["action"] = "穿浅色吊带睡裙直钉对方眼底，背景搬运工推纸箱进来"
        g["shots"][1]["onscreen"] = [c1, c2, "配角丙"]
        g["shots"][1]["scale"] = "中景"
        g["shots"][1]["composition"] = "三人平拍站在一起"
        g["shots"][1]["staging"] = "画左A、画中B、画右C"
        g["shots"][1]["action"] = f"{c2}推门进来停住"  # 漏写了同 enter_shot=2 的 配角丙
        g["shots"][2]["move_to"] = {c1: "P3"}  # c1 从 0.25 跨过 c2(0.55) 跑到 0.88，但没写 c2 转身
        g["shots"][2]["action"] = f"{c1}走到衣柜前站定"
        # 再多凑2镜并含脱下睡袍触发 mixed_costume_in_group_risk
        g["shots"].append(copy.deepcopy(g["shots"][0]))
        g["shots"][-1]["n"] = 4
        g["shots"][-1]["action"] = "慢慢脱下睡袍露出睡裙"
        g["shots"].append(copy.deepcopy(g["shots"][0]))
        g["shots"][-1]["n"] = 5

        f2 = core_validator.validate(d2, ruleset, direct_tpl_text=tpl_direct)
        s2 = {w["code"] for w in f2.soft}
        h2 = {e["code"] for e in f2.hard}
        for need in (
            "solo_shot_pull_in_risk",
            "hat_stereotype_risk",
            "vertical_crowd_flat_risk",
            "mixed_costume_in_group_risk",
            "co_entry_missing_in_shot",
            "move_turn_sync_risk",
        ):
            if need not in s2:
                failures.append(f"N-33/N-34 未捕获软提醒 {need}（soft={sorted(s2)}）")
        if "vague_costume_color_risk" not in h2:
            failures.append(f"N-35 未将泛指服装色词升级为硬门拦截（hard={sorted(h2)}, soft={sorted(s2)}）")

        # 4) N-35 专项硬门测试：指定人物资产图强绑定 + appearance_overrides 泛指词 + costume_map 错键拦截
        d3 = copy.deepcopy(base)
        d3["groups"][0]["appearance_overrides"] = {c1: "改穿素色礼服出席"}
        core_renderer.normalize_doc(d3, ruleset)
        h3 = {e["code"] for e in core_validator.validate(d3, ruleset, direct_tpl_text=tpl_direct).hard}
        if "vague_costume_color_risk" not in h3:
            failures.append(f"N-35 未拦截 appearance_overrides 泛指服装词（hard={sorted(h3)}）")

        d4 = copy.deepcopy(base)
        d4["groups"][0]["costume_map"] = {c1: f"{c1}-不存在的造型"}
        core_renderer.normalize_doc(d4, ruleset)
        h4 = {e["code"] for e in core_validator.validate(d4, ruleset, direct_tpl_text=tpl_direct).hard}
        if "costume_map_asset_missing" not in h4:
            failures.append(f"N-35 未拦截无效 costume_map 造型键（hard={sorted(h4)}）")

        d5 = copy.deepcopy(base)
        # 用户只给了变体造型键名，AI 漏填 costume_map 导致漏绑人物资产图
        d5["assets"]["人物"].pop(c1, None)
        d5["assets"]["人物"][f"{c1}-睡袍"] = str(ca)
        core_renderer.normalize_doc(d5, ruleset)
        h5 = {e["code"] for e in core_validator.validate(d5, ruleset, direct_tpl_text=tpl_direct).hard}
        if "char_asset_ref_missing" not in h5:
            failures.append(f"N-35 未拦截已提供用户资产图但漏绑进 image_refs（hard={sorted(h5)}）")

        # 正确指定 costume_map 并采用精确色名后应 0 硬门错误
        d5_ok = copy.deepcopy(d5)
        d5_ok["groups"][0]["costume_map"] = {c1: f"{c1}-睡袍"}
        core_renderer.normalize_doc(d5_ok, ruleset)
        h5_ok = [e["code"] for e in core_validator.validate(d5_ok, ruleset, direct_tpl_text=tpl_direct).hard]
        if h5_ok:
            failures.append(f"N-35 正确绑定用户人物资产图后仍误报硬门：{h5_ok}")

        # 5) N-36 专项软提醒测试（P-13 场景不变 + 人与场景相对固定 + 机位自由变化防畸变）
        d6 = copy.deepcopy(base)
        core_renderer.normalize_doc(d6, ruleset)
        g6 = d6["groups"][0]
        g6["camera_lock"] = "机位固定于诊所接待室前侧平视轴线"
        g6["shots"][0]["onscreen"] = [c1]
        g6["shots"][0]["scale"] = "中近景"
        g6["shots"][0]["action"] = f"{c1}将现金信封沿浅原木桌面推向画左"
        g6["shots"][1]["onscreen"] = [c1]
        g6["shots"][1]["scale"] = "近景"
        g6["shots"][1]["composition"] = "单人近景居画左三分线，画右留出后墙浅原木储物矮柜与浅灰等候椅虚化负空间"
        g6["shots"][2]["seconds"] = 3
        g6["shots"][2]["action"] = f"{c1}起身绕过敞开磨砂玻璃门走出走廊实墙边"
        s6 = {w["code"] for w in core_validator.validate(d6, ruleset, direct_tpl_text=tpl_direct).soft}
        for need in (
            "rigid_single_camera_lock_risk",
            "solo_cross_desk_warp_risk",
            "short_shot_doorway_traverse_risk",
            "solo_far_door_pollution_risk",
        ):
            if need not in s6:
                failures.append(f"N-36 未捕获防畸变提醒 {need}（soft={sorted(s6)}）")

    print(json.dumps({"ok": not failures, "skill_bytes": skill_bytes, "failures": failures}, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
