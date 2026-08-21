#!/usr/bin/env python3
"""Receive an @-bot image in Feishu, run ppt-to-editable, and reply with PPTX.

This service uses Feishu long connections, so it does not require a public
callback URL. It supports an image that mentions the bot directly and the more
common Feishu desktop flow: mention the bot, then send the image separately.
"""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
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
SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class FeishuApiError(RuntimeError):
    pass


class CodexAuthenticationError(RuntimeError):
    pass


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
    def _build_exec_command(executable: str, source: Path, prompt: str) -> list[str]:
        # --image accepts one or more paths, so -- keeps the prompt from being
        # parsed as another image attachment by the Codex CLI.
        return [executable, "exec", "--approve-for-me", "--cd", str(REPO_ROOT), "--image", str(source), "--", prompt]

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
        source = source.resolve()
        if not source.is_file() or source.stat().st_size == 0:
            raise FileNotFoundError(f"Downloaded source image is unavailable: {source}")
        output_dir = job_dir / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        output_dir = output_dir.resolve()
        prompt = f'''Convert the attached source image into an editable PPTX using the installed ppt-to-editable skill.

The image is explicitly attached to this Codex task with --image and also exists at:
{source}
It is the authoritative input for this unattended Feishu job. Do not ask the user to upload or attach an image, and do not claim that the source image is unavailable. Inspect the attached image before planning the conversion.

This is an unattended Feishu job. Use the default fast PPT-only mode and the compact runbook at
{SKILL_DIR / "references" / "fast-mode-execution.md"}.
Preserve the normal quality rules: OCR once, native editable text/basic geometry/gradients/rings where faithful, and tight crops only for genuinely complex decorative art. Do not use a full-slide source image behind editable text.
Do not edit any skill code or write a per-image Python generator. Create only the run-local JSON reconstruction specification and intermediates needed by the existing scripts.
Deliver exactly one final editable PPTX in this pre-created directory: {output_dir}
Do not create or deliver audit reports, evidence archives, or material bundles.'''
        executable = shutil.which(self.settings.codex_executable) or self.settings.codex_executable
        status_path = job_dir / "codex_run_status.json"
        self._write_run_status(status_path, "starting")
        started_at = time.time()
        process = subprocess.Popen(
            self._build_exec_command(executable, source, prompt),
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=self.command_env(),
        )
        self._write_run_status(status_path, "running", f"pid={process.pid}; timeout={self.settings.timeout_seconds}s")
        try:
            stdout, stderr = process.communicate(timeout=self.settings.timeout_seconds)
        except subprocess.TimeoutExpired:
            self._write_run_status(status_path, "timed-out", f"timeout={self.settings.timeout_seconds}s")
            self._terminate_process_tree(process)
            try:
                stdout, stderr = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    stdout, stderr = process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    stdout, stderr = "", ""
            (job_dir / "codex.stdout.log").write_text(stdout or "", encoding="utf-8")
            (job_dir / "codex.stderr.log").write_text(stderr or "", encoding="utf-8")
            raise TimeoutError(f"Codex conversion exceeded {self.settings.timeout_seconds} seconds and was stopped.")

        (job_dir / "codex.stdout.log").write_text(stdout or "", encoding="utf-8")
        (job_dir / "codex.stderr.log").write_text(stderr or "", encoding="utf-8")
        if process.returncode != 0:
            self._write_run_status(status_path, "failed", f"exit_code={process.returncode}")
            raise RuntimeError(f"Codex conversion failed with exit code {process.returncode}.")
        self._write_run_status(status_path, "completed")
        candidates = sorted(output_dir.rglob("*.pptx"), key=lambda path: path.stat().st_mtime, reverse=True)
        if not candidates:
            recovered = self._recover_reported_pptx(stdout + "\n" + stderr, output_dir, REPO_ROOT / "outputs", started_at)
            if recovered is not None:
                candidates = [recovered]
        if not candidates:
            raise RuntimeError("Codex completed without creating a PPTX in the requested output directory.")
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
            pptx = self.runner.run(source, job_dir)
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
