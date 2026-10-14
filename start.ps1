param([ValidateSet('demo','live')][string]$Mode = 'demo', [int]$Port = 8080)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { throw 'Install dependencies first; see README.md.' }
if (-not $env:AGENT_TOKEN) {
    $randomBytes = [byte[]]::new(32)
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($randomBytes)
    $env:AGENT_TOKEN = [Convert]::ToHexString($randomBytes)
}
$env:AGENT_MODE = $Mode
$env:AGENT_DB = Join-Path $PSScriptRoot 'data\workbench.db'
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot 'data') -Force | Out-Null
$workerProcess = Start-Process -FilePath $pythonPath -ArgumentList '-m','app.worker' -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
Write-Host "Workbench: http://127.0.0.1:$Port"
Write-Host "Access token: $env:AGENT_TOKEN"
Write-Host 'Keep this terminal open. Ctrl+C stops the API and worker.'
try { & $pythonPath -m uvicorn app.api:app --host 127.0.0.1 --port $Port }
finally { if (-not $workerProcess.HasExited) { Stop-Process -Id $workerProcess.Id } }
