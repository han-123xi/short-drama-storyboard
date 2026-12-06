"""v5.0 世界资产真值库与数学几何推导引擎（core_truth.py）。

职责：
1. 加载全剧可复用的 project_truth.json（场景合法空地槽位 slots + 盲区 + 人物看原图精确视觉卡 look_cards + 道具视觉卡 prop_cards）；
2. 用数学 x 坐标推导单镜画面左右占位、视线朝向、单人镜干净负空间与跨位走位后的同步转身提示；
3. 为满足 3 类高危条件的组生成 16:9 实景定妆站位图（关键阵型图）双轨生图提示词。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_project_truth(doc: dict) -> dict:
    """按优先级加载剧集真值库：doc 内联 project_truth > meta.truth_path 文件。"""
    inline = doc.get("project_truth")
    if isinstance(inline, dict) and inline:
        return inline
    tpath = str((doc.get("meta") or {}).get("truth_path") or "").strip()
    if tpath:
        p = Path(tpath)
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                return {}
    return {}


def hydrate_doc_from_truth(doc: dict) -> dict:
    """用 project_truth 为 doc 补齐未手写的合法槽位 positions 与 scene_views（绝不覆盖手写项，保旧集兼容）。"""
    truth = load_project_truth(doc)
    if not truth:
        return truth
    scenes = truth.get("scenes") or {}
    if isinstance(scenes, dict):
        positions = doc.setdefault("positions", {})
        vd = doc.setdefault("visual_design", {})
        sviews = vd.setdefault("scene_views", {})
        for sname, sinfo in scenes.items():
            if not isinstance(sinfo, dict):
                continue
            if sname not in sviews and (sinfo.get("visible_facing") or sinfo.get("blind_side")):
                sviews[sname] = {
                    "visible_facing": sinfo.get("visible_facing", ""),
                    "blind_side": sinfo.get("blind_side", ""),
                }
            for slot_id, slot in (sinfo.get("slots") or {}).items():
                if slot_id not in positions and isinstance(slot, dict):
                    x = float(slot.get("x", 0.5))
                    y = float(slot.get("y", 0.6))
                    positions[slot_id] = {
                        "scene": sname,
                        "label": slot.get("label", slot_id),
                        "anchor": slot.get("anchor", ""),
                        "bg": slot.get("bg", ""),
                        "x": x,
                        "y": y,
                        "xy": [x, y],
                    }
    return truth


def resolve_look_card(doc: dict, group: dict, cname: str) -> str:
    """从 project_truth.look_cards 查出精确服装/外貌视觉词（优先匹配 costume_map 造型名，再匹配角色名）。"""
    truth = load_project_truth(doc)
    cards = truth.get("look_cards") or {}
    if not isinstance(cards, dict):
        return ""
    cmap = group.get("costume_map") or {}
    mapped = str(cmap.get(cname) or "").strip()
    if mapped and isinstance(cards.get(mapped), str) and cards[mapped].strip():
        return cards[mapped].strip()
    if isinstance(cards.get(cname), str) and cards[cname].strip():
        return cards[cname].strip()
    return ""


def _pos_x(positions: dict, pos_id: str, flip: bool = False) -> float | None:
    p = positions.get(str(pos_id or "")) or {}
    if not isinstance(p, dict):
        return None
    val = None
    if isinstance(p.get("x"), (int, float)):
        val = float(p["x"])
    elif isinstance(p.get("xy"), (list, tuple)) and len(p["xy"]) >= 2:
        try:
            val = float(p["xy"][0])
        except Exception:
            val = None
    if val is None:
        return None
    return round(1.0 - val, 4) if flip else val


def resolve_char_x_in_shot(doc: dict, group: dict, shot: dict, cname: str) -> float | None:
    """按时间顺序追踪组内 move_to / slot_overrides，计算角色在指定镜头的有效画面 x 坐标（0=最左, 1=最右）。"""
    positions = doc.get("positions") or {}
    flip = str(group.get("camera_side") or "A").strip().upper() == "B"
    cur_pos = ""
    for e in (group.get("present") or []):
        if isinstance(e, dict) and str(e.get("name") or "").strip() == cname:
            cur_pos = str(e.get("pos") or "")
            break
    target_n = int(shot.get("n") or 1)
    for s in (group.get("shots") or []):
        sn = int(s.get("n") or 1)
        if sn > target_n:
            break
        overrides = s.get("slot_overrides") or {}
        if isinstance(overrides, dict) and overrides.get(cname):
            cur_pos = str(overrides[cname])
        mto = s.get("move_to") or {}
        if isinstance(mto, dict) and mto.get(cname):
            cur_pos = str(mto[cname])
    return _pos_x(positions, cur_pos, flip=flip)


def resolve_char_bg_in_shot(doc: dict, group: dict, shot: dict, cname: str) -> str:
    """从槽位真值取角色正后方固定背景地标。"""
    positions = doc.get("positions") or {}
    cur_pos = ""
    for e in (group.get("present") or []):
        if isinstance(e, dict) and str(e.get("name") or "").strip() == cname:
            cur_pos = str(e.get("pos") or "")
            break
    target_n = int(shot.get("n") or 1)
    for s in (group.get("shots") or []):
        sn = int(s.get("n") or 1)
        if sn > target_n:
            break
        for k in ("slot_overrides", "move_to"):
            d = s.get(k) or {}
            if isinstance(d, dict) and d.get(cname):
                cur_pos = str(d[cname])
    p = positions.get(cur_pos) or {}
    return str(p.get("bg") or p.get("anchor") or "").strip()


def derive_shot_geometry_clause(doc: dict, group: dict, shot: dict) -> str:
    """数学几何自动推导句（仅在镜头声明了 look_at 或 auto_geometry=True 时激活，100% 兼容旧集零差异）：
    - 单人镜：自动生成「画框内仅有<人>一人，居画左/画右三分线，另一侧留出干净虚化负空间，目视画右/画左」；
    - 多人镜：按画面 x 从左到右自动排序，3人及以上自动加 9:16 纵深错落提示。"""
    look_at = str(shot.get("look_at") or "").strip()
    auto_geo = bool(shot.get("auto_geometry"))
    if not (look_at or auto_geo):
        return ""

    positions = doc.get("positions") or {}
    flip = str(group.get("camera_side") or "A").strip().upper() == "B"
    onscreen = [str(x).strip() for x in (shot.get("onscreen") or []) if str(x).strip()]
    if not onscreen:
        return ""

    # 1) 单人镜：根据 look_at 目标坐标自动推导三分线、干净负空间侧与视线方向
    if len(onscreen) == 1:
        self_name = onscreen[0]
        sx = resolve_char_x_in_shot(doc, group, shot, self_name)
        tx = None
        if look_at:
            if look_at in positions:
                tx = _pos_x(positions, look_at, flip=flip)
            else:
                tx = resolve_char_x_in_shot(doc, group, shot, look_at)
        bg = resolve_char_bg_in_shot(doc, group, shot, self_name)
        bg_phrase = f"{bg}浅景深虚化" if bg else "实景墙面浅景深虚化"
        if sx is not None and tx is not None and abs(tx - sx) > 0.02:
            if tx > sx:
                return f"画框内仅有{self_name}一人，居画左三分线，画右留出干净{bg_phrase}负空间，目视画右"
            return f"画框内仅有{self_name}一人，居画右三分线，画左留出干净{bg_phrase}负空间，目视画左"
        side_lbl = "画左" if (sx is not None and sx < 0.5) else "画右"
        neg_lbl = "画右" if side_lbl == "画左" else "画左"
        return f"画框内仅有{self_name}一人，居{side_lbl}三分线，{neg_lbl}留出干净{bg_phrase}负空间"

    # 2) 多人同框镜：按数学 x 从左到右绝对排序，彻底消灭手写左右反转
    coords = []
    for c in onscreen:
        cx = resolve_char_x_in_shot(doc, group, shot, c)
        coords.append((cx if cx is not None else 0.5, c))
    coords.sort(key=lambda t: t[0])
    if len(coords) == 2:
        return f"画左{coords[0][1]}、画右{coords[1][1]}"
    # >=3 人采用 9:16 竖屏纵深三角错落占位，绝不把随从塞进中间
    parts = [f"画左{coords[0][1]}"]
    for _, mid_name in coords[1:-1]:
        parts.append(f"画中偏右{mid_name}")
    parts.append(f"最右偏后{coords[-1][1]}")
    return "、".join(parts) + "（9:16纵深三角错落站位）"


def detect_cross_over_turns(doc: dict, group: dict, shot: dict) -> list[tuple[str, str]]:
    """检测本镜 move_to 是否让某角色跨越了同场其他角色的 x 坐标，返回 [(需转身角色名, 新朝向)]。"""
    mto = shot.get("move_to") or {}
    if not isinstance(mto, dict) or not mto:
        return []
    positions = doc.get("positions") or {}
    flip = str(group.get("camera_side") or "A").strip().upper() == "B"
    shot_n = int(shot.get("n") or 1)

    # 计算上一镜坐标
    prev_shots = [s for s in (group.get("shots") or []) if int(s.get("n") or 1) < shot_n]
    prev_fake = prev_shots[-1] if prev_shots else {"n": 0}
    present_names = [str(e.get("name") or "").strip() for e in (group.get("present") or []) if isinstance(e, dict) and e.get("name")]

    turns: list[tuple[str, str]] = []
    for mover, new_slot in mto.items():
        old_x = resolve_char_x_in_shot(doc, group, prev_fake, mover)
        new_x = _pos_x(positions, str(new_slot), flip=flip)
        if old_x is None or new_x is None or abs(new_x - old_x) < 0.08:
            continue
        for other in present_names:
            if other == mover:
                continue
            ox = resolve_char_x_in_shot(doc, group, prev_fake, other)
            if ox is None:
                continue
            # 跨越了 other 或由近侧跳至另一端
            if (old_x - ox) * (new_x - ox) < 0 or abs(new_x - old_x) >= 0.35:
                new_dir = "画右" if new_x > ox else "画左"
                turns.append((other, new_dir))
    return turns


def build_blocking_keyframe_prompt(doc: dict, group: dict) -> str:
    """为高危组生成可复制到即梦 Seedream 或交给内置 image-generator 的 16:9 实景定妆站位图生图提示词。"""
    if str(group.get("blocking_keyframe_prompt") or "").strip():
        return str(group["blocking_keyframe_prompt"]).strip()
    scene = str(group.get("scene") or "").strip()
    present = group.get("present") or []
    if not scene or len(present) < 2:
        return ""
    positions = doc.get("positions") or {}
    flip = str(group.get("camera_side") or "A").strip().upper() == "B"
    ordered: list[tuple[float, dict]] = []
    for e in present:
        if not isinstance(e, dict) or not e.get("name"):
            continue
        px = _pos_x(positions, str(e.get("pos") or ""), flip=flip)
        ordered.append((px if px is not None else 0.5, e))
    ordered.sort(key=lambda t: t[0])

    descs = []
    for idx, (px, e) in enumerate(ordered):
        cname = str(e["name"])
        look = resolve_look_card(doc, group, cname)
        pos_info = positions.get(str(e.get("pos") or "")) or {}
        anchor = str(e.get("anchor") or pos_info.get("anchor") or "").strip()
        facing = str(e.get("facing") or "").strip()
        side = "画面左侧" if px < 0.45 else ("画面中右" if px < 0.78 else "画面右侧")
        look_s = f"，身穿{look}" if look else ""
        descs.append(f"{side}为{cname}（立于{anchor}{look_s}，{facing}）")

    light = str(group.get("lighting_base") or (doc.get("visual_design") or {}).get("scene_lights") or "延续原场景自然窗光方向").strip()
    return (
        f"16:9横屏电影级写实剧照（多人实景定妆站位基准图）。100%保留@{scene}原有家具布局、门窗位置与光线方向，严禁镜像翻转。"
        f"从左到右站位严格为：{'；'.join(descs)}。{light}人物脚下具真实自然地面接触阴影，无多余路人、无文字、无水印边框。"
    )
