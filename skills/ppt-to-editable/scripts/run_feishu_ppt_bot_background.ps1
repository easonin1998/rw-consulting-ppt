[CmdletBinding()]
param(
    [string]$Python,
    [string]$EnvFile,
    [string]$LogFile
)

$ErrorActionPreference = 'Stop'
$scriptDirectory = Split-Path -Parent $PSCommandPath
$repoRoot = (Resolve-Path (Join-Path $scriptDirectory '..\..\..')).Path
$botScript = Join-Path $scriptDirectory 'feishu_ppt_bot.py'
if ([string]::IsNullOrWhiteSpace($Python)) {
    $Python = Join-Path $repoRoot '.venv-ocr-3-0\Scripts\python.exe'
}
if ([string]::IsNullOrWhiteSpace($EnvFile)) {
    $EnvFile = Join-Path (Split-Path -Parent $scriptDirectory) '.env'
}
if ([string]::IsNullOrWhiteSpace($LogFile)) {
    $LogFile = Join-Path $repoRoot 'outputs\feishu-runs\bot-service.log'
}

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
