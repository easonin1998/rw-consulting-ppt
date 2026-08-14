# Visual Asset Workflow

Use this workflow for image-driven pages with polished icons, illustrations, or decorative artwork.

## Purpose

Plan-element scanning catches placeholder symbols and existing cropped pictures. It cannot see source artwork that was omitted from the plan entirely. A `source_visual_inventory.json` closes that gap.

Keep the inventory small: only high-importance, non-geometric anchors that would materially change the page if replaced by generic PowerPoint shapes. Each region needs:

```json
{
  "id": "footer-network-city-scene",
  "visual_type": "glowing_telecom_city_footer_illustration",
  "bbox_px": [18, 800, 250, 925],
  "importance": "high",
  "recommended_strategy": "generate_transparent",
  "reason": "A detailed skyline and tower scene is not generic geometry."
}
```

Reference the inventory region from exactly one `visual_asset_review.json` entry with `source_inventory_ids`. For `generate_transparent`, the review must also name an `asset_id` and target size.

## Two Gates

Before asset generation, create the native reconstruction plan, the compact source visual inventory, and visual review. Run:

```powershell
python scripts/run_visual_asset_workflow.py PLAN.json visual_asset_review.json --inventory source_visual_inventory.json --source SOURCE.png --out-dir visual-asset-workflow
```

After alpha assets are packaged and inserted into a final plan, rerun with `--final-plan FINAL.json`. The second gate fails unless every generated inventory anchor has a matching `generated_transparent_asset` in the final plan.

## Cost Control

1. Do one source-image visual inventory pass per page before generating anything. OCR and the native plan remain reusable inputs; do not repeatedly inspect the whole source image.
2. Rebuild cards, dividers, arrows, simple charts, and basic icons natively. Generate only entries routed as `generate_transparent`.
3. Group nearby text-free assets with compatible style into one chroma-key sprite sheet, then use `split_transparent_sprite.py`. Do not spend one image-generation call per small icon.
4. Keep labels, metrics, and headings out of generated artwork. They stay editable and do not force regeneration when content changes.
5. Stop on either audit warning. Fix the manifest or plan before another image-generation call.
