import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw


SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
PACKAGER_PATH = SCRIPTS_DIR / "package_reconstruction_deck.py"
INSPECTOR_PATH = SCRIPTS_DIR / "inspect_pptx_editability.py"
ASSET_BUNDLE_PATH = SCRIPTS_DIR / "package_source_asset_bundle.py"
GENERATED_ASSET_BUNDLE_PATH = SCRIPTS_DIR / "package_generated_asset_bundle.py"
ASSET_AUDIT_PATH = SCRIPTS_DIR / "audit_visual_asset_review.py"
ASSET_DISCOVERY_PATH = SCRIPTS_DIR / "discover_visual_asset_candidates.py"
ASSET_PLACEMENT_PATH = SCRIPTS_DIR / "apply_generated_asset_placements.py"
SPRITE_SPLITTER_PATH = SCRIPTS_DIR / "split_transparent_sprite.py"
STRATEGY_CHECK_PATH = SCRIPTS_DIR / "check_reconstruction_visual_strategy.py"
SOURCE_INVENTORY_AUDIT_PATH = SCRIPTS_DIR / "audit_source_visual_inventory.py"
VISUAL_ASSET_WORKFLOW_PATH = SCRIPTS_DIR / "run_visual_asset_workflow.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


packager = load_module("package_reconstruction_deck", PACKAGER_PATH)
inspector = load_module("inspect_pptx_editability", INSPECTOR_PATH)
asset_bundler = load_module("package_source_asset_bundle", ASSET_BUNDLE_PATH)
generated_asset_bundler = load_module("package_generated_asset_bundle", GENERATED_ASSET_BUNDLE_PATH)
asset_auditor = load_module("audit_visual_asset_review", ASSET_AUDIT_PATH)
asset_discovery = load_module("discover_visual_asset_candidates", ASSET_DISCOVERY_PATH)
asset_placement = load_module("apply_generated_asset_placements", ASSET_PLACEMENT_PATH)
sprite_splitter = load_module("split_transparent_sprite", SPRITE_SPLITTER_PATH)
strategy_checker = load_module("check_reconstruction_visual_strategy", STRATEGY_CHECK_PATH)
source_inventory_auditor = load_module("audit_source_visual_inventory", SOURCE_INVENTORY_AUDIT_PATH)
visual_asset_workflow = load_module("run_visual_asset_workflow", VISUAL_ASSET_WORKFLOW_PATH)


class NativeGradientAndDoughnutTests(unittest.TestCase):
    def test_packager_parses_rgba_tokens_and_keeps_zero_alpha_fill_transparent(self) -> None:
        self.assertEqual(packager.color_token("#FFFFFF00"), ("FFFFFF", 0.0))
        self.assertEqual(packager.color_token("#1765BD80"), ("1765BD", 128 / 255))
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            plan = {
                "slides": [{"elements": [{
                    "id": "transparent-orbit", "type": "shape", "shape": "oval",
                    "x": 1, "y": 1, "w": 2, "h": 2,
                    "fill": "#FFFFFF00", "stroke": "#5799FA",
                }]}],
            }
            out = root / "transparent-fill.pptx"
            packager.build(plan, out, root)
            with zipfile.ZipFile(out) as deck:
                slide_xml = deck.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertIn("<a:noFill/>", slide_xml)
            self.assertNotIn('val="000000"', slide_xml)

    def test_packager_writes_native_gradient_and_editable_doughnut_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            plan = {
                "slide_width_in": 13.333,
                "slide_height_in": 7.5,
                "slides": [{"elements": [
                    {
                        "id": "gradient-band",
                        "type": "shape",
                        "shape": "roundRect",
                        "x": 0.2, "y": 0.2, "w": 4.0, "h": 0.45,
                        "stroke": "none",
                        "gradient": {"angle": 0, "stops": [
                            {"position": 0, "color": "#073DAA"},
                            {"position": 1, "color": "#66B8FF"},
                        ]},
                    },
                    {
                        "id": "project-donut",
                        "type": "doughnut_chart",
                        "x": 5.0, "y": 1.0, "w": 2.2, "h": 2.2,
                        "hole_size": 62,
                        "first_slice_angle": 270,
                        "segments": [
                            {"label": "在建", "value": 10, "fill": {"angle": 45, "stops": [{"position": 0, "color": "#09B6A7"}, {"position": 1, "color": "#087E91"}]}},
                            {"label": "储备", "value": 3, "fill": {"angle": 45, "stops": [{"position": 0, "color": "#3A8BFF"}, {"position": 1, "color": "#0B43B5"}]}},
                        ],
                    },
                ]}],
            }
            out = root / "native-chart.pptx"
            packager.build(plan, out, root)

            with zipfile.ZipFile(out) as deck:
                slide_xml = deck.read("ppt/slides/slide1.xml").decode("utf-8")
                chart_xml = deck.read("ppt/charts/chart1.xml").decode("utf-8")
                embedding_names = [name for name in deck.namelist() if name.startswith("ppt/embeddings/")]
            self.assertIn("<a:gradFill", slide_xml)
            self.assertIn("<c:doughnutChart", chart_xml)
            self.assertIn('val="62"', chart_xml)
            self.assertGreaterEqual(chart_xml.count("<a:gradFill"), 2)
            self.assertEqual(len(embedding_names), 1)

            report = inspector.inspect_pptx(out)
            self.assertEqual(report["summary"]["nativeCharts"], 1)
            self.assertEqual(report["summary"]["nativeDoughnutCharts"], 1)
            self.assertGreaterEqual(report["summary"]["nativeGradientFills"], 3)

    def test_packager_writes_fidelity_first_ring_as_editable_block_arc_segments(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            plan = {
                "slide_width_in": 13.333,
                "slide_height_in": 7.5,
                "slides": [{"elements": [{
                    "id": "project-ring",
                    "type": "ring_chart",
                    "x": 1.0, "y": 1.0, "w": 2.5, "h": 2.5,
                    "rotation": 270, "thickness": .34, "gap_degrees": 1.2,
                    "segments": [
                        {"label": "在建", "value": 10, "fill": {"stops": [{"color": "#12B9AC"}, {"color": "#078C9C"}]}},
                        {"label": "储备", "value": 3, "fill": {"stops": [{"color": "#3E90FA"}, {"color": "#0A44B7"}]}},
                    ],
                }]}],
            }
            out = root / "native-ring.pptx"
            packager.build(plan, out, root)
            with zipfile.ZipFile(out) as deck:
                slide_xml = deck.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertEqual(slide_xml.count('prst="blockArc"'), 2)
            self.assertEqual(slide_xml.count("<a:gradFill"), 2)
            self.assertNotIn("<c:chart", slide_xml)
            angle_values = [
                int(value)
                for value in __import__("re").findall(r'<a:gd name="adj[12]" fmla="val (\d+)"', slide_xml)
            ]
            self.assertEqual(len(angle_values), 4)
            self.assertTrue(any(0 < value < 100_000 for value in angle_values))
            self.assertTrue(all(value <= 21_600_000 for value in angle_values))
            report = inspector.inspect_pptx(out)
            self.assertEqual(report["summary"]["nativeRingCharts"], 1)
            self.assertEqual(report["summary"]["nativeRingSegments"], 2)

    def test_asset_bundle_copies_reviewed_crops_and_preserves_manifest_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_crop = root / "header-art.png"
            source_crop.write_bytes(b"png-data")
            crop_report = root / "crop-report.json"
            crop_report.write_text(json.dumps({
                "outputs": [{
                    "id": "header-art",
                    "output_path": str(source_crop),
                    "width": 320,
                    "height": 120,
                    "source_crop_px": [10, 20, 330, 140],
                    "placement_hint": "top-right decoration",
                    "target_width_emu": 1828800,
                    "target_height_emu": 914400,
                    "source_kind": "decorative_artwork",
                    "reason": "not suitable for native reconstruction",
                    "warnings": [],
                }]
            }), encoding="utf-8")

            result = asset_bundler.build_bundle(crop_report, root / "bundle")
            manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["asset_count"], 1)
            self.assertEqual(manifest["assets"][0]["pixel_size"], [320, 120])
            self.assertEqual(manifest["assets"][0]["target_size_in"], [2.0, 1.0])
            self.assertEqual(manifest["assets"][0]["effective_ppi_at_target_size"], 120.0)
            self.assertTrue((root / "bundle" / "assets" / "header-art.png").exists())

    def test_generated_asset_bundle_only_accepts_transparent_png_assets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            asset = root / "generated-icon.png"
            image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
            image.putpixel((4, 4), (25, 115, 220, 255))
            image.save(asset)
            manifest_path = root / "generated-assets.json"
            manifest_path.write_text(json.dumps({"assets": [{
                "id": "generated-icon",
                "path": asset.name,
                "output_name": "generated-icon.png",
                "placement_hint": "top-right decoration",
                "target_size_in": [1.0, 1.0],
                "reason": "regenerated decorative icon",
            }]}), encoding="utf-8")

            result = generated_asset_bundler.build_bundle(manifest_path, root / "transparent-bundle")
            bundle = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
            item = bundle["assets"][0]
            self.assertTrue(item["has_alpha"])
            self.assertTrue(item["transparent_background_verified"])
            self.assertEqual(item["opaque_magenta_pixels"], 0)
            self.assertTrue((root / "transparent-bundle" / "assets" / "generated-icon.png").exists())

            opaque_asset = root / "opaque.png"
            Image.new("RGB", (8, 8), (255, 0, 255)).save(opaque_asset)
            manifest_path.write_text(json.dumps({"assets": [{
                "id": "opaque",
                "path": opaque_asset.name,
            }]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no alpha channel"):
                generated_asset_bundler.build_bundle(manifest_path, root / "opaque-bundle")

    def test_visual_asset_review_routes_placeholders_and_generated_asset_placement(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            plan_path = root / "plan.json"
            plan = {
                "slide_width_in": 13.333,
                "slide_height_in": 7.5,
                "strategy_review": {"regions": [{
                    "id": "tower-detail", "visual_type": "detailed_icon",
                    "expected_strategy": "source_icon_crop", "actual_strategy": "source_icon_crop",
                    "evidence_element_ids": ["tower-symbol"], "requires_text_overlay": False,
                }]},
                "slides": [{"id": "slide-a", "elements": [
                    {"id": "tower-symbol", "type": "text", "text": "~", "x": 1, "y": 1, "w": .4, "h": .4},
                    {"id": "trophy-label", "type": "text", "text": "\u2605 Achievement", "x": 1, "y": 1.5, "w": 1, "h": .3},
                    {"id": "title", "type": "text", "text": "Editable", "x": 2, "y": 1, "w": 1, "h": .3},
                ]}],
            }
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            discovered = asset_discovery.discover(plan_path)
            self.assertEqual(discovered["summary"]["glyph_placeholders"], 2)
            self.assertIn("trophy-label", {item["element_id"] for item in discovered["candidates"]})

            review_path = root / "review.json"
            review_path.write_text(json.dumps({"assets": [{
                "id": "tower-icon", "visual_type": "line_icon", "strategy": "generate_transparent",
                "source_element_ids": ["tower-symbol"], "source_bbox_px": [10, 10, 40, 40],
                "asset_id": "tower", "target_size_in": [.4, .4], "reason": "not a faithful text glyph",
            }]}), encoding="utf-8")
            candidates_path = root / "candidates.json"
            candidates_path.write_text(json.dumps({"candidates": [{"element_id": "tower-symbol", "confidence": "high"}]}), encoding="utf-8")
            review = asset_auditor.audit(plan_path, review_path, candidates_path=candidates_path)
            self.assertEqual(review["status"], "pass")

            asset_path = root / "tower.png"
            image = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
            image.putpixel((200, 200), (255, 255, 255, 255))
            image.save(asset_path)
            bundle_path = root / "asset_manifest.json"
            bundle_path.write_text(json.dumps({"assets": [{"id": "tower", "file": asset_path.name}]}), encoding="utf-8")
            placement_path = root / "placement.json"
            placement_path.write_text(json.dumps({"placements": [{
                "id": "tower", "asset_id": "tower", "slide_id": "slide-a", "picture_id": "tower-asset",
                "x": 1, "y": 1, "target_size_in": [.4, .4], "replace_element_ids": ["tower-symbol"],
                "fit": "contain", "horizontal_anchor": "left", "vertical_anchor": "top",
                "text_updates": [{"element_id": "title", "text": "Still editable", "x": 2.1}],
            }]}), encoding="utf-8")
            output = root / "plan.with-assets.json"
            report = asset_placement.apply(plan_path, placement_path, bundle_path, output)
            self.assertEqual(report["summary"]["inserted_generated_assets"], 1)
            self.assertEqual(report["placements"][0]["final_target_size_in"], [0.4, 0.4])
            output_plan = json.loads(output.read_text(encoding="utf-8"))
            ids = [item["id"] for item in output_plan["slides"][0]["elements"]]
            self.assertIn("tower-asset", ids)
            self.assertNotIn("tower-symbol", ids)
            updated_title = next(item for item in output_plan["slides"][0]["elements"] if item["id"] == "title")
            self.assertEqual(updated_title["text"], "Still editable")
            self.assertEqual(updated_title["x"], 2.1)
            region = output_plan["strategy_review"]["regions"][0]
            self.assertEqual(region["expected_strategy"], "generate_transparent")
            self.assertEqual(region["actual_strategy"], "generate_transparent")
            self.assertEqual(
                strategy_checker.check_plan(output_plan, require_strategy_review=True)["status"],
                "pass",
            )

    def test_sprite_splitter_creates_independent_alpha_assets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sprite = root / "sprite.png"
            image = Image.new("RGBA", (80, 40), (0, 0, 0, 0))
            draw = ImageDraw.Draw(image)
            draw.rectangle((8, 8, 22, 30), fill=(0, 90, 220, 255))
            draw.rectangle((56, 8, 70, 30), fill=(0, 150, 120, 255))
            image.save(sprite)
            manifest = root / "sprites.json"
            manifest.write_text(json.dumps({"sprites": [{"path": sprite.name, "outputs": [
                {"id": "left", "bbox": [0, 0, 40, 40]},
                {"id": "right", "bbox": [40, 0, 80, 40]},
            ]}]}), encoding="utf-8")
            report = sprite_splitter.split(manifest, root / "split")
            self.assertEqual(report["summary"]["asset_count"], 2)
            self.assertTrue(all(item["transparent_background_verified"] for item in report["outputs"]))

    def test_source_visual_inventory_requires_omitted_source_art_to_be_routed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.png"
            Image.new("RGB", (200, 100), (240, 245, 255)).save(source)
            inventory_path = root / "source_visual_inventory.json"
            inventory_path.write_text(json.dumps({"regions": [{
                "id": "footer-network-scene", "visual_type": "glowing_footer_illustration",
                "bbox_px": [10, 50, 90, 96], "importance": "high",
                "recommended_strategy": "generate_transparent", "reason": "not generic geometry",
            }]}), encoding="utf-8")
            review_path = root / "visual_asset_review.json"
            review_path.write_text(json.dumps({"assets": [{
                "id": "footer-network-scene", "visual_type": "glowing_footer_illustration",
                "strategy": "generate_transparent", "source_inventory_ids": ["footer-network-scene"],
                "asset_id": "footer-network-scene", "target_size_in": [1.0, .5], "reason": "generated",
            }]}), encoding="utf-8")
            final_plan = root / "final-plan.json"
            final_plan.write_text(json.dumps({"slides": [{"elements": [{
                "id": "footer-network-scene", "type": "picture",
                "source": {"kind": "generated_transparent_asset", "asset_id": "footer-network-scene"},
            }]}]}), encoding="utf-8")

            report = source_inventory_auditor.audit(inventory_path, review_path, source, final_plan)
            self.assertEqual(report["status"], "pass")

            missing_plan = root / "missing-plan.json"
            missing_plan.write_text(json.dumps({"slides": [{"elements": []}]}), encoding="utf-8")
            missing = source_inventory_auditor.audit(inventory_path, review_path, source, missing_plan)
            self.assertEqual(missing["status"], "warnings")
            self.assertEqual(missing["issues"][0]["issue"], "source_anchor_generated_asset_missing_from_final_plan")

    def test_visual_asset_workflow_combines_plan_and_source_inventory_gates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source.png"
            Image.new("RGB", (80, 40), (240, 245, 255)).save(source)
            plan = root / "plan.json"
            plan.write_text(json.dumps({"slides": [{"id": "slide", "elements": [
                {"id": "tower-symbol", "type": "text", "text": "~"},
            ]}]}), encoding="utf-8")
            review = root / "review.json"
            review.write_text(json.dumps({"assets": [{
                "id": "tower", "visual_type": "line_icon", "strategy": "generate_transparent",
                "source_element_ids": ["tower-symbol"], "source_inventory_ids": ["footer-scene"],
                "source_bbox_px": [2, 2, 20, 20], "asset_id": "tower", "target_size_in": [.3, .3], "reason": "generated",
            }]}), encoding="utf-8")
            inventory = root / "inventory.json"
            inventory.write_text(json.dumps({"regions": [{
                "id": "footer-scene", "visual_type": "line_icon", "bbox_px": [2, 2, 20, 20],
                "importance": "high", "recommended_strategy": "generate_transparent", "reason": "generated",
            }]}), encoding="utf-8")
            final_plan = root / "final.json"
            final_plan.write_text(json.dumps({"slides": [{"elements": [{
                "id": "tower", "type": "picture", "source": {"kind": "generated_transparent_asset", "asset_id": "tower"},
            }]}]}), encoding="utf-8")
            report = visual_asset_workflow.run(plan, review, inventory, source, root / "workflow", final_plan)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["summary"]["warning_count"], 0)


if __name__ == "__main__":
    unittest.main()
