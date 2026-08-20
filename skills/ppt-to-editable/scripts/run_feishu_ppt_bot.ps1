param(
    [string]$Python,
    [string]$EnvFile
)

$scriptDirectory = Split-Path -Parent $PSCommandPath
$repoRoot = (Resolve-Path (Join-Path $scriptDirectory '..\..\..')).Path
if ([string]::IsNullOrWhiteSpace($Python)) {
    $Python = Join-Path $repoRoot '.venv-ocr-3-0\Scripts\python.exe'
}
if ([string]::IsNullOrWhiteSpace($EnvFile)) {
    $EnvFile = Join-Path (Split-Path -Parent $scriptDirectory) '.env'
}

& $Python (Join-Path $scriptDirectory 'feishu_ppt_bot.py') --env-file $EnvFile @args
exit $LASTEXITCODE
