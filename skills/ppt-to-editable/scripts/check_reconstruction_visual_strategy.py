#!/usr/bin/env python3
"""Check native-vs-crop decisions in a reconstruction plan."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from visual_strategy_rules import (  # noqa: E402
    GENERATED_TRANSPARENT_STRATEGIES,
    SOURCE_CROP_STRATEGIES,
    TEXTLESS_STRATEGIES,
    full_slide_textless_background_issue,
    is_generated_transparent_strategy,
    is_high_risk_visual_type,
    is_native_strategy,
    normalized,
)


STRUCTURED_TEXT_THRESHOLD = 12
STRUCTURED_TEXTLESS_CROP_THRESHOLD = 2
MAX_STRUCTURED_TEXTLESS_COVERAGE = 0.55
MIN_NATIVE_STRUCTURAL_OBJECTS = 8
MIN_LOCAL_CROP_PPI = 150.0


def load_plan(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def slide_elements(plan: dict[str, Any]) -> list[dict[str, Any]]:
    elements: list[dict[str, Any]] = []
    for slide_index, slide in enumerate(plan.get("slides", []), start=1):
        for element_index, element in enumerate(slide.get("elements", []), start=1):
            copy = dict(element)
            copy["_slide_index"] = slide_index
            copy["_element_index"] = element_index
            elements.append(copy)
    return elements


def elements_by_id(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(element.get("id")): element for element in slide_elements(plan) if element.get("id") is not None}


def strategy_regions(plan: dict[str, Any]) -> list[dict[str, Any]]:
    regions: list[dict[str, Any]] = []
    review = plan.get("strategy_review")
    if isinstance(review, dict):
        for region in review.get("regions", []) or []:
            if isinstance(region, dict):
                regions.append(region)
    for slide_index, slide in enumerate(plan.get("slides", []), start=1):
        review = slide.get("strategy_review")
        if isinstance(review, dict):
            for region in review.get("regions", []) or []:
                if isinstance(region, dict):
                    copy = dict(region)
                    copy.setdefault("slide_index", slide_index)
                    regions.append(copy)
    return regions


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def is_textless_picture(element: dict[str, Any] | None) -> bool:
    if not element or element.get("type") != "picture":
        return False
    source = element.get("source") if isinstance(element.get("source"), dict) else {}
    return normalized(source.get("kind", "")) in TEXTLESS_STRATEGIES


def is_generated_transparent_picture(element: dict[str, Any] | None) -> bool:
    if not element or element.get("type") != "picture":
        return False
    source = element.get("source") if isinstance(element.get("source"), dict) else {}
    return normalized(source.get("kind", "")) in GENERATED_TRANSPARENT_STRATEGIES


def is_text_element(element: dict[str, Any] | None) -> bool:
    return bool(element and element.get("type") == "text")


def source_crop_box(element: dict[str, Any]) -> tuple[float, float, float, float] | None:
    source = element.get("source") if isinstance(element.get("source"), dict) else {}
    values = source.get("source_crop_px")
    if not isinstance(values, list) or len(values) != 4:
        return None
    try:
        x1, y1, x2, y2 = (float(value) for value in values)
    except (TypeError, ValueError):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def element_area_ratio(element: dict[str, Any], plan: dict[str, Any]) -> float | None:
    slide_w = float(plan.get("slide_width_in", 0) or 0)
    slide_h = float(plan.get("slide_height_in", 0) or 0)
    if slide_w <= 0 or slide_h <= 0:
        return None
    try:
        width = float(element.get("w", 0) or 0)
        height = float(element.get("h", 0) or 0)
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return min(width * height / (slide_w * slide_h), 1.0)


def structured_raster_fallback_issue(plan: dict[str, Any]) -> dict[str, Any] | None:
    """Reject card/grid slides whose layout is mostly blurred textless crops.

    Textless crops are valid for detailed artwork. They are not a substitute for
    native cards, dividers, rules, and simple connectors on a structured page.
    """
    if "reconstruction" not in str(plan.get("mode", "")).lower():
        return None
    elements = slide_elements(plan)
    textless = [element for element in elements if is_textless_picture(element)]
    text_count = sum(1 for element in elements if is_text_element(element))
    native_count = sum(1 for element in elements if element.get("type") in {"shape", "line", "table"})
    coverage = sum(element_area_ratio(element, plan) or 0.0 for element in textless)
    if (
        text_count < STRUCTURED_TEXT_THRESHOLD
        or len(textless) < STRUCTURED_TEXTLESS_CROP_THRESHOLD
        or coverage <= MAX_STRUCTURED_TEXTLESS_COVERAGE
        or native_count >= MIN_NATIVE_STRUCTURAL_OBJECTS
    ):
        return None
    return {
        "text_count": text_count,
        "textless_crop_count": len(textless),
        "textless_crop_area_ratio": round(coverage, 4),
        "native_structural_objects": native_count,
        "max_textless_crop_area_ratio": MAX_STRUCTURED_TEXTLESS_COVERAGE,
        "min_native_structural_objects": MIN_NATIVE_STRUCTURAL_OBJECTS,
    }


def low_resolution_local_crop_issues(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Find local crops that are too soft at their requested PowerPoint size."""
    issues: list[dict[str, Any]] = []
    for element in slide_elements(plan):
        if element.get("type") != "picture":
            continue
        source = element.get("source") if isinstance(element.get("source"), dict) else {}
        if normalized(source.get("kind", "")) not in TEXTLESS_STRATEGIES | SOURCE_CROP_STRATEGIES:
            continue
        crop = source_crop_box(element)
        if crop is None:
            continue
        try:
            width_in = float(element.get("w", 0) or 0)
            height_in = float(element.get("h", 0) or 0)
        except (TypeError, ValueError):
            continue
        if width_in <= 0 or height_in <= 0:
            continue
        crop_w = crop[2] - crop[0]
        crop_h = crop[3] - crop[1]
        ppi = min(crop_w / width_in, crop_h / height_in)
        area_ratio = element_area_ratio(element, plan) or 0.0
        # Ignore tiny icon crops; this gate targets visible layout modules.
        if area_ratio >= 0.025 and ppi < MIN_LOCAL_CROP_PPI:
            issues.append({
                "element_id": element.get("id"),
                "effective_ppi": round(ppi, 1),
                "minimum_ppi": MIN_LOCAL_CROP_PPI,
                "area_ratio": round(area_ratio, 4),
                "source_crop_px": [round(value, 1) for value in crop],
            })
    return issues


def warning(region: dict[str, Any], warning_type: str, **extra: Any) -> dict[str, Any]:
    payload = {
        "id": str(region.get("id", "strategy-region")),
        "warning": warning_type,
        "visual_type": region.get("visual_type"),
        "expected_strategy": region.get("expected_strategy"),
        "actual_strategy": region.get("actual_strategy"),
    }
    payload.update(extra)
    return payload


def check_region(region: dict[str, Any], element_map: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    region_id = str(region.get("id", "")).strip()
    visual_type = str(region.get("visual_type", "")).strip()
    expected_strategy = str(region.get("expected_strategy", "")).strip()
    actual_strategy = str(region.get("actual_strategy", "")).strip()
    evidence_ids = as_list(region.get("evidence_element_ids"))
    overlay_ids = as_list(region.get("text_overlay_element_ids"))

    if not region_id:
        warnings.append(warning(region, "strategy_region_missing_id"))
    if not visual_type:
        warnings.append(warning(region, "strategy_region_missing_visual_type"))
    if not expected_strategy:
        warnings.append(warning(region, "strategy_region_missing_expected_strategy"))
    if not actual_strategy:
        warnings.append(warning(region, "strategy_region_missing_actual_strategy"))

    expected = normalized(expected_strategy)

    for element_id in evidence_ids:
        if element_id not in element_map:
            warnings.append(warning(region, "evidence_element_missing", element_id=element_id))
    for element_id in overlay_ids:
        if element_id not in element_map:
            warnings.append(warning(region, "text_overlay_element_missing", element_id=element_id))

    high_risk = is_high_risk_visual_type(visual_type)
    if high_risk and is_native_strategy(actual_strategy):
        warnings.append(warning(region, "native_redraw_used_for_high_risk_region"))

    if expected in TEXTLESS_STRATEGIES:
        textless_evidence = [element_id for element_id in evidence_ids if is_textless_picture(element_map.get(element_id))]
        if not textless_evidence:
            warnings.append(warning(region, "expected_textless_crop_missing", evidence_element_ids=evidence_ids))

        requires_text_overlay = bool(region.get("requires_text_overlay", True))
        if requires_text_overlay:
            text_overlays = [element_id for element_id in overlay_ids if is_text_element(element_map.get(element_id))]
            if not text_overlays:
                warnings.append(warning(region, "textless_crop_text_overlay_missing", text_overlay_element_ids=overlay_ids))

    if is_generated_transparent_strategy(expected):
        generated_evidence = [
            element_id
            for element_id in evidence_ids
            if is_generated_transparent_picture(element_map.get(element_id))
        ]
        if not generated_evidence:
            warnings.append(
                warning(
                    region,
                    "expected_generated_transparent_asset_missing",
                    evidence_element_ids=evidence_ids,
                )
            )

    if expected in SOURCE_CROP_STRATEGIES and not evidence_ids:
        warnings.append(warning(region, "source_crop_evidence_missing"))

    return warnings


def check_plan(plan: dict[str, Any], require_strategy_review: bool = False) -> dict[str, Any]:
    regions = strategy_regions(plan)
    element_map = elements_by_id(plan)
    warnings: list[dict[str, Any]] = []

    if require_strategy_review and not regions:
        warnings.append({"id": "strategy_review", "warning": "strategy_review_missing"})

    for region in regions:
        warnings.extend(check_region(region, element_map))

    full_slide_issue = full_slide_textless_background_issue(plan)
    if full_slide_issue:
        warnings.append(
            {
                "id": "strategy_review",
                "warning": "full_slide_textless_background_disguised_as_region_crops",
                **full_slide_issue,
            }
        )

    raster_issue = structured_raster_fallback_issue(plan)
    if raster_issue:
        warnings.append({"id": "fidelity", "warning": "structured_layout_rasterized_as_textless_crops", **raster_issue})

    for crop_issue in low_resolution_local_crop_issues(plan):
        warnings.append({"id": crop_issue["element_id"], "warning": "local_source_crop_effective_ppi_too_low", **crop_issue})

    by_type: dict[str, int] = {}
    for item in warnings:
        by_type[item["warning"]] = by_type.get(item["warning"], 0) + 1

    return {
        "tool": "check_reconstruction_visual_strategy.py",
        "status": "warnings" if warnings else "pass",
        "summary": {
            "regions": len(regions),
            "warning_count": len(warnings),
            "warnings_by_type": by_type,
        },
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Check native-vs-crop visual strategy decisions.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--require-strategy-review", action="store_true")
    args = parser.parse_args()

    report = check_plan(load_plan(args.plan), require_strategy_review=args.require_strategy_review)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], **report["summary"]}, ensure_ascii=False))
    raise SystemExit(0 if report["status"] == "pass" else 2)


if __name__ == "__main__":
    main()
