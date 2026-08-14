#!/usr/bin/env python3
"""Insert reviewed transparent generated assets into a reconstruction plan."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from PIL import Image


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def resolve_path(value: str, base: Path) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def resource_ref(path: Path, plan_out: Path) -> str:
    try:
        return os.path.relpath(path, plan_out.parent).replace("\\", "/")
    except ValueError:
        return str(path)


def alpha_metrics(path: Path) -> dict[str, Any]:
    with Image.open(path) as source:
        has_alpha = "A" in source.getbands() or "transparency" in source.info
        image = source.convert("RGBA")
    alpha = image.getchannel("A")
    corners = [
        alpha.getpixel((0, 0)),
        alpha.getpixel((image.width - 1, 0)),
        alpha.getpixel((0, image.height - 1)),
        alpha.getpixel((image.width - 1, image.height - 1)),
    ]
    opaque_magenta = sum(
        opacity >= 220 and red >= 210 and blue >= 180 and green <= 90
        for red, green, blue, opacity in image.get_flattened_data()
    )
    return {
        "pixel_size": [image.width, image.height],
        "has_alpha": has_alpha,
        "corner_alpha": corners,
        "opaque_magenta_pixels": opaque_magenta,
        "transparent_background_verified": has_alpha and opaque_magenta == 0 and any(value <= 8 for value in corners),
    }


def numeric_pair(value: Any, field: str, placement_id: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{placement_id} needs {field}: [width, height]")
    try:
        width, height = float(value[0]), float(value[1])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{placement_id} has invalid {field}") from exc
    if width <= 0 or height <= 0:
        raise ValueError(f"{placement_id} has non-positive {field}")
    return width, height


def fit_size(
    requested_width: float,
    requested_height: float,
    pixel_size: list[int],
    spec: dict[str, Any],
    placement_id: str,
) -> tuple[float, float, float, float]:
    """Return final x/y offset and non-distorted size within the requested box."""
    mode = str(spec.get("fit", "stretch")).strip().lower()
    if mode not in {"stretch", "contain"}:
        raise ValueError(f"{placement_id} fit must be stretch or contain")
    if mode == "stretch":
        return 0.0, 0.0, requested_width, requested_height
    image_width, image_height = pixel_size
    image_ratio = image_width / max(image_height, 1)
    box_ratio = requested_width / requested_height
    if image_ratio >= box_ratio:
        final_width = requested_width
        final_height = requested_width / image_ratio
    else:
        final_height = requested_height
        final_width = requested_height * image_ratio
    horizontal = str(spec.get("horizontal_anchor", "center")).strip().lower()
    vertical = str(spec.get("vertical_anchor", "center")).strip().lower()
    if horizontal not in {"left", "center", "right"} or vertical not in {"top", "center", "bottom"}:
        raise ValueError(f"{placement_id} has unsupported anchor")
    dx = {"left": 0.0, "center": (requested_width - final_width) / 2.0, "right": requested_width - final_width}[horizontal]
    dy = {"top": 0.0, "center": (requested_height - final_height) / 2.0, "bottom": requested_height - final_height}[vertical]
    return dx, dy, final_width, final_height


def asset_map(asset_manifest_path: Path) -> dict[str, dict[str, Any]]:
    bundle = load_json(asset_manifest_path)
    assets: dict[str, dict[str, Any]] = {}
    for spec in bundle.get("assets", []):
        if not isinstance(spec, dict) or not spec.get("id") or not spec.get("file"):
            continue
        assets[str(spec["id"])] = spec
    return assets


def apply_text_updates(elements: list[dict[str, Any]], updates: Any, placement_id: str) -> None:
    """Update editable labels when an icon replaces an inline placeholder glyph."""
    if not updates:
        return
    if not isinstance(updates, list):
        raise ValueError(f"{placement_id} text_updates must be an array")
    by_id = {str(item.get("id", "")): item for item in elements if isinstance(item, dict)}
    allowed = {"text", "x", "y", "w", "h", "font_size", "color", "bold", "align"}
    for update in updates:
        if not isinstance(update, dict) or not update.get("element_id"):
            raise ValueError(f"{placement_id} text update needs element_id")
        element_id = str(update["element_id"])
        target = by_id.get(element_id)
        if not target or str(target.get("type", "")).lower() != "text":
            raise ValueError(f"{placement_id} text update references missing/non-text element: {element_id}")
        for key, value in update.items():
            if key in allowed:
                target[key] = value


def update_strategy_review_for_generated_assets(plan: dict[str, Any], replacement_ids: dict[str, str]) -> None:
    """Keep formal strategy evidence truthful after source art is regenerated."""
    reviews: list[dict[str, Any]] = []
    root_review = plan.get("strategy_review")
    if isinstance(root_review, dict):
        reviews.append(root_review)
    for slide in plan.get("slides", []):
        if isinstance(slide, dict) and isinstance(slide.get("strategy_review"), dict):
            reviews.append(slide["strategy_review"])
    for review in reviews:
        for region in review.get("regions", []) or []:
            if not isinstance(region, dict):
                continue
            original_evidence = [str(value) for value in region.get("evidence_element_ids", [])]
            evidence = [replacement_ids.get(value, value) for value in original_evidence]
            if evidence != original_evidence:
                region["evidence_element_ids"] = evidence
            if set(evidence) & set(replacement_ids.values()):
                region["expected_strategy"] = "generate_transparent"
                region["actual_strategy"] = "generate_transparent"


def apply(
    plan_path: Path,
    placement_path: Path,
    asset_manifest_path: Path,
    out_path: Path,
) -> dict[str, Any]:
    plan = load_json(plan_path)
    placements_doc = load_json(placement_path)
    placements = placements_doc.get("placements", [])
    if not isinstance(placements, list):
        raise ValueError("placement manifest needs a placements array")
    assets = asset_map(asset_manifest_path)
    result: list[dict[str, Any]] = []
    replacement_ids: dict[str, str] = {}
    slides_by_id = {str(slide.get("id", "")): slide for slide in plan.get("slides", []) if isinstance(slide, dict)}

    for spec in placements:
        if not isinstance(spec, dict):
            continue
        placement_id = str(spec.get("id", "")).strip()
        asset_id = str(spec.get("asset_id", "")).strip()
        slide_id = str(spec.get("slide_id", "")).strip()
        if not placement_id or not asset_id or not slide_id:
            raise ValueError("each asset placement needs id, asset_id, and slide_id")
        if slide_id not in slides_by_id:
            raise ValueError(f"unknown slide id for {placement_id}: {slide_id}")
        asset = assets.get(asset_id)
        if not asset:
            raise ValueError(f"asset placement {placement_id} references missing asset: {asset_id}")
        image_path = resolve_path(str(asset["file"]), asset_manifest_path.parent)
        if not image_path.exists():
            raise FileNotFoundError(f"generated asset missing: {image_path}")
        quality = alpha_metrics(image_path)
        if not quality["transparent_background_verified"]:
            raise ValueError(f"generated asset failed alpha verification: {image_path}")
        requested_width, requested_height = numeric_pair(spec.get("target_size_in"), "target_size_in", placement_id)
        dx, dy, width, height = fit_size(requested_width, requested_height, quality["pixel_size"], spec, placement_id)
        ppi = min(quality["pixel_size"][0] / width, quality["pixel_size"][1] / height)
        min_ppi = float(spec.get("min_ppi", 144))
        if ppi < min_ppi:
            raise ValueError(f"{placement_id} is only {ppi:.1f} PPI at target size; minimum is {min_ppi:.1f}")
        try:
            x = float(spec["x"]) + dx
            y = float(spec["y"]) + dy
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{placement_id} needs numeric x and y") from exc

        remove_ids = {str(value) for value in spec.get("replace_element_ids", [])}
        slide = slides_by_id[slide_id]
        elements = list(slide.get("elements", []))
        insertion_index = len(elements)
        kept: list[dict[str, Any]] = []
        for index, element in enumerate(elements):
            if isinstance(element, dict) and str(element.get("id", "")) in remove_ids:
                insertion_index = min(insertion_index, len(kept))
                continue
            kept.append(element)
        apply_text_updates(kept, spec.get("text_updates"), placement_id)
        if spec.get("insert_after"):
            after_id = str(spec["insert_after"])
            for index, element in enumerate(kept):
                if isinstance(element, dict) and str(element.get("id", "")) == after_id:
                    insertion_index = index + 1
                    break
        picture_id = str(spec.get("picture_id") or f"asset-{placement_id}")
        picture = {
            "id": picture_id,
            "type": "picture",
            "path": resource_ref(image_path, out_path),
            "x": x,
            "y": y,
            "w": width,
            "h": height,
            "source": {
                "kind": "generated_transparent_asset",
                "asset_id": asset_id,
                "generation_method": asset.get("generation_method"),
                "reason": spec.get("reason") or asset.get("reason"),
                "effective_ppi_at_target_size": round(ppi, 2),
                "requested_target_size_in": [requested_width, requested_height],
                "final_target_size_in": [round(width, 4), round(height, 4)],
            },
        }
        kept.insert(insertion_index, picture)
        slide["elements"] = kept
        for element_id in remove_ids:
            replacement_ids[element_id] = picture_id
        result.append(
            {
                "placement_id": placement_id,
                "slide_id": slide_id,
                "asset_id": asset_id,
                "picture_id": picture_id,
                "replaced_element_ids": sorted(remove_ids),
                "effective_ppi_at_target_size": round(ppi, 2),
                "requested_target_size_in": [requested_width, requested_height],
                "final_target_size_in": [round(width, 4), round(height, 4)],
                **quality,
            }
        )
    update_strategy_review_for_generated_assets(plan, replacement_ids)
    write_json(out_path, plan)
    return {
        "status": "generated",
        "plan": str(out_path.resolve()),
        "asset_manifest": str(asset_manifest_path.resolve()),
        "summary": {"inserted_generated_assets": len(result), "minimum_effective_ppi": min((item["effective_ppi_at_target_size"] for item in result), default=None)},
        "placements": result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply transparent generated asset placements to a reconstruction plan.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("placements", type=Path)
    parser.add_argument("--asset-manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = apply(args.plan.resolve(), args.placements.resolve(), args.asset_manifest.resolve(), args.out.resolve())
    if args.report:
        write_json(args.report.resolve(), report)
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
