# -*- coding: utf-8 -*-
"""图像辅助与场景调度图模块：0.01 辅助网格图、>5人干净单人切图、一场景一总览调度图。"""
from __future__ import annotations

import math
import re
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = None

FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/Deng.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]

DEFAULT_ROUTE_COLORS = [
    "#ff5fa2", "#3fa9f5", "#f2c14e", "#7ed957", "#c084fc", "#fb923c",
    "#2dd4bf", "#f87171", "#a3e635", "#60a5fa", "#e879f9", "#facc15",
]
MAX_W = 1600
BAD_CHARS = re.compile(r'[\\/:*?"<>|\s]+')


def fmt_seconds(value) -> str:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(num - round(num)) < 1e-9:
        return str(int(round(num)))
    return ("%.2f" % num).rstrip("0").rstrip(".")


def load_font(size: int, bold: bool = False):
    if Image is None:
        return None
    cands = FONT_CANDIDATES if bold else FONT_CANDIDATES[1:] + FONT_CANDIDATES[:1]
    for name in cands:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def diagram_filename(scene: str) -> str:
    key = BAD_CHARS.sub("_", str(scene or "").strip())
    return (key or "调度") + ".png"


def hex_rgba(color: str, alpha: int = 255):
    color = str(color or "").lstrip("#")
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    if len(color) != 6:
        color = "ff5fa2"
    r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return (r, g, b, alpha)


def render_coordinate_grid(scene_path: Path, out_path: Path) -> dict:
    """在场景原图上叠加 0.01 步长归一化测量网格，并标注横图竖屏取景参考比例。"""
    if Image is None:
        raise RuntimeError("需要 Pillow 库：pip install pillow")
    im = Image.open(scene_path).convert("RGBA")
    orig_w, orig_h = im.size
    if im.width > MAX_W:
        im = im.resize((MAX_W, int(im.height * MAX_W / im.width)))
    W, H = im.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")
    font = load_font(max(12, W // 90), bold=True)

    for i in range(1, 100):
        x = int(round(W * i / 100.0))
        y = int(round(H * i / 100.0))
        if i % 10 == 0:
            col = (255, 230, 80, 150)
            w = 2
        elif i % 5 == 0:
            col = (255, 255, 255, 85)
            w = 1
        else:
            col = (255, 255, 255, 32)
            w = 1
        draw.line([(x, 0), (x, H)], fill=col, width=w)
        draw.line([(0, y), (W, y)], fill=col, width=w)

    for i in range(10, 100, 10):
        x = int(round(W * i / 100.0))
        y = int(round(H * i / 100.0))
        lbl = f"{i / 100:.1f}"
        draw.rectangle([x - 16, 4, x + 18, 22], fill=(0, 0, 0, 185))
        draw.text((x - 13, 5), lbl, font=font, fill=(255, 235, 100, 255))
        draw.rectangle([4, y - 9, 36, y + 10], fill=(0, 0, 0, 185))
        draw.text((6, y - 8), lbl, font=font, fill=(255, 235, 100, 255))

    merged = Image.alpha_composite(im, overlay).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    merged.save(out_path)
    return {
        "scene": scene_path.stem,
        "original_size": [orig_w, orig_h],
        "aspect_ratio": round(orig_w / max(1, orig_h), 2),
        "is_horizontal": orig_w > orig_h * 1.15,
        "grid_image": str(out_path),
    }


def crop_clean_portrait(src_path: Path, out_path: Path, box_norm: tuple[float, float, float, float] | None = None) -> Path:
    """从横版多视角设定板切出干净无字单人正视图（供同组 >5 人时稳定上传）。"""
    if Image is None:
        raise RuntimeError("需要 Pillow 库：pip install pillow")
    im = Image.open(src_path).convert("RGB")
    W, H = im.size
    if box_norm is not None:
        x1, y1, x2, y2 = box_norm
    elif W > H * 1.25:
        # 典型 16:9 横版三视图设定板：取左侧主立绘并避开顶部/底部文字标题栏
        x1, y1, x2, y2 = (0.04, 0.08, 0.36, 0.93)
    else:
        # 竖版单人图：仅微裁上下边缘可能存在的标签区
        x1, y1, x2, y2 = (0.02, 0.04, 0.98, 0.96)
    crop_box = (
        max(0, int(round(W * x1))),
        max(0, int(round(H * y1))),
        min(W, int(round(W * x2))),
        min(H, int(round(H * y2))),
    )
    cropped = im.crop(crop_box)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cropped.save(out_path)
    return out_path


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    text = str(text or "")
    if not text:
        return []
    lines, current = [], ""
    for token in re.findall(r"[\u4e00-\u9fff]|[^\u4e00-\u9fff\s]+|\s+", text):
        trial = current + token
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current.rstrip())
            current = token.lstrip()
    if current.strip():
        lines.append(current.rstrip())
    return lines


def _resolve_waypoint(item, positions: dict):
    if isinstance(item, (list, tuple)) and len(item) == 2:
        return (float(item[0]), float(item[1]))
    info = positions.get(str(item))
    if not isinstance(info, dict):
        return None
    return (float(info.get("x", 0.5)), float(info.get("y", 0.5)))


def _draw_arrow(draw, points, color, width: int, dashed: bool = False, head: int = 22):
    if len(points) < 2:
        return
    for a, b in zip(points, points[1:]):
        if dashed:
            seg = math.hypot(b[0] - a[0], b[1] - a[1])
            step, on, travelled = 18.0, True, 0.0
            while travelled < seg:
                t0, t1 = travelled / seg, min((travelled + step) / seg, 1.0)
                if on:
                    p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
                    p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
                    draw.line([p0, p1], fill=color, width=width)
                travelled += step
                on = not on
        else:
            draw.line([a, b], fill=color, width=width)
    a, b = points[-2], points[-1]
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    draw.polygon([
        b,
        (b[0] - head * math.cos(ang - 0.42), b[1] - head * math.sin(ang - 0.42)),
        (b[0] - head * math.cos(ang + 0.42), b[1] - head * math.sin(ang + 0.42)),
    ], fill=color)


def _place_labels(draw, items, font, W: int, top: int, bottom: int, pad: int = 8):
    placed, out = [], [None] * len(items)
    order = sorted(range(len(items)), key=lambda i: (items[i][2], items[i][1]))
    for idx in order:
        code, x, y, text, color = items[idx]
        tw = draw.textlength(text, font=font)
        th = font.size + 14
        candidates = [
            (x + 32, y - th / 2), (x - tw - 32, y - th / 2),
            (x + 22, y - th - 16), (x - tw - 22, y - th - 16),
            (x + 22, y + 16), (x - tw - 22, y + 16),
            (x - tw / 2, y - th - 24), (x - tw / 2, y + 24),
        ]
        chosen = None
        for cx, cy in candidates:
            tx = max(8 + pad, min(cx, W - tw - pad - 8))
            ty = max(top + 8, min(cy, bottom - th - 8))
            box = (tx - pad, ty - pad, tx + tw + pad, ty + th + pad)
            if not any(not (box[2] <= b[0] or box[0] >= b[2] or box[3] <= b[1] or box[1] >= b[3]) for b in placed):
                chosen = (tx, ty, box)
                break
        if chosen is None:
            for ring in range(1, 9):
                radius = 26 * ring
                for deg in range(0, 360, 30):
                    ang = math.radians(deg)
                    tx = max(8 + pad, min(x + radius * math.cos(ang), W - tw - pad - 8))
                    ty = max(top + 8, min(y + radius * math.sin(ang), bottom - th - 8))
                    box = (tx - pad, ty - pad, tx + tw + pad, ty + th + pad)
                    if not any(not (box[2] <= b[0] or box[0] >= b[2] or box[3] <= b[1] or box[1] >= b[3]) for b in placed):
                        chosen = (tx, ty, box)
                        break
                if chosen:
                    break
        if chosen is None:
            tx = max(8 + pad, min(x + 20, W - tw - pad - 8))
            ty = max(top + 8, min(y + 16, bottom - th - 8))
            chosen = (tx, ty, (tx - pad, ty - pad, tx + tw + pad, ty + th + pad))
        placed.append(chosen[2])
        out[idx] = (chosen[0], chosen[1], text, color, chosen[2])
    return out


def render_scene_diagram(doc: dict, scene_key: str, scene_path: str, out_path: Path) -> Path:
    """生成单张场景总览调度图。"""
    if Image is None:
        raise RuntimeError("需要 Pillow 库：pip install pillow")
    positions = doc.get("positions") or {}
    src = Path(scene_path) if scene_path and Path(scene_path).is_file() else None
    if src:
        img = Image.open(src).convert("RGB")
        if img.width > MAX_W:
            img = img.resize((MAX_W, int(img.height * MAX_W / img.width)))
    else:
        img = Image.new("RGB", (MAX_W, int(MAX_W * 9 / 16)), (36, 40, 48))
    W, H = img.size
    draw = ImageDraw.Draw(img, "RGBA")

    f_title = load_font(max(20, W // 42), bold=True)
    f_label = load_font(max(15, W // 60), bold=True)
    f_legend = load_font(max(14, W // 64))

    legend_lines = []
    route_color = {}
    routes = [r for r in (doc.get("routes") or []) if str(r.get("scene") or scene_key) in (str(scene_key), "")]
    for i, route in enumerate(routes):
        col = hex_rgba(route.get("color") or DEFAULT_ROUTE_COLORS[i % len(DEFAULT_ROUTE_COLORS)])
        for w in route.get("waypoints") or []:
            if isinstance(w, str):
                route_color.setdefault(w, col)
        note = str(route.get("note") or route.get("desc") or "")
        if note:
            legend_lines.append((col, _wrap(draw, note, f_legend, W - 96), str(route.get("style") or "solid")))

    line_h = f_legend.size + 10
    legend_h = (28 + sum(max(1, len(ls)) * line_h for _, ls, _ in legend_lines)) if legend_lines else 16
    legend_top = H - legend_h

    meta = doc.get("meta") or {}
    title = f"{meta.get('剧名', '')} {meta.get('集数', '')}｜{scene_key} 总览调度图"
    tbox = draw.textbbox((0, 0), title, font=f_title)
    draw.rounded_rectangle([16, 16, tbox[2] + 44, tbox[3] + 32], radius=8,
                           fill=(12, 18, 30, 230), outline=(255, 95, 162, 255), width=2)
    draw.text((30, 23), title, font=f_title, fill=(255, 255, 255, 255))

    for i, route in enumerate(routes):
        pts = [_resolve_waypoint(w, positions) for w in (route.get("waypoints") or [])]
        pts = [(p[0] * W, p[1] * H) for p in pts if p is not None]
        if len(pts) < 2:
            continue
        span = max(math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) for p in pts)
        if span < W * 0.025:
            continue
        col = hex_rgba(route.get("color") or DEFAULT_ROUTE_COLORS[i % len(DEFAULT_ROUTE_COLORS)])
        _draw_arrow(draw, pts, col, max(4, W // 320), dashed=(str(route.get("style") or "solid") == "dashed"))

    scene_pos = {
        code: info for code, info in positions.items()
        if isinstance(info, dict) and str(info.get("scene") or scene_key) in (str(scene_key), "")
    }
    if not scene_pos:
        scene_pos = {code: info for code, info in positions.items() if isinstance(info, dict)}

    items = []
    for idx, (code, info) in enumerate(scene_pos.items()):
        x = float(info.get("x", 0.5)) * W
        y = min(float(info.get("y", 0.5)) * H, legend_top - 36)
        default_lbl = f"{code} | {info.get('name', '')} {info.get('anchor', '')}".strip()
        label = str(info.get("label") or default_lbl).strip()
        col = hex_rgba(info["color"]) if info.get("color") else route_color.get(code) or hex_rgba(DEFAULT_ROUTE_COLORS[idx % len(DEFAULT_ROUTE_COLORS)])
        items.append((code, x, y, label, col))

    if items:
        laid = _place_labels(draw, items, f_label, W, 90, legend_top, pad=8)
        for (code, x, y, label, col), (lx, ly, text, lcol, bbox) in zip(items, laid):
            draw.line([(x, y), (min(max(lx, bbox[0]), bbox[2]), (bbox[1] + bbox[3]) / 2)], fill=lcol, width=2)
            draw.rounded_rectangle(bbox, radius=7, fill=(10, 16, 26, 225), outline=lcol, width=2)
            draw.text((lx, ly), text, font=f_label, fill=(255, 255, 255, 255))
            r = max(7, W // 195)
            draw.ellipse([x - r, y - r, x + r, y + r], fill=lcol, outline=(255, 255, 255, 255), width=2)

    if legend_lines:
        draw.rectangle([0, legend_top, W, H], fill=(10, 15, 24, 238))
        draw.line([(0, legend_top), (W, legend_top)], fill=(70, 80, 96, 255), width=2)
        cy = legend_top + 12
        for col, ls, style in legend_lines:
            if style == "dashed":
                for k in range(0, 26, 8):
                    draw.line([(24 + k, cy + f_legend.size // 2), (24 + min(k + 4, 26), cy + f_legend.size // 2)], fill=col, width=4)
            else:
                draw.line([(24, cy + f_legend.size // 2), (50, cy + f_legend.size // 2)], fill=col, width=4)
            for j, line in enumerate(ls):
                draw.text((60, cy + j * line_h), line, font=f_legend, fill=(226, 232, 240, 255))
            cy += max(1, len(ls)) * line_h

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path


def render_all_diagrams(doc: dict, out_dir: Path) -> dict[str, str]:
    """每个非回忆实景生成一张总览调度图，返回 {scene_key: 文件名}。"""
    scenes = (doc.get("assets") or {}).get("场景") or {}
    seen: dict[str, str] = {}
    for group in doc.get("groups") or []:
        if group.get("is_flashback"):
            continue
        key = str(group.get("scene") or "").strip()
        if not key or key in seen:
            continue
        fname = diagram_filename(key)
        src_path = str(group.get("composite_scene") or scenes.get(key) or "")
        render_scene_diagram(doc, key, src_path, out_dir / fname)
        seen[key] = fname
    return seen
