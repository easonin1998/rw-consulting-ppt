#!/usr/bin/env python3
"""Package newly generated transparent artwork without retaining chroma intermediates."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from PIL import Image


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_path(value: str, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (base / path).resolve()


def alpha_quality(path: Path) -> dict[str, Any]:
    with Image.open(path) as source:
        has_alpha = "A" in source.getbands() or "transparency" in source.info
        image = source.convert("RGBA")
    alpha = image.getchannel("A")
    rgba = image.load()
    alpha_values = alpha.tobytes()
    opaque_magenta = 0
    for red, green, blue, opacity in image.get_flattened_data():
        if opacity >= 220 and red >= 210 and blue >= 180 and green <= 90:
            opaque_magenta += 1
    corners = [
        alpha.getpixel((0, 0)),
        alpha.getpixel((image.width - 1, 0)),
        alpha.getpixel((0, image.height - 1)),
        alpha.getpixel((image.width - 1, image.height - 1)),
    ]
    return {
        "pixel_size": [image.width, image.height],
        "has_alpha": has_alpha,
        "transparent_pixels": sum(value <= 8 for value in alpha_values),
        "partial_alpha_pixels": sum(8 < value < 248 for value in alpha_values),
        "corner_alpha": corners,
        "opaque_magenta_pixels": opaque_magenta,
        "transparent_background_verified": opaque_magenta == 0 and any(value <= 8 for value in corners),
    }


def build_bundle(asset_manifest_path: Path, output_dir: Path) -> dict[str, Any]:
    source = load_json(asset_manifest_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(exist_ok=True)
    assets: list[dict[str, Any]] = []
    for spec in source.get("assets", []):
        if not isinstance(spec, dict):
            continue
        source_path = resolve_path(str(spec["path"]), asset_manifest_path.parent)
        if not source_path.exists():
            raise FileNotFoundError(f"Generated asset not found: {source_path}")
        target = assets_dir / str(spec.get("output_name") or source_path.name)
        shutil.copy2(source_path, target)
        quality = alpha_quality(target)
        if not quality["has_alpha"]:
            raise ValueError(f"Generated asset has no alpha channel: {source_path}")
        if not quality["transparent_background_verified"]:
            raise ValueError(
                "Generated asset did not pass transparent-background verification: "
                f"{source_path}; opaque_magenta_pixels={quality['opaque_magenta_pixels']}, "
                f"corner_alpha={quality['corner_alpha']}"
            )
        assets.append(
            {
                "id": str(spec["id"]),
                "file": target.relative_to(output_dir).as_posix(),
                "generation_method": "imagegen_chroma_key_then_alpha_cleanup",
                "placement_hint": spec.get("placement_hint"),
                "target_size_in": spec.get("target_size_in"),
                "source_bbox_px": spec.get("source_bbox_px"),
                "visual_type": spec.get("visual_type"),
                "native_decision": spec.get("native_decision"),
                "reason": spec.get("reason"),
                **quality,
            }
        )
    bundle = {
        "tool": "package_generated_asset_bundle.py",
        "bundle_type": "newly_generated_transparent_artwork",
        "asset_count": len(assets),
        "assets": assets,
        "usage": "These are newly generated, transparent-background decorative assets. They are not crops from the source slide.",
    }
    manifest_path = output_dir / "asset_manifest.json"
    manifest_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "generated", "bundle_dir": str(output_dir.resolve()), "manifest": str(manifest_path.resolve()), "asset_count": len(assets)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a transparent generated-artwork asset bundle.")
    parser.add_argument("manifest", type=Path, help="JSON manifest containing newly generated PNG paths.")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_bundle(args.manifest.resolve(), args.out_dir.resolve()), ensure_ascii=False))


if __name__ == "__main__":
    main()
