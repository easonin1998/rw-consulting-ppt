from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def load_module(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


COMPILER = load_module("compile_fast_reconstruction_spec")
BOT = load_module("feishu_ppt_bot")
TEXT_FIT = load_module("check_reconstruction_plan_text_fit")
ASSET_RENDERER = load_module("generate_transparent_visual_assets")
CROP_EXTRACTOR = load_module("extract_source_crops")


class FastSpecTests(unittest.TestCase):
    def test_compiler_adds_safe_text_height_and_crop_picture(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec = {
                "title": "Fast test",
                "source_image": str(root / "source.png"),
                "slide": {"width": 13.333333, "height": 7.5},
                "elements": [
                    {"id": "title", "type": "text", "x": 1, "y": 1, "w": 3, "h": 0.05, "text": "测试标题", "font_size": 24}
                ],
                "assets": [
                    {"id": "ornament", "crop": [10, 20, 80, 90], "x": 0, "y": 0, "w": 1, "h": 1}
                ],
            }
            plan, crops = COMPILER.compile_spec(spec, root / "fast_reconstruction_spec.json")
            title = next(item for item in plan["slides"][0]["elements"] if item["id"] == "title")
            picture = next(item for item in plan["slides"][0]["elements"] if item["id"] == "ornament")

            self.assertEqual(title["font_face"], "Microsoft YaHei")
            self.assertGreater(title["h"], 0.05)
            self.assertEqual(title["trace_level"], "line")
            self.assertEqual(picture["path"], "crops/ornament.png")
            self.assertEqual(crops["crops"], [{"id": "ornament", "bbox": [10, 20, 80, 90]}])

    def test_fast_response_schema_requires_nullable_visual_mask_fields(self) -> None:
        schema = json.loads((SCRIPTS.parent / "references" / "fast-spec-response.schema.json").read_text(encoding="utf-8"))
        asset = schema["$defs"]["asset"]
        self.assertTrue(set(asset["properties"]).issubset(set(asset["required"])))
        self.assertEqual(asset["properties"]["clip_path_px"]["anyOf"][0]["type"], "null")
        self.assertEqual(asset["properties"]["mask_feather_px"]["anyOf"][0]["type"], "null")

    def test_fast_runner_creates_editable_pptx(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (160, 90), "white").save(source)
            spec = {
                "title": "Fast smoke test",
                "source_image": str(source),
                "elements": [
                    {"id": "background", "type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 13.333333, "h": 7.5, "fill": "#FFFFFF", "stroke": "none"},
                    {"id": "headline", "type": "text", "x": 1, "y": 1, "w": 5, "h": 0.1, "text": "测试标题", "font_size": 24, "bold": True},
                ],
                "assets": [{"id": "corner", "crop": [0, 0, 50, 30], "x": 0.2, "y": 0.2, "w": 1.2, "h": 0.7}],
            }
            spec_path = root / "fast_reconstruction_spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            pptx = root / "output" / "editable.pptx"
            subprocess.run(
                [sys.executable, str(SCRIPTS / "run_fast_reconstruction.py"), str(spec_path), "--out", str(pptx)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertTrue(pptx.exists())
            self.assertTrue((root / "output" / ".fast-run" / "editability_report.json").exists())

    def test_fast_runner_embeds_generated_transparent_icon(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (160, 90), "white").save(source)
            spec = {
                "title": "Generated icon smoke test",
                "source_image": str(source),
                "elements": [{"id": "background", "type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 13.333333, "h": 7.5, "fill": "#FFFFFF", "stroke": "none"}],
                "assets": [{
                    "id": "city-icon", "crop": [0, 0, 30, 30], "x": 0.3, "y": 0.3, "w": 0.8, "h": 0.8,
                    "reason": "test", "asset_mode": "generated_icon", "semantic": "city", "accent": "#1765BD", "foreground": "#FFFFFF", "container": "hexagon",
                }],
            }
            spec_path = root / "fast_reconstruction_spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            pptx = root / "output" / "editable.pptx"
            subprocess.run(
                [sys.executable, str(SCRIPTS / "run_fast_reconstruction.py"), str(spec_path), "--out", str(pptx)],
                check=True,
                capture_output=True,
                text=True,
            )
            icon = root / "output" / ".fast-run" / "generated_assets" / "city-icon.png"
            self.assertTrue(pptx.exists())
            self.assertTrue(icon.exists())
            with Image.open(icon).convert("RGBA") as image:
                self.assertEqual(image.getpixel((0, 0))[3], 0)

    def test_fast_runner_generates_the_compiled_outline_icon_variant(self) -> None:
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            image = Image.new("RGB", (160, 90), "white")
            draw = ImageDraw.Draw(image)
            draw.ellipse((12, 8, 78, 74), outline="#1765BD", width=4)
            draw.rectangle((40, 30, 50, 56), fill="#1765BD")
            image.save(source)
            spec = {
                "title": "Outline icon smoke test",
                "source_image": str(source),
                "elements": [{"id": "background", "type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 13.333333, "h": 7.5, "fill": "#FFFFFF", "stroke": "none"}],
                "assets": [{"id": "city-icon", "crop": [4, 0, 86, 82], "x": 1, "y": 1, "w": 0.8, "h": 0.8, "reason": "test", "asset_mode": "generated_icon", "semantic": "city", "accent": "#1765BD", "foreground": "#FFFFFF", "container": "circle"}],
            }
            spec_path = root / "fast_reconstruction_spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            pptx = root / "output" / "editable.pptx"
            subprocess.run([sys.executable, str(SCRIPTS / "run_fast_reconstruction.py"), str(spec_path), "--out", str(pptx)], check=True, capture_output=True, text=True)
            with Image.open(root / "output" / ".fast-run" / "generated_assets" / "city-icon.png").convert("RGBA") as icon:
                data = icon.get_flattened_data() if hasattr(icon, "get_flattened_data") else icon.getdata()
                visible = sum(1 for pixel in data if pixel[3] > 0)
                self.assertLess(visible, icon.width * icon.height * 0.45)


class FeishuEventTests(unittest.TestCase):
    def test_group_image_event_becomes_job(self) -> None:
        payload = {
            "event": {
                "sender": {"sender_type": "user"},
                "message": {
                    "message_id": "om_test",
                    "chat_id": "oc_group",
                    "chat_type": "group",
                    "message_type": "image",
                    "content": json.dumps({"image_key": "img_test"}),
                },
            }
        }
        job = BOT.extract_image_job(payload)
        self.assertIsNotNone(job)
        assert job
        self.assertEqual(job.resource_key, "img_test")
        self.assertEqual(job.resource_type, "image")

    def test_non_group_or_bot_events_are_ignored(self) -> None:
        payload = {
            "event": {
                "sender": {"sender_type": "bot"},
                "message": {"message_id": "om_test", "chat_type": "group", "message_type": "image", "content": "{}"},
            }
        }
        self.assertIsNone(BOT.extract_image_job(payload))

    def test_group_post_with_image_becomes_job(self) -> None:
        payload = {
            "event": {
                "sender": {"sender_type": "user", "sender_id": {"open_id": "ou_user"}},
                "message": {
                    "message_id": "om_post",
                    "chat_id": "oc_group",
                    "chat_type": "group",
                    "message_type": "post",
                    "mentions": [{"key": "@_user_1"}],
                    "content": json.dumps({"zh_cn": {"content": [[{"tag": "at"}, {"tag": "img", "image_key": "img_post"}]]}}),
                },
            }
        }
        job = BOT.extract_image_job(payload)
        self.assertIsNotNone(job)
        assert job
        self.assertEqual(job.resource_key, "img_post")
        self.assertEqual(job.resource_type, "image")

    def test_mention_then_image_queues_only_the_follow_up_image(self) -> None:
        class FakeApi:
            def __init__(self) -> None:
                self.messages: list[str] = []

            def reply_text(self, message_id: str, text: str, purpose: str) -> None:
                self.messages.append(f"{message_id}:{purpose}")

        class FakeExecutor:
            def __init__(self) -> None:
                self.calls: list[tuple[object, tuple[object, ...]]] = []

            def submit(self, func, *args):
                self.calls.append((func, args))

        with tempfile.TemporaryDirectory() as directory:
            settings = BOT.Settings("cli_test", "secret", "codex", Path(directory) / "codex-home", Path(directory), 60, 1, 120)
            bot = BOT.FeishuPptBot(settings)
            bot.api = FakeApi()
            bot.executor.shutdown(wait=False)
            bot.executor = FakeExecutor()
            mention = {
                "event": {
                    "sender": {"sender_type": "user", "sender_id": {"open_id": "ou_user"}},
                    "message": {
                        "message_id": "om_mention",
                        "chat_id": "oc_group",
                        "chat_type": "group",
                        "message_type": "text",
                        "mentions": [{"key": "@_user_1"}],
                        "content": json.dumps({"text": "@_user_1"}),
                    },
                }
            }
            image = {
                "event": {
                    "sender": {"sender_type": "user", "sender_id": {"open_id": "ou_user"}},
                    "message": {
                        "message_id": "om_image",
                        "chat_id": "oc_group",
                        "chat_type": "group",
                        "message_type": "image",
                        "content": json.dumps({"image_key": "img_follow_up"}),
                    },
                }
            }
            bot.handle_event(mention)
            self.assertEqual(len(bot.executor.calls), 1)
            bot.handle_event(image)
            self.assertEqual(len(bot.executor.calls), 2)
            self.assertEqual(bot.executor.calls[1][1][0].resource_key, "img_follow_up")

    def test_unavailable_codex_is_reported_when_bot_is_mentioned(self) -> None:
        class FakeExecutor:
            def __init__(self) -> None:
                self.calls: list[tuple[object, tuple[object, ...]]] = []

            def submit(self, func, *args):
                self.calls.append((func, args))

        with tempfile.TemporaryDirectory() as directory:
            settings = BOT.Settings("cli_test", "secret", "codex", Path(directory) / "codex-home", Path(directory), 60, 1, 120)
            bot = BOT.FeishuPptBot(settings)
            bot.executor.shutdown(wait=False)
            bot.executor = FakeExecutor()
            bot.set_codex_health(False, "not logged in", "auth")
            mention = {
                "event": {
                    "sender": {"sender_type": "user", "sender_id": {"open_id": "ou_user"}},
                    "message": {
                        "message_id": "om_mention",
                        "chat_id": "oc_group",
                        "chat_type": "group",
                        "message_type": "text",
                        "mentions": [{"key": "@_user_1"}],
                        "content": json.dumps({"text": "@_user_1"}),
                    },
                }
            }
            bot.handle_event(mention)
            self.assertEqual(len(bot.executor.calls), 1)
            self.assertEqual(bot.executor.calls[0][0].__name__, "_reply_codex_unavailable")

    def test_codex_runner_uses_dedicated_codex_home(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = BOT.Settings("cli_test", "secret", "codex", root / "bot-home", root / "runs", 60, 1, 120)
            environment = BOT.CodexRunner(settings).command_env()
            self.assertEqual(environment["CODEX_HOME"], str(root / "bot-home"))
            self.assertTrue((root / "bot-home").is_dir())

    def test_codex_run_status_is_machine_readable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "codex_run_status.json"
            BOT.CodexRunner._write_run_status(path, "running", "pid=123")
            status = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(status["state"], "running")
            self.assertEqual(status["detail"], "pid=123")

    def test_codex_runner_rejects_missing_downloaded_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = BOT.Settings("cli_test", "secret", "codex", root / "bot-home", root / "runs", 60, 1, 120)
            with self.assertRaises(FileNotFoundError):
                BOT.CodexRunner(settings).run(root / "missing.png", root / "job")

    def test_codex_spec_command_attaches_downloaded_source_image(self) -> None:
        source = Path(r"F:\jobs\source.png")
        workspace = Path(r"F:\jobs\current")
        response = workspace / "model_fast_spec.json"
        command = BOT.CodexRunner._build_spec_command("codex", source, "convert this image", workspace, response)
        self.assertEqual(command[0:2], ["codex", "exec"])
        self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
        self.assertIn("--skip-git-repo-check", command)
        self.assertEqual(command[command.index("--cd") + 1], str(workspace))
        self.assertEqual(command[command.index("--output-schema") + 1], str(BOT.FAST_SPEC_SCHEMA))
        self.assertEqual(command[command.index("--output-last-message") + 1], str(response))
        self.assertEqual(command[command.index("--image") + 1], str(source))
        self.assertEqual(command[-2:], ["--", "-"])
        self.assertNotIn("convert this image", command)

        repair_command = BOT.CodexRunner._build_spec_command(
            "codex", source, "repair this JSON", workspace, response, include_source_image=False, response_schema=None
        )
        self.assertNotIn("--image", repair_command)
        self.assertNotIn("--output-schema", repair_command)

    def test_fast_prompt_uses_precomputed_ocr_without_tool_work(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ocr = root / "ocr.json"
            ocr.write_text(json.dumps({"image_size_px": [100, 50], "records": [{"id": "ocr_1", "text": "标题", "bbox_px": [1, 2, 30, 10]}]}), encoding="utf-8")
            prompt = BOT.CodexRunner._build_fast_prompt(root / "source.png", ocr)
            self.assertIn("OCR_GEOMETRY_JSON", prompt)
            self.assertIn("Do not call tools", prompt)
            self.assertIn("标题", prompt)

    def test_write_fast_spec_adds_trusted_source_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            response = root / "response.json"
            response.write_text(json.dumps({"title": "测试", "elements": [], "assets": []}), encoding="utf-8")
            ocr = root / "ocr.json"
            ocr.write_text(json.dumps({"image_size_px": [100, 50], "records": []}), encoding="utf-8")
            spec = root / "fast_reconstruction_spec.json"
            BOT.CodexRunner._write_fast_spec(response, root / "source.png", ocr, spec)
            data = json.loads(spec.read_text(encoding="utf-8"))
            self.assertEqual(data["source_image"], str(root / "source.png"))
            self.assertEqual(data["source_ocr"], str(ocr))

    def test_fast_repair_updates_only_existing_text_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            response = root / "repair.json"
            response.write_text(json.dumps({"patches": [{"id": "title", "set": {"allow_single_character_line": True}}]}), encoding="utf-8")
            spec = root / "fast_reconstruction_spec.json"
            spec.write_text(json.dumps({"elements": [{"id": "title", "type": "text", "text": "四"}], "assets": []}), encoding="utf-8")
            BOT.CodexRunner._apply_fast_spec_patches(response, spec)
            repaired = json.loads(spec.read_text(encoding="utf-8"))
            self.assertTrue(repaired["elements"][0]["allow_single_character_line"])

    def test_fast_spec_normalizes_consistent_xywh_asset_crops(self) -> None:
        assets = [
            {"id": "first", "crop": [10, 20, 30, 40]},
            {"id": "second", "crop": [50, 60, 70, 10]},
        ]
        BOT.CodexRunner._normalize_asset_crops(assets, 200, 100)
        self.assertEqual(assets[0]["crop"], [10, 20, 40, 60])
        self.assertEqual(assets[1]["crop"], [50, 60, 120, 70])

    def test_fast_spec_scales_normalized_slide_coordinates_without_touching_crops(self) -> None:
        elements = [
            {"id": "background", "type": "shape", "x": 0, "y": 0, "w": 1, "h": 1},
            {"id": "title", "type": "text", "x": 0.1, "y": 0.2, "w": 0.5, "h": 0.08},
            {"id": "divider", "type": "line", "x1": 0.1, "y1": 0.5, "x2": 0.7, "y2": 0.5},
        ]
        assets = [{"id": "icon", "x": 0.2, "y": 0.3, "w": 0.07, "h": 0.12, "crop": [10, 20, 30, 40]}]
        BOT.CodexRunner._normalize_slide_coordinates(elements, assets)
        self.assertAlmostEqual(elements[0]["w"], 13.333333, places=5)
        self.assertAlmostEqual(elements[0]["h"], 7.5, places=5)
        self.assertAlmostEqual(elements[1]["x"], 1.333333, places=5)
        self.assertAlmostEqual(elements[2]["y1"], 3.75, places=5)
        self.assertAlmostEqual(assets[0]["h"], 0.9, places=5)
        self.assertEqual(assets[0]["crop"], [10, 20, 30, 40])

    def test_fast_spec_normalizes_foreground_clip_paths(self) -> None:
        assets = [{
            "id": "foreground", "asset_mode": "source_crop", "crop": [10, 20, 80, 90],
            "clip_path_px": [[-5, 20], [80, 20], [120, 90], [10, 110]],
        }]
        BOT.CodexRunner._normalize_asset_metadata(assets)
        BOT.CodexRunner._normalize_asset_crops(assets, 100, 100)
        BOT.CodexRunner._normalize_asset_clip_paths(assets, 100, 100)
        self.assertEqual(assets[0]["layer"], "foreground")
        self.assertEqual(assets[0]["clip_path_px"], [[0, 20], [80, 20], [100, 90], [10, 100]])

    def test_fast_spec_keeps_inch_coordinates_unchanged(self) -> None:
        elements = [{"id": "background", "type": "shape", "x": 0, "y": 0, "w": 13.333333, "h": 7.5}]
        assets = [{"id": "icon", "x": 1.2, "y": 0.3, "w": 0.7, "h": 0.8}]
        BOT.CodexRunner._normalize_slide_coordinates(elements, assets)
        self.assertEqual(elements[0]["w"], 13.333333)
        self.assertEqual(assets[0]["x"], 1.2)

    def test_fast_spec_backfills_a_three_sided_source_crop_seam(self) -> None:
        elements = [{"id": "background", "type": "shape", "x": 0, "y": 0, "w": 13.333333, "h": 7.5}]
        assets = [
            {"id": "top", "asset_mode": "source_crop", "crop": [810, 0, 1672, 645]},
            {"id": "left", "asset_mode": "source_crop", "crop": [0, 645, 1270, 880]},
            {"id": "bottom", "asset_mode": "source_crop", "crop": [1150, 760, 1672, 941]},
        ]
        BOT.CodexRunner._backfill_three_sided_crop_seams(elements, assets, 1672, 941)
        self.assertEqual(len(assets), 3)
        self.assertEqual(assets[1]["crop"], [0, 645, 1672, 880])
        self.assertAlmostEqual(assets[1]["w"], 13.333333, places=5)

    def test_compiler_repairs_tolerant_multicrop_visual_coverage(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (1672, 941), "white").save(source)
            spec = {
                "source_image": str(source),
                "slide": {"width": 13.333333, "height": 7.5},
                "elements": [{"id": "background", "type": "shape", "shape": "rect", "x": 0, "y": 0, "w": 13.333333, "h": 7.5, "fill": "#FFFFFF"}],
                "assets": [
                    {"id": "top", "asset_mode": "source_crop", "crop": [798, 0, 1672, 644], "x": 6.36, "y": 0, "w": 6.97, "h": 5.13},
                    {"id": "interchange", "asset_mode": "source_crop", "crop": [0, 645, 295, 861], "x": 0, "y": 5.14, "w": 2.36, "h": 1.72},
                    {"id": "metro", "asset_mode": "source_crop", "crop": [296, 645, 548, 858], "x": 2.34, "y": 5.14, "w": 2.03, "h": 1.70},
                    {"id": "greenway", "asset_mode": "source_crop", "crop": [549, 645, 829, 858], "x": 4.35, "y": 5.14, "w": 2.26, "h": 1.70},
                    {"id": "public-space", "asset_mode": "source_crop", "crop": [831, 645, 1081, 858], "x": 6.59, "y": 5.14, "w": 2.0, "h": 1.70},
                    {"id": "band", "asset_mode": "source_crop", "crop": [1083, 645, 1367, 858], "x": 8.56, "y": 5.14, "w": 2.28, "h": 1.70},
                    {"id": "train", "asset_mode": "source_crop", "crop": [1165, 762, 1672, 941], "x": 9.30, "y": 6.05, "w": 4.03, "h": 1.45},
                ],
            }
            plan, crops = COMPILER.compile_spec(spec, root / "spec.json")
            repaired_band = next(item["bbox"] for item in crops["crops"] if item["id"] == "source-composite-interchange")
            self.assertGreaterEqual(repaired_band[2], 1672)
            self.assertGreaterEqual(repaired_band[3], 858)
            ids = [item["id"] for item in plan["slides"][0]["elements"]]
            self.assertIn("source-composite-interchange", ids)

    def test_compiler_infers_transparent_outline_badges_from_source(self) -> None:
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            image = Image.new("RGB", (120, 120), "white")
            draw = ImageDraw.Draw(image)
            draw.ellipse((18, 18, 102, 102), outline="#075EC8", width=5)
            draw.rectangle((54, 48, 66, 78), fill="#075EC8")
            image.save(source)
            spec = {
                "source_image": str(source),
                "elements": [],
                "assets": [{"id": "city", "asset_mode": "generated_icon", "crop": [10, 10, 110, 110], "x": 1, "y": 1, "w": 1, "h": 1, "semantic": "city", "accent": "#075EC8", "foreground": "#FFFFFF", "container": "circle"}],
            }
            plan, _crops = COMPILER.compile_spec(spec, root / "spec.json")
            picture = plan["slides"][0]["elements"][0]
            self.assertEqual(picture["source"]["container"], "circle_outline")

    def test_compiler_composites_a_continuous_visual_band(self) -> None:
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            image = Image.new("RGB", (400, 200), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((0, 80, 99, 150), fill="#1D75CE")
            draw.rectangle((100, 80, 199, 150), fill="#12A2A0")
            draw.rectangle((200, 80, 299, 150), fill="#E88C17")
            image.save(source)
            spec = {
                "source_image": str(source),
                "elements": [],
                "assets": [
                    {"id": "panel-a", "asset_mode": "source_crop", "crop": [0, 80, 100, 151], "x": 0, "y": 3, "w": 3.33, "h": 2.66},
                    {"id": "panel-b", "asset_mode": "source_crop", "crop": [100, 80, 200, 151], "x": 3.33, "y": 3, "w": 3.33, "h": 2.66},
                    {"id": "panel-c", "asset_mode": "source_crop", "crop": [200, 80, 300, 151], "x": 6.66, "y": 3, "w": 3.33, "h": 2.66},
                ],
            }
            plan, crops = COMPILER.compile_spec(spec, root / "spec.json")
            self.assertEqual(crops["crops"], [{"id": "source-composite-panel-a", "bbox": [0, 80, 300, 151]}])
            pictures = [element for element in plan["slides"][0]["elements"] if element["type"] == "picture"]
            self.assertEqual([picture["id"] for picture in pictures], ["source-composite-panel-a"])

    def test_compiler_keeps_masked_foreground_above_native_objects(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (400, 200), "white").save(source)
            spec = {
                "source_image": str(source),
                "elements": [{"id": "native-cover", "type": "shape", "shape": "rect", "x": 0, "y": 5, "w": 13.3, "h": 2.5, "fill": "#FFFFFF", "stroke": "none"}],
                "assets": [
                    {"id": "base-a", "asset_mode": "source_crop", "crop": [0, 60, 100, 130], "x": 0, "y": 2.25, "w": 3.33, "h": 2.6},
                    {"id": "base-b", "asset_mode": "source_crop", "crop": [100, 60, 200, 130], "x": 3.33, "y": 2.25, "w": 3.33, "h": 2.6},
                    {"id": "base-c", "asset_mode": "source_crop", "crop": [200, 60, 300, 130], "x": 6.66, "y": 2.25, "w": 3.33, "h": 2.6},
                    {"id": "foreground", "asset_mode": "source_crop", "crop": [240, 100, 400, 200], "x": 8, "y": 3.75, "w": 5.33, "h": 3.75, "layer": "foreground", "clip_path_px": [[240, 130], [300, 100], [400, 100], [400, 200], [240, 200]]},
                ],
            }
            plan, crops = COMPILER.compile_spec(spec, root / "spec.json")
            crop = next(item for item in crops["crops"] if item["id"] == "foreground")
            self.assertEqual(crop["alpha"], "polygon")
            ids = [item["id"] for item in plan["slides"][0]["elements"]]
            self.assertLess(ids.index("source-composite-base-a"), ids.index("native-cover"))
            self.assertLess(ids.index("native-cover"), ids.index("foreground"))

    def test_polygon_source_crop_has_a_real_transparent_matte(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (100, 100), "#1765BD").save(source)
            manifest = root / "crops.json"
            manifest.write_text(json.dumps({
                "source_image": str(source),
                "crops": [{"id": "overlay", "bbox": [0, 0, 100, 100], "alpha": "polygon", "clip_path_px": [[0, 0], [100, 0], [0, 100]], "mask_feather_px": 0}],
            }), encoding="utf-8")
            out_dir = root / "out"
            CROP_EXTRACTOR.extract(manifest, str(out_dir), str(root / "report.json"), None)
            with Image.open(out_dir / "overlay.png").convert("RGBA") as image:
                self.assertGreater(image.getpixel((20, 20))[3], 245)
                self.assertEqual(image.getpixel((80, 80))[3], 0)

    def test_fast_spec_does_not_backfill_over_editable_text(self) -> None:
        elements = [
            {"id": "background", "type": "shape", "x": 0, "y": 0, "w": 13.333333, "h": 7.5},
            {"id": "label", "type": "text", "x": 10.2, "y": 5.2, "w": 2.5, "h": 0.5, "text": "保留文字"},
        ]
        assets = [
            {"id": "top", "asset_mode": "source_crop", "crop": [810, 0, 1672, 645]},
            {"id": "left", "asset_mode": "source_crop", "crop": [0, 645, 1270, 880]},
            {"id": "bottom", "asset_mode": "source_crop", "crop": [1150, 760, 1672, 941]},
        ]
        BOT.CodexRunner._backfill_three_sided_crop_seams(elements, assets, 1672, 941)
        self.assertEqual(len(assets), 3)

    def test_promoted_icon_crop_preserves_a_none_container(self) -> None:
        elements = [{"id": "icon_ring", "type": "shape", "shape": "oval", "x": 1.0, "y": 1.0, "w": 0.7, "h": 0.7}]
        assets = [{"id": "icon_city", "asset_mode": "source_crop", "semantic": "city skyline", "container": "none", "x": 1.1, "y": 1.1, "w": 0.45, "h": 0.45, "crop": [10, 10, 50, 50]}]
        BOT.CodexRunner._promote_source_icon_assets(elements, assets)
        self.assertEqual(assets[0]["asset_mode"], "generated_icon")
        self.assertEqual(assets[0]["container"], "none")

    def test_transparent_icon_without_container_uses_the_accent_colour(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "city.png"
            ASSET_RENDERER.make_icon({"id": "city", "semantic": "city", "container": "none", "accent": "#0759C8", "foreground": "#FFFFFF", "w": 0.5, "h": 0.5}, path)
            with Image.open(path).convert("RGBA") as icon:
                pixels = icon.load()
                visible = [pixels[x, y] for y in range(icon.height) for x in range(icon.width) if pixels[x, y][3] > 0]
            self.assertTrue(any(pixel[2] > pixel[0] and pixel[2] > pixel[1] for pixel in visible))

    def test_transparent_icon_with_outline_container_keeps_its_centre_transparent(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "city-outline.png"
            ASSET_RENDERER.make_icon({"id": "city", "semantic": "city", "container": "circle_outline", "accent": "#0759C8", "foreground": "#FFFFFF", "w": 0.7, "h": 0.7}, path)
            with Image.open(path).convert("RGBA") as icon:
                data = icon.get_flattened_data() if hasattr(icon, "get_flattened_data") else icon.getdata()
                visible = sum(1 for pixel in data if pixel[3] > 0)
                self.assertLess(visible, icon.width * icon.height * 0.45)

    def test_fast_spec_replaces_single_segment_ring_and_visual_glyph(self) -> None:
        elements = [
            {
                "id": "ring",
                "type": "ring_chart",
                "x": 1,
                "y": 1,
                "w": 1,
                "h": 1,
                "thickness": 0.03,
                "segments": [{"label": "outline", "value": 100, "fill": "#123456"}],
            },
            {"id": "icon", "type": "text", "x": 2, "y": 2, "w": 0.4, "h": 0.4, "text": "▶"},
        ]
        assets: list[object] = []
        BOT.CodexRunner._normalize_single_segment_rings(elements, assets, 1333, 750)
        BOT.CodexRunner._replace_visual_glyphs(elements, assets, 1333, 750)
        self.assertEqual(elements, [])
        self.assertEqual(len(assets), 2)
        self.assertEqual(assets[0]["asset_mode"], "generated_icon")
        self.assertEqual(assets[1]["id"], "icon-generated")

    def test_fast_spec_rebuilds_chinese_icon_placeholder_with_its_container(self) -> None:
        elements = [
            {"id": "right5_icon", "type": "shape", "shape": "chevron", "x": 8.38, "y": 3.71, "w": 0.9, "h": 0.77, "fill": "#8041C4"},
            {"id": "right5_icon_text", "type": "text", "x": 8.56, "y": 3.86, "w": 0.5, "h": 0.35, "text": "鼎"},
            {"id": "right5_title", "type": "text", "x": 9.36, "y": 3.65, "w": 1.8, "h": 0.34, "text": "5. 文明城市"},
        ]
        assets: list[object] = []
        BOT.CodexRunner._replace_visual_glyphs(elements, assets, 1333, 750)
        self.assertEqual(elements, [{"id": "right5_title", "type": "text", "x": 9.36, "y": 3.65, "w": 1.8, "h": 0.34, "text": "5. 文明城市"}])
        self.assertEqual(assets[0]["id"], "right5_icon-generated")
        self.assertEqual(assets[0]["semantic"], "columns")
        self.assertEqual(assets[0]["container"], "hexagon")
        self.assertEqual(assets[0]["asset_mode"], "generated_icon")

    def test_fast_spec_conservatively_fits_cjk_text_to_declared_lines(self) -> None:
        elements = [{"id": "label", "type": "text", "text": "城市文明演进的\n载体", "w": 1.56, "font_size": 15.5}]
        BOT.CodexRunner._fit_text_to_declared_lines(elements)
        self.assertLess(elements[0]["font_size"], 15.5)
        self.assertGreater(elements[0]["font_size"], 6)

    def test_whole_single_character_title_is_not_treated_as_a_wrap_failure(self) -> None:
        standalone = {"slides": [{"elements": [{"id": "title-part", "type": "text", "text": "十", "x": 1, "y": 1, "w": 0.8, "h": 0.8, "font_size": 32, "word_wrap": False}]}]}
        split_line = {"slides": [{"elements": [{"id": "bad-wrap", "type": "text", "text": "四\n十", "x": 1, "y": 1, "w": 0.8, "h": 1.2, "font_size": 20, "word_wrap": True}]}]}
        self.assertEqual(TEXT_FIT.check_plan(standalone)["status"], "pass")
        self.assertEqual(TEXT_FIT.check_plan(split_line)["warnings"][0]["warning"], "single_character_line")

    def test_short_or_rate_limited_codex_failures_are_retried(self) -> None:
        self.assertTrue(BOT.CodexRunner._is_retriable_request_failure("", ""))
        self.assertTrue(BOT.CodexRunner._is_retriable_request_failure("", "rate limit exceeded"))
        self.assertFalse(BOT.CodexRunner._is_retriable_request_failure("", "The reconstruction schema omitted a required assets field and must be fixed before retrying."))
        self.assertFalse(
            BOT.CodexRunner._is_retriable_request_failure(
                "",
                "Invalid schema for response_format 'codex_output_schema': Missing 'layer'. ERROR: Reconnecting... 1/5",
            )
        )

    def test_codex_output_preserves_gb18030_error_diagnostics(self) -> None:
        self.assertEqual(BOT.CodexRunner._decode_codex_output("请求过于频繁".encode("gb18030")), "请求过于频繁")

    def test_bot_retries_a_transient_codex_failure_without_a_new_image(self) -> None:
        class FakeRunner:
            def __init__(self) -> None:
                self.calls: list[Path] = []

            def run(self, _source: Path, run_dir: Path) -> Path:
                self.calls.append(run_dir)
                if len(self.calls) == 1:
                    raise BOT.CodexTransientError("temporary upstream request failure")
                return run_dir / "output" / "editable.pptx"

        class FakeApi:
            def __init__(self) -> None:
                self.notices: list[str] = []

            def reply_text(self, _message_id: str, text: str, _kind: str) -> None:
                self.notices.append(text)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = BOT.Settings("cli_test", "secret", "codex", root / "bot-home", root / "runs", 60, 1, 120)
            bot = BOT.FeishuPptBot(settings)
            bot.runner = FakeRunner()
            bot.api = FakeApi()
            envelope = BOT.MessageEnvelope("om_retry", "oc_group", "", "image", False, True, [])
            original_sleep = BOT.time.sleep
            try:
                BOT.time.sleep = lambda _seconds: None
                result = bot._run_conversion_with_recovery(root / "source.png", root / "job", envelope)
            finally:
                BOT.time.sleep = original_sleep
                bot.executor.shutdown(wait=False)
            self.assertEqual(result, root / "job" / "recovery-02" / "output" / "editable.pptx")
            self.assertEqual(len(bot.runner.calls), 2)
            self.assertEqual(len(bot.api.notices), 1)

    def test_fast_spec_merges_adjacent_body_lines_without_a_model_repair(self) -> None:
        elements = [
            {"id": "line-one", "type": "text", "x": 2.3, "y": 3.0, "w": 2.7, "h": 0.22, "text": "舒适便利，优化空间结构", "font_size": 11.5, "color": "#252525", "align": "left", "bold": False},
            {"id": "line-two", "type": "text", "x": 2.3, "y": 3.25, "w": 2.7, "h": 0.22, "text": "提升公共服务，稳步推进城市更新", "font_size": 11.5, "color": "#252525", "align": "left", "bold": False},
        ]
        BOT.CodexRunner._merge_adjacent_text_lines(elements)
        self.assertEqual(len(elements), 1)
        self.assertEqual(elements[0]["text"], "舒适便利，优化空间结构\n提升公共服务，稳步推进城市更新")
        self.assertEqual(elements[0]["trace_level"], "paragraph")

    def test_transparent_asset_renderer_accepts_descriptive_model_semantics(self) -> None:
        self.assertEqual(ASSET_RENDERER.normalized_semantic("innovation lightbulb gears"), "lightbulb")
        self.assertEqual(ASSET_RENDERER.normalized_semantic("livable home heart"), "home_heart")
        self.assertEqual(ASSET_RENDERER.normalized_semantic("urban renewal tool"), "wrench")

    def test_codex_runner_recovers_fresh_reported_pptx_into_job_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            generated = root / "outputs" / "shared" / "generated.pptx"
            generated.parent.mkdir(parents=True)
            generated.write_bytes(b"pptx")
            output_dir = root / "job" / "output"
            output_dir.mkdir(parents=True)
            recovered = BOT.CodexRunner._recover_reported_pptx(
                f"[PPTX](</{generated.as_posix()}>)", output_dir, root / "outputs", generated.stat().st_mtime
            )
            self.assertEqual(recovered, output_dir / "generated.pptx")
            self.assertEqual(recovered.read_bytes(), b"pptx")

    def test_message_id_claim_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = BOT.JobStore(Path(directory) / "jobs.sqlite3")
            self.assertTrue(store.claim("om_test"))
            self.assertFalse(store.claim("om_test"))


if __name__ == "__main__":
    unittest.main()
