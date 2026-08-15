param(
    [string]$Python = "$PSScriptRoot\..\..\..\.venv-ocr-3-0\Scripts\python.exe",
    [string]$EnvFile = "$PSScriptRoot\..\.env"
)

& $Python "$PSScriptRoot\feishu_ppt_bot.py" --env-file $EnvFile @args
