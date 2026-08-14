#!/usr/bin/env python3
"""Validate a full-slide review of non-geometric visual assets.

The conversion agent supplies semantic recognition. This deterministic gate
prevents recognized visual anchors from silently falling back to rough Unicode
glyphs or low-fidelity native redraws during packaging.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image


GENERATED_STRATEGY = "generate_transparent"
VALID_STRATEGIES = {"native_geometry", GENERATED_STRATEGY, "skip_decorative"}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def all_elements(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items: dict[str, dict[str, Any]] = {}
    for slide in plan.get("slides", []):
        for element in slide.get("elements", []):
            if isinstance(element, dict) and element.get("id"):
                items[str(element["id"])] = element
    return items


def source_crop_pictures(plan: dict[str, Any]) -> set[str]:
    crop_ids: set[str] = set()
    for element_id, element in all_elements(plan).items():
        if str(element.get("type", "")).lower() not in {"picture", "image"}:
            continue
        source = element.get("source")
        kind = str(source.get("kind", "")) if isinstance(source, dict) else ""
        if kind != "generated_transparent_asset":
            crop_ids.add(element_id)
    return crop_ids


def review_assets(review: dict[str, Any]) -> list[dict[str, Any]]:
    assets = review.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError("visual asset review needs an assets array")
    return [item for item in assets if isinstance(item, dict)]


def high_confidence_candidate_ids(path: Path | None) -> set[str]:
    if path is None or not path.exists():
        return set()
    payload = load_json(path)
    return {
        str(item.get("element_id"))
        for item in payload.get("candidates", [])
        if isinstance(item, dict) and str(item.get("confidence", "")).lower() == "high" and item.get("element_id")
    }


def target_size(spec: dict[str, Any]) -> tuple[float, float] | None:
    value = spec.get("target_size_in")
    if not isinstance(value, list) or len(value) != 2:
        return None
    try:
        width, height = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


def audit(
    plan_path: Path,
    review_path: Path,
    source_path: Path | None = None,
    candidates_path: Path | None = None,
) -> dict[str, Any]:
    plan = load_json(plan_path)
    review = load_json(review_path)
    elements = all_elements(plan)
    issues: list[dict[str, Any]] = []
    audited: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    reviewed_source_elements: set[str] = set()

    image_size: list[int] | None = None
    if source_path is not None and source_path.exists():
        with Image.open(source_path) as image:
            image_size = [image.width, image.height]

    for index, spec in enumerate(review_assets(review)):
        asset_id = str(spec.get("id", "")).strip()
        strategy = str(spec.get("strategy", "")).strip().lower()
        source_ids = [str(value) for value in spec.get("source_element_ids", []) if str(value)]
        missing_fields = [
            name
            for name in ("id", "visual_type", "strategy", "reason")
            if not spec.get(name)
        ]
        if missing_fields:
            issues.append({"index": index, "issue": "missing_required_fields", "fields": missing_fields})
        if not asset_id or asset_id in seen_ids:
            issues.append({"index": index, "id": asset_id, "issue": "missing_or_duplicate_asset_id"})
        seen_ids.add(asset_id)
        if strategy not in VALID_STRATEGIES:
            issues.append({"id": asset_id, "issue": "unsupported_strategy", "strategy": strategy})
        missing_elements = [element_id for element_id in source_ids if element_id not in elements]
        if missing_elements:
            issues.append({"id": asset_id, "issue": "unknown_source_element_ids", "ids": missing_elements})
        reviewed_source_elements.update(source_ids)

        size = target_size(spec)
        if strategy == GENERATED_STRATEGY:
            if not spec.get("asset_id"):
                issues.append({"id": asset_id, "issue": "generated_asset_id_missing"})
            if not size:
                issues.append({"id": asset_id, "issue": "generated_target_size_missing"})
            if not spec.get("source_bbox_px"):
                issues.append({"id": asset_id, "issue": "generated_source_bbox_missing"})
        audited.append(
            {
                "id": asset_id,
                "visual_type": spec.get("visual_type"),
                "strategy": strategy,
                "source_element_ids": source_ids,
                "target_size_in": list(size) if size else None,
                "asset_id": spec.get("asset_id"),
                "reason": spec.get("reason"),
            }
        )

    unreviewed_crops = sorted(source_crop_pictures(plan) - reviewed_source_elements)
    for element_id in unreviewed_crops:
        issues.append({"id": element_id, "issue": "source_crop_not_in_visual_asset_review"})

    candidate_ids = high_confidence_candidate_ids(candidates_path)
    unreviewed_high_confidence = sorted(candidate_ids - reviewed_source_elements)
    for element_id in unreviewed_high_confidence:
        issues.append({"id": element_id, "issue": "high_confidence_visual_candidate_not_reviewed"})

    status = "pass" if not issues else "warnings"
    return {
        "status": status,
        "plan": str(plan_path.resolve()),
        "review": str(review_path.resolve()),
        "candidates": str(candidates_path.resolve()) if candidates_path else None,
        "source_image_size_px": image_size,
        "summary": {
            "reviewed_assets": len(audited),
            "generated_transparent_assets": sum(item["strategy"] == GENERATED_STRATEGY for item in audited),
            "native_geometry_assets": sum(item["strategy"] == "native_geometry" for item in audited),
            "skipped_decorative_assets": sum(item["strategy"] == "skip_decorative" for item in audited),
            "warning_count": len(issues),
            "unreviewed_high_confidence_candidates": len(unreviewed_high_confidence),
        },
        "assets": audited,
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit a reviewed visual-asset routing manifest.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--candidates", type=Path, help="candidate report from discover_visual_asset_candidates.py")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = audit(
        args.plan.resolve(),
        args.review.resolve(),
        args.source.resolve() if args.source else None,
        args.candidates.resolve() if args.candidates else None,
    )
    write_json(args.out.resolve(), report)
    print(json.dumps(report["summary"], ensure_ascii=False))
    if report["status"] != "pass":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
