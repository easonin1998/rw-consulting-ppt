#!/usr/bin/env python3
"""Run the deterministic half of a fast single-image editable PPT conversion."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent


def run(script: str, *args: str) -> None:
    subprocess.run([sys.executable, str(SCRIPT_DIR / script), *args], check=True)


def write_generated_asset_spec(plan_path: Path, spec_path: Path) -> None:
    """Extract resolved generated assets so artwork follows compiler decisions."""
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assets: list[dict[str, object]] = []
    for slide in plan.get("slides", []):
        if not isinstance(slide, dict):
            continue
        for element in slide.get("elements", []):
            if not isinstance(element, dict) or str(element.get("type") or "").lower() not in {"picture", "image"}:
                continue
            source = element.get("source")
            if not isinstance(source, dict) or str(source.get("kind") or "").lower() != "generated_transparent_asset":
                continue
            assets.append(
                {
                    "id": str(element.get("id") or "generated-icon"),
                    "asset_mode": "generated_icon",
                    "semantic": str(source.get("semantic") or "network"),
                    "accent": str(source.get("accent") or "#1F66CA"),
                    "foreground": str(source.get("foreground") or "#FFFFFF"),
                    "container": str(source.get("container") or "none"),
                    "w": float(element.get("w") or 0.8),
                    "h": float(element.get("h") or 0.8),
                }
            )
    spec_path.write_text(json.dumps({"assets": assets}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="Reviewed fast_reconstruction_spec.json")
    parser.add_argument("--out", required=True, type=Path, help="Final editable PPTX")
    parser.add_argument("--run-dir", type=Path, help="Temporary run directory; defaults beside --out")
    args = parser.parse_args()

    out = args.out.resolve()
    run_dir = (args.run_dir or out.parent / ".fast-run").resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    plan = run_dir / "source_reconstruction_plan.json"
    crop_manifest = run_dir / "source_crops.json"
    crop_dir = run_dir / "crops"
    crop_report = run_dir / "crop_report.json"
    generated_asset_dir = run_dir / "generated_assets"
    generated_asset_report = run_dir / "generated_asset_report.json"
    generated_asset_spec = run_dir / "generated_asset_spec.json"
    text_fit = run_dir / "text_fit_report.json"
    editability = run_dir / "editability_report.json"

    run("compile_fast_reconstruction_spec.py", str(args.spec), "--plan", str(plan), "--crop-manifest", str(crop_manifest))
    crop_data = json.loads(crop_manifest.read_text(encoding="utf-8"))
    if crop_data.get("crops"):
        run("extract_source_crops.py", str(crop_manifest), "--out-dir", str(crop_dir), "--report", str(crop_report))
    write_generated_asset_spec(plan, generated_asset_spec)
    run("generate_transparent_visual_assets.py", str(generated_asset_spec), "--out-dir", str(generated_asset_dir), "--report", str(generated_asset_report))
    run("check_reconstruction_plan_text_fit.py", str(plan), "--out", str(text_fit))
    fit_data = json.loads(text_fit.read_text(encoding="utf-8"))
    warnings = fit_data.get("warnings") or []
    if warnings:
        raise RuntimeError(f"Fast specification has {len(warnings)} text-fit warning(s); revise the JSON spec before packaging.")
    out.parent.mkdir(parents=True, exist_ok=True)
    run("package_reconstruction_deck.py", str(plan), "--out", str(out), "--report", str(run_dir / "packaging_report.json"))
    run("inspect_pptx_editability.py", str(out), "--out", str(editability))
    summary = {
        "pptx": str(out),
        "plan": str(plan),
        "editability_report": str(editability),
        "crop_count": len(crop_data.get("crops") or []),
        "generated_asset_report": str(generated_asset_report),
    }
    (run_dir / "fast_delivery.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
