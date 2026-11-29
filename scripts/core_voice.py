# -*- coding: utf-8 -*-
"""剧本解析与语音测算核心模块（纯标准库，支持 .md 与 .docx）。"""
from __future__ import annotations

import math
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
PAUSE_RE = re.compile(r"\.{3,}|…+")
CJK_RE = re.compile(r"[\u3400-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")
EPISODE_RE = re.compile(r"第\s*(\d+)\s*集")

# 匹配舞台动作提示前缀
STAGE_PREFIX_RE = re.compile(r"^\s*[△▷▲▶]\s*(.+?)\s*$")
# 匹配纯标题/说明/场号头（不当作具体镜头动作）
META_LINE_RE = re.compile(
    r"^\s*(?:#+.*|《.*》.*|说明[:：].*|第\s*[一二三四五六七八九十百\d]+\s*集.*|"
    r"\d+\s*[-–]\s*\d+\s+\S+.*|人物[:：].*|\d+版\s+.*)$"
)
# 匹配角色对白行：角色名[（提示）/「OS」]：正文
SPEAKER_LINE_RE = re.compile(
    r"^\s*([^\s:：△▷▲▶→【】#]{1,18}?)"
    r"(?:\s*(?:（([^）]*)）|\(([^)]*)\)|「([^」]*)」|\[([^\]]*)\]))*"
    r"\s*[:：]\s*(.+?)\s*$"
)
# 提取行尾或括号内的英文翻译：「English」 或 （English） 或 (English)
TRAIL_CORNER_EN_RE = re.compile(r"「([^」]*[A-Za-z][^」]*)」\s*$")
TRAIL_PAREN_EN_RE = re.compile(r"[（(]([^（）()]*[A-Za-z][^（）()]*)[）)]\s*$")
QUOTED_TEXT_RE = re.compile(r"“([^”]+)”|\"([^\"]+)\"|「([^」]+)」")


def read_script_lines(path: Path) -> list[str]:
    """读取 .md / .txt / .docx 为行列表。"""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        lines = []
        for para in root.findall(".//w:p", ns):
            texts = [t.text for t in para.findall(".//w:t", ns) if t.text]
            line = "".join(texts).strip()
            if line:
                lines.append(line)
        return lines
    return path.read_text(encoding="utf-8-sig").splitlines()


def detect_language(text: str) -> str:
    has_cjk = bool(CJK_RE.search(text))
    has_lat = bool(LATIN_RE.search(text))
    if has_cjk and has_lat:
        return "mixed"
    if has_lat:
        return "en"
    return "zh"


def count_units(text: str, language: str) -> int:
    if language == "en":
        return len(WORD_RE.findall(text))
    return sum(1 for c in text if unicodedata.category(c)[0] in ("L", "N"))


def calc_voice_seconds(text: str, language: str, rate: float) -> float:
    """按标准语速计算单句发声时长（秒）。"""
    cleaned = str(text or "").strip()
    if not cleaned:
        return 0.0
    if language == "en" and CJK_RE.search(cleaned):
        raise ValueError(f"英文台词中混入了中文字符：{cleaned}")
    units = count_units(cleaned, language)
    pauses = len(PAUSE_RE.findall(cleaned))
    sec = units / float(rate) + pauses * 0.4
    return round(max(0.6, sec), 2)


def is_post_marker(text: str, markers: list[str]) -> bool:
    raw = re.sub(r"[\s△▷▲▶→【】\[\]()（）.。!！\-_]+", "", str(text or "")).upper()
    for m in markers:
        key = re.sub(r"\s+", "", m).upper()
        if key and (raw == key or raw.startswith(key) or key in raw and len(raw) <= len(key) + 4):
            return True
    return False


def classify_voice_type(speaker: str, cues: str) -> str:
    spk_u = speaker.upper()
    cue_u = cues.upper()
    if "OS" in spk_u or "OS" in cue_u or "内心" in cue_u or "心声" in cue_u or "独白" in cue_u:
        return "OS"
    if (
        "VO" in spk_u or "VO" in cue_u
        or "广播" in spk_u or "画外" in spk_u
        or any(k in cue_u for k in ("电话VO", "电话里", "电话那头", "听筒里", "画外", "广播"))
    ):
        return "VO"
    return "对白"


def extract_bilingual(body: str, target_lang: str) -> tuple[str, str, str]:
    """从对白正文中分离（舞台微表情提示, 目标语种纯净台词, 另一语种参考）。"""
    rest = body.strip()
    inline_cue = ""
    lead_cue = re.match(r"^[（(]([^（）()]+)[）)]\s*(.+)$", rest)
    if lead_cue and not LATIN_RE.search(lead_cue.group(1)):
        inline_cue = lead_cue.group(1).strip()
        rest = lead_cue.group(2).strip()

    en_part = ""
    zh_part = rest

    m_corner = TRAIL_CORNER_EN_RE.search(rest)
    if m_corner:
        en_part = m_corner.group(1).strip()
        zh_part = rest[:m_corner.start()].strip()
    else:
        m_paren = TRAIL_PAREN_EN_RE.search(rest)
        if m_paren:
            en_part = m_paren.group(1).strip()
            zh_part = rest[:m_paren.start()].strip()

    zh_part = zh_part.strip("“”\"'「」 ")
    en_part = en_part.strip("“”\"'「」 ")

    if target_lang == "en":
        if en_part:
            return inline_cue, en_part, zh_part
        if detect_language(rest) == "en":
            return inline_cue, rest.strip("“”\"'「」 "), ""
        return inline_cue, zh_part, ""
    else:
        if zh_part and CJK_RE.search(zh_part):
            return inline_cue, zh_part, en_part
        return inline_cue, en_part or rest, ""


def parse_script(lines: list[str], target_lang: str, standard_rates: dict, post_markers: list[str]) -> dict:
    """解析整集剧本，产出 100% 台词清单 source_items 与 △/▷ 动作清单 source_actions。"""
    source_items = []
    source_actions = []
    filtered_markers = []
    speakers_seen = []

    rate = float(standard_rates[target_lang])

    for lineno, raw_line in enumerate(lines, 1):
        line = raw_line.strip()
        if not line:
            continue
        if is_post_marker(line, post_markers) or line.startswith("→"):
            filtered_markers.append({"line": lineno, "text": line})
            continue
        if META_LINE_RE.match(line):
            continue

        m_stage = STAGE_PREFIX_RE.match(line)
        if m_stage:
            act_text = m_stage.group(1).strip()
            if is_post_marker(act_text, post_markers):
                filtered_markers.append({"line": lineno, "text": line})
                continue
            aid = f"A{len(source_actions) + 1:02d}"
            source_actions.append({
                "id": aid,
                "line": lineno,
                "text": act_text,
            })
            continue

        m_spk = SPEAKER_LINE_RE.match(line)
        if m_spk:
            speaker = m_spk.group(1).strip()
            # 收集全部括号/引号附加标记（如 OS / 电话VO / 动作提示）
            prefix_raw = line[:line.find("：") if "：" in line else line.find(":")]
            cues_found = re.findall(r"[（(「\[]([^）)」\]]+)[）)」\]]", prefix_raw)
            cues_str = "；".join(c.strip() for c in cues_found if c.strip())
            body = m_spk.group(6).strip()

            inline_cue, clean_text, ref_text = extract_bilingual(body, target_lang)
            all_cue = "；".join(x for x in (cues_str, inline_cue) if x)
            vtype = classify_voice_type(speaker, all_cue)
            lang = detect_language(clean_text)
            effective_lang = target_lang if lang == target_lang else ("en" if lang == "en" else "zh")
            eff_rate = float(standard_rates.get(effective_lang, rate))
            sec = calc_voice_seconds(clean_text, effective_lang, eff_rate)

            sid = f"S{len(source_items) + 1:02d}"
            source_items.append({
                "id": sid,
                "speaker": speaker,
                "voice_type": vtype,
                "cue": all_cue,
                "text": clean_text,
                "ref_translation": ref_text,
                "language": effective_lang,
                "rate": eff_rate,
                "units": count_units(clean_text, effective_lang),
                "seconds": sec,
                "over_4s": sec > 4.2,
                "source_line": lineno,
            })
            if speaker not in speakers_seen:
                speakers_seen.append(speaker)
            continue

        # 既无冒号也无△的非标题散行（如道具卡面文字提示），归入动作/视觉提示防止遗漏
        aid = f"A{len(source_actions) + 1:02d}"
        source_actions.append({
            "id": aid,
            "line": lineno,
            "text": line,
        })

    voice_total = round(sum(item["seconds"] for item in source_items), 2)
    # 估算纯无台词动作至少需要的秒数（粗略按每条独立△约 1.5s，部分可与台词并行折算 0.55）
    est_action_pad = round(len(source_actions) * 0.9 + len(source_items) * 0.35, 1)
    physical_floor = int(math.ceil(voice_total + max(8.0, est_action_pad * 0.5)))
    min_groups = max(1, int(math.ceil(physical_floor / 28.0)))

    return {
        "source_items": source_items,
        "source_actions": source_actions,
        "filtered_markers": filtered_markers,
        "speakers": speakers_seen,
        "voice_total_seconds": voice_total,
        "physical_floor_seconds": physical_floor,
        "estimated_min_groups": min_groups,
    }
