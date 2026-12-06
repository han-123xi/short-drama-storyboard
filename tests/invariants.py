"""不变量回归测试（I1–I8）：保护用户核心需求在升级重构过程中永不退化。

运行：
  python tests/invariants.py
"""
from __future__ import annotations

import json
import subprocess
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


def assert_true(cond: bool, msg: str, failures: list[str]):
    if not cond:
        failures.append(msg)


def main() -> int:
    failures: list[str] = []
    skill_md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    ruleset = sb.load_ruleset()

    # I1: 4步流水线与关键命令行参数兼容
    parser = sb.build_parser()
    sub_actions = [a for a in parser._actions if getattr(a, "choices", None)]
    cmds = set(sub_actions[0].choices.keys()) if sub_actions else set()
    for need in ("prepare", "build", "publish", "crop-portrait"):
        assert_true(need in cmds, f"I1 缺失子命令：{need}", failures)
    build_args = parser.parse_args(["build", "--dir", ".", "--lock-from", "a", "--editable-groups", "1,2", "--dual-variant"])
    assert_true(build_args.lock_from == "a" and build_args.editable_groups == "1,2" and build_args.dual_variant,
                "I1 build 参数不兼容", failures)

    # I2: 拍前确认卡 + 直接出稿跳过口令保留
    assert_true("拍前确认卡" in skill_md and "直接出稿" in skill_md,
                "I2 SKILL.md 丢失拍前确认卡或直接出稿跳过口令", failures)

    # I3: 一集一个 分镜.md，输出到用户指定目录，绝不误删该目录原有文件
    with tempfile.TemporaryDirectory() as td:
        wd = Path(td) / "work"
        out_dir = Path(td) / "user_custom_out"
        wd.mkdir()
        out_dir.mkdir()
        keep_file = out_dir / "keep_me.txt"
        keep_file.write_text("do not delete", encoding="utf-8")

        from PIL import Image
        img_dir = Path(td) / "imgs"
        img_dir.mkdir()
        scene_img = img_dir / "scene.png"
        char_a = img_dir / "char_a.png"
        char_b = img_dir / "char_b.png"
        Image.new("RGB", (640, 360), (220, 220, 220)).save(scene_img)
        Image.new("RGB", (360, 640), (200, 210, 220)).save(char_a)
        Image.new("RGB", (360, 640), (210, 200, 220)).save(char_b)

        doc = run_tests.make_baseline_doc(str(scene_img), str(char_a), str(char_b))
        (wd / "分镜.sb.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        code, payload = sb._run_build_pipeline(wd)
        assert_true(code == 0, f"I3 baseline build 失败：{payload.get('hard', [])[:2]}", failures)
        if code == 0:
            audit_rec = {
                "verdict": "PASS",
                "mode": "subagent",
                "round": 1,
                "sb_sha256": payload["sb_sha256"],
                "summary": "invariants test pass",
                "checks": [
                    {"id": cid, "status": "PASS", "evidence": f"已逐镜核验第1-2组各镜，{cid} 各项要求全部符合原剧本与实景锚点"}
                    for cid in ["J-001", "J-002", "J-003", "J-004", "J-005", "A-001", "A-002", "A-003"]
                ],
            }
            (wd / "审片记录.json").write_text(json.dumps(audit_rec, ensure_ascii=False, indent=2), encoding="utf-8")
            p_args = parser.parse_args(["publish", "--dir", str(wd), "--out", str(out_dir)])
            p_code = sb.cmd_publish(p_args)
            assert_true(p_code == 0, "I3 publish 返回非 0", failures)
            assert_true((out_dir / "分镜.md").is_file(), "I3 未输出单一 分镜.md", failures)
            assert_true(keep_file.is_file() and keep_file.read_text(encoding="utf-8") == "do not delete",
                        "I3 publish 误删或修改了用户目录已有文件", failures)
            md_txt = (out_dir / "分镜.md").read_text(encoding="utf-8")
            # I4: @标签乱序上传清单
            assert_true("任意顺序" in md_txt and "@" in md_txt, "I4 缺少乱序 @标签上传清单", failures)

    # I5: 四段表演链、声音地形图、onscreen、听者差异化、双档松紧、群演分层保留
    rule_ids = {r.get("id") for r in (ruleset.get("rules") or [])}
    for rid in ("N-15", "N-17", "N-18", "N-19", "N-27", "N-28"):
        assert_true(rid in rule_ids, f"I5 缺失核心规则：{rid}", failures)
    perf_out = core_renderer._compose_shot_performance(
        {"pre_beat": "A", "perceive": "B", "action": "C", "residue": "D"}, {}
    )
    assert_true(perf_out == "A，B，C，D", f"I5 四段表演链渲染异常：{perf_out}", failures)
    assert_true("双档松紧" in skill_md and "分层活人感" in skill_md,
                "I5 SKILL.md 丢失双档松紧或群演分层约定", failures)

    # I6: 金样本零差异
    g_proc = subprocess.run([sys.executable, str(ROOT / "tests" / "golden.py"), "check"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert_true(g_proc.returncode == 0, f"I6 金样本回归失败：\n{g_proc.stdout}\n{g_proc.stderr}", failures)

    # I7: GitHub 推送前询问用户
    assert_true("询问用户确认后再执行 `git push`" in skill_md, "I7 SKILL.md 丢失 GitHub 推送前确认红线", failures)

    # I8: v4/v5 新增检查默认 soft（提醒），可通过 params.mode 控制
    for r in (ruleset.get("rules") or []):
        if str(r.get("stage") or "").startswith(("v4-", "v5-")):
            mode = (r.get("params") or {}).get("mode", "soft")
            assert_true(mode == "soft", f"I8 新增规则 {r.get('id')} 未默认设为 soft 提醒（当前={mode}）", failures)

    result = {"ok": not failures, "invariants_checked": 8, "failures": failures}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
