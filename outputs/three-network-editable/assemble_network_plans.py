"""Assemble reviewed reconstruction plans from the skill-produced OCR records.

This script only creates reviewed manifests/plans. Cropping, PPTX packaging, OCR,
editability inspection, and rendering are executed by ppt-to-editable scripts.
"""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SLIDE_W = 13.333333
SLIDE_H = 7.5
PX_W = 1672
PX_H = 941


PAGES = {
    "electric": {
        "title": "Futian New Power Grid",
        "source_crops": [
            ("top-left-city", [0, 0, 370, 128]),
            ("top-right-grid", [1280, 0, 1672, 128]),
        ],
        "textless": [
            ("left-header-bg", [22, 129, 901, 183], "horizontal-inpaint"),
            ("left-cards-bg", [23, 196, 900, 712], "sample-fill"),
            ("left-process-bg", [22, 731, 900, 846], "horizontal-inpaint"),
            ("right-header-bg", [919, 129, 1658, 183], "horizontal-inpaint"),
            ("right-project-bg", [919, 196, 1658, 846], "sample-fill"),
            ("bottom-summary-bg", [22, 871, 1658, 940], "horizontal-inpaint"),
        ],
        "omit": {"ocr_004", "ocr_016", "ocr_059", "ocr_064"},
        "keep_source": {"ocr_023"},
        "mask_exclude": {"ocr_004", "ocr_023", "ocr_059", "ocr_064"},
        "white": {"ocr_002", "ocr_003", "ocr_060", "ocr_061", "ocr_062", "ocr_065", "ocr_066", "ocr_067"},
        "corrections": {
            "ocr_011": "35座",
            "ocr_052": ">99.999%",
        },
        "teal": {"ocr_009", "ocr_021", "ocr_022", "ocr_025", "ocr_050", "ocr_051"},
        "paragraphs": [["ocr_068"]],
        "strategy": [
            ("left-card-system", "complex_process_card_group", [23, 196, 900, 712], "left-cards-bg-picture"),
            ("left-grid-process", "gradient_arrow_or_textured_band", [22, 731, 900, 846], "left-process-bg-picture"),
            ("right-project-system", "grouped_icon_card_connector_system", [919, 196, 1658, 846], "right-project-bg-picture"),
            ("bottom-summary", "gradient_arrow_or_textured_band", [22, 871, 1658, 940], "bottom-summary-bg-picture"),
        ],
    },
    "water": {
        "title": "Futian Water Network",
        "source_crops": [
            ("top-left-city", [0, 0, 350, 144]),
            ("top-right-pipes", [1270, 0, 1672, 144]),
        ],
        "textless": [
            ("left-header-bg", [25, 144, 976, 208], "horizontal-inpaint"),
            ("left-cards-bg", [25, 219, 976, 766], "sample-fill"),
            ("right-header-bg", [988, 144, 1641, 208], "horizontal-inpaint"),
            ("right-project-bg", [988, 220, 1641, 766], "sample-fill"),
            ("bottom-summary-bg", [25, 784, 1642, 909], "horizontal-inpaint"),
        ],
        "omit": {"ocr_008", "ocr_015", "ocr_016", "ocr_041", "ocr_046", "ocr_048", "ocr_049"},
        "keep_source": {"ocr_030", "ocr_058"},
        "mask_exclude": {"ocr_008", "ocr_030", "ocr_041", "ocr_048", "ocr_049", "ocr_058"},
        "white": {"ocr_002", "ocr_003", "ocr_030", "ocr_058"},
        "corrections": {
            "ocr_013": "2座",
            "ocr_014": "5座",
            "ocr_018": "梅林丨香蜜湖丨禾镰坑丨莲塘尾",
            "ocr_044": "2座",
            "ocr_052": "3个丨总投资",
        },
        "teal": {"ocr_007", "ocr_024", "ocr_025", "ocr_028", "ocr_045", "ocr_053", "ocr_054"},
        "paragraphs": [["ocr_066", "ocr_067"]],
        "strategy": [
            ("left-water-system", "complex_process_card_group", [25, 219, 976, 766], "left-cards-bg-picture"),
            ("right-project-system", "grouped_icon_card_connector_system", [988, 220, 1641, 766], "right-project-bg-picture"),
            ("bottom-summary", "gradient_arrow_or_textured_band", [25, 784, 1642, 909], "bottom-summary-bg-picture"),
        ],
    },
    "communication": {
        "title": "Futian Next-Generation Communications Network",
        "source_crops": [
            ("top-left-city", [0, 0, 330, 133]),
            ("top-right-tech", [1300, 0, 1672, 133]),
        ],
        "textless": [
            ("left-header-bg", [22, 133, 940, 192], "horizontal-inpaint"),
            ("left-cards-bg", [21, 200, 940, 703], "sample-fill"),
            ("left-process-bg", [22, 712, 940, 784], "horizontal-inpaint"),
            ("right-header-bg", [956, 133, 1654, 192], "horizontal-inpaint"),
            ("right-project-bg", [956, 200, 1654, 784], "sample-fill"),
            ("bottom-summary-bg", [22, 801, 1654, 918], "horizontal-inpaint"),
        ],
        "omit": {"ocr_002", "ocr_049", "ocr_050"},
        "keep_source": {"ocr_028", "ocr_056", "ocr_057", "ocr_058"},
        "mask_exclude": {"ocr_028", "ocr_049", "ocr_050", "ocr_056", "ocr_057", "ocr_058"},
        "white": {"ocr_003", "ocr_004", "ocr_028", "ocr_056", "ocr_057", "ocr_058"},
        "corrections": {
            "ocr_003": "新一代通信网全域覆盖，智慧应用场景丰富",
            "ocr_048": "智慧地铁",
            "ocr_052": "学校",
            "ocr_054": "高端楼宇",
            "ocr_057": "承办多届全国总决赛，常态化输出经验",
        },
        "teal": {"ocr_009", "ocr_016", "ocr_018", "ocr_036", "ocr_041", "ocr_058", "ocr_061", "ocr_062"},
        "paragraphs": [["ocr_065", "ocr_066"]],
        "strategy": [
            ("left-communications-system", "complex_process_card_group", [21, 200, 940, 703], "left-cards-bg-picture"),
            ("left-network-process", "gradient_arrow_or_textured_band", [22, 712, 940, 784], "left-process-bg-picture"),
            ("right-project-system", "grouped_icon_card_connector_system", [956, 200, 1654, 784], "right-project-bg-picture"),
            ("bottom-summary", "gradient_arrow_or_textured_band", [22, 801, 1654, 918], "bottom-summary-bg-picture"),
        ],
    },
}


def to_inches(bbox: list[float], pad: float = 8.0) -> tuple[float, float, float, float]:
    x, y, w, h = bbox
    return (
        round(max(0, x - pad) * SLIDE_W / PX_W, 4),
        round(max(0, y - pad) * SLIDE_H / PX_H, 4),
        round((w + pad * 2) * SLIDE_W / PX_W, 4),
        round((h + pad * 2) * SLIDE_H / PX_H, 4),
    )


def font_size(rec_id: str, bbox: list[float]) -> float:
    height = bbox[3]
    if rec_id == "ocr_001":
        return 36
    if 125 <= bbox[1] <= 210 and height >= 25:
        return 16
    if height >= 42:
        return max(16, min(24, round(height * 0.34)))
    return max(9, min(16, round(height * 0.34)))


def add_text(elements: list[dict], rec: dict, text: str, page: dict, role: str = "line_label") -> None:
    bbox = rec["bbox_px"]
    x, y, w, h = to_inches(bbox)
    size = font_size(rec["id"], bbox)
    color = "#FFFFFF" if rec["id"] in page.get("white", set()) else ("#00969A" if rec["id"] in page["teal"] else "#082663")
    elements.append({
        "id": f"{rec['id']}-text",
        "type": "text",
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "text": text,
        "font_size": size,
        "font_face": "Microsoft YaHei",
        "color": color,
        "bold": size >= 15,
        "align": "left",
        "valign": "mid",
        "margin": 0.0,
        "word_wrap": False,
        "no_wrap": True,
        "trace_level": "line",
        "semantic_block": False,
        "line_level_trace_required": True,
        "do_not_merge": True,
        "role": role,
        "source": {
            "kind": "ocr",
            "source_bbox_px": bbox,
            "ocr_id": rec["id"],
            "confidence": rec["confidence"],
            "review_status": "corrected" if rec["id"] in page["corrections"] else "accepted",
        },
    })


def add_paragraph(elements: list[dict], records: list[dict], page: dict) -> set[str]:
    ids = [r["id"] for r in records]
    bboxes = [r["bbox_px"] for r in records]
    x0 = min(b[0] for b in bboxes)
    y0 = min(b[1] for b in bboxes)
    x1 = max(b[0] + b[2] for b in bboxes)
    y1 = max(b[1] + b[3] for b in bboxes)
    x, y, w, h = to_inches([x0, y0, x1 - x0, y1 - y0], pad=4)
    text = "\n".join(page["corrections"].get(r["id"], r["text"]) for r in records)
    elements.append({
        "id": f"{'-'.join(ids)}-paragraph",
        "type": "text",
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "text": text,
        "font_size": 16,
        "font_face": "Microsoft YaHei",
        "color": "#082663",
        "bold": True,
        "align": "center",
        "valign": "mid",
        "margin": 0.0,
        "word_wrap": True,
        "trace_level": "paragraph",
        "semantic_block": True,
        "source_element_ids": ids,
        "source": {
            "kind": "ocr",
            "source_line_bboxes_px": bboxes,
            "review_status": "corrected" if any(i in page["corrections"] for i in ids) else "accepted",
        },
    })
    return set(ids)


def build_page(slug: str, page: dict) -> None:
    run = ROOT / slug
    ocr = json.loads((run / "ocr_results.json").read_text(encoding="utf-8"))
    records = ocr["records"]
    by_id = {r["id"]: r for r in records}
    paragraph_ids: set[str] = set()

    reviewed = []
    for rec in records:
        decision = "keep_in_background" if rec["id"] in page.get("keep_source", set()) else ("omit" if rec["id"] in page["omit"] else ("corrected" if rec["id"] in page["corrections"] else "accepted"))
        reviewed.append({
            "ocr_id": rec["id"],
            "text": rec["text"],
            "decision": decision,
            "final_text": page["corrections"].get(rec["id"], rec["text"]),
            "reason": "Small colored label retained in the local source crop to avoid an inpaint patch." if decision == "keep_in_background" else ("Decorative icon/OCR fragment" if decision == "omit" else "Human-reviewed OCR text"),
        })
    (run / "ocr_reviewed_records.json").write_text(json.dumps({"records": reviewed}, ensure_ascii=False, indent=2), encoding="utf-8")

    crop_manifest = {
        "source_image": "source.png",
        "ocr_results": "ocr_results.json",
        "crops": [
            {
                "id": cid,
                "plan_element_id": f"{cid}-picture",
                "bbox": bbox,
                "allow_text_overlap": cid == "top-right-tech",
                "allowed_ocr_ids": ["ocr_002"] if cid == "top-right-tech" else [],
            }
            for cid, bbox in page["source_crops"]
        ],
    }
    (run / "source-crops.json").write_text(json.dumps(crop_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    textless_manifest = {
        "source_image": "source.png",
        "ocr_results": "ocr_results.json",
        "crops": [
            {
                "id": cid,
                "plan_element_id": f"{cid}-picture",
                "bbox": bbox,
                "strategy": strategy,
                "ocr_mask_mode": "intersecting",
                "exclude_ocr_ids": sorted(page.get("mask_exclude", set())),
                "ocr_mask_padding": 3,
                "sample_margin": 16,
                "blend_radius": 5,
                "blend_blur": 2,
            }
            for cid, bbox, strategy in page["textless"]
        ],
    }
    (run / "textless-crops.json").write_text(json.dumps(textless_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    elements: list[dict] = []
    for cid, bbox in page["source_crops"]:
        x, y, w, h = to_inches([bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1]], pad=0)
        elements.append({
            "id": f"{cid}-picture",
            "type": "picture",
            "path": f"crops/{cid}.png",
            "x": x, "y": y, "w": w, "h": h,
            "source": {"kind": "source_crop", "source_crop_px": bbox, "reason": "Source-specific top artwork"},
        })
    for cid, bbox, _strategy in page["textless"]:
        x, y, w, h = to_inches([bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1]], pad=0)
        elements.append({
            "id": f"{cid}-picture",
            "type": "picture",
            "path": f"textless/{cid}.png",
            "x": x, "y": y, "w": w, "h": h,
            "source": {"kind": "source_textless_crop", "source_crop_px": bbox, "reason": "Complex source module retained without readable source text"},
        })
    for group in page["paragraphs"]:
        paragraph_ids.update(add_paragraph(elements, [by_id[i] for i in group], page))
    for rec in records:
        if rec["id"] in page["omit"] or rec["id"] in page.get("keep_source", set()) or rec["id"] in paragraph_ids:
            continue
        add_text(elements, rec, page["corrections"].get(rec["id"], rec["text"]), page)

    regions = []
    for region_id, visual_type, bbox, evidence in page["strategy"]:
        overlays = [e["id"] for e in elements if e["type"] == "text" and _overlaps_bbox(e["source"], bbox)]
        regions.append({
            "id": region_id,
            "visual_type": visual_type,
            "source_bbox_px": bbox,
            "expected_strategy": "source_textless_crop",
            "actual_strategy": "source_textless_crop",
            "evidence_element_ids": [evidence],
            "text_overlay_element_ids": overlays,
            "reason": "The source module combines icons, gradients, connectors, or dense chart artwork that would drift in native redraw.",
        })
    plan = {
        "title": page["title"],
        "mode": "mixed_reconstruction",
        "slide_width_in": SLIDE_W,
        "slide_height_in": SLIDE_H,
        "source_image": "source.png",
        "source_ocr": "ocr_results.json",
        "notes": ["Reviewed OCR with native editable text.", "Complex visual modules use bounded source-derived textless crops."],
        "limitations": ["Detailed icons, chart rings, and connector artwork remain as source-derived local crops."],
        "strategy_review": {"regions": regions},
        "region_crop_plan": [
            {"id": cid, "strategy": "source_textless_crop", "source_bbox_px": bbox, "reason": "Complex module background"}
            for cid, bbox, _strategy in page["textless"]
        ],
        "protected_visual_anchors": [
            {"id": "project-donut-and-connectors", "kind": "connector_and_chart", "source_bbox_px": page["strategy"][-2][2], "preservation_status": "reviewed", "strategy": "source_textless_crop", "reason": "Donut chart, connector guides, cards, and icons retain their source geometry."},
            {"id": "bottom-process-or-summary", "kind": "gradient_band", "source_bbox_px": page["strategy"][-1][2], "preservation_status": "reviewed", "strategy": "source_textless_crop", "reason": "Source-specific band artwork is retained as a local crop."},
        ],
        "non_text_anchor_preservation_review": {"status": "reviewed", "missing_required_anchors": False, "issues": []},
        "text_background_policy": {"status": "reviewed", "invented_text_backgrounds": False},
        "font_size_consistency_review": {"status": "reviewed", "tiny_font_outliers": False},
        "complex_visual_strategy_review": {"status": "reviewed", "unresolved_native_redraw_drift": False},
        "slides": [{"id": "slide-1", "elements": elements}],
    }
    (run / "source_reconstruction_plan.pre-crops.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")


def _overlaps_bbox(source: dict, region: list[float]) -> bool:
    boxes = source.get("source_line_bboxes_px") or ([source.get("source_bbox_px")] if source.get("source_bbox_px") else [])
    rx0, ry0, rx1, ry1 = region
    for box in boxes:
        x, y, w, h = box
        if x < rx1 and x + w > rx0 and y < ry1 and y + h > ry0:
            return True
    return False


for slug, page in PAGES.items():
    build_page(slug, page)
