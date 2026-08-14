#!/usr/bin/env python3
"""Extract reviewed non-native source artwork into a portable asset bundle."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_path(value: str, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (base / path).resolve()


def emu_to_inches(value: Any) -> float | None:
    try:
        return round(float(value) / 914400.0, 3)
    except (TypeError, ValueError):
        return None


def asset_record(item: dict[str, Any], root: Path, copied_to: Path) -> dict[str, Any]:
    width = int(item.get("width", 0) or 0)
    height = int(item.get("height", 0) or 0)
    target_w = emu_to_inches(item.get("target_width_emu"))
    target_h = emu_to_inches(item.get("target_height_emu"))
    ppi_values = []
    if target_w and width:
        ppi_values.append(width / target_w)
    if target_h and height:
        ppi_values.append(height / target_h)
    effective_ppi = round(min(ppi_values), 1) if ppi_values else None
    return {
        "id": str(item.get("id")),
        "file": copied_to.name,
        "relative_file": copied_to.relative_to(root).as_posix(),
        "pixel_size": [width, height],
        "source_crop_px": item.get("source_crop_px"),
        "placement_hint": item.get("placement_hint"),
        "target_size_in": [target_w, target_h] if target_w and target_h else None,
        "effective_ppi_at_target_size": effective_ppi,
        "source_kind": item.get("source_kind"),
        "reason": item.get("reason"),
        "warnings": item.get("warnings", []),
    }


def build_bundle(crop_report: Path, output_dir: Path, *, source_image: Path | None = None) -> dict[str, Any]:
    report = load_json(crop_report)
    output_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(exist_ok=True)
    records: list[dict[str, Any]] = []
    for item in report.get("outputs", []):
        if not isinstance(item, dict):
            continue
        source = Path(str(item.get("output_path", "")))
        if not source.exists():
            continue
        destination = assets_dir / source.name
        shutil.copy2(source, destination)
        records.append(asset_record(item, output_dir, destination))

    copied_source = None
    if source_image and source_image.exists():
        copied_source = output_dir / "source_reference" / source_image.name
        copied_source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_image, copied_source)

    manifest = {
        "tool": "package_source_asset_bundle.py",
        "bundle_type": "non_native_source_artwork",
        "crop_report": str(crop_report.resolve()),
        "source_reference": copied_source.relative_to(output_dir).as_posix() if copied_source else None,
        "asset_count": len(records),
        "assets": records,
        "usage": "Place these assets manually when source-specific decorative illustrations are preferred over native reconstruction.",
    }
    manifest_path = output_dir / "asset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "generated", "bundle_dir": str(output_dir.resolve()), "manifest": str(manifest_path.resolve()), "asset_count": len(records)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a reviewed source-artwork asset bundle from a crop report.")
    parser.add_argument("crop_report", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--source-image", type=Path)
    args = parser.parse_args()
    print(json.dumps(build_bundle(args.crop_report.resolve(), args.out_dir.resolve(), source_image=args.source_image), ensure_ascii=False))


if __name__ == "__main__":
    main()
