from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw


BASE = Path(__file__).resolve().parent
SOURCE = BASE / "source.png"
OUT = BASE / "crops"
OUT.mkdir(exist_ok=True)

PX_W, PX_H = Image.open(SOURCE).size
SLIDE_W, SLIDE_H = 13.575, 7.5
SX, SY = SLIDE_W / PX_W, SLIDE_H / PX_H


def inch_box(px):
    x, y, w, h = px
    return {"x": x * SX, "y": y * SY, "w": w * SX, "h": h * SY}


def crop(name, box, cover=None):
    img = Image.open(SOURCE).convert("RGBA")
    x, y, w, h = box
    part = img.crop((x, y, x + w, y + h))
    if cover:
        d = ImageDraw.Draw(part)
        for item in cover:
            kind = item[0]
            if kind == "ellipse":
                _, xy, fill = item
                d.ellipse(xy, fill=fill)
            elif kind == "rect":
                _, xy, fill = item
                d.rectangle(xy, fill=fill)
    path = OUT / name
    part.save(path)
    return str(path.relative_to(BASE)).replace("\\", "/")


def shape(id_, px, fill="#FFFFFF", stroke="#D9E7FA", sw=1.0, kind="roundRect"):
    return {
        "id": id_,
        "type": "shape",
        "shape": kind,
        **inch_box(px),
        "fill": fill,
        "stroke": stroke,
        "stroke_width": sw,
        "radius": 0.06,
        "source": {"kind": "native_shape", "source_bbox_px": list(px)},
    }


def line(id_, x1, y1, x2, y2, color="#A9C8F5", width=1.0, dash=False, end=False):
    return {
        "id": id_,
        "type": "line",
        "x1": x1 * SX,
        "y1": y1 * SY,
        "x2": x2 * SX,
        "y2": y2 * SY,
        "color": color,
        "width": width,
        "dash": dash,
        "end_arrow": end,
        "source": {"kind": "native_line", "source_bbox_px": [x1, y1, x2, y2]},
    }


def text(id_, s, px, size, color="#09246B", bold=False, align="left", wrap=False):
    box = inch_box(px)
    min_h = (len(str(s).splitlines()) or 1) * size * 1.28 / 72.0 + 0.04
    box["h"] = max(box["h"], min_h)
    is_line = "\n" not in s
    return {
        "id": id_,
        "type": "text",
        **box,
        "text": s,
        "font_size": size,
        "font_face": "Microsoft YaHei",
        "color": color,
        "bold": bold,
        "align": align,
        "valign": "top",
        "margin": 0.01,
        "word_wrap": wrap,
        "trace_level": "line" if is_line else "paragraph",
        "semantic_block": not is_line,
        "line_level_trace_required": is_line,
        "do_not_merge": is_line,
        "source": {
            "kind": "manual_reviewed_text",
            "source_bbox_px": list(px),
            "review_status": "manual_transcript_low_confidence",
        },
    }


def shrink(element_id, font_size=None, px=None):
    for item in elements:
        if item.get("id") != element_id:
            continue
        if font_size is not None:
            item["font_size"] = font_size
            lines = len(str(item.get("text", "")).splitlines()) or 1
            item["h"] = max(item["h"], lines * font_size * 1.28 / 72.0 + 0.04)
        if px is not None:
            box = inch_box(px)
            item.update(box)
        return


def pic(id_, path, px, reason, kind="source_crop"):
    return {
        "id": id_,
        "type": "picture",
        "path": path,
        **inch_box(px),
        "source": {
            "kind": kind,
            "source_crop_px": list(px),
            "reason": reason,
        },
    }


top_left = crop("top-left-skyline.png", (0, 0, 360, 122))
top_right = crop("top-right-ai.png", (1280, 0, 380, 122))
bottom_left = crop(
    "bottom-left-chip.png",
    (22, 805, 245, 96),
)
bottom_right = crop("bottom-right-server.png", (1440, 805, 205, 100))
donut = crop(
    "donut-textless.png",
    (960, 350, 300, 330),
    cover=[("ellipse", (52, 55, 248, 275), (255, 255, 255, 255))],
)
mini_donut = crop(
    "mini-donut-textless.png",
    (805, 317, 132, 140),
    cover=[("ellipse", (28, 28, 104, 112), (255, 255, 255, 255))],
)
bars = crop("bar-chart.png", (555, 350, 72, 98))
buildings = crop("building-icons.png", (55, 610, 300, 70))
map_cn = crop("china-network-map.png", (385, 602, 245, 86))
server_row = crop(
    "server-row-textless.png",
    (55, 318, 340, 82),
    cover=[
        ("rect", (45, 10, 155, 36), (255, 255, 255, 245)),
        ("rect", (230, 10, 335, 36), (255, 255, 255, 245)),
    ],
)
category_icons = crop(
    "category-icons-textless.png",
    (646, 570, 282, 88),
    cover=[
        ("rect", (0, 50, 88, 88), (255, 255, 255, 255)),
        ("rect", (95, 50, 184, 88), (255, 255, 255, 255)),
        ("rect", (190, 50, 282, 88), (255, 255, 255, 255)),
    ],
)

elements = []

elements += [
    shape("page-bg", (0, 0, PX_W, PX_H), "#F7FBFF", "none", 0, "rect"),
    pic("top-left-skyline", top_left, (0, 0, 360, 122), "decorative skyline crop without business text"),
    pic("top-right-ai", top_right, (1280, 0, 380, 122), "decorative AI chip/server crop"),
    text("title", "福田区算力网现状情况", (420, 30, 820, 74), 35, "#082061", True, "center"),
]

elements += [
    shape("left-panel", (22, 127, 925, 665), "#FFFFFF", "#B7D3F6", 1.2),
    shape("left-header", (22, 127, 925, 56), "#0759C8", "#0759C8", 0.0),
    text("left-header-text", "算力网基础扎实，AI赋能新质产业发展", (90, 142, 520, 34), 20, "#FFFFFF", True),
    shape("right-panel", (962, 127, 690, 665), "#FFFFFF", "#B7D3F6", 1.2),
    shape("right-header", (962, 127, 690, 56), "#0759C8", "#0759C8", 0.0),
    text("right-header-text", "项目建设情况", (1035, 143, 300, 34), 20, "#FFFFFF", True),
]

cards = [
    ("card1", (32, 195, 383, 274)),
    ("card2", (422, 195, 226, 274)),
    ("card3", (655, 195, 280, 274)),
    ("card4", (32, 477, 327, 231)),
    ("card5", (365, 477, 263, 231)),
    ("card6", (637, 477, 298, 231)),
]
for cid, box in cards:
    elements.append(shape(cid, box, "#FFFFFF", "#D7E5F6", 0.8))

for n, x, y in [(1, 45, 207), (2, 436, 207), (3, 670, 207), (4, 45, 489), (5, 380, 489), (6, 650, 489)]:
    elements.append(shape(f"badge-{n}", (x, y, 30, 30), "#0759C8", "#0759C8", 0, "oval"))
    elements.append(text(f"badge-{n}-num", str(n), (x + 8, y + 3, 16, 22), 13, "#FFFFFF", True, "center"))

elements += [
    text("c1-title", "算力资源格局", (82, 213, 175, 24), 14, bold=True),
    text("c1-big", "3+2", (155, 239, 130, 60), 30, "#0759C8", True, "center"),
    text("c1-sub", "3个本地算力资源中心 + 2个算力调度平台", (64, 304, 310, 22), 10.5, "#09246B", True),
    text("c1-label-a", "本地中心", (102, 333, 92, 20), 9, "#0759C8", True, "center"),
    text("c1-label-b", "调度平台", (292, 333, 92, 20), 9, "#008D91", True, "center"),
    pic("server-row", server_row, (55, 318, 340, 82), "server/network icons preserved as textless source crop", "source_textless_crop"),
    text("c1-note", "• 本地中心：深圳开放智算中心、移动-商汤智算中心、IDBA超算集群\n• 调度平台：市智慧城市算力调度平台、大湾区算力调度平台", (38, 424, 360, 34), 6.8, "#09246B", False, "left", True),
    text("c2-title", "本地算力", (474, 217, 120, 24), 14, bold=True),
    text("c2-big", "4000P", (458, 259, 170, 54), 29, "#0759C8", True),
    text("c2-sub", "本地算力规模", (459, 326, 150, 24), 13, bold=True),
    shape("c2-pill", (458, 357, 116, 38), "#0759C8", "#0759C8", 0.0),
    text("c2-pill-text", "全市第2", (475, 365, 85, 22), 14, "#FFFFFF", True, "center"),
    pic("bar-chart", bars, (555, 350, 72, 98), "small bar chart crop"),
    text("c3-title", "可调度算力", (710, 217, 140, 24), 14, bold=True),
    text("c3-big", ">40000P", (674, 258, 225, 55), 29, "#008D8E", True),
    text("c3-sub", "可调度算力规模", (675, 326, 180, 24), 13, bold=True),
    shape("c3-pill", (675, 356, 132, 38), "#008D8E", "#008D8E", 0.0),
    text("c3-pill-text", "调度枢纽突出", (684, 365, 115, 22), 12, "#FFFFFF", True, "center"),
    pic("mini-donut", mini_donut, (805, 317, 132, 140), "mini donut chart kept as textless crop", "source_textless_crop"),
    text("c4-title", "算力中心密度", (83, 497, 160, 24), 14, bold=True),
    text("c4-big", "全市第1", (122, 538, 160, 40), 23, "#0759C8", True),
    text("c4-sub", "三中心 / 78.66km²", (118, 589, 170, 24), 11.5, "#09246B", True),
    pic("buildings", buildings, (55, 610, 300, 70), "building icons crop"),
    text("c5-title", "调度平台能级", (425, 497, 155, 24), 14, bold=True),
    text("c5-big", "全市最高", (461, 538, 160, 38), 21, "#0759C8", True),
    text("c5-sub", "对接国家算力网络", (445, 589, 165, 24), 11, "#09246B", True, "center"),
    pic("map-cn", map_cn, (385, 602, 245, 86), "China network map crop"),
    text("c6-title", "AI应用与产业", (704, 497, 160, 24), 14, bold=True),
    text("c6-big", "场景密度  全市第1", (666, 539, 225, 36), 18, "#0759C8", True),
    pic("category-icons", category_icons, (646, 570, 282, 88), "three category icon boxes preserved as textless crop", "source_textless_crop"),
    text("c6-cat1", "智能终端", (657, 624, 62, 28), 7.8, "#09246B", True, "center", True),
    text("c6-cat2", "新能源", (760, 624, 62, 28), 7.8, "#09246B", True, "center", True),
    text("c6-cat3", "软件与\n信息服务业", (857, 612, 62, 42), 7.3, "#09246B", True, "center", True),
    text("c6-bottom", "三大千亿级新质产业集群", (682, 680, 220, 28), 13, "#09246B", True, "center"),
]

elements += [
    shape("process-bg", (31, 720, 900, 70), "#FFFFFF", "#D7E5F6", 0.8),
    text("process-0", "算力网格局", (105, 740, 130, 30), 16, "#0759C8", True),
    shape("process-1", (238, 725, 190, 56), "#0759C8", "#0759C8", 0),
    text("process-1t", "本地算力扎实", (288, 742, 125, 28), 14, "#FFFFFF", True),
    shape("process-2", (472, 725, 198, 56), "#008D8E", "#008D8E", 0),
    text("process-2t", "调度枢纽突出", (520, 742, 130, 28), 14, "#FFFFFF", True),
    shape("process-3", (715, 725, 206, 56), "#0759C8", "#0759C8", 0),
    text("process-3t", "AI应用场景领跑", (769, 742, 140, 28), 12.5, "#FFFFFF", True),
    line("arrow-1", 431, 754, 464, 754, "#0759C8", 3, False, True),
    line("arrow-2", 673, 754, 706, 754, "#0759C8", 3, False, True),
]

elements += [
    text("right-summary-prefix", "辖区算力网项目共", (1018, 248, 220, 34), 17, "#09246B", True),
    text("right-summary-13", "13", (1233, 225, 100, 62), 34, "#0759C8", True, "center"),
    text("right-summary-middle", "个，总投资", (1322, 248, 120, 34), 17, "#09246B", True),
    text("right-summary-525", "525", (1448, 225, 118, 62), 34, "#008D8E", True, "center"),
    text("right-summary-yuan", "亿元", (1560, 248, 62, 34), 17, "#09246B", True),
    pic("main-donut", donut, (960, 350, 300, 330), "main donut chart preserved as textless crop", "source_textless_crop"),
    text("donut-center-a", "项目总数", (1085, 441, 90, 24), 12, "#09246B", True, "center"),
    text("donut-center-b", "13个", (1085, 473, 90, 44), 25, "#0759C8", True, "center"),
    line("donut-sep", 1050, 524, 1190, 524, "#9FB9E8", 1),
    text("donut-center-c", "总投资", (1085, 539, 90, 23), 11, "#09246B", True, "center"),
    text("donut-center-d", "525", (1074, 574, 72, 50), 18, "#0759C8", True, "right"),
    text("donut-center-d-unit", "亿元", (1148, 585, 46, 24), 10, "#0759C8", True, "left"),
    shape("build-card", (1317, 347, 320, 158), "#FFFFFF", "#15A3A0", 1.0),
    shape("reserve-card", (1317, 551, 320, 158), "#FFFFFF", "#1B66E6", 1.0),
    shape("build-icon-circle", (1332, 368, 75, 75), "#0EA7A5", "#0EA7A5", 0, "oval"),
    shape("reserve-icon-circle", (1332, 574, 75, 75), "#0759C8", "#0759C8", 0, "oval"),
    text("build-title", "在建项目", (1414, 373, 130, 32), 17, "#008D8E", True),
    text("build-num", "10", (1414, 410, 52, 34), 20, "#008D8E", True),
    text("build-copy", "个  |  总投资 245亿元", (1470, 419, 150, 24), 10.5, "#09246B", True),
    text("build-note", "如分布式计算集群等", (1412, 464, 170, 24), 11, "#111827", False),
    text("reserve-title", "储备项目", (1414, 579, 130, 32), 17, "#0759C8", True),
    text("reserve-num", "3", (1414, 618, 36, 34), 20, "#0759C8", True),
    text("reserve-copy", "个  |  总投资 280亿元", (1453, 625, 165, 24), 10.5, "#09246B", True),
    text("reserve-note", "如高性能算力体系等", (1412, 670, 170, 24), 11, "#111827", False),
    line("conn-build-1", 1242, 392, 1300, 392, "#008D8E", 1.2, True),
    line("conn-build-2", 1238, 430, 1252, 392, "#008D8E", 1.2, True),
    line("conn-reserve-1", 1242, 613, 1300, 626, "#0759C8", 1.2, True),
    line("conn-reserve-2", 1239, 584, 1252, 613, "#0759C8", 1.2, True),
]

elements += [
    shape("bottom-band", (24, 817, 1625, 97), "#EEF7FF", "#7AB6F4", 1.2),
    pic("bottom-left-chip", bottom_left, (24, 817, 245, 90), "bottom decorative chip crop; caption area rebuilt as native text", "source_crop"),
    pic("bottom-right-server", bottom_right, (1440, 812, 205, 96), "bottom decorative server crop"),
    text(
        "bottom-summary",
        "总体上，福田区初步构建“3+2”算力资源格局，已形成“本地算力扎实、\n调度枢纽突出、AI应用场景领跑”的发展态势，为新质产业发展提供坚实底座，项目建设持续推进。",
        (410, 833, 980, 62),
        15,
        "#09246B",
        True,
        "center",
        True,
    ),
]

# Keep all source crops and native backgrounds under editable text. This fixes
# text being hidden by crop layers while preserving the original artwork.
for element_id, size in {
    "left-header-text": 17,
    "right-header-text": 17,
    "c1-sub": 8.8,
    "c1-note": 6.2,
    "c2-big": 24,
    "c3-big": 24,
    "c4-big": 19,
    "c5-big": 18,
    "c6-big": 15,
    "c6-bottom": 10.5,
    "right-summary-13": 29,
    "right-summary-525": 29,
    "donut-center-b": 22,
    "donut-center-c": 9,
    "donut-center-d": 18,
    "donut-center-d-unit": 10,
    "build-copy": 9.6,
    "reserve-copy": 9.6,
    "bottom-summary": 12,
}.items():
    shrink(element_id, size)

shrink("donut-center-d", px=(1074, 574, 72, 50))
shrink("donut-center-d-unit", px=(1148, 585, 46, 24))
shrink("donut-center-c", px=(1087, 551, 88, 26))
shrink("bottom-summary", px=(420, 834, 960, 55))

z_order = {"shape": 0, "picture": 1, "line": 2, "text": 3}
elements.sort(key=lambda item: z_order.get(item.get("type"), 9))

plan = {
    "title": "福田区算力网现状情况",
    "mode": "mixed_reconstruction",
    "slide_width_in": SLIDE_W,
    "slide_height_in": SLIDE_H,
    "source_image": "source.png",
    "source_ocr": "manual_ocr_results.json",
    "notes": [
        "OCR runtime was unavailable; readable text was manually transcribed from the supplied image.",
        "Structured cards, panels, badges, arrows, and main text are native editable objects.",
        "Complex decorative illustrations, icon artwork, maps, buildings, and donut rings are bounded source crops.",
    ],
    "limitations": [
        "manual_transcript_low_confidence: OCR dependencies were not available, so source text geometry and confidence scores are approximate.",
        "Some small decorative icon glyphs remain non-editable source crops.",
        "The donut ring and decorative illustration crops preserve visual fidelity but are not editable chart data.",
    ],
    "strategy_review": {
        "regions": [
            {
                "id": "decorative-illustration-regions",
                "visual_type": "product_photo_or_detailed_icon_group",
                "source_bbox_px": [0, 0, 1660, 917],
                "expected_strategy": "source_crop",
                "actual_strategy": "source_crop",
                "evidence_element_ids": [
                    "top-left-skyline",
                    "top-right-ai",
                    "bottom-left-chip",
                    "bottom-right-server",
                    "buildings",
                    "map-cn",
                    "category-icons",
                ],
                "text_overlay_element_ids": [],
                "reason": "Detailed decorative artwork and icons would drift if approximated as native PowerPoint shapes.",
            },
            {
                "id": "donut-chart-rings",
                "visual_type": "complex_process_card_group",
                "source_bbox_px": [960, 350, 300, 330],
                "expected_strategy": "source_textless_crop",
                "actual_strategy": "source_textless_crop",
                "evidence_element_ids": ["main-donut", "mini-donut"],
                "text_overlay_element_ids": [
                    "donut-center-a",
                    "donut-center-b",
                    "donut-center-c",
                    "donut-center-d",
                ],
                "reason": "Arc geometry and gradients are preserved as textless crops while center labels are editable.",
            },
        ]
    },
    "slides": [{"id": "slide-01", "elements": elements}],
}

(BASE / "source_reconstruction_plan.json").write_text(
    json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
)

manual_ocr = [
    {
        "id": e["id"],
        "text": e["text"],
        "confidence": None,
        "bbox_px": e["source"]["source_bbox_px"],
        "review_status": "manual_transcript_low_confidence",
    }
    for e in elements
    if e["type"] == "text"
]
(BASE / "manual_ocr_results.json").write_text(
    json.dumps(manual_ocr, ensure_ascii=False, indent=2), encoding="utf-8"
)

mask = Image.new("RGBA", (PX_W, PX_H), (0, 0, 0, 0))
d = ImageDraw.Draw(mask)
for item in manual_ocr:
    x, y, w, h = item["bbox_px"]
    d.rectangle((x, y, x + w, y + h), outline=(255, 0, 0, 220), width=2)
mask.save(BASE / "text_mask_debug.png")

print(json.dumps({"plan": str(BASE / "source_reconstruction_plan.json"), "texts": len(manual_ocr), "elements": len(elements)}, ensure_ascii=False))
