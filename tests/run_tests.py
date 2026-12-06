# -*- coding: utf-8 -*-
"""短剧分镜编译 Skill 全量门禁回归测试集（32 个必拦/必过场景 + 发布防篡改测试）。"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("PYTHONIOENCODING", "utf-8")

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
SB_PY = SKILL_ROOT / "scripts" / "sb.py"


def make_baseline_doc(scene_img: str, char_a: str, char_b: str) -> dict:
    return {
        "meta": {
            "剧名": "测试剧",
            "集数": "第01集",
            "版本": "v01",
            "profile": "short-drama-real",
            "source_path": "素材/剧本/第01集.md",
            "source_sha256": "a" * 64,
            "created_at": "2026-11-27T16:45:00+08:00",
            "compiler_version": "1.0.0",
            "over_budget_approved": True,
        },
        "params": {"台词语言": "en", "画面比例": "9:16"},
        "cost": {
            "dialogue_count": 3,
            "action_count": 2,
            "voice_total_seconds": 8.64,
            "physical_floor_seconds": 16,
            "estimated_min_groups": 1,
            "requires_user_decision": False,
        },
        "visual_design": {
            "arc": "前段对称冷调压抑 -> 尾段过肩近景推近破局",
            "motif_prop": "腕表 — 开场摘下置茶几建立掌控感",
            "scene_lights": "客厅左侧壁炉暖光 + 右后落地窗冷蓝夜色",
        },
        "assets": {
            "人物": {"拉斐尔": char_a, "瑟琳娜": char_b, "瑟琳娜-礼服": char_b + ".alt.png"},
            "单人切图": {},
            "音色": {
                "拉斐尔": {"path": "素材/音色/拉斐尔.wav", "desc": "拉斐尔低沉男中音"},
                "瑟琳娜": {"path": "素材/音色/瑟琳娜.wav", "desc": "瑟琳娜克制女中音"},
                "卢卡": {"path": "素材/音色/卢卡.wav", "desc": "卢卡电话画外音"},
            },
            "场景": {"客厅": scene_img},
            "道具": {"腕表": ""},
            "身高比例": "拉斐尔比瑟琳娜高半头",
        },
        "vo_characters": ["卢卡"],
        "source_items": [
            {"id": "S01", "speaker": "拉斐尔", "voice_type": "对白", "text": "Three years, and you still ask me every day.", "language": "en", "rate": 2.2, "seconds": 4.09},
            {"id": "S02", "speaker": "瑟琳娜", "voice_type": "OS", "text": "I never had a choice.", "language": "en", "rate": 2.2, "seconds": 2.27},
            {"id": "S03", "speaker": "卢卡", "voice_type": "VO", "text": "Boss, the invitations arrived.", "language": "en", "rate": 2.2, "seconds": 1.82},
        ],
        "source_actions": [
            {"id": "A01", "line": 10, "text": "拉斐尔抬手摘下腕表放到茶几上"},
            {"id": "A02", "line": 15, "text": "瑟琳娜停在茶几前低头按灭手机"},
        ],
        "positions": {
            "P1": {"name": "拉斐尔", "scene": "客厅", "anchor": "靠壁炉深色沙发右侧", "x": 0.65, "y": 0.56},
            "P2": {"name": "瑟琳娜", "scene": "客厅", "anchor": "茶几左前侧", "x": 0.34, "y": 0.60},
        },
        "routes": [
            {"scene": "客厅", "waypoints": ["P2", "P1"], "style": "dashed", "note": "视线对峙轴线"},
        ],
        "groups": [
            {
                "n": 1,
                "title": "腕表与夜归",
                "scene": "客厅",
                "recipe": "权力压制",
                "recipe_reason": "建立拉斐尔坐姿控场与瑟琳娜受审感",
                "goal": "拉斐尔摘下腕表质问晚归的瑟琳娜，电话响起打断对峙，气氛骤然收紧",
                "camera_lock": "机位固定在客厅入口内侧齐胸高度，始终保持拉斐尔在画面右侧、瑟琳娜在画面左侧，全组不越轴换边",
                "lighting_base": "左侧壁炉与台灯充足暖光打亮人物面部与眼神光，右后方落地窗透入清透冷蓝夜色",
                "props_state": "金属腕表摘下后固定在木茶几桌面不动，手机扣放在茶几边缘随后拿在拉斐尔右手",
                "present": [
                    {"name": "拉斐尔", "pos": "P1", "screen_side": "画面右侧", "posture": "深坐沙发", "facing": "面朝左", "holding": "左手摘腕表置茶几"},
                    {"name": "瑟琳娜", "pos": "P2", "screen_side": "画面左侧", "posture": "站立", "facing": "面朝右", "holding": "右手握手机（屏幕朝下）"},
                ],
                "shots": [
                    {
                        "n": 1,
                        "seconds": 4,
                        "scale": "近景",
                        "angle": "微仰机位",
                        "lens": "35mm浅景深",
                        "composition": "前景虚化带过茶几玻璃边缘，拉斐尔占据画面右侧三分之二",
                        "lighting": "侧上方壁灯充足暖光打亮拉斐尔立体轮廓与清晰眼神光",
                        "camera_move": "镜头极缓慢向拉斐尔推近",
                        "onscreen": ["拉斐尔", "瑟琳娜"],
                        "action_refs": ["A01"],
                        "action": "拉斐尔摘下金属腕表轻放在茶几面上，抬眼看向左侧",
                        "quotes": [{"source_id": "S01", "speaker": "拉斐尔", "emotion": "低沉平稳"}],
                        "sfx": "金属表扣轻碰茶几玻璃声",
                    },
                    {
                        "n": 2,
                        "seconds": 4,
                        "scale": "特写",
                        "angle": "微俯机位",
                        "lens": "50mm浅景深",
                        "composition": "过拉斐尔深色肩头虚化前景拍向左侧瑟琳娜",
                        "lighting": "落地窗冷蓝侧光落在眼周，暗角自然衰减",
                        "camera_move": "固定机位",
                        "onscreen": ["瑟琳娜", "拉斐尔"],
                        "action_refs": ["A02"],
                        "action": "瑟琳娜拇指按灭手机屏幕，屏幕朝下背对镜头不可见，双唇闭合口型静止，眼睫微垂",
                        "quotes": [{"source_id": "S02", "speaker": "瑟琳娜", "voice_type": "OS", "emotion": "平静压抑"}],
                    },
                    {
                        "n": 3,
                        "seconds": 4,
                        "scale": "中近景",
                        "angle": "齐肩平视",
                        "lens": "50mm",
                        "composition": "纵深双人构图，茶几手机贴桌面边缘",
                        "lighting": "壁炉暖光与冷色窗光冷暖对峙",
                        "camera_move": "固定机位",
                        "onscreen": ["拉斐尔", "瑟琳娜"],
                        "action": "拉斐尔拿起手机贴近耳侧倾听，屏幕背对镜头不入画；末段两人双唇紧闭对视，瑟琳娜指节缓慢收紧衣角，呼吸微顿",
                        "quotes": [{"source_id": "S03", "speaker": "卢卡", "voice_type": "VO", "emotion": "平稳事务腔"}],
                        "sfx": "电话听筒微弱人声质感",
                    },
                ],
            }
        ],
        "notes": {"user_requirements": []},
    }


def run_sb(args_list: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SB_PY)] + args_list,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def extract_hard_codes(proc: subprocess.CompletedProcess) -> set[str]:
    txt = (proc.stderr or proc.stdout or "").strip()
    idx = txt.find("{")
    if idx < 0:
        return set()
    try:
        data = json.loads(txt[idx:])
    except ValueError:
        return set()
    return {item.get("code") for item in (data.get("hard") or []) if item.get("code")}


def build_mutations(base: dict) -> list[tuple[str, callable, str | None]]:
    cases = []

    def add(name: str, expected_code: str | None, fn):
        cases.append((name, fn, expected_code))

    # 0. 基线好样本（验证 3.8s <= 4.0s 单句不拆镜直接通过！）
    add("good_baseline_3_8s_voice", None, lambda d: None)

    # 1. 基础结构与时长门禁
    add("bad_empty_doc", "doc_empty", lambda d: d.update({"groups": []}))
    add("bad_one_shot_group", "group_too_few_shots", lambda d: d["groups"][0].update({"shots": d["groups"][0]["shots"][:1]}))
    add("bad_shot_over_4s", "shot_too_long", lambda d: d["groups"][0]["shots"][0].update({"seconds": 5}))
    add("bad_float_seconds", "non_integer_seconds", lambda d: d["groups"][0]["shots"][0].update({"seconds": 3.5}))
    add("bad_group_over_30s", "group_too_long", lambda d: d["groups"][0].update({
        "shots": [copy.deepcopy(d["groups"][0]["shots"][1]) | {"quotes": [], "action_refs": []} for _ in range(7)] + d["groups"][0]["shots"]
    }))
    add("bad_voice_over_4s", "voice_overflow", lambda d: (
        d["source_items"][0].update({"text": "Three years have already passed and yet you still ask me this exact question.", "seconds": 6.3}),
        d["groups"][0]["shots"][0]["quotes"][0].update({"text": "Three years have already passed and yet you still ask me this exact question."}),
    ))
    add("bad_missing_camera_angle", "camera_fields_missing", lambda d: d["groups"][0]["shots"][0].update({"angle": ""}))
    add("bad_placeholder_same", "station_placeholder", lambda d: d["groups"][0]["shots"][1].update({"action": "同上"}))
    add("bad_wide_shot_9_16", "forbidden_shot_scale", lambda d: d["groups"][0]["shots"][0].update({"scale": "大远景"}))
    add("bad_os_mouth_open", "os_mouth_unlocked", lambda d: d["groups"][0]["shots"][1].update({"action": "瑟琳娜嘴唇微张低声说话"}))
    add("bad_costume_invented", "costume_invented", lambda d: (
        d["assets"]["人物"].update({"拉斐尔": ""}),
        d["groups"][0]["shots"][0].update({"action": "拉斐尔穿着酒红色丝绒西装摘下腕表放在茶几"}),
    ))
    add("bad_screen_popup", "screen_popup_forbidden", lambda d: d["groups"][0]["shots"][1].update({"action": "画面出现全屏弹窗清晰显示短信文字"}))
    add("bad_route_unknown_pos", "route_bad_ref", lambda d: d["routes"][0].update({"waypoints": ["P99", "P1"]}))

    # 2. 新增 13 条 Seedance 2.5 与实战盲点门禁
    add("bad_N01_dialogue_missing", "dialogue_missing", lambda d: d["groups"][0]["shots"][1].update({"quotes": []}))
    add("bad_N01_dialogue_duplicated", "dialogue_duplicated", lambda d: d["groups"][0]["shots"][1].update({
        "action": "瑟琳娜双唇闭合站立不动看着对方",
        "quotes": [{"source_id": "S01", "speaker": "拉斐尔", "emotion": "低沉"}],
    }))
    add("bad_N02_action_missing", "action_missing", lambda d: d["groups"][0]["shots"][0].update({"action_refs": []}))
    add("bad_N03_character_before_entry", "character_before_entry", lambda d: d["groups"][0]["present"][1].update({"enter_shot": 2}))
    add("bad_N04_image_order_wrong_in_index_mode", "image_order_mismatch", lambda d: (
        d["params"].update({"素材引用模式": "index"}),
        d["groups"][0].update({
            "_manual_refs": True,
            "image_refs": [
                {"tag": "@图片1", "kind": "character", "name": "瑟琳娜", "asset_key": "瑟琳娜", "base_character": "瑟琳娜", "path": "b.png", "desc": "瑟琳娜"},
                {"tag": "@图片2", "kind": "character", "name": "拉斐尔", "asset_key": "拉斐尔", "base_character": "拉斐尔", "path": "a.png", "desc": "拉斐尔"},
            ],
            "audio_refs": [
                {"tag": "@音频1", "speaker": "拉斐尔", "voice_only": False, "path": "1.wav", "desc": "a"},
                {"tag": "@音频2", "speaker": "瑟琳娜", "voice_only": False, "path": "2.wav", "desc": "b"},
                {"tag": "@音频3", "speaker": "卢卡", "voice_only": True, "path": "3.wav", "desc": "c"},
            ],
        }),
    ))
    add("good_N04_any_order_name_mode", None, lambda d: d["groups"][0].update({
        "_manual_refs": True,
        "image_refs": [
            {"tag": "@瑟琳娜", "kind": "character", "name": "瑟琳娜", "asset_key": "瑟琳娜", "base_character": "瑟琳娜", "path": "b.png", "desc": "瑟琳娜"},
            {"tag": "@拉斐尔", "kind": "character", "name": "拉斐尔", "asset_key": "拉斐尔", "base_character": "拉斐尔", "path": "a.png", "desc": "拉斐尔"},
        ],
        "audio_refs": [
            {"tag": "@卢卡音色", "speaker": "卢卡", "voice_only": True, "path": "3.wav", "desc": "c"},
            {"tag": "@瑟琳娜音色", "speaker": "瑟琳娜", "voice_only": False, "path": "2.wav", "desc": "b"},
            {"tag": "@拉斐尔音色", "speaker": "拉斐尔", "voice_only": False, "path": "1.wav", "desc": "a"},
        ],
    }))
    add("bad_N05_internal_coord_leak", "direct_prompt_polluted", lambda d: d["groups"][0]["shots"][0].update({
        "action": "拉斐尔坐在坐标(0.65,0.56)摘下腕表放到茶几",
    }))
    add("bad_N05_group_meta_leak", "group_meta_leaked", lambda d: d["assets"].update({
        "角色外观锚点": {"瑟琳娜": "第1组前4镜外穿风衣，此后至全集末穿针织衫"},
        "人物": {"拉斐尔": d["assets"]["人物"]["拉斐尔"]},
    }))
    add("bad_N05_api_param_leak", "api_param_leaked", lambda d: d["groups"][0]["shots"][0].update({
        "composition": "9:16竖屏4K超清取景，拉斐尔占右侧",
    }))
    add("bad_N05_post_blackout_leak", "post_marker_leaked", lambda d: d["groups"][0]["shots"][2].update({
        "action": "两人双唇紧闭对视一秒后画面切黑进入THE END",
    }))
    add("bad_N06_bilingual_mixed_quote", "bilingual_mixed_quote", lambda d: d["groups"][0]["shots"][0]["quotes"][0].update({
        "text": "几点了？ What time is it?",
    }))
    add("bad_N06_quote_repeated_in_action", "quote_in_action_prose", lambda d: d["groups"][0]["shots"][0].update({
        "action": "拉斐尔摘表说“Three years”随后抬眼",
    }))
    add("bad_N07_crowd_no_composite_or_single", "crowd_needs_composite_scene", lambda d: (
        d["assets"]["人物"].update({f"长老{i}": "x.png" for i in range(1, 6)}),
        d["groups"][0]["present"].extend([
            {"name": f"长老{i}", "screen_side": "画面左侧", "posture": "坐", "facing": "朝右"} for i in range(1, 5)
        ]),
    ))
    add("bad_N08_horizontal_wide_in_9_16", "horizontal_wide_in_vertical", lambda d: d["groups"][0]["shots"][0].update({
        "composition": "整个会议室全景，全员同框坐在长桌两端",
    }))
    add("bad_N09_eye_glow_emotion", "extreme_emotion_eye_glow", lambda d: d["groups"][0]["shots"][0]["quotes"][0].update({
        "emotion": "极度震惊且狂热",
    }))
    add("bad_N10_speech_rate_tampered", "speech_rate_tampered", lambda d: d["source_items"][0].update({"rate": 4.6}))
    add("bad_N10_over_budget_unapproved", "over_budget_unapproved", lambda d: (
        d["cost"].update({"requires_user_decision": True}),
        d["meta"].update({"over_budget_approved": False}),
    ))
    add("bad_N11_flashback_with_scene_and_fx", "flashback_bound_scene", lambda d: d["groups"][0].update({"is_flashback": True}))
    add("bad_N12_vo_has_character_image", "vo_has_image_ref", lambda d: d["groups"][0].update({
        "_manual_refs": True,
        "image_refs": [
            {"tag": "@图片1", "kind": "character", "name": "卢卡", "asset_key": "卢卡", "base_character": "卢卡", "path": "luca.png", "desc": "卢卡"},
        ],
        "audio_refs": [
            {"tag": "@音频1", "speaker": "拉斐尔", "voice_only": False, "path": "1.wav", "desc": "a"},
            {"tag": "@音频2", "speaker": "瑟琳娜", "voice_only": False, "path": "2.wav", "desc": "b"},
            {"tag": "@音频3", "speaker": "卢卡", "voice_only": True, "path": "3.wav", "desc": "c"},
        ],
    }))
    add("bad_N12_duplicate_costume_twin", "duplicate_character_costume", lambda d: d["groups"][0].update({
        "_manual_refs": True,
        "image_refs": [
            {"tag": "@图片1", "kind": "character", "name": "拉斐尔", "asset_key": "拉斐尔", "base_character": "拉斐尔", "path": "a.png", "desc": "a"},
            {"tag": "@图片2", "kind": "character", "name": "瑟琳娜", "asset_key": "瑟琳娜", "base_character": "瑟琳娜", "path": "b.png", "desc": "b"},
            {"tag": "@图片3", "kind": "character", "name": "瑟琳娜-礼服", "asset_key": "瑟琳娜-礼服", "base_character": "瑟琳娜", "path": "b_dress.png", "desc": "b2"},
        ],
        "audio_refs": [
            {"tag": "@音频1", "speaker": "拉斐尔", "voice_only": False, "path": "1.wav", "desc": "a"},
            {"tag": "@音频2", "speaker": "瑟琳娜", "voice_only": False, "path": "2.wav", "desc": "b"},
            {"tag": "@音频3", "speaker": "卢卡", "voice_only": True, "path": "3.wav", "desc": "c"},
        ],
    }))
    add("bad_N12_multi_scene_in_single_group", "multi_scene_in_single_group", lambda d: d["groups"][0].update({
        "_manual_refs": True,
        "image_refs": [
            {"tag": "@图片1", "kind": "character", "name": "拉斐尔", "asset_key": "拉斐尔", "base_character": "拉斐尔", "path": "a.png", "desc": "a"},
            {"tag": "@图片2", "kind": "character", "name": "瑟琳娜", "asset_key": "瑟琳娜", "base_character": "瑟琳娜", "path": "b.png", "desc": "b"},
            {"tag": "@图片3", "kind": "scene", "name": "客厅", "path": "s1.png", "desc": "场景1"},
            {"tag": "@图片4", "kind": "scene", "name": "总裁办公室", "path": "s2.png", "desc": "场景2"},
        ],
        "audio_refs": [
            {"tag": "@音频1", "speaker": "拉斐尔", "voice_only": False, "path": "1.wav", "desc": "a"},
            {"tag": "@音频2", "speaker": "瑟琳娜", "voice_only": False, "path": "2.wav", "desc": "b"},
            {"tag": "@音频3", "speaker": "卢卡", "voice_only": True, "path": "3.wav", "desc": "c"},
        ],
    }))
    add("bad_N13_tail_clipped_speaking", "group_tail_clipped", lambda d: d["groups"][0]["shots"][2].update({"seconds": 2}))
    add("bad_N14_muddy_dark_lighting", "muddy_or_frozen_word", lambda d: d["groups"][0]["shots"][0].update({"lighting": "半边脸沉入浓重暗影，暗角压暗"}))
    add("bad_N14_frozen_statue_acting", "muddy_or_frozen_word", lambda d: d["groups"][0]["shots"][0].update({"action": "拉斐尔上身纹丝未动如同雕像看着左侧"}))
    add("bad_N15_props_state_missing", "props_state_missing", lambda d: d["groups"][0].update({"props_state": ""}))
    add("bad_N15_handoff_pos_teleported", "handoff_position_teleported", lambda d: (
        d["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay here.", "language": "en", "rate": 2.2, "seconds": 0.91}),
        d["groups"].append(copy.deepcopy(d["groups"][0]) | {
            "n": 2,
            "transition_note": "承接上组末态",
            "present": [
                {"name": "拉斐尔", "pos": "P2", "screen_side": "画面右侧", "posture": "深坐", "facing": "朝左", "holding": "无"},
                {"name": "瑟琳娜", "pos": "P2", "screen_side": "画面左侧", "posture": "站立", "facing": "朝右", "holding": "无"},
            ],
            "shots": [
                copy.deepcopy(d["groups"][0]["shots"][0]) | {"action_refs": [], "quotes": [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "平静"}]},
                copy.deepcopy(d["groups"][0]["shots"][2]) | {"action_refs": [], "quotes": []},
            ],
        }),
    ))
    add("bad_N15_handoff_side_flipped", "handoff_side_flipped", lambda d: (
        d["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay here.", "language": "en", "rate": 2.2, "seconds": 0.91}),
        d["groups"].append(copy.deepcopy(d["groups"][0]) | {
            "n": 2,
            "transition_note": "承接上组末态",
            "present": [
                {"name": "拉斐尔", "pos": "P1", "screen_side": "画面左侧", "posture": "深坐", "facing": "朝右", "holding": "无"},
                {"name": "瑟琳娜", "pos": "P2", "screen_side": "画面右侧", "posture": "站立", "facing": "朝左", "holding": "无"},
            ],
            "shots": [
                copy.deepcopy(d["groups"][0]["shots"][0]) | {"action_refs": [], "quotes": [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "平静"}]},
                copy.deepcopy(d["groups"][0]["shots"][2]) | {"action_refs": [], "quotes": []},
            ],
        }),
    ))
    add("bad_N16_rack_focus_closed_eye", "rack_focus_closed_eye_risk", lambda d: d["groups"][0]["shots"][0].update({
        "camera_move": "移焦：前景茶几腕表由实变虚，后方拉斐尔面部由虚变实",
        "action": "拉斐尔垂眸瞥了一眼腕表随后开口质问",
    }))
    add("bad_N16_vertical_ots_proximity_jump", "vertical_ots_proximity_jump", lambda d: d["groups"][0]["shots"][0].update({
        "scale": "特写",
        "angle": "平视微俯过肩机位",
        "composition": "右侧前景带拉斐尔肩颈虚化影，焦点锁在左侧瑟琳娜眉眼",
        "action": "瑟琳娜抬起下巴直视对方平稳开口",
    }))
    add("bad_N17_seam_medium_to_medium", "seam_medium_to_medium_jump", lambda d: (
        d["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay here.", "language": "en", "rate": 2.2, "seconds": 0.91}),
        d["groups"][0]["shots"][2].update({"scale": "中景"}),
        d["groups"].append(copy.deepcopy(d["groups"][0]) | {
            "n": 2,
            "transition_note": "两人保持原位对峙",
            "shots": [
                copy.deepcopy(d["groups"][0]["shots"][0]) | {"scale": "中景", "action": "开始时拉斐尔仍靠坐沙发原位", "action_refs": [], "quotes": [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "平静"}]},
                copy.deepcopy(d["groups"][0]["shots"][2]) | {"scale": "近景", "action_refs": [], "quotes": []},
            ],
        }),
    ))
    add("bad_N17_seam_missing_start_state", "seam_missing_start_state", lambda d: (
        d["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay here.", "language": "en", "rate": 2.2, "seconds": 0.91}),
        d["groups"].append(copy.deepcopy(d["groups"][0]) | {
            "n": 2,
            "transition_note": "两人保持原位对峙",
            "shots": [
                copy.deepcopy(d["groups"][0]["shots"][0]) | {"scale": "特写", "action": "拉斐尔突然伸手拍了一下茶几发问", "action_refs": [], "quotes": [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "平静"}]},
                copy.deepcopy(d["groups"][0]["shots"][2]) | {"action_refs": [], "quotes": []},
            ],
        }),
    ))
    add("bad_N17_same_scene_lighting_drift", "same_scene_lighting_drift", lambda d: (
        d["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay here.", "language": "en", "rate": 2.2, "seconds": 0.91}),
        d["groups"].append(copy.deepcopy(d["groups"][0]) | {
            "n": 2,
            "transition_note": "两人保持原位对峙",
            "lighting_base": "柔和自然室内光线",
            "shots": [
                copy.deepcopy(d["groups"][0]["shots"][0]) | {"scale": "特写", "action": "开始时拉斐尔仍在原位开口", "action_refs": [], "quotes": [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "平静"}]},
                copy.deepcopy(d["groups"][0]["shots"][2]) | {"action_refs": [], "quotes": []},
            ],
        }),
    ))
    add("bad_N17_same_scene_ambient_drift", "same_scene_ambient_drift", lambda d: (
        d["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay here.", "language": "en", "rate": 2.2, "seconds": 0.91}),
        d["groups"][0].update({"ambient_sound": "极轻窗外细雨白噪环境底音"}),
        d["groups"].append(copy.deepcopy(d["groups"][0]) | {
            "n": 2,
            "transition_note": "两人保持原位对峙",
            "ambient_sound": "完全静音无任何环境底音",
            "shots": [
                copy.deepcopy(d["groups"][0]["shots"][0]) | {"scale": "特写", "action": "开始时拉斐尔仍在原位开口", "action_refs": [], "quotes": [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "平静"}]},
                copy.deepcopy(d["groups"][0]["shots"][2]) | {"action_refs": [], "quotes": []},
            ],
        }),
    ))
    add("bad_N17_solo_closeup_missing_eyeline", "solo_closeup_missing_eyeline", lambda d: d["groups"][0]["shots"][0].update({
        "scale": "近景",
        "onscreen": ["拉斐尔"],
        "composition": "单人近景居中构图，焦点清晰锁住面部",
        "action": "拉斐尔神态平静开口说话",
    }))
    add("bad_N17_walk_with_long_speech", "walk_with_long_speech", lambda d: d["groups"][0]["shots"][0].update({
        "action": "拉斐尔大步穿过地毯走向门廊边走边质问对方",
    }))
    add("bad_N17_raw_violence_trigger", "raw_violence_trigger", lambda d: d["groups"][0]["shots"][0].update({
        "action": "拉斐尔上前暴打对方致其满脸是血",
    }))
    add("bad_invented_motif_prop", "motif_prop_invented", lambda d: d["visual_design"].update({"motif_prop": "黄金怀表 — 凭空编造"}))

    return cases


def main() -> int:
    from PIL import Image

    tmp_root = Path(tempfile.mkdtemp(prefix="sb-skill-tests-"))
    try:
        # 准备微型测试图片资产
        scene_p = tmp_root / "scene.png"
        char_a = tmp_root / "char_a.png"
        char_b = tmp_root / "char_b.png"
        Image.new("RGB", (640, 360), (40, 45, 55)).save(scene_p)
        Image.new("RGB", (400, 600), (80, 70, 70)).save(char_a)
        Image.new("RGB", (400, 600), (70, 80, 90)).save(char_b)

        base = make_baseline_doc(str(scene_p), str(char_a), str(char_b))
        cases = build_mutations(base)

        results = []
        for name, mut_fn, expected_code in cases:
            doc = copy.deepcopy(base)
            mut_fn(doc)
            wdir = tmp_root / name
            wdir.mkdir(parents=True, exist_ok=True)
            (wdir / "分镜.sb.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

            proc = run_sb(["build", "--dir", str(wdir)])
            codes = extract_hard_codes(proc)
            if expected_code is None:
                ok = (proc.returncode == 0) and (wdir / ".build_staging" / "分镜.md").is_file()
            else:
                ok = (proc.returncode == 1) and (expected_code in codes) and not (wdir / ".build_staging").exists()
            results.append({
                "case": name,
                "expected": expected_code or "PASS",
                "exit": proc.returncode,
                "hit_codes": sorted(codes),
                "ok": ok,
            })

        # 额外端到端测试：publish 审片防伪锁 + 局部返修保护锁
        good_dir = tmp_root / "good_baseline_3_8s_voice"
        out_dir = tmp_root / "published_v01"

        # 1) 无审片记录直接 publish -> 必须 exit 6 且不生成产出目录
        p_no_audit = run_sb(["publish", "--dir", str(good_dir), "--out", str(out_dir)])
        results.append({
            "case": "publish_blocks_without_audit",
            "expected": "EXIT_6",
            "exit": p_no_audit.returncode,
            "ok": p_no_audit.returncode == 6 and not out_dir.exists(),
        })

        # 2) 写入合法审片记录 -> publish 必须 exit 0 且生成完整直投产物（同时验证目标文件夹内已有其他文件绝不被误删）
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "用户原有文件.txt").write_text("keep-me", encoding="utf-8")
        manifest = json.loads((good_dir / ".build_staging" / "build_manifest.json").read_text(encoding="utf-8"))
        valid_audit = {
            "verdict": "PASS",
            "mode": "subagent",
            "round": 1,
            "sb_sha256": manifest["sb_sha256"],
            "reviewed_at": "2026-11-27T16:50:00+08:00",
            "summary": "全部8项核验通过。",
            "checks": [
                {"id": cid, "status": "PASS", "evidence": f"核对第1组镜1-3细节均符合 {cid} 标准。"}
                for cid in ("J-001", "J-002", "J-003", "J-004", "J-005", "A-001", "A-002", "A-003")
            ],
            "blocking_issues": [],
        }
        (good_dir / "审片记录.json").write_text(json.dumps(valid_audit, ensure_ascii=False, indent=2), encoding="utf-8")
        p_ok_pub = run_sb(["publish", "--dir", str(good_dir), "--out", str(out_dir)])
        md_body = (out_dir / "分镜.md").read_text(encoding="utf-8") if (out_dir / "分镜.md").is_file() else ""
        results.append({
            "case": "publish_succeeds_with_matching_audit",
            "expected": "EXIT_0",
            "exit": p_ok_pub.returncode,
            "ok": (
                p_ok_pub.returncode == 0
                and (out_dir / "分镜.md").is_file()
                and (out_dir / "用户原有文件.txt").is_file()
                and "【排除内容】" in md_body
                and "低频悬疑氛围铺底音" in md_body
                and "【参考素材职责】" in md_body
                and "@拉斐尔用于拉斐尔的五官" in md_body
                and "棚拍灰底与均匀柔光" in md_body
                and "（无BGM）" not in md_body
                and "背景音乐、BGM" in md_body
                and "@客厅用于客厅的空间布局" in md_body
                and "音色参考@拉斐尔音色" in md_body
                and "不采用图中无关人物" in md_body
                and "使用英语说：{Three years, and you still ask me every day.}" in md_body
                and "音效：<金属表扣轻碰茶几玻璃声>" in md_body
                and "人物直视镜头" in md_body
                and "凭空多出背包挎包杂物" in md_body
                and not (out_dir / "直投").exists()
                and not (out_dir / "审阅稿.md").exists()
                and not (out_dir / "检查结果.json").exists()
                and (out_dir / "调度图" / "客厅.png").is_file()
            ),
        })

        # 3) 审片后偷偷改动 1 个字 -> publish 必须因 SHA-256 失配 exit 6 拦截
        tampered = json.loads((good_dir / "分镜.sb.json").read_text(encoding="utf-8"))
        tampered["groups"][0]["goal"] += "。"
        (good_dir / "分镜.sb.json").write_text(json.dumps(tampered, ensure_ascii=False, indent=2), encoding="utf-8")
        p_tamper = run_sb(["publish", "--dir", str(good_dir), "--out", str(tmp_root / "pub_tampered")])
        results.append({
            "case": "publish_blocks_post_audit_tamper",
            "expected": "EXIT_6",
            "exit": p_tamper.returncode,
            "ok": p_tamper.returncode == 6 and not (tmp_root / "pub_tampered").exists(),
        })

        # 4) 局部返修保护锁测试：锁定第1组不动而只许改第2组时，改第1组必须 exit 1
        lock_base = tmp_root / "lock_base"
        lock_edit = tmp_root / "lock_edit"
        lock_base.mkdir()
        lock_edit.mkdir()
        d2 = copy.deepcopy(base)
        g2 = copy.deepcopy(d2["groups"][0])
        g2["n"] = 2
        d2["source_items"].append({"id": "S04", "speaker": "拉斐尔", "voice_type": "对白", "text": "Stay right here.", "language": "en", "rate": 2.2, "seconds": 1.36})
        g2["shots"][0]["action"] = "开始时拉斐尔仍在沙发原位，缓缓抬眼望向左侧开口"
        g2["shots"][0]["quotes"] = [{"source_id": "S04", "speaker": "拉斐尔", "emotion": "克制"}]
        g2["shots"][1]["quotes"] = []
        g2["shots"][2]["quotes"] = []
        d2["groups"].append(g2)
        d2["groups"][1]["transition_note"] = "两人维持原位对峙，木茶几上的金属腕表保持固定不动"
        (lock_base / "分镜.sb.json").write_text(json.dumps(d2, ensure_ascii=False, indent=2), encoding="utf-8")
        d2_mod = copy.deepcopy(d2)
        d2_mod["groups"][0]["goal"] = "偷偷改动了受保护的第1组生成目标文字内容"
        (lock_edit / "分镜.sb.json").write_text(json.dumps(d2_mod, ensure_ascii=False, indent=2), encoding="utf-8")
        p_lock = run_sb(["build", "--dir", str(lock_edit), "--lock-from", str(lock_base), "--editable-groups", "2"])
        results.append({
            "case": "partial_revision_lock_blocks_untouched_group",
            "expected": "partial_lock_violated",
            "exit": p_lock.returncode,
            "ok": p_lock.returncode == 1 and "partial_lock_violated" in extract_hard_codes(p_lock),
        })

        # 5) 对话框单张图 + 总资产目录 + 跨集承接上集末态端到端测试
        master_root = tmp_root / "master_assets"
        (master_root / "人物").mkdir(parents=True)
        shutil.copy2(char_a, master_root / "人物" / "拉斐尔.png")
        script_md = tmp_root / "ep02.md"
        script_md.write_text("# 第2集\n▷ 拉斐尔站在沙发旁看着她。\n拉斐尔：「Stay right here.」\n", encoding="utf-8")
        prep_out = tmp_root / "prep_ep02"
        p_prep = run_sb([
            "prepare",
            "--source", str(script_md),
            "--assets-root", str(master_root),
            "--scenes", f"维托里客厅={scene_p}",
            "--prev-episode", str(lock_base),
            "--out", str(prep_out),
        ])
        prep_doc = json.loads((prep_out / "分镜.sb.json").read_text(encoding="utf-8")) if (prep_out / "分镜.sb.json").is_file() else {}
        results.append({
            "case": "prepare_dialog_image_and_master_assets_and_prev_handoff",
            "expected": "EXIT_0",
            "exit": p_prep.returncode,
            "ok": (
                p_prep.returncode == 0
                and "拉斐尔" in (prep_doc.get("assets", {}).get("人物") or {})
                and "维托里客厅" in (prep_doc.get("assets", {}).get("场景") or {})
                and bool((prep_doc.get("notes") or {}).get("prev_episode_handoff"))
            ),
        })
        results.append({
            "case": "prepare_emits_schema_v3",
            "expected": "schema_version>=3.0",
            "exit": p_prep.returncode,
            "ok": p_prep.returncode == 0 and str((prep_doc.get("meta") or {}).get("schema_version") or "").startswith("3."),
        })

        # 6) AES-04（抿嘴与正文括号）与 AES-05（JOB 并发密度过载）软告警验证（不阻断 exit 0）
        soft_dir = tmp_root / "soft_aes_checks"
        soft_dir.mkdir(parents=True, exist_ok=True)
        d_soft = copy.deepcopy(base)
        d_soft["groups"][0]["shots"][0]["action"] = "拉斐尔摘下金属腕表轻放在茶几面上，突然抿嘴并（略带压迫感）推搡对方，瞳孔微缩，咬肌紧绷，喉结滚动，手指发抖"
        (soft_dir / "分镜.sb.json").write_text(json.dumps(d_soft, ensure_ascii=False, indent=2), encoding="utf-8")
        p_soft = run_sb(["build", "--dir", str(soft_dir)])
        soft_out = json.loads(p_soft.stdout) if p_soft.returncode == 0 else {}
        soft_codes = {w.get("code") for w in (soft_out.get("soft_warnings") or [])}
        results.append({
            "case": "aes_04_lip_press_soft_warning",
            "expected": "asian_lip_press_warning",
            "exit": p_soft.returncode,
            "ok": p_soft.returncode == 0 and "asian_lip_press_warning" in soft_codes,
        })
        results.append({
            "case": "aes_04_action_bracket_soft_warning",
            "expected": "action_channel_bracket_risk",
            "exit": p_soft.returncode,
            "ok": p_soft.returncode == 0 and "action_channel_bracket_risk" in soft_codes,
        })
        results.append({
            "case": "aes_05_job_density_soft_warning",
            "expected": "job_density_overload",
            "exit": p_soft.returncode,
            "ok": p_soft.returncode == 0 and "job_density_overload" in soft_codes,
        })

        # 7) v2.0 内核重构专项验证（三拍表演、vocal_delivery、单镜方位锁、防瞬移、旧版向后兼容）
        v2_ok_dir = tmp_root / "v2_ok"
        v2_ok_dir.mkdir(parents=True, exist_ok=True)
        d_v2 = copy.deepcopy(base)
        d_v2["meta"]["schema_version"] = "2.0"
        for g in d_v2["groups"]:
            for idx_p, ent in enumerate(g.get("present") or []):
                if not ent.get("screen_side"):
                    ent["screen_side"] = "画面左侧" if idx_p % 2 == 0 else "画面右侧"
                if not ent.get("facing"):
                    ent["facing"] = "面向右" if idx_p % 2 == 0 else "面向左"
            for idx_p, ent in enumerate(g.get("end_present") or []):
                if not ent.get("screen_side"):
                    ent["screen_side"] = "画面左侧" if idx_p % 2 == 0 else "画面右侧"
                if not ent.get("facing"):
                    ent["facing"] = "面向右" if idx_p % 2 == 0 else "面向左"
            for s in g["shots"]:
                if s.get("quotes"):
                    s["pre_beat"] = "停顿0.3秒压住微震，喉头轻吞后抬眸"
                    s["residue"] = "尾音落下眼神滞留半拍，呼吸慢沉"
                    for q in s["quotes"]:
                        q["vocal_delivery"] = "压低嗓音带一丝嘶哑、语速先慢后急"
                if any("过肩" in str(s.get(k) or "") for k in ("scale", "angle", "composition")):
                    s["staging"] = "前景虚化侧肩背，中景画面右侧瑟琳娜面向左"
        (v2_ok_dir / "分镜.sb.json").write_text(json.dumps(d_v2, ensure_ascii=False, indent=2), encoding="utf-8")
        p_v2_ok = run_sb(["build", "--dir", str(v2_ok_dir)])
        v2_md = (v2_ok_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_v2_ok.returncode == 0 else ""
        results.append({
            "case": "v2_renders_three_beats_vocal_and_shot_staging",
            "expected": "EXIT_0",
            "exit": p_v2_ok.returncode,
            "ok": (
                p_v2_ok.returncode == 0
                and "压低嗓音带一丝嘶哑" in v2_md
                and "停顿0.3秒压住微震" in v2_md
                and "尾音落下眼神滞留半拍" in v2_md
                and "画面左侧" in v2_md
            ),
        })

        v2_bad_dir = tmp_root / "v2_bad_perf"
        v2_bad_dir.mkdir(parents=True, exist_ok=True)
        d_v2_bad = copy.deepcopy(d_v2)
        for s in d_v2_bad["groups"][0]["shots"]:
            if s.get("quotes"):
                s.pop("pre_beat", None)
                s.pop("residue", None)
                s["quotes"][0]["vocal_delivery"] = ""
                s["quotes"][0]["text"] = "[冷笑] Stay right here."
                break
        (v2_bad_dir / "分镜.sb.json").write_text(json.dumps(d_v2_bad, ensure_ascii=False, indent=2), encoding="utf-8")
        p_v2_bad = run_sb(["build", "--dir", str(v2_bad_dir)])
        v2_bad_err = (p_v2_bad.stderr or "") + (p_v2_bad.stdout or "")
        results.append({
            "case": "v2_blocks_missing_vocal_and_beats_and_quote_brackets",
            "expected": "EXIT_1_N18",
            "exit": p_v2_bad.returncode,
            "ok": (
                p_v2_bad.returncode != 0
                and "vocal_delivery_missing" in v2_bad_err
                and "acting_beats_missing" in v2_bad_err
                and "quote_inline_stage_tag" in v2_bad_err
            ),
        })

        v2_tp_dir = tmp_root / "v2_bad_teleport"
        v2_tp_dir.mkdir(parents=True, exist_ok=True)
        d_v2_tp = copy.deepcopy(d_v2)
        if not d_v2_tp["groups"][0].get("end_present"):
            d_v2_tp["groups"][0]["end_present"] = copy.deepcopy(d_v2_tp["groups"][0]["present"])
        d_v2_tp["groups"][0]["end_present"][0]["screen_side"] = "画面左侧"
        for s in d_v2_tp["groups"][0]["shots"]:
            s["action"] = "拉斐尔手指轻敲桌面边缘"
            s["pre_beat"] = "喉头微动"
        (v2_tp_dir / "分镜.sb.json").write_text(json.dumps(d_v2_tp, ensure_ascii=False, indent=2), encoding="utf-8")
        p_v2_tp = run_sb(["build", "--dir", str(v2_tp_dir)])
        v2_tp_err = (p_v2_tp.stderr or "") + (p_v2_tp.stdout or "")
        results.append({
            "case": "v2_blocks_teleport_without_motion",
            "expected": "EXIT_1_N19",
            "exit": p_v2_tp.returncode,
            "ok": p_v2_tp.returncode != 0 and "teleport_without_motion" in v2_tp_err,
        })

        v1_compat_dir = tmp_root / "v1_compat"
        v1_compat_dir.mkdir(parents=True, exist_ok=True)
        d_v1 = copy.deepcopy(base)
        d_v1["meta"].pop("schema_version", None)
        (v1_compat_dir / "分镜.sb.json").write_text(json.dumps(d_v1, ensure_ascii=False, indent=2), encoding="utf-8")
        p_v1 = run_sb(["build", "--dir", str(v1_compat_dir)])
        results.append({
            "case": "v1_backward_compat_soft_warnings_only",
            "expected": "EXIT_0",
            "exit": p_v1.returncode,
            "ok": p_v1.returncode == 0,
        })

        # 8) v3.0 专项硬门与双版本输出回归测试（N-20~N-23 + --dual-variant）
        d_v3 = copy.deepcopy(d_v2)
        d_v3["meta"]["schema_version"] = "3.0"
        d_v3["groups"][0]["shots"][0]["camera_move"] = "极缓微推"
        d_v3["groups"][0]["shots"][1]["camera_move"] = "手持呼吸微晃"
        d_v3["groups"][0]["shots"][2]["camera_move"] = "固定"

        # 8.1 正文防御否定词硬门
        v3_neg_dir = tmp_root / "v3_bad_neg"
        v3_neg_dir.mkdir(parents=True, exist_ok=True)
        d_neg = copy.deepcopy(d_v3)
        d_neg["groups"][0]["shots"][0]["action"] = "拉斐尔手指轻敲茶几边沿，不要转头看镜头"
        (v3_neg_dir / "分镜.sb.json").write_text(json.dumps(d_neg, ensure_ascii=False, indent=2), encoding="utf-8")
        p_neg = run_sb(["build", "--dir", str(v3_neg_dir)])
        results.append({
            "case": "v3_blocks_defensive_negative_in_prose",
            "expected": "defensive_negative_in_prose",
            "exit": p_neg.returncode,
            "ok": p_neg.returncode == 1 and "defensive_negative_in_prose" in extract_hard_codes(p_neg),
        })

        # 8.2 反比喻硬门
        v3_meta_dir = tmp_root / "v3_bad_metaphor"
        v3_meta_dir.mkdir(parents=True, exist_ok=True)
        d_meta = copy.deepcopy(d_v3)
        d_meta["groups"][0]["shots"][0]["pre_beat"] = "眼神仿佛冰刃一般扫过茶几"
        (v3_meta_dir / "分镜.sb.json").write_text(json.dumps(d_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        p_meta = run_sb(["build", "--dir", str(v3_meta_dir)])
        results.append({
            "case": "v3_blocks_metaphor_in_prose",
            "expected": "metaphor_in_prose",
            "exit": p_meta.returncode,
            "ok": p_meta.returncode == 1 and "metaphor_in_prose" in extract_hard_codes(p_meta),
        })

        # 8.3 反眼色硬门
        v3_eye_dir = tmp_root / "v3_bad_eye_color"
        v3_eye_dir.mkdir(parents=True, exist_ok=True)
        d_eye = copy.deepcopy(d_v3)
        d_eye["groups"][0]["shots"][0]["pre_beat"] = "蓝色瞳孔微缩，视线落向画右"
        (v3_eye_dir / "分镜.sb.json").write_text(json.dumps(d_eye, ensure_ascii=False, indent=2), encoding="utf-8")
        p_eye = run_sb(["build", "--dir", str(v3_eye_dir)])
        results.append({
            "case": "v3_blocks_eye_color_in_prose",
            "expected": "eye_color_in_prose",
            "exit": p_eye.returncode,
            "ok": p_eye.returncode == 1 and "eye_color_in_prose" in extract_hard_codes(p_eye),
        })

        # 8.4 即梦高危年龄词防拒稿硬门
        v3_age_dir = tmp_root / "v3_bad_age"
        v3_age_dir.mkdir(parents=True, exist_ok=True)
        d_age = copy.deepcopy(d_v3)
        d_age["groups"][0]["shots"][0]["action"] = "young boy抬手放下腕表在茶几中央"
        (v3_age_dir / "分镜.sb.json").write_text(json.dumps(d_age, ensure_ascii=False, indent=2), encoding="utf-8")
        p_age = run_sb(["build", "--dir", str(v3_age_dir)])
        results.append({
            "case": "v3_blocks_age_filter_risk_en",
            "expected": "age_filter_risk",
            "exit": p_age.returncode,
            "ok": p_age.returncode == 1 and "age_filter_risk" in extract_hard_codes(p_age),
        })

        # 8.5 裸写抽象情绪词硬门
        v3_emo_dir = tmp_root / "v3_bad_abstract_emo"
        v3_emo_dir.mkdir(parents=True, exist_ok=True)
        d_emo = copy.deepcopy(d_v3)
        d_emo["groups"][0]["shots"][0]["action"] = "拉斐尔非常愤怒地把金属腕表放到茶几面上"
        (v3_emo_dir / "分镜.sb.json").write_text(json.dumps(d_emo, ensure_ascii=False, indent=2), encoding="utf-8")
        p_emo = run_sb(["build", "--dir", str(v3_emo_dir)])
        results.append({
            "case": "v3_blocks_abstract_emotion_bare",
            "expected": "abstract_emotion_bare",
            "exit": p_emo.returncode,
            "ok": p_emo.returncode == 1 and "abstract_emotion_bare" in extract_hard_codes(p_emo),
        })

        # 8.6 连续 3 镜固定镜头硬门（v3 生效）
        v3_static_dir = tmp_root / "v3_bad_static"
        v3_static_dir.mkdir(parents=True, exist_ok=True)
        d_st = copy.deepcopy(d_v3)
        for s in d_st["groups"][0]["shots"]:
            s["camera_move"] = "固定"
        (v3_static_dir / "分镜.sb.json").write_text(json.dumps(d_st, ensure_ascii=False, indent=2), encoding="utf-8")
        p_st = run_sb(["build", "--dir", str(v3_static_dir)])
        results.append({
            "case": "v3_blocks_consecutive_static_shots",
            "expected": "consecutive_static_shots_exceeded",
            "exit": p_st.returncode,
            "ok": p_st.returncode == 1 and "consecutive_static_shots_exceeded" in extract_hard_codes(p_st),
        })

        # 8.7 --dual-variant 双版本渲染验证（同时输出时间码版与无时间码状态链版）
        v3_dual_dir = tmp_root / "v3_dual_ok"
        v3_dual_dir.mkdir(parents=True, exist_ok=True)
        (v3_dual_dir / "分镜.sb.json").write_text(json.dumps(d_v3, ensure_ascii=False, indent=2), encoding="utf-8")
        p_dual = run_sb(["build", "--dir", str(v3_dual_dir), "--dual-variant"])
        dual_md = (v3_dual_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_dual.returncode == 0 else ""
        results.append({
            "case": "v3_dual_variant_renders_state_chain",
            "expected": "EXIT_0_DUAL",
            "exit": p_dual.returncode,
            "ok": (
                p_dual.returncode == 0
                and "无时间码状态链版" in dual_md
                and "起始：" in dual_md
                and "演进：" in dual_md
                and "末态：" in dual_md
                and "【排除内容】" in dual_md
            ),
        })

        # 8.8 v3.1 单镜重复光影套话自动减噪（保留特写材质光，剔除整组重复面部骨相套话）
        v31_denoise_dir = tmp_root / "v31_denoise"
        v31_denoise_dir.mkdir(parents=True, exist_ok=True)
        d_dn = copy.deepcopy(d_v3)
        d_dn["groups"][0]["lighting_base"] = "远端落地窗明亮白昼自然天光与顶槽柔光漫反射"
        d_dn["groups"][0]["shots"][0]["lighting"] = "远端落地窗明亮自然天光与顶槽柔光均匀塑造人物立体骨相，面部受光通透、眼神光清亮"
        d_dn["groups"][0]["shots"][1]["lighting"] = "自然天光映亮白瓷杯银边材质光泽"
        d_dn["meta"]["acting_manual_path"] = "C:/demo/acting_manual.md"
        d_dn["character_acting"] = {"主角": {"intent": "拿回控制权", "rhythm": "先低后重", "avoid": "不站桩"}}
        (v31_denoise_dir / "分镜.sb.json").write_text(json.dumps(d_dn, ensure_ascii=False, indent=2), encoding="utf-8")
        p_dn = run_sb(["build", "--dir", str(v31_denoise_dir)])
        dn_md = (v31_denoise_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_dn.returncode == 0 else ""
        dn_pkt = (v31_denoise_dir / ".build_staging" / "审片焦点包.md").read_text(encoding="utf-8") if p_dn.returncode == 0 else ""
        results.append({
            "case": "v31_shot_lighting_denoise_and_acting_packet",
            "expected": "EXIT_0_DENOISE",
            "exit": p_dn.returncode,
            "ok": (
                p_dn.returncode == 0
                and "均匀塑造人物立体骨相" not in dn_md
                and "白瓷杯银边材质光泽" in dn_md
                and "本集全员演技设定" in dn_pkt
                and "acting_manual.md" in dn_pkt
            ),
        })

        # 8.9 v3.1 prepare 支持 --acting-manual 并为所有开口角色预建 character_acting 槽位
        v31_prep_dir = tmp_root / "v31_prep"
        manual_f = tmp_root / "人物表演手册.md"
        manual_f.write_text("# 人物表演手册\n", encoding="utf-8")
        mini_script = tmp_root / "ep01.md"
        mini_script.write_text("第1集\n1-1 日 内 宴会厅\n女宾客：Since when?\n夏洛特：Take it off.\n", encoding="utf-8")
        p_prep31 = run_sb([
            "prepare",
            "--source", str(mini_script),
            "--acting-manual", str(manual_f),
            "--out", str(v31_prep_dir),
            "--overwrite",
        ])
        prep31_doc = json.loads((v31_prep_dir / "分镜.sb.json").read_text(encoding="utf-8")) if p_prep31.returncode == 0 else {}
        results.append({
            "case": "v31_prepare_acting_manual_and_character_slots",
            "expected": "EXIT_0_PREP31",
            "exit": p_prep31.returncode,
            "ok": (
                p_prep31.returncode == 0
                and str(manual_f.resolve()) == prep31_doc.get("meta", {}).get("acting_manual_path")
                and "女宾客" in (prep31_doc.get("character_acting") or {})
                and "夏洛特" in (prep31_doc.get("character_acting") or {})
            ),
        })

        # 8.10 v3.2 单镜站位减噪：组头锚定全组，静止人物不再逐镜重述（单人镜减噪）
        v32_dedup_dir = tmp_root / "v32_dedup"
        v32_dedup_dir.mkdir(parents=True, exist_ok=True)
        d_dd = copy.deepcopy(d_v3)
        d_dd["meta"]["schema_version"] = "3.2"
        d_dd["groups"][0]["present"][0]["screen_side"] = "画面右侧"
        d_dd["groups"][0]["present"][1]["screen_side"] = "画面左侧"
        if d_dd["groups"][0].get("end_present"):
            d_dd["groups"][0]["end_present"][0]["screen_side"] = "画面右侧"
            d_dd["groups"][0]["end_present"][1]["screen_side"] = "画面左侧"
        d_dd["groups"][0]["camera_lock"] = "机位固定在客厅入口内侧齐胸高度，不越轴"
        d_dd["character_acting"] = {
            "拉斐尔": {"intent": "拿回控制权", "rhythm": "先低后重", "avoid": "不站桩",
                       "listen": "下颌微绷、指节轻叩扶手一下即停"},
            "瑟琳娜": {"intent": "守住秘密", "rhythm": "快而飘", "avoid": "不哭",
                       "listen": "眼神先闪开再慢慢抬回、喉头轻吞"},
        }
        for s in d_dd["groups"][0]["shots"]:
            s["pre_beat"] = "视线先落向茶几腕表再抬起"
            s["perceive"] = "听到对方话锋一顿，眼睫轻颤确认后压下呼吸"
            s["residue"] = "视线停在对方眼睛上没收走"
        d_dd["groups"][0]["shots"][1]["onscreen"] = [
            (d_dd["groups"][0]["shots"][1].get("quotes") or [{}])[0].get("speaker") or "拉斐尔"
        ]
        (v32_dedup_dir / "分镜.sb.json").write_text(json.dumps(d_dd, ensure_ascii=False, indent=2), encoding="utf-8")
        p_dd = run_sb(["build", "--dir", str(v32_dedup_dir)])
        dd_md = (v32_dedup_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_dd.returncode == 0 else ""
        sh2 = dd_md[dd_md.find("4-8秒"):dd_md.find("8-12秒")] if p_dd.returncode == 0 and "4-8秒" in dd_md else ""
        results.append({
            "case": "v32_staging_dedupe_and_perceive",
            "expected": "EXIT_0_DEDUPE",
            "exit": p_dd.returncode,
            "ok": (
                p_dd.returncode == 0
                and "画面右侧拉斐尔" in dd_md
                and "画面左侧瑟琳娜" in dd_md
                and "画面右侧拉斐尔" not in sh2
                and "画面左侧瑟琳娜" not in sh2
                and "听到对方话锋一顿" in sh2
            ),
        })

        # 8.11 v3.2 听者差异化：未开口听者按 character_acting.listen 渲染，不再共用模板
        v32_listen_dir = tmp_root / "v32_listen"
        v32_listen_dir.mkdir(parents=True, exist_ok=True)
        d_ls = copy.deepcopy(d_dd)
        d_ls["character_acting"]["瑟琳娜"]["listen"] = ""
        (v32_listen_dir / "分镜.sb.json").write_text(json.dumps(d_ls, ensure_ascii=False, indent=2), encoding="utf-8")
        p_ls = run_sb(["build", "--dir", str(v32_listen_dir)])
        ls_err = extract_hard_codes(p_ls)
        results.append({
            "case": "v32_listener_reaction_required",
            "expected": "listener_reaction_missing",
            "exit": p_ls.returncode,
            "ok": p_ls.returncode == 1 and "listener_reaction_missing" in ls_err,
        })

        # 8.12 v3.2 感知段必填：缺 perceive 时判 hard
        v32_per_dir = tmp_root / "v32_perceive"
        v32_per_dir.mkdir(parents=True, exist_ok=True)
        d_pe = copy.deepcopy(d_dd)
        for s in d_pe["groups"][0]["shots"]:
            s.pop("perceive", None)
        (v32_per_dir / "分镜.sb.json").write_text(json.dumps(d_pe, ensure_ascii=False, indent=2), encoding="utf-8")
        p_pe = run_sb(["build", "--dir", str(v32_per_dir)])
        pe_err = extract_hard_codes(p_pe)
        results.append({
            "case": "v32_perceive_beat_required",
            "expected": "perceive_beat_missing",
            "exit": p_pe.returncode,
            "ok": p_pe.returncode == 1 and "perceive_beat_missing" in pe_err,
        })

        # 8.13 v3.2 机位侧自动推导：换侧后画面左右随之翻转，且 camera_lock 不得手写画面左右
        v32_side_dir = tmp_root / "v32_side"
        v32_side_dir.mkdir(parents=True, exist_ok=True)
        d_sd = copy.deepcopy(d_dd)
        d_sd["groups"][0]["camera_side"] = "B"
        d_sd["groups"][0]["camera_lock"] = "机位固定在客厅入口内侧齐胸高度，全组取 B 侧不越轴"
        (v32_side_dir / "分镜.sb.json").write_text(json.dumps(d_sd, ensure_ascii=False, indent=2), encoding="utf-8")
        p_sd = run_sb(["build", "--dir", str(v32_side_dir)])
        sd_md = (v32_side_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_sd.returncode == 0 else ""
        results.append({
            "case": "v32_camera_side_derives_screen_side",
            "expected": "EXIT_0_SIDE_FLIP",
            "exit": p_sd.returncode,
            "ok": p_sd.returncode == 0 and "画面左侧拉斐尔" in sd_md and "画面右侧瑟琳娜" in sd_md,
        })

        # 8.14 v3.2 camera_side 与 camera_lock 手写方位冲突时判 hard
        v32_conf_dir = tmp_root / "v32_conflict"
        v32_conf_dir.mkdir(parents=True, exist_ok=True)
        d_cf = copy.deepcopy(d_dd)
        d_cf["groups"][0]["camera_side"] = "B"
        d_cf["groups"][0]["camera_lock"] = "机位固定在客厅入口内侧，画面左为瑟琳娜、画面右为拉斐尔"
        (v32_conf_dir / "分镜.sb.json").write_text(json.dumps(d_cf, ensure_ascii=False, indent=2), encoding="utf-8")
        p_cf = run_sb(["build", "--dir", str(v32_conf_dir)])
        cf_err = extract_hard_codes(p_cf)
        results.append({
            "case": "v32_axis_prose_conflict_blocked",
            "expected": "axis_lock_prose_conflicts",
            "exit": p_cf.returncode,
            "ok": p_cf.returncode == 1 and "axis_lock_prose_conflicts" in cf_err,
        })

        # 8.15 v3.2 物理雾双检 / 软化预算 / 纵深堆叠
        v32_fog_dir = tmp_root / "v32_fog"
        v32_fog_dir.mkdir(parents=True, exist_ok=True)
        d_fg = copy.deepcopy(d_dd)
        d_fg["groups"][0]["shots"][0]["lighting"] = "无介质环境中一道斜射体积光束横切画面，同时明显胶片颗粒与暖调光晕与柔焦扩散"
        (v32_fog_dir / "分镜.sb.json").write_text(json.dumps(d_fg, ensure_ascii=False, indent=2), encoding="utf-8")
        p_fg = run_sb(["build", "--dir", str(v32_fog_dir)])
        fg_err = extract_hard_codes(p_fg)
        results.append({
            "case": "v32_volumetric_medium_guard",
            "expected": "volumetric_without_medium",
            "exit": p_fg.returncode,
            "ok": p_fg.returncode == 1 and "volumetric_without_medium" in fg_err,
        })

        # 8.16 v3.3 onscreen 显式硬门：3.3 文档缺 onscreen 判 onscreen_missing
        v33_miss_dir = tmp_root / "v33_onscreen_miss"
        v33_miss_dir.mkdir(parents=True, exist_ok=True)
        d_33m = copy.deepcopy(d_dd)
        d_33m["meta"]["schema_version"] = "3.3"
        for s in d_33m["groups"][0]["shots"]:
            s.pop("onscreen", None)
        (v33_miss_dir / "分镜.sb.json").write_text(json.dumps(d_33m, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33m = run_sb(["build", "--dir", str(v33_miss_dir)])
        err_33m = extract_hard_codes(p_33m)
        results.append({
            "case": "v33_onscreen_required_hard",
            "expected": "onscreen_missing",
            "exit": p_33m.returncode,
            "ok": p_33m.returncode == 1 and "onscreen_missing" in err_33m,
        })

        # 8.17 v3.3 单人开口镜 onscreen=["拉斐尔"] 绝不泄露未出镜听者瑟琳娜
        v33_solo_dir = tmp_root / "v33_solo_onscreen"
        v33_solo_dir.mkdir(parents=True, exist_ok=True)
        d_33s = copy.deepcopy(d_dd)
        d_33s["meta"]["schema_version"] = "3.3"
        for g_idx, g in enumerate(d_33s["groups"]):
            for idx, s in enumerate(g.get("shots") or []):
                if g_idx == 0 and idx == 0:
                    s["onscreen"] = ["拉斐尔"]
                elif s.get("quotes"):
                    spks = list(dict.fromkeys(q.get("speaker") for q in s["quotes"] if q.get("speaker") and q.get("voice_type", "对白") == "对白"))
                    s["onscreen"] = spks or [str(e.get("name")) for e in (g.get("present") or []) if e.get("name")]
                else:
                    s["onscreen"] = [str(e.get("name")) for e in (g.get("present") or []) if e.get("name")]
        (v33_solo_dir / "分镜.sb.json").write_text(json.dumps(d_33s, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33s = run_sb(["build", "--dir", str(v33_solo_dir)])
        md_33s = (v33_solo_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_33s.returncode == 0 else ""
        sh1_33s = md_33s[md_33s.find("0-4秒"):md_33s.find("4-8秒")] if p_33s.returncode == 0 and "0-4秒" in md_33s else ""
        results.append({
            "case": "v33_single_onscreen_no_listener_leak",
            "expected": "EXIT_0_NO_LEAK",
            "exit": p_33s.returncode,
            "ok": p_33s.returncode == 0 and "未开口人物" not in sh1_33s and "瑟琳娜听人说话时" not in sh1_33s,
        })

        # 8.18 v3.3 Bug1 回归：OS 内心独白绝不误触发未开口听者反应
        v33_os_dir = tmp_root / "v33_os_no_listener"
        v33_os_dir.mkdir(parents=True, exist_ok=True)
        d_33o = copy.deepcopy(d_33s)
        d_33o["groups"][0]["shots"][0]["onscreen"] = ["拉斐尔", "瑟琳娜"]
        d_33o["groups"][0]["shots"][0]["quotes"][0]["voice_type"] = "OS"
        d_33o["groups"][0]["shots"][0]["action"] = "拉斐尔双唇闭合，指尖轻压桌面腕表，视线缓慢移向画左"
        (v33_os_dir / "分镜.sb.json").write_text(json.dumps(d_33o, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33o = run_sb(["build", "--dir", str(v33_os_dir)])
        md_33o = (v33_os_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_33o.returncode == 0 else ""
        sh1_33o = md_33o[md_33o.find("0-4秒"):md_33o.find("4-8秒")] if p_33o.returncode == 0 and "0-4秒" in md_33o else ""
        results.append({
            "case": "v33_voiceover_no_listener_reaction",
            "expected": "EXIT_0_NO_OS_LISTENER",
            "exit": p_33o.returncode,
            "ok": p_33o.returncode == 0 and "未开口人物" not in sh1_33o,
        })

        # 8.19 v3.3 Bug2 回归：camera_side=B 时，组头锚定与组首镜单镜锚方位完全一致（自动翻转）
        v33_cb_dir = tmp_root / "v33_cam_b_sync"
        v33_cb_dir.mkdir(parents=True, exist_ok=True)
        d_33b = copy.deepcopy(d_33s)
        d_33b["groups"][0]["camera_side"] = "B"
        d_33b["groups"][0]["camera_lock"] = "机位固定在客厅入口内侧齐胸高度，全组取 B 侧不越轴"
        d_33b["groups"][0]["shots"][0]["onscreen"] = ["拉斐尔", "瑟琳娜"]
        for e in d_33b["groups"][0]["present"]:
            e["screen_side"] = ""
        (v33_cb_dir / "分镜.sb.json").write_text(json.dumps(d_33b, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33b = run_sb(["build", "--dir", str(v33_cb_dir)])
        md_33b = (v33_cb_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_33b.returncode == 0 else ""
        sh1_33b = md_33b[md_33b.find("0-4秒"):md_33b.find("4-8秒")] if p_33b.returncode == 0 and "0-4秒" in md_33b else ""
        results.append({
            "case": "v33_camera_side_b_consistent_first_shot",
            "expected": "EXIT_0_CAM_B_SYNC",
            "exit": p_33b.returncode,
            "ok": p_33b.returncode == 0 and "画面左侧拉斐尔" in sh1_33b and "画面右侧瑟琳娜" in sh1_33b,
        })

        # 8.20 v3.3 纯道具/空镜 onscreen=[] 允许通过且不误塞人物方位
        v33_prop_dir = tmp_root / "v33_empty_onscreen"
        v33_prop_dir.mkdir(parents=True, exist_ok=True)
        d_33p = copy.deepcopy(d_33s)
        d_33p["groups"][0]["shots"][-1]["onscreen"] = []
        (v33_prop_dir / "分镜.sb.json").write_text(json.dumps(d_33p, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33p = run_sb(["build", "--dir", str(v33_prop_dir)])
        results.append({
            "case": "v33_empty_onscreen_prop_shot_allowed",
            "expected": "EXIT_0_EMPTY_ONSCREEN",
            "exit": p_33p.returncode,
            "ok": p_33p.returncode == 0,
        })

        # 8.21 v3.3.1 未开 camera_side 时，手写 screen_side 绝对不被坐标均值覆盖（根治第6集夏洛特被篡改成画面左侧）
        v331_noov_dir = tmp_root / "v331_no_override"
        v331_noov_dir.mkdir(parents=True, exist_ok=True)
        d_331n = copy.deepcopy(d_33s)
        d_331n["groups"][0].pop("camera_side", None)
        d_331n["groups"][0]["present"][0]["screen_side"] = "画面左侧"
        d_331n["groups"][0]["present"][1]["screen_side"] = "画面右侧"
        if d_331n["groups"][0].get("end_present"):
            d_331n["groups"][0]["end_present"][0]["screen_side"] = "画面左侧"
            d_331n["groups"][0]["end_present"][1]["screen_side"] = "画面右侧"
        (v331_noov_dir / "分镜.sb.json").write_text(json.dumps(d_331n, ensure_ascii=False, indent=2), encoding="utf-8")
        p_331n = run_sb(["build", "--dir", str(v331_noov_dir)])
        md_331n = (v331_noov_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_331n.returncode == 0 else ""
        results.append({
            "case": "v331_explicit_screen_side_not_overridden",
            "expected": "EXIT_0_KEEP_EXPLICIT",
            "exit": p_331n.returncode,
            "ok": p_331n.returncode == 0 and "画面左侧拉斐尔" in md_331n and "拉斐尔（" in md_331n,
        })

        # 8.22 v3.3.1 组头同一角色左右自相矛盾拦截（如 screen_side=画面左侧 + anchor=大厅中右）
        v331_contra_dir = tmp_root / "v331_contradiction"
        v331_contra_dir.mkdir(parents=True, exist_ok=True)
        d_331c = copy.deepcopy(d_33s)
        d_331c["groups"][0]["present"][0]["screen_side"] = "画面左侧"
        d_331c["groups"][0]["present"][0]["anchor"] = "大厅中右电梯口外"
        (v331_contra_dir / "分镜.sb.json").write_text(json.dumps(d_331c, ensure_ascii=False, indent=2), encoding="utf-8")
        p_331c = run_sb(["build", "--dir", str(v331_contra_dir)])
        err_331c = extract_hard_codes(p_331c)
        results.append({
            "case": "v331_spatial_self_contradiction_blocked",
            "expected": "spatial_self_contradiction",
            "exit": p_331c.returncode,
            "ok": p_331c.returncode == 1 and "spatial_self_contradiction" in err_331c,
        })

        # 8.23 v3.3.1 多人同框镜（>=2人）即使非首镜也自动保留画面左右占位锚，绝不减噪删掉
        v331_multi_dir = tmp_root / "v331_multi_keep"
        v331_multi_dir.mkdir(parents=True, exist_ok=True)
        d_331m = copy.deepcopy(d_33s)
        d_331m["groups"][0]["shots"][1]["onscreen"] = ["拉斐尔", "瑟琳娜"]
        d_331m["groups"][0]["shots"][1].pop("staging", None)
        (v331_multi_dir / "分镜.sb.json").write_text(json.dumps(d_331m, ensure_ascii=False, indent=2), encoding="utf-8")
        p_331m = run_sb(["build", "--dir", str(v331_multi_dir)])
        md_331m = (v331_multi_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_331m.returncode == 0 else ""
        sh2_331m = md_331m[md_331m.find("4-8秒"):md_331m.find("8-12秒")] if p_331m.returncode == 0 and "4-8秒" in md_331m else ""
        results.append({
            "case": "v331_multi_onscreen_keeps_lr_anchor",
            "expected": "EXIT_0_MULTI_ANCHOR",
            "exit": p_331m.returncode,
            "ok": p_331m.returncode == 0 and "画面右侧拉斐尔" in sh2_331m and "画面左侧瑟琳娜" in sh2_331m,
        })

        # 8.24 v3.3.1 多人同框镜手写 staging 漏掉左右方位词时判 multi_onscreen_staging_missing
        v331_mlr_dir = tmp_root / "v331_multi_no_lr"
        v331_mlr_dir.mkdir(parents=True, exist_ok=True)
        d_331l = copy.deepcopy(d_33s)
        d_331l["groups"][0]["shots"][1]["onscreen"] = ["拉斐尔", "瑟琳娜"]
        d_331l["groups"][0]["shots"][1]["staging"] = "大厅中央两人对峙"
        d_331l["groups"][0]["shots"][1]["composition"] = "大厅中央双人中近景"
        (v331_mlr_dir / "分镜.sb.json").write_text(json.dumps(d_331l, ensure_ascii=False, indent=2), encoding="utf-8")
        p_331l = run_sb(["build", "--dir", str(v331_mlr_dir)])
        err_331l = extract_hard_codes(p_331l)
        results.append({
            "case": "v331_multi_onscreen_missing_lr_blocked",
            "expected": "multi_onscreen_staging_missing",
            "exit": p_331l.returncode,
            "ok": p_331l.returncode == 1 and "multi_onscreen_staging_missing" in err_331l,
        })

        # 8.21 v3.3.1 全局 listen 含未入画其他角色名触发跨人名污染硬门
        v33_leak_dir = tmp_root / "v33_listen_leak"
        v33_leak_dir.mkdir(parents=True, exist_ok=True)
        d_33lk = copy.deepcopy(d_33s)
        d_33lk["assets"].setdefault("角色外观锚点", {})["夏洛特"] = "白衬衫黑西装"
        d_33lk["character_acting"]["瑟琳娜"]["listen"] = "听夏洛特质问时眉心微蹙"
        d_33lk["groups"][0]["shots"][0]["onscreen"] = ["拉斐尔", "瑟琳娜"]
        (v33_leak_dir / "分镜.sb.json").write_text(json.dumps(d_33lk, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33lk = run_sb(["build", "--dir", str(v33_leak_dir)])
        results.append({
            "case": "v33_listener_cross_char_leak_blocked",
            "expected": "listener_cross_char_leak",
            "exit": p_33lk.returncode,
            "ok": p_33lk.returncode == 1 and "listener_cross_char_leak" in extract_hard_codes(p_33lk),
        })

        # 8.22 v3.3.1 单镜 listener_reactions 覆写生效且自动消除“听人说话时听……时”重复前缀
        v33_ovr_dir = tmp_root / "v33_listen_override"
        v33_ovr_dir.mkdir(parents=True, exist_ok=True)
        d_33ov = copy.deepcopy(d_33lk)
        d_33ov["character_acting"]["瑟琳娜"]["listen"] = "听人辩解时下颌微绷"
        d_33ov["groups"][0]["shots"][0]["listener_reactions"] = {"瑟琳娜": "听对方逼问时指节骤紧"}
        (v33_ovr_dir / "分镜.sb.json").write_text(json.dumps(d_33ov, ensure_ascii=False, indent=2), encoding="utf-8")
        p_33ov = run_sb(["build", "--dir", str(v33_ovr_dir)])
        md_33ov = (v33_ovr_dir / ".build_staging" / "分镜.md").read_text(encoding="utf-8") if p_33ov.returncode == 0 else ""
        results.append({
            "case": "v33_shot_listener_reactions_override_and_no_dup_prefix",
            "expected": "EXIT_0_OVERRIDE_CLEAN",
            "exit": p_33ov.returncode,
            "ok": (
                p_33ov.returncode == 0
                and "瑟琳娜听对方逼问时指节骤紧" in md_33ov
                and "听人说话时听" not in md_33ov
            ),
        })

        failed = [r for r in results if not r["ok"]]
        print(json.dumps({
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "failed_details": failed,
        }, ensure_ascii=False, indent=2))
        return 0 if not failed else 1
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
