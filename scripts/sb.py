# -*- coding: utf-8 -*-
"""短剧分镜编译 Skill 唯一命令行入口：sb.py

子命令：
  prepare        读取 .md/.docx 剧本与资产目录 -> 抽取100%台词与△动作 -> 测算时长下界 -> 出0.01网格图 -> 生成 分镜.sb.json
  crop-portrait  从横版角色设定板切出干净无字单人正视图（供同组 >5 人时稳定绑定）
  build          自动归一化 -> 局部返修保护锁检查 -> 41条M层机器硬门 -> 生成 .build_staging 预览与《审片焦点包.md》
  publish        复验M层全绿 + 核验《审片记录.json》通过且SHA-256与当前草稿一致 -> 原子输出单一《分镜.md》（内嵌全部组直投提示词代码块与上传序）及调度图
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


def scan_media_input(spec: str | None, exts: set[str]) -> dict[str, str]:
    """支持传入文件夹路径、单个文件路径、逗号/分号分隔的多个文件路径，或『逻辑名=文件路径』（完美适配用户在对话框直接拖入单张场景图/角色图）。"""
    if not spec:
        return {}
    out: dict[str, str] = {}
    # 若整体是一个真实存在的目录或文件，直接处理（防路径本身带分号/逗号被误切）
    whole = Path(spec).resolve() if "=" not in spec and Path(spec).exists() else None
    tokens = [spec] if whole is not None else [t.strip() for t in re.split(r"[;,；，]", spec) if t.strip()]

    for tok in tokens:
        explicit_name = None
        path_str = tok
        if "=" in tok and not Path(tok).exists():
            k, v = tok.split("=", 1)
            explicit_name = k.strip()
            path_str = v.strip().strip("\"'")
        p = Path(path_str).resolve()
        if p.is_dir():
            for item in sorted(p.iterdir()):
                if item.is_file() and item.suffix.lower() in exts:
                    out[item.stem] = str(item)
        elif p.is_file() and p.suffix.lower() in exts:
            out[explicit_name or p.stem] = str(p)
    return out


def scan_assets_root(root_dir: str | None) -> dict[str, dict[str, str]]:
    """从全剧总资产目录自动扫描 人物/ 场景/ 道具/ 音色/ 子目录。"""
    res = {"scenes": {}, "chars": {}, "props": {}, "voices": {}}
    if not root_dir:
        return res
    root = Path(root_dir).resolve()
    if not root.is_dir():
        return res
    alias_map = {
        "scenes": ("场景", "场景图", "scenes", "scene"),
        "chars": ("人物", "人物图", "角色", "角色图", "characters", "chars"),
        "props": ("道具", "道具图", "props", "prop"),
        "voices": ("音色", "音频", "配音", "voices", "audio"),
    }
    for key, names in alias_map.items():
        exts = AUDIO_EXTS if key == "voices" else IMAGE_EXTS
        for subname in names:
            sub = root / subname
            if sub.is_dir():
                res[key].update(scan_media_input(str(sub), exts))
    return res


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
    """将 staging 中的交付物（分镜.md 与 调度图/*）安全原子写入用户指定的任意目标文件夹，绝不误删该文件夹内已有的其他文件。"""
    final.mkdir(parents=True, exist_ok=True)
    # 清理早期版本可能遗留的多文件碎片
    for legacy in ("直投", "审阅稿.md", "检查结果.json"):
        leg_p = final / legacy
        if leg_p.is_dir():
            shutil.rmtree(leg_p, ignore_errors=True)
        elif leg_p.is_file():
            leg_p.unlink(missing_ok=True)

    for item in staging.iterdir():
        dst = final / item.name
        if item.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            for sub in item.iterdir():
                if sub.is_file():
                    tmp_sub = dst / (sub.name + ".tmp")
                    shutil.copy2(sub, tmp_sub)
                    tmp_sub.replace(dst / sub.name)
        elif item.is_file():
            tmp_dst = final / (item.name + ".tmp")
            shutil.copy2(item, tmp_dst)
            tmp_dst.replace(dst)
    shutil.rmtree(staging, ignore_errors=True)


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

    root_assets = scan_assets_root(args.assets_root)
    scenes = {**root_assets["scenes"], **scan_media_input(args.scenes, IMAGE_EXTS)}
    chars = {**root_assets["chars"], **scan_media_input(args.chars, IMAGE_EXTS)}
    props = {**root_assets["props"], **scan_media_input(args.props, IMAGE_EXTS)}
    voices_raw = {**root_assets["voices"], **scan_media_input(args.voices, AUDIO_EXTS)}
    voices = {k: {"path": v, "desc": f"{k}固定参考音频"} for k, v in voices_raw.items()}

    prev_handoff = None
    if args.prev_episode:
        prev_p = Path(args.prev_episode).resolve()
        if prev_p.is_dir():
            prev_p = prev_p / "分镜.sb.json"
        if prev_p.is_file():
            try:
                prev_doc = read_json_strict(prev_p)
                prev_groups = prev_doc.get("groups") or []
                if prev_groups:
                    last_g = prev_groups[-1]
                    prev_handoff = {
                        "from_episode": (prev_doc.get("meta") or {}).get("集数", ""),
                        "scene": last_g.get("scene", ""),
                        "end_present": last_g.get("end_present") or last_g.get("present") or [],
                        "props_state": last_g.get("props_state", ""),
                        "lighting_base": last_g.get("lighting_base", ""),
                        "ambient_sound": last_g.get("ambient_sound", ""),
                        "end_state": last_g.get("end_state", ""),
                    }
            except Exception:
                prev_handoff = None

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

    acting_manual_path = ""
    if getattr(args, "acting_manual", None):
        am_p = Path(args.acting_manual).resolve()
        if am_p.is_file():
            acting_manual_path = str(am_p)
    elif source.parent.is_dir():
        for cand in sorted(source.parent.iterdir()):
            if cand.is_file() and cand.suffix.lower() in {".md", ".docx", ".txt"} and any(
                k in cand.name for k in ("表演手册", "演技", "人物设定", "角色表演")
            ):
                acting_manual_path = str(cand.resolve())
                break

    truth_path = ""
    if getattr(args, "truth", None):
        tp = Path(args.truth).resolve()
        if tp.is_file():
            truth_path = str(tp)
    else:
        for base_dir in (source.parent, source.parent.parent):
            if base_dir.is_dir():
                cand = base_dir / "project_truth.json"
                if cand.is_file():
                    truth_path = str(cand.resolve())
                    break

    doc = {
        "meta": {
            "剧名": title,
            "集数": episode,
            "版本": version,
            "profile": args.profile,
            "source_path": str(source),
            "source_sha256": sha256_file(source),
            "acting_manual_path": acting_manual_path,
            "truth_path": truth_path,
            "created_at": now_iso(),
            "schema_version": "3.3",
            "compiler_version": "5.0.0",
            "over_budget_approved": bool(args.approve_over_budget) if over_budget else True,
            "hard_cut_explicit": True,
        },
        "params": {
            "台词语言": args.lang,
            "画面比例": (ruleset["profiles"][args.profile].get("overrides") or {}).get("画面比例", params["画面比例"]),
            "素材引用模式": args.ref_mode,
            "精简排除词模式": True,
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
            "scene_ambient": {sname: "" for sname in scenes},
            "scene_views": {sname: {"visible_facing": "", "blind_side": ""} for sname in scenes},
        },
        "assets": {
            "人物": chars,
            "单人切图": {},
            "角色外观锚点": {spk: "" for spk in parsed["speakers"] if spk not in vo_speakers and spk not in chars},
            "音色": voices,
            "场景": scenes,
            "道具": props,
            "身高比例": "",
        },
        "vo_characters": vo_speakers,
        "character_acting": {
            spk: {"baseline": "", "tell": "", "intent": "", "rhythm": "", "avoid": "", "listen": ""}
            for spk in parsed["speakers"]
        },
        "source_items": parsed["source_items"],
        "source_actions": parsed["source_actions"],
        "positions": {},
        "routes": [],
        "groups": [],
        "notes": {
            "user_requirements": [],
            "scene_grids": grid_reports,
            "prev_episode_handoff": prev_handoff,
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
            f"【超4.2秒长句提示】以下台词按标准语速超过 4.2 秒（10词及以上）：{doc['cost']['long_lines_over_4s']}，拆镜时请在自然逗号/气口拆成前后两半接入相邻两镜且前半句标注陈述平抑语调，严禁重复整句。"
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

def _run_build_pipeline(
    workdir: Path,
    lock_from: str | None = None,
    editable_groups: str | None = None,
    dual_variant: bool = False,
) -> tuple[int, dict]:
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
    tpl_main = (TPL_DIR / "分镜.md.tpl").read_text(encoding="utf-8")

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
    diag_map = core_diagram.render_all_diagrams(doc, staging / "调度图")
    episode_md = core_renderer.render_episode_markdown(
        doc, ruleset, tpl_main, tpl_direct, diag_map, audit_rec=None, dual_variant=dual_variant
    )
    (staging / "分镜.md").write_text(episode_md, encoding="utf-8")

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
        "next_step": "请拉起独立只读审片子代理阅读 .build_staging/审片焦点包.md + 分镜.md + 调度图/*.png，并将审片结论写入 审片记录.json，通过后执行 sb.py publish。",
    }


# ---------------- Subcommand: build ----------------

def cmd_build(args) -> int:
    workdir = Path(args.dir).resolve()
    code, payload = _run_build_pipeline(workdir, args.lock_from, args.editable_groups, dual_variant=bool(args.dual_variant))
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
    dual = bool(args.dual_variant)
    code, payload = _run_build_pipeline(workdir, args.lock_from, args.editable_groups, dual_variant=dual)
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
    elif workdir.parent.parent.parent.name == "工作":
        ws_root = workdir.parent.parent.parent.parent
        final_dir = ws_root / "产出" / str(meta.get("剧名", "未命名")) / str(meta.get("集数", "第01集")) / str(meta.get("版本", "v01"))
    else:
        # 若用户在任意自定义文件夹下直接工作且未传 --out，直接输出到该自定义文件夹下
        final_dir = workdir

    staging_src = Path(payload["staging_dir"])
    pub_tmp = Path(tempfile.mkdtemp(prefix=".pub-", dir=str(workdir)))
    try:
        ruleset = load_ruleset()
        tpl_direct = (TPL_DIR / "直投单组.txt.tpl").read_text(encoding="utf-8")
        tpl_main = (TPL_DIR / "分镜.md.tpl").read_text(encoding="utf-8")
        audit_rec = read_json_strict(review_path)

        diag_map = {}
        if (staging_src / "调度图").is_dir():
            shutil.copytree(staging_src / "调度图", pub_tmp / "调度图")
            for g in doc.get("groups") or []:
                if not g.get("is_flashback") and g.get("scene"):
                    skey = str(g["scene"])
                    diag_map[skey] = core_diagram.diagram_filename(skey)

        final_md = core_renderer.render_episode_markdown(
            doc, ruleset, tpl_main, tpl_direct, diag_map, audit_rec=audit_rec, dual_variant=dual
        )
        (pub_tmp / "分镜.md").write_text(final_md, encoding="utf-8")
        atomic_publish(pub_tmp, final_dir)
    except Exception as exc:
        shutil.rmtree(pub_tmp, ignore_errors=True)
        print(json.dumps({"ok": False, "exit": 5, "message": f"原子发布失败：{exc}"}, ensure_ascii=False), file=sys.stderr)
        return 5

    print(json.dumps({
        "ok": True,
        "published": True,
        "out_file": str(final_dir / "分镜.md"),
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
    p_prep.add_argument("--assets-root", default=None, help="可选：全剧总资产目录（自动扫描其下 人物/场景/道具/音色 子目录）")
    p_prep.add_argument("--scenes", default=None, help="场景图目录，或对话框单张/多张场景图路径（支持 场景名=路径,场景2=路径2）")
    p_prep.add_argument("--chars", default=None, help="人物图目录或单张/多张人物图路径（支持 角色名=路径）")
    p_prep.add_argument("--props", default=None, help="道具图目录或单张/多张道具图路径（支持 道具名=路径）")
    p_prep.add_argument("--voices", default=None, help="角色参考音频目录或单条音频路径（支持 角色名=路径）")
    p_prep.add_argument("--acting-manual", default=None, help="可选：全剧《人物表演手册/全员性格演技档案》（.md/.docx，未传时自动探测剧本同目录）")
    p_prep.add_argument("--truth", default=None, help="可选：全剧世界资产真值库 project_truth.json（未传时自动探测）")
    p_prep.add_argument("--prev-episode", default=None, help="可选：上一集工作目录或 分镜.sb.json（跨集连戏时自动提取上集末态站位与物品）")
    p_prep.add_argument("--out", required=True, help="工作目录，如 工作/剧名/第01集/v01 或用户指定的任意目录")
    p_prep.add_argument("--title", default=None, help="剧名")
    p_prep.add_argument("--episode", default=None, help="集数，如 第01集")
    p_prep.add_argument("--version", default=None, help="版本号，默认 v01")
    p_prep.add_argument("--lang", choices=["en", "zh"], default="en", help="开口对白语种（默认 en 纯英文）")
    p_prep.add_argument("--ref-mode", choices=["name", "index"], default="name", help="素材引用模式：默认 name（@角色名/@场景名，支持任意顺序上传），可选 index（@图片1..N）")
    p_prep.add_argument("--profile", default="short-drama-real", help="风格预设（默认 short-drama-real）")
    p_prep.add_argument("--approve-over-budget", action="store_true", help="用户已明确批准超长剧本扩组")
    p_prep.add_argument("--overwrite", action="store_true", help="允许覆盖已有 分镜.sb.json")
    p_prep.set_defaults(func=cmd_prepare)

    p_crop = sub.add_parser("crop-portrait", help="从横版角色设定板切出干净无字单人正视图")
    p_crop.add_argument("--input", required=True, help="原始角色设定板图片路径")
    p_crop.add_argument("--out", required=True, help="输出单人图路径")
    p_crop.add_argument("--box", default=None, help="可选归一化裁剪框 x1,y1,x2,y2（默认自动识别横竖板）")
    p_crop.set_defaults(func=cmd_crop_portrait)

    p_build = sub.add_parser("build", help="自动归一化并运行 47 条机器硬门，生成待审草稿与《审片焦点包.md》")
    p_build.add_argument("--dir", required=True, help="工作目录（含 分镜.sb.json）")
    p_build.add_argument("--lock-from", default=None, help="局部返修基线目录（锁定非编辑组不动）")
    p_build.add_argument("--editable-groups", default=None, help="允许修改的组号，逗号分隔如 3 或 2,4")
    p_build.add_argument("--dual-variant", action="store_true", help="可选：在时间码版下方附带无时间码状态链版（高光精修/交叉剪辑用）")
    p_build.set_defaults(func=cmd_build)

    p_pub = sub.add_parser("publish", help="核验审片通过且哈希一致后，原子输出最终直投提示词与调度图")
    p_pub.add_argument("--dir", required=True, help="工作目录（含 分镜.sb.json 与 审片记录.json）")
    p_pub.add_argument("--out", default=None, help="产出目录（默认 产出/剧名/第XX集/vNN）")
    p_pub.add_argument("--lock-from", default=None, help="局部返修基线目录")
    p_pub.add_argument("--editable-groups", default=None, help="允许修改的组号")
    p_pub.add_argument("--dual-variant", action="store_true", help="可选：在时间码版下方附带无时间码状态链版")
    p_pub.set_defaults(func=cmd_publish)

    return ap


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
