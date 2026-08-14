#!/usr/bin/env python3
"""Run the low-token visual-asset routing gates for an image reconstruction."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audit_source_visual_inventory  # noqa: E402
import audit_visual_asset_review  # noqa: E402
import discover_visual_asset_candidates  # noqa: E402


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(
    plan_path: Path,
    review_path: Path,
    inventory_path: Path,
    source_path: Path,
    out_dir: Path,
    final_plan_path: Path | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    candidates = discover_visual_asset_candidates.discover(plan_path)
    candidates_path = out_dir / "visual_asset_candidates.json"
    discover_visual_asset_candidates.write_json(candidates_path, candidates)

    plan_audit = audit_visual_asset_review.audit(
        plan_path,
        review_path,
        source_path=source_path,
        candidates_path=candidates_path,
    )
    plan_audit_path = out_dir / "visual_asset_review_report.json"
    audit_visual_asset_review.write_json(plan_audit_path, plan_audit)

    inventory_audit = audit_source_visual_inventory.audit(
        inventory_path,
        review_path,
        source_path,
        final_plan_path=final_plan_path,
    )
    inventory_audit_path = out_dir / "source_visual_inventory_report.json"
    audit_source_visual_inventory.write_json(inventory_audit_path, inventory_audit)

    warning_count = (
        int(plan_audit.get("summary", {}).get("warning_count", 0))
        + int(inventory_audit.get("summary", {}).get("warning_count", 0))
    )
    report = {
        "status": "pass" if warning_count == 0 else "warnings",
        "plan": str(plan_path.resolve()),
        "review": str(review_path.resolve()),
        "inventory": str(inventory_path.resolve()),
        "source": str(source_path.resolve()),
        "final_plan": str(final_plan_path.resolve()) if final_plan_path else None,
        "summary": {
            "warning_count": warning_count,
            "high_confidence_plan_candidates": candidates["summary"]["high_confidence_candidates"],
            "inventory_regions": inventory_audit["summary"]["inventory_regions"],
            "generated_inventory_regions": inventory_audit["summary"]["generated_regions"],
        },
        "artifacts": {
            "candidates": str(candidates_path.resolve()),
            "plan_audit": str(plan_audit_path.resolve()),
            "inventory_audit": str(inventory_audit_path.resolve()),
        },
    }
    write_json(out_dir / "visual_asset_workflow_summary.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run source-inventory and plan-candidate visual asset gates.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--final-plan", type=Path)
    args = parser.parse_args()
    report = run(
        args.plan.resolve(),
        args.review.resolve(),
        args.inventory.resolve(),
        args.source.resolve(),
        args.out_dir.resolve(),
        args.final_plan.resolve() if args.final_plan else None,
    )
    print(json.dumps(report["summary"], ensure_ascii=False))
    if report["status"] != "pass":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
