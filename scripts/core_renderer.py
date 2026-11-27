# -*- coding: utf-8 -*-
"""双视图确定性渲染与归一化模块：
1. 自动计算时间轴、逐句语音秒数、本组首次出场素材序 (@图片1..N, @音频1..M)、首尾空间快照；
2. 渲染零内部符号污染的 Seedance 2.5 直投提示词（第N组.txt + 上传清单.txt）；
3. 渲染人类与审片子代理阅读的《审阅稿.md》与《审片焦点包.md》。
"""
from __future__ import annotations

import re
from pathlib import Path
from string import Template

import core_diagram
import core_voice


class UnicodeTemplate(Template):
    idpattern = r"[^\W\d]\w*"
    bracedidpattern = r"[^\W\d]\w*"


INTERNAL_CODE_RE = re.compile(r"(?<![A-Za-z0-9@])(?:[A-Z]{1,2}\d{1,2}[A-Z]?)(?![A-Za-z0-9])")


def effective_params(ruleset: dict, doc: dict) -> dict:
    base = dict(ruleset.get("params") or {})
    profile_name = str((doc.get("meta") or {}).get("profile") or base.get("默认风格") or "short-drama-real")
    profiles = ruleset.get("profiles") or {}
    if profile_name in profiles:
        base.update((profiles[profile_name].get("overrides") or {}))
        base["_profile_label"] = profiles[profile_name].get("label", profile_name)
    else:
        base["_profile_label"] = profile_name
    doc_params = doc.get("params") or {}
    if doc_params.get("台词语言") in ("en", "zh"):
        base["台词语言"] = doc_params["台词语言"]
    if doc_params.get("画面比例"):
        base["画面比例"] = doc_params["画面比例"]
    return base


def _source_map(doc: dict) -> dict[str, dict]:
    return {str(item.get("id")): item for item in (doc.get("source_items") or []) if isinstance(item, dict)}


def _character_base_name(asset_key: str) -> str:
    """将 '斯嘉丽-黑色大衣' 归一为基础角色名 '斯嘉丽'，用于防同角色多套衣服同时上传。"""
    raw = str(asset_key or "").strip()
    for sep in ("-", "·", "_"):
        if sep in raw:
            return raw.split(sep, 1)[0].strip()
    return raw


def normalize_doc(doc: dict, ruleset: dict) -> dict:
    """在校验前执行确定性自动计算（编号、时间轴、语音秒数、按首次出场排素材序、首尾状态推导）。"""
    params = effective_params(ruleset, doc)
    lang_default = params.get("台词语言", "en")
    std_rates = params.get("标准语速") or {"en": 2.2, "zh": 3.2}
    smap = _source_map(doc)
    assets = doc.get("assets") or {}
    char_assets = assets.get("人物") or {}
    voice_assets = assets.get("音色") or {}
    scene_assets = assets.get("场景") or {}
    prop_assets = assets.get("道具") or {}
    vo_roles = set(doc.get("vo_characters") or [])
    for s_item in doc.get("source_items") or []:
        if s_item.get("voice_type") == "VO" and s_item.get("speaker"):
            # 若该角色在全集仅以 VO 出现且被显式标为画外，保持在 vo_roles
            pass

    positions = doc.get("positions") or {}

    for gi, group in enumerate(doc.get("groups") or [], 1):
        group["n"] = gi
        cursor = 0
        first_onscreen_order: list[str] = []
        first_voice_order: list[str] = []

        # 组级声称的在场人物字典/列表：[{"name": "拉斐尔", "pos": "S0", "screen_side": "画面右侧", ...}]
        present_entries = group.get("present") or []
        present_by_name = {}
        for entry in present_entries:
            if isinstance(entry, dict) and entry.get("name"):
                present_by_name[str(entry["name"])] = entry

        for si, shot in enumerate(group.get("shots") or [], 1):
            shot["n"] = si
            sec_raw = shot.get("seconds")
            if isinstance(sec_raw, (int, float)) and not isinstance(sec_raw, bool):
                # 保留原值以便 integer_seconds 检查器抓出小数错误，若是整数则转 int
                sec_val = int(round(sec_raw)) if abs(float(sec_raw) - round(float(sec_raw))) < 1e-9 else float(sec_raw)
            else:
                sec_val = 2
                shot["seconds"] = sec_val

            if "start" not in shot or shot.get("_auto_timeline", True):
                if shot.get("_manual_timeline"):
                    pass
                else:
                    shot["start"] = cursor
                    cursor = cursor + sec_val if isinstance(sec_val, int) and isinstance(cursor, int) else round(cursor + float(sec_val), 2)
                    shot["end"] = cursor
            else:
                cursor = shot.get("end", cursor)

            # 统计本镜首次入画人物顺序
            for cname in (shot.get("onscreen") or []):
                cname_s = str(cname).strip()
                if cname_s and cname_s not in vo_roles and cname_s not in first_onscreen_order:
                    first_onscreen_order.append(cname_s)

            # 计算本镜语音时长 & 首次发声顺序
            total_v = 0.0
            quotes = shot.get("quotes") or []
            for q in quotes:
                sid = str(q.get("source_id") or "").strip()
                src = smap.get(sid)
                spk = str(q.get("speaker") or (src.get("speaker") if src else "") or "").strip()
                q["speaker"] = spk
                if src and not q.get("voice_type"):
                    q["voice_type"] = src.get("voice_type", "对白")
                if spk and spk not in first_voice_order:
                    first_voice_order.append(spk)

                # 允许超4秒长句拆成非重叠前后半句 part_text，否则直接取原文权威台词
                if src and not q.get("text"):
                    q["text"] = src["text"]
                q_text = str(q.get("text") or "").strip()
                q_lang = (src.get("language") if src else None) or core_voice.detect_language(q_text)
                if q_lang not in ("en", "zh"):
                    q_lang = lang_default
                q_rate = float(q.get("rate") or (src.get("rate") if src else std_rates[q_lang]))
                q["rate"] = q_rate
                try:
                    v_sec = core_voice.calc_voice_seconds(q_text, q_lang, q_rate)
                except ValueError:
                    # 含非法混语字符时交由 N-06 拦截，先按词/字粗估秒数
                    v_sec = 2.0
                q["seconds"] = v_sec
                total_v += v_sec

            if quotes:
                if shot.get("_manual_voice_seconds") is not True:
                    shot["voice_seconds"] = round(total_v, 2)
            else:
                shot["voice_seconds"] = None

        # 补齐本组 present 中声明但未在单镜 onscreen 单独点名的常驻在场人物
        for cname in present_by_name:
            if cname not in vo_roles and cname not in first_onscreen_order:
                first_onscreen_order.append(cname)

        if group.get("_manual_group_seconds") is not True:
            g_sum = sum(float(s.get("seconds", 0)) for s in (group.get("shots") or []))
            group["seconds"] = int(round(g_sum)) if abs(g_sum - round(g_sum)) < 1e-9 else round(g_sum, 2)

        # 自动生成本组按首次出场顺序排列的参考图片与音频绑定（若作者未手动强制覆盖）
        if not group.get("_manual_refs"):
            costume_map = group.get("costume_map") or {}
            single_portraits = assets.get("单人切图") or {}
            use_single = len(first_onscreen_order) > int(params.get("多主体切单人图阈值", 5))

            image_refs = []
            for cname in first_onscreen_order:
                asset_key = str(costume_map.get(cname) or cname)
                img_path = ""
                if use_single and asset_key in single_portraits:
                    img_path = str(single_portraits[asset_key])
                elif use_single and cname in single_portraits:
                    img_path = str(single_portraits[cname])
                elif asset_key in char_assets:
                    img_path = str(char_assets[asset_key])
                elif cname in char_assets:
                    img_path = str(char_assets[cname])

                if img_path:
                    image_refs.append({
                        "kind": "character",
                        "name": cname,
                        "asset_key": asset_key,
                        "base_character": _character_base_name(asset_key),
                        "path": img_path,
                        "desc": f"{cname}（{'单人正视图' if use_single else '角色参考图'}）",
                    })

            if not group.get("is_flashback"):
                scene_key = str(group.get("scene") or "").strip()
                comp_img = str(group.get("composite_scene") or "").strip()
                if comp_img:
                    image_refs.append({
                        "kind": "composite_scene",
                        "name": scene_key or "多人定妆基准图",
                        "path": comp_img,
                        "desc": f"{scene_key}（多人实景定妆站位基准图）",
                    })
                elif scene_key and str(scene_assets.get(scene_key) or "").strip():
                    image_refs.append({
                        "kind": "scene",
                        "name": scene_key,
                        "path": str(scene_assets[scene_key]),
                        "desc": f"场景：{scene_key}",
                    })

            for pname in (group.get("props") or []):
                p_str = str(pname).strip()
                if p_str and str(prop_assets.get(p_str) or "").strip():
                    image_refs.append({
                        "kind": "prop",
                        "name": p_str,
                        "path": str(prop_assets[p_str]),
                        "desc": f"关键道具：{p_str}",
                    })

            for idx, item in enumerate(image_refs, 1):
                item["tag"] = f"@图片{idx}"

            audio_refs = []
            for idx, spk in enumerate(first_voice_order, 1):
                v_info = voice_assets.get(spk)
                if isinstance(v_info, dict):
                    v_path = str(v_info.get("path") or "")
                    v_desc = str(v_info.get("desc") or f"{spk}参考音色")
                else:
                    v_path = str(v_info or "")
                    v_desc = f"{spk}参考音色"
                is_vo = (spk in vo_roles) or any(
                    q.get("voice_type") == "VO" and q.get("speaker") == spk
                    for s in (group.get("shots") or []) for q in (s.get("quotes") or [])
                )
                audio_refs.append({
                    "tag": f"@音频{idx}",
                    "speaker": spk,
                    "voice_only": is_vo,
                    "path": v_path or f"[待关联音色音频: {spk}]",
                    "desc": f"{v_desc}（电话/画外音，人物不入画）" if is_vo else v_desc,
                })

            group["image_refs"] = image_refs
            group["audio_refs"] = audio_refs
            group["_first_onscreen_order"] = first_onscreen_order
            group["_first_voice_order"] = first_voice_order

        # 自动合成首尾空间状态快照（若作者未手写，从 present + positions + end_state_delta 自动生成）
        if not group.get("start_state"):
            group["start_state"] = _build_state_summary(present_entries, positions, group.get("start_props_note", ""))
        if not group.get("end_state"):
            end_entries = group.get("end_present") or present_entries
            group["end_state"] = _build_state_summary(end_entries, positions, group.get("end_props_note", ""))

    return doc


def _build_state_summary(entries: list, positions: dict, props_note: str) -> str:
    parts = []
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        pos_info = positions.get(str(e.get("pos") or "")) or {}
        anchor = e.get("anchor") or pos_info.get("anchor") or ""
        side = e.get("screen_side") or ""
        posture = e.get("posture") or "站立"
        facing = e.get("facing") or ""
        holding = e.get("holding") or "未持物"
        seg = " ".join(x for x in [e.get("name", ""), side, anchor, posture, facing, holding] if x)
        if seg:
            parts.append(seg)
    if props_note:
        parts.append(str(props_note))
    return "；".join(parts) if parts else "（无实景固定站位）"


def _clean_for_direct(text: str, positions: dict) -> str:
    """确保进入 Seedance 直投文本的字符串不含内部点位码。"""
    out = str(text or "").strip()
    for code, info in (positions or {}).items():
        anchor = str((info or {}).get("anchor") or "").strip()
        if anchor:
            out = re.sub(r"(?<![A-Za-z0-9@])" + re.escape(code) + r"(?![A-Za-z0-9])\s*", "", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def render_direct_group(doc: dict, group: dict, ruleset: dict, tpl_text: str) -> str:
    """渲染单组 Seedance 2.5 纯净直投提示词文本。"""
    params = effective_params(ruleset, doc)
    positions = doc.get("positions") or {}
    heights = ((doc.get("assets") or {}).get("身高比例") or "")
    appearance_anchors = ((doc.get("assets") or {}).get("角色外观锚点") or {})

    img_ByName = {r["name"]: r["tag"] for r in (group.get("image_refs") or []) if r.get("kind") == "character"}
    aud_ByName = {r["speaker"]: r["tag"] for r in (group.get("audio_refs") or [])}

    ref_lines = []
    used_aud = set()
    for r in group.get("image_refs") or []:
        if r.get("kind") == "character":
            cname = r["name"]
            atag = aud_ByName.get(cname)
            if atag:
                used_aud.add(cname)
                ref_lines.append(f"- {r['tag']}：{r['desc']} ｜ {atag}：{cname}参考音色")
            else:
                ref_lines.append(f"- {r['tag']}：{r['desc']}（本组闭口无台词）")
        else:
            ref_lines.append(f"- {r['tag']}：{r['desc']}")
    for a in group.get("audio_refs") or []:
        if a["speaker"] not in used_aud:
            ref_lines.append(f"- {a['tag']}：{a['desc']}")
    if not ref_lines:
        ref_lines.append("- （本组无外部图片/音频绑定，按下方文字描述直接生成）")

    # 构建纯净自然语言【主体与空间关系】
    if group.get("is_flashback"):
        spatial_text = str(group.get("spatial_prose") or "本组为独立回忆片段，不绑定固定实景图，按各时间段具体环境与人物关系生成。")
    else:
        present_entries = group.get("present") or []
        names_str = "、".join(str(e.get("name")) for e in present_entries if e.get("name"))
        vo_in_group = [a["speaker"] for a in (group.get("audio_refs") or []) if a.get("voice_only")]
        vo_clause = f"（{'、'.join(vo_in_group)}仅为画外/电话声音，人物绝不入画）" if vo_in_group else ""
        axis = _clean_for_direct(group.get("camera_lock") or "", positions)

        person_clauses = []
        for e in present_entries:
            cname = str(e.get("name") or "")
            itag = img_ByName.get(cname, "")
            look_note = str(appearance_anchors.get(cname) or "").strip()
            if itag:
                tag_prefix = f"{cname}（参考{itag}）"
            elif look_note:
                tag_prefix = f"{cname}（{look_note}）"
            else:
                tag_prefix = cname
            pos_info = positions.get(str(e.get("pos") or "")) or {}
            anchor = e.get("anchor") or pos_info.get("anchor") or ""
            side = e.get("screen_side") or ""
            posture = e.get("posture") or ""
            facing = e.get("facing") or ""
            holding = e.get("holding") or ""
            entry_note = f"（于第{e['enter_shot']}镜入场，此前不入画）" if e.get("enter_shot") else ""
            exit_note = f"（于第{e['exit_shot']}镜离场，此后不入画）" if e.get("exit_shot") else ""
            detail = "，".join(x for x in [side, anchor, posture, facing, holding] if x)
            person_clauses.append(f"{tag_prefix}{entry_note}{exit_note}：{detail}")

        prev_link = f"承接上组状态：{group['transition_note']}。" if group.get("transition_note") else ""
        height_clause = f" {heights.rstrip('。')}。" if heights else ""
        spatial_text = (
            f"本组仅 {names_str} 入画{vo_clause}。{prev_link}{axis.rstrip('。')}。"
            f"{'；'.join(person_clauses)}。{height_clause}"
        ).strip()

    # 构建纯净整数秒时间轴镜头
    shot_lines = []
    onscreen_total = len(group.get("present") or [])
    for shot in group.get("shots") or []:
        t0 = core_diagram.fmt_seconds(shot.get("start", 0))
        t1 = core_diagram.fmt_seconds(shot.get("end", 0))
        cam_parts = [
            str(shot.get("scale") or "").strip(),
            str(shot.get("angle") or "").strip(),
            str(shot.get("lens") or "").strip(),
            str(shot.get("composition") or "").strip(),
            str(shot.get("lighting") or "").strip(),
            str(shot.get("camera_move") or "").strip(),
        ]
        cam_str = "，".join(p.rstrip("，。；") for p in cam_parts if p).strip()
        act_str = _clean_for_direct(shot.get("action") or "", positions).rstrip("。； ")

        q_parts = []
        speaking_in_shot = set()
        for q in shot.get("quotes") or []:
            spk = str(q.get("speaker") or "").strip()
            speaking_in_shot.add(spk)
            emo = str(q.get("emotion") or "自然克制").strip()
            txt = str(q.get("text") or "").strip()
            vtype = str(q.get("voice_type") or "对白")
            atag = aud_ByName.get(spk, "")
            ref_hint = f"，音色参考{atag}" if atag else ""
            if vtype == "OS":
                q_parts.append(f"{spk}内心独白画外音（{emo}{ref_hint}）：“{txt}”")
            elif vtype == "VO":
                q_parts.append(f"{spk}画外音（{emo}{ref_hint}，人物不入画）：“{txt}”")
            else:
                q_parts.append(f"{spk}台词（{emo}{ref_hint}）：“{txt}”")

        # 若有人开口对白且同镜还有其他在场人物，明确写其余人物自然闭口（防错嘴/防冒字幕）
        silent_clause = ""
        if q_parts and any(q.get("voice_type", "对白") == "对白" for q in (shot.get("quotes") or [])):
            shot_onscreen = shot.get("onscreen") or [e.get("name") for e in (group.get("present") or [])]
            others = [c for c in shot_onscreen if c and c not in speaking_in_shot]
            if others or onscreen_total > 1:
                silent_clause = " 其余在场人物双唇自然闭合，仅以眼神与微表情回应。"

        sfx = str(shot.get("sfx") or "").strip()
        sfx_clause = f" 环境动作音：{sfx.rstrip('。')}。" if sfx else ""

        segs = [s for s in [cam_str, act_str] if s]
        body = "。".join(segs) + "。"
        if q_parts:
            body += " " + " ".join(q_parts) + silent_clause
        if sfx_clause:
            body += sfx_clause
        shot_lines.append(f"{t0}-{t1}秒：{body.strip()}")

    extra_style = ""
    if group.get("is_flashback"):
        extra_style = " 本组为记忆片段，保持同一写实胶片质感，不添加任何柔光、泛黄、闪白、叠化或慢动作滤镜特效。"
    elif group.get("lighting_base"):
        extra_style = f" 实景主光源：{str(group['lighting_base']).rstrip('。')}。"

    exclusions = list(params.get("固定排除内容") or [])
    for extra_neg in (group.get("extra_exclusions") or []):
        if extra_neg not in exclusions:
            exclusions.append(str(extra_neg))

    mapping = {
        "生成目标": str(group.get("goal") or "").strip(),
        "电影质感底座": str(params.get("电影质感底座") or "").rstrip("。 ") + "。",
        "额外风格说明": extra_style,
        "参考素材列表": "\n".join(ref_lines),
        "主体与空间关系": spatial_text,
        "时间轴镜头列表": "\n".join(shot_lines),
        "排除内容列表": "、".join(exclusions),
    }
    return UnicodeTemplate(tpl_text).substitute(mapping).strip() + "\n"


def render_upload_manifest(doc: dict) -> str:
    """生成全集文字版《上传清单.txt》，供用户在即梦/火山方舟网页端按序上传。"""
    meta = doc.get("meta") or {}
    lines = [
        f"《{meta.get('剧名', '')}》{meta.get('集数', '')}（{meta.get('版本', 'v01')}）Seedance 2.5 网页端按序上传清单",
        "=" * 68,
        "说明：请每组严格按下方编号顺序依次上传图片与音频，确保与提示词中的 @图片1..N、@音频1..M 一一对应。",
        "",
    ]
    for g in doc.get("groups") or []:
        gn = g.get("n")
        gtitle = g.get("title") or g.get("scene") or f"第{gn}组"
        lines.append(f"【第{gn}组：{gtitle}｜时长 {core_diagram.fmt_seconds(g.get('seconds', 0))} 秒｜视觉配方：{g.get('recipe', '未标')}】")
        imgs = g.get("image_refs") or []
        auds = g.get("audio_refs") or []
        if imgs:
            lines.append("  图片上传顺序：")
            for item in imgs:
                lines.append(f"    {item['tag']}  ->  {item['path']}  （{item['desc']}）")
        else:
            lines.append("  图片上传顺序：（无图片参考，纯文本生成）")
        if auds:
            lines.append("  音频上传顺序：")
            for item in auds:
                lines.append(f"    {item['tag']}  ->  {item['path']}  （{item['desc']}）")
        else:
            lines.append("  音频上传顺序：（本组无角色发声）")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_review_markdown(doc: dict, ruleset: dict, tpl_main: str, scene_diagrams: dict[str, str]) -> str:
    """渲染人类导演与审片子代理阅读的《审阅稿.md》。"""
    params = effective_params(ruleset, doc)
    meta = doc.get("meta") or {}
    assets = doc.get("assets") or {}
    vd = doc.get("visual_design") or {}

    total_sec = sum(float(g.get("seconds", 0)) for g in (doc.get("groups") or []))
    voice_sec = round(sum(
        float(s.get("voice_seconds") or 0)
        for g in (doc.get("groups") or [])
        for s in (g.get("shots") or [])
    ), 2)
    ratio_str = f"{(voice_sec / total_sec * 100):.0f}%" if total_sec > 0 else "0%"

    def fmt_asset_dict(d: dict) -> str:
        if not d:
            return "无"
        out = []
        for k, v in d.items():
            p = v.get("path", "") if isinstance(v, dict) else str(v or "")
            out.append(f"`@{k}`（`{p}`）" if p else f"`@{k}`")
        return "、".join(out)

    group_blocks = []
    for g in doc.get("groups") or []:
        gn = g.get("n")
        scene_key = str(g.get("scene") or "独立回忆（无固定场景）")
        diag_link = (
            f"[{scene_key}调度图](./调度图/{scene_diagrams[scene_key]})"
            if scene_key in scene_diagrams else "（回忆组不绑场景图）"
        )
        b = [
            f"### 第 {gn} 组：{g.get('title', scene_key)}（{core_diagram.fmt_seconds(g.get('seconds', 0))} 秒｜配方：`{g.get('recipe', '')}`）",
            "",
            f"- **【生成目标】**：{g.get('goal', '')}",
            f"- **【配方意图】**：{g.get('recipe_reason', '服务本组核心戏剧张力')}",
            f"- **【场景与调度图】**：`{scene_key}` ｜ {diag_link}",
            f"- **【机位与轴线锁】**：{g.get('camera_lock', '')}",
            f"- **【开场空间状态】**：{g.get('start_state', '')}",
            f"- **【收尾空间状态】**：{g.get('end_state', '')}",
            "",
            "| 镜号 | 时间轴 | 景别 / 机位 / 焦距 | 构图 / 光影 / 运镜 | 画面动作、台词与原稿锚点 |",
            "| :---: | :---: | :--- | :--- | :--- |",
        ]
        for s in g.get("shots") or []:
            t_span = f"{core_diagram.fmt_seconds(s.get('start', 0))}-{core_diagram.fmt_seconds(s.get('end', 0))}s"
            col_cam = " / ".join(x for x in [s.get("scale", ""), s.get("angle", ""), s.get("lens", "")] if x)
            col_aes = "；".join(x for x in [s.get("composition", ""), s.get("lighting", ""), s.get("camera_move", "固定")] if x)
            q_txts = [
                f"`[{q.get('source_id')}]` {q.get('speaker')}({q.get('voice_type','对白')}/{q.get('emotion','')}): \"{q.get('text')}\" ({q.get('seconds')}s)"
                for q in (s.get("quotes") or [])
            ]
            a_refs = [f"`[{aid}]`" for aid in (s.get("action_refs") or [])]
            detail = " ".join(a_refs + [str(s.get("action", ""))] + q_txts)
            b.append(f"| S{s.get('n')} | {t_span} | {col_cam} | {col_aes} | {detail} |")
        b.append("")
        group_blocks.append("\n".join(b))

    lang = params.get("台词语言", "en")
    rate_val = (params.get("标准语速") or {}).get(lang, 2.2)
    diag_list = "、".join(f"[`{k}`](./调度图/{v})" for k, v in scene_diagrams.items()) or "无"

    mapping = {
        "剧名": str(meta.get("剧名", "")),
        "集数": str(meta.get("集数", "")),
        "版本": str(meta.get("版本", "v01")),
        "风格名称": str(params.get("_profile_label", "真人写实电影质感")),
        "画面比例": str(params.get("画面比例", "9:16")),
        "剧本来源": str(meta.get("source_path", "")),
        "台词语言": "纯英文对白" if lang == "en" else "纯中文对白",
        "标准语速": f"{rate_val} {'词/秒' if lang == 'en' else '字/秒'}",
        "组数": str(len(doc.get("groups") or [])),
        "总镜数": str(sum(len(g.get("shots") or []) for g in (doc.get("groups") or []))),
        "总时长": core_diagram.fmt_seconds(total_sec),
        "语音总秒数": str(voice_sec),
        "台词占比": ratio_str,
        "人物清单": fmt_asset_dict(assets.get("人物") or {}),
        "音色清单": fmt_asset_dict(assets.get("音色") or {}),
        "场景清单": fmt_asset_dict(assets.get("场景") or {}),
        "道具清单": fmt_asset_dict(assets.get("道具") or {}),
        "调度图清单": diag_list,
        "视觉弧线": str(vd.get("arc") or "未填写"),
        "母题物件": str(vd.get("motif_prop") or "无特定母题物件"),
        "场景光源": str(vd.get("scene_lights") or "顺应各场景原图固有光源"),
        "分组审阅正文": "\n".join(group_blocks),
    }
    return UnicodeTemplate(tpl_main).substitute(mapping).strip() + "\n"


def render_auditor_packet(doc: dict, sb_sha256: str, soft_warnings: list) -> str:
    """生成喂给只读审片子代理的极简《审片焦点包.md》。"""
    meta = doc.get("meta") or {}
    notes = (doc.get("notes") or {}).get("user_requirements") or []
    lines = [
        f"# 审片焦点包：《{meta.get('剧名', '')}》{meta.get('集数', '')}（{meta.get('版本', 'v01')}）",
        "",
        f"- **当前草稿 SHA-256（写入 审片记录.json 的 sb_sha256）**：`{sb_sha256}`",
        f"- **原剧本路径**：`{meta.get('source_path', '')}`",
        f"- **组数 / 总时长**：{len(doc.get('groups') or [])} 组 / {core_diagram.fmt_seconds(sum(float(g.get('seconds', 0)) for g in (doc.get('groups') or [])))} 秒",
        "- **本轮用户特殊要求**：" + ("；".join(str(x) for x in notes) if notes else "无额外特殊要求"),
        "",
        "## 机器软提示（请审片重点关注是否合理）",
    ]
    if soft_warnings:
        for w in soft_warnings:
            lines.append(f"- `{w.get('rule')}` [{w.get('where')}]：{w.get('message')}")
    else:
        lines.append("- 无软提示告警（M 层 37 项硬门已全部通过）。")
    lines += [
        "",
        "## 审片操作要求",
        "请对照 `references/审片清单.md` 的 8 项标准，结合原剧本、场景/调度图、`审阅稿.md` 与 `直投/*.txt` 逐项核查，并将结论写入工作目录下的 `审片记录.json`。",
    ]
    return "\n".join(lines) + "\n"
