# -*- coding: utf-8 -*-
"""门禁校验器：执行全部 37 条 M 层硬门与美学软提示，未知 check 名一律 fail-closed 报错。"""
from __future__ import annotations

import re

import core_renderer
import core_truth
import core_voice


class Findings:
    def __init__(self) -> None:
        self.hard: list[dict] = []
        self.soft: list[dict] = []

    def add_hard(self, code: str, message: str, rule_id: str = "", where: str = "") -> None:
        self.hard.append({"code": code, "rule": rule_id, "where": where, "message": message})

    def add_soft(self, code: str, message: str, rule_id: str = "", where: str = "") -> None:
        self.soft.append({"code": code, "rule": rule_id, "where": where, "message": message})


PLACEHOLDER_RE = re.compile(r"^\s*(?:同上|同前|同上所述|如前所述|见上文|保持不变|维持不变|原样|照旧)[。；，,．.\s]*$")
OS_MARK_RE = re.compile(r"(?<![A-Za-z])OS(?![A-Za-z])|内心OS|心声|内心独白")
MOUTH_CLOSED_RE = re.compile(r"闭合|紧闭|闭嘴|抿紧|嘴部静止|口型不动|唇形不动|双唇合拢")
MOUTH_NEG_RE = re.compile(r"(?:不|无|未|禁止|不要)[^，。；]{0,6}(?:做)?(?:口型|嘴部动作)|不对口型")
MOUTH_OPEN_RE = re.compile(r"张开|微张|半张|开合|念词|低声说|喃喃|耳语|开口说|口型同步")

SCREEN_BAD_POPUP_RE = re.compile(r"悬浮弹窗|全屏弹窗|悬浮UI|画面弹出字幕|屏幕显示[:：]|屏幕特写可读|清晰显示短信")
SCREEN_MENTION_RE = re.compile(r"手机|屏幕|锁屏|通讯录|消息界面")
SCREEN_SAFE_RE = re.compile(
    r"背对镜头|屏幕朝下|不入画|不可见|不显示|按灭|扣在|微光映在|光压在|低头看手机|看了一眼手机|握着手机|攥着手机"
)

WEAR_COLOR_RE = re.compile(
    r"(?:酒红|藏青|香槟|卡其|红|蓝|绿|黄|紫|灰|棕|黑|白|粉|橙|青|金|银|米|驼)(?:色)?"
    r"[^，。；\s]{0,5}?(?:西装|外套|衬衫|裙|裤|大衣|领带|夹克|马甲|睡衣|毛衣|风衣|制服|长裙|短裙|礼裙|鞋)"
)
WEAR_QUALIFY_RE = re.compile(r"沿用|参照|依据|人物图|设定图|定妆|按图|原图|同款|既有")
LIGHT_CTX_RE = re.compile(r"色温|灯光|光源|窗光|主光|日光|壁灯|吊灯|暖光|冷光")

INTERNAL_LEAK_RE = re.compile(
    r"(?<![A-Za-z0-9@])(?:[A-Z]{1,2}\d{1,2}[A-Z]?)(?![A-Za-z0-9秒])"
    r"|\(\s*0\.\d+\s*,\s*0\.\d+\s*\)"
    r"|[A-Za-z]:\\[^\s]+"
    r"|素材/[^\s）)]+"
)
ALLOWED_SHORT_CODES = {"3D", "2D", "B1", "B2", "F1"}
GROUP_SHOT_META_RE = re.compile(r"第\s*\d+\s*[组镜]|前\s*\d+\s*镜|后\s*\d+\s*镜|全集末|全剧末")
API_PARAM_LEAK_RE = re.compile(r"(?<![A-Za-z0-9])(?:9:16|16:9|24fps|30fps|60fps|4K|1080[pP]|720[pP])(?![A-Za-z0-9])")

DIALOGUE_LINE_RE = re.compile(r"(?:说|画外音)[:：]\{([^\}]+)\}")


def fmt_num(x) -> str:
    if isinstance(x, float):
        return ("%.2f" % x).rstrip("0").rstrip(".")
    return str(x)


def unit_label(unit) -> str:
    if not unit:
        return "DOC"
    if unit.get("shot") is not None:
        return f"G{unit['group'].get('n')}S{unit['shot'].get('n')}"
    if unit.get("group") is not None:
        return f"G{unit['group'].get('n')}"
    return "DOC"


def total_seconds(doc: dict) -> float:
    return sum(float(g.get("seconds", 0)) for g in (doc.get("groups") or []))


def _walk(doc, path: str):
    cur = [("", doc)]
    for part in path.split("."):
        nxt = []
        for lbl, node in cur:
            if part == "*":
                if isinstance(node, list):
                    for i, item in enumerate(node):
                        nxt.append((f"{lbl}[{i}]", item))
                elif isinstance(node, dict):
                    for k, item in node.items():
                        nxt.append((f"{lbl}.{k}", item))
                else:
                    nxt.append((f"{lbl}.*", None))
            else:
                if isinstance(node, dict) and part in node:
                    nxt.append((f"{lbl}.{part}" if lbl else part, node[part]))
                else:
                    nxt.append((f"{lbl}.{part}" if lbl else part, None))
        cur = nxt
    return cur


# ---------------- 37 M-Layer Checkers ----------------

def check_min_count(rule, params, doc, unit, find: Findings):
    if params["path"] == "groups":
        groups = doc.get("groups")
        if not isinstance(groups, list) or len(groups) < params["min"]:
            find.add_hard("doc_empty", "分镜文档至少须包含 1 个组", rule["id"], "DOC")
        return
    group = unit["group"]
    shots = group.get("shots")
    if not isinstance(shots, list) or len(shots) < params["min"]:
        find.add_hard("group_too_few_shots", f"{unit_label(unit)} 镜头数不足 {params['min']} 个", rule["id"], unit_label(unit))


def check_range(rule, params, doc, unit, find: Findings):
    val = total_seconds(doc) if params["field"] == "total_seconds" else doc.get(params["field"], 0)
    lo, hi = float(params["min"]), float(params["max"])
    if val < lo or val > hi:
        floor = (doc.get("cost") or {}).get("physical_floor_seconds")
        hint = f"（剧本物理时长下界约 {floor} 秒）" if floor else ""
        msg = f"总时长 {fmt_num(val)} 秒不在常规建议区间 {fmt_num(lo)}–{fmt_num(hi)} 秒内{hint}"
        if params.get("severity") == "soft":
            find.add_soft("total_out_of_range", msg, rule["id"], "DOC")
        else:
            find.add_hard("total_out_of_range", msg, rule["id"], "DOC")


def check_max_value(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    val = float((unit.get("group") or {}).get("seconds", 0))
    if val > float(params["max"]) + 1e-9:
        find.add_hard("group_too_long", f"{where} 组时长 {fmt_num(val)} 秒超过 Seedance 单次上限 {fmt_num(params['max'])} 秒", rule["id"], where)


def check_goal_range(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    goal = str(unit["group"].get("goal") or "").strip()
    if not goal:
        find.add_hard("goal_missing", f"{where} 缺少【生成目标】（goal）", rule["id"], where)
        return
    clean_len = len(re.sub(r"[\s，。、；：,.;:！？!?（）()\[\]【】\"'“”‘’]", "", goal))
    if clean_len < int(params["min"]) or clean_len > int(params["max"]):
        find.add_hard("goal_length_invalid", f"{where}【生成目标】有效字数 {clean_len}，须在 {params['min']}–{params['max']} 字之间", rule["id"], where)


def check_axis_lock(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    group = unit["group"]
    if group.get("is_flashback"):
        return
    cam = str(group.get("camera_lock") or "").strip()
    if len(cam) < 6:
        find.add_hard("axis_lock_missing", f"{where} 未声明场景固定空间格局与同侧轴线（camera_lock）", rule["id"], where)
        return
    if any(bad in cam for bad in ("自由越轴", "正反打跨轴", "两侧对切换边")):
        find.add_hard("axis_crossed", f"{where} camera_lock 含有越轴换边表述，违反组内轴线锁", rule["id"], where)
    # v3.2+：声明了 camera_side 后，画面左右由机位侧确定性推导，camera_lock 里不得再手写具体画面左右
    if str(group.get("camera_side") or "").strip() and ("画面左" in cam or "画面右" in cam):
        find.add_hard(
            "axis_lock_prose_conflicts",
            f"{where} 已声明 camera_side（机位侧），camera_lock 中不得再手写「画面左/画面右」具体方位，"
            f"否则与自动推导结果可能相反；请只写机位位置、高度与拍摄侧（如「固定在客厅入口内侧齐胸高度，全组取 A 侧」）",
            rule["id"], where,
        )


def check_scene_groups(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    group = unit["group"]
    if group.get("is_flashback"):
        return
    scene = str(group.get("scene") or "").strip()
    if not scene:
        find.add_hard("scene_missing", f"{where} 非回忆组必须声明所属实景 scene", rule["id"], where)
        return
    scenes = ((doc.get("assets") or {}).get("场景") or {})
    if scenes and scene not in scenes:
        find.add_hard("scene_unregistered", f"{where} 引用了未在 assets.场景 登记的场景「{scene}」", rule["id"], where)


def check_group_count_soft(rule, params, doc, unit, find: Findings):
    cnt = len(doc.get("groups") or [])
    lo, hi = int(params["min"]), int(params["max"])
    if cnt < lo or cnt > hi:
        find.add_soft("group_count_notice", f"当前共 {cnt} 组（常规建议 {lo}–{hi} 组）", rule["id"], "DOC")


def check_non_empty(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    act = str(unit["shot"].get("action") or "").strip()
    min_c = int(params.get("min_chars", 8))
    if len(act) < min_c:
        find.add_hard("shot_text_empty", f"{where} 镜头可见动作描述不足 {min_c} 个字符", rule["id"], where)


def check_shot_duration_range(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    sec = unit["shot"].get("seconds")
    if not isinstance(sec, (int, float)) or isinstance(sec, bool):
        find.add_hard("field_missing", f"{where} 缺少镜头时长 seconds", rule["id"], where)
        return
    if float(sec) < float(params["min"]) - 1e-9:
        find.add_hard("shot_too_short", f"{where} 镜长 {fmt_num(sec)} 秒低于下限 {params['min']} 秒", rule["id"], where)
    if float(sec) > float(params["max"]) + 1e-9:
        find.add_hard("shot_too_long", f"{where} 镜长 {fmt_num(sec)} 秒超过上限 {params['max']} 秒", rule["id"], where)


def check_shot_timeline(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    tol = float(params.get("tolerance", 0.01))
    shots = unit["group"].get("shots") or []
    if not shots:
        return
    if abs(float(shots[0].get("start", -99)) - 0.0) > tol:
        find.add_hard("shot_timeline_broken", f"{where} 首镜必须从 0 秒起算", rule["id"], where)
    for s in shots:
        if abs(float(s.get("seconds", 0)) - (float(s.get("end", 0)) - float(s.get("start", 0)))) > tol:
            find.add_hard("shot_seconds_mismatch", f"{where}S{s.get('n')} seconds 与 end-start 不一致", rule["id"], f"{where}S{s.get('n')}")
    for prev, nxt in zip(shots, shots[1:]):
        if abs(float(nxt.get("start", 0)) - float(prev.get("end", 0))) > tol:
            find.add_hard("shot_timeline_broken", f"{where} 镜{prev.get('n')} 与镜{nxt.get('n')} 时间轴断档或重叠", rule["id"], where)


def check_shot_camera_fields(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    shot = unit["shot"]
    if not str(shot.get("scale") or "").strip() or not str(shot.get("angle") or "").strip():
        find.add_hard("camera_fields_missing", f"{where} 必须同时写明景别（scale）与机位角度（angle）", rule["id"], where)


def check_forbidden_word(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    words = params.get("words") or []
    shot = unit["shot"]
    blob = "；".join(str(shot.get(k) or "") for k in ("action", "composition", "lighting", "camera_move"))
    if params.get("exact_clause"):
        for clause in re.split(r"[。；\n]", blob):
            piece = clause.strip().rstrip("，,、 ")
            if piece and piece in words:
                find.add_hard("station_placeholder", f"{where} 出现占位敷衍词「{piece}」", rule["id"], where)
        if PLACEHOLDER_RE.match(str(shot.get("action") or "")):
            find.add_hard("station_placeholder", f"{where} 动作栏仅填占位词", rule["id"], where)


def check_integer_seconds(rule, params, doc, unit, find: Findings):
    def is_non_int(v) -> bool:
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return False
        return abs(float(v) - round(float(v))) > 1e-9

    for g in doc.get("groups") or []:
        gl = f"G{g.get('n')}"
        if is_non_int(g.get("seconds")):
            find.add_hard("non_integer_seconds", f"{gl} 组时长 {g.get('seconds')} 不是整数秒", rule["id"], gl)
        for s in g.get("shots") or []:
            sl = f"{gl}S{s.get('n')}"
            for k in ("start", "end", "seconds"):
                if is_non_int(s.get(k)):
                    find.add_hard("non_integer_seconds", f"{sl} {k}={s.get(k)} 不是整数秒", rule["id"], sl)


def check_state_continuity(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    g = unit["group"]
    for k in ("start_state", "end_state"):
        v = str(g.get(k) or "").strip()
        if not v or PLACEHOLDER_RE.match(v):
            find.add_hard("snapshot_missing", f"{where} {k} 缺失或使用了同上占位", rule["id"], where)


def check_voice_limit(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    shot = unit["shot"]
    quotes = shot.get("quotes") or []
    vsec = shot.get("voice_seconds")
    if quotes and not isinstance(vsec, (int, float)):
        find.add_hard("voice_unmeasured", f"{where} 含台词但缺少语音时长测算", rule["id"], where)
        return
    if isinstance(vsec, (int, float)):
        cap = float(params["max"])
        shot_sec = float(shot.get("seconds", 0))
        # 实测 Seedance 2.5 对 9 词英文短句（按 2.2 词/秒估算 4.09s）实际朗读仅约 2.5s；
        # 允许 4 秒满格单镜容纳 ≤ 4.2s 的完整短句，避免硬拆半句诱发疑问上扬语调。
        allowed_in_shot = cap if abs(shot_sec - 4.0) < 1e-9 else shot_sec
        if float(vsec) > cap + 1e-9:
            find.add_hard("voice_overflow", f"{where} 台词语音 {fmt_num(vsec)} 秒超过单镜上限 {fmt_num(cap)} 秒（请在自然气口拆为前后两镜接力，前半句标注陈述平抑语调）", rule["id"], where)
        elif float(vsec) > allowed_in_shot + 1e-9:
            find.add_hard("voice_overflow", f"{where} 台词语音 {fmt_num(vsec)} 秒超过当前镜长 {fmt_num(shot_sec)} 秒", rule["id"], where)


def check_quote_anchor(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    valid_ids = {str(i.get("id")) for i in (doc.get("source_items") or []) if isinstance(i, dict)}
    for q in unit["shot"].get("quotes") or []:
        sid = str(q.get("source_id") or "").strip()
        if not sid:
            find.add_hard("quote_unbound", f"{where} 台词「{q.get('text')}」缺少 source_id 锚点", rule["id"], where)
        elif sid not in valid_ids:
            find.add_hard("quote_bad_ref", f"{where} 台词引用了不存在的 source_id={sid}", rule["id"], where)


def check_dialogue_ratio(rule, params, doc, unit, find: Findings):
    tot = total_seconds(doc)
    if tot <= 0:
        return
    vtot = sum(float(s.get("voice_seconds") or 0) for g in (doc.get("groups") or []) for s in (g.get("shots") or []))
    ratio = vtot / tot
    if ratio < float(params["min"]) - 1e-9:
        find.add_soft("pacing_dialogue_thin", f"台词语音占比 {ratio*100:.0f}% 低于常规参考值 {float(params['min'])*100:.0f}%（请确认无注水空镜）", rule["id"], "DOC")


def check_dialogue_padding(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    shot = unit["shot"]
    vsec = shot.get("voice_seconds")
    if isinstance(vsec, (int, float)) and float(shot.get("seconds", 0)) > float(vsec) + float(params.get("max_pad", 2.0)) + 1e-9:
        find.add_soft("pacing_padded_shot", f"{where} 镜长 {shot.get('seconds')}s 较台词 {fmt_num(vsec)}s 留白超 {params.get('max_pad')}s", rule["id"], where)


def check_forbidden_shot_scale(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    words = params.get("words") or []
    if not words:
        return
    shot = unit["shot"]
    blob = f"{shot.get('scale', '')} {shot.get('action', '')} {shot.get('composition', '')}"
    for w in words:
        if w and w in blob:
            find.add_hard("forbidden_shot_scale", f"{where} 使用了当前画幅禁用的景别「{w}」", rule["id"], where)


def check_os_mouth(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    shot = unit["shot"]
    has_os = any(q.get("voice_type") == "OS" for q in (shot.get("quotes") or [])) or bool(OS_MARK_RE.search(str(shot.get("action") or "")))
    if not has_os:
        return
    act = str(shot.get("action") or "")
    pos_text = MOUTH_NEG_RE.sub("", act)
    if MOUTH_OPEN_RE.search(pos_text):
        find.add_hard("os_mouth_unlocked", f"{where} 含内心 OS，但动作出现了开口/微张等反向描述", rule["id"], where)
        return
    if not MOUTH_CLOSED_RE.search(pos_text):
        find.add_hard("os_mouth_unlocked", f"{where} 含内心 OS，动作栏必须正向写明「双唇闭合/口型静止」（仅写不做口型无效）", rule["id"], where)


def check_costume(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    char_assets = ((doc.get("assets") or {}).get("人物") or {})
    act = str(unit["shot"].get("action") or "")
    for m in WEAR_COLOR_RE.finditer(act):
        win = act[max(0, m.start() - 25):m.end() + 25]
        if LIGHT_CTX_RE.search(win) or WEAR_QUALIFY_RE.search(win):
            continue
        for cname, cpath in char_assets.items():
            if cname in win and not str(cpath or "").strip():
                find.add_hard("costume_invented", f"{where} 给未绑定人物图的「{cname}」私自编造了服装颜色/款式", rule["id"], where)
        if any(bad in win for bad in ("换上", "变成", "改穿")):
            find.add_hard("costume_mutated", f"{where} 私自改动了人物既定服装造型", rule["id"], where)


def check_screen_action_only(rule, params, doc, unit, find: Findings):
    where = unit_label(unit)
    act = str(unit["shot"].get("action") or "")
    if SCREEN_BAD_POPUP_RE.search(act):
        find.add_hard("screen_popup_forbidden", f"{where} 严禁写屏幕可读文字或悬浮弹窗（后期自行加弹幕）", rule["id"], where)
        return
    if SCREEN_MENTION_RE.search(act) and not SCREEN_SAFE_RE.search(act):
        find.add_hard("screen_not_hidden", f"{where} 提及手机/屏幕时须写明「低头看手机/按灭屏幕/屏幕背对镜头或不入画」", rule["id"], where)


def check_route_refs(rule, params, doc, unit, find: Findings):
    positions = doc.get("positions") or {}
    for i, route in enumerate(doc.get("routes") or [], 1):
        for w in route.get("waypoints") or []:
            if isinstance(w, str) and w not in positions:
                find.add_hard("route_bad_ref", f"路线 #{i} 引用了未登记的点位编号「{w}」", rule["id"], "routes")


def check_dialogue_full_coverage(rule, params, doc, unit, find: Findings):
    """N-01：原文台词 100% 覆盖，且禁止把同一句完整台词重复塞入多个镜头凑时长。"""
    source_items = doc.get("source_items") or []
    smap = {str(i["id"]): i for i in source_items if isinstance(i, dict) and i.get("id")}
    usages: dict[str, list[dict]] = {sid: [] for sid in smap}

    for g in doc.get("groups") or []:
        for s in g.get("shots") or []:
            where = f"G{g.get('n')}S{s.get('n')}"
            for q in s.get("quotes") or []:
                sid = str(q.get("source_id") or "").strip()
                if sid in usages:
                    usages[sid].append({"where": where, "text": str(q.get("text") or "").strip(), "part": q.get("part")})

    missing = [sid for sid, u in usages.items() if not u]
    if missing:
        preview = "、".join(f"{sid}({smap[sid].get('text','')[:24]})" for sid in missing[:8])
        find.add_hard("dialogue_missing", f"漏掉了 {len(missing)} 句原文台词：{preview}", rule["id"], "DOC")

    for sid, ulist in usages.items():
        if len(ulist) <= 1:
            continue
        orig = str(smap[sid].get("text") or "").strip()
        # 允许超长句拆为不重复的前后半句（part="1/2","2/2"），严禁两镜重复念同一句！
        texts = [u["text"] for u in ulist]
        if len(set(texts)) < len(texts) or any(t == orig for t in texts):
            locs = "、".join(u["where"] for u in ulist)
            find.add_hard("dialogue_duplicated", f"台词 {sid} 在 {locs} 被重复念诵（严禁同句复制塞两镜）", rule["id"], locs)


def check_action_full_coverage(rule, params, doc, unit, find: Findings):
    """N-02：原文 △/▷ 动作 100% 落到具体镜头。"""
    actions = doc.get("source_actions") or []
    if not actions:
        return
    amap = {str(a["id"]): a for a in actions if isinstance(a, dict) and a.get("id")}
    covered = set()
    for g in doc.get("groups") or []:
        for s in g.get("shots") or []:
            for aid in s.get("action_refs") or []:
                covered.add(str(aid).strip())
    missing = [aid for aid in amap if aid not in covered]
    if missing:
        preview = "、".join(f"{aid}({amap[aid].get('text','')[:18]})" for aid in missing[:8])
        find.add_hard("action_missing", f"漏掉了 {len(missing)} 条原文 △/▷ 关键动作：{preview}", rule["id"], "DOC")


def check_presence_timeline(rule, params, doc, unit, find: Findings):
    """N-03：人物在场时间线硬门——入场前或离场后严禁出现在单镜在场或动作描述中。"""
    vo_roles = set(doc.get("vo_characters") or [])
    for g in doc.get("groups") or []:
        gl = f"G{g.get('n')}"
        present_entries = [e for e in (g.get("present") or []) if isinstance(e, dict) and e.get("name")]
        present_names = {str(e["name"]) for e in present_entries}
        enter_at = {str(e["name"]): int(e["enter_shot"]) for e in present_entries if e.get("enter_shot")}
        exit_at = {str(e["name"]): int(e["exit_shot"]) for e in present_entries if e.get("exit_shot")}

        # 检查不在本组 present 名单中的已登记人物是否偷偷混入画面描述
        all_known_chars = set(((doc.get("assets") or {}).get("人物") or {}).keys())
        base_known = {c.split("-")[0].split("·")[0] for c in all_known_chars}

        for s in g.get("shots") or []:
            sn = int(s.get("n", 1))
            where = f"{gl}S{sn}"
            onscreen = [str(x) for x in (s.get("onscreen") or [])]
            act = str(s.get("action") or "")

            for cname in onscreen:
                if cname in vo_roles:
                    find.add_hard("vo_character_onscreen", f"{where} 将画外音角色「{cname}」列入了入画名单", rule["id"], where)
                if present_names and cname not in present_names:
                    find.add_hard("character_not_in_group", f"{where} 出现了未在本组在场表登记的人物「{cname}」", rule["id"], where)
                if cname in enter_at and sn < enter_at[cname]:
                    find.add_hard("character_before_entry", f"{where}「{cname}」要到第 {enter_at[cname]} 镜才入场，不得提前入画", rule["id"], where)
                if cname in exit_at and sn > exit_at[cname]:
                    find.add_hard("character_after_exit", f"{where}「{cname}」已于第 {exit_at[cname]} 镜离场，不得继续在画", rule["id"], where)

            for cname, eshot in enter_at.items():
                if sn < eshot and cname in act:
                    find.add_hard("character_before_entry", f"{where} 画面动作提前出现了第 {eshot} 镜才入场的「{cname}」", rule["id"], where)
            for cname, xshot in exit_at.items():
                if sn > xshot and cname in act:
                    find.add_hard("character_after_exit", f"{where} 画面动作出现了第 {xshot} 镜已离场的「{cname}」", rule["id"], where)
            if present_names and not g.get("is_flashback"):
                for kname in base_known:
                    if kname and kname not in present_names and kname not in vo_roles and kname in act:
                        find.add_hard("absent_character_mentioned", f"{where} 动作提及了本组不在场的角色「{kname}」", rule["id"], where)


def check_asset_appearance_order(rule, params, doc, unit, find: Findings):
    """N-04：默认 name 模式采用 @角色名/@场景名/@角色名音色（支持任意顺序上传，仅检查必绑素材不遗漏）；index 模式则核验 @图片1..N / @音频1..M 按首次出场/发声序编号。"""
    where = unit_label(unit)
    g = unit["group"]
    vo_roles = set(doc.get("vo_characters") or [])
    ruleset = doc.get("_ruleset_cache") or {}
    eff = core_renderer.effective_params(ruleset, doc)
    ref_mode = eff.get("素材引用模式", "name")

    expected_chars = []
    expected_voices = []
    for s in g.get("shots") or []:
        for c in s.get("onscreen") or []:
            cs = str(c).strip()
            if cs and cs not in vo_roles and cs not in expected_chars:
                expected_chars.append(cs)
        for q in s.get("quotes") or []:
            spk = str(q.get("speaker") or "").strip()
            if spk and spk not in expected_voices:
                expected_voices.append(spk)

    char_imgs = [r["name"] for r in (g.get("image_refs") or []) if r.get("kind") == "character"]
    aud_spks = [a["speaker"] for a in (g.get("audio_refs") or [])]

    if ref_mode == "name":
        missing_aud = [spk for spk in expected_voices if spk not in aud_spks]
        if missing_aud:
            find.add_hard(
                "audio_ref_missing",
                f"{where} 存在未登记参考音色的说话人：{missing_aud}",
                rule["id"], where,
            )
        return

    # index 模式：比对确实绑定了图片的角色之间的相对先后顺序
    filtered_expected = [c for c in expected_chars if c in char_imgs]
    actual_prefix = [c for c in char_imgs if c in filtered_expected]
    if actual_prefix != filtered_expected:
        find.add_hard(
            "image_order_mismatch",
            f"{where} 角色参考图顺序 {actual_prefix} 与本组首次出场顺序 {filtered_expected} 不一致（会导致角色串位）",
            rule["id"], where,
        )

    if aud_spks != expected_voices:
        find.add_hard(
            "audio_order_mismatch",
            f"{where} 参考音频顺序 {aud_spks} 与本组首次发声顺序 {expected_voices} 不一致",
            rule["id"], where,
        )


def check_direct_prompt_clean(rule, params, doc, unit, find: Findings):
    """N-05：直接渲染并扫描直投提示词文本，确保零内部编号、零跨组镜号元信息、零页面参数、零坐标、零路径、零黑场标记污染。"""
    tpl = doc.get("_direct_tpl_cache")
    ruleset = doc.get("_ruleset_cache") or {}
    if not tpl:
        return
    post_markers = params.get("post_markers") or []
    pos_codes = set((doc.get("positions") or {}).keys())

    for g in doc.get("groups") or []:
        where = f"G{g.get('n')}"
        rendered = core_renderer.render_direct_group(doc, g, ruleset, tpl)
        for m in INTERNAL_LEAK_RE.finditer(rendered):
            tok = m.group(0)
            if tok in ALLOWED_SHORT_CODES:
                continue
            if tok in pos_codes or "\\" in tok or "素材/" in tok or tok.startswith("(") or re.match(r"^[A-Z]{1,2}\d", tok):
                find.add_hard("direct_prompt_polluted", f"{where} 直投提示词残留内部符号或路径「{tok}」", rule["id"], where)
                break
        m_meta = GROUP_SHOT_META_RE.search(rendered)
        if m_meta:
            find.add_hard(
                "group_meta_leaked",
                f"{where} 直投提示词泄露了跨组/镜号元信息「{m_meta.group(0)}」（单组提示词须自包含，局部换装请用 group.appearance_overrides）",
                rule["id"], where,
            )
        m_param = API_PARAM_LEAK_RE.search(rendered)
        if m_param:
            find.add_hard(
                "api_param_leaked",
                f"{where} 直投提示词混入了页面生成参数「{m_param.group(0)}」（画幅/帧率/清晰度须在网页控件设置，不写进正文）",
                rule["id"], where,
            )
        for pm in post_markers:
            if pm and pm in rendered:
                find.add_hard("post_marker_leaked", f"{where} 直投提示词混入了后期剪辑标记「{pm}」", rule["id"], where)


def check_dialogue_format_clean(rule, params, doc, unit, find: Findings):
    """N-06：台词纯净单一语言、禁混译文、禁在动作描述中夹带引号或花括号复述台词。"""
    where = unit_label(unit)
    shot = unit["shot"]
    ruleset = doc.get("_ruleset_cache") or {}
    eff = core_renderer.effective_params(ruleset, doc)
    target_lang = eff.get("台词语言", "en")

    act = str(shot.get("action") or "")
    # 动作描述中禁止夹带引号或花括号台词（台词必须放在 quotes 数组由模板统一用 {} 格式化，防复述诱发字幕）
    if re.search(r"“[^”]{2,}”|「[^」]{2,}」|\"[^\"]{2,}\"|\{[^\}]{2,}\}", act):
        find.add_hard("quote_in_action_prose", f"{where} 动作描述中直接夹带了台词文本（台词须放入 quotes 字段，禁止在动作里复述台词防冒字幕）", rule["id"], where)

    for q in shot.get("quotes") or []:
        txt = str(q.get("text") or "").strip()
        if not txt:
            find.add_hard("quote_empty", f"{where} 存在空台词条目", rule["id"], where)
            continue
        if target_lang == "en" and core_voice.CJK_RE.search(txt):
            find.add_hard("bilingual_mixed_quote", f"{where} 英文台词混入了中文译文「{txt}」（极易诱发串语与双语字幕）", rule["id"], where)
        if target_lang == "zh" and re.search(r"[A-Za-z]{4,}", txt):
            # 允许极短专名缩写如 CEO / VIP / APP / B12，拦截整句英文混入中文台词
            words = core_voice.WORD_RE.findall(txt)
            if len(words) >= 3:
                find.add_hard("bilingual_mixed_quote", f"{where} 中文台词混入了整句英文「{txt}」", rule["id"], where)


def check_asset_limits_and_crowd(rule, params, doc, unit, find: Findings):
    """N-07：图片 ≤30、音频 ≤10；>5 人必须绑单人切图，≥6 人必须绑多人实景定妆合成图。"""
    where = unit_label(unit)
    g = unit["group"]
    imgs = g.get("image_refs") or []
    auds = g.get("audio_refs") or []
    if len(imgs) > int(params["max_images"]):
        find.add_hard("too_many_images", f"{where} 参考图 {len(imgs)} 张超过 Seedance 2.5 上限 {params['max_images']} 张", rule["id"], where)
    if len(auds) > int(params["max_audios"]):
        find.add_hard("too_many_audios", f"{where} 参考音频 {len(auds)} 段超过上限 {params['max_audios']} 段", rule["id"], where)

    onscreen_cnt = len(g.get("present") or [])
    if not g.get("is_flashback"):
        if onscreen_cnt > int(params["single_view_threshold"]):
            single_map = ((doc.get("assets") or {}).get("单人切图") or {})
            char_refs = [r for r in imgs if r.get("kind") == "character"]
            for r in char_refs:
                if r["asset_key"] not in single_map and r["name"] not in single_map and not r.get("is_single_portrait"):
                    find.add_hard(
                        "crowd_needs_single_portrait",
                        f"{where} 同组在场 {onscreen_cnt} 人（>5人），角色「{r['name']}」必须提供或切出干净无字单人图",
                        rule["id"], where,
                    )
        if onscreen_cnt >= int(params["composite_threshold"]):
            if not str(g.get("composite_scene") or "").strip():
                find.add_hard(
                    "crowd_needs_composite_scene",
                    f"{where} 同组在场 {onscreen_cnt} 人（≥6人），必须绑定多人实景定妆合成基准图（composite_scene）",
                    rule["id"], where,
                )


def check_vertical_framing_guard(rule, params, doc, unit, find: Findings):
    """N-08：横图拍 9:16 竖屏禁止硬塞全场大同框，单镜同框人数超 5 人软提示。"""
    where = unit_label(unit)
    ruleset = doc.get("_ruleset_cache") or {}
    eff = core_renderer.effective_params(ruleset, doc)
    if eff.get("画面比例") != "9:16":
        return
    shot = unit["shot"]
    blob = f"{shot.get('composition', '')} {shot.get('action', '')}"
    for bad in (params.get("forbidden") or []):
        if bad and bad in blob:
            find.add_hard("horizontal_wide_in_vertical", f"{where} 9:16 竖屏出现了横跨全场构图词「{bad}」，必须改为局部或纵深过肩取景", rule["id"], where)
    onscreen = shot.get("onscreen") or []
    if len(onscreen) > int(params.get("max_onscreen", 5)):
        find.add_soft("crowded_single_shot", f"{where} 单镜同时入画 {len(onscreen)} 人（竖屏建议单镜 ≤5 人分切局部阵营）", rule["id"], where)


def check_emotion_restraint(rule, params, doc, unit, find: Findings):
    """N-09：禁用诱发瞳孔发光的过猛抽象情绪词。"""
    where = unit_label(unit)
    shot = unit["shot"]
    blob = " ".join([
        str(shot.get("action") or ""),
        " ".join(str(q.get("emotion") or "") for q in (shot.get("quotes") or [])),
    ])
    for bad in (params.get("forbidden") or []):
        if bad and bad in blob:
            find.add_hard("extreme_emotion_eye_glow", f"{where} 含有易诱发眼睛发光的过猛情绪词「{bad}」，请改为可见生理微动作", rule["id"], where)


def check_speech_rate_and_budget_gate(rule, params, doc, unit, find: Findings):
    """N-10：锁死标准语速，禁止 AI 偷偷调快语速；超长剧本未获用户拍板前拒绝编译。"""
    std = params.get("rates") or {"en": 2.2, "zh": 3.2}
    for item in doc.get("source_items") or []:
        lang = item.get("language", "en")
        expected = float(std.get(lang, 2.2))
        if abs(float(item.get("rate", expected)) - expected) > 1e-6:
            find.add_hard("speech_rate_tampered", f"原文台词 {item.get('id')} 语速被篡改为 {item.get('rate')}（标准锁死 {expected}）", rule["id"], "source_items")
    for g in doc.get("groups") or []:
        for s in g.get("shots") or []:
            where = f"G{g.get('n')}S{s.get('n')}"
            for q in s.get("quotes") or []:
                txt = str(q.get("text") or "")
                lang = core_voice.detect_language(txt)
                lang = "en" if lang == "en" else "zh"
                expected = float(std.get(lang, 2.2))
                if abs(float(q.get("rate", expected)) - expected) > 1e-6:
                    find.add_hard("speech_rate_tampered", f"{where} 台词语速被篡改为 {q.get('rate')}（标准锁死 {expected}）", rule["id"], where)

    cost = doc.get("cost") or {}
    meta = doc.get("meta") or {}
    if cost.get("requires_user_decision") and not meta.get("over_budget_approved"):
        find.add_hard(
            "over_budget_unapproved",
            "本集剧本按正常语速已超出常规 120s/7组 容量，必须先询问用户并获准后将 meta.over_budget_approved 设为 true",
            rule["id"], "meta",
        )


def check_flashback_isolation(rule, params, doc, unit, find: Findings):
    """N-11：回忆独立成组、不绑实景图、禁柔光/泛黄/闪白等额外滤镜特效。"""
    where = unit_label(unit)
    g = unit["group"]
    shots = g.get("shots") or []
    shot_fb_flags = [bool(s.get("is_flashback")) or ("回忆" in str(s.get("action") or "") and "想起" not in str(s.get("action") or "")) for s in shots]

    if g.get("is_flashback"):
        if str(g.get("scene") or "").strip():
            find.add_hard("flashback_bound_scene", f"{where} 回忆组不得绑定固定实景 scene（应留空由文字直接生成）", rule["id"], where)
        if any(r.get("kind") in ("scene", "composite_scene") for r in (g.get("image_refs") or [])):
            find.add_hard("flashback_bound_scene", f"{where} 回忆组的参考图清单不得包含场景图", rule["id"], where)
        blob = " ".join(str(s.get("action") or "") + " " + str(s.get("lighting") or "") for s in shots)
        for fx in (params.get("forbidden_fx") or []):
            if fx and fx in blob:
                find.add_hard("flashback_fx_forbidden", f"{where} 回忆组使用了禁用滤镜/转场词「{fx}」", rule["id"], where)
    else:
        if any(shot_fb_flags):
            find.add_hard("flashback_mixed_in_group", f"{where} 将回忆镜头与现实场景混在同一组，必须独立成组", rule["id"], where)


def check_vo_and_single_costume_lock(rule, params, doc, unit, find: Findings):
    """N-12：电话 VO / 广播只传 @音频 严禁传人物图；同角色单组只准绑 1 张造型图。"""
    where = unit_label(unit)
    g = unit["group"]
    vo_roles = set(doc.get("vo_characters") or [])
    for a in g.get("audio_refs") or []:
        if a.get("voice_only"):
            vo_roles.add(str(a["speaker"]))

    seen_base: dict[str, str] = {}
    scene_img_cnt = 0
    for r in g.get("image_refs") or []:
        if r.get("kind") in ("scene", "composite_scene"):
            scene_img_cnt += 1
            if scene_img_cnt > 1:
                find.add_hard(
                    "multi_scene_in_single_group",
                    f"{where} 同一组内绑定了 {scene_img_cnt} 张场景图（极易引发两个房间串景变形）；跨空间通话请用『单主场景 + 另一方电话VO』，或拆为独立新组换场景",
                    rule["id"], where,
                )
            continue
        if r.get("kind") != "character":
            continue
        cname = str(r.get("name") or "")
        base = str(r.get("base_character") or cname)
        if cname in vo_roles or base in vo_roles:
            find.add_hard("vo_has_image_ref", f"{where} 画外音/电话角色「{cname}」严禁上传人物参考图（否则会被画进房间）", rule["id"], where)
        if base in seen_base and seen_base[base] != r.get("path"):
            find.add_hard("duplicate_character_costume", f"{where} 同一角色「{base}」在本组同时绑定了多张造型图（易出双胞胎分身）", rule["id"], where)
        seen_base[base] = str(r.get("path") or "")


def check_group_tail_breathing(rule, params, doc, unit, find: Findings):
    """N-13：组尾剪辑气口——最后一镜若含台词，必须至少留 1.0s 余量，严禁卡在最后一秒断句。"""
    where = unit_label(unit)
    shots = unit["group"].get("shots") or []
    if not shots:
        return
    last = shots[-1]
    vsec = last.get("voice_seconds")
    if isinstance(vsec, (int, float)) and float(vsec) > 0:
        remain = float(last.get("seconds", 0)) - float(vsec)
        if remain < float(params.get("min_tail", 1.0)) - 1e-9:
            find.add_hard(
                "group_tail_clipped",
                f"{where} 末镜（S{last.get('n')}）镜长 {last.get('seconds')}s 但台词占 {fmt_num(vsec)}s，末尾不足 {params.get('min_tail')}s 收尾气口（请加 1s 或补 1–2 秒反应收尾镜）",
                rule["id"], f"{where}S{last.get('n')}",
            )


def check_clarity_and_vitality_guard(rule, params, doc, unit, find: Findings):
    """N-14：防画面昏暗发闷与防演员木头人冻结。"""
    where = unit_label(unit)
    shot = unit["shot"]
    group = unit["group"]
    blob = " ".join([
        str(shot.get("lighting") or ""),
        str(shot.get("action") or ""),
        str(shot.get("composition") or ""),
        str(group.get("lighting_base") or "") if int(shot.get("n", 1)) == 1 else "",
    ])
    for bad in (params.get("forbidden") or []):
        if bad and bad in blob:
            find.add_hard(
                "muddy_or_frozen_word",
                f"{where} 出现易导致画面灰暗或演员僵硬的禁词「{bad}」，请改为通透立体受光与鲜活自然微反应",
                rule["id"], where,
            )


def check_cross_group_handoff_and_props(rule, params, doc, unit, find: Findings):
    """N-15：物品位置防穿帮账本 + 同场景上下分组站位/左右方位 100% 硬衔接校验。"""
    groups = doc.get("groups") or []
    for g in groups:
        gl = f"G{g.get('n')}"
        if not g.get("is_flashback"):
            ps = str(g.get("props_state") or "").strip()
            if len(ps) < 6:
                find.add_hard(
                    "props_state_missing",
                    f"{gl} 缺少「物品摆放账本」（props_state），必须写明本组桌面/柜面/手持物品的固定位置以防穿帮乱窜",
                    rule["id"], gl,
                )

    for prev_g, next_g in zip(groups, groups[1:]):
        if prev_g.get("is_flashback") or next_g.get("is_flashback"):
            continue
        if str(prev_g.get("scene") or "") != str(next_g.get("scene") or ""):
            continue
        if next_g.get("time_jump"):
            continue

        pair_lbl = f"G{prev_g.get('n')}->G{next_g.get('n')}"
        if not str(next_g.get("transition_note") or "").strip():
            find.add_hard(
                "handoff_note_missing",
                f"{pair_lbl} 同场景连续换组缺少 transition_note（承接上组末态说明）",
                rule["id"], pair_lbl,
            )

        prev_end_list = prev_g.get("end_present") or prev_g.get("present") or []
        # 剔除在上一组已经明确 exit_shot 离场的角色
        prev_exited = {str(e["name"]) for e in (prev_g.get("present") or []) if isinstance(e, dict) and e.get("exit_shot")}
        prev_end = {
            str(e["name"]): e
            for e in prev_end_list
            if isinstance(e, dict) and e.get("name") and str(e["name"]) not in prev_exited
        }

        next_start_all = {
            str(e["name"]): e
            for e in (next_g.get("present") or [])
            if isinstance(e, dict) and e.get("name")
        }
        # 下一组并非中途才进门（即开场第1镜就在场）的人物
        next_at_open = {
            k: v for k, v in next_start_all.items()
            if not v.get("enter_shot") or int(v.get("enter_shot", 1)) <= 1
        }

        for cname, p_entry in prev_end.items():
            if cname not in next_at_open:
                find.add_hard(
                    "handoff_character_dropped",
                    f"{pair_lbl} 角色「{cname}」在 G{prev_g.get('n')} 结尾仍在场，但在 G{next_g.get('n')} 开场无故消失",
                    rule["id"], pair_lbl,
                )
                continue
            n_entry = next_at_open[cname]
            p_pos = str(p_entry.get("pos") or "").strip()
            n_pos = str(n_entry.get("pos") or "").strip()
            if p_pos and n_pos and p_pos != n_pos:
                find.add_hard(
                    "handoff_position_teleported",
                    f"{pair_lbl} 角色「{cname}」发生跨组站位瞬移：G{prev_g.get('n')} 末态在 {p_pos}，G{next_g.get('n')} 开场却跳到了 {n_pos}（位移必须在镜头内拍出走位过程）",
                    rule["id"], pair_lbl,
                )
            p_side = str(p_entry.get("screen_side") or "").strip()
            n_side = str(n_entry.get("screen_side") or "").strip()
            p_cam = str(prev_g.get("camera_side") or "A").strip().upper()
            n_cam = str(next_g.get("camera_side") or "A").strip().upper()
            cam_flipped = p_cam != n_cam
            if p_side and n_side:
                expected = core_renderer._flip_side(p_side) if cam_flipped else p_side
                if n_side != expected:
                    find.add_hard(
                        "handoff_side_flipped",
                        f"{pair_lbl} 角色「{cname}」跨组画面方位不自洽：G{prev_g.get('n')} 末态在「{p_side}」，"
                        f"G{next_g.get('n')} 机位侧为 {n_cam}（上组 {p_cam}），开场应为「{expected}」，实际写成「{n_side}」。"
                        f"请检查 is_flashback/机位侧声明，或把 screen_side 改为与机位侧一致的方位",
                        rule["id"], pair_lbl,
                    )


EYE_DOWN_RE = re.compile(r"垂眸|闭目|合眼|眼帘低垂|低垂眼眸|垂下眼帘")
EYE_OPEN_RE = re.compile(r"睁眼|睁开|双眸睁开|双眼睁开|清亮双眼|明眸直视")
PROXIMITY_CUE_RE = re.compile(
    r"靠近|贴近|俯身|近在咫尺|拉近|吻|拥抱|相拥|抱坐|抵住|扣住|扣腕|手腕|揽腰|领口|袖口|呼吸距离|半步之内"
)


def check_eye_open_and_vertical_ots_guard(rule, params, doc, unit, find: Findings):
    """N-16：实测防闭眼念词 + 9:16 竖屏未贴近前禁窄框过肩贴脸硬门。"""
    where = unit_label(unit)
    shot = unit["shot"]
    group = unit["group"]
    act = str(shot.get("action") or "")
    comp = str(shot.get("composition") or "")
    angle = str(shot.get("angle") or "")
    scale = str(shot.get("scale") or "")
    move = str(shot.get("camera_move") or "")

    # 1) 移焦至面部且含开口对白：禁写「垂眸/闭目」且未明写睁眼
    has_rack_focus = ("移焦" in move) or ("移焦" in comp)
    has_spoken = any(q.get("voice_type", "对白") == "对白" for q in (shot.get("quotes") or []))
    if has_rack_focus and has_spoken and EYE_DOWN_RE.search(act) and not EYE_OPEN_RE.search(act):
        find.add_hard(
            "rack_focus_closed_eye_risk",
            f"{where} 移焦落到面部且含开口对白，但动作写了「垂眸/闭目」且未明写睁眼（实测极易演成闭眼念词），请改为明确睁开双眼直视目标",
            rule["id"], where,
        )

    # 2) 9:16 竖屏非贴近戏份：禁在近景/特写过肩框硬塞对方头肩侧脸，防强行拉成脸贴脸
    ruleset = doc.get("_ruleset_cache") or {}
    eff = core_renderer.effective_params(ruleset, doc)
    if eff.get("画面比例") == "9:16":
        is_tight = scale in ("特写", "近景")
        is_ots = ("过肩" in angle) or ("过肩" in comp)
        is_intimate_recipe = str(group.get("recipe") or "") == "亲密暧昧"
        has_close_cue = bool(PROXIMITY_CUE_RE.search(f"{act} {comp}"))
        if is_tight and is_ots and not is_intimate_recipe and not has_close_cue:
            find.add_hard(
                "vertical_ots_proximity_jump",
                f"{where} 9:16 竖屏在未发生肢体贴近前使用了「{scale}+过肩」窄框（实测模型会强行把两人物理拉成脸贴脸）；请改为干净单人{scale}并写明保持一臂距离，或仅在「中景」使用过肩纵深",
                rule["id"], where,
            )


SEAM_WIDE_SCALES = {"中景", "全景", "中全景"}
SEAM_START_STATE_RE = re.compile(r"开始时|开场|仍|原位|保持")
GAZE_DIR_RE = re.compile(r"左侧|右侧|画左|画右|左上方|左下方|右上方|右下方|左前方|右前方|朝左|朝右|望向左|望向右|看向左|看向右")
WALK_MOVE_RE = re.compile(r"迈步|穿过|大步|快步走|步入|(?<!示意她)(?<!示意他)(?<!叫她)(?<!让他)(?:走向|走近)")
SPIN_180_RE = re.compile(r"180[度°][^，。；]{0,6}(?:转身|旋转|转回)|原地(?:猛然|迅速)?(?:转身|转过身)背对再转回")
RAW_VIOLENCE_RE = re.compile(r"暴打|殴打|虐打|掐死|割喉|鲜血喷涌|血肉模糊|满脸是血")


def check_first_principles_continuity_guard(rule, params, doc, unit, find: Findings):
    """N-17：第一性原理无尾帧跨组连续性硬门（换组切点跳切、首镜静态起点、同场景一致光源/底音、单人近景视线方向、单镜单任务与组头缓冲）。"""
    groups = doc.get("groups") or []

    # 1. 同场景相邻组连续性（无尾帧并行生成核心）
    for prev_g, next_g in zip(groups, groups[1:]):
        if prev_g.get("is_flashback") or next_g.get("is_flashback"):
            continue
        if str(prev_g.get("scene") or "") != str(next_g.get("scene") or ""):
            continue
        if next_g.get("time_jump"):
            continue

        pair_lbl = f"G{prev_g.get('n')}->G{next_g.get('n')}"
        prev_shots = prev_g.get("shots") or []
        next_shots = next_g.get("shots") or []
        if prev_shots and next_shots:
            p_last = prev_shots[-1]
            n_first = next_shots[0]
            p_multi_wide = (str(p_last.get("scale") or "") in SEAM_WIDE_SCALES) and (len(p_last.get("onscreen") or []) >= 2)
            n_multi_wide = (str(n_first.get("scale") or "") in SEAM_WIDE_SCALES) and (len(n_first.get("onscreen") or []) >= 2)
            if p_multi_wide and n_multi_wide:
                find.add_hard(
                    "seam_medium_to_medium_jump",
                    f"{pair_lbl} 同场景换组交界处严禁多人中全景硬接多人中全景（并行生成必显站位微差跳变），请将 G{next_g.get('n')}S1 改为局部动作/道具特写或干净单人近景",
                    rule["id"], pair_lbl,
                )
            if not SEAM_START_STATE_RE.search(str(n_first.get("action") or "")):
                find.add_hard(
                    "seam_missing_start_state",
                    f"{pair_lbl} 下组首镜（G{next_g.get('n')}S1）动作栏缺少「开始时……/原位」静态初始态定锚（防 0 秒站位飘移）",
                    rule["id"], f"G{next_g.get('n')}S1",
                )

        if not next_g.get("lighting_changed"):
            p_light = str(prev_g.get("lighting_base") or "").strip()
            n_light = str(next_g.get("lighting_base") or "").strip()
            if p_light and n_light and p_light != n_light:
                find.add_hard(
                    "same_scene_lighting_drift",
                    f"{pair_lbl} 同场景相邻组的实景主光源（lighting_base）措辞不一致（易导致跨组白平衡与曝光跳变），请一字不差复用同一句光源锚点",
                    rule["id"], pair_lbl,
                )
        p_amb = str(prev_g.get("ambient_sound") or "").strip()
        n_amb = str(next_g.get("ambient_sound") or "").strip()
        if (p_amb or n_amb) and p_amb != n_amb:
            find.add_hard(
                "same_scene_ambient_drift",
                f"{pair_lbl} 同场景相邻组的统一环境底音（ambient_sound）不一致（易导致剪接点声场断层），请一字不差复用同一句环境底音",
                rule["id"], pair_lbl,
            )

    # 2. 逐组逐镜单人视线方向、单镜单任务、禁 180° 大转身、组头缓冲
    for g in groups:
        gl = f"G{g.get('n')}"
        present_cnt = len(g.get("present") or [])
        shots = g.get("shots") or []
        if shots:
            first_s = shots[0]
            vsec0 = first_s.get("voice_seconds")
            if isinstance(vsec0, (int, float)) and float(vsec0) > 0:
                head_buf = float(first_s.get("seconds", 0)) - float(vsec0)
                if head_buf < 0.5 - 1e-9:
                    find.add_soft(
                        "group_head_tight_speech",
                        f"{gl}S1 组头首镜台词占 {fmt_num(vsec0)}s / {first_s.get('seconds')}s，开场起势缓冲不足 0.5s（建议首镜先留 0.5–1s 动作起势以便后期裁帧咬合）",
                        rule["id"], f"{gl}S1",
                    )

        for s in shots:
            where = f"{gl}S{s.get('n')}"
            act = str(s.get("action") or "")
            comp = str(s.get("composition") or "")
            scale = str(s.get("scale") or "")
            onscreen = s.get("onscreen") or []
            has_spoken = any(q.get("voice_type", "对白") == "对白" for q in (s.get("quotes") or []))
            vsec = float(s.get("voice_seconds") or 0)

            # 多人戏中的单人近景/特写开口镜必须写明左右视线方向
            if present_cnt >= 2 and len(onscreen) == 1 and scale in ("近景", "特写") and has_spoken:
                if not GAZE_DIR_RE.search(f"{comp} {act}"):
                    find.add_hard(
                        "solo_closeup_missing_eyeline",
                        f"{where} 多人戏的单人{scale}开口镜未写明视线朝向（如朝画左/画右上方/下方），易被画成直视镜头打破第四面墙",
                        rule["id"], where,
                    )

            # 大走位镜禁塞 >2.5s 长台词（单镜单任务）
            if WALK_MOVE_RE.search(act) and has_spoken and vsec > 2.5 + 1e-9:
                find.add_hard(
                    "walk_with_long_speech",
                    f"{where} 同时安排大段走位与 {fmt_num(vsec)}s 长台词（单镜算力过载易丢口型或飘站位），请先走定再开口或拆成纯走位镜+说话镜",
                    rule["id"], where,
                )

            # 禁 180° 凭空原地大转身
            if SPIN_180_RE.search(act):
                find.add_hard(
                    "spin_180_forbidden",
                    f"{where} 出现 180° 原地大转身（极易导致正反面服装与左右方位错乱），请改为 45°–90° 侧转",
                    rule["id"], where,
                )

            # 强冲突戏防平台审核误杀硬门：忠于剧本冲突，但把露骨暴力词转译为三拍电影剪辑动作
            m_vio = RAW_VIOLENCE_RE.search(act)
            if m_vio:
                find.add_hard(
                    "raw_violence_trigger",
                    f"{where} 含有易触发平台审核拦截的直白暴力词「{m_vio.group(0)}」；请保留剧本冲突并改用『起势发力→过肩借位急偏头+<清脆物理音效>→脸颊红印/酒液滑落/残骸特写反应』三拍法",
                    rule["id"], where,
                )


def run_aesthetic_checks(doc: dict, ruleset: dict, find: Findings) -> None:
    """美学结构与防编造检查（软提示单调构图，硬拦私造母题道具与非法配方名）。"""
    params = core_renderer.effective_params(ruleset, doc)
    recipes = set(params.get("视觉配方库") or [])

    for g in doc.get("groups") or []:
        gl = f"G{g.get('n')}"
        rcp = str(g.get("recipe") or "").strip()
        if not rcp:
            find.add_soft("recipe_missing", f"{gl} 未标注导演视觉配方（建议从 10 大配方选 1）", "AES-01", gl)
        elif rcp not in recipes:
            find.add_hard("recipe_unknown", f"{gl} 视觉配方「{rcp}」不在标准 10 大配方库中", "AES-01", gl)

    all_shots = [s for g in (doc.get("groups") or []) for s in (g.get("shots") or [])]
    if len(all_shots) >= 5:
        flat = sum(
            1 for s in all_shots
            if "中景" in str(s.get("scale", "")) and "平视" in str(s.get("angle", ""))
        )
        if flat / len(all_shots) > 0.60:
            find.add_soft(
                "monotone_framing",
                f"全集 {len(all_shots)} 镜中有 {flat} 镜（>{60}%）均为「中景+平视」，建议在权力转折与情绪落点增加微仰/微俯与近景/特写层次",
                "AES-02", "DOC",
            )

    vd = doc.get("visual_design") or {}
    motif = str(vd.get("motif_prop") or "").strip()
    if motif and motif not in ("无", "无特定母题物件"):
        # 母题物件关键词必须能在登记道具或原文剧本台词/动作中找到依据，严禁凭空造新道具
        prop_names = list(((doc.get("assets") or {}).get("道具") or {}).keys())
        script_blob = " ".join(
            [str(i.get("text", "")) + str(i.get("ref_translation", "")) for i in (doc.get("source_items") or [])]
            + [str(a.get("text", "")) for a in (doc.get("source_actions") or [])]
            + prop_names
        )
        key_noun = re.split(r"[—\-：:（(，, ]", motif)[0].strip()
        if key_noun and len(key_noun) <= 10 and script_blob.strip() and key_noun not in script_blob:
            find.add_hard("motif_prop_invented", f"母题物件「{key_noun}」既不在登记道具中，也未在原剧本出现（严禁凭空加戏造道具）", "AES-03", "visual_design")

    # AES-04（soft）：微表演与频道卫生提示（亚洲角色抿嘴提醒 + action 正文括号/方括号防误触发）
    lip_press_re = re.compile(r"抿嘴|双唇紧抿|嘴唇抿")
    action_bracket_re = re.compile(r"（[^）]{1,30}）|【[^】]{1,30}】")
    heavy_motion_re = re.compile(r"推搡|夺过|摔碎|挥掌|抽打|撞击|跌倒|抱坐")
    micro_cue_re = re.compile(r"瞳孔|眼睑|睫毛|鼻翼|喉结|咬肌|泪膜|微颤")
    for g in doc.get("groups") or []:
        gl = f"G{g.get('n')}"
        for s in g.get("shots") or []:
            where = f"{gl}S{s.get('n')}"
            act = str(s.get("action") or "")
            if lip_press_re.search(act):
                find.add_soft(
                    "asian_lip_press_warning",
                    f"{where} 动作含「抿嘴/紧抿」（若为亚洲角色极易出深唇纹或嘟嘴，建议改为喉结滚动/下颌咬肌微绷/视线移开；欧美角色可酌情保留）",
                    "AES-04", where,
                )
            if action_bracket_re.search(act):
                find.add_soft(
                    "action_channel_bracket_risk",
                    f"{where} 动作正文含圆括号或方括号，易误触发 Seedance 音乐（）/字幕【】通道，建议改为纯陈述句",
                    "AES-04", where,
                )
            # AES-05（soft）：并发语义密度与 JOB 切分提示
            clauses = [c.strip() for c in re.split(r"[，,；;。]", act) if c.strip()]
            if len(clauses) > 4 and heavy_motion_re.search(act) and micro_cue_re.search(act):
                find.add_soft(
                    "job_density_overload",
                    f"{where} 单镜同时混合强物理动作与高精微表情且分句偏多（{len(clauses)}段），建议按 JOB 拆镜以免算力互相抢占",
                    "AES-05", where,
                )


def _is_v2_doc(doc: dict) -> bool:
    ver = str((doc.get("meta") or {}).get("schema_version") or "").strip()
    return ver.startswith("2.") or ver.startswith("3.")


def _schema_tuple(doc: dict) -> tuple:
    ver = str((doc.get("meta") or {}).get("schema_version") or "").strip()
    parts = []
    for seg in ver.split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            break
    return tuple(parts) if parts else (0, 0)


def _is_v3_doc(doc: dict) -> bool:
    return _schema_tuple(doc) >= (3, 0)


def _is_v32_doc(doc: dict) -> bool:
    """v3.2+ 新增（感知段 perceive / 听者差异化 listen）在 3.2 及以上 schema 生效，旧文档向后兼容。"""
    return _schema_tuple(doc) >= (3, 2)


def _is_v33_doc(doc: dict) -> bool:
    """v3.3+ 新增（单镜 onscreen 显式声明硬门）在 3.3 及以上 schema 生效，旧文档向后兼容。"""
    return _schema_tuple(doc) >= (3, 3)


def check_performance_and_vocal_v2_guard(rule, params, doc, unit, find: Findings):
    shot = unit["shot"]
    group = unit["group"]
    where = f"组{group.get('id')}-镜{shot.get('n')}"
    is_v2 = _is_v2_doc(doc)
    emit = find.add_hard if is_v2 else find.add_soft

    quotes = shot.get("quotes") or []
    bracket_in_quote_re = re.compile(r"(\[[^\]]+\]|【[^】]+】|（[^）]+）|\([^\)]+\))")
    generic_vocal = {"正常", "自然", "普通", "常规", "自然说话", "正常说话"}
    stiff_action_re = re.compile(r"^(站在原地|原地站立|看着对方|注视对方|站着)(说话|开口|道)?[。，]?$")

    for q in quotes:
        txt = str(q.get("text") or "")
        if bracket_in_quote_re.search(txt):
            emit(
                "quote_inline_stage_tag",
                f"{where} 台词正文包含 [...] 或 (...) 舞台标签，易被 AI 直接念出；请移入 vocal_delivery / pre_beat / action，台词内仅用标点控停顿",
                rule["id"], where,
            )
        vocal = str(q.get("vocal_delivery") or "").strip()
        if not vocal or vocal in generic_vocal:
            emit(
                "vocal_delivery_missing",
                f"{where} 角色「{q.get('speaker') or ''}」缺少具体的 vocal_delivery（发声质感/语速节奏/气口重音），禁止留空或写「正常/自然」",
                rule["id"], where,
            )

    has_spoken = any(q.get("voice_type", "对白") == "对白" for q in quotes)
    if has_spoken:
        pre = str(shot.get("pre_beat") or "").strip()
        res = str(shot.get("residue") or "").strip()
        if not pre and not res:
            emit(
                "acting_beats_missing",
                f"{where} 对白镜头须至少填写 pre_beat（前摇生理微动）或 residue（余韵视线滞留）驱动三拍表演",
                rule["id"], where,
            )
        act = str(shot.get("action") or "").strip()
        if not act or stiff_action_re.match(act):
            emit(
                "acting_stiff_standing",
                f"{where} 动作「{act}」为空或属于纯站桩说话，须绑定具体物理载体或手部 Business 小动作",
                rule["id"], where,
            )
        # v3.2+ 感知段：听到对方信息 → 确认 → 才反应，缺失即为“提线木偶式瞬发反应”
        if _is_v32_doc(doc) and not str(shot.get("perceive") or "").strip():
            find.add_hard(
                "perceive_beat_missing",
                f"{where} 对白镜头缺少 perceive（接收对方信息后的「注意到→确认→解读」过程），"
                f"模型会从“决定”直跳“行动”演成木偶；请补一句 15 字内的接收反应",
                rule["id"], where,
            )

    # v3.2+ 听者差异化：仅对本镜实际入画的未开口听者校验 character_acting.listen（显式 onscreen 优先，绝不误判单人镜）
    if _is_v32_doc(doc) and has_spoken:
        acting_map = doc.get("character_acting") or {}
        speakers = {
            str(q.get("speaker") or "").strip()
            for q in quotes
            if q.get("speaker") and q.get("voice_type", "对白") == "对白"
        }
        has_explicit_onscreen = "onscreen" in shot and isinstance(shot.get("onscreen"), list)
        if has_explicit_onscreen:
            onscreen = [str(x).strip() for x in shot["onscreen"] if str(x).strip()]
        else:
            onscreen = [str(e.get("name") or "").strip() for e in (group.get("present") or []) if isinstance(e, dict)]
        listeners = [c for c in onscreen if c and c not in speakers]
        shot_listen_overrides = shot.get("listener_reactions") if isinstance(shot.get("listener_reactions"), dict) else {}
        all_known_chars = {
            str(k).strip() for k in (
                list(acting_map.keys())
                + list(((doc.get("assets") or {}).get("人物") or {}).keys())
                + list(((doc.get("assets") or {}).get("角色外观锚点") or {}).keys())
            ) if str(k).strip()
        }
        for cname in listeners:
            raw_listen = shot_listen_overrides.get(cname)
            if raw_listen is None or not str(raw_listen).strip():
                raw_listen = (acting_map.get(cname) or {}).get("listen") or ""
            listen_str = str(raw_listen).strip()
            if not listen_str:
                find.add_hard(
                    "listener_reaction_missing",
                    f"{where} 未开口听者「{cname}」缺少 character_acting.listen（听人说话时的差异化反应），"
                    f"否则全片听者会被压成同一套模板零件",
                    rule["id"], where,
                )
            else:
                # 防跨人名语义泄漏：未开口听者反应中不得出现本镜未入画的其他角色名
                leaked = [
                    other for other in all_known_chars
                    if other != cname and other not in onscreen and other in listen_str
                ]
                if leaked:
                    find.add_hard(
                        "listener_cross_char_leak",
                        f"{where} 未开口听者「{cname}」的听者反应含本镜未入画角色名 {leaked}，"
                        f"会诱发模型错把离场人物塞回画框；请改为通用纯物理短句或用单镜 listener_reactions 覆写",
                        rule["id"], where,
                    )


def check_shot_staging_and_anti_teleport_guard(rule, params, doc, unit, find: Findings):
    is_v2 = _is_v2_doc(doc)
    emit = find.add_hard if is_v2 else find.add_soft
    positions = doc.get("positions") or {}
    move_verb_re = re.compile(r"(走|迈|移|跨|绕|坐|起|退|上前|靠|挪|转身离|走近|走开)")

    for group in (doc.get("groups") or []):
        gid = group.get("id") or group.get("n")
        present = group.get("present") or []
        end_present = group.get("end_present") or []
        shots = group.get("shots") or []

        first_n = int((shots[0].get("n") if shots else 1) or 1)
        for shot in shots:
            where = f"组{gid}-镜{shot.get('n')}"
            if present and not group.get("is_flashback"):
                staging_clause = core_renderer._build_shot_staging_clause(group, shot, positions)
                shot_n = int(shot.get("n") or 1)
                is_moved = bool(shot.get("move_to"))
                explicit_empty_onscreen = (
                    "onscreen" in shot
                    and isinstance(shot.get("onscreen"), list)
                    and len(shot.get("onscreen") or []) == 0
                )
                needs_anchor = ((shot_n == first_n) or is_moved) and not explicit_empty_onscreen
                if needs_anchor and not staging_clause:
                    emit(
                        "shot_staging_missing",
                        f"{where} 本镜为组首镜或含走位，缺少单镜空间方位锚定（请填写 shot.staging，或在组首 present 补齐 pos/screen_side 与 facing）",
                        rule["id"], where,
                    )
                is_ots = any("过肩" in str(shot.get(k) or "") for k in ("scale", "angle", "composition"))
                if is_ots and not str(shot.get("staging") or "").strip():
                    emit(
                        "ots_staging_explicit_required",
                        f"{where} 为过肩镜头，必须显式填写 shot.staging 说明前景肩背人物与中景主体的左右方位",
                        rule["id"], where,
                    )

        start_map = {
            str(e.get("name") or e.get("character") or "").strip(): (str(e.get("pos") or ""), str(e.get("screen_side") or ""))
            for e in present if isinstance(e, dict) and (e.get("name") or e.get("character"))
        }
        end_map = {
            str(e.get("name") or e.get("character") or "").strip(): (str(e.get("pos") or ""), str(e.get("screen_side") or ""))
            for e in end_present if isinstance(e, dict) and (e.get("name") or e.get("character"))
        }
        moved_chars = [
            cname for cname, st in start_map.items()
            if cname in end_map and end_map[cname] != st
        ]
        has_move_to = any(bool(s.get("move_to")) for s in shots)
        if moved_chars or has_move_to:
            all_actions = " ".join(
                f"{s.get('pre_beat') or ''} {s.get('action') or ''}" for s in shots
            )
            if not move_verb_re.search(all_actions):
                emit(
                    "teleport_without_motion",
                    f"组{gid} 角色 {moved_chars or '在场角色'} 发生点位或左右方位变化，但全组镜头未写走位过渡动作，严禁无轨迹瞬移",
                    rule["id"], f"组{gid}",
                )


def check_positive_visual_discipline_guard(rule, params, doc, unit, find: Findings):
    """N-20：Seedance 2.5 纯正向语言纪律——事件脚本正文禁防御否定词、反比喻词与瞳孔虹膜颜色。"""
    shot = unit["shot"]
    where = unit_label(unit)
    prose = " ".join(
        str(shot.get(k) or "").strip()
        for k in ("pre_beat", "perceive", "action", "residue")
        if shot.get(k)
    )
    if not prose:
        return

    defensive_words = params.get("defensive_words") or []
    for w in defensive_words:
        if w and w in prose:
            find.add_hard(
                "defensive_negative_in_prose",
                f"{where} 动作正文包含防御否定词「{w}」（模型不读否定词，请改写为正向物理事实并将禁令移入 extra_exclusions / 排除内容）",
                rule["id"], where,
            )
            break

    m_en_neg = re.search(r"(?<![A-Za-z])(never|don't|do not|avoid|forbid|forbidden)(?![A-Za-z])", prose, re.IGNORECASE)
    if m_en_neg:
        find.add_hard(
            "defensive_negative_in_prose",
            f"{where} 动作正文包含英文否定防御词「{m_en_neg.group(0)}」（请改写为正向视觉事实）",
            rule["id"], where,
        )

    metaphor_words = params.get("metaphor_words") or []
    hit_meta = next((w for w in metaphor_words if w and w in prose), None)
    if not hit_meta:
        m_like = re.search(r"像[^，。；\s]{1,8}(一样|一般|似的)", prose)
        if m_like:
            hit_meta = m_like.group(0)
    if hit_meta:
        find.add_hard(
            "metaphor_in_prose",
            f"{where} 动作正文包含比喻词「{hit_meta}」（反比喻铁律：直接描写肉眼可见的物理事实）",
            rule["id"], where,
        )

    m_eye_zh = re.search(r"(蓝|绿|紫|金|琥珀|赤|血红|银|灰|棕|碧|湛蓝|翠绿|金色|棕色)(色)?(瞳孔|虹膜|眼眸|眼珠|双眼)", prose)
    m_eye_en = re.search(r"\b(blue|green|amber|golden|violet|crimson|red|silver|hazel)\s+(eyes|irises|pupils)\b", prose, re.IGNORECASE)
    if m_eye_zh or m_eye_en:
        tok = m_eye_zh.group(0) if m_eye_zh else m_eye_en.group(0)
        find.add_hard(
            "eye_color_in_prose",
            f"{where} 动作正文描写了瞳孔/虹膜颜色「{tok}」（反眼色铁律：外貌已由参考图锚定，正文只写视线落点与眼睑张力）",
            rule["id"], where,
        )


def check_age_filter_safety_guard(rule, params, doc, unit, find: Findings):
    """N-21：即梦/Seedance 防拒稿年龄词扫描（仅扫描画面视觉正文，不误杀台词对白）。"""
    shot = unit["shot"]
    where = unit_label(unit)
    prose = " ".join(
        str(shot.get(k) or "").strip()
        for k in ("pre_beat", "action", "residue", "staging", "composition")
        if shot.get(k)
    )
    if not prose:
        return

    en_words = [re.escape(str(w).strip()) for w in (params.get("en_age_words") or []) if str(w).strip()]
    if en_words:
        m_en = re.search(r"(?<![A-Za-z])(" + "|".join(en_words) + r")(?![A-Za-z])", prose, re.IGNORECASE)
        if m_en:
            find.add_hard(
                "age_filter_risk",
                f"{where} 画面正文包含即梦审核高危英文年龄词「{m_en.group(0)}」（请改用服装/身份物理特征描写以防拒稿）",
                rule["id"], where,
            )

    zh_words = params.get("zh_age_words") or []
    for w in zh_words:
        if w and w in prose:
            find.add_hard(
                "age_filter_risk",
                f"{where} 画面正文包含高危低龄词「{w}」（请改用具体服装/身份特征描写以防平台风控拦截）",
                rule["id"], where,
            )
            break


def check_abstract_emotion_and_overload_guard(rule, params, doc, unit, find: Findings):
    """N-22：脸部微表情与情绪硬门——禁裸写抽象情绪词，监控单镜通道过载。"""
    shot = unit["shot"]
    where = unit_label(unit)
    prose = " ".join(
        str(shot.get(k) or "").strip()
        for k in ("pre_beat", "perceive", "action", "residue")
        if shot.get(k)
    )
    if not prose:
        return

    for w in (params.get("abstract_emotions") or []):
        if w and w in prose:
            find.add_hard(
                "abstract_emotion_bare",
                f"{where} 动作正文裸写了抽象情绪词「{w}」（请查《人物微表情与情绪表演字典.md》替换为可观测肌肉拮抗与呼吸/视线微动）",
                rule["id"], where,
            )
            break

    channel_patterns = [
        r"(眼睑|眼神|目光|视线|眨眼|瞳孔|眼眶)",
        r"(眉梢|眉心|眉头|双眉|挑眉)",
        r"(鼻翼|鼻尖|鼻腔|颧肌)",
        r"(嘴角|双唇|下唇|唇线|启唇)",
        r"(下颌|咬肌|齿关|喉结|喉头|吞咽)",
        r"(胸口|胸腔|呼吸|吸气|吐气|屏息|肩线|肩膀)",
        r"(指尖|指节|手指|手掌|拇指|手背)",
    ]
    hit_channels = sum(1 for pat in channel_patterns if re.search(pat, prose))
    if hit_channels >= 5:
        find.add_soft(
            "performance_channel_overload",
            f"{where} 单镜同时堆叠了 {hit_channels} 个表演通道，易引发五官过载；建议遵循「1主动作+1-2支撑通道」精简",
            rule["id"], where,
        )


def check_static_camera_and_rhythm_guard(rule, params, doc, unit, find: Findings):
    """N-23：短剧视感与动感节奏——拦截连续过多固定镜头，提醒微运镜与侧45度机位多样性。"""
    group = unit["group"]
    shots = group.get("shots") or []
    if not shots:
        return
    gid = group.get("n") or group.get("id")
    where = f"G{gid}"
    max_consec = int(params.get("max_consecutive_static", 2))
    static_re = re.compile(r"^(固定|固定机位|固定镜头|静止|定机|静态)?[。，\s]*$")

    consec = 0
    max_seen = 0
    static_count = 0
    for s in shots:
        mv = str(s.get("camera_move") or "").strip()
        if static_re.match(mv):
            consec += 1
            static_count += 1
            if consec > max_seen:
                max_seen = consec
        else:
            consec = 0

    if max_seen > max_consec:
        emit = find.add_hard if _is_v3_doc(doc) else find.add_soft
        emit(
            "consecutive_static_shots_exceeded",
            f"{where} 连续出现 {max_seen} 镜完全固定镜头（上限 {max_consec} 镜），易产生呆板静帧感；请穿插缓推/微移/手持呼吸微晃",
            rule["id"], where,
        )
    elif len(shots) >= 4 and (static_count / len(shots)) > 0.5:
        find.add_soft(
            "static_ratio_high",
            f"{where} 固定镜头占比偏高（{static_count}/{len(shots)}），建议常态引入微运镜与侧45°机位增强短剧视感",
            rule["id"], where,
        )


SOFTEN_WORDS = ("grain", "颗粒", "halation", "光晕", "雾", "haze", "fog", "diffusion", "柔焦", "black mist", "pro-mist", "bloom", "柔光")
VOLUMETRIC_RE = re.compile(r"体积光|丁达尔|光束|god ray|volumetric|光柱")
MEDIUM_RE = re.compile(r"雾|烟|尘|蒸汽|雨雾|雪|雾化|水汽|悬浮微粒|dust|smoke|mist")
NAMED_LIGHT_RE = re.compile(r"窗光|夕阳|晨光|台灯|壁灯|吊灯|烛光|火盆|壁炉|月光|街灯|钠灯|霓虹|车灯|顶灯|天光|手电|屏幕光|闪电|炉火")


def check_depth_occlusion_guard(rule, params, doc, unit, find: Findings):
    """N-24：纵深三机制（光/曝光分离、大气透视、遮挡尺度递退）不得堆叠，防用雾/虚化当万能纵深捷径。"""
    shot = unit["shot"]
    where = unit_label(unit)
    blob = " ".join(str(shot.get(k) or "") for k in ("composition", "action", "lighting"))
    hits = []
    if re.search(r"轮廓光|明暗交界|曝光分离|逆光镶边|受光分离", blob):
        hits.append("光曝光分离")
    if re.search(r"大气透视|随距离|远去淡化|远景去饱和|空气透视", blob):
        hits.append("大气透视")
    if re.search(r"遮挡|前景虚焦层|尺度递退|层层叠压|重叠建筑|人群纵深", blob):
        hits.append("遮挡递退")
    if len(hits) >= 3:
        find.add_soft(
            "depth_stack_overload",
            f"{where} 同时堆叠 {len(hits)} 种纵深机制（{'/'.join(hits)}），纵深三机制只选一种，堆叠会互相抵消",
            rule["id"], where,
        )


def check_volumetric_medium_guard(rule, params, doc, unit, find: Findings):
    """N-25：物理雾双检——写体积光/光束必须同时有合理介质与具名光源，任缺其一即删。"""
    shot = unit["shot"]
    where = unit_label(unit)
    blob = " ".join(str(shot.get(k) or "") for k in ("composition", "action", "lighting"))
    if not VOLUMETRIC_RE.search(blob):
        return
    has_medium = bool(MEDIUM_RE.search(blob))
    has_light = bool(NAMED_LIGHT_RE.search(blob + " " + str((unit["group"] or {}).get("lighting_base") or "")))
    if not (has_medium and has_light):
        missing = []
        if not has_medium:
            missing.append("合理介质（雾/烟/尘/蒸汽/雨雪）")
        if not has_light:
            missing.append("具名光源（窗光/夕阳/台灯/火光等带方向与衰减）")
        find.add_hard(
            "volumetric_without_medium",
            f"{where} 写了体积光但缺少「{'、'.join(missing)}」，属于无源雾作弊；请补齐物理条件或删去光束描写",
            rule["id"], where,
        )


def check_soften_budget_guard(rule, params, doc, unit, find: Findings):
    """N-26：软化预算——grain/halation/雾/diffusion/bloom 等软化效果同一镜最多同时开两种。"""
    shot = unit["shot"]
    where = unit_label(unit)
    blob = " ".join(str(shot.get(k) or "") for k in ("composition", "lighting", "action"))
    hit = [w for w in SOFTEN_WORDS if w in blob]
    if len(hit) > 2:
        find.add_soft(
            "soften_budget_exceeded",
            f"{where} 同时开启 {len(hit)} 项软化效果（{'/'.join(hit)}），软化预算最多两种，否则背景会被抹糊失去通透感",
            rule["id"], where,
        )


def check_onscreen_explicit_guard(rule, params, doc, unit, find: Findings):
    """N-27（v3.3）：单镜 onscreen（画框内实际露脸人物）显式声明硬门，根治错人开口与自动塞入未出镜听者。"""
    if not _is_v33_doc(doc):
        return
    shot = unit["shot"]
    group = unit["group"]
    if group.get("is_flashback"):
        return
    present = group.get("present") or []
    if not present:
        return
    where = unit_label(unit)
    if "onscreen" not in shot or not isinstance(shot.get("onscreen"), list):
        find.add_hard(
            "onscreen_missing",
            f"{where} 缺少显式 onscreen 列表（v3.3 必填：单人镜填 [\"角色名\"]，多人镜列实际入画角色，纯道具/空镜填 []），以根治单人开口镜误塞听者人名与错人开口",
            rule["id"], where,
        )
        return
    present_names = {
        str(e.get("name") or e.get("character") or "").strip()
        for e in present if isinstance(e, dict) and (e.get("name") or e.get("character"))
    }
    onscreen_clean = [str(x).strip() for x in shot["onscreen"] if str(x).strip()]
    for cname in onscreen_clean:
        if cname not in present_names:
            find.add_hard(
                "onscreen_unknown_character",
                f"{where} onscreen 中的角色「{cname}」未出现在本组 present 列表中，请核对人名或补入组首锚定",
                rule["id"], where,
            )
    for q in (shot.get("quotes") or []):
        if q.get("voice_type", "对白") == "对白":
            spk = str(q.get("speaker") or "").strip()
            if spk and spk not in onscreen_clean:
                find.add_hard(
                    "speaker_not_in_onscreen",
                    f"{where} 对白说话人「{spk}」不在 onscreen 列表 {onscreen_clean} 中；若为画外说话请标 voice_type=VO/OS，否则请将其加入 onscreen",
                    rule["id"], where,
                )


LEFT_ANCHOR_RE = re.compile(r"(大厅左侧|房间左侧|画面左侧|画左|最左侧|中左)")
RIGHT_ANCHOR_RE = re.compile(r"(大厅右侧|房间右侧|画面右侧|画右|最右侧|中右)")
BG_ANCHOR_RE = re.compile(r"(正后方|背景|后方|墙|窗|门|柱|梯|桌|椅|床|沙发|柜|前台|走廊|大厅|车道|庭院|栏杆|壁炉|玻璃)")


def check_spatial_anchor_and_geometry_guard(rule, params, doc, unit, find: Findings):
    """N-28（v3.3.1）：单场景图锁死人物站位硬门——
    1) 拦截组头同一角色 screen_side 与 anchor 左右自相矛盾；
    2) 多人同框镜（len(onscreen)>=2）必须有显式左右方位锚，绝不留白让模型互换站位；
    3) 非特写镜缺失正后方背景地标词时给软提醒。"""
    group = unit["group"]
    if group.get("is_flashback"):
        return
    present = group.get("present") or []
    if not present:
        return
    positions = doc.get("positions") or {}
    g_where = f"组{group.get('id') or group.get('n')}"

    # 1) 组头同一角色左右自相矛盾拦截（所有版本生效，根治“画面左侧，大厅中右”级精神分裂）
    for e in present:
        if not isinstance(e, dict):
            continue
        cname = str(e.get("name") or e.get("character") or "").strip()
        side = core_renderer._resolve_screen_side(e, positions, group)
        pos_info = positions.get(str(e.get("pos") or "")) or {}
        anchor = str(e.get("anchor") or pos_info.get("anchor") or "").strip()
        if "左" in side and RIGHT_ANCHOR_RE.search(anchor) and not LEFT_ANCHOR_RE.search(anchor):
            find.add_hard(
                "spatial_self_contradiction",
                f"{g_where} 角色「{cname}」空间方位自相矛盾：画面方位为「{side}」，但位置锚点写着「{anchor}」；请统一为同一侧方位",
                rule["id"], g_where,
            )
        elif "右" in side and LEFT_ANCHOR_RE.search(anchor) and not RIGHT_ANCHOR_RE.search(anchor):
            find.add_hard(
                "spatial_self_contradiction",
                f"{g_where} 角色「{cname}」空间方位自相矛盾：画面方位为「{side}」，但位置锚点写着「{anchor}」；请统一为同一侧方位",
                rule["id"], g_where,
            )

    if not _is_v33_doc(doc):
        return

    # 2) 多人同框镜必含左右方位锚 + 非特写镜背景地标提醒
    for shot in (group.get("shots") or []):
        where = f"{g_where}-镜{shot.get('n')}"
        onscreen = [str(x).strip() for x in (shot.get("onscreen") or []) if str(x).strip()]
        staging_txt = core_renderer._build_shot_staging_clause(group, shot, positions)
        comp_txt = str(shot.get("composition") or "")
        combined = f"{staging_txt} {comp_txt}"
        if len(onscreen) >= 2:
            if not ("左" in combined or "右" in combined):
                find.add_hard(
                    "multi_onscreen_staging_missing",
                    f"{where} 为多人同框镜（{onscreen}），必须在 shot.staging 或 composition 中明确标出人物的画面左右占位（如「画左A、画右B」），防止模型随意互换站位",
                    rule["id"], where,
                )
        scale_txt = str(shot.get("scale") or "")
        if onscreen and "特写" not in scale_txt:
            bg_blob = f"{comp_txt} {staging_txt} {shot.get('action') or ''}"
            if not BG_ANCHOR_RE.search(bg_blob):
                find.add_soft(
                    "shot_bg_anchor_missing",
                    f"{where} 未写明人物正后方固定背景地标词（如墙/窗/门/电梯柱/大厅），单场景图反打时容易漂移串背景",
                    rule["id"], where,
                )


POSTURE_SIT_RE = re.compile(r"(坐|落座|椅上|沙发上|靠坐|端坐)")
POSTURE_STAND_RE = re.compile(r"(站|立于|站立|伫立|迈步|走)")
HANDOFF_EXPLAIN_RE = re.compile(r"(放下|递给|递出|递回|收起|收回|拿起|拿走|接过|交接|起身|站起|坐下|落座|脱下|脱掉|穿上|摘下|戴上|换装)")
REVERSE_CAM_RE = re.compile(r"(反打|反向|背对|对侧|另一侧)")
SOFT_BG_MITIGATION_RE = re.compile(r"(过肩|虚化|浅景深|散景|纯.*实墙|单色墙|遮挡)")
SOFT_TRANSITION_RE = re.compile(r"(叠化|淡入|淡出|渐切|缓慢切到|溶解转场|融切)")
BIG_MOVE_RE = re.compile(r"(环绕|360|急推|甩镜|大摇|疾摇|旋转运镜)")


def _emit_by_mode(find: Findings, mode: str, code: str, msg: str, rule_id: str, where: str):
    if str(mode or "soft").lower() == "hard":
        find.add_hard(code, msg, rule_id, where)
    else:
        find.add_soft(code, msg, rule_id, where)


def _posture_kind(text: str) -> str:
    s = str(text or "")
    has_sit = bool(POSTURE_SIT_RE.search(s))
    has_stand = bool(POSTURE_STAND_RE.search(s))
    if has_sit and not has_stand:
        return "sit"
    if has_stand and not has_sit:
        return "stand"
    return ""


def check_cross_group_end_state_guard(rule, params, doc, unit, find: Findings):
    """N-29（v4-A，默认 soft 提醒）：组间终局状态深度承接校验——
    补齐 N-15 未覆盖的手持物突变、坐/站姿态突变、局部服装穿脱回滚与同侧多人相对顺序互换。"""
    mode = params.get("mode", "soft")
    groups = doc.get("groups") or []
    positions = doc.get("positions") or {}

    for prev_g, next_g in zip(groups, groups[1:]):
        if prev_g.get("is_flashback") or next_g.get("is_flashback"):
            continue
        if str(prev_g.get("scene") or "") != str(next_g.get("scene") or ""):
            continue
        if next_g.get("time_jump"):
            continue

        pair_lbl = f"G{prev_g.get('n')}->G{next_g.get('n')}"
        tnote = str(next_g.get("transition_note") or "")
        explained = bool(HANDOFF_EXPLAIN_RE.search(tnote))

        prev_exited = {str(e["name"]) for e in (prev_g.get("present") or []) if isinstance(e, dict) and e.get("exit_shot")}
        prev_end_list = [
            e for e in (prev_g.get("end_present") or prev_g.get("present") or [])
            if isinstance(e, dict) and e.get("name") and str(e["name"]) not in prev_exited
        ]
        prev_end = {str(e["name"]): e for e in prev_end_list}
        next_open = {
            str(e["name"]): e for e in (next_g.get("present") or [])
            if isinstance(e, dict) and e.get("name") and (not e.get("enter_shot") or int(e.get("enter_shot", 1)) <= 1)
        }

        prev_ov = prev_g.get("appearance_overrides") or {}
        next_ov = next_g.get("appearance_overrides") or {}

        for cname, pe in prev_end.items():
            ne = next_open.get(cname)
            if not ne:
                continue
            p_hold = str(pe.get("holding") or "").strip()
            n_hold = str(ne.get("holding") or "").strip()
            if p_hold and p_hold != n_hold and not explained:
                _emit_by_mode(
                    find, mode, "handoff_holding_drift",
                    f"{pair_lbl} 角色「{cname}」跨组手持物不一致：上组末态「{p_hold}」→ 下组开场「{n_hold or '空手'}」，"
                    f"且 transition_note 未交代物品交接/放下（防道具凭空出现或消失）",
                    rule["id"], pair_lbl,
                )
            p_pk = _posture_kind(pe.get("posture") or "")
            n_pk = _posture_kind(ne.get("posture") or "")
            if p_pk and n_pk and p_pk != n_pk and not explained:
                _emit_by_mode(
                    find, mode, "handoff_posture_drift",
                    f"{pair_lbl} 角色「{cname}」跨组姿态突变：上组末态「{pe.get('posture')}」→ 下组开场「{ne.get('posture')}」，"
                    f"且 transition_note 未说明起身/落座",
                    rule["id"], pair_lbl,
                )
            p_o = str(prev_ov.get(cname) or "").strip()
            n_o = str(next_ov.get(cname) or "").strip()
            if p_o != n_o and not explained:
                _emit_by_mode(
                    find, mode, "handoff_costume_override_drift",
                    f"{pair_lbl} 角色「{cname}」局部服装状态跨组变化：上组「{p_o or '基础装'}」→ 下组「{n_o or '基础装'}」，"
                    f"请确认是否穿帮或在 transition_note 说明穿脱",
                    rule["id"], pair_lbl,
                )

        if str(prev_g.get("camera_side") or "A").strip().upper() == str(next_g.get("camera_side") or "A").strip().upper():
            def _x_of(entry: dict) -> float | None:
                pinfo = positions.get(str(entry.get("pos") or "")) or {}
                xy = pinfo.get("xy") or pinfo.get("coord")
                if isinstance(xy, (list, tuple)) and len(xy) >= 2:
                    try:
                        return float(xy[0])
                    except Exception:
                        return None
                return None

            shared = [c for c in prev_end if c in next_open]
            for i in range(len(shared)):
                for j in range(i + 1, len(shared)):
                    c1, c2 = shared[i], shared[j]
                    p_s1 = core_renderer._resolve_screen_side(prev_end[c1], positions, prev_g)
                    p_s2 = core_renderer._resolve_screen_side(prev_end[c2], positions, prev_g)
                    if p_s1 != p_s2:
                        continue
                    px1, px2 = _x_of(prev_end[c1]), _x_of(prev_end[c2])
                    nx1, nx2 = _x_of(next_open[c1]), _x_of(next_open[c2])
                    if None not in (px1, px2, nx1, nx2) and abs(px1 - px2) > 0.03 and abs(nx1 - nx2) > 0.03:
                        if (px1 - px2) * (nx1 - nx2) < 0:
                            _emit_by_mode(
                                find, mode, "handoff_order_drift",
                                f"{pair_lbl} 同侧角色「{c1}」与「{c2}」跨组相对左右顺序互换（未拍走位换边易造成邻位错乱）",
                                rule["id"], pair_lbl,
                            )


def check_camera_feasibility_guard(rule, params, doc, unit, find: Findings):
    """N-30（v4-A，默认 soft 提醒）：单场景图机位可行性提醒——
    当单组仅绑 1 张普通场景图时，检测反打/盲区中全景诱发模型编造原图外背景的风险。"""
    mode = params.get("mode", "soft")
    group = unit["group"]
    if group.get("is_flashback"):
        return
    scene_refs = [r for r in (group.get("image_refs") or []) if r.get("kind") in ("scene", "composite_scene")]
    if len(scene_refs) != 1 or scene_refs[0].get("kind") == "composite_scene":
        return

    scene_name = str(group.get("scene") or "")
    scene_views = (doc.get("visual_design") or {}).get("scene_views") or {}
    view_info = scene_views.get(scene_name) if isinstance(scene_views, dict) else None
    blind_tokens: list[str] = []
    if isinstance(view_info, dict):
        raw_blind = view_info.get("blind_side")
        if isinstance(raw_blind, list):
            blind_tokens = [str(x).strip() for x in raw_blind if str(x).strip()]
        elif isinstance(raw_blind, str) and raw_blind.strip():
            blind_tokens = [x.strip() for x in re.split(r"[、,，;；/]", raw_blind) if x.strip()]

    g_cam_b = str(group.get("camera_side") or "").strip().upper() == "B"
    g_where = f"G{group.get('n')}"
    for s in (group.get("shots") or []):
        where = f"{g_where}S{s.get('n')}"
        scale = str(s.get("scale") or "")
        blob = " ".join(str(s.get(k) or "") for k in ("angle", "composition", "staging", "action"))
        is_wide_or_med = scale in ("全景", "中全景", "中景")
        is_reverse = g_cam_b or bool(REVERSE_CAM_RE.search(blob))
        if is_reverse and is_wide_or_med and not SOFT_BG_MITIGATION_RE.search(blob):
            _emit_by_mode(
                find, mode, "camera_feasibility_blind_side",
                f"{where} 仅绑单张场景图却采用反打/反向「{scale}」且未写过肩/虚化/纯实墙遮挡，"
                f"模型容易自由编造原图外背景；建议改为单人近景/特写+浅景深虚化，或限定正后方纯实墙地标",
                rule["id"], where,
            )
        for tok in blind_tokens:
            if len(tok) >= 2 and tok in blob:
                _emit_by_mode(
                    find, mode, "camera_blind_side_leak",
                    f"{where} 背景或调度提及该场景图盲区「{tok}」，单场景图无此朝向参考，易导致空间漂移",
                    rule["id"], where,
                )
                break


def check_scene_open_and_hard_cut_guard(rule, params, doc, unit, find: Findings):
    """N-31（v4-A，默认 soft 提醒）：新场景首镜稳轴定场 + 镜间防软转场叠化提醒。"""
    mode = params.get("mode", "soft")
    groups = doc.get("groups") or []
    prev_scene = None
    for g in groups:
        if g.get("is_flashback"):
            continue
        gl = f"G{g.get('n')}"
        cur_scene = str(g.get("scene") or "")
        shots = g.get("shots") or []
        is_new_scene = (cur_scene != prev_scene)
        prev_scene = cur_scene

        if is_new_scene and shots:
            s0 = shots[0]
            scale0 = str(s0.get("scale") or "")
            move0 = str(s0.get("camera_move") or "")
            present_cnt = len(g.get("present") or [])
            if (present_cnt >= 2 and scale0 == "特写") or BIG_MOVE_RE.search(move0):
                _emit_by_mode(
                    find, mode, "scene_open_anchor_hint",
                    f"{gl}S1 为新场景首组首镜（当前：{scale0}/{move0 or '无运镜'}），建议先用 1–2 秒稳轴定场镜锁死人物与家具相对位置再切入特写或大运镜",
                    rule["id"], f"{gl}S1",
                )

        for s in shots:
            where = f"{gl}S{s.get('n')}"
            txt = f"{s.get('camera_move') or ''} {s.get('action') or ''}"
            m = SOFT_TRANSITION_RE.search(txt)
            if m:
                _emit_by_mode(
                    find, mode, "soft_transition_risk",
                    f"{where} 含软转场词「{m.group(0)}」，Seedance 易生成叠化漂移；建议改为硬切（或在 meta.hard_cut_explicit 启用显式 [HARD CUT]）",
                    rule["id"], where,
                )


LOCOMOTION_STEP_RE = re.compile(r"(前迈|迈出.{0,3}步|后退.{0,3}步|退后.{0,3}步|大步逼近|上前.{0,3}步|凑近.{0,2}步|绕到.{0,4}侧|踱步)")
FROZEN_PHRASE_RE = re.compile(r"(一直锁着|始终盯着不动|全程保持微笑|一直保持.{0,4}表情|僵持不动|一动不动|定格不动|死死锁住不动)")
ABRUPT_SMILE_RE = re.compile(r"(露齿大笑|咧嘴笑|哈哈大笑|突然笑开|满脸笑容|灿烂微笑|大张嘴笑)")


def check_performance_grounding_and_smile_guard(rule, params, doc, unit, find: Findings):
    """N-32（v4-B，默认 soft 提醒）：原地动力学防移位、禁冻结句、笑意渐建防闭眼假笑。"""
    mode = params.get("mode", "soft")
    group = unit["group"]
    shot = unit["shot"]
    where = f"G{group.get('n')}S{shot.get('n')}"
    blob = " ".join(str(shot.get(k) or "") for k in ("pre_beat", "perceive", "action", "residue"))
    if not blob.strip():
        return

    # 1) 非走位/入离场镜含位移步态词 -> 提醒改为原地动力学
    shot_n = int(shot.get("n") or 0)
    has_move_to = bool(shot.get("move_to"))
    is_enter_or_exit = any(
        isinstance(e, dict) and (int(e.get("enter_shot") or 0) == shot_n or int(e.get("exit_shot") or 0) == shot_n)
        for e in (group.get("present") or [])
    )
    m_loco = LOCOMOTION_STEP_RE.search(blob)
    if m_loco and not has_move_to and not is_enter_or_exit:
        _emit_by_mode(
            find, mode, "untracked_locomotion_risk",
            f"{where} 含位移步态词「{m_loco.group(0)}」但未登记 shot.move_to 或入离场，易导致人物偏离固定站位；"
            f"请改为原地重心微倾/肩颈前探等原地动力学动作，或登记 move_to",
            rule["id"], where,
        )

    # 2) 冻结句 -> 提醒改为带呼吸与眨眼的动态保持
    m_frz = FROZEN_PHRASE_RE.search(blob)
    if m_frz:
        _emit_by_mode(
            find, mode, "frozen_phrase_risk",
            f"{where} 含冻结句「{m_frz.group(0)}」，易导致人物被模型冻成蜡像；请改为带自然胸腔呼吸、轻眨眼与视线落点的动态保持",
            rule["id"], where,
        )

    # 3) 突兀大笑词 -> 提醒改为由眼及唇渐建（防闭眼崩嘴假笑）
    m_smi = ABRUPT_SMILE_RE.search(blob)
    if m_smi:
        _emit_by_mode(
            find, mode, "abrupt_smile_risk",
            f"{where} 含突兀大笑词「{m_smi.group(0)}」，Seedance 易演成闭眼张嘴崩脸；建议改为眼尾微松再牵动唇角 2 毫米的由眼及唇渐建写法",
            rule["id"], where,
        )


SOLO_PULL_IN_RE = re.compile(r"(对方眼底|对方脸上|对方眼神|观察对方反应|看穿对方|见画左伸手|见画右伸手|见画左神色|见画右神色|察觉画右眼神|察觉画左眼神)")
VAGUE_COSTUME_RE = re.compile(
    r"(浅色(?:吊带)?睡裙|浅色连衣裙|浅色短裙|浅色长裙|浅色裙子|浅色礼服|浅色上衣|浅色衬衫|浅色外套|浅色睡衣|浅色睡袍"
    r"|深色西装身影|深色连衣裙|深色礼服|深色外套|深色上衣|深色衬衫|深色(?:吊带)?睡裙|深色睡衣|深色短裙|深色长裙"
    r"|素色(?:吊带)?睡裙|素色连衣裙|素色礼服|素色外套|素色上衣|暗色西装|暗色礼服|暗色连衣裙|暗色外套)"
)
HAT_ROLE_RE = re.compile(r"(搬运工|保安|门卫)")
VERTICAL_DEPTH_RE = re.compile(r"(前景|后半步|右后|左后|纵深|虚焦|错落|三角)")
COSTUME_SWAP_ACT_RE = re.compile(r"(脱下睡袍|褪下外层|脱掉外套|换上.{0,6}(裙|服|衣))")
TURN_SYNC_RE = re.compile(r"(转身|侧身|转头|回身|面向画左|面向画右)")


def check_solo_pull_in_and_vertical_framing_v5_guard(rule, params, doc, unit, find: Findings):
    """N-33（v5-A，默认 soft 提醒）：
    1) 单人镜防强双人拉人贴脸词；
    2) 搬运工/保安防鸭舌帽/制服帽强先验；
    3) 9:16 竖屏 >=3 人中景提醒纵深三角构图（防贴墙排排站与随从挤中间）。
    （注：已绑人物图防泛指服装色词已由用户拍板升级为 N-35 硬门。）"""
    mode = params.get("mode", "soft")
    group = unit["group"]
    if group.get("is_flashback"):
        return
    gl = f"G{group.get('n')}"
    is_vertical = str(core_renderer.effective_params(doc.get("_ruleset_cache") or {}, doc).get("画面比例") or "9:16") == "9:16"
    excl_blob = " ".join(str(x) for x in (group.get("extra_exclusions") or []))

    group_blob = f"{group.get('props_state') or ''} {group.get('camera_lock') or ''}"
    for s in (group.get("shots") or []):
        where = f"{gl}S{s.get('n')}"
        onscreen = [str(x).strip() for x in (s.get("onscreen") or []) if str(x).strip()]
        comp = str(s.get("composition") or "")
        stg = str(s.get("staging") or "")
        body = " ".join(str(s.get(k) or "") for k in ("composition", "staging", "pre_beat", "perceive", "action", "residue"))
        group_blob += " " + body

        if len(onscreen) == 1:
            m_pull = SOLO_PULL_IN_RE.search(body)
            if m_pull:
                _emit_by_mode(
                    find, mode, "solo_shot_pull_in_risk",
                    f"{where} 为单人镜（{onscreen[0]}）却含强双人视觉词「{m_pull.group(0)}」，易诱发模型把另一人侧脸拉进画框贴脸或抢词；"
                    f"请改为单人独框 + 干净虚化负空间",
                    rule["id"], where,
                )

        scale = str(s.get("scale") or "")
        if is_vertical and len(onscreen) >= 3 and scale in ("中景", "中全景", "全景"):
            if not VERTICAL_DEPTH_RE.search(f"{comp} {stg}"):
                _emit_by_mode(
                    find, mode, "vertical_crowd_flat_risk",
                    f"{where} 在 9:16 竖屏「{scale}」同框 {len(onscreen)} 人却未写前后纵深/前景/错落关系，易排排站或把随从挤进主角中间；"
                    f"请写明纵深三角站位（前主、中主、右后/左后半步副角）",
                    rule["id"], where,
                )

    m_hat = HAT_ROLE_RE.search(group_blob)
    if m_hat and "露出发际线" not in group_blob and ("帽" not in excl_blob):
        _emit_by_mode(
            find, mode, "hat_stereotype_risk",
            f"{gl} 出现强职业先验角色「{m_hat.group(0)}」但未正向写明「露出发际线的短发…」且 extra_exclusions 未排除鸭舌帽/制服帽，极易被模型自动扣帽",
            rule["id"], gl,
        )


def check_char_asset_costume_hard_guard(rule, params, doc, unit, find: Findings):
    """N-35（v5.0.1 硬门）：指定人物资产图强绑定 + 已绑人物图严禁泛指服装色词。
    1) group.costume_map 指定的造型键必须在 assets.人物/单人切图 中真实存在且路径非空；
    2) 非回忆组：已在 assets.人物 提供资产图的非 VO 在场角色必须绑定进本组 image_refs；
    3) 本组已绑定人物资产图时，严禁在单镜正文、appearance_overrides 或 props_state 使用泛指服装色词。"""
    group = unit["group"]
    gl = f"G{group.get('n')}"
    assets = doc.get("assets") or {}
    char_assets = assets.get("人物") or {}
    single_assets = assets.get("单人切图") or {}
    vo_roles = set(doc.get("vo_characters") or [])
    for a in (group.get("audio_refs") or []):
        if a.get("voice_only"):
            vo_roles.add(str(a.get("speaker") or "").strip())

    # 1) costume_map 校验：指定的造型键名必须在用户资产中存在且非空
    cmap = group.get("costume_map") or {}
    if isinstance(cmap, dict):
        for cname, asset_key in cmap.items():
            ak = str(asset_key or "").strip()
            if not ak:
                continue
            c_path = str(char_assets.get(ak) or single_assets.get(ak) or "").strip()
            if not c_path:
                find.add_hard(
                    "costume_map_asset_missing",
                    f"{gl} costume_map 为「{cname}」指定的造型资产「{ak}」未在 assets.人物/单人切图 中找到有效路径；"
                    f"请严格使用用户指定的人物资产图键名",
                    rule["id"], gl,
                )

    # 2) 非回忆组：用户已在 assets.人物 提供资产图的非 VO 在场角色，必须绑定进 image_refs
    char_refs = [
        r for r in (group.get("image_refs") or [])
        if r.get("kind") == "character" and str(r.get("path") or "").strip()
    ]
    bound_names = {str(r.get("name") or "").strip() for r in char_refs}
    if not group.get("is_flashback"):
        for e in (group.get("present") or []):
            if not isinstance(e, dict):
                continue
            cname = str(e.get("name") or e.get("character") or "").strip()
            if not cname or cname in vo_roles:
                continue
            has_user_asset = any(
                (ak == cname or ak.startswith((f"{cname}-", f"{cname}·", f"{cname}_")))
                and str(av or "").strip()
                for ak, av in char_assets.items()
            )
            if has_user_asset and cname not in bound_names:
                find.add_hard(
                    "char_asset_ref_missing",
                    f"{gl} 在场角色「{cname}」已在用户资产（assets.人物）提供人物资产图，但本组 image_refs 未绑定；"
                    f"请检查 group.costume_map 或参考图绑定，严格使用用户指定的人物资产图",
                    rule["id"], gl,
                )

    # 3) 已绑人物资产图时，严禁使用泛指服装色词
    if char_refs:
        ov_map = group.get("appearance_overrides") or {}
        if isinstance(ov_map, dict):
            for cname, ov_txt in ov_map.items():
                m_ov = VAGUE_COSTUME_RE.search(str(ov_txt or ""))
                if m_ov:
                    find.add_hard(
                        "vague_costume_color_risk",
                        f"{gl} appearance_overrides[{cname}] 含泛指服装词「{m_ov.group(0)}」，易被同场服装串色；"
                        f"请严格使用用户指定人物资产图造型，对照原图或 project_truth.look_cards 写明精确颜色与剪裁",
                        rule["id"], gl,
                    )
        m_ps = VAGUE_COSTUME_RE.search(str(group.get("props_state") or ""))
        if m_ps:
            find.add_hard(
                "vague_costume_color_risk",
                f"{gl} props_state 含泛指服装词「{m_ps.group(0)}」，易被同场服装串色；"
                f"请严格使用用户指定人物资产图造型，写明精确颜色与剪裁或直接对齐 @角色名 资产图",
                rule["id"], gl,
            )
        for s in (group.get("shots") or []):
            where = f"{gl}S{s.get('n')}"
            body = " ".join(
                str(s.get(k) or "")
                for k in ("composition", "staging", "pre_beat", "perceive", "action", "residue")
            )
            m_vag = VAGUE_COSTUME_RE.search(body)
            if m_vag:
                find.add_hard(
                    "vague_costume_color_risk",
                    f"{where} 含泛指服装词「{m_vag.group(0)}」，易被同场另一服装串色；"
                    f"请严格使用用户指定人物资产图，对照原图或 project_truth.look_cards 写明精确颜色与剪裁",
                    rule["id"], where,
                )


def check_low_entropy_and_turn_v5_guard(rule, params, doc, unit, find: Findings):
    """N-34（v5-A，默认 soft 提醒）：
    1) 同组脱衣/换装提醒低熵拆组或挂载换装后关键阵型图；
    2) 多角色同一 enter_shot 入场时，提醒首镜/入场镜写齐所有入场人物（防漏写随从）；
    3) 数学检测 move_to 跨位走位后，提醒同场他人同步转身防背对说话人。"""
    mode = params.get("mode", "soft")
    group = unit["group"]
    if group.get("is_flashback"):
        return
    gl = f"G{group.get('n')}"
    shots = group.get("shots") or []
    shots_by_n = {int(s.get("n") or i): s for i, s in enumerate(shots, 1)}
    has_composite = any(r.get("kind") == "composite_scene" for r in (group.get("image_refs") or []))

    all_act = " ".join(str(s.get("action") or "") for s in shots)
    m_swap = COSTUME_SWAP_ACT_RE.search(all_act)
    if m_swap and not has_composite and len(shots) >= 5:
        _emit_by_mode(
            find, mode, "mixed_costume_in_group_risk",
            f"{gl} 在 {len(shots)} 镜长组内包含换装动作「{m_swap.group(0)}」且未挂载实景阵型图，前后两套衣服易互相串色；"
            f"建议在换装点拆成短组或配对应关键阵型图",
            rule["id"], gl,
        )

    by_enter: dict[int, list[str]] = {}
    for e in (group.get("present") or []):
        if isinstance(e, dict) and e.get("name") and e.get("enter_shot"):
            en = int(e["enter_shot"])
            if en > 1:
                by_enter.setdefault(en, []).append(str(e["name"]))
    for en, names in by_enter.items():
        if len(names) >= 2 and en in shots_by_n:
            s_in = shots_by_n[en]
            blob_in = " ".join(str(s_in.get(k) or "") for k in ("composition", "staging", "pre_beat", "action"))
            missing = [n for n in names if n not in blob_in]
            if missing:
                _emit_by_mode(
                    find, mode, "co_entry_missing_in_shot",
                    f"{gl}S{en} 为多人同步入场镜（{names}），但镜头文本遗漏了「{'、'.join(missing)}」，易导致随从凭空瞬移或走错门",
                    rule["id"], f"{gl}S{en}",
                )

    for s in shots:
        turns = core_truth.detect_cross_over_turns(doc, group, s)
        if not turns:
            continue
        where = f"{gl}S{s.get('n')}"
        cur_txt = " ".join(str(s.get(k) or "") for k in ("composition", "staging", "action"))
        if not TURN_SYNC_RE.search(cur_txt):
            who = "、".join(f"{c}转向{d}" for c, d in turns[:3])
            _emit_by_mode(
                find, mode, "move_turn_sync_risk",
                f"{where} 存在跨位走位（move_to），但未写明同场人物同步转身（建议补充：{who}），易导致旁人背对说话人",
                rule["id"], where,
            )


RIGID_CAMERA_LOCK_RE = re.compile(r"(机位固定于|机位固定设于|单一固定机位|固定机位不动)")
SOLO_CROSS_DESK_RE = re.compile(r"(沿.{0,6}桌面.{0,4}推|推向画[左右]|推到.{0,6}面前|推近.{0,4}[厘寸点]|放到.{0,6}桌面中央)")
SHORT_DOORWAY_TRAVERSE_RE = re.compile(r"(走出.{0,12}(?:房门|木门|玻璃门).{0,12}走廊|跨出.{0,12}(?:房门|木门|玻璃门).{0,12}走廊|绕过.{0,12}门.{0,12}(?:走出|走廊))")
SOLO_FAR_FURNITURE_POLLUTION_RE = re.compile(r"(磨砂玻璃门|门把手|储物矮柜与.{0,6}等候椅|储物矮柜.{0,6}等候椅)")


def check_scene_invariant_free_camera_v5_guard(rule, params, doc, unit, find: Findings):
    """N-36（v5-B / P-13，默认 soft 提醒）：场景原貌不变 + 人与场景相对固定 + 机位自由变化防畸变检查。"""
    mode = params.get("mode", "soft")
    group = unit["group"]
    if group.get("is_flashback"):
        return
    gl = f"G{group.get('n')}"

    cam_lock = str(group.get("camera_lock") or "")
    m_rigid = RIGID_CAMERA_LOCK_RE.search(cam_lock)
    if m_rigid:
        _emit_by_mode(
            find, mode, "rigid_single_camera_lock_risk",
            f"{gl} camera_lock 含死锁单点机位词「{m_rigid.group(0)}」，易迫使模型为迁就锁死机位把原图斜置桌椅转平或删改家具；"
            f"请按 P-13 改为锁定「场景原貌不变、人物与场景三维相对位置固定，机位在轴线同侧自由变化」",
            rule["id"], gl,
        )

    present_anchor = {}
    positions = doc.get("positions") or {}
    for e in (group.get("present") or []):
        if isinstance(e, dict) and e.get("name"):
            pname = str(e["name"]).strip()
            pinfo = positions.get(str(e.get("pos") or "")) or {}
            present_anchor[pname] = f"{e.get('anchor') or ''} {pinfo.get('anchor') or ''} {pinfo.get('label') or ''}"

    for s in (group.get("shots") or []):
        where = f"{gl}S{s.get('n')}"
        onscreen = [str(x).strip() for x in (s.get("onscreen") or []) if str(x).strip()]
        scale = str(s.get("scale") or "")
        secs = float(s.get("seconds") or 0)
        comp = str(s.get("composition") or "")
        act = str(s.get("action") or "")

        if len(onscreen) == 1 and scale in ("中近景", "中景") and SOLO_CROSS_DESK_RE.search(act):
            _emit_by_mode(
                find, mode, "solo_cross_desk_warp_risk",
                f"{where} 为单人「{scale}」却含跨桌推物/放物交互动作，模型易强拉宽画幅成双人并扯裂房门与桌面透视；"
                f"建议改为双人隔桌中景，或不含门墙的纯桌面手部特写",
                rule["id"], where,
            )

        if secs <= 3.0 and SHORT_DOORWAY_TRAVERSE_RE.search(f"{comp} {act}"):
            _emit_by_mode(
                find, mode, "short_shot_doorway_traverse_risk",
                f"{where} 仅 {int(secs) if secs.is_integer() else secs}s 短镜强行跨越「室内→门洞→走廊」三维拓扑边界，极易触发门框与走廊压扁拧腿畸变；"
                f"建议拆分为走到门前推门跨出后硬切走廊纯实墙近景",
                rule["id"], where,
            )

        if len(onscreen) == 1 and scale == "近景":
            anchor_txt = present_anchor.get(onscreen[0], "")
            if "门" not in anchor_txt:
                m_far = SOLO_FAR_FURNITURE_POLLUTION_RE.search(comp)
                if m_far:
                    _emit_by_mode(
                        find, mode, "solo_far_door_pollution_risk",
                        f"{where} 为非门口角色（{onscreen[0]}）的单人近景，但构图提及跨墙远端家具/门件「{m_far.group(0)}」，"
                        f"易诱发门把手贴脸或家具瞬移；请仅保留该角色正后方纯实墙/弱虚化柔光背景",
                        rule["id"], where,
                    )


CHECKS = {
    "min_count": check_min_count,
    "range": check_range,
    "max_value": check_max_value,
    "goal_range": check_goal_range,
    "axis_lock": check_axis_lock,
    "scene_groups": check_scene_groups,
    "group_count_soft": check_group_count_soft,
    "non_empty": check_non_empty,
    "shot_duration_range": check_shot_duration_range,
    "shot_timeline": check_shot_timeline,
    "shot_camera_fields": check_shot_camera_fields,
    "forbidden_word": check_forbidden_word,
    "integer_seconds": check_integer_seconds,
    "state_continuity": check_state_continuity,
    "voice_limit": check_voice_limit,
    "quote_anchor": check_quote_anchor,
    "dialogue_ratio": check_dialogue_ratio,
    "dialogue_padding": check_dialogue_padding,
    "forbidden_shot_scale": check_forbidden_shot_scale,
    "os_mouth": check_os_mouth,
    "costume": check_costume,
    "screen_action_only": check_screen_action_only,
    "route_refs": check_route_refs,
    "dialogue_full_coverage": check_dialogue_full_coverage,
    "action_full_coverage": check_action_full_coverage,
    "presence_timeline": check_presence_timeline,
    "asset_appearance_order": check_asset_appearance_order,
    "direct_prompt_clean": check_direct_prompt_clean,
    "dialogue_format_clean": check_dialogue_format_clean,
    "asset_limits_and_crowd": check_asset_limits_and_crowd,
    "vertical_framing_guard": check_vertical_framing_guard,
    "emotion_restraint": check_emotion_restraint,
    "speech_rate_and_budget_gate": check_speech_rate_and_budget_gate,
    "flashback_isolation": check_flashback_isolation,
    "vo_and_single_costume_lock": check_vo_and_single_costume_lock,
    "group_tail_breathing": check_group_tail_breathing,
    "clarity_and_vitality_guard": check_clarity_and_vitality_guard,
    "cross_group_handoff_and_props": check_cross_group_handoff_and_props,
    "eye_open_and_vertical_ots_guard": check_eye_open_and_vertical_ots_guard,
    "first_principles_continuity_guard": check_first_principles_continuity_guard,
    "performance_and_vocal_v2_guard": check_performance_and_vocal_v2_guard,
    "shot_staging_and_anti_teleport_guard": check_shot_staging_and_anti_teleport_guard,
    "positive_visual_discipline_guard": check_positive_visual_discipline_guard,
    "age_filter_safety_guard": check_age_filter_safety_guard,
    "abstract_emotion_and_overload_guard": check_abstract_emotion_and_overload_guard,
    "static_camera_and_rhythm_guard": check_static_camera_and_rhythm_guard,
    "depth_occlusion_guard": check_depth_occlusion_guard,
    "volumetric_medium_guard": check_volumetric_medium_guard,
    "soften_budget_guard": check_soften_budget_guard,
    "onscreen_explicit_guard": check_onscreen_explicit_guard,
    "spatial_anchor_and_geometry_guard": check_spatial_anchor_and_geometry_guard,
    "cross_group_end_state_guard": check_cross_group_end_state_guard,
    "camera_feasibility_guard": check_camera_feasibility_guard,
    "scene_open_and_hard_cut_guard": check_scene_open_and_hard_cut_guard,
    "performance_grounding_and_smile_guard": check_performance_grounding_and_smile_guard,
    "solo_pull_in_and_vertical_framing_v5_guard": check_solo_pull_in_and_vertical_framing_v5_guard,
    "low_entropy_and_turn_v5_guard": check_low_entropy_and_turn_v5_guard,
    "char_asset_costume_hard_guard": check_char_asset_costume_hard_guard,
    "scene_invariant_free_camera_v5_guard": check_scene_invariant_free_camera_v5_guard,
}


def resolve_param_refs(obj, params: dict):
    if isinstance(obj, dict) and "$ref" in obj:
        key = obj["$ref"]
        if key not in params:
            raise KeyError(f"规则引用了不存在的参数：{key}")
        val = params[key]
        if "index" in obj:
            return val[int(obj["index"])]
        return val
    if isinstance(obj, list):
        return [resolve_param_refs(x, params) for x in obj]
    if isinstance(obj, dict):
        return {k: resolve_param_refs(v, params) for k, v in obj.items()}
    return obj


def validate(doc: dict, ruleset: dict, direct_tpl_text: str = "") -> Findings:
    find = Findings()
    if not isinstance(doc, dict) or not isinstance(doc.get("groups"), list):
        find.add_hard("doc_empty", "分镜根节点必须包含 groups 数组", "DOC-001", "DOC")
        return find
    if not doc["groups"]:
        find.add_hard("doc_empty", "groups 为空，分镜不得为空文档", "DOC-001", "DOC")
        return find

    eff_params = core_renderer.effective_params(ruleset, doc)
    doc["_ruleset_cache"] = ruleset
    doc["_direct_tpl_cache"] = direct_tpl_text

    try:
        for rule in ruleset.get("rules") or []:
            if rule.get("layer") != "M":
                continue
            cname = rule.get("check")
            fn = CHECKS.get(cname)
            if fn is None:
                find.add_hard("unknown_check", f"规则 {rule.get('id')} 引用了未实现的检查器 {cname}", rule.get("id", ""), "DOC")
                continue
            rparams = resolve_param_refs(rule.get("params") or {}, eff_params)
            scope = rule.get("scope") or "doc"
            try:
                if scope == "shot":
                    for g in doc.get("groups") or []:
                        for s in g.get("shots") or []:
                            fn(rule, rparams, doc, {"group": g, "shot": s, "doc": doc}, find)
                elif scope == "group":
                    for g in doc.get("groups") or []:
                        fn(rule, rparams, doc, {"group": g, "shot": None, "doc": doc}, find)
                else:
                    fn(rule, rparams, doc, {"group": None, "shot": None, "doc": doc}, find)
            except Exception as exc:
                find.add_hard("check_crashed", f"规则 {rule.get('id')} 运行异常：{type(exc).__name__}: {exc}", rule.get("id", ""), "DOC")

        run_aesthetic_checks(doc, ruleset, find)
    finally:
        doc.pop("_ruleset_cache", None)
        doc.pop("_direct_tpl_cache", None)

    return find
