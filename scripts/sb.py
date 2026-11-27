# -*- coding: utf-8 -*-
"""短剧分镜编译 Skill 唯一命令行入口：sb.py

子命令：
  prepare        读取 .md/.docx 剧本与资产目录 -> 抽取100%台词与△动作 -> 测算时长下界 -> 出0.01网格图 -> 生成 分镜.sb.json
  crop-portrait  从横版角色设定板切出干净无字单人正视图（供同组 >5 人时稳定绑定）
  build          自动归一化 -> 局部返修保护锁检查 -> 37条M层机器硬门 -> 生成 .build_staging 预览与《审片焦点包.md》
  publish        复验M层全绿 + 核验《审片记录.json》通过且SHA-256与当前草稿一致 -> 原子发布 直投/*.txt + 上传清单.txt + 审阅稿.md + 调度图
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
REF_DIR = SKILL_ROOT / "references"
RULES_PATH = REF_DIR / "rules.json"
TPL_DIR = REF_DIR / "templates"

sys.path.insert(0, str(HERE))
import core_diagram
import core_renderer
import core_validator
import core_voice

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def read_json_strict(path: Path) -> dict:
    def no_dup(pairs):
        out = {}
        for k, v in pairs:
            if k in out:
                raise ValueError(f"JSON 存在重复键：{k}")
            out[k] = v
        return out

    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=no_dup)


def load_ruleset() -> dict:
    return read_json_strict(RULES_PATH)


def scan_media_dir(folder: str | None, exts: set[str]) -> dict[str, str]:
    if not folder:
        return {}
    p = Path(folder).resolve()
    if not p.is_dir():
        return {}
    out = {}
    for item in sorted(p.iterdir()):
        if item.is_file() and item.suffix.lower() in exts:
            out[item.stem] = str(item)
    return out


def _retry_move(src: Path, dst: Path, attempts: int = 6) -> None:
    last = None
    for i in range(attempts):
        try:
            shutil.move(str(src), str(dst))
            return
        except OSError as exc:
            last = exc
            time.sleep(0.2 * (i + 1))
    raise last


def atomic_publish(staging: Path, final: Path) -> None:
    final.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if final.exists():
        backup = final.with_name(final.name + ".previous")
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        _retry_move(final, backup)
    try:
        _retry_move(staging, final)
    except OSError:
        if backup is not None and not final.exists():
            _retry_move(backup, final)
        raise
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)


# ---------------- Subcommand: prepare ----------------

def cmd_prepare(args) -> int:
    source = Path(args.source).resolve()
    if not source.is_file():
        print(json.dumps({"ok": False, "error": f"找不到剧本文件：{source}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    out_dir = Path(args.out).resolve()
    target = out_dir / "分镜.sb.json"
    if target.exists() and not args.overwrite:
        print(json.dumps({"ok": False, "error": f"已存在 {target}，如需覆盖请加 --overwrite"}, ensure_ascii=False), file=sys.stderr)
        return 2

    ruleset = load_ruleset()
    params = ruleset["params"]
    if args.profile not in (ruleset.get("profiles") or {}):
        print(json.dumps({"ok": False, "error": f"未知风格预设：{args.profile}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    lines = core_voice.read_script_lines(source)
    parsed = core_voice.parse_script(
        lines=lines,
        target_lang=args.lang,
        standard_rates=params["标准语速"],
        post_markers=params["后期过滤词"],
    )

    ep_match = core_voice.EPISODE_RE.search(source.name) or core_voice.EPISODE_RE.search("\n".join(lines[:15]))
    episode = args.episode or (f"第{int(ep_match.group(1)):02d}集" if ep_match else "第01集")
    title = args.title or source.parent.parent.name or "未命名短剧"
    version = args.version or out_dir.name or "v01"

    scenes = scan_media_dir(args.scenes, IMAGE_EXTS)
    chars = scan_media_dir(args.chars, IMAGE_EXTS)
    props = scan_media_dir(args.props, IMAGE_EXTS)
    voices_raw = scan_media_dir(args.voices, AUDIO_EXTS)
    voices = {k: {"path": v, "desc": f"{k}固定参考音频"} for k, v in voices_raw.items()}

    # 为剧本中开口但尚未放音频文件的角色建立占位提示
    for spk in parsed["speakers"]:
        if spk not in voices:
            voices[spk] = {"path": f"[待上传角色音频: {spk}]", "desc": f"{spk}固定音色参考音频"}

    # 生成场景 0.01 辅助测量网格图
    grid_reports = []
    if scenes:
        grid_dir = out_dir / "辅助网格"
        for sname, spath in scenes.items():
            # 跳过定妆合成副本重复打网格，或一并打网格方便精确取点
            rep = core_diagram.render_coordinate_grid(Path(spath), grid_dir / f"{sname}_grid.png")
            grid_reports.append(rep)

    vo_speakers = sorted({
        i["speaker"] for i in parsed["source_items"] if i.get("voice_type") == "VO"
    } - {
        i["speaker"] for i in parsed["source_items"] if i.get("voice_type") != "VO"
    })

    budget_hi = int((params.get("目标总时长") or [90, 120])[1])
    max_rec_groups = int((params.get("建议分组区间") or [5, 7])[1])
    over_budget = parsed["physical_floor_seconds"] > budget_hi or parsed["estimated_min_groups"] > max_rec_groups

    crowd_warning = len(parsed["speakers"]) >= int(params.get("多人定妆合成阈值", 6))

    doc = {
        "meta": {
            "剧名": title,
            "集数": episode,
            "版本": version,
            "profile": args.profile,
            "source_path": str(source),
            "source_sha256": sha256_file(source),
            "created_at": now_iso(),
            "compiler_version": "1.0.0",
            "over_budget_approved": bool(args.approve_over_budget) if over_budget else True,
        },
        "params": {
            "台词语言": args.lang,
            "画面比例": (ruleset["profiles"][args.profile].get("overrides") or {}).get("画面比例", params["画面比例"]),
        },
        "cost": {
            "dialogue_count": len(parsed["source_items"]),
            "action_count": len(parsed["source_actions"]),
            "voice_total_seconds": parsed["voice_total_seconds"],
            "physical_floor_seconds": parsed["physical_floor_seconds"],
            "estimated_min_groups": parsed["estimated_min_groups"],
            "requires_user_decision": over_budget,
            "filtered_post_markers": parsed["filtered_markers"],
            "long_lines_over_4s": [i["id"] for i in parsed["source_items"] if i.get("over_4s")],
        },
        "visual_design": {
            "arc": "",
            "motif_prop": "",
            "scene_lights": "",
        },
        "assets": {
            "人物": chars,
            "单人切图": {},
            "音色": voices,
            "场景": scenes,
            "道具": props,
            "身高比例": "",
        },
        "vo_characters": vo_speakers,
        "source_items": parsed["source_items"],
        "source_actions": parsed["source_actions"],
        "positions": {},
        "routes": [],
        "groups": [],
        "notes": {
            "user_requirements": [],
            "scene_grids": grid_reports,
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".sb.json.tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)

    alerts = []
    if over_budget and not args.approve_over_budget:
        alerts.append(
            f"【必须暂停询问用户】本集纯语音 {parsed['voice_total_seconds']}s，物理下界约 {parsed['physical_floor_seconds']}s（至少需 {parsed['estimated_min_groups']} 组），超出 120s/7组常规上限！请先问用户：删减剧本/拆上下集，还是允许本集扩组（获准后将 meta.over_budget_approved 设为 true）。"
        )
    if crowd_warning:
        alerts.append(
            f"【多人复杂场提示】本集开口角色达 {len(parsed['speakers'])} 人（≥6人），若同场出现 ≥6 人，请先准备多人实景定妆合成图并用 crop-portrait 切出干净无字单人图。"
        )
    if doc["cost"]["long_lines_over_4s"]:
        alerts.append(
            f"【超4秒长句提示】以下台词按标准语速超过 4.0 秒：{doc['cost']['long_lines_over_4s']}，拆镜时请在自然逗号/气口拆成前后两半接入相邻两镜，严禁重复整句。"
        )

    print(json.dumps({
        "ok": True,
        "sb_json": str(target),
        "dialogue_count": len(parsed["source_items"]),
        "action_count": len(parsed["source_actions"]),
        "voice_total_seconds": parsed["voice_total_seconds"],
        "physical_floor_seconds": parsed["physical_floor_seconds"],
        "estimated_min_groups": parsed["estimated_min_groups"],
        "requires_user_decision": over_budget and not args.approve_over_budget,
        "scene_grids": [g["grid_image"] for g in grid_reports],
        "alerts": alerts,
    }, ensure_ascii=False, indent=2))
    return 0


# ---------------- Subcommand: crop-portrait ----------------

def cmd_crop_portrait(args) -> int:
    src = Path(args.input).resolve()
    out = Path(args.out).resolve()
    box = None
    if args.box:
        parts = [float(x.strip()) for x in args.box.split(",")]
        if len(parts) != 4:
            print(json.dumps({"ok": False, "error": "--box 须为 x1,y1,x2,y2 四个 0-1 浮点数"}, ensure_ascii=False), file=sys.stderr)
            return 2
        box = (parts[0], parts[1], parts[2], parts[3])
    saved = core_diagram.crop_clean_portrait(src, out, box)
    print(json.dumps({"ok": True, "out": str(saved)}, ensure_ascii=False, indent=2))
    return 0


# ---------------- Partial Revision Lock ----------------

def verify_partial_lock(current_doc: dict, lock_from_dir: str | None, editable_groups_str: str | None) -> list[str]:
    if not lock_from_dir:
        return []
    base_path = Path(lock_from_dir).resolve() / "分镜.sb.json"
    if not base_path.is_file():
        return [f"找不到修订基线文件：{base_path}"]
    base_doc = read_json_strict(base_path)
    editable = {int(x.strip()) for x in (editable_groups_str or "").split(",") if x.strip().isdigit()}
    if not editable:
        return ["启用了 --lock-from 但未通过 --editable-groups 指定允许修改的组号"]

    base_groups = {int(g.get("n", i + 1)): g for i, g in enumerate(base_doc.get("groups") or [])}
    cur_groups = {int(g.get("n", i + 1)): g for i, g in enumerate(current_doc.get("groups") or [])}
    errors = []
    for gn, bg in base_groups.items():
        if gn in editable:
            continue
        if gn not in cur_groups:
            errors.append(f"受保护的第 {gn} 组被删除（仅允许修改第 {sorted(editable)} 组）")
            continue
        b_bytes = json.dumps(bg, ensure_ascii=False, sort_keys=True).encode("utf-8")
        c_bytes = json.dumps(cur_groups[gn], ensure_ascii=False, sort_keys=True).encode("utf-8")
        if sha256_bytes(b_bytes) != sha256_bytes(c_bytes):
            errors.append(f"受保护的第 {gn} 组内容发生变动（局部返修锁只允许修改第 {sorted(editable)} 组）")
    return errors


# ---------------- Internal Build Staging ----------------

def _run_build_pipeline(workdir: Path, lock_from: str | None = None, editable_groups: str | None = None) -> tuple[int, dict]:
    sb_path = workdir / "分镜.sb.json"
    if not sb_path.is_file():
        return 2, {"ok": False, "exit": 2, "message": f"找不到 {sb_path}"}

    try:
        doc = read_json_strict(sb_path)
    except Exception as exc:
        return 2, {"ok": False, "exit": 2, "message": f"分镜.sb.json 解析失败：{exc}"}

    lock_errors = verify_partial_lock(doc, lock_from, editable_groups)
    if lock_errors:
        return 1, {"ok": False, "exit": 1, "message": "触发局部返修保护锁拦截", "hard": [{"code": "partial_lock_violated", "rule": "LOCK", "where": "DOC", "message": e} for e in lock_errors]}

    ruleset = load_ruleset()
    core_renderer.normalize_doc(doc, ruleset)

    # 将自动归一化后的时间轴、语音秒数、按首次出场排好的素材序写回 分镜.sb.json，保持单一真源一致
    normalized_text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    sb_path.write_text(normalized_text, encoding="utf-8")
    sb_hash = sha256_bytes(normalized_text.encode("utf-8"))

    tpl_direct = (TPL_DIR / "直投单组.txt.tpl").read_text(encoding="utf-8")
    tpl_review = (TPL_DIR / "审阅稿.md.tpl").read_text(encoding="utf-8")

    findings = core_validator.validate(doc, ruleset, direct_tpl_text=tpl_direct)
    staging = workdir / ".build_staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)

    if findings.hard:
        return 1, {
            "ok": False,
            "exit": 1,
            "message": f"M 层机器硬门拦截：共 {len(findings.hard)} 项错误，未生成任何草稿产物。",
            "hard_count": len(findings.hard),
            "hard": findings.hard[:60],
            "soft": findings.soft[:20],
        }

    staging.mkdir(parents=True, exist_ok=True)
    direct_dir = staging / "直投"
    direct_dir.mkdir(parents=True, exist_ok=True)

    for g in doc.get("groups") or []:
        g_txt = core_renderer.render_direct_group(doc, g, ruleset, tpl_direct)
        (direct_dir / f"第{g['n']}组.txt").write_text(g_txt, encoding="utf-8")

    (direct_dir / "上传清单.txt").write_text(core_renderer.render_upload_manifest(doc), encoding="utf-8")

    diag_map = core_diagram.render_all_diagrams(doc, staging / "调度图")
    review_md = core_renderer.render_review_markdown(doc, ruleset, tpl_review, diag_map)
    (staging / "审阅稿.md").write_text(review_md, encoding="utf-8")

    packet_md = core_renderer.render_auditor_packet(doc, sb_hash, findings.soft)
    (staging / "审片焦点包.md").write_text(packet_md, encoding="utf-8")

    manifest = {
        "sb_sha256": sb_hash,
        "built_at": now_iso(),
        "groups": len(doc.get("groups") or []),
        "shots": sum(len(g.get("shots") or []) for g in (doc.get("groups") or [])),
        "total_seconds": core_validator.total_seconds(doc),
        "soft_warnings": findings.soft,
    }
    (staging / "build_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return 0, {
        "ok": True,
        "sb_sha256": sb_hash,
        "staging_dir": str(staging),
        "groups": manifest["groups"],
        "shots": manifest["shots"],
        "total_seconds": manifest["total_seconds"],
        "soft_warnings": findings.soft,
        "next_step": "请拉起独立只读审片子代理阅读 .build_staging/审片焦点包.md + 审阅稿.md + 直投/*.txt + 调度图/*.png，并将审片结论写入 审片记录.json，通过后执行 sb.py publish。",
    }


# ---------------- Subcommand: build ----------------

def cmd_build(args) -> int:
    workdir = Path(args.dir).resolve()
    code, payload = _run_build_pipeline(workdir, args.lock_from, args.editable_groups)
    stream = sys.stdout if code == 0 else sys.stderr
    print(json.dumps(payload, ensure_ascii=False, indent=2), file=stream)
    return code


# ---------------- Subcommand: publish ----------------

def validate_audit_record(review_path: Path, expected_sha256: str) -> list[str]:
    if not review_path.is_file():
        return [f"缺少独立审片记录：{review_path}（每集必须先完成子代理审片或清空上下文重审）"]
    try:
        rec = read_json_strict(review_path)
    except Exception as exc:
        return [f"审片记录.json 格式非法：{exc}"]

    errs = []
    if rec.get("verdict") != "PASS":
        errs.append(f"审片未通过（verdict={rec.get('verdict')}），请先修复 blocking_issues 并重新审片")
    if str(rec.get("sb_sha256") or "") != expected_sha256:
        errs.append(
            f"审片记录绑定的草稿哈希（{rec.get('sb_sha256')}）与当前 分镜.sb.json（{expected_sha256}）不一致！草稿改动后必须重新审片。"
        )
    if rec.get("mode") not in ("subagent", "clean_context_fallback"):
        errs.append("审片记录 mode 必须声明为 subagent 或 clean_context_fallback")

    required_ids = {"J-001", "J-002", "J-003", "J-004", "J-005", "A-001", "A-002", "A-003"}
    checks = rec.get("checks") or []
    seen_ids = set()
    for item in checks:
        cid = str(item.get("id") or "")
        seen_ids.add(cid)
        if item.get("status") != "PASS":
            errs.append(f"审片项 {cid} 未通过（status={item.get('status')}）")
        if len(str(item.get("evidence") or "").strip()) < 10:
            errs.append(f"审片项 {cid} 缺少具体组号/镜号核验依据（至少10字，严禁空勾）")
    missing = sorted(required_ids - seen_ids)
    if missing:
        errs.append(f"审片记录漏审了必查项：{missing}")
    return errs


def render_audit_markdown(rec: dict) -> str:
    lines = [
        "# 独立审片记录",
        "",
        f"- **审片结论**：`{rec.get('verdict')}`",
        f"- **执行模式**：`{rec.get('mode')}`（第 `{rec.get('round', 1)}` 轮）",
        f"- **绑定草稿 SHA-256**：`{rec.get('sb_sha256')}`",
        f"- **审片时间**：`{rec.get('reviewed_at', '')}`",
        f"- **总体评价**：{rec.get('summary', '')}",
        "",
        "## 逐项核验依据",
        "",
        "| 编号 | 结论 | 具体组镜核验证据 |",
        "| :---: | :---: | :--- |",
    ]
    for c in rec.get("checks") or []:
        lines.append(f"| `{c.get('id')}` | **{c.get('status')}** | {c.get('evidence', '')} |")
    return "\n".join(lines) + "\n"


def cmd_publish(args) -> int:
    workdir = Path(args.dir).resolve()
    code, payload = _run_build_pipeline(workdir, args.lock_from, args.editable_groups)
    if code != 0:
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr)
        return code

    sb_hash = payload["sb_sha256"]
    review_path = workdir / "审片记录.json"
    audit_errs = validate_audit_record(review_path, sb_hash)
    if audit_errs:
        print(json.dumps({
            "ok": False,
            "exit": 6,
            "message": "终审发布被拒：独立审片记录校验未通过，产出目录未写入任何文件。",
            "audit_errors": audit_errs,
        }, ensure_ascii=False, indent=2), file=sys.stderr)
        return 6

    doc = read_json_strict(workdir / "分镜.sb.json")
    meta = doc.get("meta") or {}
    if args.out:
        final_dir = Path(args.out).resolve()
    else:
        # 默认发布到与 工作/ 同级的 产出/<剧名>/<集数>/<版本>
        ws_root = workdir.parent.parent.parent.parent if workdir.parent.parent.parent.name == "工作" else workdir.parent
        final_dir = ws_root / "产出" / str(meta.get("剧名", "未命名")) / str(meta.get("集数", "第01集")) / str(meta.get("版本", "v01"))

    staging_src = Path(payload["staging_dir"])
    pub_tmp = Path(tempfile.mkdtemp(prefix=".pub-", dir=str(workdir)))
    try:
        shutil.copytree(staging_src / "直投", pub_tmp / "直投")
        if (staging_src / "调度图").is_dir():
            shutil.copytree(staging_src / "调度图", pub_tmp / "调度图")
        shutil.copy2(staging_src / "审阅稿.md", pub_tmp / "审阅稿.md")

        audit_rec = read_json_strict(review_path)
        (pub_tmp / "审片记录.md").write_text(render_audit_markdown(audit_rec), encoding="utf-8")

        artifacts = {}
        for p in sorted(pub_tmp.rglob("*")):
            if p.is_file():
                artifacts[str(p.relative_to(pub_tmp)).replace("\\", "/")] = sha256_file(p)

        check_summary = {
            "published": True,
            "published_at": now_iso(),
            "sb_sha256": sb_hash,
            "audit_mode": audit_rec.get("mode"),
            "audit_round": audit_rec.get("round", 1),
            "groups": payload["groups"],
            "shots": payload["shots"],
            "total_seconds": payload["total_seconds"],
            "soft_warnings": payload["soft_warnings"],
            "artifacts": artifacts,
        }
        (pub_tmp / "检查结果.json").write_text(json.dumps(check_summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        atomic_publish(pub_tmp, final_dir)
    except Exception as exc:
        shutil.rmtree(pub_tmp, ignore_errors=True)
        print(json.dumps({"ok": False, "exit": 5, "message": f"原子发布失败：{exc}"}, ensure_ascii=False), file=sys.stderr)
        return 5

    print(json.dumps({
        "ok": True,
        "published": True,
        "out": str(final_dir),
        "direct_prompts": sorted(str(p.name) for p in (final_dir / "直投").glob("*.txt")),
        "total_seconds": payload["total_seconds"],
        "groups": payload["groups"],
        "shots": payload["shots"],
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="sb.py", description="短剧分镜编译 · Seedance 2.5 一次成片引擎")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="解析剧本与资产，生成 分镜.sb.json 骨架与 0.01 辅助网格图")
    p_prep.add_argument("--source", required=True, help="剧本路径（.md 或 .docx）")
    p_prep.add_argument("--scenes", default=None, help="场景图目录")
    p_prep.add_argument("--chars", default=None, help="人物图目录")
    p_prep.add_argument("--props", default=None, help="道具图目录")
    p_prep.add_argument("--voices", default=None, help="角色参考音频目录")
    p_prep.add_argument("--out", required=True, help="工作目录，如 工作/剧名/第01集/v01")
    p_prep.add_argument("--title", default=None, help="剧名")
    p_prep.add_argument("--episode", default=None, help="集数，如 第01集")
    p_prep.add_argument("--version", default=None, help="版本号，默认 v01")
    p_prep.add_argument("--lang", choices=["en", "zh"], default="en", help="开口对白语种（默认 en 纯英文）")
    p_prep.add_argument("--profile", default="short-drama-real", help="风格预设（默认 short-drama-real）")
    p_prep.add_argument("--approve-over-budget", action="store_true", help="用户已明确批准超长剧本扩组")
    p_prep.add_argument("--overwrite", action="store_true", help="允许覆盖已有 分镜.sb.json")
    p_prep.set_defaults(func=cmd_prepare)

    p_crop = sub.add_parser("crop-portrait", help="从横版角色设定板切出干净无字单人正视图")
    p_crop.add_argument("--input", required=True, help="原始角色设定板图片路径")
    p_crop.add_argument("--out", required=True, help="输出单人图路径")
    p_crop.add_argument("--box", default=None, help="可选归一化裁剪框 x1,y1,x2,y2（默认自动识别横竖板）")
    p_crop.set_defaults(func=cmd_crop_portrait)

    p_build = sub.add_parser("build", help="自动归一化并运行 37 条机器硬门，生成待审草稿与《审片焦点包.md》")
    p_build.add_argument("--dir", required=True, help="工作目录（含 分镜.sb.json）")
    p_build.add_argument("--lock-from", default=None, help="局部返修基线目录（锁定非编辑组不动）")
    p_build.add_argument("--editable-groups", default=None, help="允许修改的组号，逗号分隔如 3 或 2,4")
    p_build.set_defaults(func=cmd_build)

    p_pub = sub.add_parser("publish", help="核验审片通过且哈希一致后，原子输出最终直投提示词与调度图")
    p_pub.add_argument("--dir", required=True, help="工作目录（含 分镜.sb.json 与 审片记录.json）")
    p_pub.add_argument("--out", default=None, help="产出目录（默认 产出/剧名/第XX集/vNN）")
    p_pub.add_argument("--lock-from", default=None, help="局部返修基线目录")
    p_pub.add_argument("--editable-groups", default=None, help="允许修改的组号")
    p_pub.set_defaults(func=cmd_publish)

    return ap


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
