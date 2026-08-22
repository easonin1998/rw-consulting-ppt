#!/usr/bin/env python3
"""Compile a concise single-slide reconstruction specification into skill inputs."""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any


DEFAULTS: dict[str, Any] = {
    "font_face": "Microsoft YaHei",
    "color": "#111111",
    "margin": 0.03,
    "word_wrap": False,
    "auto_min_height": True,
}


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Fast reconstruction spec must be a JSON object.")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def min_text_height(element: dict[str, Any]) -> float:
    text = str(element.get("text", ""))
    font_size = float(element.get("font_size", 14))
    margin = float(element.get("margin", 0.03))
    lines = max(1, len(text.splitlines()))
    return round(lines * font_size * 1.22 / 72.0 + margin * 2 + 0.02, 3)


def normalize_text(element: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    result = {**defaults, **element}
    result["type"] = "text"
    result.setdefault("source", {"kind": "manual_reviewed_text", "review_status": "corrected"})
    result.setdefault("semantic_block", bool(result.get("word_wrap", False)))
    result.setdefault("trace_level", "paragraph" if result["semantic_block"] else "line")
    if result.pop("auto_min_height", True):
        result["h"] = max(float(result.get("h", 0)), min_text_height(result))
    return result


def normalize_asset(asset: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    asset_id = str(asset.get("id", "")).strip()
    crop = asset.get("crop")
    if not asset_id or not isinstance(crop, list) or len(crop) != 4:
        raise ValueError("Each asset needs an id and [left, top, right, bottom] crop.")
    mode = str(asset.get("asset_mode") or "source_crop").strip().lower()
    if mode not in {"source_crop", "generated_icon"}:
        raise ValueError(f"Unsupported fast reconstruction asset mode: {mode}")
    bbox = [int(value) for value in crop]
    is_generated = mode == "generated_icon"
    picture = {
        "id": asset_id,
        "type": "picture",
        "path": str(asset.get("path") or (f"generated_assets/{asset_id}.png" if is_generated else f"crops/{asset_id}.png")),
        "x": float(asset["x"]),
        "y": float(asset["y"]),
        "w": float(asset["w"]),
        "h": float(asset["h"]),
        "source": {
            "kind": "generated_transparent_asset" if is_generated else "tight_source_crop",
            "reason": str(asset.get("reason") or "Source-specific decorative artwork retained as a tight crop."),
        },
    }
    if is_generated:
        picture["source"].update(
            {
                "semantic": str(asset.get("semantic") or "network"),
                "container": str(asset.get("container") or "hexagon"),
                "accent": str(asset.get("accent") or "#1F66CA"),
            }
        )
        return picture, None
    picture["source"]["source_crop_px"] = bbox
    return picture, {"id": asset_id, "bbox": bbox}


def compile_spec(spec: dict[str, Any], spec_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    source_image = spec.get("source_image")
    if not source_image:
        raise ValueError("source_image is required.")
    slide = spec.get("slide") if isinstance(spec.get("slide"), dict) else {}
    width = float(slide.get("width", spec.get("slide_width_in", 13.333333)))
    height = float(slide.get("height", spec.get("slide_height_in", 7.5)))
    defaults = {**DEFAULTS, **(spec.get("defaults") or {})}

    elements: list[dict[str, Any]] = []
    for raw in spec.get("elements", []):
        if not isinstance(raw, dict):
            raise ValueError("Each element must be an object.")
        item = deepcopy(raw)
        if str(item.get("type", "")).lower() == "text":
            item = normalize_text(item, defaults)
        elements.append(item)

    crops: list[dict[str, Any]] = []
    for raw_asset in spec.get("assets", []):
        if not isinstance(raw_asset, dict):
            raise ValueError("Each asset must be an object.")
        picture, crop = normalize_asset(raw_asset)
        elements.append(picture)
        if crop is not None:
            crops.append(crop)

    plan = {
        "title": str(slide.get("title") or spec.get("title") or "Editable reconstruction"),
        "mode": "mixed_reconstruction",
        "slide_width_in": width,
        "slide_height_in": height,
        "source_image": str(source_image),
        "source_ocr": str(spec.get("source_ocr") or ""),
        "notes": [
            "Fast PPT-only reconstruction compiled from a reviewed declarative specification.",
            "Text, basic geometry, gradients, and rings are native where declared; source-specific artwork is bounded.",
        ],
        "slides": [{"id": "slide-1", "elements": elements}],
    }
    crop_manifest = {
        "source_image": str(source_image),
        "ocr_results": str(spec.get("source_ocr") or ""),
        "crops": crops,
        "spec_path": str(spec_path),
    }
    return plan, crop_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--crop-manifest", required=True, type=Path)
    args = parser.parse_args()

    plan, crops = compile_spec(read_json(args.spec), args.spec.resolve())
    write_json(args.plan, plan)
    write_json(args.crop_manifest, crops)
    print(json.dumps({"plan": str(args.plan), "crop_manifest": str(args.crop_manifest), "assets": len(crops["crops"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
