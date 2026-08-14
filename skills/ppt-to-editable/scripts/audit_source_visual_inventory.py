#!/usr/bin/env python3
"""Gate source-image visual anchors that a reconstruction plan may omit entirely."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image


VALID_STRATEGIES = {"native_geometry", "generate_transparent", "skip_decorative"}
REQUIRED_REGION_FIELDS = {"id", "visual_type", "bbox_px", "importance", "recommended_strategy", "reason"}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def as_ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def valid_bbox(value: Any, image_size: tuple[int, int]) -> bool:
    if not isinstance(value, list) or len(value) != 4:
        return False
    try:
        x1, y1, x2, y2 = (float(item) for item in value)
    except (TypeError, ValueError):
        return False
    width, height = image_size
    return 0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height


def review_items(path: Path) -> list[dict[str, Any]]:
    payload = load_json(path)
    items = payload.get("assets", [])
    if not isinstance(items, list):
        raise ValueError("visual asset review needs an assets array")
    return [item for item in items if isinstance(item, dict)]


def final_generated_asset_ids(plan_path: Path | None) -> set[str]:
    if path_is_missing(plan_path):
        return set()
    assert plan_path is not None
    plan = load_json(plan_path)
    asset_ids: set[str] = set()
    for slide in plan.get("slides", []):
        if not isinstance(slide, dict):
            continue
        for element in slide.get("elements", []):
            if not isinstance(element, dict):
                continue
            source = element.get("source")
            if not isinstance(source, dict) or source.get("kind") != "generated_transparent_asset":
                continue
            asset_id = str(source.get("asset_id", "")).strip()
            if asset_id:
                asset_ids.add(asset_id)
    return asset_ids


def path_is_missing(path: Path | None) -> bool:
    return path is None or not path.exists()


def audit(
    inventory_path: Path,
    review_path: Path,
    source_path: Path,
    final_plan_path: Path | None = None,
) -> dict[str, Any]:
    inventory = load_json(inventory_path)
    regions = inventory.get("regions", [])
    if not isinstance(regions, list):
        raise ValueError("source visual inventory needs a regions array")
    with Image.open(source_path) as image:
        image_size = image.size

    issues: list[dict[str, Any]] = []
    reviewed_by_inventory_id: dict[str, list[dict[str, Any]]] = {}
    for item in review_items(review_path):
        for inventory_id in as_ids(item.get("source_inventory_ids")):
            reviewed_by_inventory_id.setdefault(inventory_id, []).append(item)

    generated_ids = final_generated_asset_ids(final_plan_path)
    checked: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw_region in enumerate(regions, start=1):
        if not isinstance(raw_region, dict):
            issues.append({"index": index, "issue": "invalid_inventory_region"})
            continue
        region_id = str(raw_region.get("id", "")).strip()
        missing = sorted(name for name in REQUIRED_REGION_FIELDS if not raw_region.get(name))
        if missing:
            issues.append({"index": index, "id": region_id, "issue": "inventory_region_missing_fields", "fields": missing})
        if not region_id or region_id in seen_ids:
            issues.append({"index": index, "id": region_id, "issue": "inventory_region_missing_or_duplicate_id"})
        seen_ids.add(region_id)
        if not valid_bbox(raw_region.get("bbox_px"), image_size):
            issues.append({"id": region_id, "issue": "inventory_region_invalid_bbox", "bbox_px": raw_region.get("bbox_px")})
        recommended = str(raw_region.get("recommended_strategy", "")).strip().lower()
        if recommended not in VALID_STRATEGIES:
            issues.append({"id": region_id, "issue": "inventory_region_invalid_strategy", "strategy": recommended})

        importance = str(raw_region.get("importance", "")).strip().lower()
        review_records = reviewed_by_inventory_id.get(region_id, [])
        if importance in {"critical", "high"} and len(review_records) != 1:
            issues.append(
                {
                    "id": region_id,
                    "issue": "high_importance_source_anchor_not_routed_once",
                    "review_record_count": len(review_records),
                }
            )
        if review_records:
            review = review_records[0]
            actual = str(review.get("strategy", "")).strip().lower()
            if actual != recommended:
                issues.append(
                    {
                        "id": region_id,
                        "issue": "source_anchor_strategy_mismatch",
                        "recommended_strategy": recommended,
                        "actual_strategy": actual,
                    }
                )
            asset_id = str(review.get("asset_id", "")).strip()
            if recommended == "generate_transparent" and not asset_id:
                issues.append({"id": region_id, "issue": "source_anchor_generated_asset_id_missing"})
            if final_plan_path and recommended == "generate_transparent" and asset_id not in generated_ids:
                issues.append(
                    {
                        "id": region_id,
                        "issue": "source_anchor_generated_asset_missing_from_final_plan",
                        "asset_id": asset_id,
                    }
                )
        checked.append(
            {
                "id": region_id,
                "visual_type": raw_region.get("visual_type"),
                "importance": importance,
                "recommended_strategy": recommended,
                "review_record_ids": [str(item.get("id", "")) for item in review_records],
            }
        )

    status = "pass" if not issues else "warnings"
    return {
        "status": status,
        "inventory": str(inventory_path.resolve()),
        "review": str(review_path.resolve()),
        "source": str(source_path.resolve()),
        "final_plan": str(final_plan_path.resolve()) if final_plan_path else None,
        "summary": {
            "inventory_regions": len(checked),
            "high_or_critical_regions": sum(item["importance"] in {"high", "critical"} for item in checked),
            "generated_regions": sum(item["recommended_strategy"] == "generate_transparent" for item in checked),
            "warning_count": len(issues),
        },
        "regions": checked,
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit source visual inventory coverage before and after PPT reconstruction.")
    parser.add_argument("inventory", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--final-plan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.inventory.resolve(), args.review.resolve(), args.source.resolve(), args.final_plan.resolve() if args.final_plan else None)
    write_json(args.out.resolve(), report)
    print(json.dumps(report["summary"], ensure_ascii=False))
    if report["status"] != "pass":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
