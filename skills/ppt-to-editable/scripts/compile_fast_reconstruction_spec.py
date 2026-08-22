#!/usr/bin/env python3
"""Compile a concise single-slide reconstruction specification into skill inputs."""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from PIL import Image


DEFAULTS: dict[str, Any] = {
    "font_face": "Microsoft YaHei",
    "color": "#111111",
    "margin": 0.03,
    "word_wrap": False,
    "auto_min_height": True,
}

SLIDE_WIDTH_IN = 13.333333
SLIDE_HEIGHT_IN = 7.5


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
                "foreground": str(asset.get("foreground") or "#FFFFFF"),
            }
        )
        return picture, None
    layer = str(asset.get("layer") or "base").strip().lower()
    picture["source"].update({"source_crop_px": bbox, "layer": "foreground" if layer == "foreground" else "base"})
    crop_spec: dict[str, Any] = {"id": asset_id, "bbox": bbox}
    clip_path = _clip_path(asset)
    if clip_path:
        crop_spec.update(
            {
                "alpha": "polygon",
                "clip_path_px": clip_path,
                "mask_feather_px": float(asset.get("mask_feather_px") or 0.35),
            }
        )
    return picture, crop_spec


def _source_crop(asset: dict[str, Any]) -> tuple[int, int, int, int] | None:
    if str(asset.get("asset_mode") or "source_crop").strip().lower() != "source_crop":
        return None
    raw = asset.get("crop")
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    try:
        left, top, right, bottom = (int(value) for value in raw)
    except (TypeError, ValueError):
        return None
    return (left, top, right, bottom) if right > left and bottom > top else None


def _clip_path(asset: dict[str, Any]) -> list[list[int]] | None:
    """Return a validated source-coordinate polygon for a transparent crop."""
    raw = asset.get("clip_path_px")
    if not isinstance(raw, list) or len(raw) < 3:
        return None
    points: list[list[int]] = []
    for point in raw:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            return None
        try:
            parsed = [int(round(float(point[0]))), int(round(float(point[1])))]
        except (TypeError, ValueError):
            return None
        if not points or parsed != points[-1]:
            points.append(parsed)
    return points if len(points) >= 3 else None


def _normalize_source_clip_paths(assets: list[dict[str, Any]], image_width: int, image_height: int) -> None:
    """Clamp optional masks for direct specs as well as Feishu-generated ones."""
    for asset in assets:
        if _source_crop(asset) is None:
            continue
        points = _clip_path(asset)
        if points is None:
            asset.pop("clip_path_px", None)
            continue
        asset["clip_path_px"] = [
            [max(0, min(image_width, point[0])), max(0, min(image_height, point[1]))]
            for point in points
        ]
        asset["layer"] = "foreground"


def _place_source_crop(asset: dict[str, Any], rect: tuple[int, int, int, int], image_width: int, image_height: int) -> None:
    left, top, right, bottom = rect
    asset["crop"] = [left, top, right, bottom]
    asset["x"] = round(left / image_width * SLIDE_WIDTH_IN, 6)
    asset["y"] = round(top / image_height * SLIDE_HEIGHT_IN, 6)
    asset["w"] = round((right - left) / image_width * SLIDE_WIDTH_IN, 6)
    asset["h"] = round((bottom - top) / image_height * SLIDE_HEIGHT_IN, 6)


def _overlap(start_a: int, end_a: int, start_b: int, end_b: int) -> int:
    return max(0, min(end_a, end_b) - max(start_a, start_b))


def _source_destination_is_protected(elements: list[dict[str, Any]], x: float, y: float, w: float, h: float) -> bool:
    """Do not put a source crop behind editable text or an opaque native panel."""
    for element in elements:
        kind = str(element.get("type") or "").lower()
        if kind not in {"text", "shape", "ring_chart"}:
            continue
        try:
            ex, ey, ew, eh = (float(element["x"]), float(element["y"]), float(element["w"]), float(element["h"]))
        except (KeyError, TypeError, ValueError):
            continue
        is_background = kind == "shape" and ex <= 0.01 and ey <= 0.01 and ew >= SLIDE_WIDTH_IN - 0.03 and eh >= SLIDE_HEIGHT_IN - 0.03
        if is_background:
            continue
        if kind == "shape" and str(element.get("fill") or "none").strip().lower() == "none":
            continue
        if _overlap(round(ex * 1000), round((ex + ew) * 1000), round(x * 1000), round((x + w) * 1000)) and _overlap(
            round(ey * 1000), round((ey + eh) * 1000), round(y * 1000), round((y + h) * 1000)
        ):
            return True
    return False


def _repair_source_crop_coverage(elements: list[dict[str, Any]], assets: list[dict[str, Any]], image_width: int, image_height: int) -> None:
    """Close meaningful seams between source crops on every fast reconstruction.

    The planner describes crops in source pixels but can round neighbouring edges
    independently. This pass derives placement from source geometry, tolerates
    small pixel differences, and restores a visually connected source band before
    the native text and geometry are layered over it.
    """
    records: list[tuple[dict[str, Any], tuple[int, int, int, int]]] = []
    for asset in assets:
        rect = _source_crop(asset)
        # A clipped foreground overlay is not an opaque source tile. Its
        # bounding box must never be used to fill or extend a visual band.
        if rect is None or _clip_path(asset):
            continue
        _place_source_crop(asset, rect, image_width, image_height)
        records.append((asset, rect))
    if len(records) < 2:
        return

    rects = [record[1] for record in records]
    tolerance = max(2, min(8, round(min(image_width, image_height) * 0.004)))
    min_width = max(32, round(image_width * 0.025))
    min_height = max(32, round(image_height * 0.025))
    x_edges = sorted({0, image_width, *(edge for rect in rects for edge in (rect[0], rect[2]))})
    y_edges = sorted({0, image_height, *(edge for rect in rects for edge in (rect[1], rect[3]))})
    additions: list[dict[str, Any]] = []

    def covered(left: int, top: int, right: int, bottom: int) -> bool:
        return any(
            rect[0] <= left + tolerance
            and rect[1] <= top + tolerance
            and rect[2] >= right - tolerance
            and rect[3] >= bottom - tolerance
            for rect in rects
        )

    def adjacent_side_count(left: int, top: int, right: int, bottom: int) -> int:
        horizontal = right - left
        vertical = bottom - top
        required_horizontal = horizontal * 0.78
        required_vertical = vertical * 0.78
        sides = 0
        if any(abs(rect[3] - top) <= tolerance and _overlap(rect[0], rect[2], left, right) >= required_horizontal for rect in rects):
            sides += 1
        if any(abs(rect[1] - bottom) <= tolerance and _overlap(rect[0], rect[2], left, right) >= required_horizontal for rect in rects):
            sides += 1
        if any(abs(rect[2] - left) <= tolerance and _overlap(rect[1], rect[3], top, bottom) >= required_vertical for rect in rects):
            sides += 1
        if any(abs(rect[0] - right) <= tolerance and _overlap(rect[1], rect[3], top, bottom) >= required_vertical for rect in rects):
            sides += 1
        return sides

    for left, right in zip(x_edges, x_edges[1:]):
        for top, bottom in zip(y_edges, y_edges[1:]):
            if right - left < min_width or bottom - top < min_height or covered(left, top, right, bottom):
                continue
            if adjacent_side_count(left, top, right, bottom) < 2:
                continue
            x = left / image_width * SLIDE_WIDTH_IN
            y = top / image_height * SLIDE_HEIGHT_IN
            w = (right - left) / image_width * SLIDE_WIDTH_IN
            h = (bottom - top) / image_height * SLIDE_HEIGHT_IN
            if _source_destination_is_protected(elements, x, y, w, h):
                continue

            horizontal_band = next(
                (
                    index
                    for index, rect in enumerate(rects)
                    if abs(rect[2] - left) <= tolerance and abs(rect[1] - top) <= tolerance and rect[3] >= bottom - tolerance
                ),
                None,
            )
            if horizontal_band is not None:
                asset, rect = records[horizontal_band]
                extended = (rect[0], rect[1], max(rect[2], right), rect[3])
                _place_source_crop(asset, extended, image_width, image_height)
                records[horizontal_band] = (asset, extended)
                rects[horizontal_band] = extended
                continue

            vertical_band = next(
                (
                    index
                    for index, rect in enumerate(rects)
                    if abs(rect[3] - top) <= tolerance and abs(rect[0] - left) <= tolerance and rect[2] >= right - tolerance
                ),
                None,
            )
            if vertical_band is not None:
                asset, rect = records[vertical_band]
                extended = (rect[0], rect[1], rect[2], max(rect[3], bottom))
                _place_source_crop(asset, extended, image_width, image_height)
                records[vertical_band] = (asset, extended)
                rects[vertical_band] = extended
                continue

            tile = {
                "id": f"source-coverage-{left}-{top}",
                "crop": [left, top, right, bottom],
                "reason": "A source-specific visual tile restores continuous coverage between neighbouring source crops.",
                "asset_mode": "source_crop",
                "semantic": "continuous source decoration",
                "accent": "#1F66CA",
                "foreground": "#FFFFFF",
                "container": "none",
            }
            _place_source_crop(tile, (left, top, right, bottom), image_width, image_height)
            additions.append(tile)
            records.append((tile, (left, top, right, bottom)))
            rects.append((left, top, right, bottom))
    assets.extend(additions)


def _collapse_continuous_crop_bands(assets: list[dict[str, Any]], image_width: int, image_height: int) -> None:
    """Preserve non-rectangular seams by collapsing a horizontal photo strip.

    A row of source crops is often deliberately separated by diagonal cuts,
    curved gutters, or white polygonal gaps. Reassembling its members as
    independent PowerPoint rectangles makes the seams vulnerable to rounding
    and overlap repairs. A single source-aligned composite keeps all of those
    boundaries as pixels from the original artwork.
    """
    records: list[tuple[int, dict[str, Any], tuple[int, int, int, int]]] = []
    for index, asset in enumerate(assets):
        rect = _source_crop(asset)
        layer = str(asset.get("layer") or "base").strip().lower()
        if rect is None or layer == "foreground" or _clip_path(asset):
            continue
        records.append((index, asset, rect))
    if len(records) < 3:
        return

    tolerance = max(2, min(12, round(min(image_width, image_height) * 0.006)))
    min_member_width = max(32, round(image_width * 0.025))
    min_composite_width = max(160, round(image_width * 0.20))

    def related(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        a_height, b_height = a[3] - a[1], b[3] - b[1]
        if min(a_height, b_height) <= 0:
            return False
        vertically_aligned = _overlap(a[1], a[3], b[1], b[3]) >= min(a_height, b_height) * 0.72
        horizontal_gap = max(a[0], b[0]) - min(a[2], b[2])
        return vertically_aligned and horizontal_gap <= tolerance

    parent = list(range(len(records)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def join(first: int, second: int) -> None:
        root_a, root_b = find(first), find(second)
        if root_a != root_b:
            parent[root_b] = root_a

    for first, (_, _asset_a, rect_a) in enumerate(records):
        for second, (_, _asset_b, rect_b) in enumerate(records[first + 1 :], start=first + 1):
            if related(rect_a, rect_b):
                join(first, second)

    groups: dict[int, list[tuple[int, dict[str, Any], tuple[int, int, int, int]]]] = {}
    for index, record in enumerate(records):
        groups.setdefault(find(index), []).append(record)

    remove_indices: set[int] = set()
    additions: list[dict[str, Any]] = []
    for members in groups.values():
        if len(members) < 3:
            continue
        rects = [member[2] for member in members]
        left, top = min(rect[0] for rect in rects), min(rect[1] for rect in rects)
        right, bottom = max(rect[2] for rect in rects), max(rect[3] for rect in rects)
        if right - left < min_composite_width or any(rect[2] - rect[0] < min_member_width for rect in rects):
            continue
        member_ids = [str(member[1].get("id") or "source") for member in members]
        composite = {
            "id": f"source-composite-{member_ids[0]}",
            "crop": [left, top, right, bottom],
            "reason": "A connected source visual band is retained as one composite so diagonal or curved separators stay source-faithful.",
            "asset_mode": "source_crop",
            "semantic": "continuous source visual band",
            "accent": "#1F66CA",
            "foreground": "#FFFFFF",
            "container": "none",
            "layer": "base",
            "composite_members": member_ids,
        }
        _place_source_crop(composite, (left, top, right, bottom), image_width, image_height)
        additions.append(composite)
        remove_indices.update(member[0] for member in members)

    if remove_indices:
        assets[:] = [asset for index, asset in enumerate(assets) if index not in remove_indices]
        assets.extend(additions)


def _median_channel(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else 255


def _infer_generated_icon_container_styles(assets: list[dict[str, Any]], source: Path) -> None:
    """Turn an outlined source badge into a transparent outlined generated asset."""
    if not source.is_file():
        return
    try:
        with Image.open(source).convert("RGB") as image:
            for asset in assets:
                if str(asset.get("asset_mode") or "source_crop").lower() != "generated_icon":
                    continue
                container = str(asset.get("container") or "none").lower()
                if container not in {"circle", "hexagon"}:
                    continue
                rect = asset.get("crop")
                if not isinstance(rect, list) or len(rect) != 4:
                    continue
                try:
                    left, top, right, bottom = (max(0, int(value)) for value in rect)
                except (TypeError, ValueError):
                    continue
                right, bottom = min(image.width, right), min(image.height, bottom)
                if right - left < 12 or bottom - top < 12:
                    continue
                crop = image.crop((left, top, right, bottom))
                width, height = crop.size
                pixels = crop.load()
                corners = [pixels[x, y] for x, y in ((1, 1), (width - 2, 1), (1, height - 2), (width - 2, height - 2))]
                background = tuple(_median_channel([pixel[channel] for pixel in corners]) for channel in range(3))
                active, samples = 0, 0
                cx, cy = (width - 1) / 2, (height - 1) / 2
                inner_radius = min(width, height) * 0.22
                outer_radius = min(width, height) * 0.34
                for y in range(height):
                    for x in range(width):
                        distance_squared = (x - cx) ** 2 + (y - cy) ** 2
                        if distance_squared < inner_radius ** 2 or distance_squared > outer_radius ** 2:
                            continue
                        samples += 1
                        pixel = pixels[x, y]
                        if sum(abs(pixel[channel] - background[channel]) for channel in range(3)) >= 80:
                            active += 1
                # An outlined badge retains a mostly empty annulus between its
                # glyph and outer edge. A filled badge remains coloured there.
                if samples and active / samples < 0.38:
                    asset["container"] = f"{container}_outline"
                    asset["foreground"] = str(asset.get("accent") or "#1F66CA")
    except OSError:
        return


def enforce_visual_integrity(elements: list[dict[str, Any]], assets: list[dict[str, Any]], source: Path) -> None:
    """Apply deterministic visual safeguards shared by every fast conversion entry point."""
    try:
        with Image.open(source) as image:
            image_width, image_height = image.size
    except OSError:
        return
    if image_width <= 0 or image_height <= 0:
        return
    _normalize_source_clip_paths(assets, image_width, image_height)
    _repair_source_crop_coverage(elements, assets, image_width, image_height)
    _collapse_continuous_crop_bands(assets, image_width, image_height)
    _infer_generated_icon_container_styles(assets, source)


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

    assets = [deepcopy(raw_asset) for raw_asset in spec.get("assets", []) if isinstance(raw_asset, dict)]
    if len(assets) != len(spec.get("assets", [])):
        raise ValueError("Each asset must be an object.")
    enforce_visual_integrity(elements, assets, Path(str(source_image)).expanduser())

    backgrounds: list[dict[str, Any]] = []
    native_foreground: list[dict[str, Any]] = []
    for element in elements:
        is_background = (
            str(element.get("type") or "").lower() == "shape"
            and float(element.get("x", 1)) <= 0.01
            and float(element.get("y", 1)) <= 0.01
            and float(element.get("w", 0)) >= width - 0.03
            and float(element.get("h", 0)) >= height - 0.03
        )
        (backgrounds if is_background else native_foreground).append(element)

    source_pictures: list[dict[str, Any]] = []
    foreground_source_pictures: list[dict[str, Any]] = []
    generated_pictures: list[dict[str, Any]] = []
    crops: list[dict[str, Any]] = []
    for raw_asset in assets:
        picture, crop = normalize_asset(raw_asset)
        if crop is None:
            generated_pictures.append(picture)
        elif picture["source"].get("layer") == "foreground":
            foreground_source_pictures.append(picture)
        else:
            source_pictures.append(picture)
        if crop is not None:
            crops.append(crop)

    # Source fragments form the visual base; native text and geometry must stay
    # above them, while transparent regenerated icons remain the topmost layer.
    elements = backgrounds + source_pictures + native_foreground + foreground_source_pictures + generated_pictures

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
