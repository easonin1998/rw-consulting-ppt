#!/usr/bin/env python3
"""Split reviewed transparent sprite sheets into individually insertable PNGs."""

from __future__ import annotations

import argparse
import json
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


def box(values: Any, width: int, height: int) -> tuple[int, int, int, int]:
    if not isinstance(values, list) or len(values) != 4:
        raise ValueError("sprite output bbox must have [x1, y1, x2, y2]")
    x1, y1, x2, y2 = (int(round(float(value))) for value in values)
    if 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1:
        x1, x2 = round(x1 * width), round(x2 * width)
        y1, y2 = round(y1 * height), round(y2 * height)
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError(f"sprite bbox is out of bounds: {values}")
    return x1, y1, x2, y2


def alpha_quality(image: Image.Image) -> dict[str, Any]:
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    corners = [
        alpha.getpixel((0, 0)),
        alpha.getpixel((rgba.width - 1, 0)),
        alpha.getpixel((0, rgba.height - 1)),
        alpha.getpixel((rgba.width - 1, rgba.height - 1)),
    ]
    return {
        "pixel_size": [rgba.width, rgba.height],
        "transparent_pixels": sum(value <= 8 for value in alpha.tobytes()),
        "corner_alpha": corners,
        "transparent_background_verified": any(value <= 8 for value in corners),
    }


def trim_to_alpha(image: Image.Image, padding: int) -> Image.Image:
    alpha = image.getchannel("A")
    bounds = alpha.getbbox()
    if bounds is None:
        raise ValueError("sprite output contains no opaque subject pixels")
    x1, y1, x2, y2 = bounds
    x1 = max(0, x1 - padding)
    y1 = max(0, y1 - padding)
    x2 = min(image.width, x2 + padding)
    y2 = min(image.height, y2 + padding)
    return image.crop((x1, y1, x2, y2))


def split(manifest_path: Path, output_dir: Path) -> dict[str, Any]:
    manifest = load_json(manifest_path)
    sprite_specs = manifest.get("sprites", [])
    if not isinstance(sprite_specs, list):
        raise ValueError("sprite manifest needs a sprites array")
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[dict[str, Any]] = []
    for sprite in sprite_specs:
        if not isinstance(sprite, dict):
            continue
        source_path = resolve_path(str(sprite["path"]), manifest_path.parent)
        with Image.open(source_path) as source:
            if "A" not in source.getbands() and "transparency" not in source.info:
                raise ValueError(f"sprite input needs alpha: {source_path}")
            image = source.convert("RGBA")
        for spec in sprite.get("outputs", []):
            if not isinstance(spec, dict):
                continue
            output_id = str(spec["id"])
            crop = image.crop(box(spec["bbox"], image.width, image.height))
            if bool(spec.get("trim", True)):
                crop = trim_to_alpha(crop, int(spec.get("padding_px", 6)))
            filename = str(spec.get("output_name") or f"{output_id}.png")
            path = output_dir / filename
            crop.save(path)
            outputs.append({
                "id": output_id,
                "file": str(path.resolve()),
                "source_sprite": str(source_path.resolve()),
                "source_bbox_px": list(box(spec["bbox"], image.width, image.height)),
                **alpha_quality(crop),
            })
    report = {
        "status": "generated",
        "sprite_manifest": str(manifest_path.resolve()),
        "output_dir": str(output_dir.resolve()),
        "summary": {"asset_count": len(outputs)},
        "outputs": outputs,
    }
    write_json(output_dir / "sprite_split_report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Split transparent generated sprite sheets.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    report = split(args.manifest.resolve(), args.out_dir.resolve())
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
