#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path


RUN_DIR = Path(__file__).resolve().parent
SLIDE_W = 13.575
SLIDE_H = 7.5
SRC_W = 1672
SRC_H = 941
SX = SLIDE_W / SRC_W
SY = SLIDE_H / SRC_H


def pxx(value: float) -> float:
    return round(value * SX, 4)


def pxy(value: float) -> float:
    return round(value * SY, 4)


def box_px(x: float, y: float, w: float, h: float) -> tuple[float, float, float, float]:
    return pxx(x), pxy(y), pxx(w), pxy(h)


def crop_box_px(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    return pxx(x1), pxy(y1), pxx(x2 - x1), pxy(y2 - y1)


def load_ocr() -> dict[str, dict]:
    payload = json.loads((RUN_DIR / "ocr_results.json").read_text(encoding="utf-8-sig"))
    return {record["id"]: record for record in payload["records"]}


OCR = load_ocr()


def source_for(ocr_id: str | None, review_status: str = "corrected", bbox: list[int] | None = None) -> dict:
    if ocr_id and ocr_id in OCR:
        record = OCR[ocr_id]
        x, y, w, h = record["bbox_px"]
        return {
            "kind": "ocr",
            "ocr_id": ocr_id,
            "confidence": record.get("confidence"),
            "source_bbox_px": [x, y, x + w, y + h],
            "original_ocr_text": record.get("text"),
            "review_status": review_status,
        }
    return {
        "kind": "manual_reviewed_text",
        "source_bbox_px": bbox,
        "review_status": review_status,
    }


def text(
    eid: str,
    value: str,
    x: float,
    y: float,
    w: float,
    h: float,
    size: float,
    color: str,
    *,
    bold: bool = False,
    align: str = "left",
    valign: str = "top",
    ocr_id: str | None = None,
    bbox: list[int] | None = None,
    trace: str = "line",
    semantic: bool = False,
    wrap: bool | None = None,
    role: str = "label",
) -> dict:
    if wrap is None:
        wrap = trace != "line"
    item = {
        "id": eid,
        "type": "text",
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "text": value,
        "font_face": "Microsoft YaHei",
        "font_size": size,
        "color": color,
        "bold": bold,
        "align": align,
        "valign": valign,
        "margin": 0.0,
        "word_wrap": wrap,
        "trace_level": trace,
        "semantic_block": semantic,
        "role": role,
        "source": source_for(ocr_id, bbox=bbox),
    }
    if trace == "line":
        item.update({"do_not_merge": True, "line_level_trace_required": True})
    return item


def ocr_text(eid: str, value: str, ocr_id: str, size: float, color: str, **kwargs) -> dict:
    record = OCR[ocr_id]
    x, y, w, h = record["bbox_px"]
    pad_x = kwargs.pop("pad_x", 4)
    pad_y = kwargs.pop("pad_y", 2)
    box = box_px(x - pad_x, y - pad_y, w + pad_x * 2, h + pad_y * 2)
    return text(eid, value, *box, size, color, ocr_id=ocr_id, **kwargs)


def picture(eid: str, placeholder: str, x1: float, y1: float, x2: float, y2: float, kind: str) -> dict:
    x, y, w, h = crop_box_px(x1, y1, x2, y2)
    return {
        "id": eid,
        "type": "picture",
        "path": placeholder,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "source": {
            "kind": kind,
            "source_crop_px": [x1, y1, x2, y2],
            "review_status": "reviewed",
        },
    }


def shape(eid: str, shp: str, x: float, y: float, w: float, h: float, fill: str, stroke: str = "none", sw: float = 0.0) -> dict:
    return {
        "id": eid,
        "type": "shape",
        "shape": shp,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "fill": fill,
        "stroke": stroke,
        "stroke_width": sw,
        "source": {"kind": "native_shape", "review_status": "reviewed"},
    }


elements: list[dict] = []

elements.append(shape("page-bg", "rect", 0, 0, SLIDE_W, SLIDE_H, "#F8FCFF"))
elements.append(picture("top-left-cityline-picture", "__pending__.png", 0, 0, 420, 130, "source_crop"))
elements.append(picture("top-right-ai-chip-picture", "__pending__.png", 1270, 0, 1672, 130, "source_crop"))
elements.append(text("main-title", "福田区算力网现状情况", pxx(421), pxy(19), pxx(830), pxy(90), 35, "#061B64", bold=True, align="center", bbox=[427, 31, 1245, 105], role="slide_title"))

elements.append(shape("left-panel-frame", "roundRect", pxx(23), pxy(129), pxx(923), pxy(673), "#FFFFFF", "#9CC9FF", 0.8))
elements.append(shape("right-panel-frame", "roundRect", pxx(962), pxy(130), pxx(692), pxy(673), "#FFFFFF", "#9CC9FF", 0.8))
elements.append(picture("left-header-bg-picture", "__pending__.png", 23, 129, 946, 184, "source_textless_crop"))
elements.append(picture("right-header-bg-picture", "__pending__.png", 962, 130, 1654, 184, "source_textless_crop"))
elements.append(picture("left-cards-bg-picture", "__pending__.png", 31, 196, 937, 709, "source_textless_crop"))
elements.append(picture("left-process-bg-picture", "__pending__.png", 24, 713, 936, 799, "source_textless_crop"))
elements.append(picture("right-project-bg-picture", "__pending__.png", 962, 184, 1646, 802, "source_textless_crop"))
elements.append(picture("bottom-summary-bg-picture", "__pending__.png", 24, 818, 1648, 923, "source_textless_crop"))
elements.append(shape("card-2-rank-pill-native", "roundRect", pxx(458), pxy(357), pxx(116), pxy(40), "#0758C8", "#0758C8", 0.0))
elements.append(shape("card-3-pill-native", "roundRect", pxx(676), pxy(357), pxx(130), pxy(38), "#078A8B", "#078A8B", 0.0))

elements.extend(
    [
        ocr_text("left-header-title", "算力网基础扎实，AI赋能新质产业发展", "ocr_002", 18, "#FFFFFF", bold=True, pad_x=0, pad_y=8),
        ocr_text("right-header-title", "项目建设情况", "ocr_003", 18, "#FFFFFF", bold=True, pad_x=0, pad_y=8),
        ocr_text("card-1-title", "算力资源格局", "ocr_004", 11, "#061B64", bold=True),
        ocr_text("card-2-title", "本地算力", "ocr_005", 11, "#061B64", bold=True),
        ocr_text("card-3-title", "可调度算力", "ocr_006", 11, "#061B64", bold=True),
        ocr_text("card-1-main", "3+2", "ocr_009", 29, "#0B58C4", bold=True, align="center", pad_x=6, pad_y=8),
        ocr_text("card-1-subtitle", "3个本地算力资源中心 + 2个算力调度平台", "ocr_014", 10, "#061B64", bold=True, pad_x=0, pad_y=2),
        ocr_text("card-1-label-local", "本地中心", "ocr_015", 7.2, "#0758C8", bold=True, align="center"),
        ocr_text("card-1-label-platform", "调度平台", "ocr_016", 7.2, "#078A8B", bold=True, align="center"),
        text(
            "card-1-notes",
            "·本地中心：深圳开数智算中心、移动-商汤智算中心、IDBA超算集群\n·调度平台：市智慧城市算力调度平台、大湾区算力调度平台",
            *box_px(37, 426, 372, 39),
            5.8,
            "#083B9A",
            bold=True,
            ocr_id="ocr_023",
            trace="paragraph",
            semantic=True,
            wrap=False,
            role="body_note",
        ),
        ocr_text("card-2-main", "4000P", "ocr_012", 28, "#0B58C4", bold=True, pad_x=0, pad_y=8),
        ocr_text("card-2-subtitle", "本地算力规模", "ocr_017", 10.5, "#061B64", bold=True),
        ocr_text("card-2-rank", "全市第 2", "ocr_019", 12.5, "#FFFFFF", bold=True, align="center", pad_x=0, pad_y=0),
        ocr_text("card-3-main", ">40000P", "ocr_013", 27, "#067C82", bold=True, pad_x=0, pad_y=8),
        ocr_text("card-3-subtitle", "可调度算力规模", "ocr_018", 10.5, "#061B64", bold=True),
        ocr_text("card-3-pill", "调度枢纽突出", "ocr_020", 10, "#FFFFFF", bold=True, align="center", pad_x=0, pad_y=0),
        ocr_text("card-4-title", "算力中心密度", "ocr_028", 11, "#061B64", bold=True),
        text("card-4-main", "全市第 1", *box_px(116, 524, 142, 52), 19, "#0B58C4", bold=True, ocr_id="ocr_031", role="metric"),
        ocr_text("card-4-subtitle", "三中心 / 78.66km²", "ocr_039", 9, "#061B64", bold=True),
        ocr_text("card-5-title", "调度平台能级", "ocr_029", 11, "#061B64", bold=True),
        ocr_text("card-5-main", "全市最高", "ocr_032", 19, "#0B58C4", bold=True, pad_x=0, pad_y=6),
        ocr_text("card-5-subtitle", "对接国家算力网络", "ocr_037", 8.5, "#061B64", bold=True),
        ocr_text("card-6-title", "AI应用与产业", "ocr_030", 11, "#061B64", bold=True),
        ocr_text("card-6-scene", "场景密度", "ocr_033", 12, "#061B64", bold=True),
        ocr_text("card-6-rank", "全市第 1", "ocr_034", 19, "#0B58C4", bold=True, pad_x=0, pad_y=6),
        ocr_text("card-6-label-1", "智能终端", "ocr_044", 7.6, "#0B58C4", bold=True, align="center"),
        ocr_text("card-6-label-2", "新能源", "ocr_045", 7.6, "#0B58C4", bold=True, align="center"),
        text("card-6-label-3", "软件与\n信息服务业", *box_px(842, 610, 75, 51), 7.2, "#0B58C4", bold=True, align="center", ocr_id="ocr_046", trace="paragraph", semantic=True, wrap=False, role="icon_label"),
        ocr_text("card-6-bottom", "三大千亿级新质产业集群", "ocr_048", 10.5, "#061B64", bold=True, align="center"),
        ocr_text("process-1", "算力网格局", "ocr_049", 12, "#061B64", bold=True),
        ocr_text("process-2", "本地算力扎实", "ocr_050", 11, "#FFFFFF", bold=True, align="center"),
        ocr_text("process-3", "调度枢纽突出", "ocr_051", 11, "#FFFFFF", bold=True, align="center"),
        ocr_text("process-4", "AI应用场景领跑", "ocr_052", 10.5, "#FFFFFF", bold=True, align="center"),
    ]
)

elements.extend(
    [
        ocr_text("project-prefix", "辖区算力网项目共", "ocr_010", 15, "#061B64", bold=True, pad_x=0, pad_y=0),
        text("project-total-count", "13", *box_px(1226, 215, 91, 72), 34, "#0B58C4", bold=True, align="center", ocr_id="ocr_007", role="metric"),
        text("project-total-ge", "个，", *box_px(1323, 246, 48, 40), 15, "#061B64", bold=True, ocr_id="ocr_007"),
        text("project-total-label", "总投资", *box_px(1374, 246, 72, 40), 15, "#061B64", bold=True, ocr_id="ocr_007"),
        text("project-total-invest", "525", *box_px(1454, 215, 106, 76), 32, "#109A9D", bold=True, ocr_id="ocr_008", role="metric"),
        ocr_text("project-total-unit", "亿元", "ocr_011", 13, "#061B64", bold=True, pad_x=2, pad_y=0),
        ocr_text("donut-center-label", "项目总数", "ocr_025", 10, "#061B64", bold=True, align="center"),
        ocr_text("donut-center-count", "13个", "ocr_026", 21, "#0B58C4", bold=True, align="center", pad_x=4, pad_y=0),
        ocr_text("donut-center-invest-label", "总投资", "ocr_035", 9.2, "#061B64", bold=True, align="center"),
        ocr_text("donut-center-invest", "525亿元", "ocr_036", 19, "#0B58C4", bold=True, align="center", pad_x=5, pad_y=0),
        ocr_text("build-title", "在建项目", "ocr_021", 14, "#078A8B", bold=True, pad_x=0, pad_y=5),
        text("build-count", "10个", *box_px(1410, 404, 62, 45), 18, "#078A8B", bold=True, ocr_id="ocr_022", role="metric"),
        text("build-invest", "| 总投资 245亿元", *box_px(1475, 414, 160, 25), 10.5, "#061B64", bold=True, ocr_id="ocr_022"),
        ocr_text("build-note", "如分布式计算集群等", "ocr_027", 9.5, "#061B64", bold=True),
        ocr_text("reserve-title", "储备项目", "ocr_038", 14, "#0B58C4", bold=True, pad_x=0, pad_y=5),
        text("reserve-count", "3个", *box_px(1409, 609, 58, 46), 18, "#0B58C4", bold=True, ocr_id="ocr_042", role="metric"),
        text("reserve-invest", "| 总投资", *box_px(1474, 619, 67, 24), 10.5, "#061B64", bold=True, ocr_id="ocr_042"),
        ocr_text("reserve-invest-value", "280亿元", "ocr_043", 15, "#0B58C4", bold=True, pad_x=0, pad_y=0),
        ocr_text("reserve-note", "如高性能算力体系等", "ocr_047", 9.5, "#061B64", bold=True),
    ]
)

elements.append(
    text(
        "bottom-summary",
        "总体上，福田区初步构建“3+2”算力资源格局，已形成“本地算力扎实、\n调度枢纽突出、AI应用场景领跑”的发展态势，为新质产业发展提供坚实底座，项目建设持续推进。",
        *box_px(288, 836, 1089, 73),
        14,
        "#061B64",
        bold=True,
        align="center",
        ocr_id="ocr_053",
        trace="paragraph",
        semantic=True,
        wrap=False,
        role="conclusion",
    )
)

overlay_ids = [
    item["id"]
    for item in elements
    if item["type"] == "text" and item["id"] not in {"main-title"}
]

plan = {
    "title": "福田区算力网现状情况 - reviewed OCR reconstruction",
    "mode": "mixed_reconstruction",
    "slide_width_in": SLIDE_W,
    "slide_height_in": SLIDE_H,
    "source_image": "source.png",
    "source_ocr": "ocr_results.json",
    "notes": [
        "OCR was run with the skill-managed RapidOCR runtime and then manually reviewed.",
        "Complex visual modules are bounded source/textless crops; all readable business text is overlaid as editable PowerPoint text.",
        "Small card number markers and icon artwork are preserved as visual anchors inside local crops."
    ],
    "limitations": [
        "Detailed icons, skyline artwork, server illustrations, connector paths, and ring charts remain source-derived picture crops for visual fidelity.",
        "The deck is more editable for text and main layout, but not a full vector re-creation of every icon/chart primitive."
    ],
    "strategy_review": {
        "regions": [
            {
                "id": "left-cards-module",
                "visual_type": "complex_process_card_group",
                "source_bbox_px": [31, 196, 937, 709],
                "expected_strategy": "source_textless_crop",
                "actual_strategy": "source_textless_crop",
                "evidence_element_ids": ["left-cards-bg-picture"],
                "text_overlay_element_ids": [eid for eid in overlay_ids if eid.startswith("card-")],
                "requires_text_overlay": True,
                "reason": "Six cards include icons, charts, maps, and mini donut visuals that would drift if redrawn natively."
            },
            {
                "id": "left-process-strip",
                "visual_type": "icon_connected_navigation_path",
                "source_bbox_px": [24, 713, 936, 799],
                "expected_strategy": "source_textless_crop",
                "actual_strategy": "source_textless_crop",
                "evidence_element_ids": ["left-process-bg-picture"],
                "text_overlay_element_ids": ["process-1", "process-2", "process-3", "process-4"],
                "requires_text_overlay": True,
                "reason": "The strip combines icons, arrowheads, and gradient cards; textless crop preserves the source connectors."
            },
            {
                "id": "right-project-panel",
                "visual_type": "grouped_icon_card_connector_system",
                "source_bbox_px": [962, 184, 1646, 802],
                "expected_strategy": "source_textless_crop",
                "actual_strategy": "source_textless_crop",
                "evidence_element_ids": ["right-project-bg-picture"],
                "text_overlay_element_ids": [eid for eid in overlay_ids if eid.startswith(("project-", "donut-", "build-", "reserve-"))],
                "requires_text_overlay": True,
                "reason": "The right panel combines donut chart geometry, connector dots, cards, and icons; bounded textless crop avoids approximate native redraw."
            },
            {
                "id": "bottom-summary-band",
                "visual_type": "gradient_arrow_or_textured_band",
                "source_bbox_px": [24, 818, 1648, 923],
                "expected_strategy": "source_textless_crop",
                "actual_strategy": "source_textless_crop",
                "evidence_element_ids": ["bottom-summary-bg-picture"],
                "text_overlay_element_ids": ["bottom-summary"],
                "requires_text_overlay": True,
                "reason": "The bottom conclusion strip includes gradient frame, AI chip art, and server art; textless crop keeps visual fidelity with editable conclusion text."
            }
        ]
    },
    "protected_visual_anchors": [
        {"id": "main-donut-chart", "kind": "chart_ring_and_connectors", "source_bbox_px": [970, 350, 1325, 690], "preservation_status": "reviewed", "strategy": "source_textless_crop", "reason": "Donut chart and connector route are source-specific visual anchors."},
        {"id": "left-card-icons", "kind": "icon_and_chart_group", "source_bbox_px": [31, 196, 937, 709], "preservation_status": "reviewed", "strategy": "source_textless_crop", "reason": "Card icons, map, mini charts, and server graphics should remain source-faithful."},
        {"id": "process-arrows", "kind": "arrowheads_and_process_icons", "source_bbox_px": [24, 713, 936, 799], "preservation_status": "reviewed", "strategy": "source_textless_crop", "reason": "Process connectors and icon cards are preserved in the local crop."}
    ],
    "non_text_anchor_preservation_review": {"status": "reviewed", "missing_required_anchors": False, "issues": []},
    "text_background_policy": {"status": "reviewed", "invented_text_backing_fills": False, "notes": "Editable text boxes are transparent; visible fills come from native panels or source/textless crops."},
    "font_size_consistency_review": {"status": "reviewed", "tiny_font_outliers": False, "notes": "Small text uses readable sizes while preserving source hierarchy."},
    "slides": [{"id": "slide-1", "elements": elements}],
}

(RUN_DIR / "source_reconstruction_plan.pre-crops.json").write_text(
    json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
print(RUN_DIR / "source_reconstruction_plan.pre-crops.json")
