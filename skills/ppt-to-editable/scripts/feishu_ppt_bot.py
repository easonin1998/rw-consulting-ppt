#!/usr/bin/env python3
"""Receive an @-bot image in Feishu, run ppt-to-editable, and reply with PPTX.

This service uses Feishu long connections, so it does not require a public
callback URL. It supports an image that mentions the bot directly and the more
common Feishu desktop flow: mention the bot, then send the image separately.
"""

from __future__ import annotations

import argparse
import json
import locale
import logging
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
FAST_SPEC_SCHEMA = SKILL_DIR / "references" / "fast-spec-response.schema.json"
SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class FeishuApiError(RuntimeError):
    pass


class CodexAuthenticationError(RuntimeError):
    pass


class CodexTransientError(RuntimeError):
    """A short-lived Codex request failure that is safe to retry without user input."""


def load_env_file(path: Path | None) -> None:
    if not path or not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    app_id: str
    app_secret: str
    codex_executable: str
    codex_home: Path
    runs_dir: Path
    timeout_seconds: int
    workers: int
    mention_window_seconds: int
    codex_attempts: int = 2

    @classmethod
    def from_env(cls) -> "Settings":
        app_id = os.environ.get("FEISHU_APP_ID", "").strip()
        app_secret = os.environ.get("FEISHU_APP_SECRET", "").strip()
        if not app_id or not app_secret:
            raise ValueError("FEISHU_APP_ID and FEISHU_APP_SECRET must be configured in the local .env file.")
        return cls(
            app_id=app_id,
            app_secret=app_secret,
            codex_executable=os.environ.get("CODEX_EXECUTABLE", "codex").strip() or "codex",
            codex_home=Path(os.environ.get("FEISHU_CODEX_HOME", str(REPO_ROOT / ".tooling" / "feishu-codex-home"))).expanduser(),
            runs_dir=Path(os.environ.get("FEISHU_RUNS_DIR", str(REPO_ROOT / "outputs" / "feishu-runs"))).expanduser(),
            timeout_seconds=max(60, int(os.environ.get("CODEX_TIMEOUT_SECONDS", "1800"))),
            workers=max(1, int(os.environ.get("FEISHU_WORKERS", "1"))),
            mention_window_seconds=max(30, int(os.environ.get("FEISHU_MENTION_WINDOW_SECONDS", "120"))),
            codex_attempts=max(1, min(3, int(os.environ.get("FEISHU_CODEX_MAX_ATTEMPTS", "3")))),
        )


@dataclass(frozen=True)
class ImageJob:
    message_id: str
    resource_key: str
    resource_type: str
    original_name: str
    chat_id: str


@dataclass(frozen=True)
class MessageEnvelope:
    message_id: str
    chat_id: str
    sender_id: str
    message_type: str
    is_bot: bool
    is_group: bool
    mentions: list[dict[str, Any]]


def _sender_identifier(sender: dict[str, Any]) -> str:
    sender_id = sender.get("sender_id") or {}
    if not isinstance(sender_id, dict):
        return ""
    for key in ("open_id", "user_id", "union_id"):
        value = str(sender_id.get(key) or "").strip()
        if value:
            return value
    return ""


class JobStore:
    """Persist message-level idempotency so Feishu retries do not duplicate work."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.Lock()
        conn = self._connect()
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS jobs (message_id TEXT PRIMARY KEY, state TEXT NOT NULL, updated_at REAL NOT NULL, detail TEXT)"
            )
            conn.commit()
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def claim(self, message_id: str) -> bool:
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO jobs(message_id, state, updated_at, detail) VALUES (?, ?, ?, ?)",
                    (message_id, "queued", time.time(), ""),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                return False
            finally:
                conn.close()
        return True

    def update(self, message_id: str, state: str, detail: str = "") -> None:
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE jobs SET state = ?, updated_at = ?, detail = ? WHERE message_id = ?",
                    (state, time.time(), detail[-4000:], message_id),
                )
                conn.commit()
            finally:
                conn.close()


class FeishuApi:
    api_base = "https://open.feishu.cn/open-apis"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._token = ""
        self._token_expiry = 0.0
        self._lock = threading.Lock()

    def tenant_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_expiry:
                return self._token
            payload = json.dumps({"app_id": self.settings.app_id, "app_secret": self.settings.app_secret}).encode("utf-8")
            request = Request(
                f"{self.api_base}/auth/v3/tenant_access_token/internal",
                data=payload,
                headers={"Content-Type": "application/json; charset=utf-8"},
                method="POST",
            )
            data = self._read_json(request)
            if int(data.get("code", -1)) != 0 or not data.get("tenant_access_token"):
                raise FeishuApiError(f"Unable to obtain tenant token: {data}")
            self._token = str(data["tenant_access_token"])
            self._token_expiry = time.time() + max(60, int(data.get("expire", 7200)) - 300)
            return self._token

    def _authorized_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.tenant_token()}"}

    @staticmethod
    def _read_json(request: Request) -> dict[str, Any]:
        try:
            with urlopen(request, timeout=30) as response:
                payload = response.read().decode("utf-8")
        except HTTPError as exc:
            raise FeishuApiError(f"Feishu HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}") from exc
        except URLError as exc:
            raise FeishuApiError(f"Unable to reach Feishu: {exc}") from exc
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise FeishuApiError("Feishu returned a non-JSON API response.") from exc
        if int(data.get("code", 0)) != 0:
            raise FeishuApiError(f"Feishu API error: {data}")
        return data

    @staticmethod
    def _multipart(fields: dict[str, str], file_field: str, file_path: Path) -> tuple[bytes, str]:
        boundary = f"----pptToEditable{uuid.uuid4().hex}"
        chunks: list[bytes] = []
        for key, value in fields.items():
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode(),
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(),
                    str(value).encode("utf-8"),
                    b"\r\n",
                ]
            )
        mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"\r\n'.encode(),
                f"Content-Type: {mime}\r\n\r\n".encode(),
                file_path.read_bytes(),
                b"\r\n",
                f"--{boundary}--\r\n".encode(),
            ]
        )
        return b"".join(chunks), boundary

    def download_resource(self, job: ImageJob, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        url = (
            f"{self.api_base}/im/v1/messages/{quote(job.message_id, safe='')}/resources/"
            f"{quote(job.resource_key, safe='')}?type={quote(job.resource_type, safe='')}"
        )
        headers = {**self._authorized_headers(), "Content-Type": "application/json; charset=utf-8"}
        request = Request(url, headers=headers, method="GET")
        try:
            with urlopen(request, timeout=60) as response:
                data = response.read()
                content_type = response.headers.get_content_type()
        except HTTPError as exc:
            raise FeishuApiError(f"Unable to download source image (HTTP {exc.code}): {exc.read().decode('utf-8', 'replace')}") from exc
        if not data:
            raise FeishuApiError("Feishu returned an empty image resource.")
        suffix = destination.suffix or mimetypes.guess_extension(content_type) or ".png"
        path = destination.with_suffix(suffix)
        path.write_bytes(data)
        if path.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
            raise FeishuApiError(f"Unsupported input resource type: {path.suffix}")
        return path

    def upload_pptx(self, pptx: Path) -> str:
        if pptx.stat().st_size == 0 or pptx.stat().st_size > 30 * 1024 * 1024:
            raise FeishuApiError("PPTX must be between 1 byte and 30 MB for Feishu IM file upload.")
        body, boundary = self._multipart({"file_type": "pptx", "file_name": pptx.name}, "file", pptx)
        request = Request(
            f"{self.api_base}/im/v1/files",
            data=body,
            headers={**self._authorized_headers(), "Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        data = self._read_json(request)
        file_key = ((data.get("data") or {}).get("file_key"))
        if not file_key:
            raise FeishuApiError(f"Feishu upload returned no file_key: {data}")
        return str(file_key)

    def reply(self, message_id: str, msg_type: str, content: dict[str, Any], purpose: str) -> None:
        payload = json.dumps(
            {"msg_type": msg_type, "content": json.dumps(content, ensure_ascii=False), "uuid": f"ppt-{purpose}-{uuid.uuid4().hex[:20]}"},
            ensure_ascii=False,
        ).encode("utf-8")
        request = Request(
            f"{self.api_base}/im/v1/messages/{quote(message_id, safe='')}/reply",
            data=payload,
            headers={**self._authorized_headers(), "Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        self._read_json(request)

    def reply_text(self, message_id: str, text: str, purpose: str) -> None:
        self.reply(message_id, "text", {"text": text}, purpose)


def to_mapping(data: Any) -> dict[str, Any]:
    """Support both lark-oapi event models and plain dicts in tests."""
    if isinstance(data, dict):
        return data
    try:
        import lark_oapi as lark

        marshalled = lark.JSON.marshal(data)
        return json.loads(marshalled)
    except Exception as exc:  # pragma: no cover - protects the event loop.
        raise ValueError(f"Cannot read Feishu event payload: {exc}") from exc


def extract_message_envelope(data: Any) -> MessageEnvelope | None:
    payload = to_mapping(data)
    event = payload.get("event") or {}
    message = event.get("message") or {}
    sender = event.get("sender") or {}
    message_id = str(message.get("message_id") or "").strip()
    if not message_id:
        return None
    mentions = message.get("mentions") or []
    return MessageEnvelope(
        message_id=message_id,
        chat_id=str(message.get("chat_id") or "").strip(),
        sender_id=_sender_identifier(sender),
        message_type=str(message.get("message_type") or "").lower(),
        is_bot=sender.get("sender_type") == "bot",
        is_group=message.get("chat_type") == "group",
        mentions=[mention for mention in mentions if isinstance(mention, dict)],
    )


def _message_parts(message: dict[str, Any]) -> dict[str, Any] | None:
    try:
        content = json.loads(message.get("content") or "{}")
    except json.JSONDecodeError:
        return None
    return content if isinstance(content, dict) else None


def _find_key(value: Any, key_name: str) -> str:
    if isinstance(value, dict):
        value_at_key = str(value.get(key_name) or "").strip()
        if value_at_key:
            return value_at_key
        for item in value.values():
            found = _find_key(item, key_name)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_key(item, key_name)
            if found:
                return found
    return ""


def extract_image_job(data: Any) -> ImageJob | None:
    payload = to_mapping(data)
    event = payload.get("event") or {}
    message = event.get("message") or {}
    envelope = extract_message_envelope(payload)
    if not envelope or envelope.is_bot or not envelope.is_group:
        return None
    if envelope.message_type not in {"image", "file", "post"}:
        return None
    content = _message_parts(message)
    if content is None:
        return None
    if envelope.message_type in {"image", "post"}:
        key = str(content.get("image_key") or "").strip()
        if not key and envelope.message_type == "post":
            key = _find_key(content, "image_key")
        return ImageJob(envelope.message_id, key, "image", f"{envelope.message_id}.png", envelope.chat_id) if key else None
    key = str(content.get("file_key") or "").strip()
    name = str(content.get("file_name") or f"{envelope.message_id}.bin")
    return ImageJob(envelope.message_id, key, "file", name, envelope.chat_id) if key else None


class CodexRunner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def command_env(self) -> dict[str, str]:
        """Keep the bot's device-login token separate from the desktop Codex app."""
        self.settings.codex_home.mkdir(parents=True, exist_ok=True)
        environment = os.environ.copy()
        environment["CODEX_HOME"] = str(self.settings.codex_home)
        return environment

    @staticmethod
    def _write_run_status(path: Path, state: str, detail: str = "") -> None:
        path.write_text(
            json.dumps({"state": state, "updated_at": time.time(), "detail": detail[:1000]}, ensure_ascii=True),
            encoding="utf-8",
        )

    @staticmethod
    def _record_performance(path: Path, measurements: dict[str, Any]) -> None:
        path.write_text(json.dumps(measurements, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _tokens_used(path: Path) -> int | None:
        try:
            match = re.search(r"tokens used\s*([0-9,]+)", path.read_text(encoding="utf-8"), flags=re.IGNORECASE)
        except OSError:
            return None
        return int(match.group(1).replace(",", "")) if match else None

    @staticmethod
    def _request_tokens(job_dir: Path, log_stem: str) -> int | None:
        paths = [job_dir / f"{log_stem}.stderr.log", *sorted(job_dir.glob(f"{log_stem}.attempt-*.stderr.log"))]
        values = [CodexRunner._tokens_used(path) for path in paths]
        observed = [value for value in values if value is not None]
        return sum(observed) if observed else None

    @staticmethod
    def _decode_codex_output(raw: bytes | str | None) -> str:
        """Decode Windows Codex CLI output without destroying cp936 diagnostics."""
        if raw is None:
            return ""
        if isinstance(raw, str):
            return raw
        for encoding in ("utf-8", "gb18030", locale.getpreferredencoding(False)):
            try:
                return raw.decode(encoding)
            except (LookupError, UnicodeDecodeError):
                continue
        return raw.decode("utf-8", errors="replace")

    @staticmethod
    def _is_retriable_request_failure(stdout: str, stderr: str) -> bool:
        diagnostic = f"{stdout}\n{stderr}".strip().lower()
        # A response-format/schema rejection cannot be resolved by asking the
        # upstream service again. Check it before generic transport keywords:
        # Codex can report both a schema error and a later reconnect attempt.
        non_retriable_markers = (
            "invalid schema for response_format",
            "invalid_json_schema",
            "response_format schema",
            "schema validation error",
            "must be fixed before retrying",
        )
        if any(marker in diagnostic for marker in non_retriable_markers):
            return False
        return (
            not diagnostic
            or len(diagnostic) < 80
            or any(token in diagnostic for token in ("rate limit", "too many", "reconnecting", "transport", "timeout", "temporar"))
        )

    @staticmethod
    def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            # codex.cmd launches Node. Killing the complete tree prevents a
            # child process from keeping the captured output pipes open.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        else:  # pragma: no cover - the deployed service is Windows-based.
            process.kill()

    @staticmethod
    def _build_spec_command(
        executable: str,
        source: Path,
        prompt: str,
        workspace: Path,
        response_path: Path,
        *,
        include_source_image: bool = True,
        response_schema: Path | None = FAST_SPEC_SCHEMA,
    ) -> list[str]:
        # --image accepts one or more paths, so -- keeps the prompt from being
        # parsed as another image attachment by the Codex CLI.
        command = [
            executable,
            "exec",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--cd",
            str(workspace),
            "--output-last-message",
            str(response_path),
        ]
        if response_schema is not None:
            command.extend(["--output-schema", str(response_schema)])
        if include_source_image:
            command.extend(["--image", str(source)])
        # The complete OCR geometry can exceed Windows .cmd's command-line
        # limit. Codex officially accepts '-' to read the initial prompt from
        # stdin, so keep the command compact and pass the text separately.
        command.extend(["--", "-"])
        return command

    @staticmethod
    def _build_fast_prompt(source: Path, ocr: Path) -> str:
        ocr_data = json.loads(ocr.read_text(encoding="utf-8"))
        compact_ocr = {
            "image_size_px": ocr_data.get("image_size_px"),
            "records": [
                {"id": item.get("id"), "text": item.get("text"), "bbox_px": item.get("bbox_px")}
                for item in ocr_data.get("records", [])
                if isinstance(item, dict)
            ],
        }
        return f'''Create one fast editable-PPT reconstruction specification for the attached source image.

Return exactly one valid JSON object, with no Markdown fence or explanation. Do not call tools, inspect directories, read skill files, write files, run OCR, or run packaging commands.

The image is authoritative. It is also at `{source}`. The slide is 13.333333 x 7.5 inches. Use inches for every placement value.

Return this top-level shape: {{"title":"...","elements":[...],"assets":[...]}}.
Use these element contracts only:
- Native shape: {{"id":"...","type":"shape","shape":"rect|roundRect|oval|chevron","x":0,"y":0,"w":1,"h":1,"fill":"#RRGGBB|none","stroke":"#RRGGBB|none","stroke_width":0.5}}. A simple native gradient may add {{"gradient":{{"angle":0,"stops":[{{"position":0,"color":"#RRGGBB"}},{{"position":1,"color":"#RRGGBB"}}]}}}}.
- Native line: {{"id":"...","type":"line","x1":0,"y1":0,"x2":1,"y2":1,"color":"#RRGGBB","width":1,"dash":true,"end_arrow":true}}.
- Editable text: {{"id":"...","type":"text","x":0,"y":0,"w":1,"h":0.3,"text":"...","font_size":12,"font_face":"Microsoft YaHei","color":"#RRGGBB","bold":false,"align":"left|center|right","valign":"top","word_wrap":false}}.
- Native infographic ring: {{"id":"...","type":"ring_chart","x":0,"y":0,"w":1,"h":1,"rotation":270,"thickness":0.22,"gap_degrees":1,"segments":[{{"label":"...","value":10,"fill":"#RRGGBB"}},{{"label":"...","value":3,"fill":"#RRGGBB"}}]}}. Use it only for a real multi-segment donut/ring, never for an icon circle or a one-segment outline.
- Asset: {{"id":"...","crop":[left,top,right,bottom],"x":0,"y":0,"w":1,"h":1,"reason":"...","asset_mode":"source_crop|generated_icon","semantic":"...","accent":"#RRGGBB","foreground":"#RRGGBB","container":"circle|hexagon|none","layer":"base|foreground","clip_path_px":null|[[x,y],...],"mask_feather_px":null|0.35}}. All fields are required. For ordinary assets use `layer:"base"`, `clip_path_px:null`, and `mask_feather_px:null`. For an irregular foreground use `layer:"foreground"` and a 3+ point source-pixel `clip_path_px` defining its visible alpha silhouette. Crop bounds are source pixels and are only a source reference for `generated_icon`. Keep every readable label, number and sentence out of asset crops when it can be editable text.

Faithfully rebuild simple panels, dividers, bars, arrows, circles, gradients and true multi-segment rings natively. Use `generated_icon` for every pictogram, badge, emblem, logo-like mark, decorative one-segment ring, or non-geometric visual that is not faithfully editable with the listed native elements. It creates fresh transparent artwork in the PPT; select a concise semantic such as `clipboard`, `lightbulb`, `home_heart`, `tree`, `shield`, `columns`, `cloud_network`, `target`, `trend`, `wrench`, `city`, `metro`, `people`, `antenna`, `network`, or `ring`. Use `source_crop` only for photographs, complex illustrative hero art, or detailed source-specific decoration that cannot be reconstructed as a transparent icon. When adjacent photo panels belong to one continuous visual strip, describe each local crop normally; the compiler will preserve their source-faithful seams as a composite. When an illustration, wave, vehicle, or decorative foreground overlaps another region with a diagonal, curved, or irregular edge, return it as `layer:"foreground"` with a 8-24 point `clip_path_px` tracing its visible silhouette. Never represent such an overlay as an unmasked rectangle. Never use a full-slide source image, duplicate readable text in a crop and a text box, or substitute a detailed icon with a Unicode glyph or emoji. Use OCR text and its geometry below for editable meaningful text; correct obvious OCR mistakes from the image.

For an intentional isolated Chinese/number title glyph, add `"allow_single_character_line":true` to that text element. Do not use it to suppress an accidental wrapped character.

OCR_GEOMETRY_JSON:
{json.dumps(compact_ocr, ensure_ascii=False, separators=(",", ":"))}'''

    @staticmethod
    def _run_precomputed_ocr(source: Path, job_dir: Path) -> Path:
        ocr = job_dir / "ocr_results.json"
        result = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "run_rapidocr.py"), str(source), "--out", str(ocr)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        if result.returncode != 0 or not ocr.is_file() or ocr.stat().st_size == 0:
            detail = (result.stderr or result.stdout or "OCR produced no result").strip()
            raise RuntimeError(f"Fast OCR preparation failed: {detail[:1000]}")
        return ocr.resolve()

    @staticmethod
    def _write_fast_spec(response_path: Path, source: Path, ocr: Path, spec_path: Path) -> None:
        try:
            response = CodexRunner._read_model_json(response_path)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Codex returned an invalid fast reconstruction specification: {exc}") from exc
        title = str(response.get("title") or "Editable reconstruction").strip()
        elements = response.get("elements")
        assets = response.get("assets")
        if not isinstance(elements, list) or not isinstance(assets, list):
            raise RuntimeError("Codex fast specification is missing elements or assets.")
        try:
            image_size = json.loads(ocr.read_text(encoding="utf-8")).get("image_size_px") or []
            image_width, image_height = (int(image_size[0]), int(image_size[1]))
        except (OSError, ValueError, TypeError, IndexError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Fast reconstruction cannot validate source crop bounds: {exc}") from exc
        CodexRunner._normalize_asset_metadata(assets)
        CodexRunner._normalize_asset_crops(assets, image_width, image_height)
        CodexRunner._normalize_asset_clip_paths(assets, image_width, image_height)
        CodexRunner._normalize_slide_coordinates(elements, assets)
        CodexRunner._backfill_three_sided_crop_seams(elements, assets, image_width, image_height)
        CodexRunner._normalize_single_segment_rings(elements, assets, image_width, image_height)
        CodexRunner._replace_visual_glyphs(elements, assets, image_width, image_height)
        CodexRunner._promote_source_icon_assets(elements, assets)
        CodexRunner._merge_adjacent_text_lines(elements)
        CodexRunner._fit_text_to_declared_lines(elements)
        asset_ids = {str(asset.get("id")) for asset in assets if isinstance(asset, dict)}
        elements = [
            element
            for element in elements
            if not (isinstance(element, dict) and str(element.get("type", "")).lower() == "shape" and str(element.get("id")) in asset_ids)
        ]
        spec = {
            "title": title,
            "source_image": str(source),
            "source_ocr": str(ocr),
            "slide": {"width": 13.333333, "height": 7.5, "title": title},
            "defaults": {"font_face": "Microsoft YaHei", "color": "#111111", "margin": 0.03, "word_wrap": False},
            "elements": elements,
            "assets": assets,
        }
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _normalize_slide_coordinates(elements: list[Any], assets: list[Any]) -> None:
        """Convert an occasional 0..1 planner canvas into the fixed 13.333 x 7.5 slide canvas."""
        horizontal: list[float] = []
        vertical: list[float] = []
        rect_targets: list[dict[str, Any]] = []
        line_targets: list[dict[str, Any]] = []

        for collection in (elements, assets):
            for item in collection:
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("type") or "").lower()
                if item_type == "line":
                    keys = (("x1", horizontal), ("x2", horizontal), ("y1", vertical), ("y2", vertical))
                    line_targets.append(item)
                else:
                    keys = (("x", horizontal), ("w", horizontal), ("y", vertical), ("h", vertical))
                    rect_targets.append(item)
                for key, target in keys:
                    try:
                        target.append(float(item[key]))
                    except (KeyError, TypeError, ValueError):
                        continue

        if not horizontal or not vertical:
            return
        # A near-full-slide rectangle is an unambiguous unit marker.  Requiring every
        # placement value to be normalized keeps ordinary compact icons in inches intact.
        normalized_canvas = any(
            0.88 <= float(item.get("w", 0)) <= 1.05 and 0.88 <= float(item.get("h", 0)) <= 1.05
            for item in rect_targets
        )
        if not normalized_canvas or max(horizontal) > 1.05 or max(vertical) > 1.05:
            return

        for item in rect_targets:
            for key in ("x", "w"):
                if key in item:
                    try:
                        item[key] = round(float(item[key]) * 13.333333, 6)
                    except (TypeError, ValueError):
                        pass
            for key in ("y", "h"):
                if key in item:
                    try:
                        item[key] = round(float(item[key]) * 7.5, 6)
                    except (TypeError, ValueError):
                        pass
        for item in line_targets:
            for key in ("x1", "x2"):
                if key in item:
                    try:
                        item[key] = round(float(item[key]) * 13.333333, 6)
                    except (TypeError, ValueError):
                        pass
            for key in ("y1", "y2"):
                if key in item:
                    try:
                        item[key] = round(float(item[key]) * 7.5, 6)
                    except (TypeError, ValueError):
                        pass

    @staticmethod
    def _normalize_asset_metadata(assets: list[Any]) -> None:
        """Keep old model responses compatible while enforcing visual routing."""
        for asset in assets:
            if not isinstance(asset, dict):
                raise RuntimeError("Each fast reconstruction asset must be an object.")
            mode = str(asset.get("asset_mode") or "source_crop").strip().lower()
            if mode not in {"source_crop", "generated_icon"}:
                mode = "source_crop"
            asset["asset_mode"] = mode
            asset["semantic"] = str(asset.get("semantic") or "")
            asset["accent"] = str(asset.get("accent") or "#1F66CA")
            asset["foreground"] = str(asset.get("foreground") or "#FFFFFF")
            container = str(asset.get("container") or "none").strip().lower()
            asset["container"] = container if container in {"circle", "hexagon", "none"} else "none"
            layer = str(asset.get("layer") or "base").strip().lower()
            asset["layer"] = "foreground" if layer == "foreground" else "base"

    @staticmethod
    def _normalize_asset_crops(assets: list[Any], image_width: int, image_height: int) -> None:
        """Accept a consistently mislabelled [x, y, width, height] crop only after validating it."""
        if image_width <= 0 or image_height <= 0:
            raise RuntimeError("Source image has invalid dimensions for crop validation.")
        parsed: list[tuple[dict[str, Any], list[float]]] = []
        uses_xywh = False
        for asset in assets:
            if not isinstance(asset, dict):
                raise RuntimeError("Each fast reconstruction asset must be an object.")
            raw_crop = asset.get("crop")
            if not isinstance(raw_crop, list) or len(raw_crop) != 4:
                raise RuntimeError("Each fast reconstruction asset needs a four-value crop.")
            try:
                crop = [float(value) for value in raw_crop]
            except (TypeError, ValueError) as exc:
                raise RuntimeError("Asset crop values must be numeric.") from exc
            if crop[2] <= crop[0] or crop[3] <= crop[1]:
                uses_xywh = True
            parsed.append((asset, crop))
        for asset, crop in parsed:
            left, top, right, bottom = crop
            if uses_xywh:
                right = left + right
                bottom = top + bottom
            left = max(0, min(left, image_width))
            top = max(0, min(top, image_height))
            right = max(0, min(right, image_width))
            bottom = max(0, min(bottom, image_height))
            if right <= left or bottom <= top:
                asset_id = str(asset.get("id") or "<unnamed>")
                raise RuntimeError(f"Asset crop remains empty after validation: {asset_id}.")
            asset["crop"] = [int(round(left)), int(round(top)), int(round(right)), int(round(bottom))]

    @staticmethod
    def _normalize_asset_clip_paths(assets: list[Any], image_width: int, image_height: int) -> None:
        """Validate optional foreground polygons without letting them affect crop bounds."""
        for asset in assets:
            if not isinstance(asset, dict) or str(asset.get("asset_mode") or "source_crop").lower() != "source_crop":
                continue
            raw = asset.get("clip_path_px")
            if raw is None:
                continue
            if not isinstance(raw, list) or len(raw) < 3:
                asset.pop("clip_path_px", None)
                continue
            points: list[list[int]] = []
            for point in raw:
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    continue
                try:
                    x = max(0, min(image_width, int(round(float(point[0])))))
                    y = max(0, min(image_height, int(round(float(point[1])))))
                except (TypeError, ValueError):
                    continue
                if not points or [x, y] != points[-1]:
                    points.append([x, y])
            if len(points) < 3:
                asset.pop("clip_path_px", None)
                continue
            asset["clip_path_px"] = points
            asset["layer"] = "foreground"

    @staticmethod
    def _backfill_three_sided_crop_seams(
        elements: list[Any], assets: list[Any], image_width: int, image_height: int
    ) -> None:
        """Extend a continuous source band or add a tile when three adjacent crops leave a seam."""
        if image_width <= 0 or image_height <= 0:
            return
        source_records: list[tuple[dict[str, Any], tuple[int, int, int, int]]] = []
        for asset in assets:
            if (
                not isinstance(asset, dict)
                or str(asset.get("asset_mode") or "source_crop").lower() != "source_crop"
                or not isinstance(asset.get("crop"), list)
                or len(asset["crop"]) != 4
            ):
                continue
            try:
                left, top, right, bottom = (int(value) for value in asset["crop"])
            except (TypeError, ValueError):
                continue
            if right > left and bottom > top:
                source_records.append((asset, (left, top, right, bottom)))
        if len(source_records) < 3:
            return
        source_rects = [record[1] for record in source_records]

        x_edges = sorted({0, image_width, *(edge for rect in source_rects for edge in (rect[0], rect[2]))})
        y_edges = sorted({0, image_height, *(edge for rect in source_rects for edge in (rect[1], rect[3]))})
        min_width = max(64, int(image_width * 0.04))
        min_height = max(48, int(image_height * 0.05))

        def overlap(start_a: int, end_a: int, start_b: int, end_b: int) -> int:
            return max(0, min(end_a, end_b) - max(start_a, start_b))

        def source_cell_is_covered(left: int, top: int, right: int, bottom: int) -> bool:
            return any(rect[0] <= left and rect[1] <= top and rect[2] >= right and rect[3] >= bottom for rect in source_rects)

        def destination_is_clear(x: float, y: float, w: float, h: float) -> bool:
            for element in elements:
                if not isinstance(element, dict):
                    continue
                item_type = str(element.get("type") or "").lower()
                if item_type not in {"shape", "text", "line", "ring_chart"}:
                    continue
                if item_type == "line":
                    try:
                        ex1, ey1 = float(element["x1"]), float(element["y1"])
                        ex2, ey2 = float(element["x2"]), float(element["y2"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    ex, ey, ew, eh = min(ex1, ex2), min(ey1, ey2), abs(ex2 - ex1), abs(ey2 - ey1)
                else:
                    try:
                        ex, ey, ew, eh = (float(element["x"]), float(element["y"]), float(element["w"]), float(element["h"]))
                    except (KeyError, TypeError, ValueError):
                        continue
                is_background = item_type == "shape" and ex <= 0.01 and ey <= 0.01 and ew >= 13.3 and eh >= 7.45
                if is_background:
                    continue
                if overlap(int(ex * 1000), int((ex + ew) * 1000), int(x * 1000), int((x + w) * 1000)) and overlap(int(ey * 1000), int((ey + eh) * 1000), int(y * 1000), int((y + h) * 1000)):
                    return False
            return True

        additions: list[dict[str, Any]] = []
        for left, right in zip(x_edges, x_edges[1:]):
            for top, bottom in zip(y_edges, y_edges[1:]):
                if right - left < min_width or bottom - top < min_height or source_cell_is_covered(left, top, right, bottom):
                    continue
                horizontal_coverage = right - left
                vertical_coverage = bottom - top
                adjacent_sides = 0
                if any(rect[3] == top and overlap(rect[0], rect[2], left, right) >= horizontal_coverage * 0.8 for rect in source_rects):
                    adjacent_sides += 1
                if any(rect[1] == bottom and overlap(rect[0], rect[2], left, right) >= horizontal_coverage * 0.8 for rect in source_rects):
                    adjacent_sides += 1
                if any(rect[2] == left and overlap(rect[1], rect[3], top, bottom) >= vertical_coverage * 0.8 for rect in source_rects):
                    adjacent_sides += 1
                if any(rect[0] == right and overlap(rect[1], rect[3], top, bottom) >= vertical_coverage * 0.8 for rect in source_rects):
                    adjacent_sides += 1
                if adjacent_sides < 3:
                    continue
                x = left / image_width * 13.333333
                y = top / image_height * 7.5
                w = (right - left) / image_width * 13.333333
                h = (bottom - top) / image_height * 7.5
                if not destination_is_clear(x, y, w, h):
                    continue
                # If a crop already starts at this seam's top edge and fills its
                # full height on the left, extend that band. This preserves an
                # original diagonal/curve at the boundary instead of creating a
                # visibly rectangular seam tile.
                band_index = next(
                    (
                        index
                        for index, rect in enumerate(source_rects)
                        if rect[2] == left and rect[1] == top and rect[3] >= bottom
                    ),
                    None,
                )
                if band_index is not None:
                    asset, rect = source_records[band_index]
                    extended = (rect[0], rect[1], right, rect[3])
                    asset["crop"] = list(extended)
                    asset["x"] = round(extended[0] / image_width * 13.333333, 6)
                    asset["y"] = round(extended[1] / image_height * 7.5, 6)
                    asset["w"] = round((extended[2] - extended[0]) / image_width * 13.333333, 6)
                    asset["h"] = round((extended[3] - extended[1]) / image_height * 7.5, 6)
                    source_records[band_index] = (asset, extended)
                    source_rects[band_index] = extended
                    continue
                additions.append(
                    {
                        "id": f"crop-seam-{left}-{top}",
                        "crop": [left, top, right, bottom],
                        "x": round(x, 6),
                        "y": round(y, 6),
                        "w": round(w, 6),
                        "h": round(h, 6),
                        "reason": "A source-specific visual tile fills the three-sided seam between adjacent source crops.",
                        "asset_mode": "source_crop",
                        "semantic": "continuous source decoration",
                        "accent": "#1F66CA",
                        "foreground": "#FFFFFF",
                        "container": "none",
                    }
                )
        assets.extend(additions)

    @staticmethod
    def _normalized_fill(element: dict[str, Any]) -> str:
        fill = element.get("fill")
        if isinstance(fill, dict):
            stops = fill.get("stops") or []
            fill = stops[-1].get("color") if stops and isinstance(stops[-1], dict) else None
        return str(fill or "#1F66CA")

    @staticmethod
    def _asset_crop_from_box(x: float, y: float, w: float, h: float, image_width: int, image_height: int) -> list[int]:
        slide_width, slide_height = 13.333333, 7.5
        return [
            max(0, min(image_width, int(round(x / slide_width * image_width)))),
            max(0, min(image_height, int(round(y / slide_height * image_height)))),
            max(0, min(image_width, int(round((x + w) / slide_width * image_width)))),
            max(0, min(image_height, int(round((y + h) / slide_height * image_height)))),
        ]

    @staticmethod
    def _normalize_single_segment_rings(elements: list[Any], assets: list[Any], image_width: int, image_height: int) -> None:
        retained: list[Any] = []
        for element in elements:
            if not isinstance(element, dict) or str(element.get("type", "")).lower() != "ring_chart":
                retained.append(element)
                continue
            segments = element.get("segments")
            if not isinstance(segments, list) or len(segments) != 1 or not isinstance(segments[0], dict):
                retained.append(element)
                continue
            fill = segments[0].get("fill")
            if isinstance(fill, dict):
                stops = fill.get("stops") or []
                fill = stops[0].get("color") if stops and isinstance(stops[0], dict) else "#1D5CC8"
            try:
                x, y = float(element["x"]), float(element["y"])
                w, h = float(element["w"]), float(element["h"])
            except (KeyError, TypeError, ValueError):
                retained.append(element)
                continue
            assets.append(
                {
                    "id": f"{element.get('id') or 'ring'}-generated",
                    "crop": CodexRunner._asset_crop_from_box(x, y, w, h, image_width, image_height),
                    "x": x,
                    "y": y,
                    "w": w,
                    "h": h,
                    "reason": "A non-chart ring is rendered as a transparent visual asset instead of a malformed native chart.",
                    "asset_mode": "generated_icon",
                    "semantic": "ring",
                    "accent": str(fill or "#1D5CC8"),
                    "foreground": "#FFFFFF",
                    "container": "none",
                }
            )
        elements[:] = retained

    @staticmethod
    def _is_visual_placeholder(element: dict[str, Any]) -> bool:
        if str(element.get("type", "")).lower() != "text":
            return False
        text = str(element.get("text") or "").strip()
        if not text or len(text) > 4:
            return False
        identifier = str(element.get("id") or "").lower()
        is_symbol = any(ord(character) > 127 and unicodedata.category(character).startswith("S") for character in text)
        return is_symbol or any(token in identifier for token in ("icon", "glyph", "symbol", "emblem", "badge"))

    @staticmethod
    def _find_visual_container(text_element: dict[str, Any], elements: list[Any]) -> dict[str, Any] | None:
        try:
            x, y = float(text_element["x"]), float(text_element["y"])
            w, h = float(text_element["w"]), float(text_element["h"])
        except (KeyError, TypeError, ValueError):
            return None
        text_id = str(text_element.get("id") or "").lower()
        root = re.sub(r"(?:[_-](?:text|glyph|symbol))+$", "", text_id)
        center_x, center_y = x + w / 2, y + h / 2
        candidates: list[tuple[int, float, dict[str, Any]]] = []
        for element in elements:
            if not isinstance(element, dict) or str(element.get("type", "")).lower() != "shape":
                continue
            try:
                sx, sy = float(element["x"]), float(element["y"])
                sw, sh = float(element["w"]), float(element["h"])
            except (KeyError, TypeError, ValueError):
                continue
            if sw <= 0 or sh <= 0 or sw > 2.0 or sh > 2.0:
                continue
            shape_id = str(element.get("id") or "").lower()
            contains = sx - 0.08 <= center_x <= sx + sw + 0.08 and sy - 0.08 <= center_y <= sy + sh + 0.08
            exact = shape_id == root or text_id.startswith(f"{shape_id}_") or text_id.startswith(f"{shape_id}-")
            icon_named = any(token in shape_id for token in ("icon", "glyph", "symbol", "emblem", "badge"))
            if exact:
                score = 0
            elif contains and icon_named:
                score = 1
            elif contains:
                score = 2
            else:
                continue
            candidates.append((score, sw * sh, element))
        return min(candidates, key=lambda item: (item[0], item[1]))[2] if candidates else None

    @staticmethod
    def _semantic_for_icon(element: dict[str, Any], elements: list[Any]) -> str:
        glyph = str(element.get("text") or "")
        glyph_map = {
            "⚙": "lightbulb", "▤": "clipboard", "▥": "city", "♧": "tree", "☁": "cloud_network",
            "♙": "people", "➤": "metro", "↗": "trend", "◎": "target", "鼎": "columns",
        }
        for character, semantic in glyph_map.items():
            if character in glyph:
                return semantic
        try:
            center_x = float(element.get("x", 0)) + float(element.get("w", 0)) / 2
            center_y = float(element.get("y", 0)) + float(element.get("h", 0)) / 2
        except (TypeError, ValueError):
            center_x, center_y = 0.0, 0.0
        nearby: list[tuple[float, str]] = []
        for candidate in elements:
            if not isinstance(candidate, dict) or str(candidate.get("type", "")).lower() != "text" or candidate is element:
                continue
            text = str(candidate.get("text") or "").strip()
            if not text or CodexRunner._is_visual_placeholder(candidate):
                continue
            try:
                distance = abs((float(candidate.get("x", 0)) + float(candidate.get("w", 0)) / 2) - center_x) * 0.35 + abs((float(candidate.get("y", 0)) + float(candidate.get("h", 0)) / 2) - center_y)
            except (TypeError, ValueError):
                continue
            nearby.append((distance, text))
        keyword_map = (
            ("总体要求", "clipboard"), ("创新", "lightbulb"), ("宜居", "home_heart"), ("美丽", "tree"),
            ("韧性", "shield"), ("文明", "columns"), ("智慧", "cloud_network"), ("目标", "target"),
            ("主线", "trend"), ("抓手", "wrench"), ("空间", "city"), ("城市文明", "metro"),
            ("民生", "people"), ("高质量", "trend"), ("通信", "antenna"), ("5G", "antenna"),
            ("网络", "network"),
        )
        for _distance, context in sorted(nearby):
            for keyword, semantic in keyword_map:
                if keyword in context:
                    return semantic
        return "network"

    @staticmethod
    def _visual_asset_record(
        asset_id: str,
        x: float,
        y: float,
        w: float,
        h: float,
        image_width: int,
        image_height: int,
        semantic: str,
        accent: str,
        container: str,
        reason: str,
    ) -> dict[str, Any]:
        return {
            "id": asset_id,
            "crop": CodexRunner._asset_crop_from_box(x, y, w, h, image_width, image_height),
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "reason": reason,
            "asset_mode": "generated_icon",
            "semantic": semantic,
            "accent": accent,
            "foreground": "#FFFFFF",
            "container": container,
        }

    @staticmethod
    def _replace_visual_glyphs(elements: list[Any], assets: list[Any], image_width: int, image_height: int) -> None:
        """Replace text-glyph icon stand-ins and their bases with fresh transparent assets."""
        converted: list[dict[str, Any]] = []
        retained: list[Any] = []
        remove_shape_ids: set[str] = set()
        for element in elements:
            if not isinstance(element, dict) or not CodexRunner._is_visual_placeholder(element):
                retained.append(element)
                continue
            try:
                x, y = float(element["x"]), float(element["y"])
                w, h = float(element["w"]), float(element["h"])
            except (KeyError, TypeError, ValueError):
                retained.append(element)
                continue
            container = CodexRunner._find_visual_container(element, elements)
            if container is not None:
                x, y, w, h = (float(container["x"]), float(container["y"]), float(container["w"]), float(container["h"]))
                container_shape = str(container.get("shape") or "").lower()
                container_type = "circle" if container_shape in {"oval", "ellipse", "circle"} else "hexagon"
                accent = CodexRunner._normalized_fill(container)
                remove_shape_ids.add(str(container.get("id") or ""))
                asset_id = f"{container.get('id') or element.get('id') or 'icon'}-generated"
            else:
                padding = 0.07
                x, y, w, h = max(0.0, x - padding), max(0.0, y - padding), min(13.333333 - max(0.0, x - padding), w + padding * 2), min(7.5 - max(0.0, y - padding), h + padding * 2)
                container_type = "none"
                accent = str(element.get("color") or "#1F66CA")
                asset_id = f"{element.get('id') or 'icon'}-generated"
            converted.append(
                CodexRunner._visual_asset_record(
                    asset_id,
                    x,
                    y,
                    w,
                    h,
                    image_width,
                    image_height,
                    CodexRunner._semantic_for_icon(element, elements),
                    accent,
                    container_type,
                    "A non-geometric icon is rebuilt as a new transparent visual asset instead of a glyph or source screenshot.",
                )
            )
        elements[:] = [
            item
            for item in retained
            if not (isinstance(item, dict) and str(item.get("type", "")).lower() == "shape" and str(item.get("id") or "") in remove_shape_ids)
        ]
        assets.extend(converted)

    @staticmethod
    def _promote_source_icon_assets(elements: list[Any], assets: list[Any]) -> None:
        """Apply the same generated-asset route when the planner submitted an icon crop directly."""
        for asset in assets:
            if not isinstance(asset, dict) or str(asset.get("asset_mode") or "source_crop").lower() != "source_crop":
                continue
            identifier = str(asset.get("id") or "").lower()
            try:
                small = float(asset.get("w", 0)) <= 1.6 and float(asset.get("h", 0)) <= 1.6
            except (TypeError, ValueError):
                small = False
            if not small or not any(token in identifier for token in ("icon", "glyph", "symbol", "emblem", "badge")):
                continue
            proxy = {"type": "text", "id": identifier, "x": asset.get("x"), "y": asset.get("y"), "w": asset.get("w"), "h": asset.get("h"), "text": ""}
            asset["asset_mode"] = "generated_icon"
            asset["semantic"] = str(asset.get("semantic") or CodexRunner._semantic_for_icon(proxy, elements))
            container = str(asset.get("container") or "").lower()
            asset["container"] = container if container in {"circle", "hexagon", "none"} else "none"
            asset["accent"] = str(asset.get("accent") or "#1F66CA")
            asset["foreground"] = str(asset.get("foreground") or "#FFFFFF")
            asset["reason"] = "A compact icon crop is rebuilt as a new transparent visual asset rather than inserted as a source screenshot."

    @staticmethod
    def _merge_adjacent_text_lines(elements: list[Any]) -> None:
        """Merge model-split body lines locally before the text-fit gate requests a repair."""
        candidates: list[tuple[int, dict[str, Any]]] = []
        for index, element in enumerate(elements):
            if not isinstance(element, dict) or str(element.get("type", "")).lower() != "text" or CodexRunner._is_visual_placeholder(element):
                continue
            text = str(element.get("text") or "").strip()
            if "\n" in text or len(text) < 6:
                continue
            try:
                if float(element.get("w", 0)) < 1.6:
                    continue
                float(element["x"]), float(element["y"]), float(element["w"]), float(element["h"]), float(element.get("font_size", 14))
            except (KeyError, TypeError, ValueError):
                continue
            candidates.append((index, element))

        consumed: set[int] = set()
        for index, first in sorted(candidates, key=lambda item: (float(item[1]["x"]), float(item[1]["y"]), item[0])):
            if index in consumed:
                continue
            group = [(index, first)]
            while True:
                previous = group[-1][1]
                try:
                    px, py, pw, ph, psize = (float(previous["x"]), float(previous["y"]), float(previous["w"]), float(previous["h"]), float(previous.get("font_size", 14)))
                except (KeyError, TypeError, ValueError):
                    break
                compatible: list[tuple[float, int, dict[str, Any]]] = []
                for candidate_index, candidate in candidates:
                    if candidate_index in consumed or candidate_index == index or any(candidate_index == existing[0] for existing in group):
                        continue
                    try:
                        cx, cy, cw, ch, csize = (float(candidate["x"]), float(candidate["y"]), float(candidate["w"]), float(candidate["h"]), float(candidate.get("font_size", 14)))
                    except (KeyError, TypeError, ValueError):
                        continue
                    same_style = (
                        abs(csize - psize) <= 0.15
                        and str(candidate.get("color") or "#111111").lower() == str(previous.get("color") or "#111111").lower()
                        and bool(candidate.get("bold", False)) == bool(previous.get("bold", False))
                        and str(candidate.get("align") or "left").lower() == str(previous.get("align") or "left").lower()
                    )
                    same_column = abs(cx - px) <= 0.12 and abs(cw - pw) <= max(0.35, min(cw, pw) * 0.35)
                    gap = cy - (py + ph)
                    if same_style and same_column and -0.03 <= gap <= max(0.08, psize * 1.15 / 72.0):
                        compatible.append((cy, candidate_index, candidate))
                if not compatible:
                    break
                _y, candidate_index, candidate = min(compatible, key=lambda item: item[0])
                group.append((candidate_index, candidate))
            if len(group) < 2:
                continue
            base_index, base = group[0]
            base["text"] = "\n".join(str(item.get("text") or "").strip() for _item_index, item in group)
            base["h"] = max(float(item["y"]) + float(item["h"]) for _item_index, item in group) - float(base["y"])
            base["word_wrap"] = True
            base["semantic_block"] = True
            base["trace_level"] = "paragraph"
            consumed.update(item_index for item_index, _item in group[1:])
        if consumed:
            elements[:] = [element for index, element in enumerate(elements) if index not in consumed]

    @staticmethod
    def _fit_text_to_declared_lines(elements: list[Any]) -> None:
        """Use conservative CJK width math so explicit source line breaks stay explicit in PowerPoint."""
        for element in elements:
            if not isinstance(element, dict) or str(element.get("type", "")).lower() != "text":
                continue
            text = str(element.get("text") or "")
            if not text:
                continue
            try:
                width = float(element.get("w", 0))
                current_size = float(element.get("font_size", 14))
                margin = float(element.get("margin", 0.03))
            except (TypeError, ValueError):
                continue
            line_units = [sum(1.0 if ord(character) > 127 else 0.55 for character in line) for line in text.splitlines()]
            widest = max(line_units, default=0.0)
            available_width = max(width - margin * 2, 0.01)
            if widest <= 0:
                continue
            max_safe_size = available_width * 72.0 / widest * 0.94
            if max_safe_size < current_size:
                element["font_size"] = round(max(6.0, max_safe_size), 2)

    @staticmethod
    def _read_model_json(response_path: Path) -> dict[str, Any]:
        raw_response = response_path.read_text(encoding="utf-8").strip()
        if raw_response.startswith("```"):
            raw_response = re.sub(r"^```(?:json)?\\s*|\\s*```$", "", raw_response, flags=re.IGNORECASE)
        response = json.loads(raw_response)
        if not isinstance(response, dict):
            raise json.JSONDecodeError("Model output must be a JSON object", raw_response, 0)
        return response

    @staticmethod
    def _build_repair_prompt(warnings: list[dict[str, Any]]) -> str:
        return f'''A deterministic PPT text-fit verifier rejected the already-created specification. Return exactly one JSON object with no Markdown: {{"patches":[{{"id":"existing-element-id","set":{{...}}}}]}}.

Do not call tools, inspect directories, read files, create files, use images, add elements, delete elements, reorder anything, or change assets. Only patch the named existing editable text elements. Allowed keys inside `set` are `text`, `x`, `y`, `w`, `h`, `font_size`, `font_face`, `color`, `bold`, `italic`, `align`, `valign`, `word_wrap`, `no_wrap`, `margin`, `semantic_block`, `trace_level`, and `allow_single_character_line`.

For a verifier warning `single_character_line`, set `allow_single_character_line` to true only when the element is visibly an intentional standalone title glyph, badge number, or label. Otherwise repair the actual text/layout issue. Make the smallest possible correction.

VERIFIER_WARNINGS_JSON:
{json.dumps(warnings, ensure_ascii=False, separators=(",", ":"))}'''

    @staticmethod
    def _apply_fast_spec_patches(response_path: Path, spec_path: Path) -> None:
        try:
            response = CodexRunner._read_model_json(response_path)
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Codex returned an invalid fast repair patch: {exc}") from exc
        patches = response.get("patches")
        if not isinstance(patches, list) or not patches:
            raise RuntimeError("Codex fast repair is missing patches.")
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        elements = spec.get("elements")
        if not isinstance(elements, list):
            raise RuntimeError("Fast reconstruction spec has no editable elements to repair.")
        by_id = {str(item.get("id")): item for item in elements if isinstance(item, dict) and item.get("id")}
        allowed = {
            "text", "x", "y", "w", "h", "font_size", "font_face", "color", "bold", "italic", "align", "valign",
            "word_wrap", "no_wrap", "margin", "semantic_block", "trace_level", "allow_single_character_line",
        }
        for patch in patches:
            if not isinstance(patch, dict):
                raise RuntimeError("Each fast repair patch must be an object.")
            element_id = str(patch.get("id") or "").strip()
            updates = patch.get("set")
            target = by_id.get(element_id)
            if target is None or str(target.get("type", "")).lower() != "text":
                raise RuntimeError(f"Fast repair may only target an existing text element: {element_id or '<missing>'}.")
            if not isinstance(updates, dict) or not updates or set(updates).difference(allowed):
                raise RuntimeError(f"Fast repair contains unsupported fields for {element_id}.")
            target.update(updates)
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _run_fast_reconstruction(spec: Path, output: Path, run_dir: Path, job_dir: Path) -> None:
        result = subprocess.run(
            [sys.executable, str(SKILL_DIR / "scripts" / "run_fast_reconstruction.py"), str(spec), "--out", str(output), "--run-dir", str(run_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        (job_dir / "fast_reconstruction.stdout.log").write_text(result.stdout or "", encoding="utf-8")
        (job_dir / "fast_reconstruction.stderr.log").write_text(result.stderr or "", encoding="utf-8")
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "deterministic fast reconstruction failed").strip()
            raise RuntimeError(f"Fast reconstruction failed: {detail[:1000]}")

    def _request_fast_spec(
        self,
        executable: str,
        source: Path,
        prompt: str,
        job_dir: Path,
        response_path: Path,
        status_path: Path,
        *,
        state: str,
        log_stem: str,
        include_source_image: bool,
        response_schema: Path | None,
    ) -> tuple[str, str]:
        def write_logs(stem: str, stdout: str, stderr: str) -> None:
            (job_dir / f"{stem}.stdout.log").write_text(stdout or "", encoding="utf-8")
            (job_dir / f"{stem}.stderr.log").write_text(stderr or "", encoding="utf-8")

        for attempt in range(1, self.settings.codex_attempts + 1):
            response_path.unlink(missing_ok=True)
            self._write_run_status(status_path, state, f"attempt={attempt}/{self.settings.codex_attempts}")
            process = subprocess.Popen(
                self._build_spec_command(
                    executable,
                    source,
                    prompt,
                    job_dir,
                    response_path,
                    include_source_image=include_source_image,
                    response_schema=response_schema,
                ),
                cwd=job_dir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self.command_env(),
            )
            self._write_run_status(
                status_path,
                state,
                f"pid={process.pid}; attempt={attempt}/{self.settings.codex_attempts}; timeout={self.settings.timeout_seconds}s",
            )
            try:
                stdout_raw, stderr_raw = process.communicate(input=prompt.encode("utf-8"), timeout=self.settings.timeout_seconds)
            except subprocess.TimeoutExpired:
                self._write_run_status(status_path, "timed-out", f"timeout={self.settings.timeout_seconds}s")
                self._terminate_process_tree(process)
                try:
                    stdout_raw, stderr_raw = process.communicate(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    try:
                        stdout_raw, stderr_raw = process.communicate(timeout=10)
                    except subprocess.TimeoutExpired:
                        stdout_raw, stderr_raw = b"", b""
                stdout = self._decode_codex_output(stdout_raw)
                stderr = self._decode_codex_output(stderr_raw)
                write_logs(log_stem, stdout, stderr)
                raise TimeoutError(f"Codex conversion exceeded {self.settings.timeout_seconds} seconds and was stopped.")
            stdout = self._decode_codex_output(stdout_raw)
            stderr = self._decode_codex_output(stderr_raw)
            if process.returncode == 0:
                write_logs(log_stem, stdout, stderr)
                return stdout, stderr

            write_logs(f"{log_stem}.attempt-{attempt:02d}", stdout, stderr)
            combined = f"{stdout}\n{stderr}".strip().lower()
            retriable = self._is_retriable_request_failure(stdout, stderr)
            if retriable and attempt < self.settings.codex_attempts:
                delay = 12 * attempt
                self._write_run_status(status_path, "retrying", f"attempt={attempt}/{self.settings.codex_attempts}; retry_in={delay}s")
                time.sleep(delay)
                continue
            write_logs(log_stem, stdout, stderr)
            self._write_run_status(status_path, "failed", f"exit_code={process.returncode}; attempts={attempt}")
            detail = combined[:500] or "no diagnostic output"
            if retriable:
                raise CodexTransientError(f"Codex conversion failed with exit code {process.returncode}: {detail}")
            raise RuntimeError(f"Codex conversion failed with exit code {process.returncode}: {detail}")
        raise RuntimeError("Codex conversion exhausted all attempts.")

    @staticmethod
    def _recover_reported_pptx(report: str, output_dir: Path, allowed_root: Path, started_at: float) -> Path | None:
        """Recover only a fresh, repo-local PPTX that Codex explicitly reported."""
        allowed_root = allowed_root.resolve()
        destination_root = output_dir.resolve()
        for match in re.finditer(r'(?i)([A-Za-z]:[\\/][^\r\n<>"]+?\.pptx)', report):
            candidate = Path(match.group(1)).resolve()
            try:
                candidate.relative_to(allowed_root)
            except ValueError:
                continue
            if not candidate.is_file() or candidate.stat().st_size == 0 or candidate.stat().st_mtime < started_at - 1:
                continue
            destination = destination_root / candidate.name
            if candidate != destination:
                shutil.copy2(candidate, destination)
            return destination
        return None

    def check(self) -> str:
        executable = shutil.which(self.settings.codex_executable) or self.settings.codex_executable
        result = subprocess.run(
            [executable, "exec", "--help"], capture_output=True, text=True, timeout=30, check=False, env=self.command_env()
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "unknown error").strip()
            raise RuntimeError(f"Codex CLI is unavailable: {detail}")
        login = subprocess.run(
            [executable, "login", "status"], capture_output=True, text=True, timeout=30, check=False, env=self.command_env()
        )
        if login.returncode != 0:
            detail = (login.stderr or login.stdout or "not logged in").strip()
            raise CodexAuthenticationError(f"Codex CLI is not authenticated for unattended conversion: {detail}")
        return (result.stdout or "Codex CLI ready").splitlines()[0]

    def run(self, source: Path, job_dir: Path) -> Path:
        overall_started = time.perf_counter()
        source = source.resolve()
        if not source.is_file() or source.stat().st_size == 0:
            raise FileNotFoundError(f"Downloaded source image is unavailable: {source}")
        job_dir = job_dir.resolve()
        output_dir = job_dir / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_dir = output_dir.resolve()
        ocr_started = time.perf_counter()
        ocr = self._run_precomputed_ocr(source, job_dir)
        ocr_seconds = time.perf_counter() - ocr_started
        spec = job_dir / "fast_reconstruction_spec.json"
        output = output_dir / "editable.pptx"
        response = job_dir / "model_fast_spec.json"
        prompt = self._build_fast_prompt(source, ocr)
        executable = shutil.which(self.settings.codex_executable) or self.settings.codex_executable
        status_path = job_dir / "codex_run_status.json"
        started_at = time.time()
        planning_started = time.perf_counter()
        stdout, stderr = self._request_fast_spec(
            executable,
            source,
            prompt,
            job_dir,
            response,
            status_path,
            state="planning",
            log_stem="codex",
            include_source_image=True,
            response_schema=FAST_SPEC_SCHEMA,
        )
        planning_seconds = time.perf_counter() - planning_started
        self._write_fast_spec(response, source, ocr, spec)
        self._write_run_status(status_path, "packaging")
        fast_run_dir = job_dir / ".fast-run"
        packaging_started = time.perf_counter()
        packaging_seconds = 0.0
        repair_seconds = 0.0
        try:
            self._run_fast_reconstruction(spec, output, fast_run_dir, job_dir)
            packaging_seconds += time.perf_counter() - packaging_started
        except RuntimeError:
            packaging_seconds += time.perf_counter() - packaging_started
            report_path = fast_run_dir / "text_fit_report.json"
            if not report_path.is_file():
                raise
            try:
                warnings = json.loads(report_path.read_text(encoding="utf-8")).get("warnings") or []
            except (OSError, json.JSONDecodeError):
                raise
            if not isinstance(warnings, list) or not warnings:
                raise
            repair_response = job_dir / "model_fast_repair.json"
            repair_started = time.perf_counter()
            self._request_fast_spec(
                executable,
                source,
                self._build_repair_prompt(warnings),
                job_dir,
                repair_response,
                status_path,
                state="repairing",
                log_stem="codex.repair",
                include_source_image=False,
                response_schema=None,
            )
            repair_seconds = time.perf_counter() - repair_started
            self._apply_fast_spec_patches(repair_response, spec)
            self._write_run_status(status_path, "repackaging")
            repackaging_started = time.perf_counter()
            self._run_fast_reconstruction(spec, output, fast_run_dir, job_dir)
            packaging_seconds += time.perf_counter() - repackaging_started
        candidates = sorted(output_dir.rglob("*.pptx"), key=lambda path: path.stat().st_mtime, reverse=True)
        if not candidates:
            recovered = self._recover_reported_pptx(stdout + "\n" + stderr, output_dir, job_dir, started_at)
            if recovered is not None:
                candidates = [recovered]
        if not candidates:
            raise RuntimeError("Codex completed without creating a PPTX in the requested output directory.")
        planning_tokens = self._request_tokens(job_dir, "codex")
        repair_tokens = self._request_tokens(job_dir, "codex.repair")
        self._record_performance(
            job_dir / "performance.json",
            {
                "ocr_seconds": round(ocr_seconds, 3),
                "planning_seconds": round(planning_seconds, 3),
                "packaging_seconds": round(packaging_seconds, 3),
                "repair_seconds": round(repair_seconds, 3),
                "total_seconds": round(time.perf_counter() - overall_started, 3),
                "planning_tokens": planning_tokens,
                "repair_tokens": repair_tokens,
                "total_model_tokens": sum(value for value in (planning_tokens, repair_tokens) if value is not None),
            },
        )
        self._write_run_status(status_path, "completed")
        return candidates[0]


class FeishuPptBot:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.api = FeishuApi(settings)
        self.runner = CodexRunner(settings)
        self.store = JobStore(settings.runs_dir / "jobs.sqlite3")
        self.executor = ThreadPoolExecutor(max_workers=settings.workers, thread_name_prefix="feishu-ppt")
        self.pending_mentions: dict[tuple[str, str], float] = {}
        self.pending_lock = threading.Lock()
        self.event_log_path = settings.runs_dir / "event_decisions.jsonl"
        self.event_log_lock = threading.Lock()
        self.codex_ready = True
        self.codex_detail = "not checked"
        self.codex_status = "ready"
        self.codex_health_lock = threading.Lock()

    def _record(self, decision: str, envelope: MessageEnvelope | None = None, detail: str = "") -> None:
        """Write diagnostic metadata without storing message text or credentials."""
        entry = {
            "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "decision": decision,
            "message_id": envelope.message_id if envelope else "",
            "chat_id": envelope.chat_id if envelope else "",
            "sender_id": envelope.sender_id if envelope else "",
            "message_type": envelope.message_type if envelope else "",
            "detail": detail[:500],
        }
        self.event_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.event_log_lock:
            with self.event_log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=True) + "\n")

    def _pending_key(self, envelope: MessageEnvelope) -> tuple[str, str] | None:
        if not envelope.chat_id or not envelope.sender_id:
            return None
        return envelope.chat_id, envelope.sender_id

    def set_codex_health(self, ready: bool, detail: str, status: str | None = None) -> None:
        with self.codex_health_lock:
            self.codex_ready = ready
            self.codex_detail = detail[:500]
            self.codex_status = status or ("ready" if ready else "unavailable")

    def get_codex_health(self) -> tuple[bool, str, str]:
        with self.codex_health_lock:
            return self.codex_ready, self.codex_detail, self.codex_status

    def _arm_for_image(self, envelope: MessageEnvelope) -> bool:
        key = self._pending_key(envelope)
        if not key:
            return False
        with self.pending_lock:
            now = time.monotonic()
            self.pending_mentions = {pending_key: expiry for pending_key, expiry in self.pending_mentions.items() if expiry > now}
            self.pending_mentions[key] = now + self.settings.mention_window_seconds
        return True

    def _consume_pending_image(self, envelope: MessageEnvelope) -> bool:
        key = self._pending_key(envelope)
        if not key:
            return False
        with self.pending_lock:
            expiry = self.pending_mentions.pop(key, 0.0)
        return expiry > time.monotonic()

    @staticmethod
    def _has_mention(envelope: MessageEnvelope) -> bool:
        return bool(envelope.mentions)

    def _reply_ready_for_image(self, message_id: str) -> None:
        try:
            self.api.reply_text(message_id, f"已准备好，请在 {self.settings.mention_window_seconds // 60} 分钟内发送一张图片。", "awaiting-image")
        except Exception as exc:  # pragma: no cover - diagnostics only.
            self._record("awaiting-image-reply-failed", detail=str(exc))

    def _reply_codex_unavailable(self, message_id: str, status: str = "auth") -> None:
        text = (
            "机器人在线，但 Codex CLI 未登录或登录已失效。请在电脑上完成机器人专属 CLI 登录后重启任务。"
            if status == "auth"
            else "机器人在线，但 Codex CLI 当前无法运行。请检查后台日志中的 service-preflight-failed 后重启任务。"
        )
        try:
            self.api.reply_text(
                message_id,
                text,
                "codex-unavailable",
            )
        except Exception as exc:  # pragma: no cover - diagnostics only.
            self._record("codex-unavailable-reply-failed", detail=str(exc))

    def _run_conversion_with_recovery(self, source: Path, job_dir: Path, envelope: MessageEnvelope) -> Path:
        """Give short-lived Codex transport failures one delayed full recovery run."""
        for recovery_attempt in range(1, 3):
            attempt_dir = job_dir if recovery_attempt == 1 else job_dir / f"recovery-{recovery_attempt:02d}"
            try:
                return self.runner.run(source, attempt_dir)
            except CodexTransientError as exc:
                if recovery_attempt == 2:
                    raise
                self.store.update(envelope.message_id, "retrying", str(exc))
                self._record("codex-transient-retry", envelope, str(exc))
                try:
                    self.api.reply_text(
                        envelope.message_id,
                        "Codex 服务短暂波动，正在自动重试一次，无需重新发送图片。",
                        "retrying",
                    )
                except Exception as reply_exc:  # pragma: no cover - recovery must continue even if this notice fails.
                    self._record("retry-notice-failed", envelope, str(reply_exc))
                time.sleep(35)
        raise RuntimeError("Codex transient recovery exhausted unexpectedly.")

    def handle_event(self, data: Any) -> None:
        try:
            envelope = extract_message_envelope(data)
        except Exception as exc:  # pragma: no cover - protects the long-connection event loop.
            self._record("ignored-unreadable-event", detail=str(exc))
            return
        if not envelope:
            self._record("ignored-missing-message-id")
            return
        if envelope.is_bot or not envelope.is_group:
            self._record("ignored-non-user-or-non-group", envelope)
            return

        job = extract_image_job(data)
        if job:
            triggered_by_mention = self._has_mention(envelope)
            triggered_by_pending = self._consume_pending_image(envelope)
            if not triggered_by_mention and not triggered_by_pending:
                self._record("ignored-image-without-mention", envelope)
                return
            if not self.store.claim(job.message_id):
                self._record("ignored-duplicate-image", envelope)
                return
            trigger = "inline-mention" if triggered_by_mention else "mention-then-image"
            self._record("queued-image", envelope, trigger)
            self.executor.submit(self._process, job)
            return

        if envelope.message_type in {"text", "post"} and self._has_mention(envelope):
            codex_ready, codex_detail, codex_status = self.get_codex_health()
            if not codex_ready:
                self._record("codex-unavailable", envelope, codex_detail)
                self.executor.submit(self._reply_codex_unavailable, envelope.message_id, codex_status)
                return
            if not self._arm_for_image(envelope):
                self._record("ignored-mention-without-sender", envelope)
                return
            self._record("awaiting-image", envelope, f"window={self.settings.mention_window_seconds}s")
            self.executor.submit(self._reply_ready_for_image, envelope.message_id)
            return

        self._record("ignored-unsupported-message", envelope)

    def _process(self, job: ImageJob) -> None:
        job_dir = self.settings.runs_dir / job.message_id
        envelope = MessageEnvelope(job.message_id, job.chat_id, "", job.resource_type, False, True, [])
        try:
            try:
                readiness = self.runner.check()
                self.set_codex_health(True, readiness)
            except CodexAuthenticationError as exc:
                self.set_codex_health(False, str(exc), "auth")
                self.store.update(job.message_id, "failed", str(exc))
                self._record("codex-unavailable", envelope, str(exc))
                self.api.reply_text(
                    job.message_id,
                    "机器人在线，但 Codex CLI 登录已失效。请重新完成机器人专属 CLI 登录后再发送图片。",
                    "codex-unavailable",
                )
                return
            except Exception as exc:
                self.set_codex_health(False, str(exc), "runtime")
                self.store.update(job.message_id, "failed", str(exc))
                self._record("codex-runtime-unavailable", envelope, str(exc))
                self.api.reply_text(
                    job.message_id,
                    "机器人在线，但 Codex CLI 当前无法运行。请检查后台日志后重试。",
                    "codex-unavailable",
                )
                return
            self.store.update(job.message_id, "downloading")
            self._record("downloading", envelope)
            self.api.reply_text(job.message_id, "已接收图片，正在生成可编辑 PPT。", "accepted")
            suffix = Path(job.original_name).suffix or ".png"
            source = self.api.download_resource(job, job_dir / f"source{suffix}")
            self.store.update(job.message_id, "converting")
            self._record("converting", envelope)
            pptx = self._run_conversion_with_recovery(source, job_dir, envelope)
            self.store.update(job.message_id, "uploading")
            self._record("uploading", envelope)
            file_key = self.api.upload_pptx(pptx)
            self.api.reply(job.message_id, "file", {"file_key": file_key, "file_name": pptx.name}, "pptx")
            self.store.update(job.message_id, "completed", str(pptx))
            self._record("completed", envelope, str(pptx))
        except Exception as exc:  # pragma: no cover - protects the long-connection event loop.
            self.store.update(job.message_id, "failed", str(exc))
            self._record("failed", envelope, str(exc))
            try:
                self.api.reply_text(job.message_id, "转换未完成，请稍后重新发送图片。", "failed")
            except Exception:
                pass


def start_service(settings: Settings) -> None:
    try:
        import lark_oapi as lark
    except ImportError as exc:
        raise RuntimeError("Missing lark-oapi. Install skills/ppt-to-editable/requirements.txt first.") from exc
    bot = FeishuPptBot(settings)
    bot._record("service-starting", detail=f"workers={settings.workers}")
    try:
        readiness = bot.runner.check()
    except CodexAuthenticationError as exc:
        bot.set_codex_health(False, str(exc), "auth")
        bot._record("codex-unavailable", detail=str(exc))
    except Exception as exc:
        bot.set_codex_health(False, str(exc), "runtime")
        bot._record("service-preflight-failed", detail=str(exc))
    else:
        bot.set_codex_health(True, readiness)
        bot._record("codex-ready", detail=readiness)
    dispatcher = lark.EventDispatcherHandler.builder("", "").register_p2_im_message_receive_v1(bot.handle_event).build()
    from lark_oapi.core.log import logger as lark_logger

    class RedactingLarkLogFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            message = record.getMessage()
            # SDK INFO logs include a temporary signed WebSocket URL. Keep only
            # the connection state so background diagnostics do not retain it.
            sanitized = re.sub(r"(connected to wss://[^?\s]+)\?\S+", r"\1?[parameters-redacted]", message)
            if sanitized != message:
                record.msg = sanitized
                record.args = ()
            return True

    if not any(isinstance(item, RedactingLarkLogFilter) for item in lark_logger.filters):
        lark_logger.addFilter(RedactingLarkLogFilter())
    log_path = (settings.runs_dir / "bot-service.log").resolve()
    if not any(getattr(item, "baseFilename", "") == str(log_path) for item in lark_logger.handlers):
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("[Lark] [%(asctime)s] [%(levelname)s] %(message)s"))
        lark_logger.addHandler(file_handler)
    bot._record("feishu-connecting", detail="long-connection")
    client = lark.ws.Client(settings.app_id, settings.app_secret, event_handler=dispatcher, log_level=lark.LogLevel.INFO)
    try:
        client.start()
    except Exception as exc:
        bot._record("feishu-connection-failed", detail=str(exc))
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=SKILL_DIR / ".env")
    parser.add_argument("--check", action="store_true", help="Validate local configuration without opening a Feishu long connection.")
    parser.add_argument("--verify-feishu", action="store_true", help="Verify the Feishu SDK and app credentials without sending a message.")
    args = parser.parse_args()
    load_env_file(args.env_file)
    settings = Settings.from_env()
    if args.verify_feishu:
        try:
            import lark_oapi  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("Missing lark-oapi. Install skills/ppt-to-editable/requirements.txt first.") from exc
        FeishuApi(settings).tenant_token()
        print("Feishu SDK and tenant credentials verified.")
        return
    if args.check:
        print(CodexRunner(settings).check())
        print(f"Feishu configuration loaded; jobs will be stored in {settings.runs_dir}")
        return
    try:
        start_service(settings)
    except Exception as exc:
        error_path = settings.runs_dir / "bot-service.log"
        error_path.parent.mkdir(parents=True, exist_ok=True)
        with error_path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%dT%H:%M:%S%z')}] Service exited during startup: {str(exc)[:1000]}\n")
        raise


if __name__ == "__main__":
    main()
