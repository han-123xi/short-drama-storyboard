# -*- coding: utf-8 -*-
"""单文件确定性渲染与归一化模块：
1. 自动计算时间轴、逐句语音秒数、本组首次出场素材序 (@图片1..N, @音频1..M)、首尾空间快照；
2. 将全集概览、每组上传顺序、纯净可一键复制的 Seedance 2.5 直投提示词代码块、逐镜锚点表与审片结论合并渲染进唯一交付文档《分镜.md》。
"""
from __future__ import annotations

import re
from string import Template

import core_diagram
import core_truth
import core_voice


class UnicodeTemplate(Template):
    idpattern = r"[^\W\d]\w*"
    bracedidpattern = r"[^\W\d]\w*"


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
    if doc_params.get("素材引用模式") in ("name", "index"):
        base["素材引用模式"] = doc_params["素材引用模式"]
    if "精简排除词模式" in doc_params:
        base["精简排除词模式"] = bool(doc_params["精简排除词模式"])
    return base


def _source_map(doc: dict) -> dict[str, dict]:
    return {str(item.get("id")): item for item in (doc.get("source_items") or []) if isinstance(item, dict)}


def _character_base_name(asset_key: str) -> str:
    raw = str(asset_key or "").strip()
    for sep in ("-", "·", "_"):
        if sep in raw:
            return raw.split(sep, 1)[0].strip()
    return raw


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


def normalize_doc(doc: dict, ruleset: dict) -> dict:
    """在校验前执行确定性自动计算（编号、时间轴、语音秒数、按首次出场排素材序、首尾状态推导）。"""
    core_truth.hydrate_doc_from_truth(doc)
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
    positions = doc.get("positions") or {}
    vd = doc.get("visual_design") or {}
    scene_amb_map = vd.get("scene_ambient") if isinstance(vd.get("scene_ambient"), dict) else {}
    first_scene_light: dict[str, str] = {}
    first_scene_amb: dict[str, str] = {}

    for gi, group in enumerate(doc.get("groups") or [], 1):
        group["n"] = gi
        if not group.get("is_flashback"):
            skey = str(group.get("scene") or "").strip()
            if skey:
                cur_light = str(group.get("lighting_base") or "").strip()
                if cur_light:
                    first_scene_light.setdefault(skey, cur_light)
                elif skey in first_scene_light and not group.get("lighting_changed"):
                    group["lighting_base"] = first_scene_light[skey]

                cur_amb = str(group.get("ambient_sound") or "").strip()
                if cur_amb:
                    first_scene_amb.setdefault(skey, cur_amb)
                elif skey in first_scene_amb:
                    group["ambient_sound"] = first_scene_amb[skey]
                elif str(scene_amb_map.get(skey) or "").strip():
                    group["ambient_sound"] = str(scene_amb_map[skey]).strip()
                    first_scene_amb.setdefault(skey, group["ambient_sound"])
        cursor = 0
        first_onscreen_order: list[str] = []
        first_voice_order: list[str] = []

        present_entries = group.get("present") or []
        present_by_name = {
            str(entry["name"]): entry
            for entry in present_entries
            if isinstance(entry, dict) and entry.get("name")
        }

        for si, shot in enumerate(group.get("shots") or [], 1):
            shot["n"] = si
            sec_raw = shot.get("seconds")
            if isinstance(sec_raw, (int, float)) and not isinstance(sec_raw, bool):
                sec_val = int(round(sec_raw)) if abs(float(sec_raw) - round(float(sec_raw))) < 1e-9 else float(sec_raw)
            else:
                sec_val = 2
                shot["seconds"] = sec_val

            if shot.get("_manual_timeline"):
                cursor = shot.get("end", cursor)
            else:
                shot["start"] = cursor
                cursor = cursor + sec_val if isinstance(sec_val, int) and isinstance(cursor, int) else round(cursor + float(sec_val), 2)
                shot["end"] = cursor

            for cname in (shot.get("onscreen") or []):
                cname_s = str(cname).strip()
                if cname_s and cname_s not in vo_roles and cname_s not in first_onscreen_order:
                    first_onscreen_order.append(cname_s)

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
                    v_sec = 2.0
                q["seconds"] = v_sec
                total_v += v_sec

            if quotes:
                if shot.get("_manual_voice_seconds") is not True:
                    shot["voice_seconds"] = round(total_v, 2)
            else:
                shot["voice_seconds"] = None

        for cname in present_by_name:
            if cname not in vo_roles and cname not in first_onscreen_order:
                first_onscreen_order.append(cname)

        if group.get("_manual_group_seconds") is not True:
            g_sum = sum(float(s.get("seconds", 0)) for s in (group.get("shots") or []))
            group["seconds"] = int(round(g_sum)) if abs(g_sum - round(g_sum)) < 1e-9 else round(g_sum, 2)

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

            ref_mode = params.get("素材引用模式", "name")
            for idx, item in enumerate(image_refs, 1):
                item["tag"] = f"@{item['name']}" if ref_mode == "name" else f"@图片{idx}"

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
                    "tag": f"@{spk}音色" if ref_mode == "name" else f"@音频{idx}",
                    "speaker": spk,
                    "voice_only": is_vo,
                    "path": v_path or f"[待关联音色音频: {spk}]",
                    "desc": f"{v_desc}（电话/画外音，人物不入画）" if is_vo else v_desc,
                })

            group["image_refs"] = image_refs
            group["audio_refs"] = audio_refs
            group["_first_onscreen_order"] = first_onscreen_order
            group["_first_voice_order"] = first_voice_order

        if not group.get("start_state"):
            group["start_state"] = _build_state_summary(present_entries, positions, group.get("start_props_note", ""))
        if not group.get("end_state"):
            end_entries = group.get("end_present") or present_entries
            group["end_state"] = _build_state_summary(end_entries, positions, group.get("end_props_note", ""))

    return doc


def _clean_for_direct(text: str, positions: dict) -> str:
    out = str(text or "").strip()
    for code, info in (positions or {}).items():
        anchor = str((info or {}).get("anchor") or "").strip()
        if anchor:
            out = re.sub(r"(?<![A-Za-z0-9@])" + re.escape(code) + r"(?![A-Za-z0-9])\s*", "", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _camera_side(group: dict) -> str:
    """本组机位落在轴线的哪一侧（A/B）。同场景换组可自由换侧，画面左右由该侧自动推导。"""
    raw = str(group.get("camera_side") or "").strip().upper()
    return raw if raw in ("A", "B") else "A"


def _flip_side(side: str) -> str:
    """把画面左右翻转（换机位侧时使用）。"""
    s = str(side or "")
    if "左" in s:
        return s.replace("左", "右")
    if "右" in s:
        return s.replace("右", "左")
    return s


def _derive_screen_side(entry: dict, positions: dict, camera_side: str) -> str:
    """由站位坐标 x 与机位侧确定性推导画面左右，避免人工手写自相矛盾的方位。"""
    pos_code = str(entry.get("pos") or "").strip()
    pos_info = positions.get(pos_code) or {}
    try:
        x = float((pos_info or {}).get("x"))
    except (TypeError, ValueError):
        return ""
    others = []
    for code, info in (positions or {}).items():
        if not isinstance(info, dict) or str(code).strip() == pos_code:
            continue
        try:
            others.append(float(info.get("x")))
        except (TypeError, ValueError):
            continue
    mid = (sum(others) / len(others)) if others else 0.5
    on_right = x >= mid
    if camera_side == "B":
        on_right = not on_right
    return "画面右侧" if on_right else "画面左侧"


def _resolve_screen_side(entry: dict, positions: dict, group: dict) -> str:
    """画面左右解析（v3.3.1）：
    - 仅当本组显式声明了 camera_side（A/B）开启自动推导模式时，按坐标 x 与机位侧自动推导；
    - 未声明 camera_side 的普通手写模式，绝对优先保留手写 screen_side，绝不用均值算法篡改；
    - 手写 screen_side 为空时才兜底推导。"""
    has_explicit_cam_side = str(group.get("camera_side") or "").strip().upper() in ("A", "B")
    explicit = str(entry.get("screen_side") or "").strip()
    if has_explicit_cam_side:
        return _derive_screen_side(entry, positions, _camera_side(group)) or explicit
    if explicit:
        return explicit
    return _derive_screen_side(entry, positions, "A")


def _build_shot_staging_clause(group: dict, shot: dict, positions: dict) -> str:
    """单镜方位锚（v3.3.1 精准减噪）：
    - 单人镜：全组站位已在组头锚定，仅组首镜/入离场镜/走位镜补锚，省字数给表演；
    - 多人同框镜（>=2人）：绝不减噪，始终按画左→画右输出绝对占位，根治双人镜站位互换。"""
    explicit = _clean_for_direct(shot.get("staging") or "", positions).rstrip("。；， ")
    if explicit:
        return explicit

    present = group.get("present") or []
    if not present:
        return ""

    shots_by_n = {int(s.get("n", i + 1)): s for i, s in enumerate(group.get("shots") or [])}
    s_start = float(shot.get("start", 0) or 0)
    s_end = float(shot.get("end", 0) or 0)
    shot_n = int(shot.get("n") or 1)
    group_first_n = min(shots_by_n) if shots_by_n else 1
    has_explicit_onscreen = "onscreen" in shot and isinstance(shot.get("onscreen"), list)
    onscreen_names = [str(x).strip() for x in (shot.get("onscreen") or []) if str(x).strip()]
    move_to = shot.get("move_to") or {}

    entries_by_char = {
        str(e.get("name") or e.get("character") or "").strip(): e
        for e in present if isinstance(e, dict)
    }
    if has_explicit_onscreen:
        target_names = onscreen_names
    else:
        target_names = [
            str(e.get("name") or e.get("character") or "").strip()
            for e in present if isinstance(e, dict)
        ]

    is_multi_onscreen = has_explicit_onscreen and len(onscreen_names) >= 2
    parts = []
    for cname in target_names:
        e = entries_by_char.get(cname)
        if not e:
            continue
        if not has_explicit_onscreen:
            if e.get("enter_shot"):
                in_s = shots_by_n.get(int(e["enter_shot"]))
                if in_s and s_end <= float(in_s.get("start", 0)):
                    continue
            if e.get("exit_shot"):
                out_s = shots_by_n.get(int(e["exit_shot"]))
                if out_s and s_start >= float(out_s.get("end", 0)):
                    continue
        moving = bool(move_to.get(cname))
        is_entry = bool(e.get("enter_shot")) and int(e["enter_shot"]) == shot_n
        is_exit = bool(e.get("exit_shot")) and int(e["exit_shot"]) == shot_n
        if shot_n != group_first_n and not is_multi_onscreen and not moving and not is_entry and not is_exit:
            continue
        side = _resolve_screen_side(e, positions, group)
        facing = str(e.get("facing") or "").strip()
        if not (side or facing):
            continue
        desc = f"{side}{cname}{facing}" if side else f"{cname}{facing}"
        parts.append(desc)

    return "、".join(parts)


def _compose_shot_performance(shot: dict, positions: dict) -> str:
    """v3.3 四段表演链：pre_beat 开口前触发 → perceive 接收到对方信息 → action 动作与开口中段 → residue 收尾余韵。"""
    segs = []
    for key in ("pre_beat", "perceive", "action", "residue"):
        val = _clean_for_direct(shot.get(key) or "", positions).rstrip("。；， ")
        if val:
            segs.append(val)
    return "，".join(segs)


def _compact_shot_lighting(shot_light: str, group_light_base: str) -> str:
    """单镜光影减噪（v3.1）：当整组已有全局实景主光源（lighting_base）且单镜光影为冗长重复套话时自动省去，
    仅保留特殊局部光（材质光/逆光/剪影/暗影变化/反光等），把 Seedance 2.5 注意力预算还给人物表演。"""
    s = str(shot_light or "").strip()
    if not s:
        return ""
    base = str(group_light_base or "").strip()
    if not base:
        return s
    special_markers = ("材质", "逆光", "剪影", "轮廓", "反光", "光斑", "闪光", "屏幕光", "烛光", "车灯", "警灯", "暗", "冷光", "暖光", "侧光")
    boilerplate_markers = ("均匀塑造人物立体骨相", "面部受光通透", "眼神光清亮", "自然漫反射")
    if any(m in s for m in boilerplate_markers) and not any(k in s for k in ("材质", "警灯", "屏幕光", "烛光", "闪光")):
        return ""
    if s == base or (len(s) >= 24 and base[:8] in s and not any(k in s for k in special_markers)):
        return ""
    return s


def render_direct_group(
    doc: dict,
    group: dict,
    ruleset: dict,
    tpl_text: str,
    state_chain_mode: bool = False,
) -> str:
    """渲染单组 Seedance 2.5 纯净直投提示词文本（对齐官方 sd25-pe 纯正向正文、独立【排除内容】段与可选无时间码状态链模式）。"""
    params = effective_params(ruleset, doc)
    lang_default = params.get("台词语言", "en")
    positions = doc.get("positions") or {}
    heights = ((doc.get("assets") or {}).get("身高比例") or "")
    appearance_anchors = ((doc.get("assets") or {}).get("角色外观锚点") or {})
    group_overrides = group.get("appearance_overrides") or {}

    img_ByName = {r["name"]: r["tag"] for r in (group.get("image_refs") or []) if r.get("kind") == "character"}
    scene_refs = [r for r in (group.get("image_refs") or []) if r.get("kind") in ("scene", "composite_scene")]
    prop_refs = [r for r in (group.get("image_refs") or []) if r.get("kind") == "prop"]
    aud_ByName = {r["speaker"]: r["tag"] for r in (group.get("audio_refs") or [])}

    shots_by_n = {int(s.get("n", i)): s for i, s in enumerate(group.get("shots") or [], 1)}
    group_end_sec = core_diagram.fmt_seconds(group.get("seconds", 0))

    has_composite = any(r.get("kind") == "composite_scene" for r in scene_refs)
    char_tags_for_iso = [r["tag"] for r in (group.get("image_refs") or []) if r.get("kind") == "character"]

    duty_lines = []
    for r in group.get("image_refs") or []:
        kind = r.get("kind")
        if kind == "character":
            if has_composite:
                duty_lines.append(
                    f"{r['tag']}用于{r['name']}的高清电影级面部五官、皮肤肌理、发丝与服装精细质感，不采用原图背景、棚拍灰底与均匀柔光、多视角排版边框与文字标注。"
                )
            else:
                duty_lines.append(f"{r['tag']}用于{r['name']}的五官、发型与服装造型，不采用原图背景、棚拍灰底与均匀柔光、多视角排版边框与文字标注。")
        elif kind == "composite_scene":
            if char_tags_for_iso:
                duty_lines.append(
                    f"{r['tag']}仅用于{r['name']}的空间结构、家具固定位置、光线方向与人物相对站位距离关系；"
                    f"所有人物面部五官、肤质细节、发型与服装精细纹理严格以{'、'.join(char_tags_for_iso)}单人高清图为准，"
                    f"不采用{r['tag']}中的远景小脸五官与静态质感及无关文字标注。"
                )
            else:
                duty_lines.append(f"{r['tag']}用于{r['name']}的多人实景定妆站位关系、空间结构、家具固定位置与光线方向，不采用图中无关文字标注。")
        elif kind == "scene":
            duty_lines.append(f"{r['tag']}用于{r['name']}的空间布局、家具陈设固定位置与环境光线方向，不采用图中无关人物。")
        elif kind == "prop":
            duty_lines.append(f"{r['tag']}用于关键道具{r['name']}的外观形态与材质细节，不采用原图背景与文字标注。")
        else:
            duty_lines.append(f"{r['tag']}用于{r['desc']}参考，不采用无关背景与文字标注。")

    for a in group.get("audio_refs") or []:
        if a.get("voice_only"):
            duty_lines.append(f"{a['tag']}用于{a['speaker']}的电话/画外音音色参考（仅采用声音，该人物绝不入画）。")
        else:
            duty_lines.append(f"{a['tag']}用于{a['speaker']}的说话音色参考。")

    if not duty_lines:
        duty_lines.append("本组无外部图片与音频参考，直接按下方主体设定与事件脚本生成。")

    if group.get("is_flashback"):
        spatial_text = str(group.get("spatial_prose") or "本组为独立回忆片段，不绑定固定实景图，按各时间段具体环境、人物固定站位与物品归属生成。")
    else:
        present_entries = group.get("present") or []
        names_str = "、".join(str(e.get("name")) for e in present_entries if e.get("name"))
        vo_in_group = [a["speaker"] for a in (group.get("audio_refs") or []) if a.get("voice_only")]
        vo_clause = f"（{'、'.join(vo_in_group)}仅为电话/画外声音，人物全程绝不入画）" if vo_in_group else ""
        axis = _clean_for_direct(group.get("camera_lock") or "", positions)

        def _fmt_listen(cname_arg: str, raw_text: str) -> str:
            t = str(raw_text or "").strip().rstrip("。；， ")
            if not t:
                return ""
            if re.match(r"^听[^。；，]{0,12}时", t):
                return f"{cname_arg}{t}"
            return f"{cname_arg}听人说话时{t}"

        cam_side = _camera_side(group)
        person_clauses = []
        listen_clauses = []
        for e in present_entries:
            cname = str(e.get("name") or "")
            itag = img_ByName.get(cname, "")
            override_note = str(group_overrides.get(cname) or "").strip()
            truth_look = core_truth.resolve_look_card(doc, group, cname)
            look_note = override_note or truth_look or str(appearance_anchors.get(cname) or "").strip()
            if itag and (override_note or truth_look):
                tag_prefix = f"{cname}（外貌与基础服装参考{itag}，{override_note or truth_look}）"
            elif itag:
                tag_prefix = f"{cname}（外貌与服装参考{itag}）"
            elif look_note:
                tag_prefix = f"{cname}（{look_note}）"
            else:
                tag_prefix = cname

            entry_note = ""
            if e.get("enter_shot") and int(e["enter_shot"]) > 1:
                in_shot = shots_by_n.get(int(e["enter_shot"]))
                t_in = core_diagram.fmt_seconds(in_shot.get("start", 0)) if in_shot else "中途"
                entry_note = f"（{t_in}秒入场，0-{t_in}秒不入画）"

            exit_note = ""
            if e.get("exit_shot"):
                out_shot = shots_by_n.get(int(e["exit_shot"]))
                t_out = core_diagram.fmt_seconds(out_shot.get("end", 0)) if out_shot else "中途"
                exit_note = f"（{t_out}秒离场，{t_out}-{group_end_sec}秒不入画）"

            pos_info = positions.get(str(e.get("pos") or "")) or {}
            anchor = e.get("anchor") or pos_info.get("anchor") or ""
            side = _resolve_screen_side(e, positions, group)
            posture = e.get("posture") or ""
            facing = e.get("facing") or ""
            holding = e.get("holding") or ""
            detail = "，".join(x for x in [side, anchor, posture, facing, holding] if x)
            person_clauses.append(f"{tag_prefix}{entry_note}{exit_note}：{detail}")

            listen = _clean_for_direct(
                str((doc.get("character_acting") or {}).get(cname, {}).get("listen") or ""), positions
            ).rstrip("。；， ")
            if listen:
                listen_clauses.append(_fmt_listen(cname, listen))

        prev_link = f"承接上组末态：{_clean_for_direct(group['transition_note'], positions).rstrip('。')}。" if group.get("transition_note") else ""
        scene_lock_clause = (
            f"空间结构与家具固定摆放对齐{scene_refs[0]['tag']}。"
            if scene_refs else ""
        )
        prop_lock_clause = (
            "关键道具形态对齐" + "、".join(f"{p['name']}（{p['tag']}）" for p in prop_refs) + "。"
            if prop_refs else ""
        )
        props_ledger = str(group.get("props_state") or "").strip()
        props_ledger_clause = f"物品数量与固定摆放：{_clean_for_direct(props_ledger, positions).rstrip('。')}。" if props_ledger else ""
        height_clause = f" {heights.rstrip('。')}。" if heights else ""
        listen_clause = f"{'；'.join(listen_clauses)}。" if listen_clauses else ""
        if has_composite and bool(group.get("compact_spatial_with_keyframe")):
            entry_exit_brief = []
            for e in present_entries:
                cn = str(e.get("name") or "")
                en_s = e.get("enter_shot")
                ex_s = e.get("exit_shot")
                if en_s and int(en_s) > 1:
                    in_sh = shots_by_n.get(int(en_s))
                    t_in = core_diagram.fmt_seconds(in_sh.get("start", 0)) if in_sh else "中途"
                    entry_exit_brief.append(f"{cn}于{t_in}秒入场（0-{t_in}秒不入画）")
                if ex_s:
                    out_sh = shots_by_n.get(int(ex_s))
                    t_out = core_diagram.fmt_seconds(out_sh.get("end", 0)) if out_sh else "中途"
                    entry_exit_brief.append(f"{cn}于{t_out}秒离场（{t_out}-{group_end_sec}秒不入画）")
            ee_clause = ("；".join(entry_exit_brief) + "。") if entry_exit_brief else ""
            spatial_text = (
                f"本组仅 {names_str} 入画{vo_clause}。空间格局、家具位置与人物相对站位距离严格对齐{scene_refs[0]['tag']}。"
                f"{prop_lock_clause}{prev_link}{axis.rstrip('。')}。{ee_clause}{props_ledger_clause}"
            ).strip()
        else:
            spatial_text = (
                f"本组仅 {names_str} 入画{vo_clause}。{scene_lock_clause}{prop_lock_clause}{prev_link}{axis.rstrip('。')}。"
                f"{'；'.join(person_clauses)}。{listen_clause}{props_ledger_clause}{height_clause}"
            ).strip()

    shot_lines = []
    onscreen_total = len(group.get("present") or [])
    group_light_base = str(group.get("lighting_base") or "").strip()
    for shot in group.get("shots") or []:
        t0 = core_diagram.fmt_seconds(shot.get("start", 0))
        t1 = core_diagram.fmt_seconds(shot.get("end", 0))
        shot_light = _compact_shot_lighting(shot.get("lighting") or "", group_light_base)
        cam_parts = [
            str(shot.get("scale") or "").strip(),
            str(shot.get("angle") or "").strip(),
            str(shot.get("lens") or "").strip(),
            str(shot.get("composition") or "").strip(),
            shot_light,
            str(shot.get("camera_move") or "").strip(),
        ]
        cam_str = "，".join(p.rstrip("，。；") for p in cam_parts if p).strip()
        staging_str = _build_shot_staging_clause(group, shot, positions)
        geo_str = core_truth.derive_shot_geometry_clause(doc, group, shot)
        if geo_str and geo_str not in cam_str and geo_str not in staging_str:
            staging_str = f"{geo_str}，{staging_str}" if staging_str else geo_str
        act_str = _compose_shot_performance(shot, positions)

        q_parts = []
        speaking_in_shot = set()
        for q in shot.get("quotes") or []:
            spk = str(q.get("speaker") or "").strip()
            speaking_in_shot.add(spk)
            emo = str(q.get("emotion") or "自然克制").strip()
            vocal = str(q.get("vocal_delivery") or "").strip()
            delivery = f"{emo}，{vocal}" if vocal else emo
            txt = str(q.get("text") or "").strip().strip("{}“”\"'")
            vtype = str(q.get("voice_type") or "对白")
            atag = aud_ByName.get(spk, "")
            ref_hint = f"，音色参考{atag}" if atag else ""
            q_lang = core_voice.detect_language(txt)
            if q_lang not in ("en", "zh"):
                q_lang = lang_default
            lang_phrase = "使用英语" if q_lang == "en" else ""
            if vtype == "OS":
                q_parts.append(f"{spk}（{delivery}{ref_hint}，画面内保持双唇闭合）{lang_phrase}内心独白画外音：{{{txt}}}")
            elif vtype == "VO":
                q_parts.append(f"{spk}（{delivery}{ref_hint}，电话/画外音，人物不入画）{lang_phrase}画外音说：{{{txt}}}")
            else:
                q_parts.append(f"{spk}（{delivery}{ref_hint}）{lang_phrase}说：{{{txt}}}")

        silent_clause = ""
        if q_parts and any(q.get("voice_type", "对白") == "对白" for q in (shot.get("quotes") or [])):
            has_explicit_onscreen = "onscreen" in shot and isinstance(shot.get("onscreen"), list)
            if has_explicit_onscreen:
                others = [str(c).strip() for c in shot["onscreen"] if str(c).strip() and str(c).strip() not in speaking_in_shot]
            else:
                others = [
                    str(e.get("name") or "").strip()
                    for e in (group.get("present") or [])
                    if isinstance(e, dict) and e.get("name") and str(e.get("name")).strip() not in speaking_in_shot
                ]
            if others:
                acting_map = doc.get("character_acting") or {}
                shot_listen_overrides = shot.get("listener_reactions") if isinstance(shot.get("listener_reactions"), dict) else {}
                reacts = []
                for cname in others:
                    raw_note = shot_listen_overrides.get(cname)
                    if raw_note is None or not str(raw_note).strip():
                        raw_note = (acting_map.get(cname) or {}).get("listen") or ""
                    act_note = _clean_for_direct(str(raw_note), positions).rstrip("。；， ")
                    if act_note:
                        if re.match(r"^听[^。；，]{0,12}时", act_note):
                            reacts.append(f"{cname}{act_note}")
                        else:
                            reacts.append(f"{cname}听人说话时{act_note}")
                    else:
                        reacts.append(f"{cname}双唇自然轻合、视线锁住对方")
                silent_clause = " 未开口人物" + "；".join(reacts) + "。"

        sfx_raw = str(shot.get("sfx") or "").strip().rstrip("。； ").strip("<>")
        sfx_clause = f" 音效：<{sfx_raw}>。" if sfx_raw else ""

        segs = [s for s in [cam_str, staging_str, act_str] if s]
        body = "。".join(segs) + "。"
        if q_parts:
            body += " " + " ".join(q_parts) + silent_clause
        if sfx_clause:
            body += sfx_clause
        if state_chain_mode:
            pre_txt = _clean_for_direct(shot.get("pre_beat") or "", positions).rstrip("。；， ")
            per_txt = _clean_for_direct(shot.get("perceive") or "", positions).rstrip("。；， ")
            act_only = _clean_for_direct(shot.get("action") or "", positions).rstrip("。；， ")
            res_txt = _clean_for_direct(shot.get("residue") or "", positions).rstrip("。；， ")
            chain_parts = []
            start_desc = "，".join(x for x in [staging_str, pre_txt] if x)
            if start_desc:
                chain_parts.append(f"起始：{start_desc}。")
            if per_txt:
                chain_parts.append(f"接收：{per_txt}。")
            mid_desc = act_only or act_str
            if mid_desc:
                chain_parts.append(f"演进：{mid_desc}。")
            if q_parts:
                chain_parts.append(" ".join(q_parts) + silent_clause)
            if res_txt:
                chain_parts.append(f"末态：{res_txt}。")
            if sfx_clause:
                chain_parts.append(sfx_clause.strip())
            shot_no = shot.get("n") or (len(shot_lines) + 1)
            shot_lines.append(f"镜{shot_no}（{cam_str}）：{' '.join(chain_parts).strip()}")
        else:
            hc_prefix = "[HARD CUT] " if (bool((doc.get("meta") or {}).get("hard_cut_explicit")) and len(shot_lines) > 0) else ""
            shot_lines.append(f"{hc_prefix}{t0}-{t1}秒：{body.strip()}")

    extra_style = ""
    flashback_exclusions: list[str] = []
    if group.get("is_flashback"):
        extra_style = " 本组为记忆片段，延续同一写实电影胶片质感与自然光影。"
        flashback_exclusions = ["柔光滤镜", "泛黄滤镜", "闪白转场", "叠化滤镜", "慢动作特效"]
    elif group.get("lighting_base"):
        extra_style = f" 实景主光源：{str(group['lighting_base']).rstrip('。')}。"

    vd = doc.get("visual_design") or {}
    scene_amb_map = vd.get("scene_ambient") if isinstance(vd.get("scene_ambient"), dict) else {}
    amb_raw = str(group.get("ambient_sound") or scene_amb_map.get(str(group.get("scene") or "")) or "").strip()
    ambient_clause = f" 统一环境底音：{amb_raw.rstrip('。')}。" if amb_raw else ""

    # 统一将所有排除项收口至末尾独立【排除内容】段（支持 params.精简排除词模式 将默认 34 条压至 ≤8 条高危词）
    excl_items: list[str] = []
    base_excl_list = (
        (params.get("精简高危排除词") or [])
        if bool(params.get("精简排除词模式"))
        else (params.get("固定排除内容") or [])
    )
    for item in base_excl_list:
        s_item = str(item).strip()
        if s_item and s_item not in excl_items:
            excl_items.append(s_item)
    for item in flashback_exclusions:
        if item not in excl_items:
            excl_items.append(item)
    for item in (group.get("extra_exclusions") or []):
        s_item = str(item).strip()
        if s_item and s_item not in excl_items:
            excl_items.append(s_item)
    exclusions_text = "、".join(excl_items) + "。" if excl_items else "换脸、穿模、背景音乐、对白字幕、水印。"

    has_any_quote = any(bool(s.get("quotes")) for s in (group.get("shots") or []))
    voice_consistency = (
        "说话人与参考音频一一对应，未开口人物保持自然闭口聆听。"
        if has_any_quote
        else "本组全程纯无声表演，在场人物双唇保持自然轻合。"
    )

    mapping = {
        "生成目标": str(group.get("goal") or "").strip(),
        "参考素材职责列表": "\n".join(duty_lines),
        "主体与空间锚定": spatial_text,
        "事件脚本列表": "\n".join(shot_lines),
        "电影质感底座": str(params.get("电影质感底座") or "").rstrip("。 ") + "。",
        "额外风格说明": extra_style,
        "统一环境底音": ambient_clause,
        "人声一致说明": voice_consistency,
        "排除内容列表": exclusions_text,
    }
    return UnicodeTemplate(tpl_text).substitute(mapping).strip()


def render_episode_markdown(
    doc: dict,
    ruleset: dict,
    tpl_main: str,
    tpl_direct: str,
    scene_diagrams: dict[str, str],
    audit_rec: dict | None = None,
    dual_variant: bool = False,
) -> str:
    """将整集所有信息（上传顺序 + 可一键复制的直投提示词 + 锚点核对表 + 审片记录）合并渲染为单一《分镜.md》。"""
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
            if p and not p.startswith("["):
                uri = "file:///" + p.replace("\\", "/").lstrip("/")
                out.append(f"[@{k}](<{uri}>)")
            else:
                out.append(f"`@{k}`（`{p}`）" if p else f"`@{k}`")
        return "、".join(out)

    group_direct_blocks = []
    trace_blocks = []

    for g in doc.get("groups") or []:
        gn = g.get("n")
        gtitle = g.get("title") or g.get("scene") or f"第{gn}组"
        gsec = core_diagram.fmt_seconds(g.get("seconds", 0))
        scene_key = str(g.get("scene") or "独立回忆（无固定场景）")
        diag_link = (
            f"[{scene_key}调度图](./调度图/{scene_diagrams[scene_key]})"
            if scene_key in scene_diagrams else "独立回忆（不绑场景图）"
        )

        imgs = g.get("image_refs") or []
        auds = g.get("audio_refs") or []
        img_str = " ｜ ".join(f"`{i['tag']}` → `{i['path']}`（{i['desc']}）" for i in imgs) if imgs else "无图片"
        aud_str = " ｜ ".join(f"`{a['tag']}` → `{a['path']}`（{a['desc']}）" for a in auds) if auds else "无音频"

        direct_prompt = render_direct_group(doc, g, ruleset, tpl_direct, state_chain_mode=False)

        ref_mode = params.get("素材引用模式", "name")
        img_lbl = "本组需上传图片（任意顺序）" if ref_mode == "name" else "按序上传图片"
        aud_lbl = "本组需上传音频（任意顺序）" if ref_mode == "name" else "按序上传音频"
        gb = [
            f"### 第 {gn} 组：{gtitle}（{gsec} 秒｜视觉配方：`{g.get('recipe', '')}`）",
            "",
            f"- **场景与调度**：{diag_link}",
            f"- **{img_lbl}**：{img_str}",
            f"- **{aud_lbl}**：{aud_str}",
            "",
            "```text",
            direct_prompt,
            "```",
            "",
        ]
        if dual_variant:
            chain_prompt = render_direct_group(doc, g, ruleset, tpl_direct, state_chain_mode=True)
            gb.extend([
                "<details>",
                "<summary>展开查看：无时间码状态链版（高光微表演精修 / 交叉剪辑用）</summary>",
                "",
                "```text",
                chain_prompt,
                "```",
                "",
                "</details>",
                "",
            ])
        if g.get("need_blocking_keyframe") or g.get("blocking_keyframe_prompt"):
            bk_prompt = core_truth.build_blocking_keyframe_prompt(doc, g)
            if bk_prompt:
                gb.extend([
                    "<details>",
                    "<summary>展开查看：本组关键阵型图（16:9 实景定妆站位图）一键生图提示词（外部平台替换用）</summary>",
                    "",
                    "```text",
                    bk_prompt,
                    "```",
                    "",
                    "</details>",
                    "",
                ])
        group_direct_blocks.append("\n".join(gb))

        tb = [
            f"#### 第 {gn} 组：{gtitle}（开场：{g.get('start_state', '')} → 收尾：{g.get('end_state', '')}）",
            "",
            "| 镜号 | 时间轴 | 景别/机位/焦距 | 原稿锚点与语音核算 |",
            "| :---: | :---: | :--- | :--- |",
        ]
        for s in g.get("shots") or []:
            t_span = f"{core_diagram.fmt_seconds(s.get('start', 0))}-{core_diagram.fmt_seconds(s.get('end', 0))}s"
            col_cam = " / ".join(x for x in [s.get("scale", ""), s.get("angle", ""), s.get("lens", "")] if x)
            q_txts = [
                f"`[{q.get('source_id')}]` {q.get('speaker')}({q.get('voice_type','对白')}): \"{q.get('text')}\" ({q.get('seconds')}s)"
                for q in (s.get("quotes") or [])
            ]
            a_refs = [f"`[{aid}]`" for aid in (s.get("action_refs") or [])]
            detail = " ".join(a_refs + [str(s.get("action", ""))] + q_txts)
            tb.append(f"| S{s.get('n')} | {t_span} | {col_cam} | {detail} |")
        tb.append("")
        trace_blocks.append("\n".join(tb))

    if audit_rec:
        audit_lines = [
            f"- **结论**：`{audit_rec.get('verdict')}`（模式：`{audit_rec.get('mode')}`，第 `{audit_rec.get('round', 1)}` 轮，SHA-256：`{audit_rec.get('sb_sha256')}`）",
            f"- **总结**：{audit_rec.get('summary', '')}",
            "",
            "| 检查项 | 状态 | 核验证据 |",
            "| :---: | :---: | :--- |",
        ]
        for c in audit_rec.get("checks") or []:
            audit_lines.append(f"| `{c.get('id')}` | **{c.get('status')}** | {c.get('evidence', '')} |")
        audit_block = "\n".join(audit_lines)
    else:
        audit_block = "（待独立子代理审片通过后自动嵌入终审记录）"

    lang = params.get("台词语言", "en")
    rate_val = (params.get("标准语速") or {}).get(lang, 2.2)
    diag_list = "、".join(f"[`{k}`](./调度图/{v})" for k, v in scene_diagrams.items()) or "无"
    diag_previews = "\n\n".join(
        f"![{k}总览调度图](./调度图/{v})" for k, v in scene_diagrams.items()
    )

    mapping = {
        "剧名": str(meta.get("剧名", "")),
        "集数": str(meta.get("集数", "")),
        "版本": str(meta.get("版本", "v01")),
        "目标模型": str(params.get("目标模型", "Seedance 2.5")),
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
        "调度图预览区": diag_previews,
        "视觉弧线": str(vd.get("arc") or "未填写"),
        "母题物件": str(vd.get("motif_prop") or "无特定母题物件"),
        "场景光源": str(vd.get("scene_lights") or "顺应各场景原图固有光源"),
        "分组直投正文": "\n".join(group_direct_blocks).rstrip(),
        "逐镜核对表": "\n".join(trace_blocks).rstrip(),
        "审片结论块": audit_block,
    }
    return UnicodeTemplate(tpl_main).substitute(mapping).strip() + "\n"


def render_auditor_packet(doc: dict, sb_sha256: str, soft_warnings: list) -> str:
    """生成喂给只读审片子代理的极简《审片焦点包.md》（仅存于工作目录 .build_staging）。"""
    meta = doc.get("meta") or {}
    notes = (doc.get("notes") or {}).get("user_requirements") or []
    char_acting = doc.get("character_acting") or {}
    lines = [
        f"# 审片焦点包：《{meta.get('剧名', '')}》{meta.get('集数', '')}（{meta.get('版本', 'v01')}）",
        "",
        f"- **当前草稿 SHA-256（写入 审片记录.json 的 sb_sha256）**：`{sb_sha256}`",
        f"- **原剧本路径**：`{meta.get('source_path', '')}`",
        f"- **人物表演手册路径**：`{meta.get('acting_manual_path', '') or '未单独挂接（按默认性格与配角功能演技库核查）'}`",
        f"- **组数 / 总时长**：{len(doc.get('groups') or [])} 组 / {core_diagram.fmt_seconds(sum(float(g.get('seconds', 0)) for g in (doc.get('groups') or [])))} 秒",
        "- **本轮用户特殊要求**：" + ("；".join(str(x) for x in notes) if notes else "无额外特殊要求"),
        "",
    ]
    if char_acting:
        lines.append("## 本集全员演技设定（凡开口必有戏，审片逐人核查）")
        for cname, info in char_acting.items():
            if isinstance(info, dict):
                base = str(info.get("baseline") or "").strip()
                tell = str(info.get("tell") or "").strip()
                intent = str(info.get("intent") or "未填").strip()
                rhythm = str(info.get("rhythm") or "未填").strip()
                avoid = str(info.get("avoid") or "未填").strip()
                prefix = f"基线={base} ｜ 偏离指纹={tell} ｜ " if (base or tell) else ""
                lines.append(f"- **{cname}**：{prefix}意图={intent} ｜ 节奏与声调={rhythm} ｜ 避雷={avoid}")
            else:
                lines.append(f"- **{cname}**：{info}")
        lines.append("")
    lines.append("## 组间终局状态交接表（审片核对跨组站位/姿态/手持物/装束衔接）")
    positions = doc.get("positions") or {}
    for g in doc.get("groups") or []:
        if g.get("is_flashback"):
            continue
        gn = g.get("n")
        g_scene = str(g.get("scene") or "")
        end_list = g.get("end_present") or g.get("present") or []
        ov = g.get("appearance_overrides") or {}
        items = []
        for e in end_list:
            if not isinstance(e, dict) or not e.get("name"):
                continue
            cn = str(e["name"])
            side = _resolve_screen_side(e, positions, g)
            bits = [x for x in (side, str(e.get("pos") or ""), str(e.get("posture") or ""), str(e.get("holding") or ""), str(ov.get(cn) or "")) if x]
            items.append(f"{cn}（{'/'.join(bits)}）")
        lines.append(f"- **G{gn} [{g_scene}] 末态**：" + ("；".join(items) if items else "无在场人物"))
    lines.append("")
    lines.append("## 机器软提示（请审片重点关注是否合理）")
    if soft_warnings:
        for w in soft_warnings:
            lines.append(f"- `{w.get('rule')}` [{w.get('where')}]：{w.get('message')}")
    else:
        lines.append("- 无软提示告警（M 层 41 项硬门已全部通过）。")
    lines += [
        "",
        "## 审片操作要求",
        "请对照 `references/审片清单.md` 的 8 项标准，结合原剧本、场景/调度图与 `.build_staging/分镜.md` 逐项核查，并将结论写入工作目录下的 `审片记录.json`。",
    ]
    return "\n".join(lines) + "\n"
