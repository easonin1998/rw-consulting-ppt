[CmdletBinding()]
param(
    [string]$Python = "$PSScriptRoot\..\..\..\.venv-ocr-3-0\Scripts\python.exe",
    [string]$EnvFile = "$PSScriptRoot\..\.env",
    [string]$LogFile = "$PSScriptRoot\..\..\..\outputs\feishu-runs\bot-service.log"
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$botScript = Join-Path $PSScriptRoot 'feishu_ppt_bot.py'

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Python runtime was not found: $Python"
}
if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
    throw "Local Feishu configuration was not found: $EnvFile"
}

$logDirectory = Split-Path -Parent $LogFile
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
Set-Location $repoRoot

"[$(Get-Date -Format o)] Starting SuperChun Feishu PPT bot." | Add-Content -LiteralPath $LogFile -Encoding utf8
& $Python $botScript --env-file $EnvFile *>> $LogFile
$exitCode = $LASTEXITCODE
"[$(Get-Date -Format o)] SuperChun Feishu PPT bot exited with code $exitCode." | Add-Content -LiteralPath $LogFile -Encoding utf8
exit $exitCode
