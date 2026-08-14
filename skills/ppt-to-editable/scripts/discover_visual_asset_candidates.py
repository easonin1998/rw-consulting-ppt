#!/usr/bin/env python3
"""List plan elements likely to need a visual-asset routing decision."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


VISUAL_ID_TOKENS = (
    "icon", "symbol", "art", "medal", "award", "laurel", "trophy",
    "flow", "skyline", "circuit", "shield", "tower", "pole", "fiber",
)
GLYPH_ONLY = re.compile(r"^[~#*+<>o\u2605\u25c6\u25c7\u2022]+$")
GLYPH_MARKER_PREFIX = re.compile(r"^\s*[~#*+\u2605\u25c6\u25c7\u2022]\s+")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def confidence(element: dict[str, Any], source_kind: str, glyph_placeholder: bool) -> str:
    if glyph_placeholder or source_kind.startswith("source_"):
        return "high"
    if str(element.get("type", "")).lower() in {"picture", "image"}:
        return "high"
    return "medium"


def discover(plan_path: Path) -> dict[str, Any]:
    plan = load_json(plan_path)
    candidates: list[dict[str, Any]] = []
    for slide in plan.get("slides", []):
        slide_id = str(slide.get("id", "slide"))
        for element in slide.get("elements", []):
            if not isinstance(element, dict) or not element.get("id"):
                continue
            element_id = str(element["id"])
            element_type = str(element.get("type", "")).lower()
            text = str(element.get("text", "")).strip()
            source = element.get("source")
            source_kind = str(source.get("kind", "")) if isinstance(source, dict) else ""
            # A marker followed by a label (such as a trophy before an
            # achievement caption) is still a degraded icon placeholder.
            glyph_placeholder = bool(text and (GLYPH_ONLY.fullmatch(text) or GLYPH_MARKER_PREFIX.match(text)))
            visual_name = any(token in element_id.lower() for token in VISUAL_ID_TOKENS)
            source_picture = element_type in {"picture", "image"} and source_kind != "generated_transparent_asset"
            if not (glyph_placeholder or source_picture or visual_name):
                continue
            reasons: list[str] = []
            if glyph_placeholder:
                reasons.append("glyph_placeholder_text")
            if source_picture:
                reasons.append("source_or_unclassified_picture")
            if visual_name:
                reasons.append("visual_semantic_id")
            candidates.append(
                {
                    "slide_id": slide_id,
                    "element_id": element_id,
                    "element_type": element_type,
                    "text": text or None,
                    "source_kind": source_kind or None,
                    "bbox_in": [element.get("x"), element.get("y"), element.get("w"), element.get("h")],
                    "confidence": confidence(element, source_kind, glyph_placeholder),
                    "reasons": reasons,
                    "suggested_strategies": ["native_geometry", "generate_transparent", "skip_decorative"],
                }
            )
    return {
        "status": "generated",
        "plan": str(plan_path.resolve()),
        "summary": {
            "candidate_count": len(candidates),
            "high_confidence_candidates": sum(item["confidence"] == "high" for item in candidates),
            "glyph_placeholders": sum("glyph_placeholder_text" in item["reasons"] for item in candidates),
            "source_pictures": sum("source_or_unclassified_picture" in item["reasons"] for item in candidates),
        },
        "candidates": candidates,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Discover likely non-geometric visual assets in a reconstruction plan.")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = discover(args.plan.resolve())
    write_json(args.out.resolve(), report)
    print(json.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
