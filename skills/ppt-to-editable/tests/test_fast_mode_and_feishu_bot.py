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
            title = plan["slides"][0]["elements"][0]
            picture = plan["slides"][0]["elements"][1]

            self.assertEqual(title["font_face"], "Microsoft YaHei")
            self.assertGreater(title["h"], 0.05)
            self.assertEqual(title["trace_level"], "line")
            self.assertEqual(picture["path"], "crops/ornament.png")
            self.assertEqual(crops["crops"], [{"id": "ornament", "bbox": [10, 20, 80, 90]}])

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

    def test_codex_exec_command_attaches_downloaded_source_image(self) -> None:
        source = Path(r"F:\jobs\source.png")
        command = BOT.CodexRunner._build_exec_command("codex", source, "convert this image")
        self.assertEqual(command[0:2], ["codex", "exec"])
        self.assertEqual(command[command.index("--image") + 1], str(source))
        self.assertEqual(command[-2:], ["--", "convert this image"])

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
