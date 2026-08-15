[CmdletBinding()]
param(
    [string]$TaskName = 'SuperChun-Feishu-PPT-Bot',
    [string]$Python = "$PSScriptRoot\..\..\..\.venv-ocr-3-0\Scripts\python.exe",
    [string]$EnvFile = "$PSScriptRoot\..\.env",
    [switch]$DoNotStart
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$launcher = Join-Path $PSScriptRoot 'run_feishu_ppt_bot_background.ps1'

foreach ($requiredPath in @($Python, $EnvFile, $launcher)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw "Required file was not found: $requiredPath"
    }
}

$powershell = (Get-Command powershell.exe -ErrorAction Stop).Source
$quotedLauncher = '"{0}"' -f $launcher
$quotedPython = '"{0}"' -f ((Resolve-Path $Python).Path)
$quotedEnvFile = '"{0}"' -f ((Resolve-Path $EnvFile).Path)
$arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File $quotedLauncher -Python $quotedPython -EnvFile $quotedEnvFile"

# This must be an interactive, per-user task: Codex ChatGPT credentials are stored
# for the signed-in Windows user and are deliberately unavailable to SYSTEM.
$account = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $account
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval ([TimeSpan]::FromMinutes(1))
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'Starts the SuperChun Feishu editable-PPT bot after the owner signs in.' `
    -Force | Out-Null

if (-not $DoNotStart) {
    Start-ScheduledTask -TaskName $TaskName
}

Get-ScheduledTask -TaskName $TaskName | Select-Object TaskName, State
Write-Host "Task '$TaskName' is registered for $account. Log: $repoRoot\outputs\feishu-runs\bot-service.log"
