# 飞书可编辑 PPT 机器人：安装与运维

本手册用于在一台新的 Windows 电脑上，把本仓库的 `ppt-to-editable` 接入飞书群。机器人通过飞书企业自建应用的长连接接收图片，调用本机已登录的 Codex CLI 完成转换，再将 editable PPTX 回复给原消息。

它不是云端托管服务：电脑必须开机、已登录 Windows、网络可用，且计划任务中的机器人进程正常运行。

## 1. 前置条件

- Windows 10/11，Python 3.10+；
- 已 clone 本仓库；
- 已安装并能在 PowerShell 中调用 Codex CLI（`codex`）；
- 当前 Windows 用户可以完成 Codex CLI 的 ChatGPT 设备登录；
- 一个飞书企业自建应用，且你有其 App ID 和 App Secret；
- 已安装本 Skill 的 OCR/PPT 运行依赖。

从仓库根目录初始化运行环境：

```powershell
py -3.11 -m venv .venv-ocr-3-0
& .\.venv-ocr-3-0\Scripts\python.exe -m pip install --upgrade pip
& .\.venv-ocr-3-0\Scripts\python.exe -m pip install -r .\skills\ppt-to-editable\requirements.txt
& .\.venv-ocr-3-0\Scripts\python.exe .\skills\ppt-to-editable\scripts\check_ocr_runtime.py --json --output-dir .\.ocr-check
```

如果 `codex` 不在 PATH，请先按 [OpenAI Developers](https://developers.openai.com/) 的当前 Codex CLI 安装方式安装，并在本机确认 `codex --version` 能运行。不要把机器人的 CLI 登录目录与桌面版 Codex 的默认登录目录混用。

## 2. 飞书开放平台配置

在飞书开放平台创建或打开企业自建应用，并完成以下项目：

1. 在“应用能力”中启用**机器人**。
2. 在“事件订阅”中添加 `接收消息 v2.0`（`im.message.receive_v1`），订阅方式选择**长连接**。
3. 为应用开通并发布以下能力所需权限：
   - 接收群组中 @ 机器人的消息；
   - 接收群内消息（用于“先 @，后单独发图片”的桌面端流程）；
   - 读取消息图片资源；
   - 上传文件并以机器人身份回复群消息。
4. 创建并发布应用版本，将机器人添加到目标群。

飞书桌面端通常会把“@ 机器人”和“图片”拆成两条消息，因此推荐的群内使用方式是：

1. 单独发送 `@机器人`；
2. 收到“已准备好，请在 2 分钟内发送一张图片”；
3. 在同一个群、同一个账号下发送一张图片；
4. 机器人回复“已接收图片，正在生成可编辑 PPT。”并在完成后回传 `.pptx`。

若刚新增或修改事件/权限，必须在飞书开放平台**发布新版本**后再测试。

## 3. 本机密钥与路径配置

复制模板，真实 `.env` 始终只保留在本机：

```powershell
Copy-Item .\skills\ppt-to-editable\.env.example .\skills\ppt-to-editable\.env
```

编辑 `skills/ppt-to-editable/.env`，至少填写 App ID 和 App Secret。下面路径必须改为当前 clone 的绝对路径；Windows 下可使用正斜杠：

```dotenv
FEISHU_APP_ID=cli_your_app_id
FEISHU_APP_SECRET=your_app_secret

# `codex` 可直接执行时保持此值；否则填 codex.cmd 的绝对路径。
CODEX_EXECUTABLE=codex

# 使用机器人专属登录目录，避免影响桌面版 Codex 的会话。
FEISHU_CODEX_HOME=F:/path/to/rw-consulting-ppt/.tooling/feishu-codex-home
FEISHU_RUNS_DIR=F:/path/to/rw-consulting-ppt/outputs/feishu-runs
CODEX_TIMEOUT_SECONDS=1800
FEISHU_CODEX_MAX_ATTEMPTS=3
FEISHU_MENTION_WINDOW_SECONDS=120
```

`.env`、`.tooling/` 和 `outputs/feishu-runs/` 均已被 Git 忽略。不要将 App Secret、Webhook URL、Codex 登录文件或转换输出提交到远端。

## 4. 机器人专属 Codex CLI 登录

在仓库根目录执行以下命令。首次会弹出设备登录流程；完成一次后，计划任务会复用该 Windows 用户的专属凭据。

```powershell
$env:CODEX_HOME = (Join-Path (Get-Location) '.tooling\feishu-codex-home')
New-Item -ItemType Directory -Force $env:CODEX_HOME | Out-Null
codex login --device-auth
codex login status
```

随后关闭当前 PowerShell 或重开窗口也不影响已保存的机器人凭据。只有凭据过期、被撤销或主动退出后，才需要再次执行上述登录。无需为了机器人登录桌面版 ChatGPT/Codex。

## 5. 启动前验证

确认运行时、飞书凭据与 Codex CLI 分别正常：

```powershell
& .\.venv-ocr-3-0\Scripts\python.exe .\skills\ppt-to-editable\scripts\feishu_ppt_bot.py --env-file .\skills\ppt-to-editable\.env --verify-feishu
& .\.venv-ocr-3-0\Scripts\python.exe .\skills\ppt-to-editable\scripts\feishu_ppt_bot.py --env-file .\skills\ppt-to-editable\.env --check
```

第一条会验证飞书 SDK 与 App 凭据；第二条验证机器人专属 Codex CLI 是否可运行。两条都通过后，可先前台启动服务测试：

```powershell
& .\.venv-ocr-3-0\Scripts\python.exe .\skills\ppt-to-editable\scripts\feishu_ppt_bot.py --env-file .\skills\ppt-to-editable\.env
```

看到 `connected to wss://...` 表示长连接已建立。测试完成后按 `Ctrl+C` 停止前台服务，再安装计划任务；不要同时启动两个机器人实例。

## 6. 设置为开机登录后自动运行

在仓库根目录执行一次：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\skills\ppt-to-editable\scripts\install_feishu_ppt_bot_task.ps1
```

该任务名为 `SuperChun-Feishu-PPT-Bot`，在当前 Windows 用户登录后直接运行 Python 服务，并在异常退出后尝试重启。之后正常使用只需：开机、登录 Windows、保持网络在线。无需手动打开 PowerShell，也无需打开桌面版 Codex。

检查状态：

```powershell
Get-ScheduledTask -TaskName SuperChun-Feishu-PPT-Bot | Select-Object TaskName, State
Get-Content .\outputs\feishu-runs\bot-service.log -Tail 50
```

手动重启：

```powershell
Stop-ScheduledTask -TaskName SuperChun-Feishu-PPT-Bot
Start-ScheduledTask -TaskName SuperChun-Feishu-PPT-Bot
```

如需移除自动启动：

```powershell
Unregister-ScheduledTask -TaskName SuperChun-Feishu-PPT-Bot -Confirm:$false
```

## 7. 排障速查

| 现象 | 优先检查 | 常见处理 |
| --- | --- | --- |
| 群内完全无回复 | 计划任务状态、`bot-service.log` | 确认任务为 `Running`，日志中有 `connected`；检查电脑未休眠、网络正常。 |
| @ 后回复“Codex CLI 登录已失效” | `--check` | 重新按第 4 节设置 `CODEX_HOME` 后执行 `codex login --device-auth`。 |
| 飞书后台长连接失败 | 前台服务日志、App ID/Secret | 确认 `.env` 路径无误、事件订阅为长连接、应用已发布。 |
| @ 后没有“已准备好” | 事件/权限/群成员配置 | 发布最新版应用；确认机器人已在群中、已订阅 `im.message.receive_v1`、具备接收群消息及 @ 消息权限。 |
| 收到“已准备好”后图片不触发 | 2 分钟窗口、同群同账号 | 重新 @ 机器人，再在两分钟内单独发送一张图片；确认群内普通消息读取权限已发布。 |
| 回复“转换未完成” | 对应 job 目录的 `codex.stderr.log`、`codex_run_status.json` | 保留原图重试；若频繁出现，先运行 `--check` 并检查 `outputs/feishu-runs/<message_id>/`。 |

每张图片的原始文件、OCR 结果、Codex stdout/stderr 与最终 PPTX 都只保存在 `outputs/feishu-runs/<message_id>/`，便于定位，不会进入 Git。

## 8. 安全与运行边界

- 机器人在本机运行，并使用当前 Windows 用户已登录的 Codex CLI；它不是一个独立的大模型服务。
- 飞书仅负责接收图片和发送文件；图片转换仍调用本项目的 `ppt-to-editable` 工作流。
- 电脑关机、未登录、休眠或网络中断时，机器人无法接收任务。
- 不要在 README、Issue、聊天记录或 Git 提交中粘贴 App Secret、Webhook、登录 token 或客户图片。
