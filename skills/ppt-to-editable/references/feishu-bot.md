# Feishu Editable-PPT Bot

The service in `scripts/feishu_ppt_bot.py` receives a group image, starts the normal single-image `ppt-to-editable` workflow, then replies to the original message with the final editable `.pptx`.

It deliberately uses the Feishu enterprise-app long connection rather than an incoming group Webhook. An incoming Webhook can post messages to a group but cannot receive `@bot` image events. Long connection needs no public callback URL, but it does need a continuously running local process and a working Codex CLI runtime.

## Local Setup

1. Copy `.env.example` to `.env` in this skill directory and set `FEISHU_APP_ID` and `FEISHU_APP_SECRET`. The real file is Git-ignored.
2. Install the skill requirements in the existing `.venv-ocr-3-0` Python environment used to launch the service. This is the proven OCR/PPTX runtime; do not probe or fall back to the lightweight project `.venv`.
3. Run `scripts/run_feishu_ppt_bot.ps1 --verify-feishu` to check the SDK and app credentials without sending a message. Then ensure a standalone `codex` CLI is executable for the service account and is already authenticated; run `scripts/run_feishu_ppt_bot.ps1 --check` before starting the service. The bot invokes Codex with `--approve-for-me` inside this repository, so it can write the per-message conversion run under `outputs/feishu-runs/`.
4. Start `scripts/run_feishu_ppt_bot.ps1`. Keep this process running; use a Windows service or Task Scheduler for persistent operation.

If `-check` reports that Codex is not authenticated, log in once to the bot's dedicated CLI directory in a visible terminal. From the repository root, run:

```powershell
$env:CODEX_HOME = 'F:\codex_project\rw-consulting-ppt\.tooling\feishu-codex-home'
& '.\.tooling\codex-cli\node_modules\.bin\codex.cmd' login --device-auth
```

This is intentionally separate from the default desktop Codex credential directory, so the bot's device login does not replace the desktop app's local session. The bot deliberately refuses to start without this health check so it cannot acknowledge a group image and then fail the conversion later.

## Feishu Console Setup

These console settings cannot be changed with an App ID and App Secret alone:

1. In the enterprise self-built app, enable **Bot** capability.
2. Add event `im.message.receive_v1` and choose **long connection** as the delivery mode.
3. Grant the scopes needed for group @ messages, the follow-up image, message resources, and file replies:
   - `im:message.group_at_msg.include_bot:readonly` (receive group messages that mention the bot);
   - `im:message.group_msg` (receive the separately sent follow-up image in a group; this is required for the normal Feishu desktop `@bot` then image flow);
   - the current **read/upload image or file resources** scope;
   - the current **send/reply IM messages as bot** scope.
4. Publish the app in the tenant and add its bot to the target group.

The bot accepts either a group image that carries a bot mention, or this reliable desktop sequence:

1. Send `@机器人` in the target group.
2. Wait for its `已准备好` acknowledgement.
3. Send one image from the same account in the same group within two minutes.

The second step is needed because Feishu normally sends `@机器人` and an image as two independent messages. The `im:message.group_msg` scope is what lets the long connection receive that second, unmentioned image. If the scope is added or changed, publish a new app version before testing. The service writes only event metadata (no image or message text) to `outputs/feishu-runs/event_decisions.jsonl`; inspect it when a message does not trigger a conversion.

The event listener returns immediately and queues the conversion, avoiding the 3-second event timeout. It stores message IDs in `outputs/feishu-runs/jobs.sqlite3` for idempotency. Source images, logs, and PPTX files are kept under `outputs/feishu-runs/` and are ignored by Git.

For every queued job, the downloaded local image is both checked on disk and passed to `codex exec` with its native `--image` option. This is intentional: a plain text file path is not treated as a reliable visual attachment by every Codex session. If a conversion reports that an image is missing, inspect that job's `source.*`, `codex.stdout.log`, and `codex.stderr.log` together before retrying.

## Start Automatically After Login

The supplied Task Scheduler installer is the supported persistent setup for a ChatGPT-authenticated Codex CLI. It creates an **At log on** task that directly runs the proven Python bot runtime under the current Windows user, starts it immediately, and restarts it up to three times after an unexpected exit. It deliberately does not run as `SYSTEM` or before sign-in because Codex CLI's ChatGPT credentials belong to the signed-in Windows user.

Once, in a normal PowerShell window from the repository root, run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\skills\ppt-to-editable\scripts\install_feishu_ppt_bot_task.ps1
```

To check paths only, without registering a task, append `-ValidateOnly` to that command.

Verify it without sending an image:

```powershell
Get-ScheduledTask -TaskName SuperChun-Feishu-PPT-Bot | Select-Object TaskName, State
Get-Content .\outputs\feishu-runs\bot-service.log -Tail 30
```

After this one-time installation, signing in to Windows starts the bot automatically; opening PowerShell is unnecessary. A Codex CLI login remains a one-time, per-Windows-user operation, though you may need to authenticate interactively again if that login expires or is explicitly revoked. To remove the automatic start later, run `Unregister-ScheduledTask -TaskName SuperChun-Feishu-PPT-Bot -Confirm:$false` in a normal PowerShell window.

## Health Signals In The Group

The bot distinguishes the usual failure modes in its group reply. `已准备好` means Feishu and the bot's Codex CLI preflight are both available. `机器人在线，但 Codex CLI 未登录或登录已失效` means the Feishu listener is healthy and only the bot-specific Codex login needs renewal. No group reply at all means the local task, network, or Feishu long connection should be checked in `outputs/feishu-runs/bot-service.log` and `event_decisions.jsonl`.

Each conversion also writes `codex_run_status.json` in its run directory. It reports `starting`, `running`, `completed`, `failed`, or `timed-out`. The configured `CODEX_TIMEOUT_SECONDS` is a hard process-tree timeout: the runner stops the CLI and all child processes once it is exceeded, records `failed`, and replies in the group instead of leaving a job permanently in `converting`.

## Security

Do not place App Secrets or incoming Webhook URLs in Git, prompts, or documentation. If a credential has been shared in chat or a screenshot, rotate it in the Feishu developer console after local verification.
